"""Szenario-Läufer (Spec §8, §11, §13; R11, R28, R50).

Ein Szenario ist eine JSON-Datei unter `szenarien/` mit `name`, `beschreibung`, `start`,
`stufe2` und `schritte`. Jeder Schritt hat `zeit`, optional `titel` und genau eine Form:
Nachricht, Scan, Transkript, Kalender, Klick (`erledigt`/`freigeben`/`ablehnen`),
Paket-Ereignis, Mail, Fakt oder nur Uhr. Wohnungen und Reservierungen stehen als
Situationsnummer und werden über die Welt aufgelöst; hier steht keine Situation selbst.

Der Läufer schreibt keine Dateien. Wer Läufe auf dem Paket speichert, schreibt nur nach
`ARBIO_PRIVAT_DIR` (Global Constraints, „Öffentliches Repo“).
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Callable

from pipeline import eingang, kern
from pipeline.einstellungen import REPO
from pipeline.protokoll import Zeile

SZENARIEN = REPO / "szenarien"
_SITUATION = re.compile(r"^(S\d\d)(#.*)?$")


def laden(name: str) -> dict:
    return json.loads((SZENARIEN / f"{name}.json").read_text(encoding="utf-8"))


def pipeline_fuer(sz: dict, welt_name: str, ki=None) -> kern.Pipeline:
    return kern.bauen(welt_name, eingang._zeit(sz["start"]), ki=ki, stufe2=sz.get("stufe2", True))


def ticket_id(text: str, welt) -> str:
    """R11: jedes Segment `Sxx` (auch `Sxx#n`) wird zur Reservierungs-ID der Situation."""
    teile = []
    for seg in text.split("/"):
        treffer = _SITUATION.match(seg)
        if treffer:
            seg = welt.aufloesen(treffer.group(1), "reservierung") + (treffer.group(2) or "")
        teile.append(seg)
    return "/".join(teile)


def _datum(wert) -> date | None:
    return date.fromisoformat(wert) if wert else None


def _ausfuehren(schritt: dict, p) -> None:
    welt, zeit = p.welt, eingang._zeit(schritt["zeit"])

    if schritt.get("uhr"):
        return
    if "erledigt" in schritt:
        p.erledigt(ticket_id(schritt["erledigt"], welt), schritt.get("text", ""),
                   schritt.get("absender", ""))
        return
    if "freigeben" in schritt:
        p.freigeben(ticket_id(schritt["freigeben"], welt), schritt.get("absender", ""),
                    schritt.get("betrag"))
        return
    if "ablehnen" in schritt:
        p.ablehnen(ticket_id(schritt["ablehnen"], welt), schritt["grund"],
                   schritt.get("absender", ""))
        return
    if "scan" in schritt:
        for s in eingang.scan(REPO / schritt["scan"], schritt["wohnung"], zeit, welt,
                              reservierung=schritt.get("reservierung"),
                              auftrag=schritt.get("auftrag"),
                              aufgenommen_um=schritt.get("aufgenommen_um")):
            p.einliefern(s)
        return
    if "kalender" in schritt:
        k = schritt["kalender"]
        p.einliefern(eingang.kalender(zeit, k["art"], wohnung=k.get("wohnung"),
                                      von=_datum(k.get("von")), bis=_datum(k.get("bis")),
                                      reservierung=k.get("reservierung"), welt=welt))
        return
    if "transkript" in schritt:
        s = eingang.transkript(REPO / schritt["transkript"], zeit, welt)
        if schritt.get("verstanden") is not None:
            s.vorverstanden = eingang._verstaendnis(schritt["verstanden"], welt, s.wohnung_id)
        p.einliefern(s)
        return
    if "paket" in schritt:
        ereignis = schritt["paket"]
        s = eingang.aus_paket(welt, ereignis["situation"], ereignis["index"])
        if schritt.get("verstanden") is not None:   # R11: aus_paket kennt `verstanden` nicht
            s.vorverstanden = eingang._verstaendnis(schritt["verstanden"], welt, s.wohnung_id)
        p.einliefern(s)
        return
    if "mail" in schritt:
        if schritt.get("verstanden") is None:
            raise ValueError("Mail-Schritt braucht `verstanden` (Spec §9, R11, R44)")
        mail = welt.mails[schritt["mail"]]
        text = f"{mail.get('subject', '')}\n{mail.get('body', '')}"
        p.einliefern(eingang.nachricht(zeit, schritt["als"], mail["from"]["name"], text, welt,
                                       wohnung=schritt.get("wohnung"),
                                       reservierung=schritt.get("reservierung"),
                                       verstanden=schritt["verstanden"], quelle="mail"))
        return
    if "fakt" in schritt:
        bezug = schritt.get("bezug", "")
        if bezug:
            bezug = welt.aufloesen(bezug, "wohnung")
        p.fakt(schritt["vorgang"], schritt["fakt"], schritt["wert"], bezug,
               schritt.get("rolle", "mensch"), schritt.get("absender", ""), schritt.get("gilt_ab"))
        return
    if "text" in schritt and "als" in schritt:
        rolle = schritt["als"]
        p.einliefern(eingang.nachricht(zeit, rolle, schritt.get("absender") or rolle.capitalize(),
                                       schritt["text"], welt, wohnung=schritt.get("wohnung"),
                                       reservierung=schritt.get("reservierung"),
                                       vorgang=schritt.get("vorgang"),
                                       verstanden=schritt.get("verstanden"),
                                       quelle=schritt.get("quelle", "chat")))
        return
    raise ValueError(f"Unbekannte Schritt-Form: {sorted(schritt)}")


def abspielen(sz: dict, pipeline,
              nach_schritt: Callable[[dict, list[Zeile]], None] | None = None) -> None:
    """Je Schritt: vorspulen, ausführen, `nach_schritt(schritt, neue_zeilen)`."""
    for schritt in sz["schritte"]:
        start = len(pipeline.protokoll.zeilen)
        pipeline.vorspulen(eingang._zeit(schritt["zeit"]))
        if schritt.get("annahme"):   # R50: Annahme, nicht aus dem Paket
            pipeline.protokoll.schreiben(
                "SZENARIO", "Annahme: " + (schritt.get("titel") or schritt.get("text") or "Schritt"))
        _ausfuehren(schritt, pipeline)
        if nach_schritt is not None:
            nach_schritt(schritt, pipeline.protokoll.zeilen[start:])
