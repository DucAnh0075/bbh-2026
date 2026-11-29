"""K4: Kern-Lücken aus den Paket-Szenarien. Miniwelt."""
from pipeline import eingang, szenario
from pipeline.kern import bauen
from tests.conftest import R1, t

DUSCHE = {"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"]]}


def neu(start="2026-12-03T08:55"):
    return bauen("mini", t(start), stufe2=False)


def sag(p, zeit, rolle, text, verstanden, absender=None, **kw):
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), rolle, absender or rolle.capitalize(), text, p.welt,
                          verstanden=verstanden, **kw)
    return p.einliefern(s)


# ---------- 0: gekauftes Teil bekommt keine Frist-Meldung ----------

def test_teilkauf_gekauft_keine_frist():
    sz = szenario.laden("dusche")
    sz = {**sz, "schritte": sz["schritte"][:4] + [
        {"zeit": "2026-12-03T19:00", "als": "handwerker", "absender": "Handwerker",
         "vorgang": 1, "text": "Gekauft", "verstanden": {"meldungen": [["teil_gekauft", "ja"]]}}]}
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    v = p.vorgaenge[1]
    key, kauf = next((k, tk) for k, tk in v.tickets.items()
                     if k.startswith("handwerker/teilkauf/"))
    assert kauf.soll.frist == t("2026-12-03T20:00")
    assert p.aw.zustand.get(kauf.id) == "gekauft"
    zeilen = p.vorspulen(t("2026-12-03T21:00"))
    assert not [z for z in zeilen if z.art == "FRIST" and "teilkauf" in z.text]
    assert v.wert("frist_abgelaufen", key) is None


# ---------- 2: Laufzeit-Platzhalter in Meldungen, Fakten, Klicks ----------

def test_meldung_loest_platzhalter_auf(welt):
    res = welt.aufloesen("S14", "reservierung")
    assert res != "S14"
    m = eingang._meldung(["umzug_zustimmung", "ja", "{res:S14}"], welt)
    assert m.bezug == res
    m = eingang._meldung(["ausweich", "{wohnung:S14}", "S14"], welt)
    assert m.wert == welt.aufloesen("S14", "wohnung") == m.bezug


def test_klick_ticket_id_mit_platzhalter(welt):
    res = welt.aufloesen("S14", "reservierung")
    assert szenario.ticket_id("V1/gast_info/{res:S14}#1", welt) == f"V1/gast_info/{res}#1"
    assert szenario.ticket_id("V1/gast_info/S14#1", welt) == f"V1/gast_info/{res}#1"
