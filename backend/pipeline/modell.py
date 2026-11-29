"""Datentypen der Pipeline (Vertrag V1, ergänzt um V8) und Regel-Konstanten (R24)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass(frozen=True)
class Meldung:
    fakt: str
    wert: str
    bezug: str = ""                    # Wohnungs-ID, Reservierungs-ID, Teilename, Ticket-Schlüssel oder ""
    gilt_ab: datetime | None = None


@dataclass
class Verstaendnis:
    klar: bool
    fallart: str = "sonstiges"         # defekt | gebaeude | nicht_sauber | sonstiges | kein_vorgang
    symptom: str | None = None
    wohnung_ids: list[str] = field(default_factory=list)
    meldungen: list[Meldung] = field(default_factory=list)
    merkmale: list[str] = field(default_factory=list)   # gesundheit aerger bewertung ablehnung kind notfall
    sprache: str = "de"
    # V8: Ist `probleme` leer und `fallart` gesetzt, gilt genau ein Problem aus
    # fallart, symptom, Objekt "wohnung", meldungen.
    probleme: list[Problem] = field(default_factory=list)
    zusagen: list[Zusage] = field(default_factory=list)
    behauptungen: list[Behauptung] = field(default_factory=list)
    anliegen: list[Anliegen] = field(default_factory=list)
    gilt_fuer: dict = field(default_factory=dict)
    frist_genannt: str | None = None
    ankunft_eta: str | None = None


@dataclass
class Signal:
    id: str
    zeit: datetime                     # Zeitpunkt der Aussage
    quelle: str                        # chat mail voice scan kalender klick frist
    absender: str
    rolle: str                         # gast handwerker lager reinigung scan objektbetreuung hausverwaltung
                                       # gaestekommunikation gaesteservice zentrale_planung finanzen system mensch gemini
    text: str = ""
    wohnung_id: str | None = None
    reservierung_id: str | None = None
    vorgang_id: int | None = None
    daten: dict = field(default_factory=dict)
    vorverstanden: Verstaendnis | None = None
    # V8
    objekt: str | None = None
    res_bezug: str | None = None       # Scan
    auftrag_bezug: str | None = None
    aufgenommen_um: datetime | None = None


@dataclass(frozen=True)
class TagebuchEintrag:
    nr: int
    fakt: str
    wert: str
    bezug: str
    rolle: str
    absender: str
    signal_id: str
    gemeldet_um: datetime
    gilt_ab: datetime
    reservierung_id: str | None = None   # K6: Buchung des Absenders (Gast = Buchung, nicht Name)


@dataclass(frozen=True)
class Wohnung:
    id: str; name: str; haus: str; anlage: str; stadt: str
    plaetze: int; betten: int; haustiere_max: int; babys_max: int; stockwerk: int | None
    heizung: str | None; warmwasser: str | None; ausstattung: tuple[str, ...]
    # V8
    land: str = ""
    plz: str = ""
    ausstattung_status: tuple[tuple[str, str, str, str, bool], ...] = ()  # Name, Status, Notiz, Ort, auf Abruf
    parken: str | None = None
    checkout_zeit: str = "11:00"


@dataclass
class Reservierung:
    id: str; wohnung_id: str; anreise: date; abreise: date
    gast_name: str; sprache: str
    erwachsene: int; kinder: int; babys: int; haustiere: int
    notizen: str; aktiv: bool          # aktiv = lifecycleState nicht in cancelled, expired, no_show
    nachtpreis: float | None = None    # pricing.nightlyRate
    # V8
    anreise_zeit: str = "15:00"
    abreise_zeit: str = "11:00"
    kanal: str = ""
    erstellt: datetime | None = None
    zahlstatus: str = "paid"
    gesamt: float = 0.0
    bezahlt: float = 0.0
    extras: tuple[tuple[str, float, str], ...] = ()
    rechnung_an: str | None = None
    zweck: str = ""
    eta: str | None = None
    kaution: float = 0.0
    storno_regel: str = ""


@dataclass(frozen=True)
class SollTicket:
    schluessel: str                    # "<abteilung>/<art>[/<bezug>]#<runde>"
    abteilung: str
    aktion: str                        # siehe V3
    ergebnis: str                      # geschuldetes Ergebnis als Satz
    frist: datetime | None = None
    eltern: str | None = None          # Schlüssel des Eltern-Tickets
    startet: str = "nach_ausfuehrung"  # oder "nach_erledigung" des Eltern-Tickets
    betrag_eur: float | None = None
    betrag_offen: bool = False
    teuer: bool = False                # Beruhigungszeit
    endgueltig: bool = False           # ausgeführt heißt erledigt (Nachrichten, Umbuchung)
    details: tuple[tuple[str, str], ...] = ()
    # V8
    nachweis: str = ""                 # Fakt, der es erledigt; leer bei endgueltig
    vor_ort: bool = False

    def detail(self, name: str, standard: str = "") -> str:
        for schluessel, wert in self.details:
            if schluessel == name:
                return wert
        return standard


@dataclass
class AbteilungsTicket:
    id: str                            # f"V{vorgang_id}/{schluessel}"
    vorgang_id: int
    soll: SollTicket
    status: str = "offen"              # offen wartet_freigabe wartet_beruhigung ausgefuehrt erledigt zurueckgezogen blockiert
    arbeitsstand: str = ""
    notizen: list[str] = field(default_factory=list)
    beleg: str | None = None
    freigabe_bei: str | None = None
    wartet_bis: datetime | None = None
    ausgefuehrt_um: datetime | None = None
    letzte_zeile: int = 0              # Nummer der Protokollzeile der letzten Änderung
    letzte_art: str = ""               # NEU GEÄNDERT ZURÜCK GEGENZUG ERLEDIGT …
    # V8
    rueckbau: str = "keiner"
    freigabe: Freigabe | None = None


@dataclass
class Dringlichkeit:
    reparatur: str                     # dringend hoch mittel niedrig
    gast: str                          # hoch normal
    grund: str
    gast_da: bool
    reservierung_id: str | None
    ausweich_id: str | None
    umzug_anbieten: bool
    geprueft: list[tuple[str, str]]    # (wohnung_id, grund)


@dataclass(frozen=True)
class Weg:
    name: str                          # extern reparatur_spaeter umzug reparatur_jetzt storno entschaedigen
    grund: str
    entscheider: str                   # objektbetreuung zentrale_planung gaesteservice
    wer: str                           # Abteilung, die den Defekt behebt: handwerker | reinigung
    kosten: tuple[tuple[str, float], ...] = ()
    # V8
    kosten_traeger: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Kette:
    gast_bis: date | None
    naechste_anreise: date | None
    naechste_res: str | None
    luecke_tage: int | None
    reparatur_fruehestens: date | None
    gefaehrdet: bool                   # Reparatur frühestens am Tag vor der nächsten Anreise oder später


@dataclass
class Folgeaufgabe:
    id: str                            # "F1", "F2" …
    wohnung_id: str
    abteilung: str
    text: str
    faellig: datetime | None
    aus_vorgang: int
    status: str = "offen"              # offen | erledigt


@dataclass
class Vorgang:
    id: int
    fallart: str
    symptom: str | None
    wohnung_ids: list[str]
    haus_id: str
    eroeffnet_um: datetime
    umfang: str = "wohnung"            # wohnung | haus
    status: str = "offen"              # offen | erledigt | geloest (V8)
    runde: int = 1
    tagebuch: list[TagebuchEintrag] = field(default_factory=list)
    stand: dict[tuple[str, str], str] = field(default_factory=dict)
    geltend: dict[tuple[str, str], TagebuchEintrag] = field(default_factory=dict)
    seit: dict[tuple[str, str], datetime] = field(default_factory=dict)   # seit wann der jetzige Wert ununterbrochen gilt
    widersprueche: list[tuple[TagebuchEintrag, TagebuchEintrag]] = field(default_factory=list)  # (bleibt, abgelehnt)
    tickets: dict[str, AbteilungsTicket] = field(default_factory=dict)   # Schlüssel → Ticket
    dringlichkeit: Dringlichkeit | None = None
    stufe_seit: datetime | None = None
    weg: Weg | None = None
    karte: list[Weg] = field(default_factory=list)   # gewählter Weg zuerst, dann die anderen möglichen
    kette: Kette | None = None
    ausweich_basis: set[str] = field(default_factory=set)
    ursache: int | None = None         # Haus-Vorgang, an dem dieser hängt
    verknuepft: list[int] = field(default_factory=list)
    merkmale: set[str] = field(default_factory=set)
    nachrichten: list[str] = field(default_factory=list)   # Gasttexte, schon mit Zahlenschutz
    # V8 / R33
    objekt: str = "wohnung"            # geraet:<Name> | zugang:<punkt> | raum:<Raum> | wohnung
    geschichte: str | None = None      # Gastgeschichte (bündelt Vorgänge einer Buchung)
    abhaengig: set[tuple[str, str]] = field(default_factory=set)
    faktenblatt: dict = field(default_factory=dict)
    stufe: int = 0                     # 0–5, Spec §17.10

    def wert(self, fakt: str, bezug: str = "") -> str | None:
        return self.stand.get((fakt, bezug))


@dataclass
class Begruendung:
    text: str; zitat: str


@dataclass
class UngeeigneterAusweich:
    wohnung_id: str; grund: str; zitat: str


@dataclass
class Lagebeurteilung:
    reparatur_mindestens: str
    gruende: list[Begruendung]
    ausweich_ungeeignet: list[UngeeigneterAusweich]
    sicherheit: str                    # hoch mittel niedrig


GEWERK: dict[str, str] = {"abfluss_verstopft": "reinigung"}


def wer(symptom: str | None) -> str:
    """Abteilung, die ein Symptom behebt (`GEWERK`, sonst Handwerker)."""
    return GEWERK.get(symptom or "", "handwerker")


def ticket_id(vorgang_id: int, schluessel: str) -> str:
    return f"V{vorgang_id}/{schluessel}"


def tiefe(schluessel: str, soll: dict[str, SollTicket]) -> int:
    """Zahl der `eltern`-Schritte bis zur Wurzel."""
    schritte = 0
    gesehen = {schluessel}
    eltern = soll[schluessel].eltern if schluessel in soll else None
    while eltern is not None:
        schritte += 1
        if eltern in gesehen or eltern not in soll:
            break
        gesehen.add(eltern)
        eltern = soll[eltern].eltern
    return schritte


# Regel-Konstanten (R24, Vertrag V2): eine Heimat je Regel.
SYMPTOME: tuple[str, ...] = (
    "dusche_defekt", "kein_warmwasser", "keine_heizung", "kein_strom", "kein_wc",
    "kein_zugang", "therme_stoerung", "kein_internet", "geraet_defekt", "abfluss_verstopft",
    "gasgeruch", "wasserschaden", "schaden", "schimmel", "unsauber", "fehlt", "sonstiges",
)
GRUNDFUNKTION: frozenset[str] = frozenset(SYMPTOME[:7])
GEFAHR_SYMPTOME: frozenset[str] = frozenset({"gasgeruch", "wasserschaden"})
# Der Gast kann hier nicht entwarnen.
SICHERHEITSRELEVANT: frozenset[str] = frozenset(
    {"therme_stoerung", "gasgeruch", "wasserschaden", "schimmel", "kein_strom"}
)

# Fakt → Standard-Bezug, wenn die Meldung keinen nennt (Vertrag V2).
# "wohnung" = erste Wohnung des Vorgangs, "ausweich" = dringlichkeit.ausweich_id,
# "res" = dringlichkeit.reservierung_id, "teil" = Wert von teil_noetig, "" = leer.
# Fakten mit Ticket-Schlüssel als Bezug nennen ihn immer selbst (Standard "").
BEZUG_STANDARD: dict[str, str] = {
    "defekt": "wohnung",
    "gefahr": "wohnung",
    "bezugsfertig": "wohnung",
    "umzug_zustimmung": "ausweich",
    "umgezogen": "res",
    "zutritt": "res",
    "techniker_eta_h": "",
    "teil_noetig": "",
    "teil_im_lager": "teil",
    "teil_gekauft": "teil",
    "teil_verbaut": "teil",
    "handwerker_vor_ort": "",
    "kosten_eur": "",
    "eigentuemer_limit_eur": "",
    "eigentuemer_zustimmung": "",
    "eigentuemer_erreichbar": "",
    "gebaeude_behoben": "",
    "umfang_bestaetigt": "",
    "weg": "",
    "ursache_extern": "",
    "dauer_bis": "",
    "reparatur_fruehestens": "",
    "ueberbrueckung": "",
    "handwerker_unterwegs": "",
    "gast_meldet_behoben": "wohnung",
    "gast_selbsthilfe": "res",
    "auslage_eur": "",
    "storno_zustimmung": "res",
    "frist_abgelaufen": "",
    "erledigt": "",
    "antwort": "",
    "lage": "",
    "lage_schluessel": "",
    "sonderweg": "",
    "gast_unbekannt": "",
}


# V8: neue Datentypen (Task 24 nutzt sie; Task 1 legt sie mit an).
@dataclass(frozen=True)
class Problem:
    fallart: str
    symptom: str | None = None
    objekt: str = "wohnung"            # geraet:<Name> | zugang:<punkt> | raum:<Raum> | wohnung
    meldungen: tuple[Meldung, ...] = ()


@dataclass(frozen=True)
class Zusage:
    art: str                           # spaet_checkout frueh_checkin rueckmeldung entschaedigung_pruefen rueckruf spaete_anreise_ok sonstiges
    wert: str = ""
    faellig: datetime | None = None
    abteilung: str = ""


@dataclass(frozen=True)
class Behauptung:
    quelle: str                        # auto_reply team inserat
    gegenstand: str                    # Ausstattungsname oder Thema: haustiere besuch parken zugang wlan
    aussage: str                       # vorhanden funktioniert nicht_vorhanden erlaubt verboten auf_anfrage
    zitat: str = ""


@dataclass(frozen=True)
class Anliegen:
    art: str                           # gegenstand parken gepaeck spaet_checkout frueh_checkin verlaengerung haustier storno entschaedigung umzug hotel waesche
    gegenstand: str = ""
    wert: str = ""


@dataclass(frozen=True)
class Freigabe:
    ticket_id: str; soll_hash: str; betrag: float | None; umfang: str; von: str; zeit: datetime


@dataclass(frozen=True)
class Ressource:
    art: str                           # kalender hold sperre reinigung lager geraet code
    id: str                            # Wohnungs-, Teil-, Geräte- oder Schloss-ID
    von: datetime | None = None
    bis: datetime | None = None


# ---------- Fassung 4 (Task 24) ----------

def probleme_von(vs: Verstaendnis) -> list[Problem]:
    """Probleme eines Verständnisses (V8). Ohne `probleme` gilt genau ein Problem aus
    `fallart`, `symptom`, Objekt `wohnung` und `meldungen`, außer bei `kein_vorgang` oder leerer Fallart."""
    if vs.probleme:
        return list(vs.probleme)
    if not vs.fallart or vs.fallart == "kein_vorgang":
        return []
    return [Problem(vs.fallart, vs.symptom, "wohnung", tuple(vs.meldungen))]


# Aktionen, deren Ausführung selbst der Nachweis ist (Spec §17.7, V10 „Endgültig: ja“, R10 neu).
ENDGUELTIGE_AKTIONEN: frozenset[str] = frozenset({
    "buchung", "lagerentnahme", "nachricht", "angebot", "umbuchung", "verkuerzen", "verlaengern",
    "reinigung_verschieben", "reinigung_streichen", "reinigung_anlegen",
    "wissen_sperren", "zahlungslink", "abbuchung_stoppen",
})
ENDGUELTIGE_PRAEFIXE: tuple[str, ...] = ("code_", "automatik_")


def ist_endgueltig(aktion: str) -> bool:
    """Ausgeführt heißt erledigt (Spec §17.7). Alle anderen brauchen einen eigenen Nachweis."""
    return aktion in ENDGUELTIGE_AKTIONEN or aktion.startswith(ENDGUELTIGE_PRAEFIXE)


# V9: neue Symptome (angehängt, damit GRUNDFUNKTION = die ersten sieben bleibt).
SYMPTOME = SYMPTOME + (
    "schaedlinge", "hautreizung", "rauchmelder", "zugang_fehlgeschlagen", "schloss_akku",
    "laerm", "haustier_verstoss", "schaden_gast", "unsauber_verdacht",
)
# Rauchmelder: „Piepen aus“ ist nicht „Melder ersetzt“ (Spec §17.10, Beispiel S06) – der Gast entwarnt nicht.
SICHERHEITSRELEVANT = SICHERHEITSRELEVANT | {"rauchmelder"}

# V9: neue Fakten mit Standard-Bezug. Neue Bezugs-Kürzel zusätzlich zu V2:
# "objekt" = Objekt des Vorgangs, sonst erste Wohnung; "schloss" = Schloss-ID;
# "ersatz" = "ersatz:<wohnung>"; "zusage" = Zusage-Schlüssel; "gegenstand" = Gegenstand der Behauptung;
# "eintrag" = Wissenseintrag; "quelle" = Quelle der Meldung (Signal-ID). "" wie in V2
# (Ticket-Schlüssel nennt die Meldung selbst, oder kein Bezug).
BEZUG_STANDARD.update({
    "symptom_beendet": "objekt",
    "funktion_ok": "objekt",
    "nachweis": "objekt",
    "gast_bestaetigt": "objekt",
    "eingezogen": "res",
    "ausgezogen": "res",
    "ankunft_eta": "res",
    "zutritt_tor": "res",
    "zutritt_haus": "res",
    "gast_drin": "res",
    "reinigung_start": "wohnung",
    "reinigung_ende": "wohnung",
    "reinigung_frueheste_start": "wohnung",
    "akku_prozent": "schloss",
    "code_bestaetigt": "ersatz",
    "zusage": "zusage",
    "zusage_erfuellt": "zusage",
    "behauptung": "gegenstand",
    "wissen_korrigiert": "eintrag",
    "wissen_gesperrt": "eintrag",
    "gilt_fuer": "",
    "eigentuemer_zustimmung_bis_eur": "",
    "eigentuemer_lehnt_ab": "",
    "eigentuemer_anwesend_noetig": "",
    "betrag_entschieden": "",
    "gefordert_eur": "",
    "vorschlag_eur": "",
    "bewertung_bis": "res",
    "beschwerde_nr": "quelle",
    "personen_anwesend": "quelle",
    "befall_frei": "",
    "termin": "",
    "termin2": "",
    "rueckbau_geklaert": "",
    "gutschrift_beleg": "",
    "teil_zurueck": "",
    "ausgezahlt": "",
    "ergebnis": "",
    "angebot_eur": "",
    "fruehere_meldungen": "",
})

# K1 (Kern-Haken): Fakten, die der Kern aus Scan und Gerät ableitet.
BEZUG_STANDARD.update({
    "nachscan": "raum",            # R41: unklarer Raum, Bezug = Raumname (oder `allgemein`)
    "geraet_ereignis": "schloss",  # T30: akku / offline / code_ohne_schloss / tor / haustuer
})
