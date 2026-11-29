"""Was ein Workflow sieht (Task 9; R48 ergänzt weitere Felder)."""
from dataclasses import dataclass, field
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
    # Task 25: Stufe 4 formuliert mit der KI des Kerns (fehlt sie, gilt die Vorlage);
    # Postfach = Mails mit Wohnungsbezug aus Stufe 0 (für das Faktenblatt, Spec §17.3)
    ki: object | None = None
    postfach: list = field(default_factory=list)
    lager: object | None = None
