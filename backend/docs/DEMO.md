# Demo-Drehbuch: 3 Minuten

Ein Laptop, ein Handy. Die Oberfläche läuft im Vollbild auf `http://localhost:7860/dashboard`. Das Handy hat `/phone` offen (QR-Code auf der Startseite `/`).

## Vorher (5 Minuten vor dem Auftritt)

1. `cd voice-agent && PIPELINE=an .venv/bin/python -m app.server` (Windows: `set PIPELINE=an` und `.venv\Scripts\python -m app.server`).
2. `/dashboard` öffnen, oben rechts **Demo → Zurücksetzen** (zweimal klicken). Danach ist der Vorgangsbereich leer und die Uhr steht auf Donnerstag 03.12. 08:55.
3. Prüfen: Oben rechts steht „Live-Pipeline“ mit grünem Punkt. Steht dort „Beispieldaten“, läuft der Server ohne `PIPELINE=an`. Steht dort „Offline-Demo“, ist der Server nicht erreichbar. Beides geht zur Not auch (siehe Plan B).
4. Browser auf 100 % Zoom, Sprache DE. Den Ton am Laptop für den Anruf an.

## Ablauf

| Zeit | Bildschirm | Was ihr tut | Satz |
|---|---|---|---|
| 0:00–0:20 | **Wächter** | Reiter „Wächter“ | „Bevor ein Gast schreibt, hat die Pipeline schon gefunden, was schiefgehen wird: hier ein Schloss-Akku bei 9 %, seit gestern Abend unentdeckt.“ |
| 0:20–0:50 | **Live**, Gespräch links | Am Handy über `/phone` anrufen: „Die Dusche ist nur kalt.“ (oder links „Als Gast schreiben“) | „Der Gast ruft an. Der Voice-Agent spricht, und rechts entsteht in derselben Sekunde der Vorgang: Dringlichkeit mit Begründung, ein Weg, und die Tickets je Abteilung.“ |
| 0:50–1:20 | Live, **Weg und Kosten** | Demo → Nächster Schritt (Akt 2: Scan der Reinigung meldet Schaden im Ausweich) | „Die Reinigung scannt das Ausweich-Apartment: Schaden. Die Pipeline rechnet neu. Umzug → Reparatur jetzt, und schaut, was passiert: Hold, Umbuchung und Bezugscheck werden zurückgezogen, durchgestrichen, mit Grund. Der Gast bekommt eine neue Nachricht.“ |
| 1:20–1:55 | Live, **Ticket-Baum** | Nächster Schritt bis „Lager: Teil liegt seit gestern hier“ | „Der Handwerker hat die Mischbatterie schon gekauft. Dann meldet das Lager: liegt hier. Der Kauf wird zurückgezogen, die Rückgabe entsteht, das Lagerteil wird entnommen, der Auftrag ändert sich. Niemand musste etwas anfassen.“ |
| 1:55–2:20 | Live, **Entscheidungen** rechts | „Freigeben“ klicken | „Menschen entscheiden nur, wo es um Geld geht. Ein Klick, und der Lead hat die Kulanz freigegeben.“ |
| 2:20–2:40 | **Bücher** | Reiter „Bücher“ | „Der Beweis: Jede Gegenbuchung steht neben ihrem Original. Zugesagt 180, gebucht 95, Lager stimmt. Nichts wurde gelöscht.“ |
| 2:40–3:00 | **Rollen → Gast** | Reiter „Rollen“, dann „Gast“ | „Und der Gast? Er sieht nur, was er wissen muss, in seiner Sprache. Keine Abteilungen, keine Beträge, kein Code. Null Handarbeit außer echten Entscheidungen.“ |

## Plan B

- **Server läuft nicht, oder die Pipeline hängt:** `arbioos-dashboard_1.html` direkt im Browser öffnen oder `/dashboard?quelle=offline`. Die Offline-Demo spielt dieselbe Dusche in drei Akten mit „Demo → Nächster Schritt“ ab. Der Anruf entfällt; links „Als Gast schreiben“ nutzen.
- **Anruf klappt nicht (WLAN, Mikrofon):** links in der Live-Ansicht als Gast schreiben. Der Rest bleibt gleich.
- **Szenario-Knopf fehlt (`/api/pipeline/szenario` nicht da):** Schritte in einem zweiten Terminal mit `python -m pipeline szenario dusche --schritt` weiterschalten, oder auf Plan B Offline wechseln.

## Was man nie zeigt

Keine Zugangscodes (die Oberfläche ersetzt Ziffernfolgen durch ••••), keine echten Namen aus dem Datenpaket in Folien.
