// Eingebautes Web-Telefon direkt im Dashboard:
// 1. Mit ElevenLabs + Gemini Keys (ready=true): echter WebSocket-Stream über WS /ws/phone (16 kHz PCM rein, 24 kHz raus).
// 2. Ohne ElevenLabs-Key (ready=false): Browser-Sprachanruf über Web Speech API (Mikrofon -> /api/chat/send -> Sprachausgabe),
//    damit Anrufe + Live-Mitschrift + Ticket-Pipeline auch lokal ohne ElevenLabs-Key sofort vorführbar sind.
import { useCallback, useEffect, useRef, useState } from "react";
import { basis, chatBeenden, chatSenden, chatStarten } from "./api.js";

const IN_RATE = 16000;
const OUT_RATE = 24000;
const CHUNK = 320; // 20 ms bei 16 kHz

const WORKLET =
  `class C extends AudioWorkletProcessor{constructor(){super();this.r=sampleRate/${IN_RATE};` +
  `this.t=0;this.s=0;this.n=0;this.o=new Int16Array(${CHUNK});this.l=0}process(i){var x=i[0]&&i[0][0];` +
  `if(!x)return true;for(var k=0;k<x.length;k++){this.s+=x[k];this.n++;this.t+=1;if(this.t>=this.r){this.t-=this.r;` +
  `var v=this.s/this.n;this.s=0;this.n=0;v=v<-1?-1:v>1?1:v;this.o[this.l++]=v*32767;if(this.l===${CHUNK}` +
  `){this.port.postMessage(this.o.buffer.slice(0));this.l=0}}}return true}}registerProcessor('arbio-cap',C);`;

function mmss(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

function wsBasis() {
  const b = basis();
  if (b) return b.replace(/^http/i, "ws");
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}`;
}

function bcp47(lang) {
  return String(lang || "de").toLowerCase().startsWith("en") ? "en-US" : "de-DE";
}

export function useWebPhone({ onUpdate } = {}) {
  const [status, setStatus] = useState("idle"); // "idle" | "connecting" | "ringing" | "live"
  const [muted, setMuted] = useState(false);
  const [talking, setTalking] = useState(false);
  const [elapsed, setElapsed] = useState("00:00");
  const [callId, setCallId] = useState(null);
  const [error, setError] = useState("");
  const [modus, setModus] = useState("ws"); // "ws" | "browser"

  const onUpdateRef = useRef(onUpdate);
  onUpdateRef.current = onUpdate;

  const r = useRef({
    ctx: null, stream: null, node: null, ws: null, rec: null,
    sources: new Set(), nextT: 0, timer: null, started: 0, muted: false, workletUrl: null,
    active: false, browserCallId: null, busy: false, lang: "de-DE",
  });

  const clearAudio = useCallback(() => {
    const s = r.current;
    s.sources.forEach((src) => { try { src.stop(); } catch { /* egal */ } });
    s.sources.clear();
    s.nextT = 0;
    try { window.speechSynthesis?.cancel(); } catch { /* egal */ }
    setTalking(false);
  }, []);

  const cleanup = useCallback(() => {
    const s = r.current;
    s.active = false;
    s.busy = false;
    clearAudio();
    if (s.timer) { clearInterval(s.timer); s.timer = null; }
    if (s.rec) {
      s.rec.onend = null;
      s.rec.onresult = null;
      s.rec.onerror = null;
      try { s.rec.abort(); } catch { /* egal */ }
      s.rec = null;
    }
    if (s.browserCallId) {
      const cid = s.browserCallId;
      s.browserCallId = null;
      chatBeenden(cid);
    }
    if (s.ws) { s.ws.onclose = null; try { s.ws.close(); } catch { /* egal */ } s.ws = null; }
    if (s.stream) { s.stream.getTracks().forEach((t) => t.stop()); s.stream = null; }
    if (s.ctx) { try { s.ctx.close(); } catch { /* egal */ } s.ctx = null; }
    if (s.workletUrl) { try { URL.revokeObjectURL(s.workletUrl); } catch { /* egal */ } s.workletUrl = null; }
    s.node = null;
    s.started = 0;
    s.muted = false;
    setMuted(false);
    setTalking(false);
    setElapsed("00:00");
    setStatus("idle");
  }, [clearAudio]);

  useEffect(() => () => cleanup(), [cleanup]);

  const play = useCallback((buf) => {
    const s = r.current;
    if (!s.ctx) return;
    const i16 = new Int16Array(buf);
    const f = new Float32Array(i16.length);
    for (let i = 0; i < i16.length; i++) f[i] = i16[i] / 32768;
    const ab = s.ctx.createBuffer(1, f.length, OUT_RATE);
    ab.copyToChannel(f, 0);
    const src = s.ctx.createBufferSource();
    src.buffer = ab;
    src.connect(s.ctx.destination);
    const now = s.ctx.currentTime;
    if (s.nextT < now + 0.05) s.nextT = now + 0.05;
    src.start(s.nextT);
    s.nextT += ab.duration;
    s.sources.add(src);
    setTalking(true);
    src.onended = () => {
      s.sources.delete(src);
      if (!s.sources.size) setTalking(false);
    };
    if (!s.started) {
      s.started = Date.now();
      setStatus("live");
      setElapsed("00:00");
      s.timer = setInterval(() => setElapsed(mmss(Date.now() - s.started)), 500);
    }
  }, []);

  // Browser-Sprachausgabe für den Fallback ohne ElevenLabs-Key.
  const sprechen = useCallback((text, lang, danach) => {
    if (!text || !window.speechSynthesis) { danach?.(); return; }
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang;
      u.rate = 1.04;
      setTalking(true);
      u.onend = () => { setTalking(false); danach?.(); };
      u.onerror = () => { setTalking(false); danach?.(); };
      window.speechSynthesis.speak(u);
    } catch {
      setTalking(false);
      danach?.();
    }
  }, []);

  const anrufenBrowser = useCallback(async (guest) => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      setError("Browser unterstützt keine Spracherkennung (nutze Chrome/Safari oder trage ELEVENLABS_API_KEY in voice-agent/.env ein).");
      cleanup();
      return;
    }
    const s = r.current;
    s.active = true;
    setModus("browser");
    setStatus("connecting");
    try {
      const start = await chatStarten({
        guest: guest?.id || "unknown-de",
        sim_now: guest?.sim_now || undefined,
        channel: "phone",
      });
      if (!s.active) return;
      s.browserCallId = start.call_id;
      s.lang = bcp47(start.language || guest?.language);
      setCallId(start.call_id);
      s.started = Date.now();
      setStatus("live");
      setElapsed("00:00");
      s.timer = setInterval(() => setElapsed(mmss(Date.now() - s.started)), 500);
      onUpdateRef.current?.();

      const hoeren = () => {
        if (!s.active || s.busy || s.muted) return;
        try {
          const rec = new SR();
          rec.lang = s.lang;
          rec.continuous = false;
          rec.interimResults = false;
          s.rec = rec;
          rec.onresult = async (ev) => {
            const gesagt = ev.results?.[0]?.[0]?.transcript?.trim();
            if (!sagbar(gesagt) || !s.active) return;
            s.busy = true;
            try { rec.stop(); } catch { /* egal */ }
            try {
              const res = await chatSenden({ call_id: s.browserCallId, text: gesagt });
              if (!s.active) return;
              if (res?.language) s.lang = bcp47(res.language);
              onUpdateRef.current?.();
              sprechen(res?.reply || "", s.lang, () => {
                s.busy = false;
                hoeren();
              });
            } catch (e) {
              s.busy = false;
              setError(e?.message || "KI-Antwort fehlgeschlagen");
              if (s.active) setTimeout(hoeren, 800);
            }
          };
          rec.onerror = (ev) => {
            if (!s.active) return;
            if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
              setError("Mikrofon-Zugriff wurde blockiert.");
              cleanup();
              return;
            }
            if (!s.busy && !s.muted) setTimeout(hoeren, 500);
          };
          rec.onend = () => {
            if (s.active && !s.busy && !s.muted && s.rec === rec) setTimeout(hoeren, 250);
          };
          rec.start();
        } catch {
          if (s.active && !s.busy && !s.muted) setTimeout(hoeren, 600);
        }
      };

      sprechen(start.greeting || "", s.lang, hoeren);
    } catch (e) {
      setError(`Anruf konnte nicht gestartet werden: ${e?.message || e}`);
      cleanup();
    }
  }, [cleanup, sprechen]);

  const anrufen = useCallback(async (guest, { elevenLabsBereit = true } = {}) => {
    cleanup();
    setError("");
    if (!elevenLabsBereit) {
      await anrufenBrowser(guest);
      return;
    }
    setModus("ws");
    setStatus("connecting");
    const s = r.current;
    s.active = true;
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      s.ctx = new AC();
      await s.ctx.resume();
      s.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
      s.workletUrl = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
      await s.ctx.audioWorklet.addModule(s.workletUrl);
    } catch (e) {
      setError(`Mikrofon nicht verfügbar: ${e?.message || e}`);
      cleanup();
      return;
    }

    const mic = s.ctx.createMediaStreamSource(s.stream);
    s.node = new AudioWorkletNode(s.ctx, "arbio-cap");
    const sink = s.ctx.createGain();
    sink.gain.value = 0;
    mic.connect(s.node);
    s.node.connect(sink);
    sink.connect(s.ctx.destination);

    const gid = guest?.id || "";
    const q = `guest=${encodeURIComponent(gid)}${guest?.sim_now ? `&sim_now=${encodeURIComponent(guest.sim_now)}` : ""}`;
    const ws = new WebSocket(`${wsBasis()}/ws/phone?${q}`);
    ws.binaryType = "arraybuffer";
    s.ws = ws;

    ws.onmessage = (m) => {
      if (typeof m.data !== "string") { play(m.data); return; }
      let msg;
      try { msg = JSON.parse(m.data); } catch { return; }
      if (msg.type === "hello") {
        setCallId(msg.call_id || null);
        setStatus("ringing");
      } else if (msg.type === "clear") {
        clearAudio();
      } else if (msg.type === "end") {
        setTimeout(() => cleanup(), 1200);
      } else if (msg.type === "error") {
        setError(msg.message || "Anruf fehlgeschlagen");
        cleanup();
      }
    };
    ws.onerror = () => {
      setError("Sprachverbindung fehlgeschlagen");
      cleanup();
    };
    ws.onclose = () => {
      if (r.current.ws === ws) cleanup();
    };
    s.node.port.onmessage = (e) => {
      if (!s.ws || s.ws.readyState !== 1) return;
      s.ws.send(s.muted ? new ArrayBuffer(e.data.byteLength) : e.data);
    };
  }, [anrufenBrowser, cleanup, clearAudio, play]);

  const auflegen = useCallback(() => {
    cleanup();
  }, [cleanup]);

  const toggleMute = useCallback(() => {
    const s = r.current;
    s.muted = !s.muted;
    setMuted(s.muted);
    if (s.muted && s.rec) {
      try { s.rec.abort(); } catch { /* egal */ }
    }
  }, []);

  return { status, modus, muted, talking, elapsed, callId, error, anrufen, auflegen, toggleMute };
}

function sagbar(text) {
  return typeof text === "string" && text.trim().length > 0;
}
