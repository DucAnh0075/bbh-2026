# Ticket-Pipeline (Ebene 3)

*English summary: the layer behind every guest problem. Every input (voice, 3D scan, chat, mail, calendar, clicks) becomes a signal. Each problem becomes exactly one case in the background, and every department gets its own ticket derived from it. When something changes, all tickets follow automatically, and work that is no longer needed is withdrawn with a counter-booking.*

Teil von **ArbioOS**. Voice (Ebene 1) und `room-scan/` liefern ihre Ergebnisse als Eingänge an diese Pipeline.

## In einem Satz

**Ein Problem gibt es genau einmal, als Vorgang im Hintergrund. Jede Abteilung bekommt daraus ihr eigenes Ticket. Ändert sich etwas, passen sich alle Tickets an, und Überflüssiges wird mit Gegenbuchung zurückgezogen.**

## Zum Verstehen

| Was | Wo |
|---|---|
| **Mindmap** zum Durchklicken: 8 Kapitel, dazu das Beispiel „Dusche“ | [`docs/Pipeline_Mindmap.html`](docs/Pipeline_Mindmap.html), im Browser öffnen |
| **Spezifikation**: was die Pipeline tut und warum | [`docs/superpowers/specs/`](docs/superpowers/specs/) |
| **Bauplan**: Aufgaben für die Umsetzung | [`docs/superpowers/plans/`](docs/superpowers/plans/) |

## Die Pipeline in 6 Schritten

```
Eingänge ─► 1 Eingang ─► 2 Zuordnen ─► DER VORGANG ─► 3 Priorität ─► 4 Wer muss was tun? ─► 5 Abgleich ─► 6 Freigabe ─► Abteilungstickets
(Voice, Scan,             (welcher      (Tagebuch,     (aus der Lage   (Arbios Regeln        (Soll gegen   (nur bei     (Handwerker, Finanzen,
 Chat, Kalender,           Vorgang?)     nichts wird    gerechnet)      → Soll)               Ist, von      Geld)        Lager, Reinigung …)
 Klicks, Wächter)                        überschrieben)                                       unten zurück)
      ▲                                                                                                                        │
      └──────────────────────────────── was eine Abteilung herausfindet, meldet sie nach oben ◄───────────────────────────────┘
```

## Für Voice und Scan: so dockt ihr an

Alles geht durch **eine Tür**. Eure Ergebnisse werden zu einem Signal:

- **Scan:** der Befund im Format von `room-scan` (`check.json`), dazu Wohnung und Zeitpunkt
- **Voice:** das Transkript, dazu wer spricht (Gast oder Mitarbeiter), die Sprache und, falls bekannt, die Buchung

Wie genau übergeben wird (Datei oder HTTP), entscheiden wir am Ende. Das lässt sich jederzeit umbauen.

## Stand

Architektur und Pipeline sind abgestimmt und von einem unabhängigen Review geprüft. Der Code wird als Nächstes nach dem Bauplan gebaut.

Hinweis: Dieses Repo ist öffentlich. Hier liegen keine Inhalte aus dem privaten Arbio-Datenpaket. Die Pipeline liest das Paket zur Laufzeit über `ARBIO_PACK_DIR`.
