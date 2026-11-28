"""Workflow „Ursache“ (Spec §30, §17.10).

Der Ursache-Vorgang hängt an einer Wohnung und einer Symptomfamilie (`Vorgang.symptom` trägt
den Familiennamen, z. B. `heizung`). Seine Belegliste steht als Fakten `beleg` im Tagebuch
(Bezug = Zeit und Quelle, Wert = „Datum · Quelle · Zitat“); `pipeline/ursache.py` pflegt sie.
Das Soll hängt nur vom Stand ab, keine Uhr (R17):

- Angebot (`angebot_eur`) über dem Limit des Eigentümers (`eigentuemer_limit_eur`, fehlt es,
  zählt jedes Angebot): `objektbetreuung/eigentuemer_anruf#r`.
- Lehnt der Eigentümer ab (`eigentuemer_lehnt_ab=ja`): `lead_objektbetreuung/kosten_klaeren#r`
  mit der Belegliste; Arbio trägt vorläufig (`kostentraeger`).
Ein überstrichener Schaden ist kein Nachweis (§17.10): abgeschlossen ist der Vorgang erst mit
einem `nachweis`.
"""
from __future__ import annotations

from datetime import datetime

from pipeline import regeln
from pipeline.modell import Meldung, SollTicket

QUELLE = "Spec §30"
FAKTEN: set[str] = {
    "beleg", "angebot_eur", "eigentuemer_limit_eur", "eigentuemer_zustimmung",
    "eigentuemer_zustimmung_bis_eur", "eigentuemer_lehnt_ab", "termin", "nachweis",
}

ANRUF = "objektbetreuung/eigentuemer_anruf"
KLAEREN = "lead_objektbetreuung/kosten_klaeren"
FOTO_TEXT = "Schimmelstellen bei jeder Abreise-Reinigung fotografieren"


def _zahl(text: str | None) -> float | None:
    if text is None or str(text).strip() == "":
        return None
    try:
        return float(str(text).replace(",", ".").replace("€", "").strip())
    except ValueError:
        return None


def _erster(v, fakt: str) -> str | None:
    """Wert des Fakts, gleich unter welchem Bezug (Mails nennen die Wohnung oft als Bezug)."""
    wert = v.wert(fakt)
    if wert:
        return wert
    return next((w for (f, _), w in sorted(v.stand.items()) if f == fakt and w), None)


def familie(v) -> str | None:
    """Symptomfamilie des Vorgangs: der Name selbst oder die Familie seines Symptoms."""
    if v.symptom in regeln.FAMILIE:
        return v.symptom
    return next((n for n, s in regeln.FAMILIE.items() if v.symptom in s), None)


def belege(v) -> list[str]:
    """Belegliste, älteste zuerst (Texte „Datum · Quelle · Zitat“)."""
    eintraege = sorted(((bezug, wert) for (fakt, bezug), wert in v.stand.items()
                        if fakt == "beleg" and wert))
    return [wert for _, wert in eintraege]


def _anrufen(v) -> bool:
    angebot = _zahl(_erster(v, "angebot_eur"))
    if angebot is None:
        return False
    limit = _zahl(_erster(v, "eigentuemer_limit_eur"))
    return limit is None or angebot > limit


def _frist(v) -> datetime | None:
    text = _erster(v, "termin")
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def soll(v, k) -> list[SollTicket]:
    r = v.runde
    liste = "\n".join(belege(v))
    out: list[SollTicket] = []
    if _anrufen(v):
        angebot = _erster(v, "angebot_eur")
        out.append(SollTicket(
            schluessel=f"{ANRUF}#{r}", abteilung="objektbetreuung", aktion="frage",
            ergebnis=(f"Eigentümer anrufen: Angebot über {angebot} € liegt über seinem Limit, "
                      "Zustimmung einholen und Antwort eintragen"),
            frist=_frist(v), nachweis="antwort",
            details=(("angebot_eur", angebot or ""), ("belege", liste))))
    if v.wert("eigentuemer_lehnt_ab") == "ja":
        out.append(SollTicket(
            schluessel=f"{KLAEREN}#{r}", abteilung="lead_objektbetreuung", aktion="frage",
            ergebnis=("Kosten klären: Eigentümer lehnt die Kosten ab, Arbio trägt vorläufig. "
                      "Belege liegen bei, Entscheidung eintragen"),
            nachweis="antwort",
            details=(("traeger", "arbio"), ("belege", liste))))
    return out


def erledigt(v, k) -> set[str]:
    fertig = {bezug for (fakt, bezug), wert in v.stand.items()
              if (fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")}
    if _erster(v, "eigentuemer_zustimmung"):
        fertig.add(f"{ANRUF}#{v.runde}")
    return {s for s in fertig if s}


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith((ANRUF, KLAEREN)):
        return [Meldung("antwort", text, schluessel)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def folgeaufgaben(v, k) -> list[tuple[str, str, datetime | None]]:
    """Schimmel: bei jeder Abreise-Reinigung die Stelle fotografieren (Spec §30, §17.10)."""
    if familie(v) == "schimmel":
        return [("reinigung", FOTO_TEXT, None)]
    return []


def abgeschlossen(v, k) -> bool:
    return bool(_erster(v, "nachweis"))
