"""Live-Konsole (Spec §12): Befehle als Textzeilen, Antworten als Text. Fehler werden Text, nie ein Absturz."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path

from pipeline import eingang, sichten
from pipeline.einstellungen import REPO, TZ

HILFE = """Befehle:
  als gast <Reservierung oder Situationsnummer>: <Text>
  als <Abteilung> [V<n>]: <Text>
  fakt V<n> <fakt>=<wert> [@<bezug>] als <rolle> [ab <Zeit>]
  erledigt <Ticket> [Text]
  freigeben <Ticket> [betrag=<n>]   ablehnen <Ticket> <Grund>
  buchung <Wohnung> <von> <bis>     storno <Reservierung>
  scan <Datei> <Wohnung>            transkript <Datei>
  baum [V<n>]
  zeige <Abteilung> | finanzen | lager | gast <Reservierung> | wohnung <Wohnung>
  uhr +20m | uhr +2h | uhr 10:40
  szenario <name>
  protokoll [V<n>]
  waechter
  zeige runde [<Anlage>] | zeige wissen <Wohnung> | zeige faktenblatt V<n>
  vorlauf
  hilfe | ende"""

_SITUATION = re.compile(r"S\d\d")


class Konsole:
    def __init__(self, pipeline):
        self.p = pipeline
        self.gesehen: dict[int, int] = {}     # Vorgang → letzte gezeigte Protokollzeile

    # ------------------------------------------------------------------ Hilfen

    def _jetzt(self) -> datetime:
        return self.p.uhr.jetzt()

    def _aufloesen(self, kennung: str, art: str) -> str:
        return self.p.welt.aufloesen(kennung, art) if _SITUATION.fullmatch(kennung) else kennung

    def _ticket(self, ticket: str) -> str:
        """R11: jedes Segment `S\\d\\d` (vor `#`) wird zur Reservierungs-ID."""
        teile = []
        for seg in ticket.split("/"):
            kopf, raute, rest = seg.partition("#")
            teile.append(self._aufloesen(kopf, "reservierung") + raute + rest)
        return "/".join(teile)

    def _zeit(self, text: str) -> datetime:
        """`HH:MM` (heute) oder ISO."""
        if re.fullmatch(r"\d{1,2}:\d{2}", text):
            h, m = map(int, text.split(":"))
            return self._jetzt().replace(hour=h, minute=m, second=0, microsecond=0)
        zeit = datetime.fromisoformat(text)
        return zeit.replace(tzinfo=TZ) if zeit.tzinfo is None else zeit.astimezone(TZ)

    def _zeilen(self, zeilen) -> str:
        if not zeilen:
            return "(keine neuen Protokollzeilen)"
        return "\n".join(self.p.protokoll.als_text(z) for z in zeilen)

    @staticmethod
    def _vorgang_nr(text: str) -> int:
        m = re.fullmatch(r"[Vv]?(\d+)", text.strip())
        if not m:
            raise ValueError(f"kein Vorgang: {text!r}")
        return int(m.group(1))

    # ------------------------------------------------------------------ Einstieg

    def ausfuehren(self, zeile: str) -> str:
        zeile = zeile.strip()
        if not zeile:
            return ""
        try:
            return self._ausfuehren(zeile)
        except Exception as e:   # Konsole stürzt nie ab
            return f"Fehler: {type(e).__name__}: {e}"

    def _ausfuehren(self, zeile: str) -> str:
        wort, _, rest = zeile.partition(" ")
        rest = rest.strip()
        befehl = {
            "als": self._als, "fakt": self._fakt, "erledigt": self._erledigt, "freigeben": self._freigeben,
            "ablehnen": self._ablehnen, "buchung": self._buchung, "storno": self._storno, "scan": self._scan,
            "transkript": self._transkript, "baum": self._baum, "zeige": self._zeige, "uhr": self._uhr,
            "szenario": self._szenario, "protokoll": self._protokoll, "waechter": self._waechter,
            "vorlauf": self._vorlauf,
        }.get(wort.lower())
        if befehl is None:
            return HILFE
        return befehl(rest)

    # ------------------------------------------------------------------ Befehle

    def _als(self, rest: str) -> str:
        kopf, doppel, text = rest.partition(":")
        if not doppel or not text.strip():
            raise ValueError("Form: als <rolle> [...]: <Text>")
        teile = kopf.split()
        rolle = teile[0].lower()
        text = text.strip()
        if rolle == "gast":
            if len(teile) < 2:
                raise ValueError("Form: als gast <Reservierung>: <Text>")
            res = self._aufloesen(teile[1], "reservierung")
            signal = eingang.nachricht(self._jetzt(), "gast", "Gast", text, self.p.welt, reservierung=res)
        else:
            vorgang = self._vorgang_nr(teile[1]) if len(teile) > 1 else None
            signal = eingang.nachricht(self._jetzt(), rolle, rolle.capitalize(), text, self.p.welt,
                                       vorgang=vorgang)
        return self._zeilen(self.p.einliefern(signal))

    def _fakt(self, rest: str) -> str:
        m = re.fullmatch(r"(\S+)\s+([^=\s]+)=(\S+)(?:\s+@(\S+))?\s+als\s+(\S+)(?:\s+ab\s+(\S+))?", rest)
        if not m:
            raise ValueError("Form: fakt V<n> <fakt>=<wert> [@<bezug>] als <rolle> [ab <Zeit>]")
        vorgang, fakt, wert, bezug, rolle, ab = m.groups()
        bezug = self._aufloesen(bezug, "wohnung") if bezug else ""
        gilt_ab = self._zeit(ab) if ab else None
        return self._zeilen(self.p.fakt(self._vorgang_nr(vorgang), fakt, wert, bezug, rolle, rolle, gilt_ab))

    def _erledigt(self, rest: str) -> str:
        ticket, _, text = rest.partition(" ")
        return self._zeilen(self.p.erledigt(self._ticket(ticket), text.strip(), "Konsole"))

    def _freigeben(self, rest: str) -> str:
        teile = rest.split()
        if not teile:
            raise ValueError("Form: freigeben <Ticket> [betrag=<n>]")
        betrag = None
        for t in teile[1:]:
            if t.startswith("betrag="):
                betrag = float(t.removeprefix("betrag="))
        return self._zeilen(self.p.freigeben(self._ticket(teile[0]), "Konsole", betrag=betrag))

    def _ablehnen(self, rest: str) -> str:
        ticket, _, grund = rest.partition(" ")
        if not grund.strip():
            raise ValueError("Form: ablehnen <Ticket> <Grund>")
        return self._zeilen(self.p.ablehnen(self._ticket(ticket), grund.strip(), "Konsole"))

    def _buchung(self, rest: str) -> str:
        teile = rest.split()
        if len(teile) != 3:
            raise ValueError("Form: buchung <Wohnung> <von> <bis> (Daten als JJJJ-MM-TT)")
        wohnung = self._aufloesen(teile[0], "wohnung")
        signal = eingang.kalender(self._jetzt(), "buchung", wohnung=wohnung, von=date.fromisoformat(teile[1]),
                                  bis=date.fromisoformat(teile[2]), welt=self.p.welt)
        return self._zeilen(self.p.einliefern(signal))

    def _storno(self, rest: str) -> str:
        if not rest:
            raise ValueError("Form: storno <Reservierung>")
        signal = eingang.kalender(self._jetzt(), "storno", reservierung=self._aufloesen(rest, "reservierung"),
                                  welt=self.p.welt)
        return self._zeilen(self.p.einliefern(signal))

    @staticmethod
    def _datei(name: str) -> Path:
        pfad = Path(name)
        return pfad if pfad.is_absolute() or pfad.exists() else REPO / pfad

    def _scan(self, rest: str) -> str:
        teile = rest.split()
        if len(teile) != 2:
            raise ValueError("Form: scan <Datei> <Wohnung>")
        zeilen = []
        for s in eingang.scan(self._datei(teile[0]), teile[1], self._jetzt(), self.p.welt):
            zeilen += self.p.einliefern(s)
        return self._zeilen(zeilen)

    def _transkript(self, rest: str) -> str:
        if not rest:
            raise ValueError("Form: transkript <Datei>")
        return self._zeilen(self.p.einliefern(eingang.transkript(self._datei(rest), self._jetzt(), self.p.welt)))

    def baum_von(self, vorgang_id: int) -> str:
        v = self.p.vorgaenge.get(vorgang_id)
        if v is None:
            raise KeyError(f"Vorgang V{vorgang_id} gibt es nicht")
        fruehere = sum(1 for o in self.p.vorgaenge.values()
                       if o.id < v.id and set(o.wohnung_ids) & set(v.wohnung_ids))
        text = sichten.baum(v, self.p.welt, self.gesehen.get(v.id, 0), fruehere)
        self.gesehen[v.id] = len(self.p.protokoll.zeilen)
        return text

    def _baum(self, rest: str) -> str:
        if rest:
            return self.baum_von(self._vorgang_nr(rest))
        if not self.p.vorgaenge:
            return "Keine Vorgänge."
        return "\n\n".join(self.baum_von(vid) for vid in self.p.vorgaenge)

    def _zeige(self, rest: str) -> str:
        wort, _, arg = rest.partition(" ")
        arg = arg.strip()
        wort = wort.lower()
        if not wort:
            raise ValueError("Form: zeige <Abteilung> | finanzen | lager | gast <Res> | wohnung <Wohnung>")
        if wort == "finanzen":
            return sichten.finanzen(self.p.finanzbuch)
        if wort == "lager":
            return sichten.lager(self.p.lager)
        if wort == "gast":
            return sichten.gast(self._aufloesen(arg, "reservierung"), self.p.aw)
        if wort == "wohnung":
            return sichten.wohnung(self._aufloesen(arg, "wohnung"), self.p)
        if wort == "runde":
            return sichten.runde(self.p, arg or None)
        if wort == "wissen":
            return sichten.wissen(self._aufloesen(arg, "wohnung"), self.p)
        if wort == "faktenblatt":
            v = self.p.vorgaenge.get(self._vorgang_nr(arg))
            if v is None:
                raise KeyError(f"Vorgang {arg} gibt es nicht")
            return sichten.faktenblatt(v)
        return sichten.abteilung(wort, self.p.vorgaenge)

    def _uhr(self, rest: str) -> str:
        jetzt = self._jetzt()
        m = re.fullmatch(r"\+(\d+)\s*([mh])", rest)
        if m:
            menge = int(m.group(1))
            ziel = jetzt + (timedelta(minutes=menge) if m.group(2) == "m" else timedelta(hours=menge))
        elif re.fullmatch(r"\d{1,2}:\d{2}", rest):
            ziel = self._zeit(rest)
            if ziel <= jetzt:
                ziel += timedelta(days=1)
        else:
            raise ValueError("Form: uhr +20m | uhr +2h | uhr 10:40")
        zeilen = self.p.vorspulen(ziel)
        return f"Uhr: {self._jetzt():%d.%m. %H:%M}\n" + self._zeilen(zeilen)

    def _szenario(self, rest: str) -> str:
        if not rest:
            raise ValueError("Form: szenario <name>")
        try:
            from pipeline import szenario  # noqa: PLC0415  (Task 14, nur zur Laufzeit)
        except ImportError:
            return "Fehler: pipeline.szenario fehlt noch (Task 14)."
        sz = szenario.laden(rest)
        ausgabe: list[str] = []

        def nach_schritt(schritt: dict, zeilen) -> None:
            ausgabe.append(f"== {schritt.get('titel') or schritt.get('zeit', '')}")
            ausgabe.append(self._zeilen(zeilen))

        szenario.abspielen(sz, self.p, nach_schritt)
        return "\n".join(ausgabe)

    def _protokoll(self, rest: str) -> str:
        vid = self._vorgang_nr(rest) if rest else None
        zeilen = [z for z in self.p.protokoll.zeilen if vid is None or z.vorgang_id == vid]
        return self._zeilen(zeilen)

    def _waechter(self, rest: str) -> str:
        return sichten.waechter(self.p)

    def _vorlauf(self, rest: str) -> str:
        from pipeline import vorlauf  # noqa: PLC0415
        return self._zeilen(vorlauf.vorlauf(self.p, text=False))


def schleife(pipeline) -> None:
    """Liest Befehle von `input()`, bis `ende`."""
    k = Konsole(pipeline)
    print(f"ArbioOS Pipeline · {pipeline.uhr.jetzt():%d.%m.%Y %H:%M} · 'hilfe' zeigt die Befehle")
    while True:
        try:
            zeile = input(f"[{pipeline.uhr.jetzt():%H:%M}] > ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if zeile.strip().lower() in ("ende", "exit", "quit"):
            break
        if zeile.strip().lower() == "hilfe":
            print(HILFE)
            continue
        ausgabe = k.ausfuehren(zeile)
        if ausgabe:
            print(ausgabe)
