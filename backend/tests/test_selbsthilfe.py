"""Task 18a: Der Gast behebt selbst, Absage mit Anfahrt, Folgeaufgaben (Spec §6.2, §6.4).

Abweichungen vom Brief-Text, die aus späteren verbindlichen Entscheidungen folgen:
- R10 (neu): `absage` und `anfahrt` sind endgültig (`erledigt` mit dem Ausführen).
- R40: Entwarnt der Gast selbst und der Defekt kam nur von ihm, ist der Vorgang sofort `erledigt`.
"""
from tests.conftest import M1, t
from tests.test_kern import DUSCHE, arten, neu, sag, status

GERAET = {"fallart": "defekt", "symptom": "geraet_defekt", "meldungen": [["defekt", "ja"]]}


def selbst_repariert(p):
    """Gerät defekt, Handwerker unterwegs, dann entwarnt der Gast (09:40)."""
    sag(p, "2026-12-03T09:00", "gast", "Fernseher kaputt", GERAET)
    sag(p, "2026-12-03T09:30", "handwerker", "Bin unterwegs",
        {"meldungen": [["handwerker_unterwegs", "ja"]]}, vorgang=1)
    return sag(p, "2026-12-03T09:40", "gast", "Geht wieder", {"meldungen": [["defekt", "nein"]]},
               vorgang=1)


def test_gast_entwarnt_bestaetigten_defekt():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE)
    sag(p, "2026-12-03T09:30", "handwerker", "Defekt bestätigt", {"meldungen": [["defekt", "ja"]]},
        vorgang=1)
    sag(p, "2026-12-03T10:00", "gast", "Geht wieder", {"meldungen": [["defekt", "nein"]]}, vorgang=1)
    v = p.vorgaenge[1]
    assert v.stand[("defekt", M1)] == "ja"
    assert status(p, "handwerker/rueckfrage#1") == "ausgefuehrt"
    assert status(p, "handwerker/auftrag#1") == "ausgefuehrt"
    p.erledigt("V1/handwerker/rueckfrage#1", "komme trotzdem")
    assert status(p, "handwerker/rueckfrage#1") == "erledigt"


def test_absage_kostet_anfahrt():
    p = neu()
    zeilen = selbst_repariert(p)
    v = p.vorgaenge[1]
    assert status(p, "handwerker/auftrag#1") == "zurueckgezogen"
    assert p.finanzbuch.zugesagt(1) == 0
    assert status(p, "handwerker/absage#1") == "erledigt"
    assert p.finanzbuch.gebucht(1) == 180
    assert not arten(p.protokoll.zeilen, "BLOCKER")
    assert not arten(zeilen, "BLOCKER")
    assert v.status == "erledigt"


def test_folgeaufgaben_nach_selbstreparatur():
    p = neu()
    selbst_repariert(p)
    assert len(p.folgeaufgaben) == 2
    assert {f.abteilung for f in p.folgeaufgaben} == {"gaestekommunikation", "reinigung"}
    erste = next(f for f in p.folgeaufgaben if f.abteilung == "gaestekommunikation")
    assert erste.faellig == t("2026-12-03T13:40")
    assert all(f.wohnung_id == M1 and f.aus_vorgang == 1 for f in p.folgeaufgaben)
    assert len(arten(p.protokoll.zeilen, "FOLGE")) == 2


def test_ohne_handwerker_unterwegs_keine_anfahrt():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Fernseher kaputt", GERAET)
    sag(p, "2026-12-03T09:20", "gast", "Geht doch", {"meldungen": [["defekt", "nein"]]}, vorgang=1)
    assert p.finanzbuch.gebucht(1) == 0
    assert not [k for k in p.vorgaenge[1].tickets if "/absage" in k]


def test_wiederkehr_ist_runde_2():
    p = neu()
    selbst_repariert(p)
    sag(p, "2026-12-03T15:00", "gast", "Wieder kaputt", GERAET)
    v = p.vorgaenge[1]
    assert v.runde == 2
    assert "handwerker/auftrag#2" in v.tickets


def test_ursache_klaeren_ab_runde_2():
    p = neu()
    selbst_repariert(p)
    sag(p, "2026-12-03T15:00", "gast", "Wieder kaputt", GERAET)
    sag(p, "2026-12-03T16:00", "handwerker", "Behoben", {"meldungen": [["defekt", "nein"]]},
        vorgang=1)
    ursache = [f for f in p.folgeaufgaben if f.abteilung == "objektbetreuung"]
    assert len(ursache) == 1
    assert ursache[0].text.startswith("Ursache klären")


def test_therme_reset_kein_abschluss():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Therme Fehler",
        {"fallart": "defekt", "symptom": "therme_stoerung", "meldungen": [["defekt", "ja"]]})
    sag(p, "2026-12-03T09:20", "gast", "Reset hat geholfen", {"meldungen": [["defekt", "nein"]]},
        vorgang=1)
    v = p.vorgaenge[1]
    assert "handwerker/rueckfrage#1" in v.tickets
    assert v.status == "offen"
    assert p.folgeaufgaben == []


def test_extern_keine_nachsorge():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Kein Internet",
        {"fallart": "defekt", "symptom": "kein_internet", "meldungen": [["defekt", "ja"]]})
    sag(p, "2026-12-03T10:50", "objektbetreuung", "Störung beim Anbieter bis 13 Uhr",
        {"meldungen": [["ursache_extern", "anbieter"], ["dauer_bis", "13 Uhr"]]}, vorgang=1)
    sag(p, "2026-12-03T13:15", "gast", "Geht wieder", {"meldungen": [["defekt", "nein"]]}, vorgang=1)
    assert p.vorgaenge[1].status == "erledigt"
    assert p.folgeaufgaben == []


def test_fruehere_meldungen():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Fernseher kaputt", GERAET)
    sag(p, "2026-12-03T09:20", "gast", "Geht doch", {"meldungen": [["defekt", "nein"]]}, vorgang=1)
    sag(p, "2026-12-03T10:00", "gast", "Frage zur Abreise", {"fallart": "sonstiges"})
    assert p.vorgaenge[1].status == "erledigt"
    assert p.vorgaenge[2].fallart == "sonstiges"
    assert p.fruehere_meldungen(M1, ausser=2) == 1
