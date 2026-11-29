"""K5: Kern-Patches nach Pitch-Rang (Schlösser je Wohnung, …)."""
from pipeline import waechter
from pipeline.kern import bauen
from pipeline.vorlauf import vorlauf
from pipeline.welt import Welt
from tests.conftest import N1, SN1, t

START = "2026-11-28T10:00"
TOR = "sml-tor00000001"


def _mit_tor(monkeypatch):
    """N1 erbt ein Hoftor-Schloss als ersten Check-in-Schritt (wie Haus-Schritte im Paket)."""
    original = Welt.check_in_schritte

    def schritte(self, wohnung_id):
        eigene = original(self, wohnung_id)
        if wohnung_id == N1:
            return [{"order": 1, "accessPoint": "main_gate",
                     "lock": {"smartLockResourceId": TOR}}] + eigene
        return eigene
    monkeypatch.setattr(Welt, "check_in_schritte", schritte)


def test_alle_schloesser_einer_wohnung(monkeypatch):
    _mit_tor(monkeypatch)
    p = bauen("mini", t(START), stufe2=False)
    assert p._wohnung_des_schlosses(TOR) == N1
    assert p._wohnung_des_schlosses(SN1) == N1      # eigenes Schloss nach dem Tor
    assert p.zugangscodes.schloss_wohnungen[SN1] == [N1]


def test_akku_am_eigenen_schloss_hinter_tor(monkeypatch):
    _mit_tor(monkeypatch)
    p = bauen("mini", t(START), stufe2=False)
    vorlauf(p, text=False)
    [v] = [v for v in p.vorgaenge.values() if v.fallart == "zugang"]
    assert v.wohnung_ids == [N1] and v.objekt == "zugang:apartment_door"
    assert any("akku" in r.__name__ for r in waechter.REGELN)


def test_akku_meldung_ohne_schloss_behaelt_batterie_ticket():
    """Eine Akku-Meldung ohne Bezug (Paket-Ereignis) ändert das bestehende Batterie-Ticket
    des Schlosses, statt ein Ticket ohne Schloss anzulegen."""
    from pipeline import eingang
    p = bauen("mini", t(START), stufe2=False)
    vorlauf(p, text=False)
    [v] = [v for v in p.vorgaenge.values() if v.fallart == "zugang"]
    key = f"objektbetreuung/batterien/{SN1}#1"
    assert key in v.tickets
    p.einliefern(eingang.nachricht(t("2026-11-28T18:30"), "gast", "Gast", "x", p.welt, wohnung=N1,
                                   vorgang=v.id, verstanden={"probleme": [{
                                       "fallart": "zugang", "symptom": "schloss_akku",
                                       "objekt": "zugang:apartment_door",
                                       "meldungen": [["akku_prozent", "5"]]}]}))
    assert v.tickets[key].status != "zurueckgezogen"
    assert not any(k.startswith("objektbetreuung/batterien/#") for k in v.tickets)


def test_rufbereitschaft_ist_keine_schicht(monkeypatch):
    """W3: Ein Fenster „nur Rufbereitschaft“ ist keine Schicht; nachts gilt 07:15."""
    from pipeline.waechter import unbeantwortet
    p = bauen("mini", t(START), stufe2=False)
    team = {"name": "gk", "attributes": {"availability":
            "Shifts 07:00 to 23:00 every day. 23:00 to 07:00 only one person on call by phone."}}
    monkeypatch.setattr(p.welt, "team", lambda abteilung, stadt: team)
    assert unbeantwortet.frist(p, t("2026-11-28T03:12"), "x") == t("2026-11-28T07:15")
    assert unbeantwortet.frist(p, t("2026-11-28T10:00"), "x") == t("2026-11-28T10:15")
    assert p.welt.erreichbar(team, t("2026-11-28T03:12"))          # Rufbereitschaft bleibt erreichbar
