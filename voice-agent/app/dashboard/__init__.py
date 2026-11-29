"""The team's ArbioOS dashboard (repo root, arbioos-dashboard*.html), served live. Owner: Team A.

    GET /dashboard           the dashboard, patched so a real call shows up live
    GET /dashboard/live.js   the bridge: voice-agent events (/api/events/stream) -> dashboard actions

The dashboard is a finished React bundle with hard-coded demo cases. It keeps all its state in one reducer with
actions like {t:"case"}, {t:"node"}, {t:"line"}, {t:"feed"}, {t:"call"}. We do not rebuild it. At serve time we
apply three small text patches to the minified bundle (the file in the repo stays untouched, so a new upload by
the frontend team just works as long as the anchors still match):

  1. expose the reducer's dispatch as window.__arbioDispatch  (required: without it nothing goes live)
  2. unit lookup returns a placeholder for unknown apartments (unknown callers would crash the cases table)
  3. the agent panel's "Workflow" button also opens a live call's case (call.caseId)

If a patch anchor is missing, the page is still served and shows a small warning banner.

New bundle (dashboard/, Vite + React, one HTML file): it carries `<meta name="arbioos-bundle" content="pipeline">`
in its <head> and talks to /api/pipeline/* and /api/events/stream by itself. Such a bundle is served exactly as it
is: no patches, no live.js. patch_dashboard() returns (html, []) for it, and live_config() takes the unit names
from the data pack (units.json, profile.name, keyed by UNIT_MAP[resourceId]) instead of the bundle text. The old
bundle without the marker is still patched as described above.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from app.config import DATA_DIR, ROOT

router = APIRouter()

REPO_ROOT = ROOT.parent
LIVE_JS = Path(__file__).with_name("live.js")

# Data-pack unit id -> dashboard unit id (the dashboard has its own short ids). Checked against the reservations:
# Hoffmann -> Top 7, Okafor -> Studio 11, Henrik -> Kanalblick 1.2, Carlos -> Loft 4.1, Arjun -> Top 3.
UNIT_MAP: dict[str, str] = {
    "unt-04d1cfc2733a": "s11",  # Lindenhof Studio 11
    "unt-6afae923ccc8": "b21",  # Lindenhof Balcony 21
    "unt-f781c5368a2e": "g02",  # Lindenhof Garden Flat 02
    "unt-a80ad179fd0b": "l31",  # Lindenhof Loft 31
    "unt-01c572fed84c": "k41",  # Kanalblick Loft (4.1)
    "unt-467bd4d4d64f": "k12",  # Kanalblick Work and Stay (1.2)
    "unt-a3bd2dc97b50": "t3",   # Hofgarten Classic 3
    "unt-7c8c5824772c": "t7",   # Hofgarten Family 7
    "unt-f7264edf7620": "t12",  # Hofgarten Penthouse
    "unt-cab3955b7c25": "sb",   # Stadtbahn Studio
    "unt-3d9e7b5a2c18": "sp4",  # Spreeufer Apartment 4 (Demo-Anrufer Jensen Huang)
    "unt-7a4c1e9b3d52": "sp2",  # Spreeufer Apartment 2 (Nachbar im selben Haus)
    "unt-5e2b8d7c1a96": "sp6",  # Spreeufer Apartment 6 (Nachbarin im selben Haus)
}
UNKNOWN_UNIT = "__unknown"


def dashboard_file() -> Path | None:
    """The newest arbioos-dashboard*.html in the repo root (uploads come as _1, _2, ...)."""
    files = sorted(REPO_ROOT.glob("arbioos-dashboard*.html"), key=lambda p: (p.stat().st_mtime, p.name))
    return files[-1] if files else None


# 1. `const[t,n]=T.useReducer(hT,{cases:aT,...})` -> also `__arbioD=(window.__arbioDispatch=n)`.
#    The initial state object contains braces but no parentheses, so `[^()]*?\}\)` finds its end.
_RE_DISPATCH = re.compile(r"(const\[([\w$]+),([\w$]+)\]=[\w$]+\.useReducer\([\w$]+,\{cases:[^()]*?\}\))")
# 2. `ot=e=>Wr.find(t=>t.id===e),Dt={Berlin:` -> fall back to a placeholder apartment.
_RE_UNIT = re.compile(r"([\w$]+)=([\w$]+)=>([\w$]+)\.find\(([\w$]+)=>\4\.id===\2\)(?=,[\w$]+=\{Berlin:)")
# 3. `d=r.scenario?(...)` -> `d=r.caseId?r.caseId:r.scenario?(...)`
_RE_WORKFLOW_BTN = re.compile(r"([\w$]+)=([\w$]+)\.scenario\?")

PLACEHOLDER_UNIT = {
    "id": UNKNOWN_UNIT, "name": "Unbekannte Wohnung", "short": "?", "city": "Berlin", "building": "",
    "location": "", "floor": "", "bedrooms": "", "lock": {},
}


_RE_META = re.compile(r"<meta\b[^>]*>", re.I)
_RE_ATTR = re.compile(r"""([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""")
BUNDLE_MARKER = ("arbioos-bundle", "pipeline")


def is_native_bundle(html: str) -> bool:
    """True for the new bundle: <meta name="arbioos-bundle" content="pipeline"> in its <head>."""
    head = html.split("</head>", 1)[0] if "</head>" in html else html
    for tag in _RE_META.findall(head):
        attrs = {m.group(1).lower(): next(g for g in m.groups()[1:] if g is not None) for m in _RE_ATTR.finditer(tag)}
        if (attrs.get("name", "").strip().lower(), attrs.get("content", "").strip().lower()) == BUNDLE_MARKER:
            return True
    return False


def pack_unit_names() -> dict[str, str]:
    """Dashboard unit id -> apartment name, from the data pack (units.json). Empty if the file is missing."""
    try:
        units = json.loads((DATA_DIR / "units.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {UNIT_MAP[u["resourceId"]]: u["profile"]["name"] for u in units
            if u.get("resourceId") in UNIT_MAP and (u.get("profile") or {}).get("name")}


def patch_dashboard(html: str) -> tuple[str, list[str]]:
    """Apply the live patches. Returns (html, problems); problems lists the anchors that were not found.
    The new bundle (is_native_bundle) needs no patches: (html, [])."""
    if is_native_bundle(html):
        return html, []
    problems: list[str] = []

    html, n = _RE_DISPATCH.subn(lambda m: f"{m.group(1)},__arbioD=(window.__arbioDispatch={m.group(3)})", html,
                                count=1)
    if not n:
        problems.append("dispatch")

    placeholder = json.dumps(PLACEHOLDER_UNIT, ensure_ascii=False)
    html, n = _RE_UNIT.subn(
        lambda m: f"{m.group(1)}={m.group(2)}=>({m.group(3)}.find({m.group(4)}=>{m.group(4)}.id==={m.group(2)})"
                  f"||Object.assign({{}},{placeholder},{{id:{m.group(2)}}}))", html, count=1)
    if not n:
        problems.append("unit")

    if len(_RE_WORKFLOW_BTN.findall(html)) == 1:
        html = _RE_WORKFLOW_BTN.sub(lambda m: f"{m.group(1)}={m.group(2)}.caseId?{m.group(2)}.caseId:"
                                              f"{m.group(2)}.scenario?", html)
    else:
        problems.append("workflow-button")
    return html, problems


_RE_UNIT_NAMES = re.compile(r'\{id:"([\w-]+)",name:"([^"]+)",short:"')


def live_config(html: str, problems: list[str]) -> dict[str, Any]:
    """Settings for live.js: unit mapping, the dashboard's unit names (read from the bundle, or from the data pack
    for the new bundle), patch problems."""
    names = pack_unit_names() if is_native_bundle(html) else dict(_RE_UNIT_NAMES.findall(html))
    return {"units": UNIT_MAP, "unitNames": names,
            "unknownUnit": UNKNOWN_UNIT if "unit" not in problems else None, "problems": problems}


def build_page(html: str) -> str:
    if is_native_bundle(html):  # the new bundle does its own live wiring: serve it untouched
        return html
    html, problems = patch_dashboard(html)
    cfg = json.dumps(live_config(html, problems), ensure_ascii=False).replace("</", "<\\/")
    inject = f'<script>window.__ARBIO_LIVE_CFG={cfg};</script><script src="/dashboard/live.js"></script>'
    if "</body>" in html:
        return html.replace("</body>", inject + "</body>", 1)
    return html + inject


@router.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
def dashboard() -> HTMLResponse:
    path = dashboard_file()
    if path is None:
        raise HTTPException(404, "arbioos-dashboard*.html not found in the repo root (merge master?)")
    page = build_page(path.read_text(encoding="utf-8"))
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


@router.get("/dashboard/live.js", include_in_schema=False)
def dashboard_live_js() -> FileResponse:
    return FileResponse(LIVE_JS, media_type="application/javascript", headers={"Cache-Control": "no-store"})
