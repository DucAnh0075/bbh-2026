"""Task 12: Eingang (Signale bauen, Datei-Lader)."""
import json
from datetime import date
from pathlib import Path

from pipeline import eingang
from pipeline.modell import Meldung, Problem
from tests.conftest import M1, M2, N2, R1, R4, R9, t

DATEN = Path(__file__).resolve().parent.parent / "beispieldaten"


def test_nachricht_loest_auf(welt):
    s = eingang.nachricht(t("2026-12-03T09:00"), "gast", "Gast", "x", welt, reservierung="S14")
    assert s.reservierung_id == R1
    assert s.wohnung_id == M1
    assert s.vorverstanden is None
    assert s.quelle == "chat"
    assert s.id.startswith("chat-") and len(s.id) == len("chat-") + 10


def test_nachricht_mail_form(welt):
    s = eingang.nachricht(t("2026-12-03T09:00"), "hausverwaltung", "HV", "Betreff\nText", welt,
                          wohnung="S06", quelle="mail", verstanden={"meldungen": [["defekt", "ja", "S06"]]})
    assert s.quelle == "mail" and s.id.startswith("mail-")
    assert s.wohnung_id == M2
    assert s.vorverstanden.fallart == "sonstiges"
    assert s.vorverstanden.meldungen == [Meldung("defekt", "ja", M2)]


def test_verstanden(welt):
    s = eingang.nachricht(
        t("2026-12-03T09:00"), "gast", "Gast", "x", welt, reservierung="S14",
        verstanden={"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [
            ["defekt", "ja"], ["teil_im_lager", "ja", "Mischbatterie", "2026-12-02T12:00"]]},
    )
    vs = s.vorverstanden
    assert vs.klar is True
    assert vs.fallart == "defekt" and vs.symptom == "dusche_defekt"
    assert len(vs.meldungen) == 2
    assert vs.meldungen[0] == Meldung("defekt", "ja")
    assert vs.meldungen[1].bezug == "Mischbatterie"
    assert vs.meldungen[1].gilt_ab == t("2026-12-02T12:00")


def test_verstanden_probleme(welt):
    s = eingang.nachricht(
        t("2026-12-03T09:00"), "gast", "Gast", "x", welt, reservierung="S14",
        verstanden={"probleme": [
            {"fallart": "defekt", "symptom": "geraet_defekt", "objekt": "geraet:Washing machine",
             "meldungen": [["defekt", "ja", "geraet:Washing machine"]]},
            {"fallart": "defekt", "symptom": "kein_zugang", "objekt": "zugang:garage"},
        ]},
    )
    probleme = s.vorverstanden.probleme
    assert probleme[0] == Problem("defekt", "geraet_defekt", "geraet:Washing machine",
                                  (Meldung("defekt", "ja", "geraet:Washing machine"),))
    assert probleme[1] == Problem("defekt", "kein_zugang", "zugang:garage")


def test_gleiche_id(welt):
    a = eingang.nachricht(t("2026-12-03T09:00"), "gast", "Gast", "x", welt, reservierung="S14")
    b = eingang.nachricht(t("2026-12-03T09:00"), "gast", "Gast", "x", welt, reservierung="S14")
    c = eingang.nachricht(t("2026-12-03T09:00"), "gast", "Gast", "y", welt, reservierung="S14")
    assert a.id == b.id
    assert a.id != c.id


def test_zeitzone_normalisiert(welt):
    s = eingang.nachricht("2026-12-03T08:00:00+00:00", "gast", "Gast", "x", welt)
    assert s.zeit == t("2026-12-03T09:00")
    assert eingang.nachricht("2026-12-03T09:00", "gast", "Gast", "x", welt).zeit == t("2026-12-03T09:00")


def test_fakt():
    s = eingang.fakt(t("2026-12-03T09:00"), 1, "weg", "reparatur_jetzt", "mensch", "Leitung")
    assert s.quelle == "klick" and s.vorgang_id == 1 and s.rolle == "mensch"
    assert s.vorverstanden.meldungen == [Meldung("weg", "reparatur_jetzt")]
    r = eingang.fakt(t("2026-12-03T09:00"), 1, "teil_im_lager", "ja", "lager", "Lager",
                     bezug="Mischbatterie", gilt_ab="2026-12-02T12:00")
    assert r.vorverstanden.meldungen == [Meldung("teil_im_lager", "ja", "Mischbatterie", t("2026-12-02T12:00"))]
    assert r.id != s.id


def test_kalender(welt):
    s = eingang.kalender(t("2026-12-03T09:00"), "buchung", wohnung="S06",
                         von=date(2026, 12, 4), bis=date(2026, 12, 6), welt=welt)
    assert s.quelle == "kalender" and s.rolle == "kalender"
    assert s.daten == {"art": "buchung", "wohnung": M2, "von": date(2026, 12, 4),
                       "bis": date(2026, 12, 6), "reservierung": None}
    st = eingang.kalender(t("2026-12-03T09:00"), "storno", reservierung="S14", welt=welt)
    assert st.daten["reservierung"] == R1 and st.daten["wohnung"] == M1
    assert st.id != s.id


def test_scan_schaden(welt):
    signale = eingang.scan(DATEN / "scan_schaden.json", "S06", t("2026-12-03T09:40"), welt)
    assert len(signale) == 1
    s = signale[0]
    assert (s.quelle, s.rolle, s.absender) == ("scan", "scan", "Scan")
    vs = s.vorverstanden
    assert vs.fallart == "defekt"
    assert vs.symptom == "schaden"
    assert vs.wohnung_ids == [M2]
    assert s.wohnung_id == M2
    assert Meldung("defekt", "ja", M2) in vs.meldungen
    assert Meldung("bezugsfertig", "nein", M2) in vs.meldungen
    assert all(m.fakt != "gefahr" for m in vs.meldungen)
    assert s.text == "Wasserfleck an der Decke über der Dusche, Putz löst sich"


def test_scan_schimmel_hoch(welt, tmp_path):
    datei = tmp_path / "check.json"
    datei.write_text(json.dumps({"verdict": "nacharbeiten", "issues": [
        {"kind": "schaden", "severity": "niedrig", "room": "Flur", "description": "Kratzer"},
        {"kind": "schimmel", "severity": "hoch", "room": "Bad", "description": "Schimmel in der Fuge"}]}))
    [s] = eingang.scan(datei, M2, t("2026-12-03T09:40"), welt)
    assert s.vorverstanden.symptom == "schimmel"
    assert Meldung("gefahr", "ja", M2) in s.vorverstanden.meldungen
    assert s.text == "Kratzer; Schimmel in der Fuge"


def test_scan_nacharbeit(welt):
    signale = eingang.scan(DATEN / "scan_nacharbeit.json", M2, t("2026-12-03T09:40"), welt)
    assert len(signale) == 1
    vs = signale[0].vorverstanden
    assert vs.fallart == "nicht_sauber"
    assert vs.symptom == "unsauber"
    assert Meldung("defekt", "ja", M2) in vs.meldungen
    assert Meldung("bezugsfertig", "nein", M2) in vs.meldungen


def test_scan_nur_fehlt(welt, tmp_path):
    datei = tmp_path / "check.json"
    datei.write_text(json.dumps({"verdict": "nacharbeiten", "issues": [
        {"kind": "fehlt", "severity": "mittel", "room": "Bad", "description": "Keine Handtücher"}]}))
    [s] = eingang.scan(datei, M2, t("2026-12-03T09:40"), welt)
    assert s.vorverstanden.symptom == "fehlt"


def test_scan_bereit(welt):
    signale = eingang.scan(DATEN / "scan_bereit.json", M2, t("2026-12-03T09:40"), welt)
    assert len(signale) == 1
    vs = signale[0].vorverstanden
    assert vs.fallart == "kein_vorgang"
    assert Meldung("bezugsfertig", "ja", M2) in vs.meldungen


def test_scan_traegt_buchung_auftrag_zeit(welt):
    [s] = eingang.scan(DATEN / "scan_bereit.json", M2, t("2026-12-03T09:40"), welt,
                       reservierung=R4, auftrag="V1/reinigung/nacharbeit#1",
                       aufgenommen_um="2026-12-03T09:30")
    assert s.res_bezug == R4
    assert s.auftrag_bezug == "V1/reinigung/nacharbeit#1"
    assert s.aufgenommen_um == t("2026-12-03T09:30")
    assert s.reservierung_id is None
    [ohne] = eingang.scan(DATEN / "scan_bereit.json", M2, t("2026-12-03T09:40"), welt)
    assert ohne.aufgenommen_um == t("2026-12-03T09:40")
    assert ohne.id != s.id


def test_scan_unklar(welt):
    signale = eingang.scan(DATEN / "scan_unklar.json", M2, t("2026-12-03T09:40"), welt)
    assert len(signale) == 1
    s = signale[0]
    vs = s.vorverstanden
    assert vs.fallart == "nicht_sauber"
    assert Meldung("bezugsfertig", "nein", M2) in vs.meldungen
    assert all(m.fakt != "defekt" for m in vs.meldungen)
    assert s.daten["verdict"] == "unklar"
    assert s.daten["nachscan_raeume"] == ["Bad"]


def test_scan_echtes_format(welt, tmp_path):
    """Form von room-scan `check.py`: summary, rooms_seen, checks[], frames_sent, usage."""
    datei = tmp_path / "check.json"
    datei.write_text(json.dumps({
        "verdict": "nacharbeiten", "summary": "Krümel", "rooms_seen": ["Küche"],
        "checks": [
            {"item": "Böden sauber", "status": "problem", "frame": 3, "note": "Krümel"},
            {"item": "Bad sauber", "status": "nicht_gesehen", "frame": -1, "note": ""},
        ],
        "issues": [{"kind": "sauberkeit", "severity": "niedrig", "room": "Küche",
                    "description": "Krümel auf dem Boden", "frame": 3}],
        "frames_sent": [0, 3, 7], "usage": {"model": "x", "cost_usd": 0.1},
    }, ensure_ascii=False), encoding="utf-8")
    [s] = eingang.scan(datei, M2, t("2026-12-03T09:40"), welt)
    assert s.vorverstanden.fallart == "nicht_sauber"
    assert s.daten["nachscan_punkte"] == ["Bad sauber"]
    assert s.daten["rooms_seen"] == ["Küche"]


def test_scan_schaden_und_sauberkeit(welt, tmp_path):
    datei = tmp_path / "check.json"
    datei.write_text(json.dumps({"verdict": "nacharbeiten", "issues": [
        {"kind": "schaden", "severity": "mittel", "room": "Bad", "description": "Riss"},
        {"kind": "sauberkeit", "severity": "niedrig", "room": "Küche", "description": "Krümel"}]}))
    signale = eingang.scan(datei, M2, t("2026-12-03T09:40"), welt)
    assert [s.vorverstanden.fallart for s in signale] == ["defekt", "nicht_sauber"]
    assert len({s.id for s in signale}) == 2


def test_transkript(welt):
    s = eingang.transkript(DATEN / "transkript_beispiel.json", t("2026-12-03T09:00"), welt)
    assert s.quelle == "voice"
    assert s.rolle == "gast"
    assert s.reservierung_id == R1
    assert s.wohnung_id == M1
    assert s.vorverstanden is None
    assert s.text == "Hallo, bei uns kommt in der Dusche nur kaltes Wasser."


def test_transkript_mitarbeiter(welt, tmp_path):
    datei = tmp_path / "t.json"
    datei.write_text(json.dumps({"transkript": "Rückruf", "sprecher": "mitarbeiter", "wohnung": "S06"}))
    s = eingang.transkript(datei, t("2026-12-03T09:00"), welt)
    assert s.rolle == "gaestekommunikation"
    assert s.wohnung_id == M2


def test_aus_paket_miniwelt(welt):
    s = eingang.aus_paket(welt, "S04", 0)
    assert s.rolle == "gast"
    assert s.wohnung_id == N2
    assert s.reservierung_id == R9
    assert s.zeit == t("2026-11-28T10:40")
    assert s.text == welt.ereignis("S04", 0)["text"]
    assert s.vorverstanden is None


def test_gilt_fuer_situationsnummer(welt):
    """K5: `gilt_fuer.id` als Situationsnummer → Haus/PLZ/Wohnung der Situation."""
    w = welt.wohnung(M2)
    for ebene, erwartet in (("haus", w.haus), ("plz", w.plz), ("anlage", w.anlage), ("wohnung", M2)):
        s = eingang.nachricht(t("2026-12-03T09:00"), "hausverwaltung", "HV", "x", welt, quelle="mail",
                              verstanden={"gilt_fuer": {"ebene": ebene, "id": "S06", "art": "wartung"}})
        assert s.vorverstanden.gilt_fuer["id"] == erwartet
    s = eingang.nachricht(t("2026-12-03T09:00"), "hausverwaltung", "HV", "x", welt, quelle="mail",
                          verstanden={"gilt_fuer": {"ebene": "haus", "id": w.haus}})
    assert s.vorverstanden.gilt_fuer["id"] == w.haus


def test_aus_paket_refs_buchung(welt, monkeypatch):
    """K5: Nennt das Ereignis eine Buchung (`refs.reservationResourceId`), gehört es zu ihr."""
    original = welt.ereignis
    ereignis = {**original("S04", 0), "refs": {"reservationResourceId": R4}}
    monkeypatch.setattr(welt, "ereignis", lambda s, i: ereignis)
    s = eingang.aus_paket(welt, "S04", 0)
    assert s.reservierung_id == R4
    assert s.wohnung_id == welt.reservierung(R4).wohnung_id
    ereignis["refs"] = {"reservationResourceId": "rsv-unbekannt"}
    s = eingang.aus_paket(welt, "S04", 0)
    assert s.reservierung_id == R9 and s.wohnung_id == N2
