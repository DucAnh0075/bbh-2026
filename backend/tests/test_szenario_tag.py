"""Task 49: `vorgang_mit` mit Wohnung (mehrere Situationen auf einer Pipeline). Miniwelt."""
import pytest

from pipeline import szenario


def _dusche_bis(n, *weitere):
    sz = szenario.laden("dusche")
    return {**sz, "schritte": sz["schritte"][:n] + list(weitere)}


def test_vorgang_mit_wohnung():
    p = szenario.pipeline_fuer(_dusche_bis(1), "mini")
    szenario.abspielen(_dusche_bis(1), p)
    wohnung = p.vorgaenge[1].wohnung_ids[0]
    assert szenario.vorgang_mit(p, "handwerker/auftrag#1", wohnung) == 1
    with pytest.raises(ValueError):
        szenario.vorgang_mit(p, "handwerker/auftrag#1", "unt-andere-wohnung")


def test_klick_mit_wohnung():
    sz = _dusche_bis(1)
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    wohnung = p.vorgaenge[1].wohnung_ids[0]
    sz2 = {**sz, "schritte": [{"zeit": "2026-12-03T09:05", "text": "fertig", "erledigt": {
        "vorgang_mit": "handwerker/auftrag#1", "wohnung": wohnung}}]}
    szenario.abspielen(sz2, p)
    assert p.vorgaenge[1].tickets["handwerker/auftrag#1"].status == "erledigt"


def test_geheim_sauber_erlaubt_vierstelligen_betrag_im_betrags_detail():
    from pipeline import praedikat
    from pipeline.kern import bauen
    from pipeline.modell import AbteilungsTicket, SollTicket, Vorgang
    from tests.conftest import M1, t
    p = bauen("mini", t("2026-12-03T09:00"), stufe2=False)
    v = Vorgang(1, "verlaengerung", None, [M1], "H", t("2026-12-03T09:00"))
    soll = SollTicket("gaesteservice/verlaengerung_freigabe/rsv-1#1", "gaesteservice", "frage",
                      "Freigeben", details=(("offen", "1250.5"),))
    v.tickets[soll.schluessel] = AbteilungsTicket(f"V1/{soll.schluessel}", 1, soll)
    p.vorgaenge[1] = v
    ok, grund = praedikat.pruefen({"geheim_sauber": {}}, p, p.welt)
    assert ok, grund
    # Aber eine 4-stellige Zahl unter anderem Schlüssel (z. B. `code` oder Text) fällt weiter durch
    soll2 = SollTicket("gaesteservice/info#1", "gaesteservice", "nachricht",
                       "Freigeben", details=(("text", "Code 4829"),))
    v.tickets[soll2.schluessel] = AbteilungsTicket(f"V1/{soll2.schluessel}", 1, soll2)
    ok2, _ = praedikat.pruefen({"geheim_sauber": {}}, p, p.welt)
    assert not ok2
