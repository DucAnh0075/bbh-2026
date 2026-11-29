# Backend: Ticket-Pipeline (Ebene 3)

*English summary: the layer behind every guest problem. Every input (voice, 3D scan, chat, mail, calendar, clicks) becomes a signal. Each problem becomes exactly one case in the background, and every department gets its own ticket derived from it. When something changes, all tickets follow automatically, and work that is no longer needed is withdrawn with a counter-booking.*

Teil von **ArbioOS**. Dieser Ordner ist das Backend. Voice (Ebene 1) und `room-scan/` liefern ihre Ergebnisse als Eingänge an diese Pipeline.

## In einem Satz

**Ein Problem gibt es genau einmal, als Vorgang im Hintergrund. Jede Abteilung bekommt daraus ihr eigenes Ticket. Ändert sich etwas, passen sich alle Tickets an, und Überflüssiges wird mit Gegenbuchung zurückgezogen.**

## Zum Verstehen

| Was | Wo |
|---|---|
| **Mindmap** zum Durchklicken: 9 Kapitel, dazu das Beispiel „Dusche“ | [`docs/Pipeline_Mindmap.html`](docs/Pipeline_Mindmap.html), im Browser öffnen |
| **Arbios Feinfummel-Fälle** (Englisch): alle Kopfschmerz-Fälle aufgelistet | [`docs/ARBIO_EDGE_CASES.md`](docs/ARBIO_EDGE_CASES.md) |
| **Spezifikation**: was die Pipeline tut und warum | [`docs/superpowers/specs/`](docs/superpowers/specs/) |
| **Bauplan**: Aufgaben für die Umsetzung | [`docs/superpowers/plans/`](docs/superpowers/plans/) |

## Die Pipeline in 7 Schritten

```
Eingänge ─► 1 Eingang ─► 2 Zuordnen ─► DER VORGANG ─► 3 Priorität ─► 4 Weg wählen ─► 5 Wer muss was tun? ─► 6 Abgleich ─► 7 Freigabe ─► Abteilungstickets
(Voice, Scan,             (welcher      (Tagebuch,     (aus der Lage   (jetzt, später,  (aus dem Weg        (Soll gegen   (nur bei     (Handwerker, Finanzen,
 Chat, Kalender,           Vorgang?)     nichts wird    gerechnet)      umziehen, Storno, → Soll)             Ist, von      Geld)        Lager, Reinigung …)
 Klicks)                                 überschrieben)                 extern?)                              unten zurück)
      ▲                                                                                                                        │
      └──────────────────────────────── was eine Abteilung herausfindet, meldet sie nach oben ◄───────────────────────────────┘
```

## Für Voice und Scan: so dockt ihr an

Alles geht durch **eine Tür**. Eure Ergebnisse werden zu einem Signal:

- **Scan:** der Befund im Format von `room-scan` (`check.json`), dazu Wohnung und Zeitpunkt
- **Voice:** das Transkript, dazu wer spricht (Gast oder Mitarbeiter), die Sprache und, falls bekannt, die Buchung

Wie genau übergeben wird (Datei oder HTTP), entscheiden wir am Ende. Das lässt sich jederzeit umbauen.

## Stand

**Fertig gebaut und integriert** (Fassung 4, K1–K5, alle 14 Paket-Szenarien `s01`–`s14` und der gemeinsame Samstag `tag.json`, verbunden mit Voice-Agent-Brücke und Dashboard).

Hinweis: Dieses Repo ist öffentlich. Hier liegen keine Inhalte aus dem privaten Arbio-Datenpaket (`tests/test_repo_sauber.py` prüft das automatisch). Die Pipeline liest das Paket zur Laufzeit über `ARBIO_PACK_DIR`.

## Fassung 4: Mechanismen, Storyline, Start

### Starten

```bash
# Pipeline allein (Konsole, Szenario Schritt für Schritt + Pitch-Zahlenleiste)
cd backend
uv venv --python 3.12 && uv pip install -e ".[dev,ki]"
.venv/bin/python -m pipeline szenario dusche --schritt
ARBIO_PACK_DIR=../voice-agent/data/arbio .venv/bin/python werkzeug/pitch.py

# Alles zusammen: Voice-Agent mit Pipeline, HTTP-Schnittstelle und Oberfläche
cd voice-agent
uv pip install -r requirements.txt -e ../backend
PIPELINE=an .venv/bin/python -m app.server       # Windows: set PIPELINE=an, dann .venv\Scripts\python -m app.server
# http://localhost:7860/dashboard        Oberfläche (Demo → Szenario starten)
# http://localhost:7860/api/pipeline/*   HTTP-Schnittstelle, Vertrag in docs/INTEGRATION.md §5
# http://localhost:7860/phone            Web-Telefon zum Voice-Agent
```

Ohne `PIPELINE=an` liefert `/api/pipeline/*` Beispieldaten. Ohne Server läuft `/dashboard?quelle=offline` als Notfall-Demo. Das Drehbuch für 3 Minuten steht in [`docs/DEMO.md`](docs/DEMO.md), die Abdeckung je Situation in [`docs/ABDECKUNG.md`](docs/ABDECKUNG.md).

### Mechanismen, je ein Satz

| Mechanismus | In einem Satz |
|---|---|
| Ein Problem, ein Bezug | Jedes Problem bekommt Fallart, Symptom und Objekt, sodass Waschmaschine, Garage und Haustür derselben Wohnung drei getrennte Vorgänge sind. |
| Zeiten statt Tage | Frei, anwesend und bezugsfertig rechnet die Pipeline auf die Minute, am Wechseltag also zwischen Auszug und Einzug. |
| Faktenblatt | Vor jeder Entscheidung sammelt die Pipeline ohne KI, was die Daten über Wohnung, Geräte, Aufträge, Schlösser und Belegung wissen. |
| Wächter | Zehn Regeln finden Probleme, bevor ein Gast schreibt, zum Beispiel eine Doppelbuchung, einen leeren Schloss-Akku oder eine ungelesene Mail, und zeigen, seit wann sie unentdeckt waren. |
| Zusagen | Ein „Ja“ im Chat wird zu einem Fakt mit Folgetickets, zum Beispiel die Reinigung verschieben und eine zweite Kraft anfordern, wenn die Zeit nicht reicht. |
| Informationsweitergabe | Eine Störung oder ein Code-Wechsel erreicht jeden betroffenen Gast, auch künftige Anreisen, und jede Folgeaufgabe hat einen Besitzer. |
| Versionierte Gastnachrichten | Ändert sich, was der Gast wissen muss, bekommt er eine neue Version der Nachricht, und die alte bleibt sichtbar. |
| Geheimnisse | Codes stehen nur als Platzhalter in Protokoll, Sichten und Schnittstelle und werden erst beim Versand eingesetzt. |
| Wissenskonflikt | Widersprechen sich zwei Quellen oder eine Auskunft den Daten, korrigiert die Pipeline den Gast und fragt einen Menschen, welche Quelle stimmt. |
| Zugang | Schlägt der Zutritt fehl, geht in derselben Minute der Ersatzzugang raus, und der Batterietausch ist schon vor der Anreise geplant. |
| Wegwahl mit Kostenkarte | Erst wird der Weg gewählt (jetzt reparieren, später, Umzug, Storno-Angebot, entschädigen, extern), mit Betrag und Entscheider je Weg, dann folgen die Tickets. |
| Rückzug mit Gegenbuchung | Fällt ein Ticket aus dem Soll, wird es zurückgezogen, und Buchung, Hold oder Lagerentnahme werden mit einer eigenen Gegenbuchung rückgebaut, nie gelöscht. |
| Rückbau getrennt vom Arbeitsstand | Scheitert ein Rückbau, bleibt das Ticket sichtbar und ein Mensch entscheidet, statt dass ein späterer Abgleich es überschreibt. |
| Freigabe an Betrag gebunden | Geld gibt nur ein Lead frei, und steigt der Betrag danach, entsteht ein Nachtrag, der wieder auf Freigabe wartet. |
| Gestufte Lösung | Gelöst heißt bestätigt: Symptom beendet, Funktion wiederhergestellt, Nachweis, Gast informiert, Gast bestätigt. |
| Ursache und Serie | Ab der zweiten Meldung derselben Art sucht die Pipeline die Ursache mit datierten Belegen und prüft dasselbe Gerät in den Nachbarwohnungen. |
| Kostenträger | Jede Kostenzeile sagt, wer zahlt: Arbio, Eigentümer, Gast, Plattform oder Hausverwaltung. |
| Runde | Vor-Ort-Aufgaben derselben Anlage werden zu einer Anfahrt gebündelt. |
| Buchungskette | Jeder Weg prüft die nächste Anreise in der Wohnung und legt einen eigenen Vorgang an, wenn sie gefährdet ist. |
| Dienstleister nach Gewerk | Aufträge gehen an den passenden, erreichbaren Betrieb der Stadt, sonst entsteht ein Ticket „Dienstleister finden“. |
| Mehrsprachig | Gastnachrichten entstehen in der Sprache der Buchung, und jede Zahl darin muss aus den Fakten stammen. |

### Storyline für den Pitch (Spec §35)

Eine Person, viele Baustellen. Bevor ein Gast schreibt, haben die Wächter die Probleme des Tages gefunden. Eine Zusage im Chat verschiebt die Reinigung und meldet, dass die Zeit nicht reicht. Ein Umzug löst zwei Gäste zugleich. Eine automatische Nachricht mit falschem Inhalt geht nie raus. Nachts kommt der Ersatzzugang in derselben Minute, in der das Schloss scheitert, und im Protokoll steht nur ein Platzhalter. Am Ende zeigt die Zahlenleiste: viele Tickets angelegt, viele selbst zurückgezogen mit Gegenbuchung, und nur eine kurze Liste echter Entscheidungen über Geld. **Null Handarbeit außer echten Entscheidungen.**

In der Demo erzählt die Oberfläche das an der Dusche in drei Akten ([`docs/DEMO.md`](docs/DEMO.md)).
