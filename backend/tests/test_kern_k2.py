"""K2: Verdrahtung Wächter (R55, Gate, Gesprächsverlauf), Anliegen-Routing, Workflow-
Widersprüche (T27), Wissen (T29) und Zugang (K1-Concern). Miniwelt, alle Werte erfunden."""
from pipeline import eingang, waechter
from pipeline.ki import FesteKI
from pipeline.kern import bauen
from pipeline.vorlauf import vorlauf
from pipeline.workflows import defekt, wissenskonflikt, zugang
from tests.conftest import K1, N1, R1, R8, SN1, t

START = "2026-11-28T10:00"
KEIN = {"fallart": "kein_vorgang"}


def neu(ki=None, mit_vorlauf=True):
    p = bauen("mini", t(START), ki=ki, stufe2=False)
    if mit_vorlauf:
        vorlauf(p, text=False)
    return p


def sag(p, zeit, rolle, text, verstanden, res, absender=None):
    p.vorspulen(t(zeit))
    return p.einliefern(eingang.nachricht(t(zeit), rolle, absender or rolle, text, p.welt,
                                          reservierung=res, verstanden=verstanden))


def vorgaenge(p, fallart):
    return [v for v in p.vorgaenge.values() if v.fallart == fallart]


# ---------------------------------------------------------------- R55 / Gate

def test_waechter_vorgang_eroeffnet_bei_entdeckung():
    p = neu()
    [v] = vorgaenge(p, "doppelbuchung")
    assert v.eroeffnet_um == t(START)
    assert v.tagebuch[0].gemeldet_um < v.eroeffnet_um
    # Das Batterie-Ticket entsteht trotzdem aus dem Eintrag vor der Eröffnung (Runde ab 09:55).
    [z] = [o for o in vorgaenge(p, "zugang") if o.objekt == "zugang:apartment_door"]
    assert f"objektbetreuung/batterien/{SN1}#1" in z.tickets


def test_gate_ist_vorlauf_um():
    p = neu(mit_vorlauf=False)
    assert p.vorlauf_um is None and not waechter.aktiv(p)
    p.protokoll.schreiben("EINGANG", "vorlauf: von Hand")      # Zeile allein schaltet nichts
    assert not waechter.aktiv(p)
    vorlauf(p, text=False)
    assert p.vorlauf_um == t(START) and waechter.aktiv(p)


# ---------------------------------------------------------------- Anliegen-Routing

def test_anliegen_nicht_an_hinweis():
    p = neu()
    assert [v for v in vorgaenge(p, "hinweis") if v.geschichte == R1]
    sag(p, "2026-11-28T10:05", "gast", "Wir möchten stornieren.",
        {"anliegen": [{"art": "storno"}]}, R1)
    assert not [v for v in vorgaenge(p, "hinweis") if v.wert("anliegen", "storno")]
    assert [v for v in p.vorgaenge.values() if v.wert("anliegen", "storno")]


# ---------------------------------------------------------------- Gesprächsverlauf (W3)

def test_live_nachricht_im_verlauf_und_w3():
    p = neu()
    vorher = len(p.welt.gespraeche.get(R8, []))
    sag(p, "2026-11-28T10:05", "gast", "Der Code 4711 geht nicht, bitte melden!", KEIN, R8)
    liste = p.welt.gespraeche[R8]
    assert len(liste) == vorher + 1
    [n] = [x for x in liste if x["zeit"] == t("2026-11-28T10:05")]
    assert n["rolle"] == "gast"
    assert "4711" not in n["text"] and "[geheim:" in n["text"]
    key = f"gaestekommunikation/antworten/{R8}#1"
    [v] = [o for o in vorgaenge(p, "hinweis") if key in o.tickets]
    assert v.tickets[key].status != "erledigt"
    sag(p, "2026-11-28T10:08", "gaestekommunikation", "Wir kümmern uns sofort.", KEIN, R8,
        absender="Team")
    assert [x for x in p.welt.gespraeche[R8]
            if x["zeit"] == t("2026-11-28T10:08") and x["rolle"] == "gaestekommunikation"]
    assert v.wert("erledigt", key) == "ja"


def test_verlauf_nicht_doppelt():
    p = neu()
    vorher = len(p.welt.gespraeche[R1])
    p.einliefern(eingang.aus_verlauf(p.welt, R1, 0, verstanden=KEIN))
    assert len(p.welt.gespraeche[R1]) == vorher


# ---------------------------------------------------------------- T27 WIDERSPR

def test_workflow_widersprueche_einmal(monkeypatch):
    monkeypatch.setattr(defekt, "widersprueche",
                        lambda v, k: ["Reinigung beginnt vor der zugesagten Abreise"],
                        raising=False)
    p = neu(mit_vorlauf=False)
    dusche = {"fallart": "defekt", "symptom": "keine_heizung", "meldungen": [["defekt", "ja"]]}
    sag(p, "2026-11-28T10:00", "gast", "Heizung aus", dusche, R8)
    sag(p, "2026-11-28T10:10", "gast", "Immer noch kalt", dusche, R8)
    zeilen = [z for z in p.protokoll.zeilen
              if z.art == "WIDERSPR" and "zugesagten Abreise" in z.text]
    assert len(zeilen) == 1 and zeilen[0].vorgang_id is not None


# ---------------------------------------------------------------- T29 Wissen

def test_vorlauf_abgleich_und_stammdaten():
    konflikt = {"quelle_a": "Notiz der Wohnung", "zitat_a": "Ersatzschlüssel-Box im Fahrradraum",
                "quelle_b": K1, "zitat_b": "Ersatzschlüssel: Box im Fahrradraum",
                "thema": "zugang", "vorschlag": "Gültigen Code vor Ort prüfen", "sicher": False}
    ki = FesteKI(pruefungen={N1: [konflikt]})
    p = neu(ki=ki)
    assert f"pruefen:{N1}" in ki.aufrufe
    [v] = [o for o in vorgaenge(p, "wissenskonflikt") if o.wohnung_ids == [N1]]
    assert f"lead_objektbetreuung/wissen_klaeren/{K1}#1" in v.tickets
    assert v.faktenblatt["stammdaten"][N1].keys() >= {"plaetze", "haustiere_max"}
    assert wissenskonflikt.stoerungen in waechter.REGELN


# ---------------------------------------------------------------- K1: Zugang

def test_offline_ist_kein_fehlschlag():
    p = neu(mit_vorlauf=False)
    p.vorspulen(t("2026-11-29T01:00"))
    p.einliefern(eingang.geraet(t("2026-11-29T01:00"), "offline", SN1, p.welt, res=R8))
    [v] = [o for o in vorgaenge(p, "zugang") if o.objekt == "zugang:apartment_door"]
    assert zugang._fehlschlaege(v) == []
    assert f"objektbetreuung/batterien/{SN1}#1" in v.tickets
    assert not [k for k in v.tickets if "ersatzzugang" in k or "aufschliessen" in k
                or "schloss_pruefen" in k]
    p.einliefern(eingang.geraet(t("2026-11-29T01:05"), "code_ohne_schloss", SN1, p.welt, res=R8))
    assert len(zugang._fehlschlaege(v)) == 1
