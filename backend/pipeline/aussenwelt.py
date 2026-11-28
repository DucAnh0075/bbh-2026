"""Außenwelt: Aktionen ausführen, zurücknehmen und ändern (Spec §7, Vertrag V3).

Die Abteilungssysteme sind nachgebaut: Posteingänge je Abteilung, Nachrichten je
Gast, dazu Kalender, Finanzbuch und Lager. Jede Ausführung liefert einen Beleg,
mit dem Gegenzug und Änderung das Original wiederfinden.
"""
import json
from dataclasses import dataclass
from datetime import date, datetime

from pipeline.finanzbuch import Finanzbuch
from pipeline.kalender import Kalender
from pipeline.lager import Lager
from pipeline.modell import AbteilungsTicket, SollTicket

POSTEINGANG = ("auftrag", "frage", "lageranfrage", "rueckgabe", "hotel",
               "erstattung", "entschaedigung", "teilkauf")
GAST = ("nachricht", "angebot")
ZUSTAENDE = ("gekauft", "vor_ort", "verbaut")


@dataclass
class GegenzugErgebnis:
    ok: bool
    text: str


def _tag(wert: str) -> date:
    return date.fromisoformat(wert)


class Aussenwelt:
    def __init__(self, kalender: Kalender, finanzbuch: Finanzbuch, lager: Lager):
        self.kalender = kalender
        self.finanzbuch = finanzbuch
        self.lager = lager
        self.posteingang: dict[str, list[dict]] = {}
        self.gast_nachrichten: dict[str, list[dict]] = {}
        self.zustand: dict[str, str] = {}
        self.belege: dict[str, str] = {}
        self._pe = 0
        self._n = 0

    # --- Hilfen ---------------------------------------------------------

    def _post(self, t: AbteilungsTicket, art: str, jetzt: datetime) -> str:
        self._pe += 1
        self.posteingang.setdefault(t.soll.abteilung, []).append(
            {"ticket": t.id, "art": art, "text": t.soll.ergebnis,
             "an": t.soll.detail("an"), "zeit": jetzt})
        return f"PE-{self._pe}"

    def _beleg(self, t: AbteilungsTicket) -> str:
        beleg = self.belege.get(t.id) or t.beleg
        if beleg is None:
            raise ValueError(f"{t.id}: kein Beleg, nicht ausgeführt")
        return beleg

    def _buchen(self, t: AbteilungsTicket, jetzt: datetime) -> str:
        s = t.soll
        bezug = None
        if s.detail("bezug_ticket"):
            bezug_id = f"V{t.vorgang_id}/{s.detail('bezug_ticket')}"
            if bezug_id not in self.belege:
                raise ValueError(f"{t.id}: Bezug {bezug_id} hat keinen Beleg")
            bezug = self.belege[bezug_id]
        return self.finanzbuch.buchen(t.vorgang_id, t.id, s.detail("buchungsart"),
                                      s.betrag_eur, jetzt, s.ergebnis, bezug=bezug).id

    def _hold(self, t: AbteilungsTicket) -> str:
        s = t.soll
        return self.kalender.hold(s.detail("wohnung"), _tag(s.detail("von")),
                                  _tag(s.detail("bis")), t.vorgang_id)

    # --- Ausführen ------------------------------------------------------

    def ausfuehren(self, t: AbteilungsTicket, jetzt: datetime) -> str:
        """Führt die Aktion aus (V3), merkt und liefert den Beleg."""
        s = t.soll
        a = s.aktion
        if a in POSTEINGANG:
            beleg = self._post(t, a, jetzt)
        elif a in GAST:
            res = s.detail("res")
            stand = json.loads(s.detail("stand")) if s.detail("stand") else {}
            self._n += 1
            self.gast_nachrichten.setdefault(res, []).append(
                {"ticket": t.id, "text": s.detail("text"), "stand": stand, "zeit": jetzt})
            beleg = f"N-{self._n}"
        elif a == "hold":
            beleg = self._hold(t)
        elif a == "umbuchung":
            res_id, nach = s.detail("res"), s.detail("nach")
            r = self.kalender.reservierung(res_id)
            # Kalender.umbuchen prüft nichts: Belegung und fremde Holds hier prüfen.
            grund = self.kalender.belegung(nach, r.anreise, r.abreise,
                                           ausser_vorgang=t.vorgang_id)
            if grund is not None:
                raise ValueError(f"Umbuchung {res_id} nach {nach} abgelehnt: {grund}")
            beleg = self.kalender.umbuchen(res_id, nach)
        elif a == "verkuerzen":
            beleg = self.kalender.verkuerzen(s.detail("res"),
                                             _tag(s.detail("abreise"))).isoformat()
        elif a == "sperre":
            beleg = self.kalender.sperren(s.detail("wohnung"), _tag(s.detail("von")),
                                          _tag(s.detail("bis")), t.vorgang_id)
        elif a == "buchung":
            beleg = self._buchen(t, jetzt)
        elif a == "lagerentnahme":
            beleg = self.lager.entnehmen(s.detail("teil"), 1, t.id, jetzt)
        else:
            raise ValueError(f"unbekannte Aktion {a!r}")
        self.belege[t.id] = beleg
        return beleg

    # --- Gegenzug -------------------------------------------------------

    def gegenzug(self, t: AbteilungsTicket, jetzt: datetime) -> GegenzugErgebnis:
        """Nimmt die Aktion zurück (V3). Geht das nicht, `ok=False` mit Grund;
        der Aufrufer lässt das Ticket dann `ausgefuehrt` mit `rueckbau="gescheitert"` (R38)."""
        s = t.soll
        a = s.aktion
        zustand = self.zustand.get(t.id)
        if a == "auftrag" and zustand == "vor_ort":
            return GegenzugErgebnis(False, "Handwerker ist schon vor Ort")
        if a == "teilkauf" and zustand == "gekauft":
            return GegenzugErgebnis(False, "Teil schon gekauft")
        if a in ("teilkauf", "lagerentnahme") and zustand == "verbaut":
            return GegenzugErgebnis(False, "Teil schon verbaut")
        try:
            if a in POSTEINGANG:
                art = "storniert" if a == "teilkauf" else "zurueckgezogen"
                self._post(t, art, jetzt)
                return GegenzugErgebnis(True, art)
            if a in GAST:
                return GegenzugErgebnis(True, "zurückgenommen")
            beleg = self._beleg(t)
            if a == "hold":
                self.kalender.hold_aufheben(beleg)
                return GegenzugErgebnis(True, "Hold aufgehoben")
            if a == "umbuchung":
                res_id = s.detail("res")
                r = self.kalender.reservierung(res_id)
                grund = self.kalender.belegung(beleg, r.anreise, r.abreise,
                                               ausser_vorgang=t.vorgang_id)
                if grund is not None:
                    return GegenzugErgebnis(False, f"Rückbuchung nach {beleg} nicht möglich: {grund}")
                self.kalender.umbuchen(res_id, beleg)
                return GegenzugErgebnis(True, "zurückgebucht")
            if a == "verkuerzen":
                res_id = s.detail("res")
                r = self.kalender.reservierung(res_id)
                alt = _tag(beleg)
                if alt > r.abreise:
                    grund = self.kalender.belegung(r.wohnung_id, r.abreise, alt,
                                                   ausser_vorgang=t.vorgang_id)
                    if grund is not None:
                        return GegenzugErgebnis(
                            False, f"alte Abreise {alt:%d.%m.} nicht möglich: {grund}")
                self.kalender.abreise_setzen(res_id, alt)  # R3
                return GegenzugErgebnis(True, "alte Abreise wiederhergestellt")
            if a == "sperre":
                self.kalender.entsperren(beleg)
                return GegenzugErgebnis(True, "entsperrt")
            if a == "buchung":
                self.finanzbuch.stornieren(beleg, jetzt, "Gegenbuchung: " + s.ergebnis)
                return GegenzugErgebnis(True, "storniert")
            if a == "lagerentnahme":
                self.lager.rueckbuchen(beleg, jetzt)
                return GegenzugErgebnis(True, "zurückgebucht")
        except (ValueError, KeyError) as fehler:
            return GegenzugErgebnis(False, str(fehler))
        raise ValueError(f"unbekannte Aktion {a!r}")

    # --- Ändern ---------------------------------------------------------

    def aendern(self, t: AbteilungsTicket, alt: SollTicket, jetzt: datetime) -> str:
        """Überträgt ein geändertes Soll auf ein ausgeführtes Ticket. Liefert den
        neuen Beleg oder `"ok"`, wenn der alte Beleg bleibt (R12)."""
        s = t.soll
        a = s.aktion
        if a in POSTEINGANG:
            self._post(t, "aenderung", jetzt)
            return "ok"
        if a == "buchung" and s.betrag_eur != alt.betrag_eur:
            self.finanzbuch.stornieren(self._beleg(t), jetzt, "Änderung: " + s.ergebnis)
            beleg = self._buchen(t, jetzt)
        elif a == "hold" and any(s.detail(k) != alt.detail(k)
                                 for k in ("wohnung", "von", "bis")):
            self.kalender.hold_aufheben(self._beleg(t))
            beleg = self._hold(t)
        else:
            return "ok"
        self.belege[t.id] = beleg
        return beleg

    def merken(self, ticket_id: str, zustand: str) -> None:
        if zustand not in ZUSTAENDE:
            raise ValueError(f"unbekannter Zustand {zustand!r}")
        self.zustand[ticket_id] = zustand
