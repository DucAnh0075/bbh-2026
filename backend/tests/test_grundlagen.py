import pytest

from pipeline.ki import FesteKI
from pipeline.modell import Signal, SollTicket, ticket_id, tiefe
from pipeline.geheim import token
from pipeline.protokoll import Protokoll, zahlenschutz
from pipeline.uhr import Uhr
from tests.conftest import t


def test_zahlenschutz():
    assert (
        zahlenschutz("Code 9876# geht nicht, 3 Handtücher, 13:00 Uhr")
        == f"Code {token('9876')} geht nicht, 3 Handtücher, 13:00 Uhr"  # Task 23: Token statt [geheim]
    )
    assert zahlenschutz("rsv-mini00000001") == "rsv-mini00000001"


def test_protokoll():
    uhr = Uhr(t("2026-12-03T09:05"))
    p = Protokoll(uhr)
    a = p.schreiben("NEU", "x")
    b = p.schreiben("FAKT", "y", vorgang_id=1)
    assert (a.nr, b.nr) == (1, 2)
    assert p.zeilen == [a, b]
    assert p.seit(1) == [b]
    assert p.seit(0, vorgang_id=1) == [b]
    assert p.als_text(a) == "09:05  NEU       x"
    with pytest.raises(ValueError):
        p.schreiben("QUATSCH", "z")


def test_uhr_nicht_zurueck():
    uhr = Uhr(t("2026-12-03T09:00"))
    uhr.stellen(t("2026-12-03T10:00"))
    assert uhr.jetzt() == t("2026-12-03T10:00")
    with pytest.raises(ValueError):
        uhr.stellen(t("2026-12-03T09:30"))


def test_ticket_id_und_tiefe():
    assert ticket_id(3, "handwerker/auftrag#1") == "V3/handwerker/auftrag#1"
    soll = {
        "a": SollTicket("a", "x", "auftrag", "…"),
        "b": SollTicket("b", "x", "auftrag", "…", eltern="a"),
        "c": SollTicket("c", "x", "auftrag", "…", eltern="b"),
    }
    assert tiefe("a", soll) == 0
    assert tiefe("c", soll) == 2


def test_soll_detail():
    s = SollTicket("x#1", "lager", "frage", "…", details=(("teil", "Mischbatterie"),))
    assert s.detail("teil") == "Mischbatterie"
    assert s.detail("fehlt", "–") == "–"


def test_feste_ki():
    ki = FesteKI()
    signal = Signal("unbekannt", t("2026-12-03T09:00"), "chat", "Gast", "gast", "Hallo")
    assert ki.verstehen(signal, {}).klar is False
    assert len(ki.aufrufe) == 1
