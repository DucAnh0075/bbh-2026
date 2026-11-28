"""Stufe 2 nach Regeln: Auslöser und Zitatprüfung der Lagebeurteilung (Spec §5.1).

Gemini darf anheben und Ausweiche als ungeeignet markieren, aber nur mit einem
wörtlichen Zitat aus dem gelieferten Kontext. Nie senken.
"""
import json
from dataclasses import asdict, dataclass

from pipeline.dringlichkeit import STUFEN, ist_nacht, strenger
from pipeline.modell import Begruendung, Lagebeurteilung, Reservierung, UngeeigneterAusweich, Vorgang

MERKMALE = ("ablehnung", "aerger", "bewertung", "gesundheit")
MIN_ZITAT = 8


def ausloeser(v: Vorgang, res: Reservierung | None) -> list[str]:
    liste: list[str] = []
    if res is not None:
        if res.kinder > 0:
            liste.append("kind")
        if res.babys > 0:
            liste.append("baby")
        if res.haustiere > 0:
            liste.append("haustier")
        if res.erwachsene + res.kinder >= 5:
            liste.append("gruppe")
        if (res.notizen or "").strip():
            liste.append("notiz")
    liste += [f"merkmal:{m}" for m in MERKMALE if m in v.merkmale]
    zeit = v.stufe_seit or v.eroeffnet_um   # R6
    if zeit is not None and ist_nacht(zeit):
        liste.append("nacht")
    return liste


@dataclass
class GepruefteLage:
    reparatur: str
    ungeeignet: frozenset[str]
    gruende: list[str]
    verworfen: list[str]


def _gueltig(zitat: str, kontext_text: str) -> bool:
    return len((zitat or "").strip()) >= MIN_ZITAT and zitat in kontext_text


def pruefen(l: Lagebeurteilung, kontext_text: str, stufe1: str) -> GepruefteLage:
    gruende: list[str] = []
    verworfen: list[str] = []
    for g in l.gruende:
        if _gueltig(g.zitat, kontext_text):
            gruende.append(f"{g.text} („{g.zitat}“)")
        else:
            verworfen.append(g.text)
    reparatur = stufe1
    if gruende and l.reparatur_mindestens in STUFEN:
        reparatur = strenger(stufe1, l.reparatur_mindestens)
    ungeeignet = frozenset(u.wohnung_id for u in l.ausweich_ungeeignet
                           if _gueltig(u.zitat, kontext_text))
    return GepruefteLage(reparatur, ungeeignet, gruende, verworfen)


def als_json(l: Lagebeurteilung) -> str:
    return json.dumps(asdict(l), ensure_ascii=False, sort_keys=True)


def aus_json(text: str) -> Lagebeurteilung:
    roh = json.loads(text)
    return Lagebeurteilung(
        reparatur_mindestens=roh["reparatur_mindestens"],
        gruende=[Begruendung(g["text"], g["zitat"]) for g in roh.get("gruende", [])],
        ausweich_ungeeignet=[UngeeigneterAusweich(u["wohnung_id"], u["grund"], u["zitat"])
                             for u in roh.get("ausweich_ungeeignet", [])],
        sicherheit=roh.get("sicherheit", "niedrig"),
    )
