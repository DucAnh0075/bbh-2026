# Ticket-Pipeline (Ebene 3): Spezifikation

Stand: 28.11.2026, Fassung 3.1. Enthält die Änderungen aus dem Architektur-Review, Jonas' Entscheidungen und die Einwände aus dem Team: Erst wird der **Weg** gewählt, die Tickets sind nur seine Folge. Status: freigegeben zum Bauen.

Gebaut wird im Team-Repo `bbh-2026` im Ordner `backend/`, neben `room-scan/`. Dieses Dokument zieht dorthin um (`backend/docs/`).

Dieses Dokument steht in einem öffentlichen Repo. Es nennt deshalb keine Namen, Texte, Codes oder Belegungsdaten aus dem privaten Datenpaket. Wohnungen und Gäste heißen hier nach ihrer Situation im Paket: „Wohnung S14“ ist die Wohnung aus Situation S14, „Gast S14“ der Gast dieser Situation. Die Regeln dazu stehen in Abschnitt 11.

## 1. Worum es geht

Arbio vermietet möblierte Wohnungen in zwei Städten. Heute landet ein Gastproblem bei einer Person, die alles lesen, Tickets anlegen, verteilen und nachhalten muss. Unser Team baut drei Teile:

| Teil | Wer | Was |
|---|---|---|
| Ebene 1: Voice | Teammitglied 1 | Gast oder Mitarbeiter spricht, heraus kommt Text |
| Scan | Teammitglied 2 | Reinigungskraft filmt die Wohnung, heraus kommt ein Befund (`check.json`) |
| **Ebene 3: Ticket-Pipeline** | **Jonas** | **dieses Dokument** |

Die Pipeline nimmt alles, was reinkommt, ordnet es einem **Vorgang** zu, rechnet die **Dringlichkeit** aus der Lage, verteilt die Arbeit als **Abteilungstickets** mit Sub-Tickets und zieht Arbeit mit **Gegenbuchung** zurück, wenn sich die Lage ändert.

**Kernsätze:**
1. **Ein Vorgang, viele Abteilungstickets.** Pro Problem gibt es im Hintergrund genau einen Vorgang mit den Fakten. Jede Abteilung bekommt ihr eigenes Ticket. Ändert sich der Vorgang, ändern sich die Tickets mit.
2. **Die Dringlichkeit wird gerechnet, nicht geschätzt.** Die Reparatur einer kaputten Dusche ist unwichtig, sobald der Gast in eine gleichwertige freie Wohnung zieht. Sie brennt, wenn nichts frei ist.
3. **Melden darf jeder, entwarnen nur, wer es wissen kann.**
4. **Schweigen ist kein Ja.** Das gilt für Gäste, Eigentümer und Abwesenheitsnotizen.
5. **Nichts wird gelöscht, alles wird gegengebucht.**
6. **Regeln für den Standard, Gemini nur für das Verstehen von Freitext und für die Abweichung.** Gemini darf vorsichtiger machen, nie leichtsinniger.
7. **Erst der Weg, dann die Tickets.** Reparieren, überbrücken, umziehen oder entschädigen: Das wird zuerst entschieden und steht im Tagebuch. Wechselt der Weg, zieht der Abgleich die alten Tickets zurück.
8. **Jede Folgeaufgabe hat einen Besitzer.** Was nach dem Gastfall offen bleibt, hängt an der Wohnung, nicht am Gast.

**Erfolg heißt:**
1. Jonas versteht jeden Schritt und kann ihn erklären.
2. Das Szenario „Dusche in drei Akten“ läuft im Terminal mit einer lesbaren Baumansicht der Tickets, ohne einen einzigen Modellaufruf.
3. Jedes Szenario ist auch ein automatischer Test.
4. Die Pipeline verarbeitet freie Eingaben live (Gemini), und jedes Szenario läuft zusätzlich vollständig aus Aufzeichnungen.
5. Im öffentlichen Repo steht nichts aus dem privaten Datenpaket.

## 2. Begriffe

| Begriff | Bedeutung |
|---|---|
| **Signal** | Alles, was reinkommt: Nachricht, Scan-Befund, Mail, Belegungsänderung, Klick einer Abteilung, abgelaufene Frist. |
| **Vorgang** | Ein Problem, genau einmal. Hält Tagebuch, Stand, Betroffene, Dringlichkeit und die Abteilungstickets. |
| **Tagebuch** | Alle Meldungen zu einem Vorgang, nur anhängend. |
| **Meldung** | Eine Aussage: Fakt, Wert, Bezug, wer sie gemacht hat, wann sie gemacht wurde, seit wann sie gilt. |
| **Bezug** | Worauf sich ein Fakt bezieht: eine Wohnung, eine Reservierung, ein Teil oder ein Ticket. Beispiel: `teil_im_lager = ja` mit Bezug `Mischbatterie`. |
| **Stand** | Der aktuell geltende Wert je Fakt und Bezug. Wird aus dem Tagebuch berechnet. |
| **Runde** | Zähler am Vorgang. Wird ein behobener Defekt wieder gemeldet, beginnt Runde 2 mit neuen Tickets. |
| **Abteilungsticket** | Das Ticket einer Abteilung zu einem Vorgang, mit abgeleitetem Teil (gehört dem Vorgang) und eigenem Teil (gehört der Abteilung). |
| **Sub-Ticket** | Ein Abteilungsticket, das an einem anderen hängt, z. B. Teilkauf am Handwerker-Auftrag, Finanzbuchung am Teilkauf. |
| **Soll / Ist** | Soll: welche Tickets laut Workflow jetzt da sein müssen. Ist: welche da sind und was schon ausgeführt wurde. |
| **Gegenzug** | Was eine ausgeführte Aktion rückgängig macht. In Finanzbuch und Lager immer eine Gegenbuchung. |
| **Dringlichkeit** | Zwei Werte je Vorgang: **Gast** (hoch oder normal) und **Reparatur** (dringend, hoch, mittel, niedrig, also Arbios eigene vier Stufen). |
| **Grundfunktion** | Dusche, Warmwasser, Heizung, WC, Strom, Zugang. WLAN nur, wenn der Gast vor Ort arbeitet und mindestens 3 Nächte bleibt (HOW_WE_WORK §8). |
| **Ausweich** | Eine gleichwertige Wohnung, die für den ganzen Restaufenthalt frei und selbst ohne offenen Vorgang ist. |
| **Haus-Vorgang** | Ein Vorgang für die Technik eines ganzen Hauses. Wohnungs-Vorgänge hängen als Kinder daran. |
| **Lagebeurteilung** | Gemini prüft, ob die gerechnete Dringlichkeit zu diesem Gast passt (Stufe 2). |
| **Blocker** | Eine gezielte Frage an einen Menschen, wenn eine Regel fehlt oder ein Gegenzug nicht geht. |
| **Weg** | Die gewählte Art der Lösung: Reparatur jetzt, Reparatur später mit Überbrückung, Umzug, Storno-Angebot, Entschädigen, oder „extern“ (nicht unser Auftrag). Steht als Fakt `weg` im Tagebuch. |
| **Buchungskette** | Der Gast jetzt, die Lücke danach und die nächste Anreise in derselben Wohnung. Sie zeigt, für wen eine Reparatur eigentlich eilt. |
| **Kostenkarte** | Was jeder mögliche Weg kostet und wer darüber entscheidet. |
| **Folgeaufgabe** | Eine Aufgabe an der Wohnung, die den Gastfall überlebt (nachfragen, bei der nächsten Reinigung prüfen, Ursache klären). Hat Abteilung und Fälligkeit. |

## 3. Die Pipeline

```
 EINGÄNGE              PIPELINE                                              ABTEILUNGEN
 Voice ─┐
 Scan  ─┤  1 Eingang   2 Verstehen      3 Zuordnen       4 Tagebuch → Stand    ┌─ Handwerker ─┬─ Finanzen (Obligo)
 Chat  ─┼─► (Signal) ─► (Gemini oder  ─► (Wohnung,     ─►      │               │              └─ Teilkauf ── Finanzen (Ausgabe)
 Mail  ─┤              fertige Struktur)  Haus, Vorgang)       ▼               ├─ Lager ── Finanzen (Verrechnung)
 Kalender┤                          5 Dringlichkeit (Regeln, dann Lagebeurteilung)  ├─ Zentrale Planung (Hold, Umbuchung)
 Klick ─┤                          6 WEGWAHL: wessen Problem, jetzt oder später,   ├─ Reinigung (Bezugscheck)
 Frist ─┤                            wer, was kostet es → Fakt `weg`            └─ Gästekommunikation
        │                          7 Workflow: Weg + Stand → SOLL-Tickets
        │                          8 Abgleich SOLL gegen IST, von unten
   ▲                               9 Freigabe nur bei Geld ab Schwelle
   └────────── jede Rückmeldung einer Abteilung ist wieder ein Signal ◄─────────────────┘
```

Es gibt genau eine Tür: `einliefern(signal)`. Konsole, Szenarien, Datei-Lader und später eine HTTP-Schnittstelle rufen nur diese Funktion auf. Signale werden nacheinander verarbeitet, es gibt keine Threads und keine Agenten-Schleifen. Regeln laufen in Millisekunden. Gemini läuft höchstens einmal pro Freitext-Signal und einmal pro geänderter Lage.

### 3.1 Eingang

- Ein Signal hat: `id, zeit, quelle (chat|mail|voice|scan|kalender|klick|frist), absender, rolle, text, wohnung?, reservierung?, vorgang?, daten`.
- `zeit` ist der Zeitpunkt der Aussage, nicht der Ankunft.
- Signale werden über ihre `id` dedupliziert. Ein doppelter Klick erzeugt nichts.
- **Scan:** Format von `check.py` des Scan-Projekts: `verdict` (bereit, nacharbeiten, unklar), `issues[]` mit `kind` (sauberkeit, schaden, schimmel, fehlt, sonstiges), `severity`, `room`, `description`. Der Lader bekommt die Datei, die Wohnung und die Zeit. Ein Scan wird ohne Gemini übersetzt: `schaden` und `schimmel` werden ein Defekt-Vorgang, `sauberkeit` und `fehlt` ein Vorgang „nicht sauber“, `verdict` wird zum Fakt `bezugsfertig`.
- **Voice:** Der Lader liest eine Datei `{transkript, sprecher, reservierung?, wohnung?, sprache}` und macht daraus ein Freitext-Signal.
- **Belegungsänderungen** (`kalender`) ändern den Kalender und lösen die Neuberechnung aller Vorgänge aus, deren Ausweich-Prüfung diese Wohnung enthält.

### 3.2 Verstehen (Stufe 0)

- Freitext geht an Gemini und kommt als feste Struktur zurück: Wohnung(en), Fallart, Symptom, Meldungen (Fakt, Wert, Bezug), Merkmale (Gesundheit, Ärger, Bewertung, Ablehnung, Kind, Notfall), Sprache, `klar`.
- Ein Signal kann die Struktur schon mitbringen (`vorverstanden`). Dann wird Gemini nicht gefragt. So laufen Szenarien, Scans, Klicks und der Befehl `fakt` der Konsole.
- Harte Schlüssel gehen vor: Steht eine Wohnung oder Reservierung im Signal, wird sie nicht geraten.
- Ist die Antwort ungültig oder `klar = false`: Vorgang „Sonstiges“ mit einer Rückfrage, kein geratenes Ticket.

### 3.3 Zuordnen

In dieser Reihenfolge:

| # | Regel |
|---|---|
| 1 | Das Signal nennt einen Vorgang → dieser Vorgang. |
| 2 | Keine Wohnung erkennbar → Vorgang „Sonstiges“ mit Rückfrage nach Buchungsnummer oder Wohnung. Nichts wird verworfen. |
| 3 | Gleiche Wohnung, gleiche Fallart, Vorgang offen oder seit höchstens 7 Tagen erledigt → derselbe Vorgang (bei erledigtem Vorgang: neue Runde, Abschnitt 3.4). |
| 4 | Gebäudetechnik ausdrücklich gemeldet (z. B. Mail der Hausverwaltung) → Haus-Vorgang. Offene Wohnungs-Vorgänge im Haus mit demselben Symptom werden seine Kinder. |
| 5 | Zweite Wohnung im selben Haus meldet dasselbe Haus-Symptom (kein Warmwasser, keine Heizung, kein Strom, kein Internet), während der erste Vorgang noch offen ist, und beide Wohnungen hängen laut Daten an der Haustechnik → Haus-Vorgang als Eltern, beide Wohnungs-Vorgänge als Kinder. |
| 6 | Wie 5, aber eine Wohnung hat laut Daten eigene Technik, oder die Daten sagen nichts dazu → getrennt lassen, nur als „möglicher Zusammenhang“ verknüpfen. |
| 7 | Eine Nachricht nennt Wohnungen in mehreren Häusern → pro Haus getrennt behandeln. |
| 8 | Sonst: neuer Wohnungs-Vorgang. |

**Kein Zusammenführen von Tagebüchern.** Ein Wohnungs-Vorgang bleibt bestehen und bekommt `ursache = Haus-Vorgang`. Sein Soll schrumpft dann auf die Information an seinen Gast; der einzelne Handwerker-Auftrag fällt über den normalen Abgleich heraus. Trennen heißt: den Verweis löschen. Es ist dasselbe Muster wie Ticket und Sub-Ticket, eine Ebene höher.

Ob eine Wohnung an der Haustechnik hängt, steht in den Daten: für Heizung in `profile.technical.heating`, für Warmwasser in `profile.technical.boiler`. Ist das Feld leer, gilt „unbekannt“ (Regel 6). Im Paket ist zentrales Warmwasser nur für das Vorderhaus der Anlage aus S04 belegt; für das Haus aus S14 und S06 ist das Feld leer.

### 3.4 Tagebuch und Stand

Am Vorgang wird nichts überschrieben. Jede Meldung wird ein Eintrag: `fakt, wert, bezug, rolle, absender, signal, gemeldet_um, gilt_ab`. Der Stand wird nach jedem Eintrag neu berechnet, je Fakt und Bezug:

| Mechanismus | Regel |
|---|---|
| **Reihenfolge** | Es zählt, wann die Aussage gemacht wurde (`gemeldet_um`), nicht wann sie ankam. |
| **`gilt_ab`** | Sagt nur, seit wann etwas stimmt. Es ändert die Reihenfolge nicht. Beispiel: Das Lager meldet um 11:05 „vorhanden seit gestern“. Das ist die neueste Aussage und gilt. Das Protokoll hält fest, dass der Kauf von 10:40 unnötig war. |
| **Korrektur** | Eine spätere Meldung derselben Person ersetzt ihre frühere. |
| **Melden darf jeder** | Eine Alarm-Meldung (`defekt = ja`, `gefahr = ja`) gilt immer, egal von wem und egal, wer vorher entwarnt hat. |
| **Entwarnen nach Rang** | Jede andere Meldung, die einer früheren widerspricht, gilt nur, wenn die Quelle mindestens gleich hoch steht (Tabelle unten). Sonst bleibt der alte Wert, die Meldung steht im Tagebuch „ohne Wirkung“, und die Quelle bekommt eine Rückfrage. |
| **Gleicher Rang, zwei Personen** | Kein Hin- und Herkippen: Der ältere Wert bleibt, es entsteht eine Rückfrage an die Abteilung. |
| **Neue Runde** | Wechselt `defekt` von nein auf ja, steigt die Runde. War der Vorgang erledigt, ist er wieder offen. |
| **Ungültig** | Nennt eine Meldung einen Fakt, den der Workflow nicht kennt, wird sie mit Grund als `IGNORIERT` protokolliert. |

Rang (höher gewinnt beim Entwarnen):

| Fakt | Rang |
|---|---|
| `defekt` | Handwerker > Objektbetreuung > Reinigung, Scan > Gast |
| `gebaeude_behoben` | Hausverwaltung > Handwerker > Objektbetreuung > Gast |
| `teil_im_lager` | Lager > Handwerker > alle anderen |
| `kosten_eur` | Lieferant > Handwerker > alle anderen |
| `umzug_zustimmung` | nur der Gast selbst |
| `eigentuemer_zustimmung` | nur die Objektbetreuung, die das Ergebnis ihres Gesprächs einträgt |

Für alle anderen Fakten gilt die neueste Aussage.

**Fristen hängen am Tagebuch, nie an „jetzt“.** Jede Frist rechnet ab dem Eintrag, der sie auslöst (z. B. Lager-Anfrage: 20 Minuten ab der Meldung „Teil nötig“). So ändert bloßes Vergehen von Zeit kein Ticket. Läuft eine Frist ab, wird das selbst eine Meldung (`frist_abgelaufen` mit Bezug auf das Ticket), und der Workflow reagiert darauf.

### 3.5 Abteilungstickets und Sub-Tickets

| Teil | Inhalt | Wer ändert |
|---|---|---|
| **Abgeleitet** | geschuldetes Ergebnis, Frist, Betrag, Details | nur die Pipeline beim Abgleich |
| **Eigen** | Arbeitsstand, Notizen, Beleg | die Abteilung |

Status: `offen` (wartet auf sein Eltern-Ticket), `wartet_freigabe`, `wartet_beruhigung`, `ausgefuehrt`, `erledigt`, `zurueckgezogen`, `blockiert`.

Kennung: `V<Vorgang>/<Abteilung>/<Art>[/<Bezug>]#<Runde>`, z. B. `V1/handwerker/auftrag#1` und `V1/handwerker/teilkauf/Mischbatterie#1`. Doppelte Signale erzeugen nichts doppelt. Eine neue Runde erzeugt neue Tickets, die alten bleiben als Geschichte stehen.

**Die vier Regeln:**
1. **Nach oben melden, nach unten ableiten.** Ein Ticket ändert nie ein anderes. Was eine Abteilung herausfindet, geht als Signal an den Vorgang. Aus dem Stand werden alle Tickets neu abgeleitet.
2. **Abgeleiteter Teil wird überschrieben, eigener Teil bleibt.**
3. **Zurückziehen läuft von unten nach oben.** Erst die Sub-Tickets mit ihren Gegenzügen, dann das Ticket selbst.
4. **Erledigt ist endgültig.** Ein erledigtes Ticket wird nie zurückgezogen, und seine ausgeführten Sub-Tickets gelten mit ihm als erledigt. Gesendete Nachrichten sind sofort erledigt: Eine Korrektur ist eine neue Nachricht, kein Zurückholen.

### 3.6 Workflow → Soll

- Ein Workflow ist lesbarer Python-Code: „wenn Stand, dann dieses Ticket“, mit Quellenangabe aus `HOW_WE_WORK`.
- Das Soll hängt nur vom gewählten Weg (Abschnitt 4.2), vom Stand, von der Dringlichkeit und von den Daten ab. Die Uhrzeit wirkt nur über Meldungen `frist_abgelaufen`.
- Auch Rückabwicklungen stehen im Soll. Es gibt keine Sonderlogik „Ersatz-Ticket“: Ist ein Teil gekauft und liegt doch im Lager, verlangt der Workflow ein Rückgabe-Ticket.
- Wartet ein Ticket auf eine Antwort, ist es erledigt, sobald die Antwort als Fakt da ist (z. B. die Lager-Anfrage, sobald `teil_im_lager` bekannt ist).

### 3.7 Abgleich Soll gegen Ist

| Fall | Was passiert | Protokoll |
|---|---|---|
| im Soll, nicht im Ist (oder früher zurückgezogen) | anlegen; dann ausführen, auf Eltern, Freigabe oder Beruhigungszeit warten | `NEU`, `FREIGABE`, `WARTET` |
| im Ist, nicht mehr im Soll, noch nicht ausgeführt | zurückziehen | `ZURÜCK` |
| im Ist, nicht mehr im Soll, schon ausgeführt | Gegenzug, Sub-Tickets zuerst | `GEGENZUG` |
| Gegenzug geht nicht mehr (Handwerker vor Ort, Teil verbaut) | Blocker an einen Menschen | `BLOCKER` |
| bleibt, abgeleiteter Teil ändert sich | anpassen, die Abteilung sieht die Änderung | `GEÄNDERT` |
| Antwort oder Erledigung liegt als Fakt vor | erledigt, samt ausgeführter Sub-Tickets | `ERLEDIGT` |

**Wann welches Abteilungsticket verschwindet.** Niemand zieht Tickets von Hand zurück. Es passiert, weil der Weg oder der Stand sich ändert:

| Abteilung | Wird zurückgezogen, wenn |
|---|---|
| Gästekommunikation | nie; sie bleibt für den Gast zuständig. Gesendete Nachrichten bleiben, der neue Stand ist eine neue Nachricht. |
| Objektbetreuung | die Ursache extern ist (dann bleibt nur „beim Zuständigen nachfassen“) |
| Handwerker | die Ursache extern ist, der Gast es nachweislich selbst behoben hat, oder die Reparatur in eine Lücke rückt (dann ändert sich nur die Frist) |
| Reinigung | die Wohnung gesperrt ist oder der Umzug entfällt |
| Zentrale Planung | der Gast sich selbst geholfen hat oder der Ausweich wegfällt |
| Guest Experience | der Gast ein Angebot annimmt, das keine Freigabe braucht, oder der Weg wechselt |
| Finanzen | noch nichts gebucht wurde (sonst Gegenbuchung) |

**Beruhigungszeit:** Käufe und Bestellungen warten 15 Minuten (`BERUHIGUNG_MIN`). Fällt das Ticket in der Zeit aus dem Soll, wurde nie etwas ausgelöst. Bei Reparatur „dringend“ entfällt die Wartezeit.

### 3.8 Freigabe und Zuständigkeit

**Grundsatz (Entscheidung Jonas):** Die Pipeline arbeitet ohne Freigabe. Ein Mensch wird nur gefragt, wenn Geld ab einer Schwelle fließt (`FREIGABE_SCHWELLE_EUR`, Standard 300). Ein offener Betrag („plus Stunden“) gilt als über der Schwelle. Geld an Gäste braucht immer eine Freigabe; den Betrag legt nie die KI fest.

**Wer freigibt (Antwort der Mentoren, 28.11.):** Budget geben die Vollzeit-Leads frei. Arbio ist ein Startup, die Leads sind immer erreichbar, auch nachts und am Wochenende. Es gibt deshalb keine Ausweich-Kette für Freigaben.

| Geld für | Freigabe durch |
|---|---|
| Reparatur, Teil, Technikerzuschlag | Lead Objektbetreuung (`lead_objektbetreuung`) |
| Erstattung, Entschädigung, Hotel | Lead Guest Experience (`lead_gaesteservice`) |

**Gästekommunikation am Wochenende (Antwort der Mentoren):** Am Wochenende übernimmt ein externer Telefonservice (`telefonservice_extern`) die Gästekommunikation. Er spricht mit dem Gast und trägt Antworten ein, gibt aber nie Geld frei und trifft keine Entscheidungen. Werktags innerhalb der Schichtzeiten ist es die Gästekommunikation selbst.

Finanzen gibt nichts frei. Finanzen bekommt jede Buchung als eigenes Ticket zur Kenntnis.

Erreichbarkeit wird zur Laufzeit aus den Angaben in `people.json` gelesen. Ein Handwerker mit Notdienst gilt außerhalb seiner Zeiten als erreichbar, aber mit Zuschlag. Ist der Handwerker der Stadt gar nicht erreichbar und die Reparatur dringend, greift das Storno-Angebot (Abschnitt 6.3).

**Eigentümer nur über die Objektbetreuung.** Die Pipeline schreibt nie selbst an einen Eigentümer. Sie legt ein Ticket bei der Objektbetreuung an: „Eigentümer anrufen, Zustimmung für diese Reparatur einholen, Ergebnis eintragen“. Solange die Zustimmung fehlt, gibt es keinen Handwerker-Auftrag. Eine Abwesenheitsnotiz ist Schweigen (`eigentuemer_erreichbar = nein`), keine Zustimmung.

**Notfallregel:** Ist die Reparatur dringend und der Eigentümer nicht erreichbar, wartet der Auftrag nicht. Er geht zur Freigabe an die Leitung der Objektbetreuung, und ein zweites Ticket verlangt, den Eigentümer nachträglich zu informieren.

### 3.9 Feste Regeln für jeden Vorgang

1. **Abschluss** erst, wenn der Defekt als behoben gilt, jeder betroffene Gast es erfahren hat und jedes Ticket im Soll erledigt ist (eine ausgeführte Finanzbuchung zählt als erledigt). Eine offene Rückgabe hält den Vorgang offen.
2. **Der Gast kennt den Stand.** Eine Gastnachricht hängt an dem, was der Gast sieht (Angebot, Umzug, Handwerker, behoben), nicht an internen Änderungen. Interne Schritte wie die Lager-Rückabwicklung erzeugen keine Gastnachricht.
3. **Keine „Bitte prüfen“-Tickets.** Jedes Ticket nennt das geschuldete Ergebnis.
4. **Blocker statt Raten.**
5. **Schweigen ist kein Ja.**
6. **Nichts wird gelöscht.**

## 4. Dringlichkeit und Wegwahl (Stufe 1, Regeln)

Ein Vorgang hat zwei Dringlichkeiten. So bleibt der Gast wichtig, auch wenn die Reparatur warten darf.

**Gast:** „hoch“, solange eine Grundfunktion fehlt und der Gast in der Wohnung ist. Dann gehen Nachrichten und Angebote sofort raus. Sonst „normal“.

**Reparatur:** die erste passende Zeile gilt.

| Lage | Reparatur | Weg |
|---|---|---|
| Gefahr (Gas, Strom, Wasser von der Decke, Schimmel mit Gesundheitsbezug) | **dringend** | immer |
| keine Grundfunktion (z. B. Fernseher) | niedrig | vor der nächsten Anreise |
| Grundfunktion, Wohnung leer | mittel bei Anreise in 48 Std., sonst niedrig | vor der Anreise |
| Grundfunktion, Gast da, Techniker meldet Behebung in höchstens 3 Std. | hoch | Gast bleibt, kein Umzug (HOW_WE_WORK §10.2) |
| Grundfunktion, Gast da, **kein Ausweich** | **dringend** | Reparatur jetzt |
| Ausweich frei, Gast hat **abgelehnt** | hoch | Reparatur in 2 Std. |
| Ausweich frei, Angebot gesendet, **noch keine Antwort** | mittel | Hold und Angebot; nach 30 Min. ohne Antwort: Gast anrufen, Reparatur wird hoch |
| Ausweich frei, Gast hat **zugestimmt** | **niedrig** | Bezugscheck, Umbuchung, Reparatur vor der nächsten Anreise |

Fristen: dringend 15 Min. · hoch 2 Std. · mittel bis 18 Uhr desselben Tages · niedrig bis 3 Std. vor der nächsten Anreise in dieser Wohnung, sonst 24 Std. Alle ab dem Zeitpunkt, an dem die Stufe erreicht wurde.

### 4.1 Ausweich-Prüfung

Zeitraum: heute bis zur Abreise des Gastes. Gesucht wird in Arbios Reihenfolge (HOW_WE_WORK §10.3): gleiches Haus, gleiche Anlage, gleiche Stadt. Eine Wohnung zählt nur, wenn alle Punkte stimmen. Das sind harte Daten und deshalb Regeln, nicht Gemini:

- im ganzen Zeitraum frei (keine Buchung, kein Hold eines anderen Vorgangs)
- genug Plätze für Erwachsene und Kinder (`maxOccupancy`)
- mindestens so viele Betten wie die jetzige Wohnung
- Babys und Haustiere erlaubt, wenn die Buchung welche hat (`maxInfantsAllowed`, `maxPetsAllowed`)
- kein offener Vorgang zu dieser Wohnung oder zu ihrem Haus
- von der Lagebeurteilung nicht als ungeeignet markiert

Die Begründung nennt jede geprüfte Wohnung mit Grund, z. B. „dringend, weil: Dusche ist Grundfunktion, kein Ausweich bis 06.12. (geprüft: Wohnung S06 eigener offener Vorgang V2; Wohnung S10 belegt ab 05.12.; Wohnung S11 belegt ab 04.12.)“.

Jeder Vorgang merkt sich die geprüften Wohnungen. Ändert sich an einer davon etwas (Buchung, Storno, neuer Vorgang, Scan), wird neu gerechnet.

**Zustimmung gilt für eine bestimmte Wohnung.** `umzug_zustimmung` hat die Ausweich-Wohnung als Bezug. Fällt der Ausweich weg, ist die Zustimmung automatisch gegenstandslos.

**Der Umzug braucht einen Bezugscheck.** Nach der Zustimmung bekommt die Reinigung ein Ticket: Ausweich-Wohnung bezugsfertig machen und per Scan bestätigen. Erst ein Scan „bereit“ löst die Umbuchung aus. Findet der Scan einen Schaden, entsteht dafür ein eigener Vorgang, und der Ausweich fällt weg.

### 4.2 Wegwahl: erst der Weg, dann die Tickets

Zwischen Dringlichkeit und Soll steht ein eigener Schritt. Er beantwortet vier Fragen und schreibt die Antwort als Fakt `weg` ins Tagebuch, mit Begründung, Entscheider und Kosten. Die Tickets leiten sich aus dem Weg ab. Wechselt der Weg, fallen die Tickets des alten Wegs aus dem Soll und werden über den normalen Abgleich zurückgezogen oder gegengebucht.

| Frage | Regel | Gebaut |
|---|---|---|
| **1. Wessen Problem ist es?** | Unseres, Hausverwaltung, Internet-Anbieter oder Eigentümer. Fakt `ursache_extern` (aus einer Mail, einer Störungsseite, einer Meldung vor Ort) oder ein Haus-Vorgang als Ursache. Dann ist der Weg „extern“: kein eigener Reparaturauftrag, nur Gast-Information mit der erwarteten Dauer und, außer beim Anbieter, ein Ticket „beim Zuständigen nachfassen“. | jetzt |
| **2. Muss es jetzt sein?** | Keine Grundfunktion oder Wohnung leer: Reparatur später, in der nächsten Lücke der Buchungskette, mit einer Überbrückung für den Gast, falls eine gemeldet ist (z. B. Waschsalon bei kaputter Waschmaschine, S05). Grundfunktion mit Gast: Umzug, wenn ein Ausweich frei ist; sonst Reparatur jetzt; ist die Reparatur nicht rechtzeitig möglich, das Storno-Angebot (Abschnitt 6.3). | jetzt |
| **3. Wer löst es am billigsten und ist ohnehin dort?** | Eine Tabelle Symptom → Abteilung. Ein verstopfter Abfluss geht an die Reinigung, die nach jeder Abreise kommt, nicht an den Installateur. Mehrere offene Aufträge in derselben Anlage als eine Tour zu bündeln, ist beschrieben, aber nicht gebaut. | Tabelle jetzt, Tour später |
| **4. Was kostet jeder Weg, und wer entscheidet?** | Die Kostenkarte zeigt für den gewählten und die anderen möglichen Wege Zahlen: Umzug = Nächte, die der Hold eine buchbare Wohnung blockiert, mal ihr Nachtpreis, plus zwei Reinigungen. Reparatur jetzt = Anfahrt, am Wochenende plus Zuschlag. Storno = Restnächte mal Nachtpreis. Entschädigen = die Auslage des Gastes. | jetzt |

**Wer über den Weg entscheidet:** Umzug die Zentrale Planung (die Rettung kostet anderswo Umsatz), Reparatur die Objektbetreuung, Storno und Entschädigung Guest Experience. Die Pipeline wählt nach Regel und handelt sofort. Der Entscheider steht auf der Karte und kann den Weg mit `fakt V<n> weg=<name> als mensch` übersteuern.

**Gast hilft sich selbst, der Weg wechselt.** Bucht ein Gast selbst ein Hotel (Muster S11) oder parkt einfach auf der Straße (Muster S05), ist der Umzug bzw. die ursprüngliche Hilfe gegenstandslos. Der Weg wird „entschädigen“: Hold und Angebot fallen weg, Guest Experience bekommt die Auslage zur Entscheidung, die Reparatur richtet sich nach der nächsten Anreise.

### 4.3 Buchungskette

Zu jedem Vorgang gehört der Blick nach vorn: Gast bis wann, wie lang die Lücke, wann die nächste Anreise, und wann die Reparatur frühestens fertig ist (`reparatur_fruehestens`, z. B. „Teil kommt Montag“). Die Baumansicht zeigt das in einer Zeile.

- Die Frist einer aufgeschobenen Reparatur ist die nächste Anreise, nicht „irgendwann“.
- Ein Zuschlag heute kann sich für den **nächsten** Gast lohnen, auch wenn der jetzige ohnehin kalt bleibt (Muster S01: Das Teil kommt erst nach dem Wochenende, die nächste Anreise ist am Tag darauf). Die Karte zeigt beides nebeneinander.
- Ist die Wohnung zur nächsten Anreise voraussichtlich nicht fertig, bekommt dieser Gast **seinen eigenen Vorgang** („Anreise gefährdet“), verknüpft mit dem Defekt. Darin entscheidet die Zentrale Planung bis 48 Stunden vor der Anreise: vorab umbuchen oder informieren.
- Später: Wird dieselbe Lücke zweimal gebraucht (als Reparaturfenster und als einziger Ausweich für einen anderen Fall), ist das ein Konflikt, der auf die Karte der Zentralen Planung gehört (Muster S08).

## 5. Gemini für die Abweichung

### 5.1 Stufe 2: Lagebeurteilung

**Wann:** nach Stufe 1, nur bei einem Auslöser: Kinder, Babys, Haustiere, Gruppe ab 5 Personen, nicht leere Gastnotizen, ein Merkmal aus Stufe 0 (Gesundheit, Ärger, Bewertung, Ablehnung), oder die Meldung kam zwischen 22 und 7 Uhr.

**Was Gemini bekommt:** nur ausgewählte Felder (Positivliste, Abschnitt 9): Symptom, Stufe-1-Ergebnis mit Begründung, Gruppe und Notizen der Buchung, die Gastnachrichten des Vorgangs, die Ausweich-Kandidaten mit Stockwerk, Plätzen und Ausstattung.

**Was Gemini liefert:** `reparatur_mindestens`, `gruende[]` (je mit wörtlichem Zitat), `ausweich_ungeeignet[]` (Wohnung, Grund, Zitat), `sicherheit`.

| Gemini darf | Gemini darf nicht |
|---|---|
| die Reparatur-Dringlichkeit anheben | senken |
| einen Ausweich als ungeeignet markieren | ohne Zitat etwas ändern |
| | Beträge festlegen, Geld freigeben |

- **Zitatprüfung:** Jedes Zitat muss wörtlich im gelieferten Kontext stehen. Sonst wird der Grund verworfen und als `IGNORIERT` protokolliert. Kein gültiges Zitat, keine Wirkung.
- **Das Ergebnis ist ein Tagebuch-Eintrag** (Fakt `lage`). Es gilt, bis sich die Eingaben ändern (neue Gastnachricht, andere Ausweich-Liste, anderes Stufe-1-Ergebnis). Nur dann wird neu gefragt. Zwischen zwei Signalen kippt nichts.
- Eine Anhebung ist ein Hinweis an die Objektbetreuung, kein Blocker. Sie hält nichts auf.
- Die Bewertungsdrohung eines Gastes kann die Reaktion beschleunigen. Sie ändert nie einen Betrag.
- Antwortet Gemini ungültig oder gar nicht, gilt Stufe 1.

### 5.2 Stufe 3: Sonderweg (zuletzt gebaut, optional)

**Wann:** Der Weg ist „Storno-Angebot“ (Abschnitt 6.3) und der Gast braucht bis zur Reparatur oder Abreise eine Überbrückung. Beispiel S01: Reparatur dringend, kein Ausweich in der Stadt, Techniker heute nur mit Zuschlag oder erst am Montag.

**Ohne Stufe 3** bekommt die Objektbetreuung (am Wochenende die Rufbereitschaft) ein Ticket „Überbrückung organisieren“ mit der Lage und den Katalog-Aktionen als Auswahl. Das entspricht HOW_WE_WORK §11.5 und reicht für den Pitch.

**Mit Stufe 3** ordnet Gemini die Katalog-Aktionen und begründet sie. Aktionen ohne Geld werden sofort Tickets, Aktionen mit Geld warten auf Freigabe. Unbekannte Aktionen werden verworfen. Der Vorschlag ist ein Tagebuch-Eintrag (Fakt `sonderweg`).

| Aktion | Abteilung | Gegenzug | Freigabe |
|---|---|---|---|
| Ersatzgerät bringen (Heizlüfter) | Objektbetreuung, Lager | zurückholen, Lager zurückbuchen | nein |
| Techniker mit Zuschlag heute | Handwerker, Finanzen | absagen, Gegenbuchung | ab Schwelle |
| Hotel für die Nacht | Zentrale Planung, Finanzen | stornieren, Gegenbuchung | ja |
| Restnächte kostenlos stornieren anbieten (HOW_WE_WORK §10) | Gästekommunikation | Angebot zurücknehmen | ja |
| Gast engmaschig informieren (alle 30 Min.) | Gästekommunikation | – | nein |
| Eigentümer über die Objektbetreuung um Zustimmung bitten | Objektbetreuung | Anfrage zurückziehen | nein |

## 6. Workflows

| Workflow | Quelle | Kernregeln | Abschluss |
|---|---|---|---|
| **Defekt in der Wohnung** | §7, §10 | Abschnitt 6.1 | Handwerker meldet behoben, Gast informiert, alle Tickets erledigt |
| **Haus-Störung** | §11 | Ticket an die Objektbetreuung: Hausverwaltung kontaktieren; nach 15 Min. ohne Plan erneut; nach 60 Min. Blocker an die Leitung. Arbio fasst die Haustechnik nicht an. Jeder Gast eines Kind-Vorgangs wird einzeln informiert. Weitere Gäste im Haus erst, wenn der Umfang bestätigt ist. | Hausverwaltung meldet behoben, alle Betroffenen informiert |
| **Wohnung nicht sauber** | §9 | Scan „nacharbeiten“ oder Gastmeldung → Ticket Reinigung mit Frist vor der nächsten Anreise; neuer Scan „bereit“ erledigt es | Scan „bereit“, Gast informiert |
| **Sonstiges** | – | Blocker an die Gästekommunikation: „kein Workflow hinterlegt“ oder Rückfrage an den Absender | Antwort liegt vor |

### 6.1 Defekt in der Wohnung

Die Punkte gelten je nach gewähltem Weg (Abschnitt 4.2). Der Handwerker-Auftrag gehört zu jedem Weg außer „extern“.

1. Weg „extern“ (Kind eines Haus-Vorgangs oder `ursache_extern`): nur die Gast-Information mit der erwarteten Dauer, dazu „beim Zuständigen nachfassen“ bei der Objektbetreuung. Sonst weiter.
2. **Ausweich frei, Gast da, kein schneller Fix:** Hold bei der Zentralen Planung (vor der Nachricht an den Gast, HOW_WE_WORK §10.4), Angebot an den Gast mit 30 Minuten Antwortfrist.
3. **Gast stimmt zu:** Bezugscheck bei der Reinigung, darunter die Umbuchung (startet erst nach „bereit“).
4. **Gast lehnt ab:** kein Hold mehr.
5. **Handwerker-Auftrag** an den Handwerker der Stadt, Frist aus der Reparatur-Dringlichkeit, darunter das Finanz-Ticket „Obligo“. Am Wochenende oder nachts mit Zuschlag.
6. **Teil nötig:** Anfrage ans Lager (20 Min. Frist bei dringend, sonst 2 Std.).
   - Lager sagt nein, oder die Frist läuft ohne Antwort ab: Teilkauf als Sub-Ticket des Auftrags, darunter die Finanzbuchung „Ausgabe“.
   - Lager sagt ja, noch nichts gekauft: Lagerentnahme, darunter „Verrechnung“. Ein noch nicht ausgeführter Teilkauf wird zurückgezogen, ein ausgeführter storniert.
   - Lager sagt ja, Teil schon gekauft, nicht verbaut: Kauf und Ausgabe bleiben stehen (sie sind passiert). Dazu kommen ein Ticket an den Handwerker „Teil an den Lieferanten zurückgeben“, darunter die Gutschrift (erst wenn die Rückgabe erledigt ist), Lagerentnahme und Verrechnung. Der Auftrag bekommt den Hinweis „Teil aus dem Lager“.
   - Teil gekauft und schon verbaut: nichts wird rückabgewickelt, nur ein Vermerk im Protokoll.
7. **Kosten über dem Eigentümer-Limit:** Abschnitt 3.8.
8. **Reparatur dringend, kein Ausweich, nicht rechtzeitig reparierbar** (Handwerker nicht erreichbar oder `reparatur_fruehestens` nach heute): Weg „Storno-Angebot“, Abschnitt 6.3. Das ist ein Standardweg.
9. **Besuch während des Aufenthalts** wird dem Gast angekündigt. Verweigert der Gast den Zutritt (`zutritt = nein`), wartet der Auftrag und die Objektbetreuung bekommt einen Blocker (HOW_WE_WORK §7.4).

### 6.2 Der Gast behebt es selbst

1. **„Geht wieder“ vom Gast zählt nur, wenn der Defekt allein vom Gast kam.** Hat ein Handwerker, ein Scan oder die Objektbetreuung den Defekt bestätigt, übernimmt deren Meldung den Stand. Die Entwarnung des Gastes bleibt dann ohne Wirkung, und der Handwerker bekommt eine Frage: „Gast meldet, es geht wieder. Absagen oder trotzdem kommen?“
2. **Sicherheitsrelevante Defekte entwarnt nie der Gast:** Gasgeruch, Strom, Wasserschaden, Schimmel, Störung der Therme nach einem Fehlercode. Das Muster dazu steht in S01: Ein Reset half kurz, dann kam der Fehler zurück. Die Meldung des Gastes wird festgehalten (`gast_meldet_behoben`), der Handwerker bleibt.
3. **Absage kostet die Anfahrt.** Ist der Handwerker schon unterwegs, wird der Auftrag abgesagt, das Obligo storniert und die Anfahrt als echte Ausgabe gebucht. Das ist eine Buchung, kein Blocker.
4. **Nachsorge als Folgeaufgaben** an der Wohnung: nach vier Stunden beim Gast nachfragen, und ein Hinweis für die nächste Reinigung, die Stelle zu prüfen (wie die Regel zum Ersatzschlüssel in HOW_WE_WORK §6.3). Meldet der Gast den Defekt erneut, beginnt Runde 2.

### 6.3 Haus voll: Storno-Angebot als Standardweg

Kein Ausweich in der Stadt und die Reparatur ist nicht rechtzeitig möglich: Der Gast bekommt das Angebot, die Restnächte kostenlos zu stornieren (HOW_WE_WORK §10 und §6.4). Hotel oder Teilerstattung bleiben Möglichkeiten aus dem Katalog (Abschnitt 5.2). Die dringende Reparatur und eine Überbrückung laufen parallel weiter.

| Antwort des Gastes | Was passiert |
|---|---|
| **noch keine** | Angebot mit 30 Minuten Frist, danach Ticket „Gast anrufen“. Schweigen ist kein Ja. |
| **nimmt an** | Die Kette: Reservierung verkürzen · Abreise-Reinigung vorziehen · Restnächte erstatten (Freigabe: Geld an Gast; Betrag = Restnächte mal Nachtpreis aus den Daten) · Wohnung sperren, bis repariert · Reparatur-Dringlichkeit richtet sich nach der nächsten Anreise · Buchungskette prüfen: ist die nächste Anreise gefährdet, eigener Vorgang für diesen Gast (Abschnitt 4.3) |
| **lehnt ab** | Gast bleibt: dringende Reparatur plus Überbrückung. |

- **Rücknahme:** Taucht vor der Zustimmung ein Ausweich oder ein früherer Technikertermin auf, wechselt der Weg, und das Storno-Angebot fällt über den Abgleich weg. Der Gast bekommt den neuen Stand.
- **Arbio storniert nie von sich aus.** Wegen der Plattform-Strafen innerhalb von 48 Stunden vor der Anreise wird nur verkürzt oder storniert, wenn der Gast zugestimmt hat (`storno_zustimmung = ja`).
- **Später:** der Teil-Ausweich (für zwei von drei Nächten frei): diesen anbieten und den Rest stornieren.

### 6.4 Folgeaufgaben brauchen einen Besitzer

Was nach dem Abschluss eines Gastfalls offen bleibt, wird eine Folgeaufgabe an der **Wohnung**: Abteilung, Text, Fälligkeit, Herkunft. Sie hat nichts mit dem Gast zu tun und bleibt sichtbar, bis jemand sie erledigt (`zeige wohnung`).

- Nach einer Selbstreparatur: nachfragen und bei der nächsten Reinigung prüfen (6.2).
- Nach Runde 2 oder mehr: „Ursache klären“ bei der Objektbetreuung. Ein Schaden, der dreimal als Symptom bezahlt wurde, braucht ein eigenes Ticket für die Ursache (Muster S03).
- Frühere Meldungen in derselben Wohnung stehen im Kopf jedes neuen Vorgangs („2 frühere Meldungen“). So wird aus der billigsten Erklärung nicht die falsche Diagnose (Muster S11).
- Später: Folgeaufgaben aus Arbeiten ohne Gastfall (Wissenseintrag nach einem Gerätetausch aktualisieren, monatlicher Türcode, ein gelesenes, aber liegen gebliebenes Angebot; Muster S09, S05, S01).

## 7. Außenwelt: Kalender, Finanzbuch, Lager, Posteingänge

Echte Schnittstellen gibt es im Paket nicht. Die Abteilungssysteme sind nachgebaut. In Arbios Welt würden die Tickets in den vorhandenen Werkzeugen landen, jeweils mit externer ID.

**Kalender:** Buchungen aus den Daten plus Holds und Änderungen aus Signalen. `frei(wohnung, von, bis)`.

**Ein Hold sperrt alle Kanäle (Antwort der Mentoren, 28.11.).** Solange ein Hold auf einer Wohnung liegt, kann sie auch über Airbnb, Booking.com und Co. nicht gebucht werden. Eine eingehende Buchung auf eine Wohnung mit Hold wird abgelehnt und als `IGNORIERT … weil Hold` protokolliert. Deshalb kostet ein Hold echten Umsatz (Kostenkarte, Abschnitt 4.2), und er wird sofort aufgehoben, wenn der Weg wechselt.

**Finanzbuch:** Buchungen `id, vorgang, ticket, art, betrag, bezug_buchung?, zeit, grund`. Zwei Spalten je Vorgang:
- **zugesagt:** `obligo` (was wir beauftragt haben)
- **gebucht:** `ausgabe`, `verrechnung`, `gutschrift`

Ein Storno ist eine eigene Buchung mit Bezug auf das Original, nie ein Löschen. Eine Gutschrift wird erst gebucht, wenn die Rückgabe erledigt ist. Prüfbar: Jede Gegenbuchung hat genau ein Original, und beide ergeben zusammen null.

**Lager:** Bestand je Teil und Bewegungen (`entnahme`, `rueckbuchung`) mit Bezug auf das Ticket. Bestände und Preise sind erfundene Beispieldaten in `beispieldaten/`, als erfunden markiert.

**Posteingänge:** je Abteilung. Was eine Abteilung sieht, steht hier.

| Aktion | Gegenzug | Wenn der Gegenzug nicht mehr geht |
|---|---|---|
| Auftrag an Handwerker oder Reinigung | zurückziehen | Handwerker vor Ort: Blocker |
| Teilkauf | Bestellung stornieren | gekauft: bleibt, Rückgabe läuft über das Soll (6.1) |
| Finanzbuchung | Storno-Buchung | – |
| Lagerentnahme | Rückbuchung | Teil verbaut: Blocker |
| Hold | aufheben | – |
| Umbuchung | zurückbuchen | – |
| Nachricht, Angebot an Gast | keiner; neue Nachricht mit dem neuen Stand | – |
| Frage, Anfrage | zurückziehen | – |

**Die Kette „Teil doch im Lager“** (Akt 3 der Demo):

```
V1/handwerker/auftrag#1                      ── V1/finanzen/obligo#1              zugesagt +180
  V1/handwerker/teilkauf/Mischbatterie#1     ── V1/finanzen/ausgabe/Mischbatterie#1   gebucht +95
─── Lager meldet um 11:05: Mischbatterie vorhanden, gilt seit gestern ───
NEU      V1/handwerker/rueckgabe/Mischbatterie#1     (darunter Gutschrift, wartet auf die Rückgabe)
NEU      V1/lager/entnahme/Mischbatterie#1           Bestand 2 → 1
NEU      V1/finanzen/verrechnung/Mischbatterie#1     gebucht +95
GEÄNDERT V1/handwerker/auftrag#1                     „Teil aus dem Lager“ (Notizen des Handwerkers bleiben)
─── Rückgabe erledigt ───
NEU      V1/finanzen/gutschrift/Mischbatterie#1      gebucht −95, Bezug: die Ausgabe
Ergebnis: zugesagt 180 · gebucht 95 (ein Lagerteil) · Lager 1 · keine offene Rückgabe.
```

## 8. Die Demo: Dusche in drei Akten

Läuft auf den echten Daten, ohne eine Buchung zu ändern. Die Uhr steht auf Donnerstag, 3.12.2026. Gast S14 wohnt seit dem Vorabend in Wohnung S14. Wohnung S06 im selben Haus ist laut Paket für den ganzen Aufenthalt frei und hat ein Babybett. Wohnung S10 ist nur einen Teil der Zeit frei.

| Akt | Signal | Was die Pipeline zeigt |
|---|---|---|
| 1 | 09:00 Gast: Dusche kaputt | Vorgang V1. Gast „hoch“. Weg „Umzug“ mit Kostenkarte. Ausweich Wohnung S06. Hold, Angebot, Handwerker-Auftrag mit Obligo. Reparatur „mittel“, weil die Antwort fehlt. |
| 1 | 09:10 Gast stimmt zu | Reparatur „niedrig“. Bezugscheck bei der Reinigung, Umbuchung wartet. Frist des Handwerkers rückt nach hinten. |
| 2 | 09:40 Scan der Reinigungskraft in Wohnung S06: Schaden | Eigener Vorgang V2. V1 rechnet neu: kein Ausweich mehr, der Weg wechselt auf „Reparatur jetzt“, Reparatur „dringend“ mit Begründung. Umbuchung und Bezugscheck zurück, Hold aufgehoben, Handwerker sofort, neue Nachricht an den Gast. |
| 3 | 10:20 Handwerker braucht eine Mischbatterie | Anfrage ans Lager, 20 Minuten Frist. |
| 3 | 10:40 Frist läuft ab | Teilkauf und Ausgabe. |
| 3 | 10:55 Handwerker: gekauft · 11:05 Lager: „liegt seit gestern hier“ | Die Kette aus Abschnitt 7. |
| 3 | 11:30 Rückgabe erledigt · 12:00 Handwerker: behoben | Gutschrift, Gast informiert, Abschluss. Finanzbuch und Lager stimmen. |

Dieses Szenario fährt ohne Stufe 2 (`"stufe2": false`), damit die Geschichte nicht von einem Modell abhängt. Die Lagebeurteilung zeigt ein eigenes Szenario.

## 9. Wo die KI sitzt, und was sie sieht

| Gemini | Feste Regeln |
|---|---|
| Stufe 0: Freitext in Fallart, Symptom, Meldungen, Merkmale übersetzen | Zuordnen, Tagebuch, Stand, Rang |
| Stufe 2: Lagebeurteilung | Dringlichkeit, Ausweich-Prüfung, Workflows, Abgleich, Gegenzüge, Freigabe, Fristen |
| Stufe 3 (optional): Sonderweg aus dem Katalog | Gastnachrichten aus Vorlagen (Deutsch, Englisch) |

- Gemini antwortet in einer festen JSON-Struktur. Ungültig heißt verworfen.
- **Positivliste statt Schwärzen:** Gemini bekommt nur Felder, die der Code ausdrücklich auswählt. Notizen zur Wohnung, Wissenseinträge, Zugangsdaten und Mail-Texte aus dem Bestand gehen nie mit.
- **Zahlenschutz:** In jedem Freitext, der an Gemini oder ins Protokoll geht, werden Ziffernfolgen von 4 bis 8 Stellen durch `[geheim]` ersetzt. Das fängt Codes, die ein Gast oder eine Mail nennt.

## 10. Aufzeichnen und Abspielen

- Jeder Gemini-Aufruf wird gespeichert. Der Schlüssel entsteht aus Prompt-Version, Art des Aufrufs und den wenigen Eingaben, die den Inhalt bestimmen (bei Stufe 0: Text, Rolle, Kennung der Datenwelt). Der wechselnde Rest des Kontexts gehört nicht zum Schlüssel.
- **Tests spielen nur ab**, damit sie ohne Netz und nach Ablauf des Schlüssels laufen. Fehlt eine Aufzeichnung, schlägt der Test fehl.
- **Die Live-Konsole** spielt ab, wenn es eine Aufzeichnung gibt, und ruft sonst live auf und speichert.
- Gemini darf beim Bauen frei aufgerufen werden (Entscheidung Jonas). Aufgenommen wird, damit jedes Szenario auf der Bühne auch ohne Netz läuft.
- Der Schlüssel `GEMINI_API_KEY` steht nur in `.env`. Modell und Ausweichmodell stehen in `.env` und werden vor dem Bau mit einem einzigen billigen Aufruf geprüft. Der Schlüssel läuft nach dem Pitch ab.

## 11. Öffentliches Repo, privates Datenpaket

Das Team-Repo `bbh-2026` ist öffentlich. Das Datenpaket ist privat. Alle Pfade unten gelten ab `backend/`. Daraus folgen feste Regeln:

| Was | Wo | Im Repo? |
|---|---|---|
| Datenpaket | Pfad aus `ARBIO_PACK_DIR` | nie |
| Aufzeichnungen und Protokolle aus Läufen auf dem Paket | Ordner aus `ARBIO_PRIVAT_DIR`, außerhalb des Repos | nie |
| **Miniwelt:** eine kleine, komplett erfundene Datenwelt in der Form des Pakets | `beispieldaten/miniwelt/` | ja, als erfunden markiert |
| Aufzeichnungen aus Läufen auf der Miniwelt | `aufzeichnungen/` | ja |
| Lagerbestände, Preise, Beispiel-Scans | `beispieldaten/` | ja, als erfunden markiert |
| Szenario-Dateien | `szenarien/` | ja, siehe unten |
| `.env` | lokal | nie |

- **Tests laufen auf der Miniwelt** und brauchen das Paket nicht. Die Miniwelt bildet die Lage der Demo nach. Wenige Tests prüfen dasselbe auf dem Paket und werden übersprungen, wenn es fehlt.
- **Szenario-Dateien nennen keine Paket-Inhalte.** Sie verweisen auf Wohnungen und Reservierungen über die Situationsnummer (`"S14"`). Die Miniwelt hat dieselben Nummern. Dieselbe Datei läuft so auf beiden Welten. Texte in Szenarien sind selbst geschrieben. Ereignisse aus dem Paket werden nur über Nummer und Position angesprochen, nie mit ihrem Text.
- **Im Code stehen nur Feldnamen und Team-Kennungen des Schemas**, keine Inhalte.
- **Ein Test bewacht das Repo:** Ist das Paket da, sucht er in allen von Git verfolgten Dateien unter `backend/` nach Gastnamen, Wohnungsnamen, Nachrichtentexten und Codes aus dem Paket. Erwartet: null Treffer.
- Das Review mit Paket-Details zieht nicht mit um.
- Ins Team-Repo kommen nur die aktuellen Dateien, nicht die Git-Geschichte des alten Ordners (dort steht Fassung 2 mit Namen aus dem Paket).
- Es gibt im Paket keine Lagerliste (HOW_WE_WORK §5). Lager und Preise bleiben erfundene Beispieldaten und sind so markiert.

## 12. Bedienung

`python -m pipeline live [--welt mini|paket]` öffnet die Konsole:

| Eingabe | Wirkung |
|---|---|
| `als gast <Reservierung oder S-Nummer>: <Text>` | Freitext eines Gastes (Gemini) |
| `als <Abteilung> [V<n>]: <Text>` | Freitext einer Abteilung (Gemini) |
| `fakt V<n> <fakt>=<wert> [@<bezug>] als <rolle> [ab <Zeit>]` | Meldung ohne Gemini, auch rückwirkend |
| `erledigt <Ticket> [Text]` | Ticket erledigen oder Frage beantworten |
| `freigeben <Ticket>` / `ablehnen <Ticket> <Grund>` | Freigabe bei Geld |
| `buchung <Wohnung> <von> <bis>` / `storno <Reservierung>` | Belegungsänderung |
| `scan <Datei> <Wohnung>` / `transkript <Datei>` | Datei-Lader für die Teamkollegen |
| `baum [V<n>]` | Baumansicht eines Vorgangs mit Markierung der Änderungen seit der letzten Ansicht |
| `zeige <Abteilung>` / `zeige finanzen` / `zeige lager` / `zeige gast <Reservierung>` | Sicht einer Perspektive |
| `zeige wohnung <Wohnung>` | Vorgänge, Buchungskette und Folgeaufgaben einer Wohnung |
| `uhr +20m` / `uhr 10:40` | Zeit vorspulen; Fristen und Beruhigungszeiten laufen |
| `szenario <name>` | Szenario einspielen |
| `protokoll [V<n>]` | Protokoll mit Grund je Zeile |

`python -m pipeline szenario <name> [--welt mini|paket] [--schritt]` spielt ein Szenario ab und zeigt nach jedem Schritt die Baumansicht.

Die Baumansicht ist die Bühne des Pitches: ein Vorgang, im Kopf Dringlichkeit, Weg mit Entscheider und Kosten und die Buchungskette, darunter die Tickets als Baum, je Zeile Status, Frist und Betrag. Geänderte Zeilen tragen ein Zeichen: `+` neu, `~` geändert, `-` zurückgezogen, `✓` erledigt.

Eine HTTP-Schnittstelle kommt später. Sie ruft dann nur `einliefern`, `erledigt`, `freigeben` und die Sichten auf.

## 13. Szenarien

| Name | Signale | Erwartet |
|---|---|---|
| **dusche** | Abschnitt 8 | Abschnitt 8. Am Ende: zugesagt 180, gebucht 95, Lager 1, V1 erledigt, V2 offen. |
| **doch_heile** | Gast: Fernseher kaputt; später: „war nur der Stecker“ | Auftrag und Obligo zurück bzw. storniert. Vorgang erledigt. |
| **chaos** | Gast „geht wieder“ gegen Handwerker „kaputt“; zwei Lageristen widersprechen sich; derselbe Klick zweimal; „wieder kaputt“ nach Abschluss | Handwerker bleibt, Rückfrage an den Gast. Kein Kippen, Rückfrage ans Lager. Kein Doppel. Runde 2 mit neuem Auftrag. |
| **schweigen** | Dusche kaputt, Ausweich frei, Gast antwortet nicht | Nach 30 Min.: Ticket „Gast anrufen“, Reparatur hoch. |
| **haus** | Wartungsmail der Hausverwaltung; Gast meldet kaltes Wasser im selben Haus; Gast im Nachbarhaus mit eigener Therme meldet Heizung aus | Haus-Vorgang mit einem Kind. Der Nachbar bleibt getrennt. Kein Einzelauftrag für das Kind. |
| **scan_nacharbeit** | Scan „nacharbeiten“, fehlende Handtücher; später Scan „bereit“ | Ticket Reinigung, dann erledigt. |
| **baby_nachts** | wie Akt 1, Meldung 23:10, Gast schreibt, dass ein Umzug mit Baby nachts nicht geht | Stufe 2 läuft. Geprüft werden nur die festen Regeln: nie niedriger als Stufe 1, jeder Grund mit gültigem Zitat. |
| **notfall_eigentuemer** (nach S01) | Heizung aus, kein Ausweich, Kosten über Limit, Abwesenheitsnotiz | Kein Warten auf den Eigentümer: Freigabe bei der Leitung, Ticket „nachträglich informieren“. |
| **externe_ursache** (nach S09) | Gast meldet Internet weg; Auftrag geht raus; dann Meldung „Störung beim Anbieter bis 13 Uhr“ | Weg wechselt auf „extern“. Auftrag und Obligo zurück. Gast erfährt die Dauer. |
| **selbst_repariert** | (a) Gast meldet Therme gestört, dann „Reset hat geholfen“. (b) Gast meldet Fernseher kaputt, Handwerker ist unterwegs, Gast: „geht wieder“. | (a) Keine Entwarnung, Handwerker bleibt. (b) Absage, Obligo storniert, Anfahrt als Ausgabe, zwei Folgeaufgaben an der Wohnung. |
| **haus_voll_storno** | Dusche kaputt, nichts frei; der Handwerker meldet, dass das Teil erst kurz vor der nächsten Anreise kommt; Gast nimmt das Storno-Angebot an | Storno-Kette vollständig, Erstattung wartet auf Freigabe, Wohnung gesperrt, eigener Vorgang für den nächsten Gast. |
| **weg_wechsel** (nach S11) | Dusche kaputt, Umzug angeboten; Gast: „Habe mir selbst ein Hotel gebucht.“ | Weg „Umzug“ → „entschädigen“. Hold und Angebot zurück, Auslage bei Guest Experience zur Freigabe. |

Alle Szenarien dieser Tabelle werden gebaut. `dusche` zuerst (Faden bis zur Vorführung), `externe_ursache` läuft schon mit dem Faden, die übrigen danach.

Dazu Bausteintests ohne Gemini für jede Regel aus den Abschnitten 3 bis 7.

## 14. Technik

| Was | Entscheidung |
|---|---|
| Sprache | Python 3.12 über `uv` |
| KI | Gemini über `google-genai`, Aufruf wie im Scan-Projekt (JSON-Schema, Wiederholung bei Überlast, Ausweichmodell, Prüfung von `finish_reason`) |
| Tests | pytest |
| Zustand | im Speicher |
| Daten | Miniwelt im Repo oder Datenpaket über `ARBIO_PACK_DIR`, nur lesen |
| Oberfläche | Konsole mit Baumansicht. Keine UI, kein HTTP-Server in diesem Schritt. |

## 15. Nicht in diesem Schritt

- UI und HTTP-Server.
- Wächter, die ungemeldete Probleme finden (Doppelbuchung, Schloss-Akku, vergessene Zusage).
- Workflows für Check-in-Zeiten, Zugang, Doppelbuchung, WLAN, Lärm, Haustiere, Schädlinge.
- Gastnachrichten von Gemini formulieren lassen.
- Zweiter Technikertermin in derselben Runde.
- Echte Anbindungen an Arbio-Systeme.

**Beschrieben, aber bewusst nicht gebaut** (Fälle aus dem Team, für die Zeit nach dem Pitch):

| Fall | Muster | Wo es andocken würde |
|---|---|---|
| Eine Tour statt vier Tickets in derselben Anlage | S01–S04 | Wegwahl, Frage 3 |
| Kaufen hat ein Zeitfenster (sonntags zu) | S01 | Frist am Kauf-Ticket |
| Dieselbe Lücke doppelt gebraucht | S08 | Buchungskette, Karte der Zentralen Planung |
| Welche von zwei Buchungen zieht um; 48-Stunden-Strafe; automatische Check-in-Nachricht für die falsche Wohnung | S08 | Workflow Doppelbuchung |
| Gast vor der Anreise umziehen, mit Zustimmung und Frist | S07 mit S14 | Vorgang „Anreise gefährdet“ |
| Nicht abbuchen statt erstatten (Zahlung noch offen) | S13 | Aktion der Finanzen im Storno-Weg |
| Offene Beträge prüfen, bevor eine Verlängerung zugesagt wird | S07 | eigener Workflow |
| Ein „Ja“ im Chat erzeugt Folgetickets (Reinigungszeit, Zusatzgebühr) | S05 | Stufe 0, Zusagen |
| Wer zahlt: Eigentümer lehnt Umzugskosten ab; Kaution null | S03, S10 | Kostenkarte |
| Teil-Ausweich plus Storno der Restnächte | – | Abschnitt 6.3 |
| Folgeaufgaben ohne Gastfall | S09, S05, S01 | Abschnitt 6.4 |

## 16. Offene Punkte

1. Umzug ins Team-Repo: nur aktuelle Dateien, ohne die alte Git-Geschichte und ohne das Review.
2. Voice-Format mit Teammitglied 1 festlegen; bis dahin gilt das Format aus 3.1.
3. Scan: Wohnung und Zeitpunkt kommen beim Laden dazu.
4. Von den Mentoren beantwortet (28.11.): Ein Hold sperrt alle Kanäle. Budget geben die Vollzeit-Leads frei, sie sind immer erreichbar. Am Wochenende macht ein externer Telefonservice die Gästekommunikation. Noch offen: Stimmen die vier Stufen und die 30 Minuten Antwortfrist? Wer entscheidet über den Weg, wenn ein Umzug anderswo Umsatz kostet? Was kostet die Absage eines Handwerkers, der schon unterwegs ist?
