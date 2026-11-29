// Verbindung zum Voice-Server: /api/pipeline/* (Vertrag INTEGRATION.md §5) und /api/events/stream (Gespräch).
// Jede Quelle hat dieselbe Form, damit die Oberfläche nicht wissen muss, ob echt, Beispiel oder offline.

/** Basis-Adresse: gleiche Herkunft (ausgeliefert unter /dashboard) oder ?api=http://host:7860 */
export function basis() {
  try {
    const p = new URLSearchParams(window.location.search).get("api");
    return p ? p.replace(/\/$/, "") : "";
  } catch {
    return "";
  }
}

export class ApiFehler extends Error {
  constructor(text, status) {
    super(text);
    this.status = status;
  }
}

async function holen(pfad, optionen = {}) {
  let antwort;
  try {
    antwort = await fetch(basis() + pfad, {
      ...optionen,
      headers: { "Content-Type": "application/json", ...(optionen.headers || {}) },
    });
  } catch (e) {
    throw new ApiFehler(`Server nicht erreichbar (${e.message})`, 0);
  }
  let daten = null;
  const text = await antwort.text();
  try {
    daten = text ? JSON.parse(text) : null;
  } catch {
    daten = null;
  }
  if (!antwort.ok) throw new ApiFehler(daten?.fehler || daten?.detail || `HTTP ${antwort.status}`, antwort.status);
  return daten;
}

const P = "/api/pipeline";
const senden = (pfad, body) => holen(P + pfad, { method: "POST", body: JSON.stringify(body || {}) });

/** Quelle gegen den Voice-Server. */
export function apiQuelle() {
  return {
    art: "api",
    status: () => holen(P),
    vorgaenge: () => holen(`${P}/vorgaenge`),
    vorgang: (id) => holen(`${P}/vorgang/${encodeURIComponent(id)}`),
    abteilung: (name) => holen(`${P}/abteilung/${encodeURIComponent(name)}`),
    gast: (rid) => holen(`${P}/gast/${encodeURIComponent(rid)}`),
    finanzen: () => holen(`${P}/finanzen`),
    lager: () => holen(`${P}/lager`),
    waechter: () => holen(`${P}/waechter`),
    protokoll: (seit = 0) => holen(`${P}/protokoll?seit=${seit}`),
    /** Reiter „Wohnungen“: Lexikon je Wohnung, Personen, Postfach, Situationen. 404 ohne Datenpaket. */
    welt: () => holen(`${P}/welt`),
    signal: (body) => senden("/signal", body),
    ticket: (aktion, body) => senden(`/ticket/${aktion}`, body),
    fakt: (body) => senden("/fakt", body),
    uhr: (body) => senden("/uhr", body),
    // immer ausdrücklich: ohne das Feld nähme der Server seinen Standard (PIPELINE_VORLAUF=an) und alles käme wieder
    zuruecksetzen: (mitVorlauf = false) => senden("/zuruecksetzen", { vorlauf: Boolean(mitVorlauf) }),
    /** Szenario (Bedarf an Session 2, OFFEN.md): GET /szenario -> {name, schritt, gesamt, naechster}; 404 = gibt es nicht. */
    szenario: () => holen(`${P}/szenario`).catch(() => null),
    schritt: (name = "dusche", neu = false) => senden("/szenario", { name, schritt: true, ...(neu ? { neu: true } : {}) }),
    /** Szenario laden, ohne einen Schritt zu spielen (Uhr auf Start, Vorgänge leer). */
    szenarioLaden: (name = "dusche") => senden("/szenario", { name, neu: true }),
    /** Pipeline-Ereignisse; cb({art, vorgang_id, ...}). Gibt eine Abmelde-Funktion zurück. */
    abonnieren(cb, beiStatus) {
      return sseAbo(`${P}/strom`, ["vorgang", "ticket", "protokoll", "freigabe", "uhr", "message"], cb, beiStatus);
    },
  };
}

/** Gespräch live aus dem Voice-Agent (call_started, transcript_line, transcript, reset). */
export function gespraechAbonnieren(cb, beiStatus) {
  return sseAbo("/api/events/stream", ["call_started", "transcript_line", "transcript", "reset"], cb, beiStatus);
}

/** Demo zurücksetzen auf der Voice-Seite (Fälle, Ereignisse, Mitschriften). */
export function gespraechZuruecksetzen() {
  return holen("/api/demo/reset", { method: "POST", body: "{}" }).catch(() => null);
}

/** Demo-Gäste und Bereit-Status für das eingebaute Web-Telefon und den Live-KI-Chat. */
/** Kalender (Termine des Tages + Woche) und Zuständige aus Datenpaket und Pipeline. */
export function opsKalender(tag) {
  return holen(`/api/ops/kalender${tag ? `?tag=${encodeURIComponent(tag)}` : ""}`);
}

export function opsZustaendige() {
  return holen("/api/ops/zustaendige");
}

export function telefonGaeste() {
  return holen("/api/phone/guests").catch(() => null);
}

/** Live-KI-Chat (Nam / Gemini + Tools + Pipeline-Brücke) direkt aus dem Dashboard. */
export function chatStarten(body = {}) {
  return holen("/api/chat/start", { method: "POST", body: JSON.stringify(body) });
}

export function chatSenden(body) {
  return holen("/api/chat/send", { method: "POST", body: JSON.stringify(body) });
}

/** „Neuen Fall starten“: der nächste unbekannte Anrufer/Schreiber ist ein neuer Mensch ohne Vorgeschichte. */
export function chatNeu() {
  return holen("/api/chat/neu", { method: "POST", body: "{}" }).catch(() => null);
}

export function chatBeenden(call_id) {
  return holen("/api/chat/end", { method: "POST", body: JSON.stringify({ call_id }) }).catch(() => null);
}

function sseAbo(pfad, arten, cb, beiStatus) {
  if (typeof EventSource === "undefined") return () => {};
  let es = null;
  let zu = false;
  let warte = null;
  const auf = () => {
    if (zu) return;
    es = new EventSource(basis() + pfad);
    es.onopen = () => beiStatus?.("ok");
    es.onerror = () => {
      beiStatus?.("fehler");
      // EventSource verbindet sich selbst neu; bei endgültigem Abbruch nach 3 s neu anlegen.
      if (es.readyState === 2 && !zu) {
        clearTimeout(warte);
        warte = setTimeout(auf, 3000);
      }
    };
    for (const art of arten) {
      es.addEventListener(art, (e) => {
        try {
          const daten = JSON.parse(e.data);
          cb({ ...daten, art: daten.art || daten.type || art });
        } catch {
          /* kaputte Zeile überspringen */
        }
      });
    }
  };
  auf();
  return () => {
    zu = true;
    clearTimeout(warte);
    es?.close();
  };
}
