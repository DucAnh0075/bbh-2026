"""Stufe 4: Gasttext in der Sprache des Gastes, geprüft, sonst feste Vorlage (Spec §32, §33).

Die Demo hält nie wegen Gemini an: fehlt die KI, schlägt sie fehl oder verletzt ihr
Text eine Prüfung, kommt die Vorlage aus `gast_info.VORLAGEN` (`de`, sonst `en`).
"""
import json
import re

KURZ_MAX = 300

_ZIFFERN = re.compile(r"\d+")
_PLATZHALTER = re.compile(r"\{geheim:[^{}]*\}")


def _vorlage(code: str, sprache: str, fakten: dict) -> str:
    from pipeline.workflows import gast_info

    if code not in gast_info.VORLAGEN:
        return ""
    return gast_info.vorlage(code, sprache, **fakten)


def _kurz(fakten: dict) -> bool:
    merkmale = fakten.get("merkmale") or ()
    return bool(fakten.get("kurz")) or (not isinstance(merkmale, str) and "kurz" in merkmale)


def gueltig(text: str, fakten: dict) -> bool:
    """Jede Zahl steht in den Fakten, jeder `{geheim:…}` bleibt, kein `[geheim`."""
    if not isinstance(text, str) or not text.strip() or "[geheim" in text:
        return False
    roh = json.dumps(fakten, ensure_ascii=False, sort_keys=True, default=str)
    erlaubt = set(_ZIFFERN.findall(roh))           # ganze Ziffernfolgen, keine Teilstücke
    if any(z not in erlaubt for z in _ZIFFERN.findall(text)):
        return False
    if any(p not in text for p in set(_PLATZHALTER.findall(roh))):
        return False
    return not (_kurz(fakten) and len(text) > KURZ_MAX)


def formulieren(code: str, sprache: str, fakten: dict, ki) -> str:
    """Text von der KI, wenn er die Prüfung besteht; sonst die Vorlage."""
    fakten = dict(fakten or {})
    if ki is not None:
        try:
            text = ki.formulieren(code, sprache, fakten)
        except Exception:                  # Gemini darf die Pipeline nie anhalten
            text = None
        if text is not None and gueltig(text, fakten):
            return text
    return _vorlage(code, sprache, fakten)
