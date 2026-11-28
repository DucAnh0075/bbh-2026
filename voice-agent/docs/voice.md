# Voice layer (Team A)

Phone or browser audio goes in, the pipeline runs Gradium STT, then Gemini with Team B's tools, then Gradium TTS,
and audio goes back out. Code: `app/server.py` (routes), `app/pipeline.py` (pipeline), `app/voice.py` (voices).

## Start the server

```
cd voice-agent
.venv\Scripts\python -m app.server          # http://localhost:7860  (PORT=... to change)
```

The server starts without keys. Without `GRADIUM_API_KEY` and `GEMINI_API_KEY` the browser client gets a clear
503, and phone callers hear a short Twilio `<Say>` apology. `GET /health` shows which keys are set.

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

- Defaults: de **Jule** `MxhgvuHuUER7qjmL`, en **Marlowe** `Bla6SbVMczYnOhfK`, fr **Tiphaine** `0fvH6XAKvA748v2v`.
  Alternatives: Arne (de), Warren (en), Armand (fr).
- es and pt fall back to the English voice. We have no verified Gradium IDs for them yet. You can paste one on the
  settings page.
- Settings are applied in this order, and each step overrides the one before:
  1. built-in defaults
  2. `VOICE_DE`, `VOICE_EN`, `VOICE_SPEED`, `VOICE_TEMP` in `.env`
  3. `runtime/voice.json`, which the page at `http://localhost:7860/voice-settings` writes (API: `GET/POST /api/voice`)

  The file is read again for every call, so changes apply to the next call without a restart.
- Speed is Gradium's `padding_bonus`, from -2 (faster) to 4 (slower). Expressiveness is `temp`, from 0 to 1.4.
  Both go into the TTS `json_config`.
- **Preview** synthesizes one sentence through Gradium's TTS websocket, only when you click it. It costs about
  1 credit per character.
- If the guest switches language mid-call (Team B's `switch_language` tool, which calls `ctx.set_language`),
  the STT language and the TTS voice switch too. This uses `STTUpdateSettingsFrame` and `TTSUpdateSettingsFrame`.
  Both Gradium services reconnect once, which takes a moment.

## Turn-taking and latency

- **Default `TURN_DETECTION=gradium`.** `GradiumSTTService(enable_turn_detection=True)` uses Gradium's
  end-of-turn signal, which comes in the `step` messages as an inactivity probability per horizon. As soon as
  that signal crosses the threshold, the service flushes and the final transcript follows. With this setting
  there is no local VAD silence window and no smart-turn model on top, so turn-taking is the fastest we have.
  The aggregator then uses `ExternalUserTurnStrategies`, and barge-in is on: when a new turn starts while the
  agent is talking, it interrupts the agent.
- **`TURN_DETECTION=silero`** is the fallback if Gradium's signal cuts people off. It uses local Silero VAD with
  `stop_secs=0.2`, plus Pipecat's default smart-turn v3 stop strategy.
- **`STT_DELAY_FRAMES`** (default 8, which is 640 ms) is the Gradium decoder delay. Pipecat's default is 12.
  Lower is faster but less accurate. Allowed values: 7, 8, 10, 12, 14, 16, 20, 24, 36, 48.
- **`STT_LANGUAGE_MODE`**:
  - `fixed` (default) grounds STT to `ctx.language` and gives better accuracy.
  - `any` lets Gradium detect the language. Use it if guests often switch language without the agent noticing.
- **Fillers:** when a tool call starts and `FILLER[tool][language]` exists, that sentence is spoken right away,
  so the guest never hears dead air. It is not added to the LLM context.
- **Tool calls:** side effects (case, SMS) are shielded, so they still complete if the guest barges in.
- **Metrics:** metrics are on (`enable_metrics`, `enable_usage_metrics`). The TTFB of each service shows up in
  the log through `MetricsLogObserver`. `CallObserver` logs two values per turn:
  - `latency user-end -> first TTS audio`
  - `latency user-end -> bot audible`

  When the call ends, it logs a summary (median, min and max). The target is under 1.5 s.
- Audio rates: phone calls run at 8 kHz in and out. Browser calls take 16 kHz in and send 24 kHz out. Gradium
  TTS always produces 48 kHz PCM, which Pipecat resamples.

## Pipecat classes used (pipecat-ai 1.17.0)

`pipecat.services.gradium.stt.GradiumSTTService`, `pipecat.services.gradium.tts.GradiumTTSService`
(`settings=…Settings(voice=…)`, `json_config` as a JSON string), `pipecat.services.google.llm.GoogleLLMService`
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

`.venv\Scripts\python -m pytest -q tests/test_voice_*.py`. The tests make no network calls. Gradium is replaced
by pass-through processors, and Gemini never receives a request.
