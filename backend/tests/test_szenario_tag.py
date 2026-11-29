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
