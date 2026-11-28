"""Task 40: Stufe 4 Formulieren mit Prüfung und Vorlage als Rückfall (Spec §32, §33).

Kein Live-Aufruf: FesteKI oder ein Fake-Client im Modus `aufnehmen` unter `tmp_path`.
"""
import json
from types import SimpleNamespace

import pytest

from pipeline.formulieren import formulieren
from pipeline.ki import FesteKI, KeineKI
from pipeline.modell import Vorgang
from pipeline.workflows import gast_info
from tests.conftest import R1, R8, t


def vorgang(welt, res):
    w = welt.wohnung(res.wohnung_id)
    return Vorgang(id=1, fallart="defekt", symptom="dusche_defekt", wohnung_ids=[w.id],
                   haus_id=w.haus, eroeffnet_um=t("2026-12-03T09:00"))


class KaputteKI(KeineKI):
    def formulieren(self, code, sprache, fakten):
        raise RuntimeError("Gemini weg")


def test_sprache_aus_buchung(welt):
    res = welt.reservierung(R1)
    assert res.sprache == "it"
    ki = FesteKI(formulierungen={("angebot", "it"): "Ciao, possiamo offrirvi un altro appartamento."})
    v = vorgang(welt, res)
    t = gast_info.ticket(v, res, "angebot", None, welt=welt, ki=ki)
    text = dict(t.details)["text"]
    assert text.startswith("Ciao")
    assert ki.aufrufe == ["formulieren:angebot:it"]
    # ohne KI: Vorlage, Italienisch fällt auf Englisch zurück
    ohne = dict(gast_info.ticket(v, res, "angebot", None, welt=welt).details)["text"]
    assert ohne.startswith("We are sorry")
    assert t.schluessel == gast_info.ticket(v, res, "angebot", None, welt=welt).schluessel


def test_zahlen_nur_aus_fakten():
    ki = FesteKI(formulierungen={"angebot": "Sie bekommen 50 € zurück."})
    fakten = {"wohnung": "Musterhof 1", "ausweich": "Musterhof 2"}
    text = formulieren("angebot", "de", fakten, ki)
    assert text == gast_info.text("angebot", "de", **fakten)
    # ganze Ziffernfolgen: "1" aus "Musterhof 1" erlaubt nicht "11" oder "12"
    teil = FesteKI(formulierungen={"angebot": "Wir melden uns um 12 Uhr."})
    assert formulieren("angebot", "de", {"wohnung": "Musterhof 123", "ausweich": "B"}, teil) == \
        gast_info.text("angebot", "de", wohnung="Musterhof 123", ausweich="B")
    erlaubt = FesteKI(formulierungen={"angebot": "Musterhof 2 ist frei, Musterhof 1 nicht."})
    assert formulieren("angebot", "de", fakten, erlaubt) == "Musterhof 2 ist frei, Musterhof 1 nicht."


def test_geheim_platzhalter_bleibt():
    fakten = {"wohnung": "Lindenweg 11", "code": "{geheim:ersatz:N1}"}
    ohne = FesteKI(formulierungen={"rueckfrage": "Der neue Code ist unterwegs."})
    assert formulieren("rueckfrage", "de", fakten, ohne) == gast_info.text("rueckfrage", "de", **fakten)
    token = FesteKI(formulierungen={"rueckfrage": "Code {geheim:ersatz:N1}, alt [geheim:ab1c]."})
    assert formulieren("rueckfrage", "de", fakten, token) == gast_info.text("rueckfrage", "de", **fakten)
    gut = FesteKI(formulierungen={"rueckfrage": "Ihr Code für Lindenweg 11: {geheim:ersatz:N1}"})
    assert formulieren("rueckfrage", "de", fakten, gut) == "Ihr Code für Lindenweg 11: {geheim:ersatz:N1}"


def test_fallback_vorlage():
    fakten = {"wohnung": "Musterhof 1"}
    assert formulieren("behoben", "de", fakten, KeineKI()) == gast_info.text("behoben", "de", **fakten)
    assert formulieren("behoben", "de", fakten, None).startswith("Das Problem in Musterhof 1")
    assert formulieren("behoben", "fr", fakten, KaputteKI()).startswith("The issue in Musterhof 1")
    assert formulieren("gibt_es_nicht", "de", fakten, KeineKI()) == ""


def test_kurz_hoechstens_300_zeichen():
    lang = FesteKI(formulierungen={"behoben": "Alles gut. " * 40})
    fakten = {"wohnung": "Musterhof 1", "merkmale": ["kurz"]}
    text = formulieren("behoben", "de", fakten, lang)
    assert text == gast_info.text("behoben", "de", **fakten) and len(text) <= 300
    assert formulieren("behoben", "de", {"wohnung": "Musterhof 1"}, lang) == "Alles gut. " * 40


def test_ticket_mit_stand_bleibt_versioniert(welt):
    res = welt.reservierung(R8)
    v = vorgang(welt, res)
    ki = FesteKI(formulierungen={"behoben": "Fixed, thank you!"})
    a = gast_info.ticket(v, res, "behoben", None, {"x": 1}, welt=welt, ki=ki)
    b = gast_info.ticket(v, res, "behoben", None, {"x": 1}, welt=welt)
    assert a.schluessel == b.schluessel and "." in a.schluessel.split("#")[1]
    assert dict(a.details)["text"] == "Fixed, thank you!"


# ---------- GeminiKI.formulieren mit Aufzeichnung ----------

genai = pytest.importorskip("google.genai")

from pipeline import gemini  # noqa: E402
from pipeline.einstellungen import Einstellungen  # noqa: E402


class FakeClient:
    def __init__(self, antwort):
        self.text = json.dumps(antwort, ensure_ascii=False)
        self.aufrufe: list[dict] = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.aufrufe.append({"model": model, "contents": contents, "config": config})
        return SimpleNamespace(
            text=self.text,
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
        )


def einst(modus):
    return Einstellungen(pack_dir=None, privat_dir=None, gemini_key="test",
                         gemini_modell="gemini-4-neon", gemini_ausweich="gemini-4-hydrogen",
                         gemini_modus=modus)


def test_aufzeichnung(welt, tmp_path, monkeypatch):
    monkeypatch.setattr(gemini, "REPO", tmp_path)
    fake = FakeClient({"text": "Ciao! Musterhof 2 è pronto."})
    fakten = {"wohnung": "Musterhof 1", "ausweich": "Musterhof 2", "code": "Code 4711"}
    ki = gemini.GeminiKI(einst("aufnehmen"), welt, client=fake)
    assert ki.formulieren("angebot", "it", fakten) == "Ciao! Musterhof 2 è pronto."
    dateien = list((tmp_path / "aufzeichnungen" / "formulieren").glob("*.json"))
    assert len(dateien) == 1
    assert "4711" not in str(fake.aufrufe[0]["contents"])
    assert "4711" not in dateien[0].read_text(encoding="utf-8")
    assert fake.aufrufe[0]["config"].response_json_schema == gemini.SCHEMA_FORMULIEREN

    stumm = gemini.GeminiKI(einst("abspielen"), welt, client=FakeClient({"text": "anders"}))
    assert stumm.formulieren("angebot", "it", fakten) == "Ciao! Musterhof 2 è pronto."
    assert stumm.client.aufrufe == []
    # Ohne Aufzeichnung im Abspielmodus: None, nie ein Fehler
    assert stumm.formulieren("behoben", "it", fakten) is None
    assert formulieren("behoben", "it", fakten, stumm) == gast_info.text("behoben", "it", **fakten)
