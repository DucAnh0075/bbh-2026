"""Gemini-Probe: genau ein Aufruf (höchstens zwei), prüft Modell, Thinking und JSON-Schema.

Aufruf (in `backend/`):
    python werkzeug/gemini_probe.py            # ein echter Aufruf
    python werkzeug/gemini_probe.py --trocken  # kein Aufruf, nur Modell und Schlüssel ja/nein

Der Schlüssel wird nie ausgegeben. Es geht kein Paketinhalt an Gemini.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.einstellungen import laden  # noqa: E402

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["ok", "wort"],
    "properties": {
        "ok": {"type": "boolean"},
        "wort": {"type": "string", "enum": ["dusche", "heizung"]},
    },
}
INHALT = "Die Dusche ist kaputt. Setze ok auf true und wähle das passende Wort."


def _config(types, mit_thinking: bool):
    extra = {"thinking_config": types.ThinkingConfig(thinking_level="LOW")} if mit_thinking else {}
    return types.GenerateContentConfig(
        system_instruction="Antworte nur mit JSON.",
        response_mime_type="application/json",
        response_json_schema=SCHEMA,
        max_output_tokens=2000,
        **extra,
    )


def _ausgeben(modell: str, antwort, mit_thinking: bool) -> None:
    kandidat = antwort.candidates[0] if antwort.candidates else None
    finish = getattr(kandidat, "finish_reason", None)
    text = antwort.text
    try:
        geparst = json.loads(text) if text else None
    except json.JSONDecodeError:
        geparst = f"(kein JSON) {text!r}"
    u = antwort.usage_metadata
    print(f"Modell:          {modell}")
    print(f"Thinking LOW:    {'ja' if mit_thinking else 'nein (ohne thinking_config)'}")
    print(f"finish_reason:   {finish}")
    print(f"Antwort:         {geparst}")
    print(f"Eingabe-Tokens:  {getattr(u, 'prompt_token_count', None)}")
    print(f"Ausgabe-Tokens:  {getattr(u, 'candidates_token_count', None)}")
    print(f"Thoughts-Tokens: {getattr(u, 'thoughts_token_count', None)}")
    print(f"Gesamt-Tokens:   {getattr(u, 'total_token_count', None)}")


def main(argv: list[str]) -> int:
    e = laden()
    if "--trocken" in argv:
        print(f"Modell:    {e.gemini_modell} (Ausweich: {e.gemini_ausweich})")
        print(f"Schlüssel: {'ja' if e.gemini_key else 'nein'}")
        return 0
    if not e.gemini_key:
        print("Kein GEMINI_API_KEY gesetzt.", file=sys.stderr)
        return 2

    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=e.gemini_key,
        http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(attempts=2, initial_delay=2.0, max_delay=10.0)
        ),
    )
    modell, mit_thinking = e.gemini_modell, True
    try:
        antwort = client.models.generate_content(
            model=modell, contents=INHALT, config=_config(types, mit_thinking)
        )
    except Exception as fehler:  # genau ein zweiter Versuch, je nach Fehlerart
        meldung = str(fehler).replace(e.gemini_key, "***")
        print(f"Erster Aufruf fehlgeschlagen ({type(fehler).__name__}): {meldung[:400]}")
        unten = meldung.lower()
        if "thinking" in unten:
            mit_thinking = False
            print("Zweiter Aufruf ohne thinking_config.")
        elif "model" in unten or getattr(fehler, "code", None) == 404:
            modell = e.gemini_ausweich
            print(f"Zweiter Aufruf mit Ausweichmodell {modell}.")
        else:
            return 1
        antwort = client.models.generate_content(
            model=modell, contents=INHALT, config=_config(types, mit_thinking)
        )
    _ausgeben(modell, antwort, mit_thinking)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
