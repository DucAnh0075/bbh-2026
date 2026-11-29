import { useEffect, useMemo, useState } from "react";
import { ArbioProvider, useArbio } from "./daten/store.jsx";
import { SpracheKontext, uebersetzer } from "./i18n.js";
import { freigabenAus } from "./daten/normalisieren.js";
import { zeitpunkt } from "./format.js";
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
  const gehe = (p) => { window.location.hash = p; setSeite(p); };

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
  const verb = s.verbindung === "ok" ? (s.modus || "beispiel") : s.verbindung;

  return (
    <div className="app">
      <header className="kopf">
        <div className="marke"><span className="marke-punkt" />ArbioOS</div>
        <nav className="nav">
          {SEITEN.map((p) => (
            <button key={p} className={seite === p ? "an" : ""} onClick={() => gehe(p)}>
              {t(`nav.${p}`)}
              {p === "rollen" && freigaben > 0 && <span className="zahl">{freigaben}</span>}
            </button>
          ))}
        </nav>
        <div className="kopf-rechts">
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
        ) : seite === "live" ? <Live /> : seite === "rollen" ? <Rollen gehe={gehe} /> : seite === "buecher" ? <Buecher /> : <Waechter gehe={gehe} />}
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
