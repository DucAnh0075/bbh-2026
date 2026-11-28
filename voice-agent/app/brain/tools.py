"""Tools for the LLM. Owner: Team B.

CONTRACT (lead):
  TOOL_SCHEMAS: list of provider-neutral tool definitions
      {"name": str, "description": str, "properties": {json-schema props}, "required": [str]}
      Team A converts them to Pipecat FunctionSchema / ToolsSchema, so the LLM stays swappable.
  async dispatch(name, args, ctx) -> dict
      Always returns a JSON-serialisable dict. Never raises for expected problems;
      return {"error": "..."} instead so the agent can say something sensible.
  FILLER: dict[tool name -> {lang: short sentence}] the voice says while a slow tool runs (optional).

This stub has one tool so Team A can wire the pipeline before B is done.
"""

from __future__ import annotations

from typing import Any

from app.context import CallContext

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "switch_language",
        "description": "Switch the conversation language when the guest speaks another language.",
        "properties": {"language": {"type": "string", "description": "ISO 639-1 code, e.g. de, en, fr"}},
        "required": ["language"],
    },
]

FILLER: dict[str, dict[str, str]] = {}


async def dispatch(name: str, args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    if name == "switch_language":
        return {"language": await ctx.set_language(args.get("language", "en"))}
    return {"error": f"unknown tool {name}"}
