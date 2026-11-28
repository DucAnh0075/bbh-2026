"""Workflow „Informationsweitergabe“ (Spec §20, §21; Task 28).

Ein Signal mit `gilt_fuer = {ebene, id, von, bis, art}` ergibt im Kern einen Vorgang
`information` mit dem Fakt `gilt_fuer` (Bezug `<ebene>:<id>:<art>`, Wert JSON) und dem
Geltungsbereich als `wohnung_ids`. Dieser Workflow macht daraus:

- je betroffener Buchung eine versionierte Gast-Information (§17.5): betroffen ist jede
  aktive Buchung im Bereich, deren Aufenthalt `[von, bis)` schneidet. Das schließt jede
  Anreise ein, deren Guide durch die Änderung falsch würde (die Information ist die
  Korrektur). Frist `von − 2 Std.`, bei begonnener oder bald beginnender Geltung sofort
  (Meldung + 15 Min.). Codes nur als Platzhalter `{geheim:<schlüssel>}`.
- Haus-Wartung oder -Störung: Gäste, die der Haus-Vorgang (Task 17/25) schon informiert,
  und seine Kinder bekommen hier nichts; hier geht es um die Anreisen (Info vor der Anreise).
- je Wissenseintrag zum Thema der Änderung eine Revision `objektbetreuung/wissen/<eintrag>#r`,
  Besitzer = Objektbetreuung der Stadt, Nachweis `wissen_korrigiert`.

Workflows lesen keine Uhr (R17): „jetzt“ ist der Zeitpunkt der Meldung (`v.seit`).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, time, timedelta

from pipeline import geheim
from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket

QUELLE = "Spec §20, §21"
FAKTEN: set[str] = {"gilt_fuer", "wissen_korrigiert"}

VORLAUF = timedelta(hours=2)          # Frist = von − 2 Std. (§20)
SOFORT = timedelta(minutes=15)        # „sofort“ wie die anderen Gast-Informationen
HAUS_ARTEN = frozenset({"wartung", "stoerung"})
# Wissen je Art der Änderung (Tags der Wissensdatenbank). Wartung und Störung sind
# vorübergehend: kein Eintrag wird dafür umgeschrieben (Sperre ist Sache von §22).
THEMA: dict[str, frozenset[str]] = {
    "code_wechsel": frozenset({"access"}),
    "regel": frozenset({"house_rules"}),
}

VORLAGEN: dict[str, dict[str, str]] = {
    "code_wechsel": {
        "de": "Wichtiger Hinweis zu Ihrem Aufenthalt in {wohnung}: {zeitraum} gilt für die "
              "Haustür ein neuer Code: {code}",
        "en": "Important note about your stay at {wohnung}: {zeitraum} the building door has "
              "a new code: {code}",
    },
    "wartung": {
        "de": "Hinweis zu Ihrem Aufenthalt in {wohnung}: Wegen Wartungsarbeiten im Haus kann "
              "es {zeitraum} zu Einschränkungen kommen. Wir bitten um Verständnis.",
        "en": "Note about your stay at {wohnung}: due to maintenance work in the building "
              "there may be restrictions {zeitraum}. Thank you for your understanding.",
    },
    "stoerung": {
        "de": "Hinweis zu Ihrem Aufenthalt in {wohnung}: Es gibt {zeitraum} eine Störung in "
              "der Umgebung. Wir halten Sie auf dem Laufenden.",
        "en": "Note about your stay at {wohnung}: there is a disruption in the area "
              "{zeitraum}. We will keep you updated.",
    },
    "regel": {
        "de": "Hinweis zu Ihrem Aufenthalt in {wohnung}: {zeitraum} gilt eine geänderte "
              "Hausregel. Bei Fragen melden Sie sich gern.",
        "en": "Note about your stay at {wohnung}: {zeitraum} a changed house rule applies. "
              "Feel free to contact us with any questions.",
    },
}


# ---------- Hilfen ----------

def _zeit(wert) -> datetime | None:
    if not wert:
        return None
    try:
        z = datetime.fromisoformat(str(wert))
    except ValueError:
        return None
    return z.replace(tzinfo=TZ) if z.tzinfo is None else z.astimezone(TZ)   # R28


def code_schluessel(gf: dict) -> str:
    """Tresor-Schlüssel des neuen Codes: `haus:<id>:<gueltig_ab>` (Spec §21), den die
    Automatik über `Tresor.gueltig` für den Anreisetag findet."""
    von = _zeit(gf.get("von"))
    ab = von.isoformat() if von else "unbekannt"
    ebene = gf.get("ebene") or ""
    praefix = "haus" if ebene == "haus" else ebene
    return f"{praefix}:{gf.get('id', '')}:{ab}"


_DATUM = re.compile(geheim._DATUM)
_ZIFFERN = re.compile(geheim._ZIFFERN)


def code_ablegen(text: str, gf: dict, tresor) -> str | None:
    """KERN-BEDARF (§20, §21): Eine Mail mit `gilt_fuer.art == code_wechsel` auf Hausebene
    nennt den neuen Code im Klartext. Er geht direkt in den Tresor (nie ins Tagebuch,
    nie an Gemini). Nur eine eindeutige Ziffernfolge (4–8 Stellen, auch mit `#`) zählt;
    Datumsangaben nicht. Gibt den Schlüssel zurück, sonst `None`. Idempotent."""
    if not text or not gf or gf.get("art") != "code_wechsel" or gf.get("ebene") != "haus":
        return None
    if not _zeit(gf.get("von")):
        return None
    rest = _DATUM.sub(" ", text)
    kandidaten = {m.group(0) for m in _ZIFFERN.finditer(rest)}
    if len({k.rstrip("#") for k in kandidaten}) != 1:
        return None
    schluessel = code_schluessel(gf)
    tresor.ablegen(schluessel, sorted(kandidaten, key=len)[-1])
    return schluessel


def geltungen(v) -> list[tuple[str, dict, datetime]]:
    """(Bezug, gilt_fuer, gemeldet) je Geltung des Vorgangs."""
    out = []
    for (fakt, bezug), wert in sorted(v.stand.items()):
        if fakt != "gilt_fuer" or not wert:
            continue
        try:
            gf = json.loads(wert)
        except ValueError:
            continue
        if isinstance(gf, dict):
            out.append((bezug, gf, v.seit.get((fakt, bezug)) or v.eroeffnet_um))
    return out


def _frist(von: datetime | None, gemeldet: datetime) -> datetime:
    sofort = gemeldet + SOFORT
    if von is None:
        return sofort
    return max(von - VORLAUF, sofort)


def _aufenthalt(r) -> tuple[datetime, datetime]:
    return (datetime.combine(r.anreise, time.fromisoformat(r.anreise_zeit), tzinfo=TZ),
            datetime.combine(r.abreise, time.fromisoformat(r.abreise_zeit), tzinfo=TZ))


def betroffene(v, k, gf: dict) -> list:
    """Aktive Buchungen im Geltungsbereich, deren Aufenthalt `[von, bis)` schneidet."""
    von, bis = _zeit(gf.get("von")), _zeit(gf.get("bis"))
    bereich = set(v.wohnung_ids)
    out = []
    for r in k.kalender.reservierungen():
        if not r.aktiv or r.wohnung_id not in bereich:
            continue
        beginn, ende = _aufenthalt(r)
        if (bis is None or beginn < bis) and (von is None or ende > von):
            out.append(r)
    return sorted(out, key=lambda r: (r.anreise, r.id))


def _haus_vorgang(v, k, gf: dict):
    if gf.get("ebene") != "haus" or gf.get("art") not in HAUS_ARTEN:
        return None
    kandidaten = [o for o in k.vorgaenge.values()
                  if o.umfang == "haus" and o.haus_id == gf.get("id") and o.status != "erledigt"]
    verknuepft = [o for o in kandidaten if o.id in v.verknuepft]
    liste = verknuepft or kandidaten
    return min(liste, key=lambda o: o.id) if liste else None


def _vom_haus_informiert(v, k, gf: dict) -> set[str]:
    """Buchungen, die der Haus-Vorgang selbst informiert (Gäste im Haus am Bezugstag)
    oder die als Kind an ihm hängen: hier keine zweite Nachricht."""
    h = _haus_vorgang(v, k, gf)
    if h is None:
        return set()
    from pipeline.workflows import gebaeude

    ids = {r.id for r in gebaeude._gaeste_im_haus(h, k)}
    ids |= {kind.geschichte for kind in gebaeude.kinder(h, k) if kind.geschichte}
    return ids


def _zeitraum(gf: dict, sprache: str) -> str:
    von, bis = _zeit(gf.get("von")), _zeit(gf.get("bis"))
    de = sprache == "de"
    if von and bis:
        if von.date() == bis.date():
            return (f"am {von:%d.%m.} von {von:%H:%M} bis {bis:%H:%M} Uhr" if de
                    else f"on {von:%d.%m.} from {von:%H:%M} to {bis:%H:%M}")
        return (f"vom {von:%d.%m. %H:%M} bis {bis:%d.%m. %H:%M} Uhr" if de
                else f"from {von:%d.%m. %H:%M} to {bis:%d.%m. %H:%M}")
    if von:
        return f"ab {von:%d.%m. %H:%M} Uhr" if de else f"from {von:%d.%m. %H:%M}"
    if bis:
        return f"bis {bis:%d.%m. %H:%M} Uhr" if de else f"until {bis:%d.%m. %H:%M}"
    return "ab sofort" if de else "from now on"


def _text(art: str, sprache: str, **werte) -> str:
    eintrag = VORLAGEN.get(art) or VORLAGEN["stoerung"]
    roh = eintrag["de"] if sprache == "de" else eintrag["en"]
    text = roh.format_map({n: w or "" for n, w in werte.items()})
    return text[:1].upper() + text[1:]


def _stand(gf: dict) -> dict:
    """Mitteilungsstand (§17.5). Ohne die Ebenen-ID: sie ist je Vorgang fest, und
    PMS-Kennungen sähen in Sichten wie Codes aus (geheim_sauber)."""
    return {n: gf.get(n) or "" for n in ("art", "ebene", "von", "bis")}


def _version(stand: dict) -> str:
    return hashlib.sha256(json.dumps(stand, sort_keys=True).encode("utf-8")).hexdigest()[:6]


def _gast_ticket(v, k, r, gf: dict, frist: datetime) -> SollTicket:
    """Gast-Information wie `gast_info.ticket` (R36: Schlüssel mit Version des Stands)."""
    art = gf.get("art") or "stoerung"
    stand = _stand(gf)
    werte = {"wohnung": k.welt.wohnung(r.wohnung_id).name,
             "zeitraum": _zeitraum(gf, r.sprache)}
    if art == "code_wechsel":
        werte["code"] = f"{{geheim:{code_schluessel(gf)}}}"
    schluessel = f"gaestekommunikation/info/{r.id}/{art}#{v.runde}.{_version(stand)}"
    return SollTicket(
        schluessel=schluessel, abteilung="gaestekommunikation", aktion="nachricht",
        ergebnis=f"Gast informieren: {art}", frist=frist, endgueltig=True,
        details=(("res", r.id), ("text", _text(art, r.sprache, **werte)),
                 ("stand", json.dumps(stand, sort_keys=True))))


def _wissen_tickets(v, k, gf: dict, frist: datetime) -> list[SollTicket]:
    themen = THEMA.get(gf.get("art") or "")
    blatt = v.faktenblatt if isinstance(v.faktenblatt, dict) else {}
    if not themen:
        return []
    besitzer = (blatt.get("zustaendige") or {}).get("objektbetreuung") or ""
    von = _zeit(gf.get("von"))
    ab = f"Ab {von:%d.%m.%Y %H:%M}" if von else "Ab sofort"
    if gf.get("art") == "code_wechsel":
        neu = f"{ab} gilt für die Haustür der Code {{geheim:{code_schluessel(gf)}}}."
    else:
        neu = f"{ab} gilt eine geänderte Hausregel."
    out = []
    for e in blatt.get("wissen") or []:
        if not e.get("id") or not themen & set(e.get("tags") or ()):
            continue
        out.append(SollTicket(
            schluessel=f"objektbetreuung/wissen/{e['id']}#{v.runde}",
            abteilung="objektbetreuung", aktion="auftrag",
            ergebnis=f"Wissenseintrag „{e.get('titel') or e['id']}“ überarbeiten "
                     f"({gf.get('art')}) und `wissen_korrigiert` melden",
            frist=frist, nachweis="wissen_korrigiert",
            details=(("an", besitzer), ("eintrag", e["id"]),
                     ("alter_text", e.get("text") or ""),   # schon geschützt (Faktenblatt)
                     ("neuer_text", f"{e.get('text') or ''}\n{neu}".strip()))))
    return out


# ---------- Schnittstelle (R47) ----------

def soll(v, k) -> list[SollTicket]:
    out: dict[str, SollTicket] = {}
    for _, gf, gemeldet in geltungen(v):
        frist = _frist(_zeit(gf.get("von")), gemeldet)
        schon = _vom_haus_informiert(v, k, gf)
        for r in betroffene(v, k, gf):
            if r.id in schon:
                continue
            t = _gast_ticket(v, k, r, gf, frist)
            out.setdefault(t.schluessel, t)
        for t in _wissen_tickets(v, k, gf, frist):
            out.setdefault(t.schluessel, t)
    return list(out.values())


def erledigt(v, k) -> set[str]:
    r = v.runde
    fertig: set[str] = set()
    for (fakt, bezug), wert in v.stand.items():
        if fakt == "wissen_korrigiert" and wert and bezug:
            fertig.add(f"objektbetreuung/wissen/{bezug}#{r}")
        elif bezug and ((fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")):
            fertig.add(bezug)
    # R36: versendete Informationen bleiben erledigt, auch bei neuer Version.
    for key, t in v.tickets.items():
        if key.startswith("gaestekommunikation/info/") and t.status in ("ausgefuehrt", "erledigt"):
            fertig.add(key)
    return fertig


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith("objektbetreuung/wissen/"):
        eintrag = schluessel[len("objektbetreuung/wissen/"):].split("#", 1)[0]
        return [Meldung("wissen_korrigiert", geheim.schutz(text) or "ja", eintrag)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def abgeschlossen(v, k) -> bool:
    """Der Kern schließt erst, wenn jedes Ticket erledigt ist (§20 „der Abschluss verlangt
    alle erledigt“); hier genügt, dass eine Geltung vorliegt."""
    return bool(geltungen(v))
