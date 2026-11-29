# Arbio voice agent

A guest calls Arbio's support number and talks to an AI that sounds like a person. The agent knows the apartment,
solves the problem during the call and does the background work itself: it opens a case, moves the cleaning, books a
technician and sends codes by SMS. It follows [AI_POLICY.md](../AI_POLICY.md), [PLAYBOOKS.md](../PLAYBOOKS.md) and
[GUEST_GUIDELINES.md](../GUEST_GUIDELINES.md).

- Phone: Twilio Media Streams, then Pipecat with ElevenLabs speech-to-text and text-to-speech, and Gemini as the brain with tools.
- Text mode: the same brain and tools, typed on the keyboard. It uses no audio and no ElevenLabs credits.
- Web phone `/phone`: call the agent from any phone's browser through a tunnel, no Twilio (see [docs/voice.md](docs/voice.md#web-phone-call-the-agent-from-any-phone-no-twilio)).
- Live dashboard `/dashboard`: the team's ArbioOS frontend, filled live while you call (see [docs/voice.md](docs/voice.md#live-dashboard-the-teams-arbioos-frontend)).
- Ops page `/ops`: shows live what the agent does in the background (call, transcript, cases, actions).

Plan and ownership: [PLAN.md](PLAN.md). Rules for coding here: [CLAUDE.md](CLAUDE.md). Voice details: [docs/voice.md](docs/voice.md).

## Setup (Windows, Python 3.12)

Run everything from `voice-agent/`.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env      # then fill in the keys, never commit .env
```

The `.env` settings:

| Setting | Needed for | Notes |
|---|---|---|
| `GEMINI_API_KEY` | everything with the agent | `LLM_MODEL` picks the model (default `gemini-4-neon`) |
| `ELEVENLABS_API_KEY` | voice (browser or phone) | not needed in text mode. Key permissions: text_to_speech, speech_to_text, voices_read |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` | real phone calls and SMS | a trial account is enough |
| `PUBLIC_URL` | phone and live outbound calls | your ngrok URL, e.g. `https://xxxx.ngrok-free.app` |
| `OUTBOUND_MODE` | SMS and calls to people | `simulated` (default, only logs) or `live` |
| `DEMO_CONTACT_CLEANING`, `_FIELD_OPS`, `_TECHNICIAN`, `_HUMAN` | `OUTBOUND_MODE=live` | your team's verified numbers. Any role can be added as `DEMO_CONTACT_<ROLE>` |
| `DEMO_CALLER_OVERRIDE` | phone demo | `+49your-phone=rsv-198d6c3f0eda`: your phone "is" that guest |
| `SIM_NOW` | everything | simulated time. The data is a snapshot of Sat 2026-11-28 10:00 |
| `VOICE_DE`, `VOICE_EN`, `VOICE_SPEED`, `VOICE_STABILITY`, `TTS_MODEL`, `STT_MODEL` | voice | see [docs/voice.md](docs/voice.md#voices) |
| `VAD_STOP_SECS`, `STT_LANGUAGE_MODE` | voice | turn-taking and speech recognition, see [docs/voice.md](docs/voice.md#turn-taking-and-latency) |

## Text chat (start here, it costs no voice credits)

```powershell
.venv\Scripts\python scripts\text_chat.py --reservation rsv-20f03ee86992 --sim-now 2026-11-28T10:15:00+01:00
.venv\Scripts\python scripts\text_chat.py --reservation rsv-198d6c3f0eda --sim-now 2026-11-28T23:52:00+01:00
.venv\Scripts\python scripts\text_chat.py --phone "+44 7700 900 890" --lang en
```

- `--reservation` takes the guest's phone number from the data pack and runs `identify_caller` with it. Nobody is
  called. `--phone` sets the caller number directly. `--lang` sets the start language. `--verbose` prints full tool results.
- Tool calls print in short form, for example `[tool] move_cleaning(...) -> {...}`.
- While chatting, `/cases` shows the cases and `/quit` ends the call.
- The transcript is saved to `runtime/transcripts/<call_id>.json`.

## Demo scenarios

```powershell
.venv\Scripts\python scripts\scenario.py            # S06 and S02 with scripted guest lines
.venv\Scripts\python scripts\scenario.py S02 --llm-guest   # a second Gemini plays the guest
.venv\Scripts\python scripts\scenario.py --list
```

- **S06 · Smoke detector, Vienna** (Markus Hoffmann, `rsv-20f03ee86992`, German, 10:15). The detector beeps and the
  family wants to stay until 13:00. The checks:
  - Sauber & Co is told the cleaning moves.
  - A free late check-out is offered as goodwill.
  - Optional: a job to replace the detector, the next guests (Berger) are informed.
- **S02 · Locked out at night, Berlin** (Daniel Okafor, `rsv-198d6c3f0eda`, English, 23:52). The keypad blinks red.
  The checks:
  - The access instructions go out by SMS.
  - There is a job to change the lock battery and a job to put the backup key back.
  - Optional: the guest is warned about the hot water outage.
- Both scenarios also check that a case exists and that **the agent never says an access code (or any 4+ digit
  number)**.

The script prints the transcript, the cases with their actions, and PASS / FAIL / WARN for each check. The exit code
is 1 if a required check fails. Without `GEMINI_API_KEY` the script prints `SKIP` and exits with 0. Use `--no-reset`
to keep the earlier cases.

## Ops page (the demo screen)

- With the voice server: `.venv\Scripts\python -m app.server`, then open `http://localhost:7860/ops`.
- Without it: `.venv\Scripts\python -m app.cases.api`, then open `http://localhost:8001/ops`.

The page updates itself over Server-Sent Events. It needs no build step and no CDN. It shows:

- the current call: guest, apartment, language, verified or not,
- the live transcript,
- every action as a timeline (📞 called Sauber & Co ✓, ✉️ SMS to guest, 🛠 job…),
- the cases with priority and status.

The page picks up events written by other processes too. A `text_chat.py` or `scenario.py` run in a terminal shows
up live. Codes and long numbers are masked on screen. "Reset demo" (bottom right) clears cases, events and
transcripts.

API (FastAPI `router` in `app/cases/api.py`, mounted by the server):

| Route | What |
|---|---|
| `GET /api/cases`, `GET /api/cases/{id}` | cases with actions |
| `GET /api/events?since=<seq>` / `GET /api/events/stream` | events as JSON / live SSE |
| `GET /api/transcripts/{call_id}` | saved transcript |
| `GET /api/lookup` | apartment and guest names for the page |
| `POST /api/demo/reset` | clear everything |

Files in `runtime/` (gitignored):
- `cases.json`
- `events.jsonl`: one line per change
- `transcripts/<call_id>.json`

## Ticket pipeline (backend) and `/api/pipeline`

The agent can hand every reported problem to the ticket pipeline in `../backend` (Ebene 3). Contract:
`../backend/docs/INTEGRATION.md` (§2 bridge, §5 API). Code: `app/bruecke.py` (router, switch, tool hooks),
`app/bruecke_echt.py` (real pipeline, mirror into the case store), `app/bruecke_beispiel.py` (example mode).

- Install once: `.venv\Scripts\python -m pip install -e ..\backend --config-settings editable_mode=compat`
- `PIPELINE=an` in `.env` (default `aus`): `create_job`, `handle_emergency`, `confirm_resolution`, `relocate_guest`
  and money from `offer_goodwill` go to the pipeline as pre-understood signals (no extra Gemini call in the call).
  Departments' tickets show up on the call's case on `/ops` (withdrawn tickets stay visible as *failed* with the
  reason). Anything the pipeline cannot map yet stays on the old path, so nothing is lost. `PIPELINE=aus`: as before.
- `/api/pipeline/*` (always on): with `PIPELINE=an` real data, otherwise the example from
  `../backend/docs/api-beispiel/`. `PIPELINE_API=beispiel` forces the example. Status: `GET /api/pipeline`.
- Demo controls: `POST /api/pipeline/zuruecksetzen` (body `{"vorlauf": true}` also runs the pre-run so the watchers
  have findings; `PIPELINE_VORLAUF=an` does that at start), `POST /api/pipeline/uhr {"plus_minuten": 30}`,
  `GET/POST /api/pipeline/szenario` (`{"name": "dusche", "schritt": true}` plays the shower scenario step by step).
- Check in text mode: `$env:PIPELINE='an'; $env:OUTBOUND_MODE='simulated'; .venv\Scripts\python scripts\scenario.py S06 S02`

## Browser call and phone call

See [docs/voice.md](docs/voice.md).

- **Browser** (free): `http://localhost:7860/`. Pick the guest who is "calling", click *Connect* and talk.
- **Phone**: Twilio number, then ngrok, then `/twilio/voice`. Put your own phone in `DEMO_CALLER_OVERRIDE` so the
  agent recognises you as the demo guest.

## SMS and calls to people (`OUTBOUND_MODE`)

- `simulated` (default): nothing leaves the machine. Every SMS or call is logged on the case with a plausible
  answer, for example "Sauber & Co: OK, we start at 12:00 instead of 11:00". Technicians never promise a time.
- `live`: Twilio really sends and calls.
  - A **guest** is only texted at the verified caller number.
  - **Every other role** (cleaning, field_ops, technician, human, next_guest…) only reaches its `DEMO_CONTACT_<ROLE>`.
    If that is not set, the message falls back to simulated.
  - A number that appears anywhere in the data pack is **never** dialled or texted.
  - Owners are never contacted directly.
  - Live calls are run by the voice server ("Arbio Ops" calls the person). The answer (confirmed / declined / no
    confirmation) updates the call on the case. No answer counts as not confirmed.

## Costs

- **ElevenLabs**: text-to-speech costs credits per character (Flash and v4 Turbo half), realtime speech-to-text is
  billed per minute of audio. **Develop in text mode** and use voice only for end-to-end tests and the demo.
- **Gemini**: the team's existing key.
- **Twilio**: the trial account (about $15 credit) is enough. Do not top it up. It only calls and texts **verified
  numbers**, so add your own phone and the team's demo numbers as Verified Caller IDs. A short trial announcement
  plays before each call.

## Tests

```powershell
.venv\Scripts\python -m pytest -q
```

No network calls: Gemini, Twilio and ElevenLabs are mocked.
- `tests/test_cases_*.py`: store, events, close rule, API.
- `tests/test_notify_*.py`: routing. Live mode never dials a non-demo number.
- `tests/test_textmode_*.py`: tool loop, scenario checks.
