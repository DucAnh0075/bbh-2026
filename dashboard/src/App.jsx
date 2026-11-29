import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArbioProvider, useArbio } from "./daten/store.jsx";
import { SpracheKontext, uebersetzer } from "./i18n.js";
import { alleTickets, ENDGUELTIG, freigabenAus } from "./daten/normalisieren.js";
import { alleBenachrichtigungen } from "./daten/benachrichtigungen.js";
import { zeitpunkt } from "./format.js";
import { ArbioWordmark } from "./komponenten/ArbioLogo.jsx";
import { Icon } from "./komponenten/Icons.jsx";
import Live from "./ansichten/Live.jsx";
import Rollen, { ABTEILUNG_GRUPPEN, ROLLEN } from "./ansichten/Rollen.jsx";
import SchaedenFinanzen from "./ansichten/SchaedenFinanzen.jsx";
import Kalender from "./ansichten/Kalender.jsx";
import Zustaendige from "./ansichten/Zustaendige.jsx";
import Waechter from "./ansichten/Waechter.jsx";
import Wohnungen from "./ansichten/Wohnungen.jsx";
import DemoSteuerung from "./ansichten/DemoSteuerung.jsx";

const SEITEN = [
  { id: "live", icon: "headset" },
  { id: "rollen", icon: "users" },
  { id: "wohnungen", icon: "home" },
  { id: "kalender", icon: "calendar" },
  { id: "buecher", icon: "wallet" },
  { id: "zustaendige", icon: "users" },
  { id: "waechter", icon: "eye" },
];
const SEITEN_IDS = SEITEN.map((x) => x.id);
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
  const seite = SEITEN_IDS.includes(teile[0]) ? teile[0] : "live";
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
  const [eingeklappt, setEingeklappt] = useState(false);
  const [demoOffen, setDemoOffen] = useState(false);
  const [glockeOffen, setGlockeOffen] = useState(false);
  const [neuerFallSignal, setNeuerFallSignal] = useState(0);
  const [laedtDemo, setLaedtDemo] = useState(false);
  const [laedtNeuerFall, setLaedtNeuerFall] = useState(false);
  // „Neuen Fall starten“: Pipeline leer (ohne Vorlauf), als gäbe es noch keinen anderen Gast. Danach existiert im
  // ganzen Dashboard (Abteilungen, Bücher, Wächter, Glocke) nur der Live-Fall. Zurück zu allen alten Fällen:
  // Demo-Panel „Zurücksetzen mit Vorlauf“ oder Server-Neustart.
  const neuenFallStarten = async () => {
    if (laedtNeuerFall) return;
    setLaedtNeuerFall(true);
    try {
      await a.zuruecksetzen(false);
    } finally {
      setLaedtNeuerFall(false);
    }
    gehe("live");
    setNeuerFallSignal((n) => n + 1);
  };
  const glockeRef = useRef(null);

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

  useEffect(() => {
    const zu = (e) => { if (glockeRef.current && !glockeRef.current.contains(e.target)) setGlockeOffen(false); };
    document.addEventListener("mousedown", zu);
    return () => document.removeEventListener("mousedown", zu);
  }, []);

  const gehe = useCallback((ziel) => {
    const sauber = String(ziel || "live").replace(/^#\/?/, "");
    const [haupt, unter] = sauber.split("/");
    window.location.hash = sauber;
    setSeite(SEITEN_IDS.includes(haupt) ? haupt : "live");
    if (haupt === "rollen" && unter && ROLLEN.includes(unter)) {
      setPerspektiveState(unter);
    } else if (haupt !== "rollen") {
      setPerspektiveState("leitstand");
    }
  }, []);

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

  // Tastenkürzel: → nächster Schritt, D Demo-Steuerung, 1–5 Ansichten
  useEffect(() => {
    const taste = (e) => {
      const ziel = e.target;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (ziel && (ziel.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(ziel.tagName))) return;
      if (e.key === "ArrowRight" || e.key === "n" || e.key === "N") {
        const info = a.schritteInfo();
        if (info?.name && info.schritt < info.gesamt) { e.preventDefault(); a.schritt(); }
      } else if (e.key === "d" || e.key === "D") setDemoOffen((x) => !x);
      else if (["1", "2", "3", "4", "5", "6", "7"].includes(e.key)) gehe(SEITEN_IDS[Number(e.key) - 1]);
    };
    window.addEventListener("keydown", taste);
    return () => window.removeEventListener("keydown", taste);
  }, [a, gehe]);

  const freigaben = Object.values(s.vorgaenge).flatMap(freigabenAus).length;
  const { offeneFaelle, abtZaehler } = useMemo(() => {
    const z = {};
    for (const abt of ABTEILUNGEN) z[abt] = new Set();
    let offen = 0;
    for (const v of Object.values(s.vorgaenge)) {
      if (v.status !== "erledigt" && v.fallart !== "hinweis" && v.fallart !== "wissenskonflikt") offen += 1;
      for (const { ticket } of alleTickets(v.tickets)) {
        if (ENDGUELTIG.has(ticket.status)) continue;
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
    return { offeneFaelle: offen, abtZaehler: zahlen };
  }, [s.vorgaenge]);

  const benachrichtigungen = useMemo(
    () => alleBenachrichtigungen(s.vorgaenge, { fokusVid: s.auswahl, en, limit: 22 }),
    [s.vorgaenge, s.auswahl, en],
  );

  const sz = s.szenario;
  const szAktiv = Boolean(sz?.name && sz.gesamt > 0 && sz.schritt < sz.gesamt);
  const istFokusPerspektive = perspektive !== "leitstand";

  const demoKlick = async () => {
    setLaedtDemo(true);
    try {
      gehe("live");
      if (szAktiv) {
        await a.schritt();
      } else {
        await a.szenarioLaden("ein_haus_drei_wohnungen");
        await a.schritt("ein_haus_drei_wohnungen", false);
      }
    } finally {
      setLaedtDemo(false);
    }
  };

  return (
    <div className={`portal-shell ${eingeklappt ? "is-collapsed" : ""}`}>
      <aside className="portal-sidebar">
        <div className="brand-row">
          <button className="brand-btn" onClick={() => waehlePerspektive("leitstand")} title="ArbioOS">
            <ArbioWordmark height={20} color="#2a2a2a" />
            <span className="demo-badge mono">OS</span>
          </button>
          <button
            type="button"
            className="portal-icon-button sidebar-toggle"
            onClick={() => setEingeklappt((x) => !x)}
            aria-label={eingeklappt ? "Seitenleiste ausklappen" : "Seitenleiste einklappen"}
            title={eingeklappt ? "Ausklappen" : "Einklappen"}
          >
            <Icon name="collapse" size={15} />
          </button>
        </div>

        <nav className="portal-nav">
          {SEITEN.map((item) => {
            const aktiv = seite === item.id && !(item.id === "live" && istFokusPerspektive);
            return (
              <button
                key={item.id}
                type="button"
                className="portal-nav-item"
                data-active={aktiv}
                title={t(`nav.${item.id}`)}
                onClick={() => (item.id === "rollen" ? gehe("rollen/leitstand") : gehe(item.id))}
              >
                <span className="nav-icon"><Icon name={item.icon} size={17} /></span>
                <span className="nav-label">{t(`nav.${item.id}`)}</span>
                {item.id === "live" && offeneFaelle > 0 && <span className="nav-count">{offeneFaelle}</span>}
                {item.id === "rollen" && freigaben > 0 && <span className="nav-count alarm">{freigaben}</span>}
              </button>
            );
          })}
        </nav>

        {/* Optionaler Perspektiven-Wechsel (Standard bleibt das eine Owner-Dashboard) */}
        <div className="sidebar-persp">
          <label className="sidebar-persp-label mono" htmlFor="persp-select">
            {en ? "Perspective (optional)" : "Perspektive (optional)"}
          </label>
          <select
            id="persp-select"
            className="sidebar-persp-select"
            value={perspektive}
            onChange={(e) => waehlePerspektive(e.target.value)}
          >
            <option value="leitstand">{en ? "Owner Dashboard (All)" : "Owner-Dashboard (Alle)"}</option>
            <optgroup label={en ? "Departments" : "Abteilungen"}>
              {ABTEILUNGEN.map((abt) => (
                <option key={abt} value={abt}>
                  {t(`rollen.${abt}`)}{abtZaehler[abt] ? ` · ${abtZaehler[abt]}` : ""}
                </option>
              ))}
            </optgroup>
            <optgroup label={en ? "Guest" : "Gast"}>
              <option value="gast">{t("rollen.gast")}</option>
            </optgroup>
          </select>
        </div>

        <button
          type="button"
          className="portal-register"
          disabled={laedtNeuerFall}
          onClick={neuenFallStarten}
        >
          <span className="register-icon"><Icon name="plus" size={14} /></span>
          <span className="register-label">{en ? "New chat / case" : "Neuen Fall starten"}</span>
        </button>
      </aside>

      <div className="portal-main">
        <header className="portal-topbar">
          <div className="topbar-notice abschneiden">
            <span className={`live-dot ${s.verbindung === "fehler" ? "fehler" : s.verbindung === "laedt" ? "laedt" : ""}`} />
            <span className="abschneiden">
              {s.modus === "echt" ? (en ? "Live pipeline" : "Live-Pipeline") : t(`quelle.${s.modus || "laedt"}`)}
              {s.jetzt ? ` · ${zeitpunkt(s.jetzt, sprache)}` : ""}
            </span>
          </div>

          <div className="topbar-actions">
            {/* Live-Benachrichtigungen über alle Abteilungen */}
            <div className="notif-wrap" ref={glockeRef}>
              <button
                type="button"
                className="portal-icon-button notification-button"
                aria-label={en ? "Department notifications" : "Abteilungs-Benachrichtigungen"}
                title={en ? "Department notifications" : "Benachrichtigungen (alle Abteilungen)"}
                onClick={() => setGlockeOffen((x) => !x)}
              >
                <Icon name="bell" size={16} />
                {benachrichtigungen.length > 0 && (
                  <span className="notification-badge">{Math.min(benachrichtigungen.length, 99)}</span>
                )}
              </button>
              {glockeOffen && (
                <div className="notif-popover" role="dialog" aria-label={en ? "Notifications" : "Benachrichtigungen"}>
                  <div className="notif-pop-kopf">
                    <strong>{en ? "Department notifications" : "Benachrichtigungen"}</strong>
                    <span className="mono klein leise">{benachrichtigungen.length} {en ? "events" : "Meldungen"}</span>
                  </div>
                  <div className="notif-pop-liste">
                    {!benachrichtigungen.length && (
                      <div className="leer">{en ? "No notifications yet." : "Noch keine Benachrichtigungen."}</div>
                    )}
                    {benachrichtigungen.map((n) => (
                      <button
                        key={n.id}
                        type="button"
                        className={`notif-zeile ton-${n.ton}`}
                        onClick={() => {
                          setGlockeOffen(false);
                          gehe("live");
                          a.waehlen(n.vorgang_id);
                        }}
                      >
                        <span className="notif-ico">
                          <Icon name={n.ton === "cancelled" ? "ban" : n.ton === "done" ? "check" : n.ton === "approval" ? "alert" : "info"} size={12} />
                        </span>
                        <span className="notif-text">
                          <span className="notif-titel">{n.titel}</span>
                          {n.detail && <span className="notif-detail">{n.detail}</span>}
                        </span>
                        <span className="notif-meta mono">
                          <span>{n.zeit}</span>
                          <span>V{n.vorgang_id}</span>
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <div className="segmented" role="group" aria-label="Sprache">
              <button type="button" className="portal-segment" data-active={sprache === "de"} onClick={() => setSprache("de")}>DE</button>
              <button type="button" className="portal-segment" data-active={sprache === "en"} onClick={() => setSprache("en")}>EN</button>
            </div>

            <button type="button" className={`portal-pill ${demoOffen ? "an" : ""}`} onClick={() => setDemoOffen((x) => !x)}>
              <Icon name="sliders" size={14} />
              <span>{t("demo")}</span>
            </button>

            <button type="button" className="portal-button" disabled={laedtDemo} onClick={demoKlick}>
              {laedtDemo ? (
                <span className="lade hell" />
              ) : szAktiv ? (
                <>
                  <span className="mono">{sz.schritt}/{sz.gesamt}</span>
                  <span>{en ? "Next step" : "Nächster Schritt"}</span>
                  <Icon name="arrow" size={14} />
                </>
              ) : (
                <>
                  <Icon name="building" size={14} />
                  <span>{en ? "Demo: 1 House, 3 Flats" : "Demo: 1 Haus, 3 Wohnungen"}</span>
                </>
              )}
            </button>
          </div>
        </header>

        {istFokusPerspektive && (
          <div className="persp-leiste" role="status">
            <span className="persp-punkt" />
            <span className="mono">{en ? "PERSPECTIVE" : "PERSPEKTIVE"}</span>
            <strong>{t(`rollen.${perspektive}`)}</strong>
            {perspektive !== "gast" && (
              <span className="persp-info mono">{abtZaehler[perspektive] || 0} {en ? "open" : "offen"}</span>
            )}
            <button type="button" className="persp-zurueck" onClick={() => waehlePerspektive("leitstand")}>
              ← {en ? "Back to Owner Dashboard" : "Zurück zum Owner-Dashboard"}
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
          ) : seite === "live" ? (
            <Live
              gehe={gehe}
              waehlePerspektive={waehlePerspektive}
              neuerFallSignal={neuerFallSignal}
            />
          ) : seite === "rollen" ? (
            <Rollen gehe={gehe} aktiveRolle={perspektive} waehlePerspektive={waehlePerspektive} />
          ) : seite === "buecher" ? (
            <SchaedenFinanzen />
          ) : seite === "kalender" ? (
            <Kalender gehe={gehe} />
          ) : seite === "zustaendige" ? (
            <Zustaendige />
          ) : seite === "wohnungen" ? (
            <Wohnungen gehe={gehe} />
          ) : (
            <Waechter gehe={gehe} />
          )}
          {demoOffen && <DemoSteuerung schliessen={() => setDemoOffen(false)} />}
        </main>
      </div>

      {s.meldung && (
        <div className={`meldung ${s.meldung.art}`} role="status">
          <span>{s.meldung.art === "fehler" ? `${t("fehler.aktion")}: ` : ""}{s.meldung.text}</span>
          <button onClick={a.meldungWeg} aria-label="schließen">×</button>
        </div>
      )}
    </div>
  );
}
