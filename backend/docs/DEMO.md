# Demo-Drehbuch: 3 Minuten

Ein Laptop im Vollbild auf `http://localhost:7860/dashboard`, dazu ein Handy mit `/phone` (QR-Code auf der Startseite `/`).
Erzählt wird **eine** Geschichte: die Dusche in drei Akten auf den echten Daten. Dazu kommen ein Anruf, eine Freigabe, ein Rückzug mit Gegenbuchung und als Schlussbild die Bücher.

## Vorher (10 Minuten vor dem Auftritt)

1. Server mit echter Pipeline starten:
   - Mac/Linux: `cd voice-agent && PIPELINE=an .venv/bin/python -m app.server`
   - Windows: `cd voice-agent`, `set PIPELINE=an`, `.venv\Scripts\python -m app.server`
2. `http://localhost:7860/dashboard` öffnen, Browser-Zoom 100 %, Sprache **DE**.
3. Oben rechts muss **„Live-Pipeline“** mit grünem Punkt stehen. Bei „Beispieldaten“ fehlt `PIPELINE=an`, bei „Offline-Demo“ ist der Server nicht erreichbar (dann Plan B).
4. Probelauf: **Demo** (oben rechts, Taste D) → Szenario `dusche` → **Starten**, dann mit **→** alle 10 Schritte einmal durch.
5. Für den Auftritt: Demo → **Vorlauf starten, Wächter zeigen**. Die Pipeline liest die Vergangenheit ein, der Bildschirm „Wächter“ zeigt die Funde des Tages (rund 20). So stehen lassen. Die Dusche wird erst im Auftritt geladen, weil das Laden den Vorlauf ersetzt.
6. Tasten während der Vorführung: **→** (oder N) nächster Schritt, **D** Demo-Fenster auf/zu, **1–4** Live, Rollen, Bücher, Wächter. So bleibt das Demo-Fenster zu und die rechte Spalte frei. Über dem Ticket-Baum steht nach jedem Schritt kurz, was passiert ist („Gerade: 2 neu · 3 zurückgezogen · 1 geändert“).

## Ablauf

| Zeit | Bildschirm | Klick | Satz |
|---|---|---|---|
| 0:00–0:15 | **Wächter** | (steht schon offen) | „Bevor ein Gast schreibt, hat die Pipeline die Probleme des Tages gefunden: eine Doppelbuchung, unbeantwortete Gäste, offene Beträge, veraltetes Wissen. Und sie sagt, wie lange jedes davon unentdeckt war.“ |
| 0:15–0:30 | **Live**, Akt 1 | D → Szenario `dusche` → Starten, dann → zweimal (09:00, 09:10) | „Ein Gast schreibt: Die Dusche geht nicht. Rechts entsteht in derselben Sekunde der Vorgang mit Dringlichkeit und Begründung, einem Weg mit Kosten und den Tickets je Abteilung. Der Gast stimmt dem Umzug zu.“ |
| 0:30–0:55 | Live, **Weg und Kosten** | → (Akt 2, 09:40 Scan) | „Die Reinigung scannt die Ausweich-Wohnung: Schaden. Die Pipeline rechnet neu, Umzug → Reparatur jetzt. Hold, Umbuchung und Bezugscheck werden zurückgezogen und bleiben mit Grund sichtbar. Ein Ticket-Tool hätte sie einfach stehen lassen.“ |
| 0:55–1:20 | Live, **Baum** | → (Akt 3, 10:20) | „Der Handwerker braucht eine Mischbatterie. Die Pipeline fragt das Lager mit 20 Minuten Frist.“ |
| 1:20–1:45 | **Rollen → Handwerker** | Fakt melden → `kosten_eur=450` → Melden, dann **Live** | „Der Handwerker meldet: wird teurer. Über dem Limit entscheidet ein Mensch, und zwar genau hier.“ Rechts oben steht die Entscheidung: 270 €, **Freigeben**. |
| 1:45–2:20 | Live, **Baum** | → viermal (10:41 Frist, 10:55 gekauft, 11:05 Lager, 11:30 Rückgabe) | „Die Frist läuft ab, der Handwerker kauft. Dann meldet das Lager: liegt seit gestern hier. Der Kauf wird rückgebaut, die Rückgabe entsteht, das Lagerteil wird entnommen und verrechnet, die Gutschrift gebucht. Niemand musste etwas anfassen.“ |
| 2:20–2:40 | **Bücher** | Reiter „Bücher“ | „Der Beweis: Jede Gegenbuchung steht neben ihrem Original, zusammen 0 €. Das Lager stimmt. Nichts wurde gelöscht.“ Oben die Zahlenleiste. |
| 2:40–3:00 | **Rollen → Gast** | → zweimal (12:00, 12:30), dann Gast-Handy | „Und der Gast sieht nur, was er wissen muss: keine Abteilungen, keine Beträge, kein Code. Null Handarbeit außer echten Entscheidungen.“ (Nicht „in seiner Sprache“ sagen: Ohne KI im Gesprächspfad kommen die Gastnachrichten als englische Vorlage, auch beim italienischen Gast.) |

Sonderstück, wenn Zeit und Netz da sind (statt 0:00–0:25): **am Handy über `/phone` anrufen** und sagen „Die Dusche ist nur kalt“. Links läuft die Mitschrift live mit, Codes erscheinen als ••••, und der Vorgang des Anrufs wird automatisch gewählt.

## Weitere Szenarien

In der Demo-Steuerung stehen auch die Paket-Szenarien **Paket S01 bis S14** und **Ein Samstag** (`paket/tag`, alle Situationen an einem Tag, 292 Schritte, am Ende rund 70 Vorgänge). Auswahl → Laden, dann →. Alle 16 Szenarien laufen über die Schnittstelle bis zum letzten Schritt ohne Fehler (geprüft 05:20). Für Rückfragen der Jury eignet sich zum Beispiel S05: Ein Ja im Chat verschiebt die Reinigung und fordert eine zweite Kraft an.

Achtung im Samstag: Die Freigabe „Zündelektrode kaufen“ (V22) ist in der Oberfläche gesperrt, weil das Backend beim Freigeben abstürzt (OFFEN.md). Die anderen Freigaben dort funktionieren.

## Plan B

- **Server läuft nicht oder die Pipeline hängt:** `/dashboard?quelle=offline` öffnen, oder `arbioos-dashboard_1.html` direkt im Browser. Die Offline-Demo spielt dieselbe Dusche in 10 Schritten mit erfundenen Miniwelt-Daten, inklusive Kulanz-Freigabe (40 €) in Schritt 8. Gleiche Klicks: Demo → Nächster Schritt.
- **Anruf klappt nicht** (WLAN, Mikrofon, Schlüssel): Server stoppen und stattdessen `cd voice-agent && .venv/bin/python ../dashboard/scripts/anruf_simulieren.py` starten (startet den Server mit `PIPELINE=an` selbst). `/dashboard` öffnen, im Terminal Enter drücken: Ein Anruf läuft über die echten Tools und die Brücke, ohne Sprachmodell. Links erscheint die Mitschrift, rechts der Vorgang. Oder links in der Live-Ansicht „Als Gast schreiben“.
- **Etwas hängt mitten im Ablauf:** Demo → Szenario von vorn, dann mit „Nächster Schritt“ bis zur Stelle vorspulen. Jeder Schritt dauert unter einer Sekunde.

## Was man nie zeigt

Keine Zugangscodes. Die Oberfläche ersetzt frei stehende Ziffernfolgen durch ••••, die Pipeline zeigt Codes nur als Platzhalter. Keine Namen aus dem Datenpaket in Folien oder im Repo.
