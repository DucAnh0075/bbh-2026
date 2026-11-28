"""Kern: die eine Tür `einliefern(signal)` (Spec §3, §3.3, §3.4, §4.1, §4.2, §5.1, §6.2, §6.4).

Jedes Signal läuft durch Eingang → Verstehen → Zuordnen → Tagebuch → Durchrechnen
(Dringlichkeit, Lage, Wegwahl, Workflow-Soll, Abgleich, Folgen, Abschluss).
Signale werden nacheinander verarbeitet, keine Threads. Die Uhrzeit wirkt nur über
Fristen-Signale aus `vorspulen` (Review Focus 4).
"""
from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Literal

from pipeline import (
    abgleich,
    dringlichkeit,
    eingang,
    fakten,
    ki_kontext,
    lage,
    modell,
    wegwahl,
    workflows,
    zustaendig,
)
from pipeline import einstellungen as einstellungen_modul
from pipeline.aussenwelt import Aussenwelt
from pipeline.einstellungen import MINIWELT, REPO
from pipeline.finanzbuch import Finanzbuch
from pipeline.kalender import HoldKonflikt, Kalender
from pipeline.ki import KI, KeineKI, KIFehler
from pipeline.lager import Lager
from pipeline.lager import laden as lager_laden
from pipeline.lager import preise_laden
from pipeline.modell import (
    Dringlichkeit,
    Folgeaufgabe,
    Meldung,
    Problem,
    SollTicket,
    Signal,
    Verstaendnis,
    Vorgang,
)
from pipeline.protokoll import Protokoll, Zeile, zahlenschutz
from pipeline.tagebuch import eintragen
from pipeline.uhr import Uhr
from pipeline.welt import Welt
from pipeline.workflows.kontext import Kontext
from pipeline.zuordnen import zuordnen_mit_grund

# Vertrag V2 (Heimat modell.py, R24) plus die V9-Fakten, die der Kern selbst braucht.
# Was modell.py kennt, gewinnt (Task 24 ergänzt dort).
_V9: dict[str, str] = {
    "symptom_beendet": "wohnung", "funktion_ok": "wohnung", "nachweis": "wohnung",
    "gast_bestaetigt": "wohnung", "eingezogen": "res", "ausgezogen": "res",
}
BEZUG_STANDARD: dict[str, str] = {**_V9, **modell.BEZUG_STANDARD}

# Diese Fakten beziehen sich auf das Objekt des Vorgangs, wenn er eins hat (R33).
OBJEKT_FAKTEN = frozenset({"defekt", "gast_meldet_behoben", "symptom_beendet", "funktion_ok",
                           "nachweis", "gast_bestaetigt"})
# Fakten mit einem Ticket-Schlüssel als Bezug, die ein Klick mit Text als Nachweis trägt.
KLICK_NACHWEIS = frozenset({"gutschrift_beleg", "ergebnis", "ausgezahlt", "teil_zurueck"})

MAX_DURCHLAEUFE = 5
MAX_KASKADE = 50
NACHFRAGEN_FRIST = timedelta(hours=24)


def _eur(x: float) -> str:
    return f"{x:.0f} €" if float(x).is_integer() else f"{x:.2f} €"


class Pipeline:
    def __init__(self, welt, uhr: Uhr, protokoll: Protokoll, einstellungen, kalender: Kalender,
                 finanzbuch: Finanzbuch, lager: Lager, preise: dict, ki: KI | None = None,
                 stufe2: bool = True):
        self.welt = welt
        self.uhr = uhr
        self.protokoll = protokoll
        self.einstellungen = einstellungen
        self.kalender = kalender
        self.finanzbuch = finanzbuch
        self.lager = lager
        self.preise = preise
        self.ki: KI = ki if ki is not None else KeineKI()
        self.stufe2 = stufe2
        self.aw = Aussenwelt(kalender, finanzbuch, lager)
        self.vorgaenge: dict[int, Vorgang] = {}
        self.verarbeitet: set[str] = set()
        self.folgeaufgaben: list[Folgeaufgabe] = []
        self._system_nr = 0
        self._letztes_soll: dict[int, set[str]] = {}
        self._letztes_erledigt: dict[int, set[str]] = {}
        self._geloest_um: dict[int, datetime] = {}
        self._nachfragen_res: dict[int, str | None] = {}
        self._frist_gemeldet: set[str] = set()

    # ------------------------------------------------------------------ Hilfen

    @property
    def schwelle(self) -> float:
        return float(getattr(self.einstellungen, "freigabe_schwelle_eur", 300.0))

    @property
    def beruhigung_min(self) -> int:
        return int(getattr(self.einstellungen, "beruhigung_min", 15))

    def _kontext(self) -> Kontext:
        return Kontext(welt=self.welt, kalender=self.kalender, preise=self.preise,
                       jetzt=self.uhr.jetzt(), vorgaenge=self.vorgaenge)

    def _stadt(self, v: Vorgang) -> str:
        if not v.wohnung_ids or v.wohnung_ids[0] not in self.welt.wohnungen:
            return ""
        return self.welt.wohnung(v.wohnung_ids[0]).stadt

    def _freigeber(self, v: Vorgang):
        stadt = self._stadt(v)
        return lambda art: zustaendig.freigeber(art, stadt, self.welt, self.uhr.jetzt())

    def _schreiben(self, art: str, text: str, vorgang_id: int | None = None) -> Zeile:
        return self.protokoll.schreiben(art, text, vorgang_id)

    def _objekt_bezug(self, v: Vorgang) -> str:
        if v.objekt and v.objekt != "wohnung":
            return v.objekt
        return v.wohnung_ids[0] if v.wohnung_ids else ""

    def _bezug(self, v: Vorgang, m: Meldung, signal: Signal | None = None) -> Meldung:
        """Leerer Bezug → Standard-Bezug nach V2 (R8a)."""
        if m.bezug:
            return m
        art = BEZUG_STANDARD.get(m.fakt, "")
        d = v.dringlichkeit
        bezug = ""
        if art == "wohnung":
            bezug = (self._objekt_bezug(v) if m.fakt in OBJEKT_FAKTEN
                     else (v.wohnung_ids[0] if v.wohnung_ids else ""))
        elif art == "ausweich":
            bezug = (d.ausweich_id if d else None) or ""
        elif art == "res":
            bezug = ((d.reservierung_id if d else None)
                     or (signal.reservierung_id or signal.res_bezug if signal else None) or "")
        elif art == "teil":
            bezug = v.wert("teil_noetig") or ""
        return replace(m, bezug=bezug) if bezug else m

    def _system_signal(self, v: Vorgang, rolle: str = "system") -> Signal:
        self._system_nr += 1
        return Signal(id=f"system-{self._system_nr}", zeit=self.uhr.jetzt(), quelle="system",
                      absender="Pipeline" if rolle == "system" else "Gemini", rolle=rolle,
                      vorgang_id=v.id)

    def _vorgang_anlegen(self, signal: Signal):
        def neu(fallart: str, symptom: str | None, wohnung_ids: list[str], haus_id: str,
                objekt: str = "wohnung") -> Vorgang:
            vid = max(self.vorgaenge, default=0) + 1
            v = Vorgang(id=vid, fallart=fallart, symptom=symptom, wohnung_ids=list(wohnung_ids),
                        haus_id=haus_id, eroeffnet_um=signal.zeit, objekt=objekt or "wohnung",
                        geschichte=signal.reservierung_id or signal.res_bezug)
            self.vorgaenge[vid] = v
            return v
        return neu

    # ------------------------------------------------------------------ Eintragen

    def _eintragen(self, v: Vorgang, m: Meldung, signal: Signal) -> str:
        """Eine Meldung ins Tagebuch, mit Sicherheitsregel, Protokoll und Nebenwirkungen.
        Gibt die Ergebnis-Art zurück."""
        m = self._bezug(v, m, signal)
        w = v.wohnung_ids[0] if v.wohnung_ids else ""
        if (m.fakt == "defekt" and m.wert == "nein" and signal.rolle == "gast"
                and (v.symptom in modell.SICHERHEITSRELEVANT or v.wert("gefahr", w) == "ja")):
            self._schreiben("WIDERSPR",
                            f"defekt=nein von {signal.absender} (gast): Entwarnung durch den Gast "
                            "zählt hier nicht, Handwerker bleibt", v.id)
            m = Meldung("gast_meldet_behoben", "ja", m.bezug, m.gilt_ab)

        if m.fakt in ("eingezogen", "ausgezogen") and m.wert == "ja" and m.bezug:
            zeit = m.gilt_ab or signal.zeit
            try:
                getattr(self.kalender, m.fakt)(m.bezug, zeit)
            except KeyError:
                pass

        wf = workflows.fuer(v.fallart)
        erg = eintragen(v, m, signal, getattr(wf, "FAKTEN", None))
        if erg.art in ("uebernommen", "korrektur"):
            text = erg.text
            if m.gilt_ab is not None and m.gilt_ab != signal.zeit:
                text += f", gilt seit {m.gilt_ab:%d.%m. %H:%M}"
            self._schreiben("FAKT", zahlenschutz(text), v.id)
        elif erg.art == "neue_runde":
            self._schreiben("WIEDER", zahlenschutz(erg.text), v.id)
        elif erg.art in ("widerspruch", "ohne_wirkung"):
            self._schreiben("WIDERSPR", zahlenschutz(erg.text), v.id)
        else:
            self._schreiben("IGNORIERT", zahlenschutz(erg.text), v.id)
            return erg.art

        # Nebenwirkungen in der Außenwelt (Zustand für den Gegenzug).
        r = v.runde
        if m.wert == "ja" and m.fakt in ("teil_gekauft", "teil_verbaut"):
            kauf = modell.ticket_id(v.id, f"handwerker/teilkauf/{m.bezug}#{r}")
            if m.fakt == "teil_gekauft":
                self.aw.merken(kauf, "gekauft")
            else:
                self.aw.merken(kauf, "verbaut")
                self.aw.merken(modell.ticket_id(v.id, f"lager/entnahme/{m.bezug}#{r}"), "verbaut")
        if m.fakt == "handwerker_vor_ort" and m.wert == "ja":
            self.aw.merken(modell.ticket_id(v.id, f"handwerker/auftrag#{r}"), "vor_ort")
        return erg.art

    # ------------------------------------------------------------------ Einliefern

    def einliefern(self, signal: Signal) -> list[Zeile]:
        start = len(self.protokoll.zeilen)
        if signal.id in self.verarbeitet:
            self._schreiben("EINGANG", f"{signal.quelle} {signal.id} (bereits verarbeitet)")
            return self.protokoll.zeilen[start:]
        self.verarbeitet.add(signal.id)
        self._schreiben("EINGANG", self._eingang_text(signal), signal.vorgang_id)

        if signal.quelle == "kalender":
            self._kalender(signal)
            return self.protokoll.zeilen[start:]

        vs = self._verstehen(signal)
        beruehrt: list[Vorgang] = []

        def merken(v: Vorgang) -> None:
            if all(b.id != v.id for b in beruehrt):
                beruehrt.append(v)

        paare = self._probleme(signal, vs)
        if signal.vorgang_id in self.vorgaenge:          # Regel 1: alles an diesen Vorgang
            paare = [(paare[0][0], [m for _, ms in paare for m in ms])]
        alle_meldungen: list[Meldung] = []
        for problem, meldungen in paare:
            vs_p = replace(vs, fallart=problem.fallart, symptom=problem.symptom,
                           meldungen=meldungen, probleme=[])
            treffer = zuordnen_mit_grund(signal, vs_p, self.vorgaenge, self.welt, signal.zeit,
                                         self._vorgang_anlegen(signal), objekt=problem.objekt)
            for v, grund, ist_neu in treffer:
                self._schreiben("ZUORDNEN", f"V{v.id}: {grund}", v.id)
                if signal.rolle == "gast" and signal.text:
                    v.nachrichten.append(zahlenschutz(signal.text))
                v.merkmale |= set(vs.merkmale)
                if ist_neu and vs.klar is False:
                    self._eintragen(v, Meldung("gast_unbekannt", "ja"), self._system_signal(v))
                for m in meldungen:
                    self._eintragen(v, m, signal)
                merken(v)
            alle_meldungen += meldungen

        # Quer-Meldungen (R7: auch ohne Vorgang).
        for m in alle_meldungen:
            if m.fakt != "bezugsfertig" or not m.bezug:
                continue
            for o in list(self.vorgaenge.values()):
                if any(b.id == o.id for b in beruehrt) or o.status != "offen":
                    continue
                if m.bezug in o.ausweich_basis or m.bezug in o.wohnung_ids:
                    self._eintragen(o, m, signal)
                    merken(o)

        self._kaskade(beruehrt, signal.zeit)
        return self.protokoll.zeilen[start:]

    def _eingang_text(self, signal: Signal) -> str:
        if signal.quelle == "kalender":
            d = signal.daten
            teile = [str(d.get("art", ""))]
            if d.get("wohnung"):
                teile.append(str(d["wohnung"]))
            if d.get("reservierung"):
                teile.append(str(d["reservierung"]))
            if d.get("von") and d.get("bis"):
                teile.append(f"{d['von']:%d.%m.}–{d['bis']:%d.%m.}")
            return "kalender: " + " ".join(teile)
        text = f"{signal.quelle} von {signal.absender} ({signal.rolle})"
        if signal.text:
            text += ": " + zahlenschutz(signal.text)
        return text

    def _verstehen(self, signal: Signal) -> Verstaendnis:
        if signal.vorverstanden is not None:
            return signal.vorverstanden
        try:
            return self.ki.verstehen(signal, ki_kontext.verstehen(signal, self.welt))
        except KIFehler:
            return Verstaendnis(klar=False)

    def _probleme(self, signal: Signal, vs: Verstaendnis) -> list[tuple[Problem, list[Meldung]]]:
        """R33: je Problem eine Zuordnung. Ohne `probleme` gilt genau eins aus der Fallart.
        Meldungen außerhalb der Probleme gehen an das erste Problem."""
        if not vs.probleme:
            objekt = signal.objekt or "wohnung"
            return [(Problem(vs.fallart, vs.symptom, objekt, tuple(vs.meldungen)),
                     list(vs.meldungen))]
        paare = []
        for i, p in enumerate(vs.probleme):
            meldungen = list(p.meldungen) + (list(vs.meldungen) if i == 0 else [])
            paare.append((p, meldungen))
        return paare

    def _kalender(self, signal: Signal) -> None:
        d = signal.daten
        art = d.get("art")
        wohnung = d.get("wohnung")
        if art == "buchung":
            try:
                self.kalender.buchen(wohnung, d["von"], d["bis"], d.get("reservierung"))
            except HoldKonflikt as fehler:
                self._schreiben("IGNORIERT", str(fehler), fehler.vorgang_id)
                return
        elif art == "storno":
            res_id = d.get("reservierung")
            try:
                wohnung = self.kalender.reservierung(res_id).wohnung_id   # R8b
                self.kalender.stornieren(res_id)
            except KeyError:
                self._schreiben("IGNORIERT", f"Storno {res_id}: Reservierung unbekannt")
                return
        else:
            self._schreiben("IGNORIERT", f"Kalender-Art {art!r} unbekannt")
            return
        betroffen = [v for v in self.vorgaenge.values()
                     if v.status != "erledigt"
                     and (wohnung in v.ausweich_basis or wohnung in v.wohnung_ids)]
        self._kaskade(betroffen, signal.zeit)

    def _kaskade(self, beruehrt: list[Vorgang], anlass: datetime) -> None:
        """Schritt 9: berührte, dann abhängige Vorgänge durchrechnen (R39: T25 ersetzt das
        durch die Fixpunkt-Schleife)."""
        fertig: set[int] = set()
        for v in beruehrt:
            self.durchrechnen(v, anlass)
            fertig.add(v.id)
        wohnungen = {w for v in beruehrt for w in v.wohnung_ids}
        for o in list(self.vorgaenge.values()):
            if o.id in fertig or o.status == "erledigt":
                continue
            if o.ausweich_basis & wohnungen:
                self.durchrechnen(o, anlass)
                fertig.add(o.id)
        ids = {v.id for v in beruehrt}
        for o in list(self.vorgaenge.values()):
            if o.id not in fertig and o.ursache in ids:
                self.durchrechnen(o, anlass)
                fertig.add(o.id)

    # ------------------------------------------------------------------ Durchrechnen

    def durchrechnen(self, v: Vorgang, anlass: datetime, _tiefe: int = 0) -> None:
        if _tiefe > MAX_KASKADE:
            return
        andere: list[int] = []
        w = workflows.fuer(v.fallart)
        k = self._kontext()
        for _ in range(MAX_DURCHLAEUFE):
            self._abgleichen(v, anlass, w, k)
            eigene = False
            for ziel, m in w.folgen(v, k):
                o = self.vorgaenge.get(ziel)
                if o is None:
                    continue
                art = self._eintragen(o, m, self._system_signal(o))
                if art == "ignoriert":
                    continue
                if ziel == v.id:
                    eigene = True
                elif ziel not in andere:
                    andere.append(ziel)
            if not eigene:
                break

        # 6a. Folge-Vorgänge
        for f in getattr(w, "folgevorgaenge", lambda v, k: [])(v, k):
            if any(o.ursache == v.id and o.fallart == f["fallart"] for o in self.vorgaenge.values()):
                continue
            vid = max(self.vorgaenge, default=0) + 1
            wohnungen = list(f.get("wohnung_ids") or v.wohnung_ids)
            haus = (self.welt.wohnung(wohnungen[0]).haus
                    if wohnungen and wohnungen[0] in self.welt.wohnungen else v.haus_id)
            o = Vorgang(id=vid, fallart=f["fallart"], symptom=f.get("symptom"),
                        wohnung_ids=wohnungen, haus_id=haus, eroeffnet_um=self.uhr.jetzt(),
                        ursache=v.id, geschichte=v.geschichte)
            self.vorgaenge[vid] = o
            v.verknuepft.append(vid)
            o.verknuepft.append(v.id)
            self._schreiben("VERKNÜPFT", f"V{vid} entsteht aus V{v.id}: {f['fallart']}", vid)
            for m in f.get("meldungen", []):
                self._eintragen(o, m, self._system_signal(o))
            self.durchrechnen(o, anlass, _tiefe + 1)

        # 7. Abschluss in zwei Schritten (R40).
        if self._abschluss(v, w, k):
            self._abgleichen(v, anlass, w, k)

        for ziel in andere:
            if ziel != v.id:
                self.durchrechnen(self.vorgaenge[ziel], anlass, _tiefe + 1)

    def _dringlichkeit(self, v: Vorgang, anlass: datetime, k: Kontext) -> Dringlichkeit:
        # 1. Gesperrt durch andere offene Vorgänge
        gesperrt: dict[str, str] = {}
        for o in self.vorgaenge.values():
            if o.id == v.id or o.status != "offen":
                continue
            for wid in o.wohnung_ids:
                gesperrt.setdefault(wid, f"eigener offener Vorgang V{o.id}")
            if o.umfang == "haus":
                for wid in self.welt.im_haus(o.haus_id):
                    gesperrt.setdefault(wid, f"Haus-Vorgang V{o.id}")

        # 2. Stufe 1
        jetzt = self.uhr.jetzt()
        if v.fallart != "defekt" or not v.wohnung_ids:
            return Dringlichkeit("niedrig", "normal", "kein Defekt-Vorgang", False, None, None,
                                 False, [])
        d = dringlichkeit.berechnen(v, self.welt, self.kalender, jetzt, gesperrt)

        # 3. Stufe 2: Lagebeurteilung
        if not (self.stufe2 and d.gast_da):
            return d
        res = self.kalender.reservierung(d.reservierung_id) if d.reservierung_id else None
        ausl = lage.ausloeser(v, res)
        if not ausl:
            return d
        kontext = ki_kontext.lage(v, self.welt, res, d, ausl)
        key = ki_kontext.schluessel(kontext)
        neu = v.wert("lage_schluessel") != key
        if neu:
            l = self.ki.lage(kontext)
            if l is not None:
                sig = self._system_signal(v, "gemini")
                self._eintragen(v, Meldung("lage", lage.als_json(l)), sig)
                self._eintragen(v, Meldung("lage_schluessel", key), sig)
            else:
                self._eintragen(v, Meldung("lage_schluessel", key), self._system_signal(v, "gemini"))
                neu = False
        roh = v.wert("lage")
        if not roh:
            return d
        g = lage.pruefen(lage.aus_json(roh), ki_kontext.als_text(kontext), d.reparatur)
        if neu:
            text = (f"Lagebeurteilung: mindestens {g.reparatur}"
                    + (f" · {'; '.join(g.gruende)}" if g.gruende else " · keine belegten Gründe"))
            if g.ungeeignet:
                text += " · ungeeignet: " + ", ".join(
                    self.welt.wohnung(wid).name for wid in sorted(g.ungeeignet)
                    if wid in self.welt.wohnungen)
            self._schreiben("LAGE", zahlenschutz(text), v.id)
            for grund in g.verworfen:
                self._schreiben("IGNORIERT",
                                zahlenschutz(f"Lagebeurteilung: „{grund}“ ohne wörtliches Zitat "
                                             "aus dem Kontext, verworfen"), v.id)
        if g.ungeeignet:
            d = dringlichkeit.berechnen(v, self.welt, self.kalender, jetzt, gesperrt, g.ungeeignet)
        d.reparatur = dringlichkeit.strenger(d.reparatur, g.reparatur)
        if g.gruende:
            d.grund += " · Lagebeurteilung: " + "; ".join(g.gruende)
        return d

    def _abgleichen(self, v: Vorgang, anlass: datetime, w, k: Kontext) -> None:
        """Schritte 1–5: Dringlichkeit, Lage, Wegwahl, Soll, Abgleich."""
        v.faktenblatt = fakten.abrufen(v, k)   # R35
        d = self._dringlichkeit(v, anlass, k)

        # 4. Stufenwechsel
        alt = v.dringlichkeit
        if alt is None or alt.reparatur != d.reparatur:
            v.stufe_seit = anlass
            self._schreiben("PRIO", zahlenschutz(d.grund), v.id)
        v.dringlichkeit = d
        v.ausweich_basis = {wid for wid, _ in d.geprueft}

        # 4a. Wegwahl
        if v.fallart == "defekt" and v.wohnung_ids and v.wert("defekt", self._objekt_bezug(v)) != "nein":
            v.kette = wegwahl.kette(v, d, k)
            v.karte = wegwahl.karte(v, d, k)
            v.weg = v.karte[0]
            vorher = v.wert("weg")
            if v.weg.name != vorher:
                self._eintragen(v, Meldung("weg", v.weg.name), self._system_signal(v))
                teile = [f"{vorher or '–'} → {v.weg.name}: {v.weg.grund}",
                         f"entscheidet {v.weg.entscheider}"]
                teile += [f"{text} {_eur(betrag)}" for text, betrag in v.weg.kosten]
                self._schreiben("WEG", zahlenschutz(" · ".join(teile)), v.id)

        # 5. Soll und Abgleich
        soll = list(w.soll(v, k)) + self._kern_soll(v)
        erledigt = set(w.erledigt(v, k)) | self._kern_erledigt(v)
        self._letztes_soll[v.id] = {s.schluessel for s in soll}
        self._letztes_erledigt[v.id] = erledigt
        abgleich.abgleichen(v, soll, erledigt, self.aw, self.protokoll, self.uhr.jetzt(),
                            self.schwelle, self.beruhigung_min, self._freigeber(v))

    # ------------------------------------------------------------------ Abschluss (R40)

    def _nachfragen_schluessel(self, v: Vorgang) -> str | None:
        res = self._nachfragen_res.get(v.id)
        return f"gaestekommunikation/nachfragen/{res}#{v.runde}" if res else None

    def _kern_soll(self, v: Vorgang) -> list[SollTicket]:
        key = self._nachfragen_schluessel(v)
        if key is None or v.id not in self._geloest_um:
            return []
        if v.status != "geloest" and key not in v.tickets:
            return []
        return [SollTicket(
            schluessel=key, abteilung="gaestekommunikation", aktion="auftrag",
            ergebnis="Beim Gast nachfragen, ob alles wieder funktioniert, und die Antwort eintragen",
            frist=self._geloest_um[v.id] + NACHFRAGEN_FRIST,
            details=(("res", self._nachfragen_res[v.id] or ""),), nachweis="gast_bestaetigt")]

    def _runde_seit(self, v: Vorgang) -> datetime:
        """Beginn der laufenden Runde: letzter Wechsel von `defekt` nein → ja (sonst Eröffnung)."""
        beginn, vorher = v.eroeffnet_um, None
        bezug = self._objekt_bezug(v)
        for e in sorted((e for e in v.tagebuch if e.fakt == "defekt" and e.bezug == bezug),
                        key=lambda e: (e.gemeldet_um, e.nr)):
            if e.wert == "ja" and vorher == "nein":
                beginn = e.gemeldet_um
            vorher = e.wert
        return beginn

    def _gast_bestaetigt(self, v: Vorgang) -> bool:
        """Stufe 5 (R40), nur mit Aussagen aus der laufenden Runde."""
        seit = self._runde_seit(v)
        # Gleiche Bestätigung wiederholt ändert `geltend` nicht: deshalb im Tagebuch suchen.
        if any(e.fakt == "gast_bestaetigt" and e.wert == "ja" and e.gemeldet_um >= seit
               and v.wert("gast_bestaetigt", e.bezug) == "ja" for e in v.tagebuch):
            return True
        key = self._nachfragen_schluessel(v)   # Schlüssel trägt die Runde
        if key and (v.wert("antwort", key) or v.wert("erledigt", key) == "ja"):
            return True
        # Defekt kam in dieser Runde nur vom Gast und der Gast entwarnt: Stufen 1, 2 und 5.
        bezug = self._objekt_bezug(v)
        eintrag = v.geltend.get(("defekt", bezug))
        if (eintrag is not None and eintrag.wert == "nein" and eintrag.rolle == "gast"
                and v.symptom not in modell.SICHERHEITSRELEVANT
                and not any(e.fakt == "defekt" and e.bezug == bezug and e.wert == "ja"
                            and e.rolle != "gast" and e.gemeldet_um >= seit
                            for e in v.tagebuch)):
            return True
        return False

    def _kern_erledigt(self, v: Vorgang) -> set[str]:
        key = self._nachfragen_schluessel(v)
        if key and self._gast_bestaetigt(v):
            return {key}
        return set()

    def _alles_erledigt(self, v: Vorgang) -> bool:
        for key in self._letztes_soll.get(v.id, set()):
            t = v.tickets.get(key)
            if t is None:
                return False
            if t.status == "erledigt":
                continue
            if t.soll.aktion == "buchung" and t.status == "ausgefuehrt":
                continue
            return False
        return True

    def _abschluss(self, v: Vorgang, w, k: Kontext) -> bool:
        """Stufen 1–4 erfüllt → `geloest` (GELÖST, Folgeaufgaben); Gast bestätigt oder kein
        Gast da → `erledigt` (ABSCHLUSS). Gibt True zurück, wenn der Vorgang gerade gelöst
        wurde und auf den Gast wartet (das Soll bekommt dann die Nachfrage)."""
        if v.status == "offen" and w.abgeschlossen(v, k) and self._alles_erledigt(v):
            v.status = "geloest"
            self._geloest_um[v.id] = self.uhr.jetzt()
            d = v.dringlichkeit
            self._nachfragen_res[v.id] = d.reservierung_id if d else None
            self._schreiben("GELÖST", f"V{v.id} gelöst: {v.symptom or v.fallart}", v.id)
            self._folgeaufgaben(v, w, k)
            if self._nachfragen_res[v.id] is not None and not self._gast_bestaetigt(v):
                return True
        if v.status == "geloest" and (self._nachfragen_res.get(v.id) is None
                                      or self._gast_bestaetigt(v)):
            v.status = "erledigt"
            self._schreiben("ABSCHLUSS", f"V{v.id} erledigt: {v.symptom or v.fallart}", v.id)
        return False

    def _folgeaufgaben(self, v: Vorgang, w, k: Kontext) -> None:
        wohnung = v.wohnung_ids[0] if v.wohnung_ids else ""
        for abteilung, text, faellig in getattr(w, "folgeaufgaben", lambda v, k: [])(v, k):
            if any(f.wohnung_id == wohnung and f.abteilung == abteilung and f.text == text
                   for f in self.folgeaufgaben):
                continue
            f = Folgeaufgabe(id=f"F{len(self.folgeaufgaben) + 1}", wohnung_id=wohnung,
                             abteilung=abteilung, text=text, faellig=faellig, aus_vorgang=v.id)
            self.folgeaufgaben.append(f)
            self._schreiben("FOLGE", f"{f.id} {abteilung}: {text}", v.id)

    def folgeaufgabe_erledigen(self, id: str) -> None:
        for f in self.folgeaufgaben:
            if f.id == id:
                f.status = "erledigt"

    def fruehere_meldungen(self, wohnung_id: str, ausser: int) -> int:
        return sum(1 for v in self.vorgaenge.values()
                   if v.id != ausser and wohnung_id in v.wohnung_ids)

    # ------------------------------------------------------------------ Klicks

    def _ticket(self, ticket_id: str):
        for v in self.vorgaenge.values():
            for key, t in v.tickets.items():
                if t.id == ticket_id:
                    return v, key, t
        raise KeyError(f"Ticket {ticket_id} unbekannt")

    def erledigt(self, ticket_id: str, text: str = "", absender: str = "") -> list[Zeile]:
        v, key, t = self._ticket(ticket_id)
        wf = workflows.fuer(v.fallart)
        meldungen = [Meldung("erledigt", "ja", key)] + list(wf.meldet(v, key, text))
        if text and t.soll.nachweis in KLICK_NACHWEIS and t.soll.nachweis in getattr(wf, "FAKTEN", set()):
            meldungen.append(Meldung(t.soll.nachweis, text, key))
        sid = "klick-" + hashlib.sha256(f"{t.id}|{text}".encode()).hexdigest()[:10]
        signal = Signal(id=sid, zeit=self.uhr.jetzt(), quelle="klick",
                        absender=absender or t.soll.abteilung, rolle=t.soll.abteilung,
                        text=f"erledigt {t.id}" + (f": {text}" if text else ""), vorgang_id=v.id,
                        vorverstanden=Verstaendnis(klar=True, fallart=v.fallart,
                                                   meldungen=meldungen))
        return self.einliefern(signal)

    def freigeben(self, ticket_id: str, absender: str = "", betrag: float | None = None) -> list[Zeile]:
        start = len(self.protokoll.zeilen)
        v, key, _ = self._ticket(ticket_id)
        abgleich.freigeben(v, key, self.aw, self.protokoll, self.uhr.jetzt(),
                           schwelle=self.schwelle, beruhigung_min=self.beruhigung_min,
                           freigeber=self._freigeber(v), betrag=betrag, von=absender)
        self.durchrechnen(v, self.uhr.jetzt())
        return self.protokoll.zeilen[start:]

    def ablehnen(self, ticket_id: str, grund: str, absender: str = "") -> list[Zeile]:
        start = len(self.protokoll.zeilen)
        v, key, _ = self._ticket(ticket_id)
        abgleich.ablehnen(v, key, grund + (f" ({absender})" if absender else ""), self.protokoll)
        self.durchrechnen(v, self.uhr.jetzt())
        return self.protokoll.zeilen[start:]

    def fakt(self, vorgang_id: int, fakt: str, wert: str, bezug: str = "", rolle: str = "mensch",
             absender: str = "", gilt_ab=None) -> list[Zeile]:
        """Eine Meldung per Klick (Konsole, Sprachbrücke)."""
        signal = eingang.fakt(self.uhr.jetzt(), vorgang_id, fakt, wert, rolle, absender or rolle,
                              bezug, gilt_ab)
        return self.einliefern(signal)

    # ------------------------------------------------------------------ Zeit

    def _ereignisse(self) -> list[tuple[datetime, str, Vorgang, str]]:
        liste: list[tuple[datetime, str, Vorgang, str]] = []
        for v in self.vorgaenge.values():
            soll = self._letztes_soll.get(v.id, set())
            fertig = self._letztes_erledigt.get(v.id, set())
            for key, t in v.tickets.items():
                if t.status == "wartet_beruhigung" and t.wartet_bis is not None:
                    liste.append((t.wartet_bis, "beruhigung", v, key))
                    continue
                if t.soll.frist is None or t.id in self._frist_gemeldet:
                    continue
                if v.wert("frist_abgelaufen", key) is not None:
                    continue
                laeuft = t.status in ("ausgefuehrt", "offen", "wartet_freigabe")
                # Ein versendetes Angebot ist erledigt, wartet aber auf die Antwort.
                angebot = (t.status == "erledigt" and t.soll.aktion == "angebot"
                           and key in soll and key not in fertig)
                if laeuft or angebot:
                    liste.append((t.soll.frist, "frist", v, key))
        return liste

    def vorspulen(self, bis: datetime) -> list[Zeile]:
        start = len(self.protokoll.zeilen)
        while True:
            faellig = [e for e in self._ereignisse() if e[0] <= bis]
            if not faellig:
                break
            zeit, art, v, key = min(faellig, key=lambda e: (e[0], e[2].id, e[3]))
            jetzt = max(zeit, self.uhr.jetzt())
            self.uhr.stellen(jetzt)
            t = v.tickets[key]
            if art == "beruhigung":
                abgleich.beruhigung_pruefen(v, self.aw, self.protokoll, jetzt,
                                            schwelle=self.schwelle,
                                            beruhigung_min=self.beruhigung_min,
                                            freigeber=self._freigeber(v))
                if t.status == "wartet_beruhigung":     # nichts bewegt: nicht endlos warten
                    t.wartet_bis = None
                self.durchrechnen(v, jetzt)
                continue
            self._frist_gemeldet.add(t.id)
            self._schreiben("FRIST", f"{t.id}: Frist {t.soll.frist:%d.%m. %H:%M} abgelaufen", v.id)
            self.einliefern(Signal(
                id=f"frist-{t.id}", zeit=jetzt, quelle="frist", absender="Uhr", rolle="system",
                vorgang_id=v.id,
                vorverstanden=Verstaendnis(klar=True, fallart=v.fallart,
                                           meldungen=[Meldung("frist_abgelaufen", "ja", key)])))
        if bis > self.uhr.jetzt():
            self.uhr.stellen(bis)
        return self.protokoll.zeilen[start:]


def bauen(welt_name: Literal["mini", "paket"], start: datetime, einstellungen=None, ki=None,
          stufe2: bool = True) -> Pipeline:
    """Pipeline auf der Miniwelt oder dem Paket, Lager und Preise aus `beispieldaten/`."""
    einstellungen = einstellungen or einstellungen_modul.laden()
    if welt_name == "mini":
        welt = Welt(MINIWELT)
    else:
        if einstellungen.pack_dir is None:
            raise ValueError("ARBIO_PACK_DIR ist nicht gesetzt")
        welt = Welt(einstellungen.pack_dir / "data")   # Welt nimmt auch den Ordner selbst
    uhr = Uhr(start)
    beispiel = REPO / "beispieldaten"
    return Pipeline(welt=welt, uhr=uhr, protokoll=Protokoll(uhr), einstellungen=einstellungen,
                    kalender=Kalender(welt.reservierungen), finanzbuch=Finanzbuch(),
                    lager=lager_laden(beispiel / "lager.json"),
                    preise=preise_laden(beispiel / "preise.json"), ki=ki, stufe2=stufe2)
