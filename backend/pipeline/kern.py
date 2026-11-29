"""Kern: die eine Tür `einliefern(signal)` (Spec §3, §3.3, §3.4, §4.1, §4.2, §5.1, §6.2, §6.4, §17–§21).

Jedes Signal läuft durch Eingang → Verstehen → Zuordnen (je Problem, R33) → Tagebuch →
Durchrechnen (Faktenblatt, Dringlichkeit, Lage, Wegwahl, Workflow-Soll, Abgleich, Folgen,
Abschluss in Stufen). Zusagen, Behauptungen, Anliegen und Geltungen eines Signals werden
eigene Vorgänge. Danach rechnet der Kern alle Vorgänge neu, die eine geänderte Ressource
lesen, bis zum Fixpunkt (§17.9). Signale werden nacheinander verarbeitet, keine Threads.
Die Uhrzeit wirkt nur über Ereignisse aus `vorspulen` (Fristen, Beruhigung, Automatik;
Review Focus 4); nach jedem Ereignis laufen die Wächter (§18).
"""
from __future__ import annotations

import hashlib
import importlib
import json
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Literal

from pipeline import (
    abgleich,
    dringlichkeit,
    eingang,
    fakten,
    geheim,
    ki_kontext,
    lage,
    modell,
    regeln,
    ursache,
    waechter,
    wegwahl,
    workflows,
    zuordnen,
    zustaendig,
)
from pipeline.archiv import Archiv
from pipeline import einstellungen as einstellungen_modul
from pipeline.aussenwelt import Aussenwelt
from pipeline.einstellungen import MINIWELT, REPO, TZ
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
    Ressource,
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
MAX_FIXPUNKT = 20                          # Spec §17.9
RUECKBAU = "lead_objektbetreuung/rueckbau/"   # R38

# Fakten, die der Kern selbst führt; jeder Workflow nimmt sie an (V9, R38, R40, §19–§22).
KERN_FAKTEN = frozenset({
    "symptom_beendet", "funktion_ok", "nachweis", "gast_bestaetigt", "eingezogen", "ausgezogen",
    "ankunft_eta", "gast_drin", "reinigung_start", "reinigung_ende", "akku_prozent",
    "zusage", "zusage_erfuellt", "behauptung", "anliegen", "gilt_fuer", "rueckbau_geklaert",
    "fruehere_meldungen", "betrag_entschieden", "nachscan", "geraet_ereignis",
    "frist_genannt", "weg",           # K3: Frist aus Stufe 0; Weg schreibt der Kern (auch T39)
})
# Wer mit `defekt=nein` die Stufen 1–3 zugleich setzt (R40).
BEHEBT_ROLLEN = frozenset({"handwerker", "objektbetreuung", "hausverwaltung", "scan", "mensch"})
# Anliegen → Fallart (Brief T25). `None`: bestehender Vorgang der Geschichte, sonst sonstiges.
ANLIEGEN_FALLART: dict[str, str | None] = {
    "gegenstand": "wunsch", "parken": "wunsch", "gepaeck": "wunsch", "waesche": "wunsch",
    "spaet_checkout": "checkzeiten", "frueh_checkin": "checkzeiten",
    "verlaengerung": "verlaengerung", "haustier": "hausregel", "entschaedigung": "entschaedigung",
    "storno": None, "umzug": None, "hotel": None,
}
# Geräte-Ereignis → (Symptom, Objekt; None = Zugangspunkt des Schlosses)
GERAET_PROBLEM: dict[str, tuple[str, str | None]] = {
    "akku": ("schloss_akku", None),
    "offline": ("schloss_akku", None),          # §23: offline zählt wie Akku
    "code_ohne_schloss": ("zugang_fehlgeschlagen", None),
    "tor": ("zugang_fehlgeschlagen", "zugang:main_gate"),
    "haustuer": ("zugang_fehlgeschlagen", "zugang:building_door"),
}
KALENDER_ARTEN = frozenset({"kalender", "hold", "sperre"})
# Live-Nachrichten, die in den Gesprächsverlauf gehören (W3), und Rollen, die keine sind.
GESPRAECH_QUELLEN = frozenset({"chat", "voice", "mail", "telefon"})
KEIN_GESPRAECH = frozenset({"system", "aussenwelt", "geraet", "kalender", "scan", "gemini",
                            "handwerker", "lager", "reinigung", "hausverwaltung", "eigentuemer"})


def _modul(name: str):
    """Optionales Modul (andere Tasks liefern es); fehlt es, `None`."""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as fehler:
        if fehler.name != name:
            raise
        return None


def _art(art: str) -> str:
    """Kalender, Hold und Sperre sind dieselbe Ressource: die Belegung der Wohnung."""
    return "kalender" if art in KALENDER_ARTEN else art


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
        # Bücher der Fassung 4 (V10): alle aus der Welt, über die Außenwelt geteilt.
        self.aw = Aussenwelt.aus_welt(welt, kalender, finanzbuch, lager)
        self.tresor = self.aw.tresor
        self.reinigungsplan = self.aw.reinigungsplan
        self.zugangscodes = self.aw.zugangscodes
        self.wissen = self.aw.wissen
        self.automatik = self.aw.automatik
        self._schloesser_zuordnen()
        self.archiv = Archiv()
        self.geraete: dict[str, dict] = {}      # Gerätestand der Schlösser (Vorlauf)
        self.vorgaenge: dict[int, Vorgang] = {}
        self.verarbeitet: set[str] = set()
        self.folgeaufgaben: list[Folgeaufgabe] = []
        self.pruefpunkte: dict[str, tuple[bool, str]] = {}
        self.freigaben: list = []                 # Freigabe-Datensätze (R37), in Reihenfolge
        self.postfach: list[dict] = []            # Mails mit Wohnungsbezug (Faktenblatt §17.3)
        self._start = uhr.jetzt()
        self._system_nr = 0
        self._letztes_soll: dict[int, set[str]] = {}
        self._letztes_erledigt: dict[int, set[str]] = {}
        self._geloest_um: dict[int, datetime] = {}
        self._nachfragen_res: dict[int, str | None] = {}
        self._frist_gemeldet: set[str] = set()
        self._ressourcen_stand = len(self.aw.ressourcen)   # Fixpunkt (§17.9)
        self._urheber: dict[int, int] = {}       # Index in aw.ressourcen → Vorgang, der sie erzeugte
        self._haus_fenster: dict[int, tuple[datetime | None, datetime | None]] = {}
        self._still = False                      # Wächter nicht in verschachtelten Aufrufen
        self._scan_um: dict[str, datetime] = {}  # Wohnung → Aufnahmezeit des letzten gültigen Scans
        self._in_runde = False                   # runde.planen nicht verschachtelt
        self.vorlauf_um: datetime | None = None   # gesetzt von vorlauf.vorlauf; Wächter ab hier
        self._widerspr: set[tuple[int, str]] = set()   # Workflow-Widersprüche (§19 Schritt 7)
        self._blocker_mengen: set[frozenset] = set()   # K3: BLOCKER je Ressourcen-Menge nur einmal

    # ------------------------------------------------------------------ Hilfen

    @property
    def schwelle(self) -> float:
        return float(getattr(self.einstellungen, "freigabe_schwelle_eur", 300.0))

    @property
    def beruhigung_min(self) -> int:
        return int(getattr(self.einstellungen, "beruhigung_min", 15))

    def _kontext(self) -> Kontext:
        return Kontext(welt=self.welt, kalender=self.kalender, preise=self.preise,
                       jetzt=self.uhr.jetzt(), vorgaenge=self.vorgaenge,
                       reinigungsplan=self.reinigungsplan, zugangscodes=self.zugangscodes,
                       wissen=self.wissen, automatik=self.automatik, tresor=self.tresor,
                       archiv=self.archiv, ki=self.ki, postfach=self.postfach,
                       lager=self.lager)

    def _schloesser_zuordnen(self) -> None:
        """Schloss → Wohnung aus den Check-in-Schritten (die Geräte selbst kennen keine Wohnung)."""
        finder = getattr(self.welt, "check_in_schritte", None)
        if finder is None:
            return
        hinter = self.zugangscodes.schloss_wohnungen
        for w in getattr(self.welt, "wohnungen", {}) or {}:
            for schritt in finder(w):
                schloss = (schritt.get("lock") or {}).get("smartLockResourceId")
                if schloss and w not in self.zugangscodes.schloesser:
                    self.zugangscodes.schloesser[w] = schloss
                if schloss and w not in hinter.setdefault(schloss, []):   # K5: jedes Schloss
                    hinter[schloss].append(w)

    def _wohnung_des_schlosses(self, schloss: str) -> str | None:
        return self.zugangscodes.wohnung_des_schlosses(schloss)

    def _zugangspunkt(self, schloss: str, wohnung: str | None) -> str:
        finder = getattr(self.welt, "check_in_schritte", None)
        if wohnung and finder is not None:
            for schritt in finder(wohnung):
                if (schritt.get("lock") or {}).get("smartLockResourceId") == schloss:
                    return f"zugang:{schritt.get('accessPoint') or 'apartment_door'}"
        return "zugang:apartment_door"

    def _fakten_fuer(self, fallart: str) -> set[str] | None:
        """Gültige Fakten der Fallart. Ohne eigenen Workflow (Tasks 26–39 bauen ihn) nimmt
        der Vorgang jeden Fakt an; sonst Workflow-Fakten plus die Fakten des Kerns."""
        wf = workflows.fuer(fallart)
        if wf.__name__.rsplit(".", 1)[-1] != fallart:
            return None
        eigene = getattr(wf, "FAKTEN", None)
        return None if eigene is None else set(eigene) | KERN_FAKTEN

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
        elif art == "objekt":
            bezug = self._objekt_bezug(v)
        elif art == "ersatz":                       # Ersatzschlüssel der Wohnung (T30)
            bezug = f"ersatz:{v.wohnung_ids[0]}" if v.wohnung_ids else ""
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
            # R55: Wächter-Vorgänge zählen ab der Entdeckung; das Tagebuch behält signal.zeit.
            eroeffnet = self.uhr.jetzt() if signal.quelle == waechter.QUELLE else signal.zeit
            v = Vorgang(id=vid, fallart=fallart, symptom=symptom, wohnung_ids=list(wohnung_ids),
                        haus_id=haus_id, eroeffnet_um=eroeffnet, objekt=objekt or "wohnung",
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

        erg = eintragen(v, m, signal, self._fakten_fuer(v.fallart))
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
        if m.fakt == "eingezogen" and m.wert == "ja" and m.bezug:
            self._haus_kinder(m.bezug, m.gilt_ab or signal.zeit)
        return erg.art

    # ------------------------------------------------------------------ Einliefern

    def einliefern(self, signal: Signal) -> list[Zeile]:
        start = len(self.protokoll.zeilen)
        if signal.id in self.verarbeitet:
            self._schreiben("EINGANG", f"{signal.quelle} {signal.id} (bereits verarbeitet)")
            return self.protokoll.zeilen[start:]
        self.verarbeitet.add(signal.id)
        self._schreiben("EINGANG", self._eingang_text(signal), signal.vorgang_id)
        self._gespraech_merken(signal)
        still, self._still = self._still, True
        try:
            self._verarbeiten(signal)
        finally:
            self._still = still
        if not still:                       # §18: nach jedem Signal die Wächter
            self._waechter(self.uhr.jetzt())
        return self.protokoll.zeilen[start:]

    def _gespraech_merken(self, signal: Signal) -> None:
        """Live-Nachricht von Gast oder Team an `welt.gespraeche[res]` (W3 sieht sie).
        Was schon im Verlauf steht (Vorlauf, Szenario-Index), kommt nicht doppelt."""
        res = signal.reservierung_id or signal.res_bezug
        if (signal.quelle not in GESPRAECH_QUELLEN or signal.rolle in KEIN_GESPRAECH
                or not res or not signal.text):
            return
        gespraeche = getattr(self.welt, "gespraeche", None)
        if gespraeche is None:
            return
        text = geheim.schutz(signal.text)
        liste = gespraeche.setdefault(res, [])
        if any(n.get("zeit") == signal.zeit and n.get("rolle") == signal.rolle
               and n.get("text") in (signal.text, text) for n in liste):
            return
        liste.append({"zeit": signal.zeit, "rolle": signal.rolle,
                      "absender": signal.absender, "text": text})
        liste.sort(key=lambda n: n.get("zeit") or signal.zeit)

    def _verarbeiten(self, signal: Signal) -> None:
        if signal.quelle == "kalender":
            self._kalender(signal)
            return
        if signal.quelle == "automatik":
            self._automatik(signal)
            return
        if signal.quelle == "plan":
            self._plan(signal)
            return
        if signal.quelle == "geraet":
            vs = self._geraet_verstehen(signal)
            if vs is None:
                return
        else:
            vs = self._verstehen(signal)
        if signal.quelle == "scan":
            vs = self._scan_nacharbeit(signal, vs)
            if vs is None:
                return
        if vs.ankunft_eta:                       # T30: ETA des Gastes als Fakt (Bezug res)
            res, _ = self._res_und_wohnung(signal, vs)
            vs = replace(vs, meldungen=[*vs.meldungen,
                                        Meldung("ankunft_eta", vs.ankunft_eta, res or "")])
        self._postfach_merken(signal, vs)
        beruehrt: list[Vorgang] = []

        def merken(v: Vorgang) -> None:
            if all(b.id != v.id for b in beruehrt):
                beruehrt.append(v)

        weiteres = bool(vs.zusagen or vs.behauptungen or vs.anliegen or vs.gilt_fuer)
        paare = self._probleme(signal, vs)
        if (weiteres and not vs.probleme and vs.fallart == "sonstiges" and not vs.symptom
                and not vs.meldungen and signal.vorgang_id is None):
            paare = []                                   # nur Zusage, Behauptung, Anliegen …
        if paare and signal.vorgang_id in self.vorgaenge:   # Regel 1: alles an diesen Vorgang
            paare = [(paare[0][0], [m for _, ms in paare for m in ms])]
        alle_meldungen: list[Meldung] = []
        for problem, meldungen in paare:
            vs_p = replace(vs, fallart=problem.fallart, symptom=problem.symptom,
                           meldungen=meldungen, probleme=[])
            treffer = zuordnen_mit_grund(signal, vs_p, self.vorgaenge, self.welt, signal.zeit,
                                         self._vorgang_anlegen(signal), objekt=problem.objekt)
            for v, grund, ist_neu in treffer:
                self._schreiben("ZUORDNEN", f"V{v.id}: {grund}", v.id)
                if (v.verknuepft and v.ursache is None and v.fallart == "defekt"
                        and v.symptom in zuordnen.HAUS_SYMPTOME and v.haus_id):
                    anz = len(v.verknuepft) + 1
                    self._schreiben(
                        "VERKNÜPFT",
                        f"Mögliches Cluster-Problem im Haus: {anz} Meldungen ({v.symptom})",
                        v.id,
                    )
                if signal.rolle == "gast" and signal.text:
                    v.nachrichten.append(zahlenschutz(signal.text))
                v.merkmale |= set(vs.merkmale)
                if ist_neu and vs.klar is False:
                    self._eintragen(v, Meldung("gast_unbekannt", "ja"), self._system_signal(v))
                if v.fallart == "hausregel" and signal.rolle == "eigentuemer":
                    self._eintragen(v, Meldung("eigentuemer_anfrage", signal.zeit.isoformat()),
                                    signal)
                for m in meldungen:
                    self._eintragen(v, m, signal)
                merken(v)
            alle_meldungen += meldungen

        # Fassung 4: Zusagen, Behauptungen, Anliegen, Geltung (R33, §19, §20, §22)
        self._zusagen(signal, vs, merken)
        self._behauptungen(signal, vs, merken)
        self._anliegen(signal, vs, merken)
        self._geltung(signal, vs, merken)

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

    # ------------------------------------------------------------------ Fassung 4: Quellen

    def _res_und_wohnung(self, signal: Signal, vs: Verstaendnis) -> tuple[str | None, str | None]:
        res = signal.reservierung_id or signal.res_bezug
        w = signal.wohnung_id
        if w is None and res is not None:
            try:
                w = self.kalender.reservierung(res).wohnung_id
            except KeyError:
                w = None
        if w is None and vs.wohnung_ids:
            w = vs.wohnung_ids[0]
        return res, w

    def _haus_von(self, w: str | None) -> str:
        return self.welt.wohnung(w).haus if w and w in self.welt.wohnungen else ""

    def _zuordnen_problem(self, signal: Signal, vs: Verstaendnis, problem: Problem,
                          merken) -> list[Vorgang]:
        """Ein zusätzliches Problem (Behauptung, Anliegen) wie ein eigenes zuordnen;
        ein genannter Vorgang zählt hier nicht (er gilt für die Hauptmeldung)."""
        sig = replace(signal, vorgang_id=None) if signal.vorgang_id is not None else signal
        vs_p = replace(vs, fallart=problem.fallart, symptom=problem.symptom,
                       meldungen=list(problem.meldungen), probleme=[], klar=True)
        ziele = []
        for v, grund, _ in zuordnen_mit_grund(sig, vs_p, self.vorgaenge, self.welt, signal.zeit,
                                              self._vorgang_anlegen(signal), objekt=problem.objekt):
            self._schreiben("ZUORDNEN", f"V{v.id}: {grund}", v.id)
            for m in problem.meldungen:
                self._eintragen(v, m, signal)
            merken(v)
            ziele.append(v)
        return ziele

    def _geschichte(self, res: str | None, w: str | None, fallart: str | None = None,
                    ausser: frozenset[str] = frozenset()) -> Vorgang | None:
        """Jüngster nicht erledigte Vorgang der Gastgeschichte (sonst der Wohnung)."""
        kandidaten = [v for v in self.vorgaenge.values()
                      if v.status != "erledigt" and v.fallart not in ausser
                      and (fallart is None or v.fallart == fallart)
                      and ((res is not None and v.geschichte == res
                            and v.wert("betrifft_res") in (None, res))
                           or (res is None and w is not None and w in v.wohnung_ids))]
        # K4: ein Folge-Vorgang für die Anreise eines anderen Gasts (betrifft_res) erbt die
        # Gastgeschichte, gehört aber nicht diesem Gast.
        return max(kandidaten, key=lambda v: v.id) if kandidaten else None

    def _zusagen(self, signal: Signal, vs: Verstaendnis, merken) -> None:
        """§19: jede Zusage wird ein Fakt am Vorgang `zusage` der Gastgeschichte."""
        if not vs.zusagen:
            return
        res, w = self._res_und_wohnung(signal, vs)
        v = self._geschichte(res, w, "zusage")
        if v is None:
            v = self._vorgang_anlegen(signal)("zusage", None, [w] if w else [], self._haus_von(w))
            v.geschichte = v.geschichte or res
            self._schreiben("ZUORDNEN", f"V{v.id}: neuer Vorgang zusage (Gastgeschichte)", v.id)
        else:
            self._schreiben("ZUORDNEN", f"V{v.id}: Gastgeschichte, Fallart zusage", v.id)
        for z in vs.zusagen:
            abteilung = z.abteilung or signal.rolle
            daten = {"art": z.art, "wert": z.wert, "abteilung": abteilung,
                     "faellig": z.faellig.isoformat() if z.faellig else None,
                     "von": signal.absender}
            schluessel = self._zusage_schluessel(v, f"{z.art}/{res or w or ''}", daten)
            wert = json.dumps(daten, sort_keys=True, ensure_ascii=False)
            text = f"V{v.id}: {z.art}" + (f" {z.wert}" if z.wert else "")
            if z.faellig is not None:
                text += f", fällig {z.faellig:%d.%m. %H:%M}"
            self._schreiben("ZUSAGE", zahlenschutz(f"{text} ({abteilung})"), v.id)
            self._eintragen(v, Meldung("zusage", wert, schluessel), signal)
        merken(v)

    @staticmethod
    def _zusage_schluessel(v: Vorgang, basis: str, daten: dict) -> str:
        """K3/T25: weitere Zusagen gleicher Art je Buchung überschreiben nicht, sie bekommen
        `<art>/<res>/<n>`. Gleiche Zusage (Wert, Fälligkeit, Abteilung) behält ihren Schlüssel.
        Spät-Checkout und Früh-Check-in gibt es je Buchung nur einmal: die neue gilt."""
        from pipeline.workflows import zusage as zusage_wf    # noqa: PLC0415
        if daten["art"] in zusage_wf.ZEITEN:
            return basis
        gleich = ("wert", "faellig", "abteilung")
        n = 1
        while True:
            key = basis if n == 1 else f"{basis}/{n}"
            roh = v.wert("zusage", key)
            if roh is None:
                return key
            try:
                alt = json.loads(roh)
            except ValueError:
                alt = {}
            if all(alt.get(f) == daten[f] for f in gleich):
                return key
            n += 1

    def _widerspricht(self, b, blatt: dict) -> str | None:
        """Regel aus `workflows.wissenskonflikt.widerspricht` (Tasks 26–39); fehlt sie,
        prüft der Kern nur den Ausstattungsstatus aus dem Faktenblatt (§22 Quelle 1)."""
        name = "pipeline.workflows.wissenskonflikt"
        try:
            regel = getattr(importlib.import_module(name), "widerspricht", None)
        except ModuleNotFoundError as fehler:
            if fehler.name != name:
                raise
            regel = None
        if regel is not None:
            erg = regel(b, blatt)
            if not erg:
                return None
            return erg if isinstance(erg, str) else "Regel trifft zu"
        gegenstand = b.gegenstand.strip().lower()
        for a in blatt.get("ausstattung", []):
            if a["name"].strip().lower() != gegenstand:
                continue
            if b.aussage in ("vorhanden", "funktioniert") and a["status"] not in ("operational", ""):
                return f"{a['name']} ist laut Ausstattung {a['status']}"
            if b.aussage == "nicht_vorhanden":
                return f"{a['name']} steht in der Ausstattung"
        return None

    def _behauptungen(self, signal: Signal, vs: Verstaendnis, merken) -> None:
        """§22 Quelle 1: Behauptung gegen strukturierte Daten → Vorgang `wissenskonflikt`."""
        if not vs.behauptungen:
            return
        res, w = self._res_und_wohnung(signal, vs)
        if w is None:
            self._schreiben("IGNORIERT", "Behauptung ohne Wohnung: nicht prüfbar")
            return
        probe = Vorgang(id=0, fallart="wissenskonflikt", symptom=None, wohnung_ids=[w],
                        haus_id=self._haus_von(w), eroeffnet_um=signal.zeit, geschichte=res)
        blatt = fakten.abrufen(probe, self._kontext())
        namen = {a["name"].strip().lower(): a["name"] for a in blatt.get("ausstattung", [])}
        for b in vs.behauptungen:
            grund = self._widerspricht(b, blatt)
            if grund is None:
                continue
            self._schreiben("WISSEN", zahlenschutz(
                f"Behauptung „{b.gegenstand} {b.aussage}“ ({b.quelle}) widerspricht den Daten: "
                f"{grund}"))
            geraet = namen.get(b.gegenstand.strip().lower())
            wert = json.dumps({"quelle": b.quelle, "aussage": b.aussage, "zitat": b.zitat,
                               "grund": grund, "res": res}, sort_keys=True, ensure_ascii=False)
            problem = Problem("wissenskonflikt", None,
                              f"geraet:{geraet}" if geraet else "wohnung",
                              (Meldung("behauptung", wert, b.gegenstand),))
            sig = replace(signal, wohnung_id=w) if signal.wohnung_id is None else signal
            for v in self._zuordnen_problem(sig, vs, problem, merken):
                v.geschichte = v.geschichte or res

    def _anliegen(self, signal: Signal, vs: Verstaendnis, merken) -> None:
        """Anliegen → Fallart nach Tabelle (Brief T25); storno, umzug, hotel an den
        bestehenden Vorgang der Gastgeschichte, sonst `sonstiges`."""
        if not vs.anliegen:
            return
        res, w = self._res_und_wohnung(signal, vs)
        sig = replace(signal, wohnung_id=w) if signal.wohnung_id is None and w else signal
        for a in vs.anliegen:
            m = Meldung("anliegen", json.dumps({"art": a.art, "gegenstand": a.gegenstand,
                                                "wert": a.wert}, sort_keys=True,
                                               ensure_ascii=False), a.art)
            fallart = ANLIEGEN_FALLART.get(a.art, "sonstiges")
            if fallart is None:
                ziel = self._geschichte(res, w, ausser=frozenset({"zusage", "hinweis"}))
                if ziel is not None:
                    self._schreiben("ZUORDNEN", f"V{ziel.id}: Anliegen {a.art} an den Vorgang "
                                                "der Gastgeschichte", ziel.id)
                    self._eintragen(ziel, m, signal)
                    merken(ziel)
                    continue
                fallart = "sonstiges"
            ms = tuple(self._mit_frist(vs, [m]))
            for v in self._zuordnen_problem(sig, vs, Problem(fallart, None, "wohnung", ms),
                                            merken):
                v.geschichte = v.geschichte or res

    def _bereich(self, gf: dict) -> list[str]:
        ebene, ziel = gf.get("ebene"), gf.get("id")
        welt = self.welt
        if not ziel:
            return []
        if ebene == "wohnung":
            w = welt.aufloesen(ziel, "wohnung") if hasattr(welt, "aufloesen") else ziel
            return [w] if w in welt.wohnungen else []
        if ebene == "haus":
            return list(welt.im_haus(ziel))
        if ebene == "anlage":
            return list(welt.in_anlage(ziel))
        if ebene == "plz":
            return [w for w in welt.wohnungen if welt.wohnung(w).plz == ziel]
        return []

    def _geltung(self, signal: Signal, vs: Verstaendnis, merken) -> None:
        """§20: `gilt_fuer` → Vorgang `information`; Wartung oder Störung am Haus zusätzlich
        ein Haus-Vorgang mit `umfang_bestaetigt=ja`, der Anreisen der Geltungszeit erfasst."""
        gf = vs.gilt_fuer
        if not gf:
            return
        if gf.get("art") == "code_wechsel" and signal.text:    # T28: neuer Code in den Tresor
            from pipeline.workflows import information
            information.code_ablegen(signal.text, gf, self.tresor)
        bereich = self._bereich(gf) or ([signal.wohnung_id] if signal.wohnung_id else [])
        schluessel = f"{gf.get('ebene', '')}:{gf.get('id', '')}:{gf.get('art', '')}"
        wert = json.dumps(gf, sort_keys=True, ensure_ascii=False, default=str)
        v = next((o for o in self.vorgaenge.values()
                  if o.fallart == "information" and o.status != "erledigt"
                  and o.wert("gilt_fuer", schluessel) is not None), None)
        if v is None:
            v = self._vorgang_anlegen(signal)("information", None, bereich,
                                              self._haus_von(bereich[0] if bereich else None))
            v.geschichte = None
            self._schreiben("ZUORDNEN", f"V{v.id}: neuer Vorgang information "
                                        f"({len(bereich)} Wohnungen im Geltungsbereich)", v.id)
        else:
            self._schreiben("ZUORDNEN", f"V{v.id}: gleiche Geltung", v.id)
        self._eintragen(v, Meldung("gilt_fuer", wert, schluessel), signal)
        merken(v)
        if gf.get("ebene") != "haus" or gf.get("art") not in ("wartung", "stoerung") or not bereich:
            return
        haus = gf["id"]
        h = next((o for o in self.vorgaenge.values()
                  if o.umfang == "haus" and o.haus_id == haus and o.status == "offen"
                  and o.fallart == "gebaeude"            # K3/T25: nur der passende Haus-Vorgang
                  and (any(i in self.vorgaenge
                           and self.vorgaenge[i].wert("gilt_fuer", schluessel) is not None
                           for i in o.verknuepft)
                       or (gf.get("symptom") and o.symptom == gf.get("symptom")))), None)
        if h is None:
            h = self._vorgang_anlegen(signal)("gebaeude", gf.get("symptom"), bereich, haus)
            h.umfang = "haus"
            h.geschichte = None
            h.verknuepft.append(v.id)
            v.verknuepft.append(h.id)
            self._schreiben("VERKNÜPFT", f"V{h.id} entsteht aus V{v.id}: Haus-Vorgang "
                                         f"({gf.get('art')})", h.id)
        elif v.id not in h.verknuepft:
            h.verknuepft.append(v.id)
            v.verknuepft.append(h.id)
        self._haus_fenster[h.id] = (eingang._zeit(gf.get("von")), eingang._zeit(gf.get("bis")))
        self._eintragen(h, Meldung("umfang_bestaetigt", "ja"), signal)
        merken(h)

    def _haus_kinder(self, res_id: str, zeit: datetime) -> None:
        """§20: Wer in der Geltungszeit eines Haus-Vorgangs einzieht, wird sein Kind."""
        try:
            r = self.kalender.reservierung(res_id)
        except KeyError:
            return
        for h in list(self.vorgaenge.values()):
            if h.umfang != "haus" or h.status != "offen" or r.wohnung_id not in h.wohnung_ids:
                continue
            von, bis = self._haus_fenster.get(h.id, (None, None))
            if (von is not None and zeit < von) or (bis is not None and zeit >= bis):
                continue
            if any(o.ursache == h.id and o.geschichte == res_id for o in self.vorgaenge.values()):
                continue
            vid = max(self.vorgaenge, default=0) + 1
            o = Vorgang(id=vid, fallart=h.fallart, symptom=h.symptom, wohnung_ids=[r.wohnung_id],
                        haus_id=h.haus_id, eroeffnet_um=zeit, ursache=h.id, geschichte=res_id)
            self.vorgaenge[vid] = o
            h.verknuepft.append(vid)
            o.verknuepft.append(h.id)
            self._schreiben("VERKNÜPFT", f"V{vid} entsteht aus V{h.id}: Anreise in der "
                                         "Geltungszeit, Gast ist eingezogen", vid)
            self.durchrechnen(o, zeit)

    def _postfach_merken(self, signal: Signal, vs: Verstaendnis) -> None:
        if signal.quelle != "mail":
            return
        wohnungen = ([signal.wohnung_id] if signal.wohnung_id else list(vs.wohnung_ids))
        if vs.gilt_fuer:
            wohnungen += [w for w in self._bereich(vs.gilt_fuer) if w not in wohnungen]
        if wohnungen:
            self.postfach.append({"zeit": signal.zeit, "absender": signal.absender,
                                  "betreff": (signal.text or "").split("\n", 1)[0],
                                  "signal": signal.id, "wohnungen": wohnungen})

    def _scan_stichtag(self, w: str, zeit: datetime) -> datetime | None:
        """Späteste Zeit, nach der ein Scan der Wohnung aufgenommen sein muss (R41):
        letzter gültiger Scan, letzter Befund (`defekt`) und letztes `reinigung_ende`
        (Fakt oder Reinigungsplan), jeweils nicht nach `zeit`."""
        zeiten = [self._scan_um[w]] if w in self._scan_um else []
        for v in self.vorgaenge.values():
            if w not in v.wohnung_ids:
                continue
            for e in v.tagebuch:
                if e.bezug != w or e.rolle == "scan":
                    continue
                if e.fakt == "defekt" and e.wert == "ja":
                    zeiten.append(e.gilt_ab or e.gemeldet_um)
                elif e.fakt == "reinigung_ende":
                    zeiten.append(eingang._zeit(e.wert) or e.gilt_ab or e.gemeldet_um)
        zeiten += [j["fertig"] for j in self.reinigungsplan.alle()
                   if j.get("wohnung") == w and j.get("fertig") is not None]
        zeiten = [z for z in zeiten if z <= zeit]
        return max(zeiten) if zeiten else None

    def _scan_nacharbeit(self, signal: Signal, vs: Verstaendnis) -> Verstaendnis | None:
        """R41: veralteter Scan zählt nicht (`IGNORIERT … veraltet`); unklare Räume werden
        Fakten `nachscan=ja` je Raum (ohne Raum, aber mit Punkten: `allgemein`)."""
        w = signal.wohnung_id or (vs.wohnung_ids[0] if vs.wohnung_ids else None)
        um = signal.aufgenommen_um or signal.zeit
        if w:
            stichtag = self._scan_stichtag(w, signal.zeit)
            if stichtag is not None and um < stichtag:
                self._schreiben("IGNORIERT", f"Scan {self._ressource_name('', w)} aufgenommen "
                                             f"{um:%d.%m. %H:%M}, vor {stichtag:%d.%m. %H:%M}: "
                                             "veraltet, kein bezugsfertig")
                return None
            self._scan_um[w] = max(um, self._scan_um.get(w, um))
        raeume = list(signal.daten.get("nachscan_raeume") or [])
        if not raeume and signal.daten.get("nachscan_punkte"):
            raeume = ["allgemein"]
        if not raeume:
            return vs
        return replace(vs, meldungen=[*vs.meldungen, *(Meldung("nachscan", "ja", r) for r in raeume)])

    def _geraet_verstehen(self, signal: Signal) -> Verstaendnis | None:
        """Gerätemeldung → Problem ohne Gemini (Brief T25). Akku über der Schwelle ist nur Stand."""
        d = signal.daten
        ereignis, schloss, prozent = d.get("ereignis"), d.get("schloss", ""), d.get("prozent")
        w = signal.wohnung_id or self._wohnung_des_schlosses(schloss)
        signal.wohnung_id = w
        geraet = (getattr(self.welt, "schloesser", None) or {}).get(schloss)
        if geraet is not None:
            if prozent is not None:
                geraet["batteryLevel"] = prozent
            if ereignis == "offline":
                geraet["status"] = "offline"
            geraet["lastSeenAt"] = signal.zeit.isoformat()
        self.aw.ressourcen.append(Ressource("geraet", schloss, signal.zeit))
        if signal.reservierung_id is None and w is not None:
            r = self.kalender.anwesend(w, signal.zeit)
            signal.reservierung_id = r.id if r is not None else None
        akku = [Meldung("akku_prozent", str(prozent), schloss)] if prozent is not None else []
        if ereignis == "akku" and prozent is not None and prozent > regeln.AKKU_SCHWELLE:
            offen = [v for v in self.vorgaenge.values()
                     if v.status != "erledigt" and v.fallart == "zugang" and w in v.wohnung_ids]
            if not offen:
                self._schreiben("IGNORIERT", f"Akku {prozent} % über der Schwelle "
                                             f"{regeln.AKKU_SCHWELLE} %: nur Gerätestand")
                return None
            for v in offen:
                self._eintragen(v, akku[0], signal)
            self._kaskade(offen, signal.zeit)
            return None
        symptom, objekt = GERAET_PROBLEM[ereignis]
        objekt = objekt or self._zugangspunkt(schloss, w)
        meldungen = (Meldung("defekt", "ja"), *akku, Meldung("geraet_ereignis", ereignis, schloss))
        return Verstaendnis(klar=True, fallart="zugang", symptom=symptom,
                            wohnung_ids=[w] if w else [],
                            probleme=[Problem("zugang", symptom, objekt, meldungen)])

    def _plan(self, signal: Signal) -> None:
        """Plan-Ereignis → Fakten an die offenen Vorgänge der Wohnung und der Buchung."""
        d = signal.daten
        ereignis, job_id = d.get("ereignis"), d.get("job")
        w, res, zeit = signal.wohnung_id, signal.reservierung_id, signal.zeit
        job = None
        if job_id:
            try:
                job = self.reinigungsplan.job(str(job_id))
            except KeyError:
                job = None
        if job is not None:
            w = w or job.get("wohnung")
            res = res or job.get("res")
        if res and not w:
            try:
                w = self.kalender.reservierung(res).wohnung_id
            except KeyError:
                pass
        meldungen: list[Meldung] = []
        if ereignis == "reinigung_start":
            meldungen.append(Meldung("reinigung_start", zeit.isoformat(), w or ""))
            self.aw.ressourcen.append(Ressource("reinigung", w or "", zeit))
        elif ereignis == "reinigung_fertig":
            if job is None and w:
                kandidaten = [j for j in self.reinigungsplan.alle()
                              if j.get("wohnung") == w and j.get("art") == "housekeeping"
                              and j.get("status") not in ("finished", "gestrichen")
                              and j.get("geplant") is not None and j["geplant"].date() == zeit.date()]
                if kandidaten:
                    job = sorted(kandidaten, key=lambda j: j["geplant"])[0]
            if job is not None:
                self.reinigungsplan.fertig_melden(job["id"], zeit)
            meldungen.append(Meldung("reinigung_ende", zeit.isoformat(), w or ""))
            self.aw.ressourcen.append(Ressource("reinigung", w or "", zeit))
        elif ereignis in ("abreise", "ankunft") and res:
            fakt = "ausgezogen" if ereignis == "abreise" else "eingezogen"
            meldungen.append(Meldung(fakt, "ja", res, zeit))
            try:
                getattr(self.kalender, fakt)(res, zeit)
            except KeyError:
                pass
            self.aw.ressourcen.append(Ressource("kalender", w or "", zeit))
            if fakt == "eingezogen":
                self._haus_kinder(res, zeit)
        else:
            self._schreiben("IGNORIERT", f"Plan-Ereignis {ereignis}: Buchung oder Wohnung fehlt")
            return
        ziele = [v for v in self.vorgaenge.values()
                 if v.status != "erledigt" and v.umfang != "haus"
                 and ((w and w in v.wohnung_ids) or (res and v.geschichte == res))]
        if not ziele:
            for m in meldungen:
                self._schreiben("FAKT", zahlenschutz(f"{m.fakt}={m.wert} ({ereignis}): "
                                                     "kein offener Vorgang"))
        for v in ziele:
            for m in meldungen:
                self._eintragen(v, m, signal)
        self._kaskade(ziele, zeit)

    def _automatik(self, signal: Signal) -> None:
        """Guide vor der Anreise (§20): Codes nur als Platzhalter, eingesetzt beim Senden."""
        res = signal.daten.get("res") or signal.reservierung_id
        try:
            r = self.kalender.reservierung(res)
        except KeyError:
            self._schreiben("IGNORIERT", f"Guide {res}: Buchung unbekannt")
            return
        if not r.aktiv:
            self._schreiben("IGNORIERT", f"Guide {res}: Buchung nicht aktiv")
            return
        if self.automatik.ist_ausgesetzt(res):
            self._schreiben("IGNORIERT", f"Guide {res} nicht versendet: Automatik für diese "
                                         "Buchung (ausgesetzt)")
            return
        text = self.automatik.guide(res, self.tresor)
        beleg = self.aw.senden(res, text, {"code": "guide", "anreise": r.anreise.isoformat(),
                                           "wohnung": r.wohnung_id},
                               ticket=f"automatik/guide/{res}", zeit=signal.zeit)
        self._schreiben("NACHRICHT", f"Guide an {res} versendet ({beleg})")

    def _waechter(self, jetzt: datetime) -> None:
        """§18: alle Regeln; ihre Signale gehen durch `einliefern` (stabile IDs)."""
        still, self._still = self._still, True
        try:
            for s in waechter.pruefen(self, jetzt):
                if s.id not in self.verarbeitet:
                    self.einliefern(s)
        finally:
            self._still = still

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
                     self._mit_frist(vs, vs.meldungen))]
        paare = []
        for i, p in enumerate(vs.probleme):
            meldungen = list(p.meldungen) + (list(vs.meldungen) if i == 0 else [])
            paare.append((p, meldungen))
        return [(p, self._mit_frist(vs, ms)) for p, ms in paare]

    @staticmethod
    def _mit_frist(vs: Verstaendnis, meldungen) -> list[Meldung]:
        """K3: eine genannte Frist (Stufe 0) gilt für jedes Problem der Nachricht."""
        meldungen = list(meldungen)
        if vs.frist_genannt and not any(m.fakt == "frist_genannt" for m in meldungen):
            meldungen.append(Meldung("frist_genannt", vs.frist_genannt))
        return meldungen

    def _kalender(self, signal: Signal) -> None:
        d = signal.daten
        art = d.get("art")
        wohnung = d.get("wohnung")
        if art == "buchung":
            try:
                self.kalender.buchen(wohnung, d["von"], d["bis"], d.get("reservierung"))
            except HoldKonflikt as fehler:
                self._schreiben("IGNORIERT", str(fehler), fehler.vorgang_id)
                holder = self.vorgaenge.get(fehler.vorgang_id)
                if holder is not None and holder.status != "erledigt":   # K3/T39: Kosten am Holder
                    wert = f"{d['von']:%Y-%m-%d}/{d['bis']:%Y-%m-%d}"
                    self._eintragen(holder, Meldung("buchung_abgelehnt", wert, fehler.wohnung_id),
                                    self._system_signal(holder))
                    self._kaskade([holder], signal.zeit)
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
        if wohnung:
            self.aw.ressourcen.append(Ressource("kalender", wohnung, signal.zeit))
        betroffen = [v for v in self.vorgaenge.values()
                     if v.status != "erledigt"
                     and (wohnung in v.ausweich_basis or wohnung in v.wohnung_ids)]
        self._kaskade(betroffen, signal.zeit)

    def _rechnen(self, v: Vorgang, anlass: datetime) -> None:
        """Durchrechnen und merken, welche Ressourcen dabei entstanden (Urheber)."""
        vorher = len(self.aw.ressourcen)
        self.durchrechnen(v, anlass)
        for i in range(vorher, len(self.aw.ressourcen)):
            self._urheber.setdefault(i, v.id)

    def _kaskade(self, beruehrt: list[Vorgang], anlass: datetime) -> None:
        """Schritt 9: berührte, dann abhängige Vorgänge durchrechnen, danach der
        Ressourcen-Fixpunkt (R39, Spec §17.9)."""
        fertig: set[int] = set()
        for v in beruehrt:
            self._rechnen(v, anlass)
            fertig.add(v.id)
        wohnungen = {w for v in beruehrt for w in v.wohnung_ids}
        for o in list(self.vorgaenge.values()):
            if o.id in fertig or o.status == "erledigt":
                continue
            if o.ausweich_basis & wohnungen:
                self._rechnen(o, anlass)
                fertig.add(o.id)
        ids = {v.id for v in beruehrt}
        for o in list(self.vorgaenge.values()):
            if o.id not in fertig and o.ursache in ids:
                self._rechnen(o, anlass)
                fertig.add(o.id)
        self._fixpunkt(anlass)
        self._runde_planen()

    def _runde_planen(self) -> None:
        """Task 38: nach dem Fixpunkt `runde.planen(p, jetzt)`, wenn es das Modul gibt."""
        planen = getattr(_modul("pipeline.runde"), "planen", None)
        if planen is None or self._in_runde:
            return
        self._in_runde = True
        try:
            planen(self, self.uhr.jetzt())
        finally:
            self._in_runde = False

    def _ressource_name(self, art: str, rid: str) -> str:
        if rid in getattr(self.welt, "wohnungen", {}):
            return self.welt.wohnung(rid).name
        return rid or "–"

    def _fixpunkt(self, anlass: datetime) -> None:
        """§17.9: neue Ressourcen lesen, `RESSOURCE` schreiben, Vorgänge mit passender
        `abhaengig`-Menge neu rechnen, wiederholen. Nach 20 Runden `BLOCKER`."""
        for runde in range(MAX_FIXPUNKT + 1):
            neu = list(range(self._ressourcen_stand, len(self.aw.ressourcen)))
            if not neu:
                return
            if runde == MAX_FIXPUNKT:
                self._ressourcen_stand = len(self.aw.ressourcen)
                menge = frozenset((_art(self.aw.ressourcen[i].art), self.aw.ressourcen[i].id)
                                  for i in neu)
                if menge in self._blocker_mengen:
                    return
                self._blocker_mengen.add(menge)
                self._schreiben("BLOCKER", f"keine stabile Lage nach {MAX_FIXPUNKT} Runden "
                                           "Ressourcen-Abgleich, an lead_objektbetreuung")
                self.aw.posteingang.setdefault("lead_objektbetreuung", []).append(
                    {"ticket": None, "art": "blocker", "text": "keine stabile Lage",
                     "an": "", "zeit": self.uhr.jetzt()})
                return
            self._ressourcen_stand = len(self.aw.ressourcen)
            gruppen: dict[tuple[str, str], set[int | None]] = {}
            for i in neu:
                r = self.aw.ressourcen[i]
                gruppen.setdefault((_art(r.art), r.id), set()).add(self._urheber.get(i))
            zu_rechnen: list[Vorgang] = []
            for (art, rid), urheber in gruppen.items():
                betroffen = [v for v in self.vorgaenge.values()
                             if v.status != "erledigt" and urheber != {v.id}
                             and (art, rid) in {(_art(a), x) for a, x in v.abhaengig}]
                if betroffen:
                    text = ", ".join(f"V{v.id}" for v in betroffen) + " neu gerechnet"
                else:
                    text = "kein Vorgang betroffen"
                self._schreiben("RESSOURCE", zahlenschutz(
                    f"{art} {self._ressource_name(art, rid)}: {text}"))
                zu_rechnen += [v for v in betroffen if v not in zu_rechnen]
            for v in zu_rechnen:
                self._rechnen(v, anlass)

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
            betrifft = next((m.wert for m in f.get("meldungen", [])
                             if m.fakt == "betrifft_res"), None)   # K3/T35: je Anreise einer
            if any(o.ursache == v.id and o.fallart == f["fallart"]
                   and (betrifft is None or o.wert("betrifft_res") == betrifft)
                   for o in self.vorgaenge.values()):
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
        v.stufe = self._stufe(v)
        if v.fallart == "defekt":
            ursache.pruefen(self, v)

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
        if (v.fallart == "zugang" and v.wohnung_ids
                and (v.symptom == "zugang_fehlgeschlagen"
                     or any(f == "geraet_ereignis" and val == "code_ohne_schloss"
                            for (f, _), val in v.stand.items()))):
            res_id = v.geschichte
            if not (res_id and v.wert("gast_drin", res_id) == "ja"):
                return Dringlichkeit("dringend", "hoch",
                                     "dringend (Gast hoch), weil: Zugang fehlgeschlagen, "
                                     "Gast kommt nicht in die Wohnung",
                                     True, res_id, None, False, [])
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
        if v.wohnung_ids and ((v.fallart == "defekt"
                               and v.wert("defekt", self._objekt_bezug(v)) != "nein")
                              or v.fallart == wegwahl.ANREISE_FALLART):   # K3/T39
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
        for text in getattr(w, "widersprueche", lambda v, k: [])(v, k):
            if (v.id, text) not in self._widerspr:
                self._widerspr.add((v.id, text))
                self._schreiben("WIDERSPR", zahlenschutz(text), v.id)
        soll = list(w.soll(v, k)) + self._kern_soll(v)
        soll += self._sonderweg(v, k, soll)
        soll = self._frist_genannt(v, soll)
        erledigt = set(w.erledigt(v, k)) | self._kern_erledigt(v)
        self._letztes_soll[v.id] = {s.schluessel for s in soll}
        self._letztes_erledigt[v.id] = erledigt
        abgleich.abgleichen(v, soll, erledigt, self.aw, self.protokoll, self.uhr.jetzt(),
                            self.schwelle, self.beruhigung_min, self._freigeber(v))
        v.abhaengig = self._abhaengig(v)
        liest = getattr(w, "liest", None)          # K3/T32: zusätzliche gelesene Ressourcen
        if liest is not None:
            v.abhaengig |= set(liest(v, k))

    def _frist_genannt(self, v: Vorgang, soll: list[SollTicket]) -> list[SollTicket]:
        """K4 (T44): nennt der Gast eine Frist, ist die nächste Gastnachricht spätestens
        30 Min. davor fällig (nur wenn früher als ihre normale Frist). Gilt für Nachrichten,
        die nach der Nennung neu entstehen, solange die Frist noch nicht vorbei ist; eine
        einmal vorgezogene Frist bleibt stehen."""
        roh = (v.wert("frist_genannt") or "").strip()
        try:
            genannt = datetime.fromisoformat(roh)
        except ValueError:
            return soll
        if len(roh) <= 10:                        # nur ein Tag: 12:00 (wie hausregel)
            genannt = genannt.replace(hour=12, minute=0)
        genannt = (genannt.replace(tzinfo=TZ) if genannt.tzinfo is None
                   else genannt.astimezone(TZ))
        grenze = genannt - timedelta(minutes=30)
        jetzt = self.uhr.jetzt()
        neu = []
        for s in soll:
            if s.abteilung == "gaestekommunikation" and s.frist is not None and grenze < s.frist:
                t = v.tickets.get(s.schluessel)
                if (t is None and jetzt < genannt) or (t is not None and t.soll.frist == grenze):
                    s = replace(s, frist=grenze)
            neu.append(s)
        return neu

    def _sonderweg(self, v: Vorgang, k: Kontext, soll: list[SollTicket]) -> list[SollTicket]:
        """Task 20: `sonderweg.ergaenzen` ergänzt das Soll; Meldungen mit Rolle `gemini`,
        Zeilen ins Protokoll. Fehlt Modul oder Funktion, passiert nichts."""
        ergaenzen = getattr(_modul("pipeline.workflows.sonderweg"), "ergaenzen", None)
        if ergaenzen is None:
            return []
        zusatz, meldungen, zeilen = ergaenzen(self, v, k, soll)
        for m in meldungen:
            self._eintragen(v, m, self._system_signal(v, "gemini"))
        for art, text in zeilen:
            self._schreiben(art, text, v.id)
        return list(zusatz)

    def _abhaengig(self, v: Vorgang) -> set[tuple[str, str]]:
        """Ressourcen, die der Vorgang gelesen hat (§17.9): eigene Wohnung (Belegung,
        Reinigung), Ausweich-Kandidaten, das nötige Teil, Schlösser der Wohnung."""
        menge: set[tuple[str, str]] = set()
        for w in v.wohnung_ids:
            menge |= {("kalender", w), ("reinigung", w)}
        menge |= {("kalender", w) for w in v.ausweich_basis}
        teil = v.wert("teil_noetig")
        if teil:
            menge.add(("lager", teil))
        for s in v.faktenblatt.get("schloesser", []) if isinstance(v.faktenblatt, dict) else []:
            if s.get("id"):
                menge |= {("geraet", s["id"]), ("code", s["id"])}
        return menge

    # ------------------------------------------------------------------ Abschluss (R40)

    def _nachfragen_schluessel(self, v: Vorgang) -> str | None:
        res = self._nachfragen_res.get(v.id)
        return f"gaestekommunikation/nachfragen/{res}#{v.runde}" if res else None

    def _kern_soll(self, v: Vorgang) -> list[SollTicket]:
        return self._rueckbau_soll(v) + self._nachfragen_soll(v)

    def _rueckbau_soll(self, v: Vorgang) -> list[SollTicket]:
        """R38: gescheiterter Rückbau → `lead_objektbetreuung/rueckbau/<ticket>`."""
        liste = []
        for key, t in list(v.tickets.items()):
            if key.startswith(RUECKBAU):
                continue
            rkey = RUECKBAU + key
            if t.rueckbau == "gescheitert" or rkey in v.tickets:
                liste.append(SollTicket(
                    schluessel=rkey, abteilung="lead_objektbetreuung", aktion="frage",
                    ergebnis=f"Rückbau klären: {t.soll.ergebnis}", details=(("ticket", t.id),),
                    nachweis="rueckbau_geklaert"))
        return liste

    def _nachfragen_soll(self, v: Vorgang) -> list[SollTicket]:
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
        """Beginn der laufenden Runde: letzter Wechsel von `defekt` nein → ja (sonst Eröffnung
        oder, bei Wächter-Vorgängen nach R55, der erste Tagebuch-Eintrag davor)."""
        beginn, vorher = min([v.eroeffnet_um, *(e.gemeldet_um for e in v.tagebuch)]), None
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
        fertig = set()
        key = self._nachfragen_schluessel(v)
        if key and self._gast_bestaetigt(v):
            fertig.add(key)
        for k, t in v.tickets.items():
            if not k.startswith(RUECKBAU) and (v.wert("rueckbau_geklaert", k) is not None
                                               or v.wert("rueckbau_geklaert", t.id) is not None):
                fertig.add(RUECKBAU + k)
        return fertig

    def _stufe(self, v: Vorgang) -> int:
        """Stufe 0–5 (Spec §17.10, R40). Ein `defekt=nein` einer Abteilung setzt 1–3 zugleich,
        der Gast 1, 2 und (mit Abschluss) 5."""
        bezug = self._objekt_bezug(v)
        defekt = v.geltend.get(("defekt", bezug))
        nein = defekt is not None and defekt.wert == "nein"
        abteilung = nein and defekt.rolle in BEHEBT_ROLLEN
        gast = nein and defekt.rolle == "gast"
        erfuellt = (
            v.wert("symptom_beendet", bezug) == "ja" or abteilung or gast,
            v.wert("funktion_ok", bezug) == "ja" or abteilung or gast,
            bool(v.wert("nachweis", bezug)) or abteilung,
            v.status in ("geloest", "erledigt"),
        )
        stufe = 0
        for ok in erfuellt:
            if not ok:
                break
            stufe += 1
        if v.status in ("geloest", "erledigt"):
            stufe = max(stufe, 4)
        if v.status == "erledigt" and self._gast_bestaetigt(v):
            stufe = 5
        return stufe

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
        if key.startswith(RUECKBAU):            # R38: der Lead klärt den Rückbau
            meldungen.append(Meldung("rueckbau_geklaert", text or "zurueckgezogen",
                                     key[len(RUECKBAU):]))
        sid = "klick-" + hashlib.sha256(f"{t.id}|{text}".encode()).hexdigest()[:10]
        signal = Signal(id=sid, zeit=self.uhr.jetzt(), quelle="klick",
                        absender=absender or t.soll.abteilung, rolle=t.soll.abteilung,
                        text=f"erledigt {t.id}" + (f": {text}" if text else ""), vorgang_id=v.id,
                        vorverstanden=Verstaendnis(klar=True, fallart=v.fallart,
                                                   meldungen=meldungen))
        return self.einliefern(signal)

    def freigeben(self, ticket_id: str, absender: str = "", betrag: float | None = None) -> list[Zeile]:
        """R37, §17.6: Freigabe für genau diese Version; ein gesetzter Betrag wird zusätzlich
        Fakt `betrag_entschieden` (Rolle des Leads) am Ticket."""
        start = len(self.protokoll.zeilen)
        v, key, t = self._ticket(ticket_id)
        rolle = t.freigabe_bei or ""
        vorher = t.freigabe
        abgleich.freigeben(v, key, self.aw, self.protokoll, self.uhr.jetzt(),
                           schwelle=self.schwelle, beruhigung_min=self.beruhigung_min,
                           freigeber=self._freigeber(v), betrag=betrag, von=absender)
        if t.freigabe is not None and t.freigabe is not vorher:
            self.freigaben.append(t.freigabe)
        if betrag is not None and t.freigabe is not None and t.freigabe is not vorher:
            if rolle not in ("lead_gaesteservice", "lead_objektbetreuung"):
                rolle = "mensch"
            wert = f"{float(betrag):g}"
            self.einliefern(Signal(
                id=f"freigabe-{t.id}-{t.freigabe.soll_hash}-{wert}", zeit=self.uhr.jetzt(),
                quelle="klick", absender=absender or rolle, rolle=rolle,
                text=f"freigeben {t.id} betrag={wert}", vorgang_id=v.id,
                vorverstanden=Verstaendnis(klar=True, fallart=v.fallart, meldungen=[
                    Meldung("betrag_entschieden", wert, key)])))
        else:
            self._kaskade([v], self.uhr.jetzt())
            self._nach_klick()
        return self.protokoll.zeilen[start:]

    def ablehnen(self, ticket_id: str, grund: str, absender: str = "") -> list[Zeile]:
        start = len(self.protokoll.zeilen)
        v, key, _ = self._ticket(ticket_id)
        abgleich.ablehnen(v, key, grund + (f" ({absender})" if absender else ""), self.protokoll)
        self._kaskade([v], self.uhr.jetzt())
        self._nach_klick()
        return self.protokoll.zeilen[start:]

    def _nach_klick(self) -> None:
        if not self._still:
            self._waechter(self.uhr.jetzt())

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
                # Teil schon gekauft, vor Ort oder verbaut: die Frist ist erfüllt (K4).
                if self.aw.zustand.get(t.id) in ("gekauft", "vor_ort", "verbaut"):
                    continue
                laeuft = t.status in ("ausgefuehrt", "offen", "wartet_freigabe")
                # Ein versendetes Angebot ist erledigt, wartet aber auf die Antwort.
                angebot = (t.status == "erledigt" and t.soll.aktion == "angebot"
                           and key in soll and key not in fertig)
                if laeuft or angebot:
                    liste.append((t.soll.frist, "frist", v, key))
        return liste

    def _automatik_termine(self, bis: datetime) -> list[tuple[datetime, str, Vorgang | None, str]]:
        """Guide-Termine aktiver Buchungen ab Start der Pipeline bis `bis` (auch ausgesetzte:
        sie ergeben `IGNORIERT (ausgesetzt)`)."""
        liste: list[tuple[datetime, str, Vorgang | None, str]] = []
        for r in self.kalender.reservierungen():
            if not r.aktiv:
                continue
            try:
                zeit = self.automatik.termin(r.id)
            except (KeyError, ValueError):
                continue
            if zeit < self._start or zeit > bis:
                continue
            if eingang.automatik(zeit, r.id).id in self.verarbeitet:
                continue
            liste.append((zeit, "automatik", None, r.id))
        return liste

    def vorspulen(self, bis: datetime) -> list[Zeile]:
        start = len(self.protokoll.zeilen)
        still, self._still = self._still, True
        try:
            while True:
                faellig = [e for e in self._ereignisse() + self._automatik_termine(bis)
                           if e[0] <= bis]
                if not faellig:
                    break
                zeit, art, v, key = min(faellig, key=lambda e: (e[0], e[2].id if e[2] else 0,
                                                                e[3]))
                jetzt = max(zeit, self.uhr.jetzt())
                self.uhr.stellen(jetzt)
                if art == "automatik":
                    self.einliefern(eingang.automatik(zeit, key))
                elif art == "beruhigung":
                    t = v.tickets[key]
                    abgleich.beruhigung_pruefen(v, self.aw, self.protokoll, jetzt,
                                                schwelle=self.schwelle,
                                                beruhigung_min=self.beruhigung_min,
                                                freigeber=self._freigeber(v))
                    if t.status == "wartet_beruhigung":     # nichts bewegt: nicht endlos warten
                        t.wartet_bis = None
                    self._kaskade([v], jetzt)
                else:
                    t = v.tickets[key]
                    self._frist_gemeldet.add(t.id)
                    self._schreiben("FRIST", f"{t.id}: Frist {t.soll.frist:%d.%m. %H:%M} abgelaufen",
                                    v.id)
                    self.einliefern(Signal(
                        id=f"frist-{t.id}", zeit=jetzt, quelle="frist", absender="Uhr",
                        rolle="system", vorgang_id=v.id,
                        vorverstanden=Verstaendnis(klar=True, fallart=v.fallart,
                                                   meldungen=[Meldung("frist_abgelaufen", "ja",
                                                                      key)])))
                self._waechter(jetzt)                       # §18: nach jedem Ereignis
        finally:
            self._still = still
        if bis > self.uhr.jetzt():
            self.uhr.stellen(bis)
        return self.protokoll.zeilen[start:]


def bauen(welt_name: Literal["mini", "paket"], start: datetime, einstellungen=None, ki=None,
          stufe2: bool = True) -> Pipeline:
    """Pipeline auf der Miniwelt oder dem Paket, Lager und Preise aus `beispieldaten/`."""
    einstellungen = einstellungen or einstellungen_modul.laden()
    geheim.vergessen()          # Werte eines früheren Laufs gelten nicht; der Tresor merkt neu
    if welt_name == "mini":
        welt = Welt(MINIWELT)
    else:
        if einstellungen.pack_dir is None:
            raise ValueError("ARBIO_PACK_DIR ist nicht gesetzt")
        welt = Welt(einstellungen.pack_dir / "data")   # Welt nimmt auch den Ordner selbst
    geheim.registrieren(welt.geheimnisse.values())
    uhr = Uhr(start)
    beispiel = REPO / "beispieldaten"
    p = Pipeline(welt=welt, uhr=uhr, protokoll=Protokoll(uhr), einstellungen=einstellungen,
                 kalender=Kalender(welt.reservierungen), finanzbuch=Finanzbuch(),
                 lager=lager_laden(beispiel / "lager.json"),
                 preise=preise_laden(beispiel / "preise.json"), ki=ki, stufe2=stufe2)
    _ersatz_ablegen(p, erfinden=welt_name == "mini")
    return p


def _ersatz_ablegen(p: Pipeline, erfinden: bool) -> None:
    """T30: `ersatz:<wohnung>` im Tresor für Wohnungen mit Schlüsselbox. Hat die Box in der
    Welt einen Code, gilt er; sonst erfindet die Miniwelt einen Platzhalterwert (die Notizen
    dort widersprechen sich absichtlich, A14). Den Wert sieht nur der Tresor."""
    finder = getattr(p.welt, "check_in_schritte", None)
    if finder is None:
        return
    for w in getattr(p.welt, "wohnungen", {}) or {}:
        schluessel = f"ersatz:{w}"
        if p.tresor.hat(schluessel):
            continue
        boxen = [s.get("lock") or {} for s in finder(w)
                 if (s.get("lock") or {}).get("type") == "keybox"]
        if not boxen:
            continue
        wert = next((p.welt.geheimnisse[b["geheimnis"]] for b in boxen
                     if b.get("geheimnis") in p.welt.geheimnisse), None)
        if wert is None and erfinden:
            wert = str(int(hashlib.sha256(schluessel.encode()).hexdigest(), 16) % 900000 + 100000)
        if wert is not None:
            p.tresor.ablegen(schluessel, wert)
