"""Eingang: baut Signale aus Nachrichten, Klicks, Kalender, Scans und Transkripten (Spec §3.1, §12, §17.11)."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pipeline import praedikat
from pipeline.einstellungen import TZ
from pipeline.modell import Anliegen, Behauptung, Meldung, Problem, Signal, Verstaendnis, Zusage

SCAN_DEFEKT = ("schaden", "schimmel")
SCAN_SAUBER = ("sauberkeit", "fehlt", "sonstiges")
SCAN_UNGESEHEN = "nicht_gesehen"


# ---------- Hilfen ----------

def _zeit(wert: datetime | str | None) -> datetime | None:
    """Zeit normalisiert auf Europe/Berlin (R28)."""
    if wert is None or wert == "":
        return None
    zeit = datetime.fromisoformat(wert) if isinstance(wert, str) else wert
    return zeit.replace(tzinfo=TZ) if zeit.tzinfo is None else zeit.astimezone(TZ)


def _id(quelle: str, *teile) -> str:
    inhalt = json.dumps(teile, ensure_ascii=False, sort_keys=True, default=str)
    return f"{quelle}-{hashlib.sha256(inhalt.encode('utf-8')).hexdigest()[:10]}"


def _aufloesen(welt, kennung: str | None, art: Literal["wohnung", "reservierung"]) -> str | None:
    """Situationsnummer → ID; eine Situation ohne passende ID ergibt `None`."""
    if not kennung:
        return None
    if welt is None:
        return kennung
    ergebnis = welt.aufloesen(kennung, art)
    if ergebnis == kennung and kennung in welt.situationen:
        return None
    return ergebnis


def _wohnung_und_res(welt, wohnung: str | None, reservierung: str | None) -> tuple[str | None, str | None]:
    res_id = _aufloesen(welt, reservierung, "reservierung")
    wohnung_id = _aufloesen(welt, wohnung, "wohnung")
    if wohnung_id is None and res_id is not None and welt is not None:
        try:
            wohnung_id = welt.reservierung(res_id).wohnung_id
        except KeyError:
            pass
    return wohnung_id, res_id


def _meldung(roh, welt) -> Meldung:
    """`[fakt, wert]`, `[fakt, wert, bezug]` oder `[fakt, wert, bezug, gilt_ab_iso]`."""
    fakt, wert = roh[0], str(roh[1])
    bezug = roh[2] if len(roh) > 2 and roh[2] else ""
    if welt is not None:   # K4: Laufzeit-Platzhalter {res:Sxx}/{wohnung:Sxx}/{name:Sxx}
        wert = praedikat.einsetzen(wert, welt)
    if bezug and welt is not None:
        bezug = welt.aufloesen(praedikat.einsetzen(bezug, welt), "wohnung")
    gilt_ab = _zeit(roh[3]) if len(roh) > 3 else None
    return Meldung(str(fakt), str(wert), bezug, gilt_ab)


def _geltung_aufloesen(gf: dict, welt) -> dict:
    """`gilt_fuer.id` als Situationsnummer → Kennung der Ebene (Haus, Anlage, PLZ, Wohnung)
    der ersten Wohnung dieser Situation; alles andere bleibt unverändert."""
    ziel, ebene = gf.get("id"), gf.get("ebene")
    if not ziel or welt is None or ziel not in (getattr(welt, "situationen", None) or {}):
        return gf
    wohnung_id = _aufloesen(welt, ziel, "wohnung")
    if wohnung_id is None:
        return gf
    if ebene == "wohnung":
        return {**gf, "id": wohnung_id}
    if ebene in ("haus", "anlage", "plz"):
        wert = getattr(welt.wohnung(wohnung_id), ebene, None)
        if wert:
            return {**gf, "id": wert}
    return gf


def _verstaendnis(verstanden: dict, welt, wohnung_id: str | None) -> Verstaendnis:
    probleme = [
        Problem(
            fallart=p.get("fallart", "sonstiges"),
            symptom=p.get("symptom"),
            objekt=p.get("objekt") or "wohnung",
            meldungen=tuple(_meldung(m, welt) for m in p.get("meldungen", [])),
        )
        for p in verstanden.get("probleme", [])
    ]
    wohnungen = [_aufloesen(welt, w, "wohnung") for w in verstanden.get("wohnungen", [])]
    if not wohnungen and wohnung_id:
        wohnungen = [wohnung_id]
    zusagen = [Zusage(art=z.get("art", "sonstiges"), wert=str(z.get("wert", "") or ""),
                      faellig=_zeit(z.get("faellig")), abteilung=z.get("abteilung", "") or "")
               for z in verstanden.get("zusagen", [])]
    behauptungen = [Behauptung(quelle=b.get("quelle", ""), gegenstand=b.get("gegenstand", ""),
                               aussage=b.get("aussage", ""), zitat=b.get("zitat", "") or "")
                    for b in verstanden.get("behauptungen", [])]
    anliegen = [Anliegen(art=a.get("art", ""), gegenstand=a.get("gegenstand", "") or "",
                         wert=str(a.get("wert", "") or ""))
                for a in verstanden.get("anliegen", [])]
    gilt_fuer = _geltung_aufloesen(dict(verstanden.get("gilt_fuer") or {}), welt)
    # Nur Zusagen, Behauptungen, Anliegen oder Geltung ohne Fallart: kein eigenes Problem.
    nur_weiteres = (not verstanden.get("fallart") and not probleme and not verstanden.get("meldungen")
                    and bool(zusagen or behauptungen or anliegen or gilt_fuer))
    return Verstaendnis(
        klar=True,
        fallart="kein_vorgang" if nur_weiteres else (verstanden.get("fallart") or "sonstiges"),
        symptom=verstanden.get("symptom"),
        wohnung_ids=[w for w in wohnungen if w],
        meldungen=[_meldung(m, welt) for m in verstanden.get("meldungen", [])],
        merkmale=list(verstanden.get("merkmale", [])),
        sprache=verstanden.get("sprache", "de"),
        probleme=probleme,
        frist_genannt=verstanden.get("frist_genannt"),
        ankunft_eta=verstanden.get("ankunft_eta"),
        zusagen=zusagen,
        behauptungen=behauptungen,
        anliegen=anliegen,
        gilt_fuer=gilt_fuer,
    )


# ---------- Signale ----------

def nachricht(zeit, rolle: str, absender: str, text: str, welt, wohnung: str | None = None,
              reservierung: str | None = None, vorgang: int | None = None,
              verstanden: dict | None = None, quelle: str = "chat") -> Signal:
    """Freitext (Chat, Mail, Voice). `verstanden` aus Szenario-Dateien ersetzt Gemini."""
    zeit = _zeit(zeit)
    wohnung_id, res_id = _wohnung_und_res(welt, wohnung, reservierung)
    return Signal(
        id=_id(quelle, zeit.isoformat(), absender, text),
        zeit=zeit, quelle=quelle, absender=absender, rolle=rolle, text=text,
        wohnung_id=wohnung_id, reservierung_id=res_id, vorgang_id=vorgang,
        vorverstanden=_verstaendnis(verstanden, welt, wohnung_id) if verstanden is not None else None,
    )


def fakt(zeit, vorgang: int, fakt: str, wert: str, rolle: str, absender: str,
         bezug: str = "", gilt_ab=None) -> Signal:
    """Eine Meldung per Klick, ohne Gemini, auch rückwirkend (`gilt_ab`)."""
    zeit = _zeit(zeit)
    meldung = Meldung(fakt, wert, bezug, _zeit(gilt_ab))
    return Signal(
        id=_id("klick", zeit.isoformat(), absender, vorgang, fakt, wert, bezug,
               meldung.gilt_ab.isoformat() if meldung.gilt_ab else None),
        zeit=zeit, quelle="klick", absender=absender, rolle=rolle,
        text=f"{fakt}={wert}" + (f" @{bezug}" if bezug else ""),
        vorgang_id=vorgang,
        vorverstanden=Verstaendnis(klar=True, meldungen=[meldung]),
    )


def kalender(zeit, art: Literal["buchung", "storno"], wohnung: str | None = None,
             von: date | None = None, bis: date | None = None,
             reservierung: str | None = None, welt=None) -> Signal:
    """Belegungsänderung; alles steht in `daten`."""
    zeit = _zeit(zeit)
    wohnung_id, res_id = _wohnung_und_res(welt, wohnung, reservierung)
    daten = {"art": art, "wohnung": wohnung_id, "von": von, "bis": bis, "reservierung": res_id}
    return Signal(
        id=_id("kalender", zeit.isoformat(), "Kalender", daten),
        zeit=zeit, quelle="kalender", absender="Kalender", rolle="kalender",
        wohnung_id=wohnung_id, reservierung_id=res_id, daten=daten,
    )


def scan(datei: Path, wohnung: str, zeit, welt, reservierung: str | None = None,
         auftrag: str | None = None, aufgenommen_um=None) -> list[Signal]:
    """Liest ein `check.json` des Scan-Projekts und übersetzt es ohne Gemini.

    Trägt Buchung (`res_bezug`), Reinigungsauftrag (`auftrag_bezug`) und Aufnahmezeit
    (`aufgenommen_um`, Standard `zeit`), damit der Kern veraltete Scans erkennt (§17.11).
    Unklare oder nicht gesehene Räume landen in `daten["nachscan_raeume"]` und
    `daten["nachscan_punkte"]` eines `nicht_sauber`-Signals, nie in `kein_vorgang`.
    """
    roh = json.loads(Path(datei).read_text(encoding="utf-8"))
    zeit = _zeit(zeit)
    w = _aufloesen(welt, wohnung, "wohnung") or wohnung
    res_id = _aufloesen(welt, reservierung or roh.get("reservierung"), "reservierung")
    auftrag = auftrag or roh.get("auftrag")
    aufgenommen = _zeit(aufgenommen_um or roh.get("aufgenommen_um")) or zeit

    verdict = roh.get("verdict", "")
    issues = roh.get("issues") or []
    bezugsfertig = Meldung("bezugsfertig", "ja" if verdict == "bereit" else "nein", w)

    defekte = [i for i in issues if i.get("kind") in SCAN_DEFEKT]
    sauber = [i for i in issues if i.get("kind") in SCAN_SAUBER]
    raeume = list(dict.fromkeys(i.get("room") or "Wohnung" for i in issues if i.get("kind") == SCAN_UNGESEHEN))
    punkte = [c.get("item", "") for c in roh.get("checks") or [] if c.get("status") == SCAN_UNGESEHEN]
    unklar = verdict == "unklar" or bool(raeume)

    basis_daten = {
        "verdict": verdict,
        "summary": roh.get("summary", ""),
        "rooms_seen": list(roh.get("rooms_seen") or []),
        "issues": issues,
    }

    def bauen(fallart: str, symptom: str | None, meldungen: list[Meldung], text: str,
              daten: dict) -> Signal:
        alle = meldungen + [bezugsfertig]
        return Signal(
            id=_id("scan", zeit.isoformat(), "Scan", w, fallart, text, issues, verdict,
                   res_id, auftrag, aufgenommen.isoformat()),
            zeit=zeit, quelle="scan", absender="Scan", rolle="scan", text=text,
            wohnung_id=w, daten={**basis_daten, **daten},
            vorverstanden=Verstaendnis(klar=True, fallart=fallart, symptom=symptom,
                                       wohnung_ids=[w], meldungen=alle),
            res_bezug=res_id, auftrag_bezug=auftrag, aufgenommen_um=aufgenommen,
        )

    def beschreibung(gruppe: list[dict]) -> str:
        return "; ".join(i.get("description", "") for i in gruppe if i.get("description"))

    signale: list[Signal] = []
    if defekte:
        schimmel = [i for i in defekte if i.get("kind") == "schimmel"]
        meldungen = [Meldung("defekt", "ja", w)]
        if any(i.get("severity") == "hoch" for i in schimmel):
            meldungen.append(Meldung("gefahr", "ja", w))
        signale.append(bauen("defekt", "schimmel" if schimmel else "schaden", meldungen,
                             beschreibung(defekte), {}))
    if sauber or unklar:
        nur_fehlt = bool(sauber) and all(i.get("kind") == "fehlt" for i in sauber)
        meldungen = [Meldung("defekt", "ja", w)] if sauber else []
        text = beschreibung(sauber)
        if unklar and not text:
            text = roh.get("summary") or "Scan unklar: " + ", ".join(raeume or punkte or ["Wohnung"])
        signale.append(bauen("nicht_sauber", "fehlt" if nur_fehlt else "unsauber", meldungen, text,
                             {"nachscan_raeume": raeume, "nachscan_punkte": punkte, "unklar": unklar}))
    if not signale:
        signale.append(bauen("kein_vorgang", None, [], roh.get("summary", ""), {}))
    return signale


def transkript(datei: Path, zeit, welt) -> Signal:
    """Liest `{transkript, sprecher (gast|mitarbeiter), reservierung?, wohnung?, sprache?}`."""
    roh = json.loads(Path(datei).read_text(encoding="utf-8"))
    gast = roh.get("sprecher", "gast") == "gast"
    return nachricht(
        zeit, "gast" if gast else "gaestekommunikation", "Gast" if gast else "Gästekommunikation",
        roh["transkript"], welt, wohnung=roh.get("wohnung"), reservierung=roh.get("reservierung"),
        quelle="voice",
    )


def _paket_absender(welt, by: str | None) -> tuple[str, str]:
    """Rolle und Absender eines Paket-Ereignisses aus `by` und `welt.personen` (kein Paket-Text)."""
    if by == "guest":
        return "gast", "Gast"
    for p in getattr(welt, "personen", None) or ():
        if p.get("name") == by:
            typ = p.get("type") or ""
            desc = (p.get("description") or "").lower()
            if typ == "Cleaner" or (typ == "Team" and "cleaning" in desc):
                return "reinigung", by
            if typ == "Technician":
                return "handwerker", by
            if typ == "Owner":
                return "eigentuemer", by
            return "objektbetreuung", by
    return "objektbetreuung", str(by or "Objektbetreuung")


def aus_paket(welt, situation: str, index: int) -> Signal:
    """Freitext-Signal aus `whatCanStillHappen[index]` einer Situation."""
    ereignis = welt.ereignis(situation, index)
    wohnung, reservierung = situation, situation
    res = (ereignis.get("refs") or {}).get("reservationResourceId")
    if res:   # K5: das Ereignis nennt seine Buchung (z. B. die zweite Buchung der Situation)
        try:
            wohnung, reservierung = welt.reservierung(res).wohnung_id, res
        except KeyError:
            pass
    rolle, absender = _paket_absender(welt, ereignis.get("by"))
    return nachricht(
        ereignis["at"], rolle, absender,
        ereignis.get("text", ""), welt, wohnung=wohnung, reservierung=reservierung,
    )


def aus_verlauf(welt, reservierung_id: str, index: int, verstanden: dict | None = None) -> Signal:
    """Nachricht `index` (ab 0) aus dem Gesprächsverlauf einer Buchung; Zeit, Rolle und
    Absender aus den Daten (Spec §34). `verstanden` aus der Szenario-Datei ersetzt Gemini."""
    n = welt.gespraeche[reservierung_id][index]
    return nachricht(n["zeit"], n["rolle"], n["absender"] or n["rolle"], n["text"], welt,
                     reservierung=reservierung_id, verstanden=verstanden, quelle="chat")


# ---------- Quellen der Fassung 4 (Task 25) ----------

GERAET_EREIGNISSE = ("akku", "offline", "tor", "haustuer", "code_ohne_schloss")
PLAN_EREIGNISSE = ("reinigung_start", "reinigung_fertig", "abreise", "ankunft")


def schloss_wohnung(welt, schloss: str) -> str | None:
    """Wohnung, deren Check-in-Schritte das Schloss nennen (ohne Gemini)."""
    if welt is None:
        return None
    for w in getattr(welt, "wohnungen", {}) or {}:
        for schritt in welt.check_in_schritte(w):
            if (schritt.get("lock") or {}).get("smartLockResourceId") == schloss:
                return w
    return None


def geraet(zeit, ereignis: str, schloss: str, welt=None, prozent: int | None = None,
           res: str | None = None) -> Signal:
    """Gerätemeldung (Schloss, Tor, Haustür). Der Kern macht daraus Probleme ohne Gemini."""
    if ereignis not in GERAET_EREIGNISSE:
        raise ValueError(f"unbekanntes Geräte-Ereignis {ereignis!r}")
    zeit = _zeit(zeit)
    res_id = _aufloesen(welt, res, "reservierung")
    daten = {"ereignis": ereignis, "schloss": schloss, "prozent": prozent, "res": res_id}
    return Signal(
        id=_id("geraet", zeit.isoformat(), schloss, ereignis, prozent, res_id),
        zeit=zeit, quelle="geraet", absender=schloss, rolle="geraet",
        text=f"{ereignis} {schloss}" + (f" {prozent} %" if prozent is not None else ""),
        wohnung_id=schloss_wohnung(welt, schloss), reservierung_id=res_id, daten=daten,
    )


def plan(zeit, ereignis: str, welt=None, job: str | None = None, res: str | None = None,
         wohnung: str | None = None) -> Signal:
    """Ereignis aus Reinigungsplan oder Belegung; der Kern macht daraus Fakten."""
    if ereignis not in PLAN_EREIGNISSE:
        raise ValueError(f"unbekanntes Plan-Ereignis {ereignis!r}")
    zeit = _zeit(zeit)
    wohnung_id, res_id = _wohnung_und_res(welt, wohnung, res)
    daten = {"ereignis": ereignis, "job": job, "res": res_id, "wohnung": wohnung_id}
    return Signal(
        id=_id("plan", zeit.isoformat(), ereignis, job, res_id, wohnung_id),
        zeit=zeit, quelle="plan", absender="Plan", rolle="aussenwelt",
        text=" ".join(str(x) for x in (ereignis, job or "", res_id or "") if x),
        wohnung_id=wohnung_id, reservierung_id=res_id, daten=daten,
    )


def automatik(zeit, res: str) -> Signal:
    """Termin der Automatik: Guide vor der Anreise versenden."""
    zeit = _zeit(zeit)
    return Signal(
        id=f"automatik-{res}-{zeit:%Y%m%d%H%M}", zeit=zeit, quelle="automatik",
        absender="Automatik", rolle="system", text=f"Guide {res}", reservierung_id=res,
        daten={"res": res},
    )


def telefon(zeit, rolle: str, absender: str, text: str, welt, wohnung: str | None = None,
            reservierung: str | None = None, vorgang: int | None = None,
            verstanden: dict | None = None) -> Signal:
    """Anruf (Transkript): wie eine Nachricht mit Quelle `telefon`."""
    return nachricht(zeit, rolle, absender, text, welt, wohnung=wohnung,
                     reservierung=reservierung, vorgang=vorgang, verstanden=verstanden,
                     quelle="telefon")
