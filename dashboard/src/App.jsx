import { useCallback, useEffect, useMemo, useState } from "react";
import { ArbioProvider, useArbio } from "./daten/store.jsx";
import { SpracheKontext, uebersetzer } from "./i18n.js";
import { alleTickets, ENDGUELTIG, freigabenAus } from "./daten/normalisieren.js";
import { zeitpunkt } from "./format.js";
import { ArbioWordmark } from "./komponenten/ArbioLogo.jsx";
import Live from "./ansichten/Live.jsx";
import Rollen, { ABTEILUNG_GRUPPEN, ROLLEN } from "./ansichten/Rollen.jsx";
import Buecher from "./ansichten/Buecher.jsx";
import Waechter from "./ansichten/Waechter.jsx";
import Wohnungen from "./ansichten/Wohnungen.jsx";
import DemoSteuerung from "./ansichten/DemoSteuerung.jsx";

const SEITEN = ["live", "rollen", "buecher", "waechter", "wohnungen"];
const ABTEILUNGEN = [
  "objektbetreuung",
  "gaestekommunikation",
  "gaesteservice",
  "zentrale_planung",
  "handwerker",
  "reinigung",
  "lager",
  "finanzen",
];

function hashTeile() {
  const teile = (window.location.hash || "").replace(/^#\/?/, "").split("/");
  const seite = SEITEN.includes(teile[0]) ? teile[0] : "live";
  const rolle = teile[0] === "rollen" && ROLLEN.includes(teile[1]) ? teile[1] : null;
  return { seite, rolle };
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
  const en = sprache === "en";
  const [seite, setSeite] = useState(() => hashTeile().seite);
  const [perspektive, setPerspektiveState] = useState(() => hashTeile().rolle || "leitstand");
  const [demoOffen, setDemoOffen] = useState(false);

  useEffect(() => {
    const f = () => {
      const { seite: st, rolle } = hashTeile();
      setSeite(st);
      if (rolle) setPerspektiveState(rolle);
      else if (st !== "rollen") setPerspektiveState("leitstand");
    };
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);

  const gehe = useCallback((ziel) => {
    const sauber = String(ziel || "live").replace(/^#\/?/, "");
    const [haupt, unter] = sauber.split("/");
    window.location.hash = sauber;
    setSeite(SEITEN.includes(haupt) ? haupt : "live");
    if (haupt === "rollen" && unter && ROLLEN.includes(unter)) {
      setPerspektiveState(unter);
    } else if (haupt !== "rollen") {
      setPerspektiveState("leitstand");
    }
  }, []);

  // Globaler „Perspektive / Spielen als“-Umschalter (wie PerspectiveSwitch in mission-control).
  const waehlePerspektive = useCallback((wert) => {
    const p = ROLLEN.includes(wert) ? wert : "leitstand";
    setPerspektiveState(p);
    if (p === "leitstand") {
      window.location.hash = "live";
      setSeite("live");
    } else {
      window.location.hash = `rollen/${p}`;
      setSeite("rollen");
    }
  }, []);

  // Tasten für die Vorführung: Pfeil rechts oder N = nächster Szenario-Schritt, D = Demo-Fenster, 1–5 = Bildschirme.
  useEffect(() => {
    const taste = (e) => {
      const ziel = e.target;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (ziel && (ziel.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(ziel.tagName))) return;
      if (e.key === "ArrowRight" || e.key === "n" || e.key === "N") {
        const info = a.schritteInfo();
        if (info?.name && info.schritt < info.gesamt) { e.preventDefault(); a.schritt(); }
      } else if (e.key === "d" || e.key === "D") setDemoOffen((x) => !x);
      else if (["1", "2", "3", "4", "5"].includes(e.key)) gehe(SEITEN[Number(e.key) - 1]);
    };
    window.addEventListener("keydown", taste);
    return () => window.removeEventListener("keydown", taste);
  }, [a, gehe]);

  const freigaben = Object.values(s.vorgaenge).flatMap(freigabenAus).length;
  const { offeneTickets, abtZaehler } = useMemo(() => {
    let gesamt = 0;
    const z = {};
    for (const abt of ABTEILUNGEN) z[abt] = new Set();
    for (const v of Object.values(s.vorgaenge)) {
      for (const { ticket } of alleTickets(v.tickets)) {
        if (ENDGUELTIG.has(ticket.status)) continue;
        gesamt += 1;
        for (const abt of ABTEILUNGEN) {
          const gruppe = ABTEILUNG_GRUPPEN[abt] || [abt];
          if ([ticket.abteilung, ticket.an, ticket.freigabe_bei].some((x) => gruppe.includes(String(x || "").toLowerCase()))) {
            z[abt].add(ticket.id);
          }
        }
      }
    }
    const zahlen = {};
    for (const abt of ABTEILUNGEN) zahlen[abt] = z[abt].size;
    return { offeneTickets: gesamt, abtZaehler: zahlen };
  }, [s.vorgaenge]);

  const verb = s.verbindung === "ok" ? (s.modus || "beispiel") : s.verbindung;
  const sz = s.szenario;
  const szAktiv = sz?.name && sz.gesamt > 0 && sz.schritt < sz.gesamt;
  const istFokusPerspektive = perspektive !== "leitstand";

  return (
    <div className={`app ${istFokusPerspektive ? "mit-fokus" : ""}`}>
      <header className="kopf">
        <button className="marke" onClick={() => waehlePerspektive("leitstand")} title="ArbioOS">
          <ArbioWordmark height={18} color="#2a2a2a" />
          <span className="marke-os mono">OS</span>
        </button>

        <nav className="nav">
          {SEITEN.map((p) => (
            <button key={p} className={seite === p && !(p === "live" && istFokusPerspektive) ? "an" : ""}
              onClick={() => (p === "rollen" ? gehe("rollen/leitstand") : gehe(p))}>
              {t(`nav.${p}`)}
              {p === "rollen" && (freigaben > 0 || offeneTickets > 0) && (
                <span className={`zahl ${freigaben > 0 ? "alarm" : ""}`}>
                  {freigaben > 0 ? freigaben : offeneTickets}
                </span>
              )}
            </button>
          ))}
        </nav>

        <label className="persp-wrap" title={en ? "Switch perspective (record each department individually)" : "Perspektive wechseln (Abteilungen einzeln ansehen/aufnehmen)"}>
          <span className="persp-etikett mono">{en ? "AS" : "ALS"}</span>
          <select className="persp-wahl" value={perspektive} onChange={(e) => waehlePerspektive(e.target.value)} aria-label={en ? "Perspective" : "Perspektive"}>
            <optgroup label={en ? "Mission Control" : "Leitstand"}>
              <option value="leitstand">{en ? "Control room (All)" : "Leitstand (Alle)"}</option>
            </optgroup>
            <optgroup label={en ? "Departments" : "Abteilungen"}>
              {ABTEILUNGEN.map((abt) => {
                const n = abtZaehler[abt] || 0;
                return (
                  <option key={abt} value={abt}>
                    {t(`rollen.${abt}`)}{n > 0 ? ` · ${n} ${en ? "open" : "offen"}` : ""}
                  </option>
                );
              })}
            </optgroup>
            <optgroup label={en ? "Guest" : "Gast"}>
              <option value="gast">{t("rollen.gast")}</option>
            </optgroup>
          </select>
        </label>

        <div className="kopf-rechts">
          {szAktiv && (
            <button className="knopf klein dunkel sz-weiter" onClick={() => a.schritt()} title={t("demo.weiter")}>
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

      {istFokusPerspektive && (
        <div className="persp-leiste" role="status">
          <span className="persp-punkt" />
          <span className="mono">{en ? "PERSPECTIVE" : "PERSPEKTIVE"}</span>
          <strong>{t(`rollen.${perspektive}`)}</strong>
          {perspektive !== "gast" && (
            <span className="persp-info mono">
              {abtZaehler[perspektive] || 0} {en ? "open" : "offen"}
            </span>
          )}
          <button className="persp-zurueck" onClick={() => waehlePerspektive("leitstand")}>
            ← {en ? "Back to Live Control Room" : "Zurück zum Live-Leitstand"}
          </button>
        </div>
      )}

      <main className="inhalt">
        {s.verbindung === "fehler" && !s.modus ? (
          <div className="leer gross">
            <div className="fehlerkasten" style={{ display: "inline-block" }}>{t("quelle.fehler")}: {s.fehlerText}</div>
            <div style={{ marginTop: 14 }}><button className="knopf" onClick={() => window.location.reload()}>{t("fehler.neu")}</button></div>
          </div>
        ) : s.verbindung === "laedt" && !s.modus ? (
          <div className="leer gross"><span className="lade" /> {t("quelle.laedt")}</div>
        ) : seite === "live" ? <Live gehe={gehe} waehlePerspektive={waehlePerspektive} />
          : seite === "rollen" ? <Rollen gehe={gehe} aktiveRolle={perspektive} waehlePerspektive={waehlePerspektive} />
          : seite === "buecher" ? <Buecher />
          : seite === "wohnungen" ? <Wohnungen gehe={gehe} />
          : <Waechter gehe={gehe} />}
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
