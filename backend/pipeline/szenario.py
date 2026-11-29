"""Szenario-Läufer (Spec §8, §11, §13; R11, R28, R50).

Ein Szenario ist eine JSON-Datei unter `szenarien/` mit `name`, `beschreibung`, `start`,
`stufe2` und `schritte`. Jeder Schritt hat `zeit`, optional `titel` und genau eine Form:
Nachricht, Scan, Transkript, Kalender, Klick (`erledigt`/`freigeben`/`ablehnen`),
Paket-Ereignis, Mail, Fakt oder nur Uhr. Fassung 4 (Spec §34, R49, R50): `verlauf`
(Nachricht aus dem Gesprächsverlauf, Zeit aus den Daten), `paket` mit `nummer` (ab 1),
`pruefe` (Prüfpunkt nach `p.pruefpunkte[id] = (ok, begruendung)`), `vorlauf`, und an jedem
Schritt `wenn` / `wenn_nicht` (Prädikat aus `pipeline.praedikat`; nicht erfüllt → Protokoll
`SZENARIO <Schlüssel> übersprungen: <Begründung>`). Vorgänge ohne feste Nummer (K4): Klicks nehmen
`"V?/<ticket-schlüssel>"` oder `{"vorgang_mit": "<ticket-schlüssel>"}`, `vorgang` an Nachricht
und Fakt dieselben Formen; gesucht wird der Vorgang, der das Ticket hat (jüngster offener).
`Sxx` und `{res:Sxx}`/`{wohnung:Sxx}`/`{name:Sxx}` gelten in Schlüssel, Bezug und Wert. Wohnungen und Reservierungen stehen als
Situationsnummer und werden über die Welt aufgelöst; hier steht keine Situation selbst.

Der Läufer schreibt keine Dateien. Wer Läufe auf dem Paket speichert, schreibt nur nach
`ARBIO_PRIVAT_DIR` (Global Constraints, „Öffentliches Repo“).
"""
from __future__ import annotations

import dataclasses
import json
import re
from datetime import date
from typing import Callable

from pipeline import eingang, geheim, kern, praedikat
from pipeline.einstellungen import REPO
from pipeline.modell import Wohnung
from pipeline.protokoll import Zeile

SZENARIEN = REPO / "szenarien"
_SITUATION = re.compile(r"^(S\d\d)(#.*)?$")


def laden(name: str) -> dict:
    return json.loads((SZENARIEN / f"{name}.json").read_text(encoding="utf-8"))


def pipeline_fuer(sz: dict, welt_name: str, ki=None) -> kern.Pipeline:
    geheim.vergessen()   # Szenario-Start: bekannte Werte eines früheren Laufs gelten nicht
    p = kern.bauen(welt_name, eingang._zeit(sz["start"]), ki=ki, stufe2=sz.get("stufe2", True))
    for w in sz.get("zusatz_wohnungen") or []:
        wid = w["id"]
        if wid in p.welt.wohnungen:
            continue
        p.welt.wohnungen[wid] = Wohnung(
            id=wid, name=w["name"], haus=w.get("haus", ""), anlage=w.get("anlage", ""),
            stadt=w.get("stadt", "Wien"), plaetze=int(w.get("plaetze", 2)),
            betten=int(w.get("betten", 1)), haustiere_max=int(w.get("haustiere_max", 1)),
            babys_max=int(w.get("babys_max", 1)), stockwerk=w.get("stockwerk"),
            heizung=w.get("heizung"), warmwasser=w.get("warmwasser"),
            ausstattung=tuple(w.get("ausstattung") or ()), land=w.get("land", "AT"),
        )
        p.welt._wohnung_roh[wid] = {
            "resourceId": wid,
            "profile": {"name": w["name"]},
            "pricing": {"nightlyRate": float(w.get("nachtpreis", 160.0)), "cleaningFee": float(w.get("reinigungspreis", 65.0))},
        }
    p.pruefpunkte = {}
    return p


def reservierung_von(welt, res, situation: str | None = None) -> str | None:
    """`"Sxx"` → Reservierung der Situation; `{"vorher": "Sxx", "n": n}` → die n-te aktive
    Buchung derselben Wohnung vor der Buchung der Situation; `None` → Buchung von `situation`."""
    if res is None:
        return welt.aufloesen(situation, "reservierung") if situation else None
    if isinstance(res, str):
        return welt.aufloesen(res, "reservierung")
    basis = welt.reservierung(welt.aufloesen(res["vorher"], "reservierung"))
    frueher = sorted((r for r in welt.reservierungen
                      if r.wohnung_id == basis.wohnung_id and r.aktiv and r.anreise < basis.anreise),
                     key=lambda r: r.anreise, reverse=True)
    n = int(res.get("n", 1))
    if n > len(frueher):
        raise ValueError(f"Keine {n}. Buchung vor {res['vorher']}")
    return frueher[n - 1].id


def letztes_signal(p):
    """Zuletzt vom Läufer eingeliefertes Signal (Tests)."""
    signale = getattr(p, "szenario_signale", [])
    return signale[-1] if signale else None


def _einliefern(p, signal) -> None:
    if not hasattr(p, "szenario_signale"):
        p.szenario_signale = []
    p.szenario_signale.append(signal)
    p.einliefern(signal)


def _paket_index(ereignis: dict) -> int:
    """`nummer` zählt ab 1 (ABDECKUNG `Sxx#n`), `index` ab 0."""
    return int(ereignis["nummer"]) - 1 if "nummer" in ereignis else int(ereignis["index"])


def schritt_zeit(schritt: dict, welt):
    """Zeit des Schritts: `zeit`, sonst aus den Daten (Paket-Ereignis, Verlauf), sonst None."""
    if schritt.get("zeit"):
        return eingang._zeit(schritt["zeit"])
    if isinstance(schritt.get("paket"), dict):
        e = schritt["paket"]
        return eingang._zeit(welt.ereignis(e["situation"], _paket_index(e))["at"])
    if isinstance(schritt.get("verlauf"), dict):
        v = schritt["verlauf"]
        res = reservierung_von(welt, v.get("res"), v["situation"])
        return welt.gespraeche[res][int(v["index"])]["zeit"]
    return None


def schritt_schluessel(schritt: dict, nr: int) -> str:
    if schritt.get("schluessel"):
        return schritt["schluessel"]
    if isinstance(schritt.get("paket"), dict):
        e = schritt["paket"]
        return f"{e['situation']}#{_paket_index(e) + 1}"
    if isinstance(schritt.get("verlauf"), dict):
        v = schritt["verlauf"]
        return f"{v['situation']}/verlauf/{v['index']}"
    return schritt.get("titel") or f"Schritt {nr}"


def ticket_id(text: str, welt) -> str:
    """R11: jedes Segment `Sxx` (auch `Sxx#n`) wird zur Reservierungs-ID der Situation."""
    text = praedikat.einsetzen(text, welt)   # K4: {res:Sxx} usw. auch in Klicks
    teile = []
    for seg in text.split("/"):
        treffer = _SITUATION.match(seg)
        if treffer:
            seg = welt.aufloesen(treffer.group(1), "reservierung") + (treffer.group(2) or "")
        teile.append(seg)
    return "/".join(teile)


def vorgang_mit(p, schluessel: str, wohnung: str | None = None) -> int:
    """K4: Nummer des Vorgangs, der ein Ticket mit diesem Schlüssel hat (ohne `V<n>/`;
    `Sxx` und `{res:Sxx}` werden aufgelöst). Mehrere: der jüngste noch offene, sonst der
    jüngste. Keiner: ValueError. `wohnung` (`Sxx`, T49): nur Vorgänge dieser Wohnung – für
    Schlüssel ohne Reservierung (`handwerker/auftrag#1`), wenn mehrere Situationen laufen."""
    key = ticket_id(schluessel, p.welt)
    wid = p.welt.aufloesen(praedikat.einsetzen(wohnung, p.welt), "wohnung") if wohnung else None
    treffer = sorted((v for v in p.vorgaenge.values()
                      if key in v.tickets and (wid is None or wid in v.wohnung_ids)),
                     key=lambda v: v.id)
    if not treffer:
        raise ValueError(f"Kein Vorgang mit Ticket {key}")
    offen = [v for v in treffer if v.status != "erledigt"]
    return (offen or treffer)[-1].id


def klick_ticket(wert, p) -> str:
    """Ticket-ID eines Klick-Schritts. Formen: `"V21/<schlüssel>"` (fest),
    `"V?/<schlüssel>"` oder `{"vorgang_mit": "<schlüssel>", "wohnung": "Sxx"?}` (Vorgang zur
    Laufzeit gesucht)."""
    wohnung = None
    if isinstance(wert, dict):
        schluessel, wohnung = wert["vorgang_mit"], wert.get("wohnung")
    elif wert.startswith("V?/"):
        schluessel = wert[3:]
    else:
        return ticket_id(wert, p.welt)
    key = ticket_id(schluessel, p.welt)
    return f"V{vorgang_mit(p, key, wohnung)}/{key}"


def vorgang_von(wert, p) -> int | None:
    """`vorgang` eines Schritts: Zahl, `"V?/<schlüssel>"`, `{"vorgang_mit": "<schlüssel>"}`
    oder `{"symptom": "<symptom>", "wohnung": "Sxx"?}`."""
    if isinstance(wert, dict):
        if "vorgang_mit" in wert:
            return vorgang_mit(p, wert["vorgang_mit"], wert.get("wohnung"))
        wid = (p.welt.aufloesen(praedikat.einsetzen(wert["wohnung"], p.welt), "wohnung")
               if wert.get("wohnung") else None)
        treffer = sorted((v for v in p.vorgaenge.values()
                          if (not wert.get("fallart") or v.fallart == wert["fallart"])
                          and (not wert.get("symptom") or v.symptom == wert["symptom"])
                          and (not wert.get("objekt") or v.objekt == wert["objekt"])
                          and (wid is None or wid in v.wohnung_ids)),
                         key=lambda v: v.id)
        if not treffer:
            raise ValueError(f"Kein Vorgang passend zu {wert}")
        offen = [v for v in treffer if v.status != "erledigt"]
        return (offen or treffer)[-1].id
    if isinstance(wert, str) and wert.startswith("V?/"):
        return vorgang_mit(p, wert[3:])
    return wert


def _datum(wert) -> date | None:
    return date.fromisoformat(wert) if wert else None


def _vorlauf(p) -> None:
    """Ruft `vorlauf.vorlauf(p, text=False)`, falls es das Modul schon gibt."""
    try:
        from pipeline import vorlauf
        aufruf = vorlauf.vorlauf
    except (ImportError, AttributeError):
        p.protokoll.schreiben("SZENARIO", "vorlauf nicht verfügbar")
        return
    aufruf(p, text=False)


def _ausfuehren(schritt: dict, p) -> None:
    welt = p.welt
    zeit = schritt_zeit(schritt, welt) or p.uhr.jetzt()

    if schritt.get("uhr"):
        return
    if "pruefe" in schritt:
        pruefe = schritt["pruefe"]
        if not hasattr(p, "pruefpunkte"):
            p.pruefpunkte = {}
        p.pruefpunkte[pruefe["id"]] = praedikat.pruefen(pruefe["ausdruck"], p, welt)
        return
    if schritt.get("vorlauf"):
        _vorlauf(p)
        return
    if "verlauf" in schritt:
        v = schritt["verlauf"]
        s = eingang.aus_verlauf(welt, reservierung_von(welt, v.get("res"), v["situation"]),
                                int(v["index"]), verstanden=schritt.get("verstanden"))
        _einliefern(p, s)
        return
    if "erledigt" in schritt:
        p.erledigt(klick_ticket(schritt["erledigt"], p), schritt.get("text", ""),
                   schritt.get("absender", ""))
        return
    if "freigeben" in schritt:
        p.freigeben(klick_ticket(schritt["freigeben"], p), schritt.get("absender", ""),
                    schritt.get("betrag"))
        return
    if "ablehnen" in schritt:
        p.ablehnen(klick_ticket(schritt["ablehnen"], p), schritt["grund"],
                   schritt.get("absender", ""))
        return
    if "scan" in schritt:
        for s in eingang.scan(REPO / schritt["scan"], schritt["wohnung"], zeit, welt,
                              reservierung=schritt.get("reservierung"),
                              auftrag=schritt.get("auftrag"),
                              aufgenommen_um=schritt.get("aufgenommen_um")):
            _einliefern(p, s)
        return
    if "kalender" in schritt:
        k = schritt["kalender"]
        _einliefern(p, eingang.kalender(zeit, k["art"], wohnung=k.get("wohnung"),
                                      von=_datum(k.get("von")), bis=_datum(k.get("bis")),
                                      reservierung=k.get("reservierung"), welt=welt))
        return
    if "plan" in schritt:
        pl = schritt["plan"]
        _einliefern(p, eingang.plan(zeit, pl["ereignis"], welt=welt, job=pl.get("job"),
                                    res=pl.get("res"), wohnung=pl.get("wohnung")))
        return
    if "transkript" in schritt:
        s = eingang.transkript(REPO / schritt["transkript"], zeit, welt)
        if schritt.get("verstanden") is not None:
            s.vorverstanden = eingang._verstaendnis(schritt["verstanden"], welt, s.wohnung_id)
        _einliefern(p, s)
        return
    if "paket" in schritt:
        ereignis = schritt["paket"]
        s = eingang.aus_paket(welt, ereignis["situation"], _paket_index(ereignis))
        if schritt.get("verstanden") is not None:   # R11: aus_paket kennt `verstanden` nicht
            s.vorverstanden = eingang._verstaendnis(schritt["verstanden"], welt, s.wohnung_id)
        _einliefern(p, s)
        return
    if "mail" in schritt:
        if schritt.get("verstanden") is None:
            raise ValueError("Mail-Schritt braucht `verstanden` (Spec §9, R11, R44)")
        mail = welt.mails[schritt["mail"]]
        text = f"{mail.get('subject', '')}\n{mail.get('body', '')}"
        _einliefern(p, eingang.nachricht(zeit, schritt["als"], mail["from"]["name"], text, welt,
                                       wohnung=schritt.get("wohnung"),
                                       reservierung=schritt.get("reservierung"),
                                       verstanden=schritt["verstanden"], quelle="mail"))
        return
    if "fakt" in schritt:
        bezug = schritt.get("bezug", "")
        if bezug:
            bezug = welt.aufloesen(praedikat.einsetzen(bezug, welt), "wohnung")
        wert = praedikat.einsetzen(str(schritt["wert"]), welt)
        p.fakt(vorgang_von(schritt["vorgang"], p), schritt["fakt"], wert, bezug,
               schritt.get("rolle", "mensch"), schritt.get("absender", ""), schritt.get("gilt_ab"))
        return
    if "text" in schritt and "als" in schritt:
        rolle = schritt["als"]
        sig = eingang.nachricht(zeit, rolle, schritt.get("absender") or rolle.capitalize(),
                                schritt["text"], welt, wohnung=schritt.get("wohnung"),
                                reservierung=schritt.get("reservierung"),
                                vorgang=vorgang_von(schritt.get("vorgang"), p),
                                verstanden=schritt.get("verstanden"),
                                quelle=schritt.get("quelle", "chat"))
        if schritt.get("objekt"):
            sig = dataclasses.replace(sig, objekt=schritt["objekt"])
        _einliefern(p, sig)
        return
    raise ValueError(f"Unbekannte Schritt-Form: {sorted(schritt)}")


def _bedingung(schritt: dict, p) -> tuple[bool, str]:
    """`wenn` muss gelten, `wenn_nicht` darf nicht gelten (Spec §34)."""
    if schritt.get("wenn") is not None:
        ok, grund = praedikat.pruefen(schritt["wenn"], p, p.welt)
        if not ok:
            return False, grund
    if schritt.get("wenn_nicht") is not None:
        ok, grund = praedikat.pruefen(schritt["wenn_nicht"], p, p.welt)
        if ok:
            return False, grund
    return True, ""


def _vergessen_behalten(pipeline) -> None:
    """Szenario-Start: `geheim.vergessen()`, dann die Werte dieser Pipeline wieder merken."""
    geheim.vergessen()
    geheim.registrieren((getattr(pipeline.welt, "geheimnisse", None) or {}).values())
    tresor = getattr(getattr(pipeline, "aw", None), "tresor", None)
    if tresor is not None:
        geheim.registrieren(tresor._werte.values())


def abspielen(sz: dict, pipeline,
              nach_schritt: Callable[[dict, list[Zeile]], None] | None = None) -> None:
    """Je Schritt: vorspulen, Bedingung prüfen, ausführen, `nach_schritt(schritt, neue_zeilen)`."""
    _vergessen_behalten(pipeline)
    if not hasattr(pipeline, "pruefpunkte"):
        pipeline.pruefpunkte = {}
    for nr, schritt in enumerate(sz["schritte"], start=1):
        start = len(pipeline.protokoll.zeilen)
        zeit = schritt_zeit(schritt, pipeline.welt)
        if zeit is not None:
            pipeline.vorspulen(zeit)
        erfuellt, grund = _bedingung(schritt, pipeline)
        if not erfuellt:
            pipeline.protokoll.schreiben(
                "SZENARIO", f"{schritt_schluessel(schritt, nr)} übersprungen: {grund}")
        else:
            if schritt.get("annahme"):   # R50: Annahme, nicht aus dem Paket
                pipeline.protokoll.schreiben(
                    "SZENARIO", "Annahme: " + (schritt.get("titel") or schritt.get("text") or "Schritt"))
            _ausfuehren(schritt, pipeline)
        if nach_schritt is not None:
            nach_schritt(schritt, pipeline.protokoll.zeilen[start:])
