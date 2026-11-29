"""Text conversation engine: the same brain as the phone agent, without audio and without Pipecat. Owner: Team C.

Uses Gemini through google-genai (checked against google-genai 3.6), the neutral TOOL_SCHEMAS and dispatch()
from app.brain.tools, build_system_prompt(ctx) and greeting(ctx) from app.brain.prompt. Every line goes into
ctx.transcript and is streamed to the ops screen (store.transcript_line).

    session = TextSession(CallContext(channel="text"), phone="+49...")
    print(await session.start())          # identify_caller, then the greeting
    print(await session.send("Hallo ..."))  # runs the tool loop, returns the agent's reply
    await session.end()                   # saves runtime/transcripts/<call_id>.json
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from app.brain import prompt as brain_prompt
from app.brain import tools as brain_tools
from app.cases import store
from app.config import settings
from app.context import CallContext

log = logging.getLogger("arbio.textmode")

MAX_TOOL_ROUNDS = 8


@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]
    result: dict[str, Any]


@dataclass
class Turn:
    guest: str
    reply: str
    tool_calls: list[ToolCall] = field(default_factory=list)


def gemini_function_declarations(schemas: list[dict[str, Any]] | None = None) -> list[Any]:
    """Neutral TOOL_SCHEMAS -> google-genai FunctionDeclarations (JSON schema passed through)."""
    from google.genai import types

    decls = []
    for s in schemas if schemas is not None else brain_tools.TOOL_SCHEMAS:
        params: dict[str, Any] = {"type": "object", "properties": s.get("properties") or {}}
        if s.get("required"):
            params["required"] = list(s["required"])
        decls.append(types.FunctionDeclaration(name=s["name"], description=s.get("description", ""),
                                               parameters_json_schema=params))
    return decls


def make_client(api_key: str | None = None) -> Any:
    from google import genai

    key = api_key or settings.gemini_api_key
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing. Put it in voice-agent/.env (see .env.example).")
    return genai.Client(api_key=key)


def _short(obj: Any, limit: int = 240) -> str:
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[: limit - 1] + "…"


short = _short


def _jsonable(obj: Any) -> dict[str, Any]:
    if not isinstance(obj, dict):
        obj = {"result": obj}
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))


def reservation_caller(reservation_id: str) -> dict[str, Any] | None:
    """{"phone", "name", "language", "unit_id"} of a reservation's guest, for text mode only (nothing is dialled).

    Uses Team B's app.arbio.store when it offers get_reservation(), else reads the data pack directly.
    """
    rsv: dict[str, Any] | None = None
    try:
        from app.arbio import store as arbio_store  # Team B
        getter = getattr(arbio_store, "get_reservation", None)
        if callable(getter):
            rsv = getter(reservation_id)
    except Exception:  # noqa: BLE001  B's module may not exist yet
        rsv = None
    if not isinstance(rsv, dict) or "guest" not in rsv:
        from app.config import DATA_DIR
        try:
            data = json.loads((DATA_DIR / "reservations.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        rsv = next((r for r in data if r.get("resourceId") == reservation_id), None)
    if not rsv:
        return None
    guest = rsv.get("guest") or {}
    return {"phone": guest.get("phone"), "name": guest.get("fullName"),
            "language": guest.get("preferredLanguage") or "en", "unit_id": rsv.get("unitResourceId")}


STATUS_MARK = {"confirmed": "OK", "done": "ok", "planned": "..", "failed": "XX"}


def format_cases(cases: list[dict[str, Any]] | None = None) -> str:
    """Cases and their actions as plain text for the terminal."""
    cases = store.list_cases() if cases is None else cases
    if not cases:
        return "(no cases)"
    out = []
    for c in cases:
        out.append(f"[{c['priority'].upper()}] {c['id']} {c['type']} - {c['summary']} "
                   f"(team {c['team']}, {c['status']}, fix {'yes' if c['fix_confirmed'] else 'no'}, "
                   f"guest {'yes' if c['guest_confirmed'] else 'no'})")
        for a in c.get("actions", []):
            line = f"    {STATUS_MARK.get(a['status'], a['status'])} {a['kind']:<8} {a['target']}: {a['text']}"
            if a.get("result"):
                line += f"  -> {a['result']}"
            out.append(line)
    return "\n".join(out)


class TextSession:
    def __init__(self, ctx: CallContext, phone: str | None = None, client: Any = None, model: str | None = None,
                 on_tool: Callable[[ToolCall], None] | None = None, temperature: float | None = 0.4):
        self.ctx = ctx
        self.phone = phone or ctx.caller_number
        if self.phone and not ctx.caller_number:
            ctx.caller_number = self.phone
        self._client = client
        self.model = model or settings.llm_model
        self.on_tool = on_tool
        self.temperature = temperature
        self.history: list[Any] = []
        self.turns: list[Turn] = []
        self.tool_log: list[ToolCall] = []
        self.identify_result: dict[str, Any] | None = None
        self._started: bool = False

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = make_client()
        return self._client

    # -------------------------------------------------------------- lines

    def _line(self, role: str, text: str) -> None:
        store.watch_call(self.ctx)  # no-op after the first time; streams every line to the ops screen
        self.ctx.add_line(role, text)  # type: ignore[arg-type]

    async def _run_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            result = await brain_tools.dispatch(name, args, self.ctx)
        except Exception as e:  # noqa: BLE001  contract says dispatch never raises; be safe anyway
            log.exception("tool %s raised", name)
            result = {"error": f"{type(e).__name__}: {e}"}
        result = _jsonable(result)
        call = ToolCall(name, args, result)
        self.tool_log.append(call)
        self._line("tool", f"{name}({_short(args, 160)}) -> {_short(result)}")
        if self.on_tool:
            self.on_tool(call)
        return result

    # -------------------------------------------------------------- conversation

    async def start(self, speak_greeting: bool = True) -> str:
        """Identify the caller (if a phone is known), announce the call, optionally emit the phone greeting."""
        from google.genai import types

        store.watch_call(self.ctx)
        self._started = True
        if self.phone:
            if speak_greeting:
                self.identify_result = await self._run_tool("identify_caller", {"phone": self.phone})
            else:
                # Im Text-Chat still im Hintergrund zuordnen, damit kein Agent-Eintrag VOR der ersten Gast-Nachricht steht.
                self.identify_result = _jsonable(
                    await brain_tools.dispatch("identify_caller", {"phone": self.phone}, self.ctx)
                )
            store.call_started(self.ctx)  # now with guest, apartment and language
        if not speak_greeting:
            self.history = []
            return ""
        hello = brain_prompt.greeting(self.ctx)
        opening = "(The call has started.)"
        if self.phone:
            opening = f"(The call has started. Caller number: {self.phone}. identify_caller already ran: " \
                      f"{_short(self.identify_result or {}, 600)})"
        self.history = [types.Content(role="user", parts=[types.Part.from_text(text=opening)]),
                        types.Content(role="model", parts=[types.Part.from_text(text=hello)])]
        self._line("agent", hello)
        return hello

    def _config(self) -> Any:
        from google.genai import types

        kwargs: dict[str, Any] = {
            "system_instruction": brain_prompt.build_system_prompt(self.ctx),
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        decls = gemini_function_declarations()
        if decls:
            kwargs["tools"] = [types.Tool(function_declarations=decls)]
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        return types.GenerateContentConfig(**kwargs)

    async def send(self, guest_text: str) -> str:
        """One guest utterance in, the agent's spoken reply out (after all tool calls)."""
        from google.genai import types

        if not self._started:
            await self.start()
        self._line("guest", guest_text)
        self.history.append(types.Content(role="user", parts=[types.Part.from_text(text=guest_text)]))
        turn = Turn(guest=guest_text, reply="")
        replies: list[str] = []

        for _ in range(MAX_TOOL_ROUNDS):
            response = await self.client.aio.models.generate_content(
                model=self.model, contents=self.history, config=self._config())
            content = response.candidates[0].content if response.candidates else None
            parts = list(getattr(content, "parts", None) or [])
            if content is not None and parts:
                self.history.append(content)  # keeps thought signatures for the next round
            text = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))
            if text.strip():
                replies.append(text.strip())
            calls = [p.function_call for p in parts if getattr(p, "function_call", None)]
            if not calls:
                break
            response_parts = []
            for fc in calls:
                args = dict(fc.args or {})
                result = await self._run_tool(fc.name, args)
                turn.tool_calls.append(self.tool_log[-1])
                response_parts.append(types.Part(function_response=types.FunctionResponse(
                    id=getattr(fc, "id", None), name=fc.name, response=result)))
            self.history.append(types.Content(role="user", parts=response_parts))
        else:
            log.warning("tool loop stopped after %d rounds", MAX_TOOL_ROUNDS)

        reply = " ".join(replies).strip()
        if not reply:
            reply = "Einen Moment bitte." if self.ctx.language == "de" else "One moment, please."
        turn.reply = reply
        self.turns.append(turn)
        self._line("agent", reply)
        return reply

    async def end(self) -> None:
        store.append_transcript(self.ctx)
