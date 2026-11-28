"""Tests für `pipeline/welt.py`, Fassung 4, auf der Miniwelt 2 (V7, Spec §17.2, §17.3, §17.12, §21)."""
import dataclasses
import json

import pytest

from pipeline.welt import Welt
from tests.conftest import (
    K1, K2, K3, K4, K5, K6, M1, M2, M3, M4, N1, N2, N3, R1, R3, R6, R8, R13, R15, R17, R18, R19,
    SM1, SN1, t,
)


def _alles(obj) -> str:
    """Alle Felder eines Objekts als Text (für die Suche nach Klartext-Codes)."""
    if dataclasses.is_dataclass(obj):
        obj = dataclasses.asdict(obj)
    return json.dumps(obj, default=str, ensure_ascii=False)


def test_wissen_geerbt(welt):
    ids = [e["id"] for e in welt.wissen_fuer(M1)]
    assert K3 in ids and K4 in ids and K5 in ids
    assert ids.index(K5) < ids.index(K3) < ids.index(K4)   # Wohnung, Anlage, Stadt
    assert K1 not in ids and K2 not in ids and K6 not in ids
    assert [e["id"] for e in welt.wissen_fuer(N1)] == [K1]


def test_wissen_felder(welt):
    k2 = next(e for e in welt.wissen if e["id"] == K2)
    assert k2["titel"]
    assert k2["text"].startswith("WLAN:")
    assert k2["tags"] == ["wifi"]
    assert k2["ki_erlaubt"] is True
    assert k2["links"] == [M3]
    assert k2["revision"] == t("2025-06-12T10:00")


def test_codes_nur_im_tresor(welt):
    for feld in (welt.wohnungen, welt.schloesser, welt.wissen):
        assert "424242" not in _alles(feld)
    assert "424242" in welt.geheimnisse.values()
    assert welt.geheimnisse[f"code:{SN1}:{R8}"] == "424242"
    assert welt.geheimnisse[f"code:{SN1}:{R19}"] == "434343"


def test_default_code_und_wlan_im_tresor(welt):
    haus = [k for k in welt.geheimnisse if k.startswith("haus:8002.8103.8203:")]
    assert len(haus) == 1
    assert welt.geheimnisse[haus[0]] == "5555"
    assert welt.geheimnisse[f"wlan:{M3}"] == "probe-wlan-zz"
    schritte = _alles(welt.check_in_schritte(N1))
    assert "5555" not in schritte
    assert "defaultCode" not in schritte
    assert welt.check_in_schritte(N1)[0]["lock"]["geheimnis"] == haus[0]
    assert "probe-wlan-zz" not in _alles(welt.wohnungen)


def test_check_in_erbt_haustuer(welt):
    punkte = [s["accessPoint"] for s in welt.check_in_schritte(N1)]
    assert punkte[0] == "building_door"
    assert punkte[1:] == ["apartment_door", "apartment_door"]
    assert welt.check_in_schritte(N3) == []


def test_schloesser(welt):
    assert set(welt.schloesser) == {SN1, SM1}
    sn1 = welt.schloesser[SN1]
    assert sn1["batteryLevel"] == 9
    assert [c["res"] for c in sn1["codes"]] == [R8, R19]
    assert all("code" not in c for c in sn1["codes"])
    assert sn1["codes"][0]["geheimnis"] == f"code:{SN1}:{R8}"
    assert sn1["codes"][0]["bis"] == t("2026-12-01T11:00")
    assert [s["resourceId"] for s in welt.schloesser_fuer(N1)] == [SN1]
    assert [s["resourceId"] for s in welt.schloesser_fuer(M1)] == [SM1]
    assert welt.schloesser_fuer(N2) == []


def test_ausstattung_status(welt):
    m1 = welt.wohnung(M1)
    assert ("Washing machine", "out_of_order", "Teil bestellt, Liefertermin offen", "Bad", False) in m1.ausstattung_status
    assert m1.parken == "Stellplatz 3"
    assert m1.checkout_zeit == "10:00"
    baby = next(a for a in welt.wohnung(M2).ausstattung_status if a[0] == "Baby cot")
    assert baby[3] == "Abstellraum" and baby[4] is True
    assert welt.wohnung(N1).checkout_zeit == "11:00"


def test_land_plz(welt):
    assert welt.land(M1) == "AT"
    assert welt.land(N1) == "DE"
    assert welt.plz(M4) == "S-1"
    assert welt.plz(N3) == "N-1"


def test_reservierung_f4(welt):
    r6 = welt.reservierung(R6)
    assert r6.zahlstatus == "pending"
    assert r6.rechnung_an
    assert r6.zweck == "business"
    assert r6.kanal == "direct"
    assert r6.bezahlt == 0
    assert welt.reservierung(R3).extras == (("Pet fee", 40.0, "unpaid"),)
    assert welt.reservierung(R3).abreise_zeit == "10:00"
    assert welt.reservierung(R13).erstellt == t("2026-11-26T22:14")
    assert welt.reservierung(R13).kanal == "expedia"
    assert welt.reservierung(R1).zahlstatus == "awaiting_charge"
    assert welt.reservierung(R8).eta == "23:30"
    assert welt.reservierung(R15).eta == "01:00"
    assert welt.reservierung(R17).bezahlt == 400
    r18 = welt.reservierung(R18)   # R53: eine Nacht
    assert (r18.anreise.isoformat(), r18.abreise.isoformat(), r18.eta) == ("2026-12-01", "2026-12-02", "09:00")


def test_auftraege(welt):
    m2 = welt.auftraege_fuer(M2)
    assert len(m2) == 4
    assert m2[2]["res"] == "rsv-mini00000020"
    assert m2[2]["geplant"] == t("2026-11-28T11:00")
    assert m2[2]["fertig"] == t("2026-11-28T11:50")
    assert m2[3]["status"] == "not_started"
    m1 = welt.auftraege_fuer(M1)
    assert len(m1) == 1
    assert m1[0]["art"] == "maintenance"
    assert m1[0]["geplant"] is None
    n3 = [a for a in welt.auftraege_fuer(N3) if a["art"] == "maintenance"]
    assert n3[0]["notiz"] == "Therme gereinigt, Tausch empfohlen"
    assert {a["wer"] for a in welt.auftraege_fuer(N2)} == {"Ida Wisch"}


def test_gespraech_rollen(welt):
    assert [n["rolle"] for n in welt.gespraeche[R1]] == ["gast", "auto_reply"]
    assert [n["rolle"] for n in welt.gespraeche[R17]] == ["gast", "team", "gast"]
    assert welt.gespraeche[R17][1]["zeit"] == t("2026-11-12T12:45")
    assert welt.gespraeche[R3][2]["text"] == "Hallo??"


def test_schnappschuss_und_mails(welt):
    assert welt.schnappschuss == t("2026-11-28T10:00")
    assert len(welt.mails) == 4


def test_nachtdienst(welt):
    assert welt.nachtdienst(t("2026-11-28T23:30"))["name"] == "Nacht Telefon"
    assert welt.nachtdienst(t("2026-11-29T03:00"))["name"] == "Nacht Telefon"   # Schicht vom Samstag
    assert welt.nachtdienst(t("2026-12-02T01:00")) is None
    assert welt.nachtdienst(t("2026-11-28T12:00")) is None


def test_rufbereitschaft(welt):
    assert welt.rufbereitschaft("Nordstadt", t("2026-11-28T14:00"))["name"] == "Rufe Nord"
    assert welt.rufbereitschaft("Nordstadt", t("2026-12-02T14:00")) is None
    assert welt.rufbereitschaft("Südstadt", t("2026-11-29T14:00"))["name"] == "property_management_at"


def test_erreichbar(welt):
    installateur = welt.dienstleister("Südstadt", "sanitaer")
    assert welt.erreichbar(installateur, t("2026-11-28T09:00")) is True    # Sa 08–12
    assert welt.erreichbar(installateur, t("2026-11-28T13:00")) is False
    assert welt.erreichbar(installateur, t("2026-12-02T16:00")) is True
    assert welt.erreichbar(installateur, t("2026-11-29T10:00")) is False


def test_dienstleister_nach_gewerk(welt):
    assert welt.dienstleister("Nordstadt", "elektro")["name"] == "Elektro Beispiel"
    assert welt.dienstleister("Südstadt", "schaedlinge")["name"] == "Kammerjäger Süd"
    assert welt.dienstleister("Südstadt", "elektro") is None
    # Mit Zeit: auch außerhalb der Erreichbarkeit gibt es den Betrieb (Ticket statt „keiner da“).
    assert welt.dienstleister("Nordstadt", "heizung", t("2026-11-29T03:00"))["name"] == "Heizung Beispiel"


@pytest.mark.paket
def test_paket_f4_laedt(pack_dir):
    welt = Welt(pack_dir)
    assert len(welt.wissen) > 0
    assert welt.schnappschuss.hour == 10
    assert welt.schloesser
    codes = set(welt.geheimnisse.values())
    assert codes
    text = _alles(welt.wohnungen) + _alles(welt.schloesser)
    assert not any(c in text for c in codes if len(c) >= 4)
    for w in welt.wohnungen:
        welt.check_in_schritte(w)
        welt.wissen_fuer(w)
        welt.auftraege_fuer(w)
