"""Automatik: Guide-Nachrichten vor der Anreise (Spec §24, V10).

Der Guide geht 2 Tage vor der Anreise um 10:00 raus. `aussetzen` hält ihn für eine
Buchung an (Doppelbuchung, Vorab-Umzug), `fortsetzen` gibt ihn wieder frei.
Der Text trägt nur Platzhalter `{geheim:<schlüssel>}`; eingesetzt wird beim Senden.
"""
from datetime import datetime, time, timedelta

from pipeline.einstellungen import TZ
from pipeline.geheim import Tresor

GUIDE_VORLAUF = timedelta(days=2)
GUIDE_UHRZEIT = time(10, 0)


class Automatik:
    def __init__(self, welt, kalender):
        self.welt = welt
        self.kalender = kalender
        self._ausgesetzt: set[str] = set()

    def termin(self, res_id: str) -> datetime:
        r = self.kalender.reservierung(res_id)
        return datetime.combine(r.anreise - GUIDE_VORLAUF, GUIDE_UHRZEIT, tzinfo=TZ)

    def termine(self, ab: datetime, bis: datetime) -> list[tuple[datetime, str]]:
        """Guide-Termine aktiver, nicht ausgesetzter Buchungen in `[ab, bis]`."""
        ergebnis = []
        for r in self.kalender.reservierungen():
            if not r.aktiv or r.id in self._ausgesetzt:
                continue
            zeit = self.termin(r.id)
            if ab <= zeit <= bis:
                ergebnis.append((zeit, r.id))
        return sorted(ergebnis)

    def aussetzen(self, res_id: str) -> None:
        self._ausgesetzt.add(res_id)

    def fortsetzen(self, res_id: str) -> None:
        self._ausgesetzt.discard(res_id)

    def ist_ausgesetzt(self, res_id: str) -> bool:
        return res_id in self._ausgesetzt

    def _wohnung(self, wohnung_id: str):
        wohnungen = getattr(self.welt, "wohnungen", None) or {}
        return wohnungen.get(wohnung_id)

    def guide(self, res_id: str, tresor: Tresor) -> str:
        """Guide für die Wohnung, in der `res` jetzt gebucht ist, mit Codes, die am
        Anreisetag gelten (als Platzhalter)."""
        r = self.kalender.reservierung(res_id)
        ankunft = datetime.combine(r.anreise, time.fromisoformat(r.anreise_zeit), tzinfo=TZ)
        w = self._wohnung(r.wohnung_id)
        name = getattr(w, "name", None) or r.wohnung_id
        zeilen = [f"Willkommen! Ihre Anreise: {r.anreise:%d.%m.%Y} ab {r.anreise_zeit} Uhr, "
                  f"Wohnung {name}."]
        haus = getattr(w, "haus", None)
        if haus:
            k = tresor.gueltig(f"haus:{haus}", ankunft)
            if k:
                zeilen.append(f"Haustür: {{geheim:{k}}}")
        for k in tresor.schluessel("code:"):
            if k.endswith(f":{res_id}"):
                zeilen.append(f"Wohnungstür: {{geheim:{k}}}")
        if tresor.hat(f"wlan:{r.wohnung_id}"):
            zeilen.append(f"WLAN: {{geheim:wlan:{r.wohnung_id}}}")
        zeilen.append(f"Abreise: {r.abreise:%d.%m.%Y} bis {r.abreise_zeit} Uhr.")
        return "\n".join(zeilen)
