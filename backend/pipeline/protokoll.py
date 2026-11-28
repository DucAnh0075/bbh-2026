"""Protokoll: jede Zeile mit Zeit, Art und Text (Zahlenschutz, Spec §9)."""
from dataclasses import dataclass
from datetime import datetime

from pipeline.geheim import schutz

ARTEN: tuple[str, ...] = tuple(
    "EINGANG ZUORDNEN FAKT IGNORIERT WIDERSPR WIEDER PRIO WEG LAGE FOLGE NEU ZURÜCK "
    "GEGENZUG GEÄNDERT WARTET FREIGABE ERLEDIGT BLOCKER FRIST BUCHUNG LAGER NACHRICHT "
    "ABSCHLUSS VERKNÜPFT GELÖST".split()
)
# R45 (Task 24): neue Arten der Fassung 4.
ARTEN = ARTEN + tuple(
    a for a in "WAECHTER ZUSAGE WISSEN RUNDE SZENARIO GELÖST RESSOURCE KOSTEN".split() if a not in ARTEN
)


def zahlenschutz(text: str) -> str:
    """Ersetzt Codes (4–8 Ziffern, auch mit `#`, und alle Tresor-Werte) durch ein
    stabiles Token `[geheim:<4 hex>]` (Task 23: läuft über `geheim.schutz`)."""
    return schutz(text)


@dataclass(frozen=True)
class Zeile:
    nr: int
    zeit: datetime
    art: str
    text: str
    vorgang_id: int | None


class Protokoll:
    def __init__(self, uhr):
        self.uhr = uhr
        self.zeilen: list[Zeile] = []

    def schreiben(self, art: str, text: str, vorgang_id: int | None = None) -> Zeile:
        if art not in ARTEN:
            raise ValueError(f"Unbekannte Protokoll-Art: {art}")
        zeile = Zeile(len(self.zeilen) + 1, self.uhr.jetzt(), art, text, vorgang_id)
        self.zeilen.append(zeile)
        return zeile

    def seit(self, nr: int, vorgang_id: int | None = None) -> list[Zeile]:
        return [
            z for z in self.zeilen
            if z.nr > nr and (vorgang_id is None or z.vorgang_id == vorgang_id)
        ]

    def als_text(self, zeile: Zeile) -> str:
        return f"{zeile.zeit:%H:%M}  {zeile.art:<9} {zeile.text}"
