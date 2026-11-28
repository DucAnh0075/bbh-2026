"""Task 40: Stufe 0 Fassung 4 (v2), Stufe 5 Abgleich, Prüf-Kontext mit Tokens (Spec §21, §22, §33).

Kein Live-Aufruf: Fake-Client unter `tmp_path`. Alle Werte erfunden (Miniwelt).
"""
import json
import re
from types import SimpleNamespace

import pytest

pytest.importorskip("google.genai")

from pipeline import gemini, ki_kontext  # noqa: E402
from pipeline.einstellungen import Einstellungen  # noqa: E402
from pipeline.gemini import PROMPT_VERSION, SCHEMA_PRUEFEN, SCHEMA_VERSTEHEN, GeminiKI  # noqa: E402
from pipeline.modell import Anliegen, Behauptung, Signal, Zusage  # noqa: E402
from tests.conftest import M1, M2, N1, R1, t  # noqa: E402


class FakeClient:
    def __init__(self, antwort):
        self.text = json.dumps(antwort, ensure_ascii=False)
        self.aufrufe: list[dict] = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.aufrufe.append({"model": model, "contents": contents, "config": config})
        return SimpleNamespace(text=self.text,
                               candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))])


def einst(modus="aufnehmen"):
    return Einstellungen(pack_dir=None, privat_dir=None, gemini_key="test",
                         gemini_modell="gemini-4-neon", gemini_ausweich="gemini-4-hydrogen",
                         gemini_modus=modus)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(gemini, "REPO", tmp_path)
    return tmp_path


def _flach(schema):
    text = json.dumps(schema)
    assert "$ref" not in text and "anyOf" not in text and "oneOf" not in text
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])


def test_schema_verstehen_f4():
    assert PROMPT_VERSION == "v2"
    _flach(SCHEMA_VERSTEHEN)
    _flach(SCHEMA_PRUEFEN)
    p = SCHEMA_VERSTEHEN["properties"]
    for feld in ("probleme", "zusagen", "behauptungen", "anliegen", "gilt_fuer",
                 "frist_genannt", "ankunft_eta"):
        assert feld in p
    assert set(p["probleme"]["items"]["required"]) == {"fallart", "symptom", "objekt", "meldungen"}
    assert "spaet_checkout" in p["zusagen"]["items"]["properties"]["art"]["enum"]
    assert "auto_reply" in p["behauptungen"]["items"]["properties"]["quelle"]["enum"]
    assert "parken" in p["anliegen"]["items"]["properties"]["art"]["enum"]
    assert "haus" in p["gilt_fuer"]["properties"]["ebene"]["enum"]
    _flach(p["gilt_fuer"])


VERSTANDEN = {
    "klar": True, "sprache": "de", "fallart": "sonstiges", "symptom": "", "wohnung_ids": [M1],
    "meldungen": [], "merkmale": [], "probleme": [],
    "zusagen": [{"art": "spaet_checkout", "wert": "12:30", "faellig": "2026-12-03T12:30",
                 "abteilung": "gaestekommunikation"},
                {"art": "erfunden", "wert": "", "faellig": "", "abteilung": ""}],
    "behauptungen": [{"quelle": "auto_reply", "gegenstand": "Washing machine",
                      "aussage": "funktioniert", "zitat": "Waschmaschine im Bad"}],
    "anliegen": [{"art": "parken", "gegenstand": "", "wert": "Auto"},
                 {"art": "raumschiff", "gegenstand": "", "wert": ""}],
    "gilt_fuer": {"ebene": "haus", "id": "8001.8101.8201", "von": "2026-12-03T08:00",
                  "bis": "2026-12-03T12:00", "art": "stoerung"},
    "frist_genannt": "2026-12-05",
    "ankunft_eta": "",
}


def test_verstehen_f4_felder(welt, repo):
    s = Signal(id="s1", zeit=t("2026-12-03T09:00"), quelle="chat", absender="Team", rolle="gaestekommunikation",
               text="Spät-Checkout ist ok", wohnung_id=M1)
    v = GeminiKI(einst(), welt, client=FakeClient(VERSTANDEN)).verstehen(s, {})
    assert v.zusagen == [Zusage("spaet_checkout", "12:30", t("2026-12-03T12:30"), "gaestekommunikation")]
    assert v.behauptungen == [Behauptung("auto_reply", "Washing machine", "funktioniert", "Waschmaschine im Bad")]
    assert v.anliegen == [Anliegen("parken", "", "Auto")]
    assert v.gilt_fuer["ebene"] == "haus" and v.gilt_fuer["art"] == "stoerung"
    assert v.frist_genannt == "2026-12-05" and v.ankunft_eta is None
    leer = dict(VERSTANDEN, gilt_fuer={"ebene": "", "id": "", "von": "", "bis": "", "art": ""})
    v2 = GeminiKI(einst(), welt, client=FakeClient(leer)).verstehen(
        Signal(id="s2", zeit=t("2026-12-03T09:00"), quelle="chat", absender="G", rolle="gast", text="anders"), {})
    assert v2.gilt_fuer == {}


def test_kontext_verstehen_mit_ausstattung(welt):
    s = Signal(id="s1", zeit=t("2026-12-03T09:00"), quelle="chat", absender="G", rolle="gast",
               text="Geht nicht", reservierung_id=R1)
    k = ki_kontext.verstehen(s, welt)
    w = welt.wohnung(M1)
    assert k["ausstattung"] == list(w.ausstattung)
    haus = {e["wohnung"] for e in k["ausstattung_haus"]}
    assert haus == {wid for wid in welt.im_haus(w.haus) if wid != M1}


# ---------- Stufe 5 ----------

def _kontext():
    return {
        "wohnung": M2,
        "quellen": {
            "wissen": "Waschmaschine und Trockner im Bad.",
            "ausstattung": "Washing machine: out_of_order, Teil bestellt",
        },
    }


def test_pruefen_zitate(welt, repo):
    gut = {"quelle_a": "wissen", "zitat_a": "Waschmaschine und Trockner im Bad",
           "quelle_b": "ausstattung", "zitat_b": "Washing machine: out_of_order",
           "thema": "Washing machine", "vorschlag": "Wissen korrigieren", "sicher": True}
    erfunden = dict(gut, zitat_b="Die Waschmaschine ist seit Mai kaputt")
    leer = dict(gut, zitat_a="")
    fake = FakeClient({"konflikte": [gut, erfunden, leer]})
    ki = GeminiKI(einst(), welt, client=fake)
    assert ki.pruefen(_kontext()) == [gut]
    assert len(list((repo / "aufzeichnungen" / "pruefen").glob("*.json"))) == 1
    assert fake.aufrufe[0]["config"].response_json_schema == SCHEMA_PRUEFEN
    # abspielen
    assert GeminiKI(einst("abspielen"), welt).pruefen(_kontext()) == [gut]
    # Fehler → leer
    assert GeminiKI(einst("abspielen"), welt).pruefen({"wohnung": M1, "quellen": {}}) == []


def test_tokens_statt_codes(welt):
    w = welt.wohnung(N1)
    faktenblatt = {
        "wissen": [{"eintrag": "kne-mini00000001", "text": "Ersatzschlüssel: Box im Fahrradraum, Code 2222."}],
        "notizen": "Ersatzschlüssel-Box im Fahrradraum, Code 1111 (geändert?)",
    }
    k = ki_kontext.pruefen_kontext(w, faktenblatt)
    text = ki_kontext.als_text(k)
    assert k["wohnung"] == N1
    assert "2222" not in text and "1111" not in text
    assert re.findall(r"(?<![\w-])\d{4,}", text) == []
    tokens = set(re.findall(r"\[geheim:[0-9a-f]{4}\]", text))
    assert len(tokens) == 2
    # stabil: gleicher Wert, gleiches Token
    assert ki_kontext.pruefen_kontext(w, faktenblatt) == k
    nochmal = ki_kontext.pruefen_kontext(w, {"a": "Code 2222", "b": "PIN 2222"})
    assert len(set(re.findall(r"\[geheim:[0-9a-f]{4}\]", ki_kontext.als_text(nochmal)))) == 1
    assert "1234" not in gemini.schutz("Code:1234")
