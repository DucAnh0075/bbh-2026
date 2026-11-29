// Demo-Steuerung (INTEGRATION.md §6.7): Uhr vorspulen, Szenario weiterschalten, zurücksetzen. Klein, am Rand.
import { useEffect, useRef, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { useT } from "../i18n.js";
import { ohneCodes, zeitpunkt } from "../format.js";
import "./demo.css";

/** "paket/s05" -> "Paket S05", "dusche" -> "Dusche in drei Akten" */
function szenarioName(n, en) {
  if (!n) return "";
  if (n === "ein_haus_drei_wohnungen") return en ? "One House, Three Flats (Demo)" : "Ein Haus, drei Wohnungen (Demo)";
  if (n === "dusche") return en ? "Shower in three acts" : "Dusche in drei Akten";
  const m = String(n).match(/^paket\/s(\d+)$/i);
  if (m) return `${en ? "Pack" : "Paket"} S${m[1]}`;
  return String(n).replace(/_/g, " ");
}

const LOKAL = {
  de: {
    "demo.plus15": "+15 Min.",
    "demo.plus60": "+1 Std.",
    "demo.plustag": "+1 Tag",
    "demo.stellen": "Stellen",
    "demo.sicher": "Sicher?",
    "demo.modus": "Quelle",
    "demo.schliessen": "Demo-Steuerung schließen",
    "demo.hinweis": "Szenarien laufen in der echten Pipeline über",
    "demo.schritt": "Schritt",
    "demo.naechster": "Als Nächstes",
  },
  en: {
    "demo.plus15": "+15 min",
    "demo.plus60": "+1 h",
    "demo.plustag": "+1 day",
    "demo.stellen": "Set",
    "demo.sicher": "Sure?",
    "demo.modus": "Source",
    "demo.schliessen": "Close demo controls",
    "demo.hinweis": "With the real pipeline, scenarios run via",
    "demo.schritt": "Step",
    "demo.naechster": "Next up",
  },
};

function useText() {
  const t = useT();
  const tt = (k) => {
    const v = t(k);
    return v === k ? LOKAL[t.sprache]?.[k] ?? LOKAL.de[k] ?? k : v;
  };
  tt.sprache = t.sprache;
  return tt;
}

/** "2026-12-03T12:00:00+01:00" -> "2026-12-03T12:00" für <input type="datetime-local">. */
function fuerFeld(iso) {
  const m = String(iso || "").match(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})/);
  return m ? m[1] : "";
}

/** Zeitzone der simulierten Uhr übernehmen, sonst +01:00 (Berlin im Winter). */
function zone(iso) {
  const m = String(iso || "").match(/([+-]\d{2}:\d{2}|Z)$/);
  return m ? m[1] : "+01:00";
}

export default function DemoSteuerung({ schliessen }) {
  const t = useText();
  const { s, a } = useArbio();
  const [feld, setFeld] = useState(() => fuerFeld(s.jetzt));
  const [feldAngefasst, setFeldAngefasst] = useState(false);
  const [sicher, setSicher] = useState(false);
  const [beschaeftigt, setBeschaeftigt] = useState(false);
  const [wahl, setWahl] = useState("ein_haus_drei_wohnungen");
  const sicherTimer = useRef(null);

  // Feld folgt der Uhr, solange niemand darin tippt.
  useEffect(() => {
    if (!feldAngefasst) setFeld(fuerFeld(s.jetzt));
  }, [s.jetzt, feldAngefasst]);

  useEffect(() => {
    const taste = (e) => e.key === "Escape" && schliessen?.();
    window.addEventListener("keydown", taste);
    return () => {
      window.removeEventListener("keydown", taste);
      clearTimeout(sicherTimer.current);
    };
  }, [schliessen]);

  const laufen = async (fn) => {
    setBeschaeftigt(true);
    try {
      await fn();
    } finally {
      setBeschaeftigt(false);
    }
  };

  const vorspulen = (plus_minuten) => laufen(() => a.uhr({ plus_minuten }));
  const stellen = (e) => {
    e.preventDefault();
    if (!feld) return;
    laufen(async () => {
      await a.uhr({ auf: `${feld}:00${zone(s.jetzt)}` });
      setFeldAngefasst(false);
    });
  };
  const zuruecksetzen = () => {
    if (!sicher) {
      setSicher(true);
      clearTimeout(sicherTimer.current);
      sicherTimer.current = setTimeout(() => setSicher(false), 3000);
      return;
    }
    clearTimeout(sicherTimer.current);
    setSicher(false);
    laufen(() => a.zuruecksetzen());
  };

  // Szenario-Stand aus dem Zustand (rendert nach jedem Schritt neu); Rückfall auf die alte Abfrage.
  const info = s.szenario !== undefined ? s.szenario : a.schritteInfo?.();
  const gesamt = Number(info?.gesamt) || 0;
  const schritt = Math.min(Number(info?.schritt) || 0, gesamt || Infinity);
  const fertig = info && gesamt > 0 && schritt >= gesamt;
  const naechster = typeof info?.naechster === "string" ? info.naechster : info?.naechster?.text;
  const modus = s.modus || (s.verbindung === "fehler" ? "fehler" : "laedt");

  return (
    <aside className="karte demo" aria-label={t("demo")}>
      <div className="demo-kopf">
        <span className="titel">{t("demo")}</span>
        <span className={`demo-modus ${modus}`}><i />{t(`quelle.${modus}`)}</span>
        <button className="demo-zu" onClick={schliessen} aria-label={t("demo.schliessen")} title={t("demo.schliessen")}>×</button>
      </div>

      <div className="demo-abschnitt">
        <small className="demo-etikett">{t("uhr")}</small>
        <div className="mono demo-uhr">{s.jetzt ? zeitpunkt(s.jetzt, t.sprache) : "–"}</div>
        <div className="demo-knoepfe">
          <button className="knopf klein" disabled={beschaeftigt} onClick={() => vorspulen(15)}>{t("demo.plus15")}</button>
          <button className="knopf klein" disabled={beschaeftigt} onClick={() => vorspulen(60)}>{t("demo.plus60")}</button>
          <button className="knopf klein" disabled={beschaeftigt} onClick={() => vorspulen(1440)}>{t("demo.plustag")}</button>
        </div>
        <form className="demo-stellen" onSubmit={stellen}>
          <label className="demo-etikett" htmlFor="demo-auf">{t("demo.auf")}</label>
          <div className="zeile">
            <input id="demo-auf" className="feld mono wachsen" type="datetime-local" value={feld}
              onChange={(e) => { setFeld(e.target.value); setFeldAngefasst(true); }} />
            <button className="knopf klein" type="submit" disabled={beschaeftigt || !feld}>{t("demo.stellen")}</button>
          </div>
        </form>
      </div>

      <div className="demo-abschnitt">
        <small className="demo-etikett">{!info?.name ? (t.sprache === "en" ? "Scenario" : "Szenario")
          : ["dusche", "Dusche in drei Akten"].includes(info.name) ? t("demo.szenario")
            : `${t.sprache === "en" ? "Scenario" : "Szenario"}: ${szenarioName(info.name, t.sprache === "en")}`}</small>
        {info && !info.name && info.verfuegbar?.length ? (
          <>
            <div className="leise klein">{t.sprache === "en" ? "Load a scenario of the real pipeline:" : "Szenario der echten Pipeline laden:"}</div>
            <div className="zeile" style={{ marginTop: 6 }}>
              <select className="feld wachsen" value={wahl} onChange={(e) => setWahl(e.target.value)}>
                {info.verfuegbar.map((n) => <option key={n} value={n}>{szenarioName(n, t.sprache === "en")}</option>)}
              </select>
              <button className="knopf dunkel" disabled={beschaeftigt} onClick={() => laufen(() => a.szenarioLaden(wahl || info.verfuegbar[0]))}>
                {t.sprache === "en" ? "Start" : "Starten"}
              </button>
            </div>
          </>
        ) : info ? (
          <>
            <div className="zeile demo-fortschritt">
              <span className="mono">{schritt}/{gesamt || "?"}</span>
              <div className="demo-balken wachsen"><i style={{ width: `${gesamt ? (schritt / gesamt) * 100 : 0}%` }} /></div>
            </div>
            {fertig ? (
              <div className="leise klein">{t("demo.fertig")}</div>
            ) : (
              naechster && <div className="demo-naechster"><span className="leise">{t("demo.naechster")}: </span>{ohneCodes(naechster)}</div>
            )}
            <button className="knopf dunkel demo-breit" disabled={beschaeftigt || fertig} onClick={() => laufen(() => a.schritt())}>
              {t("demo.weiter")}
            </button>
            <div className="leise klein demo-tasten">{t.sprache === "en" ? "Keys: → next step · D demo panel · 1–5 screens" : "Tasten: → nächster Schritt · D Demo-Fenster · 1–5 Bildschirme"}</div>
            {info.verfuegbar?.length > 1 && (
              <div className="zeile" style={{ marginTop: 8 }}>
                <select className="feld wachsen" value={wahl} onChange={(e) => setWahl(e.target.value)} aria-label="Szenario">
                  {info.verfuegbar.map((n) => <option key={n} value={n}>{szenarioName(n, t.sprache === "en")}</option>)}
                </select>
                <button className="knopf klein" disabled={beschaeftigt} onClick={() => laufen(() => a.szenarioLaden(wahl))}>
                  {t.sprache === "en" ? "Load" : "Laden"}
                </button>
              </div>
            )}
            {schritt > 0 && (
              <button className="knopf klein demo-vonvorn" disabled={beschaeftigt} onClick={() => laufen(() => a.szenarioLaden(info.name))}>
                {t.sprache === "en" ? "Restart scenario" : "Szenario von vorn"}
              </button>
            )}
          </>
        ) : (
          <div className="leise klein">
            {t("demo.hinweis")} <code className="mono">python -m pipeline szenario dusche</code>
          </div>
        )}
      </div>

      {s.modus === "echt" && (
        <div className="demo-abschnitt">
          <small className="demo-etikett">{t.sprache === "en" ? "Watchers" : "Wächter"}</small>
          <div className="leise klein">{t.sprache === "en"
            ? "Reset with look-back: the pipeline reads the past and finds today's problems before any guest writes."
            : "Zurücksetzen mit Vorlauf: Die Pipeline liest die Vergangenheit und findet die Probleme des Tages, bevor ein Gast schreibt."}</div>
          <button className="knopf klein demo-vorlauf" disabled={beschaeftigt}
            onClick={() => laufen(async () => { await a.zuruecksetzen(true); window.location.hash = "waechter"; })}>
            {t.sprache === "en" ? "Run look-back, show watchers" : "Vorlauf starten, Wächter zeigen"}
          </button>
        </div>
      )}

      <div className="demo-abschnitt demo-fussleiste">
        <a className="knopf klein" href="/phone" target="_blank" rel="noreferrer">{t("demo.anruf")} ↗</a>
        <button className={`knopf klein ${sicher ? "rot" : ""}`} disabled={beschaeftigt} onClick={zuruecksetzen}>
          {sicher ? t("demo.sicher") : t("demo.zuruecksetzen")}
        </button>
      </div>
    </aside>
  );
}
