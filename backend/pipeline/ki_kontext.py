"""KI-Kontext als Positivliste (Spec §5.1, §9, §10).

Jeder Kontext, der an Gemini geht, entsteht hier aus ausdrücklich gewählten
Feldern. Freitext läuft durch den Zahlenschutz.
"""
import hashlib
import json

from pipeline.modell import SYMPTOME as _SYMPTOME
from pipeline.modell import Dringlichkeit, Reservierung, Signal, Vorgang
from pipeline.protokoll import zahlenschutz

FALLARTEN: list[str] = ["defekt", "gebaeude", "nicht_sauber", "sonstiges", "kein_vorgang",
                        "befall"]   # T35 (K3)
SYMPTOME: list[str] = list(_SYMPTOME)   # R24: Heimat ist modell.py

# Nur diese Fakten darf die KI aus einem Text melden (V2 + R18).
FAKTEN_FUER_KI: list[str] = (
    "defekt gefahr umzug_zustimmung zutritt techniker_eta_h teil_noetig teil_im_lager "
    "teil_gekauft teil_verbaut handwerker_vor_ort kosten_eur eigentuemer_zustimmung "
    "eigentuemer_erreichbar gebaeude_behoben "
    "gast_selbsthilfe auslage_eur storno_zustimmung ursache_extern dauer_bis "
    "reparatur_fruehestens handwerker_unterwegs ueberbrueckung gast_meldet_behoben"
).split()


def _wohnung_von(signal: Signal, welt) -> str | None:
    if signal.wohnung_id:
        return signal.wohnung_id
    if signal.reservierung_id:
        try:
            return welt.reservierung(signal.reservierung_id).wohnung_id
        except (KeyError, AttributeError):
            return None
    return None


def _ausstattung(signal: Signal, welt) -> tuple[list[str], list[dict]]:
    """Ausstattungsnamen der Wohnung und der anderen Wohnungen im Haus (T40, für `gegenstand`/`objekt`)."""
    wid = _wohnung_von(signal, welt)
    w = welt.wohnungen.get(wid) if wid else None
    if w is None:
        return [], []
    haus = [{"wohnung": andere, "ausstattung": list(welt.wohnung(andere).ausstattung)}
            for andere in sorted(welt.im_haus(w.haus)) if andere != w.id]
    return list(w.ausstattung), haus


def verstehen(signal: Signal, welt) -> dict:
    ausstattung, ausstattung_haus = _ausstattung(signal, welt)
    return {
        "text": zahlenschutz(signal.text),
        "zeit": signal.zeit.isoformat() if signal.zeit else None,   # K3: Bezug für frist_genannt
        "rolle": signal.rolle,
        "wohnung": signal.wohnung_id,
        "reservierung": signal.reservierung_id,
        "wohnungen": [{"id": w.id, "name": w.name}
                      for w in sorted(welt.wohnungen.values(), key=lambda w: w.id)],
        "fallarten": list(FALLARTEN),
        "symptome": list(SYMPTOME),
        "fakten": list(FAKTEN_FUER_KI),
        "ausstattung": ausstattung,
        "ausstattung_haus": ausstattung_haus,
    }


def verstehen_schluessel(signal: Signal, welt) -> dict:
    return {
        "text": zahlenschutz(signal.text).strip().lower(),
        "rolle": signal.rolle,
        "welt": welt.kennung,
    }


def lage(v: Vorgang, welt, res: Reservierung | None, d: Dringlichkeit, ausloeser: list[str]) -> dict:
    ausweich = []
    for wid, grund in d.geprueft:
        w = welt.wohnung(wid)
        ausweich.append({
            "id": w.id, "name": w.name, "stockwerk": w.stockwerk, "plaetze": w.plaetze,
            "betten": w.betten, "ausstattung": list(w.ausstattung), "grund": grund,
        })
    return {
        "symptom": v.symptom,
        "stufe1": d.reparatur,
        "grund": d.grund,
        "gruppe": {
            "erwachsene": res.erwachsene if res else 0,
            "kinder": res.kinder if res else 0,
            "babys": res.babys if res else 0,
            "haustiere": res.haustiere if res else 0,
        },
        "notizen": zahlenschutz(res.notizen or "") if res else "",
        "nachrichten": [zahlenschutz(n) for n in v.nachrichten],
        "ausweich": ausweich,
        "ausloeser": list(ausloeser),
    }


def pruefen_kontext(wohnung, faktenblatt: dict) -> dict:
    """Kontext für Stufe 5 (Spec §22): strukturierte Felder der Wohnung und das Faktenblatt.
    Alle Texte mit stabilen Tokens statt Codes (Spec §21), damit zwei Codes unterscheidbar bleiben.
    Schutz über `gemini.geschuetzt` (TODO T23: `geheim.schutz`)."""
    from pipeline.gemini import geschuetzt

    return geschuetzt({
        "wohnung": wohnung.id,
        "name": wohnung.name,
        "plaetze": wohnung.plaetze,
        "haustiere_max": wohnung.haustiere_max,
        "babys_max": wohnung.babys_max,
        "parken": wohnung.parken or "",
        "ausstattung": [
            {"name": name, "status": status, "notiz": notiz, "ort": ort, "auf_abruf": abruf}
            for name, status, notiz, ort, abruf in wohnung.ausstattung_status
        ] or [{"name": name, "status": "", "notiz": "", "ort": "", "auf_abruf": False}
              for name in wohnung.ausstattung],
        "quellen": dict(faktenblatt or {}),
    }, tokens=True)


def als_text(kontext: dict) -> str:
    return json.dumps(kontext, ensure_ascii=False, sort_keys=True)


def schluessel(kontext: dict) -> str:
    return hashlib.sha256(als_text(kontext).encode("utf-8")).hexdigest()[:16]
