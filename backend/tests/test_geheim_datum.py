"""T15b: Datumsangaben sind keine Codes (geheim.schutz, auch Protokoll)."""
from pipeline.geheim import schutz
from pipeline.protokoll import zahlenschutz


def test_datum_bleibt():
    assert schutz("am 2026-12-03 um 09:00") == "am 2026-12-03 um 09:00"
    assert schutz("03.12.2026") == "03.12.2026"
    assert schutz("ab 2026-12-03T09:40") == "ab 2026-12-03T09:40"
    assert schutz("ab 2026-12-03T09:40:00+01:00.") == "ab 2026-12-03T09:40:00+01:00."
    assert zahlenschutz("Termin 3.12.2026, Code 4711").startswith("Termin 3.12.2026, Code [geheim:")


def test_codes_bleiben_maskiert():
    for text in ("Code 4711", "2026#", "Code 2026", "482913", "2026-12", "2026-12-03#"):
        out = schutz(text)
        assert not any(z in out for z in ("4711", "2026", "482913")), text
    assert schutz("Code 4711").startswith("Code [geheim:")


def test_idempotent_mit_datum():
    einmal = schutz("am 2026-12-03, Code 4711")
    assert schutz(einmal) == einmal and "2026-12-03" in einmal


def test_nur_echte_daten():
    for text, code in (("12.34.5678", "5678"), ("0815-12-34", "0815"), ("Code 1234-56-78", "1234"),
                       ("2026-13-01", "2026"), ("32.12.2026", "2026"), ("01.01.2150", "2150")):
        assert code not in schutz(text), text
    assert schutz("1.2.1999") == "1.2.1999"
    assert schutz("1999-12-31") == "1999-12-31"
