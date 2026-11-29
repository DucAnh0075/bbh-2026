import importlib.util
import json
from pathlib import Path

from pipeline.lager import preise_laden

_PFAD = Path(__file__).resolve().parent.parent / "werkzeug" / "preise_tavily.py"
_spec = importlib.util.spec_from_file_location("preise_tavily", _PFAD)
pt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pt)


def test_preise_im_text_findet_euro_im_bereich():
    text = "Ab 39,99 € bei A, B: €49 und C 1.200 EUR, Versand 4,95 €"
    assert pt.preise_im_text(text, 15, 200) == [39.99, 49.0]


def test_auswerten_median_und_quellen():
    antwort = {"answer": "Rund 40 €.",
               "results": [{"url": "https://a", "content": "nur 30 €"},
                           {"url": "https://b", "content": "kein Preis"},
                           {"url": "https://c", "content": "60 EUR"}]}
    assert pt.auswerten(antwort, 15, 200) == {"eur": 40.0, "treffer": 3,
                                              "quellen": ["https://a", "https://c"]}
    assert pt.auswerten({"results": []}, 15, 200) is None


def test_live_preise_nur_mit_schalter(tmp_path, monkeypatch):
    (tmp_path / "preise.json").write_text(json.dumps({"_h": "x", "Heizlüfter": 40, "anfahrt": 180}))
    (tmp_path / "preise_live.json").write_text(json.dumps({"_stand": "x", "Heizlüfter": {"eur": 29.9}}))
    monkeypatch.delenv("PREISE_LIVE", raising=False)
    assert preise_laden(tmp_path / "preise.json")["Heizlüfter"] == 40.0
    monkeypatch.setenv("PREISE_LIVE", "an")
    assert preise_laden(tmp_path / "preise.json") == {"Heizlüfter": 29.9, "anfahrt": 180.0}
