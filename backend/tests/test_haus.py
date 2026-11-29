"""Task 17: Haus-Vorgang als Eltern, Kinder statt Zusammenführen (Spec §3.3 Regeln 4–7, §6).

Abweichungen vom Brief-Text, die aus späteren verbindlichen Entscheidungen folgen:
- R40: Nach der Behebung durch die Hausverwaltung sind die Kinder `geloest`; erst die
  Bestätigung ihres Gastes macht sie `erledigt`. Der Haus-Vorgang (kein Gast) wird sofort
  `erledigt`. `test_haus_behoben_schliesst_kinder` prüft beides.
- R36: Gast-Info-Schlüssel mit Stand enden auf `#r.<h>`; geprüft wird mit `startswith`.
"""
from datetime import timedelta

from pipeline import eingang
from pipeline.kern import bauen
from pipeline.workflows import gebaeude
from pipeline.zuordnen import HAUS_SYMPTOME, trennen
from tests.conftest import M1, M2, N1, N2, N3, R8, R9, R10, t

START = "2026-11-28T08:00"
WARMWASSER = {"fallart": "defekt", "symptom": "kein_warmwasser", "meldungen": [["defekt", "ja"]]}
HEIZUNG = {"fallart": "defekt", "symptom": "keine_heizung", "meldungen": [["defekt", "ja"]]}


def neu():
    return bauen("mini", t(START))


def sag(p, zeit, rolle, text, verstanden, **kw):
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), rolle, rolle.capitalize(), text, p.welt,
                          verstanden=verstanden, **kw)
    return p.einliefern(s)


def zwei_wohnungen(p, zweite="2026-11-28T09:00"):
    sag(p, "2026-11-28T08:15", "gast", "Kein Warmwasser.", WARMWASSER, reservierung=R9)
    sag(p, zweite, "gast", "Bei uns auch nicht.", WARMWASSER, reservierung=R8)


def schluessel(v, anfang):
    return [k for k in v.tickets if k.startswith(anfang)]


def test_haus_symptome():
    assert HAUS_SYMPTOME == {"kein_warmwasser", "keine_heizung", "kein_strom", "kein_internet"}


def test_zweite_wohnung_macht_haus_vorgang():
    p = neu()
    sag(p, "2026-11-28T08:15", "gast", "Kein Warmwasser.", WARMWASSER, reservierung=R9)
    assert p.vorgaenge[1].tickets["handwerker/auftrag#1"].status != "zurueckgezogen"
    sag(p, "2026-11-28T09:00", "gast", "Bei uns auch nicht.", WARMWASSER, reservierung=R8)
    assert sorted(p.vorgaenge) == [1, 2, 3]
    v1, v2, v3 = p.vorgaenge[1], p.vorgaenge[2], p.vorgaenge[3]
    assert v3.umfang == "haus" and v3.fallart == "gebaeude"
    assert v1.umfang == "wohnung" and v2.wohnung_ids == [N1] and v1.wohnung_ids == [N2]
    assert v1.ursache == 3 and v2.ursache == 3
    assert v1.tickets["handwerker/auftrag#1"].status == "zurueckgezogen"
    assert p.finanzbuch.zugesagt(1) == 0
    assert schluessel(v1, f"gaestekommunikation/info/{R9}/haus_stoerung#1")
    assert not schluessel(v2, "gaestekommunikation/info/")     # R8 zieht erst um 15:00 ein
    assert "objektbetreuung/hausverwaltung#1" in v3.tickets
    assert "handwerker/auftrag#1" not in v2.tickets


def test_kein_zeitfenster():
    p = neu()
    zwei_wohnungen(p, zweite="2026-11-28T23:40")
    assert p.vorgaenge[3].umfang == "haus"
    assert p.vorgaenge[1].ursache == 3 and p.vorgaenge[2].ursache == 3


def test_eigene_therme_bleibt_getrennt():
    p = neu()
    sag(p, "2026-11-28T08:15", "gast", "Keine Heizung.", HEIZUNG, reservierung=R9)
    sag(p, "2026-11-28T09:00", "gast", "Bei uns auch nicht.", HEIZUNG, reservierung=R10)
    assert sorted(p.vorgaenge) == [1, 2]
    assert all(v.umfang == "wohnung" and v.ursache is None for v in p.vorgaenge.values())
    assert p.vorgaenge[2].wohnung_ids == [N3]


def test_unbekannte_technik_nur_verknuepft():
    p = neu()
    sag(p, "2026-11-28T08:15", "gast", "Kein Warmwasser.", WARMWASSER, wohnung=M1)
    sag(p, "2026-11-28T09:00", "gast", "Bei uns auch nicht.", WARMWASSER, wohnung=M2)
    assert sorted(p.vorgaenge) == [1, 2]
    v1, v2 = p.vorgaenge[1], p.vorgaenge[2]
    assert 2 in v1.verknuepft and 1 in v2.verknuepft
    assert v1.ursache is None and v2.ursache is None
    assert all(v.umfang == "wohnung" for v in p.vorgaenge.values())


def test_mail_hausverwaltung():
    p = neu()
    sag(p, "2026-11-28T08:15", "hausverwaltung", "Heizung im Haus fällt aus.",
        {"fallart": "gebaeude", "symptom": "keine_heizung", "meldungen": []}, wohnung=N1)
    assert p.vorgaenge[1].umfang == "haus" and p.vorgaenge[1].fallart == "gebaeude"
    sag(p, "2026-11-28T09:00", "gast", "Keine Heizung.", HEIZUNG, reservierung=R9)
    assert p.vorgaenge[2].ursache == 1
    assert not schluessel(p.vorgaenge[2], "handwerker/auftrag")
    assert all("handwerker/auftrag" not in k for v in p.vorgaenge.values() for k in v.tickets)


def test_haus_behoben_schliesst_kinder():
    p = neu()
    zwei_wohnungen(p)
    p.vorspulen(t("2026-11-28T09:20"))
    p.fakt(3, "gebaeude_behoben", "ja", rolle="hausverwaltung", absender="Hausverwaltung")
    v1, v2, v3 = p.vorgaenge[1], p.vorgaenge[2], p.vorgaenge[3]
    assert v1.wert("defekt", N2) == "nein" and v2.wert("defekt", N1) == "nein"
    assert v1.geltend[("defekt", N2)].rolle == "system"
    assert schluessel(v1, f"gaestekommunikation/info/{R9}/behoben#1")
    assert v3.status == "erledigt" and v2.status == "erledigt"    # kein Gast da
    assert v1.status == "geloest"                                 # R40: Gast bestätigt noch
    p.fakt(1, "gast_bestaetigt", "ja", rolle="gast", absender="Gast")
    assert [p.vorgaenge[i].status for i in (1, 2, 3)] == ["erledigt"] * 3


def test_eskalation_60_min():
    p = neu()
    zwei_wohnungen(p)
    assert "objektbetreuung/leitung#1" not in p.vorgaenge[3].tickets
    p.vorspulen(t("2026-11-28T09:00") + timedelta(minutes=61))
    v3 = p.vorgaenge[3]
    assert "objektbetreuung/nachhaken#1" in v3.tickets
    assert "objektbetreuung/leitung#1" in v3.tickets
    assert v3.tickets["objektbetreuung/leitung#1"].soll.aktion == "frage"
    assert v3.tickets["objektbetreuung/leitung#1"].soll.detail("traeger") == "hausverwaltung"


def test_trennen():
    p = neu()
    zwei_wohnungen(p)
    v1 = p.vorgaenge[1]
    trennen(v1)
    assert v1.ursache is None
    p.durchrechnen(v1, p.uhr.jetzt())
    assert v1.tickets["handwerker/auftrag#1"].status != "zurueckgezogen"


def test_zwei_haeuser_in_einer_nachricht():
    p = neu()
    sag(p, "2026-11-28T08:15", "gast", "Keine Heizung.",
        {**HEIZUNG, "wohnungen": [N2, N3]})
    assert sorted(p.vorgaenge) == [1, 2]
    assert {tuple(v.wohnung_ids) for v in p.vorgaenge.values()} == {(N2,), (N3,)}
    assert p.vorgaenge[1].haus_id != p.vorgaenge[2].haus_id


def test_workflow_schnittstelle():
    assert {"gebaeude_behoben", "umfang_bestaetigt", "defekt"} <= gebaeude.FAKTEN
    for name in ("QUELLE", "FAKTEN", "soll", "erledigt", "meldet", "folgen", "abgeschlossen"):
        assert hasattr(gebaeude, name)


def test_umfang_bestaetigt_informiert_alle_gaeste_im_haus():
    p = neu()
    sag(p, "2026-11-28T16:00", "hausverwaltung", "Heizung im Haus fällt aus.",
        {"fallart": "gebaeude", "symptom": "keine_heizung", "meldungen": []}, wohnung=N1)
    v = p.vorgaenge[1]
    assert not schluessel(v, "gaestekommunikation/info/")
    p.fakt(1, "umfang_bestaetigt", "ja", rolle="hausverwaltung", absender="Hausverwaltung")
    for res in (R8, R9):
        assert schluessel(v, f"gaestekommunikation/info/{res}/haus_stoerung#1")
    p.fakt(1, "gebaeude_behoben", "ja", rolle="hausverwaltung", absender="Hausverwaltung")
    for res in (R8, R9):
        assert schluessel(v, f"gaestekommunikation/info/{res}/behoben#1")
    assert v.status == "erledigt"


def test_bezugstag_ist_tag_der_bestaetigung():
    p = neu()
    sag(p, "2026-11-28T10:00", "hausverwaltung", "Heizung im Haus fällt aus.",
        {"fallart": "gebaeude", "symptom": "keine_heizung", "meldungen": []}, wohnung=N1)
    p.fakt(1, "umfang_bestaetigt", "ja", rolle="hausverwaltung", absender="Hausverwaltung")
    v = p.vorgaenge[1]
    # R8 zieht erst um 15:00 ein, bekommt die Info aber (gleicher Tag)
    assert schluessel(v, f"gaestekommunikation/info/{R8}/haus_stoerung#1")
    p.vorspulen(t("2026-12-02T09:00"))
    p.fakt(1, "gebaeude_behoben", "ja", rolle="hausverwaltung", absender="Hausverwaltung")
    # der Bezugstag springt nicht: R9 (reist am 29.11. ab) bekommt trotzdem die Entwarnung
    for res in (R8, R9):
        assert schluessel(v, f"gaestekommunikation/info/{res}/behoben#1")
