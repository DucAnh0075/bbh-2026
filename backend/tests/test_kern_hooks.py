"""K1: Kern-Haken für Sonderweg (T20), Runde (T38), Scan-Nacharbeit (R41), Codewechsel (T28)
und Zugang (T30). Miniwelt, alle Werte erfunden."""
import json
import sys
import types
from pathlib import Path

from pipeline import eingang, kern
from pipeline.kern import bauen
from pipeline.workflows import information, sonderweg
from tests.conftest import M2, MAIL2, N1, R8, SN1, t

DATEN = Path(__file__).resolve().parent.parent / "beispieldaten"
TUER = "zugang:apartment_door"


def neu(start="2026-11-28T10:00"):
    return bauen("mini", t(start), stufe2=False)


def vorgaenge(p, fallart):
    return [v for v in p.vorgaenge.values() if v.fallart == fallart]


# ---------------------------------------------------------------- T20 Sonderweg

def test_sonderweg_fehlt_dann_nichts(monkeypatch):
    monkeypatch.delattr(sonderweg, "ergaenzen")
    p = neu()
    p.einliefern(eingang.nachricht(t("2026-11-28T10:00"), "gast", "Gast", "Heizung aus", p.welt,
                                   wohnung=N1, verstanden={"fallart": "defekt",
                                                           "symptom": "keine_heizung",
                                                           "meldungen": [["defekt", "ja"]]}))
    assert vorgaenge(p, "defekt")


# ---------------------------------------------------------------- T38 Runde

def test_runde_planen_nach_fixpunkt(monkeypatch):
    aufrufe = []
    modul = types.ModuleType("pipeline.runde")
    modul.planen = lambda p, jetzt: aufrufe.append((p, jetzt))
    monkeypatch.setitem(sys.modules, "pipeline.runde", modul)
    p = neu()
    p.einliefern(eingang.geraet(t("2026-11-28T10:00"), "akku", SN1, p.welt, prozent=9))
    assert aufrufe and aufrufe[-1] == (p, t("2026-11-28T10:00"))


def test_runde_fehlt_dann_nichts():
    assert kern._modul("pipeline.runde") is None or hasattr(kern._modul("pipeline.runde"), "planen")


# ---------------------------------------------------------------- R41 Scan-Nacharbeit

def scannen(p, datei, wohnung=M2, **kw):
    for s in eingang.scan(datei, wohnung, p.uhr.jetzt(), p.welt, **kw):
        p.einliefern(s)


def test_unklarer_raum_wird_fakt():
    p = neu("2026-12-05T10:00")
    scannen(p, DATEN / "scan_unklar.json")
    v = vorgaenge(p, "nicht_sauber")[0]
    assert v.wert("nachscan", "Bad") == "ja"


def test_unklar_ohne_raum_mit_punkten_allgemein(tmp_path):
    datei = tmp_path / "scan.json"
    datei.write_text(json.dumps({"verdict": "unklar", "summary": "Bilder fehlen", "issues": [],
                                 "checks": [{"item": "Herd", "status": "nicht_gesehen"}]}))
    p = neu("2026-12-05T10:00")
    scannen(p, datei)
    v = vorgaenge(p, "nicht_sauber")[0]
    assert v.wert("nachscan", "allgemein") == "ja"


def test_alter_scan_zaehlt_nicht():
    p = neu("2026-12-05T10:00")
    scannen(p, DATEN / "scan_nacharbeit.json")
    p.vorspulen(t("2026-12-05T12:00"))
    p.einliefern(eingang.plan(t("2026-12-05T12:00"), "reinigung_fertig", p.welt, wohnung=M2))
    p.vorspulen(t("2026-12-05T14:00"))
    start = len(p.protokoll.zeilen)
    scannen(p, DATEN / "scan_bereit.json", aufgenommen_um=t("2026-12-05T11:00"))
    v = vorgaenge(p, "nicht_sauber")[0]
    assert any(z.art == "IGNORIERT" and "veraltet" in z.text for z in p.protokoll.zeilen[start:])
    assert v.wert("bezugsfertig", M2) != "ja"
    assert v.status == "offen"
    # Ein Scan nach dem Reinigungsende zählt.
    scannen(p, DATEN / "scan_bereit.json", aufgenommen_um=t("2026-12-05T13:00"))
    assert v.wert("bezugsfertig", M2) == "ja"


def test_scan_vor_letztem_befund_zaehlt_nicht():
    p = neu("2026-12-05T10:00")
    p.einliefern(eingang.nachricht(t("2026-12-05T10:00"), "objektbetreuung", "OB", "Bad dreckig",
                                   p.welt, wohnung=M2,
                                   verstanden={"fallart": "nicht_sauber",
                                               "meldungen": [["defekt", "ja"]]}))
    scannen(p, DATEN / "scan_bereit.json", aufgenommen_um=t("2026-12-05T09:00"))
    v = vorgaenge(p, "nicht_sauber")[0]
    assert v.wert("bezugsfertig", M2) != "ja"


# ---------------------------------------------------------------- T28 Codewechsel

def test_codewechsel_mail_legt_code_ab():
    p = neu()
    m = next(m for m in p.welt.mails if m.get("id") == MAIL2)
    gf = {"ebene": "haus", "id": p.welt.wohnung(N1).haus, "von": "2026-12-01T00:00",
          "art": "code_wechsel"}
    p.einliefern(eingang.nachricht(t("2026-11-28T10:00"), "hausverwaltung", "HV",
                                   f"{m['subject']}\n{m['body']}", p.welt,
                                   verstanden={"gilt_fuer": gf}, quelle="mail"))
    assert p.tresor.hat(information.code_schluessel(gf))


# ---------------------------------------------------------------- T30 Zugang

def tuer(p):
    return next(v for v in vorgaenge(p, "zugang") if v.objekt == TUER)


def test_code_bestaetigt_ohne_bezug_gilt_fuer_ersatz():
    p = neu()
    p.einliefern(eingang.geraet(t("2026-11-28T10:00"), "akku", SN1, p.welt, prozent=9))
    v = tuer(p)
    p.fakt(v.id, "code_bestaetigt", "ja", rolle="lead_objektbetreuung")
    assert v.wert("code_bestaetigt", f"ersatz:{N1}") == "ja"


def test_ankunft_eta_wird_fakt():
    p = neu()
    p.einliefern(eingang.nachricht(
        t("2026-11-28T10:00"), "gast", "Gast", "Tür geht nicht, ich komme um 23:30", p.welt,
        reservierung=R8,
        verstanden={"ankunft_eta": "23:30",
                    "probleme": [{"fallart": "zugang", "symptom": "kein_zugang", "objekt": TUER,
                                  "meldungen": [["defekt", "ja"]]}]}))
    assert tuer(p).wert("ankunft_eta", R8) == "23:30"


def test_geraet_ereignis_als_fakt():
    p = neu()
    p.einliefern(eingang.geraet(t("2026-11-28T10:00"), "code_ohne_schloss", SN1, p.welt))
    assert tuer(p).wert("geraet_ereignis", SN1) == "code_ohne_schloss"


def test_offline_wie_akku():
    p = neu()
    p.einliefern(eingang.geraet(t("2026-11-28T10:00"), "offline", SN1, p.welt))
    v = tuer(p)
    assert v.symptom == "schloss_akku"
    assert v.wert("geraet_ereignis", SN1) == "offline"
    assert f"objektbetreuung/batterien/{SN1}#1" in v.tickets


# ---------------------------------------------------------------- Demo-Daten

def test_ersatzcode_im_tresor_nie_im_klartext():
    p = neu()
    assert p.tresor.hat(f"ersatz:{N1}")
    p.einliefern(eingang.geraet(t("2026-11-28T10:00"), "akku", SN1, p.welt, prozent=9))
    v = tuer(p)
    p.fakt(v.id, "code_bestaetigt", "ja", rolle="lead_objektbetreuung")
    p.einliefern(eingang.geraet(t("2026-11-28T23:46"), "code_ohne_schloss", SN1, p.welt))
    wert = p.tresor.einsetzen(f"{{geheim:ersatz:{N1}}}")
    assert wert and "{geheim:" not in wert
    assert all(wert not in z.text for z in p.protokoll.zeilen)
