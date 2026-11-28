/* ArbioOS dashboard <- voice agent, live. Owner: Team A.
 *
 * Reads the voice agent's event stream (/api/events/stream, server-sent events) and turns every event into the
 * dashboard's own reducer actions (window.__arbioDispatch, exposed by app/dashboard/__init__.py):
 *
 *   call_started     -> new live case + agent panel "im Gespräch", jump to Workflows
 *   transcript_line  -> guest/agent lines in the panel; tool calls -> "Agent prüft" sources, next step
 *   case_created     -> "Problem definiert" node, case title / severity / playbook
 *   action_added     -> node in "Aktionen und Kontakte" (SMS, call, job, FinOps, ...), feed entry
 *   action_updated   -> node status / reply (e.g. a live call that got its answer)
 *   case_updated     -> closed => "Fall geschlossen" node, case done
 *   transcript       -> call ended
 *   reset            -> reload
 */
(function () {
  "use strict";
  var CFG = window.__ARBIO_LIVE_CFG || { units: {}, unitNames: {}, unknownUnit: null, problems: [] };
  var TYPES = ["call_started", "transcript_line", "case_created", "action_added", "action_updated", "case_updated",
               "transcript", "reset"];
  var SEVERITY = { urgent: "Dringend", high: "Hoch", medium: "Mittel", low: "Niedrig" };
  var LOOKUPS = {
    get_stay_context: function () { return "Buchung und Wohnung"; },
    search_knowledge: function (a) { return "Lexikon: " + clip(a.query || a.question || a.topic || "", 40); },
    get_lock_status: function () { return "Smart-Lock-Status"; },
    check_cleaning_plan: function () { return "Reinigungsplan"; },
    check_availability: function () { return "Verfügbarkeit"; }
  };
  var STEPS = {
    send_access_instructions_sms: "Zugangs-SMS", remote_unlock: "Tür aus der Ferne öffnen",
    move_cleaning: "Reinigung verschieben", offer_goodwill: "Kulanz anbieten", create_job: "Auftrag anlegen",
    notify_person: "Zuständige informieren", inform_next_guest: "Nächsten Gast informieren",
    update_lexikon: "Lexikon aktualisieren", handle_emergency: "Notfall auslösen", relocate_guest: "Gast umziehen",
    confirm_resolution: "Lösung bestätigen", create_case: "Fall anlegen", end_call: "Gespräch beenden"
  };
  var ROLE_DE = {
    guest: "Gast", next_guest: "Nächster Gast", cleaning: "Reinigung", field_ops: "Field Ops",
    technician: "Techniker", building_management: "Hausverwaltung", property_management: "Property Management",
    finops: "FinOps", central_ops: "Central Ops", human: "Kollegin (Mensch)", lexikon: "Lexikon"
  };

  var calls = {};       // voice call_id -> state
  var caseOwner = {};   // voice case id -> call_id
  var current = null;   // call_id shown in the agent panel
  var counter = 0;
  var feedId = 100000;
  var lastSeq = 0;
  var badge = null;

  function D(action) { window.__arbioDispatch(action); }
  function clip(s, n) { s = String(s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1) + "…" : s; }
  function hhmm(iso) { return typeof iso === "string" && iso.length >= 16 ? iso.slice(11, 16) : ""; }
  function tail(num) { var d = String(num || "").replace(/\D/g, ""); return d ? "…" + d.slice(-2) : "?"; }
  function role(t) {  // "cleaning: Anna" -> "Reinigung: Anna", "finops" -> "FinOps", names stay as they are
    t = String(t || "");
    var m = /^([a-z_]+)(:.*)?$/i.exec(t), key = m && m[1].toLowerCase();
    return key && ROLE_DE[key] ? ROLE_DE[key] + (m[2] || "") : t;
  }
  function feed(call, text, detail, tone, at) {
    D({ t: "feed", f: { id: feedId++, time: hhmm(at), caseId: call && call.caseId, text: text, detail: detail || "", tone: tone || "info" } });
  }
  function addNode(call, node, edges) {
    if (call.nodes[node.id]) { patchNode(call, node.id, node); return; }
    call.nodes[node.id] = true;
    D({ t: "node", id: call.caseId, node: node, edges: edges || [] });
  }
  function patchNode(call, id, patch) { if (call.nodes[id]) D({ t: "nodePatch", id: call.caseId, node: id, patch: patch }); }
  function patchCase(call, patch) { if (call.hasCase) D({ t: "casePatch", id: call.caseId, patch: patch }); }

  // ------------------------------------------------------------------------------------------- calls
  function callView(ev) { return ev.call || {}; }

  function startCall(ev) {
    var c = callView(ev), id = c.call_id || ev.call_id;
    if (!id) return null;
    var call = calls[id];
    var unit = CFG.units[c.unit_id] || null;
    var who = c.guest_name || "Unbekannter Anrufer";
    var text = c.channel === "text";
    if (!call) {
      call = calls[id] = { id: id, caseId: "A" + (++counter), nodes: {}, sources: [], defFor: {}, firstGuest: true,
                           hasCase: false, ended: false, unit: unit, who: who };
      current = id;
      var caseUnit = unit || CFG.unknownUnit;
      D({ t: "clearCall" });
      D({ t: "call", patch: { status: "live", mode: text ? "Chat" : "Anruf", caller: who, unit: caseUnit, scenario: null,
                              caseId: caseUnit ? call.caseId : null, started: Date.now() } });
      if (caseUnit) {
        call.hasCase = true;
        D({ t: "case", c: { id: call.caseId, title: text ? "Chat läuft" : "Anruf läuft", who: who, unit: caseUnit,
                            playbook: "…", severity: "Hoch", status: "progress", channel: text ? "Text" : "Telefon",
                            at: hhmm(ev.at) || "jetzt", next: "Agent hört zu …", timeCritical: false, live: true,
                            workflow: { nodes: [], edges: [] } } });
        addNode(call, inNode(c, ev, who, unit, text));
        D({ t: "select", id: call.caseId });
        if (location.hash.replace(/^#\/?/, "") !== "workflows") location.hash = "workflows";
      }
      var panelBtn = document.querySelector(".agent-toggle");
      if (panelBtn) panelBtn.click();
      feed(call, text ? "Neuer Chat" : "Anruf angenommen", who + (unit ? " · " + (CFG.unitNames[unit] || unit) : ""), "new", ev.at);
    } else if (who !== call.who || unit !== call.unit) {  // identified after the first announcement
      call.who = who; call.unit = unit;
      if (current === id) D({ t: "call", patch: { caller: who, unit: unit || CFG.unknownUnit } });
      patchCase(call, unit ? { who: who, unit: unit } : { who: who });
      patchNode(call, "in", inNode(c, ev, who, unit, text));
    }
    return call;
  }

  function inNode(c, ev, who, unit, text) {
    var where = unit ? CFG.unitNames[unit] || unit : "";
    return { id: "in", col: 0, kind: "gast", title: text ? "Chat vom Gast" : "Anruf vom Gast",
             who: who + (where ? ", " + where : ""),
             sub: c.guest_name ? (text ? "Text-Agent antwortet" : "Telefon-Agent nimmt ab, Gast über Buchung erkannt")
                               : "Nummer " + tail(c.caller_number) + ", keine Buchung gefunden",
             status: "active", time: hhmm(ev.at), channel: text ? "Text" : "Telefon" };
  }

  function callFor(ev) { var c = callView(ev); return calls[c.call_id || ev.call_id] || (c.call_id ? startCall(ev) : null); }

  function ensureDef(call, at) {
    if (call.nodes.def) return "def";
    addNode(call, { id: "def", col: 1, kind: "agent", title: "Agent prüft …", who: "ArbioOS Agent", sub: "",
                    status: "active", time: hhmm(at), sources: call.sources.slice() }, [["in", "def"]]);
    return "def";
  }

  // ------------------------------------------------------------------------------------------- handlers
  var H = {};
  H.call_started = function (ev) { startCall(ev); };

  H.transcript_line = function (ev) {
    var call = callFor(ev);
    if (!call) return;
    var r = ev.role, text = ev.text || "";
    if (r === "guest" || r === "agent") {
      if (current === call.id) D({ t: "line", l: { who: r === "guest" ? "gast" : "agent", text: text, time: hhmm(ev.at) } });
      if (r === "guest" && call.firstGuest) {
        call.firstGuest = false;
        patchNode(call, "in", { sub: "„" + clip(text, 110) + "“" });
      }
      return;
    }
    if (r === "tool") {
      var m = /^(\w+)\s*(.*)$/.exec(text), name = m ? m[1] : text, args = {};
      try { args = m && m[2] ? JSON.parse(m[2]) : {}; } catch (e) { args = {}; }
      if (name === "identify_caller") return;
      if (name === "switch_language") { feed(call, "Sprache gewechselt", String(args.language || "").toUpperCase(), "info", ev.at); return; }
      if (LOOKUPS[name]) {
        var label = LOOKUPS[name](args);
        if (call.sources.indexOf(label) < 0) call.sources.push(label);
        ensureDef(call, ev.at);
        patchNode(call, "def", { sources: call.sources.slice() });
        patchCase(call, { next: "Agent prüft: " + label });
        return;
      }
      if (STEPS[name]) patchCase(call, { next: "Agent: " + STEPS[name] + " …" });
      return;
    }
    if (r === "system") feed(call, clip(text, 60), "", "info", ev.at);
  };

  H.case_created = function (ev) {
    var c = ev.case || {}, call = calls[c.call_id];
    if (!call) return;
    caseOwner[c.id] = call.id;
    var first = !Object.keys(call.defFor).length;
    var defId = first ? "def" : "def-" + c.id;
    call.defFor[c.id] = defId;
    if (first) {
      ensureDef(call, ev.at);
      patchNode(call, "def", { title: "Problem definiert", sub: clip(c.summary, 140), status: "done", time: hhmm(ev.at) });
      patchCase(call, { title: clip(c.summary, 60), severity: SEVERITY[c.priority] || "Hoch",
                        playbook: prettyType(c.type), timeCritical: c.priority === "urgent" });
    } else {
      addNode(call, { id: defId, col: 1, kind: "agent", title: "Weiteres Problem", who: "ArbioOS Agent",
                      sub: clip(c.summary, 140), status: "done", time: hhmm(ev.at) }, [["in", defId]]);
    }
    feed(call, "Problem definiert", clip(c.summary, 70), "info", ev.at);
  };

  function prettyType(t) { t = String(t || "").replace(/_/g, " "); return t ? t.charAt(0).toUpperCase() + t.slice(1) : "…"; }

  var STATUS = { planned: "active", done: "done", confirmed: "done", failed: "cancelled" };
  var TONE = { planned: "new", done: "done", confirmed: "done", failed: "cancelled" };

  function actionNode(a, at) {
    var target = String(a.target || ""), t = target.toLowerCase(), node = {
      id: "a-" + a.id, col: 2, kind: "person", title: "", who: role(target), sub: clip(a.text, 120),
      status: STATUS[a.status] || "done", time: hhmm(at), msg: a.text || ""
    };
    if (a.result && a.result !== "sent" && a.result !== "calling…") node.reply = a.result;
    switch (a.kind) {
      case "sms":
        node.channel = "SMS";
        var g = /^(next[ _])?guest\s*(.*?)\s*(\([^)]*\))?$/i.exec(target);  // "guest Markus Hoffmann (…81)", "next guest Emma Berger (rsv-…)"
        if (g) { node.kind = "gast"; node.title = g[1] ? "SMS an den nächsten Gast" : "SMS an den Gast"; node.who = g[2] || (g[1] ? "Nächster Gast" : "Gast"); }
        else node.title = "SMS: " + role(target);
        break;
      case "call":
        node.channel = "Anruf"; node.title = "Anruf: " + role(target);
        if (a.status === "planned") node.sub = "Anruf läuft …";
        break;
      case "email": node.channel = "E-Mail"; node.title = "E-Mail: " + role(target); break;
      case "job": node.channel = "Auftrag"; node.title = "Auftrag vergeben"; break;
      case "approval_request": node.status = "approval"; node.title = "Freigabe nötig"; break;
      case "handover": node.title = "Übergabe an einen Menschen"; node.channel = "Anruf"; break;
      default:  // note
        if (t === "finops") { node.kind = "finance"; node.title = "FinOps"; node.channel = "Aufgabe im Dashboard"; }
        else if (t === "guest") { node.kind = "gast"; node.title = "Gast informiert"; }
        else if (t === "lexikon") { node.kind = "agent"; node.title = "Lexikon aktualisiert"; }
        else if (t === "call") {
          node.col = 3; node.kind = "ergebnis"; node.title = "Zusammenfassung"; node.who = "ArbioOS Agent";
          node.sub = clip(String(a.text || "").replace(/^call summary:\s*/i, ""), 120); node.msg = node.sub;
        }
        else if (t === "central_ops" || t === "property_management") { node.title = role(target); node.channel = "Aufgabe im Dashboard"; }
        else { node.kind = "agent"; node.title = clip(target, 40) || "Notiz"; node.who = "ArbioOS Agent"; }
    }
    return node;
  }

  H.action_added = function (ev) {
    var a = ev.action || {}, c = ev.case || {}, call = calls[caseOwner[c.id] || c.call_id];
    if (!call) return;
    var defId = call.defFor[c.id] || ensureDef(call, ev.at);
    var node = actionNode(a, ev.at);
    addNode(call, node, [[defId, node.id]]);
    patchCase(call, { next: clip(node.title + ": " + (a.text || ""), 80) });
    feed(call, node.title, clip(node.who + " · " + (a.text || ""), 80), TONE[a.status] || "info", ev.at);
  };

  H.action_updated = function (ev) {
    var a = ev.action || {}, c = ev.case || {}, call = calls[caseOwner[c.id] || c.call_id];
    if (!call) return;
    var node = actionNode(a, ev.at);
    patchNode(call, node.id, { status: node.status, sub: node.sub, reply: node.reply });
    if (a.status === "confirmed") feed(call, role(a.target) + " bestätigt", clip(a.result, 80), "done", ev.at);
    if (a.status === "failed") feed(call, node.title + " fehlgeschlagen", clip(a.result, 80), "cancelled", ev.at);
  };

  H.case_updated = function (ev) {
    var c = ev.case || {}, call = calls[caseOwner[c.id] || c.call_id];
    if (!call) return;
    patchCase(call, { severity: SEVERITY[c.priority] || "Hoch", timeCritical: c.priority === "urgent" });
    if (c.status === "closed" && !call.nodes["end-" + c.id]) {
      var defId = call.defFor[c.id] || "def";
      addNode(call, { id: "end-" + c.id, col: 3, kind: "ergebnis", title: "Fall geschlossen",
                      sub: c.guest_confirmed ? "Gast hat bestätigt" + (c.fix_confirmed ? ", Problem gelöst" : "") : "ohne Bestätigung des Gasts",
                      status: "done", time: hhmm(ev.at) }, [[defId, "end-" + c.id]]);
      var open = Object.keys(call.defFor).some(function (id) { return id !== c.id && !call.nodes["end-" + id]; });
      if (!open) patchCase(call, { status: "done", next: "Gelöst, vom Agent während des Gesprächs" });
      feed(call, "Fall geschlossen", clip(c.summary, 70), "done", ev.at);
    }
  };

  H.transcript = function (ev) {
    var call = calls[ev.call_id || callView(ev).call_id];
    if (!call || call.ended) return;
    call.ended = true;
    if (current === call.id) D({ t: "call", patch: { status: "done" } });
    patchNode(call, "in", { status: "done" });
    feed(call, "Gespräch beendet", call.who, "info", ev.at);
  };

  H.reset = function () { location.reload(); };

  // ------------------------------------------------------------------------------------------- stream
  function handle(type, ev) {
    var seq = +ev.seq || 0;
    if (type !== "reset" && seq && seq <= lastSeq) return;  // replayed after a reconnect
    if (seq) lastSeq = seq;
    try { if (H[type]) H[type](ev); } catch (e) { console.error("[arbio live]", type, e, ev); }
  }

  function setBadge(ok, text) {
    if (!badge) {
      badge = document.createElement("div");
      badge.style.cssText = "position:fixed;left:12px;bottom:12px;z-index:9999;font:12px Inter,system-ui,sans-serif;" +
        "padding:6px 10px;border-radius:999px;background:#fff;box-shadow:0 1px 6px rgba(0,0,0,.15);color:#333";
      document.body.appendChild(badge);
    }
    badge.innerHTML = '<span style="display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:' +
      (ok ? "#1a9e5c" : "#c0392b") + '"></span>' + text;
  }

  /* "📱 Anrufen" next to the pill: QR code for a phone + "call from this laptop" (the real agent via /phone).
     The dashboard's own "Demo-Anruf starten" stays: it plays the frontend's scripted demo, not the agent. */
  function phoneWidget() {
    var css = "position:fixed;z-index:9999;font:12px Inter,system-ui,sans-serif;background:#fff;color:#111;" +
              "box-shadow:0 1px 6px rgba(0,0,0,.15);";
    var btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "📱 Anrufen";
    btn.style.cssText = css + "left:12px;bottom:46px;padding:6px 12px;border-radius:999px;border:0;cursor:pointer;font-weight:600";
    var box = document.createElement("div");
    box.style.cssText = css + "left:12px;bottom:84px;width:236px;padding:14px;border-radius:14px;display:none;text-align:center";
    box.innerHTML = '<div style="font-weight:600;font-size:13px;margin-bottom:8px">Mit dem Handy scannen und Arbio anrufen</div>' +
      '<img alt="QR-Code Web-Telefon" style="width:180px;height:180px" src="">' +
      '<div class="u" style="word-break:break-all;color:#666;margin:6px 0 10px"></div>' +
      '<button type="button" style="border:0;background:#111;color:#fff;border-radius:999px;padding:8px 14px;cursor:pointer;font:inherit;font-weight:600">Hier am Laptop anrufen</button>';
    btn.onclick = function () {
      var open = box.style.display === "none";
      box.style.display = open ? "block" : "none";
      if (open) {
        box.querySelector("img").src = "/phone/qr.svg?t=" + Date.now();
        fetch("/api/phone/guests").then(function (r) { return r.json(); })
          .then(function (d) { box.querySelector(".u").textContent = d.url || ""; }).catch(function () {});
      }
    };
    box.querySelector("button").onclick = function () {
      window.open("/phone", "arbio-phone", "width=420,height=840");
      box.style.display = "none";
    };
    document.body.appendChild(btn);
    document.body.appendChild(box);
  }

  function connect(since) {
    var es = new EventSource("/api/events/stream?since=" + since);
    TYPES.forEach(function (t) {
      es.addEventListener(t, function (msg) {
        var ev; try { ev = JSON.parse(msg.data); } catch (e) { return; }
        handle(t, ev);
      });
    });
    es.onopen = function () { setBadge(true, "Live: Voice Agent verbunden" + (CFG.problems.length ? " (eingeschränkt: " + CFG.problems.join(", ") + ")" : "")); };
    es.onerror = function () {
      es.close();
      setBadge(false, "Live: Verbindung weg, neuer Versuch …");
      setTimeout(function () { connect(lastSeq); }, 2000);
    };
  }

  /* Replay only the call that is still running (page reloaded mid-call), not old test calls. */
  function startSeq(events) {
    var ended = {}, firstSeq = {}, running = null, latest = 0;
    events.forEach(function (e) {
      var seq = +e.seq || 0;
      latest = Math.max(latest, seq);
      if (e.type === "reset") { ended = {}; firstSeq = {}; running = null; }
      if (e.type === "transcript") ended[e.call_id] = true;
      if (e.type === "call_started" && e.call && e.call.call_id) {
        if (!firstSeq[e.call.call_id]) firstSeq[e.call.call_id] = seq;
        running = e.call.call_id;  // the latest call that announced itself
      }
    });
    return running && !ended[running] ? firstSeq[running] - 1 : latest;
  }

  function boot() {
    if (!window.__arbioDispatch) { setTimeout(boot, 100); return; }
    if (CFG.problems.indexOf("dispatch") >= 0) { setBadge(false, "Live aus: Dashboard-Build passt nicht zur Bridge"); return; }
    try { phoneWidget(); } catch (e) { console.error("[arbio live] phone widget", e); }
    fetch("/api/events?since=0&limit=500").then(function (r) { return r.json(); }).then(function (events) {
      var since = startSeq(events || []);
      lastSeq = since;
      connect(since);
    }).catch(function () { connect(0); });
  }

  if (CFG.problems.indexOf("dispatch") >= 0) {
    document.addEventListener("DOMContentLoaded", function () { setBadge(false, "Live aus: Dashboard-Build passt nicht zur Bridge"); });
  } else {
    boot();
  }
})();
