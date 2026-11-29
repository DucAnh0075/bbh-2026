# Voice layer (Team A)

Phone or browser audio goes in, the pipeline runs ElevenLabs STT (Scribe v3 Live), then Gemini with Team B's tools, then ElevenLabs TTS,
and audio goes back out. Code: `app/server.py` (routes), `app/pipeline.py` (pipeline), `app/voice.py` (voices).

## Start the server

```
cd voice-agent
.venv\Scripts\python -m app.server          # http://localhost:7860  (PORT=... to change)
```

The server starts without keys. Without `ELEVENLABS_API_KEY` and `GEMINI_API_KEY` the browser client gets a clear
503, and phone callers hear a short Twilio `<Say>` apology. `GET /health` shows which keys are set.

## Web phone (call the agent from any phone, no Twilio)

`/phone` is a phone UI for mobile browsers: pick who is calling (S06 Hoffmann, S02 Okafor, unknown caller), tap
the green button, talk. It runs the same pipeline as a real phone call, so `/dashboard` shows it live.

1. Start the server, then the https tunnel (the microphone needs https): `scripts/tunnel.sh` (no account needed,
   fetches `cloudflared` into `runtime/bin` if it is missing). It writes the `https://….trycloudflare.com` address
   to `runtime/public_url.txt`; the QR code reads that file on every request, so no restart and no `PUBLIC_URL`.
2. On the laptop open `/dashboard`, click **📱 Anrufen** (bottom left) and scan the QR code with the phone, or
   open `https://….trycloudflare.com/phone` on the phone. *Hier am Laptop anrufen* opens the same phone in a
   small window on the laptop.
3. The dashboard's own *Demo-Anruf starten* button is the frontend's scripted demo, not the agent.

Audio goes over one WebSocket (`/ws/phone`) through the tunnel instead of WebRTC, so it also works on mobile data
(no NAT traversal, no TURN server). Wire format (`app/phone/__init__.py`, `PhonePCMSerializer`): binary 16-bit
mono PCM, 16 kHz up and 24 kHz down, plus JSON text messages `hello` (call id), `clear` (guest barged in, drop
queued audio) and `end` (the agent hung up). The page shows live captions from `/api/events/stream`.
Echo: the page asks for `echoCancellation`. Phones cancel their own speaker well; on a laptop use headphones if
the agent keeps interrupting itself.

## Live dashboard (the team's ArbioOS frontend)

Open `http://localhost:7860/dashboard` on the laptop, then call the Twilio number (or use the browser test mode).
While you talk, the dashboard shows the call live: the agent panel on the right ("im Gespräch", transcript, what
runs in the background), a new case at the front of *Fälle* and *Workflows*, and its workflow filling up node by
node (Eingang, Problem definiert, Aktionen und Kontakte, Ergebnis). The page jumps to *Workflows* when a call
comes in. A small pill bottom left says whether the live connection to the voice agent is up.

- The frontend is `arbioos-dashboard*.html` in the repo root (a finished React bundle, newest file wins). The repo
  file stays untouched. `app/dashboard/__init__.py` serves it with three small text patches: it exposes the
  dashboard's reducer `dispatch`, gives unknown apartments a placeholder (unknown callers), and lets the panel's
  *Workflow* button open the live case. If a new upload breaks an anchor, the page still loads and the pill says so.
- `app/dashboard/live.js` reads `/api/events/stream` and turns each voice-agent event into dashboard actions:
  `call_started` → live case, `transcript_line` → panel lines (tool calls become "Agent prüft" sources),
  `case_created` → *Problem definiert*, `action_added` / `action_updated` → nodes for SMS, calls, jobs, FinOps,
  `case_updated` (closed) → *Fall geschlossen*, `transcript` → call ended.
- Data-pack apartments map to the dashboard's short ids in `UNIT_MAP` (e.g. Hofgarten Family 7 → `t7`).
- Reloading the page mid-call replays the running call. Old, finished calls are not replayed.
- **Without a phone:** `.venv\Scripts\python scripts\simulate_call.py` plays S06 (Hoffmann, smoke detector)
  with the real tools (simulated outbound, no audio, no LLM), so you can check the dashboard any time.
- *Auflegen* in the dashboard only ends the call on screen. The phone call ends when the guest hangs up.

## Browser test mode (free, no Twilio)

1. Open `http://localhost:7860/`.
2. Pick who is calling:
   - **S06 · Markus Hoffmann** (`rsv-20f03ee86992`, German)
   - **S02 · Daniel Okafor** (`rsv-198d6c3f0eda`, English)
   - an unknown caller (German or English)

   The checkbox also pins the simulated clock to the scenario time (S02 at 23:50).
3. The Pipecat prebuilt client opens at `/client/`. Click **Connect**, allow the microphone and talk.

The guest you pick is saved in a cookie. When the call starts, the server takes that reservation's
`guest.phone` from the data pack and uses it as `ctx.caller_number`. The caller check then runs just like on
a real phone call. The server also sets `ctx.demo_reservation_id`. The data-pack number is only used to look up
the reservation, and nothing ever calls it.

## Phone via Twilio (trial account)

1. Create a Twilio trial account. **Do not add credit.** Buy the free US number from the trial balance.
2. Under *Phone Numbers > Verified Caller IDs*, add your own mobile and the team numbers. A trial account can
   only talk to verified numbers.
3. Put `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_PHONE_NUMBER` (E.164) in `voice-agent/.env`.
4. Start ngrok: `ngrok http 7860`. Copy the `https://….ngrok-free.app` URL into `PUBLIC_URL` and restart the
   server. If `PUBLIC_URL` is empty, the server uses the request's Host header, which works with ngrok.
5. In the Twilio console, open the number. Under *Voice & Fax > A call comes in*, choose **Webhook**, enter
   `{PUBLIC_URL}/twilio/voice` and set **HTTP POST**.
6. Call the number from your verified mobile. Twilio plays its trial notice, then the agent greets you.

To have your own mobile act as a demo guest, set `DEMO_CALLER_OVERRIDE=+49yourmobile=rsv-198d6c3f0eda` in `.env`.
Team B's `identify_caller` reads it.

Flow: `POST /twilio/voice` returns TwiML `<Connect><Stream url="wss://host/ws/twilio">` with the parameters
`from` and `callSid`. `WS /ws/twilio` reads Twilio's `start` message and builds
`CallContext(channel="phone", caller_number=From)`. It then runs the pipeline over `FastAPIWebsocketTransport`
with `TwilioFrameSerializer` (8 kHz mu-law). When the pipeline ends, the serializer hangs up the call.

**Handover to a human:** a tool calls `ctx.on_transfer("human")`. The agent then says "One moment, I'm
connecting you…" and waits until the audio has finished playing. Then it redirects the live call with the Twilio
REST API (`calls(sid).update(twiml="<Dial>DEMO_CONTACT_HUMAN</Dial>")`) and turns off the auto hang-up. In
browser mode, or when no human number is set, the agent says that a colleague will call back. The handover is
logged in the transcript. `ctx.on_transfer("end")` ends the call once the goodbye has played.

**Outbound calls** (`OUTBOUND_MODE=live`, placed by Team C): create the Twilio call with
`url = {PUBLIC_URL}/twilio/outbound-voice?token=<job token>`. The server has a helper for this:
`app.server.outbound_voice_url(token)`. The stream connects to `/ws/twilio-outbound`. The server loads the job
with `app.cases.notify.get_outbound_job(token)` and runs `run_outbound_call`. In that call, Arbio Ops speaks
first and records the answer with a `confirm` tool, then hangs up after the goodbye. At the end the server calls
`complete_outbound_job(token, transcript_text, outcome)`. `outcome` is one of `"confirmed: <note>"`,
`"declined: <note>"` or `"no_confirmation"`.

## Voices

- The ElevenLabs key needs the permissions **text_to_speech**, **speech_to_text** and (for the voice list on the
  settings page) **voices_read**. Set them on the key in the ElevenLabs dashboard (*Developers > API keys*).
- Default: one multilingual premade voice, **Sarah** `EXAVITQu4vr4xnSDxMaL`, for every language. TTS gets the
  call language (`language_code`), so the same voice speaks German, English, French, Spanish and Portuguese.
  Other premade voices: Laura, Alice, Matilda, Jessica (female), George, Brian, Daniel, Charlie (male).
  For a native accent, add a voice from the ElevenLabs Voice Library to the account and pick it per language.
- The settings page `http://localhost:7860/voice-settings` (API: `GET/POST /api/voice`) lists the premade voices
  plus every voice of the account (free `GET /v1/voices`). Without `voices_read` it shows only the premade voices
  and says why. Any voice id can also be pasted as "custom voice_id".
- Settings are applied in this order, and each step overrides the one before:
  1. built-in defaults
  2. `VOICE_DE`, `VOICE_EN`, `VOICE_SPEED`, `VOICE_STABILITY`, `TTS_MODEL` in `.env`
  3. `runtime/voice_elevenlabs.json`, which the settings page writes

  The file is read again for every call, so changes apply to the next call without a restart.
- **Speed** is ElevenLabs `speed`, 0.7 (slower) to 1.2 (faster), 1.0 is normal. Only Flash / Multilingual read it;
  with Eleven v4 the slider is greyed out. **Stability** is 0 (more expressive, varies more) to 1 (calm,
  monotone), default 0.5.
- **Model** (`TTS_MODEL`):
  - `eleven_v4_turbo` (default): ElevenLabs' real-time v4 model, about 100 ms model latency, 90+ languages,
    same price per character as Flash. It streams over the Text-to-Dialogue websocket
    (`ElevenLabsDialogueTTSService`), which reads `stability` but not `speed`.
  - `eleven_flash_v2_5`: the previous default, text-to-speech websocket (`ElevenLabsTTSService`), with `speed`.
    Switch back to it if v4 has trouble on a phone call.
  - `eleven_multilingual_v2` sounds richer but is slower. `make_tts` picks the service from the model id.
- **STT model** (`STT_MODEL`): `scribe_v3_live` (default, Scribe v3 Live). Same endpoint and price as
  `scribe_v2_realtime`, which still works as a fallback.
- **Preview** synthesizes one sentence through the ElevenLabs HTTP API with the same model, language and voice
  settings as a call, only when you click it. It costs credits (about 1 per character, Flash and v4 Turbo half).
- If the guest switches language mid-call (Team B's `switch_language` tool, which calls `ctx.set_language`),
  the STT language and the TTS voice and language switch too (`STTUpdateSettingsFrame`, `TTSUpdateSettingsFrame`).
  Both ElevenLabs websockets reconnect once, which takes a moment.

## Turn-taking and latency

- **Local Silero VAD + smart-turn.** The user aggregator runs Silero VAD (`stop_secs = VAD_STOP_SECS`, default
  0.2) plus Pipecat's default smart-turn v3 stop strategy. The VAD frames are broadcast upstream, so
  `ElevenLabsRealtimeSTTService` (`CommitStrategy.MANUAL`) commits the transcript the moment the guest stops
  talking, and the final transcript arrives quickly. Barge-in is on: when the guest starts talking while the
  agent speaks, the agent stops.
- **`VAD_STOP_SECS`**: raise it (e.g. 0.4) if the agent cuts people off, lower it to answer sooner.
- **`STT_LANGUAGE_MODE`**:
  - `fixed` (default) grounds STT to `ctx.language` and gives better accuracy.
  - `any` lets ElevenLabs detect the language. Use it if guests often switch language without the agent noticing.
- **Fillers:** when a tool call starts and `FILLER[tool][language]` exists, that sentence is spoken right away,
  so the guest never hears dead air. It is not added to the LLM context.
- **Tool calls:** side effects (case, SMS) are shielded, so they still complete if the guest barges in.
- **Metrics:** metrics are on (`enable_metrics`, `enable_usage_metrics`). The TTFB of each service shows up in
  the log through `MetricsLogObserver`. `CallObserver` logs two values per turn:
  - `latency user-end -> first TTS audio`
  - `latency user-end -> bot audible`

  When the call ends, it logs a summary (median, min and max). The target is under 1.5 s.
- Audio rates: phone calls run at 8 kHz in and out. Browser calls take 16 kHz in and send 24 kHz out.
  ElevenLabs STT and TTS both take these rates natively (`pcm_8000`, `pcm_16000`, `pcm_24000`), no resampling.

## Pipecat classes used (pipecat-ai 1.17.0)

`pipecat.services.elevenlabs.stt.ElevenLabsRealtimeSTTService` (`commit_strategy=CommitStrategy.MANUAL`,
`settings=…Settings(model, language)`), `pipecat.services.elevenlabs.dialogue.tts.ElevenLabsDialogueTTSService`
(Eleven v3 / v4, `settings=…Settings(voice, model, language, stability)`),
`pipecat.services.elevenlabs.tts.ElevenLabsTTSService`
(Flash / Multilingual, `settings=…Settings(voice, model, language, speed, stability)`), `pipecat.audio.vad.silero.SileroVADAnalyzer`, `pipecat.services.google.llm.GoogleLLMService`
(`settings=GoogleLLMService.Settings(model, system_instruction)`),
`pipecat.adapters.llm.schemas.function_schema.FunctionSchema`, `pipecat.adapters.llm.schemas.tools_schema.ToolsSchema`,
`pipecat.processors.aggregators.llm_context.LLMContext`,
`pipecat.processors.aggregators.llm_response_universal.LLMContextAggregatorPair` / `LLMUserAggregatorParams`,
`llm.register_function(None, handler)` (catch-all) + `on_function_calls_started` event,
`pipecat.pipeline.worker.PipelineWorker` / `PipelineParams`, `pipecat.workers.runner.WorkerRunner`,
`pipecat.serializers.twilio.TwilioFrameSerializer`, `pipecat.transports.websocket.fastapi.FastAPIWebsocketTransport`,
`pipecat.transports.smallwebrtc.{request_handler.SmallWebRTCRequestHandler, transport.SmallWebRTCTransport}`,
`pipecat_ai_prebuilt.frontend.PipecatPrebuiltUI` (1.5.0; it calls `/status`, `/start`,
`/sessions/{id}/api/offer`), `pipecat.frames.frames.{TTSSpeakFrame, STTUpdateSettingsFrame, TTSUpdateSettingsFrame,
EndFrame, LLMRunFrame}`, `pipecat.observers.loggers.metrics_log_observer.MetricsLogObserver`.

## Tests

`.venv\Scripts\python -m pytest -q tests/test_voice_*.py`. The tests make no network calls. ElevenLabs STT/TTS are
replaced by pass-through processors, the HTTP calls (preview, voice list) by `httpx.MockTransport`, and Gemini never receives a request.
