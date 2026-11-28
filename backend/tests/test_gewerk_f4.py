"""Task 24: Symptom → Gewerk und Verzeichnis-Stichwörter (Spec §17.12, R42)."""
from pipeline import regeln
from pipeline.modell import SYMPTOME

GEWERKE = {"heizung", "sanitaer", "elektro", "geraete", "schaedlinge", "schloss", "reinigung",
           "objektbetreuung"}


def test_rauchmelder_an_objektbetreuung():
    assert regeln.GEWERK["rauchmelder"] == "objektbetreuung"


def test_gewerk_tabelle():
    erwartet = {
        "dusche_defekt": "sanitaer", "kein_wc": "sanitaer", "abfluss": "sanitaer",
        "therme_stoerung": "heizung", "keine_heizung": "heizung", "kein_warmwasser": "heizung",
        "kein_strom": "elektro", "geraet_defekt": "geraete", "kein_internet": "objektbetreuung",  # R52: Router/Objektbetreuung, nicht elektro
       
        "schaedlinge": "schaedlinge", "zugang_fehlgeschlagen": "objektbetreuung",
        "schloss_akku": "objektbetreuung", "abfluss_verstopft": "reinigung",
        "unsauber": "reinigung", "unsauber_verdacht": "reinigung",
    }
    for symptom, gewerk in erwartet.items():
        assert regeln.GEWERK[symptom] == gewerk, symptom


def test_nur_bekannte_gewerke():
    assert set(regeln.GEWERK.values()) <= GEWERKE
    for liste in regeln.VERZEICHNIS_GEWERK.values():
        assert set(liste) <= GEWERKE


def test_jedes_symptom_hat_ein_gewerk():
    fehlt = [s for s in SYMPTOME if s not in regeln.GEWERK]
    assert fehlt == []


def test_verzeichnis_r42():
    assert regeln.VERZEICHNIS_GEWERK["plumb"] == ("sanitaer", "geraete")
    assert regeln.VERZEICHNIS_GEWERK["heating"] == ("heizung",)
    assert regeln.VERZEICHNIS_GEWERK["boiler"] == ("heizung",)
    assert regeln.VERZEICHNIS_GEWERK["electric"] == ("elektro",)
    assert regeln.VERZEICHNIS_GEWERK["pest"] == ("schaedlinge",)
    assert regeln.VERZEICHNIS_GEWERK["lock"] == ("schloss",)
