"""Gemini für Stufe 0 (Verstehen) und Stufe 2 (Lage), mit Aufzeichnung (Spec §3.2, §5.1, §9, §10, §11).

Jede Antwort wird gespeichert und wieder abgespielt. Läufe auf dem privaten Paket
schreiben nur nach `ARBIO_PRIVAT_DIR`, nie ins Repo. Jeder Freitext an Gemini
läuft durch den Zahlenschutz. `google.genai` wird erst beim Live-Aufruf geladen (R20).
"""
import hashlib
import json
from datetime import datetime
from pathlib import Path

from pipeline import ki_kontext
from pipeline.dringlichkeit import STUFEN
from pipeline.einstellungen import REPO, TZ, Einstellungen
from pipeline.ki import AufzeichnungFehlt, KIFehler
from pipeline.modell import (
    Begruendung, Lagebeurteilung, Meldung, Problem, Signal, UngeeigneterAusweich, Verstaendnis,
)
from pipeline.protokoll import zahlenschutz

PROMPT_VERSION = "v1"

MERKMALE: list[str] = ["gesundheit", "aerger", "bewertung", "ablehnung", "kind", "notfall"]
SICHERHEIT: list[str] = ["hoch", "mittel", "niedrig"]
_SYMPTOM_ENUM: list[str] = [""] + list(ki_kontext.SYMPTOME)

_MELDUNG = {
    "type": "object",
    "additionalProperties": False,
    "required": ["fakt", "wert", "bezug"],
    "properties": {
        "fakt": {"type": "string", "enum": list(ki_kontext.FAKTEN_FUER_KI)},
        "wert": {"type": "string"},
        "bezug": {"type": "string"},
    },
}

SCHEMA_VERSTEHEN: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["klar", "sprache", "fallart", "symptom", "wohnung_ids", "meldungen", "merkmale",
                 "probleme"],
    "properties": {
        "klar": {"type": "boolean"},
        "sprache": {"type": "string"},
        "fallart": {"type": "string", "enum": list(ki_kontext.FALLARTEN)},
        "symptom": {"type": "string", "enum": _SYMPTOM_ENUM},
        "wohnung_ids": {"type": "array", "items": {"type": "string"}},
        "meldungen": {"type": "array", "items": _MELDUNG},
        "merkmale": {"type": "array", "items": {"type": "string", "enum": MERKMALE}},
        # R33 / Spec §17.1: ein Signal kann mehrere Probleme tragen.
        "probleme": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["fallart", "symptom", "objekt", "meldungen"],
                "properties": {
                    "fallart": {"type": "string", "enum": list(ki_kontext.FALLARTEN)},
                    "symptom": {"type": "string", "enum": _SYMPTOM_ENUM},
                    "objekt": {"type": "string"},
                    "meldungen": {"type": "array", "items": _MELDUNG},
                },
            },
        },
    },
}

SCHEMA_LAGE: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["reparatur_mindestens", "gruende", "ausweich_ungeeignet", "sicherheit"],
    "properties": {
        "reparatur_mindestens": {"type": "string", "enum": list(STUFEN)},
        "gruende": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "zitat"],
                "properties": {"text": {"type": "string"}, "zitat": {"type": "string"}},
            },
        },
        "ausweich_ungeeignet": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["wohnung_id", "grund", "zitat"],
                "properties": {
                    "wohnung_id": {"type": "string"},
                    "grund": {"type": "string"},
                    "zitat": {"type": "string"},
                },
            },
        },
        "sicherheit": {"type": "string", "enum": SICHERHEIT},
    },
}

PROMPT_VERSTEHEN = (
    "Du übersetzt eine Nachricht aus dem Betrieb einer Ferienwohnungs-Firma in eine feste Struktur. "
    "Benutze nur Werte aus den gelieferten Listen. Nimm nur Wohnungen aus der Liste. "
    "Setze `klar` auf false, wenn unklar ist, um welche Wohnung oder welches Problem es geht. "
    "Melde nur Fakten, die ausdrücklich im Text stehen. Wiederhole keine Zahlenfolgen. "
    "Nennt die Nachricht mehrere Probleme, gib je Problem einen Eintrag in `probleme` mit Objekt "
    "`geraet:<Name>`, `zugang:<Punkt>`, `raum:<Raum>` oder `wohnung`."
)
PROMPT_LAGE = (
    "Du prüfst, ob die berechnete Dringlichkeit einer Reparatur zu diesem Gast passt. "
    "Du darfst sie nur anheben, nie senken. Jeder Grund braucht ein wörtliches Zitat aus dem "
    "gelieferten Kontext. Markiere eine Ausweichwohnung nur als ungeeignet, wenn der Kontext das "
    "belegt. Lege keine Beträge fest."
)

MAX_TOKENS = 8000


def aufzeichnungs_schluessel(art: str, schluessel_dict: dict) -> str:
    roh = PROMPT_VERSION + art + json.dumps(schluessel_dict, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()[:24]


def geschuetzt(wert):
    """Zahlenschutz für jeden Text in einem Kontext (Spec §9), rekursiv."""
    if isinstance(wert, str):
        return zahlenschutz(wert)
    if isinstance(wert, dict):
        return {k: geschuetzt(v) for k, v in wert.items()}
    if isinstance(wert, (list, tuple)):
        return [geschuetzt(v) for v in wert]
    return wert


def _ueberlast(fehler: Exception) -> bool:
    code = getattr(fehler, "code", None)
    return isinstance(code, int) and (code == 429 or code >= 500)


class GeminiKI:
    """Setzt `ki.KI` um: Stufe 0 und Stufe 2, Aufzeichnen und Abspielen."""

    def __init__(self, einstellungen: Einstellungen, welt, client=None):
        self.einstellungen = einstellungen
        self.welt = welt
        self.client = client

    # ---------- Aufzeichnung ----------

    def _ordner(self) -> Path:
        if getattr(self.welt, "ist_paket", False):
            if self.einstellungen.privat_dir is None:
                raise KIFehler("ARBIO_PRIVAT_DIR fehlt")
            return Path(self.einstellungen.privat_dir) / "aufzeichnungen"
        return REPO / "aufzeichnungen"

    def _fragen(self, art: str, schluessel_dict: dict, kontext: dict, prompt: str, schema: dict) -> dict:
        ordner = self._ordner()
        schluessel = aufzeichnungs_schluessel(art, schluessel_dict)
        datei = ordner / art / f"{schluessel}.json"
        if datei.exists():
            try:
                return json.loads(datei.read_text(encoding="utf-8"))["antwort"]
            except (OSError, ValueError, KeyError) as fehler:
                raise KIFehler(f"Aufzeichnung unlesbar: {datei.name}") from fehler
        modus = self.einstellungen.gemini_modus
        if modus != "aufnehmen":
            raise AufzeichnungFehlt(f"{art}/{schluessel}")
        modell, antwort = self._live(ki_kontext.als_text(kontext), prompt, schema)
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text(json.dumps({
            "schluessel": schluessel,
            "modell": modell,
            "aufgenommen": datetime.now(TZ).isoformat(timespec="seconds"),
            "antwort": antwort,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return antwort

    # ---------- Live ----------

    def _client(self):
        if self.client is None:
            if not self.einstellungen.gemini_key:
                raise KIFehler("GEMINI_API_KEY fehlt")
            from google import genai
            from google.genai import types

            self.client = genai.Client(
                api_key=self.einstellungen.gemini_key,
                http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(
                    attempts=4, initial_delay=4.0, max_delay=30.0)),
            )
        return self.client

    def _live(self, inhalt: str, prompt: str, schema: dict) -> tuple[str, dict]:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=prompt,
            response_mime_type="application/json",
            response_json_schema=schema,
            max_output_tokens=MAX_TOKENS,
            thinking_config=types.ThinkingConfig(thinking_level="LOW"),   # Task 5: bestätigt
        )
        client = self._client()
        modell = self.einstellungen.gemini_modell
        try:
            antwort = client.models.generate_content(model=modell, contents=inhalt, config=config)
        except Exception as fehler:
            if not _ueberlast(fehler):
                raise KIFehler(f"Gemini-Fehler ({type(fehler).__name__})") from fehler
            modell = self.einstellungen.gemini_ausweich
            try:
                antwort = client.models.generate_content(model=modell, contents=inhalt, config=config)
            except Exception as fehler2:
                raise KIFehler(f"Gemini-Fehler mit Ausweichmodell ({type(fehler2).__name__})") from fehler2
        return modell, self._auswerten(antwort, schema)

    @staticmethod
    def _auswerten(antwort, schema: dict) -> dict:
        kandidaten = getattr(antwort, "candidates", None) or []
        finish = getattr(kandidaten[0], "finish_reason", None) if kandidaten else None
        name = getattr(finish, "name", str(finish))
        if name != "STOP":
            raise KIFehler(f"Gemini-Antwort unvollständig ({name})")
        try:
            daten = json.loads(getattr(antwort, "text", None) or "")
        except ValueError as fehler:
            raise KIFehler("Gemini-Antwort ist kein JSON") from fehler
        if not isinstance(daten, dict) or any(k not in daten for k in schema["required"]):
            raise KIFehler("Gemini-Antwort passt nicht zum Schema")
        return daten

    # ---------- Stufe 0 ----------

    def verstehen(self, signal: Signal, kontext: dict) -> Verstaendnis:
        kontext = geschuetzt(kontext or ki_kontext.verstehen(signal, self.welt))
        schluessel_dict = ki_kontext.verstehen_schluessel(signal, self.welt)
        roh = self._fragen("verstehen", schluessel_dict, kontext, PROMPT_VERSTEHEN, SCHEMA_VERSTEHEN)
        try:
            return self._verstaendnis(roh, signal)
        except (AttributeError, KeyError, TypeError, ValueError) as fehler:
            raise KIFehler("Verstehen-Antwort nicht lesbar") from fehler

    @staticmethod
    def _meldungen(liste) -> list[Meldung]:
        return [Meldung(str(m["fakt"]), str(m["wert"]), str(m.get("bezug") or ""))
                for m in liste or [] if m.get("fakt") in ki_kontext.FAKTEN_FUER_KI]

    @staticmethod
    def _symptom(wert) -> str | None:
        return wert if wert in ki_kontext.SYMPTOME else None

    def _verstaendnis(self, roh: dict, signal: Signal) -> Verstaendnis:
        bekannt = self.welt.wohnungen
        wohnungen = [w for w in dict.fromkeys(roh.get("wohnung_ids") or []) if w in bekannt]
        klar = bool(roh.get("klar"))
        if signal.wohnung_id:                      # harter Schlüssel geht vor (Spec §3.2)
            wohnungen = [signal.wohnung_id] + [w for w in wohnungen if w != signal.wohnung_id]
        elif not wohnungen:
            klar = False
        fallart = roh.get("fallart")
        if fallart not in ki_kontext.FALLARTEN:
            fallart, klar = "sonstiges", False
        probleme = [
            Problem(
                fallart=p["fallart"],
                symptom=self._symptom(p.get("symptom")),
                objekt=str(p.get("objekt") or "wohnung"),
                meldungen=tuple(self._meldungen(p.get("meldungen"))),
            )
            for p in roh.get("probleme") or [] if p.get("fallart") in ki_kontext.FALLARTEN
        ]
        return Verstaendnis(
            klar=klar,
            fallart=fallart,
            symptom=self._symptom(roh.get("symptom")),
            wohnung_ids=wohnungen,
            meldungen=self._meldungen(roh.get("meldungen")),
            merkmale=[m for m in roh.get("merkmale") or [] if m in MERKMALE],
            sprache=str(roh.get("sprache") or "de"),
            probleme=probleme,
        )

    # ---------- Stufe 2 ----------

    def lage(self, kontext: dict) -> Lagebeurteilung | None:
        kontext = geschuetzt(kontext)
        try:
            roh = self._fragen("lage", kontext, kontext, PROMPT_LAGE, SCHEMA_LAGE)
            return Lagebeurteilung(
                reparatur_mindestens=str(roh["reparatur_mindestens"]),
                gruende=[Begruendung(str(g["text"]), str(g["zitat"])) for g in roh["gruende"]],
                ausweich_ungeeignet=[UngeeigneterAusweich(str(u["wohnung_id"]), str(u["grund"]),
                                                          str(u["zitat"]))
                                     for u in roh["ausweich_ungeeignet"]],
                sicherheit=str(roh["sicherheit"]),
            )
        except KIFehler:
            return None
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
