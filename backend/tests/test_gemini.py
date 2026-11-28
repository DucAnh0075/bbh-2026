"""Task 16: Gemini Stufe 0 und 2 mit Aufzeichnung (Spec §3.2, §5.1, §9, §10, §11).

Kein Live-Aufruf: ein Fake-Client antwortet, oder eine von Hand geschriebene
Aufzeichnung wird abgespielt. Alle Ordner liegen unter `tmp_path`.
"""
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("google.genai")

from pipeline import gemini  # noqa: E402
from pipeline.einstellungen import Einstellungen  # noqa: E402
from pipeline.gemini import GeminiKI, SCHEMA_LAGE, SCHEMA_VERSTEHEN, aufzeichnungs_schluessel  # noqa: E402
from pipeline.ki import AufzeichnungFehlt, KIFehler  # noqa: E402
from pipeline.ki_kontext import verstehen_schluessel  # noqa: E402
from pipeline.modell import Lagebeurteilung, Problem, Signal  # noqa: E402
from tests.conftest import M1, M2, t  # noqa: E402

VERSTANDEN = {
    "klar": True,
    "sprache": "de",
    "fallart": "defekt",
    "symptom": "dusche_defekt",
    "wohnung_ids": [M1],
    "meldungen": [{"fakt": "defekt", "wert": "ja", "bezug": ""}],
    "merkmale": ["aerger"],
    "probleme": [{"fallart": "defekt", "symptom": "dusche_defekt", "objekt": "raum:Bad",
                  "meldungen": [{"fakt": "defekt", "wert": "ja", "bezug": ""}]}],
}
LAGE = {
    "reparatur_mindestens": "dringend",
    "gruende": [{"text": "Baby im Haus", "zitat": "mit dem Baby"}],
    "ausweich_ungeeignet": [{"wohnung_id": M2, "grund": "Treppe", "zitat": "keine Treppen"}],
    "sicherheit": "hoch",
}
LAGE_KONTEXT = {"symptom": "dusche_defekt", "stufe1": "hoch", "nachrichten": ["mit dem Baby, keine Treppen"]}


class FakeClient:
    def __init__(self, antwort=None, text=None, finish="STOP", fehler=None):
        self.text = text if text is not None else json.dumps(antwort, ensure_ascii=False)
        self.finish = finish
        self.fehler = list(fehler or [])
        self.aufrufe: list[dict] = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.aufrufe.append({"model": model, "contents": contents, "config": config})
        if self.fehler:
            raise self.fehler.pop(0)
        return SimpleNamespace(
            text=self.text,
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name=self.finish))],
            usage_metadata=SimpleNamespace(total_token_count=10),
        )


class Ueberlast(Exception):
    def __init__(self, code):
        super().__init__(f"Fehler {code}")
        self.code = code


@pytest.fixture
def repo(tmp_path, monkeypatch):
    ordner = tmp_path / "repo"
    monkeypatch.setattr(gemini, "REPO", ordner)
    return ordner


def einst(modus="aufnehmen", privat_dir=None):
    return Einstellungen(pack_dir=None, privat_dir=privat_dir, gemini_key="test",
                         gemini_modell="gemini-4-neon", gemini_ausweich="gemini-4-hydrogen",
                         gemini_modus=modus)


def signal(text="Die Dusche geht nicht", zeit="2026-12-03T09:00", wohnung=None, sid="s1"):
    return Signal(id=sid, zeit=t(zeit), quelle="chat", absender="Gast", rolle="gast",
                  text=text, wohnung_id=wohnung)


def dateien(ordner):
    return sorted(p for p in ordner.rglob("*.json")) if ordner.exists() else []


def test_aufnehmen_dann_abspielen(welt, repo):
    fake = FakeClient(VERSTANDEN)
    ki = GeminiKI(einst("aufnehmen"), welt, client=fake)
    v = ki.verstehen(signal(), {})
    assert len(fake.aufrufe) == 1
    assert len(dateien(repo / "aufzeichnungen" / "verstehen")) == 1
    assert v.klar and v.fallart == "defekt" and v.symptom == "dusche_defekt"
    assert v.wohnung_ids == [M1] and v.merkmale == ["aerger"]
    assert v.probleme == [Problem("defekt", "dusche_defekt", "raum:Bad", (v.meldungen[0],))]

    assert ki.verstehen(signal(), {}) == v
    assert len(fake.aufrufe) == 1

    stumm = FakeClient(VERSTANDEN)
    nochmal = GeminiKI(einst("abspielen"), welt, client=stumm).verstehen(signal(), {})
    assert nochmal == v and stumm.aufrufe == []

    gespeichert = json.loads(dateien(repo / "aufzeichnungen")[0].read_text(encoding="utf-8"))
    assert set(gespeichert) == {"schluessel", "modell", "aufgenommen", "antwort"}
    assert gespeichert["modell"] == "gemini-4-neon"


def test_abspielen_ohne_aufzeichnung(welt, repo):
    fake = FakeClient(VERSTANDEN)
    with pytest.raises(AufzeichnungFehlt):
        GeminiKI(einst("abspielen"), welt, client=fake).verstehen(signal(), {})
    assert fake.aufrufe == []


def test_handgeschriebene_aufzeichnung(welt, repo):
    s = signal("Heizung kalt")
    schluessel = aufzeichnungs_schluessel("verstehen", verstehen_schluessel(s, welt))
    datei = repo / "aufzeichnungen" / "verstehen" / f"{schluessel}.json"
    datei.parent.mkdir(parents=True)
    antwort = dict(VERSTANDEN, symptom="keine_heizung", probleme=[], merkmale=[])
    datei.write_text(json.dumps({"schluessel": schluessel, "modell": "von Hand",
                                 "aufgenommen": "2026-11-29T00:00:00+01:00", "antwort": antwort}),
                     encoding="utf-8")
    v = GeminiKI(einst("abspielen"), welt).verstehen(s, {})
    assert v.symptom == "keine_heizung" and v.probleme == []


def test_ungueltiges_json(welt, repo):
    with pytest.raises(KIFehler):
        GeminiKI(einst(), welt, client=FakeClient(text="kein json")).verstehen(signal(), {})
    assert dateien(repo) == []


def test_abgeschnitten(welt, repo):
    with pytest.raises(KIFehler):
        GeminiKI(einst(), welt, client=FakeClient(VERSTANDEN, finish="MAX_TOKENS")).verstehen(signal(), {})
    assert dateien(repo) == []


def test_unbekannte_wohnung_entfernt(welt, repo):
    fake = FakeClient(dict(VERSTANDEN, wohnung_ids=["unt-gibtsnicht", M1]))
    v = GeminiKI(einst(), welt, client=fake).verstehen(signal(), {})
    assert v.wohnung_ids == [M1] and v.klar


def test_unbekannte_wohnung_ohne_harten_schluessel_unklar(welt, repo):
    fake = FakeClient(dict(VERSTANDEN, wohnung_ids=["unt-gibtsnicht"]))
    v = GeminiKI(einst(), welt, client=fake).verstehen(signal(), {})
    assert v.wohnung_ids == [] and not v.klar


def test_harter_schluessel_geht_vor(welt, repo):
    fake = FakeClient(dict(VERSTANDEN, wohnung_ids=["unt-gibtsnicht"], symptom=""))
    v = GeminiKI(einst(), welt, client=fake).verstehen(signal(wohnung=M2), {})
    assert v.wohnung_ids == [M2] and v.klar and v.symptom is None


def test_zahlenschutz_in_anfrage(welt, repo):
    fake = FakeClient(VERSTANDEN)
    GeminiKI(einst(), welt, client=fake).verstehen(signal("Der Code 9876 geht nicht"), {})
    inhalt = str(fake.aufrufe[0]["contents"])
    assert "[geheim]" in inhalt and "9876" not in inhalt
    assert "9876" not in "".join(p.read_text(encoding="utf-8") for p in dateien(repo))


def test_zahlenschutz_auch_im_gelieferten_kontext(welt, repo):
    fake = FakeClient(VERSTANDEN)
    GeminiKI(einst(), welt, client=fake).verstehen(signal("Code 4711"), {"text": "Code 4711", "rolle": "gast"})
    assert "4711" not in str(fake.aufrufe[0]["contents"])


def test_schluessel_ohne_wechselnden_kontext(welt, repo):
    fake = FakeClient(VERSTANDEN)
    ki = GeminiKI(einst(), welt, client=fake)
    a = ki.verstehen(signal(zeit="2026-12-03T09:00", sid="a"), {})
    b = ki.verstehen(signal(zeit="2026-12-04T18:30", sid="b"), {})
    assert a == b and len(fake.aufrufe) == 1
    assert len(dateien(repo)) == 1


def test_paket_welt_schreibt_nie_ins_repo(repo, tmp_path):
    paket = SimpleNamespace(ist_paket=True, kennung="paket", wohnungen={M1: SimpleNamespace(id=M1, name="X")})
    fake = FakeClient(VERSTANDEN)
    with pytest.raises(KIFehler):
        GeminiKI(einst(privat_dir=None), paket, client=fake).verstehen(signal(), {})
    assert fake.aufrufe == []

    privat = tmp_path / "privat"
    GeminiKI(einst(privat_dir=privat), paket, client=fake).verstehen(signal(), {})
    assert len(dateien(privat / "aufzeichnungen" / "verstehen")) == 1
    assert dateien(repo) == []


def test_lage_aufnehmen_und_abbilden(welt, repo):
    fake = FakeClient(LAGE)
    l = GeminiKI(einst(), welt, client=fake).lage(LAGE_KONTEXT)
    assert isinstance(l, Lagebeurteilung)
    assert l.reparatur_mindestens == "dringend" and l.sicherheit == "hoch"
    assert l.gruende[0].zitat == "mit dem Baby"
    assert l.ausweich_ungeeignet[0].wohnung_id == M2
    assert len(dateien(repo / "aufzeichnungen" / "lage")) == 1
    assert GeminiKI(einst("abspielen"), welt).lage(LAGE_KONTEXT) == l


def test_lage_fehler_gibt_none(welt, repo):
    assert GeminiKI(einst(), welt, client=FakeClient(text="kein json")).lage(LAGE_KONTEXT) is None
    assert GeminiKI(einst(), welt, client=FakeClient(LAGE, finish="SAFETY")).lage(LAGE_KONTEXT) is None
    assert dateien(repo) == []


def test_ausweichmodell_bei_ueberlast(welt, repo):
    fake = FakeClient(VERSTANDEN, fehler=[Ueberlast(503)])
    GeminiKI(einst(), welt, client=fake).verstehen(signal(), {})
    assert [a["model"] for a in fake.aufrufe] == ["gemini-4-neon", "gemini-4-hydrogen"]
    gespeichert = json.loads(dateien(repo)[0].read_text(encoding="utf-8"))
    assert gespeichert["modell"] == "gemini-4-hydrogen"


def test_anderer_fehler_ohne_ausweich(welt, repo):
    fake = FakeClient(VERSTANDEN, fehler=[Ueberlast(400)])
    with pytest.raises(KIFehler):
        GeminiKI(einst(), welt, client=fake).verstehen(signal(), {})
    assert len(fake.aufrufe) == 1 and dateien(repo) == []


def test_aufruf_konfiguration(welt, repo):
    fake = FakeClient(VERSTANDEN)
    GeminiKI(einst(), welt, client=fake).verstehen(signal(), {})
    config = fake.aufrufe[0]["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == SCHEMA_VERSTEHEN
    assert config.max_output_tokens == 8000
    assert config.thinking_config.thinking_level.name == "LOW" or config.thinking_config.thinking_level == "LOW"


def _flach(schema):
    text = json.dumps(schema)
    assert "$ref" not in text and "anyOf" not in text
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])


def test_schemas_flach():
    _flach(SCHEMA_VERSTEHEN)
    _flach(SCHEMA_LAGE)
    props = SCHEMA_VERSTEHEN["properties"]
    assert "" in props["symptom"]["enum"] and "dusche_defekt" in props["symptom"]["enum"]
    assert "probleme" in props
    assert "dringend" in SCHEMA_LAGE["properties"]["reparatur_mindestens"]["enum"]
