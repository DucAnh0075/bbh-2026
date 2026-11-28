"""Task 7: Zuständigkeit, Erreichbarkeit, Freigabe (Spec §3.8, Mentoren 28.11.)."""
from datetime import time

from pipeline.modell import SollTicket
from pipeline.zustaendig import (
    braucht_freigabe,
    darf_freigeben,
    erreichbar,
    freigeber,
    gastkontakt,
    hat_notdienst,
    hat_rufbereitschaft,
    zeiten,
)
from tests.conftest import t

ALLE = frozenset(range(7))


def _installateur(welt):
    return next(p for p in welt.personen if p["name"] == "Installateur Muster")


def test_zeiten_muster():
    z = zeiten("Mon to Fri 07:30 to 16:30, Sat 08:00 to 12:00")
    assert len(z) == 2
    assert z[0] == (frozenset({0, 1, 2, 3, 4}), time(7, 30), time(16, 30))
    assert z[1] == (frozenset({5}), time(8), time(12))
    assert zeiten("Shifts 07:00 to 23:00 every day.") == [(ALLE, time(7), time(23))]
    assert zeiten("Every day 09:00 to 17:00") == [(ALLE, time(9), time(17))]
    assert zeiten("EVERY DAY 10:00 to 18:00") == [(ALLE, time(10), time(18))]
    assert zeiten("Weekdays") == []
    assert zeiten("") == []


def test_zeiten_tagesbereich_ueber_wochenende():
    assert zeiten("Fri to Mon 08:00 to 10:00") == [(frozenset({4, 5, 6, 0}), time(8), time(10))]


def test_handwerker_samstag(welt):
    p = _installateur(welt)
    assert erreichbar(p, t("2026-12-03T09:40")) is True   # Do
    assert erreichbar(p, t("2026-12-05T11:00")) is True   # Sa
    assert erreichbar(p, t("2026-12-05T14:00")) is False  # Sa nach 12
    assert erreichbar(p, t("2026-12-06T10:00")) is False  # So
    assert erreichbar(p, t("2026-12-05T12:00")) is False  # Ende ausgeschlossen
    assert erreichbar(p, t("2026-12-05T08:00")) is True   # Anfang eingeschlossen


def test_notdienst(welt):
    # R42: handwerker(stadt) heißt Sanitär; Nordstadt hat keinen Sanitärbetrieb,
    # der Heizungsbetrieb dort hat Notdienst.
    assert hat_notdienst(welt.dienstleister("Nordstadt", "heizung")) is True
    assert hat_notdienst(welt.handwerker("Südstadt")) is False
    assert hat_notdienst(None) is False
    # "emergencies" (Rufbereitschaft der Objektbetreuung) ist kein Handwerker-Notdienst
    assert hat_notdienst(welt.team("objektbetreuung", "Südstadt")) is False


def test_rufbereitschaft(welt):
    assert hat_rufbereitschaft(welt.team("objektbetreuung", "Südstadt")) is True
    rufe = next(p for p in welt.personen if p["name"] == "Rufe Nord")
    assert hat_rufbereitschaft(rufe) is True
    assert hat_rufbereitschaft(_installateur(welt)) is False
    assert hat_rufbereitschaft(None) is False


def test_unbekannt_gilt_als_erreichbar():
    assert erreichbar(None, t("2026-12-06T03:00")) is True
    assert erreichbar({"attributes": {"availability": "Weekdays"}}, t("2026-12-06T03:00")) is True
    assert erreichbar({"attributes": {}}, t("2026-12-06T03:00")) is True


def test_erreichbar_ueber_mitternacht():
    p = {"attributes": {"availability": "Every day 22:00 to 06:00"}}
    assert erreichbar(p, t("2026-12-03T23:30")) is True
    assert erreichbar(p, t("2026-12-04T05:59")) is True
    assert erreichbar(p, t("2026-12-04T06:00")) is False
    assert erreichbar(p, t("2026-12-04T12:00")) is False


def test_freigeber_werktag(welt):
    jetzt = t("2026-12-03T10:00")
    assert freigeber("reparatur", "Südstadt", welt, jetzt) == "lead_objektbetreuung"
    assert freigeber("gast_geld", "Südstadt", welt, jetzt) == "lead_gaesteservice"


def test_freigeber_wochenende_ohne_ausweichkette(welt):
    # Mentoren 28.11.: Leads sind immer erreichbar, keine Ausweich-Kette.
    for jetzt in (t("2026-12-05T14:00"), t("2026-12-06T03:00")):
        assert freigeber("reparatur", "Südstadt", welt, jetzt) == "lead_objektbetreuung"
        assert freigeber("gast_geld", "Nordstadt", welt, jetzt) == "lead_gaesteservice"
        assert freigeber("reparatur", "", welt, jetzt) == "lead_objektbetreuung"


def test_gastkontakt(welt):
    # Werktags in der Schicht: Gästekommunikation; am Wochenende und außerhalb: externer Telefonservice.
    assert gastkontakt("Südstadt", welt, t("2026-12-03T10:00")) == "gaestekommunikation"
    assert gastkontakt("Südstadt", welt, t("2026-12-03T23:30")) == "telefonservice_extern"
    assert gastkontakt("Südstadt", welt, t("2026-12-05T14:00")) == "telefonservice_extern"
    assert gastkontakt("Nordstadt", welt, t("2026-12-06T10:00")) == "telefonservice_extern"


def test_darf_freigeben():
    assert darf_freigeben("lead_objektbetreuung") is True
    assert darf_freigeben("lead_gaesteservice") is True
    assert darf_freigeben("mensch") is True
    assert darf_freigeben("telefonservice_extern") is False
    assert darf_freigeben("gaestekommunikation") is False
    assert darf_freigeben("finanzen") is False
    assert darf_freigeben("objektbetreuung") is False


def _auftrag(**kw):
    return SollTicket("handwerker/auftrag#1", "handwerker", kw.pop("aktion", "auftrag"), "Dusche reparieren", **kw)


def test_braucht_freigabe():
    assert braucht_freigabe(_auftrag(betrag_eur=180), 300) is None
    assert braucht_freigabe(_auftrag(betrag_eur=300), 300) == "reparatur"
    assert braucht_freigabe(_auftrag(betrag_offen=True), 300) == "reparatur"
    assert braucht_freigabe(_auftrag(betrag_eur=50, details=(("freigabe", "leitung"),)), 300) == "reparatur"
    assert braucht_freigabe(_auftrag(aktion="erstattung"), 300) == "gast_geld"
    assert braucht_freigabe(_auftrag(aktion="entschaedigung", betrag_eur=10), 300) == "gast_geld"
    assert braucht_freigabe(_auftrag(aktion="hotel", betrag_eur=10), 300) == "gast_geld"
    assert braucht_freigabe(_auftrag(aktion="buchung", betrag_eur=500), 300) is None
    assert braucht_freigabe(_auftrag(aktion="teilkauf", betrag_eur=350), 300) == "reparatur"
    assert braucht_freigabe(_auftrag(aktion="teilkauf", betrag_eur=95), 300) is None
    assert braucht_freigabe(_auftrag(), 300) is None
