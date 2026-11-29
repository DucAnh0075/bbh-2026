"""Verlängerung: ein Umzug, zwei Gäste (Spec §25, §24, §31; A6, A7).

Wege (Fakt `weg`, im Tagebuch):
1. `direkt`: die eigene Wohnung ist bis zum Wunschtag frei → Hold, „vorgemerkt“.
2. `vorab_umzug`: blockiert durch noch nicht angereiste Buchungen, für jede gibt es einen
   gleichwertigen Ausweich → Hold dort, Angebot mit Frist; nach dem Ja Umbuchung, dann
   die Verlängerung.
3. `umzug`: Ausweich für die Zusatznächte; `teilweise`: die eigene Wohnung ist nur für einen
   Teil frei (Teil-Ausweich, §31). Beides braucht das Ja des Gastes.
4. `absage`: nichts geht, oder der Lead lehnt den Kredit ab.

Vor der Bestätigung: offener Betrag (`bezahlt < gesamt`) → Freigabe `kredit` (A6); Preis
bei Direktbuchung der laufende Nachtpreis, sonst Fakt `nachtpreis_eur` der Zentralen
Planung (A7). Nach der Bestätigung: `verlaengern`, alte Abreise-Reinigung streichen, neue
anlegen, Codes verlängern, Forderung, Rechnung bzw. Zahlungslink.

Reine Funktionen ohne Uhr (R17): Zeiten kommen aus Tagebuch, Freigaben und Kalender.
Ist die Verlängerung ausgeführt, steht die alte Abreise nur noch im Beleg.
"""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

from pipeline import regeln
from pipeline.automatik import GUIDE_UHRZEIT, GUIDE_VORLAUF
from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket
from pipeline.reinigungsplan import GESTRICHEN

QUELLE = "Spec §25, §24, §31; A6, A7"
FAKTEN = {"anliegen", "frist_genannt", "weg", "verlaengert", "umzug_zustimmung",
          "verlaengerung_zustimmung", "nachtpreis_eur"}

ANGEBOT_FRIST = timedelta(hours=24)              # §24: jetzt + 24 Std.
VOR_ANREISE = timedelta(hours=50)                # §24: Anreise − 48 Std. − 2 Std.
VOR_GUIDE = timedelta(hours=1)                   # §24: Guide-Termin − 1 Std.
VOR_ABREISE = timedelta(hours=2)
AUSGEFUEHRT = ("ausgefuehrt", "erledigt")

VORLAGEN: dict[str, dict[str, str]] = {
    "verlaengerung_vorgemerkt": {
        "de": "Wir haben Ihre Verlängerung bis {datum} vorgemerkt. Die Bestätigung folgt in Kürze.",
        "en": "We have reserved your extension until {datum}. Confirmation will follow shortly.",
    },
    "verlaengerung_bestaetigt": {
        "de": "Ihre Verlängerung ist bestätigt. Neue Abreise: {datum} bis {uhr} Uhr.",
        "en": "Your extension is confirmed. New departure: {datum} by {uhr}.",
    },
    "verlaengerung_angebot": {
        "de": "Eine Verlängerung bis {wunsch} in Ihrer Wohnung ist leider nicht möglich. "
              "Wir können Ihnen {angebot} anbieten. Möchten Sie das? Bitte antworten Sie mit "
              "Ja oder Nein.",
        "en": "Unfortunately an extension until {wunsch} in your apartment is not possible. "
              "We can offer you {angebot}. Would you like that? Please reply yes or no.",
    },
    "verlaengerung_abgesagt": {
        "de": "Eine Verlängerung bis {wunsch} ist leider nicht möglich. Es tut uns leid.",
        "en": "Unfortunately an extension until {wunsch} is not possible. We are sorry.",
    },
    "vorab_umzug": {
        "de": "Für Ihren Aufenthalt vom {von} bis {bis} können wir Ihnen kostenlos {ausweich} "
              "anbieten, gleichwertig oder größer. Sind Sie einverstanden? Bitte antworten Sie "
              "mit Ja oder Nein.",
        "en": "For your stay from {von} to {bis} we can offer you {ausweich} free of charge, "
              "equivalent or larger. Do you agree? Please reply yes or no.",
    },
    "vorab_umgebucht": {
        "de": "Danke! Ihre Buchung ist auf {ausweich} umgebucht. Alle Infos zur Anreise "
              "folgen rechtzeitig.",
        "en": "Thank you! Your booking has been moved to {ausweich}. All arrival details "
              "will follow in time.",
    },
}


def _text(code: str, sprache: str, **werte) -> str:
    eintrag = VORLAGEN[code]
    return (eintrag["de"] if sprache == "de" else eintrag["en"]).format(**werte)


def _tag(d: date) -> str:
    return f"{d:%d.%m.%Y}"


def _um(tag: date, uhr: str) -> datetime:
    return datetime.combine(tag, time.fromisoformat(uhr), tzinfo=TZ)


def _zeit(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        z = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return z.replace(tzinfo=TZ) if z.tzinfo is None else z.astimezone(TZ)


def _zahl(text: str | None) -> float | None:
    try:
        return float(str(text).replace(",", ".").replace("€", "").strip()) if text else None
    except ValueError:
        return None


# ---------- Schlüssel ----------

def _k(art: str, res_id: str, r: int, abteilung: str = "zentrale_planung") -> str:
    return f"{abteilung}/{art}/{res_id}#{r}"


def _info(res_id: str, code: str, r: int) -> str:
    return f"gaestekommunikation/info/{res_id}/{code}#{r}"


def _kredit(res_id: str, r: int) -> str:
    return f"gaesteservice/verlaengerung_freigabe/{res_id}#{r}"


def _status(v, key: str) -> str | None:
    t = v.tickets.get(key)
    return t.status if t is not None else None


# ---------- Lage ----------

def _res(v, k):
    if not v.geschichte:
        return None
    try:
        return k.kalender.reservierung(v.geschichte)
    except KeyError:
        return None


def _anliegen(v) -> dict:
    roh = v.wert("anliegen", "verlaengerung")
    try:
        return json.loads(roh) if roh else {}
    except ValueError:
        return {}


def _alte_abreise(v, res) -> date:
    t = v.tickets.get(_k("verlaengern", res.id, v.runde))
    if t is not None and t.status in AUSGEFUEHRT and t.beleg:
        return date.fromisoformat(t.beleg[:10])
    return res.abreise


def _wunsch(v, alt: date) -> date | None:
    wert = str(_anliegen(v).get("wert") or "").strip()
    try:
        return date.fromisoformat(wert[:10])
    except ValueError:
        pass
    if wert.isdigit() and int(wert) > 0:                 # Zahl der Zusatznächte
        return alt + timedelta(days=int(wert))
    return None


def _gaeste(r) -> int:
    return (r.erwachsene or 0) + (r.kinder or 0)


def _passt(w, r, mindest_plaetze: int = 0) -> bool:
    return (w.plaetze >= max(_gaeste(r), mindest_plaetze) and w.haustiere_max >= (r.haustiere or 0)
            and w.babys_max >= (r.babys or 0))


def _kandidaten(k, eigene: str) -> list:
    welt = k.welt
    stadt = welt.wohnung(eigene).stadt
    haus, anlage = welt.wohnung(eigene).haus, welt.wohnung(eigene).anlage
    liste = [w for wid, w in welt.wohnungen.items() if wid != eigene and w.stadt == stadt]
    return sorted(liste, key=lambda w: (w.haus != haus, w.anlage != anlage, w.plaetze, w.id))


def _blocker(k, res, wohnung: str, von: date, bis: date) -> list:
    return sorted((r for r in k.kalender.reservierungen()
                   if r.aktiv and r.wohnung_id == wohnung and r.id != res.id
                   and r.anreise < bis and r.abreise > von), key=lambda r: (r.anreise, r.id))


def _ausweich_fuer(v, k, b, eigene: str, belegt: set[str]) -> str | None:
    """Ausweich für eine blockierende Buchung: schon umgebucht oder gehalten bleibt; sonst
    gleichwertig (Plätze der eigenen Wohnung), Bedürfnisse der Buchung, frei."""
    r = v.runde
    umb = v.tickets.get(_k("umbuchung", b.id, r))
    if umb is not None and umb.status != "zurueckgezogen":
        return umb.soll.detail("nach")
    if v.wert("umzug_zustimmung", b.id) == "nein":
        return None
    mindest = k.welt.wohnung(eigene).plaetze
    for w in _kandidaten(k, eigene):
        if w.id in belegt or not _passt(w, b, mindest):
            continue
        if k.kalender.frei(w.id, b.anreise, b.abreise, ausser_vorgang=v.id):
            return w.id
    return None


def _plan(v, k) -> dict | None:
    """Weg und Daten der Verlängerung; ohne Buchung oder Wunschtag `None`."""
    res = _res(v, k)
    if res is None:
        return None
    alt = _alte_abreise(v, res)
    wunsch = _wunsch(v, alt)
    if wunsch is None or wunsch <= alt:
        return None
    r = v.runde
    eigene = res.wohnung_id
    plan = {"res": res, "alt": alt, "wunsch": wunsch, "ziel": wunsch, "wohnung": eigene,
            "blocker": [], "ausweich": None}
    kredit = v.tickets.get(_kredit(res.id, r))
    if kredit is not None and kredit.freigabe is None and (
            kredit.status == "blockiert"
            or (kredit.status == "zurueckgezogen" and v.wert("weg") == "absage")):
        return {**plan, "weg": "absage"}                 # Lead hat den Kredit abgelehnt
    verl = v.tickets.get(_k("verlaengern", res.id, r))
    if verl is not None and verl.status in AUSGEFUEHRT:  # bestätigt: der Weg steht
        weg = v.wert("weg") or "direkt"
        plan["ziel"] = date.fromisoformat(verl.soll.detail("abreise"))
        if weg == "vorab_umzug":
            plan["blocker"] = _vorab_aus_tickets(v, k)
        return {**plan, "weg": weg}

    blocker = _blocker(k, res, eigene, alt, wunsch)
    umgebucht = _vorab_aus_tickets(v, k)
    if not blocker and not umgebucht and k.kalender.frei(eigene, alt, wunsch, ausser_vorgang=v.id):
        return {**plan, "weg": "direkt"}
    if v.wert("verlaengerung_zustimmung", res.id) != "nein" or umgebucht:
        paare, belegt = list(umgebucht), {a for _, a in umgebucht}
        for b in blocker:
            a = _ausweich_fuer(v, k, b, eigene, belegt)
            if a is None:
                paare = None
                break
            paare.append((b, a))
            belegt.add(a)
        if paare:
            return {**plan, "weg": "vorab_umzug", "blocker": paare}
    if v.wert("verlaengerung_zustimmung", res.id) == "nein":
        return {**plan, "weg": "absage"}
    for w in _kandidaten(k, eigene):                     # 3. Umzug des Verlängernden
        if _passt(w, res) and k.kalender.frei(w.id, alt, wunsch, ausser_vorgang=v.id):
            return {**plan, "weg": "umzug", "ausweich": w.id}
    tag = wunsch - timedelta(days=1)                     # Teil-Ausweich in der eigenen Wohnung
    while tag > alt:
        if k.kalender.frei(eigene, alt, tag, ausser_vorgang=v.id):
            return {**plan, "weg": "teilweise", "ziel": tag}
        tag -= timedelta(days=1)
    return {**plan, "weg": "absage"}


def _vorab_aus_tickets(v, k) -> list:
    """Schon umgebuchte Buchungen (Umbuchung ausgeführt): sie bleiben Teil des Plans."""
    paare = []
    for key, t in v.tickets.items():
        if (key.startswith("zentrale_planung/umbuchung/") and t.status in AUSGEFUEHRT
                and key.endswith(f"#{v.runde}")):
            paare.append((k.kalender.reservierung(t.soll.detail("res")), t.soll.detail("nach")))
    return paare


def _preis(v, res) -> float | None:
    """A7: Direktbuchung → laufender Nachtpreis, sonst entscheidet die Zentrale Planung."""
    if res.kanal == "direct" and res.nachtpreis:
        return float(res.nachtpreis)
    return _zahl(v.wert("nachtpreis_eur", res.id))


def _gedeckt(freigegeben: float | None, betrag: float | None) -> bool:
    return freigegeben is not None and betrag is not None and freigegeben >= betrag


def _kredit_ok(v, res, betrag: float | None = None) -> bool:
    """Kredit freigegeben, und zwar für den vollen Betrag (R37, Review Focus 10)."""
    t = v.tickets.get(_kredit(res.id, v.runde))
    if t is None or t.freigabe is None or t.status == "wartet_freigabe":
        return False
    return _gedeckt(t.freigabe.betrag, betrag if betrag is not None else t.soll.betrag_eur)


def _basis(v, res) -> datetime:
    """Beginn des Bestätigungsschritts: Eröffnung, Freigabe oder Preis (keine Uhr, R17)."""
    zeiten = [v.eroeffnet_um]
    t = v.tickets.get(_kredit(res.id, v.runde))
    if t is not None and t.freigabe is not None:
        zeiten.append(t.freigabe.zeit)
    if ("nachtpreis_eur", res.id) in v.seit:
        zeiten.append(v.seit[("nachtpreis_eur", res.id)])
    return max(zeiten)


# ---------- Soll ----------

def _nachricht(v, res, code: str, frist=None, eltern=None, **werte) -> SollTicket:
    return SollTicket(schluessel=_info(res.id, code, v.runde), abteilung="gaestekommunikation",
                      aktion="nachricht", ergebnis=f"Gast informieren: {code}", frist=frist,
                      eltern=eltern, endgueltig=True,
                      details=(("res", res.id), ("text", _text(code, res.sprache, **werte))))


def _hold(v, res_id: str, wohnung: str, von: date, bis: date, name: str) -> SollTicket:
    return SollTicket(schluessel=_k("hold", res_id, v.runde), abteilung="zentrale_planung",
                      aktion="hold", ergebnis=f"{name} vom {von:%d.%m.} bis {bis:%d.%m.} blockieren",
                      details=(("wohnung", wohnung), ("von", von.isoformat()),
                               ("bis", bis.isoformat()), ("res", res_id)),
                      nachweis="umbuchung_oder_verlaengerung")


def _vorab(v, k, b, a: str, basis: datetime) -> list[SollTicket]:
    """Vorab-Umzug einer noch nicht angereisten Buchung (§24)."""
    r = v.runde
    name = k.welt.wohnung(a).name
    anreise = _um(b.anreise, b.anreise_zeit)
    guide = datetime.combine(b.anreise - GUIDE_VORLAUF, GUIDE_UHRZEIT, tzinfo=TZ)
    frist = min(basis + ANGEBOT_FRIST, anreise - VOR_ANREISE, guide - VOR_GUIDE)
    angebot = f"gaestekommunikation/vorab_umzug/{b.id}#{r}"
    out = [_hold(v, b.id, a, b.anreise, b.abreise, name),
           SollTicket(schluessel=angebot, abteilung="gaestekommunikation", aktion="angebot",
                      ergebnis=f"Vorab-Umzug nach {name} anbieten", frist=frist, endgueltig=True,
                      details=(("res", b.id), ("text", _text(
                          "vorab_umzug", b.sprache, von=_tag(b.anreise), bis=_tag(b.abreise),
                          ausweich=name))))]
    z = v.wert("umzug_zustimmung", b.id)
    if z is None and v.wert("frist_abgelaufen", angebot) == "ja":
        out.append(SollTicket(
            schluessel=f"gaestekommunikation/nachfassen_umzug/{b.id}#{r}",
            abteilung="gaestekommunikation", aktion="auftrag",
            ergebnis="Gast anrufen und Antwort zum Vorab-Umzug einholen",
            nachweis="umzug_zustimmung"))
    if z != "ja" and _status(v, _k("umbuchung", b.id, r)) not in AUSGEFUEHRT:
        return out
    umb = _k("umbuchung", b.id, r)
    out.append(SollTicket(schluessel=umb, abteilung="zentrale_planung", aktion="umbuchung",
                          ergebnis=f"Buchung nach {name} umbuchen", endgueltig=True,
                          details=(("res", b.id), ("nach", a))))
    if k.zugangscodes is not None and k.zugangscodes.fuer(b.id):
        out.append(SollTicket(schluessel=_k("code_umziehen", b.id, r, "objektbetreuung"),
                              abteilung="objektbetreuung", aktion="code_umziehen",
                              ergebnis=f"Zugangscodes nach {name} umziehen", eltern=umb,
                              endgueltig=True, details=(("res", b.id), ("nach", a))))
    out += _reinigung_umziehen(v, k, b, a, umb)
    out.append(_nachricht(v, b, "vorab_umgebucht", eltern=umb, ausweich=name))
    return out


def _abreise_job(v, k, res_id: str, key: str) -> dict | None:
    t = v.tickets.get(key)
    if t is not None and t.status != "zurueckgezogen":
        return k.reinigungsplan.job(t.soll.detail("job"))
    if k.reinigungsplan is None:
        return None
    eigene = {x.beleg for x in v.tickets.values()
              if x.soll.aktion == "reinigung_anlegen" and x.beleg}   # selbst angelegt
    jobs = [j for j in k.reinigungsplan.alle()
            if j["res"] == res_id and j["id"] not in eigene and j["status"] != GESTRICHEN
            and k.reinigungsplan.ist_abreise(j)]
    if not jobs:
        return None
    return max(jobs, key=lambda j: j["geplant"] or datetime.min.replace(tzinfo=TZ))


def _reinigung_umziehen(v, k, b, a: str, eltern: str) -> list[SollTicket]:
    r = v.runde
    streichen = _k("streichen", b.id, r, "reinigung")
    job = _abreise_job(v, k, b.id, streichen)
    zeit = job["geplant"] if job and job["geplant"] else _um(b.abreise, b.abreise_zeit)
    out = []
    if job is not None:
        out.append(SollTicket(schluessel=streichen, abteilung="reinigung",
                              aktion="reinigung_streichen", ergebnis="Abreise-Reinigung streichen",
                              eltern=eltern, endgueltig=True, details=(("job", job["id"]),)))
    out.append(SollTicket(schluessel=_k("anlegen", b.id, r, "reinigung"), abteilung="reinigung",
                          aktion="reinigung_anlegen",
                          ergebnis=f"Abreise-Reinigung in {k.welt.wohnung(a).name} anlegen",
                          eltern=eltern, endgueltig=True,
                          details=(("wohnung", a), ("zeit", zeit.isoformat()), ("res", b.id),
                                   ("wer", job["wer"] if job else ""))))
    return out


def _bestaetigung(v, k, plan: dict, preis: float, eltern: str | None) -> list[SollTicket]:
    """§25 Punkt 5: Kalender, Reinigung, Codes, Forderung, Rechnung, Nachricht."""
    r = v.runde
    res, alt, ziel = plan["res"], plan["alt"], plan["ziel"]
    naechte = (ziel - alt).days
    betrag = naechte * preis
    out: list[SollTicket] = []
    if plan["weg"] == "umzug":
        a = plan["ausweich"]
        haupt = _k("zusatzbuchung", res.id, r)
        out.append(SollTicket(
            schluessel=haupt, abteilung="zentrale_planung", aktion="auftrag",
            ergebnis=f"Zusatzbuchung in {k.welt.wohnung(a).name} vom {alt:%d.%m.} bis "
                     f"{ziel:%d.%m.} anlegen", eltern=eltern, nachweis="erledigt",
            details=(("res", res.id), ("wohnung", a), ("von", alt.isoformat()),
                     ("bis", ziel.isoformat()))))
    else:
        haupt = _k("verlaengern", res.id, r)
        out.append(SollTicket(schluessel=haupt, abteilung="zentrale_planung", aktion="verlaengern",
                              ergebnis=f"Buchung bis {ziel:%d.%m.} verlängern", eltern=eltern,
                              endgueltig=True,
                              details=(("res", res.id), ("abreise", ziel.isoformat()))))
        streichen = _k("streichen", res.id, r, "reinigung")
        job = _abreise_job(v, k, res.id, streichen)
        if job is not None:
            out.append(SollTicket(schluessel=streichen, abteilung="reinigung",
                                  aktion="reinigung_streichen",
                                  ergebnis=f"Abreise-Reinigung am {alt:%d.%m.} streichen",
                                  eltern=haupt, endgueltig=True, details=(("job", job["id"]),)))
        uhr = job["geplant"].timetz() if job and job["geplant"] else time.fromisoformat(res.abreise_zeit)
        zeit = datetime.combine(ziel, uhr.replace(tzinfo=None), tzinfo=TZ)
        out.append(SollTicket(schluessel=_k("anlegen", res.id, r, "reinigung"),
                              abteilung="reinigung", aktion="reinigung_anlegen",
                              ergebnis=f"Abreise-Reinigung am {ziel:%d.%m.} anlegen", eltern=haupt,
                              endgueltig=True,
                              details=(("wohnung", res.wohnung_id), ("zeit", zeit.isoformat()),
                                       ("res", res.id), ("wer", job["wer"] if job else ""))))
        if k.zugangscodes is not None and k.zugangscodes.fuer(res.id):
            out.append(SollTicket(schluessel=_k("code_verlaengern", res.id, r, "objektbetreuung"),
                                  abteilung="objektbetreuung", aktion="code_verlaengern",
                                  ergebnis=f"Zugangscodes bis {ziel:%d.%m.} verlängern",
                                  eltern=haupt, endgueltig=True,
                                  details=(("res", res.id),
                                           ("bis", _um(ziel, res.abreise_zeit).isoformat()))))
    out.append(SollTicket(schluessel=_k("forderung", res.id, r, "finanzen"), abteilung="finanzen",
                          aktion="buchung", ergebnis=f"Forderung Verlängerung: {naechte} Nächte",
                          eltern=haupt, betrag_eur=betrag, endgueltig=True,
                          details=(("buchungsart", "forderung"), ("res", res.id))))
    if res.rechnung_an:
        out.append(SollTicket(schluessel=_k("rechnung", res.id, r, "gaesteservice"),
                              abteilung="gaesteservice", aktion="auftrag",
                              ergebnis=f"Rechnung über die Verlängerung ({naechte} Nächte) stellen",
                              eltern=haupt, nachweis="erledigt",
                              details=(("res", res.id), ("an", res.rechnung_an),
                                       ("betrag", f"{betrag:g}"))))
    elif res.kanal == "direct":
        out.append(SollTicket(schluessel=_k("zahlungslink", res.id, r, "gaestekommunikation"),
                              abteilung="gaestekommunikation", aktion="zahlungslink",
                              ergebnis="Zahlungslink für die Verlängerung senden", eltern=haupt,
                              betrag_eur=betrag, endgueltig=True,
                              details=(("res", res.id), ("betrag", f"{betrag:g}"))))
    out.append(_nachricht(v, res, "verlaengerung_bestaetigt", eltern=haupt, datum=_tag(ziel),
                          uhr=res.abreise_zeit))
    return out


def soll(v, k) -> list[SollTicket]:
    plan = _plan(v, k)
    if plan is None:
        return []
    r = v.runde
    res, alt, wunsch, weg = plan["res"], plan["alt"], plan["wunsch"], plan["weg"]
    welt = k.welt
    if weg == "absage":
        return [_nachricht(v, res, "verlaengerung_abgesagt", wunsch=_tag(wunsch))]

    out: list[SollTicket] = []
    ziel = plan["ziel"]
    hold_wohnung = plan["ausweich"] if weg == "umzug" else res.wohnung_id
    out.append(_hold(v, res.id, hold_wohnung, alt, ziel, welt.wohnung(hold_wohnung).name))
    preis = _preis(v, res)
    if preis is None:
        out.append(SollTicket(schluessel=_k("preis", res.id, r), abteilung="zentrale_planung",
                              aktion="frage", ergebnis="Nachtpreis der Verlängerung festlegen "
                              "(Kanalbuchung, A7)", details=(("res", res.id),),
                              nachweis="nachtpreis_eur"))
    offen = max(0.0, (res.gesamt or 0.0) - (res.bezahlt or 0.0))
    kredit_betrag = offen + (ziel - alt).days * preis if preis is not None else None
    if offen > 0 and kredit_betrag is not None:          # erst mit bekanntem Preis (R37)
        frist = _zeit(v.wert("frist_genannt"))
        details = (("res", res.id), ("offen", f"{offen:g}"), ("an", "finanzen"))
        alt_t = v.tickets.get(_kredit(res.id, r))
        if (alt_t is not None and alt_t.freigabe is not None
                and not _gedeckt(alt_t.freigabe.betrag, kredit_betrag)):
            # Freigabe deckt nicht den vollen Betrag: neue Version → Nachtrag (R37).
            details += (("gedeckt_eur", f"{alt_t.freigabe.betrag or 0:g}"),)
        out.append(SollTicket(schluessel=_kredit(res.id, r), abteilung="gaesteservice",
                              aktion="kredit", ergebnis="Verlängerung trotz offenem Betrag "
                              "freigeben (Kredit, A6)", frist=frist, betrag_eur=kredit_betrag,
                              details=details))
    naechte = (wunsch - res.anreise).days
    grenze = regeln.LANGZEIT.get(welt.wohnung(res.wohnung_id).land)
    if grenze is not None and naechte > grenze:
        out.append(SollTicket(schluessel=f"objektbetreuung/zusatzvertrag#{r}",
                              abteilung="objektbetreuung", aktion="auftrag",
                              ergebnis=f"Zusatzvertrag für {naechte} Nächte aufsetzen "
                                       f"(über {grenze} Nächte)", nachweis="erledigt",
                              details=(("res", res.id),)))

    if weg in ("direkt", "vorab_umzug"):
        out.append(_nachricht(v, res, "verlaengerung_vorgemerkt", datum=_tag(wunsch)))
    frei = preis is not None and (offen <= 0 or _kredit_ok(v, res, kredit_betrag))
    if not frei:
        return out
    basis = _basis(v, res)
    if weg == "direkt":
        return out + _bestaetigung(v, k, plan, preis, None)
    if weg == "vorab_umzug":
        letzte = None
        alle_ja = True
        for b, a in plan["blocker"]:
            out += _vorab(v, k, b, a, basis)
            umb = _k("umbuchung", b.id, r)
            alle_ja &= any(s.schluessel == umb for s in out)
            letzte = umb
        if alle_ja:
            out += _bestaetigung(v, k, plan, preis, letzte)
        return out
    # umzug / teilweise: der Gast entscheidet
    if weg == "umzug":
        angebot_text = f"{welt.wohnung(plan['ausweich']).name} vom {_tag(alt)} bis {_tag(ziel)}"
    else:
        angebot_text = f"eine Verlängerung bis {_tag(ziel)} in Ihrer Wohnung"
    angebot = f"gaestekommunikation/verlaengerung_angebot/{res.id}#{r}"
    out.append(SollTicket(
        schluessel=angebot, abteilung="gaestekommunikation", aktion="angebot",
        ergebnis="Dem Gast die mögliche Verlängerung anbieten", endgueltig=True,
        frist=min(basis + ANGEBOT_FRIST, _um(alt, res.abreise_zeit) - VOR_ABREISE),
        details=(("res", res.id), ("text", _text("verlaengerung_angebot", res.sprache,
                                                 wunsch=_tag(wunsch), angebot=angebot_text)))))
    if v.wert("verlaengerung_zustimmung", res.id) == "ja":
        out += _bestaetigung(v, k, plan, preis, None)
    return out


# ---------- Erledigt, Meldungen, Folgen ----------

def erledigt(v, k) -> set[str]:
    r = v.runde
    fertig: set[str] = set()
    res = _res(v, k)
    if res is not None:
        if (_status(v, _k("verlaengern", res.id, r)) in AUSGEFUEHRT
                or _status(v, _k("zusatzbuchung", res.id, r)) == "erledigt"):
            fertig.add(_k("hold", res.id, r))
        if _kredit_ok(v, res):
            fertig.add(_kredit(res.id, r))
        if v.wert("nachtpreis_eur", res.id) is not None:
            fertig.add(_k("preis", res.id, r))
        if v.wert("verlaengerung_zustimmung", res.id) is not None:
            fertig.add(f"gaestekommunikation/verlaengerung_angebot/{res.id}#{r}")
    for key, t in v.tickets.items():
        if key.startswith("zentrale_planung/umbuchung/") and t.status in AUSGEFUEHRT:
            fertig.add(_k("hold", t.soll.detail("res"), r))
        if key.startswith("gaestekommunikation/info/") and t.status in AUSGEFUEHRT:
            fertig.add(key)
    for (fakt, bezug), wert in v.stand.items():
        if fakt == "umzug_zustimmung" and bezug and wert:
            fertig |= {f"gaestekommunikation/vorab_umzug/{bezug}#{r}",
                       f"gaestekommunikation/nachfassen_umzug/{bezug}#{r}"}
        if bezug and ((fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")):
            fertig.add(bezug)
    return fertig


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith("zentrale_planung/preis/") and _zahl(text) is not None:
        res_id = schluessel.split("/")[2].split("#")[0]
        return [Meldung("nachtpreis_eur", f"{_zahl(text):g}", res_id)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    """Der Weg steht im Tagebuch (Review Focus 7); `verlaengert`, sobald der Kalender folgt."""
    plan = _plan(v, k)
    if plan is None:
        return []
    out = []
    if v.wert("weg") != plan["weg"]:
        out.append((v.id, Meldung("weg", plan["weg"])))
    res = plan["res"]
    t = v.tickets.get(_k("verlaengern", res.id, v.runde))
    if t is not None and t.status in AUSGEFUEHRT and v.wert("verlaengert", res.id) is None:
        out.append((v.id, Meldung("verlaengert", t.soll.detail("abreise"), res.id)))
    return out


def abgeschlossen(v, k) -> bool:
    res = _res(v, k)
    if res is None:
        return False
    r = v.runde
    if v.wert("weg") == "absage":
        return _status(v, _info(res.id, "verlaengerung_abgesagt", r)) == "erledigt"
    return (v.wert("verlaengert", res.id) is not None
            or _status(v, _k("zusatzbuchung", res.id, r)) == "erledigt")


def liest(v, k) -> set[tuple[str, str]]:
    """Ressourcen, die der Plan liest (§17.9): Belegung aller Wohnungen der Stadt.
    Der Kern muss diese Menge noch in `v.abhaengig` aufnehmen (KERN-BEDARF)."""
    res = _res(v, k)
    if res is None:
        return set()
    stadt = k.welt.wohnung(res.wohnung_id).stadt
    return {("kalender", wid) for wid, w in k.welt.wohnungen.items() if w.stadt == stadt}
