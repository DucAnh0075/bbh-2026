"""Task 3: Tagebuch und Stand (Spec §3.4)."""
from pipeline.modell import Meldung, Signal, Vorgang
from pipeline.tagebuch import NUR_VON, RANG, eintragen, stand_berechnen
from tests.conftest import t

_zaehler = 0


def neuer_vorgang() -> Vorgang:
    return Vorgang(1, "defekt", "dusche_defekt", ["W"], "H", t("2026-12-03T09:00"))


def melde(v, fakt, wert, rolle, absender, zeit, bezug="W", gilt_ab=None, gueltig=None):
    global _zaehler
    _zaehler += 1
    signal = Signal(id=f"s{_zaehler}", zeit=t(zeit), quelle="chat", absender=absender, rolle=rolle)
    meldung = Meldung(fakt, wert, bezug, t(gilt_ab) if gilt_ab else None)
    return eintragen(v, meldung, signal, gueltig)


def test_gilt_ab_aendert_reihenfolge_nicht():
    v = neuer_vorgang()
    melde(v, "teil_im_lager", "nein", "lager", "Lager A", "2026-12-03T10:40", bezug="Mischbatterie")
    erg = melde(v, "teil_im_lager", "ja", "lager", "Lager A", "2026-12-03T11:05",
                bezug="Mischbatterie", gilt_ab="2026-12-02T12:00")
    assert erg.art == "korrektur"
    assert v.wert("teil_im_lager", "Mischbatterie") == "ja"
    eintrag = v.geltend[("teil_im_lager", "Mischbatterie")]
    assert eintrag.gilt_ab == t("2026-12-02T12:00")
    assert eintrag.gemeldet_um == t("2026-12-03T11:05")


def test_aussagezeit_statt_ankunft():
    v = neuer_vorgang()
    melde(v, "defekt", "ja", "handwerker", "Handwerker X", "2026-12-03T10:30")
    erg = melde(v, "defekt", "nein", "handwerker", "Handwerker X", "2026-12-03T10:10")
    assert v.wert("defekt", "W") == "ja"
    assert erg.art == "ohne_wirkung"
    assert [e.nr for e in v.tagebuch] == [1, 2]


def test_melden_darf_jeder():
    v = neuer_vorgang()
    melde(v, "defekt", "nein", "handwerker", "Handwerker X", "2026-12-03T12:00")
    erg = melde(v, "defekt", "ja", "gast", "Gast G", "2026-12-03T15:00")
    assert v.wert("defekt", "W") == "ja"
    assert erg.art == "neue_runde"
    assert v.runde == 2


def test_entwarnen_nach_rang():
    v = neuer_vorgang()
    melde(v, "defekt", "ja", "handwerker", "Handwerker X", "2026-12-03T10:00")
    erg = melde(v, "defekt", "nein", "gast", "Gast G", "2026-12-03T10:30")
    assert v.wert("defekt", "W") == "ja"
    assert erg.art == "ohne_wirkung"
    assert len(v.tagebuch) == 2
    assert v.widersprueche == []


def test_gast_korrigiert_sich():
    v = neuer_vorgang()
    melde(v, "defekt", "ja", "gast", "Gast G", "2026-12-03T09:00")
    erg = melde(v, "defekt", "nein", "gast", "Gast G", "2026-12-03T09:20")
    assert v.wert("defekt", "W") == "nein"
    assert erg.art == "korrektur"


def test_gleicher_rang_kein_kippen():
    v = neuer_vorgang()
    melde(v, "teil_im_lager", "ja", "lager", "Lager A", "2026-12-03T11:00", bezug="Mischbatterie")
    erg = melde(v, "teil_im_lager", "nein", "lager", "Lager B", "2026-12-03T11:10", bezug="Mischbatterie")
    assert v.wert("teil_im_lager", "Mischbatterie") == "ja"
    assert erg.art == "widerspruch"
    assert len(v.widersprueche) == 1
    bleibt, abgelehnt = v.widersprueche[0]
    assert (bleibt.absender, abgelehnt.absender) == ("Lager A", "Lager B")


def test_widerspruch_verschwindet_wenn_spaeterer_gilt():
    v = neuer_vorgang()
    melde(v, "teil_im_lager", "ja", "lager", "Lager A", "2026-12-03T11:00", bezug="Mischbatterie")
    melde(v, "teil_im_lager", "nein", "lager", "Lager B", "2026-12-03T11:10", bezug="Mischbatterie")
    erg = melde(v, "teil_im_lager", "nein", "lager", "Lager A", "2026-12-03T11:20", bezug="Mischbatterie")
    assert erg.art == "korrektur"
    assert v.wert("teil_im_lager", "Mischbatterie") == "nein"
    assert v.widersprueche == []


def test_wiedereroeffnet():
    v = neuer_vorgang()
    v.status = "erledigt"
    melde(v, "defekt", "nein", "handwerker", "Handwerker X", "2026-12-03T12:00")
    erg = melde(v, "defekt", "ja", "gast", "Gast G", "2026-12-03T14:00")
    assert erg.art == "neue_runde"
    assert v.status == "offen"
    assert v.runde == 2


def test_ignoriert():
    v = neuer_vorgang()
    erg = melde(v, "wetter", "schlecht", "gast", "Gast G", "2026-12-03T09:00", gueltig={"defekt"})
    assert erg.art == "ignoriert"
    assert "wetter" in erg.text
    assert v.tagebuch == []

    erg = melde(v, "umzug_zustimmung", "ja", "handwerker", "Handwerker X", "2026-12-03T09:10")
    assert erg.art == "ignoriert"
    assert "NUR_VON" in erg.text
    assert v.tagebuch == []


def test_immer_gueltig_trotz_gueltig_menge():
    v = neuer_vorgang()
    erg = melde(v, "erledigt", "ja", "system", "System", "2026-12-03T09:00", bezug="", gueltig={"defekt"})
    assert erg.art == "uebernommen"
    assert len(v.tagebuch) == 1


def test_bestaetigung_uebernimmt():
    v = neuer_vorgang()
    melde(v, "defekt", "ja", "gast", "Gast G", "2026-12-03T09:00")
    erg = melde(v, "defekt", "ja", "handwerker", "Handwerker X", "2026-12-03T10:00")
    assert erg.art == "uebernommen"
    erg = melde(v, "defekt", "nein", "gast", "Gast G", "2026-12-03T10:30")
    assert v.wert("defekt", "W") == "ja"
    assert erg.art == "ohne_wirkung"
    assert v.geltend[("defekt", "W")].rolle == "handwerker"
    assert v.seit[("defekt", "W")] == t("2026-12-03T09:00")


def test_bezug_trennt():
    v = neuer_vorgang()
    melde(v, "defekt", "ja", "gast", "Gast G", "2026-12-03T09:00", bezug="W1")
    melde(v, "defekt", "nein", "handwerker", "Handwerker X", "2026-12-03T09:10", bezug="W2")
    assert v.stand[("defekt", "W1")] == "ja"
    assert v.stand[("defekt", "W2")] == "nein"


def test_rang_r46_und_feste_rollen():
    assert RANG["funktion_ok"] == {"handwerker": 4, "hausverwaltung": 4, "objektbetreuung": 3,
                                   "scan": 3, "reinigung": 2, "gast": 1}
    assert NUR_VON["code_bestaetigt"] == {"lead_objektbetreuung", "mensch"}
    assert NUR_VON["gast_bestaetigt"] == {"gast"}
    assert NUR_VON["betrag_entschieden"] == {"lead_gaesteservice", "lead_objektbetreuung", "mensch"}
    # mensch entwarnt immer (Rang 9)
    v = neuer_vorgang()
    melde(v, "defekt", "ja", "handwerker", "Handwerker X", "2026-12-03T10:00")
    erg = melde(v, "defekt", "nein", "mensch", "Jonas", "2026-12-03T10:30")
    assert erg.art == "uebernommen"
    assert v.wert("defekt", "W") == "nein"
    assert v.seit[("defekt", "W")] == t("2026-12-03T10:30")


def test_stand_berechnen_ohne_einträge():
    assert stand_berechnen([]) == ({}, {}, [], {})


def _gast(v, wert, absender, res, zeit):
    global _zaehler
    _zaehler += 1
    signal = Signal(id=f"s{_zaehler}", zeit=t(zeit), quelle="chat", absender=absender,
                    rolle="gast", reservierung_id=res)
    return eintragen(v, Meldung("defekt", wert, "W"), signal)


def test_gast_ist_seine_buchung_nicht_sein_name():
    """K6, S09#4: „ist wieder da“ vom selben Gast zählt, auch wenn der Anzeigename abweicht."""
    v = neuer_vorgang()
    _gast(v, "ja", "Anna Beispiel", "R-1", "2026-12-03T10:00")
    erg = _gast(v, "nein", "A. Beispiel (WhatsApp)", "R-1", "2026-12-03T13:15")
    assert erg.art == "korrektur"
    assert v.wert("defekt", "W") == "nein" and v.widersprueche == []


def test_anderer_gast_anderer_name_bleibt_widerspruch():
    """Andere Buchung, anderer Name: gleicher Rang, kein Kippen (wie bisher)."""
    v = neuer_vorgang()
    _gast(v, "ja", "Anna Beispiel", "R-1", "2026-12-03T10:00")
    _gast(v, "nein", "Bert Muster", "R-2", "2026-12-03T13:15")
    assert v.wert("defekt", "W") == "ja" and len(v.widersprueche) == 1
