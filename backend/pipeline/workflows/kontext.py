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
