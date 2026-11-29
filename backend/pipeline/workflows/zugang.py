"""Workflow „Zugang“ (Spec §23; HOW_WE_WORK §6.3). Ein Vorgang je Zugangspunkt (Objekt).

- Akku/Offline: `objektbetreuung/batterien/<schloss>#r` (vor Ort), Frist = Ankunft der
  nächsten Buchung (ETA aus den Buchungsdaten, sonst Check-in-Zeit) − 2 Std.
- Fehlgeschlagen (Gerät ohne Akkustand, Gast meldet): Ersatzcode nur als Platzhalter
  `{geheim:ersatz:<wohnung>}` und nur, wenn `code_bestaetigt` (R46: Lead oder Mensch) vorliegt;
  sonst `objektbetreuung/aufschliessen#r` (vor Ort) und Nachricht mit ETA.
  Ruft der Gast außerhalb der Schicht an: Rückruf-Ticket an den Gastkontakt dieser Zeit.
- Danach: Gast drin + Schloss geprüft → gelöst; mit Ersatzschlüssel Folgeaufgabe Reinigung.

Workflows lesen keine Uhr (R17): Zeiten kommen nur aus dem Tagebuch und den Buchungsdaten.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from pipeline import regeln, zustaendig
from pipeline.dringlichkeit import frist_fuer
from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket

QUELLE = "Spec §23; HOW_WE_WORK §6.3"
FAKTEN: set[str] = {"defekt", "gefahr", "code_bestaetigt", "zutritt_tor", "zutritt_haus",
                    "gast_meldet_behoben"}

# Wer mit `defekt=nein` das Schloss als geprüft meldet (wie Kern BEHEBT_ROLLEN).
PRUEFT = frozenset({"objektbetreuung", "handwerker", "hausverwaltung", "scan", "mensch",
                    "lead_objektbetreuung"})
VORLAUF_BATTERIE = timedelta(hours=2)
RUFBEREITSCHAFT = timedelta(hours=1)        # spätestens vor Ort zum Aufschließen
RUECKRUF = timedelta(minutes=15)
ANRUF_PRAEFIX = "telefon-"                  # Signal-IDs aus eingang.telefon

TEXTE = {
    "ersatzzugang": {
        "de": "Es tut uns leid, dass das Türschloss nicht reagiert. Ihr Ersatzzugang: "
              "Schlüsselbox, Code {code}. Bitte legen Sie den Schlüssel nach dem Aufenthalt "
              "zurück in die Box.",
        "en": "We are sorry the door lock is not responding. Your backup access: key box, "
              "code {code}. Please put the key back into the box after your stay.",
    },
    # Nachfrage nach dem Code (erneut, nur Platzhalter); `kurz`: Gast bittet um kurze Nachrichten.
    "ersatzzugang_erneut": {
        "de": "Ihr Ersatzzugang: Schlüsselbox, Code {code}. Bitte legen Sie den Schlüssel nach "
              "dem Aufenthalt zurück in die Box.",
        "en": "Your backup access: key box, code {code}. Please put the key back into the box "
              "after your stay.",
    },
    "ersatzzugang_kurz": {
        "de": "Schlüsselbox, Code {code}.",
        "en": "Key box, code {code}.",
    },
    "aufschliessen": {
        "de": "Es tut uns leid, dass das Türschloss nicht reagiert. Jemand von uns kommt und "
              "schließt Ihnen auf, spätestens um {eta} Uhr.",
        "en": "We are sorry the door lock is not responding. Someone from our team will come "
              "and let you in, at the latest by {eta}.",
    },
}


# ---------- Hilfen ----------

def _objekt(v) -> str:
    return v.objekt if v.objekt and v.objekt != "wohnung" else v.wohnung_ids[0]


def _runde_seit(v) -> datetime:
    """Beginn der laufenden Runde: letzter Wechsel `defekt` nein → ja, sonst der erste
    Eintrag (Wächter-Vorgänge sind nach R55 erst nach ihrem ersten Eintrag eröffnet)."""
    beginn = min([v.eroeffnet_um, *(e.gemeldet_um for e in v.tagebuch)])
    vorher, obj = None, _objekt(v)
    for e in sorted((e for e in v.tagebuch if e.fakt == "defekt" and e.bezug == obj),
                    key=lambda e: (e.gemeldet_um, e.nr)):
        if e.wert == "ja" and vorher == "nein":
            beginn = e.gemeldet_um
        vorher = e.wert
    return beginn


def _runde(v) -> list:
    seit = _runde_seit(v)
    return [e for e in v.tagebuch if e.gemeldet_um >= seit]


def _akku_eintraege(v) -> list:
    return sorted((e for e in _runde(v) if e.fakt == "akku_prozent"),
                  key=lambda e: (e.gemeldet_um, e.nr))


def _prozent(e) -> float | None:
    try:
        return float(e.wert)
    except (TypeError, ValueError):
        return None


def _offline(v) -> bool:
    return any(s.get("status") == "offline" for s in (v.faktenblatt or {}).get("schloesser", []))


def _schloss(v, k) -> str:
    akku = [e.bezug for e in _akku_eintraege(v) if e.bezug]   # K5: Meldung ohne Bezug hält das Schloss
    if akku:
        return akku[-1]
    for s in (v.faktenblatt or {}).get("schloesser", []):
        if s.get("id"):
            return s["id"]
    codes = getattr(k, "zugangscodes", None)
    return (getattr(codes, "schloesser", {}) or {}).get(v.wohnung_ids[0], "") if codes else ""


def _akku_problem(v) -> bool:
    """In dieser Runde war der Akku einmal ≤ Schwelle, oder das Schloss ist offline."""
    return _offline(v) or any((p := _prozent(e)) is not None and p <= regeln.AKKU_SCHWELLE
                              for e in _akku_eintraege(v))


def _akku_ok(v) -> bool:
    akku = _akku_eintraege(v)
    letzter = _prozent(akku[-1]) if akku else None
    return letzter is not None and letzter > regeln.AKKU_SCHWELLE and not _offline(v)


def _fehlschlaege(v) -> list:
    """`defekt=ja` am Zugangspunkt, das kein Akkustand ist: Gerät mit Ereignis
    `code_ohne_schloss` (kein Akkustand, kein `akku`/`offline` im selben Signal) oder eine
    Meldung eines Menschen."""
    obj = _objekt(v)
    mit_akku = {e.signal_id for e in v.tagebuch
                if e.fakt == "akku_prozent"
                or (e.fakt == "geraet_ereignis" and e.wert in ("akku", "offline"))}
    return sorted((e for e in _runde(v)
                   if e.fakt == "defekt" and e.wert == "ja" and e.bezug == obj
                   and not (e.rolle == "geraet" and e.signal_id in mit_akku)
                   and e.rolle not in ("system", "gemini")),
                  key=lambda e: (e.gemeldet_um, e.nr))


def _fehl_seit(v) -> datetime | None:
    f = _fehlschlaege(v)
    return f[0].gemeldet_um if f else None


def _res_fuer(v, k, zeit: datetime | None):
    """Buchung des Gastes, der nicht hineinkommt: Gastgeschichte, sonst anwesend zur Zeit."""
    if v.geschichte:
        try:
            return k.kalender.reservierung(v.geschichte)
        except KeyError:
            pass
    if zeit is None:
        return None
    r = k.kalender.anwesend(v.wohnung_ids[0], zeit)
    return r if r is not None else k.kalender.reservierung_am(v.wohnung_ids[0], zeit.date())


def _ankunft(r) -> datetime:
    """Ankunft laut Buchungsdaten: ETA, sonst Check-in-Zeit. ETA vor 06:00 = nach Mitternacht."""
    try:
        uhr = time.fromisoformat(r.eta) if r.eta else time.fromisoformat(r.anreise_zeit)
    except ValueError:
        uhr = time(15, 0)
    tag = r.anreise + timedelta(days=1) if r.eta and uhr < time(6, 0) else r.anreise
    return datetime.combine(tag, uhr, tzinfo=TZ)


def _batterie_frist(v, k) -> datetime | None:
    seit, w = _runde_seit(v), v.wohnung_ids[0]
    kommend = [_ankunft(r) for r in k.kalender.reservierungen()
               if r.wohnung_id == w and getattr(r, "aktiv", True) and _ankunft(r) >= seit]
    return min(kommend) - VORLAUF_BATTERIE if kommend else None


def _code_bestaetigt(v, k) -> bool:
    """R46: nur Lead Objektbetreuung oder Mensch (das Tagebuch filtert die Rolle).
    Gilt auch, wenn die Bestätigung an einem anderen Vorgang der Wohnung steht."""
    w = v.wohnung_ids[0]
    vorgaenge = [v] + [o for o in (k.vorgaenge or {}).values()
                       if o is not v and w in o.wohnung_ids]
    return any(o.wert("code_bestaetigt", f"ersatz:{w}") == "ja" for o in vorgaenge)


def _gast_drin(v, res_id: str | None) -> bool:
    if res_id and v.wert("gast_drin", res_id) == "ja":
        return True
    return any(f == "gast_drin" and wert == "ja" for (f, _), wert in v.stand.items())


def _anruf(v):
    anrufe = [e for e in _fehlschlaege(v) + [e for e in _runde(v) if e.rolle == "gast"]
              if e.signal_id.startswith(ANRUF_PRAEFIX)]
    return max(anrufe, key=lambda e: (e.gemeldet_um, e.nr)) if anrufe else None


def _nachfragen(v) -> int:
    """Gastnachrichten an diesem Vorgang ohne neuen Fakt (Nachfragen): Gasttexte minus
    Gast-Signale mit Tagebucheintrag. Workflows lesen keine Uhr (R17), daher gezählt."""
    mit_fakt = {e.signal_id for e in v.tagebuch if e.rolle == "gast"}
    return max(0, len(v.nachrichten) - len(mit_fakt))


def _erneut(v, res, w, ersatz: str) -> list[SollTicket]:
    """Spec §23, ABDECKUNG S02#8/#9: fragt der Gast nach dem Versand des Ersatzzugangs ohne
    neuen Stand nach, geht die Code-Nachricht erneut raus (nur Platzhalter); mit Merkmal
    `kurz` (z. B. Handy-Akku leer) in der kurzen Form. Die Zahl der Nachfragen beim ersten
    Versand steht im Ticket (`nachfragen`), so zählt nur, was danach kam."""
    t = v.tickets.get(ersatz)
    if t is None or t.status not in ("ausgefuehrt", "erledigt"):
        return []
    basis = int(t.soll.detail("nachfragen") or 0)
    vorlage = "ersatzzugang_kurz" if "kurz" in v.merkmale else "ersatzzugang_erneut"
    out = []
    for n in range(1, _nachfragen(v) - basis + 1):
        key = f"{ersatz}.n{n}"
        alt = v.tickets.get(key)
        if alt is None and _gast_drin(v, res.id):
            break                                # Gast ist drin: kein neuer Code-Versand (z. B. auf „Danke“)
        text = (alt.soll.detail("text") if alt is not None
                else _text(vorlage, res.sprache, code=f"{{geheim:ersatz:{w}}}"))
        out.append(SollTicket(
            schluessel=key, abteilung="gaestekommunikation", aktion="nachricht",
            ergebnis="Gast fragt erneut: Ersatzzugang noch einmal schicken (Code nur als Platzhalter)",
            endgueltig=True, details=(("res", res.id), ("text", text))))
    return out


def _text(vorlage: str, sprache: str, /, **werte) -> str:
    eintrag = TEXTE[vorlage]
    return (eintrag["de"] if sprache == "de" else eintrag["en"]).format(**werte)


# ---------- Soll ----------

def soll(v, k) -> list[SollTicket]:
    r, w, obj = v.runde, v.wohnung_ids[0], _objekt(v)
    out: list[SollTicket] = []
    vorhanden = set(v.tickets)
    stadt = k.welt.wohnung(w).stadt if w in getattr(k.welt, "wohnungen", {}) else ""
    eta_gast = next((wert for (f, _), wert in v.stand.items() if f == "ankunft_eta"), None)

    # 1. Akku / offline: Batterien tauschen (das Schloss sitzt innen: Ersatzschlüssel nötig).
    schloss = _schloss(v, k)
    batterie = f"objektbetreuung/batterien/{schloss}#{r}"
    if _akku_problem(v) or batterie in vorhanden:
        akku = _akku_eintraege(v)
        stand = f", Akku {akku[-1].wert} %" if akku else ", Schloss offline"
        details: tuple[tuple[str, str], ...] = (
            ("schloss", schloss), ("wohnung", w),
            ("ersatzschluessel", "bestätigt" if _code_bestaetigt(v, k) else "unbestätigt"))
        out.append(SollTicket(
            schluessel=batterie, abteilung="objektbetreuung", aktion="auftrag",
            ergebnis=(f"Batterien im Türschloss tauschen{stand}; danach Schloss prüfen und "
                      "`defekt=nein` melden"),
            frist=_batterie_frist(v, k), details=details, nachweis="defekt", vor_ort=True))

    # 2. Fehlgeschlagen: sofort Ersatzzugang (nur bestätigt) oder Aufschließen vor Ort.
    seit = _fehl_seit(v)
    if seit is None:
        return out
    res = _res_fuer(v, k, seit)
    if not any(s.schluessel == batterie for s in out):
        out.append(SollTicket(
            schluessel=f"objektbetreuung/schloss_pruefen#{r}", abteilung="objektbetreuung",
            aktion="auftrag",
            ergebnis="Türschloss prüfen und instand setzen, danach `defekt=nein` melden",
            frist=frist_fuer("dringend", seit, None), details=(("wohnung", w),),
            nachweis="defekt", vor_ort=True))
    if res is None:
        return out

    ersatz = f"gaestekommunikation/ersatzzugang/{res.id}#{r}"
    aufschliessen = f"objektbetreuung/aufschliessen#{r}"
    stand_text = ""
    if _code_bestaetigt(v, k) or ersatz in vorhanden:
        alt = v.tickets.get(ersatz)
        basis = alt.soll.detail("nachfragen") if alt is not None else str(_nachfragen(v))
        out.append(SollTicket(
            schluessel=ersatz, abteilung="gaestekommunikation", aktion="nachricht",
            ergebnis="Gast den bestätigten Ersatzzugang schicken (Code nur als Platzhalter)",
            endgueltig=True,
            details=(("res", res.id),
                     ("text", _text("ersatzzugang", res.sprache, code=f"{{geheim:ersatz:{w}}}")),
                     ("nachfragen", basis or "0"))))
        out += _erneut(v, res, w, ersatz)
        stand_text = "Ersatzzugang ist geschickt"
    if not _code_bestaetigt(v, k) or aufschliessen in vorhanden:
        bis = seit + RUFBEREITSCHAFT
        details = (("res", res.id), ("wohnung", w))
        if eta_gast:
            details += (("gast_eta", eta_gast),)
        out.append(SollTicket(
            schluessel=aufschliessen, abteilung="objektbetreuung", aktion="auftrag",
            ergebnis="Rufbereitschaft: zur Wohnung fahren, dem Gast aufschließen und "
                     "`gast_drin` melden",
            frist=bis, details=details, nachweis="gast_drin", vor_ort=True))
        out.append(SollTicket(
            schluessel=f"gaestekommunikation/info/{res.id}/aufschliessen#{r}",
            abteilung="gaestekommunikation", aktion="nachricht",
            ergebnis="Gast informieren: jemand kommt und schließt auf", endgueltig=True,
            details=(("res", res.id),
                     ("text", _text("aufschliessen", res.sprache, eta=f"{bis:%H:%M}")))))
        stand_text = stand_text or f"Objektbetreuung kommt bis {bis:%H:%M}"

    # 3. Anruf nachts oder am Wochenende: Rückruf durch den Gastkontakt dieser Zeit.
    anruf = _anruf(v)
    if anruf is not None:
        an = zustaendig.gastkontakt(stadt, k.welt, anruf.gemeldet_um)
        rueckruf = next((key for key in vorhanden if "/rueckruf/" in key), None)
        if an == "telefonservice_extern" or rueckruf is not None:
            an = rueckruf.split("/", 1)[0] if rueckruf else an
            out.append(SollTicket(
                schluessel=f"{an}/rueckruf/{res.id}#{r}", abteilung=an, aktion="auftrag",
                ergebnis=f"Gast zurückrufen: kommt nicht in die Wohnung. Stand: {stand_text}. "
                         "Keine Codes am Telefon nennen.",
                frist=anruf.gemeldet_um + RUECKRUF, details=(("res", res.id),),
                nachweis="erledigt"))
    return out


# ---------- Erledigt, Meldungen, Folgen ----------

def _schloss_geprueft(v) -> bool:
    e = v.geltend.get(("defekt", _objekt(v)))
    return e is not None and e.wert == "nein" and e.rolle in PRUEFT


def erledigt(v, k) -> set[str]:
    r = v.runde
    fertig: set[str] = set()
    for key in v.tickets:
        if key.startswith("objektbetreuung/batterien/") and key.endswith(f"#{r}"):
            if _schloss_geprueft(v) or _akku_ok(v):
                fertig.add(key)
    if _schloss_geprueft(v):
        fertig.add(f"objektbetreuung/schloss_pruefen#{r}")
    res = _res_fuer(v, k, _fehl_seit(v)) if _fehl_seit(v) else None
    if _gast_drin(v, res.id if res else None):
        fertig.add(f"objektbetreuung/aufschliessen#{r}")
    for (fakt, bezug), wert in v.stand.items():
        if bezug and ((fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")):
            fertig.add(bezug)
    return fertig


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith(("objektbetreuung/batterien/", "objektbetreuung/schloss_pruefen#")):
        return [Meldung("defekt", "nein", _objekt(v))]
    if schluessel.startswith("objektbetreuung/aufschliessen#"):
        t = v.tickets.get(schluessel)
        res = t.soll.detail("res") if t is not None else ""
        return [Meldung("gast_drin", "ja", res)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def folgeaufgaben(v, k) -> list[tuple[str, str, datetime | None]]:
    """HOW_WE_WORK §6.3: Ersatzschlüssel benutzt → zurück in die Box, Reinigung prüft."""
    if any("/ersatzzugang/" in key for key in v.tickets) and _gast_drin(v, None):
        return [("reinigung", "Ersatzschlüssel zurück in die Box; bei der nächsten Reinigung "
                              "prüfen, ob er da ist", None)]
    return []


def abgeschlossen(v, k) -> bool:
    """Nachweis Zugang (Spec §17.10): Schloss geprüft, und kam ein Gast nicht hinein, ist er drin."""
    schloss_ok = _schloss_geprueft(v) or (not _fehlschlaege(v) and _akku_ok(v))
    if not schloss_ok:
        return False
    if _fehl_seit(v) is None:
        return True
    res = _res_fuer(v, k, _fehl_seit(v))
    return res is None or _gast_drin(v, res.id)
