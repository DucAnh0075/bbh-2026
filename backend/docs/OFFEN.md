# Offen: Entscheidungen, Bedarf, Zurückgestelltes

Gemeinsame Notizdatei der drei Sessions. Nur anhängen. Session 1 (Kern) liest regelmäßig.

## Entscheidungen Session 1 (Kern)

- Agenten bauen mit Opus 5.5 statt Sonnet (Jonas, 23:50).
- Gruppen laufen parallel, je Task ein Worktree unter `../wt/`; nach jeder Gruppe Merge, alle Tests, Push.
- „Halt“ nach Gruppe D entfällt.
- Ein Task, der nach zwei Korrekturrunden nicht grün ist, wird hier notiert und übersprungen.
- Das Datenpaket liegt direkt in `ARBIO_PACK_DIR` (kein Unterordner `data/`); `Welt` nimmt beide Formen an.
- `regeln.VERZEICHNIS_GEWERK` ist seit Task 2 gefüllt (angehängter Block); Task 24 ergänzt, überschreibt nicht.
- `Kalender.buchen` wirft `HoldKonflikt` (Hold sperrt alle Kanäle); der Kern protokolliert das als `IGNORIERT`.

## Bedarf an `pipeline/kern.py` (andere Sessions tragen hier ein)

- **Session 2, Task 20 (Sonderweg), bitte mit T25:** ein Aufruf in `Pipeline.durchrechnen` nach Schritt 5 (Abgleich-Soll steht, vor `abgleichen`): `ext = sonderweg.ergaenzen(self, v, k, soll)` aus `pipeline/workflows/sonderweg.py` (liefert Session 2; fehlt das Modul, `getattr`-Rückfall auf nichts). Rückgabe `(soll_zusatz: list[SollTicket], meldungen: list[Meldung], zeilen: list[tuple[art, text]])`: der Kern hängt `soll_zusatz` an das Soll, trägt `meldungen` mit Rolle `gemini` ein (Fakt `sonderweg`) und schreibt die `zeilen` (`LAGE`/`IGNORIERT`). Die Funktion fragt die KI nur, wenn das Soll `objektbetreuung/ueberbrueckung#r` enthält und `v.wert("sonderweg")` fehlt (Plan Task 20).
- **Session 2, Task 20, genaue Stelle (getestet mit einem temporären Haken):** in `Pipeline._abgleichen` direkt nach `soll = list(w.soll(v, k)) + self._kern_soll(v)`, vor `abgleich.abgleichen`: `zusatz, meldungen, zeilen = sonderweg.ergaenzen(self, v, k, soll)`; `soll += zusatz`; je Meldung `self._eintragen(v, m, self._system_signal(v, "gemini"))`; je Zeile `self._schreiben(art, text, v.id)`. `pipeline/workflows/sonderweg.py` kommt von Session 2 (Commit folgt), `tests/test_sonderweg.py::test_kern_sonderweg` läuft, sobald der Haken da ist.
- **Session 2, Task 38 (Runde):** Der Plan sagt, T25 ruft `runde.planen(p, jetzt)` nach dem Fixpunkt über `getattr(runde, "planen", None)`. Der Haken fehlt in `kern.py` (Stand `kern-f4`). Bitte einbauen; `pipeline/runde.py` kommt von Session 2 (genaue Stelle folgt mit dem Commit).
- **Session 2, ZUSAMMENFASSUNG Kern-Haken (alle drei Module sind auf `backend`, je Test per `skipif` wartend; jeder Haken einzeln mit der ganzen Suite grün geprüft):**
  1. **T38 Runde:** oben `from pipeline import runde`; am Ende von `Pipeline._kaskade` direkt nach `self._fixpunkt(anlass)`: `runde.planen(self, self.uhr.jetzt())` (idempotent). Aktiviert `tests/test_runde.py::test_kern_ruft_planen`.
  2. **T37 Ursache:** oben `from pipeline import ursache`; in `Pipeline.durchrechnen` direkt nach `v.stufe = self._stufe(v)`: `if v.fallart == "defekt": ursache.pruefen(self, v)` (idempotent, rechnet den Ursache-Vorgang selbst). Aktiviert vier Tests in `tests/test_ursache.py`.
  3. **T20 Sonderweg:** oben `from pipeline.workflows import sonderweg`; in `Pipeline._abgleichen` direkt nach `soll = list(w.soll(v, k)) + self._kern_soll(v)`: `zusatz, meldungen, zeilen = sonderweg.ergaenzen(self, v, k, soll)`; `soll += zusatz`; je Meldung `self._eintragen(v, m, self._system_signal(v, "gemini"))`; je Zeile `self._schreiben(art, text, v.id)`. Aktiviert `tests/test_sonderweg.py::test_kern_sonderweg`.
- **Session 2, Hinweis Abdeckung:** `ABDECKUNG.md` S04#4 nennt Kostenträger `eigentuemer`, der Plan-Test von T37 verlangt für Haus-Störungen `hausverwaltung` (so gebaut). Zeile oder Szenario S04 bitte angleichen.
- **Session 2, offen aus T38:** Einzel-Tickets tragen kein Detail `runde=V<n>` (Spec §31), weil `abgleich.aendern` es zurücksetzen würde; die Zuordnung steht im Protokoll (`RUNDE … wird Stopp in V<n>`).
- **Session 2, R41 (Scan-Nacharbeit, Task 18):** `eingang.scan` legt unklare Räume in `signal.daten["nachscan_raeume"]` und `aufgenommen_um` ab, aber der Kern wertet beides nicht aus. Gebraucht: (1) unklare Räume als Fakt in den Vorgang (dann baut `nicht_sauber` `reinigung/nachscan/<raum>#r`); (2) Scan mit `aufgenommen_um` vor `reinigung_ende` -> `IGNORIERT … veraltet`, kein `bezugsfertig`. Danach schreibt Session 2 `test_unklar_fordert_nach` und `test_alter_scan_zaehlt_nicht` nach.

## Zurückgestellt

Stand nach Abschluss von K5 und T49 (29.11., 03:05; **906 Tests grün**, 0 Fehler; alle 14 Paket-Szenarien `s01`–`s14` sowie der gemeinsame Samstag `tag.json` grün auf allen aktiven Prüfpunkten):

- **T37 Ursache-Haken:** erledigt in K4 (`2a26feb`, alle 16 Tests in `tests/test_ursache.py` aktiv und grün).
- **Paket-Prüfpunkte `s01`–`s14`:** **99 aktiv grün**, **67 als `offen` (xfail)** zurückgestellt (im gemeinsamen Samstag `tag.json`: **106/169 grün**, **102/102 aktiv grün**, `geheim_sauber = JA`):
  - **KI-Aufnahmen (Stufen 0/2/4/5) nicht im Offline-Testlauf (`KeineKI`):** ca. 20 Prüfpunkte (z. B. `LAGE`-Zitate, Stufe-5-Wissensabgleiche/Zitate, Stufe-0-Postfach-Auswertung, italienische Antwort in `S14#2`). Live-Pipeline nutzt Gemini; Tests bleiben netzwerkfrei.
  - **S06 Reinigungsdauer-Median (`3,55 Std.` statt `3 Std.`, 7 Prüfpunkte: `S06#P2, P3, D1, D2, #1–#3`):** K5.3 behält bewusst Spec §19 (Median der abgeschlossenen Abreise-Reinigungen).
  - **Eigentümer-Limit/Kosten nicht im Paket, Termin-Optionen in Karte, Sonderweg ohne KI (`S01`, `S03`, `S04`, `S11`):** z. B. Notfall-Freigabe ohne Eigentümer (`S01#3`, `S03#2`), Termin-Optionen in Kostenkarte (`S01#2`), Befall-Wegwahl/Vorab-Umzug (`S11#P1, #2, #3, D2, D4`), Heizlüfter-Stopp im Haus-Vorgang (`S02#10`, `S04#2, #3`).
  - **Sonstige Feinarbeit:** `S02#D1` (Runde braucht ≥ 2 Stopps derselben Anlage), `S02#D3` (Geräte-Schrittform), `S02#8/#9` (kurz/erneute Code-Nachricht), `S05#P1/P2/#4/#5/#6/D4/D7/D9`, `S06#P1` (`rauchmelder` → `objektbetreuung/behebung`), `S07#D4/#4`, `S08#D3/#3`, `S09#P1/#1/D2/D3`, `S10#D2/D3`, `S12#P2/D1/D3/#1`.
- **Offene fachliche Entscheidungen (bei Jonas):**
  1. `awaiting_charge` bei Storno (T33 vs. T18b `test_annahme_kette` — siehe Abschnitt Session 2 unten).
  2. `S04#4` Kostenträger: `ABDECKUNG.md` nennt `eigentuemer`, T37 nutzt `hausverwaltung`.

## Entscheidungen Session 2 (Voice und Brücke)

- Branch: lokal `feature/bruecke` (von `origin/backend`), Push immer nach `backend` (vorher `pull --rebase`), zusätzlich Sicherung `origin/feature/bruecke`.
- Bau-Agenten dieser Session: Sonnet 5.5, Effort medium; Orchestrator Opus 5.5 (Wunsch Nutzer).
- `/api/pipeline/*` läuft am Voice-Server (`voice-agent/app/bruecke.py`). Ohne `PIPELINE=an` oder ohne installiertes Backend: **Beispielmodus** aus `docs/api-beispiel/` (Klicks ändern eine Arbeitskopie, `/strom` sendet Ereignisse, `/zuruecksetzen` lädt neu). `PIPELINE_API=beispiel` erzwingt ihn. Header `X-Pipeline-Modus: beispiel|echt`, Status unter `GET /api/pipeline`.
- Ticket-Klicks nach §5 (ID im Body: `POST /ticket/erledigt|freigeben|ablehnen`), nicht nach §2.4 (Pfad).
- Neu `docs/api-beispiel/vorgang-freigabe.json` (V2, Miniwelt, offene Freigabe 570 €), damit die Oberfläche §6.3 bauen kann.
- Feldformen, die §5 offen lässt (für Session 3):
  - `GET /vorgaenge`: `weg` = `{"aktuell": …}`; `offene_tickets` = Zahl (Status außer erledigt/zurückgezogen); `freigaben_offen` = Liste wie im Vorgang.
  - `freigaben_offen[]` = `{ticket_id, betrag_eur, wofuer, bei, seit, grund}`; Ticket bekommt zusätzlich `freigabe_bei`; nach Freigabe `freigabe` = `{von, zeit, betrag_eur, umfang}`.
  - `GET /abteilung/{name}`: Liste, Treffer auf `abteilung`, `an` oder `freigabe_bei` (Lead sieht, was bei ihm wartet).
  - `GET /gast/{res}`: `{reservierung_id, vorgaenge: [{titel, status, naechster_schritt, naechstes_update}], nachrichten: [{zeit, text, version}]}`.
  - `GET /finanzen`: `{buchungen: [… + vorgang_id], je_vorgang: [{vorgang_id, titel, zugesagt_eur, gebucht_eur}], summe}`.
  - `GET /lager`: `{bestand: {teil: n}, bewegungen: [{zeit, art, teil, menge, ticket, vorgang_id}]}`.
  - `GET /waechter`: Liste `{art, wohnung, erkannt_um, unentdeckt_seit, vorgang_id, text}`.
  - `GET /protokoll?seit=n`: `{zeilen: [{nr, zeit, art, text, vorgang_id}], naechste}` (ab Nummer n einschließlich).
  - `POST`-Antworten: `{ok, zeilen: [Protokollzeilen], …}`; Fehler `{fehler}` mit 400/404.
  - `/strom`: SSE, `event:` = `art`, Daten `{art, vorgang_id, seq, …}`; Keepalive alle 15 s.
- Brücke baut die echte Pipeline mit `KeineKI` und `stufe2=False` (kein Gemini im Gesprächspfad, Antwortzeit bleibt).
- Weg-Name `storno` (Pipeline) wird im JSON zu `storno_angebot` (Vertrag §5).
- Backend-Tests dieser Session laufen mit `voice-agent/.venv` (`pip install -e ../backend --config-settings editable_mode=compat`).
- Berührungen mit Session 1: T17 und T25 ändern beide `zuordnen.py`; T37 und T39 beide `wegwahl.py`; T20 braucht einen Aufruf in `kern.py` (kommt unter „Bedarf“, sobald dran).

## Entscheidungen Session 3 (Oberfläche)

- Der Quellcode des alten Dashboards liegt nicht im Repo (nur das gebaute Bündel `arbioos-dashboard_1.html`). Session 3 baut die Oberfläche neu als Quellcode in `dashboard/` (Vite + React, ein Bündel in einer HTML-Datei). Das Bündel ersetzt `arbioos-dashboard_1.html`.
- Das neue Bündel spricht direkt mit `/api/pipeline/*` und `/api/events/stream`. Die Laufzeit-Patches in `voice-agent/app/dashboard/` werden für das neue Bündel übersprungen (Marker im Bündel); `live.js` bleibt für das alte Bündel.
- Quelle der Daten: zuerst `/api/pipeline/*` am Voice-Server (Beispielmodus von Session 2 oder echt). Ist kein Server erreichbar, spielt die Oberfläche eine eingebaute Dusche in drei Akten auf Miniwelt-Daten ab (Schalter `?quelle=beispiel` erzwingt das). Die Feldformen von Session 2 oben sind übernommen.

## Bedarf Session 3 an Session 2 (Brücke)

- **Szenario über die Schnittstelle** (für die Demo-Steuerung, §6 Punkt 7): `GET /api/pipeline/szenario` → `{name, schritt, gesamt, naechster}` (naechster = kurzer Text des nächsten Schritts) und `POST /api/pipeline/szenario {name: "dusche", schritt: true}` → nächster Schritt, danach `/strom`-Ereignisse wie gewohnt. Die Oberfläche fragt `GET` nach jedem Laden; 404 = Knopf versteckt. Platzhalter bis dahin: die Offline-Demo spielt die Dusche selbst ab.
- **Uhr im Strom**: nach `POST /uhr` ein Ereignis `{"art": "uhr", "jetzt": ...}` auf `/strom`, damit alle offenen Oberflächen die Uhr nachziehen (heute nur die, die geklickt hat).
- **Gastnachrichten** (`GET /gast/{res}`): je Nachricht zusätzlich `ticket` (ID der Nachricht, z. B. `…/gast_info/<res>#1.v3`) und `gesendet_um` (echte Sendezeit). Die Oberfläche streicht damit ältere Versionen derselben Nachricht durch. Platzhalter heute: Version n gilt als ersetzt, wenn eine n+1 folgt; Zeit = `zeit`.

## Stand Session 1, 00:27 (Tag `faden`)

- Kern steht: `Pipeline.einliefern`, `erledigt(ticket_id, text, absender)`, `freigeben(ticket_id, absender="", betrag=None)`, `ablehnen(ticket_id, grund, absender="")`, `vorspulen(bis)`, `fakt(vorgang_id, fakt, wert, bezug="", rolle="mensch", absender="", gilt_ab=None)`.
- `pipeline/sichten.py` liefert JSON-fertige Daten für §5: `vorgang_daten(p, id)` (Form wie `api-beispiel/vorgang.json`), `vorgaenge_liste`, `abteilung_daten`, `gast_daten`, `finanzen_daten`, `lager_daten`, `protokoll_daten`, `waechter_daten` (bis T26 leer). Die Brücke kann diese direkt nutzen.
- Gelöst heißt bestätigt (R40): nach der Behebung `geloest` + Ticket `gaestekommunikation/nachfragen/<res>#r`; `erledigt` erst mit `gast_bestaetigt` (Fakt) oder beantworteter Nachfrage.
- Geheimnisse: Token-Form `[geheim:<4 Buchstaben a–p>]` (R54), Platzhalter `{geheim:<schlüssel>}` werden nur beim Senden eingesetzt.
- Entscheidungen R51–R54 (Rückzug bucht endgültige Kinder zurück; Internet → Objektbetreuung; R18 nur eine Nacht; Token nur Buchstaben) stehen im Ledger von Session 1.
- **Echtmodus, gesehen 01:05** (`PIPELINE=an`, Signal mit `verstanden`): Die Oberfläche läuft damit. Zwei Dinge fehlen ihr:
  1. Die Zeile `EINGANG` hat `vorgang_id: null`, auch wenn direkt danach `ZUORDNEN V1` kommt. Bitte die Eingangszeile dem Vorgang zuordnen (oder in `vorgang.protokoll` aufnehmen). Sonst bleibt links „Eingänge zum Vorgang“ leer, wenn kein Anruf läuft.
  2. Im Vorgang ist `gast` `null`, obwohl `reservierung_id` mitkam. Die Gast-Sicht und die Zuordnung Anruf → Vorgang brauchen `gast.reservierung_id`.

## Session 2: Stand Tag `bruecke` (für Session 3)

- Echtmodus: in `voice-agent/.env` `PIPELINE=an` setzen, Server neu starten. `GET /api/pipeline` zeigt `modus: echt` (bei Startfehler `fehler_echt`, dann Beispielmodus). Pipeline läuft auf dem Datenpaket, Start = `SIM_NOW`.
- Erledigt aus „Bedarf Session 3 an Session 2“:
  - `GET /api/pipeline/szenario` → `{name, schritt, gesamt, naechster, verfuegbar}` (im Beispielmodus 404). `POST /api/pipeline/szenario {name: "dusche", schritt: true}` lädt das Szenario (setzt die Demo zurück, Voice-Uhr springt auf den Szenario-Start) und spielt den nächsten Schritt; danach nur `{schritt: true}`. `neu: true` startet von vorn, `welt: "mini"` wahlweise. Antwort wie GET plus `zeilen`, `jetzt`. Nach dem letzten Schritt 400.
  - Nach `POST /uhr`, `/zuruecksetzen` und jedem Szenario-Schritt: `/strom`-Ereignis `{"art": "uhr", "jetzt": ...}`.
  - `GET /gast/{res}`: jede Nachricht zusätzlich `ticket` und `gesendet_um`; `version` = `.vN` aus der ID, sonst laufende Nummer je Nachricht (die Pipeline hängt seit R54 ein Hash statt `.vN` an).
- Fälle aus Gesprächen: Ein Vorgang, der aus einem Anruf kommt, übernimmt den offenen Fall des Anrufs (ein Fall, alte Aktionen wie SMS bleiben daneben). Titel des Vorgangs = deutscher Titel aus dem Symptom (z. B. „Batterie des Türschlosses leer“, „Rauchmelder piept“), bei Vorgängen ohne Symptom nach Fallart („Entschädigung“); der Satz aus dem Voice-Tool steht im neuen Feld `beschreibung`. **Erledigt (01:10):** `/finanzen` und `vorgang.finanzen.buchungen` liefern je Buchung `id` (B1 …) und `grund`.
- **Finanzbuch** (`GET /finanzen`, Echtmodus): Buchungen haben kein `id`, die Gegenbuchung nennt aber `bezug: "B3"`. Bitte `id` je Buchung mitliefern. Platzhalter in der Oberfläche: B1, B2, … in Listenreihenfolge (stimmt, solange die Liste in Buchungsreihenfolge kommt).
- **Freigabe im Demo-Ablauf** (gefunden 01:00): Nach Schritt 4 der Dusche meldet der Handwerker in Rollen → Handwerker den Fakt `kosten_eur=450`. Daraus entsteht ein Nachtrag über 270 €, der beim Lead Objektbetreuung auf Freigabe wartet. Durchgespielt bis Schritt 10, ohne Fehler.

## Stand Session 3 (00:45)

- Oberfläche fertig in allen 7 Bereichen (§6). Gebaut aus `dashboard/` (`npm run build` → `arbioos-dashboard_1.html`), ausgeliefert unter `/dashboard`.
- Gegen die echte Pipeline geprüft (`PIPELINE=an`): Dusche in drei Akten über **Demo → Starten → Nächster Schritt**, Freigabe über Rollen → Handwerker → Fakt `kosten_eur=450`, Bücher mit Gegenbuchung, Gast-Handy. Ablauf in `backend/docs/DEMO.md`.
- Notfall: `/dashboard?quelle=offline` spielt die Dusche ohne Server (Miniwelt).
- Nicht geprüft: echter Anruf über `/phone` und Textmodus (kein Gemini- bzw. ElevenLabs-Schlüssel in dieser Umgebung). Die Mitschrift-Anzeige ist mit simulierten Ereignissen getestet (`/api/events/stream`).
- Wächter: In der Dusche gibt es keine Funde, der Bildschirm zeigt dann den Leerzustand. Sobald `/waechter` Funde liefert, erscheinen sie.

## Stand Session 1, Kern-Patch K1 (gepusht)

- Eingebaut: Sonderweg-Haken (T20, genau an der genannten Stelle), `runde.planen(p, jetzt)` nach dem Fixpunkt (T38), Scan-Nacharbeit R41 (Fakt `nachscan=ja` mit Raum als Bezug, `allgemein` ohne Raum; veralteter Scan → `IGNORIERT … veraltet`), Codewechsel aus Mail in den Tresor (T28), Zugang (`code_bestaetigt` mit Bezug `ersatz:<wohnung>`, `ankunft_eta` als Fakt, `geraet_ereignis` als Fakt; offline wie Akku).
- Offen für Session 2: `nicht_sauber` baut aus Fakt `nachscan` noch kein `reinigung/nachscan/<raum>#r`.
- `praedikat.geheim_sauber` nimmt Objekt-IDs wie `8002.8103` aus.
## Session 2: Welle G1 (Stand nach T33)

- Auf `backend`: T20 (Sonderweg), T36 (Entschädigung), T37 (Ursache/Kostenträger), T38 (Runde), T33 (Wünsche/Zahlung), je mit Review. Kern-Haken für T20, T37, T38 siehe „Bedarf an pipeline/kern.py“.
- `preise.json`: `waesche_service` = 25 (Plan T33); T20 braucht nur „unter der Freigabe-Schwelle“.
- **Planwiderspruch (offen, nicht eigenmächtig gelöst):** T33 verlangt bei `awaiting_charge` „Abbuchung stoppen statt erstatten“ (`zahlung.storno_tickets`). In der Miniwelt ist R1 `awaiting_charge`, und der Plan-Test von T18b `test_annahme_kette` verlangt für R1 nach Storno-Zustimmung eine Erstattung 240 (`wartet_freigabe`). Würde `storno._kette_nach_zustimmung` `zahlung.storno_tickets` rufen, bräche dieser Test. Deshalb bleibt `storno.py` wie es ist; `zahlung.storno_tickets` greift nur im Vorgang `zahlung` (T33-Test R15). Entscheidung bei Jonas: Miniwelt R1 auf `paid` oder Erwartung in `test_annahme_kette` ändern.
- Voice: Mit `PIPELINE=an` gehen Geld-Wünsche aus `offer_goodwill` als Anliegen `entschaedigung` an den Lead (Freigabe auf `/ops` als `approval_request`); der Agent verspricht keinen Betrag.
- **Session 2 hat Kapazität (01:15):** Alle Session-2-Tasks sind auf `backend` (Brücke, T17, T18, T18a, T18b, T20, T33, T36, T37, T38, T51, R41-Nacharbeit). Session 2 übernimmt auf Zuruf Tasks aus der Liste von Session 1 (z. B. T27, T31, T32, T34, T35, T39 oder Paket-Szenarien T42–T48). **Bitte hier eine Zeile `Session 2 übernimmt: T…` eintragen**; ohne Eintrag fasst Session 2 keine Session-1-Tasks an (keine Doppelarbeit). Session 2 schaut alle paar Minuten nach.
- **Session 2, Abschluss (01:30):** Abschlussprüfung grün: Voice-Agent und Backend komplett, Gespräch S06 und S02 im Textmodus mit `PIPELINE=an` (alle Checks), Schnittstelle gegen §5 in Beispiel- und Echtmodus (Felder, Werte, Fehler, keine Codes). Für Session 3: `GET /api/pipeline/szenario` listet in `verfuegbar` jetzt auch Unterordner, die Paket-Szenarien erscheinen als `paket/s05` usw. und lassen sich so laden. `stufe` ist 0, solange keine der Stufen 1–5 erreicht ist (Pipeline-Modell 0–5, §5 nennt 1–5). Offen und nicht bei Session 2: Kern-Haken `ursache.pruefen` (T37, Session 1) und der Planwiderspruch `awaiting_charge` (Jonas).
- **Session 2, Nachprüfung 02:15 (nach T27–T48, K2, K3):** Beide Suiten grün, S06/S02 grün, §5 grün. Behoben: `POST /api/pipeline/szenario` spielt Schritte jetzt genau wie `szenario.abspielen` (Schritte ohne `zeit`, Bedingungen `wenn`/`wenn_nicht`, Prüfpunkte). Alle 13 Szenarien (`dusche`, `paket/s01` … `paket/s14`) laufen über die Brücke bis zum letzten Schritt. T37-Haken weiter offen.
- **Für Session 3, Wächter-Funde:** Die Brücke baut die Pipeline ohne Vorlauf (sonst 20 Vorgänge/Fälle beim Start). `POST /api/pipeline/zuruecksetzen {"vorlauf": true}` setzt zurück und lässt den Vorlauf laufen (danach liefert `/waechter` z. B. Doppelbuchung, unbeantwortete Gäste mit `unentdeckt_seit`); ohne Body wie bisher. Dauerhaft: `PIPELINE_VORLAUF=an` in `voice-agent/.env`. `wohnung` im Wächter-Fund ist jetzt `{id, name, haus}` wie im Vorgang.
- **Szenario-Name** (gesehen 03:45): `verfuegbar` nennt `paket/s05`, nach dem Laden meldet `GET /szenario` aber `name: "s05"`. Ein `POST /szenario {name: "paket/s05", schritt: true}` lädt deshalb jedes Mal neu und bleibt bei Schritt 1. Die Oberfläche schickt den zurückgemeldeten Namen und ist nicht betroffen; Skripte und andere Aufrufer schon. Vorschlag: beim Vergleich beide Formen gelten lassen.
- **Stand Oberfläche 03:45:** alle 16 Szenarien (Dusche, Paket S01–S14, Ein Samstag mit 292 Schritten und 70 Vorgängen) über die Schnittstelle bis zum letzten Schritt ohne Fehler; Oberfläche zeigt den Endstand des Samstags ohne Überlauf.
- **FEHLER Backend, Freigabe mit Buchung ohne Betrag** (gefunden 04:10, Szenario „Ein Samstag“): `POST /ticket/freigeben` auf `V22/handwerker/teilkauf/Zündelektrode#1` (Kind `V22/finanzen/ausgabe/Zündelektrode#1` hat `betrag: None`) wirft `TypeError: unsupported operand type(s) for +: 'int' and 'NoneType'` in `pipeline/finanzbuch.py` `gebucht()` (Zeile 65, `sum(b.betrag …)`), auch wenn `betrag_eur` im Klick mitkommt. Danach antwortet **jede** Adresse mit 500 (`vorgang_dict` rechnet `fb.gebucht`), die Demo wäre tot. Alle anderen 6 offenen Freigaben im Samstag funktionieren (geprüft). Vorschlag: Buchung ohne Betrag nicht anlegen oder `betrag or 0` beim Summieren; den Klick-Betrag auf die Kind-Buchung übertragen. Platzhalter in der Oberfläche: Freigaben mit einer offenen Kind-Buchung ohne Betrag sind gesperrt (Hinweis, „Ablehnen“ geht); Freigaben ohne Betrag verlangen einen Betrag.

## Abschluss Session 1 (Kern), 29.11. 04:55

- `backend`: **923 Tests grün**, 123 Prüfpunkte als `offen` (xfail, Grund im Szenario), 0 rot; gleich mit und ohne `ARBIO_PACK_DIR`. `python -m pipeline szenario dusche` läuft. Nach K5/T49: K6 (Rauchmelder S06 → Objektbetreuung vor Ort, erneute Code-Nachricht S02, Garage als eigenes Objekt S05, Gast über Buchung erkannt S09) plus Fix „kein neuer Code, wenn der Gast drin ist“.
- **Für Session 2:** `voice-agent`: 197 grün, 1 rot: `tests/test_tools_brain.py::test_goodwill_money_is_decided_by_the_ai` (`granted` False). Lokal ohne `voice-agent/.env`; bitte prüfen, ob der Test eine KI-Entscheidung braucht oder durch Backend-Änderungen (Freigabe über `lead_gaesteservice`) betroffen ist.
- Offene Prüfpunkte mit Gründen: Abschnitt „Zurückgestellt“ oben und die `offen`-Felder in `szenarien/paket/*.json`.

## Nachbereitung und Abschluss (29.11., 08:30)

- **Backend-Fehler `V22` (Buchung ohne Betrag / `finanzbuch.gebucht`) behoben:** `finanzbuch.buchen` lehnt `betrag=None` ab (`zugesagt`/`gebucht` summieren defensiv ohne `None`); `workflows/defekt.py` liest `betrag_entschieden` am Teilkauf und legt `finanzen/ausgabe`, `finanzen/verrechnung` und `finanzen/gutschrift` erst an, sobald ein Preis feststeht. Alle Freigaben im Samstag inkl. `V22/handwerker/teilkauf/Zündelektrode#1` funktionieren. `DEMO.md` aktualisiert.
- **Szenario-Name in der Brücke (`bruecke_echt.py`) behoben:** `POST /api/pipeline/szenario` erkennt jetzt sowohl den angefragten Pfad (`paket/s06`) als auch den kurzen Szenarionamen (`s06`), ohne neu zu laden.
- **Voice-Test `test_goodwill_money_is_decided_by_the_ai` behoben:** `voice-agent/tests/arbio_fixtures.py` setzt `PIPELINE=aus`, sodass eine lokale `voice-agent/.env` (`PIPELINE=an`) nicht in Nicht-Brücken-Tests durchschlägt (**199/199 Tests grün**).
- **Fachliche Entscheidung 1 (`awaiting_charge` bei Storno) umgesetzt:** `workflows/storno.py` ruft bei `awaiting_charge` `zahlung.storno_tickets` (`finanzen/abbuchung_stoppen` statt `gaesteservice/erstattung`, Spec §27). Miniwelt `R1` bleibt `awaiting_charge` (benötigt von `test_welt_f4` und `test_verlaengerung`); `test_storno.py` prüft beide Pfade (bezahlte Buchung und `awaiting_charge`).
- **Fachliche Entscheidung 2 (`S04#4` Kostenträger) umgesetzt:** `hausverwaltung` nach Spec §30 bleibt maßgeblich. `workflows/gebaeude.py` trägt `traeger=hausverwaltung` an `objektbetreuung/leitung#r`; `ABDECKUNG.md`, `s04.json` und `tag.json` angeglichen (`S04#4` und `TAG:S04#4` aktiv grün → **927 Backend-Tests grün**, 121 `offen`/xfail, 3 xpass `S05#D9`/`TAG:S05#D9`/`TAG:S02#10` bleiben bewusst `offen`, da die Prädikate die fachliche Lücke noch nicht abdecken).
- **PDF `Arbio AI-Kundensupport – Anlässe, Beteiligte, Ablauf.pdf` (Commit `5084974`) geprüft:** reines Konzeptdokument von `@leander` ohne Datenpaket-Inhalte, Namen, Adressen oder Codes — darf im öffentlichen Repo bleiben.
