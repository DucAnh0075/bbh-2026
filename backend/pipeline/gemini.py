"""Gemini für Stufe 0 (Verstehen), 2 (Lage), 4 (Formulieren) und 5 (Abgleich), mit Aufzeichnung
(Spec §3.2, §5.1, §9, §10, §11, §21, §32, §33).

Jede Antwort wird gespeichert und wieder abgespielt. Läufe auf dem privaten Paket
schreiben nur nach `ARBIO_PRIVAT_DIR`, nie ins Repo. Jeder Freitext an Gemini
läuft durch den Zahlenschutz. `google.genai` wird erst beim Live-Aufruf geladen (R20).
"""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from pipeline import ki_kontext
from pipeline.dringlichkeit import STUFEN
from pipeline.einstellungen import REPO, TZ, Einstellungen
from pipeline.ki import AufzeichnungFehlt, KIFehler
from pipeline.modell import (
    Anliegen, Begruendung, Behauptung, Lagebeurteilung, Meldung, Problem, Signal, UngeeigneterAusweich,
    Verstaendnis, Zusage,
)
from pipeline.protokoll import zahlenschutz

PROMPT_VERSION = "v2"

MERKMALE: list[str] = ["gesundheit", "aerger", "bewertung", "ablehnung", "kind", "notfall",
                       "widerspricht_auskunft"]
# V8 (Fassung 4): feste Werte, mit "" für „nichts davon“ wo nötig
ZUSAGE_ARTEN: list[str] = ("spaet_checkout frueh_checkin rueckmeldung entschaedigung_pruefen rueckruf "
                           "spaete_anreise_ok sonstiges").split()
BEHAUPTUNG_QUELLEN: list[str] = ["auto_reply", "team", "inserat"]
BEHAUPTUNG_AUSSAGEN: list[str] = "vorhanden funktioniert nicht_vorhanden erlaubt verboten auf_anfrage".split()
ANLIEGEN_ARTEN: list[str] = ("gegenstand parken gepaeck spaet_checkout frueh_checkin verlaengerung haustier "
                             "storno entschaedigung umzug hotel waesche").split()
GILT_EBENEN: list[str] = ["", "haus", "anlage", "plz", "wohnung"]
GILT_ARTEN: list[str] = ["", "code_wechsel", "stoerung", "wartung", "regel"]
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

def _objekt(properties: dict) -> dict:
    """Flaches Objekt: alle Felder Pflicht, keine weiteren (Gemini-Schema ohne `$ref`)."""
    return {"type": "object", "additionalProperties": False, "required": list(properties),
            "properties": properties}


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
        # V8 / Spec §19, §20, §22, §26 (Fassung 4)
        "zusagen": {"type": "array", "items": _objekt({
            "art": {"type": "string", "enum": ZUSAGE_ARTEN},
            "wert": {"type": "string"},
            "faellig": {"type": "string"},          # ISO-Zeit oder ""
            "abteilung": {"type": "string"},
        })},
        "behauptungen": {"type": "array", "items": _objekt({
            "quelle": {"type": "string", "enum": BEHAUPTUNG_QUELLEN},
            "gegenstand": {"type": "string"},       # Ausstattungsname aus dem Kontext oder Thema
            "aussage": {"type": "string", "enum": BEHAUPTUNG_AUSSAGEN},
            "zitat": {"type": "string"},
        })},
        "anliegen": {"type": "array", "items": _objekt({
            "art": {"type": "string", "enum": ANLIEGEN_ARTEN},
            "gegenstand": {"type": "string"},
            "wert": {"type": "string"},
        })},
        "gilt_fuer": _objekt({
            "ebene": {"type": "string", "enum": GILT_EBENEN},
            "id": {"type": "string"},
            "von": {"type": "string"},
            "bis": {"type": "string"},
            "art": {"type": "string", "enum": GILT_ARTEN},
        }),
        "frist_genannt": {"type": "string"},
        "ankunft_eta": {"type": "string"},
    },
}
SCHEMA_VERSTEHEN["required"] = list(SCHEMA_VERSTEHEN["properties"])

# Antworten der Fassung 3 (v1) bleiben lesbar: Pflicht beim Auswerten ist nur der Kern.
_KERN_VERSTEHEN: list[str] = ["klar", "sprache", "fallart", "symptom", "wohnung_ids", "meldungen", "merkmale"]

SCHEMA_FORMULIEREN: dict = _objekt({"text": {"type": "string"}})

SCHEMA_PRUEFEN: dict = _objekt({
    "konflikte": {"type": "array", "items": _objekt({
        "quelle_a": {"type": "string"},
        "zitat_a": {"type": "string"},
        "quelle_b": {"type": "string"},
        "zitat_b": {"type": "string"},
        "thema": {"type": "string"},
        "vorschlag": {"type": "string"},
        "sicher": {"type": "boolean"},
    })},
})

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
    "`geraet:<Name>`, `zugang:<Punkt>`, `raum:<Raum>` oder `wohnung`; für Geräte nimm den Namen "
    "aus `ausstattung` oder `ausstattung_haus`. "
    "Für ausgehende Nachrichten (Team, Auto-Antwort) liste Versprechen in `zusagen` und Aussagen "
    "über Ausstattung oder Regeln in `behauptungen` (mit wörtlichem Zitat); Gastaussagen über das "
    "Inserat ebenfalls in `behauptungen` mit Quelle `inserat`. Wünsche des Gastes stehen in "
    "`anliegen`. Betrifft eine Mitteilung mehr als eine Wohnung, fülle `gilt_fuer`, sonst lass alle "
    "Felder leer. `frist_genannt` und `ankunft_eta` nur, wenn sie im Text stehen, sonst leer. "
    "`frist_genannt` immer als ISO-Datum (JJJJ-MM-TT) oder ISO-Zeit (JJJJ-MM-TTTHH:MM); "
    "relative Angaben wie „bis Mittwoch“ oder „in zwei Tagen“ rechnest du selbst gegen `zeit` "
    "(Zeitpunkt der Nachricht) um."
)
PROMPT_LAGE = (
    "Du prüfst, ob die berechnete Dringlichkeit einer Reparatur zu diesem Gast passt. "
    "Du darfst sie nur anheben, nie senken. Jeder Grund braucht ein wörtliches Zitat aus dem "
    "gelieferten Kontext. Markiere eine Ausweichwohnung nur als ungeeignet, wenn der Kontext das "
    "belegt. Lege keine Beträge fest."
)

PROMPT_FORMULIEREN = (
    "Du schreibst eine kurze, freundliche Nachricht an einen Gast einer Ferienwohnung in der Sprache "
    "`sprache`. Inhalt wie `vorlage`, Werte nur aus `fakten`. Schreibe keine Zahl, die nicht in "
    "`fakten` steht, nenne keine Beträge, die nicht in `fakten` stehen. Platzhalter der Form "
    "`{geheim:…}` übernimmst du Zeichen für Zeichen. Schreibe nie `[geheim`. Ist `kurz` gesetzt, "
    "höchstens 300 Zeichen."
)
PROMPT_PRUEFEN = (
    "Du vergleichst die Quellen zu einer Ferienwohnung (Wissen, Ausstattung, Notizen, Nachrichten, "
    "Aufträge) und meldest Widersprüche. Jeder Konflikt braucht zwei wörtliche Zitate aus zwei "
    "verschiedenen Quellen des Kontexts. Tokens `[geheim:…]` stehen für Codes: verschiedene Tokens "
    "zum selben Zugang sind ein Widerspruch. Setze `sicher` nur, wenn klar ist, welche Quelle stimmt. "
    "Erfinde nichts."
)

SCHEMA_SONDERWEG: dict = _objekt({
    "schritte": {"type": "array", "items": _objekt({
        "aktion": {"type": "string"},
        "begruendung": {"type": "string"},
    })},
})
PROMPT_SONDERWEG = (
    "Ein Gast braucht eine Überbrückung, bis eine Reparatur erledigt ist oder er abreist. "
    "Wähle aus `katalog` die Aktionen, die helfen, und ordne sie nach Nutzen. Nimm nur Namen aus "
    "`katalog`. Begründe jede Aktion kurz mit dem Kontext. Lege keine Beträge fest und schreibe "
    "keine Zahlenfolgen."
)

MAX_TOKENS = 8000


def aufzeichnungs_schluessel(art: str, schluessel_dict: dict) -> str:
    roh = PROMPT_VERSION + art + json.dumps(schluessel_dict, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()[:24]


_CODE = re.compile(r"(?<![\w-])\d{4,8}#?(?!\w)")   # wie protokoll._ZIFFERN


def _token(wert: str) -> str:
    """Stabiles Token aus dem Wert (Spec §21): 4 Hex-Zeichen, nie vier Ziffern."""
    roh = hashlib.sha256(wert.encode("utf-8")).hexdigest()
    for i in range(len(roh) - 3):
        stueck = roh[i:i + 4]
        if not stueck.isdigit():
            return f"[geheim:{stueck}]"
    return "[geheim:abcd]"


def schutz(text: str) -> str:
    """Ersetzt jede Ziffernfolge mit 4–8 Stellen (auch mit `#`) durch `[geheim:<4 hex>]`.
    Gleicher Wert, gleiches Token. Übergang, bis `geheim.schutz` (Task 23) da ist."""
    return _CODE.sub(lambda m: _token(m.group(0).rstrip("#")), text)


def geschuetzt(wert, *, tokens: bool = False):
    """Einziger Schutz für jeden Text in einem Kontext (Spec §9, §21), rekursiv.
    `tokens=True`: stabile Tokens statt `[geheim]`, damit Stufe 5 Codes unterscheiden kann.
    TODO(T23): hier `geheim.schutz` aufrufen, sobald `pipeline/geheim.py` gemergt ist."""
    if isinstance(wert, str):
        return schutz(wert) if tokens else zahlenschutz(wert)
    if isinstance(wert, dict):
        return {k: geschuetzt(v, tokens=tokens) for k, v in wert.items()}
    if isinstance(wert, (list, tuple)):
        return [geschuetzt(v, tokens=tokens) for v in wert]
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
        pflicht = _KERN_VERSTEHEN if schema is SCHEMA_VERSTEHEN else schema["required"]
        if not isinstance(daten, dict) or any(k not in daten for k in pflicht):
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
            zusagen=[
                Zusage(art=z["art"], wert=str(z.get("wert") or ""), faellig=self._zeit(z.get("faellig")),
                       abteilung=str(z.get("abteilung") or ""))
                for z in roh.get("zusagen") or [] if z.get("art") in ZUSAGE_ARTEN
            ],
            behauptungen=[
                Behauptung(quelle=b["quelle"], gegenstand=str(b.get("gegenstand") or ""),
                           aussage=b["aussage"], zitat=str(b.get("zitat") or ""))
                for b in roh.get("behauptungen") or []
                if b.get("quelle") in BEHAUPTUNG_QUELLEN and b.get("aussage") in BEHAUPTUNG_AUSSAGEN
            ],
            anliegen=[
                Anliegen(art=a["art"], gegenstand=str(a.get("gegenstand") or ""), wert=str(a.get("wert") or ""))
                for a in roh.get("anliegen") or [] if a.get("art") in ANLIEGEN_ARTEN
            ],
            gilt_fuer=self._gilt_fuer(roh.get("gilt_fuer")),
            frist_genannt=str(roh.get("frist_genannt") or "") or None,
            ankunft_eta=str(roh.get("ankunft_eta") or "") or None,
        )

    @staticmethod
    def _zeit(wert) -> datetime | None:
        if not wert:
            return None
        try:
            zeit = datetime.fromisoformat(str(wert))
        except ValueError:
            return None
        return zeit.replace(tzinfo=TZ) if zeit.tzinfo is None else zeit.astimezone(TZ)

    @staticmethod
    def _gilt_fuer(roh) -> dict:
        if not isinstance(roh, dict) or not roh.get("ebene") or roh.get("ebene") not in GILT_EBENEN:
            return {}
        return {k: str(roh.get(k) or "") for k in ("ebene", "id", "von", "bis", "art")
                if k != "art" or roh.get("art") in GILT_ARTEN}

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

    # ---------- Stufe 4 ----------

    def formulieren(self, code: str, sprache: str, fakten: dict) -> str | None:
        """Gasttext in `sprache`; `None` bei jedem Fehler (dann gilt die Vorlage, T40)."""
        from pipeline.workflows import gast_info

        eintrag = gast_info.VORLAGEN.get(code, {})
        kontext = geschuetzt({
            "code": code,
            "sprache": sprache,
            "vorlage": eintrag.get("de") or eintrag.get("en") or "",
            "fakten": fakten or {},
        })
        try:
            roh = self._fragen("formulieren", kontext, kontext, PROMPT_FORMULIEREN, SCHEMA_FORMULIEREN)
            text = roh["text"]
        except (KIFehler, AufzeichnungFehlt, AttributeError, KeyError, TypeError, ValueError):
            return None
        return text if isinstance(text, str) and text.strip() else None

    # ---------- Stufe 5 ----------

    def pruefen(self, kontext: dict) -> list[dict]:
        """Widersprüche zwischen Quellen; nur Konflikte mit zwei wörtlichen Zitaten (Spec §22)."""
        kontext = geschuetzt(kontext, tokens=True)
        try:
            roh = self._fragen("pruefen", kontext, kontext, PROMPT_PRUEFEN, SCHEMA_PRUEFEN)
            konflikte = list(roh["konflikte"])
        except (KIFehler, AufzeichnungFehlt, AttributeError, KeyError, TypeError, ValueError):
            return []
        texte = list(_texte(kontext))
        felder = SCHEMA_PRUEFEN["properties"]["konflikte"]["items"]["required"]
        gueltig = []
        for k in konflikte:
            if not isinstance(k, dict) or any(f not in k for f in felder):
                continue
            a, b = str(k["zitat_a"]).strip(), str(k["zitat_b"]).strip()
            if a and b and any(a in t for t in texte) and any(b in t for t in texte):
                gueltig.append({f: (bool(k[f]) if f == "sicher" else str(k[f])) for f in felder})
        return gueltig

    # ---------- Stufe 3 ----------

    def sonderweg(self, kontext: dict) -> list[tuple[str, str]]:
        """Katalog-Aktionen mit Begründung (Spec §5.2); bei jedem Fehler leer."""
        kontext = geschuetzt(kontext)
        try:
            roh = self._fragen("sonderweg", kontext, kontext, PROMPT_SONDERWEG, SCHEMA_SONDERWEG)
            return [(str(s["aktion"]), str(s["begruendung"])) for s in roh["schritte"]]
        except (KIFehler, AufzeichnungFehlt, AttributeError, KeyError, TypeError, ValueError):
            return []


def _texte(wert):
    """Alle Texte eines Kontexts (für die Zitatprüfung)."""
    if isinstance(wert, str):
        yield wert
    elif isinstance(wert, dict):
        for v in wert.values():
            yield from _texte(v)
    elif isinstance(wert, (list, tuple)):
        for v in wert:
            yield from _texte(v)
