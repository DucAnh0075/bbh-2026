"""Kalender: Buchungen, Holds und Sperren je Wohnung (Spec §7, §17.2).

Arbeitet auf Kopien der Reservierungen. Alle anderen Module lesen den aktuellen
Stand einer Reservierung hier (nach Umbuchen, Verkürzen, Storno), nicht aus der Welt.
Eine Belegung überlappt `[von, bis)`, wenn `anreise < bis and abreise > von`.
"""
from dataclasses import dataclass, replace
from datetime import date, datetime, time

from pipeline.einstellungen import TZ
from pipeline.modell import Reservierung


class HoldKonflikt(ValueError):
    """Ein Hold sperrt alle Kanäle: Buchung auf eine Wohnung mit Hold wird abgelehnt."""

    def __init__(self, wohnung_id: str, hold_id: str, vorgang_id: int, art: str = "Hold"):
        self.wohnung_id = wohnung_id
        self.hold_id = hold_id
        self.vorgang_id = vorgang_id
        super().__init__(f"Buchung auf {wohnung_id} abgelehnt, weil {art} V{vorgang_id}")


@dataclass(frozen=True)
class _Block:
    id: str
    wohnung_id: str
    von: date
    bis: date
    vorgang_id: int


def _ueberlappt(anfang: date, ende: date, von: date, bis: date) -> bool:
    return anfang < bis and ende > von


def _zeitpunkt(tag: date, uhrzeit: str) -> datetime:
    return datetime.combine(tag, time.fromisoformat(uhrzeit), tzinfo=TZ)


class Kalender:
    def __init__(self, reservierungen: list[Reservierung]):
        self._res: dict[str, Reservierung] = {r.id: replace(r) for r in reservierungen}
        self._holds: dict[str, _Block] = {}
        self._sperren: dict[str, _Block] = {}
        self._eingezogen: dict[str, datetime] = {}
        self._ausgezogen: dict[str, datetime] = {}
        self._neu = 0
        self._hold_nr = 0
        self._sperre_nr = 0

    # --- Lesen ----------------------------------------------------------

    def _aktive(self, wohnung_id: str):
        return (r for r in self._res.values() if r.aktiv and r.wohnung_id == wohnung_id)

    def belegung(self, wohnung_id: str, von: date, bis: date,
                 ausser_vorgang: int | None = None) -> str | None:
        """`None`, wenn frei; sonst der Grund des frühesten Hindernisses."""
        hindernisse: list[tuple[date, str]] = []
        for r in self._aktive(wohnung_id):
            if _ueberlappt(r.anreise, r.abreise, von, bis):
                grund = (f"belegt bis {r.abreise:%d.%m.}" if r.anreise <= von
                         else f"belegt ab {r.anreise:%d.%m.}")
                hindernisse.append((r.anreise, grund))
        for bloecke, text in ((self._holds, "Hold V{}"), (self._sperren, "gesperrt (V{})")):
            for b in bloecke.values():
                if (b.wohnung_id == wohnung_id and b.vorgang_id != ausser_vorgang
                        and _ueberlappt(b.von, b.bis, von, bis)):
                    hindernisse.append((b.von, text.format(b.vorgang_id)))
        if not hindernisse:
            return None
        return min(hindernisse, key=lambda h: h[0])[1]

    def frei(self, wohnung_id: str, von: date, bis: date,
             ausser_vorgang: int | None = None) -> bool:
        return self.belegung(wohnung_id, von, bis, ausser_vorgang) is None

    def reservierung(self, res_id: str) -> Reservierung:
        return self._res[res_id]

    def reservierungen(self) -> list[Reservierung]:
        return list(self._res.values())

    def reservierung_am(self, wohnung_id: str, tag: date) -> Reservierung | None:
        for r in self._aktive(wohnung_id):
            if r.anreise <= tag < r.abreise:
                return r
        return None

    def naechste_anreise(self, wohnung_id: str, ab: date) -> date | None:
        tage = [r.anreise for r in self._aktive(wohnung_id) if r.anreise >= ab]
        return min(tage, default=None)

    def wohnung_von(self, res_id: str) -> str:
        return self._res[res_id].wohnung_id

    # --- Anwesenheit (R34, Spec §17.2) ---------------------------------

    def eingezogen(self, res_id: str, zeit: datetime) -> None:
        """Fakt `eingezogen`: tatsächlicher Einzug."""
        self._eingezogen[res_id] = zeit

    def ausgezogen(self, res_id: str, zeit: datetime) -> None:
        """Fakt `ausgezogen`: tatsächlicher Auszug."""
        self._ausgezogen[res_id] = zeit

    def anwesend(self, wohnung_id: str, zeitpunkt: datetime) -> Reservierung | None:
        """Wer ist zu diesem Zeitpunkt in der Wohnung? Von `anreise + anreise_zeit`
        (früher, wenn eingezogen) bis `abreise + abreise_zeit` (früher, wenn ausgezogen)."""
        for r in self._aktive(wohnung_id):
            beginn = _zeitpunkt(r.anreise, r.anreise_zeit)
            ende = _zeitpunkt(r.abreise, r.abreise_zeit)
            if r.id in self._eingezogen:
                beginn = min(beginn, self._eingezogen[r.id])
            if r.id in self._ausgezogen:
                ende = min(ende, self._ausgezogen[r.id])
            if beginn <= zeitpunkt < ende:
                return r
        return None

    # --- Ändern ---------------------------------------------------------

    def buchen(self, wohnung_id: str, von: date, bis: date, res_id: str | None = None,
               ausser_vorgang: int | None = None) -> str:
        """Neue Buchung. Ein Hold eines anderen Vorgangs sperrt alle Kanäle → `HoldKonflikt`."""
        for b in self._holds.values():
            if (b.wohnung_id == wohnung_id and b.vorgang_id != ausser_vorgang
                    and _ueberlappt(b.von, b.bis, von, bis)):
                raise HoldKonflikt(wohnung_id, b.id, b.vorgang_id)
        for b in self._sperren.values():      # Task 35: eine Sperre gilt ebenso für alle Kanäle
            if b.wohnung_id == wohnung_id and _ueberlappt(b.von, b.bis, von, bis):
                raise HoldKonflikt(wohnung_id, b.id, b.vorgang_id, "Sperre")
        if res_id is None:
            self._neu += 1
            res_id = f"NEU-{self._neu}"
        self._res[res_id] = Reservierung(
            id=res_id, wohnung_id=wohnung_id, anreise=von, abreise=bis,
            gast_name="", sprache="", erwachsene=0, kinder=0, babys=0, haustiere=0,
            notizen="", aktiv=True,
        )
        return res_id

    def stornieren(self, res_id: str) -> None:
        self._res[res_id] = replace(self._res[res_id], aktiv=False)

    def hold(self, wohnung_id: str, von: date, bis: date, vorgang_id: int) -> str:
        self._hold_nr += 1
        hold_id = f"H{self._hold_nr}"
        self._holds[hold_id] = _Block(hold_id, wohnung_id, von, bis, vorgang_id)
        return hold_id

    def hold_aufheben(self, hold_id: str) -> None:
        del self._holds[hold_id]

    def umbuchen(self, res_id: str, neue_wohnung: str) -> str:
        alt = self._res[res_id].wohnung_id
        self._res[res_id] = replace(self._res[res_id], wohnung_id=neue_wohnung)
        return alt

    def verkuerzen(self, res_id: str, neue_abreise: date) -> date:
        if neue_abreise > self._res[res_id].abreise:
            raise ValueError(f"{res_id}: {neue_abreise} liegt nach der Abreise")
        return self.abreise_setzen(res_id, neue_abreise)

    def verlaengern(self, res_id: str, abreise: date) -> date:
        """Spätere Abreise (Spec §25, V10). Prüft nur die Richtung; Belegung prüft die
        Außenwelt. Gibt die alte Abreise zurück."""
        if abreise < self._res[res_id].abreise:
            raise ValueError(f"{res_id}: {abreise} liegt vor der Abreise")
        return self.abreise_setzen(res_id, abreise)

    def abreise_setzen(self, res_id: str, abreise: date) -> date:
        """R3: setzt die Abreise ohne Richtungsprüfung, gibt die alte zurück."""
        alt = self._res[res_id].abreise
        self._res[res_id] = replace(self._res[res_id], abreise=abreise)
        return alt

    def sperren(self, wohnung_id: str, von: date, bis: date, vorgang_id: int) -> str:
        self._sperre_nr += 1
        sperre_id = f"SP{self._sperre_nr}"
        self._sperren[sperre_id] = _Block(sperre_id, wohnung_id, von, bis, vorgang_id)
        return sperre_id

    def entsperren(self, sperre_id: str) -> None:
        del self._sperren[sperre_id]
