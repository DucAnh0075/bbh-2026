"""W7 Postfach (Spec §18): ungelesene Mail → Stufe 0 (KI des Kerns) → Ergebnis als normales
Signal (Quelle `mail`, damit das Faktenblatt sie kennt). Eine Mail, die der Vorlauf schon
eingeliefert hat, und eine Mail, die die KI nicht versteht, gehen nicht (noch einmal) durch."""
from __future__ import annotations

from datetime import datetime

from pipeline import eingang, ki_kontext
from pipeline.ki import KIFehler
from pipeline.modell import Signal
from pipeline.waechter import aktiv, merker, zeit_aus

REGEL = "postfach"


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    versucht = merker(p, "postfach")
    signale = []
    for m in getattr(p.welt, "mails", None) or []:
        mid = m.get("id") or ""
        if m.get("read", True) or not mid or mid in versucht:
            continue
        zeit = zeit_aus(m.get("receivedAt")) or jetzt
        if zeit > jetzt:
            continue
        absender = (m.get("from") or {}).get("name") or "Postfach"
        text = f"{m.get('subject', '')}\n{m.get('body', '')}"
        vorlauf_id = eingang.nachricht(zeit, "aussenwelt", absender, text, p.welt, quelle="mail").id
        sid = f"waechter-{REGEL}-{mid}"
        if vorlauf_id in p.verarbeitet or sid in p.verarbeitet:
            versucht.add(mid)
            continue
        s = Signal(id=sid, zeit=zeit, quelle="mail", absender=absender, rolle="aussenwelt",
                   text=text, daten={"regel": REGEL, "mail": mid,
                                     "befund": f"ungelesene Mail „{m.get('subject', '')}“ "
                                               f"von {absender}"})
        versucht.add(mid)
        try:
            vs = p.ki.verstehen(s, ki_kontext.verstehen(s, p.welt))
        except KIFehler:
            continue
        if vs is None or not vs.klar:
            continue
        s.vorverstanden = vs
        signale.append(s)
    return signale
