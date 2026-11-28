"""Live dashboard: bundle patches, routes, unit mapping, and the JS bridge (under node, if installed). No network."""

import json
import shutil
import subprocess
import textwrap

import pytest
from fastapi.testclient import TestClient

from app import dashboard
from app.config import DATA_DIR

# The three anchors as they appear in the minified bundle (names differ per build).
MINI = (
    'const Wr=[{id:"t7",name:"Hofgarten Top 7",short:"Top 7",city:"Wien"}],ot=e=>Wr.find(t=>t.id===e),'
    'Dt={Berlin:{today:100}};'
    'function mT({children:e}){const[t,n]=T.useReducer(hT,{cases:aT,call:{status:"idle",mode:"Anruf"},'
    'selected:"S01",sound:!0}),r=T.useRef([]);}'
    'function DN(){const c=r.unit?ot(r.unit):null,d=r.scenario?(g=ac.find(v=>v.id===r.scenario)):void 0}'
)


def test_patch_minimal_bundle():
    out, problems = dashboard.patch_dashboard(MINI)
    assert problems == []
    assert "__arbioD=(window.__arbioDispatch=n),r=T.useRef([])" in out
    assert "||Object.assign({}," in out and "Unbekannte Wohnung" in out
    assert "d=r.caseId?r.caseId:r.scenario?" in out


def test_patch_reports_missing_anchors():
    out, problems = dashboard.patch_dashboard("<html><body>nothing here</body></html>")
    assert set(problems) == {"dispatch", "unit", "workflow-button"}
    page = dashboard.build_page("<html><body>x</body></html>")
    assert '"problems": ["dispatch", "unit", "workflow-button"]' in page and "/dashboard/live.js" in page


def test_live_config_reads_unit_names():
    cfg = dashboard.live_config(MINI, [])
    assert cfg["unitNames"] == {"t7": "Hofgarten Top 7"} and cfg["unknownUnit"] == dashboard.UNKNOWN_UNIT
    assert dashboard.live_config(MINI, ["unit"])["unknownUnit"] is None


def test_unit_map_covers_data_pack():
    units = json.loads((DATA_DIR / "units.json").read_text(encoding="utf-8"))
    assert {u["resourceId"] for u in units} == set(dashboard.UNIT_MAP)


@pytest.mark.skipif(dashboard.dashboard_file() is None, reason="arbioos-dashboard*.html not in the repo root")
def test_real_dashboard_patches_cleanly():
    html = dashboard.dashboard_file().read_text(encoding="utf-8")
    out, problems = dashboard.patch_dashboard(html)
    assert problems == []
    names = dashboard.live_config(out, problems)["unitNames"]
    assert set(dashboard.UNIT_MAP.values()) <= set(names)  # every mapped unit exists in the dashboard


def test_routes(monkeypatch, tmp_path):
    from app import server

    page = tmp_path / "arbioos-dashboard_1.html"
    page.write_text(f"<html><body><script>{MINI}</script></body></html>", encoding="utf-8")
    monkeypatch.setattr(dashboard, "REPO_ROOT", tmp_path)
    c = TestClient(server.app)
    r = c.get("/dashboard")
    assert r.status_code == 200 and "window.__arbioDispatch" in r.text and "__ARBIO_LIVE_CFG" in r.text
    assert r.text.index("/dashboard/live.js") > r.text.index(MINI[:20])
    r = c.get("/dashboard/live.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    monkeypatch.setattr(dashboard, "REPO_ROOT", tmp_path / "empty")
    assert c.get("/dashboard").status_code == 404


# ------------------------------------------------------------------------------------- bridge under node

HARNESS = textwrap.dedent("""
    const fs = require("fs");
    const actions = [], listeners = {};
    global.window = { __arbioDispatch: a => actions.push(a), __ARBIO_LIVE_CFG: {
      units: { "unt-7c8c5824772c": "t7" }, unitNames: { t7: "Hofgarten Top 7" }, unknownUnit: "__unknown", problems: [] } };
    global.location = { hash: "", reload() { actions.push({ t: "RELOAD" }); } };
    global.document = { querySelector: () => null, createElement: () => ({ style: {} }),
                        body: { appendChild() {} }, addEventListener() {} };
    global.fetch = () => Promise.resolve({ json: () => Promise.resolve([]) });
    global.EventSource = function (url) { this.addEventListener = (t, f) => { listeners[t] = f; }; };
    eval(fs.readFileSync(process.argv[2], "utf8"));
    const call = { call_id: "call-1", channel: "phone", caller_number: "+49 171 39200 81", guest_name: "Markus Hoffmann",
                   unit_id: "unt-7c8c5824772c", reservation_id: "rsv-20f03ee86992" };
    const kase = { id: "case-1", call_id: "call-1", type: "smoke_detector", priority: "high", status: "open",
                   summary: "Smoke detector beeps" };
    const events = [
      ["call_started", { seq: 1, at: "2026-11-28T10:12:00+01:00", call }],
      ["transcript_line", { seq: 2, at: "2026-11-28T10:12:05+01:00", call_id: "call-1", role: "guest", text: "Es piept.", call }],
      ["transcript_line", { seq: 3, at: "2026-11-28T10:12:06+01:00", call_id: "call-1", role: "tool",
                            text: 'search_knowledge {"query": "Rauchmelder"}', call }],
      ["case_created", { seq: 4, at: "2026-11-28T10:12:07+01:00", case_id: "case-1", case: kase }],
      ["action_added", { seq: 5, at: "2026-11-28T10:12:08+01:00", case_id: "case-1", case: kase,
                         action: { id: "act-1", kind: "sms", target: "next guest Emma Berger (rsv-a461f8854adb)",
                                   text: "Ihre Wohnung ist ab 15:00 bereit.", status: "done", result: "sent" } }],
      ["action_added", { seq: 6, at: "2026-11-28T10:12:09+01:00", case_id: "case-1", case: kase,
                         action: { id: "act-2", kind: "call", target: "Dario", text: "Move cleaning", status: "planned",
                                   result: "calling…" } }],
      ["action_updated", { seq: 7, at: "2026-11-28T10:12:10+01:00", case_id: "case-1", case: kase,
                           action: { id: "act-2", kind: "call", target: "Dario", text: "Move cleaning", status: "confirmed",
                                     result: "Ja, 12:00 passt." } }],
      ["case_updated", { seq: 8, at: "2026-11-28T10:12:11+01:00", case_id: "case-1",
                         case: Object.assign({}, kase, { status: "closed", guest_confirmed: true, fix_confirmed: true }) }],
      ["transcript", { seq: 9, at: "2026-11-28T10:12:12+01:00", call_id: "call-1", call }],
      ["transcript_line", { seq: 5, at: "x", call_id: "call-1", role: "agent", text: "duplicate after reconnect", call }],
    ];
    setTimeout(() => {
      for (const [t, ev] of events) listeners[t]({ data: JSON.stringify(ev) });
      console.log(JSON.stringify({ actions, hash: location.hash }));
    }, 20);
""")


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_bridge_turns_events_into_dashboard_actions(tmp_path):
    harness = tmp_path / "harness.js"
    harness.write_text(HARNESS, encoding="utf-8")
    out = subprocess.run(["node", str(harness), str(dashboard.LIVE_JS)], capture_output=True, text=True,
                         encoding="utf-8", timeout=20)
    assert out.returncode == 0, out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    acts = res["actions"]
    assert res["hash"] == "workflows"
    by = lambda t: [a for a in acts if a["t"] == t]  # noqa: E731

    case = by("case")[0]["c"]
    assert case["id"] == "A1" and case["unit"] == "t7" and case["who"] == "Markus Hoffmann" and case["live"]
    call = by("call")[0]["patch"]
    assert call["status"] == "live" and call["mode"] == "Anruf" and call["caseId"] == "A1"
    assert {"t": "select", "id": "A1"} in acts
    assert by("line") == [{"t": "line", "l": {"who": "gast", "text": "Es piept.", "time": "10:12"}}]  # no duplicate

    nodes = {a["node"]["id"]: a for a in by("node")}
    assert nodes["in"]["node"]["who"] == "Markus Hoffmann, Hofgarten Top 7"
    assert nodes["def"]["edges"] == [["in", "def"]] and nodes["def"]["node"]["sources"] == ["Lexikon: Rauchmelder"]
    sms = nodes["a-act-1"]
    assert sms["node"]["kind"] == "gast" and sms["node"]["title"] == "SMS an den nächsten Gast"
    assert sms["node"]["who"] == "Emma Berger" and sms["edges"] == [["def", "a-act-1"]]
    assert nodes["a-act-2"]["node"]["status"] == "active"
    assert nodes["end-case-1"]["node"]["kind"] == "ergebnis" and nodes["end-case-1"]["node"]["col"] == 3

    patches = by("nodePatch")
    assert any(p["node"] == "def" and p["patch"].get("title") == "Problem definiert" for p in patches)
    assert any(p["node"] == "a-act-2" and p["patch"]["status"] == "done" and p["patch"]["reply"] == "Ja, 12:00 passt."
               for p in patches)
    assert any(p["node"] == "in" and p["patch"].get("sub") == "„Es piept.“" for p in patches)
    case_patches = [p["patch"] for p in by("casePatch")]
    assert {"title": "Smoke detector beeps", "severity": "Hoch", "playbook": "Smoke detector",
            "timeCritical": False} in case_patches
    assert any(p.get("status") == "done" for p in case_patches)
    assert by("call")[-1]["patch"] == {"status": "done"}
    assert len(by("feed")) >= 5


# ------------------------------------------------------------------------------------- new bundle (dashboard/)

NATIVE = ('<!doctype html><html><head><meta charset="utf-8" /><meta name="arbioos-bundle" content="pipeline" />'
          '<script type="module">fetch("/api/pipeline/vorgaenge");new EventSource("/api/events/stream")</script>'
          f'</head><body><div id="root"></div><script>{MINI}</script></body></html>')


def test_native_bundle_detected():
    assert dashboard.is_native_bundle(NATIVE)
    assert dashboard.is_native_bundle("<head><meta content='pipeline' name='arbioos-bundle'></head>")
    assert not dashboard.is_native_bundle(f"<html><body><script>{MINI}</script></body></html>")
    assert not dashboard.is_native_bundle('<head><meta name="arbioos-bundle" content="other"></head>')


def test_native_bundle_needs_no_patches():
    out, problems = dashboard.patch_dashboard(NATIVE)
    assert out == NATIVE and problems == []
    assert dashboard.build_page(NATIVE) == NATIVE


def test_native_bundle_unit_names_from_data_pack():
    units = json.loads((DATA_DIR / "units.json").read_text(encoding="utf-8"))
    names = dashboard.live_config(NATIVE, [])["unitNames"]
    assert set(dashboard.UNIT_MAP.values()) <= set(names)
    assert names == {dashboard.UNIT_MAP[u["resourceId"]]: u["profile"]["name"] for u in units}
    assert names["t7"] == "Hofgarten Family 7"  # from the pack, not the bundle's "Hofgarten Top 7"


def test_native_bundle_served_untouched(monkeypatch, tmp_path):
    from app import server

    (tmp_path / "arbioos-dashboard_1.html").write_text(NATIVE, encoding="utf-8")
    monkeypatch.setattr(dashboard, "REPO_ROOT", tmp_path)
    r = TestClient(server.app).get("/dashboard")
    assert r.status_code == 200 and r.text == NATIVE
    assert "/dashboard/live.js" not in r.text and "__arbioDispatch" not in r.text and "__ARBIO_LIVE_CFG" not in r.text
