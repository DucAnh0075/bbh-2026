"""Task 27: Zusagen und Check-Zeiten (Spec §19). Alles auf der Miniwelt.

M2: R3 reist 01.12. 10:00 ab, R18 reist 01.12. 15:00 an, Abreise-Reinigung 11:00,
Median 3 Std. N1: R8 reist 01.12. 11:00 ab, R19 reist 15:00 an, Reinigung 11:30,
Median 3,5 Std. N3: R10 reist 01.12. 11:00 ab, keine Anreise am selben Tag.
"""
import pytest

from pipeline import eingang
from pipeline.einstellungen import REPO
from pipeline.kern import bauen
from pipeline.workflows import checkzeiten, zusage
from tests.conftest import K4, M2, N1, R3, R8, R10, R18, R19, t

JOB_M2 = "90000004"
JOB_N1 = "90000007"


def neu(start):
    return bauen("mini", t(start), stufe2=False)


def sag(p, zeit, rolle, text, verstanden, absender=None, **kw):
    p.vorspulen(t(zeit))
    return p.einliefern(eingang.nachricht(t(zeit), rolle, absender or rolle.capitalize(), text,
                                          p.welt, verstanden=verstanden, **kw))


def vorgaenge(p, fallart):
    return [v for v in p.vorgaenge.values() if v.fallart == fallart]


def anliegen(p, zeit, res, art, wert):
    sag(p, zeit, "gast", "Anliegen", {"anliegen": [{"art": art, "wert": wert}]}, absender="Gast",
        reservierung=res)
    return vorgaenge(p, "checkzeiten")[-1]


def zusage_r8(p):
    sag(p, "2026-11-30T20:10", "team", "Spät-Checkout 12:30 ist in Ordnung.",
        {"zusagen": [{"art": "spaet_checkout", "wert": "12:30",
                      "abteilung": "gaestekommunikation"}]}, absender="Team", reservierung=R8)
    return vorgaenge(p, "zusage")[0]


def texte(p, res):
    return [n["text"] for n in p.aw.gast_nachrichten.get(res, [])]


def keys(v, praefix):
    return [k for k in v.tickets if k.startswith(praefix)]


def test_spaet_checkout_frei_bis_reinigungsstart():
    p = neu("2026-12-01T07:00")
    v = anliegen(p, "2026-12-01T08:00", R3, "spaet_checkout", "12:00")
    p.fakt(v.id, "reinigung_frueheste_start", "12:00", bezug=M2, rolle="reinigung",
           absender="Putzteam")
    assert any("bis 12:00 Uhr" in x and "Gern" in x for x in texte(p, R3))
    assert v.tickets[f"reinigung/verschieben/{R3}#1"].status == "erledigt"
    assert p.reinigungsplan.job(JOB_M2)["geplant"] == t("2026-12-01T12:00")
    assert keys(v, "finanzen/zusatz") == [] and keys(v, "gaestekommunikation/zahlungslink") == []
    assert keys(v, "reinigung/zusatzkraft") == []          # 12:00 + 3 Std. = 15:00 exakt
    assert R18 not in p.aw.gast_nachrichten


def test_spaet_checkout_gegenangebot():
    p = neu("2026-12-01T07:00")
    v = anliegen(p, "2026-12-01T08:00", R3, "spaet_checkout", "13:00")
    [text] = texte(p, R3)
    assert "13:00" in text and "bis 12:00 Uhr" in text
    assert "15:00" in text and "3 Stunden." in text            # Grund: Anreise und Dauer
    assert ".." not in text
    assert p.reinigungsplan.job(JOB_M2)["geplant"] == t("2026-12-01T12:00")
    assert keys(v, "finanzen/zusatz") == []


def test_zusage_verschiebt_reinigung():
    p = neu("2026-11-30T20:00")
    v = zusage_r8(p)
    assert v.tickets[f"reinigung/verschieben/{R8}#1"].status == "erledigt"
    assert p.reinigungsplan.job(JOB_N1)["geplant"] == t("2026-12-01T12:30")
    assert R8 not in p.aw.gast_nachrichten                    # das Team hat schon geantwortet
    assert v.wert("zusage_erfuellt", f"spaet_checkout/{R8}") == "ja"


def test_zusage_zu_knapp_zusatzkraft():
    p = neu("2026-11-30T20:00")
    v = zusage_r8(p)
    assert f"reinigung/zusatzkraft/{R8}#1" in v.tickets       # 15:00 − 12:30 < 3,5 Std.
    assert v.tickets[f"reinigung/zusatzkraft/{R8}#1"].status == "ausgefuehrt"
    assert any("16:00" in x for x in texte(p, R19))           # 12:30 + 3,5 Std.
    assert any(e["ticket"] and "zusatzkraft" in e["ticket"]
               for e in p.aw.posteingang.get("reinigung", []))


def test_fruehe_anreise_aus_reinigungsende():
    p = neu("2026-12-01T07:00")
    v = anliegen(p, "2026-12-01T08:00", R18, "frueh_checkin", "09:00")
    assert v.geschichte == R18
    p.fakt(v.id, "reinigung_frueheste_start", "12:00", bezug=M2, rolle="reinigung",
           absender="Putzteam")
    tipp = p.wissen.aktuell(K4)["text"]
    letzte = texte(p, R18)[-1]
    assert "ab 15:00 Uhr" in letzte and "09:00" in letzte    # 12:00 + 3 Std.
    assert tipp in letzte
    assert R3 not in p.aw.gast_nachrichten


def test_bereit_nachricht_nach_reinigung():
    p = neu("2026-12-01T07:00")
    v = anliegen(p, "2026-12-01T08:00", R18, "frueh_checkin", "09:00")
    p.vorspulen(t("2026-12-01T14:00"))
    p.einliefern(eingang.plan(t("2026-12-01T14:00"), "reinigung_fertig", p.welt, job=JOB_M2))
    assert keys(v, f"gaestekommunikation/info/{R18}/bereit") == []   # Scan fehlt noch
    p.vorspulen(t("2026-12-01T14:10"))
    for s in eingang.scan(REPO / "beispieldaten" / "scan_bereit.json", M2, t("2026-12-01T14:10"),
                          p.welt, reservierung=R18):
        p.einliefern(s)
    [key] = keys(v, f"gaestekommunikation/info/{R18}/bereit")
    assert v.tickets[key].status == "erledigt"
    assert any("bereit" in x for x in texte(p, R18))
    assert v.status == "erledigt"


def test_bereit_nicht_bei_altem_scan():
    p = neu("2026-12-01T07:00")
    v = anliegen(p, "2026-12-01T08:00", R18, "frueh_checkin", "09:00")
    p.vorspulen(t("2026-12-01T09:00"))
    for s in eingang.scan(REPO / "beispieldaten" / "scan_bereit.json", M2, t("2026-12-01T09:00"),
                          p.welt, reservierung=R18):
        p.einliefern(s)                                       # Scan vor dem Reinigungsende
    p.vorspulen(t("2026-12-01T14:00"))
    p.einliefern(eingang.plan(t("2026-12-01T14:00"), "reinigung_fertig", p.welt, job=JOB_M2))
    assert keys(v, f"gaestekommunikation/info/{R18}/bereit") == []


def test_partner_start_rechnet_neu():
    p = neu("2026-12-01T07:00")
    v = anliegen(p, "2026-12-01T08:00", R3, "spaet_checkout", "12:00")
    assert p.reinigungsplan.job(JOB_M2)["geplant"] == t("2026-12-01T12:00")
    p.vorspulen(t("2026-12-01T08:30"))
    p.fakt(v.id, "reinigung_frueheste_start", "12:30", bezug=M2, rolle="reinigung",
           absender="Putzteam")
    assert p.reinigungsplan.job(JOB_M2)["geplant"] == t("2026-12-01T12:30")
    assert v.tickets[f"reinigung/verschieben/{R3}#1"].status == "erledigt"     # alte bleibt
    assert v.tickets[f"reinigung/verschieben/{R3}#1.2"].status == "erledigt"
    assert f"reinigung/zusatzkraft/{R3}#1" in v.tickets       # 12:30 + 3 Std. > 15:00
    assert any("15:30" in x for x in texte(p, R18))
    assert len(texte(p, R3)) == 1                             # Angebot an R3 bleibt 12:00
    # Partner kann doch um 12:00: zurück auf die erste Verschiebung
    p.vorspulen(t("2026-12-01T09:00"))
    p.fakt(v.id, "reinigung_frueheste_start", "12:00", bezug=M2, rolle="reinigung",
           absender="Putzteam")
    assert p.reinigungsplan.job(JOB_M2)["geplant"] == t("2026-12-01T12:00")
    assert "ab 15:00 Uhr" in texte(p, R18)[-1]               # R18 erfährt die Änderung
    assert v.tickets[f"reinigung/zusatzkraft/{R3}#1"].status == "zurueckgezogen"


def _widerspruch(p):
    v = zusage_r8(p)
    p.vorspulen(t("2026-12-01T11:30"))
    zeilen = p.einliefern(eingang.plan(t("2026-12-01T11:30"), "reinigung_start", p.welt,
                                       job=JOB_N1))
    return v, zeilen


def test_reinigung_vor_zusage_widerspruch():
    p = neu("2026-11-30T20:00")
    v, _ = _widerspruch(p)
    key = f"reinigung/plan_beachten/{R8}#1"
    assert key in v.tickets and v.tickets[key].status == "ausgefuehrt"
    [text] = zusage.widersprueche(v, p._kontext())
    assert "11:30" in text and "12:30" in text


@pytest.mark.xfail(strict=True, reason="KERN-BEDARF: Kern schreibt workflow.widersprueche als WIDERSPR")
def test_reinigung_vor_zusage_widerspr_zeile():
    p = neu("2026-11-30T20:00")
    _, zeilen = _widerspruch(p)
    assert any(z.art == "WIDERSPR" and "12:30" in z.text for z in zeilen)


def test_gebuehr_wenn_kosten():
    p = neu("2026-12-01T07:00")
    v = anliegen(p, "2026-12-01T08:00", R10, "spaet_checkout", "14:00")
    zusatz = v.tickets[f"finanzen/zusatz/{R10}#1"]
    assert zusatz.soll.betrag_eur == 3 * checkzeiten._preis(p._kontext())   # 11:00 → 14:00
    assert zusatz.soll.detail("buchungsart") == "forderung"
    link = v.tickets[f"gaestekommunikation/zahlungslink/{R10}#1"]
    assert link.status == "erledigt"
    assert any(z["res"] == R10 for z in p.aw.zahlungslinks.values())
    assert v.tickets[f"zentrale_planung/sperre/{R10}#1"].status == "ausgefuehrt"
    assert any("Gebühr" in x for x in texte(p, R10))


def test_zusage_besitzer_ticket():
    p = neu("2026-11-30T20:00")
    sag(p, "2026-11-30T20:10", "team", "Wir rufen morgen an.",
        {"zusagen": [{"art": "rueckruf", "faellig": "2026-12-01T10:00",
                      "abteilung": "gaesteservice"}]}, absender="Team", reservierung=R8)
    v = vorgaenge(p, "zusage")[0]
    key = f"gaesteservice/zusage/rueckruf/{R8}#1"
    assert v.tickets[key].soll.frist == t("2026-12-01T10:00")
    p.erledigt(v.tickets[key].id, "angerufen")
    assert v.wert("zusage_erfuellt", f"rueckruf/{R8}") == "ja"
    assert v.status == "erledigt"


def test_anfrage_nach_zusage_doppelt_nichts():
    p = neu("2026-11-30T20:00")
    zusage_r8(p)
    sag(p, "2026-11-30T20:30", "gast", "Danke, also bis 12:30?",
        {"anliegen": [{"art": "spaet_checkout", "wert": "12:30"}]}, absender="Gast",
        reservierung=R8)
    [c] = vorgaenge(p, "checkzeiten")
    assert c.tickets == {}                                     # die Zusage trägt es
    assert c.wohnung_ids == [N1]


def test_kein_nachrechnen_nach_reinigung_fertig():
    """Fix-Runde 1: Nach `reinigung_fertig` ändert sich der Median; das darf weder neue
    Angebote noch neue Verschiebungen eines fertigen Auftrags auslösen."""
    p = neu("2026-12-01T07:00")
    v = anliegen(p, "2026-12-01T08:00", R3, "spaet_checkout", "13:00")
    assert anliegen(p, "2026-12-01T08:05", R18, "frueh_checkin", "09:00") is v
    vorher_r3, vorher_r18 = len(texte(p, R3)), len(texte(p, R18))
    p.vorspulen(t("2026-12-01T14:00"))
    zeilen = p.einliefern(eingang.plan(t("2026-12-01T14:00"), "reinigung_fertig", p.welt,
                                       job=JOB_M2))
    assert not [z for z in zeilen if z.art in ("NACHRICHT", "NEU")]
    assert len(texte(p, R3)) == vorher_r3 and len(texte(p, R18)) == vorher_r18
    assert keys(v, "reinigung/verschieben") == [f"reinigung/verschieben/{R3}#1"]
    assert p.reinigungsplan.job(JOB_M2)["geplant"] == t("2026-12-01T12:00")
    assert not [z for z in zeilen if z.art in ("ZURÜCK", "GEGENZUG")]
