"""Außenwelt: Aktionen ausführen, zurücknehmen und ändern (Spec §7, Vertrag V3).

Die Abteilungssysteme sind nachgebaut: Posteingänge je Abteilung, Nachrichten je
Gast, dazu Kalender, Finanzbuch und Lager, ab Fassung 4 auch Reinigungsplan,
Zugangscodes, Automatik, Wissen und Tresor (V10). Jede Ausführung liefert einen Beleg,
mit dem Gegenzug und Änderung das Original wiederfinden. Jede Änderung an einer
Ressource hängt ein `Ressource` an `ressourcen` (Spec §17.9).
"""
import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from pipeline.automatik import Automatik
from pipeline.einstellungen import TZ
from pipeline.finanzbuch import Finanzbuch
from pipeline.geheim import Tresor
from pipeline.kalender import Kalender
from pipeline.lager import Lager
from pipeline.modell import AbteilungsTicket, Ressource, SollTicket
from pipeline.reinigungsplan import Reinigungsplan, _zeit
from pipeline.wissen import Wissen
from pipeline.zugangscodes import Zugangscodes

POSTEINGANG = ("auftrag", "termin", "frage", "lageranfrage", "rueckgabe", "hotel",
               "erstattung", "entschaedigung", "teilkauf")
GAST = ("nachricht", "angebot")
ZUSTAENDE = ("gekauft", "vor_ort", "verbaut")
# V10: Aktionen, die in einen festen Posteingang gehen (Aktion → Abteilung, Gegenzug-Art).
FESTER_POSTEINGANG = {"abbuchung_stoppen": ("finanzen", "wieder_abbuchen"),
                      "kauf": ("lager", "storniert"),
                      "kredit": ("finanzen", "zurueckgezogen")}
REINIGUNG_STANDARD = timedelta(hours=3)
V10_RESSOURCEN = ("reinigung_verschieben", "reinigung_streichen", "reinigung_anlegen",
                  "verlaengern", "code_verlaengern", "code_umziehen", "code_ab",
                  "automatik_aussetzen", "wissen_sperren")


@dataclass
class GegenzugErgebnis:
    ok: bool
    text: str


def _tag(wert: str) -> date:
    return date.fromisoformat(wert)


def _mitternacht(tag: date) -> datetime:
    return datetime.combine(tag, time(0), tzinfo=TZ)


class Aussenwelt:
    def __init__(self, kalender: Kalender, finanzbuch: Finanzbuch, lager: Lager, *,
                 tresor: Tresor | None = None, reinigungsplan: Reinigungsplan | None = None,
                 zugangscodes: Zugangscodes | None = None, automatik: Automatik | None = None,
                 wissen: Wissen | None = None):
        self.kalender = kalender
        self.finanzbuch = finanzbuch
        self.lager = lager
        self.tresor = tresor if tresor is not None else Tresor({})
        self.reinigungsplan = reinigungsplan if reinigungsplan is not None else Reinigungsplan([])
        self.zugangscodes = (zugangscodes if zugangscodes is not None
                             else Zugangscodes([], self.tresor))
        self.automatik = automatik if automatik is not None else Automatik(None, kalender)
        self.wissen = wissen if wissen is not None else Wissen([])
        self.posteingang: dict[str, list[dict]] = {}
        self.gast_nachrichten: dict[str, list[dict]] = {}
        self.zustand: dict[str, str] = {}
        self.belege: dict[str, str] = {}
        self.ressourcen: list[Ressource] = []
        self.zahlungslinks: dict[str, dict] = {}
        self.eingesetzt = 0        # Zahl gefüllter Platzhalter beim Senden (nie der Wert)
        self._pe = 0
        self._n = 0

    @classmethod
    def aus_welt(cls, welt, kalender: Kalender, finanzbuch: Finanzbuch,
                 lager: Lager) -> "Aussenwelt":
        """Baut alle Bücher aus der Welt (Felder aus Task 22, fehlende sind leer)."""
        tresor = Tresor.aus_welt(welt)
        return cls(kalender, finanzbuch, lager, tresor=tresor,
                   reinigungsplan=Reinigungsplan.aus_welt(welt),
                   zugangscodes=Zugangscodes.aus_welt(welt, tresor),
                   automatik=Automatik(welt, kalender), wissen=Wissen.aus_welt(welt))

    # --- Hilfen ---------------------------------------------------------

    def _post(self, t: AbteilungsTicket, art: str, jetzt: datetime,
              abteilung: str | None = None) -> str:
        self._pe += 1
        self.posteingang.setdefault(abteilung or t.soll.abteilung, []).append(
            {"ticket": t.id, "art": art, "text": t.soll.ergebnis,
             "an": t.soll.detail("an"), "zeit": jetzt})
        return f"PE-{self._pe}"

    def _ressource(self, art: str, id: str | None, von: datetime | None = None,
                   bis: datetime | None = None) -> None:
        self.ressourcen.append(Ressource(art, id or "", von, bis))

    def _kalender_ressource(self, art: str, wohnung: str, von: date, bis: date) -> None:
        self._ressource(art, wohnung, _mitternacht(min(von, bis)), _mitternacht(max(von, bis)))

    def _reinigung_ressource(self, job_id: str, *zeiten: datetime | None) -> None:
        job = self.reinigungsplan.job(job_id)
        zeiten = [z for z in zeiten if z is not None]
        dauer = self.reinigungsplan.dauer_median(job["wohnung"]) or REINIGUNG_STANDARD
        self._ressource("reinigung", job["wohnung"], min(zeiten, default=None),
                        max(zeiten) + dauer if zeiten else None)

    def _code_ressource(self, res: str) -> None:
        for c in self.zugangscodes.fuer(res):
            self._ressource("code", c["schloss"] or c["wohnung"], c["von"], c["bis"])

    def senden(self, res: str, text: str, stand: dict | None, ticket: str | None = None,
               zeit: datetime | None = None) -> str:
        """Schickt eine Gastnachricht. Gespeichert wird der Text mit Platzhaltern;
        eingesetzt wird nur für die Zustellung (Spec §21). Liefert den Beleg."""
        zugestellt = self.tresor.einsetzen(text)
        self.eingesetzt += self.tresor.anzahl_einsetzbar(text)
        del zugestellt  # Zustellung an den Gast ist nachgebaut; der Klartext wird nirgends gespeichert
        self._n += 1
        self.gast_nachrichten.setdefault(res, []).append(
            {"ticket": ticket, "text": text, "stand": stand or {}, "zeit": zeit})
        return f"N-{self._n}"

    def _zahlungslink(self, t: AbteilungsTicket, jetzt: datetime) -> str:
        s = t.soll
        res = s.detail("res")
        betrag = s.detail("betrag") or (f"{s.betrag_eur:g}" if s.betrag_eur is not None else "")
        link = f"https://zahlung.example/{res}/{len(self.zahlungslinks) + 1}"
        text = s.detail("text") or f"Bitte zahlen Sie {betrag} EUR über diesen Link: {link}"
        beleg = self.senden(res, text, {"betrag": betrag}, ticket=t.id, zeit=jetzt)
        self.zahlungslinks[beleg] = {"res": res, "betrag": betrag, "link": link, "gueltig": True}
        return beleg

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
        beleg = self.kalender.hold(s.detail("wohnung"), _tag(s.detail("von")),
                                   _tag(s.detail("bis")), t.vorgang_id)
        self._kalender_ressource("hold", s.detail("wohnung"), _tag(s.detail("von")),
                                 _tag(s.detail("bis")))
        return beleg

    def _hold_aufheben(self, t: AbteilungsTicket, beleg: str, soll: SollTicket | None = None) -> None:
        s = soll or t.soll
        self.kalender.hold_aufheben(beleg)
        self._kalender_ressource("hold", s.detail("wohnung"), _tag(s.detail("von")),
                                 _tag(s.detail("bis")))

    # --- Ausführen ------------------------------------------------------

    def ausfuehren(self, t: AbteilungsTicket, jetzt: datetime) -> str:
        """Führt die Aktion aus (V3), merkt und liefert den Beleg."""
        s = t.soll
        a = s.aktion
        if a in POSTEINGANG:
            beleg = self._post(t, a, jetzt)
        elif a in GAST:
            stand = json.loads(s.detail("stand")) if s.detail("stand") else {}
            beleg = self.senden(s.detail("res"), s.detail("text"), stand, ticket=t.id, zeit=jetzt)
        elif a in FESTER_POSTEINGANG:
            beleg = self._post(t, a, jetzt, FESTER_POSTEINGANG[a][0])
        elif a == "zahlungslink":
            beleg = self._zahlungslink(t, jetzt)
        elif a in V10_RESSOURCEN:
            beleg = self._v10_ausfuehren(t)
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
            self._kalender_ressource("kalender", beleg, r.anreise, r.abreise)
            self._kalender_ressource("kalender", nach, r.anreise, r.abreise)
        elif a == "verkuerzen":
            res_id = s.detail("res")
            alt = self.kalender.verkuerzen(res_id, _tag(s.detail("abreise")))
            beleg = alt.isoformat()
            self._kalender_ressource("kalender", self.kalender.wohnung_von(res_id), alt,
                                     _tag(s.detail("abreise")))
        elif a == "sperre":
            beleg = self.kalender.sperren(s.detail("wohnung"), _tag(s.detail("von")),
                                          _tag(s.detail("bis")), t.vorgang_id)
            self._kalender_ressource("sperre", s.detail("wohnung"), _tag(s.detail("von")),
                                     _tag(s.detail("bis")))
        elif a == "buchung":
            beleg = self._buchen(t, jetzt)
        elif a == "storno_kulanz":
            res_id = s.detail("res")
            r = self.kalender.reservierung(res_id)
            self.kalender.stornieren(res_id)
            self._kalender_ressource("kalender", r.wohnung_id, r.anreise, r.abreise)
            beleg = res_id
        elif a == "automatik_fortsetzen":
            self.automatik.fortsetzen(s.detail("res"))
            beleg = s.detail("res")
        elif a == "lagerentnahme":
            beleg = self.lager.entnehmen(s.detail("teil"), 1, t.id, jetzt)
            self._ressource("lager", s.detail("teil"), jetzt)
        else:
            raise ValueError(f"unbekannte Aktion {a!r}")
        self.belege[t.id] = beleg
        return beleg

    def _v10_ausfuehren(self, t: AbteilungsTicket) -> str:
        """V10-Aktionen auf Reinigungsplan, Kalender, Codes, Automatik und Wissen."""
        s = t.soll
        a = s.aktion
        plan = self.reinigungsplan
        if a == "reinigung_verschieben":
            job, neu = s.detail("job"), _zeit(s.detail("neu"))
            alt = plan.verschieben(job, neu)
            self._reinigung_ressource(job, alt, neu)
            return alt.isoformat() if alt else ""
        if a == "reinigung_streichen":
            job = s.detail("job")
            plan.streichen(job)
            self._reinigung_ressource(job, plan.job(job)["geplant"])
            return job
        if a == "reinigung_anlegen":
            job = plan.anlegen(s.detail("wohnung"), _zeit(s.detail("zeit")),
                               s.detail("res") or None, s.detail("wer"),
                               s.detail("art", "housekeeping"))
            self._reinigung_ressource(job, plan.job(job)["geplant"])
            return job
        if a == "verlaengern":
            res_id, neu = s.detail("res"), _tag(s.detail("abreise"))
            r = self.kalender.reservierung(res_id)
            if neu > r.abreise:
                grund = self.kalender.belegung(r.wohnung_id, r.abreise, neu,
                                               ausser_vorgang=t.vorgang_id)
                if grund is not None:
                    raise ValueError(f"Verlängerung {res_id} bis {neu:%d.%m.} abgelehnt: {grund}")
            alt = self.kalender.verlaengern(res_id, neu)
            self._kalender_ressource("kalender", r.wohnung_id, alt, neu)
            return alt.isoformat()
        codes = self.zugangscodes
        if a == "code_verlaengern":
            alt = codes.verlaengern(s.detail("res"), _zeit(s.detail("bis")))
            self._code_ressource(s.detail("res"))
            return alt.isoformat() if alt else ""
        if a == "code_ab":
            alt = codes.ab(s.detail("res"), _zeit(s.detail("ab")))
            self._code_ressource(s.detail("res"))
            return alt.isoformat() if alt else ""
        if a == "code_umziehen":
            vorher = codes.fuer(s.detail("res"))
            alt = codes.umziehen(s.detail("res"), s.detail("nach"))
            for c in vorher:
                self._ressource("code", c["schloss"] or c["wohnung"], c["von"], c["bis"])
            self._code_ressource(s.detail("res"))
            return alt or ""
        if a == "automatik_aussetzen":
            self.automatik.aussetzen(s.detail("res"))
            return s.detail("res")
        if a == "wissen_sperren":
            self.wissen.sperren(s.detail("eintrag"))
            return s.detail("eintrag")
        raise ValueError(f"unbekannte Aktion {a!r}")

    def _v10_gegenzug(self, t: AbteilungsTicket, beleg: str) -> GegenzugErgebnis:
        s = t.soll
        a = s.aktion
        plan = self.reinigungsplan
        if a == "reinigung_verschieben":
            job = s.detail("job")
            neu = plan.verschieben(job, _zeit(beleg))
            self._reinigung_ressource(job, neu, _zeit(beleg))
            return GegenzugErgebnis(True, "alte Zeit wiederhergestellt")
        if a == "reinigung_streichen":
            plan.wiederherstellen(beleg)
            self._reinigung_ressource(beleg, plan.job(beleg)["geplant"])
            return GegenzugErgebnis(True, "wiederhergestellt")
        if a == "reinigung_anlegen":
            plan.streichen(beleg)
            self._reinigung_ressource(beleg, plan.job(beleg)["geplant"])
            return GegenzugErgebnis(True, "gestrichen")
        if a == "verlaengern":
            res_id = s.detail("res")
            r = self.kalender.reservierung(res_id)
            alt = _tag(beleg)
            if alt > r.abreise:
                grund = self.kalender.belegung(r.wohnung_id, r.abreise, alt,
                                               ausser_vorgang=t.vorgang_id)
                if grund is not None:
                    return GegenzugErgebnis(False, f"alte Abreise {alt:%d.%m.} nicht möglich: {grund}")
            neu = self.kalender.abreise_setzen(res_id, alt)
            self._kalender_ressource("kalender", r.wohnung_id, alt, neu)
            return GegenzugErgebnis(True, "alte Abreise wiederhergestellt")
        codes = self.zugangscodes
        res = s.detail("res")
        if a == "code_verlaengern":
            codes.verlaengern(res, _zeit(beleg))
            self._code_ressource(res)
            return GegenzugErgebnis(True, "altes Ende wiederhergestellt")
        if a == "code_ab":
            codes.ab(res, _zeit(beleg))
            self._code_ressource(res)
            return GegenzugErgebnis(True, "alter Beginn wiederhergestellt")
        if a == "code_umziehen":
            vorher = codes.fuer(res)
            codes.umziehen(res, beleg)
            for c in vorher:
                self._ressource("code", c["schloss"] or c["wohnung"], c["von"], c["bis"])
            self._code_ressource(res)
            return GegenzugErgebnis(True, "zurückgezogen")
        if a == "automatik_aussetzen":
            self.automatik.fortsetzen(beleg)
            return GegenzugErgebnis(True, "fortgesetzt")
        if a == "wissen_sperren":
            self.wissen.entsperren(beleg)
            return GegenzugErgebnis(True, "entsperrt")
        raise ValueError(f"unbekannte Aktion {a!r}")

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
            if a in FESTER_POSTEINGANG:
                abteilung, art = FESTER_POSTEINGANG[a]
                self._post(t, art, jetzt, abteilung)
                return GegenzugErgebnis(True, art)
            beleg = self._beleg(t)
            if a == "zahlungslink":
                self.zahlungslinks[beleg]["gueltig"] = False
                return GegenzugErgebnis(True, "Link ungültig")
            if a in V10_RESSOURCEN:
                return self._v10_gegenzug(t, beleg)
            if a == "hold":
                self._hold_aufheben(t, beleg)
                return GegenzugErgebnis(True, "Hold aufgehoben")
            if a == "umbuchung":
                res_id = s.detail("res")
                r = self.kalender.reservierung(res_id)
                grund = self.kalender.belegung(beleg, r.anreise, r.abreise,
                                               ausser_vorgang=t.vorgang_id)
                if grund is not None:
                    return GegenzugErgebnis(False, f"Rückbuchung nach {beleg} nicht möglich: {grund}")
                nach = self.kalender.umbuchen(res_id, beleg)
                self._kalender_ressource("kalender", nach, r.anreise, r.abreise)
                self._kalender_ressource("kalender", beleg, r.anreise, r.abreise)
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
                kurz = self.kalender.abreise_setzen(res_id, alt)  # R3
                self._kalender_ressource("kalender", r.wohnung_id, kurz, alt)
                return GegenzugErgebnis(True, "alte Abreise wiederhergestellt")
            if a == "sperre":
                self.kalender.entsperren(beleg)
                self._kalender_ressource("sperre", s.detail("wohnung"), _tag(s.detail("von")),
                                         _tag(s.detail("bis")))
                return GegenzugErgebnis(True, "entsperrt")
            if a == "buchung":
                self.finanzbuch.stornieren(beleg, jetzt, "Gegenbuchung: " + s.ergebnis)
                return GegenzugErgebnis(True, "storniert")
            if a == "storno_kulanz":
                return GegenzugErgebnis(False, "Gast hat die Bestätigung")
            if a == "automatik_fortsetzen":
                self.automatik.aussetzen(beleg)
                return GegenzugErgebnis(True, "ausgesetzt")
            if a == "lagerentnahme":
                self.lager.rueckbuchen(beleg, jetzt)
                self._ressource("lager", s.detail("teil"), jetzt)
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
        if a in FESTER_POSTEINGANG:
            self._post(t, "aenderung", jetzt, FESTER_POSTEINGANG[a][0])
            return "ok"
        if a in V10_RESSOURCEN:
            return self._v10_aendern(t, alt)
        if a == "zahlungslink" and (s.betrag_eur != alt.betrag_eur or any(
                s.detail(k) != alt.detail(k) for k in ("res", "betrag", "text"))):
            self.zahlungslinks[self._beleg(t)]["gueltig"] = False
            beleg = self._zahlungslink(t, jetzt)
            self.belege[t.id] = beleg
            return beleg
        if a == "buchung" and s.betrag_eur != alt.betrag_eur:
            self.finanzbuch.stornieren(self._beleg(t), jetzt, "Änderung: " + s.ergebnis)
            beleg = self._buchen(t, jetzt)
        elif a == "hold" and any(s.detail(k) != alt.detail(k)
                                 for k in ("wohnung", "von", "bis")):
            self._hold_aufheben(t, self._beleg(t), alt)
            beleg = self._hold(t)
        elif a == "sperre" and any(s.detail(k) != alt.detail(k)
                                   for k in ("wohnung", "von", "bis")):   # Task 35
            self.kalender.entsperren(self._beleg(t))
            self._kalender_ressource("sperre", alt.detail("wohnung"), _tag(alt.detail("von")),
                                     _tag(alt.detail("bis")))
            beleg = self.kalender.sperren(s.detail("wohnung"), _tag(s.detail("von")),
                                          _tag(s.detail("bis")), t.vorgang_id)
            self._kalender_ressource("sperre", s.detail("wohnung"), _tag(s.detail("von")),
                                     _tag(s.detail("bis")))
        else:
            return "ok"
        self.belege[t.id] = beleg
        return beleg

    def _v10_aendern(self, t: AbteilungsTicket, alt: SollTicket) -> str:
        """Geändertes Soll einer V10-Aktion: der Beleg (alter Zustand) bleibt, damit der
        Gegenzug zum Ursprung zurückführt."""
        s = t.soll
        a = s.aktion
        geaendert = lambda *ks: any(s.detail(k) != alt.detail(k) for k in ks)  # noqa: E731
        if a == "reinigung_verschieben" and geaendert("neu"):
            vorher = self.reinigungsplan.verschieben(s.detail("job"), _zeit(s.detail("neu")))
            self._reinigung_ressource(s.detail("job"), vorher, _zeit(s.detail("neu")))
        elif a == "reinigung_anlegen" and geaendert("zeit"):
            job = self._beleg(t)
            vorher = self.reinigungsplan.verschieben(job, _zeit(s.detail("zeit")))
            self._reinigung_ressource(job, vorher, _zeit(s.detail("zeit")))
        elif a == "verlaengern" and geaendert("abreise"):
            res_id, neu = s.detail("res"), _tag(s.detail("abreise"))
            r = self.kalender.reservierung(res_id)
            if neu > r.abreise:
                grund = self.kalender.belegung(r.wohnung_id, r.abreise, neu,
                                               ausser_vorgang=t.vorgang_id)
                if grund is not None:
                    raise ValueError(f"Verlängerung {res_id} bis {neu:%d.%m.} abgelehnt: {grund}")
            vorher = self.kalender.abreise_setzen(res_id, neu)
            self._kalender_ressource("kalender", r.wohnung_id, vorher, neu)
        elif a == "code_verlaengern" and geaendert("bis"):
            self.zugangscodes.verlaengern(s.detail("res"), _zeit(s.detail("bis")))
            self._code_ressource(s.detail("res"))
        elif a == "code_ab" and geaendert("ab"):
            self.zugangscodes.ab(s.detail("res"), _zeit(s.detail("ab")))
            self._code_ressource(s.detail("res"))
        elif a == "code_umziehen" and geaendert("nach"):
            self.zugangscodes.umziehen(s.detail("res"), s.detail("nach"))
            self._code_ressource(s.detail("res"))
        return "ok"

    def merken(self, ticket_id: str, zustand: str) -> None:
        if zustand not in ZUSTAENDE:
            raise ValueError(f"unbekannter Zustand {zustand!r}")
        self.zustand[ticket_id] = zustand
