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


def test_aus_paket_rollen_aus_welt(welt, monkeypatch):
    """K5.5: Nicht-Gast-Absender aus `welt.personen` bekommen ihre echte Rolle."""
    from pipeline import eingang
    basis = welt.ereignis("S04", 0)
    for by, erwartet in (("guest", "gast"), ("Ida Wisch", "reinigung"),
                         ("Putzteam Süd", "reinigung"), ("Heizung Beispiel", "handwerker"),
                         ("Eigner Nord", "eigentuemer"), ("System", "objektbetreuung")):
        monkeypatch.setattr(welt, "ereignis", lambda s, i, _b=by: {**basis, "by": _b})
        sig = eingang.aus_paket(welt, "S04", 0)
        assert sig.rolle == erwartet


def test_eigentuemer_schliesst_nicht_w3():
    """K5.5: Eigentümer-Nachrichten landen nicht im Gast-Chat (kein Schließen von W3)."""
    from pipeline import eingang
    from tests.conftest import R9
    p = bauen("mini", t(START), stufe2=False)
    vorher = len(p.welt.gespraeche.get(R9, []))
    p.einliefern(eingang.nachricht(t("2026-11-28T10:10"), "eigentuemer", "Eigner Nord",
                                   "Was ist los?", p.welt, reservierung=R9,
                                   verstanden={"fallart": "kein_vorgang"}))
    assert len(p.welt.gespraeche.get(R9, [])) == vorher


def test_plan_schritt_reinigung_fertig_und_nachkontrolle():
    """K5.6: Szenario-Schritt `plan` (`reinigung_fertig` ohne Job-ID) löst W8 Nachkontrolle aus."""
    from datetime import date
    from pipeline import szenario
    p = bauen("mini", t("2026-12-01T10:00"), stufe2=False)
    vorlauf(p, text=False)
    # Abreise-Job N1 (S02) am 01.12. 11:30 nach 30 Min. (Median 3,5 Std.) fertig melden → Verdacht
    sz = {"name": "t", "start": "2026-12-01T10:00", "stufe2": False, "schritte": [
        {"zeit": "2026-12-01T12:00", "plan": {"ereignis": "reinigung_fertig", "wohnung": "S02"}}]}
    szenario.abspielen(sz, p)
    job = next(j for j in p.reinigungsplan.alle()
               if j["wohnung"] == N1 and j["geplant"].date() == date(2026, 12, 1))
    assert job["status"] == "finished"
    verdacht = [v for v in p.vorgaenge.values()
                if v.fallart == "nicht_sauber" and v.symptom == "unsauber_verdacht"
                and N1 in v.wohnung_ids]
    assert len(verdacht) == 1
    assert "reinigung/nachkontrolle#1" in verdacht[0].tickets


def test_gast_generisch_korrigiert_eigenen_defekt():
    """K5.5: Generisches „Gast“ korrigiert eigenen namentlichen Gast-Eintrag; zwei benannte nicht."""
    from pipeline.modell import Meldung, Signal, Vorgang
    from pipeline.tagebuch import eintragen
    v = Vorgang(1, "defekt", "kein_internet", ["W"], "H", t(START))
    eintragen(v, Meldung("defekt", "ja", "W"),
              Signal("s1", t("2026-11-28T10:00"), "chat", "Anna Test", "gast"))
    erg = eintragen(v, Meldung("defekt", "nein", "W"),
                    Signal("s2", t("2026-11-28T13:15"), "chat", "Gast", "gast"))
    assert v.wert("defekt", "W") == "nein" and erg.art in ("uebernommen", "korrektur")
    v2 = Vorgang(2, "defekt", "kein_internet", ["W"], "H", t(START))
    eintragen(v2, Meldung("defekt", "ja", "W"),
              Signal("s3", t("2026-11-28T10:00"), "chat", "Anna Test", "gast"))
    erg2 = eintragen(v2, Meldung("defekt", "nein", "W"),
                     Signal("s4", t("2026-11-28T10:15"), "chat", "Bob Test", "gast"))
    assert v2.wert("defekt", "W") == "ja" and erg2.art == "widerspruch"


def test_stoerungen_tag_technical_alle_wohnungen_im_haus(monkeypatch):
    """K5.7: Tag `technical` wird bei Heizungs-Hausstörung gesperrt und trägt alle Haus-Wohnungen."""
    from pipeline import eingang
    from tests.conftest import N2
    p = bauen("mini", t(START), stufe2=False)
    orig = p.welt.wissen_fuer
    haus_eintrag = {"id": "kne-tech-haus", "titel": "Warmwasser", "tags": ["technical"],
                    "text": "1 Min. laufen lassen", "revision": "2026-01-01"}
    p.wissen._eintraege["kne-tech-haus"] = dict(haus_eintrag)
    p.wissen._verlauf["kne-tech-haus"] = [{"nr": 1, "text": haus_eintrag["text"], "grund": "start", "zeit": None}]
    monkeypatch.setattr(p.welt, "wissen_fuer",
                        lambda w: [*orig(w), haus_eintrag] if w in (N1, N2) else orig(w))
    vorlauf(p, text=False)
    p.einliefern(eingang.nachricht(
        t("2026-11-28T10:05"), "hausverwaltung", "HV", "Heizung aus", p.welt, quelle="mail",
        verstanden={"fallart": "gebaeude", "symptom": "kein_warmwasser", "wohnungen": [N1, N2],
                    "meldungen": [["umfang_bestaetigt", "ja"]]}))
    wk = [v for v in p.vorgaenge.values() if v.fallart == "wissenskonflikt"
          and "objektbetreuung/wissen_sperren/kne-tech-haus#1" in v.tickets]
    assert len(wk) == 1
    assert set(wk[0].wohnung_ids) >= {N1, N2}


def test_hausregel_personen_anwesend_und_eigentuemer_antwort():
    """K5.8: `personen_anwesend` (mit Quelle buchung) und `objektbetreuung/eigentuemer_antwort#1`."""
    from pipeline import eingang
    from tests.conftest import M2, R3
    p = bauen("mini", t("2026-11-28T10:00"), stufe2=False)
    p.einliefern(eingang.nachricht(
        t("2026-11-28T10:05"), "hausverwaltung", "HV", "Party", p.welt, wohnung=M2,
        reservierung=R3, quelle="mail",
        verstanden={"fallart": "hausregel", "symptom": "laerm",
                    "meldungen": [["personen_anwesend", "10", "hausverwaltung"]]}))
    p.einliefern(eingang.nachricht(
        t("2026-11-28T11:00"), "eigentuemer", "Eigner", "Was war los?", p.welt, wohnung=M2,
        verstanden={"fallart": "hausregel", "symptom": "laerm"}))
    [v] = [v for v in p.vorgaenge.values() if v.fallart == "hausregel"]
    assert v.wert("personen_anwesend", "hausverwaltung") == "10"
    assert v.wert("personen_anwesend", "buchung") == "3"   # R3: 2 Erw. + 1 Kind
    assert "objektbetreuung/eigentuemer_antwort#1" in v.tickets


def test_befall_beleg_fotos_und_hygiene_gestrichene_kraft():
    """K5.9: `beleg_fotos` angenommen; Hygiene-Ticket nennt Folgeeinsatz auch bei vorher fertiger Kraft."""
    from pipeline import eingang
    from tests.conftest import N2, N3, R9
    p = bauen("mini", t("2026-11-28T09:10"), stufe2=False)
    # Frühere fertige Reinigung durch andere Kraft eintragen — gestrichene Kraft (Ida Wisch) muss trotzdem im Umplanen stehen
    p.reinigungsplan._jobs["job-alt-n2"] = {
        "id": "job-alt-n2", "wohnung": N2, "art": "housekeeping", "name": "Abreise",
        "geplant": t("2026-11-22T10:00"), "fertig": t("2026-11-22T13:00"),
        "status": "finished", "wer": "Andere Kraft", "res": None,
    }
    p.einliefern(eingang.nachricht(
        t("2026-11-28T09:15"), "gast", "Gast", "Bettwanzen", p.welt, reservierung=R9,
        verstanden={"fallart": "befall", "symptom": "schaedlinge",
                    "meldungen": [["defekt", "ja"], ["beleg_fotos", "ja"]]}))
    [v] = [v for v in p.vorgaenge.values() if v.fallart == "befall"]
    assert v.wert("beleg_fotos") == "ja"
    hygiene = v.tickets["reinigung/hygiene#1"]
    assert p.welt.wohnung(N3).name in hygiene.soll.detail("umplanen")


def test_zugang_fehlgeschlagen_dringlichkeit_gast_hoch():
    """K5.10: Zugang fehlgeschlagen protokolliert PRIO mit Gast hoch."""
    from pipeline import eingang
    from tests.conftest import R8
    p = bauen("mini", t("2026-11-28T23:45"), stufe2=False)
    p.einliefern(eingang.nachricht(
        t("2026-11-28T23:46"), "gast", "Gast", "Tür geht nicht auf", p.welt, reservierung=R8,
        verstanden={"probleme": [{"fallart": "zugang", "symptom": "zugang_fehlgeschlagen",
                                  "objekt": "zugang:apartment_door", "meldungen": [["defekt", "ja"]]}]}))
    assert any(z.art == "PRIO" and "Gast hoch" in z.text for z in p.protokoll.zeilen)
