"""Task 15: Live-Konsole und `python -m pipeline`."""
from datetime import timedelta

from pipeline import __main__ as haupt
from pipeline.konsole import HILFE, Konsole
from pipeline.ki import KeineKI
from tests.conftest import M1, R1
from tests.test_kern import akt1, dusche_lauf, neu
from tests.test_sichten import bis_schritt


def test_wohnung_sicht():
    p = dusche_lauf(neu(), pruefen=False)
    text = Konsole(p).ausfuehren("zeige wohnung S14")
    assert "Musterhof 1" in text
    assert "V1" in text


def test_konsole_fakt_und_uhr():
    p = neu()
    akt1(p)
    k = Konsole(p)
    k.ausfuehren("fakt V1 teil_noetig=Mischbatterie als handwerker")
    assert p.vorgaenge[1].wert("teil_noetig") == "Mischbatterie"
    vorher = p.uhr.jetzt()
    k.ausfuehren("uhr +25m")
    assert p.uhr.jetzt() == vorher + timedelta(minutes=25)
    k.ausfuehren("uhr +1h")
    assert p.uhr.jetzt() == vorher + timedelta(minutes=85)


def test_konsole_fakt_mit_bezug_und_ab():
    p = neu()
    akt1(p)
    k = Konsole(p)
    k.ausfuehren("fakt V1 teil_noetig=Mischbatterie als handwerker")
    aus = k.ausfuehren("fakt V1 teil_im_lager=ja @Mischbatterie als lager ab 2026-12-02T12:00")
    assert not aus.startswith("Fehler"), aus
    assert p.vorgaenge[1].wert("teil_im_lager", "Mischbatterie") == "ja"
    assert "gilt seit 02.12. 12:00" in aus


def test_konsole_uhr_uhrzeit():
    p = neu()
    k = Konsole(p)
    k.ausfuehren("uhr 10:40")
    assert f"{p.uhr.jetzt():%d.%m. %H:%M}" == "03.12. 10:40"
    k.ausfuehren("uhr 09:00")                       # liegt zurück: morgen
    assert f"{p.uhr.jetzt():%d.%m. %H:%M}" == "04.12. 09:00"


def test_konsole_fehler_ist_text():
    p = neu()
    aus = Konsole(p).ausfuehren("erledigt V9/gibt/es/nicht#1")
    assert aus.startswith("Fehler:")
    assert Konsole(p).ausfuehren("fakt kaputt").startswith("Fehler:")


def test_konsole_unbekannt_ist_hilfe():
    assert Konsole(neu()).ausfuehren("tanzen") == HILFE


def test_konsole_als_gast_ohne_ki():
    p = neu()
    assert isinstance(p.ki, KeineKI)
    aus = Konsole(p).ausfuehren("als gast S14: Die Dusche ist kaputt")
    assert not aus.startswith("Fehler"), aus
    v = p.vorgaenge[1]
    assert v.fallart == "sonstiges"
    assert v.wohnung_ids == [M1]
    assert any(t.soll.aktion == "frage" for t in v.tickets.values())


def test_konsole_klick_mit_situationsnummer():
    """R11: S-Nummern in Ticket-Argumenten werden zu Reservierungs-IDs."""
    p = neu()
    akt1(p)
    k = Konsole(p)
    aus = k.ausfuehren("erledigt V1/gaestekommunikation/angebot/S14#1")
    assert not aus.startswith("Fehler"), aus
    assert R1 in aus


def test_konsole_baum_markiert_nur_neues():
    p, _ = bis_schritt(1)
    k = Konsole(p)
    erst = k.ausfuehren("baum V1")
    assert erst.splitlines()[0].startswith("Vorgang V1")
    assert any(z.startswith("+") for z in erst.splitlines())
    zweit = k.ausfuehren("baum V1")
    assert not any(z[:1] in "+~-✓!" for z in zweit.splitlines()[5:])
    k.ausfuehren("als gast S14: Ja gern")          # KeineKI: neuer Vorgang, V1 bleibt unberührt
    assert "Vorgang V2" in k.ausfuehren("baum")


def test_konsole_zeige_sichten():
    p = dusche_lauf(neu(), pruefen=False)
    k = Konsole(p)
    assert "zugesagt 180" in k.ausfuehren("zeige finanzen")
    assert "Mischbatterie: 1" in k.ausfuehren("zeige lager")
    assert "handwerker/auftrag#1" in k.ausfuehren("zeige handwerker")
    assert "Nachrichten an Gast" in k.ausfuehren("zeige gast S14")
    assert "ABSCHLUSS" in k.ausfuehren("protokoll V1")
    assert "keine Funde" in k.ausfuehren("waechter")


def test_main_szenario(capsys):
    """Ohne pipeline.szenario (Task 14) eine klare Meldung, mit ihm läuft die Dusche durch."""
    try:
        import pipeline.szenario  # noqa: F401
    except ImportError:
        assert haupt.main(["szenario", "dusche"]) == 1
        assert "Task 14" in capsys.readouterr().out
        return
    assert haupt.main(["szenario", "dusche"]) == 0
    aus = capsys.readouterr().out
    assert "Vorgang V1" in aus and "Finanzbuch" in aus and "Bestand" in aus
