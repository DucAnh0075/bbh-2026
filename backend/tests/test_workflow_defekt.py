"""Task 9: Workflow „Defekt“, Gast-Information, „Sonstiges“ (Spec §3.6, §3.8, §3.9, §6.1)."""
from datetime import datetime

import pytest

from pipeline import workflows
from pipeline.einstellungen import REPO
from pipeline.kalender import Kalender
from pipeline.lager import preise_laden
from pipeline.modell import (
    AbteilungsTicket,
    Dringlichkeit,
    SollTicket,
    TagebuchEintrag,
    Vorgang,
    Weg,
)
from pipeline.tagebuch import stand_berechnen
from pipeline.workflows import defekt, gast_info, sonstiges
from pipeline.workflows.kontext import Kontext
from tests.conftest import M1, M2, R1, t

NEUN = "2026-12-03T09:00"


def dring(reparatur="mittel", ausweich=None, anbieten=False, res=R1) -> Dringlichkeit:
    return Dringlichkeit(reparatur=reparatur, gast="hoch", grund="test", gast_da=res is not None,
                         reservierung_id=res, ausweich_id=ausweich, umzug_anbieten=anbieten,
                         geprueft=[])


def _bezug(fakt: str, stand: dict, d: Dringlichkeit) -> str:
    art = {"defekt": "wohnung", "gefahr": "wohnung", "umzug_zustimmung": "ausweich",
           "umgezogen": "res", "zutritt": "res", "teil_im_lager": "teil",
           "teil_gekauft": "teil", "teil_verbaut": "teil"}.get(fakt, "")
    if art == "wohnung":
        return M1
    if art == "ausweich":
        return d.ausweich_id or ""
    if art == "res":
        return d.reservierung_id or ""
    if art == "teil":
        wert = stand.get("teil_noetig")
        return wert[0] if isinstance(wert, tuple) else (wert or "")
    return ""


def fall(stand: dict, d: Dringlichkeit, weg: str = "reparatur_jetzt",
         stufe_seit: datetime | None = None, symptom: str = "dusche_defekt") -> Vorgang:
    """Vorgang 1 auf M1. `stand`: Fakt oder (Fakt, Bezug) → Wert oder (Wert, Zeit, Rolle)."""
    v = Vorgang(id=1, fallart="defekt", symptom=symptom, wohnung_ids=[M1],
                haus_id="8001.8101.8201", eroeffnet_um=t(NEUN))
    eintraege: list[tuple[str, str, str, str, str]] = []
    alle = {"defekt": ("ja", NEUN, "gast"), **stand, "weg": (weg, NEUN, "objektbetreuung")}
    for schluessel, wert in alle.items():
        if isinstance(schluessel, tuple):
            fakt, bezug = schluessel
        else:
            fakt, bezug = schluessel, _bezug(schluessel, stand, d)
        if isinstance(wert, tuple):
            text, zeit, rolle = wert
        else:
            text, zeit, rolle = wert, NEUN, "objektbetreuung"
        eintraege.append((fakt, bezug, text, zeit, rolle))
    for nr, (fakt, bezug, text, zeit, rolle) in enumerate(eintraege, start=1):
        v.tagebuch.append(TagebuchEintrag(
            nr=nr, fakt=fakt, wert=text, bezug=bezug, rolle=rolle, absender=rolle,
            signal_id=f"s{nr}", gemeldet_um=t(zeit), gilt_ab=t(zeit)))
    v.stand, v.geltend, v.widersprueche, v.seit = stand_berechnen(v.tagebuch)
    v.dringlichkeit = d
    v.stufe_seit = stufe_seit or t(NEUN)
    v.weg = Weg(name=weg, grund="test", entscheider="objektbetreuung", wer="handwerker")
    return v


@pytest.fixture
def k(welt):
    return Kontext(welt=welt, kalender=Kalender(welt.reservierungen),
                   preise=preise_laden(REPO / "beispieldaten" / "preise.json"),
                   jetzt=t(NEUN), vorgaenge={})


def soll(v, k) -> dict[str, SollTicket]:
    return {s.schluessel: s for s in defekt.soll(v, k)}


def schluessel(s) -> set[str]:
    return set(s)


def info(s: dict, code: str, runde: int = 1) -> SollTicket:
    treffer = [x for key, x in s.items() if key.startswith(f"gaestekommunikation/info/{R1}/{code}#{runde}")]
    assert len(treffer) == 1, sorted(s)
    return treffer[0]


ALTES_ANGEBOT = f"gaestekommunikation/angebot/{R1}#1"


# ---------- Umzug ----------

def test_angebot_offen(k):
    v = fall({}, dring("mittel", M2, True), "umzug")
    s = soll(v, k)
    assert schluessel(s) == {"zentrale_planung/hold#1", ALTES_ANGEBOT,
                             "handwerker/auftrag#1", "finanzen/obligo#1"}
    hold = s["zentrale_planung/hold#1"]
    assert hold.detail("wohnung") == M2
    assert hold.detail("von") == "2026-12-03"
    assert hold.detail("bis") == "2026-12-06"
    assert s[ALTES_ANGEBOT].frist == t("2026-12-03T09:30")
    assert s[ALTES_ANGEBOT].detail("res") == R1
    assert s[ALTES_ANGEBOT].detail("text")
    auftrag = s["handwerker/auftrag#1"]
    assert auftrag.betrag_eur == 180
    assert auftrag.frist == t("2026-12-03T18:00")
    assert auftrag.detail("an") == "Installateur Muster"
    obligo = s["finanzen/obligo#1"]
    assert obligo.eltern == "handwerker/auftrag#1"
    assert obligo.betrag_eur == 180
    assert obligo.aktion == "buchung"
    assert obligo.detail("buchungsart") == "obligo"


def test_zugestimmt(k):
    v = fall({"umzug_zustimmung": ("ja", "2026-12-03T09:10", "gast")},
             dring("niedrig", M2, True), "umzug")
    s = soll(v, k)
    assert s["reinigung/bezugscheck#1"].detail("an") == "Putzteam Süd"
    assert s["reinigung/bezugscheck#1"].detail("wohnung") == M2
    assert s["reinigung/bezugscheck#1"].frist == t("2026-12-03T11:10")
    umbuchung = s["zentrale_planung/umbuchung#1"]
    assert umbuchung.startet == "nach_erledigung"
    assert umbuchung.endgueltig is True
    assert umbuchung.eltern == "reinigung/bezugscheck#1"
    assert umbuchung.detail("nach") == M2
    assert "zentrale_planung/hold#1" in s
    assert info(s, "umzug_geplant")
    assert ALTES_ANGEBOT not in s
    assert s["handwerker/auftrag#1"].frist == t("2026-12-09T12:00")
    assert ALTES_ANGEBOT in defekt.erledigt(v, k)


def test_kein_ausweich_dringend(k):
    v = fall({}, dring("dringend"), stufe_seit=t("2026-12-03T09:40"))
    v.tickets[ALTES_ANGEBOT] = AbteilungsTicket(
        id=f"V1/{ALTES_ANGEBOT}", vorgang_id=1,
        soll=SollTicket(ALTES_ANGEBOT, "gaestekommunikation", "angebot", "x"))
    s = soll(v, k)
    assert schluessel(s) == {"handwerker/auftrag#1", "finanzen/obligo#1",
                             f"gaestekommunikation/info/{R1}/umzug_abgesagt#1"}
    assert s["handwerker/auftrag#1"].frist == t("2026-12-03T09:55")
    assert s["handwerker/auftrag#1"].betrag_eur == 180
    assert s[f"gaestekommunikation/info/{R1}/umzug_abgesagt#1"].frist == t("2026-12-03T09:55")


def test_zuschlag_am_wochenende(k):
    v = fall({}, dring("dringend"), stufe_seit=t("2026-12-05T11:00"))
    assert soll(v, k)["handwerker/auftrag#1"].betrag_eur == 300


def test_schweigen_nachfassen(k):
    v = fall({("frist_abgelaufen", ALTES_ANGEBOT): "ja"}, dring("hoch", M2, True), "umzug")
    s = soll(v, k)
    assert f"gaestekommunikation/nachfassen/{R1}#1" in s
    assert s[f"gaestekommunikation/nachfassen/{R1}#1"].aktion == "auftrag"


# ---------- Teile ----------

TEIL = "Mischbatterie"


def test_teil_anfrage(k):
    v = fall({"teil_noetig": (TEIL, "2026-12-03T10:20", "handwerker")}, dring("dringend"))
    s = soll(v, k)
    assert s[f"lager/anfrage/{TEIL}#1"].frist == t("2026-12-03T10:40")
    assert s[f"lager/anfrage/{TEIL}#1"].aktion == "lageranfrage"
    assert f"handwerker/teilkauf/{TEIL}#1" not in s


def test_teil_frist_abgelaufen_kauf(k):
    v = fall({"teil_noetig": (TEIL, "2026-12-03T10:20", "handwerker"),
              ("frist_abgelaufen", f"lager/anfrage/{TEIL}#1"): "ja"}, dring("dringend"))
    s = soll(v, k)
    kauf = s[f"handwerker/teilkauf/{TEIL}#1"]
    assert kauf.teuer is True
    assert kauf.betrag_eur == 95
    assert kauf.eltern == "handwerker/auftrag#1"
    assert kauf.detail("teil") == TEIL
    ausgabe = s[f"finanzen/ausgabe/{TEIL}#1"]
    assert ausgabe.eltern == f"handwerker/teilkauf/{TEIL}#1"
    assert ausgabe.detail("buchungsart") == "ausgabe"


def test_teil_im_lager_ohne_kauf(k):
    v = fall({"teil_noetig": TEIL, "teil_im_lager": ("ja", NEUN, "lager")}, dring("dringend"))
    s = soll(v, k)
    assert s[f"lager/entnahme/{TEIL}#1"].aktion == "lagerentnahme"
    assert s[f"finanzen/verrechnung/{TEIL}#1"].betrag_eur == 95
    assert s[f"finanzen/verrechnung/{TEIL}#1"].eltern == f"lager/entnahme/{TEIL}#1"
    assert f"handwerker/teilkauf/{TEIL}#1" not in s
    assert f"lager/anfrage/{TEIL}#1" not in s
    assert s["handwerker/auftrag#1"].detail("teil") == "aus Lager"
    assert f"lager/anfrage/{TEIL}#1" in defekt.erledigt(v, k)


def test_teil_gekauft_dann_im_lager(k):
    v = fall({"teil_noetig": TEIL, "teil_gekauft": ("ja", NEUN, "handwerker"),
              "teil_im_lager": ("ja", NEUN, "lager")}, dring("dringend"))
    s = soll(v, k)
    kauf = s[f"handwerker/teilkauf/{TEIL}#1"]
    assert kauf.detail("hinweis") == "geht zurück"
    assert f"finanzen/ausgabe/{TEIL}#1" in s
    assert s[f"handwerker/rueckgabe/{TEIL}#1"].eltern == f"handwerker/teilkauf/{TEIL}#1"
    gutschrift = s[f"finanzen/gutschrift/{TEIL}#1"]
    assert gutschrift.betrag_eur == -95
    assert gutschrift.startet == "nach_erledigung"
    assert gutschrift.eltern == f"handwerker/rueckgabe/{TEIL}#1"
    assert gutschrift.detail("bezug_ticket") == f"finanzen/ausgabe/{TEIL}#1"
    assert f"lager/entnahme/{TEIL}#1" in s
    assert f"finanzen/verrechnung/{TEIL}#1" in s


def test_teil_verbaut_keine_rueckabwicklung(k):
    v = fall({"teil_noetig": TEIL, "teil_gekauft": ("ja", NEUN, "handwerker"),
              "teil_im_lager": ("ja", NEUN, "lager"),
              "teil_verbaut": ("ja", NEUN, "handwerker")}, dring("dringend"))
    s = soll(v, k)
    assert f"handwerker/teilkauf/{TEIL}#1" in s
    assert f"finanzen/ausgabe/{TEIL}#1" in s
    assert f"handwerker/rueckgabe/{TEIL}#1" not in s
    assert f"lager/entnahme/{TEIL}#1" not in s
    assert f"handwerker/teilkauf/{TEIL}#1" in defekt.erledigt(v, k)


def test_teil_ohne_katalogpreis_bucht_erst_nach_freigabe_mit_betrag():
    from pipeline import eingang
    from pipeline.kern import bauen

    teil = "Zündelektrode"
    p = bauen("mini", t("2026-12-03T08:55"), stufe2=False)
    p.einliefern(eingang.nachricht(
        t("2026-12-03T09:00"), "gast", "Gast", "Dusche kaputt", p.welt, reservierung=R1,
        verstanden={"fallart": "defekt", "symptom": "dusche_defekt",
                    "meldungen": [["defekt", "ja"]]}))
    v = p.vorgaenge[1]
    p.fakt(v.id, "teil_noetig", teil, rolle="handwerker", absender="Handwerker")
    p.fakt(v.id, "teil_im_lager", "nein", bezug=teil, rolle="lager", absender="Lager")
    kauf_key = f"handwerker/teilkauf/{teil}#1"
    ausgabe_key = f"finanzen/ausgabe/{teil}#1"
    assert v.tickets[kauf_key].status == "wartet_freigabe"
    assert v.tickets[kauf_key].soll.betrag_eur is None and v.tickets[kauf_key].soll.betrag_offen
    # Keine Kind-Buchung ohne Betrag (verhindert Finanzbuch-Absturz mit betrag=None).
    assert ausgabe_key not in v.tickets
    p.freigeben(v.tickets[kauf_key].id, "Lead", betrag=145.0)
    assert v.tickets[kauf_key].status == "ausgefuehrt"
    assert v.tickets[kauf_key].soll.betrag_eur == 145.0
    assert v.tickets[ausgabe_key].status == "erledigt"
    assert v.tickets[ausgabe_key].soll.betrag_eur == 145.0
    assert p.finanzbuch.gebucht(v.id) == 145.0


# ---------- Eigentümer ----------

def test_eigentuemer_anruf(k):
    v = fall({"kosten_eur": "450", "eigentuemer_limit_eur": "300"}, dring("hoch"))
    s = soll(v, k)
    assert s["objektbetreuung/eigentuemer_anruf#1"].aktion == "frage"
    assert "450" in s["objektbetreuung/eigentuemer_anruf#1"].ergebnis
    assert "handwerker/auftrag#1" not in s
    assert "finanzen/obligo#1" not in s
    assert info(s, "wir_klaeren")
    assert not [x for x in s if "/info/" in x and "wir_klaeren" not in x]


def test_notfall_ohne_eigentuemer(k):
    v = fall({"kosten_eur": "450", "eigentuemer_limit_eur": "300",
              "eigentuemer_erreichbar": "nein"}, dring("dringend"))
    s = soll(v, k)
    auftrag = s["handwerker/auftrag#1"]
    assert auftrag.detail("freigabe") == "leitung"
    assert auftrag.betrag_eur == 450
    assert "objektbetreuung/eigentuemer_info#1" in s
    assert "objektbetreuung/eigentuemer_anruf#1" not in s


def test_zutritt_verweigert(k):
    v = fall({"zutritt": ("nein", NEUN, "gast")}, dring("hoch"))
    s = soll(v, k)
    assert "objektbetreuung/zutritt#1" in s
    assert "handwerker/auftrag#1" not in s
    assert info(s, "wir_klaeren")


# ---------- Wege ----------

def test_weg_storno_behaelt_den_auftrag(k):
    v = fall({}, dring("dringend"), "storno")
    s = soll(v, k)
    assert "handwerker/auftrag#1" in s
    assert "finanzen/obligo#1" in s
    # Task 18b: das Storno-Angebot gehört jetzt zum Weg; sonst keine Gast-Information (R13a)
    assert not [x for x in s if x.startswith("gaestekommunikation/info/")]
    assert any(x.startswith("gaestekommunikation/storno_angebot/") for x in s)


def test_extern_anbieter(k):
    v = fall({"ursache_extern": "anbieter", "dauer_bis": "13 Uhr"}, dring("dringend"), "extern")
    s = soll(v, k)
    assert len(s) == 1
    nachricht = info(s, "extern_stoerung")
    assert nachricht.aktion == "nachricht"
    assert nachricht.endgueltig is True
    assert "13 Uhr" in nachricht.detail("text")


def test_extern_hausverwaltung(k):
    v = fall({"ursache_extern": "hausverwaltung"}, dring("dringend"), "extern")
    s = soll(v, k)
    assert "objektbetreuung/verfolgen#1" in s
    assert "handwerker/auftrag#1" not in s
    assert "noch offen" in info(s, "extern_stoerung").detail("text")


def test_neue_version_bei_neuer_dauer(k):
    v1 = fall({"ursache_extern": "anbieter", "dauer_bis": "13 Uhr"}, dring("dringend"), "extern")
    erstes = info(soll(v1, k), "extern_stoerung")
    v2 = fall({"ursache_extern": "anbieter", "dauer_bis": "17 Uhr"}, dring("dringend"), "extern")
    v2.tickets[erstes.schluessel] = AbteilungsTicket(
        id=f"V1/{erstes.schluessel}", vorgang_id=1, soll=erstes, status="erledigt")
    zweites = info(soll(v2, k), "extern_stoerung")
    assert zweites.schluessel != erstes.schluessel
    assert erstes.schluessel.startswith(f"gaestekommunikation/info/{R1}/extern_stoerung#1.")
    assert "17 Uhr" in zweites.detail("text")
    assert erstes.schluessel in defekt.erledigt(v2, k)


def test_reinigung_statt_handwerker(k):
    v = fall({}, dring("niedrig"), "reparatur_spaeter", symptom="abfluss_verstopft")
    s = soll(v, k)
    assert s["reinigung/behebung#1"].detail("an") == "Putzteam Süd"
    assert s["reinigung/behebung#1"].betrag_eur is None
    assert "handwerker/auftrag#1" not in s
    assert "finanzen/obligo#1" not in s
    assert defekt.meldet(v, "reinigung/behebung#1", "") == defekt.meldet(v, "handwerker/auftrag#1", "")


def test_rauchmelder_objektbetreuung_vor_ort(k):
    """K6, S06#P1 (Spec §17.10): Rauchmelder behebt die Objektbetreuung vor Ort, kein Handwerker."""
    v = fall({}, dring("niedrig"), "reparatur_spaeter", symptom="rauchmelder")
    s = soll(v, k)
    auftrag = s["objektbetreuung/behebung#1"]
    assert auftrag.abteilung == "objektbetreuung" and auftrag.vor_ort is True
    assert auftrag.nachweis == "defekt" and "foto" in auftrag.ergebnis
    assert "handwerker/auftrag#1" not in s and "finanzen/obligo#1" not in s
    assert info(s, "handwerker_kommt")
    assert defekt.meldet(v, "objektbetreuung/behebung#1", "") == defekt.meldet(v, "handwerker/auftrag#1", "")
    v = fall({"defekt": ("nein", "2026-12-03T10:00", "objektbetreuung")}, dring("niedrig"),
             "reparatur_spaeter", symptom="rauchmelder")
    assert "objektbetreuung/behebung#1" in defekt.erledigt(v, k)


def test_ueberbrueckung(k):
    v = fall({"ueberbrueckung": "Waschsalon um die Ecke"}, dring("niedrig"), "reparatur_spaeter",
             symptom="geraet_defekt")
    s = soll(v, k)
    assert "Waschsalon" in info(s, "ueberbrueckung").detail("text")


def test_weg_bestimmt_tickets(k):
    v = fall({}, dring("mittel", M2, True), "reparatur_jetzt")
    s = soll(v, k)
    assert "zentrale_planung/hold#1" not in s
    assert ALTES_ANGEBOT not in s


def test_behoben(k):
    v = fall({"defekt": ("nein", "2026-12-03T10:00", "handwerker")}, dring("hoch"))
    s = soll(v, k)
    assert len(s) == 1
    assert info(s, "behoben")
    assert "handwerker/auftrag#1" in defekt.erledigt(v, k)
    assert defekt.abgeschlossen(v, k) is True


def test_kind_eines_haus_vorgangs(k):
    v = fall({}, dring("dringend"), "extern")
    v.ursache = 5
    s = soll(v, k)
    assert len(s) == 1
    assert info(s, "haus_stoerung")


def test_runde_im_schluessel(k):
    v = fall({}, dring("dringend"))
    v.runde = 2
    assert "handwerker/auftrag#2" in soll(v, k)


def test_kein_dienstleister(k):
    v = fall({}, dring("dringend"), symptom="kein_strom")   # Südstadt hat keinen Elektriker
    s = soll(v, k)
    assert "objektbetreuung/dienstleister_finden/elektro#1" in s
    assert "handwerker/auftrag#1" not in s


def test_widerspruch_rueckfrage(k):
    v = fall({"teil_noetig": TEIL}, dring("dringend"))
    zwei = [
        TagebuchEintrag(90, "teil_im_lager", "ja", TEIL, "lager", "lager_a", "x1", t(NEUN), t(NEUN)),
        TagebuchEintrag(91, "teil_im_lager", "nein", TEIL, "lager", "lager_b", "x2",
                        t("2026-12-03T09:05"), t("2026-12-03T09:05")),
    ]
    v.tagebuch.extend(zwei)
    v.stand, v.geltend, v.widersprueche, v.seit = stand_berechnen(v.tagebuch)
    key = f"lager/klaerung/teil_im_lager/{TEIL}#1"
    s = soll(v, k)
    assert s[key].aktion == "frage"
    assert "lager_a meldet ja" in s[key].ergebnis
    assert key not in defekt.erledigt(v, k)
    assert defekt.meldet(v, key, "ja stimmt") == [
        defekt.Meldung("antwort", "ja stimmt", key)]
    v.tagebuch.append(TagebuchEintrag(92, "teil_im_lager", "ja", TEIL, "mensch", "leitung", "x3",
                                      t("2026-12-03T09:10"), t("2026-12-03T09:10")))
    v.stand, v.geltend, v.widersprueche, v.seit = stand_berechnen(v.tagebuch)
    v.tickets[key] = AbteilungsTicket(id=f"V1/{key}", vorgang_id=1, soll=s[key])
    assert key not in soll(v, k)
    assert key in defekt.erledigt(v, k)


def test_meldet_und_folgen(k):
    v = fall({"umzug_zustimmung": ("ja", "2026-12-03T09:10", "gast")},
             dring("niedrig", M2, True), "umzug")
    assert defekt.meldet(v, "handwerker/auftrag#1", "") == [defekt.Meldung("defekt", "nein", M1)]
    assert defekt.meldet(v, "finanzen/obligo#1", "") == []
    assert defekt.folgen(v, k) == []
    s = soll(v, k)
    v.tickets["zentrale_planung/umbuchung#1"] = AbteilungsTicket(
        id="V1/zentrale_planung/umbuchung#1", vorgang_id=1,
        soll=s["zentrale_planung/umbuchung#1"], status="erledigt")
    assert defekt.folgen(v, k) == [(1, defekt.Meldung("umgezogen", "ja", R1))]
    assert "zentrale_planung/hold#1" in defekt.erledigt(v, k)


# ---------- Gast-Information, Auswahl, Sonstiges ----------

def test_gast_info_text_und_sprache():
    assert gast_info.text("behoben", "it", wohnung="X") == gast_info.text("behoben", "en", wohnung="X")
    assert gast_info.text("extern_stoerung", "de") is not None   # fehlende Platzhalter → ""
    for code, sprachen in gast_info.VORLAGEN.items():
        assert set(sprachen) == {"de", "en"}, code


def test_fuer():
    assert workflows.fuer("defekt") is defekt
    assert workflows.fuer("gibt_es_nicht") is sonstiges


def test_sonstiges(k):
    v = Vorgang(id=1, fallart="sonstiges", symptom=None, wohnung_ids=[M1], haus_id="h",
                eroeffnet_um=t(NEUN))
    s = sonstiges.soll(v, k)
    assert [x.schluessel for x in s] == ["gaestekommunikation/frage#1"]
    assert s[0].aktion == "frage"
    assert sonstiges.abgeschlossen(v, k) is False
    v.stand[("antwort", "gaestekommunikation/frage#1")] = "erledigt per Telefon"
    assert "gaestekommunikation/frage#1" in sonstiges.erledigt(v, k)
    assert sonstiges.abgeschlossen(v, k) is True
    v2 = Vorgang(id=2, fallart="sonstiges", symptom=None, wohnung_ids=[], haus_id="",
                 eroeffnet_um=t(NEUN))
    v2.stand[("gast_unbekannt", "")] = "ja"
    assert "Buchungsnummer" in sonstiges.soll(v2, k)[0].ergebnis
