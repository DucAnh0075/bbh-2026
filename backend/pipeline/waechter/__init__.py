"""Wächter: proaktive Regeln (Spec §18).

Jede Regel ist ein Modul mit `pruefen(p, jetzt) -> list[Signal]` oder eine Funktion mit
derselben Signatur. Signale tragen die Quelle `waechter` und eine stabile ID
`waechter-<regel>-<schlüssel>`; der Kern liefert sie ein und erkennt Doppelte an der ID.
`zeit` eines Signals ist der Zeitpunkt, an dem das Problem erkennbar wurde, nicht der
Prüfzeitpunkt. Die Regeln dieses Pakets laufen erst ab dem Vorlauf (§17.4): vorher kennt
die Pipeline die Vergangenheit nicht (Archiv, Gespräche, Gerätestand).

Jeder neue Fund schreibt eine Zeile `WAECHTER` und landet in `p.waechter_funde`
(`art, wohnung, erkannt_um, unentdeckt_seit, vorgang_id, text`; Sicht GET /waechter).
"""
from __future__ import annotations

import json
from datetime import datetime, time

from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, Problem, Signal, Verstaendnis
from pipeline.protokoll import zahlenschutz

QUELLE = "waechter"


# ---------------------------------------------------------------- Hilfen der Regeln

def aktiv(p) -> bool:
    """Ist der Vorlauf gelaufen? `p.vorlauf_um` (falls gesetzt), sonst die Zeile
    `EINGANG vorlauf: …`, die `vorlauf.vorlauf` vor den Wächtern schreibt."""
    if getattr(p, "vorlauf_um", None) is not None or p.__dict__.get("_waechter_aktiv"):
        return True
    zeilen = p.protokoll.zeilen
    start = p.__dict__.get("_waechter_gesehen", 0)
    gefunden = any(z.art == "EINGANG" and z.text.startswith("vorlauf:") for z in zeilen[start:])
    p.__dict__["_waechter_gesehen"] = len(zeilen)
    if gefunden:
        p.__dict__["_waechter_aktiv"] = True
    return gefunden


def zeitpunkt(tag, uhr: str | None, standard: str = "15:00") -> datetime:
    try:
        u = time.fromisoformat(uhr) if uhr else time.fromisoformat(standard)
    except ValueError:
        u = time.fromisoformat(standard)
    return datetime.combine(tag, u, tzinfo=TZ)


def anreise_um(r) -> datetime:
    return zeitpunkt(r.anreise, getattr(r, "anreise_zeit", None), "15:00")


def abreise_um(r) -> datetime:
    return zeitpunkt(r.abreise, getattr(r, "abreise_zeit", None), "11:00")


def zeit_aus(wert) -> datetime | None:
    if wert is None or wert == "":
        return None
    z = datetime.fromisoformat(wert) if isinstance(wert, str) else wert
    return z.replace(tzinfo=TZ) if z.tzinfo is None else z.astimezone(TZ)


def als_json(wert: dict) -> str:
    return json.dumps(wert, sort_keys=True, ensure_ascii=False, default=str)


def signal(regel: str, schluessel: str, zeit: datetime, *, fallart: str, befund: str,
           symptom: str | None = None, wohnung: str | None = None, res: str | None = None,
           vorgang: int | None = None, objekt: str = "wohnung",
           meldungen: tuple[Meldung, ...] | list[Meldung] = (), daten: dict | None = None,
           fund: bool = True) -> Signal:
    """Signal eines Wächters, schon verstanden (kein Gemini). `befund` ist der Text der
    Zeile `WAECHTER`; `fund=False` (z. B. „beantwortet“) schreibt keine Zeile."""
    meldungen = tuple(meldungen)
    vs = Verstaendnis(klar=True, fallart=fallart, symptom=symptom,
                      wohnung_ids=[wohnung] if wohnung else [],
                      probleme=[Problem(fallart, symptom, objekt, meldungen)])
    return Signal(id=f"waechter-{regel}-{schluessel}", zeit=zeit, quelle=QUELLE,
                  absender=f"Wächter {regel}", rolle="system", text=befund,
                  wohnung_id=wohnung, reservierung_id=res, vorgang_id=vorgang,
                  daten={**(daten or {}), "regel": regel, "befund": befund, "fund": fund},
                  vorverstanden=vs)


def merker(p, name: str) -> set:
    """Kleiner Zustand einer Regel an der Pipeline (z. B. schon geprüfte Mails)."""
    return p.__dict__.setdefault(f"_waechter_{name}", set())


# ---------------------------------------------------------------- Funde

def _funde_roh(p) -> list[dict]:
    roh = p.__dict__.get("_waechter_funde_roh")
    if roh is None:
        roh = p.__dict__["_waechter_funde_roh"] = []
        p.waechter_funde = lambda: _funde(p)
    return roh


def _vorgang_von(p, f: dict) -> int | None:
    for v in p.vorgaenge.values():
        if any(e.signal_id == f["signal"] for e in v.tagebuch):
            return v.id
    return f.get("vorgang_id")


def _funde(p) -> list[dict]:
    return [{**{k: w for k, w in f.items() if k != "signal"}, "vorgang_id": _vorgang_von(p, f)}
            for f in _funde_roh(p)]


def _melden(p, s: Signal, jetzt: datetime) -> None:
    befund, regel = s.daten.get("befund"), s.daten.get("regel")
    if not befund or not s.daten.get("fund", True):
        return
    roh = _funde_roh(p)
    if any(f["signal"] == s.id for f in roh):
        return
    text = zahlenschutz(befund)
    p.protokoll.schreiben("WAECHTER", f"{regel}: {text} (erkennbar seit {s.zeit:%d.%m. %H:%M})",
                          s.vorgang_id)
    roh.append({"art": regel, "wohnung": s.wohnung_id, "erkannt_um": jetzt.isoformat(),
                "unentdeckt_seit": s.zeit.isoformat(), "vorgang_id": s.vorgang_id,
                "text": text, "signal": s.id})


# ---------------------------------------------------------------- Regeln

from pipeline.waechter import (  # noqa: E402  (die Regeln brauchen die Hilfen oben)
    akku,
    doppelbuchung,
    fruehere,
    nachtankunft,
    offene_betraege,
    postfach,
    reinigung,
    unbeantwortet,
    wissen_veraltet,
    zusagen,
)

# W1–W10 (Spec §18), in der Reihenfolge der Tabelle.
REGELN: list = [doppelbuchung, akku, unbeantwortet, zusagen, offene_betraege, fruehere,
                postfach, reinigung, nachtankunft, wissen_veraltet]


def pruefen(p, jetzt) -> list:
    """Ruft alle Regeln und sammelt ihre Signale (Reihenfolge der Regeln). Neue Funde
    (Signal noch nicht verarbeitet) bekommen eine Zeile `WAECHTER`."""
    signale = []
    for regel in list(REGELN):
        aufruf = getattr(regel, "pruefen", regel)
        signale.extend(aufruf(p, jetzt) or [])
    verarbeitet = getattr(p, "verarbeitet", set())
    for s in signale:
        if s.id not in verarbeitet and isinstance(getattr(s, "daten", None), dict):
            _melden(p, s, jetzt)
    return signale
