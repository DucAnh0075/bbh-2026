"""Task 11: Lage-Regeln und KI-Kontext (Spec §5.1, §9, §10)."""
from pipeline import ki_kontext
from pipeline.dringlichkeit import berechnen
from pipeline.geheim import token
from pipeline.kalender import Kalender
from pipeline.lage import GepruefteLage, als_json, aus_json, ausloeser, pruefen
from pipeline.modell import Begruendung, Lagebeurteilung, Signal, UngeeigneterAusweich, Vorgang
from tests.conftest import M1, M2, M3, R1, R2, R10, t

JETZT = t("2026-12-03T09:00")
KONTEXT = '{"nachrichten": ["wir können mit dem Baby nachts nicht umziehen"]}'
ZITAT = "wir können mit dem Baby nachts nicht umziehen"


def vorgang(welt, wohnung=M1, **kw):
    return Vorgang(id=1, fallart="defekt", symptom="dusche_defekt", wohnung_ids=[wohnung],
                   haus_id=welt.wohnung(wohnung).haus, eroeffnet_um=JETZT, **kw)


def test_ausloeser(welt):
    assert ausloeser(vorgang(welt), welt.reservierung(R1)) == ["baby"]
    v = vorgang(welt, merkmale={"aerger"})
    assert ausloeser(v, welt.reservierung(R10)) == ["kind", "notiz", "merkmal:aerger"]
    v.stufe_seit = t("2026-12-03T23:10")
    assert ausloeser(v, welt.reservierung(R10)) == ["kind", "notiz", "merkmal:aerger", "nacht"]
    assert ausloeser(vorgang(welt), welt.reservierung(R2)) == []
    assert ausloeser(vorgang(welt), None) == []


def test_nacht_aus_eroeffnung(welt):
    v = Vorgang(id=1, fallart="defekt", symptom="dusche_defekt", wohnung_ids=[M1],
                haus_id=welt.wohnung(M1).haus, eroeffnet_um=t("2026-12-03T02:30"))
    assert ausloeser(v, welt.reservierung(R1)) == ["baby", "nacht"]


def lage_mit(stufe, *gruende, ungeeignet=()):
    return Lagebeurteilung(stufe, [Begruendung(text, zitat) for text, zitat in gruende],
                           [UngeeigneterAusweich(w, g, z) for w, g, z in ungeeignet], "hoch")


def test_zitat_gueltig_hebt_an():
    g = pruefen(lage_mit("hoch", ("Baby im Haus", ZITAT)), KONTEXT, "mittel")
    assert isinstance(g, GepruefteLage)
    assert g.reparatur == "hoch"
    assert g.gruende == [f"Baby im Haus („{ZITAT}“)"]
    assert g.verworfen == []


def test_zitat_erfunden_ohne_wirkung():
    g = pruefen(lage_mit("hoch", ("Fieber", "das Kind hat Fieber")), KONTEXT, "mittel")
    assert g.reparatur == "mittel"
    assert g.verworfen == ["Fieber"]
    assert g.gruende == []


def test_nie_senken():
    g = pruefen(lage_mit("niedrig", ("Baby", ZITAT)), KONTEXT, "dringend")
    assert g.reparatur == "dringend"


def test_unbekannte_stufe_ohne_wirkung():
    g = pruefen(lage_mit("sofort", ("Baby", ZITAT)), KONTEXT, "mittel")
    assert g.reparatur == "mittel"


def test_ungeeignet_nur_mit_zitat():
    l = lage_mit("mittel", ungeeignet=[(M2, "Treppen", ZITAT), (M3, "zu klein", "erfundenes Zitat hier")])
    assert pruefen(l, KONTEXT, "mittel").ungeeignet == frozenset({M2})


def test_kurzes_zitat_ungueltig():
    g = pruefen(lage_mit("hoch", ("Baby", "Baby")), KONTEXT, "mittel")
    assert g.verworfen == ["Baby"]
    assert g.reparatur == "mittel"


def test_json_hin_und_zurueck():
    l = lage_mit("hoch", ("Baby", ZITAT), ungeeignet=[(M2, "Treppen", ZITAT)])
    assert aus_json(als_json(l)) == l


def signal(text, rolle="gast"):
    return Signal(id="s1", zeit=JETZT, quelle="chat", absender="x", rolle=rolle, text=text,
                  wohnung_id=M1, reservierung_id=R1)


def test_kontext_positivliste(welt):
    v = vorgang(welt)
    v.stand[("defekt", M1)] = "ja"
    v.nachrichten = ["Dusche kaputt", "Code 1234 geht nicht"]
    d = berechnen(v, welt, Kalender(welt.reservierungen), JETZT, {})
    res = welt.reservierung(R1)
    k = ki_kontext.lage(v, welt, res, d, ausloeser(v, res))
    assert set(k) == {"symptom", "stufe1", "grund", "gruppe", "notizen", "nachrichten", "ausweich", "ausloeser"}
    assert k["gruppe"] == {"erwachsene": 2, "kinder": 0, "babys": 1, "haustiere": 0}
    assert k["stufe1"] == d.reparatur
    assert k["nachrichten"] == ["Dusche kaputt", f"Code {token('1234')} geht nicht"]
    assert len(k["ausweich"]) == len(d.geprueft)
    for a in k["ausweich"]:
        assert set(a) == {"id", "name", "stockwerk", "plaetze", "betten", "ausstattung", "grund"}
    assert ki_kontext.verstehen(signal("Code 9876 geht nicht"), welt)["text"] == f"Code {token('9876')} geht nicht"
    vk = ki_kontext.verstehen(signal("x"), welt)
    assert set(vk) == {"text", "zeit", "rolle", "wohnung", "reservierung", "wohnungen", "fallarten", "symptome", "fakten",
                       "ausstattung", "ausstattung_haus"}   # T40
    assert "gast_selbsthilfe" in vk["fakten"] and "lage" not in vk["fakten"]
    assert ki_kontext.als_text(k)  # serialisierbar


def test_schluessel_stabil(welt):
    a = ki_kontext.verstehen_schluessel(signal("  Dusche KAPUTT "), welt)
    b = ki_kontext.verstehen_schluessel(signal("dusche kaputt"), welt)
    assert a == b
    assert ki_kontext.schluessel(a) == ki_kontext.schluessel(b)
    assert len(ki_kontext.schluessel(a)) == 16
