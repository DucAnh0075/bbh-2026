# ArbioOS-Oberfläche

Die Oberfläche, die die Jury sieht. Sie zeigt das Backend „Ticket-Pipeline“ und den Voice-Agent live.
Quellcode hier, gebaut wird **eine** HTML-Datei: `../arbioos-dashboard_1.html`. Der Voice-Server liefert sie unter `/dashboard` aus.

## Starten

```bash
# 1. Voice-Server (liefert /dashboard, /api/pipeline/*, /api/events/stream, /phone)
cd voice-agent
.venv/bin/python -m app.server          # Windows: .venv\Scripts\python -m app.server
# -> http://localhost:7860/dashboard

# 2. Nur zum Entwickeln: Oberfläche mit Hot-Reload, leitet /api an den Voice-Server weiter
cd dashboard
npm install
npm run dev                              # http://localhost:5173  (ARBIO_API=http://host:port für einen anderen Server)

# Anruf ohne Sprachmodell (Plan B, prüft Tools -> Brücke -> Oberfläche)
cd voice-agent
.venv/bin/python ../dashboard/scripts/anruf_simulieren.py   # Server :7860 mit PIPELINE=an, Enter startet den Anruf

# 3. Bündel bauen und ins Repo kopieren (danach committen)
npm run build                            # schreibt ../arbioos-dashboard_1.html
npm test                                 # reine Funktionen und Offline-Demo
```

Adress-Schalter:

| Schalter | Wirkung |
|---|---|
| `?quelle=offline` | ohne Server: spielt „Dusche in drei Akten“ selbst ab (Notfall-Demo) |
| `?api=http://host:7860` | anderer Voice-Server |
| `#live`, `#rollen/handwerker`, `#buecher`, `#waechter` | direkt eine Ansicht öffnen |

Ohne erreichbaren Server schaltet die Oberfläche selbst auf die Offline-Demo.

## Was wo ist

| Bildschirm | Zeigt | Daten |
|---|---|---|
| **Live** | links das Gespräch (Mitschrift live, sonst Eingänge zum Vorgang, Eingabe „als Gast schreiben“), Mitte **ein** Vorgang: Dringlichkeit mit Grund, Weg und Kosten (Kostenkarte, Wegwechsel „vorher → jetzt, weil …“), Ticket-Baum nach Abteilungen; rechts Entscheidungen (Freigeben, Ablehnen), Buchungskette, Faktenblatt, Protokoll | `/vorgaenge`, `/vorgang/{id}`, `/strom`, `/api/events/stream` |
| **Rollen** | Leitstand, Handwerker, Reinigung, Lager, Finanzen, Gast (Handy mit Chat und Status) | `/abteilung/{name}`, `/gast/{res}` |
| **Bücher** | Finanzbuch (zugesagt, gebucht, Gegenbuchung neben Original), Lager (Bestand, Bewegungen) | `/finanzen`, `/lager` |
| **Wächter** | was das System gefunden hat, bevor es jemand gemeldet hat, mit „unentdeckt seit“ | `/waechter` |
| **Demo** (Knopf oben rechts) | Uhr vorspulen, Szenario Schritt für Schritt, zurücksetzen | `/uhr`, `/zuruecksetzen`, `/szenario` |

Neue, geänderte und zurückgezogene Tickets leuchten 4,5 s in Lime (das System hat gehandelt). Zurückgezogene werden durchgestrichen und bleiben mit Grund sichtbar. Die Reihenfolge der Tickets bleibt stabil, damit nichts springt.

## Regeln

- Vertrag: `backend/docs/INTEGRATION.md` §5, Feldformen in `backend/docs/OFFEN.md`. Fehlt ein Feld, Platzhalter und Eintrag in OFFEN.md.
- Jeder Freitext aus den Daten geht durch `ohneCodes()` (`src/format.js`): nie ein Zugangscode auf dem Bildschirm.
- Texte DE/EN in `src/i18n.js`. Daten bleiben, wie sie kommen.

## Aufbau

```
src/daten/api.js            Quelle gegen den Voice-Server (+ Gespräch über /api/events/stream)
src/daten/offline.js        Offline-Quelle: Dusche in drei Akten, Miniwelt-Daten
src/daten/store.jsx         ein Zustand: Laden, /strom, Änderungen für Animation, Klicks
src/daten/normalisieren.js  reine Helfer (Diff, Freigaben, Bücher), getestet
src/ansichten/*.jsx         Live, Rollen, Bücher, Wächter, Demo-Steuerung
```
