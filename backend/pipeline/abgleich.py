"""Abgleich Soll gegen Ist (Spec §3.5, §3.7, §17.6–17.8).

Der Workflow liefert das Soll, der Vorgang hält das Ist (`v.tickets`). Der Abgleich
erledigt, zieht zurück (Baum von unten), ändert, legt an und startet wartende Kinder.
Kein Ticket erledigt ein anderes (R10 neu). Ein gescheiterter Rückbau bleibt stehen,
bis ein Mensch ihn klärt (R38). Eine Freigabe deckt genau Version und Betrag (R37).
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import datetime, timedelta

from pipeline import zustaendig
from pipeline.modell import (
    AbteilungsTicket,
    Freigabe,
    SollTicket,
    Vorgang,
    ticket_id,
    tiefe,
)
from pipeline.protokoll import zahlenschutz

ABGESCHLOSSEN = ("erledigt", "zurueckgezogen")
RUECKNEHMBAR = ("buchung", "lagerentnahme", "umbuchung")   # R51
NICHT_AUSGEFUEHRT = ("offen", "wartet_freigabe", "wartet_beruhigung", "blockiert")
ART_JE_AKTION = {"nachricht": "NACHRICHT", "angebot": "NACHRICHT",
                 "buchung": "BUCHUNG", "lagerentnahme": "LAGER"}


def soll_hash(soll: SollTicket) -> str:
    """Fingerabdruck einer Soll-Version (Freigabe gilt für genau diese Version)."""
    text = json.dumps(asdict(soll), sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


class _Lauf:
    """Ein Durchgang: schreibt Zeilen und sammelt die Arten."""

    def __init__(self, v: Vorgang, aw, protokoll, jetzt: datetime, schwelle: float = 0.0,
                 beruhigung_min: int = 0, freigeber: Callable[[str], str] | None = None):
        self.v, self.aw, self.protokoll, self.jetzt = v, aw, protokoll, jetzt
        self.schwelle, self.beruhigung_min = schwelle, beruhigung_min
        self.freigeber = freigeber or (lambda art: "")
        self.arten: list[str] = []

    # --- Hilfen ---------------------------------------------------------

    def zeile(self, t: AbteilungsTicket, art: str, text: str) -> None:
        z = self.protokoll.schreiben(art, f"{t.id}: {text}", self.v.id)
        t.letzte_zeile, t.letzte_art = z.nr, art
        self.arten.append(art)

    def eltern_erfuellt(self, t: AbteilungsTicket) -> bool:
        if t.soll.eltern is None:
            return True
        eltern = self.v.tickets.get(t.soll.eltern)
        if eltern is None:
            return False
        if t.soll.startet == "nach_erledigung":
            return eltern.status == "erledigt"
        return eltern.status in ("ausgefuehrt", "erledigt")

    # --- Starten und Ausführen -----------------------------------------

    def starten(self, t: AbteilungsTicket) -> None:
        s = t.soll
        if not self.eltern_erfuellt(t):
            t.status = "offen"
            return
        art = zustaendig.braucht_freigabe(s, self.schwelle)
        if art is not None and not _gedeckt(t.freigabe, s):
            self.auf_freigabe(t, art)
            return
        d = self.v.dringlichkeit
        if s.teuer and (d is None or d.reparatur != "dringend"):
            t.status = "wartet_beruhigung"
            t.wartet_bis = self.jetzt + timedelta(minutes=self.beruhigung_min)
            self.zeile(t, "WARTET", f"{s.ergebnis} (Beruhigungszeit bis {t.wartet_bis:%H:%M})")
            return
        self.ausfuehren(t)

    def auf_freigabe(self, t: AbteilungsTicket, art: str) -> None:
        t.status = "wartet_freigabe"
        t.wartet_bis = None
        t.freigabe_bei = self.freigeber(art)
        self.zeile(t, "FREIGABE",
                   f"{t.soll.ergebnis}{_betrag_text(t.soll)}, Freigabe durch {t.freigabe_bei}")

    def ausfuehren(self, t: AbteilungsTicket, zusatz: str = "") -> None:
        s = t.soll
        try:
            t.beleg = self.aw.ausfuehren(t, self.jetzt)  # R12
        except ValueError as fehler:
            t.status = "blockiert"
            self.zeile(t, "BLOCKER", f"nicht ausführbar: {fehler}")
            return
        t.status = "erledigt" if s.endgueltig else "ausgefuehrt"
        t.ausgefuehrt_um = self.jetzt
        t.wartet_bis = None
        self.zeile(t, ART_JE_AKTION.get(s.aktion, "NEU"),
                   f"{s.ergebnis}{_betrag_text(s)}{zusatz}")

    def kinder_starten(self) -> None:
        """Schritt 5: wartende Kinder starten, bis sich nichts mehr ändert."""
        while True:
            bereit = [t for t in self.v.tickets.values()
                      if t.status == "offen" and self.eltern_erfuellt(t)]
            if not bereit:
                return
            for t in bereit:
                self.starten(t)

    # --- Schritt 1: Erledigen ------------------------------------------

    def erledigen(self, erledigt: set[str]) -> None:
        for k, t in self.v.tickets.items():
            if t.status != "ausgefuehrt" or _rueckbau_offen(self.v, t):
                continue
            if k in erledigt or t.soll.endgueltig:
                t.status = "erledigt"
                self.zeile(t, "ERLEDIGT", t.soll.ergebnis)

    # --- Schritt 2: Zurückziehen ---------------------------------------

    def zurueckziehen(self, im_soll: dict[str, SollTicket]) -> None:
        alt = {k: t.soll for k, t in self.v.tickets.items()}
        reihe = list(self.v.tickets)
        kandidaten = [t for k, t in self.v.tickets.items()
                      if t.status not in ABGESCHLOSSEN and not _gewollt(t, im_soll)
                      and not _rueckbau_offen(self.v, t)]
        kandidaten.sort(key=lambda t: (
            -tiefe(t.soll.schluessel, alt),
            -(t.ausgefuehrt_um.timestamp() if t.ausgefuehrt_um else float("-inf")),
            -reihe.index(t.soll.schluessel)))
        for t in kandidaten:
            if t.rueckbau == "gescheitert":          # geklärt (sonst oben übersprungen)
                wert = _geklaert(self.v, t)
                t.rueckbau = "erledigt"
                if wert == "erledigt":
                    t.status = "erledigt"
                    self.zeile(t, "ERLEDIGT", "Rückbau geklärt")
                else:
                    t.status = "zurueckgezogen"
                    self.zeile(t, "ZURÜCK", "Rückbau geklärt")
            elif t.status in NICHT_AUSGEFUEHRT:
                t.status = "zurueckgezogen"
                t.wartet_bis = None
                self.zeile(t, "ZURÜCK", t.soll.ergebnis)
                self.endgueltige_kinder_zurueck(t, im_soll, alt, reihe)
            elif self.gegenzug(t):
                self.endgueltige_kinder_zurueck(t, im_soll, alt, reihe)

    def gegenzug(self, t: AbteilungsTicket) -> bool:
        """Gegenzug in der Außenwelt. Scheitert er, bleibt der Status (R38)."""
        erg = self.aw.gegenzug(t, self.jetzt)
        if erg.ok:
            t.status = "zurueckgezogen"
            t.rueckbau = "erledigt"
            self.zeile(t, "GEGENZUG", erg.text)
            return True
        t.rueckbau = "gescheitert"
        self.zeile(t, "BLOCKER", f"Rückbau nicht möglich: {erg.text}")
        return False

    def endgueltige_kinder_zurueck(self, eltern: AbteilungsTicket,
                                   im_soll: dict[str, SollTicket], alt: dict[str, SollTicket],
                                   reihe: list[str]) -> None:
        """R51: Ist das Eltern-Ticket erfolgreich zurückgezogen, werden seine erledigten
        Kinder mit festem Beleg (Buchung, Lagerentnahme, Umbuchung), die nicht mehr im
        Soll stehen, mit Gegenzug zurückgenommen. Nachrichten nie. Ein erledigtes
        Eltern-Ticket kommt hier nie an, seine Kinder bleiben also unberührt."""
        kinder = [k for k in self.v.tickets.values()
                  if k.soll.eltern == eltern.soll.schluessel and k.status == "erledigt"
                  and k.soll.aktion in RUECKNEHMBAR and k.rueckbau != "gescheitert"
                  and not _gewollt(k, im_soll)]
        kinder.sort(key=lambda k: (
            -tiefe(k.soll.schluessel, alt),
            -(k.ausgefuehrt_um.timestamp() if k.ausgefuehrt_um else float("-inf")),
            -reihe.index(k.soll.schluessel)))
        for k in kinder:
            if self.gegenzug(k):
                self.endgueltige_kinder_zurueck(k, im_soll, alt, reihe)

    # --- Schritt 3: Ändern ---------------------------------------------

    def aendern(self, im_soll: dict[str, SollTicket]) -> None:
        for k, t in list(self.v.tickets.items()):
            neu = im_soll.get(k)
            if (neu is None or neu == t.soll or t.status in ABGESCHLOSSEN
                    or _rueckbau_offen(self.v, t) or self.nachtrag_davor(t)):
                continue
            alt = t.soll
            art = zustaendig.braucht_freigabe(neu, self.schwelle)
            gedeckt = art is None or _gedeckt(t.freigabe, neu)
            offen = self.offener_nachtrag(t)
            if t.status == "ausgefuehrt":
                if not gedeckt:
                    self.nachtrag(t, neu, art, offen)
                    continue
                if offen is not None:                 # wieder gedeckt: Nachtrag entfällt
                    alt = _ursprung(t, offen)
                    offen.status = "zurueckgezogen"
                    self.zeile(offen, "ZURÜCK", "Nachtrag entfällt")
                t.soll = neu
                beleg = self.aw.aendern(t, alt, self.jetzt)
                if beleg != "ok":                      # R12
                    t.beleg = beleg
                self.zeile(t, "GEÄNDERT", _unterschiede(alt, neu))
                continue
            t.soll = neu
            if t.status in ("wartet_beruhigung", "wartet_freigabe") and not gedeckt:
                if t.status == "wartet_beruhigung":
                    self.auf_freigabe(t, art)
                    continue
                t.freigabe_bei = self.freigeber(art)
            self.zeile(t, "GEÄNDERT", _unterschiede(alt, neu))

    def offener_nachtrag(self, t: AbteilungsTicket) -> AbteilungsTicket | None:
        return next((n for n in self.v.tickets.values()
                     if n.soll.detail("nachtrag_zu") == t.soll.schluessel
                     and n.status == "wartet_freigabe"), None)

    def nachtrag_davor(self, t: AbteilungsTicket) -> bool:
        """Wartet ein Vorfahr auf die Freigabe eines Nachtrags, warten auch die Kinder."""
        gesehen = {t.soll.schluessel}
        eltern = t.soll.eltern
        while eltern is not None and eltern not in gesehen and eltern in self.v.tickets:
            gesehen.add(eltern)
            e = self.v.tickets[eltern]
            if self.offener_nachtrag(e) is not None:
                return True
            eltern = e.soll.eltern
        return False

    def nachtrag(self, t: AbteilungsTicket, neu: SollTicket, art: str,
                 offen: AbteilungsTicket | None) -> None:
        """R37: ausgeführt, neue Version nicht gedeckt → Kind wartet auf Freigabe.

        Schlüssel des Nachtrags: `<Schlüssel des Eltern-Tickets>/nachtrag#<n>`,
        z. B. `handwerker/auftrag#1/nachtrag#1` (enthält also zwei `#`); `n` zählt die
        Nachträge dieses Eltern-Tickets ab 1.
        """
        ursprung = _ursprung(t, offen) if offen is not None else t.soll
        deckung = (t.freigabe.betrag if t.freigabe is not None and t.freigabe.betrag is not None
                   else ursprung.betrag_eur or 0.0)
        differenz = (neu.betrag_eur or 0.0) - deckung
        t.soll = neu
        if offen is not None:
            vorher = offen.soll
            offen.soll = replace(vorher, betrag_eur=differenz, frist=neu.frist,
                                 ergebnis=f"Nachtrag: {neu.ergebnis}")
            offen.freigabe_bei = self.freigeber(art)
            self.zeile(offen, "GEÄNDERT", _unterschiede(vorher, offen.soll))
            return
        n_nr = 1 + sum(1 for x in self.v.tickets.values()
                       if x.soll.detail("nachtrag_zu") == t.soll.schluessel)
        schluessel = f"{t.soll.schluessel}/nachtrag#{n_nr}"
        soll = SollTicket(
            schluessel=schluessel, abteilung=neu.abteilung, aktion=neu.aktion,
            ergebnis=f"Nachtrag: {neu.ergebnis}", frist=neu.frist, eltern=t.soll.schluessel,
            betrag_eur=differenz, betrag_offen=neu.betrag_offen,
            details=neu.details + (("nachtrag_zu", t.soll.schluessel),
                                   ("alt_betrag", _zahl_text(ursprung.betrag_eur)),
                                   ("alt_ergebnis", ursprung.ergebnis)))
        n = AbteilungsTicket(ticket_id(self.v.id, schluessel), self.v.id, soll)
        self.v.tickets[schluessel] = n
        self.auf_freigabe(n, art)

    # --- Schritt 4: Anlegen --------------------------------------------

    def anlegen(self, soll: list[SollTicket]) -> None:
        karte = {s.schluessel: s for s in soll}
        reihe = sorted(range(len(soll)), key=lambda i: (tiefe(soll[i].schluessel, karte), i))
        for i in reihe:
            s = soll[i]
            t = self.v.tickets.get(s.schluessel)
            if t is not None and t.status != "zurueckgezogen":
                continue
            if t is None:
                t = AbteilungsTicket(ticket_id(self.v.id, s.schluessel), self.v.id, s)
                self.v.tickets[s.schluessel] = t
            else:                                      # frischer Status, eigener Teil bleibt
                t.soll, t.status, t.beleg = s, "offen", None
                t.freigabe_bei = t.wartet_bis = t.ausgefuehrt_um = t.freigabe = None
                t.rueckbau = "keiner"
            self.starten(t)


# --- Öffentliche Schnittstelle ------------------------------------------


def abgleichen(v: Vorgang, soll: list[SollTicket], erledigt: set[str], aw, protokoll,
               jetzt: datetime, schwelle: float, beruhigung_min: int,
               freigeber: Callable[[str], str]) -> list[str]:
    """Gleicht das Soll gegen die Tickets des Vorgangs ab; liefert die Protokoll-Arten."""
    lauf = _Lauf(v, aw, protokoll, jetzt, schwelle, beruhigung_min, freigeber)
    im_soll = {s.schluessel: s for s in soll}
    lauf.erledigen(set(erledigt))
    lauf.zurueckziehen(im_soll)
    lauf.aendern(im_soll)
    lauf.anlegen(soll)
    lauf.kinder_starten()
    return lauf.arten


def beruhigung_pruefen(v: Vorgang, aw, protokoll, jetzt: datetime, *, schwelle: float,
                       beruhigung_min: int, freigeber: Callable[[str], str]) -> list[str]:
    """Abgelaufene Beruhigungszeiten: ausführen, dann wartende Kinder starten (R5)."""
    lauf = _Lauf(v, aw, protokoll, jetzt, schwelle, beruhigung_min, freigeber)
    for t in list(v.tickets.values()):
        if t.status == "wartet_beruhigung" and t.wartet_bis is not None and t.wartet_bis <= jetzt:
            lauf.ausfuehren(t)
    lauf.kinder_starten()
    return lauf.arten


def _finden(v: Vorgang, schluessel: str) -> AbteilungsTicket | None:
    """Nimmt den Schlüssel oder die Ticket-ID (`V<n>/…`)."""
    t = v.tickets.get(schluessel)
    if t is None:
        t = next((x for x in v.tickets.values() if x.id == schluessel), None)
    return t


def freigeben(v: Vorgang, schluessel: str, aw, protokoll, jetzt: datetime, *, schwelle: float,
              beruhigung_min: int, freigeber: Callable[[str], str],
              betrag: float | None = None, von: str = "") -> list[str]:
    """Freigabe aus `wartet_freigabe` (R5, R37): speichert die Freigabe für genau diese
    Version und führt aus. Ein Nachtrag überträgt die Änderung auf sein Eltern-Ticket."""
    t = _finden(v, schluessel)
    if t is None or t.status != "wartet_freigabe":
        return []
    lauf = _Lauf(v, aw, protokoll, jetzt, schwelle, beruhigung_min, freigeber)
    s = t.soll
    wer = von or t.freigabe_bei or ""
    t.freigabe = Freigabe(t.id, soll_hash(s), betrag if betrag is not None else s.betrag_eur,
                          umfang=s.ergebnis, von=wer, zeit=jetzt)
    if s.detail("nachtrag_zu"):
        _nachtrag_uebertragen(lauf, t, betrag, wer)
    else:
        lauf.ausfuehren(t, f" (freigegeben von {wer})" if wer else "")
    lauf.kinder_starten()
    return lauf.arten


def _nachtrag_uebertragen(lauf: _Lauf, n: AbteilungsTicket, betrag: float | None,
                          wer: str) -> None:
    eltern = lauf.v.tickets[n.soll.detail("nachtrag_zu")]
    alt = _ursprung(eltern, n)
    n.status = "erledigt"
    n.ausgefuehrt_um = lauf.jetzt
    lauf.zeile(n, "ERLEDIGT", f"{n.soll.ergebnis}{_betrag_text(n.soll)} freigegeben"
                              + (f" von {wer}" if wer else ""))
    beleg = lauf.aw.aendern(eltern, alt, lauf.jetzt)
    if beleg != "ok":                                  # R12
        eltern.beleg = beleg
    if betrag is None:
        gedeckt = eltern.soll.betrag_eur
    else:
        vorher = (eltern.freigabe.betrag if eltern.freigabe is not None
                  and eltern.freigabe.betrag is not None else alt.betrag_eur or 0.0)
        gedeckt = vorher + betrag
    eltern.freigabe = Freigabe(eltern.id, soll_hash(eltern.soll), gedeckt,
                               umfang=eltern.soll.ergebnis, von=wer, zeit=lauf.jetzt)
    lauf.zeile(eltern, "GEÄNDERT", _unterschiede(alt, eltern.soll))


def ablehnen(v: Vorgang, schluessel: str, grund: str, protokoll) -> list[str]:
    """Abgelehnte Freigabe: Ticket `blockiert`, `BLOCKER` mit dem Grund."""
    t = _finden(v, schluessel)
    if t is None or t.status != "wartet_freigabe":
        return []
    t.status = "blockiert"
    z = protokoll.schreiben("BLOCKER", f"{t.id}: Freigabe abgelehnt: {grund}", v.id)
    t.letzte_zeile, t.letzte_art = z.nr, "BLOCKER"
    return ["BLOCKER"]


# --- Hilfen ohne Zustand ------------------------------------------------


def _gedeckt(f: Freigabe | None, s: SollTicket) -> bool:
    """Deckt die Freigabe diese Version? Gleicher Umfang und Betrag nicht höher (R37)."""
    if f is None or f.umfang != s.ergebnis:
        return False
    if s.betrag_eur is None:
        return not s.betrag_offen or f.betrag is not None
    return f.betrag is not None and s.betrag_eur <= f.betrag


def _gewollt(t: AbteilungsTicket, im_soll: dict[str, SollTicket]) -> bool:
    """Steht im Soll. Ein Nachtrag gilt als gewollt, solange sein Eltern-Ticket im Soll steht."""
    zu = t.soll.detail("nachtrag_zu")
    return (zu in im_soll) if zu else (t.soll.schluessel in im_soll)


def _geklaert(v: Vorgang, t: AbteilungsTicket) -> str | None:
    wert = v.wert("rueckbau_geklaert", t.soll.schluessel)
    return wert if wert is not None else v.wert("rueckbau_geklaert", t.id)


def _rueckbau_offen(v: Vorgang, t: AbteilungsTicket) -> bool:
    """R38: gescheiterter Rückbau ohne Klärung wird übersprungen."""
    return t.rueckbau == "gescheitert" and _geklaert(v, t) is None


def _ursprung(eltern: AbteilungsTicket, nachtrag: AbteilungsTicket) -> SollTicket:
    """Die Version des Eltern-Tickets, die die Außenwelt kennt (vor dem Nachtrag)."""
    text = nachtrag.soll.detail("alt_betrag")
    return replace(eltern.soll, betrag_eur=float(text) if text else None,
                   ergebnis=nachtrag.soll.detail("alt_ergebnis", eltern.soll.ergebnis))


def _zahl_text(x: float | None) -> str:
    return "" if x is None else repr(float(x))


def _eur(x: float | None) -> str:
    if x is None:
        return "–"
    return f"{x:.0f} €" if float(x).is_integer() else f"{x:.2f} €"


def _betrag_text(s: SollTicket) -> str:
    if s.betrag_eur is None:
        return " (Betrag offen)" if s.betrag_offen else ""
    return f" ({_eur(s.betrag_eur)})"


def _zeit(alt: datetime | None, neu: datetime | None) -> tuple[str, str]:
    if alt is None or neu is None or alt.date() == neu.date():
        f = "%H:%M"
    else:
        f = "%d.%m. %H:%M"
    return (alt.strftime(f) if alt else "–", neu.strftime(f) if neu else "–")


VERDECKT = frozenset({"text", "stand"})   # Gasttexte und Stände nie ins Protokoll
FELDER = (("ergebnis", "Ergebnis"), ("abteilung", "Abteilung"), ("aktion", "Aktion"),
          ("eltern", "Eltern"), ("startet", "Start"), ("betrag_offen", "Betrag offen"),
          ("teuer", "Beruhigung"), ("endgueltig", "Endgültig"), ("nachweis", "Nachweis"),
          ("vor_ort", "Vor Ort"))


def _unterschiede(alt: SollTicket, neu: SollTicket) -> str:
    """Geänderte Felder als Text, z. B. `Frist 18:00 → 09:55`."""
    teile = []
    if alt.frist != neu.frist:
        a, n = _zeit(alt.frist, neu.frist)
        teile.append(f"Frist {a} → {n}")
    if alt.betrag_eur != neu.betrag_eur:
        teile.append(f"Betrag {_eur(alt.betrag_eur)} → {_eur(neu.betrag_eur)}")
    for feld, name in FELDER:
        a, n = getattr(alt, feld), getattr(neu, feld)
        if a != n:
            teile.append(f"{name} {a} → {n}")
    da, dn = dict(alt.details), dict(neu.details)
    for k in sorted(set(da) | set(dn)):
        if da.get(k) == dn.get(k):
            continue
        if k in VERDECKT:
            teile.append(f"{k} geändert")
        else:
            teile.append(zahlenschutz(f"{k} {da.get(k, '–')} → {dn.get(k, '–')}"))
    return ", ".join(teile) or "unverändert"
