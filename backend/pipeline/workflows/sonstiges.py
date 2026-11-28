"""Workflow „Sonstiges“ (Spec §6): kein Workflow hinterlegt, ein Mensch entscheidet."""
from pipeline.modell import Meldung, SollTicket

QUELLE = "Spec §6"
FAKTEN: set[str] = {"gast_unbekannt"}


def _frage(v) -> str:
    return f"gaestekommunikation/frage#{v.runde}"


def soll(v, k) -> list[SollTicket]:
    if v.wert("gast_unbekannt") == "ja":
        ergebnis = "Buchungsnummer oder Wohnung beim Absender erfragen"
    else:
        ergebnis = "Kein Workflow hinterlegt: bitte entscheiden"
    return [SollTicket(schluessel=_frage(v), abteilung="gaestekommunikation", aktion="frage",
                       ergebnis=ergebnis, nachweis="antwort")]


def erledigt(v, k) -> set[str]:
    fertig = {bezug for (fakt, bezug), wert in v.stand.items()
              if (fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")}
    return {s for s in fertig if s}


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith("gaestekommunikation/frage#"):
        return [Meldung("antwort", text, schluessel)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def abgeschlossen(v, k) -> bool:
    return bool(v.wert("antwort", _frage(v))) or v.wert("erledigt", _frage(v)) == "ja"
