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
