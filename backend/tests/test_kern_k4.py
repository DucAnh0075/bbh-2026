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


# ---------- 3: Anliegen an den eigenen Vorgang, nicht an fremde Anreise ----------

def test_anliegen_nicht_an_fremde_anreise(monkeypatch):
    from pipeline.modell import Meldung
    from pipeline.workflows import defekt
    from tests.conftest import R12

    def folgevorgaenge(v, k):
        return [{"fallart": "anreise_gefaehrdet", "meldungen": [
            Meldung("betrifft_res", R12), Meldung("anreise", "2026-12-09"),
            Meldung("reparatur_fruehestens", "2026-12-10")]}]
    monkeypatch.setattr(defekt, "folgevorgaenge", folgevorgaenge, raising=False)
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE, reservierung=R1)
    kind = next(v for v in p.vorgaenge.values() if v.fallart == "anreise_gefaehrdet")
    assert kind.id > 1
    zeilen = sag(p, "2026-12-03T09:20", "gast", "Wir wollen umziehen.",
                 {"anliegen": [{"art": "umzug"}]}, reservierung=R1)
    ziel = [z for z in zeilen if z.art == "ZUORDNEN" and "Anliegen umzug" in z.text]
    assert ziel and ziel[0].vorgang_id == 1


# ---------- 4: frist_genannt zieht die nächste Gastnachricht vor ----------

def _angebot(p):
    return next(tk for k, tk in p.vorgaenge[1].tickets.items()
                if k.startswith("gaestekommunikation/angebot/"))


def test_frist_genannt_zieht_naechste_gastnachricht_vor():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt, bitte bis 09:40 Bescheid.",
        {**DUSCHE, "frist_genannt": "2026-12-03T09:40"}, reservierung=R1)
    assert _angebot(p).soll.frist == t("2026-12-03T09:10")     # statt 09:30


def test_frist_genannt_spaeter_als_normal_bleibt():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt, bitte bis 12 Uhr.",
        {**DUSCHE, "frist_genannt": "2026-12-03T12:00"}, reservierung=R1)
    assert _angebot(p).soll.frist == t("2026-12-03T09:30")


def test_frist_genannt_aendert_vorhandene_gastnachricht_nicht():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE, reservierung=R1)
    sag(p, "2026-12-03T09:05", "gast", "Bitte bis 09:40 Bescheid.",
        {"meldungen": [], "frist_genannt": "2026-12-03T09:40"}, reservierung=R1, vorgang=1)
    assert p.vorgaenge[1].wert("frist_genannt") == "2026-12-03T09:40"
    assert _angebot(p).soll.frist == t("2026-12-03T09:30")


# ---------- 5: W9 liest auch den Fakt ankunft_eta ----------

def test_nachtankunft_liest_fakt_ankunft_eta():
    def ankunft(p):          # Mi 02.12.: R15 kommt laut Buchung um 01:00, kein Nachtdienst
        [tk] = [tk for v in p.vorgaenge.values() for k, tk in v.tickets.items()
                if k.startswith("lead_gaesteservice/nachtdienst/2026-12-02")]
        return tk.soll.detail("ankunft")

    from pipeline.vorlauf import vorlauf
    p = bauen("mini", t("2026-11-28T10:00"), stufe2=False)
    vorlauf(p, text=False)
    p.vorspulen(t("2026-11-28T10:05"))
    assert R1 not in ankunft(p)                      # R1 hat keine ETA in der Buchung
    p.einliefern(eingang.nachricht(
        t("2026-11-28T10:05"), "gast", "Gast", "Wir kommen erst um 1 Uhr nachts.", p.welt,
        reservierung=R1, verstanden={"ankunft_eta": "01:00", "fallart": "zugang"}))
    p.vorspulen(t("2026-11-28T10:10"))
    assert f"{R1} 03.12. 01:00" in ankunft(p)


# ---------- 6: Klick ohne feste Vorgangsnummer ----------

def _dusche_bis(n, *weitere):
    sz = szenario.laden("dusche")
    return {**sz, "schritte": sz["schritte"][:n] + list(weitere)}


def test_klick_vorgang_zur_laufzeit():
    for form in ("V?/handwerker/auftrag#1", {"vorgang_mit": "handwerker/auftrag#1"}):
        sz = _dusche_bis(1, {"zeit": "2026-12-03T09:05", "erledigt": form, "text": "fertig"})
        p = szenario.pipeline_fuer(sz, "mini")
        szenario.abspielen(sz, p)
        assert p.vorgaenge[1].tickets["handwerker/auftrag#1"].status == "erledigt"


def test_nachricht_vorgang_ueber_ticket():
    sz = _dusche_bis(1, {"zeit": "2026-12-03T09:10", "als": "gast", "absender": "Gast",
                         "reservierung": "S14", "text": "Ja.",
                         "vorgang": {"vorgang_mit": "gaestekommunikation/angebot/S14#1"},
                         "verstanden": {"meldungen": [["umzug_zustimmung", "ja"]]}})
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    assert szenario.letztes_signal(p).vorgang_id == 1
    assert any(e.fakt == "umzug_zustimmung" for e in p.vorgaenge[1].tagebuch)


def test_vorgang_mit_ohne_treffer():
    import pytest
    p = neu()
    with pytest.raises(ValueError):
        szenario.vorgang_mit(p, "handwerker/auftrag#1")
