import { useEffect, useMemo, useState } from "react";
import { ArbioProvider, useArbio } from "./daten/store.jsx";
import { SpracheKontext, uebersetzer } from "./i18n.js";
import { alleTickets, ENDGUELTIG, freigabenAus } from "./daten/normalisieren.js";
import { zeitpunkt } from "./format.js";
import { ArbioWordmark } from "./komponenten/ArbioLogo.jsx";
import Live from "./ansichten/Live.jsx";
import Rollen from "./ansichten/Rollen.jsx";
import Buecher from "./ansichten/Buecher.jsx";
import Waechter from "./ansichten/Waechter.jsx";
import DemoSteuerung from "./ansichten/DemoSteuerung.jsx";

const SEITEN = ["live", "rollen", "buecher", "waechter"];

function seiteAusHash() {
  const h = (window.location.hash || "").replace(/^#\/?/, "").split("/")[0];
  return SEITEN.includes(h) ? h : "live";
}

export default function App() {
  const [sprache, setSprache] = useState(() => {
    try { return localStorage.getItem("arbio.sprache") || "de"; } catch { return "de"; }
  });
  const t = useMemo(() => uebersetzer(sprache), [sprache]);
  useEffect(() => {
    document.documentElement.lang = sprache;
    try { localStorage.setItem("arbio.sprache", sprache); } catch { /* egal */ }
  }, [sprache]);
  return (
    <SpracheKontext.Provider value={t}>
      <ArbioProvider>
        <Rahmen sprache={sprache} setSprache={setSprache} />
      </ArbioProvider>
    </SpracheKontext.Provider>
  );
}

function Rahmen({ sprache, setSprache }) {
  const { s, a } = useArbio();
  const t = uebersetzer(sprache);
  const [seite, setSeite] = useState(seiteAusHash);
  const [demoOffen, setDemoOffen] = useState(false);
  useEffect(() => {
    const f = () => setSeite(seiteAusHash());
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  const gehe = (ziel) => {
    const haupt = String(ziel || "live").replace(/^#\/?/, "").split("/")[0];
    window.location.hash = String(ziel || "live").replace(/^#\/?/, "");
    setSeite(SEITEN.includes(haupt) ? haupt : "live");
  };

  // Tasten für die Vorführung: Pfeil rechts oder N = nächster Szenario-Schritt, D = Demo-Fenster, 1–4 = Bildschirme.
  useEffect(() => {
    const taste = (e) => {
      const ziel = e.target;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (ziel && (ziel.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(ziel.tagName))) return;
      if (e.key === "ArrowRight" || e.key === "n" || e.key === "N") {
        const info = a.schritteInfo();
        if (info?.name && info.schritt < info.gesamt) { e.preventDefault(); a.schritt(); }
      } else if (e.key === "d" || e.key === "D") setDemoOffen((x) => !x);
      else if (["1", "2", "3", "4"].includes(e.key)) gehe(SEITEN[Number(e.key) - 1]);
    };
    window.addEventListener("keydown", taste);
    return () => window.removeEventListener("keydown", taste);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a]);

  const freigaben = Object.values(s.vorgaenge).flatMap(freigabenAus).length;
  const offeneTickets = useMemo(() => {
    let n = 0;
    for (const v of Object.values(s.vorgaenge)) {
      for (const { ticket } of alleTickets(v.tickets)) {
        if (!ENDGUELTIG.has(ticket.status)) n += 1;
      }
    }
    return n;
  }, [s.vorgaenge]);
  const verb = s.verbindung === "ok" ? (s.modus || "beispiel") : s.verbindung;
  const sz = s.szenario;
  const szAktiv = sz?.name && sz.gesamt > 0 && sz.schritt < sz.gesamt;

  return (
    <div className="app">
      <header className="kopf">
        <button className="marke" onClick={() => gehe("live")} title="ArbioOS">
          <ArbioWordmark height={18} color="#2a2a2a" />
          <span className="marke-os mono">OS</span>
        </button>
        <nav className="nav">
          {SEITEN.map((p) => (
            <button key={p} className={seite === p ? "an" : ""} onClick={() => gehe(p)}>
              {t(`nav.${p}`)}
              {p === "rollen" && (freigaben > 0 || offeneTickets > 0) && (
                <span className={`zahl ${freigaben > 0 ? "alarm" : ""}`}>
                  {freigaben > 0 ? freigaben : offeneTickets}
                </span>
              )}
            </button>
          ))}
        </nav>
        <div className="kopf-rechts">
          {szAktiv && (
            <button className="knopf klein dunkel sz-weiter" onClick={() => a.schritt()}
              title={t("demo.weiter")}>
              <span className="mono">{sz.schritt}/{sz.gesamt}</span> →
            </button>
          )}
          <span className={`quelle ${s.verbindung}`} title={s.fehlerText || ""}>
            <i />{verb === "ok" ? "" : t(`quelle.${verb === "echt" || verb === "beispiel" || verb === "offline" ? verb : verb}`)}
          </span>
          {s.jetzt && <span className="uhr"><small>{t("uhr")}</small>{zeitpunkt(s.jetzt, sprache)}</span>}
          <div className="umschalter" role="group" aria-label="Sprache">
            <button className={sprache === "de" ? "an" : ""} onClick={() => setSprache("de")}>DE</button>
            <button className={sprache === "en" ? "an" : ""} onClick={() => setSprache("en")}>EN</button>
          </div>
          <button className={`knopf klein ${demoOffen ? "dunkel" : ""}`} onClick={() => setDemoOffen(!demoOffen)}>{t("demo")}</button>
        </div>
      </header>
      <main className="inhalt">
        {s.verbindung === "fehler" && !s.modus ? (
          <div className="leer gross">
            <div className="fehlerkasten" style={{ display: "inline-block" }}>{t("quelle.fehler")}: {s.fehlerText}</div>
            <div style={{ marginTop: 14 }}><button className="knopf" onClick={() => window.location.reload()}>{t("fehler.neu")}</button></div>
          </div>
        ) : s.verbindung === "laedt" && !s.modus ? (
          <div className="leer gross"><span className="lade" /> {t("quelle.laedt")}</div>
        ) : seite === "live" ? <Live gehe={gehe} /> : seite === "rollen" ? <Rollen gehe={gehe} /> : seite === "buecher" ? <Buecher /> : <Waechter gehe={gehe} />}
        {demoOffen && <DemoSteuerung schliessen={() => setDemoOffen(false)} />}
      </main>
      {s.meldung && (
        <div className={`meldung ${s.meldung.art}`} role="status">
          <span>{s.meldung.art === "fehler" ? `${t("fehler.aktion")}: ` : ""}{s.meldung.text}</span>
          <button onClick={a.meldungWeg} aria-label="schließen">×</button>
        </div>
      )}
    </div>
  );
}
