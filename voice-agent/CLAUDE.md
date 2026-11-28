# Voice Agent: rules for anyone coding here

- Plan and ownership: `PLAN.md`. Team docs the agent must follow: `../AI_POLICY.md`, `../PLAYBOOKS.md`,
  `../GUEST_GUIDELINES.md`. Data pack docs: `data/arbio/README.md`, `SITUATIONS.md`, `HOW_WE_WORK.md`.
- Windows, Python 3.12. Use a venv in `voice-agent/.venv` (`py -3.12 -m venv .venv`, then `.venv/Scripts/python`).
  Run everything from `voice-agent/` so `import app...` works. Tests: `.venv/Scripts/python -m pytest -q`.
- Shared contracts (lead-owned, do not change signatures): `app/context.py`, `app/config.py`, `app/sim/clock.py`,
  the CONTRACT docstrings in `app/brain/tools.py`, `app/brain/prompt.py`, `app/cases/store.py`, `app/cases/notify.py`.
  If a contract must change, say so in your report instead of changing it.
- Never commit `.env` or keys. Never call, text or email a phone number or address from the data pack.
  Live outbound goes only to `DEMO_CONTACT_*` numbers or the verified caller.
- Gradium credits are scarce (free plan, 20k credits per month). Develop and test in text mode. Unit tests mock
  Gradium, Gemini and Twilio. Only run a real audio call when explicitly asked.
- Pipecat moves fast. Check class names and arguments against the installed package (`.venv/Lib/site-packages/pipecat`)
  or docs.pipecat.ai before using them. Do not guess.
- The agent never reads access codes over the phone. Codes go by SMS to the verified number (AI_POLICY).
