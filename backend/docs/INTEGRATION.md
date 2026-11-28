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

Der kritische Pfad ist seriell: Gerüst (T1) → Gruppen A, B, C → Kern (T13) → Dusche (T14, T15) → Verträge F4 (T24) → Gruppe F → Kern F4 (T25). Erst danach lassen sich die Mechanismen frei verteilen. Deshalb baut **eine** Session den Kern. Die zweite baut die Brücke zum Voice-Agent, die dritte die Oberfläche. Beide arbeiten bis dahin gegen den Vertrag in Abschnitt 5.

Alle arbeiten auf dem Branch `backend`. Vor jedem Push: `git pull --rebase origin backend`. Kleine Commits, oft pushen. Jede Session fasst nur ihre Dateien an.

**Marken (Git-Tags), die Session 1 setzt und pusht:** `geruest` (nach T1), `faden` (nach T15), `kern-f4` (nach T25). Session 2 setzt `bruecke`, sobald `/api/pipeline/*` echte Daten liefert. Prüfen mit `git fetch --tags`.

| | Session 1 · Kern (Jonas) | Session 2 · Voice und Brücke | Session 3 · Oberfläche und Zusammenführen |
|---|---|---|---|
| **Phase 1** (sofort) | T1, Gruppen A, B, C, T13, D. Tag `geruest` nach T1, `faden` nach T15 | Brücke `voice-agent/app/bruecke.py` nach Abschnitt 2 gegen die Verträge des Plans, mit Attrappe. Router `/api/pipeline/*` nach Abschnitt 5; **zuerst im Beispielmodus** (liefert `backend/docs/api-beispiel/vorgang.json`), damit Session 3 sofort eine laufende Adresse hat. Tools hinter dem Schalter `PIPELINE=an\|aus` | Oberfläche gegen den Vertrag aus Abschnitt 5 und die Beispieldatei bauen: Abschnitt 6 |
| **Phase 2** (ab `faden`) | T24, Gruppe F (T22, T23, T40, T41), T25. Tag `kern-f4`. Daneben T16 | Brücke an die echte Pipeline, Schalter `an`, Textmodus-Gespräche S06 und S02 grün. Tag `bruecke`. Danach E-Gruppe: T17, T18, T18a, T18b | Ab Tag `bruecke` an die echten Daten hängen. Rollen-Sichten und Klicks |
| **Phase 3** (ab `kern-f4`) | G1: T26, T27, T28, T29, T30, dann T31, T32, T34, T35, T39 (in Pitch-Reihenfolge aus Abschnitt 3) | T36, T37, T38, T20, T33, dann T51 Sichten | Durchspielen aller Demo-Wege, Feinschliff, Demo-Drehbuch |
| **Abschluss** (06:15) | Paket-Szenarien T42–T49, alle Tests, Zusammenführen nach `master` | Gespräch von Anfang bis Ende | Vorführung von Anfang bis Ende, T52 README |

Gemeinsam angefasste Stellen, deshalb dort nur anhängen, nie umsortieren: `pipeline/workflows/__init__.py`, `pipeline/modell.py`. `pipeline/kern.py` ändert nur Session 1; die anderen melden Bedarf in `backend/docs/OFFEN.md`.

`backend/.env` liegt nicht im Repo. Jede Session legt sie an: `GEMINI_API_KEY` aus `voice-agent/.env`, dazu die Zeilen aus „Global Constraints" des Plans, `ARBIO_PACK_DIR=../voice-agent/data/arbio`.

## 5. Vertrag zwischen Backend und Oberfläche

Alle Adressen liegen am Voice-Server unter `/api/pipeline`. JSON rein und raus, Feldnamen deutsch wie im Backend. Der Vertrag ist ab jetzt fest; Erweiterungen nur durch neue Felder.

| Methode | Adresse | Inhalt |
|---|---|---|
| GET | `/vorgaenge` | Liste: `id, titel, fallart, objekt, status, stufe, wohnung, gast, dringlichkeit, weg.aktuell, offene_tickets, freigaben_offen` |
| GET | `/vorgang/{id}` | ein Vorgang vollständig, genau wie `backend/docs/api-beispiel/vorgang.json` |
| GET | `/abteilung/{name}` | Tickets einer Abteilung oder Person über alle Vorgänge, gleiche Ticket-Form, dazu `vorgang_id` und `vorgang_titel` |
| GET | `/gast/{reservierung_id}` | was der Gast sieht: `vorgaenge` (nur `titel, status, naechster_schritt, naechstes_update`), `nachrichten` (`zeit, text, version, ticket, gesendet_um`). Keine Abteilungen, Beträge oder Codes |
| GET | `/finanzen`, `/lager` | Buchungen mit Saldo je Vorgang; Bestand und Bewegungen |
| GET | `/waechter` | Funde: `art, wohnung, erkannt_um, unentdeckt_seit, vorgang_id` |
| GET | `/protokoll?seit=<n>` | Protokollzeilen ab Nummer n |
| GET | `/strom` | Server-Sent Events: `{"art": "vorgang"\|"ticket"\|"protokoll"\|"freigabe", "vorgang_id": n, ...}` bei jeder Änderung. Die Oberfläche lädt danach `/vorgang/{id}` neu |
| POST | `/signal` | `{quelle, absender, rolle, text?, reservierung_id?, wohnung_id?, vorgang_id?, scan?, kalender?}` |
| POST | `/ticket/erledigt`, `/ticket/freigeben`, `/ticket/ablehnen` | `{id, text?, betrag_eur?, absender}` (die Ticket-ID steht im Body, weil sie Schrägstriche enthält) |
| POST | `/fakt` | `{vorgang_id, fakt, wert, bezug?, rolle, absender, gilt_ab?}` |
| POST | `/uhr` | `{plus_minuten}` oder `{auf}`: simulierte Zeit vorspulen |
| POST | `/zuruecksetzen` | Demo auf den Startzustand |

Werte: `status` ∈ `offen, wartet_freigabe, wartet_beruhigung, ausgefuehrt, erledigt, zurueckgezogen, blockiert`. `rueckbau` ∈ `null, laeuft, wartet_auf_rueckgabe, fertig, gescheitert`. `dringlichkeit.reparatur` ∈ `dringend, hoch, mittel, niedrig`; `.gast` ∈ `hoch, normal`. `weg.aktuell` ∈ `reparatur_jetzt, reparatur_spaeter, umzug, storno_angebot, entschaedigen, extern`. `stufe` 1–5: Symptom beendet, Funktion wiederhergestellt, Nachweis, Gast informiert, Gast bestätigt.

Die bestehenden Adressen des Voice-Agents (`/api/cases`, `/api/events/stream`, `/api/transcripts/{id}`) bleiben und liefern Anruf, Mitschrift und gespiegelte Fälle.

## 6. Oberfläche: was sie zeigen muss

Die Oberfläche ist das, was die Jury sieht. Sie folgt dem Backend und dem Voice-Agent, nicht umgekehrt. Grundlage ist das bestehende Dashboard (`arbioos-dashboard_1.html` ist das gebaute Bündel; gearbeitet wird im Quellcode, das neue Bündel ersetzt die Datei, die Anker für `voice-agent/app/dashboard/` müssen weiter passen oder dort angepasst werden).

Lehre aus dem ersten Versuch: Zu viel auf einmal überfordert. **Eine Geschichte pro Bildschirm.**

1. **Live-Ansicht (Hauptbildschirm der Demo).** Links das Gespräch (Mitschrift live aus dem Voice-Agent, oder Chat). Rechts **ein** Vorgang: Titel, Dringlichkeit mit einem Satz Begründung, gewählter Weg, darunter der Ticket-Baum nach Abteilungen. Zieht sich ein Ticket zurück, sieht man das: durchgestrichen, mit Grund, kurz hervorgehoben. Neue Tickets erscheinen sichtbar. Sub-Tickets sind eingerückt.
2. **Weg und Kosten.** Die Kostenkarte als kleine Reihe: gewählter Weg hervorgehoben, die anderen mit Betrag und Entscheider. Wechselt der Weg, zeigt eine Zeile „vorher → jetzt, weil …".
3. **Freigaben.** Genau ein Ort für das, was ein Mensch entscheiden muss: Betrag, wofür, Knopf „Freigeben" und „Ablehnen". Sonst gibt es nichts zu klicken.
4. **Rollen.** Umschalter: Leitstand, Handwerker, Reinigung, Lager, Finanzen, Gast. Jede Rolle sieht nur ihre Tickets (`/abteilung/{name}`) und kann „erledigt" melden oder einen Fakt („Teil im Lager"). Die Gast-Sicht ist ein Handy mit Chat und Status.
5. **Bücher.** Finanzen (zugesagt, gebucht, jede Gegenbuchung neben ihrem Original) und Lager (Bestand, Bewegungen). Das ist der Beweis am Ende der Demo.
6. **Wächter.** Eine ruhige Liste: was das System gefunden hat, bevor jemand es gemeldet hat, mit „unentdeckt seit".
7. **Demo-Steuerung.** Uhr vorspulen, Szenario starten, zurücksetzen. Klein, am Rand.

Regeln: Texte deutsch mit DE/EN-Umschalter. Arbio-Stil (`../design` ist nicht im Repo: Weiß, dunkle Schrift, Lime nur für „das System hat gehandelt", Mono für Zeiten und Beträge). Keine Zugangscodes. Leere, ladende und fehlerhafte Zustände sind gestaltet. Läuft auf einem Laptop-Bildschirm ohne Scrollen in der Live-Ansicht.
