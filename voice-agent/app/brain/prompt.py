"""System prompt. Owner: Team B.

CONTRACT (lead): build_system_prompt(ctx) -> str, and greeting(ctx) -> str (first sentence the agent says).
This stub is enough for Team A to test the pipeline.
"""

from __future__ import annotations

from app.context import CallContext


def build_system_prompt(ctx: CallContext) -> str:
    return (
        "You are the phone support agent of Arbio, a company renting furnished apartments in Berlin and Vienna. "
        "You speak like a friendly, calm human on the phone: short sentences, no lists, no markdown. "
        f"Answer in the guest's language (current: {ctx.language})."
    )


def greeting(ctx: CallContext) -> str:
    return "Hallo, hier ist Arbio. Wie kann ich helfen?" if ctx.language == "de" else "Hi, this is Arbio. How can I help?"
