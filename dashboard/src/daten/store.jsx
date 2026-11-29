// Ein Zustand für die ganze Oberfläche. Lädt Liste und Vorgänge, hört auf /strom und das Gespräch,
// merkt sich Änderungen für die Animation (neu, geändert, zurückgezogen) und führt Klicks aus.
import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef } from "react";
import { apiQuelle, gespraechAbonnieren, gespraechZuruecksetzen } from "./api.js";
import { diffVorgang, protokollLesen } from "./normalisieren.js";

const ArbioKontext = createContext(null);
export const useArbio = () => useContext(ArbioKontext);

const HALTEZEIT_MS = 4500; // so lange bleibt eine Änderung hervorgehoben

const START = {
  modus: null, // "echt" | "beispiel" | "offline"
  verbindung: "laedt", // "laedt" | "ok" | "fehler"
  fehlerText: "",
  jetzt: null,
  liste: [],
  vorgaenge: {}, // id -> Vorgang (Form vorgang.json)
  laedt: {}, // id -> true
  auswahl: null,
  folgen: true, // Auswahl folgt dem zuletzt geänderten Vorgang
  aenderungen: {}, // vid -> {tid: {art, bis}}
  wegWechsel: {}, // vid -> bis
  protokoll: [],
  anrufe: {}, // call_id -> {call, zeilen: [{rolle, text, zeit, seq}], aktiv}
  anrufReihe: [], // call_ids, neueste zuletzt
  meldung: null, // {art: "fehler"|"ok", text}
  version: 0, // zählt jede Datenänderung (Rollen-Sichten laden danach neu)
  szenario: null, // {name, schritt, gesamt, naechster} wenn die Quelle Szenarien abspielen kann
};

function reducer(s, a) {
  switch (a.t) {
    case "modus":
      return { ...s, modus: a.modus, jetzt: a.jetzt ?? s.jetzt };
    case "verbindung":
      return { ...s, verbindung: a.wert, fehlerText: a.text ?? s.fehlerText };
    case "jetzt":
      return { ...s, jetzt: a.jetzt };
    case "liste": {
      // Vorgänge, die es nicht mehr gibt (Zurücksetzen, neues Szenario), fallen heraus.
      const ids = new Set(a.liste.map((v) => v.id));
      const vorgaenge = Object.fromEntries(Object.entries(s.vorgaenge).filter(([id]) => ids.has(Number(id)) || ids.has(id)));
      const fg = (v) => (Array.isArray(v.freigaben_offen) ? v.freigaben_offen.length : Number(v.freigaben_offen || 0));
      const beste = () => {
        const offen = a.liste.filter((v) => v.status !== "erledigt");
        return (
          offen.find((v) => fg(v) > 0 && v.dringlichkeit?.reparatur === "dringend")
          || offen.find((v) => fg(v) > 0)
          || offen.find((v) => v.fallart !== "hinweis")
          || a.liste[0]
        )?.id ?? null;
      };
      const auswahl = s.auswahl != null && ids.has(s.auswahl) ? s.auswahl : beste();
      return { ...s, liste: a.liste, vorgaenge, auswahl, version: s.version + 1 };
    }
    case "laedt":
      return { ...s, laedt: { ...s.laedt, [a.id]: a.wert } };
    case "vorgang": {
      const alt = s.vorgaenge[a.v.id];
      const jetzt = Date.now();
      const aenderungen = { ...s.aenderungen };
      const wegWechsel = { ...s.wegWechsel };
      if (alt) {
        const d = diffVorgang(alt, a.v);
        const eintraege = Object.entries(d.tickets);
        if (eintraege.length) {
          const bisher = { ...(aenderungen[a.v.id] || {}) };
          for (const [tid, art] of eintraege) bisher[tid] = { art, bis: jetzt + HALTEZEIT_MS };
          aenderungen[a.v.id] = bisher;
        }
        if (d.weg) wegWechsel[a.v.id] = jetzt + HALTEZEIT_MS;
      }
      const auswahl = s.folgen && a.wichtig ? a.v.id : s.auswahl ?? a.v.id;
      return {
        ...s, vorgaenge: { ...s.vorgaenge, [a.v.id]: a.v }, laedt: { ...s.laedt, [a.v.id]: false },
        aenderungen, wegWechsel, auswahl, version: s.version + 1,
      };
    }
    case "aufraeumen": {
      const jetzt = Date.now();
      const aenderungen = {};
      for (const [vid, m] of Object.entries(s.aenderungen)) {
        const rest = Object.fromEntries(Object.entries(m).filter(([, x]) => x.bis > jetzt));
        if (Object.keys(rest).length) aenderungen[vid] = rest;
      }
      const wegWechsel = Object.fromEntries(Object.entries(s.wegWechsel).filter(([, bis]) => bis > jetzt));
      return { ...s, aenderungen, wegWechsel };
    }
    case "waehlen":
      return { ...s, auswahl: a.id, folgen: a.folgen ?? false };
    case "folgen":
      return { ...s, folgen: a.wert };
    case "protokoll":
      return { ...s, protokoll: a.zeilen };
    case "meldung":
      return { ...s, meldung: a.m };
    case "szenario":
      return { ...s, szenario: a.info };
    case "reset":
      return { ...START, modus: s.modus, verbindung: s.verbindung, jetzt: a.jetzt ?? s.jetzt, anrufe: s.anrufe, anrufReihe: s.anrufReihe, version: s.version + 1 };
    case "gespraechReset":
      return { ...s, anrufe: {}, anrufReihe: [] };
    case "anruf": {
      const id = a.call?.call_id;
      if (!id) return s;
      const alt = s.anrufe[id] || { call: a.call, zeilen: [], aktiv: true };
      const anrufe = { ...s.anrufe, [id]: { ...alt, call: { ...alt.call, ...a.call }, aktiv: a.aktiv ?? alt.aktiv } };
      const anrufReihe = s.anrufReihe.includes(id) ? s.anrufReihe : [...s.anrufReihe, id];
      return { ...s, anrufe, anrufReihe };
    }
    case "zeile": {
      const id = a.callId;
      const alt = s.anrufe[id] || { call: a.call || { call_id: id }, zeilen: [], aktiv: true };
      if (a.seq != null && alt.zeilen.some((z) => z.seq === a.seq)) return s; // nach Neuverbindung doppelt
      const anrufe = { ...s.anrufe, [id]: { ...alt, call: { ...alt.call, ...(a.call || {}) }, zeilen: [...alt.zeilen, a.zeile] } };
      const anrufReihe = s.anrufReihe.includes(id) ? s.anrufReihe : [...s.anrufReihe, id];
      return { ...s, anrufe, anrufReihe };
    }
    default:
      return s;
  }
}

/** Wählt die Datenquelle: ?quelle=beispiel|offline erzwingt; sonst API, und offline, wenn keine API antwortet. */
async function quelleWaehlen() {
  const wunsch = new URLSearchParams(window.location.search).get("quelle");
  if (wunsch === "offline") return await offlineQuelle();
  const api = apiQuelle();
  try {
    const st = await api.status();
    return { quelle: api, modus: st?.modus === "echt" ? "echt" : "beispiel", jetzt: st?.jetzt || null };
  } catch (e) {
    if (e.status === 404 || e.status === 0 || wunsch === "beispiel") return await offlineQuelle();
    throw e;
  }
}

async function offlineQuelle() {
  const { offlineQuelle: bauen } = await import("./offline.js");
  const q = bauen();
  const st = await q.status();
  return { quelle: q, modus: "offline", jetzt: st?.jetzt || null };
}

export function ArbioProvider({ children }) {
  const [s, d] = useReducer(reducer, START);
  const quelleRef = useRef(null);
  const stateRef = useRef(s);
  stateRef.current = s;
  const ladeZeit = useRef({});

  const ladeVorgang = useCallback(async (id, wichtig = false) => {
    const q = quelleRef.current;
    if (!q || id == null) return;
    d({ t: "laedt", id, wert: !stateRef.current.vorgaenge[id] });
    try {
      const v = await q.vorgang(id);
      if (v && v.id != null) d({ t: "vorgang", v, wichtig });
    } catch (e) {
      d({ t: "laedt", id, wert: false });
      if (e.status !== 404) d({ t: "meldung", m: { art: "fehler", text: e.message } });
    }
  }, []);

  const ladeListe = useCallback(async () => {
    const q = quelleRef.current;
    if (!q) return [];
    const liste = await q.vorgaenge();
    d({ t: "liste", liste: liste || [] });
    return liste || [];
  }, []);

  const ladeProtokoll = useCallback(async () => {
    const q = quelleRef.current;
    if (!q) return;
    try {
      d({ t: "protokoll", zeilen: protokollLesen(await q.protokoll(0)) });
    } catch {
      /* Protokoll ist Beiwerk */
    }
  }, []);

  const ladeUhr = useCallback(async () => {
    const q = quelleRef.current;
    try {
      const st = await q?.status();
      if (st?.jetzt) d({ t: "jetzt", jetzt: st.jetzt });
    } catch {
      /* egal */
    }
    try {
      const info = q?.schritteInfo ? q.schritteInfo() : q?.szenario ? await q.szenario() : null;
      d({ t: "szenario", info: info && (info.gesamt || info.verfuegbar?.length) ? info : null });
    } catch {
      d({ t: "szenario", info: null });
    }
  }, []);

  const allesLaden = useCallback(async () => {
    const liste = await ladeListe();
    await Promise.all(liste.map((v) => ladeVorgang(v.id)));
    await ladeProtokoll();
    await ladeUhr();
  }, [ladeListe, ladeVorgang, ladeProtokoll, ladeUhr]);

  // Gebündeltes Nachladen nach Ereignissen: je Vorgang höchstens alle 150 ms.
  const offen = useRef({ ids: new Set(), liste: false, protokoll: false, uhr: false, timer: null, wichtig: new Set() });
  const nachladen = useCallback((was) => {
    const o = offen.current;
    if (was.vorgang_id != null) {
      o.ids.add(was.vorgang_id);
      if (was.wichtig) o.wichtig.add(was.vorgang_id);
    }
    if (was.liste) o.liste = true;
    if (was.protokoll) o.protokoll = true;
    if (was.uhr) o.uhr = true;
    if (o.timer) return;
    o.timer = setTimeout(async () => {
      const ids = [...o.ids], wichtig = new Set(o.wichtig), liste = o.liste, prot = o.protokoll, uhr = o.uhr;
      Object.assign(o, { ids: new Set(), wichtig: new Set(), liste: false, protokoll: false, uhr: false, timer: null });
      try {
        if (liste || ids.some((id) => !stateRef.current.liste.some((v) => v.id === id))) await ladeListe();
        await Promise.all(ids.map((id) => ladeVorgang(id, wichtig.has(id))));
        if (prot) await ladeProtokoll();
        if (uhr) await ladeUhr();
      } catch (e) {
        d({ t: "meldung", m: { art: "fehler", text: e.message } });
      }
    }, 150);
  }, [ladeListe, ladeVorgang, ladeProtokoll, ladeUhr]);

  // Start: Quelle wählen, alles laden, Ströme abonnieren.
  useEffect(() => {
    let ab1 = () => {}, ab2 = () => {}, poll = null, aus = false;
    (async () => {
      try {
        const { quelle, modus, jetzt } = await quelleWaehlen();
        if (aus) return;
        quelleRef.current = quelle;
        d({ t: "modus", modus, jetzt });
        await allesLaden();
        d({ t: "verbindung", wert: "ok" });
        ab1 = quelle.abonnieren((e) => {
          if (e.art === "reset") return nachladen({ liste: true, protokoll: true, uhr: true });
          nachladen({ vorgang_id: e.vorgang_id ?? null, wichtig: e.art !== "protokoll", liste: e.art === "vorgang" || e.art === "freigabe",
            protokoll: true, uhr: e.art === "uhr" });
        }, (st) => d({ t: "verbindung", wert: st === "ok" ? "ok" : "fehler", text: st === "ok" ? "" : "Strom unterbrochen, verbinde neu …" }));
        if (quelle.art === "api") {
          ab2 = gespraechAbonnieren(gespraechEreignis);
          // Sicherheitsnetz, falls ein Ereignis verloren geht: alle 8 s Liste und offener Vorgang.
          poll = setInterval(() => {
            nachladen({ liste: true, vorgang_id: stateRef.current.auswahl, protokoll: true, uhr: true });
          }, 8000);
        }
      } catch (e) {
        d({ t: "verbindung", wert: "fehler", text: e.message });
      }
    })();
    const aufr = setInterval(() => d({ t: "aufraeumen" }), 700);
    return () => {
      aus = true;
      ab1();
      ab2();
      clearInterval(poll);
      clearInterval(aufr);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function gespraechEreignis(e) {
    const call = e.call || null;
    if (e.art === "reset") return d({ t: "gespraechReset" });
    if (e.art === "call_started" && call) return d({ t: "anruf", call, aktiv: true });
    if (e.art === "transcript" && call) return d({ t: "anruf", call, aktiv: false });
    if (e.art === "transcript_line") {
      const rolle = e.role || "agent";
      return d({ t: "zeile", callId: e.call_id || call?.call_id, call, seq: e.seq,
        zeile: { rolle, text: e.text || "", zeit: e.at || "", seq: e.seq } });
    }
  }

  // Der Vorgang des laufenden Anrufs wird ausgewählt, sobald er existiert (gleiche Reservierung, neuester Fall zuerst).
  useEffect(() => {
    const id = s.anrufReihe[s.anrufReihe.length - 1];
    const call = id && s.anrufe[id]?.call;
    if (!call?.reservation_id || !s.folgen) return;
    const passend = s.liste.filter((v) => v.gast?.reservierung_id === call.reservation_id);
    if (!passend.length) return;
    const treffer = (
      [...passend].reverse().find((v) => s.aenderungen[v.id] && Object.keys(s.aenderungen[v.id]).length > 0)
      || [...passend].reverse().find((v) => v.fallart !== "hinweis")
      || passend[passend.length - 1]
    );
    if (treffer && treffer.id !== s.auswahl) d({ t: "waehlen", id: treffer.id, folgen: true });
  }, [s.anrufReihe, s.anrufe, s.liste, s.folgen, s.auswahl, s.aenderungen]);

  const melden = useCallback((art, text) => {
    d({ t: "meldung", m: { art, text, zeit: Date.now() } });
  }, []);

  /** Führt eine Änderung aus, zeigt Fehler, lädt danach nach (die Ereignisse tun es ohnehin). */
  const ausfuehren = useCallback(async (fn, vid) => {
    const q = quelleRef.current;
    if (!q) return null;
    try {
      const r = await fn(q);
      nachladen({ vorgang_id: vid ?? null, liste: true, protokoll: true, uhr: true, wichtig: vid != null });
      return r;
    } catch (e) {
      melden("fehler", e.message);
      return null;
    }
  }, [nachladen, melden]);

  const aktionen = useMemo(() => ({
    waehlen: (id) => d({ t: "waehlen", id, folgen: false }),
    folgen: (wert) => d({ t: "folgen", wert }),
    meldungWeg: () => d({ t: "meldung", m: null }),
    ticket: (aktion, id, extra = {}, vid) =>
      ausfuehren((q) => q.ticket(aktion, { id, absender: "Leitstand", ...extra }), vid ?? vorgangVonTicket(id)),
    fakt: (body) => ausfuehren((q) => q.fakt(body), body.vorgang_id),
    signal: (body) => ausfuehren((q) => q.signal(body), body.vorgang_id),
    uhr: (body) => ausfuehren(async (q) => {
      const r = await q.uhr(body);
      if (r?.jetzt) d({ t: "jetzt", jetzt: r.jetzt });
      return r;
    }),
    /** mitVorlauf: Pipeline liest die Vergangenheit ein, die Wächter finden die Probleme des Tages. */
    zuruecksetzen: (mitVorlauf = false) => ausfuehren(async (q) => {
      const r = await q.zuruecksetzen(mitVorlauf);
      if (q.art === "api") await gespraechZuruecksetzen();
      d({ t: "reset", jetzt: r?.jetzt });
      await allesLaden();
      return r;
    }),
    /** Offline-Szenario: nächster Schritt (nur in der Offline-Demo vorhanden). */
    /** Szenario von vorn laden (ohne Schritt). Offline: zurücksetzen. */
    szenarioLaden: (name) => ausfuehren(async (q) => {
      const info = stateRef.current.szenario;
      const wahl = name || info?.name || (info?.verfuegbar?.includes("ein_haus_drei_wohnungen") ? "ein_haus_drei_wohnungen" : info?.verfuegbar?.includes("dusche") ? "dusche" : info?.verfuegbar?.[0]) || "ein_haus_drei_wohnungen";
      const r = q.szenarioLaden ? await q.szenarioLaden(wahl) : await q.zuruecksetzen();
      d({ t: "reset", jetzt: r?.jetzt });
      await allesLaden();
      return r;
    }),
    /** Nächster Szenario-Schritt. Ohne geladenes Szenario (oder neu=true) startet `name` von vorn. */
    schritt: (name, neu = false) => ausfuehren(async (q) => {
      if (!q.schritt) return null;
      const info = stateRef.current.szenario;
      const frisch = neu || !info?.name;
      const wahl = name || info?.name || (info?.verfuegbar?.includes("ein_haus_drei_wohnungen") ? "ein_haus_drei_wohnungen" : info?.verfuegbar?.includes("dusche") ? "dusche" : info?.verfuegbar?.[0]) || "ein_haus_drei_wohnungen";
      if (frisch && q.art === "offline") await q.zuruecksetzen();
      const r = await q.schritt(wahl, frisch && q.art !== "offline");
      if (frisch) {
        d({ t: "reset", jetzt: r?.jetzt });
        await allesLaden();
      } else {
        await allesLaden();
      }
      if (r?.fokus_vorgang_id != null) {
        d({ t: "waehlen", id: r.fokus_vorgang_id, folgen: true });
      }
      return r;
    }),
    /** Stand des Szenarios: synchron aus dem Zustand (offline und API gleich). */
    schritteInfo: () => stateRef.current.szenario,
    quelle: () => quelleRef.current,
    neuLaden: () => allesLaden(),
    melden,
  }), [ausfuehren, allesLaden, melden]);

  return <ArbioKontext.Provider value={{ s, a: aktionen }}>{children}</ArbioKontext.Provider>;
}

/** "V12/handwerker/auftrag#1" -> 12 */
export function vorgangVonTicket(id) {
  const m = String(id || "").match(/^V(\d+)\//);
  return m ? Number(m[1]) : null;
}
