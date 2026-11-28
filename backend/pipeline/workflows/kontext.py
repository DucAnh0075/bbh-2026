"""Was ein Workflow sieht (Task 9; R48 ergänzt weitere Felder)."""
from dataclasses import dataclass
from datetime import datetime

from pipeline.modell import Vorgang


@dataclass
class Kontext:
    welt: object
    kalender: object
    preise: dict[str, float]
    jetzt: datetime                    # nur für den Kern; Workflows lesen keine Uhr (R17)
    vorgaenge: dict[int, Vorgang]
    # R48 (Task 24): Datenquellen der Fassung 4; Workflows lesen nur über diese Felder (R47)
    reinigungsplan: object | None = None
    zugangscodes: object | None = None
    wissen: object | None = None
    automatik: object | None = None
    tresor: object | None = None
    archiv: object | None = None
