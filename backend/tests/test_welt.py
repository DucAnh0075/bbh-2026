"""Tests für `pipeline/welt.py` auf der Miniwelt (Vertrag V4)."""
from datetime import date

import pytest

from pipeline.welt import Welt
from tests.conftest import M1, M2, M3, M4, N1, N2, N3, R1, R3, R8, R11


def test_anzahl(welt):
    assert len(welt.wohnungen) == 7
    assert len(welt.reservierungen) == 19   # Miniwelt 2 (V7): R13, R15–R20
    assert welt.ist_paket is False
    assert len(welt.kennung) == 12


def test_ebenen(welt):
    w = welt.wohnung(M1)
    assert w.haus == "8001.8101.8201"
    assert w.anlage == "8001.8101"
    assert w.stadt == "Südstadt"
    assert welt.im_haus("8001.8101.8201") == [M1, M2, M3]
    assert welt.in_anlage("8002.8103") == [N1, N2, N3]
    assert welt.in_stadt("Südstadt") == [M1, M2, M3, M4]
    assert welt.wohnung(N3).haus == "8002.8103.8204"


def test_wohnung_felder(welt):
    w = welt.wohnung(M2)
    assert w.plaetze == 4
    assert w.betten == 2
    assert w.haustiere_max == 1
    assert w.babys_max == 1
    assert "Baby cot" in w.ausstattung


def test_unbekannt(welt):
    with pytest.raises(KeyError):
        welt.wohnung("unt-gibtsnicht")
    with pytest.raises(KeyError):
        welt.reservierung("rsv-gibtsnicht")


def test_reservierung(welt):
    r1 = welt.reservierung(R1)
    assert r1.wohnung_id == M1
    assert r1.anreise == date(2026, 12, 2)
    assert r1.abreise == date(2026, 12, 6)
    assert r1.erwachsene == 2
    assert r1.babys == 1
    assert r1.sprache == "it"
    assert r1.aktiv is True
    assert r1.nachtpreis == 120
    assert r1.anreise_zeit == "15:00"
    assert welt.reservierung(R3).haustiere == 1
    assert welt.reservierung(R11).aktiv is False


def test_preise(welt):
    assert welt.nachtpreis(M2) == 150
    assert welt.reinigungspreis(M1) == 70
    assert welt.reinigungspreis(N1) == 0


def test_aufloesen(welt):
    assert welt.aufloesen("S14", "wohnung") == M1
    assert welt.aufloesen("S14", "reservierung") == R1
    assert welt.aufloesen("S02", "reservierung") == R8
    assert welt.aufloesen(M3, "wohnung") == M3


def test_ereignis(welt):
    e = welt.ereignis("S04", 0)
    assert e["kind"] == "guest_message"
    assert e["text"] == "Die Dusche ist eiskalt und die Heizung auch."
    assert welt.aufloesen("S04", "wohnung") == N2


def test_mails(welt):
    assert [m["id"] for m in welt.mails] == ["mail-mini-0001", "mail-mini-0002", "mail-mini-0003", "mail-mini-0004"]


def test_teams(welt):
    assert welt.team("objektbetreuung", "Südstadt")["name"] == "property_management_at"
    assert welt.team("objektbetreuung", "Nordstadt")["name"] == "property_management_de"
    assert welt.team("gaestekommunikation", "Südstadt")["name"] == "guest_comm_de_at"
    assert welt.team("finanzen", "Nordstadt")["name"] == "finops"
    assert welt.team("gibtsnicht", "Nordstadt") is None
    assert welt.handwerker("Südstadt")["name"] == "Installateur Muster"
    assert welt.reinigung("Nordstadt")["name"] == "Putzteam Nord"


def test_dienstleister_nach_gewerk(welt):
    assert welt.dienstleister("Nordstadt", "elektro")["name"] == "Elektro Beispiel"
    assert welt.dienstleister("Südstadt", "schaedlinge")["name"] == "Kammerjäger Süd"
    assert welt.dienstleister("Südstadt", "elektro") is None
    assert welt.dienstleister("Nordstadt", "heizung")["name"] == "Heizung Beispiel"


def test_eigene_technik(welt):
    assert welt.eigene_technik(N1, "kein_warmwasser") is False
    assert welt.eigene_technik(N3, "keine_heizung") is True
    assert welt.eigene_technik(M1, "kein_warmwasser") is None
    assert welt.eigene_technik(M1, "keine_heizung") is False
    assert welt.eigene_technik(M3, "keine_heizung") is True
    assert welt.eigene_technik(M4, "keine_heizung") is None
    assert welt.eigene_technik(N3, "therme_stoerung") is True
    assert welt.eigene_technik(N1, "kein_internet") is None


def test_fehlende_dateien(tmp_path, welt):
    from pipeline.einstellungen import MINIWELT

    for name in ("properties.json", "units.json", "reservations.json", "people.json"):
        (tmp_path / name).write_text((MINIWELT / name).read_text(encoding="utf-8"), encoding="utf-8")
    w = Welt(tmp_path)
    assert w.mails == []
    assert w.ist_paket is True
    assert w.aufloesen("S14", "wohnung") == "S14"
    assert w.kennung == welt.kennung


@pytest.mark.paket
def test_paket_laedt(pack_dir):
    welt = Welt(pack_dir / "data")
    assert welt.ist_paket is True
    assert welt.wohnungen
    assert welt.aufloesen("S14", "wohnung").startswith("unt-")
