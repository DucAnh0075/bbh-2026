"""Ursache und Serie (Spec §30, §17.10).

`pruefen(p, v)` läuft nach dem Durchrechnen eines Defekt-Vorgangs (Kern-Haken) und ist
idempotent:

- **Frühere Meldungen:** Archiv, frühere Vorgänge und Aufträge derselben Symptomfamilie
  (`regeln.FAMILIE`) in den letzten 12 Monaten. Die Zahl steht als Fakt `fruehere_meldungen`
  am Vorgang (Baumkopf „Hinweis: n frühere Meldungen“).
- **Ursache:** Ab der zweiten Meldung gibt es einen Vorgang `ursache` an der Wohnung (einer je
  Wohnung und Familie, später dazukommende Meldungen hängen sich an ihn) mit der Belegliste
  (Datum, Quelle, Zitat). Ein Angebot aus dem Postfach (`angebot_eur`) hängt an ihm.
  Der Vorgang trägt den Familiennamen als Symptom und bleibt ohne `ursache`-Verweis
  (der ist dem Haus-Vorgang vorbehalten und würde den Weg auf `extern` setzen).
- **Serie:** Defekt an einem Gerät → gleiche Ausstattung in den anderen Wohnungen derselben
  Anlage → Folgeaufgabe mit Anzahl.

Der Kern wird nicht verändert, der Haken ruft nur `pruefen`.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from pipeline import regeln
from pipeline.modell import Folgeaufgabe, Meldung, Vorgang
from pipeline.workflows import ursache as workflow
from pipeline.workflows.ursache import familie

QUELLE = "Spec §30"
FENSTER = timedelta(days=365)
# Symptom → Name der Ausstattung, wenn der Vorgang kein Objekt `geraet:<Name>` trägt.
SYMPTOM_GERAET: dict[str, str] = {"rauchmelder": "Smoke detector"}


def _datum(zeit: datetime) -> str:
    return f"{zeit:%d.%m.%y}"      # zweistelliges Jahr: kein Zahlenschutz-Treffer (4 Ziffern)


def _beleg(zeit: datetime, quelle: str, zitat: str) -> tuple[str, str]:
    """(Bezug, Wert) des Belegs: der Bezug trägt Zeit und Quelle und ist damit stabil."""
    zitat = " ".join((zitat or "").split())[:160]
    return f"{zeit.isoformat()}|{quelle}", f"{_datum(zeit)} · {quelle} · {zitat}".rstrip(" ·")


def _zitat(v: Vorgang) -> str:
    return v.nachrichten[0] if v.nachrichten else (v.symptom or v.fallart)


def fruehere(p, v: Vorgang, fam: str) -> list[tuple[datetime, str, str]]:
    """Frühere Meldungen der Familie an der Wohnung: `(Zeit, Quelle, Zitat)`, älteste zuerst."""
    w = v.wohnung_ids[0]
    ab = v.eroeffnet_um - FENSTER
    symptome = regeln.FAMILIE[fam]
    liste = [(e.zeit, e.quelle, e.kurz)
             for e in p.archiv.fruehere(w, fam, ab) if e.zeit < v.eroeffnet_um]
    for o in p.vorgaenge.values():
        if (o.id < v.id and w in o.wohnung_ids and o.fallart == "defekt"
                and o.symptom in symptome and o.eroeffnet_um >= ab):
            liste.append((o.eroeffnet_um, f"vorgang V{o.id}", _zitat(o)))
    return sorted(liste, key=lambda x: x[0])


def _auftraege(p, v: Vorgang) -> list[tuple[datetime, str, str]]:
    """Abgeschlossene Wartungen und Reparaturen der Wohnung mit Notiz (Belege, keine Meldungen)."""
    w = v.wohnung_ids[0]
    ab = v.eroeffnet_um - FENSTER
    return [(e.zeit, e.quelle, e.kurz) for e in p.archiv.fruehere(w, "wartung", ab)
            if e.zeit < v.eroeffnet_um and e.kurz]


def _system(p, o: Vorgang):
    return p._system_signal(o)


def _setzen(p, o: Vorgang, fakt: str, wert: str, bezug: str = "") -> bool:
    if o.wert(fakt, bezug) == wert:
        return False
    p._eintragen(o, Meldung(fakt, wert, bezug), _system(p, o))
    return True


def _ursache_vorgang(p, v: Vorgang, fam: str) -> tuple[Vorgang, bool]:
    w = v.wohnung_ids[0]
    for o in p.vorgaenge.values():
        if (o.fallart == "ursache" and w in o.wohnung_ids and familie(o) == fam
                and o.status != "erledigt"):
            return o, False
    vid = max(p.vorgaenge, default=0) + 1
    o = Vorgang(id=vid, fallart="ursache", symptom=fam, wohnung_ids=[w], haus_id=v.haus_id,
                eroeffnet_um=p.uhr.jetzt())
    p.vorgaenge[vid] = o
    p._schreiben("VERKNÜPFT", f"V{vid} entsteht aus V{v.id}: Ursache {fam}, "
                              "ab der zweiten Meldung in 12 Monaten", vid)
    return o, True


def _verknuepfen(v: Vorgang, o: Vorgang) -> None:
    if o.id not in v.verknuepft:
        v.verknuepft.append(o.id)
    if v.id not in o.verknuepft:
        o.verknuepft.append(v.id)


def _angebot_holen(p, o: Vorgang) -> bool:
    """Ein Angebot aus dem Postfach, das an einem anderen Vorgang der Wohnung hängt."""
    w = o.wohnung_ids[0]
    for x in p.vorgaenge.values():
        if x.id == o.id or w not in x.wohnung_ids:
            continue
        for (fakt, bezug), wert in sorted(x.stand.items()):
            if fakt == "angebot_eur" and wert:
                return _setzen(p, o, "angebot_eur", wert, bezug)
    return False


def _folgeaufgaben(p, o: Vorgang, liste) -> None:
    wohnung = o.wohnung_ids[0] if o.wohnung_ids else ""
    for abteilung, text, faellig in liste:
        if any(f.wohnung_id == wohnung and f.abteilung == abteilung and f.text == text
               for f in p.folgeaufgaben):
            continue
        f = Folgeaufgabe(id=f"F{len(p.folgeaufgaben) + 1}", wohnung_id=wohnung,
                         abteilung=abteilung, text=text, faellig=faellig, aus_vorgang=o.id)
        p.folgeaufgaben.append(f)
        p._schreiben("FOLGE", f"{f.id} {abteilung}: {text}", o.id)


def pruefen(p, v: Vorgang) -> Vorgang | None:
    """Serie und Ursache für den Vorgang `v`; gibt den Ursache-Vorgang zurück, wenn es einen gibt."""
    if v.fallart != "defekt" or not v.wohnung_ids:
        return None
    serie(p, v)
    fam = familie(v)
    if fam is None:
        return None
    bisher = fruehere(p, v, fam)
    if not bisher:
        return None
    _setzen(p, v, "fruehere_meldungen", str(len(bisher)))

    o, neu = _ursache_vorgang(p, v, fam)
    _verknuepfen(v, o)
    geaendert = neu
    heute = (v.eroeffnet_um, f"vorgang V{v.id}", _zitat(v))
    for zeit, quelle, zitat in bisher + _auftraege(p, v) + [heute]:
        bezug, wert = _beleg(zeit, quelle, zitat)
        geaendert |= _setzen(p, o, "beleg", wert, bezug)
    geaendert |= _angebot_holen(p, o)
    _folgeaufgaben(p, o, workflow.folgeaufgaben(o, p._kontext()))
    if geaendert:
        p.durchrechnen(o, p.uhr.jetzt())
    return o


# ---------- Serie ----------

def geraet_von(v: Vorgang) -> str | None:
    if v.objekt.startswith("geraet:"):
        return v.objekt.split(":", 1)[1]
    return SYMPTOM_GERAET.get(v.symptom or "")


def _anlage_name(welt, anlage: str) -> str:
    roh = (getattr(welt, "_ebenen", None) or {}).get(anlage) or {}
    return (roh.get("profile") or {}).get("name") or anlage


def serie(p, v: Vorgang) -> list[str]:
    """Wohnungen der Anlage mit gleichem Gerät; legt die Folgeaufgabe an. Leer: keine Serie."""
    name = geraet_von(v)
    if name is None or v.fallart != "defekt" or not v.wohnung_ids:
        return []
    if v.wert("defekt", p._objekt_bezug(v)) == "nein":
        return []
    welt = p.welt
    w = v.wohnung_ids[0]
    if w not in welt.wohnungen:
        return []
    anlage = welt.wohnung(w).anlage
    andere = [x for x in welt.in_anlage(anlage) if x != w
              and any(a[0].lower() == name.lower() for a in welt.wohnung(x).ausstattung_status)]
    if not andere:
        return []
    n = len(andere)
    anzahl = "1 weiteres Gerät" if n == 1 else f"{n} weitere Geräte"
    namen = ", ".join(welt.wohnung(x).name for x in andere)
    text = (f"Anlage {_anlage_name(welt, anlage)}: {anzahl} gleichen Typs ({name}) "
            f"prüfen und bei Bedarf tauschen: {namen}")
    _folgeaufgaben(p, v, [("objektbetreuung", text, None)])
    return andere
