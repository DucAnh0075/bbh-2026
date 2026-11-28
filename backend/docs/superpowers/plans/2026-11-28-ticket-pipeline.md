# Ticket-Pipeline (Ebene 3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task: one fresh agent per task, a review between tasks. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eine Python-Pipeline, die jedes Signal einem Vorgang zuordnet, im Tagebuch festhält, die Dringlichkeit aus der Lage rechnet, den Weg wählt (reparieren, überbrücken, umziehen, entschädigen), daraus Abteilungstickets mit Sub-Tickets ableitet, per Soll/Ist-Abgleich verteilt oder mit Gegenbuchung zurückzieht und das als Baumansicht im Terminal zeigt.

**Architecture:**
- Die einzige Tür ist `Pipeline.einliefern(signal)`. Signale laufen nacheinander, ohne Threads.
- Feste Regeln machen fast alles: Zuordnen, Tagebuch → Stand, Dringlichkeit mit Ausweich-Prüfung, **Wegwahl**, Workflow (Weg + Stand → Soll), Abgleich, Freigabe, Fristen.
- Gemini übersetzt nur Freitext (Stufe 0) und beurteilt Abweichungen (Stufe 2). Alles wird aufgezeichnet; Tests spielen nur ab.
- **Erst ein dünner Faden von vorn bis hinten** (Tasks 0–15: Szenario „Dusche in drei Akten“ in der Konsole, ohne Modell). Danach wird verbreitert (Tasks 16–21).

**Tech Stack:** Python 3.12 (über `uv`), `pytest`, `python-dotenv`, `google-genai` (erst ab Task 5 bzw. 16). Kein pydantic, kein FastAPI.

**Spec:** `docs/superpowers/specs/2026-11-28-ticket-pipeline-design.md` (Fassung 3.1), nach Task 0 unter `backend/docs/superpowers/specs/`. Jede Aufgabe nennt die Abschnitte, die sie umsetzt. Vor jeder Aufgabe den genannten Abschnitt lesen.

## Reihenfolge und parallele Gruppen

| Schritt | Tasks | Parallel? |
|---|---|---|
| 0 | Task 0 Umzug ins Team-Repo | allein |
| 1 | Task 1 Gerüst | allein |
| Gruppe A | Task 2 Welt · Task 3 Tagebuch · Task 4 Bücher · Task 5 Gemini-Probe | parallel |
| Gruppe B | Task 6 Dringlichkeit · Task 7 Zuständigkeit · Task 8 Außenwelt | parallel |
| Gruppe C | Task 9 Workflow Defekt · Task 9a Wegwahl, Buchungskette, Kostenkarte · Task 10 Abgleich · Task 11 Lage und KI-Kontext · Task 12 Eingang | parallel |
| 2 | Task 13 Kern | allein |
| Gruppe D | Task 14 Szenario „Dusche“ · Task 15 Baumansicht und Konsole | parallel |
| **Halt** | **Jonas spielt die Dusche auf Miniwelt und Paket durch** | – |
| Gruppe E | Task 16 Gemini · Task 17 Haus-Vorgang · Task 18 Nicht sauber · Task 18a Selbst repariert und Folgeaufgaben · Task 18b Storno-Kette, Weg-Wechsel, nächster Gast | parallel |
| 3 | Task 19 Szenarien, Aufnahme, Repo-Wächter | allein |
| 4 | Task 20 Sonderweg (optional) · Task 21 README | parallel |

Tasks einer Gruppe fassen keine gemeinsamen Dateien an. Jeder Task ändert nur die Dateien unter „Files“.

## Global Constraints

- **Ordner:** Team-Repo `https://github.com/DucAnh0075/bbh-2026`, lokal `/Users/jonaskalwa/AI Developing/Hackathons/Arbio Track/bbh-2026`. **Projektwurzel ist `bbh-2026/backend/`.** Alle Pfade in diesem Plan sind relativ dazu: Paket `pipeline/`, Tests `tests/`, Szenarien `szenarien/`, erfundene Daten `beispieldaten/`, Aufzeichnungen der Miniwelt `aufzeichnungen/`, Dokumente `docs/`. Alle Befehle laufen in `backend/`. Außerhalb von `backend/` wird nichts angefasst (`room-scan/` gehört dem Teamkollegen).
- **Git:** Gearbeitet wird auf dem Branch `backend` des Team-Repos. Gepusht wird nur, wenn Jonas es sagt.
- **Python:** 3.12 über `uv` (`~/.local/bin/uv`). Einrichten: `uv venv --python 3.12 && uv pip install -e ".[dev]"`. Tests: `.venv/bin/pytest -q`.
- **Namen:** Bezeichner deutsch ohne Umlaute. Texte für Menschen deutsch mit Umlauten.
- **Zeit:** alle `datetime` mit `ZoneInfo("Europe/Berlin")`. Demo-Tag ist Donnerstag, 03.12.2026.
- **Öffentliches Repo (Spec §11), gilt für jede Datei, die committet wird:**
  - Nichts aus dem privaten Datenpaket: keine Namen von Gästen, Wohnungen, Personen, Firmen, keine Nachrichtentexte, Codes, Adressen. Erlaubt sind Feldnamen des Schemas, Team-Kennungen und Situationsnummern (`S01`–`S14`).
  - Tests laufen auf der **Miniwelt** (`beispieldaten/miniwelt/`, erfunden). Tests, die das Paket brauchen, tragen `@pytest.mark.paket` und werden ohne `ARBIO_PACK_DIR` übersprungen. Sie schreiben erwartete Werte nie als Paket-Text hin, sondern holen Namen zur Laufzeit aus der Welt.
  - Läufe auf dem Paket schreiben Aufzeichnungen und Protokolle nur nach `ARBIO_PRIVAT_DIR` (außerhalb des Repos).
  - `.env` wird nie committet. Das Review aus dem alten Ordner zieht nicht mit um.
- **`.env`:** `GEMINI_API_KEY`, `GEMINI_MODELL=gemini-4-neon`, `GEMINI_AUSWEICH=gemini-4-hydrogen`, `ARBIO_PACK_DIR`, `ARBIO_PRIVAT_DIR`, `FREIGABE_SCHWELLE_EUR=300`, `BERUHIGUNG_MIN=15`, `GEMINI_MODUS` (`abspielen` oder `aufnehmen`). Tests setzen `GEMINI_MODUS=abspielen`.
- **Gemini darf beim Bauen frei aufgerufen werden** (Entscheidung Jonas). **Tests rufen trotzdem nie live auf:** Sie spielen Aufzeichnungen ab, damit sie ohne Netz und nach Ablauf des Schlüssels laufen. Wer ein Szenario mit Freitext baut, nimmt es danach auf (`GEMINI_MODUS=aufnehmen`).
- **Protokollzeile:** `f"{zeit:%H:%M}  {art:<9} {text}"`. Erlaubte Arten genau: `EINGANG ZUORDNEN FAKT IGNORIERT WIDERSPR WIEDER PRIO WEG LAGE FOLGE NEU ZURÜCK GEGENZUG GEÄNDERT WARTET FREIGABE ERLEDIGT BLOCKER FRIST BUCHUNG LAGER NACHRICHT ABSCHLUSS VERKNÜPFT`.
- **Commits:** nach jedem grünen Task, Betreff `feat(<modul>): …`. Jede Nachricht endet mit der Co-Authored-By-Zeile, die die Sitzung des ausführenden Agenten vorgibt. Vor jedem Commit `git status` prüfen: nichts aus `ARBIO_PRIVAT_DIR`, kein `.env`.

### Gemeinsame Verträge (gelten für alle Tasks)

**V1. Datentypen in `pipeline/modell.py`** (Task 1 legt sie genau so an):

```python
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

@dataclass(frozen=True)
class Wohnung:
    id: str; name: str; haus: str; anlage: str; stadt: str
    plaetze: int; betten: int; haustiere_max: int; babys_max: int; stockwerk: int | None
    heizung: str | None; warmwasser: str | None; ausstattung: tuple[str, ...]

@dataclass
class Reservierung:
    id: str; wohnung_id: str; anreise: date; abreise: date
    gast_name: str; sprache: str
    erwachsene: int; kinder: int; babys: int; haustiere: int
    notizen: str; aktiv: bool          # aktiv = lifecycleState nicht in cancelled, expired, no_show
    nachtpreis: float | None = None    # pricing.nightlyRate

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

    def detail(self, name: str, standard: str = "") -> str: ...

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
    status: str = "offen"              # offen | erledigt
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

    def wert(self, fakt: str, bezug: str = "") -> str | None: ...   # self.stand.get((fakt, bezug))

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
```

Dazu in `modell.py`: `GEWERK: dict[str, str] = {"abfluss_verstopft": "reinigung"}` und `wer(symptom: str | None) -> str` (Abteilung aus `GEWERK`, sonst `"handwerker"`).

**V2. Fakten** (Name → Standard-Bezug, wenn die Meldung keinen nennt):

| Fakt | Werte | Standard-Bezug |
|---|---|---|
| `defekt`, `gefahr` | ja, nein | erste Wohnung des Vorgangs |
| `bezugsfertig` | ja, nein | Wohnung (steht immer in der Meldung) |
| `umzug_zustimmung` | ja, nein | `dringlichkeit.ausweich_id` |
| `umgezogen`, `zutritt` | ja, nein | `dringlichkeit.reservierung_id` |
| `techniker_eta_h` | Zahl | `""` |
| `teil_noetig` | Teilename | `""` |
| `teil_im_lager`, `teil_gekauft`, `teil_verbaut` | ja, nein | Wert von `teil_noetig` |
| `handwerker_vor_ort` | ja | `""` |
| `kosten_eur`, `eigentuemer_limit_eur` | Zahl | `""` |
| `eigentuemer_zustimmung`, `eigentuemer_erreichbar` | ja, nein | `""` |
| `gebaeude_behoben`, `umfang_bestaetigt` | ja, nein | `""` |
| `weg` | Name eines Wegs | `""` |
| `ursache_extern` | hausverwaltung, anbieter, eigentuemer | `""` |
| `dauer_bis` | Text, z. B. „13 Uhr“ | `""` |
| `reparatur_fruehestens` | ISO-Datum | `""` |
| `ueberbrueckung` | Text, z. B. „Waschsalon um die Ecke“ | `""` |
| `handwerker_unterwegs` | ja | `""` |
| `gast_meldet_behoben` | ja | erste Wohnung des Vorgangs |
| `gast_selbsthilfe` | hotel, sonstiges | `dringlichkeit.reservierung_id` |
| `auslage_eur` | Zahl | `""` |
| `storno_zustimmung` | ja, nein | `dringlichkeit.reservierung_id` |
| `frist_abgelaufen`, `erledigt` | ja | Ticket-Schlüssel |
| `antwort` | Text | Ticket-Schlüssel |
| `lage`, `lage_schluessel`, `sonderweg`, `gast_unbekannt` | Text | `""` |

Symptome: `dusche_defekt kein_warmwasser keine_heizung kein_strom kein_wc kein_zugang therme_stoerung kein_internet geraet_defekt abfluss_verstopft gasgeruch wasserschaden schaden schimmel unsauber fehlt sonstiges`. Die ersten sieben sind Grundfunktionen. `gasgeruch` und `wasserschaden` gelten immer als Gefahr. Sicherheitsrelevant (der Gast kann nicht entwarnen): `therme_stoerung gasgeruch wasserschaden schimmel kein_strom`.

**V3. Aktionen und ihre `details`** (Vertrag zwischen Workflow und Außenwelt):

| `aktion` | Pflicht-Details | Ausführen | Gegenzug |
|---|---|---|---|
| `auftrag`, `frage`, `lageranfrage`, `rueckgabe`, `hotel`, `erstattung`, `entschaedigung` | `an` (optional) | Eintrag im Posteingang der Abteilung | Eintrag „zurückgezogen“; `auftrag` im Zustand `vor_ort` → nicht möglich |
| `teilkauf` | `teil` | Posteingang | storniert; im Zustand `gekauft` oder `verbaut` → nicht möglich |
| `nachricht`, `angebot` | `res`, `text` | Gastnachricht | immer möglich, Text „zurückgenommen“ (keine Nachricht) |
| `hold` | `wohnung`, `von`, `bis` (ISO-Datum) | `kalender.hold` | `hold_aufheben` |
| `umbuchung` | `res`, `nach` | `kalender.umbuchen` | zurückbuchen |
| `verkuerzen` | `res`, `abreise` (ISO-Datum) | `kalender.verkuerzen` | alte Abreise wiederherstellen |
| `sperre` | `wohnung`, `von`, `bis` | `kalender.sperren` | `entsperren` |
| `buchung` | `buchungsart` (obligo, ausgabe, verrechnung, gutschrift), optional `bezug_ticket` (Schlüssel) | `finanzbuch.buchen` | `finanzbuch.stornieren` |
| `lagerentnahme` | `teil` | `lager.entnehmen` | `rueckbuchen`; im Zustand `verbaut` → nicht möglich |

**V4. Miniwelt** (`beispieldaten/miniwelt/`, komplett erfunden, Form wie das Paket). Tests benutzen diese Konstanten aus `tests/conftest.py`:

| Konstante | ID | Name | Haus (`parent`) | Stadt | Plätze | Betten | Haustiere | Technik |
|---|---|---|---|---|---|---|---|---|
| `M1` | `unt-mini00000001` | Musterhof 1 | `8001.8101.8201` | Südstadt | 2 | 1 | 0 | Heizung „Gas central heating of the building“, Warmwasser leer |
| `M2` | `unt-mini00000002` | Musterhof 2 | `8001.8101.8201` | Südstadt | 4 | 2 | 1 | wie M1; Ausstattung „Baby cot“ |
| `M3` | `unt-mini00000003` | Musterhof 3 | `8001.8101.8201` | Südstadt | 4 | 2 | 0 | Heizung „Floor heating + AC split units“ |
| `M4` | `unt-mini00000004` | Bahnblick Studio | `8001.8102.8202` | Südstadt | 2 | 1 | 0 | – |
| `N1` | `unt-mini00000005` | Lindenweg 11 | `8002.8103.8203` | Nordstadt | 2 | 1 | 0 | Heizung „Radiators, central heating of the building“, Warmwasser „Central hot water of the building“ |
| `N2` | `unt-mini00000006` | Lindenweg 21 | `8002.8103.8203` | Nordstadt | 3 | 1 | 0 | wie N1 |
| `N3` | `unt-mini00000007` | Lindenweg 31 | `8002.8103.8204` | Nordstadt | 4 | 2 | 0 | Heizung „Gas boiler in the bathroom, heating and hot water“, Warmwasser „Own gas boiler“ |

Alle Wohnungen: `maxInfantsAllowed = 1`. Jede Reservierung hat `pricing.nightlyRate`: R1 und R2 `120`, R3 und R4 `150`, alle anderen `100`. Die Anlage Musterhof hat `profile.fees = [{"name": "Cleaning fee", "amount": 70}]`, die anderen Anlagen keine. Reservierungen (`R1` = `rsv-mini00000001` usw., alle `during_stay` oder `confirmed`, außer R11):

| Konst. | Wohnung | Anreise | Abreise | Gast | Gruppe |
|---|---|---|---|---|---|
| `R1` | M1 | 2026-12-02 | 2026-12-06 | Lea Beispiel (`it`) | 2 Erwachsene, 1 Baby |
| `R2` | M1 | 2026-11-23 | 2026-11-30 | Tom Muster | 1 |
| `R3` | M2 | 2026-11-28 | 2026-12-01 | Familie Probe | 2 Erw., 1 Kind, 1 Haustier |
| `R4` | M2 | 2026-12-06 | 2026-12-10 | Anna Test | 4 |
| `R5` | M3 | 2026-12-05 | 2026-12-08 | Gruppe Vier | 4 |
| `R6` | M4 | 2026-11-29 | 2026-12-03 | Max Probe | 1 |
| `R7` | M4 | 2026-12-04 | 2026-12-06 | Eva Probe | 1 |
| `R8` | N1 | 2026-11-28 | 2026-12-01 | Dan Beispiel | 1 |
| `R9` | N2 | 2026-11-25 | 2026-11-29 | Sara Beispiel | 2 |
| `R10` | N3 | 2026-11-26 | 2026-12-01 | Familie Nord | 2 Erw., 1 Kind, Notiz „Kind 2 Jahre“ |
| `R11` | M2 | 2026-12-02 | 2026-12-04 | Storno Gast | 2, `lifecycleState = cancelled` |
| `R12` | M1 | 2026-12-09 | 2026-12-11 | Kai Später | 1 |

Situationen der Miniwelt (`situations.json`, Feld `refs`): `S14` → M1/R1 · `S06` → M2/R3 · `S10` → M3 · `S11` → M4 · `S02` → N1/R8 · `S04` → N2/R9 · `S01` → N3/R10.

Personen (`people.json`): Teams `guest_comm_de_at` („Shifts 07:00 to 23:00 every day.“), `property_management_de` (city Nordstadt, „Mon to Fri 08:00 to 18:00. Weekend: one person on call for emergencies.“), `property_management_at` (city Südstadt, gleiche Zeiten), `guest_experience` („Mon to Fri 09:00 to 18:00.“), `central_ops` („Mon to Sat 08:00 to 20:00.“), `finops` („Mon to Fri 09:00 to 17:00.“). Techniker: „Installateur Muster“ (Südstadt, „Mon to Fri 07:30 to 16:30, Sat 08:00 to 12:00“), „Heizung Beispiel“ (Nordstadt, „Mon to Fri 07:00 to 16:00. Weekend emergency service with surcharge.“). Reinigung (type `Team`, description beginnt mit „Cleaning partner“): „Putzteam Süd“ (Südstadt, „Every day 09:00 to 17:00“), „Putzteam Nord“ (Nordstadt, „Every day 10:00 to 18:00“).

**V5. Erfundene Preise und Bestände:** `beispieldaten/preise.json`: `{"_hinweis": "Erfundene Beispieldaten", "anfahrt": 180, "zuschlag": 120, "Mischbatterie": 95, "Fernseher": 450, "Heizlüfter": 40, "hotel_nacht": 160}`. `beispieldaten/lager.json`: `{"_hinweis": "Erfundene Beispieldaten", "Mischbatterie": 2, "Fernseher": 1, "Heizlüfter": 3}`.

**V6. Testhelfer in `tests/conftest.py`:** `t("2026-12-03T09:00")` gibt ein `datetime` in Europe/Berlin. Fixture `welt` lädt die Miniwelt. Marker `paket` überspringt ohne `ARBIO_PACK_DIR`.

## Vorab-Entscheidungen aus dem Preflight-Scan (verbindlich)

Vor dem Bau wurde der Plan auf Widersprüche geprüft. Jede Entscheidung unten **hat Vorrang vor dem Text der genannten Tasks**. Wer einen Task baut, liest zuerst die Einträge, die seine Task-Nummer nennen.

Zusätzlich gelten die Antworten der Mentoren vom 28.11. (Spec §3.8 und §7): Freigaben durch immer erreichbare Leads (`lead_objektbetreuung`, `lead_gaesteservice`), am Wochenende Gästekommunikation durch `telefonservice_extern` (spricht nur, gibt nie frei), ein Hold sperrt alle Kanäle (eingehende Buchung auf eine Wohnung mit Hold wird abgelehnt, `IGNORIERT`). Das betrifft Task 4, 7 und 13.

### Would block an implementer

**R1 (T1; unblocks T5 and every reinstall).** T1's `pyproject.toml` declares `[build-system] requires = ["setuptools>=69"]`, `build-backend = "setuptools.build_meta"` and `[tool.setuptools.packages.find] include = ["pipeline*"]`. Nothing else is packaged. Spec §14.

**R2 (T1; affects T2, T16, T19).** `tests/conftest.py`: (a) the `welt` fixture imports `from pipeline.welt import Welt` inside the fixture body; (b) add fixture `pack_dir` returning `einstellungen.laden().pack_dir` (skips if `None`); (c) at import set `os.environ["GEMINI_MODUS"] = "abspielen"`, and `laden()` uses `load_dotenv(override=False)` so the test value wins. V6, Global "Tests setzen GEMINI_MODUS=abspielen".

**R3 (T4, T8).** T4 adds `Kalender.abreise_setzen(res_id, abreise: date) -> date` (no direction check, returns the old departure). `verkuerzen` keeps its `ValueError`. T8's Verkürzen Gegenzug calls `abreise_setzen(res, date.fromisoformat(beleg))`. Spec §7 table "Umbuchung/Verkürzen → zurückbuchen".

**R4 (T4; affects T9, T13, T15).** T4 adds to `lager.py`: `Lager.bestaende() -> dict[str, int]` (copy) and module function `preise_laden(datei: Path) -> dict[str, float]` (drops keys starting with `_`). T9 tests and T13 `bauen` use `preise_laden`; T15 `lager()` uses `bestaende()`. The internal attribute is `_bestand` (see R27).

**R5 (T10, T13).** `beruhigung_pruefen(v, aw, protokoll, jetzt, *, schwelle, beruhigung_min, freigeber)` and `freigeben(v, schluessel, aw, protokoll, jetzt, *, schwelle, beruhigung_min, freigeber)`. The Kern passes the same three values it passes to `abgleichen`.

**R6 (T11; unblocks T13 `test_lage_hebt_an`).** `lage.ausloeser` takes the time for `"nacht"` from `v.stufe_seit or v.eroeffnet_um`. Then both runs in `test_lage_hebt_an` yield `["baby", "nacht"]`, the context key is stable and `len(ki.aufrufe) == 1`. Spec §5.1 "die Meldung kam zwischen 22 und 7 Uhr".

**R7 (T13; unblocks T18).** Kern `einliefern` step 7 (Quer-Meldungen for `bezugsfertig`) runs for every signal, also when `zuordnen` returns `[]` (`kein_vorgang`). Spec §3.1 Scan and §4.1 "Erst ein Scan bereit löst die Umbuchung aus".

**R8 (T13; unblocks T18b).** (a) Default bezug lookup is `BEZUG_STANDARD.get(fakt, "")`; it applies to every path that enters Meldungen (signals, `folgen`, `folgevorgaenge`). (b) For a `kalender` signal of art `storno`, the Kern takes the Wohnung from `kalender.reservierung(res_id).wohnung_id` before cancelling, then recomputes Vorgänge whose `ausweich_basis` contains it.

**R9 (T6, T9a; unblocks T18b, T19 `haus_voll_storno`).** Spec §6.3: after acceptance the Weg no longer changes and "Reparatur-Dringlichkeit richtet sich nach der nächsten Anreise".
- T6 `berechnen`: also `res = None` when `v.wert("storno_zustimmung", res.id) == "ja"`.
- T9a `waehlen`: right after the `mensch` override, if any Stand key `("storno_zustimmung", r)` has value `ja` and `v.weg` is set, return `v.weg` unchanged (same name, Grund and kosten). Add a test: after acceptance, Weg stays `storno` and `kosten` stay `(("Erstattung Restnächte: 3", 360.0),)`.
- Result at 09:40 in T18b: Reparatur `niedrig` (next arrival 09.12.), Weg `storno`, chain built; the second run changes nothing.

**R10 (T10; unblocks T18b, T19).** Abgleich step 1 propagates only from tickets that this same step 1 moved from `ausgefuehrt` to `erledigt` through the `erledigt` set. It walks all their descendants transitively (through any status) and sets each `ausgefuehrt` one to `erledigt`. Tickets that became `erledigt` because `endgueltig` was set never propagate. Spec §3.5 rule 4 ("mit ihm") and T18b "So endet die Sperre mit der Reparatur". Akt 3 still holds: the Auftrag is newly erledigt at 12:00, so Obligo, Teilkauf, Ausgabe, Entnahme, Verrechnung and Gutschrift follow.

**R11 (T14; unblocks T19; T15 Konsole).** In `pipeline/szenario.py`:
- Klick forms (`erledigt`, `freigeben`, `ablehnen`): every `/`-separated segment matching `S\d\d` is replaced by `welt.aufloesen(seg, "reservierung")` before the call. Scenario files therefore write `V1/gaesteservice/erstattung/S14#1`. T15's Konsole applies the same resolver to ticket arguments.
- Mail form: fields `mail`, `als`, `verstanden` (**required**; Spec §9: mail texts from the mailbox never go to Gemini), optional `wohnung`, `reservierung`. The runner builds the signal with `eingang.nachricht(zeit, als, mail["from"]["name"], subject + "\n" + body, welt, wohnung=…, reservierung=…, verstanden=…, quelle="mail")`.
- Paket form: the runner sets `signal.vorverstanden` from `verstanden` itself, since `aus_paket` has no such parameter.

### Would cause a wrong result

**R12 (T10; affects T18b).** `starten` stores `ticket.beleg = aw.ausfuehren(…)`. Step 3 stores the return value of `aw.aendern` in `ticket.beleg` unless it is `"ok"`. `aw.belege` stays in sync.

**R13 (T9).** (a) When a step-3 block applies (zutritt or Eigentümer), the only guest message is `wir_klaeren`; step 6 is skipped. (b) Steps 3 and 6 use `res` only when it is not `None`. (c) `meldet` for `reinigung/behebung…` also returns `[Meldung("defekt", "nein", w)]`, like `handwerker/auftrag…`. Spec §3.9 rule 2, §6.1(4).

**R14 (T9; Spec §3.4 "Gleicher Rang … Rückfrage an die Abteilung", §13 chaos "Rückfrage ans Lager").** `defekt.soll`, from step 2 onwards: for each `(bleibt, abgelehnt)` in `v.widersprueche` whose `bleibt.rolle` is a department, one ticket `f"{bleibt.rolle}/klaerung/{fakt}[/{bezug}]#{r}"` (`aktion="frage"`, Ergebnis „Widerspruch klären: {bleibt.absender} meldet {bleibt.wert}, {abgelehnt.absender} meldet {abgelehnt.wert}. Richtigen Wert eintragen.“). `erledigt(v, k)` contains this key once that widerspruch is no longer in the list, or when `antwort`/`erledigt` is set. Add `test_widerspruch_rueckfrage`.

**R15 (T13; kept by T17).** zuordnen: Wohnungen = `[signal.wohnung_id]` when it is set; otherwise `vs.wohnung_ids`. Spec §3.2 "Harte Schlüssel gehen vor".

**R16 (T17; Kern unchanged).** `zuordnen` returns only the Vorgänge that should receive the signal's Meldungen: the Haus-Vorgang first (when the signal is `gebaeude` or just created one), then the sender's own Wohnungs-Vorgang(e). It sets `ursache` on other children itself and does not return them; the Kern recomputes them through its existing step 9 ("jeder Vorgang mit `ursache` gleich einem berührten Vorgang"). `test_zweite_wohnung_macht_haus_vorgang` stays as written.

**R17 (T17, T18).** Workflows never read `k.jetzt`. "heute" in `gebaeude.soll` is `v.seit[("umfang_bestaetigt", "")].date()`; in `nicht_sauber.soll` it is `v.seit[("defekt", w)].date()`. Spec §3.6 "Die Uhrzeit wirkt nur über Meldungen `frist_abgelaufen`", Review Focus 4.

**R18 (T11; affects T16).** `FAKTEN_FUER_KI` also contains `gast_selbsthilfe auslage_eur storno_zustimmung ursache_extern dauer_bis reparatur_fruehestens handwerker_unterwegs ueberbrueckung gast_meldet_behoben`. Spec §4.2, §6.2, §6.3, §1 success criterion 4.

**R19 (T15; uses T16).** `python -m pipeline live` builds `GeminiKI(dataclasses.replace(einstellungen, gemini_modus="aufnehmen"), welt)`. `szenario` keeps the `.env` mode. Spec §10 "Die Live-Konsole spielt ab, wenn es eine Aufzeichnung gibt, und ruft sonst live auf und speichert".

**R20 (T1, T16, T21).** The setup command everywhere (Global Constraints, T21 README) is `uv venv --python 3.12 && uv pip install -e ".[dev,ki]"`. T16 imports `google.genai` inside the functions that need it, and `tests/test_gemini.py` starts with `pytest.importorskip("google.genai")`.

**R21 (T19).** Every T19 scenario except `baby_nachts` sets `"stufe2": false` (as `dusche` does, Spec §8). `test_szenarien` builds those with `ki=None` (KeineKI).

**R22 (T21).** T21 **modifies** `backend/README.md`. Keep the English summary, "In einem Satz" and the "Zum Verstehen" table with the two docs links; replace "Stand" and add sections 2–7 of the task.

### Cosmetic

**R23 (T1).** T1 also modifies `backend/.gitignore` by appending `*.egg-info/` and `privat/` (T0 Step 3 list). Keep `docs/superpowers/reviews/`.

**R24 (T1, T6, T9, T9a, T11, T13, T18).** One home per rule. `modell.py` (T1) defines `SYMPTOME`, `GRUNDFUNKTION`, `GEFAHR_SYMPTOME`, `SICHERHEITSRELEVANT`, `BEZUG_STANDARD` (V2 table, values `"wohnung" | "ausweich" | "res" | "teil" | ""`). T6 imports them, keeps its names as aliases, and adds `ist_nacht(zeit) -> bool` (22:00–07:00) and `zuschlag_faellig(stufe, seit) -> bool` (dringend and Sat/Sun or night). T9, T9a and T11 call these. T18's Frist is `frist_fuer("niedrig", v.seit[("defekt", w)], anreise)` (the 24-hour fallback is then from that seit).

**R25 (T9a).** Row 3 also requires `v.wert("umzug_zustimmung", d.ausweich_id) != "nein"` (Spec §4: declined → "Reparatur in 2 Std."). Row 4 reads "keine Gefahr und (keine Grundfunktion oder `not d.gast_da`)" (Spec §4: Gefahr → dringend "immer"). Tickets are unchanged; only Weg labels and WEG lines change.

**R26 (T3, T10).** T3 `test_gleicher_rang_kein_kippen` uses `teil_im_lager`, bezug `Mischbatterie`. T3 `test_ignoriert` second case calls with `gueltig=None` and asserts the reason names `NUR_VON`. T10 `test_beruhigung_verhindert_kauf`: "keine Buchung" means `gebucht(1) == 0` and no `ausgabe` booking (the Obligo exists). T10 `test_nach_erledigung`: Soll is `[auftrag, obligo, teilkauf, ausgabe, rueckgabe, gutschrift]` with Reparatur `dringend`.

**R27 (T1, T4).** `FesteKI` defaults are `None` (→ `{}` inside). `Lager` stores its dict as `self._bestand` so the method `bestand()` is not shadowed.

**R28 (T2, T12, T14).** Every parsed datetime is normalised to `TZ`: naive → `.replace(tzinfo=TZ)`, aware → `.astimezone(TZ)`. ISO dates in details stay `date.isoformat()`.

**R29 (T17, T18, T18b).** Each workflow module defines `QUELLE` (e.g. `"HOW_WE_WORK §11"`, `"§9"`, `"Spec §4.3"`).

**R30 (T13).** Folgeaufgaben are collected only in the `durchrechnen` that writes `ABSCHLUSS` (Spec §6.4 "nach dem Abschluss"). `IGNORIERT` for rejected Lage reasons is written once per new `lage_schluessel`, like `LAGE`.

**R31 (T9).** All `finanzen/*` tickets have `aktion="buchung"`. `gast_info.text` fills missing placeholders with `""` (`format_map` with a default dict), and `gast_info.ticket` always passes `wohnung` and `ausweich` names when known.

**R32 (T19).** `chaos` uses one Handwerker absender and one Gast absender throughout (a different Handwerker would make an extra WIDERSPR at equal rank). "Vorgang zu S04" in `haus` means the Vorgang with `fallart == "defekt"`. Step 3's `aufzeichnungen/verstehen/*.json` and `aufzeichnungen/lage/*.json` (Miniwelt) belong to T19's commit.

## Review Focus

1. **Nichts aus dem Paket im Repo.** Jede neue Datei daraufhin lesen. Erfundene Daten tragen `_hinweis`.
2. **Dasselbe Signal oder derselbe Klick kommt zweimal.** Erwartet: nichts Doppeltes, nur `EINGANG … (bereits verarbeitet)`.
3. **Ein Fakt kippt** (kaputt → heile → kaputt). Erwartet: neue Runde, neue Tickets `#2`, alte Tickets unberührt.
4. **Vergehen von Zeit allein ändert kein Ticket.** Zweimal `durchrechnen` ohne neues Signal: kein `GEÄNDERT`. Fristen hängen am Tagebuch-Eintrag.
5. **Finanzbuch und Lager nach jeder Kette:** jede Gegenbuchung hat ein Original, Lagerbestand = Anfang − Entnahmen + Rückbuchungen.
6. **Gemini kann die Hauptdemo nicht stoppen.** Szenario `dusche` läuft mit `KeineKI`.
7. **Der Weg steht im Tagebuch, die Tickets folgen ihm.** Kein Workflow legt ein Ticket an, das nicht zum Fakt `weg` passt. Ein Wegwechsel erzeugt nur `ZURÜCK`, `GEGENZUG`, `NEU`, nie einen Sonderfall im Code des Abgleichs.

---

### Task 0: Umzug ins Team-Repo

Spec: §11. Allein.

**Files:** Create `backend/docs/superpowers/specs/2026-11-28-ticket-pipeline-design.md`, `backend/docs/superpowers/plans/2026-11-28-ticket-pipeline.md`, `backend/.gitignore`.

- [ ] **Step 1:** Im lokalen Klon `/Users/jonaskalwa/AI Developing/Hackathons/Arbio Track/bbh-2026`: `git status` muss sauber sein. `git fetch`, dann `git switch -c backend` vom aktuellen Hauptbranch.
- [ ] **Step 2:** Spec und Plan aus `/Users/jonaskalwa/AI Developing/Hackathons/Arbio Track/ticket-pipeline/docs/superpowers/` nach `backend/docs/superpowers/` kopieren (nur diese zwei Dateien, **nicht** `reviews/`, nicht `.git`).
- [ ] **Step 3:** `backend/.gitignore` mit: `.env`, `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.DS_Store`, `*.egg-info/`, `privat/`.
- [ ] **Step 4:** Liegt im Team-Repo schon ein Ordner zur Pipeline außerhalb von `backend/`: nichts daran ändern, dem Koordinator melden.
- [ ] **Step 5: Commit** `docs(backend): Spezifikation und Bauplan der Ticket-Pipeline`. Nicht pushen.

---

### Task 1: Gerüst, Datentypen, Uhr, Protokoll

Spec: §2, §3.1, §9 (Zahlenschutz). Allein.

**Files:** Create `pyproject.toml`, `.env.example`, `pipeline/__init__.py`, `pipeline/einstellungen.py`, `pipeline/modell.py`, `pipeline/uhr.py`, `pipeline/protokoll.py`, `pipeline/ki.py`, `tests/__init__.py`, `tests/conftest.py`, `tests/test_grundlagen.py`.

**Interfaces:**

- **`pyproject.toml`:** Projekt `ticket-pipeline`, `requires-python = ">=3.12"`, Abhängigkeit `python-dotenv`, Extras `dev = ["pytest"]`, `ki = ["google-genai"]`. `[tool.pytest.ini_options] markers = ["paket: braucht das private Datenpaket"]`.
- **`.env.example`:** die Namen aus den Global Constraints, ohne Werte.
- **`einstellungen.py`:**
  - `REPO: Path` (der Ordner `backend/`), `MINIWELT = REPO / "beispieldaten" / "miniwelt"`, `TZ = ZoneInfo("Europe/Berlin")`
  - `@dataclass(frozen=True) class Einstellungen(pack_dir: Path | None, privat_dir: Path | None, gemini_key: str, gemini_modell: str, gemini_ausweich: str, freigabe_schwelle_eur: float = 300.0, beruhigung_min: int = 15, gemini_modus: str = "abspielen")`
  - `laden() -> Einstellungen`: liest `backend/.env` (falls vorhanden) und die Umgebung. Fehlende Pfade → `None`.
- **`modell.py`:** genau Vertrag V1. Dazu `ticket_id(vorgang_id: int, schluessel: str) -> str` (`"V3/handwerker/auftrag#1"`) und `tiefe(schluessel: str, soll: dict[str, SollTicket]) -> int` (Zahl der `eltern`-Schritte bis zur Wurzel).
- **`uhr.py`:** `class Uhr(start: datetime)` mit `jetzt() -> datetime` und `stellen(auf: datetime)` (wirft `ValueError`, wenn `auf` vor `jetzt()` liegt).
- **`protokoll.py`:**
  - `ARTEN: tuple[str, ...]` wie in den Global Constraints
  - `@dataclass(frozen=True) class Zeile(nr: int, zeit: datetime, art: str, text: str, vorgang_id: int | None)`
  - `class Protokoll(uhr)` mit `zeilen: list[Zeile]`, `schreiben(art, text, vorgang_id=None) -> Zeile` (unbekannte Art → `ValueError`; `nr` zählt ab 1), `seit(nr: int, vorgang_id: int | None = None) -> list[Zeile]` (Zeilen mit `zeile.nr > nr`), `als_text(zeile) -> str`
  - `zahlenschutz(text: str) -> str`: `re.sub(r"(?<![\w-])\d{4,8}#?(?!\w)", "[geheim]", text)`
- **`ki.py`:**
  - `class KIFehler(Exception)`, `class AufzeichnungFehlt(Exception)`
  - `class KI(Protocol)`: `verstehen(self, signal: Signal, kontext: dict) -> Verstaendnis`, `lage(self, kontext: dict) -> Lagebeurteilung | None`
  - `class KeineKI`: `verstehen` gibt `Verstaendnis(klar=False)`, `lage` gibt `None`
  - `class FesteKI(verstaendnisse: dict[str, Verstaendnis] = {}, lagen: dict[str, Lagebeurteilung] = {})`: `verstehen` schlägt unter `signal.id` nach, `lage` unter `kontext["symptom"]`. Fehlt der Eintrag: wie `KeineKI`. Zählt Aufrufe in `aufrufe: list[str]`.
- **`tests/conftest.py`:** Vertrag V6 und die Konstanten `M1…N3`, `R1…R12` aus V4.

- [ ] **Step 1: Failing tests** in `tests/test_grundlagen.py`:
  - `test_zahlenschutz`: `zahlenschutz("Code 4471# geht nicht, 3 Handtücher, 13:00 Uhr") == "Code [geheim] geht nicht, 3 Handtücher, 13:00 Uhr"`; `zahlenschutz("rsv-mini00000001") == "rsv-mini00000001"`.
  - `test_protokoll`: zwei Zeilen schreiben; `nr` ist 1 und 2; `seit(1)` hat eine Zeile; `als_text` einer Zeile um 09:05 mit Art `NEU` und Text `x` ist `"09:05  NEU       x"`; Art `QUATSCH` wirft `ValueError`.
  - `test_uhr_nicht_zurueck`.
  - `test_ticket_id_und_tiefe`: `ticket_id(3, "handwerker/auftrag#1") == "V3/handwerker/auftrag#1"`; bei Kette `a` ← `b` ← `c` ist `tiefe("c", soll) == 2`.
  - `test_soll_detail`: `SollTicket("x#1", "lager", "frage", "…", details=(("teil", "Mischbatterie"),)).detail("teil") == "Mischbatterie"`, `.detail("fehlt", "–") == "–"`.
  - `test_feste_ki`: unbekannte Signal-ID → `klar is False`; `aufrufe` hat einen Eintrag.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(grundlagen): Datentypen, Uhr, Protokoll, Einstellungen`.

---

### Task 2: Welt und Miniwelt

Spec: §3.3 (Haustechnik), §11. Gruppe A.

**Files:** Create `pipeline/welt.py`, `beispieldaten/miniwelt/{MINIWELT.md,properties.json,units.json,reservations.json,people.json,situations.json,emails.json}`, `tests/test_welt.py`.

**Interfaces:**

- **Miniwelt-Dateien** genau nach Vertrag V4, in der Form des Pakets:
  - `properties.json`: Liste mit `resourceId, layer (city|property|building), pmsId, parent, city, profile.name, profile.fees`. Städte: `8001` Südstadt, `8002` Nordstadt. Anlagen: `8001.8101` Musterhof, `8001.8102` Bahnblick, `8002.8103` Lindenweg. Häuser: `8001.8101.8201`, `8001.8102.8202`, `8002.8103.8203` (Vorderhaus), `8002.8103.8204` (Hinterhaus).
  - `units.json`: `resourceId, pmsId (Haus + ".83xx"), parent, maxOccupancy, maxPetsAllowed, maxInfantsAllowed, profile{name, floor, beds[], technical{heating, boiler}}, equipmentAndAmenities[{name, status}]`.
  - `reservations.json`: `resourceId, unitResourceId, lifecycleState, arrivalDate, departureDate, guest{fullName, preferredLanguage, composition{adults, children, infants, pets}}, pricing{nightlyRate}, operationalData{guestNotes}`.
  - `people.json`: `type, name, description, attributes{city, availability}`.
  - `situations.json`: `id, refs{unitResourceIds, reservationResourceIds}, whatCanStillHappen[{at, kind, by, text}]`. Für `S04` zwei erfundene Ereignisse: `{"at": "2026-11-28T10:40:00+01:00", "kind": "guest_message", "by": "guest", "text": "Die Dusche ist eiskalt und die Heizung auch."}` und ein zweites nach Wahl.
  - `emails.json`: eine Mail `{"id": "mail-mini-0001", "receivedAt": "2026-11-27T18:00:00+01:00", "from": {"name": "Hausverwaltung Beispiel"}, "subject": "Wartung Heizung Vorderhaus", "body": "Am Samstag wird im Vorderhaus Lindenweg die Heizungspumpe getauscht. Von 8 bis 16 Uhr gibt es dort keine Heizung und kein Warmwasser."}`.
  - `MINIWELT.md`: ein Satz: alles erfunden, nur die Form folgt dem Datenpaket.
- **`pipeline/welt.py`:**
  - `class Welt(ordner: Path)`; fehlende Dateien (`emails.json`, `situations.json`) → leere Listen.
  - `ist_paket: bool` (False, wenn `ordner / "MINIWELT.md"` existiert), `kennung: str` (erste 12 Zeichen von sha256 der sortierten Wohnungs-IDs)
  - `wohnungen: dict[str, Wohnung]`, `reservierungen: list[Reservierung]`, `personen: list[dict]`, `mails: list[dict]`
  - `wohnung(id) -> Wohnung`, `reservierung(id) -> Reservierung` (beide `KeyError` bei unbekannt)
  - `im_haus(haus: str) -> list[str]`, `in_anlage(anlage: str) -> list[str]`, `in_stadt(stadt: str) -> list[str]`, jeweils nach ID sortiert
  - `aufloesen(kennung: str, art: Literal["wohnung", "reservierung"]) -> str`: `"S14"` → erste ID aus `refs` der Situation; alles andere unverändert zurück
  - `ereignis(situation: str, index: int) -> dict` (aus `whatCanStillHappen`)
  - `team(abteilung: str, stadt: str) -> dict | None`: `gaestekommunikation` → `guest_comm_de_at`, `gaesteservice` → `guest_experience`, `zentrale_planung` → `central_ops`, `finanzen` → `finops`, `objektbetreuung` → Team, dessen Name mit `property_management` beginnt und dessen `attributes.city == stadt`
  - `handwerker(stadt) -> dict | None`: erster Eintrag mit `type == "Technician"` und passender Stadt. `reinigung(stadt) -> dict | None`: erstes Team, dessen `description` mit „Cleaning partner“ beginnt und dessen Stadt passt.
  - `nachtpreis(wohnung_id) -> float | None`: der `nachtpreis` der aktiven Reservierung mit der spätesten Anreise in dieser Wohnung, die einen hat. `reinigungspreis(wohnung_id) -> float`: Betrag der Gebühr mit Namen „Cleaning fee“ an der Anlage, sonst `0.0`.
  - `eigene_technik(wohnung_id, symptom) -> bool | None`: `keine_heizung` und `therme_stoerung` lesen `heizung`, `kein_warmwasser` liest `warmwasser`, sonst `None`. Text leer → `None`. Enthält der Text (klein geschrieben) `central`, `building` oder `district` → `False`. Enthält er `own`, `gas boiler`, `gastherme`, `electric`, `ac ` oder `night storage` → `True`. Sonst `None`. `central` gewinnt vor `gas boiler`.
  - `Wohnung.betten` = Länge von `profile.beds`; `Wohnung.stadt` = `city` der Stadt-Ebene; `Wohnung.anlage` = `parent` des Hauses.

- [ ] **Step 1: Failing tests** in `tests/test_welt.py` (Miniwelt):
  - `test_anzahl`: 7 Wohnungen, 12 Reservierungen; `welt.ist_paket is False`.
  - `test_ebenen`: `welt.wohnung(M1).haus == "8001.8101.8201"`, `.anlage == "8001.8101"`, `.stadt == "Südstadt"`; `welt.im_haus("8001.8101.8201") == [M1, M2, M3]`; `welt.in_stadt("Südstadt") == [M1, M2, M3, M4]`.
  - `test_wohnung_felder`: M2 hat `plaetze == 4`, `betten == 2`, `haustiere_max == 1`, `"Baby cot" in ausstattung`.
  - `test_reservierung`: R1 hat `erwachsene == 2`, `babys == 1`, `sprache == "it"`, `aktiv is True`, `nachtpreis == 120`; R11 `aktiv is False`.
  - `test_preise`: `welt.nachtpreis(M2) == 150`; `welt.reinigungspreis(M1) == 70`; `welt.reinigungspreis(N1) == 0`.
  - `test_aufloesen`: `welt.aufloesen("S14", "wohnung") == M1`; `welt.aufloesen("S14", "reservierung") == R1`; `welt.aufloesen(M3, "wohnung") == M3`.
  - `test_teams`: `welt.team("objektbetreuung", "Südstadt")["name"] == "property_management_at"`; `welt.handwerker("Südstadt")["name"] == "Installateur Muster"`; `welt.reinigung("Nordstadt")["name"] == "Putzteam Nord"`.
  - `test_eigene_technik`: `(N1, "kein_warmwasser")` → `False`; `(N3, "keine_heizung")` → `True`; `(M1, "kein_warmwasser")` → `None`; `(M1, "keine_heizung")` → `False`; `(M3, "keine_heizung")` → `True`.
  - `test_paket_laedt` (`@pytest.mark.paket`): `Welt(pack_dir / "data")` lädt, `ist_paket is True`, `aufloesen("S14", "wohnung")` beginnt mit `"unt-"`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(welt): Miniwelt und Datenleser`.

---

### Task 3: Tagebuch und Stand

Spec: §3.4 (alle Mechanismen und Rang). Gruppe A.

**Files:** Create `pipeline/tagebuch.py`, `tests/test_tagebuch.py`.

**Interfaces:**

- `RANG: dict[str, dict[str, int]]`:
  - `defekt`: handwerker 4, objektbetreuung 3, reinigung 2, scan 2, gast 1
  - `gebaeude_behoben`: hausverwaltung 4, handwerker 3, objektbetreuung 2, gast 1
  - `teil_im_lager`: lager 3, handwerker 2
  - `kosten_eur`: lieferant 3, handwerker 2
  - Rollen `mensch`, `system`, `gemini` haben immer Rang 9. Nicht genannte Rollen: Rang 1.
- `ALARM = {"defekt": "ja", "gefahr": "ja"}`
- `NUR_VON = {"umzug_zustimmung": {"gast"}, "eigentuemer_zustimmung": {"objektbetreuung", "mensch"}}`
- `IMMER_GUELTIG = {"frist_abgelaufen", "erledigt", "antwort", "lage", "lage_schluessel", "sonderweg", "gast_unbekannt", "bezugsfertig"}`
- `@dataclass class Ergebnis(art: str, text: str)` mit `art` aus `uebernommen korrektur widerspruch ohne_wirkung ignoriert neue_runde`
- **`eintragen(v: Vorgang, m: Meldung, signal: Signal, gueltig: set[str] | None = None) -> Ergebnis`**
  1. `ignoriert` (nichts wird angehängt), wenn `gueltig` gesetzt ist und `m.fakt` weder darin noch in `IMMER_GUELTIG` liegt, oder wenn `NUR_VON` die Rolle ausschließt. `text` nennt den Grund.
  2. Eintrag anhängen: `nr = len(tagebuch) + 1`, `gemeldet_um = signal.zeit`, `gilt_ab = m.gilt_ab or signal.zeit`.
  3. `stand_berechnen` aufrufen, `v.stand`, `v.geltend`, `v.widersprueche`, `v.seit` setzen.
  4. `neue_runde`, wenn `m.fakt == "defekt"`, der Stand vorher `nein` war und jetzt `ja` ist: `v.runde += 1`, `v.status = "offen"`.
  5. Sonst: `korrektur`, wenn der neue Eintrag gilt und einen Eintrag desselben Absenders mit anderem Wert ersetzt; `uebernommen`, wenn er gilt oder den geltenden Wert bestätigt; `widerspruch`, wenn er in `v.widersprueche` als abgelehnt steht; sonst `ohne_wirkung`.
- **`stand_berechnen(tagebuch) -> tuple[dict, dict, list, dict]`** (Stand, geltende Einträge, Widersprüche, `seit`). `seit[schluessel]` ist `gemeldet_um` des Eintrags, mit dem der jetzige Wert zuletzt **begonnen** hat; eine Bestätigung desselben Werts ändert `seit` nicht. Je `(fakt, bezug)` die Einträge nach `(gemeldet_um, nr)` ordnen und der Reihe nach anwenden; `aktuell` ist der bisher geltende Eintrag:
  1. kein `aktuell` → der Eintrag gilt
  2. gleicher Wert → bei höherem Rang gilt der Eintrag (die Bestätigung durch die höhere Quelle übernimmt den Stand, Spec §6.2), sonst bleibt `aktuell`
  3. gleiche Rolle und gleicher Absender → der Eintrag gilt (Korrektur)
  4. `ALARM[fakt] == wert` → der Eintrag gilt
  5. Fakt nicht in `RANG` → der Eintrag gilt
  6. höherer Rang → der Eintrag gilt
  7. gleicher Rang → `aktuell` bleibt, Widerspruch `(aktuell, eintrag)`
  8. niedrigerer Rang → `aktuell` bleibt

  Ein Widerspruch verschwindet aus der Liste, sobald ein späterer Eintrag für denselben Schlüssel gilt.

- [ ] **Step 1: Failing tests** (Vorgang von Hand: `Vorgang(1, "defekt", "dusche_defekt", ["W"], "H", t("2026-12-03T09:00"))`; Hilfsfunktion `melde(v, fakt, wert, rolle, absender, zeit, bezug="W", gilt_ab=None)`):
  - `test_gilt_ab_aendert_reihenfolge_nicht`: 10:40 Lager A `teil_im_lager=nein` (Bezug `Mischbatterie`); 11:05 Lager A `=ja` mit `gilt_ab` 02.12. 12:00. Ergebnis `korrektur`, `v.wert("teil_im_lager", "Mischbatterie") == "ja"`, `v.geltend[...].gilt_ab` ist der 02.12.
  - `test_aussagezeit_statt_ankunft`: zuerst wird die Meldung von 10:30 (`ja`, Handwerker X) eingetragen, danach die von 10:10 (`nein`, Handwerker X). Stand `ja`.
  - `test_melden_darf_jeder`: Handwerker `defekt=nein` um 12:00, Gast `defekt=ja` um 15:00. Stand `ja`, Ergebnis `neue_runde`, `v.runde == 2`.
  - `test_entwarnen_nach_rang`: Handwerker `defekt=ja` um 10:00, Gast `defekt=nein` um 10:30. Stand `ja`, Ergebnis `ohne_wirkung`, Tagebuch hat 2 Einträge.
  - `test_gast_korrigiert_sich`: Gast `ja` 09:00, derselbe Gast `nein` 09:20. Stand `nein`, Ergebnis `korrektur`.
  - `test_gleicher_rang_kein_kippen`: Lager A `ja` 11:00, Lager B `nein` 11:10. Stand `ja`, Ergebnis `widerspruch`, `len(v.widersprueche) == 1`.
  - `test_wiedereroeffnet`: `v.status = "erledigt"`, Stand `defekt=nein` (Handwerker), dann Gast `ja`. `v.status == "offen"`, `v.runde == 2`.
  - `test_ignoriert`: `gueltig={"defekt"}`, Meldung `wetter=schlecht` → `ignoriert`, Tagebuch leer. `umzug_zustimmung=ja` von Rolle `handwerker` → `ignoriert`.
  - `test_bestaetigung_uebernimmt`: Gast `defekt=ja` 09:00, Handwerker `defekt=ja` 10:00, Gast `defekt=nein` 10:30. Stand `ja`, letztes Ergebnis `ohne_wirkung`; `v.geltend[("defekt", "W")].rolle == "handwerker"`; `v.seit[("defekt", "W")] == t("2026-12-03T09:00")`.
  - `test_bezug_trennt`: `defekt=ja` Bezug `W1` und `defekt=nein` Bezug `W2` stehen nebeneinander im Stand.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(tagebuch): Stand aus Aussagezeit, Rang nur beim Entwarnen, Runden`.

---

### Task 4: Bücher (Kalender, Finanzbuch, Lager)

Spec: §7. Gruppe A.

**Files:** Create `pipeline/kalender.py`, `pipeline/finanzbuch.py`, `pipeline/lager.py`, `beispieldaten/preise.json`, `beispieldaten/lager.json`, `tests/test_buecher.py`.

**Interfaces:**

- **`kalender.py`:** `class Kalender(reservierungen: list[Reservierung])` arbeitet auf Kopien. Nur aktive Reservierungen zählen. Eine Belegung überlappt `[von, bis)`, wenn `anreise < bis and abreise > von`.
  - `belegung(wohnung_id, von: date, bis: date, ausser_vorgang: int | None = None) -> str | None`: `None`, wenn frei. Sonst der Grund des frühesten Hindernisses: `f"belegt bis {abreise:%d.%m.}"`, wenn es am `von`-Tag schon läuft, sonst `f"belegt ab {anreise:%d.%m.}"`; bei einem Hold `f"Hold V{vorgang_id}"`.
  - `frei(wohnung_id, von, bis, ausser_vorgang=None) -> bool`
  - `reservierung(res_id) -> Reservierung` (der aktuelle Stand im Kalender, nach Umbuchen oder Verkürzen; alle anderen Module lesen Reservierungen hier, nicht aus der Welt)
  - `reservierung_am(wohnung_id, tag: date) -> Reservierung | None` (`anreise <= tag < abreise`)
  - `naechste_anreise(wohnung_id, ab: date) -> date | None` (kleinste `anreise >= ab`)
  - `buchen(wohnung_id, von, bis, res_id: str | None = None) -> str` (ohne ID: `"NEU-1"`, `"NEU-2"` …), `stornieren(res_id) -> None`
  - `hold(wohnung_id, von, bis, vorgang_id) -> str` (`"H1"` …), `hold_aufheben(hold_id) -> None`
  - `umbuchen(res_id, neue_wohnung) -> str` (gibt die alte Wohnung zurück), `wohnung_von(res_id) -> str`
  - `verkuerzen(res_id, neue_abreise: date) -> date` (gibt die alte Abreise zurück; spätere Abreise als bisher → `ValueError`)
  - `sperren(wohnung_id, von, bis, vorgang_id) -> str` (`"SP1"` …; zählt wie eine Belegung mit Grund `f"gesperrt (V{vorgang_id})"`), `entsperren(sperre_id) -> None`
- **`finanzbuch.py`:**
  - `@dataclass(frozen=True) class Buchung(id: str, vorgang_id: int, ticket_id: str, art: str, betrag: float, bezug: str | None, zeit: datetime, grund: str)`; `id` ist `"B1"`, `"B2"` …
  - `class Finanzbuch`: `buchen(vorgang_id, ticket_id, art, betrag, zeit, grund, bezug=None) -> Buchung` (Arten `obligo ausgabe verrechnung gutschrift`; `gutschrift` verlangt `bezug` auf eine vorhandene Buchung und einen negativen Betrag, sonst `ValueError`), `stornieren(buchung_id, zeit, grund) -> Buchung` (neue Buchung, Art `storno`, Betrag negiert, `bezug` = Original; zweites Storno derselben Buchung → `ValueError`), `zugesagt(vorgang_id) -> float` (Obligo samt deren Stornos), `gebucht(vorgang_id) -> float` (alles andere samt deren Stornos), `ohne_original() -> list[Buchung]`, `alle() -> list[Buchung]`
  - Es gibt keine Methode zum Löschen.
- **`lager.py`:** `class Lager(bestand: dict[str, int])`: `bestand(teil) -> int`, `entnehmen(teil, menge, ticket_id, zeit) -> str` (`"L1"` …; `ValueError` bei Fehlbestand), `rueckbuchen(bewegung_id, zeit) -> str`, `bewegungen() -> list[dict]`. `laden(datei: Path) -> Lager` ignoriert Schlüssel, die mit `_` beginnen.
- **Dateien** nach Vertrag V5.

- [ ] **Step 1: Failing tests** (Reservierungen von Hand: Wohnung `A` belegt 05.12.–08.12., Wohnung `B` belegt 01.12.–04.12.):
  - `test_frei_und_grund`: `belegung("A", 3.12., 6.12.) == "belegt ab 05.12."`; `belegung("B", 3.12., 6.12.) == "belegt bis 04.12."`; `belegung("A", 3.12., 5.12.) is None` (Wechsel am selben Tag zählt nicht).
  - `test_storno_gibt_frei`, `test_inaktive_zaehlen_nicht`.
  - `test_hold`: `hold("A", 3.12., 5.12., 7)` → `belegung(...) == "Hold V7"`; mit `ausser_vorgang=7` → `None`; nach `hold_aufheben` → `None`.
  - `test_umbuchen`: Reservierung von `B` nach `A`; `wohnung_von` liefert `A`; Rückgabewert ist `"B"`.
  - `test_verkuerzen_und_sperre`: Reservierung in `A` 05.–08.12. auf 06.12. verkürzen → Rückgabe `date(2026,12,8)`, `belegung("A", 6.12., 8.12.) is None`; `sperren("A", 6.12., 8.12., 3)` → `belegung(...) == "gesperrt (V3)"`; nach `entsperren` frei.
  - `test_naechste_anreise`: `naechste_anreise("A", 3.12.) == date(2026, 12, 5)`; `naechste_anreise("A", 9.12.) is None`.
  - `test_storno_statt_loeschen`: `ausgabe` +95 buchen, stornieren. Zwei Buchungen, `gebucht(1) == 0`, die zweite hat `bezug == "B1"`, zweites Storno wirft.
  - `test_zwei_spalten`: `obligo` 180, `ausgabe` 95, `verrechnung` 95, `gutschrift` −95 mit Bezug auf die Ausgabe. `zugesagt(1) == 180`, `gebucht(1) == 95`, `ohne_original() == []`.
  - `test_gutschrift_braucht_bezug`: ohne Bezug `ValueError`.
  - `test_lager`: Bestand 2 → `entnehmen` → 1 → `rueckbuchen` → 2; Entnahme von 3 Stück wirft `ValueError`; `laden(beispieldaten/lager.json).bestand("Mischbatterie") == 2`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(buecher): Kalender, Finanzbuch mit zwei Spalten, Lager`.

---

### Task 5: Gemini-Probe (ein Aufruf)

Spec: §10, §14. Gruppe A. Der Aufruf braucht keine Rückfrage.

**Files:** Create `werkzeug/gemini_probe.py`.

**Interfaces:**

- `python werkzeug/gemini_probe.py` liest `GEMINI_API_KEY`, `GEMINI_MODELL`, `GEMINI_AUSWEICH` aus `.env` (über `pipeline.einstellungen.laden`) und macht **genau einen** Aufruf:
  - `client = genai.Client(api_key=…, http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=2, initial_delay=2.0, max_delay=10.0)))`
  - `config = types.GenerateContentConfig(system_instruction="Antworte nur mit JSON.", response_mime_type="application/json", response_json_schema={"type": "object", "additionalProperties": False, "required": ["ok", "wort"], "properties": {"ok": {"type": "boolean"}, "wort": {"type": "string", "enum": ["dusche", "heizung"]}}}, thinking_config=types.ThinkingConfig(thinking_level="LOW"), max_output_tokens=2000)`
  - `contents="Die Dusche ist kaputt. Setze ok auf true und wähle das passende Wort."`
  - Ausgabe: Modell, `finish_reason`, geparste Antwort, Eingabe- und Ausgabe-Tokens (inklusive `thoughts_token_count`).
  - Schlägt der Aufruf mit einem Fehler zu `thinking_level` fehl: **ein** zweiter Aufruf ohne `thinking_config`. Schlägt er wegen der Modell-ID fehl: **ein** zweiter Aufruf mit `GEMINI_AUSWEICH`. Nie mehr als zwei Aufrufe insgesamt.
  - Der Schlüssel wird nie ausgegeben.
- Mit `--trocken` macht das Skript keinen Aufruf und druckt nur, welches Modell es nehmen würde und ob ein Schlüssel gesetzt ist (`ja`/`nein`).

- [ ] **Step 1:** Skript schreiben. `uv pip install -e ".[dev,ki]"`. `python werkzeug/gemini_probe.py --trocken` läuft.
- [ ] **Step 2:** einmal ohne `--trocken` ausführen.
- [ ] **Step 3:** Dem Koordinator berichten: welches Modell geantwortet hat, ob `thinking_level="LOW"` und `response_json_schema` angenommen wurden, Token-Zahlen. Diese Werte benutzt Task 16.
- [ ] **Step 4: Commit** `chore(werkzeug): Gemini-Probe`.

---

### Task 6: Dringlichkeit und Ausweich-Prüfung

Spec: §4 (ganz). Gruppe B. Braucht Task 2 und 4.

**Files:** Create `pipeline/dringlichkeit.py`, `tests/test_dringlichkeit.py`.

**Interfaces:**

- `STUFEN = ("dringend", "hoch", "mittel", "niedrig")`, `strenger(a: str, b: str) -> str`
- `GRUNDFUNKTION = {"dusche_defekt", "kein_warmwasser", "keine_heizung", "kein_strom", "kein_wc", "kein_zugang", "therme_stoerung"}`, `GEFAHR_SYMPTOME = {"gasgeruch", "wasserschaden"}`
- **`ausweich_suchen(welt, kalender, res: Reservierung, heute: date, vorgang_id: int, gesperrt: dict[str, str], ungeeignet: frozenset[str] = frozenset()) -> tuple[str | None, list[tuple[str, str]]]`**
  - Kandidaten in dieser Reihenfolge, ohne die eigene Wohnung und ohne Doppelte: `welt.im_haus`, `welt.in_anlage`, `welt.in_stadt`.
  - Je Kandidat der erste zutreffende Grund: `gesperrt[wohnung]` · `"ungeeignet laut Lagebeurteilung"` · `f"zu klein ({plaetze} < {personen})"` mit `personen = erwachsene + kinder` · `"zu wenige Betten"` (weniger als die jetzige Wohnung) · `"Baby nicht erlaubt"` · `"Haustier nicht erlaubt"` · der Grund aus `kalender.belegung(wohnung, heute, res.abreise, ausser_vorgang=vorgang_id)`.
  - Trifft keiner zu: Grund `f"frei bis {res.abreise:%d.%m.}"`, diese Wohnung ist der Ausweich, die Suche endet. `geprueft` enthält alle bis dahin geprüften Wohnungen in Reihenfolge.
- **`berechnen(v: Vorgang, welt, kalender, jetzt: datetime, gesperrt: dict[str, str], ungeeignet: frozenset[str] = frozenset()) -> Dringlichkeit`**. `w = v.wohnung_ids[0]`, `heute = jetzt.date()`, `res = kalender.reservierung_am(w, heute)`; gilt `v.wert("umgezogen", res.id) == "ja"` oder ist `v.wert("gast_selbsthilfe", res.id)` gesetzt (der Gast ist ausgezogen), dann ist `res = None`. Die erste passende Zeile:

  | # | Bedingung | reparatur | Text nach „weil: “ |
  |---|---|---|---|
  | 1 | `v.wert("gefahr", w) == "ja"` oder `v.symptom in GEFAHR_SYMPTOME` | dringend | `Gefahr gemeldet` |
  | 2 | `v.symptom not in GRUNDFUNKTION` | niedrig | `{symptom} ist keine Grundfunktion` |
  | 3 | `res is None` | mittel, wenn `naechste_anreise(w, heute)` höchstens 2 Tage entfernt, sonst niedrig | `Wohnung leer, nächste Anreise {TT.MM.}` bzw. `Wohnung leer` |
  | 4 | `float(v.wert("techniker_eta_h") or 99) <= 3` | hoch | `Techniker behebt in {eta} Std., Gast bleibt` |
  | 5 | kein Ausweich | dringend | `{symptom} ist Grundfunktion, kein Ausweich bis {abreise:%d.%m.}` |
  | 6 | `v.wert("umzug_zustimmung", ausweich) == "nein"` | hoch | `Gast hat den Umzug abgelehnt` |
  | 7 | `== "ja"` | niedrig | `Gast zieht um nach {Name}` |
  | 8 | Antwort fehlt und `v.wert("frist_abgelaufen", f"gaestekommunikation/angebot/{res.id}#{v.runde}") == "ja"` | hoch | `Gast antwortet nicht auf das Angebot` |
  | 9 | Antwort fehlt | mittel | `Ausweich frei, Antwort des Gastes fehlt` |

  - Die Ausweich-Suche läuft nur für die Zeilen 5–9. `umzug_anbieten` ist in den Zeilen 6–9 `True`, sonst `False`. `ausweich_id` ist in den Zeilen 1–5 `None`.
  - In jeder Zeile: `gast_da = res is not None`, `reservierung_id = res.id if res else None`.
  - `gast = "hoch"`, wenn `res` da ist und das Symptom eine Grundfunktion ist oder Gefahr gilt; sonst `"normal"`.
  - `grund = f"{reparatur}, weil: {text}"`, bei nicht leerem `geprueft` gefolgt von `" (geprüft: " + "; ".join(f"{welt.wohnung(w).name} {g}" …) + ")"`.
- **`frist_fuer(stufe: str, seit: datetime, naechste_anreise: date | None) -> datetime`**: dringend `seit + 15 min` · hoch `seit + 2 h` · mittel 18:00 am Tag von `seit` (liegt `seit` nach 18:00: 18:00 am Folgetag) · niedrig 12:00 am Tag der nächsten Anreise, ohne Anreise `seit + 24 h`.

- [ ] **Step 1: Failing tests** (Miniwelt, `Kalender(welt.reservierungen)`, `jetzt = t("2026-12-03T09:00")`, Vorgang auf `M1` mit Symptom `dusche_defekt` und Stand `defekt=ja`):
  - `test_ausweich_frei_antwort_fehlt`: `reparatur == "mittel"`, `gast == "hoch"`, `ausweich_id == M2`, `geprueft == [(M2, "frei bis 06.12.")]`, `umzug_anbieten is True`, `reservierung_id == R1`.
  - `test_zugestimmt_niedrig`: Stand `("umzug_zustimmung", M2) = "ja"` → `"niedrig"`, Grund enthält `"Gast zieht um nach Musterhof 2"`.
  - `test_abgelehnt_hoch`.
  - `test_kein_ausweich_dringend`: `gesperrt={M2: "eigener offener Vorgang V2"}` → `"dringend"`, `ausweich_id is None`, `geprueft == [(M2, "eigener offener Vorgang V2"), (M3, "belegt ab 05.12."), (M4, "belegt ab 04.12.")]`, `grund == "dringend, weil: dusche_defekt ist Grundfunktion, kein Ausweich bis 06.12. (geprüft: Musterhof 2 eigener offener Vorgang V2; Musterhof 3 belegt ab 05.12.; Bahnblick Studio belegt ab 04.12.)"`.
  - `test_zustimmung_haengt_an_der_wohnung`: Zustimmung für `M2` liegt vor, `M2` ist gesperrt → `"dringend"`.
  - `test_schweigen_hoch`: Stand `("frist_abgelaufen", f"gaestekommunikation/angebot/{R1}#1") = "ja"` → `"hoch"`.
  - `test_schneller_fix`: `techniker_eta_h = "2"` → `"hoch"`, `umzug_anbieten is False`, `ausweich_id is None`.
  - `test_fernseher_niedrig`: Symptom `geraet_defekt` → `"niedrig"`, `gast == "normal"`.
  - `test_gefahr`: `("gefahr", M1) = "ja"` → `"dringend"`; Symptom `wasserschaden` ohne Fakt → `"dringend"`.
  - `test_selbsthilfe_wohnung_leer`: Stand `("gast_selbsthilfe", R1) = "hotel"` → `gast_da is False`, `reservierung_id is None`, `reparatur == "niedrig"` (nächste Anreise 09.12.).
  - `test_leer`: Vorgang auf `M2` am 03.12. (keine Reservierung, Anreise 06.12.) mit Symptom `dusche_defekt` → `"niedrig"`; am 05.12. → `"mittel"`.
  - `test_haustier_und_groesse`: `ausweich_suchen` für `R3` (2 Erwachsene, 1 Kind, 1 Haustier in `M2`), `heute` 28.11.: `M1` → `"zu klein (2 < 3)"`, `M3` → `"Haustier nicht erlaubt"`.
  - `test_frist_fuer`: dringend ab 09:40 → 09:55; hoch → 11:40; mittel → 18:00; niedrig mit Anreise 09.12. → `t("2026-12-09T12:00")`; niedrig ohne Anreise → `seit + 24 h`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(dringlichkeit): zwei Dringlichkeiten, Ausweich-Prüfung mit Begründung`.

---

### Task 7: Zuständigkeit, Erreichbarkeit, Freigabe

Spec: §3.8. Gruppe B. Braucht Task 2.

**Files:** Create `pipeline/zustaendig.py`, `tests/test_zustaendig.py`.

**Interfaces:**

- **`zeiten(text: str) -> list[tuple[frozenset[int], time, time]]`** (Wochentag 0 = Montag). Erkennt diese Muster, auch mehrere in einem Text:
  - `<Tag> to <Tag> HH:MM to HH:MM` und `<Tag> HH:MM to HH:MM`, Tage `Mon Tue Wed Thu Fri Sat Sun`
  - `Every day HH:MM to HH:MM` und `HH:MM to HH:MM every day` (Groß/klein egal)
  - Alles andere wird überlesen. Nichts erkannt → leere Liste.
- **`erreichbar(person: dict | None, jetzt: datetime) -> bool`**: `None` oder leere Zeitenliste → `True` (unbekannt gilt als erreichbar). Sonst `True`, wenn `jetzt` in einem Zeitfenster liegt (Ende ausgeschlossen).
- **`hat_rufbereitschaft(person: dict | None) -> bool`**: `"on call"` im `availability`-Text.
- **`hat_notdienst(person: dict | None) -> bool`**: `"emergency"` im `availability`-Text (klein geschrieben). Ein Handwerker mit Notdienst gilt außerhalb seiner Zeiten als erreichbar, aber mit Zuschlag.
- **`braucht_freigabe(soll: SollTicket, schwelle: float) -> str | None`** gibt die Art zurück:
  - `aktion in {"erstattung", "entschaedigung", "hotel"}` → `"gast_geld"`
  - `soll.detail("freigabe") == "leitung"` → `"reparatur"`
  - `aktion in {"auftrag", "teilkauf"}` und (`betrag_offen` oder `(betrag_eur or 0) >= schwelle`) → `"reparatur"`
  - sonst `None`
- **`freigeber(art: str, stadt: str, welt, jetzt: datetime) -> str`**:
  - `reparatur`: `"objektbetreuung"`, wenn `erreichbar(welt.team("objektbetreuung", stadt), jetzt)`, sonst `"objektbetreuung (Rufbereitschaft)"`
  - `gast_geld`: `"gaesteservice"`, wenn erreichbar, sonst `"gaestekommunikation"`

- [ ] **Step 1: Failing tests** (Miniwelt):
  - `test_zeiten_muster`: `zeiten("Mon to Fri 07:30 to 16:30, Sat 08:00 to 12:00")` hat zwei Einträge; der erste `(frozenset({0,1,2,3,4}), time(7,30), time(16,30))`, der zweite `(frozenset({5}), time(8), time(12))`. `zeiten("Shifts 07:00 to 23:00 every day.")` → alle sieben Tage. `zeiten("Weekdays")` → `[]`.
  - `test_handwerker_samstag`: Installateur Muster ist erreichbar am Do 03.12. 09:40, am Sa 05.12. 11:00, nicht am Sa 05.12. 14:00, nicht am So 06.12. 10:00.
  - `test_notdienst`: `hat_notdienst(welt.handwerker("Nordstadt")) is True`; `hat_notdienst(welt.handwerker("Südstadt")) is False`.
  - `test_unbekannt_gilt_als_erreichbar`: `erreichbar(None, …) is True`; Person mit `availability = "Weekdays"` → `True`.
  - `test_freigeber_werktag`: `freigeber("reparatur", "Südstadt", welt, t("2026-12-03T10:00")) == "objektbetreuung"`; `freigeber("gast_geld", …) == "gaesteservice"`.
  - `test_freigeber_wochenende`: Sa 05.12. 14:00 → `"objektbetreuung (Rufbereitschaft)"` und `"gaestekommunikation"`.
  - `test_braucht_freigabe`: Auftrag 180 € → `None`; Auftrag 300 € → `"reparatur"`; Auftrag mit `betrag_offen=True` → `"reparatur"`; Auftrag 50 € mit Detail `("freigabe", "leitung")` → `"reparatur"`; `aktion="erstattung"` ohne Betrag → `"gast_geld"`; `aktion="buchung"` 500 € → `None`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(zustaendig): Erreichbarkeit aus den Daten, Freigabe nach Rolle`.

---

### Task 8: Außenwelt (Ausführen, Gegenzug, Ändern)

Spec: §7 (Tabelle). Vertrag V3. Gruppe B. Braucht Task 4.

**Files:** Create `pipeline/aussenwelt.py`, `tests/test_aussenwelt.py`.

**Interfaces:**

- `@dataclass class GegenzugErgebnis(ok: bool, text: str)`
- **`class Aussenwelt(kalender, finanzbuch, lager)`** mit `posteingang: dict[str, list[dict]]`, `gast_nachrichten: dict[str, list[dict]]`, `zustand: dict[str, str]` (Ticket-ID → `gekauft | vor_ort | verbaut`), `belege: dict[str, str]` (Ticket-ID → Beleg).
  - `ausfuehren(t: AbteilungsTicket, jetzt: datetime) -> str` gibt den Beleg zurück und merkt ihn in `belege`. Verhalten nach Vertrag V3:
    - Posteingang-Aktionen: `posteingang[t.soll.abteilung].append({"ticket": t.id, "art": t.soll.aktion, "text": t.soll.ergebnis, "an": t.soll.detail("an"), "zeit": jetzt})`, Beleg `f"PE-{n}"` (fortlaufend).
    - `nachricht`, `angebot`: `gast_nachrichten[res].append({"ticket": t.id, "text": …, "zeit": jetzt})`, Beleg `f"N-{n}"`.
    - `hold`: Beleg ist die Hold-ID. `umbuchung`: Beleg ist die alte Wohnung. `verkuerzen`: Beleg ist die alte Abreise als ISO-Datum. `sperre`: Beleg ist die Sperren-ID.
    - `buchung`: `finanzbuch.buchen(t.vorgang_id, t.id, buchungsart, t.soll.betrag_eur, jetzt, t.soll.ergebnis, bezug=…)`. Ist `bezug_ticket` gesetzt, ist `bezug` der Beleg des Tickets `f"V{t.vorgang_id}/{bezug_ticket}"`. Beleg ist die Buchungs-ID.
    - `lagerentnahme`: `lager.entnehmen(teil, 1, t.id, jetzt)`, Beleg ist die Bewegungs-ID.
    - Unbekannte Aktion → `ValueError`.
  - `gegenzug(t, jetzt) -> GegenzugErgebnis` nach Vertrag V3. Nicht möglich: `GegenzugErgebnis(False, "Handwerker ist schon vor Ort")`, `(False, "Teil schon gekauft")`, `(False, "Teil schon verbaut")`. Bei `buchung`: `finanzbuch.stornieren(beleg, jetzt, "Gegenbuchung: " + grund)`.
  - `aendern(t, alt: SollTicket, jetzt) -> str`: Posteingang-Aktionen bekommen einen Eintrag mit `"art": "aenderung"`. Bei `buchung` mit geändertem Betrag: Storno und neue Buchung, neuer Beleg. Bei `hold` mit geänderten Daten: aufheben und neu. Sonst nur `"ok"`.
  - `merken(ticket_id: str, zustand: str) -> None`

- [ ] **Step 1: Failing tests** (eigener `Kalender` mit einer Reservierung `R` in Wohnung `A`, `Finanzbuch()`, `Lager({"Mischbatterie": 2})`; Tickets von Hand als `AbteilungsTicket("V1/…", 1, SollTicket(…))`):
  - `test_auftrag_posteingang_und_rueckzug`: nach `ausfuehren` hat `posteingang["handwerker"]` einen Eintrag mit `art == "auftrag"`; nach `gegenzug` einen zweiten mit `art == "zurueckgezogen"`, `ok is True`.
  - `test_vor_ort_kein_gegenzug`: `merken(id, "vor_ort")` → `gegenzug(...).ok is False`.
  - `test_buchung_und_storno`: Buchung `obligo` 180 → `finanzbuch.zugesagt(1) == 180`; Gegenzug → `0`, zwei Buchungen.
  - `test_gutschrift_mit_bezug`: Ticket `finanzen/ausgabe/Mischbatterie#1` (+95) ausführen, dann Ticket `finanzen/gutschrift/Mischbatterie#1` (−95, Detail `bezug_ticket = "finanzen/ausgabe/Mischbatterie#1"`). `finanzbuch.gebucht(1) == 0`, die Gutschrift hat `bezug == "B1"`.
  - `test_teilkauf_gekauft`: `merken(id, "gekauft")` → Gegenzug nicht möglich, Text `"Teil schon gekauft"`.
  - `test_lagerentnahme`: Bestand 2 → 1; Gegenzug → 2; nach `merken(id, "verbaut")` nicht möglich.
  - `test_hold_und_umbuchung`: Hold ausführen → `kalender.belegung("B", …) == "Hold V1"`; Gegenzug → frei. Umbuchung `R` nach `B` → `wohnung_von("R") == "B"`; Gegenzug → `"A"`.
  - `test_verkuerzen_und_sperre`: `verkuerzen` von `R` auf den 04.12. → Beleg ist die alte Abreise; Gegenzug stellt sie wieder her. `sperre` → `kalender.belegung(...)` beginnt mit `"gesperrt"`; Gegenzug → frei.
  - `test_nachricht_beim_gast`: `gast_nachrichten["R"][0]["text"] == "Hallo"`; Gegenzug `ok is True` und erzeugt keine zweite Nachricht.
  - `test_aendern_betrag`: Buchung 180 → `aendern` mit Soll 300 → `zugesagt(1) == 300`, drei Buchungen.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(aussenwelt): Ausführen, Gegenzug, Ändern`.

---

### Task 9: Workflow „Defekt“, Gast-Information, „Sonstiges“

Spec: §3.6, §3.8 (Eigentümer, Notfall), §3.9, §6.1, §7 (Kette). Gruppe C. Braucht Task 2, 4, 6, 7.

**Files:** Create `pipeline/workflows/__init__.py`, `pipeline/workflows/kontext.py`, `pipeline/workflows/gast_info.py`, `pipeline/workflows/defekt.py`, `pipeline/workflows/sonstiges.py`, `pipeline/workflows/storno.py` (Platzhalter), `pipeline/workflows/selbsthilfe.py` (Platzhalter), `tests/test_workflow_defekt.py`.

**Interfaces:**

- **`kontext.py`:** `@dataclass class Kontext(welt, kalender, preise: dict[str, float], jetzt: datetime, vorgaenge: dict[int, Vorgang])`.
- **Platzhalter:** `storno.py` mit `tickets(v, k) -> list[SollTicket]`, `erledigt(v, k) -> set[str]`, `folgen(v, k) -> list`, `folgevorgaenge(v, k) -> list[dict]`; `selbsthilfe.py` mit `tickets(v, k)`, `rueckfrage(v, k)`, `erledigt(v, k)`, `folgeaufgaben(v, k) -> list[tuple[str, str, datetime | None]]`. Alle geben in diesem Task Leeres zurück. Task 18a und 18b füllen je ihre Datei.
- **Jedes Workflow-Modul** stellt bereit:
  - `QUELLE: str`, `FAKTEN: set[str]`
  - `soll(v, k) -> list[SollTicket]`
  - `erledigt(v, k) -> set[str]` (Schlüssel, die durch einen Fakt erledigt sind)
  - `meldet(v, schluessel: str, text: str) -> list[Meldung]` (was ein Klick „erledigt“ auf diesem Ticket nach oben meldet)
  - `folgen(v, k) -> list[tuple[int, Meldung]]` (Meldungen, die sich aus Ticket-Zuständen ergeben; `(vorgang_id, meldung)`)
  - `abgeschlossen(v, k) -> bool`
- **`workflows.fuer(fallart: str)`**: importiert `pipeline.workflows.<fallart>`; gibt es das Modul nicht, `sonstiges`.
- **`gast_info.py`:**
  - `VORLAGEN: dict[str, dict[str, str]]` (Code → Sprache `de`/`en` → Text, mit Platzhaltern `{wohnung}`, `{ausweich}`). Platzhalter auch `{dauer}`, `{tipp}`. Codes: `angebot`, `umzug_geplant`, `umzug_abgesagt`, `handwerker_kommt`, `wir_klaeren`, `behoben`, `haus_stoerung`, `extern_stoerung`, `ueberbrueckung`, `storno_angebot`, `storno_bestaetigt`, `rueckfrage`. Texte selbst schreiben, kurz, ohne Beträge.
  - `text(code, sprache, **werte) -> str`: andere Sprachen als `de` bekommen `en`.
  - `ticket(v, res: Reservierung, code: str, frist: datetime | None, **werte) -> SollTicket`: Schlüssel `f"gaestekommunikation/info/{res.id}/{code}#{v.runde}"`, `abteilung="gaestekommunikation"`, `aktion="nachricht"`, `endgueltig=True`, Details `("res", res.id), ("text", …)`.
- **`defekt.py`** leitet die Tickets aus dem Weg ab (Spec §4.2, Review Focus 7). Abkürzungen: `weg = v.wert("weg")` (der Kern setzt ihn vor dem Soll), `r = v.runde`, `w = v.wohnung_ids[0]`, `d = v.dringlichkeit`, `res = k.kalender.reservierung(d.reservierung_id)` falls gesetzt, `A = d.ausweich_id`, `ja = v.wert("umzug_zustimmung", A)` (ist `A` `None`, gilt `ja = None`), `stadt = k.welt.wohnung(w).stadt`, `seit(fakt, bezug) = v.seit[(fakt, bezug)]`. Das Soll in dieser Reihenfolge:

  0. `weg == "extern"` und `v.wert("defekt", w) != "nein"` → für `res` die Gast-Information: Code `haus_stoerung`, wenn `v.ursache` gesetzt ist, sonst `extern_stoerung` mit `dauer = v.wert("dauer_bis") or "noch offen"`. Bei `v.wert("ursache_extern")` in `hausverwaltung`, `eigentuemer`: zusätzlich `objektbetreuung/verfolgen#r` (`aktion="auftrag"`, Ergebnis „Beim Zuständigen nachfassen und die erwartete Dauer eintragen“). Ende.
  1. `v.wert("defekt", w) == "nein"` → `gast_info.ticket(…, "behoben")`, falls `res`, plus `selbsthilfe.tickets(v, k)`, plus `storno.tickets(v, k)`, wenn `weg` `storno` oder `entschaedigen` ist (zugesagtes Geld bleibt geschuldet, auch wenn repariert ist). Ende.
  2. **Umzug** (nur wenn `weg == "umzug"` und `A` gesetzt):
     - `ja != "nein"`: `zentrale_planung/hold#r` (`aktion="hold"`, Details `wohnung=A, von=<Tag der Defektmeldung, also seit("defekt", w).date()>, bis=res.abreise`).
     - `ja is None`: `gaestekommunikation/angebot/{res.id}#r` (`aktion="angebot"`, Frist `seit("defekt", w) + 30 min`, Details `res`, `text` aus Vorlage `angebot`). Ist `frist_abgelaufen` für diesen Schlüssel gesetzt: zusätzlich `gaestekommunikation/nachfassen/{res.id}#r` (`aktion="auftrag"`, Ergebnis „Gast anrufen und Antwort zum Umzug einholen“).
     - `ja == "ja"`: `reinigung/bezugscheck#r` (`aktion="auftrag"`, Details `an=<Name der Reinigung der Stadt>, wohnung=A`, Frist `seit("umzug_zustimmung", A) + 2 h`) und `zentrale_planung/umbuchung#r` (`aktion="umbuchung"`, `eltern="reinigung/bezugscheck#r"`, `startet="nach_erledigung"`, `endgueltig=True`, Details `res, nach=A`).
  3. **Sperren vor dem Auftrag.** Trifft eine zu, gibt es keinen Auftrag und keine Teile-Tickets, dafür das genannte Ticket und `gast_info` mit Code `wir_klaeren`:
     - `v.wert("zutritt", res.id) == "nein"` → `objektbetreuung/zutritt#r` (`aktion="frage"`)
     - Kosten über Limit (`float(kosten_eur) > float(eigentuemer_limit_eur)`), `eigentuemer_zustimmung != "ja"`, und **nicht** (`d.reparatur == "dringend"` und `eigentuemer_erreichbar == "nein"`) → `objektbetreuung/eigentuemer_anruf#r` (`aktion="frage"`, Ergebnis „Eigentümer anrufen: Zustimmung für Reparatur über {kosten} € einholen und Ergebnis eintragen“)
     - (Kein Sperr-Ticket mehr für „Handwerker nicht erreichbar“: Das ist der Weg `storno`, siehe 3a.)
  3a. `weg in {"storno", "entschaedigen"}` → zusätzlich `storno.tickets(v, k)`. Immer zusätzlich `selbsthilfe.rueckfrage(v, k)`.
  4. **Auftrag.** Ist `modell.wer(v.symptom) == "reinigung"`: statt des Handwerkers `reinigung/behebung#r` (`aktion="auftrag"`, Details `an=<Reinigung der Stadt>`, gleiche Frist, kein Betrag, kein Obligo, keine Teile-Tickets). Sonst `handwerker/auftrag#r` (`aktion="auftrag"`, Frist `frist_fuer(d.reparatur, v.stufe_seit, k.kalender.naechste_anreise(w, ab))` mit `ab = res.abreise`, ohne Gast `ab = v.stufe_seit.date()`, Details `an=<Name des Handwerkers>, symptom`). Betrag: `kosten_eur` falls gemeldet, sonst `preise["anfahrt"]`, plus `preise["zuschlag"]`, wenn `d.reparatur == "dringend"` und `v.stufe_seit` am Samstag, Sonntag oder zwischen 22 und 7 Uhr liegt. Im Notfall-Fall aus 3 (dringend, Eigentümer nicht erreichbar, Kosten über Limit): Detail `("freigabe", "leitung")` und zusätzlich `objektbetreuung/eigentuemer_info#r` (`aktion="auftrag"`, Ergebnis „Eigentümer nachträglich informieren“). Darunter `finanzen/obligo#r` (`aktion="buchung"`, `eltern="handwerker/auftrag#r"`, gleicher Betrag, Detail `buchungsart=obligo`).
  5. **Teil** `T = v.wert("teil_noetig")`, `p = preise[T]`, `lager = v.wert("teil_im_lager", T)`, `gekauft`, `verbaut` entsprechend:

     | Stand | Tickets |
     |---|---|
     | `lager is None` | `lager/anfrage/{T}#r` (`aktion="lageranfrage"`, Frist `seit("teil_noetig", "") + 20 min` bei dringend, sonst `+ 2 h`) |
     | `lager == "nein"`, oder `lager is None` mit abgelaufener Frist der Anfrage, oder `gekauft == "ja"` | `handwerker/teilkauf/{T}#r` (`aktion="teilkauf"`, `eltern` Auftrag, `teuer=True`, Betrag `p`, Detail `teil=T`) und `finanzen/ausgabe/{T}#r` (`eltern` Teilkauf, `buchungsart=ausgabe`, Betrag `p`) |
     | `lager == "ja"` und `verbaut != "ja"` | `lager/entnahme/{T}#r` (`aktion="lagerentnahme"`, `eltern` Auftrag, Detail `teil=T`) und `finanzen/verrechnung/{T}#r` (`eltern` Entnahme, `buchungsart=verrechnung`, Betrag `p`). Der Auftrag bekommt Detail `("teil", "aus Lager")`. |
     | zusätzlich `gekauft == "ja"` (und `lager == "ja"`, `verbaut != "ja"`) | `handwerker/rueckgabe/{T}#r` (`aktion="rueckgabe"`, `eltern` Teilkauf, Ergebnis „{T} an den Lieferanten zurückgeben, Beleg der Gutschrift melden“) und `finanzen/gutschrift/{T}#r` (`eltern` Rückgabe, `startet="nach_erledigung"`, `buchungsart=gutschrift`, Betrag `-p`, Detail `bezug_ticket=finanzen/ausgabe/{T}#r`). Der Teilkauf bekommt Detail `("hinweis", "geht zurück")`. |

  6. **Gast-Information** für `res` (falls vorhanden, kein offenes Angebot, und `weg` nicht `storno` oder `entschaedigen`): Code `umzug_geplant` bei `ja == "ja"`; sonst `ueberbrueckung` mit `tipp = v.wert("ueberbrueckung")`, wenn `weg == "reparatur_spaeter"` und der Fakt gesetzt ist; sonst `umzug_abgesagt`, wenn in `v.tickets` ein Schlüssel mit `gaestekommunikation/angebot/` und `#r` existiert; sonst `handwerker_kommt`. Frist `v.stufe_seit + 15 min`.

  - `erledigt(v, k)`: das Angebot, sobald `ja` nicht `None` ist · der Bezugscheck bei `v.wert("bezugsfertig", A) == "ja"` · die Lager-Anfrage, sobald `teil_im_lager` bekannt ist · der Teilkauf bei `verbaut == "ja"` · der Auftrag (bzw. `reinigung/behebung`), wenn der geltende `defekt`-Eintrag `nein` ist und von Rolle `handwerker`, `reinigung` oder `mensch` stammt · jede Frage, für die `v.wert("antwort", schluessel)` gesetzt ist · jeder Schlüssel mit `v.wert("erledigt", schluessel) == "ja"` · dazu `storno.erledigt(v, k)` und `selbsthilfe.erledigt(v, k)`.
  - Zusätzlich im Modul: `folgevorgaenge(v, k)` gibt `storno.folgevorgaenge(v, k)` zurück, `folgeaufgaben(v, k)` gibt `selbsthilfe.folgeaufgaben(v, k)` zurück; `folgen` hängt `storno.folgen(v, k)` an.
  - `meldet`: `handwerker/auftrag…` → `[Meldung("defekt", "nein", w)]` · Fragen → `[Meldung("antwort", text, schluessel)]` · alle anderen → `[]`. (Der Kern setzt zusätzlich immer `erledigt` für den Schlüssel.)
  - `folgen`: ist `zentrale_planung/umbuchung#r` erledigt und `umgezogen` für `res` nicht gesetzt → `[(v.id, Meldung("umgezogen", "ja", res.id))]`.
  - `abgeschlossen`: `v.wert("defekt", w) == "nein"`.
  - `FAKTEN`: alle Fakten aus Vertrag V2 außer `gebaeude_behoben`, `umfang_bestaetigt`.
- **`sonstiges.py`:** `soll` → ein Ticket `gaestekommunikation/frage#r` (`aktion="frage"`; bei `v.wert("gast_unbekannt") == "ja"` Ergebnis „Buchungsnummer oder Wohnung beim Absender erfragen“, sonst „Kein Workflow hinterlegt: bitte entscheiden“). `erledigt` wie bei Fragen. `abgeschlossen`: Antwort liegt vor. `FAKTEN = {"gast_unbekannt"}`.

- [ ] **Step 1: Failing tests** (Miniwelt, `Kalender`, Preise aus `beispieldaten/preise.json`; Hilfsfunktion `fall(stand: dict, d: Dringlichkeit, weg: str, stufe_seit=t("2026-12-03T09:00"))` baut Vorgang 1 auf `M1` mit Tagebuch-Einträgen um 09:00 (auch für `weg`), sodass `v.geltend` und `v.seit` gefüllt sind; wo unten kein Weg steht, gilt `reparatur_jetzt`; `schluessel(soll)` ist die Menge der Schlüssel):
  - `test_angebot_offen`: Weg `umzug`, `d` = mittel, Ausweich `M2`, `umzug_anbieten=True`. Schlüssel genau `{"zentrale_planung/hold#1", f"gaestekommunikation/angebot/{R1}#1", "handwerker/auftrag#1", "finanzen/obligo#1"}`. Hold-Details `wohnung == M2`, `bis == "2026-12-06"`. Angebot-Frist `t("2026-12-03T09:30")`. Auftrag: `betrag_eur == 180`, `frist == t("2026-12-03T18:00")`, Detail `an == "Installateur Muster"`. Obligo: `eltern == "handwerker/auftrag#1"`, `betrag_eur == 180`.
  - `test_zugestimmt`: Weg `umzug`, `d` = niedrig, Zustimmung `ja` um 09:10. Zusätzlich `reinigung/bezugscheck#1` (Detail `an == "Putzteam Süd"`), `zentrale_planung/umbuchung#1` (`startet == "nach_erledigung"`, `endgueltig is True`), `f"gaestekommunikation/info/{R1}/umzug_geplant#1"`; kein Angebot mehr. Auftrag-Frist `t("2026-12-09T12:00")`. `f"gaestekommunikation/angebot/{R1}#1" in erledigt(v, k)`.
  - `test_kein_ausweich_dringend`: `d` = dringend, `ausweich_id=None`, `umzug_anbieten=False`, `stufe_seit` 09:40, in `v.tickets` steht ein altes Angebot. Schlüssel genau `{"handwerker/auftrag#1", "finanzen/obligo#1", f"gaestekommunikation/info/{R1}/umzug_abgesagt#1"}`; Auftrag-Frist `t("2026-12-03T09:55")`, Betrag 180.
  - `test_zuschlag_am_wochenende`: wie zuvor, `stufe_seit` Sa 05.12. 11:00 (Handwerker erreichbar) → Betrag 300.
  - `test_schweigen_nachfassen`: Weg `umzug`, `frist_abgelaufen` für das Angebot → Schlüssel enthält `f"gaestekommunikation/nachfassen/{R1}#1"`.
  - `test_teil_anfrage`: `teil_noetig=Mischbatterie` um 10:20, dringend → `lager/anfrage/Mischbatterie#1` mit Frist 10:40; kein Teilkauf.
  - `test_teil_frist_abgelaufen_kauf`: dazu `frist_abgelaufen` für die Anfrage → `handwerker/teilkauf/Mischbatterie#1` (`teuer is True`, `betrag_eur == 95`, `eltern == "handwerker/auftrag#1"`) und `finanzen/ausgabe/Mischbatterie#1`.
  - `test_teil_im_lager_ohne_kauf`: `teil_im_lager=ja`, nichts gekauft → `lager/entnahme/Mischbatterie#1`, `finanzen/verrechnung/Mischbatterie#1` (95), kein Teilkauf; Auftrag-Detail `teil == "aus Lager"`.
  - `test_teil_gekauft_dann_im_lager`: `teil_gekauft=ja`, `teil_im_lager=ja` → Teilkauf (Detail `hinweis == "geht zurück"`), Ausgabe, Rückgabe (`eltern` Teilkauf), Gutschrift (`betrag_eur == -95`, `startet == "nach_erledigung"`, Detail `bezug_ticket == "finanzen/ausgabe/Mischbatterie#1"`), Entnahme, Verrechnung.
  - `test_teil_verbaut_keine_rueckabwicklung`: zusätzlich `teil_verbaut=ja` → Teilkauf und Ausgabe, keine Rückgabe, keine Entnahme; Teilkauf in `erledigt`.
  - `test_eigentuemer_anruf`: `kosten_eur=450`, `eigentuemer_limit_eur=300`, `d` = hoch → `objektbetreuung/eigentuemer_anruf#1`, kein Auftrag, Gast-Info `wir_klaeren`.
  - `test_notfall_ohne_eigentuemer`: wie zuvor, `d` = dringend, `eigentuemer_erreichbar=nein` → Auftrag mit Detail `freigabe == "leitung"` und `betrag_eur == 450`, dazu `objektbetreuung/eigentuemer_info#1`; kein `eigentuemer_anruf`.
  - `test_weg_storno_behaelt_den_auftrag`: Weg `storno`, `d` = dringend → Auftrag und Obligo vorhanden, keine Gast-Information (das Storno-Angebot kommt aus Task 18b).
  - `test_extern_anbieter`: Weg `extern`, Stand `ursache_extern=anbieter`, `dauer_bis=13 Uhr` → Schlüssel genau `{f"gaestekommunikation/info/{R1}/extern_stoerung#1"}`; der Text enthält `"13 Uhr"`.
  - `test_extern_hausverwaltung`: `ursache_extern=hausverwaltung` → zusätzlich `objektbetreuung/verfolgen#1`, kein Auftrag.
  - `test_reinigung_statt_handwerker`: Symptom `abfluss_verstopft`, Weg `reparatur_spaeter` → `reinigung/behebung#1` (Detail `an == "Putzteam Süd"`), kein `handwerker/auftrag#1`, kein Obligo.
  - `test_ueberbrueckung`: Symptom `geraet_defekt`, Weg `reparatur_spaeter`, Stand `ueberbrueckung=Waschsalon um die Ecke` → Gast-Information mit Code `ueberbrueckung`, Text enthält `"Waschsalon"`.
  - `test_weg_bestimmt_tickets`: gleicher Stand wie `test_angebot_offen`, aber Weg `reparatur_jetzt` → kein Hold, kein Angebot (Review Focus 7).
  - `test_behoben`: Stand `defekt=nein` (Rolle `handwerker`) → Schlüssel genau `{f"gaestekommunikation/info/{R1}/behoben#1"}`; `"handwerker/auftrag#1" in erledigt`; `abgeschlossen is True`.
  - `test_kind_eines_haus_vorgangs`: Weg `extern`, `v.ursache = 5` → nur `haus_stoerung`.
  - `test_runde_im_schluessel`: `v.runde = 2` → `"handwerker/auftrag#2"`.
  - `test_sonstiges`: ein Ticket `gaestekommunikation/frage#1`; nach `antwort` erledigt und abgeschlossen.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(workflows): Defekt mit Umzug, Teilekette, Eigentümer-Regel`.

---

### Task 9a: Wegwahl, Buchungskette, Kostenkarte

Spec: §4.2, §4.3. Review Focus 7. Gruppe C. Braucht Task 2, 4, 6, 7. Reine Funktionen, kein Zustand.

**Files:** Create `pipeline/wegwahl.py`, `tests/test_wegwahl.py`.

**Interfaces** (`k` ist ein Objekt mit `welt`, `kalender`, `preise`; `w = v.wohnung_ids[0]`):

- **`kette(v, d: Dringlichkeit, k) -> Kette`**: `gast_bis` = Abreise der Reservierung `d.reservierung_id`, sonst `None`. `ab = gast_bis or v.stufe_seit.date()`. `naechste_anreise = k.kalender.naechste_anreise(w, ab)`, `naechste_res` = ID der Reservierung an diesem Tag. `luecke_tage = (naechste_anreise - ab).days`. `reparatur_fruehestens` aus dem Fakt (ISO-Datum). `gefaehrdet`, wenn beides gesetzt ist und `reparatur_fruehestens >= naechste_anreise - 1 Tag`.
- **`waehlen(v, d, k) -> Weg`**. Stammt der geltende Eintrag `weg` von Rolle `mensch`, gilt dessen Name (Grund „von einem Menschen entschieden“). Sonst die erste passende Zeile:

  | # | Bedingung | Weg | Grund | Entscheider |
  |---|---|---|---|---|
  | 1 | `v.ursache` gesetzt oder `v.wert("ursache_extern")` gesetzt | `extern` | `Ursache liegt bei: Haus-Vorgang V{n}` bzw. `… bei: {wert}` | objektbetreuung |
  | 2 | im Stand gibt es einen Schlüssel `("gast_selbsthilfe", <res>)` | `entschaedigen` | `Gast hat sich selbst geholfen ({wert})` | gaesteservice |
  | 3 | `d.umzug_anbieten` und `d.ausweich_id` | `umzug` | `gleichwertige Wohnung frei: {Name}` | zentrale_planung |
  | 4 | Symptom keine Grundfunktion und keine Gefahr, oder `not d.gast_da` | `reparatur_spaeter` | `in der nächsten Lücke, spätestens vor der Anreise am {TT.MM.}` bzw. `… bei Gelegenheit` | objektbetreuung |
  | 5 | `d.reparatur == "dringend"`, `d.ausweich_id is None`, und nicht rechtzeitig: `reparatur_fruehestens` liegt nach `v.stufe_seit.date()`, oder der Handwerker der Stadt ist zu `v.stufe_seit` weder erreichbar noch mit Notdienst | `storno` | `kein Ausweich, Reparatur frühestens {TT.MM.}` bzw. `kein Ausweich, Handwerker nicht erreichbar` | gaesteservice |
  | 6 | sonst | `reparatur_jetzt` | `kein Ausweich, Reparatur heute möglich` bzw. bei `techniker_eta_h`: `Behebung in {eta} Std., Gast bleibt` | objektbetreuung |

  `wer = modell.wer(v.symptom)`. `kosten` nach Weg:
  - `umzug`: `(f"Hold blockiert {Name des Ausweichs}: {n} Nächte", n * (k.welt.nachtpreis(A) or 0))` mit `n = (res.abreise - v.seit[("defekt", w)].date()).days`, und `("2 Reinigungen", 2 * k.welt.reinigungspreis(w))`
  - `reparatur_jetzt`, `reparatur_spaeter`: bei `wer == "handwerker"` `("Anfahrt", preise["anfahrt"])`, dazu `("Zuschlag", preise["zuschlag"])`, wenn dringend und `v.stufe_seit` am Wochenende oder zwischen 22 und 7 Uhr liegt; bei `reinigung` leer
  - `storno`: `(f"Erstattung Restnächte: {n}", n * (res.nachtpreis or 0))` mit `n = (res.abreise - v.stufe_seit.date()).days`
  - `entschaedigen`: `("Auslage des Gastes", float(auslage_eur))`, falls gemeldet
  - `extern`: leer
- **`karte(v, d, k) -> list[Weg]`**: der gewählte Weg zuerst. Danach, soweit möglich und nicht schon gewählt, mit eigenen Kosten und dem Grund `"möglich"`: `umzug` (wenn `d.ausweich_id`), `reparatur_jetzt` (wenn `wer == "handwerker"` und der gewählte Weg nicht `extern` ist), `storno` (wenn `d.gast_da` und das Symptom eine Grundfunktion ist).

- [ ] **Step 1: Failing tests** (Miniwelt, `Kalender`, Preise; Vorgang 1 auf `M1`, `dusche_defekt`, Stand `defekt=ja` seit 03.12. 09:00, `stufe_seit` 09:00; `d` jeweils von Hand):
  - `test_umzug`: `d` mit Ausweich `M2`, `umzug_anbieten=True` → `name == "umzug"`, `entscheider == "zentrale_planung"`, `kosten == (("Hold blockiert Musterhof 2: 3 Nächte", 450.0), ("2 Reinigungen", 140.0))`.
  - `test_reparatur_jetzt`: dringend, kein Ausweich → `"reparatur_jetzt"`, `kosten == (("Anfahrt", 180.0),)`, `entscheider == "objektbetreuung"`, `wer == "handwerker"`.
  - `test_storno_weil_teil_spaet`: dazu `reparatur_fruehestens=2026-12-08` → `"storno"`, `kosten == (("Erstattung Restnächte: 3", 360.0),)`, `entscheider == "gaesteservice"`.
  - `test_storno_weil_niemand_erreichbar`: `stufe_seit` Sa 05.12. 14:00 → `"storno"`, `kosten == (("Erstattung Restnächte: 1", 120.0),)`.
  - `test_notdienst_ist_erreichbar`: Vorgang auf `N3` (Reservierung R10), `stufe_seit` Sa 28.11. 10:00, dringend, kein Ausweich → `"reparatur_jetzt"`, `kosten == (("Anfahrt", 180.0), ("Zuschlag", 120.0))`.
  - `test_extern`: `ursache_extern=anbieter` → `"extern"`, `kosten == ()`; `v.ursache = 5` → Grund enthält `"Haus-Vorgang V5"`.
  - `test_selbsthilfe`: Stand `("gast_selbsthilfe", R1) = "hotel"`, `auslage_eur=150`, `d` mit `gast_da=False` → `"entschaedigen"`, `kosten == (("Auslage des Gastes", 150.0),)`.
  - `test_spaeter`: Symptom `geraet_defekt` → `"reparatur_spaeter"`, Grund enthält `"09.12."`.
  - `test_mensch_uebersteuert`: geltender Eintrag `weg=reparatur_jetzt` von Rolle `mensch`, obwohl ein Ausweich frei ist → `"reparatur_jetzt"`.
  - `test_kette`: `gast_bis == date(2026,12,6)`, `naechste_anreise == date(2026,12,9)`, `naechste_res == R12`, `luecke_tage == 3`, `gefaehrdet is False`; mit `reparatur_fruehestens=2026-12-08` → `True`.
  - `test_karte`: bei gewähltem `umzug` ist `[w.name for w in karte(...)] == ["umzug", "reparatur_jetzt", "storno"]`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(wegwahl): Weg, Buchungskette, Kostenkarte`.

---

### Task 10: Abgleich Soll gegen Ist

Spec: §3.5 (vier Regeln), §3.7. Review Focus 3, 4, 5. Gruppe C. Braucht Task 7 und 8.

**Files:** Create `pipeline/abgleich.py`, `tests/test_abgleich.py`.

**Interfaces:**

- **`abgleichen(v, soll: list[SollTicket], erledigt: set[str], aw, protokoll, jetzt, schwelle: float, beruhigung_min: int, freigeber: Callable[[str], str]) -> list[str]`** gibt die Protokoll-Arten in Reihenfolge zurück. `freigeber(art)` liefert den Namen der freigebenden Stelle. Jede Änderung an einem Ticket setzt `letzte_zeile` und `letzte_art` aus der geschriebenen Protokollzeile. Schritte in genau dieser Reihenfolge:
  1. **Erledigen:** jedes Ticket mit Schlüssel in `erledigt` und Status `ausgefuehrt` wird `erledigt` (`ERLEDIGT`). Danach wird jeder Nachfahre eines erledigten Tickets, der `ausgefuehrt` ist, ebenfalls `erledigt` (ohne eigene Zeile).
  2. **Zurückziehen:** Tickets, deren Schlüssel nicht im Soll steht und deren Status weder `erledigt` noch `zurueckgezogen` ist. Reihenfolge: größte Tiefe zuerst (Tiefe über `eltern` im alten Soll), bei gleicher Tiefe spätestes `ausgefuehrt_um` zuerst.
     - Status `offen`, `wartet_freigabe`, `wartet_beruhigung`, `blockiert` → `zurueckgezogen` (`ZURÜCK`).
     - Status `ausgefuehrt` → `aw.gegenzug`. `ok` → `zurueckgezogen` (`GEGENZUG` mit dem Text). Nicht `ok` → `blockiert` (`BLOCKER` mit dem Text).
  3. **Ändern:** gleicher Schlüssel, aber `soll != ticket.soll`, Status nicht `erledigt`/`zurueckgezogen` → `ticket.soll` ersetzen; war es `ausgefuehrt`, `aw.aendern(ticket, alt, jetzt)`. `GEÄNDERT` mit den geänderten Feldern (z. B. `Frist 18:00 → 09:55`). `arbeitsstand` und `notizen` bleiben.
  4. **Anlegen:** Schlüssel im Soll, die im Ist fehlen oder `zurueckgezogen` sind, Eltern vor Kindern. Neues `AbteilungsTicket` (ein zurückgezogenes wird mit frischem Status wiederverwendet, Notizen bleiben), dann `starten`.
  5. **Wartende Kinder starten:** Tickets im Status `offen`, deren Eltern-Bedingung jetzt erfüllt ist → `starten`. Wiederholen, bis sich nichts mehr ändert.
- **`starten`** (intern), der erste passende Fall:

  | Bedingung | Status | Protokoll |
  |---|---|---|
  | Eltern-Ticket fehlt oder erfüllt die Bedingung nicht (`nach_ausfuehrung`: Eltern `ausgefuehrt` oder `erledigt`; `nach_erledigung`: Eltern `erledigt`) | `offen` | – |
  | `zustaendig.braucht_freigabe(soll, schwelle)` liefert eine Art | `wartet_freigabe`, `freigabe_bei = freigeber(art)` | `FREIGABE` |
  | `soll.teuer` und `v.dringlichkeit.reparatur != "dringend"` | `wartet_beruhigung`, `wartet_bis = jetzt + beruhigung_min` | `WARTET` |
  | sonst | `aw.ausfuehren`; `erledigt`, wenn `soll.endgueltig`, sonst `ausgefuehrt`; `ausgefuehrt_um = jetzt` | `NEU` (bei `nachricht`/`angebot`: `NACHRICHT`; bei `buchung`: `BUCHUNG`; bei `lagerentnahme`: `LAGER`) |

- **`beruhigung_pruefen(v, aw, protokoll, jetzt) -> list[str]`**: Tickets in `wartet_beruhigung` mit `wartet_bis <= jetzt` werden ausgeführt; danach Schritt 5.
- **`freigeben(v, schluessel, aw, protokoll, jetzt) -> list[str]`**: nur aus `wartet_freigabe`; führt aus, danach Schritt 5. **`ablehnen(v, schluessel, grund, protokoll) -> list[str]`**: Status `blockiert`, `BLOCKER` mit dem Grund.

- [ ] **Step 1: Failing tests** (echte `Aussenwelt` mit leerem `Kalender([])`, `Finanzbuch()`, `Lager({"Mischbatterie": 2})`; `Protokoll(Uhr(…))`; Vorgang mit `dringlichkeit` von Hand; `freigeber = lambda art: "objektbetreuung"`; Soll-Bausteine `auftrag = SollTicket("handwerker/auftrag#1", "handwerker", "auftrag", "Dusche reparieren", betrag_eur=180)`, `obligo` (Buchung 180, Eltern Auftrag), `teilkauf` (95, `teuer`, Eltern Auftrag), `ausgabe` (Buchung 95, Eltern Teilkauf)):
  - `test_neu_mit_kind`: Soll `[auftrag, obligo]` → beide `ausgefuehrt`, `finanzbuch.zugesagt(1) == 180`, Rückgabe `["NEU", "BUCHUNG"]`.
  - `test_idempotent`: zweiter Aufruf mit demselben Soll gibt `[]` zurück, keine neue Buchung.
  - `test_baum_von_unten`: nach `[auftrag, obligo, teilkauf, ausgabe]` (dringend) Soll `[]` → Arten sind viermal `GEGENZUG`, in der Reihenfolge Ausgabe, dann Teilkauf und Obligo (Tiefe 1), dann Auftrag; `zugesagt(1) == 0`, `gebucht(1) == 0`, das Finanzbuch hat vier Buchungen (zwei davon Stornos).
  - `test_beruhigung_verhindert_kauf`: Reparatur `hoch` → Teilkauf `wartet_beruhigung`, Ausgabe `offen`. Fällt beides aus dem Soll: zweimal `ZURÜCK`, keine Buchung, kein Posteingang-Eintrag für den Teilkauf.
  - `test_beruhigung_laeuft_ab`: nach 15 Minuten `beruhigung_pruefen` → Teilkauf `ausgefuehrt`, Ausgabe `ausgefuehrt`, `gebucht(1) == 95`.
  - `test_dringend_ohne_beruhigung`.
  - `test_freigabe`: Auftrag mit 300 € → `wartet_freigabe`, `freigabe_bei == "objektbetreuung"`, Obligo `offen`. Nach `freigeben` beide `ausgefuehrt`.
  - `test_geaendert_eigener_teil_bleibt`: `ticket.notizen.append("Schlüssel beim Nachbarn")`, dann Soll mit anderer Frist → `GEÄNDERT`, Notiz noch da, Status unverändert, Posteingang hat einen Eintrag `aenderung`.
  - `test_erledigt_ist_endgueltig`: `erledigt={"handwerker/auftrag#1"}` und Soll `[]` → Auftrag `erledigt`, Obligo `erledigt`, kein Storno, `zugesagt(1) == 180`.
  - `test_nach_erledigung`: Rückgabe (Eltern Teilkauf) und Gutschrift (`startet="nach_erledigung"`, −95, Bezug Ausgabe) im Soll → Gutschrift `offen`. Mit `erledigt={"handwerker/rueckgabe/Mischbatterie#1"}` → Gutschrift `ausgefuehrt`, `gebucht(1) == 0`.
  - `test_endgueltig`: Nachricht-Ticket mit `endgueltig=True` → Status `erledigt`, Art `NACHRICHT`; fällt es aus dem Soll, passiert nichts.
  - `test_blocker_wenn_gegenzug_nicht_geht`: `aw.merken(auftrag_id, "vor_ort")`, Soll `[]` → Auftrag `blockiert`, Art `BLOCKER`.
  - `test_neue_runde_neue_tickets`: Runde 1 erledigt; Soll mit `handwerker/auftrag#2` → neues Ticket, das alte bleibt `erledigt`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(abgleich): Soll gegen Ist, Baum von unten, Beruhigung, Freigabe`.

---

### Task 11: Lage-Regeln und KI-Kontext

Spec: §5.1, §9 (Positivliste, Zahlenschutz), §10 (Schlüssel). Gruppe C. Braucht Task 2 und 6. Kein Gemini-Aufruf.

**Files:** Create `pipeline/lage.py`, `pipeline/ki_kontext.py`, `tests/test_lage.py`.

**Interfaces:**

- **`ki_kontext.py`** baut jeden Kontext aus ausdrücklich gewählten Feldern:
  - `FALLARTEN`, `SYMPTOME`, `FAKTEN_FUER_KI` (Listen nach Vertrag V1/V2; für die KI nur: `defekt gefahr umzug_zustimmung zutritt techniker_eta_h teil_noetig teil_im_lager teil_gekauft teil_verbaut handwerker_vor_ort kosten_eur eigentuemer_zustimmung eigentuemer_erreichbar gebaeude_behoben`)
  - `verstehen(signal: Signal, welt) -> dict`: `{"text": zahlenschutz(signal.text), "rolle": signal.rolle, "wohnung": signal.wohnung_id, "reservierung": signal.reservierung_id, "wohnungen": [{"id", "name"} …], "fallarten": …, "symptome": …, "fakten": …}`
  - `verstehen_schluessel(signal, welt) -> dict`: `{"text": zahlenschutz(signal.text).strip().lower(), "rolle": signal.rolle, "welt": welt.kennung}`
  - `lage(v: Vorgang, welt, res: Reservierung | None, d: Dringlichkeit, ausloeser: list[str]) -> dict`: `{"symptom", "stufe1": d.reparatur, "grund": d.grund, "gruppe": {"erwachsene", "kinder", "babys", "haustiere"}, "notizen": zahlenschutz(res.notizen), "nachrichten": list(v.nachrichten), "ausweich": [{"id", "name", "stockwerk", "plaetze", "betten", "ausstattung", "grund"} für jede Wohnung in d.geprueft], "ausloeser": ausloeser}`
  - `als_text(kontext: dict) -> str`: `json.dumps(kontext, ensure_ascii=False, sort_keys=True)`
  - `schluessel(kontext: dict) -> str`: sha256 von `als_text`, erste 16 Zeichen
- **`lage.py`:**
  - `ausloeser(v: Vorgang, res: Reservierung | None) -> list[str]`, in dieser Reihenfolge, nur zutreffende: `"kind"` (`kinder > 0`), `"baby"`, `"haustier"`, `"gruppe"` (`erwachsene + kinder >= 5`), `"notiz"` (Notizen nicht leer), je Merkmal aus `{"gesundheit", "aerger", "bewertung", "ablehnung"}` `f"merkmal:{m}"` (alphabetisch), `"nacht"` (`v.stufe_seit` zwischen 22:00 und 07:00).
  - `@dataclass class GepruefteLage(reparatur: str, ungeeignet: frozenset[str], gruende: list[str], verworfen: list[str])`
  - `pruefen(l: Lagebeurteilung, kontext_text: str, stufe1: str) -> GepruefteLage`:
    - Ein Zitat ist gültig, wenn es nach `strip()` mindestens 8 Zeichen hat und wörtlich in `kontext_text` vorkommt.
    - Gründe mit ungültigem Zitat kommen nach `verworfen` (ihr `text`), die anderen nach `gruende` als `f'{text} („{zitat}“)'`.
    - `reparatur = strenger(stufe1, l.reparatur_mindestens)`, aber nur, wenn es mindestens einen gültigen Grund gibt und `l.reparatur_mindestens` eine bekannte Stufe ist; sonst `stufe1`. Nie milder als `stufe1`.
    - `ungeeignet`: nur Wohnungen mit gültigem Zitat.
  - `als_json(l: Lagebeurteilung) -> str`, `aus_json(text: str) -> Lagebeurteilung` (für den Tagebuch-Eintrag `lage`)

- [ ] **Step 1: Failing tests:**
  - `test_ausloeser`: R1 (Baby) → `["baby"]`; R10 (Kind, Notiz) mit Merkmal `aerger` → `["kind", "notiz", "merkmal:aerger"]`; `stufe_seit` 23:10 fügt `"nacht"` an; Reservierung ohne alles am Tag → `[]`.
  - `test_zitat_gueltig_hebt_an`: Kontext-Text enthält `"wir können mit dem Baby nachts nicht umziehen"`; Lage `reparatur_mindestens="hoch"` mit diesem Zitat, Stufe 1 `mittel` → `reparatur == "hoch"`, ein Grund, nichts verworfen.
  - `test_zitat_erfunden_ohne_wirkung`: Zitat `"das Kind hat Fieber"` steht nicht im Kontext → `reparatur == "mittel"`, `verworfen` hat einen Eintrag.
  - `test_nie_senken`: `reparatur_mindestens="niedrig"`, Stufe 1 `dringend`, gültiges Zitat → `"dringend"`.
  - `test_ungeeignet_nur_mit_zitat`: zwei Einträge, einer mit gültigem Zitat → `ungeeignet == frozenset({M2})`.
  - `test_kurzes_zitat_ungueltig`: Zitat `"Baby"` → verworfen.
  - `test_json_hin_und_zurueck`.
  - `test_kontext_positivliste`: `ki_kontext.lage(…)` hat genau die Schlüssel `{"symptom", "stufe1", "grund", "gruppe", "notizen", "nachrichten", "ausweich", "ausloeser"}`; `ki_kontext.verstehen(signal mit Text "Code 4471 geht nicht", welt)["text"] == "Code [geheim] geht nicht"`.
  - `test_schluessel_stabil`: `verstehen_schluessel` ist für `"  Dusche KAPUTT "` und `"dusche kaputt"` gleich.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(lage): Auslöser, Zitatprüfung, KI-Kontext als Positivliste`.

---

### Task 12: Eingang (Signale bauen, Datei-Lader)

Spec: §3.1, §12 (scan, transkript). Gruppe C. Braucht Task 2.

**Files:** Create `pipeline/eingang.py`, `beispieldaten/scan_schaden.json`, `beispieldaten/scan_nacharbeit.json`, `beispieldaten/scan_bereit.json`, `beispieldaten/transkript_beispiel.json`, `tests/test_eingang.py`.

**Interfaces:**

- Jede Funktion gibt ein `Signal` zurück. IDs: `f"{quelle}-{sha256(inhalt)[:10]}"`, wobei `inhalt` aus Zeit, Absender und Text bzw. Daten besteht. Gleiches Signal → gleiche ID.
- `nachricht(zeit, rolle, absender, text, welt, wohnung=None, reservierung=None, vorgang=None, verstanden: dict | None = None, quelle="chat") -> Signal`
  - `wohnung` und `reservierung` gehen durch `welt.aufloesen`. Ist nur die Reservierung gegeben, wird die Wohnung aus ihr genommen.
  - `verstanden` (aus Szenario-Dateien): `{"fallart"?, "symptom"?, "merkmale"?, "meldungen": [[fakt, wert], [fakt, wert, bezug], [fakt, wert, bezug, gilt_ab_iso]]}` → `vorverstanden = Verstaendnis(klar=True, …)`. Ein Bezug wie `"S06"` geht durch `welt.aufloesen(…, "wohnung")`. Fehlt `fallart`, ist sie `"sonstiges"`; der Kern ignoriert sie, wenn `vorgang` gesetzt ist.
- `fakt(zeit, vorgang: int, fakt: str, wert: str, rolle: str, absender: str, bezug: str = "", gilt_ab=None) -> Signal` (Quelle `klick`, `vorverstanden` mit einer Meldung)
- `kalender(zeit, art: Literal["buchung", "storno"], wohnung=None, von=None, bis=None, reservierung=None, welt=None) -> Signal` (Quelle `kalender`, Rolle `kalender`, alles in `daten`)
- `scan(datei: Path, wohnung: str, zeit, welt) -> list[Signal]` liest ein `check.json` (Felder `verdict`, `issues[]` mit `kind`, `severity`, `room`, `description`). Rolle `scan`, Quelle `scan`, Absender `"Scan"`:
  - Jedes Signal trägt die Meldung `bezugsfertig` (`ja` bei `verdict == "bereit"`, sonst `nein`) mit Bezug Wohnung.
  - Issues mit `kind` in `schaden`, `schimmel` → ein Signal `fallart="defekt"`, Symptom `schimmel`, wenn eines davon Schimmel ist, sonst `schaden`; Meldung `defekt=ja`; bei Schimmel mit `severity == "hoch"` zusätzlich `gefahr=ja`. Text: die Beschreibungen, mit `; ` verbunden.
  - Issues mit `kind` in `sauberkeit`, `fehlt`, `sonstiges` → ein Signal `fallart="nicht_sauber"`, Symptom `fehlt`, wenn nur `fehlt`, sonst `unsauber`; Meldung `defekt=ja`.
  - Keine Issues → ein Signal mit `fallart="kein_vorgang"`.
- `transkript(datei: Path, zeit, welt) -> Signal` liest `{transkript, sprecher (gast|mitarbeiter), reservierung?, wohnung?, sprache?}` → Quelle `voice`, Rolle `gast` bzw. `gaestekommunikation`, kein `vorverstanden`.
- `aus_paket(welt, situation: str, index: int) -> Signal`: baut aus `welt.ereignis(…)` ein Freitext-Signal (Zeit `at`, Text `text`, Rolle `gast` bei `by == "guest"`, sonst `"objektbetreuung"`; Wohnung und Reservierung aus der Situation).
- **Beispieldateien** (erfunden, mit `"_hinweis": "Erfundene Beispieldaten"`):
  - `scan_schaden.json`: `verdict` `nacharbeiten`, ein Issue `{"kind": "schaden", "severity": "hoch", "room": "Bad", "description": "Wasserfleck an der Decke über der Dusche, Putz löst sich", "frame": 7}`
  - `scan_nacharbeit.json`: `verdict` `nacharbeiten`, Issues `fehlt` („Nur 2 Handtuch-Sets für 4 Gäste“) und `sauberkeit` („Krümel auf dem Küchenboden“)
  - `scan_bereit.json`: `verdict` `bereit`, keine Issues
  - `transkript_beispiel.json`: `{"transkript": "Hallo, bei uns kommt in der Dusche nur kaltes Wasser.", "sprecher": "gast", "reservierung": "S14", "sprache": "de"}`

- [ ] **Step 1: Failing tests** (Miniwelt):
  - `test_nachricht_loest_auf`: `nachricht(t(…), "gast", "Gast", "x", welt, reservierung="S14")` → `reservierung_id == R1`, `wohnung_id == M1`, `vorverstanden is None`.
  - `test_verstanden`: `verstanden={"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"], ["teil_im_lager", "ja", "Mischbatterie", "2026-12-02T12:00"]]}` → zwei Meldungen; die zweite hat `bezug == "Mischbatterie"` und `gilt_ab == t("2026-12-02T12:00")`.
  - `test_gleiche_id`: zweimal derselbe Aufruf → gleiche `id`; anderer Text → andere `id`.
  - `test_scan_schaden`: ein Signal, `fallart == "defekt"`, `symptom == "schaden"`, `wohnung_ids == [M2]`, Meldungen enthalten `Meldung("defekt", "ja", M2)` und `Meldung("bezugsfertig", "nein", M2)`.
  - `test_scan_nacharbeit`: ein Signal, `fallart == "nicht_sauber"`, `symptom == "unsauber"`.
  - `test_scan_bereit`: ein Signal, `fallart == "kein_vorgang"`, Meldung `bezugsfertig=ja`.
  - `test_transkript`: Quelle `voice`, Rolle `gast`, `reservierung_id == R1`.
  - `test_aus_paket_miniwelt`: `aus_paket(welt, "S04", 0)` → Rolle `gast`, `wohnung_id == N2`, Zeit 28.11. 10:40.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(eingang): Signale, Scan- und Transkript-Lader`.

---

### Task 13: Kern (die eine Tür)

Spec: §3 (Ablauf), §3.3 Regeln 1, 2, 3, 8, §3.4 (Fristen), §4.1 (Neuberechnung), §4.2 (Wegwahl), §5.1 (Tagebuch-Eintrag `lage`), §6.2 Punkt 2, §6.4. Review Focus 2, 3, 4, 6, 7. Allein. Braucht Tasks 1–12 und 9a.

**Files:** Create `pipeline/kern.py`, `pipeline/zuordnen.py`, `tests/test_kern.py`.

**Interfaces:**

- **`zuordnen.py`:** `zuordnen(signal: Signal, vs: Verstaendnis, vorgaenge: dict[int, Vorgang], welt, jetzt, neu: Callable[..., Vorgang]) -> list[Vorgang]`. `neu(fallart, symptom, wohnung_ids, haus_id)` legt einen Vorgang an (der Kern übergibt seine Methode). Regeln aus Spec §3.3:
  1. `signal.vorgang_id` gesetzt → dieser Vorgang.
  2. `vs.fallart == "kein_vorgang"` → `[]`.
  3. Wohnungen = `vs.wohnung_ids`, sonst `[signal.wohnung_id]`. Leer oder `vs.klar is False` → neuer Vorgang `sonstiges` (Haus `""`), der Kern setzt `gast_unbekannt`.
  4. Für die erste Wohnung: Gibt es einen Vorgang mit dieser Wohnung und gleicher Fallart, der `offen` ist oder dessen letzter Tagebuch-Eintrag höchstens 7 Tage vor `jetzt` liegt → dieser.
  5. Sonst neuer Vorgang.

  (Task 17 ersetzt diese Datei um die Haus-Regeln.)
- **`kern.py`:**
  - `BEZUG_STANDARD: dict[str, str]` nach Vertrag V2 (`"wohnung" | "ausweich" | "res" | "teil" | ""`).
  - `class Pipeline(welt, uhr, protokoll, einstellungen, kalender, finanzbuch, lager, preise: dict, ki: KI | None = None, stufe2: bool = True)` mit `aw: Aussenwelt`, `vorgaenge: dict[int, Vorgang]`, `verarbeitet: set[str]`.
  - `bauen(welt_name: Literal["mini", "paket"], start: datetime, einstellungen=None, ki=None, stufe2=True) -> Pipeline`: lädt die Welt (`MINIWELT` bzw. `einstellungen.pack_dir / "data"`), Kalender aus `welt.reservierungen`, Lager und Preise aus `beispieldaten/`.
  - **`einliefern(signal: Signal) -> list[Zeile]`** gibt die neuen Protokollzeilen zurück:
    1. ID schon in `verarbeitet` → nur `EINGANG … (bereits verarbeitet)`.
    2. `EINGANG` mit `zahlenschutz(text)`, Rolle und Absender.
    3. Quelle `kalender`: `daten["art"]` `buchung` → `kalender.buchen`, `storno` → `kalender.stornieren`. Danach alle offenen Vorgänge durchrechnen, deren `ausweich_basis` die Wohnung enthält. Ende.
    4. Verständnis: `signal.vorverstanden`, sonst `self.ki.verstehen(signal, ki_kontext.verstehen(signal, welt))`. `KIFehler` → `Verstaendnis(klar=False)`. `AufzeichnungFehlt` wird nicht gefangen.
    5. `zuordnen` → Vorgänge; je Vorgang `ZUORDNEN` mit Grund. Bei Rolle `gast` wird `zahlenschutz(signal.text)` an `v.nachrichten` gehängt; `vs.merkmale` kommen nach `v.merkmale`. Ist `vs.klar` falsch, trägt der Kern in den neuen Vorgang die System-Meldung `gast_unbekannt = ja` ein.
    6. Jede Meldung: Bezug ergänzen (leer → `BEZUG_STANDARD`). **Sicherheitsregel (Spec §6.2):** Kommt `defekt=nein` von Rolle `gast` und ist `v.symptom` sicherheitsrelevant (Vertrag V2) oder gilt `gefahr=ja`, wird stattdessen `gast_meldet_behoben=ja` eingetragen und `WIDERSPR` protokolliert („Entwarnung durch den Gast zählt hier nicht, Handwerker bleibt“). Dann `tagebuch.eintragen(v, m, signal, workflow.FAKTEN)`. Protokoll je nach Ergebnis: `FAKT` (uebernommen, korrektur; bei abweichendem `gilt_ab` mit dem Zusatz `gilt seit TT.MM. HH:MM`), `WIEDER` (neue_runde), `WIDERSPR` (widerspruch und ohne_wirkung, mit beiden Werten), `IGNORIERT`.
    7. **Quer-Meldungen:** Eine Meldung `bezugsfertig` wird außerdem in jeden anderen offenen Vorgang eingetragen, dessen `ausweich_basis` oder `wohnung_ids` den Bezug enthält. Diese Vorgänge gelten als berührt.
    8. Nebenwirkungen: `teil_gekauft=ja` → `aw.merken(<Teilkauf-ID>, "gekauft")`; `teil_verbaut=ja` → `"verbaut"` für Teilkauf und Entnahme; `handwerker_vor_ort=ja` → `"vor_ort"` für den Auftrag der laufenden Runde.
    9. `durchrechnen` für jeden berührten Vorgang, danach für jeden anderen offenen Vorgang, dessen `ausweich_basis` eine Wohnung der berührten Vorgänge enthält, danach für jeden Vorgang mit `ursache` gleich einem berührten Vorgang.
  - **`durchrechnen(v, anlass: datetime) -> None`:**
    1. `gesperrt`: für jeden **anderen** offenen Vorgang `o`: jede Wohnung in `o.wohnung_ids` → `f"eigener offener Vorgang V{o.id}"`; bei `o.umfang == "haus"` jede Wohnung in `welt.im_haus(o.haus_id)` → `f"Haus-Vorgang V{o.id}"`.
    2. Fallart `defekt`: `d = dringlichkeit.berechnen(…)`. Andere Fallarten: `Dringlichkeit("niedrig", "normal", "kein Defekt-Vorgang", False, None, None, False, [])`.
    3. **Stufe 2** (nur `self.stufe2`, Fallart `defekt`, `d.gast_da`): `ausl = lage.ausloeser(v, res)`. Wenn nicht leer: `kontext = ki_kontext.lage(…)`, `key = ki_kontext.schluessel(kontext)`. Ist `v.wert("lage_schluessel") != key`: `l = self.ki.lage(kontext)`; bei Ergebnis zwei System-Meldungen eintragen (`lage` = `lage.als_json(l)`, `lage_schluessel` = `key`, Rolle `gemini`); bei `None` nur `lage_schluessel`. Liegt ein Fakt `lage` vor: `g = lage.pruefen(aus_json(…), ki_kontext.als_text(kontext), d.reparatur)`; bei `g.ungeeignet` Stufe 1 mit `ungeeignet` neu rechnen; `d.reparatur = strenger(d.reparatur, g.reparatur)`; `d.grund` um `" · Lagebeurteilung: " + "; ".join(g.gruende)` ergänzen. Protokoll `LAGE` (einmal je neuem Schlüssel) und `IGNORIERT` je verworfenem Grund.
    4. Ändert sich `d.reparatur` gegenüber `v.dringlichkeit` (oder gab es noch keine): `v.stufe_seit = anlass`, Protokoll `PRIO` mit `d.grund`. `v.dringlichkeit = d`, `v.ausweich_basis = {w for w, _ in d.geprueft}`.
    4a. **Wegwahl** (nur Fallart `defekt`, nur solange `defekt` nicht `nein` ist): `v.kette = wegwahl.kette(v, d, k)`, `v.karte = wegwahl.karte(v, d, k)`, `v.weg = v.karte[0]`. Ist `v.weg.name != v.wert("weg")`: System-Meldung `weg` eintragen und `WEG` protokollieren: `f"{alt or '–'} → {neu}: {grund} · entscheidet {entscheider}"` plus die Kosten als `Text Betrag €`, mit ` · ` verbunden.
    5. `w = workflows.fuer(v.fallart)`; `soll = w.soll(v, k)`; `abgleich.abgleichen(v, soll, w.erledigt(v, k), …, freigeber=lambda art: zustaendig.freigeber(art, stadt, welt, self.uhr.jetzt()))`. `stadt` ist die Stadt der ersten Wohnung, ohne Wohnung `""`.
    6. `w.folgen(v, k)`: jede Meldung mit Rolle `system` in den genannten Vorgang eintragen. Betraf eine den eigenen Vorgang: Schritte 1–5 wiederholen (höchstens 5 Durchläufe). Betraf eine einen anderen Vorgang: diesen danach durchrechnen.
    6a. **Folge-Vorgänge:** für jeden Eintrag aus `getattr(w, "folgevorgaenge", …)(v, k)` (`{"fallart", "symptom", "wohnung_ids", "meldungen"}`): gibt es noch keinen Vorgang mit `ursache == v.id` und dieser Fallart, einen anlegen (`ursache = v.id`), die Meldungen mit Rolle `system` eintragen, `VERKNÜPFT` protokollieren und ihn durchrechnen.
    7. Abschluss: `v.status == "offen"`, `w.abgeschlossen(v, k)` und jedes Ticket, dessen Schlüssel im Soll steht, ist `erledigt` (eine `buchung` im Status `ausgefuehrt` zählt als erledigt) → `v.status = "erledigt"`, `ABSCHLUSS`. Danach **Folgeaufgaben:** für jedes Tripel aus `getattr(w, "folgeaufgaben", …)(v, k)` eine `Folgeaufgabe` an `self.folgeaufgaben` hängen (ID `F1`, `F2` …; gleiche Wohnung, Abteilung und Text nur einmal), `FOLGE` protokollieren.
  - `folgeaufgaben: list[Folgeaufgabe]`, `folgeaufgabe_erledigen(id: str) -> None`, `fruehere_meldungen(wohnung_id: str, ausser: int) -> int` (Zahl der anderen Vorgänge zu dieser Wohnung, gleich welcher Status).
  - **`erledigt(ticket_id: str, text: str = "", absender: str = "") -> list[Zeile]`**: baut ein Signal (Quelle `klick`, Rolle = Abteilung des Tickets, ID aus Ticket-ID und Text, damit ein Doppelklick dedupliziert wird) mit den Meldungen `Meldung("erledigt", "ja", schluessel)` plus `workflow.meldet(v, schluessel, text)` und liefert es ein.
  - **`freigeben(ticket_id, absender="")`**, **`ablehnen(ticket_id, grund, absender="")`**: rufen `abgleich.freigeben` bzw. `ablehnen`, danach `durchrechnen`.
  - **`vorspulen(bis: datetime) -> list[Zeile]`**: Solange es ein Ereignis mit Zeit `<= bis` gibt, das früheste nehmen, Uhr dorthin stellen, behandeln:
    - Ticket in `wartet_beruhigung` mit `wartet_bis` → `abgleich.beruhigung_pruefen`, dann `durchrechnen`.
    - Ticket in `ausgefuehrt`, `offen` oder `wartet_freigabe` mit `soll.frist`, für das `v.wert("frist_abgelaufen", schluessel)` noch nicht gesetzt ist → Protokoll `FRIST`, System-Signal (Quelle `frist`, ID `f"frist-{ticket.id}"`) mit `Meldung("frist_abgelaufen", "ja", schluessel)` einliefern.

    Am Ende die Uhr auf `bis` stellen. Ereignisse, deren Zeit schon vor der aktuellen Uhr liegt, werden zur aktuellen Uhrzeit behandelt.

- [ ] **Step 1: Failing tests** (`p = bauen("mini", t("2026-12-03T08:55"), stufe2=False)`; Signale über `pipeline.eingang`; `sag(zeit, rolle, text, verstanden, **kw)` spult mit `p.vorspulen(zeit)` vor und liefert ein):
  - `test_dusche_drei_akte` (ein Test, Schritt für Schritt, mit diesen Prüfungen):
    1. 09:00 Gast R1, `verstanden={"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"]]}`. `v1 = p.vorgaenge[1]`; `v1.dringlichkeit.reparatur == "mittel"`, `.gast == "hoch"`, `.ausweich_id == M2`. `v1.wert("weg") == "umzug"`, `v1.weg.entscheider == "zentrale_planung"`, `v1.weg.kosten == (("Hold blockiert Musterhof 2: 3 Nächte", 450.0), ("2 Reinigungen", 140.0))`, `v1.kette.naechste_anreise == date(2026, 12, 9)`. Status: `zentrale_planung/hold#1`, `gaestekommunikation/angebot/{R1}#1`, `handwerker/auftrag#1`, `finanzen/obligo#1` alle `ausgefuehrt`. `p.finanzbuch.zugesagt(1) == 180`. `p.kalender.belegung(M2, date(2026,12,3), date(2026,12,6)) == "Hold V1"`. `len(p.aw.gast_nachrichten[R1]) == 1`.
    2. 09:10 Gast: `[["umzug_zustimmung", "ja"]]` (ohne Bezug, mit `vorgang=1`). `reparatur == "niedrig"`; Angebot `erledigt`; `reinigung/bezugscheck#1` `ausgefuehrt`; `zentrale_planung/umbuchung#1` `offen`; Auftrag-Frist `t("2026-12-09T12:00")`; Stand `("umzug_zustimmung", M2) == "ja"`.
    3. 09:40 `eingang.scan(beispieldaten/scan_schaden.json, "S06", …)` einliefern. `p.vorgaenge[2].wohnung_ids == [M2]`. `v1.dringlichkeit.reparatur == "dringend"`; `v1.wert("weg") == "reparatur_jetzt"` und es gibt genau zwei Zeilen `WEG` zu V1; `v1.dringlichkeit.grund` beginnt mit `"dringend, weil: dusche_defekt ist Grundfunktion, kein Ausweich bis 06.12."` und enthält `"Musterhof 2 eigener offener Vorgang V2"`. Hold, Bezugscheck, Umbuchung `zurueckgezogen`. Auftrag `ausgefuehrt` mit Frist `t("2026-12-03T09:55")`. `p.kalender.belegung(M2, …) is None`. Es gibt ein Ticket `gaestekommunikation/info/{R1}/umzug_abgesagt#1` im Status `erledigt`. `zugesagt(1) == 180`, `zugesagt(2) == 180`.
    4. 10:20 Handwerker, `vorgang=1`: `[["teil_noetig", "Mischbatterie"]]`. `lager/anfrage/Mischbatterie#1` `ausgefuehrt`, Frist 10:40; kein Teilkauf.
    5. `p.vorspulen(t("2026-12-03T10:41"))`: Teilkauf und Ausgabe `ausgefuehrt`; `gebucht(1) == 95`.
    6. 10:55 Handwerker: `[["teil_gekauft", "ja"]]`. Keine neuen Tickets.
    7. 11:05 Lager (Absender „Lager A“): `[["teil_im_lager", "ja", "Mischbatterie", "2026-12-02T12:00"]]`. Anfrage `erledigt`; `handwerker/rueckgabe/Mischbatterie#1` `ausgefuehrt`; `finanzen/gutschrift/Mischbatterie#1` `offen`; Entnahme und Verrechnung `ausgefuehrt`; `p.lager.bestand("Mischbatterie") == 1`; `gebucht(1) == 190`; Teilkauf weiter `ausgefuehrt`; Anzahl Gastnachrichten unverändert.
    8. 11:30 `p.erledigt("V1/handwerker/rueckgabe/Mischbatterie#1", "Gutschrift erhalten")`: Gutschrift `ausgefuehrt`; `gebucht(1) == 95`.
    9. 12:00 Handwerker: `[["defekt", "nein"]]`. `v1.status == "erledigt"`; Auftrag, Obligo, Teilkauf, Entnahme `erledigt`; `zugesagt(1) == 180`; `gebucht(1) == 95`; `p.lager.bestand("Mischbatterie") == 1`; `p.finanzbuch.ohne_original() == []`; `p.vorgaenge[2].status == "offen"`; letzte Gastnachricht kommt aus dem Ticket `…/behoben#1`.
  - `test_doppeltes_signal`: dasselbe Signal zweimal → zweiter Aufruf gibt genau eine Zeile `EINGANG` mit `(bereits verarbeitet)`; ein Vorgang, keine doppelte Buchung.
  - `test_doppelklick_erledigt`: `p.erledigt(…)` zweimal mit gleichem Text → eine Gutschrift.
  - `test_zeit_allein_aendert_nichts`: nach Schritt 1 `p.durchrechnen(v1, p.uhr.jetzt())` zweimal → keine neue Zeile der Art `GEÄNDERT`, `NEU`, `ZURÜCK`.
  - `test_schweigen`: Schritt 1, dann `p.vorspulen(t("2026-12-03T09:31"))` → `reparatur == "hoch"`, Ticket `gaestekommunikation/nachfassen/{R1}#1` `ausgefuehrt`, eine Zeile `FRIST`.
  - `test_doch_heile`: 09:00 Gast R1 `geraet_defekt`, `defekt=ja`; 09:20 derselbe Gast `defekt=nein`. Auftrag `zurueckgezogen`, `zugesagt(1) == 0` (zwei Buchungen), `v.status == "erledigt"`.
  - `test_neue_runde`: Dusche, kein Umzug nötig (Handwerker meldet `defekt=nein` schon um 09:20), danach 15:00 Gast `defekt=ja` → `v.runde == 2`, `v.status == "offen"`, Ticket `handwerker/auftrag#2` `ausgefuehrt`, `handwerker/auftrag#1` weiter `erledigt`, `zugesagt(1) == 360`.
  - `test_widerspruch_lager`: zwei Lageristen widersprechen sich → Stand bleibt beim ersten Wert, eine Zeile `WIDERSPR`.
  - `test_kalender_loest_neuberechnung_aus`: zuerst `eingang.kalender(…, "buchung", wohnung="S06", von=date(2026,12,4), bis=date(2026,12,6))` einliefern, dann Schritt 1. `reparatur == "dringend"`, der Grund enthält `"Musterhof 2 belegt ab 04.12."` und `"Musterhof 3 belegt ab 05.12."`. Dann `eingang.kalender(…, "storno", reservierung=R5)`: V1 rechnet neu, `ausweich_id == M3`, `reparatur == "mittel"`, Ticket `zentrale_planung/hold#1` `ausgefuehrt`, Auftrag-Frist `t("2026-12-03T18:00")`.
  - `test_externe_ursache`: 09:00 Gast R1 `kein_internet`, `defekt=ja` → Weg `reparatur_spaeter`, Auftrag `ausgefuehrt`, `zugesagt(1) == 180`. 10:50 Rolle `objektbetreuung`, `vorgang=1`: `[["ursache_extern", "anbieter"], ["dauer_bis", "13 Uhr"]]` → `v.wert("weg") == "extern"`, Auftrag `zurueckgezogen`, `zugesagt(1) == 0`, die letzte Gastnachricht enthält `"13 Uhr"`. 13:15 Gast `defekt=nein` → Vorgang `erledigt`.
  - `test_sicherheit_gast_entwarnt_nicht`: 09:00 Gast R1 `therme_stoerung`, `defekt=ja`; 09:20 derselbe Gast `defekt=nein` → Stand `defekt == "ja"`, Stand `gast_meldet_behoben == "ja"`, eine Zeile `WIDERSPR`, Auftrag weiter `ausgefuehrt`, Vorgang `offen`.
  - `test_mensch_waehlt_weg`: nach Schritt 1 `eingang.fakt(…, 1, "weg", "reparatur_jetzt", "mensch", "Leitung")` → Hold und Angebot `zurueckgezogen`, kein weiterer System-Eintrag `weg`.
  - `test_nicht_verstanden`: Freitext ohne `vorverstanden`, `KeineKI` → Vorgang `sonstiges`, Ticket `gaestekommunikation/frage#1`, Stand `gast_unbekannt == "ja"`.
  - `test_lage_hebt_an` (`stufe2=True`, `FesteKI(lagen={"dusche_defekt": Lagebeurteilung("hoch", [Begruendung("Umzug nachts mit Baby nicht zumutbar", "nachts nicht umziehen")], [], "hoch")})`): Pipeline mit Start `2026-12-02T23:00`; Gast R1 um 23:10 mit `verstanden` wie in Schritt 1 und dem Text `"Die Dusche ist kaputt, wir können mit dem Baby nachts nicht umziehen."` → `reparatur == "hoch"`, eine Zeile `LAGE`, Stand hat `lage` und `lage_schluessel`. Ein zweites `durchrechnen` ruft die KI nicht erneut auf (`len(ki.aufrufe) == 1`).
  - `test_lage_erfundenes_zitat`: Zitat `"das Kind hat Fieber"` → `reparatur == "mittel"`, eine Zeile `IGNORIERT`.
  - `test_dusche_laeuft_ohne_ki`: der Lauf aus `test_dusche_drei_akte` mit `ki=None` wirft nicht (Review Focus 6).
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren. Weicht ein erwarteter Wert ab, weil ein früherer Task den Vertrag anders umgesetzt hat: nicht den Test anpassen, sondern dem Koordinator melden, welcher Vertrag verletzt ist.
- [ ] **Step 4:** Alle Tests des Repos grün (`.venv/bin/pytest -q`). **Commit** `feat(kern): einliefern, durchrechnen, vorspulen, drei Akte grün`.

---

### Task 14: Szenario-Läufer und Szenario „Dusche“

Spec: §8, §11 (Szenario-Dateien), §13. Gruppe D. Braucht Task 13.

**Files:** Create `pipeline/szenario.py`, `szenarien/dusche.json`, `tests/test_szenario_dusche.py`.

**Interfaces:**

- **Szenario-Datei:** `{"name", "beschreibung", "start": "<ISO>", "stufe2": bool, "schritte": [...]}`. Jeder Schritt hat `"zeit"` und optional `"titel"` (Überschrift für die Vorführung, z. B. `"Akt 2: Der Ausweich fällt weg"`). Genau eine dieser Formen:

  | Form | Felder |
  |---|---|
  | Nachricht | `"als": <rolle>`, `"absender"?`, `"text"`, `"wohnung"?`, `"reservierung"?`, `"vorgang"?`, `"verstanden"?` |
  | Scan | `"scan": <Datei relativ zum Repo>`, `"wohnung"` |
  | Transkript | `"transkript": <Datei>` |
  | Kalender | `"kalender": {"art", "wohnung"?, "von"?, "bis"?, "reservierung"?}` |
  | Klick | `"erledigt": <Ticket-ID>`, `"text"?` · `"freigeben": <Ticket-ID>` · `"ablehnen": <Ticket-ID>`, `"grund"` |
  | Paket-Ereignis | `"paket": {"situation", "index"}`, `"verstanden"?` |
  | Mail | `"mail": <Index>`, `"als": <rolle>`, `"verstanden"?` |
  | nur Uhr | `"uhr": true` |

  Wohnungen und Reservierungen stehen als Situationsnummer (`"S14"`). Texte sind selbst geschrieben.
- `laden(name: str) -> dict` (aus `szenarien/<name>.json`)
- `abspielen(sz: dict, pipeline, nach_schritt: Callable[[dict, list[Zeile]], None] | None = None) -> None`: vor jedem Schritt `pipeline.vorspulen(zeit)`, dann den Schritt ausführen, dann `nach_schritt(schritt, neue_zeilen)`.
- `pipeline_fuer(sz: dict, welt_name: str, ki=None) -> Pipeline`: `kern.bauen(welt_name, start, ki=ki, stufe2=sz.get("stufe2", True))`
- **`szenarien/dusche.json`:** die neun Schritte aus `test_dusche_drei_akte` (Task 13) mit Titeln für Akt 1, 2, 3, `"stufe2": false`, Start `2026-12-03T08:55`. Gast über `"reservierung": "S14"`, Scan über `"wohnung": "S06"` und `beispieldaten/scan_schaden.json`. Texte z. B. „Guten Morgen, unsere Dusche funktioniert nicht, es kommt kein Wasser.“, „Ja, wir ziehen gern um.“, „Mischbatterie ist hinüber, ich brauche eine neue.“, „Habe die Mischbatterie gekauft.“, „Mischbatterie liegt seit gestern bei uns im Regal.“, „Dusche läuft wieder.“.

- [ ] **Step 1: Failing tests:**
  - `test_dusche_miniwelt`: `abspielen` auf `mini`. Am Ende `zugesagt(1) == 180`, `gebucht(1) == 95`, Lager `Mischbatterie == 1`, V1 `erledigt`, V2 `offen`. Nach dem dritten Schritt (Callback zählt mit) `reparatur == "dringend"`.
  - `test_dusche_paket` (`@pytest.mark.paket`): dieselben Prüfungen auf `paket`. Zusätzlich: nach Schritt 1 ist `ausweich_id == welt.aufloesen("S06", "wohnung")`; nach Schritt 3 enthält der Grund den Namen `welt.wohnung(welt.aufloesen("S06", "wohnung")).name` und den Text `"eigener offener Vorgang V2"`. **Kein Paket-Text steht im Test.**
  - `test_szenario_datei_ohne_ids`: `szenarien/dusche.json` enthält weder `"unt-"` noch `"rsv-"`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(szenario): Läufer und Dusche in drei Akten`.

---

### Task 15: Baumansicht und Konsole

Spec: §12. Gruppe D. Braucht Task 13. `pipeline.szenario` (Task 14) wird nur zur Laufzeit importiert.

**Files:** Create `pipeline/sichten.py`, `pipeline/konsole.py`, `pipeline/__main__.py`, `tests/test_sichten.py`, `tests/test_konsole.py`.

**Interfaces:**

- **`sichten.py`** (reine Funktionen, geben `str` zurück):
  - `baum(v: Vorgang, welt, seit_zeile: int = 0, fruehere: int = 0) -> str`:
    ```
    Vorgang V1 · defekt (dusche_defekt) · Musterhof 1 · offen · Runde 1
    Reparatur: DRINGEND · Gast: hoch
    weil: dusche_defekt ist Grundfunktion, kein Ausweich bis 06.12. (geprüft: …)
    Weg: Reparatur jetzt · entscheidet Objektbetreuung · Anfahrt 180 €
         sonst möglich: Storno-Angebot (Erstattung Restnächte: 3 360 €)
    Kette: Gast bis 06.12. · Lücke 3 Tage · nächste Anreise 09.12.
    ~ ├─ handwerker/auftrag#1                    ausgeführt        bis 09:55    180 €
      │  ├─ finanzen/obligo#1                    ausgeführt                     180 €
    + │  └─ handwerker/teilkauf/Mischbatterie#1  ausgeführt                      95 €
    - ├─ zentrale_planung/hold#1                 zurückgezogen
    ✓ └─ gaestekommunikation/angebot/…#1         erledigt
    ```
    - Kopf: Zeilen `Weg:` und `sonst möglich:` aus `v.karte` (Namen: `extern` → „Extern“, `reparatur_spaeter` → „Reparatur später“, `umzug` → „Umzug“, `reparatur_jetzt` → „Reparatur jetzt“, `storno` → „Storno-Angebot“, `entschaedigen` → „Entschädigen“; Entscheider: „Objektbetreuung“, „Zentrale Planung“, „Guest Experience“), Zeile `Kette:` aus `v.kette` (bei `gefaehrdet` mit dem Zusatz ` · Reparatur frühestens TT.MM. · ANREISE GEFÄHRDET`). Fehlen `v.karte` oder `v.kette`, entfallen die Zeilen. Gibt es frühere Vorgänge zur Wohnung, eine Zeile `Hinweis: {n} frühere Meldungen in dieser Wohnung` (der Aufrufer übergibt `fruehere: int = 0`).
    - Tickets als Baum über `soll.eltern`, Wurzeln in der Reihenfolge des Anlegens.
    - Erste Spalte: Zeichen nach `letzte_art`, nur wenn `letzte_zeile > seit_zeile`: `NEU`, `NACHRICHT`, `BUCHUNG`, `LAGER` → `+`; `GEÄNDERT` → `~`; `ZURÜCK`, `GEGENZUG` → `-`; `ERLEDIGT` → `✓`; `FREIGABE`, `WARTET`, `BLOCKER` → `!`. Sonst Leerzeichen.
    - Status in Klartext: `offen` → „wartet auf Eltern“, `wartet_freigabe` → `f"wartet auf Freigabe ({freigabe_bei})"`, `wartet_beruhigung` → `f"Beruhigung bis {HH:MM}"`, `ausgefuehrt` → „ausgeführt“, `zurueckgezogen` → „zurückgezogen“, die anderen wörtlich.
    - Frist als `bis HH:MM`, an einem anderen Tag als dem der Eröffnung `bis TT.MM. HH:MM`. Betrag als `f"{betrag:.0f} €"`, bei `betrag_offen` „offen“.
    - Reservierungs-IDs in Schlüsseln werden auf die ersten 8 Zeichen plus `…` gekürzt.
  - `finanzen(finanzbuch, vorgang_id: int | None = None) -> str`: je Buchung eine Zeile (ID, Art, Betrag mit Vorzeichen, Bezug, Ticket), darunter je Vorgang `zugesagt` und `gebucht`.
  - `lager(lager) -> str`: Bestand je Teil und die Bewegungen.
  - `abteilung(name: str, vorgaenge) -> str`: alle nicht zurückgezogenen Tickets dieser Abteilung über alle Vorgänge, dazu Tickets, die bei ihr auf Freigabe warten.
  - `gast(res_id: str, aw) -> str`: die Nachrichten an diesen Gast mit Uhrzeit.
  - `wohnung(wohnung_id: str, pipeline) -> str`: Name, alle Vorgänge zur Wohnung (Nummer, Symptom, Status, Runde), die Buchungskette ab heute und die Folgeaufgaben (ID, Abteilung, Text, fällig, Status).
- **`konsole.py`:**
  - `class Konsole(pipeline)` mit `ausfuehren(zeile: str) -> str` für die Befehle aus Spec §12. Merkt je Vorgang die letzte gezeigte Protokollzeile, damit `baum` nur neue Änderungen markiert. Unbekannter Befehl → Hilfetext. Fehler werden als Text zurückgegeben, nie als Absturz.
  - Zeitangaben: `uhr +20m`, `uhr +2h`, `uhr 10:40` (heute; liegt die Zeit zurück: morgen).
  - `fakt V1 teil_im_lager=ja @Mischbatterie als lager ab 2026-12-02T12:00`
  - `schleife(pipeline) -> None`: liest von `input()`, bis `ende`.
- **`__main__.py`:** `python -m pipeline live [--welt mini|paket] [--start ISO]` und `python -m pipeline szenario <name> [--welt mini|paket] [--schritt]`. Beim Szenario: nach jedem Schritt Titel, die neuen Protokollzeilen und `baum` der berührten Vorgänge; mit `--schritt` wartet es nach jedem Schritt auf Enter. Am Ende `finanzen` und `lager`. Die KI: gibt es `pipeline.gemini.GeminiKI` (ab Task 16) und einen Schlüssel, wird sie benutzt, sonst `KeineKI`.

- [ ] **Step 1: Failing tests** (Pipeline wie in Task 13 bis nach Schritt 3 der drei Akte):
  - `test_baum_kopf`: erste Zeile `== "Vorgang V1 · defekt (dusche_defekt) · Musterhof 1 · offen · Runde 1"`; zweite Zeile `== "Reparatur: DRINGEND · Gast: hoch"`.
  - `test_baum_zeichen`: mit `seit_zeile` = Protokollstand vor Schritt 3 beginnt die Zeile des Holds mit `"-"`, die des Auftrags mit `"~"`, die des Obligos mit `" "`.
  - `test_baum_einrueckung`: die Zeile mit `finanzen/obligo#1` enthält `"│  "` oder `"   "` vor `├─`/`└─`; der Auftrag steht vor dem Obligo.
  - `test_baum_weg_und_kette`: nach Schritt 1 gibt es eine Zeile, die mit `"Weg: Umzug · entscheidet Zentrale Planung"` beginnt und `"450 €"` enthält; nach Schritt 3 beginnt sie mit `"Weg: Reparatur jetzt"`; die Zeile `Kette:` enthält `"nächste Anreise 09.12."`.
  - `test_wohnung_sicht`: `Konsole(p).ausfuehren("zeige wohnung S14")` enthält `"Musterhof 1"` und `"V1"`.
  - `test_baum_frist_und_betrag`: die Auftragszeile enthält `"bis 09:55"` und `"180 €"`.
  - `test_finanzen_summen`: nach dem ganzen Lauf enthält `finanzen(p.finanzbuch, 1)` die Texte `"zugesagt 180"` und `"gebucht 95"`.
  - `test_konsole_fakt_und_uhr`: `Konsole(p).ausfuehren("fakt V1 teil_noetig=Mischbatterie als handwerker")` → Stand gesetzt; `ausfuehren("uhr +25m")` → Uhr 25 Minuten weiter.
  - `test_konsole_fehler_ist_text`: `ausfuehren("erledigt V9/gibt/es/nicht#1")` gibt einen Text zurück, der mit `"Fehler:"` beginnt.
  - `test_konsole_als_gast_ohne_ki`: `ausfuehren('als gast S14: Die Dusche ist kaputt')` mit `KeineKI` → ein Vorgang `sonstiges` mit Rückfrage (kein Absturz).
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. Von Hand: `python -m pipeline szenario dusche` läuft durch und zeigt den Baum. **Commit** `feat(konsole): Baumansicht, Sichten, Live-Konsole`.

---

### Halt: Vorführung für Jonas

Der Koordinator führt `python -m pipeline szenario dusche --schritt` auf `mini` und auf `paket` vor. Jonas liest den Baum nach jedem Akt, samt Weg, Kostenkarte und Buchungskette im Kopf. Erst nach seinem Ja geht es mit Gruppe E weiter. Änderungswünsche an Texten oder an der Baumansicht werden hier eingesammelt.

---

### Task 16: Gemini (Stufe 0 und 2) mit Aufzeichnung

Spec: §3.2, §5.1, §9, §10, §11. Gruppe E. Braucht Task 11 und das Ergebnis von Task 5. **Kein Live-Aufruf in diesem Task.**

**Files:** Create `pipeline/gemini.py`, `tests/test_gemini.py`.

**Interfaces:**

- `PROMPT_VERSION = "v1"`
- `SCHEMA_VERSTEHEN`, `SCHEMA_LAGE`: von Hand geschriebene, flache JSON-Schemas (`type`, `properties`, `required`, `additionalProperties: False`, `enum` für Fallart, Symptom, Fakt, Merkmal, Stufe; keine `$ref`, kein `anyOf`). `symptom` darf der leere String sein.
  - Verstehen: `klar, sprache, fallart, symptom, wohnung_ids[], meldungen[{fakt, wert, bezug}], merkmale[]`
  - Lage: `reparatur_mindestens, gruende[{text, zitat}], ausweich_ungeeignet[{wohnung_id, grund, zitat}], sicherheit`
- `class GeminiKI(einstellungen, welt, client=None)` setzt `KI` um.
  - Ordner der Aufzeichnungen: `REPO / "aufzeichnungen"`, wenn `welt.ist_paket` falsch ist; sonst `einstellungen.privat_dir / "aufzeichnungen"`. Ist `privat_dir` bei einer Paket-Welt nicht gesetzt: `KIFehler("ARBIO_PRIVAT_DIR fehlt")`. **Nie wird bei einer Paket-Welt ins Repo geschrieben.**
  - Schlüssel: `sha256(PROMPT_VERSION + art + json.dumps(schluessel_dict, sort_keys=True, ensure_ascii=False))`, erste 24 Zeichen. `schluessel_dict` ist `ki_kontext.verstehen_schluessel(signal, welt)` bzw. der ganze Lage-Kontext.
  - Datei `<ordner>/<art>/<schluessel>.json` mit `{"schluessel", "modell", "aufgenommen", "antwort"}`.
  - Modus `abspielen`: Treffer zurückgeben, sonst `AufzeichnungFehlt`. Modus `aufnehmen`: Treffer zurückgeben, sonst live fragen und speichern.
  - Aufruf wie in Task 5: `response_mime_type="application/json"`, `response_json_schema`, `max_output_tokens=8000`, Wiederholung bei Überlast (`attempts=4, initial_delay=4.0, max_delay=30.0`), bei Server-Fehler oder 429 einmal mit dem Ausweichmodell. `thinking_config` nur, wenn Task 5 es bestätigt hat. Ist `finish_reason` nicht `STOP` oder das JSON ungültig: nichts speichern, `KIFehler`.
  - `verstehen` → `Verstaendnis` (leeres Symptom → `None`; unbekannte Wohnungs-IDs werden entfernt; bleibt keine und `signal.wohnung_id` fehlt → `klar=False`). `lage` → `Lagebeurteilung`; bei `KIFehler` gibt `lage` `None` zurück.
- System-Prompts (deutsch, im Code):
  - Verstehen: „Du übersetzt eine Nachricht aus dem Betrieb einer Ferienwohnungs-Firma in eine feste Struktur. Benutze nur Werte aus den gelieferten Listen. Nimm nur Wohnungen aus der Liste. Setze `klar` auf false, wenn unklar ist, um welche Wohnung oder welches Problem es geht. Melde nur Fakten, die ausdrücklich im Text stehen. Wiederhole keine Zahlenfolgen.“
  - Lage: „Du prüfst, ob die berechnete Dringlichkeit einer Reparatur zu diesem Gast passt. Du darfst sie nur anheben, nie senken. Jeder Grund braucht ein wörtliches Zitat aus dem gelieferten Kontext. Markiere eine Ausweichwohnung nur als ungeeignet, wenn der Kontext das belegt. Lege keine Beträge fest.“

- [ ] **Step 1: Failing tests** (Fake-Client: Objekt mit `models.generate_content(model, contents, config)`, das ein Objekt mit `.text`, `.candidates[0].finish_reason.name == "STOP"` und `.usage_metadata` liefert und Aufrufe zählt; `tmp_path` als Repo-Ersatz über einen Parameter oder `monkeypatch`):
  - `test_aufnehmen_dann_abspielen`: Modus `aufnehmen` → ein Aufruf, Datei entsteht. Zweiter Aufruf mit demselben Signal → kein weiterer Aufruf. Neuer `GeminiKI` im Modus `abspielen` → gleiches Ergebnis ohne Aufruf.
  - `test_abspielen_ohne_aufzeichnung`: wirft `AufzeichnungFehlt`.
  - `test_ungueltiges_json`: Fake liefert `"kein json"` → `KIFehler`, keine Datei.
  - `test_abgeschnitten`: `finish_reason.name == "MAX_TOKENS"` → `KIFehler`, keine Datei.
  - `test_unbekannte_wohnung_entfernt`: Antwort nennt `"unt-gibtsnicht"` → nicht in `wohnung_ids`.
  - `test_zahlenschutz_in_anfrage`: Signaltext `"Der Code 4471 geht nicht"` → der an den Fake übergebene Inhalt enthält `"[geheim]"` und nicht `"4471"`.
  - `test_schluessel_ohne_wechselnden_kontext`: zwei Signale mit gleichem Text, aber verschiedener `zeit` → dieselbe Aufzeichnung, ein Aufruf.
  - `test_paket_welt_schreibt_nie_ins_repo`: Welt-Attrappe mit `ist_paket=True`, `privat_dir=None` → `KIFehler`; mit `privat_dir=tmp_path` → Datei liegt unter `tmp_path`, nicht unter dem Repo-Ordner.
  - `test_lage_fehler_gibt_none`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(gemini): Verstehen und Lage mit Aufzeichnung außerhalb des Repos für Paket-Läufe`.

---

### Task 17: Haus-Vorgang

Spec: §3.3 (Regeln 4–7), §6 (Haus-Störung). Gruppe E. Braucht Task 13.

**Files:** Modify `pipeline/zuordnen.py`. Create `pipeline/workflows/gebaeude.py`, `tests/test_haus.py`.

**Interfaces:**

- `HAUS_SYMPTOME = {"kein_warmwasser", "keine_heizung", "kein_strom", "kein_internet"}`
- **`zuordnen`** (gleiche Signatur wie in Task 13), erweitert:
  - **Mehrere Häuser:** Die Wohnungen werden nach `welt.wohnung(w).haus` gruppiert. Jede Gruppe wird einzeln zugeordnet; `signal.vorgang_id` gilt nur für die Gruppe, zu deren Haus der Vorgang gehört.
  - **Regel 4:** `vs.fallart == "gebaeude"` → offener Haus-Vorgang mit gleichem Haus und Symptom, sonst neuer (`umfang="haus"`, `wohnung_ids` = die genannten Wohnungen, sonst leer; `haus_id` aus der ersten Wohnung oder aus `signal.daten["haus"]`). Danach bekommt jeder offene Wohnungs-Vorgang im Haus mit gleichem Symptom, dessen Wohnung `eigene_technik(…) is False` hat, `ursache = <Haus-Vorgang>`.
  - **Regel 5:** Wohnungs-Meldung mit Symptom in `HAUS_SYMPTOME`:
    - Gibt es einen offenen Haus-Vorgang für Haus und Symptom und `eigene_technik is False` → Wohnungs-Vorgang (bestehend oder neu) mit `ursache`.
    - Gibt es einen offenen Wohnungs-Vorgang einer **anderen** Wohnung im Haus mit gleichem Symptom und haben beide `eigene_technik is False` → neuer Haus-Vorgang, beide werden Kinder.
  - **Regel 6:** wie 5, aber `eigene_technik` ist bei einer der beiden `True` oder `None` → kein Haus-Vorgang; beide Vorgänge tragen sich gegenseitig in `verknuepft` ein.
  - Ein neuer Wohnungs-Vorgang wird vor dem neuen Haus-Vorgang angelegt (er bekommt die kleinere Nummer). Rückgabe: alle berührten Vorgänge, der Haus-Vorgang zuerst.
- **`trennen(v: Vorgang) -> None`** in `zuordnen.py`: `v.ursache = None`.
- **`workflows/gebaeude.py`** (`r = v.runde`):
  - `soll`: `objektbetreuung/hausverwaltung#r` (`aktion="auftrag"`, Ergebnis „Hausverwaltung kontaktieren, Plan und Dauer erfragen, hier eintragen“, Frist `v.eroeffnet_um + 15 min`). Bei `frist_abgelaufen` dafür: zusätzlich `objektbetreuung/nachhaken#r` (Frist `eroeffnet_um + 60 min`). Bei `frist_abgelaufen` für `nachhaken`: zusätzlich `objektbetreuung/leitung#r` (`aktion="frage"`, Ergebnis „Kein Plan nach 60 Minuten: über Geld oder Umzug entscheiden“). Bei `umfang_bestaetigt == "ja"`: für jede Reservierung, die heute in einer Wohnung des Hauses wohnt und nicht zu einem Kind-Vorgang gehört, `gast_info.ticket(…, "haus_stoerung")`. Bei `gebaeude_behoben == "ja"`: nur noch diese Gast-Tickets mit Code `behoben`.
  - `erledigt`: `objektbetreuung/hausverwaltung#r` und `nachhaken`, sobald `gebaeude_behoben` gesetzt ist; Fragen mit Antwort; Schlüssel mit `erledigt=ja`.
  - `meldet`: `objektbetreuung/hausverwaltung…` mit Text → `[Meldung("antwort", text, schluessel)]`.
  - `folgen`: bei `gebaeude_behoben == "ja"` für jedes Kind (`k.vorgaenge`, `ursache == v.id`), dessen `defekt` noch `ja` ist: `(kind.id, Meldung("defekt", "nein", kind.wohnung_ids[0]))`. Der Kern trägt sie mit Rolle `system` ein.
  - `abgeschlossen`: `gebaeude_behoben == "ja"`.
  - `FAKTEN = {"gebaeude_behoben", "umfang_bestaetigt", "defekt"}`

- [ ] **Step 1: Failing tests** (Miniwelt, Pipeline wie in Task 13, Start `2026-11-28T08:00`):
  - `test_zweite_wohnung_macht_haus_vorgang`: 08:15 Gast R9 (`N2`) `kein_warmwasser`; 09:00 Gast R8 (`N1`) `kein_warmwasser`. Drei Vorgänge; der dritte hat `umfang == "haus"`, `fallart == "gebaeude"`; V1 und V2 haben `ursache == 3`. `handwerker/auftrag#1` von V1 ist `zurueckgezogen`, `zugesagt(1) == 0`. V1 hat ein Ticket `gaestekommunikation/info/{R9}/haus_stoerung#1`. V3 hat `objektbetreuung/hausverwaltung#1`.
  - `test_kein_zeitfenster`: zweite Meldung erst um 23:40 → trotzdem Haus-Vorgang (solange der erste offen ist).
  - `test_eigene_therme_bleibt_getrennt`: `N2` meldet `keine_heizung`, danach `N3` (anderes Haus, eigene Therme) → zwei Wohnungs-Vorgänge, kein Haus-Vorgang, kein `ursache`.
  - `test_unbekannte_technik_nur_verknuepft`: `M1` und `M2` melden `kein_warmwasser` (Feld leer) → zwei Vorgänge, `verknuepft` gegenseitig, kein Haus-Vorgang.
  - `test_mail_hausverwaltung`: Signal Rolle `hausverwaltung` mit `verstanden={"fallart": "gebaeude", "symptom": "keine_heizung", "meldungen": []}` und `wohnung=N1`; danach meldet R9 (`N2`) `keine_heizung` → der Wohnungs-Vorgang bekommt sofort `ursache`, es entsteht nie ein Handwerker-Auftrag.
  - `test_haus_behoben_schliesst_kinder`: `gebaeude_behoben=ja` (Rolle `hausverwaltung`) → Kinder haben `defekt == "nein"`, Gast-Info `behoben`, alle drei Vorgänge `erledigt`.
  - `test_eskalation_60_min`: ohne Antwort 61 Minuten vorspulen → Ticket `objektbetreuung/leitung#1` vorhanden.
  - `test_trennen`: `trennen(v1)` und `durchrechnen` → V1 hat wieder einen Handwerker-Auftrag.
  - `test_zwei_haeuser_in_einer_nachricht`: `vs.wohnung_ids = [N2, N3]` → zwei Vorgänge, je einer pro Haus.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren. `tests/test_kern.py` muss weiter grün sein.
- [ ] **Step 4:** Tests grün. **Commit** `feat(haus): Haus-Vorgang als Eltern, Kinder statt Zusammenführen`.

---

### Task 18: Workflow „Nicht sauber“

Spec: §6. Gruppe E. Braucht Task 13.

**Files:** Create `pipeline/workflows/nicht_sauber.py`, `tests/test_nicht_sauber.py`.

**Interfaces:**

- `soll` (`w = v.wohnung_ids[0]`, `r = v.runde`):
  - `v.wert("defekt", w) == "ja"`: `reinigung/nacharbeit#r` (`aktion="auftrag"`, Details `an=<Reinigung der Stadt>, wohnung=w`, Ergebnis „Wohnung nacharbeiten und mit neuem Scan bestätigen“). Frist: 3 Stunden vor 15:00 am Tag der nächsten Anreise (`kalender.naechste_anreise(w, heute)`), also 12:00; ohne Anreise `eroeffnet_um + 24 h`; wohnt gerade ein Gast dort: `seit("defekt", w) + 2 h` und zusätzlich `gast_info.ticket(…, "wir_klaeren")`.
  - `== "nein"`: nur `gast_info` mit Code `behoben`, falls ein Gast da ist.
- `erledigt`: die Nacharbeit bei `v.wert("bezugsfertig", w) == "ja"` oder `erledigt=ja`.
- `folgen`: `bezugsfertig == "ja"` und `defekt == "ja"` → `[(v.id, Meldung("defekt", "nein", w))]` (der Kern trägt mit Rolle `system` ein).
- `meldet`: `[]`. `abgeschlossen`: `defekt == "nein"`. `FAKTEN = {"defekt", "bezugsfertig"}`.

- [ ] **Step 1: Failing tests** (Miniwelt, Start `2026-12-05T10:00`):
  - `test_scan_nacharbeit`: `eingang.scan(scan_nacharbeit.json, M2, …)` → ein Vorgang `nicht_sauber`, Ticket `reinigung/nacharbeit#1` `ausgefuehrt`, Detail `an == "Putzteam Süd"`, Frist `t("2026-12-06T12:00")` (Anreise R4 am 06.12.).
  - `test_scan_bereit_schliesst`: danach `scan_bereit.json` für `M2` → Stand `bezugsfertig == "ja"`, Nacharbeit `erledigt`, Vorgang `erledigt`.
  - `test_bereit_ohne_vorgang_macht_nichts`: `scan_bereit.json` für eine Wohnung ohne Vorgang → kein Vorgang.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests grün. **Commit** `feat(workflows): Nicht sauber mit Scan-Bestätigung`.

---

### Task 18a: Selbst repariert und Folgeaufgaben

Spec: §6.2, §6.4. Gruppe E. Braucht Task 13. Ändert nur die eigene Datei; die Haken im Kern gibt es seit Task 13.

**Files:** Modify `pipeline/workflows/selbsthilfe.py` (Platzhalter aus Task 9 ersetzen). Create `tests/test_selbsthilfe.py`.

**Interfaces** (`r = v.runde`, `w = v.wohnung_ids[0]`; „vom Gast behoben“ heißt: der geltende `defekt`-Eintrag hat Wert `nein` und Rolle `gast`, und weder `v.ursache` noch `ursache_extern` ist gesetzt):

- `rueckfrage(v, k) -> list[SollTicket]`: Gilt `defekt == "ja"` und gibt es im Tagebuch einen Eintrag `defekt=nein` von Rolle `gast`, der später gemeldet wurde als der geltende Eintrag, oder ist `gast_meldet_behoben == "ja"`: `handwerker/rueckfrage#r` (`aktion="frage"`, Ergebnis „Gast meldet: geht wieder. Termin absagen oder trotzdem kommen?“). Sonst `[]`.
- `tickets(v, k) -> list[SollTicket]` (wird nur bei `defekt == "nein"` aufgerufen): vom Gast behoben und `handwerker_unterwegs == "ja"` → `handwerker/absage#r` (`aktion="auftrag"`, `endgueltig=True`, Ergebnis „Einsatz absagen, die Anfahrt wird berechnet“) und `finanzen/anfahrt#r` (`aktion="buchung"`, `eltern="handwerker/absage#r"`, `buchungsart=ausgabe`, Betrag `preise["anfahrt"]`). Sonst `[]`.
- `erledigt(v, k) -> set[str]`: die Rückfrage, sobald `v.wert("antwort", schluessel)` gesetzt ist.
- `folgeaufgaben(v, k) -> list[tuple[str, str, datetime | None]]` (Abteilung, Text, fällig):
  - vom Gast behoben: `("gaestekommunikation", f"Beim Gast nachfragen, ob es weiter funktioniert ({v.symptom})", v.seit[("defekt", w)] + 4 h)` und `("reinigung", f"Bei der nächsten Reinigung prüfen: {v.symptom}", None)`
  - `v.runde >= 2`: `("objektbetreuung", f"Ursache klären: {v.symptom} zum {v.runde}. Mal in dieser Wohnung", None)`

- [ ] **Step 1: Failing tests** (Pipeline wie in Task 13, Start `2026-12-03T08:55`, `stufe2=False`):
  - `test_gast_entwarnt_bestaetigten_defekt`: 09:00 Gast R1 `dusche_defekt`, `defekt=ja`; 09:30 Handwerker (`vorgang=1`) `defekt=ja`; 10:00 Gast `defekt=nein` → Stand `ja`; Ticket `handwerker/rueckfrage#1` `ausgefuehrt`; Auftrag unverändert. `p.erledigt("V1/handwerker/rueckfrage#1", "komme trotzdem")` → Rückfrage `erledigt`.
  - `test_absage_kostet_anfahrt`: 09:00 Gast R1 `geraet_defekt`, `defekt=ja`; 09:30 Handwerker `[["handwerker_unterwegs", "ja"]]`; 09:40 Gast `defekt=nein`. Auftrag `zurueckgezogen`; `zugesagt(1) == 0`; `handwerker/absage#1` `erledigt`; `gebucht(1) == 180`; keine Zeile `BLOCKER`; Vorgang `erledigt`.
  - `test_folgeaufgaben_nach_selbstreparatur`: danach `len(p.folgeaufgaben) == 2`; Abteilungen `{"gaestekommunikation", "reinigung"}`; die erste ist fällig um `t("2026-12-03T13:40")`; beide `wohnung_id == M1`, `aus_vorgang == 1`; zwei Zeilen `FOLGE`.
  - `test_ohne_handwerker_unterwegs_keine_anfahrt`: wie `test_doch_heile` aus Task 13 → `gebucht(1) == 0`, kein Ticket `absage`.
  - `test_wiederkehr_ist_runde_2`: nach der Selbstreparatur 15:00 Gast `defekt=ja` → `v.runde == 2`, Ticket `handwerker/auftrag#2`.
  - `test_ursache_klaeren_ab_runde_2`: Runde 2 durch den Handwerker beendet → eine Folgeaufgabe der `objektbetreuung`, deren Text mit `"Ursache klären"` beginnt.
  - `test_therme_reset_kein_abschluss`: 09:00 Gast `therme_stoerung`; 09:20 Gast `defekt=nein` → Rückfrage an den Handwerker vorhanden, Vorgang `offen`, keine Folgeaufgabe.
  - `test_extern_keine_nachsorge`: der Lauf `test_externe_ursache` aus Task 13 → `p.folgeaufgaben == []`.
  - `test_fruehere_meldungen`: nach zwei abgeschlossenen Vorgängen verschiedener Fallart zur selben Wohnung ist `p.fruehere_meldungen(M1, ausser=2) == 1`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Alle Tests grün. **Commit** `feat(selbsthilfe): Entwarnung durch den Gast, Absage mit Anfahrt, Folgeaufgaben`.

---

### Task 18b: Storno-Kette, Weg-Wechsel, nächster Gast

Spec: §4.2 (Gast hilft sich selbst), §4.3, §6.3. Gruppe E. Braucht Task 13.

**Files:** Modify `pipeline/workflows/storno.py` (Platzhalter aus Task 9 ersetzen). Create `pipeline/workflows/anreise_gefaehrdet.py`, `tests/test_storno.py`.

**Interfaces** (`r = v.runde`, `w = v.wohnung_ids[0]`, `weg = v.wert("weg")`):

- **Nach der Reparatur** (`v.wert("defekt", w) == "nein"`) gibt `storno.tickets` nur noch das Verkürzen und die Erstattung zurück (falls es sie gab): keine Sperre, keine Überbrückung, kein Angebot. So endet die Sperre mit der Reparatur, die Erstattung bleibt.
- **`storno.tickets(v, k)`** bei `weg == "storno"` (die Reservierung ist der Bezug des Stand-Schlüssels `("storno_zustimmung", <res>)`, sonst `v.dringlichkeit.reservierung_id`; `res = k.kalender.reservierung(…)`, `z = v.wert("storno_zustimmung", res.id)`):
  - immer: `objektbetreuung/ueberbrueckung#r` (`aktion="auftrag"`, Ergebnis „Überbrückung für den Gast organisieren (Ersatzgerät, Hotel oder Teilerstattung laut Katalog)“)
  - `z is None`: `gaestekommunikation/storno_angebot/{res.id}#r` (`aktion="angebot"`, Frist `v.seit[("weg", "")] + 30 min`, Text aus Vorlage `storno_angebot`). Bei `frist_abgelaufen` dafür: `gaestekommunikation/nachfassen_storno/{res.id}#r` (`aktion="auftrag"`, Ergebnis „Gast anrufen und Antwort zum Storno-Angebot einholen“).
  - `z == "ja"`, mit `neu = min(res.abreise, v.seit[("storno_zustimmung", res.id)].date() + 1 Tag)` und `rest = (<Abreise vor dem Verkürzen> - neu).days`:
    - `zentrale_planung/verkuerzen/{res.id}#r` (`aktion="verkuerzen"`, `endgueltig=True`, Details `res`, `abreise=neu`)
    - `reinigung/abreise_vorziehen#r` (`aktion="auftrag"`, `eltern` Verkürzen, Details `an=<Reinigung der Stadt>`, `datum=neu`)
    - `gaesteservice/erstattung/{res.id}#r` (`aktion="erstattung"`, `eltern` Verkürzen, Betrag `rest * res.nachtpreis`, ohne Nachtpreis `betrag_offen=True`, Ergebnis „Restnächte erstatten: {rest}“). Braucht immer eine Freigabe (Task 7).
    - `zentrale_planung/sperre#r` (`aktion="sperre"`, `eltern` Verkürzen, Details `wohnung=w`, `von=neu`, `bis` = nächste Anreise nach `neu`, sonst `neu + 14 Tage`)
    - `gast_info.ticket(…, "storno_bestaetigt")`

    Die ursprüngliche Abreise steht nach dem Ausführen nicht mehr im Kalender. Deshalb merkt sich das Modul nichts selbst, sondern liest sie aus dem Beleg des Verkürzen-Tickets (`v.tickets[…].beleg`, ISO-Datum), falls es schon ausgeführt ist, sonst aus `res.abreise`.
  - `z == "nein"`: nur die Überbrückung.
- **`storno.tickets(v, k)`** bei `weg == "entschaedigen"`: Die Reservierung ist der Bezug des Stand-Schlüssels `("gast_selbsthilfe", <res>)`. `gaesteservice/erstattung/{res}#r` (`aktion="erstattung"`, Betrag `float(auslage_eur)` falls gemeldet, sonst `betrag_offen=True`, Ergebnis „Auslage des Gastes prüfen und entscheiden“) und `gast_info.ticket(…, "wir_klaeren")`.
- `storno.erledigt(v, k)`: das Storno-Angebot, sobald `z` nicht `None` ist.
- `storno.folgen(v, k)`: `[]`.
- `storno.folgevorgaenge(v, k)`: ist `v.kette` gesetzt und `v.kette.gefaehrdet` → `[{"fallart": "anreise_gefaehrdet", "symptom": v.symptom, "wohnung_ids": [w], "meldungen": [Meldung("betrifft_res", v.kette.naechste_res), Meldung("anreise", v.kette.naechste_anreise.isoformat()), Meldung("reparatur_fruehestens", …)]}]`, sonst `[]`.
- **`anreise_gefaehrdet.py`** (`res = v.wert("betrifft_res")`):
  - `soll`: hat der Eltern-Vorgang `defekt == "nein"`, leer. Sonst `zentrale_planung/vorab_loesung/{res}#1` (`aktion="frage"`, Ergebnis „Anreise am {TT.MM.} gefährdet, Reparatur frühestens {TT.MM.}. Gast vorab umbuchen oder informieren.“, Frist = Anreisetag 15:00 minus 48 Stunden)
  - `erledigt`: die Frage, sobald eine `antwort` vorliegt. `meldet`: `[Meldung("antwort", text, schluessel)]`.
  - `folgen`: `[]`. `abgeschlossen`: Antwort liegt vor, oder der Eltern-Vorgang (`k.vorgaenge[v.ursache]`) hat `defekt == "nein"`.
  - `FAKTEN = {"betrifft_res", "anreise", "reparatur_fruehestens"}`

- [ ] **Step 1: Failing tests** (Pipeline wie in Task 13, Start `2026-12-03T08:55`, `stufe2=False`. Vorbereitung `voll()`: Buchung auf `M2` vom 04. bis 06.12. einliefern, dann 09:00 Gast R1 `dusche_defekt`; danach 09:30 Handwerker `[["reparatur_fruehestens", "2026-12-08"]]`):
  - `test_storno_angebot`: nach `voll()`: `v.wert("weg") == "storno"`; `v.weg.kosten == (("Erstattung Restnächte: 3", 360.0),)`; Tickets `gaestekommunikation/storno_angebot/{R1}#1` (`ausgefuehrt`, Frist `t("2026-12-03T10:00")`), `objektbetreuung/ueberbrueckung#1` und `handwerker/auftrag#1` vorhanden.
  - `test_naechster_gast_bekommt_vorgang`: nach `voll()` gibt es `p.vorgaenge[2]` mit `fallart == "anreise_gefaehrdet"`, `ursache == 1`, Ticket `zentrale_planung/vorab_loesung/{R12}#1` mit Frist `t("2026-12-07T15:00")`.
  - `test_schweigen`: `p.vorspulen(t("2026-12-03T10:01"))` → Ticket `gaestekommunikation/nachfassen_storno/{R1}#1`.
  - `test_annahme_kette`: 09:40 Gast `[["storno_zustimmung", "ja"]]`. Angebot `erledigt`; Verkürzen `erledigt`, die Reservierung R1 endet im Kalender am 04.12.; `reinigung/abreise_vorziehen#1` `ausgefuehrt`; Erstattung `wartet_freigabe` mit `betrag_eur == 240` und `freigabe_bei == "gaesteservice"`; Sperre `ausgefuehrt`, `p.kalender.belegung(M1, date(2026,12,4), date(2026,12,9)) == "gesperrt (V1)"`. Ein zweites `durchrechnen` ändert nichts (Betrag bleibt 240).
  - `test_sperre_endet_mit_reparatur`: danach `p.freigeben(…erstattung…)` und `p.erledigt(…erstattung…)`; am 08.12. 10:00 Handwerker `defekt=nein` → Sperre `zurueckgezogen`, Kalender frei, Erstattung weiter `erledigt`, V1 und V2 `erledigt`.
  - `test_erstattung_ueberlebt_reparatur`: wie zuvor, aber ohne Freigabe → nach `defekt=nein` ist die Erstattung weiter `wartet_freigabe` und V1 bleibt `offen`.
  - `test_ablehnung`: Gast `storno_zustimmung=nein` → Angebot `erledigt`, kein Verkürzen, Überbrückung und Auftrag bleiben.
  - `test_ruecknahme_wenn_ausweich_auftaucht`: vor einer Antwort `eingang.kalender(…, "storno", reservierung=<die Buchung auf M2>)` → `v.wert("weg") == "umzug"`, Storno-Angebot `zurueckgezogen`, Hold und Umzugsangebot vorhanden.
  - `test_weg_wechsel_selbsthilfe` (ohne `voll()`): 09:00 Gast R1 `dusche_defekt` → Weg `umzug`. 09:20 Gast `[["gast_selbsthilfe", "hotel"], ["auslage_eur", "150"]]` → `v.wert("weg") == "entschaedigen"`; Hold und Angebot `zurueckgezogen`; `p.kalender.belegung(M2, date(2026,12,3), date(2026,12,6)) is None`; `gaesteservice/erstattung/{R1}#1` `wartet_freigabe`, `betrag_eur == 150`; `v.dringlichkeit.gast_da is False`; Auftrag-Frist `t("2026-12-09T12:00")`; genau zwei Zeilen `WEG` (`– → umzug`, `umzug → entschaedigen`).
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Alle Tests grün. **Commit** `feat(storno): Storno-Angebot als Standardweg, Weg-Wechsel, Vorgang für den nächsten Gast`.

---

### Task 19: Szenarien, Aufnahme, Repo-Wächter

Spec: §10, §11, §13. Allein. Braucht Tasks 14–18b.

**Files:** Create `szenarien/{doch_heile,chaos,schweigen,haus,scan_nacharbeit,baby_nachts,notfall_eigentuemer,externe_ursache,selbst_repariert,haus_voll_storno,weg_wechsel}.json`, `tests/test_szenarien.py`, `tests/test_repo_sauber.py`.

**Interfaces:**

- **Szenario-Dateien** im Format aus Task 14, alle mit `verstanden`, außer den genannten Freitext-Schritten. Inhalte nach Spec §13:
  - `doch_heile`: Gast S14 „Fernseher kaputt“ (`geraet_defekt`), 20 Minuten später „war nur der Stecker“.
  - `chaos`: Dusche; Handwerker `defekt=ja`, Gast `defekt=nein`; Teil nötig; „Lager A“ `ja`, „Lager B“ `nein`; derselbe Klick `erledigt` zweimal; Handwerker `defekt=nein`; später Gast `defekt=ja`.
  - `schweigen`: Dusche, danach nur `"uhr": true` 31 Minuten später.
  - `haus`: Mail (`"mail": 0`, Rolle `hausverwaltung`, `verstanden` mit `fallart: gebaeude`, `symptom: keine_heizung`, `"wohnung": "S04"`), Gast S04 `keine_heizung`, Gast S01 `keine_heizung`. Start `2026-11-28T08:00`.
  - `scan_nacharbeit`: die zwei Scans aus Task 18.
  - `baby_nachts`: Start `2026-12-02T23:00`, `"stufe2": true`, **ein Freitext-Schritt ohne `verstanden`**: Gast S14 um 23:10: „Unsere Dusche geht nicht. Wir können mit dem Baby nachts nicht umziehen.“
  - `notfall_eigentuemer`: Start Sa `2026-11-28T10:00`, Gast S01 `keine_heizung` (`N3` in der Miniwelt), zuerst meldet die Objektbetreuung `eigentuemer_limit_eur=300` und `eigentuemer_erreichbar=nein`, danach der Handwerker `kosten_eur=450`.
  - `externe_ursache`: die Schritte aus `test_externe_ursache` (Task 13), Gast über `"wohnung": "S14"`.
  - `selbst_repariert`: Start `2026-11-30T09:00`. Teil a: Gast in Wohnung S01 meldet `therme_stoerung`, 20 Minuten später `defekt=nein` („Reset hat geholfen“). Teil b: Gast in Wohnung S06 meldet `geraet_defekt`, Handwerker `handwerker_unterwegs=ja`, Gast `defekt=nein`. Die Gäste nur über `"wohnung"` ansprechen, nicht über `"reservierung"`.
  - `haus_voll_storno`: die Schritte aus `test_annahme_kette` und `test_sperre_endet_mit_reparatur` (Task 18b), samt Freigabe und Erledigung der Erstattung; die Buchung über `"kalender": {"art": "buchung", "wohnung": "S06", …}`.
  - `weg_wechsel`: die Schritte aus `test_weg_wechsel_selbsthilfe` (Task 18b).
- **`tests/test_szenarien.py`:** ein Test je Szenario auf der Miniwelt, mit den Prüfungen aus Spec §13 „Erwartet“. Konkret mindestens:
  - `doch_heile`: `zugesagt(1) == 0`, Vorgang `erledigt`.
  - `chaos`: Stand `teil_im_lager == "ja"`, genau eine Zeile `WIDERSPR` zum Lager und eine zum Gast, `runde == 2`, Ticket `handwerker/auftrag#2` vorhanden, keine Buchung doppelt (`len` der Obligo-Buchungen == 2).
  - `schweigen`: `reparatur == "hoch"`, Ticket `nachfassen` vorhanden.
  - `haus`: genau ein Vorgang mit `umfang == "haus"`; der Vorgang zu S04 hat `ursache`; der zu S01 nicht; im Vorgang zu S04 war nie ein Ticket `handwerker/auftrag#1` im Status `ausgefuehrt`.
  - `notfall_eigentuemer`: Auftrag `wartet_freigabe` mit `freigabe_bei == "objektbetreuung (Rufbereitschaft)"`, Betrag 570 (450 plus Zuschlag 120), Ticket `objektbetreuung/eigentuemer_info#1` vorhanden, kein Ticket `eigentuemer_anruf`.
  - `externe_ursache`: Weg am Ende `extern`, `zugesagt(1) == 0`, Vorgang `erledigt`.
  - `selbst_repariert`: Vorgang zu S01 `offen` mit Ticket `handwerker/rueckfrage#1`; Vorgang zu S06 `erledigt`, `gebucht == 180`, zwei Folgeaufgaben an der Wohnung S06.
  - `haus_voll_storno`: Erstattung 240 `erledigt`, Sperre am Ende `zurueckgezogen`, zwei Vorgänge, beide `erledigt`.
  - `weg_wechsel`: genau zwei Zeilen `WEG`, Hold `zurueckgezogen`, Erstattung 150 `wartet_freigabe`.
  - `test_neue_szenarien_auf_paket` (`@pytest.mark.paket`): `externe_ursache`, `haus_voll_storno` und `weg_wechsel` laufen auf dem Paket ohne Fehler durch und enden mit demselben Weg wie auf der Miniwelt.
  - `baby_nachts` (spielt aus `aufzeichnungen/` ab; bis zur Aufnahme mit `pytest.mark.skipif` übersprungen, wenn der Ordner `aufzeichnungen/verstehen` leer ist): Fallart `defekt`; `STUFEN.index(reparatur) <= STUFEN.index("mittel")`; jeder Grund in `d.grund` nach „Lagebeurteilung:“ enthält ein Zitat, das in `v.nachrichten` oder im Kontext vorkommt.
- **`tests/test_repo_sauber.py`:**
  - `test_env_nicht_verfolgt`: `git ls-files` (ausgeführt in `backend/`, also nur Dateien unter `backend/`) enthält weder `.env` noch einen Pfad mit `reviews/`.
  - `test_erfundene_daten_markiert`: jede JSON-Datei direkt unter `beispieldaten/` hat `_hinweis`; `beispieldaten/miniwelt/MINIWELT.md` existiert.
  - `test_kein_pakettext_im_repo` (`@pytest.mark.paket`): sammelt aus dem Paket alle `guest.fullName`, alle `profile.name` der Wohnungen und Anlagen, alle Namen aus `people.json` mit Typ `Employee`, `Technician`, `Owner`, `Cleaner`, alle Codes aus `smart_locks.json`, und von jeder Nachricht, Mail und jedem Ereignis die ersten 40 Zeichen (nur Texte ab 25 Zeichen). Durchsucht alle Dateien aus `git ls-files` (Text, UTF-8, Fehler überlesen). Erwartet null Treffer. Bei Treffern nennt die Fehlermeldung nur Datei und Zeile, **nicht den Treffertext**.

- [ ] **Step 1:** Szenario-Dateien und Tests schreiben.
- [ ] **Step 2:** Tests ausführen; alle außer `baby_nachts` müssen grün werden. Schlägt `test_kein_pakettext_im_repo` an: die Fundstellen dem Koordinator melden, nichts selbst umschreiben, was nicht zu diesem Task gehört.
- [ ] **Step 3: Aufnahme** (keine Rückfrage nötig):
  - Miniwelt (wird committet, enthält nur erfundene Texte): `GEMINI_MODUS=aufnehmen python -m pipeline szenario baby_nachts --welt mini`. Das sind zwei Aufrufe (Verstehen, Lage).
  - Paket (bleibt privat): `GEMINI_MODUS=aufnehmen python -m pipeline szenario baby_nachts --welt paket`, danach prüfen, dass die Dateien unter `ARBIO_PRIVAT_DIR/aufzeichnungen` liegen und `git status` nichts Neues außer `aufzeichnungen/` der Miniwelt zeigt.
  - Für den Pitch drei bis fünf freie Sätze, die Jonas zeigen will, einmal über `python -m pipeline live --welt paket` eingeben; sie landen ebenfalls privat.
- [ ] **Step 4:** `.venv/bin/pytest -q` ohne Netz komplett grün (`GEMINI_MODUS=abspielen`). **Commit** `feat(szenarien): elf Szenarien, Aufzeichnungen der Miniwelt, Repo-Wächter`.

---

### Task 20: Sonderweg (Stufe 3, optional)

Spec: §5.2. Parallel zu Task 21. Nur bauen, wenn nach Task 19 Zeit bleibt. Ohne diesen Task gilt das Ticket `objektbetreuung/ueberbrueckung` aus Task 18b.

**Files:** Create `pipeline/katalog.py`, `pipeline/workflows/sonderweg.py`, `tests/test_sonderweg.py`. Modify `pipeline/ki.py` (Methode ergänzen), `pipeline/gemini.py` (Methode ergänzen), `pipeline/kern.py` (ein Aufruf in `durchrechnen`).

**Interfaces:**

- `katalog.py`: `@dataclass(frozen=True) class KatalogAktion(name, abteilung, aktion, ergebnis, geld: bool, preis: str | None)` und `KATALOG: dict[str, KatalogAktion]` mit genau: `ersatzgeraet_bringen` (objektbetreuung, `auftrag`, kein Geld), `techniker_zuschlag` (handwerker, `auftrag`, Geld, Preis `anfahrt`+`zuschlag`), `hotel_nacht` (zentrale_planung, `hotel`, Geld, Preis `hotel_nacht`), `reststornierung_anbieten` (gaestekommunikation, `erstattung`, Geld, Betrag offen), `engmaschig_informieren` (gaestekommunikation, `auftrag`), `eigentuemer_fragen` (objektbetreuung, `frage`).
- `KI.sonderweg(self, kontext: dict) -> list[tuple[str, str]]` (Name, Begründung). `KeineKI` und `FesteKI` geben `[]` zurück (`FesteKI` bekommt den Parameter `sonderwege: dict[str, list[tuple[str, str]]] = {}`, Schlüssel `kontext["symptom"]`). `GeminiKI.sonderweg` wie `lage`, Schema `{schritte[{aktion, begruendung}]}`, Art `sonderweg`.
- `workflows/sonderweg.py`: `tickets(v, k) -> list[SollTicket]` liest `v.wert("sonderweg")` (JSON-Liste von Namen) und baut je Name ein Ticket `f"{abteilung}/sonderweg/{name}#{v.runde}"`. Bei `geld`: Betrag aus den Preisen oder `betrag_offen=True`, darunter ein Finanz-Ticket `finanzen/obligo/{name}#r` (`aktion="buchung"`, `buchungsart=obligo`), außer bei `erstattung`.
- Kern, in `durchrechnen` nach Schritt 5: Enthält das Soll `objektbetreuung/ueberbrueckung#r` und ist `v.wert("sonderweg")` nicht gesetzt: `schritte = self.ki.sonderweg(kontext)`. Gültige Namen als System-Meldung `sonderweg` eintragen (Rolle `gemini`), Protokoll `LAGE` mit den Begründungen, unbekannte Namen `IGNORIERT`. Das Soll wird um `sonderweg.tickets(v, k)` ergänzt; das Ticket `ueberbrueckung` bleibt bestehen, damit ein Mensch den Vorschlag sieht.

- [ ] **Step 1: Failing tests:**
  - `test_katalog`: genau sechs Aktionen; `hotel_nacht.geld is True`.
  - `test_tickets_aus_fakt`: Stand `sonderweg = '["ersatzgeraet_bringen", "techniker_zuschlag", "quatsch"]'` → zwei Tickets plus ein Obligo (300 €); `quatsch` fehlt.
  - `test_kern_sonderweg` (Gast R1 auf `M1` meldet `keine_heizung` am Sa 05.12. 14:00, vorher Buchung auf `M2` für 05.–06.12., damit kein Ausweich frei ist; Handwerker nicht erreichbar, `FesteKI(sonderwege={"keine_heizung": [("ersatzgeraet_bringen", "Heizlüfter hilft sofort"), ("fliegender_teppich", "…")]})`): Ticket `objektbetreuung/sonderweg/ersatzgeraet_bringen#1` `ausgefuehrt`, eine Zeile `IGNORIERT`, Ticket `ueberbrueckung` weiter vorhanden, zweites `durchrechnen` ruft die KI nicht erneut auf.
  - `test_geld_wartet_auf_freigabe`: `techniker_zuschlag` (300 €) → `wartet_freigabe`.
- [ ] **Step 2:** Tests ausführen, sie müssen fehlschlagen.
- [ ] **Step 3:** Implementieren. Alle bisherigen Tests bleiben grün.
- [ ] **Step 4:** **Commit** `feat(sonderweg): Vorschlag aus festem Katalog`.

---

### Task 21: README zum Verstehen

Parallel zu Task 20.

**Files:** Create `README.md`.

- [ ] **Step 1:** README auf Deutsch, ohne Fachjargon, ohne Paket-Inhalte. Inhalt:
  1. Was die Pipeline tut, in fünf Sätzen (die Kernsätze der Spec).
  2. Start: `uv venv --python 3.12 && uv pip install -e ".[dev]"`, `.venv/bin/pytest -q`, `python -m pipeline szenario dusche --schritt`.
  3. Die drei Akte, je mit der einen Zeile, auf die man im Baum achten soll.
  4. Die Befehle der Konsole (Tabelle aus Spec §12).
  5. Wo was liegt (Ordner), und was erfunden ist.
  6. Mit dem echten Datenpaket: `.env` mit `ARBIO_PACK_DIR` und `ARBIO_PRIVAT_DIR`, `--welt paket`. Hinweis: Das Paket und alles, was daraus entsteht, bleibt außerhalb des Repos.
  7. Andocken für Voice und Scan: `eingang.transkript`, `eingang.scan`, `Pipeline.einliefern`.
- [ ] **Step 2:** Jede Befehlszeile aus dem README einmal ausführen.
- [ ] **Step 3:** `.venv/bin/pytest -q` (mit Paket: auch `test_kein_pakettext_im_repo`). **Commit** `docs: README zum Verstehen und Starten`.
