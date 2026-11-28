# Voice Agent · Plan

Der Gast ruft die Arbio-Nummer an und spricht mit einem Agenten, der wie ein Mensch klingt. Der Agent kennt die
Wohnung, löst das Problem im Gespräch und erledigt im Hintergrund alles Weitere: Fall anlegen, Reinigung verschieben,
Techniker beauftragen, Codes per SMS schicken. Er hält sich an [AI_POLICY.md](../AI_POLICY.md),
[PLAYBOOKS.md](../PLAYBOOKS.md) und [GUEST_GUIDELINES.md](../GUEST_GUIDELINES.md).

## Ziel für die Demo

1. **S06 · Rauchmelder, Wien** (Demo-Szenario aus dem README). Markus Hoffmann ruft an: Der Rauchmelder piept, und sie
   wollen bis 13:00 bleiben. Der Agent erklärt, wie man den Melder abdreht, und bietet als Entschuldigung einen
   kostenlosen Late Check-out bis 12:00 an. Er verschiebt die Reinigung von Sauber & Co, legt einen Auftrag für den
   neuen Melder an und informiert die nächsten Gäste (Berger), ab wann die Wohnung frei ist.
2. **S02 · Nachts ausgesperrt, Berlin.** Daniel Okafor ruft um 23:52 an: Das Keypad blinkt rot. Der Agent sieht die
   Batterie auf 5 % und das Schloss offline. Er liest **keinen Code am Telefon vor**, sondern schickt die Anleitung
   zur Schlüsselbox per SMS. Er legt zwei Aufträge an (Batterie tauschen, Schlüssel zurück) und warnt, dass im Haus
   das Warmwasser ausgefallen ist (S04).

## Architektur

```
Telefon ─► Twilio-Nummer ─► Media Stream (WebSocket, μ-law 8 kHz) ─┐
Browser-Mikrofon (Testmodus, kostenlos bei Twilio) ────────────────┤
                                                                   ▼
                                          FastAPI + Pipecat-Pipeline (Python 3.12, Windows)
                                      ElevenLabs STT ─► Gemini (Tools) ─► ElevenLabs TTS
                                                              │
                         ┌────────────────────────────────────┼─────────────────────────┐
                         ▼                                    ▼                         ▼
                 Arbio-Daten (JSON,              Fälle und Aktionsprotokoll      SMS / Anrufe
                 Vererbung Einheit→Gebäude       (JSON-Datei, später API         (Twilio, sonst
                 →Objekt→Stadt)                  für das Team-Dashboard)          nur Protokoll)
```

- **Telefonie:** Twilio Media Streams und Pipecat mit `TwilioFrameSerializer`.
- **Sprache:** Pipecat `ElevenLabsRealtimeSTTService` (Scribe v3 Live) und `ElevenLabsDialogueTTSService`
  (`eleven_v4_turbo`, Fallback `eleven_flash_v2_5` über `ElevenLabsTTSService`). Sprechpausen erkennt lokal Silero-VAD mit Smart-Turn. Stimme pro Sprache einstellbar
  (Standard: die mehrsprachige Stimme Sarah für alle Sprachen, eigene Stimmen aus dem Account wählbar). Dazu
  `speed` für das Tempo (nur Flash) und `stability` für den Ausdruck.
- **Sprache automatisch:** Start mit `guest.preferredLanguage` des erkannten Anrufers, also Deutsch bei S06
  (Hoffmann) und Englisch bei S02 (Okafor). Spricht der Gast eine andere Sprache, wechseln Spracherkennung und Stimme
  mit (über das Tool `switch_language`). Standard ist `STT_LANGUAGE_MODE=fixed`, das ist genauer; `any` erkennt die Sprache automatisch. Sprachen außerhalb von de/en/fr/es/pt beantwortet der Agent auf Englisch.
- **Gehirn:** Gemini über den Gemini-Key (`GEMINI_API_KEY`, wie bei `room-scan`).
  - Pipecat-Baustein `GoogleLLMService` mit Function Calling und Streaming.
  - Das Modell steht in `LLM_MODEL`. Standard ist `gemini-4-neon`, das nutzt das Team schon.
  - Team B prüft mit `client.models.list()`, welche Modelle der Key hat, und misst die Antwortzeit. Gibt es ein
    schnelleres Modell, das Tools zuverlässig aufruft, wird es Standard. Ziel ist, dass die erste Silbe in unter
    1,5 Sekunden kommt.
  - Gemini dient nur als Text-Gehirn. Gemini Live (Sprache zu Sprache) nutzen wir nicht, weil die Stimme von ElevenLabs
    kommt.
  - Kurze Sätze, damit es sich wie ein Telefonat anfühlt. Während ein Tool läuft, sagt der Agent einen Füllsatz
    („Moment, ich schaue kurz nach“).
- **Simulierte Uhr:** Die Daten sind ein Schnappschuss vom Sa 28.11.2026 um 10:00. `SIM_NOW` in der `.env` setzt die
  Uhrzeit. S02 läuft mit `2026-11-28T23:50`.

## Ordner und Zuständigkeiten

```
voice-agent/
  requirements.txt, .env.example, README.md
  app/
    context.py        CallContext (gemeinsamer Vertrag, steht schon)          · Lead
    config.py         Einstellungen aus .env                                  · Lead
    server.py         FastAPI: /twilio/voice (TwiML), /ws/twilio, /client     · A
    pipeline.py       build_pipeline(transport, ctx): STT → LLM → TTS          · A
    voice.py          Stimmen pro Sprache, ElevenLabs voice settings, /voice-API · A
    brain/prompt.py   build_system_prompt(ctx) aus Policy und Playbooks        · B
    brain/tools.py    TOOL_SCHEMAS + async dispatch(name, args, ctx)          · B
    arbio/store.py    Arbio-Daten laden, Vererbung, Abfragen                   · B
    cases/store.py    Fälle, Aktionen, Gesprächsprotokoll (JSON)              · C
    cases/notify.py   send_sms, place_call (Twilio oder nur Protokoll)        · C
    sim/clock.py      now() mit SIM_NOW                                       · C
  data/arbio/         Kopie des Datenpakets                                    · Lead
  scripts/text_chat.py  Gespräch per Tastatur ohne Audio (kostet keine ElevenLabs-Credits)  · C
  scripts/scenario.py   S06 und S02 automatisch als Text durchspielen          · C
  tests/                                                                     · B, C
```

## Verträge zwischen den Teilen

- `app/context.py`: `CallContext` mit Anrufernummer, Kanal, Sprache, `reservation_id`, `unit_id`, `case_ids` und
  Transcript. Ein Objekt pro Anruf, es wird an alle Tools übergeben.
- `brain/tools.py`
  - `TOOL_SCHEMAS: list[dict]`: neutrales Format mit `name`, `description` und `properties`/`required` als JSON-Schema.
    A wandelt es in Pipecats `FunctionSchema`/`ToolsSchema` um. So bleibt das Modell austauschbar.
  - `async def dispatch(name: str, args: dict, ctx: CallContext) -> dict`
  - A bindet beides über die Function-Calling-API von Pipecat ein.
- `brain/prompt.py`: `build_system_prompt(ctx) -> str`
- `cases/store.py`
  - `create_case(ctx, type, priority, summary, team) -> case`
  - `add_action(case_id, kind, target, text, status)`
  - `close_case`, `list_cases`, `append_transcript`
- `cases/notify.py`
  - `async send_sms(to, text) -> dict`
  - `async place_call(to, purpose, script) -> dict`
  - Umschaltbar über `OUTBOUND_MODE`:
    - `simulated` (Standard): Anruf oder SMS landen mit Text und simulierter Bestätigung im Protokoll.
    - `live`: Twilio ruft wirklich an. Ziel ist eine Teamnummer aus `DEMO_CONTACT_<ROLLE>`, zum Beispiel
      `DEMO_CONTACT_CLEANING`, also nie eine Nummer aus dem Datenpaket. Der Agent führt das Gespräch dann mit eigener
      Pipeline und eigener Stimme (z. B. „Arbio Ops“).
  - Die Antwort hat in beiden Modi dieselbe Form.

## Tools für das Gehirn (Team B)

| Tool | Was es tut | Policy |
|---|---|---|
| `identify_caller` | Anrufer über `guest.phone` finden, sonst über Name oder Buchungsnummer | vor allem anderen |
| `get_stay_context` | Buchung, Wohnung (mit Vererbung), Check-in-Schritte, Ausstattung mit Status, Hausregeln, Knowledge-Einträge, laufende Aufträge | |
| `get_lock_status` | Schloss, Batterie, `lastSeenAt`, Backup-Weg | |
| `send_access_instructions_sms` | Codes oder Anleitung **nur per SMS** an die verifizierte Nummer | nie am Telefon vorlesen |
| `check_cleaning_plan` / `move_cleaning` | nächste An- und Abreise, Reinigungszeit verschieben, Reinigungspartner informieren | P07 |
| `check_availability` | Verlängerung oder Ersatzwohnung | P08, P11, Umzug braucht Freigabe |
| `create_case` / `create_job` | Fall oder Auftrag mit Team, Priorität und Frist | Playbooks |
| `notify_person` | Reinigung, Field Ops, Techniker: Anruf oder SMS (Eigentümer nie direkt) | AI_POLICY |
| `offer_goodwill` | kostenloser Late Check-out als Entschuldigung; Geld nur bis zum Limit, sonst Freigabe anfragen | P15 |
| `escalate_to_human` | an einen Menschen übergeben (nachts Marek), mit Zusammenfassung | Gefahr: zuerst 112 |

## Team

| Wer | Rolle | Liefert |
|---|---|---|
| **A · Voice Engineer** | Telefonie, Audio, Stimme | Server, Pipecat-Pipeline mit ElevenLabs STT/TTS, Twilio und Browser-Testmodus, Unterbrechen (Barge-in), Stimmeinstellungen, geringe Latenz |
| **B · Agent Engineer** | Gehirn und Wissen | Datenschicht für das Arbio-Paket, System-Prompt aus Policy und Playbooks, alle Tools mit Tests |
| **C · Ops & Demo Engineer** | Fälle, Benachrichtigungen, Demo | Fall- und Aktionsprotokoll, SMS und Anrufe, simulierte Uhr, Text-Chat und Szenario-Skripte für S06 und S02, README und Startanleitung |
| **Lead (ich)** | Koordination | Grundgerüst und Verträge, Zusammenführen, Ende-zu-Ende-Test, Abstimmung mit dem Team-Dashboard |

## Kosten

- **ElevenLabs:** Sprachausgabe kostet Credits pro Zeichen (Flash und v4 Turbo die Hälfte), Spracherkennung wird pro
  Minute Audio abgerechnet. Entwickelt und getestet wird deshalb im **Text-Modus ohne ElevenLabs**. Echte Anrufe
  gibt es nur für Ende-zu-Ende-Tests und die Demo.
- **Gemini:** über den vorhandenen Key, den das Team schon nutzt. Ein Anthropic-Key ist nicht nötig.
- **Twilio:** kostenloser Testaccount mit Startguthaben (etwa 15 $), **nichts aufladen**.
  - Eine US-Nummer holen.
  - Die eigene Handynummer und die Teamnummern als Verified Caller IDs eintragen. Nur diese Nummern dürfen anrufen
    und angerufen werden.
  - Vor jedem Anruf kommt eine kurze Twilio-Ansage. Für die Demo ist das in Ordnung.
- **Ohne Twilio:** Der Browser-Modus kostet nichts und dient als Ausweg, falls das Telefon in der Demo nicht klappt.

## Schlüssel und Einstellungen (`voice-agent/.env`, nie committen)

```
GEMINI_API_KEY=            # Gehirn
LLM_MODEL=gemini-4-neon
ELEVENLABS_API_KEY=        # Stimme und Spracherkennung
TWILIO_ACCOUNT_SID=        # erst für echte Anrufe nötig
TWILIO_AUTH_TOKEN=
TWILIO_PHONE_NUMBER=
PUBLIC_URL=                # ngrok-Adresse für Twilio
OUTBOUND_MODE=simulated    # oder live
DEMO_CONTACT_CLEANING=     # nur verifizierte Teamnummern
DEMO_CONTACT_FIELD_OPS=
DEMO_CONTACT_TECHNICIAN=
DEMO_CALLER_OVERRIDE=      # eigene Handynummer → Reservierung, z. B. +49...=rsv-198d6c3f0eda
SIM_NOW=2026-11-28T10:00:00+01:00
```

## Reihenfolge

1. Lead: Grundgerüst, Verträge, Datenpaket ins Repo, `.env.example`.
2. A, B und C arbeiten parallel, jeder in seinem Worktree.
3. B und C zuerst: Das Gespräch funktioniert im Text-Chat mit allen Tools (S06 und S02 laufen durch).
4. A: Audio im Browser, dann über Twilio.
5. Lead: zusammenführen, echter Anruf, Feinschliff (Stimme, Pausen, Füllsätze), Demo üben.
