# Zusammenführen: Backend (Ebene 3) + Voice-Agent + Dashboard

Stand: 28.11.2026, 23:30. **Abgabe: 29.11., 07:00.** Dieses Dokument hat Vorrang vor dem Bauplan, wo es um Reihenfolge, Umfang und die Verbindung zu `voice-agent/` geht.

## 1. Was es gibt

| Teil | Ordner | Stand |
|---|---|---|
| Voice-Agent (Ebene 1) | `voice-agent/` | läuft: Telefon, Web-Telefon `/phone`, Textmodus, Gemini mit Tools, eigener einfacher Fall-Speicher `app/cases/store.py`, Ereignis-Strom `/api/events/stream` |
| Dashboard (Frontend) | `arbioos-dashboard_1.html`, ausgeliefert über `voice-agent/app/dashboard/` | läuft: fertiges React-Bündel, wird live aus den Ereignissen des Fall-Speichers gefüllt (`live.js`) |
| Room-Scan | `room-scan/` | läuft: liefert `check.json` |
| **Backend (Ebene 3)** | `backend/` | **nur Spec (Fassung 4), Bauplan, `ABDECKUNG.md`. Kein Code.** |

## 2. Die Verbindung: eine Brücke, keine Umbauten

Der Voice-Agent und das Dashboard bleiben, wie sie sind. Ihre Verträge (`app/cases/store.py`, Tool-Signaturen in `app/brain/tools.py`) werden nicht geändert.

```
Gast ──► Voice-Agent (Tools) ──► BRÜCKE ──► Pipeline.einliefern(signal)      backend/pipeline
                                   │              │ Vorgang, Abteilungstickets, Protokoll
                                   ▼              ▼
                    cases.store (create_case, add_action, update_action)  ◄── Spiegel
                                   │
                                   ▼  Ereignisse (wie bisher)
                         /ops  und  /dashboard
Room-Scan check.json ──► Pipeline.einliefern   ·   Klicks im Dashboard ──► Pipeline.aktion / fakt
```

**Brücke:** neue Datei `voice-agent/app/bruecke.py`. Das Backend wird in die Umgebung des Voice-Agents installiert (`pip install -e ../backend`).

1. **Hinweg (Tool → Signal).** Die Tools, die heute direkt Fälle und Jobs anlegen (`_case`, `_act`, `_create_job`, `move_cleaning`, `relocate_guest`, `handle_emergency`, `offer_goodwill`, `inform_next_guest`, `update_lexikon`, `confirm_resolution`), melden stattdessen ein **vorverstandenes Signal** an die Pipeline: Quelle `voice`, Rolle `gast`, Reservierung und Wohnung aus dem `CallContext`, Fallart, Objekt und Meldungen aus den Tool-Argumenten. Kein zusätzlicher Gemini-Aufruf im Gespräch, die Antwortzeit bleibt.
2. **Rückweg (Vorgang → Fall).** Nach jedem `einliefern`, `aktion`, `fakt` und `vorspulen` spiegelt die Brücke den Zustand in den Fall-Speicher:
   - Vorgang → Fall (`create_case` einmal, danach `update_case`): `type` = Fallart, `priority` aus der Reparatur-Dringlichkeit (dringend → urgent, hoch → high, mittel → medium, niedrig → low), `summary` = Titel plus Weg, `team` = führende Abteilung.
   - Abteilungsticket → Aktion (`add_action` einmal je Ticket-ID, danach `update_action`): `kind` aus der Aktion (auftrag/termin → `job`, nachricht → `sms`, Freigabe → `approval_request`, Buchung/Lager → `note`), `target` = Abteilung oder Person, `text` = geschuldetes Ergebnis, `status`: offen/wartet → `planned`, ausgeführt → `done`, erledigt → `confirmed`, zurückgezogen/gescheitert → `failed` mit `result` = Grund.
   - Zurückgezogene Tickets bleiben sichtbar, mit Grund. Das ist der Moment, den das Dashboard zeigen soll.
3. **Was der Agent dem Gast sagt,** kommt aus dem Ergebnis der Pipeline (Weg, nächster Schritt, Uhrzeit), das die Brücke als Tool-Ergebnis zurückgibt. Der Agent erwähnt nie, dass er einen Fall oder Auftrag anlegt.
4. **Neue Adressen am Voice-Server** (`voice-agent/app/server.py` bindet einen Router aus `bruecke.py` ein):
   - `POST /api/pipeline/signal` (Scan `check.json`, Chat, Mail, Kalender)
   - `POST /api/pipeline/ticket/{id}/{erledigt|freigeben|ablehnen}`, `POST /api/pipeline/fakt`
   - `GET /api/pipeline/vorgang/{id}` (Baum, Tagebuch, Dringlichkeit, Weg, Kostenkarte), `GET /api/pipeline/abteilung/{name}`, `GET /api/pipeline/finanzen`, `GET /api/pipeline/lager`, `GET /api/pipeline/protokoll`
5. **Dashboard:** bekommt die Daten weiter über die bestehenden Ereignisse. Zusätzlich ein kleines Stück in `voice-agent/app/dashboard/live.js`, das für den offenen Fall den Ticket-Baum, den Weg und die Kostenkarte aus `/api/pipeline/vorgang/{id}` anzeigt. Die HTML-Datei des Frontend-Teams wird nicht angefasst.

**Daten:** Das Datenpaket liegt im Repo unter `voice-agent/data/arbio/`. Das Backend nimmt es als Standard für `ARBIO_PACK_DIR`. Tests mit `@pytest.mark.paket` laufen damit immer. Die Miniwelt bleibt für kleine, schnelle Bausteintests.

**Eine Welt, eine Uhr:** Brücke und Pipeline benutzen die simulierte Zeit des Voice-Agents (`app/sim/clock.py`, `SIM_NOW`). Die Pipeline wird einmal je Serverprozess angelegt.

## 3. Zeitbox bis 07:00

Der Bauplan braucht rund 11 Stunden. Es sind 7,5. Deshalb wird in dieser Reihenfolge gebaut, und was um 05:30 nicht fertig ist, bleibt weg:

| Bis | Was | Ergebnis |
|---|---|---|
| 01:30 | **Faden:** Plan-Tasks 1–15 (Gerüst bis Konsole, Dusche in drei Akten) | `python -m pipeline szenario dusche` läuft, Tests grün |
| 02:30 | **Brücke** (Abschnitt 2, Punkte 1–4) und Task 25 (Kern-Erweiterung, soweit die Brücke sie braucht) | Ein Gespräch im Textmodus erzeugt Vorgang und Tickets, `/ops` und `/dashboard` zeigen sie, Rückzug sichtbar |
| 04:30 | **Mechanismen nach Pitch-Rang,** jeweils mit Paket-Szenario: (1) S05: Zusage → Folgetickets, Scan-Nacharbeit, Wissenskonflikt, Informationsweitergabe. (2) S04+S02: Haus-Vorgang, Zugang, Akku-Wächter. (3) S01+S12: Notfall-Freigabe, vergessene Zusage. (4) S06: Check-in/out aus dem Reinigungsplan. (5) S09: externe Ursache, Wissen korrigieren | je Situation ein grüner Paket-Test |
| 05:30 | Rest in dieser Reihenfolge: S08, S07+S14, S03, S11, S10, S13; Dashboard-Baum (Punkt 5) | so weit die Zeit reicht |
| 06:15 | **Stopp für Neues.** Alle Tests, ein Gespräch von Anfang bis Ende im Textmodus (S06 und S02 aus `voice-agent/scripts/scenario.py`), Dusche in der Konsole | grün |
| 06:45 | README, Push auf `master` | fertig |

Regeln für die Zeitbox:
- Mehrere Agenten bauen parallel, jeder in einem eigenen Git-Worktree, nach den Gruppen im Bauplan. Zusammengeführt wird nach jeder Gruppe, dann laufen alle Tests.
- Ein Task, der nach zwei Korrekturrunden nicht grün ist, wird zurückgestellt und notiert. Der Faden und die Brücke gehen vor.
- Gemini darf frei aufgerufen werden. Tests spielen Aufzeichnungen ab.
- Der Voice-Agent ist für Windows geschrieben (`.venv\Scripts\python`). Auf dem Mac: `uv venv --python 3.12` in `voice-agent/`, dann `uv pip install -r requirements.txt -e ../backend`.
- Vor Änderungen in `voice-agent/` deren Tests laufen lassen (`python -m pytest -q`) und danach wieder. Sie müssen grün bleiben.

## 4. Drei Sessions parallel

Der kritische Pfad ist seriell: Gerüst (T1) → Gruppen A, B, C → Kern (T13) → Dusche (T14, T15) → Verträge F4 (T24) → Gruppe F → Kern F4 (T25). Erst danach lassen sich die Mechanismen frei verteilen. Deshalb baut **eine** Session den Kern, die beiden anderen bauen in der Zeit alles, was nur die Verträge braucht.

Alle arbeiten auf dem Branch `backend`. Vor jedem Push: `git pull --rebase origin backend`. Kleine Commits, oft pushen. Jede Session fasst nur ihre Dateien an.

**Marken (Git-Tags), die Session 1 setzt und pusht:** `geruest` (nach T1), `faden` (nach T15), `kern-f4` (nach T25). Die anderen prüfen mit `git fetch --tags`.

| | Session 1 · Kern (Jonas) | Session 2 · Brücke und Dashboard (Voice-Teammitglied) | Session 3 · KI, Szenarien, API (Scan-Teammitglied) |
|---|---|---|---|
| **Phase 1** (sofort) | T1, dann Gruppen A (ohne T5), B, C, T13, D. Tag `geruest` nach T1, `faden` nach T15 | Brücke `voice-agent/app/bruecke.py` nach Abschnitt 2 gegen die Verträge V1 des Plans, mit einer Attrappe der Pipeline in den Tests. Router `/api/pipeline/*`. Tool-Umstellung in `voice-agent/app/brain/tools.py` hinter dem Schalter `PIPELINE=an|aus` (Standard `aus`, bis `faden` da ist) | T5 Gemini-Probe sofort. Ab Tag `geruest`: T16 und T40 (`pipeline/gemini.py`, Formulieren, Aufzeichnung). Dazu die Szenario-Dateien `backend/szenarien/paket/s01.json` … `s14.json` nach Spec §34 und Plan T42–T48 (nur die JSON-Dateien und ihre erwarteten Ergebnisse) |
| **Phase 2** (ab Tag `faden`) | T24, Gruppe F (T22, T23, T41), T25. Tag `kern-f4` | Brücke an die echte Pipeline hängen, Schalter auf `an`, Textmodus-Gespräche S06 und S02 grün. Danach Dashboard-Baum in `voice-agent/app/dashboard/live.js` (Abschnitt 2, Punkt 5) | E-Gruppe: T17 Haus-Vorgang, T18 Nicht sauber, T18a, T18b |
| **Phase 3** (ab Tag `kern-f4`) | T26 Wächter, T27 Zusagen und Check-Zeiten, T28 Information, T29 Wissenskonflikt, T30 Zugang (S05, S04+S02, S06, S09) | T36 Entschädigung, T37 Ursache/Serie/Kostenträger, T38 Runde, T20 Sonderweg, T33 Wünsche und Zahlung (S01+S12, S03, S14). Dann T50 HTTP-API in die Brücke einhängen | T31 Doppelbuchung, T32 Verlängerung, T34 Hausregeln, T35 Befall, T39 Buchungskette+ (S08, S07, S10, S11, S13). Dann T51 Sichten |
| **Abschluss** (06:15) | T49, alle Tests, Zusammenführen nach `master` | Gespräch von Anfang bis Ende, `/ops` und `/dashboard` | Paket-Szenarien H (T42–T48) grün schalten, T52 README |

Gemeinsam angefasste Stellen (Konfliktgefahr), deshalb dort nur anhängen, nie umsortieren: `pipeline/workflows/__init__.py` (Registrierung), `pipeline/modell.py` (Konstanten), `pipeline/kern.py` (nur Session 1 ändert sie; die anderen melden Bedarf in `backend/docs/OFFEN.md`).

`backend/.env` liegt nicht im Repo. Jede Session legt sie an: `GEMINI_API_KEY` aus `voice-agent/.env`, dazu die Zeilen aus dem Abschnitt „Global Constraints" des Plans, `ARBIO_PACK_DIR=../voice-agent/data/arbio`.
