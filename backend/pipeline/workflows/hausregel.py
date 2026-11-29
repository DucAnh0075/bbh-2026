"""Workflow „Hausregel“ (Spec §28, A8, A10): Lärm, Haustiere, ehrliche Stellungnahme.

Art `anfrage` (Anliegen `haustier`) oder `verstoss` (Symptom `laerm`, `haustier_verstoss`,
`schaden_gast`, oder ein gemeldeter `schaden`).
- Anfrage: Regel aus `haustiere_max`. Sagt das Inserat etwas anderes (Behauptung `inserat`):
  Inserat-Korrektur (falls kein Wissenskonflikt-Vorgang sie schon führt) und Storno ohne
  Gebühr anbieten; nach Zustimmung `storno_kulanz` (Freigabe Leitung Gästeservice), danach
  `abbuchung_stoppen` bzw. Erstattung und Bestätigung an den Gast.
- Verstoß: Warnung an den Gast mit Ruhezeit und Höchstbelegung, Frist Ruhezeit-Beginn − 2 Std.;
  Eigentümer nur über die Objektbetreuung; Stellungnahme mit Frist aus `frist_genannt` und
  Faktenpaket aus dem Tagebuch samt eigener Fehlauskünfte; Fakt `beschwerde_nr`.
- Schaden: Beweissicherung, Kaution oder (Kaution 0) Schadensmeldung an die Plattform mit
  Frist Abreise + 14 Tage (A10), Kostenträger Gast; Sonderreinigung vor der nächsten Anreise.

Workflows lesen keine Uhr (R17): Zeiten kommen aus Tagebuch und Buchungsdaten.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, time, timedelta

from pipeline.einstellungen import TZ
from pipeline.geheim import schutz
from pipeline.modell import Meldung, SollTicket

QUELLE = "Spec §28, A8, A10"
FAKTEN: set[str] = {"beschwerde_nr", "frist_genannt", "storno_zustimmung", "schaden",
                    "personen_anwesend", "eigentuemer_anfrage",
                    "frist_abgelaufen", "erledigt", "antwort", "ergebnis"}

VERSTOSS_SYMPTOME = frozenset({"laerm", "haustier_verstoss", "schaden_gast"})
# Annahme: ohne Hausregel im Wissen gilt die übliche Nachtruhe 22:00 bis 06:00.
RUHEZEIT_STANDARD = (time(22, 0), time(6, 0))
WARNUNG_VORLAUF = timedelta(hours=2)
STELLUNGNAHME_STANDARD = timedelta(hours=48)   # Annahme, wenn keine Frist genannt ist
FRIST_UHRZEIT = time(12, 0)                    # ISO-Tag ohne Uhrzeit → Mittag
ANGEBOT_FRIST = timedelta(hours=24)
BEWERTUNG_TAGE = 14                            # A10
ARCHIV_TAGE = 365
HAUSREGEL_TAGS = frozenset({"house_rules"})
_ZEITRAUM = re.compile(r"(\d{1,2}):(\d{2})\s*(?:bis|to|-|–)\s*(\d{1,2}):(\d{2})")
SCHADEN_ROLLEN = frozenset({"reinigung", "objektbetreuung", "scan", "hausverwaltung", "mensch",
                            "handwerker", "lead_objektbetreuung"})

GRUND = {"laerm": ("Lärm", "noise"), "haustier_verstoss": ("Haustier", "a pet"),
         "schaden_gast": ("Schaden", "damage")}
TEXTE = {
    "warnung": {
        "de": "Wir haben eine Beschwerde aus dem Haus erhalten ({grund}). Bitte halten Sie die "
              "Hausregeln ein: Ruhezeit {von} bis {bis} Uhr, höchstens {plaetze} Personen in "
              "der Wohnung.{haustier} Bei weiteren "
              "Beschwerden müssen wir weitere Schritte einleiten.",
        "en": "We have received a complaint from the building ({grund}). Please follow the "
              "house rules: quiet hours {von} to {bis}, at most {plaetze} people in the "
              "apartment.{haustier} Further complaints will "
              "lead to further steps.",
    },
    "haustier_verboten": {"de": " Haustiere sind in dieser Wohnung nicht erlaubt.",
                          "en": " Pets are not allowed in this apartment."},
    "haustier_ja": {"de": "Gute Nachricht: Ihr Haustier ist in {wohnung} willkommen.",
                    "en": "Good news: your pet is welcome in {wohnung}."},
    "haustier_nein": {"de": "Leider sind Haustiere in {wohnung} nicht erlaubt.",
                      "en": "Unfortunately pets are not allowed in {wohnung}."},
    "inserat": {"de": " Unser Inserat war an dieser Stelle falsch, das tut uns leid.",
                "en": " Our listing was wrong on this point, we are sorry."},
    "storno_angebot": {
        "de": "Weil unser Inserat falsch war, können Sie Ihre Buchung für {wohnung} kostenlos "
              "stornieren. Möchten Sie das? Bitte antworten Sie mit Ja oder Nein.",
        "en": "Because our listing was wrong, you can cancel your booking for {wohnung} free of "
              "charge. Would you like that? Please reply yes or no.",
    },
    "storno_bestaetigt": {"de": "Ihre Buchung ist kostenlos storniert. Es wird nichts abgebucht.",
                          "en": "Your booking has been cancelled free of charge. Nothing will "
                                "be charged."},
}


# ---------- Hilfen ----------

def _text(code: str, sprache: str, /, **werte) -> str:
    eintrag = TEXTE[code]
    return (eintrag["de"] if sprache == "de" else eintrag["en"]).format(**werte)


def _json(wert: str | None) -> dict:
    try:
        roh = json.loads(wert or "")
    except ValueError:
        return {}
    return roh if isinstance(roh, dict) else {}


def _eintraege(v, fakt: str) -> list:
    return sorted((e for e in v.tagebuch if e.fakt == fakt), key=lambda e: (e.gemeldet_um, e.nr))


def _anliegen(v) -> dict | None:
    wert = v.wert("anliegen", "haustier")
    return _json(wert) if wert else None


def _schaden(v):
    """Erste Schadensmeldung eines Menschen vor Ort (Wert = Beschreibung)."""
    for e in _eintraege(v, "schaden"):
        if e.wert and e.wert != "nein" and e.rolle in SCHADEN_ROLLEN:
            return e
    return None


def art(v) -> str:
    if v.symptom in VERSTOSS_SYMPTOME or _schaden(v) is not None:
        return "verstoss"
    return "anfrage" if _anliegen(v) is not None else "verstoss"


def _beschwerde_zeit(v) -> datetime:
    return v.eroeffnet_um


def _res(v, k, zeit: datetime):
    """Gast der Gastgeschichte, sonst der zur Zeit anwesende, sonst der zuletzt abgereiste."""
    kal = k.kalender
    if v.geschichte:
        try:
            return kal.reservierung(v.geschichte)
        except KeyError:
            pass
    w = v.wohnung_ids[0]
    r = kal.anwesend(w, zeit) or kal.reservierung_am(w, zeit.date())
    if r is not None:
        return r
    vorher = [r for r in kal.reservierungen()
              if r.wohnung_id == w and r.aktiv and r.abreise <= zeit.date()]
    return max(vorher, key=lambda r: r.abreise) if vorher else None


def _uhr(text: str) -> time:
    h, m = text.split(":")
    return time(int(h), int(m))


def _ankunft(r) -> datetime:
    try:
        uhr = _uhr(r.anreise_zeit)
    except (ValueError, AttributeError):
        uhr = time(15, 0)
    return datetime.combine(r.anreise, uhr, tzinfo=TZ)


def _abreise(r) -> datetime:
    try:
        uhr = _uhr(r.abreise_zeit)
    except (ValueError, AttributeError):
        uhr = time(11, 0)
    return datetime.combine(r.abreise, uhr, tzinfo=TZ)


def _hausregeln(v) -> tuple[time, time, str]:
    """Ruhezeit aus einem Hausregel-Eintrag des Faktenblatts (Wohnung → Haus → Anlage → Stadt),
    sonst die Standard-Nachtruhe. Liefert (von, bis, Quelle)."""
    for e in (v.faktenblatt or {}).get("wissen", []):
        if not HAUSREGEL_TAGS & set(e.get("tags") or []):
            continue
        m = _ZEITRAUM.search(e.get("text") or "")
        if m:
            h1, m1, h2, m2 = (int(x) for x in m.groups())
            return time(h1, m1), time(h2, m2), e.get("id") or ""
    return RUHEZEIT_STANDARD[0], RUHEZEIT_STANDARD[1], "regel"


def _frist_genannt(v) -> datetime | None:
    """`frist_genannt` aus Stufe 0: nur ISO-Zeit oder ISO-Tag (dann 12:00);
    alles andere gilt als nicht genannt (kein Textabgleich unter pipeline/)."""
    eintraege = [e for e in _eintraege(v, "frist_genannt") if e.wert]
    if not eintraege:
        return None
    e = eintraege[-1]
    roh = e.wert.strip()
    try:
        z = datetime.fromisoformat(roh)
        if len(roh) <= 10:
            z = datetime.combine(z.date(), FRIST_UHRZEIT)
        return z.replace(tzinfo=TZ) if z.tzinfo is None else z.astimezone(TZ)
    except ValueError:
        return None


def _zahl(wert) -> int | None:
    try:
        return int(str(wert).strip())
    except (TypeError, ValueError):
        return None


def _archiv_nr(v, k) -> int:
    archiv = getattr(k, "archiv", None)
    if archiv is None or not v.symptom:
        return 1
    ab = _beschwerde_zeit(v) - timedelta(days=ARCHIV_TAGE)
    return len(archiv.fruehere(v.wohnung_ids[0], v.symptom, ab)) + 1


def beschwerde_nr(v, k) -> int:
    """Höchste Nummer aus Mail (Fakt) und Archiv (frühere Beschwerden + diese)."""
    aus_fakten = [n for (f, _), w in v.stand.items() if f == "beschwerde_nr"
                  if (n := _zahl(w)) is not None]
    return max(aus_fakten + [_archiv_nr(v, k)])


def _verwandte(v, k) -> list:
    w = v.wohnung_ids[0]
    return [o for o in (k.vorgaenge or {}).values()
            if o is not v and (w in o.wohnung_ids or (v.geschichte and o.geschichte == v.geschichte))]


def _behauptungen(o) -> list[tuple[str, dict]]:
    return [(bezug, _json(wert)) for (f, bezug), wert in o.stand.items()
            if f == "behauptung" and wert]


def _eigene_auskuenfte(v, k) -> list[str]:
    zeilen = []
    for o in sorted(_verwandte(v, k), key=lambda o: o.id):
        if o.fallart != "wissenskonflikt":
            continue
        for gegenstand, b in _behauptungen(o):
            zeilen.append(f"V{o.id}: {gegenstand} „{b.get('zitat', '')}“ ({b.get('quelle', '')})"
                          + (f" – {b['grund']}" if b.get("grund") else ""))
    return [schutz(z) for z in zeilen]


def _fakten(v) -> list[str]:
    """Alle Aussagen mit Quelle aus dem Tagebuch (ohne Klick-Quittungen und Systemfakten)."""
    zeilen = []
    for e in sorted(v.tagebuch, key=lambda e: (e.gemeldet_um, e.nr)):
        if e.rolle in ("system", "gemini") or e.fakt in ("erledigt", "frist_abgelaufen"):
            continue
        zeilen.append(f"{e.gemeldet_um:%d.%m. %H:%M} {e.rolle} ({e.absender}): {e.fakt}={e.wert}")
    return [schutz(z) for z in zeilen]


def _inserat_falsch(v, k) -> tuple[bool, bool]:
    """(Inserat sagt erlaubt, ein Wissenskonflikt-Vorgang führt das schon). Nur im Anfrage-Weg:
    der Vorgang entsteht aus dem Anliegen `haustier`, also gilt jede eigene Inserat-Behauptung
    ihm. Fremde Wissenskonflikt-Vorgänge zählen nur mit dem Gegenstand `haustiere` (Vertrag V8)."""
    def erlaubt(b: dict) -> bool:
        return b.get("quelle") == "inserat" and b.get("aussage") in ("erlaubt", "auf_anfrage")

    def trifft(b: dict, gegenstand: str) -> bool:
        return erlaubt(b) and gegenstand in ("haustiere", "haustier")

    eigen = _anliegen(v) is not None and any(erlaubt(b) for _, b in _behauptungen(v))
    verknuepft = any(trifft(b, g) for o in _verwandte(v, k) if o.fallart == "wissenskonflikt"
                     for g, b in _behauptungen(o))
    return eigen or verknuepft, verknuepft


# ---------- Soll ----------

def _anfrage(v, k) -> list[SollTicket]:
    r, w = v.runde, v.wohnung_ids[0]
    res = _res(v, k, _beschwerde_zeit(v))
    if res is None:
        return []
    wohnung = k.welt.wohnung(w)
    a = _anliegen(v) or {}
    anzahl = max(_zahl(a.get("wert")) or 1, 1)
    erlaubt = wohnung.haustiere_max >= anzahl
    falsch, verknuepft = _inserat_falsch(v, k)
    falsch = falsch and not erlaubt
    regeln = ",".join(e["id"] for e in (v.faktenblatt or {}).get("wissen", [])
                      if HAUSREGEL_TAGS & set(e.get("tags") or []))
    text = _text("haustier_ja" if erlaubt else "haustier_nein", res.sprache, wohnung=wohnung.name)
    if falsch:
        text += _text("inserat", res.sprache)
    out = [SollTicket(
        schluessel=f"gaestekommunikation/info/{res.id}/haustier#{r}",
        abteilung="gaestekommunikation", aktion="nachricht",
        ergebnis=f"Gast antworten: Haustier {'erlaubt' if erlaubt else 'nicht erlaubt'}",
        endgueltig=True,
        details=(("res", res.id), ("text", text), ("haustiere_max", str(wohnung.haustiere_max)),
                 ("hausregeln", regeln)))]
    if not falsch:
        return out
    if not verknuepft:
        out.append(SollTicket(
            schluessel=f"zentrale_planung/inserat_korrektur#{r}", abteilung="zentrale_planung",
            aktion="auftrag",
            ergebnis=f"Inserat korrigieren: Haustiere laut Wohnung nicht erlaubt "
                     f"(maxPetsAllowed {wohnung.haustiere_max})",
            details=(("wohnung", w),), nachweis="erledigt"))
    seit = v.seit.get(("anliegen", "haustier")) or v.eroeffnet_um
    angebot = f"gaestekommunikation/storno_angebot/{res.id}#{r}"
    out.append(SollTicket(
        schluessel=angebot, abteilung="gaestekommunikation", aktion="angebot",
        ergebnis="Dem Gast Storno ohne Gebühr anbieten (Inserat falsch, A8)",
        frist=seit + ANGEBOT_FRIST, endgueltig=True,
        details=(("res", res.id), ("text", _text("storno_angebot", res.sprache,
                                                 wohnung=wohnung.name)))))
    if v.wert("storno_zustimmung", res.id) != "ja":
        return out
    kulanz = f"gaesteservice/storno_kulanz/{res.id}#{r}"
    out.append(SollTicket(
        schluessel=kulanz, abteilung="gaesteservice", aktion="storno_kulanz",
        ergebnis="Buchung ohne Gebühr stornieren (Inserat falsch, A8)", endgueltig=True,
        details=(("res", res.id), ("wohnung", w), ("traeger", "arbio"))))
    if res.bezahlt > 0:
        out.append(SollTicket(
            schluessel=f"gaesteservice/erstattung/{res.id}#{r}", abteilung="gaesteservice",
            aktion="erstattung", ergebnis="Gezahlten Betrag voll erstatten", eltern=kulanz,
            betrag_eur=float(res.bezahlt), details=(("res", res.id), ("traeger", "arbio")),
            nachweis="erledigt"))
    else:
        out.append(SollTicket(
            schluessel=f"finanzen/abbuchung_stoppen/{res.id}#{r}", abteilung="finanzen",
            aktion="abbuchung_stoppen", ergebnis="Geplante Abbuchung stoppen", eltern=kulanz,
            endgueltig=True, details=(("res", res.id),)))
    out.append(SollTicket(
        schluessel=f"gaestekommunikation/info/{res.id}/storno_bestaetigt#{r}",
        abteilung="gaestekommunikation", aktion="nachricht",
        ergebnis="Gast informieren: kostenlos storniert", eltern=kulanz, endgueltig=True,
        details=(("res", res.id), ("text", _text("storno_bestaetigt", res.sprache)))))
    return out


def _verstoss(v, k) -> list[SollTicket]:
    r, w = v.runde, v.wohnung_ids[0]
    zeit = _beschwerde_zeit(v)
    res = _res(v, k, zeit)
    wohnung = k.welt.wohnung(w)
    nr = str(beschwerde_nr(v, k))
    out: list[SollTicket] = []
    von, bis, quelle = _hausregeln(v)
    beginn = datetime.combine(zeit.astimezone(TZ).date(), von, tzinfo=TZ)
    warn_frist = max(zeit, beginn - WARNUNG_VORLAUF)
    massnahmen = []

    # 1. Warnung an den Gast, solange er noch da ist.
    if res is not None and v.symptom in ("laerm", "haustier_verstoss") and _abreise(res) > zeit:
        haustier = (_text("haustier_verboten", res.sprache)
                    if v.symptom == "haustier_verstoss" and wohnung.haustiere_max == 0 else "")
        grund = GRUND[v.symptom][0 if res.sprache == "de" else 1]
        text = _text("warnung", res.sprache, grund=grund, von=f"{von:%H:%M}", bis=f"{bis:%H:%M}",
                     plaetze=wohnung.plaetze, haustier=haustier)
        out.append(SollTicket(
            schluessel=f"gaestekommunikation/info/{res.id}/hausregel_warnung#{r}",
            abteilung="gaestekommunikation", aktion="nachricht",
            ergebnis="Gast verwarnen: Ruhezeit und Höchstbelegung", frist=warn_frist,
            endgueltig=True,
            details=(("res", res.id), ("text", text), ("ruhezeit_quelle", quelle))))
        massnahmen.append(f"Warnung an den Gast bis {warn_frist:%d.%m. %H:%M}")

    # 2. Stellungnahme und Eigentümer (nur über die Objektbetreuung).
    if v.symptom in VERSTOSS_SYMPTOME:
        st_frist = _frist_genannt(v)
        frist_quelle = "genannt" if st_frist else "standard"
        st_frist = st_frist or zeit + STELLUNGNAHME_STANDARD
        out.append(SollTicket(
            schluessel=f"objektbetreuung/stellungnahme#{r}", abteilung="objektbetreuung",
            aktion="auftrag",
            ergebnis=f"Stellungnahme zur Beschwerde Nr. {nr} schreiben, ehrlich, mit allen "
                     "Aussagen und eigenen Fehlauskünften", frist=st_frist,
            details=(("wohnung", w), ("beschwerde_nr", nr), ("frist_quelle", frist_quelle),
                     ("massnahmen", "; ".join(massnahmen)),
                     ("fakten", "\n".join(_fakten(v))),
                     ("eigene_auskuenfte", "\n".join(_eigene_auskuenfte(v, k)))),
            nachweis="erledigt"))
        out.append(SollTicket(
            schluessel=f"objektbetreuung/eigentuemer_info#{r}", abteilung="objektbetreuung",
            aktion="auftrag",
            ergebnis=f"Eigentümer über die Beschwerde Nr. {nr} informieren (nur über die "
                     "Objektbetreuung, keine direkte Nachricht)", frist=st_frist,
            details=(("wohnung", w), ("beschwerde_nr", nr)), nachweis="erledigt"))
        anfrage_roh = v.wert("eigentuemer_anfrage")
        if anfrage_roh:
            try:
                anf_zeit = datetime.fromisoformat(anfrage_roh)
                anf_zeit = anf_zeit.replace(tzinfo=TZ) if anf_zeit.tzinfo is None else anf_zeit.astimezone(TZ)
            except ValueError:
                anf_zeit = zeit
            ant_frist = max(anf_zeit, datetime.combine(anf_zeit.date(), time(18, 0), tzinfo=TZ))
            out.append(SollTicket(
                schluessel=f"objektbetreuung/eigentuemer_antwort#{r}", abteilung="objektbetreuung",
                aktion="auftrag",
                ergebnis=f"Anfrage des Eigentümers zur Beschwerde Nr. {nr} mit Faktenpaket "
                         "beantworten (nur über die Objektbetreuung)", frist=ant_frist,
                details=(("wohnung", w), ("beschwerde_nr", nr),
                         ("fakten", "\n".join(_fakten(v))),
                         ("eigene_auskuenfte", "\n".join(_eigene_auskuenfte(v, k)))),
                nachweis="erledigt"))

    # 3. Schaden danach.
    schaden = _schaden(v)
    if schaden is not None and res is not None:
        out += _schaden_soll(v, k, res, schaden)
    return out


def _schaden_soll(v, k, res, schaden) -> list[SollTicket]:
    r, w = v.runde, v.wohnung_ids[0]
    vorschaeden = [f"{(a.get('geplant') or '')[:10]} {a.get('name', '')}: {a.get('notiz', '')}"
                   for a in (v.faktenblatt or {}).get("auftraege", [])
                   if a.get("art") != "housekeeping" and a.get("notiz")]
    beweis = f"objektbetreuung/beweissicherung#{r}"
    out = [SollTicket(
        schluessel=beweis, abteilung="objektbetreuung", aktion="auftrag",
        ergebnis="Beweise sichern (Fotos oder Scan mit Zeit) und gegen Vorschäden abgrenzen",
        details=(("wohnung", w), ("schaden", schutz(schaden.wert)),
                 ("gemeldet", f"{schaden.gemeldet_um:%d.%m. %H:%M} {schaden.rolle}"),
                 ("vorschaeden", "\n".join(vorschaeden))),
        nachweis="erledigt", vor_ort=True)]
    if res.kaution > 0:
        out.append(SollTicket(
            schluessel=f"finanzen/kaution/{res.id}#{r}", abteilung="finanzen", aktion="auftrag",
            ergebnis="Schaden aus der Kaution einbehalten",
            details=(("res", res.id), ("traeger", "gast"), ("beweise", beweis)),
            nachweis="erledigt"))
    else:
        frist = datetime.combine(res.abreise + timedelta(days=BEWERTUNG_TAGE), time(23, 59),
                                 tzinfo=TZ)
        out.append(SollTicket(
            schluessel=f"gaesteservice/schadensmeldung/{res.id}#{r}", abteilung="gaesteservice",
            aktion="auftrag",
            ergebnis="Schaden bei der Plattform melden (keine Kaution), Kostenträger Gast",
            frist=frist,
            details=(("res", res.id), ("kanal", res.kanal), ("traeger", "gast"),
                     ("beweise", beweis)),
            nachweis="erledigt"))
    kommend = sorted((x for x in k.kalender.reservierungen()
                      if x.wohnung_id == w and x.aktiv and _ankunft(x) > schaden.gemeldet_um),
                     key=_ankunft)
    stadt = k.welt.wohnung(w).stadt
    partner = k.welt.reinigung(stadt) if hasattr(k.welt, "reinigung") else None
    out.append(SollTicket(
        schluessel=f"reinigung/sonderreinigung#{r}", abteilung="reinigung", aktion="auftrag",
        ergebnis="Sonderreinigung nach dem Schaden vor der nächsten Anreise",
        frist=_ankunft(kommend[0]) if kommend else None,
        details=(("wohnung", w), ("an", partner["name"] if partner else "")),
        nachweis="erledigt", vor_ort=True))
    return out


def soll(v, k) -> list[SollTicket]:
    if not v.wohnung_ids:
        return []
    return _anfrage(v, k) if art(v) == "anfrage" else _verstoss(v, k)


# ---------- Erledigt, Meldungen, Folgen ----------

def erledigt(v, k) -> set[str]:
    fertig = {bezug for (f, bezug), wert in v.stand.items()
              if bezug and ((f == "erledigt" and wert == "ja") or (f in ("antwort", "ergebnis") and wert))}
    for (f, bezug), wert in v.stand.items():
        if f == "storno_zustimmung" and bezug and wert:
            fertig.add(f"gaestekommunikation/storno_angebot/{bezug}#{v.runde}")
    return fertig


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    """Fakt `beschwerde_nr` aus dem Archiv und `personen_anwesend` aus der Buchung (Quelle buchung)."""
    if art(v) != "verstoss" or v.symptom not in VERSTOSS_SYMPTOME:
        return []
    out: list[tuple[int, Meldung]] = []
    nr = beschwerde_nr(v, k)
    bekannt = [n for (f, _), w in v.stand.items() if f == "beschwerde_nr"
               if (n := _zahl(w)) is not None]
    if not (bekannt and max(bekannt) >= nr):
        out.append((v.id, Meldung("beschwerde_nr", str(nr), "archiv")))
    if (any(f == "personen_anwesend" for f, _ in v.stand)
            and v.wert("personen_anwesend", "buchung") is None):
        res = _res(v, k, _beschwerde_zeit(v))
        if res is not None:
            out.append((v.id, Meldung("personen_anwesend",
                                      str(res.erwachsene + res.kinder), "buchung")))
    return out


def abgeschlossen(v, k) -> bool:
    if art(v) == "verstoss":
        return True                       # der Kern prüft, dass alle Tickets erledigt sind
    res = _res(v, k, _beschwerde_zeit(v))
    falsch, _ = _inserat_falsch(v, k)
    if res is None or not falsch:
        return True
    angebot = f"gaestekommunikation/storno_angebot/{res.id}#{v.runde}"
    return (v.wert("storno_zustimmung", res.id) is not None
            or v.wert("frist_abgelaufen", angebot) == "ja")
