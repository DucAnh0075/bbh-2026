// Live-Ansicht (Hauptbildschirm der Demo): links durchgehender Voice-+Chat-Verlauf mit Clara,
// Mitte Vorgang + erkannte Fakten + Weg & Kosten + Ticket-Baum, rechts übersichtliche Freigaben + Protokoll/Fakten-Tabs.
import { useEffect, useMemo, useRef, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { basis, chatBeenden, chatSenden, telefonGaeste } from "../daten/api.js";
import { useWebPhone } from "../daten/webphone.js";
import { useT } from "../i18n.js";
import { alleTickets, ENDGUELTIG, freigabenAus, nachAbteilung, stabilSortieren, zeileLesen, zeilenTon } from "../daten/normalisieren.js";
import { datum, euro, lesbar, uhrzeit, zeitpunkt } from "../format.js";
import { ArbioSymbol } from "../komponenten/ArbioLogo.jsx";

const ohneCodes = lesbar;

function abteilungZuRolle(abt) {
  const n = String(abt || "").toLowerCase();
  if (n === "lead_objektbetreuung") return "objektbetreuung";
  if (n === "lead_gaesteservice") return "gaesteservice";
  if (n === "telefonservice_extern") return "gaestekommunikation";
  if (["objektbetreuung", "gaestekommunikation", "gaesteservice", "zentrale_planung",
    "handwerker", "reinigung", "lager", "finanzen"].includes(n)) return n;
  return "leitstand";
}

export default function Live({ gehe, waehlePerspektive }) {
  const { s } = useArbio();
  const v = s.auswahl != null ? s.vorgaenge[s.auswahl] : null;
  const oeffneAbt = (abt) => (waehlePerspektive ? waehlePerspektive(abt) : gehe?.(`rollen/${abt}`));
  return (
    <div className="live">
      <Gespraech v={v} />
      <section className="live-mitte">
        <VorgangReiter />
        {v ? <Vorgang v={v} oeffneAbt={oeffneAbt} /> : <VorgangLeer />}
      </section>
      <aside className="live-rechts">
        <Freigaben />
        {v && <RechtsInspektor v={v} />}
      </aside>
    </div>
  );
}

function VorgangLeer() {
  const { s, a } = useArbio();
  const t = useT();
  if (s.auswahl != null && s.laedt[s.auswahl]) return <div className="leer gross"><span className="lade" /> {t("vorgang.laedt")}</div>;
  return (
    <div className="leer gross">
      <div className="leer-symbol" aria-hidden style={{ display: "flex", justifyContent: "center" }}>
        <ArbioSymbol height={34} color="var(--border-stark)" />
      </div>
      {t("vorgang.leer")}
      {s.szenario && s.szenario.schritt < s.szenario.gesamt && (
        <div style={{ marginTop: 18 }}>
          <button className="knopf dunkel" onClick={() => a.schritt()}>
            {t("demo.szenario")} · {t("demo.weiter")}
          </button>
          {s.szenario.naechster && <div className="leise klein" style={{ marginTop: 8 }}>{ohneCodes(t.sprache === "en" && s.szenario.naechster_en ? s.szenario.naechster_en : s.szenario.naechster)}</div>}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Reiter

function vorgangGewicht(x, aenderungen) {
  let g = 0;
  if (aenderungen[x.id] && Object.keys(aenderungen[x.id]).length > 0) g += 200;
  if (x.status === "erledigt") g -= 100;
  const fg = Array.isArray(x.freigaben_offen) ? x.freigaben_offen.length : Number(x.freigaben_offen || 0);
  if (fg > 0) g += 80;
  if (x.dringlichkeit?.reparatur === "dringend") g += 40;
  else if (x.dringlichkeit?.reparatur === "hoch") g += 20;
  if (["defekt", "gebaeude", "befall", "doppelbuchung"].includes(x.fallart)) g += 15;
  if (x.fallart === "hinweis") g -= 30;
  return g;
}

function VorgangReiter() {
  const { s, a } = useArbio();
  const t = useT();
  const en = t.sprache === "en";

  const { freigabenListe, kernListe, hinweisListe, schnellReiter } = useMemo(() => {
    const fgZahl = (x) => (Array.isArray(x.freigaben_offen) ? x.freigaben_offen.length : Number(x.freigaben_offen || 0));
    const sortiert = [...s.liste].sort((x, y) => vorgangGewicht(y, s.aenderungen) - vorgangGewicht(x, s.aenderungen) || x.id - y.id);
    const fg = sortiert.filter((x) => fgZahl(x) > 0);
    const kern = sortiert.filter((x) => fgZahl(x) === 0 && x.fallart !== "hinweis");
    const hinw = sortiert.filter((x) => fgZahl(x) === 0 && x.fallart === "hinweis");
    // Maximal 4 ruhige Schnell-Tabs: immer der gewählte Vorgang + geänderte/wichtigste Fälle.
    const top = [];
    const rein = (x) => { if (x && !top.some((y) => y.id === x.id)) top.push(x); };
    rein(s.liste.find((x) => x.id === s.auswahl));
    for (const x of sortiert) {
      if (top.length >= 4) break;
      if (x.fallart !== "hinweis") rein(x);
    }
    return { freigabenListe: fg, kernListe: kern, hinweisListe: hinw, schnellReiter: top };
  }, [s.liste, s.auswahl, s.aenderungen]);

  if (!s.liste.length) return null;
  const optText = (x) => `V${x.id} · ${ohneCodes(x.titel)}${x.wohnung?.name ? ` (${ohneCodes(x.wohnung.name)})` : ""}`;

  return (
    <div className="reiter" role="tablist">
      {s.liste.length > 4 && (
        <select
          className="feld reiter-wahl"
          value={s.auswahl ?? ""}
          onChange={(e) => a.waehlen(Number(e.target.value))}
          aria-label={en ? "Jump to case" : "Vorgang auswählen"}
        >
          {freigabenListe.length > 0 && (
            <optgroup label={en ? `Approvals pending (${freigabenListe.length})` : `Offene Freigaben (${freigabenListe.length})`}>
              {freigabenListe.map((x) => <option key={x.id} value={x.id}>{optText(x)}</option>)}
            </optgroup>
          )}
          {kernListe.length > 0 && (
            <optgroup label={en ? `Active cases (${kernListe.length})` : `Aktive Fälle (${kernListe.length})`}>
              {kernListe.map((x) => <option key={x.id} value={x.id}>{optText(x)}</option>)}
            </optgroup>
          )}
          {hinweisListe.length > 0 && (
            <optgroup label={en ? `Watcher notices (${hinweisListe.length})` : `Wächter-Hinweise (${hinweisListe.length})`}>
              {hinweisListe.map((x) => <option key={x.id} value={x.id}>{optText(x)}</option>)}
            </optgroup>
          )}
        </select>
      )}
      {schnellReiter.map((x) => {
        const geaendert = s.aenderungen[x.id] && Object.keys(s.aenderungen[x.id]).length > 0;
        const freigaben = Array.isArray(x.freigaben_offen) ? x.freigaben_offen.length : Number(x.freigaben_offen || 0);
        const wohn = x.wohnung?.name ? ` · ${ohneCodes(x.wohnung.name)}` : "";
        return (
          <button key={x.id} role="tab" aria-selected={s.auswahl === x.id}
            title={`V${x.id} ${ohneCodes(x.titel)}${wohn}${x.gast?.name ? ` · ${ohneCodes(x.gast.name)}` : ""}`}
            className={`reiter-knopf ${s.auswahl === x.id ? "an" : ""} ${geaendert ? "regt" : ""} ${x.status === "erledigt" ? "fertig" : ""}`}
            onClick={() => a.waehlen(x.id)}>
            <span className="mono leise">V{x.id}</span>
            <span className="abschneiden">{ohneCodes(x.titel)}</span>
            {x.dringlichkeit?.reparatur === "dringend" && <i className="punkt rot" title={t.w("dringlichkeit", "dringend")} />}
            {freigaben > 0 && <span className="reiter-zahl" title={t("freigaben")}>{freigaben}</span>}
          </button>
        );
      })}
      <button className={`reiter-folgen ${s.folgen ? "an" : ""}`} onClick={() => a.folgen(!s.folgen)}
        title={en ? "Follow the case that changes" : "Dem Vorgang folgen, der sich ändert"}>
        {en ? "follow" : "folgen"}
      </button>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Vorgang

function Vorgang({ v, oeffneAbt }) {
  return (
    <div className="vorgang">
      <VorgangKopf v={v} oeffneAbt={oeffneAbt} />
      <ErkannteFakten v={v} />
      <WegKosten v={v} />
      <Baum v={v} oeffneAbt={oeffneAbt} />
    </div>
  );
}

function kurzGrund(text) {
  if (!text) return "";
  // Lange interne "(geprüft: ...)"-Listen aus der Kopfzeile raushalten (bleiben im Tooltip).
  return ohneCodes(text).replace(/\s*\(geprüft:[^)]*\)\.?/gi, "").replace(/^dringend,\s*weil:\s*/i, "").trim();
}

function VorgangKopf({ v, oeffneAbt }) {
  const t = useT();
  const d = v.dringlichkeit || {};
  const grundKurz = kurzGrund(d.grund);
  return (
    <header className="vk">
      <div className="vk-oben">
        <div className="wachsen">
          <div className="vk-meta">
            <span className="mono">V{v.id}</span>
            {v.fallart && <span>{t.w("fallart", v.fallart)}</span>}
            {v.wohnung?.name && <span>· {ohneCodes(v.wohnung.name)}</span>}
            {v.gast?.name && <span>· {ohneCodes(v.gast.name)}{v.gast.sprache ? ` (${v.gast.sprache})` : ""}</span>}
            {v.gast?.reservierung_id && oeffneAbt && (
              <button className="vk-link klein" onClick={() => oeffneAbt("gast")}>
                {t("rollen.gast")} ↗
              </button>
            )}
          </div>
          <h1 className="vk-titel">{ohneCodes(v.titel)}</h1>
        </div>
        <Stufe stufe={v.stufe} status={v.status} />
      </div>
      <div className="vk-dring">
        {d.gast && <span className={`chip ${d.gast === "hoch" ? "hoch" : ""}`}>{t("dringlichkeit.gast")}: {t.w("dringlichkeit", d.gast)}</span>}
        {d.reparatur && <span className={`chip ${d.reparatur === "dringend" ? "dringend" : d.reparatur === "hoch" ? "hoch" : ""}`}>{t("dringlichkeit.reparatur")}: {t.w("dringlichkeit", d.reparatur)}</span>}
        {grundKurz && <span className="vk-grund abschneiden" title={ohneCodes(d.grund)}>{grundKurz}</span>}
      </div>
    </header>
  );
}

const INTERNE_FAKTEN = new Set(["lage_schluessel", "lage", "frist_abgelaufen", "erledigt", "weg"]);

/** Kompakte 1-Zeilen-Leiste der wichtigsten aus Telefonat/Chat extrahierten Fakten. */
function ErkannteFakten({ v }) {
  const t = useT();
  const en = t.sprache === "en";
  const fakten = useMemo(() => {
    const map = new Map();
    for (const e of v.tagebuch || []) {
      if (!e.fakt || INTERNE_FAKTEN.has(e.fakt)) continue;
      const key = `${e.fakt}|${e.bezug || ""}`;
      map.set(key, e);
    }
    return [...map.values()].slice(-5);
  }, [v.tagebuch]);
  if (!fakten.length) return null;
  return (
    <div className="erkannt" aria-label={en ? "Extracted facts" : "Erkannte Fakten"}>
      <span className="erkannt-label mono">{en ? "EXTRACTED" : "ERKANNT"}</span>
      <div className="erkannt-chips">
        {fakten.map((e, i) => {
          const positiv = (e.fakt === "defekt" && e.wert === "nein")
            || (e.fakt === "gebaeude_behoben" && e.wert === "ja")
            || (e.fakt === "gast_bestaetigt" && e.wert === "ja")
            || (e.fakt === "bezugsfertig" && e.wert === "ja");
          const warn = e.fakt === "gefahr" && e.wert === "ja";
          return (
            <span
              key={`${e.fakt}-${e.bezug}-${i}`}
              className={`chip mono erkannt-chip ${positiv ? "system" : warn ? "dringend" : ""}`}
              title={`${e.absender || e.rolle || ""} · ${uhrzeit(e.zeit)}${e.bezug ? ` · ${e.bezug}` : ""}`}
            >
              {ohneCodes(faktText(e.fakt, e.wert))}
            </span>
          );
        })}
      </div>
    </div>
  );
}

function Stufe({ stufe = 0, status }) {
  const t = useT();
  const n = status === "erledigt" ? 5 : Math.max(0, Math.min(5, Number(stufe) || 0));
  return (
    <div className="stufe" title={`${t("stufe")}: ${t(`stufe.${n}`)}`}>
      <div className="stufe-balken">
        {[1, 2, 3, 4, 5].map((i) => <i key={i} className={i <= n ? "voll" : ""} />)}
      </div>
      <div className="stufe-text">{status === "erledigt" ? `✓ ${t("stufe.5")}` : t(`stufe.${n}`)}</div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Weg und Kosten

function WegKosten({ v }) {
  const { s } = useArbio();
  const t = useT();
  const w = v.weg || {};
  const karte = w.kostenkarte || [];
  const blitz = !!s.wegWechsel[v.id];
  if (!w.aktuell && !karte.length) return null;
  const sortiert = [...karte].sort((a, b) => (b.gewaehlt ? 1 : 0) - (a.gewaehlt ? 1 : 0));
  return (
    <section className="weg">
      <h2 className="titel">{t("weg")}</h2>
      <div className="weg-reihe">
        {(sortiert.length ? sortiert : [{ weg: w.aktuell, gewaehlt: true }]).map((k) => (
          <div key={k.weg} className={`weg-karte ${k.gewaehlt || k.weg === w.aktuell ? "gewaehlt" : ""} ${blitz && (k.gewaehlt || k.weg === w.aktuell) ? "blitz" : ""}`}>
            <div className="zeile">
              <span className="weg-name">{t.w("weg", k.weg)}</span>
              {(k.gewaehlt || k.weg === w.aktuell) && <span className="chip system">{t("weg.gewaehlt")}</span>}
            </div>
            {k.betrag_eur != null && <div className="weg-betrag mono">{euro(k.betrag_eur)}</div>}
            {k.posten && <div className="weg-posten abschneiden" title={ohneCodes(k.posten)}>{ohneCodes(k.posten)}</div>}
            {k.entscheider && <div className="weg-wer">{t("weg.entscheidet")}: {t.w("abteilung", k.entscheider)}</div>}
          </div>
        ))}
      </div>
      {w.vorher && w.vorher !== w.aktuell && (
        <div key={`${w.vorher}-${w.aktuell}`} className={`weg-wechsel ${blitz ? "blitz" : ""}`}>
          <span className="weg-alt">{t.w("weg", w.vorher)}</span>
          <span className="pfeil">→</span>
          <span className="fett">{t.w("weg", w.aktuell)}</span>
          {w.grund && <span className="leise">, {t("weg.weil")} {ohneCodes(w.grund)}</span>}
        </div>
      )}
      {!w.vorher && w.grund && <div className="weg-wechsel ruhig"><span className="leise">{ohneCodes(w.grund)}</span></div>}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Ticket-Baum

function filterAktiv(liste) {
  return (liste || [])
    .map((x) => ({ ...x, kinder: filterAktiv(x.kinder) }))
    .filter((x) => !ENDGUELTIG.has(x.status) || x.kinder.length > 0);
}

function Baum({ v, oeffneAbt }) {
  const { s, a } = useArbio();
  const t = useT();
  const [nurOffen, setNurOffen] = useState(false);
  const reihen = useRef({});
  if (!reihen.current[v.id]) reihen.current[v.id] = new Map();
  const tickets = useMemo(() => stabilSortieren(v.tickets || [], reihen.current[v.id]), [v.tickets, v.id]);
  const sichtbar = useMemo(() => (nurOffen ? filterAktiv(tickets) : tickets), [tickets, nurOffen]);
  const gruppen = nachAbteilung(sichtbar);
  const aenderungen = s.aenderungen[v.id] || {};
  const zaehl = { neu: 0, zurueck: 0, geaendert: 0 };
  for (const x of Object.values(aenderungen)) zaehl[x.art] = (zaehl[x.art] || 0) + 1;
  const en = t.sprache === "en";
  const teile = [
    zaehl.neu && `${zaehl.neu} ${en ? "new" : "neu"}`,
    zaehl.zurueck && `${zaehl.zurueck} ${en ? "withdrawn" : "zurückgezogen"}`,
    zaehl.geaendert && `${zaehl.geaendert} ${en ? "changed" : "geändert"}`,
  ].filter(Boolean);
  const hatFertige = useMemo(() => alleTickets(tickets).some((x) => ENDGUELTIG.has(x.ticket.status)), [tickets]);

  return (
    <section className="baum">
      <div className="baum-kopf">
        <h2 className="titel" style={{ margin: 0 }}>
          {t("baum")}
          {teile.length > 0 && <span key={teile.join()} className="baum-gerade">{en ? "Just now" : "Gerade"}: {teile.join(" · ")}</span>}
        </h2>
        {hatFertige && (
          <div className="mini-tabs">
            <button className={!nurOffen ? "an" : ""} onClick={() => setNurOffen(false)}>{en ? "All" : "Alle"}</button>
            <button className={nurOffen ? "an" : ""} onClick={() => setNurOffen(true)}>{en ? "Active" : "Aktiv"}</button>
          </div>
        )}
      </div>
      <div className="baum-liste scroll">
        {!gruppen.length && <div className="leer">{t("baum.leer")}</div>}
        {gruppen.map((g) => (
          <div key={g.abteilung} className="abt">
            <div className="abt-kopf">
              {oeffneAbt ? (
                <button className="abt-link" onClick={() => oeffneAbt(abteilungZuRolle(g.abteilung))}
                  title={en ? "Open department view" : "Abteilungs-Perspektive öffnen"}>
                  <span className="abt-name">{t.w("abteilung", g.abteilung)}</span>
                  <span className="abt-pfeil">↗</span>
                </button>
              ) : (
                <span className="abt-name">{t.w("abteilung", g.abteilung)}</span>
              )}
              {g.offen > 0 && <span className="abt-offen mono">{g.offen} {t("baum.offen")}</span>}
            </div>
            {g.tickets.map((x) => <TicketZeile key={x.id} x={x} tiefe={0} aenderungen={aenderungen} elternAbt={g.abteilung} vid={v.id} a={a} />)}
          </div>
        ))}
      </div>
    </section>
  );
}

function TicketZeile({ x, tiefe, aenderungen, elternAbt, vid, a }) {
  const t = useT();
  const [laeuft, setLaeuft] = useState(false);
  const aend = aenderungen[x.id]?.art || null;
  const zurueck = x.status === "zurueckgezogen";
  const fertig = x.status === "erledigt";
  const kannErledigt = x.status === "offen" || x.status === "ausgefuehrt";
  const klasse = ["tk", `st-${x.status}`, aend ? `t-${aend}` : "", zurueck ? "ist-zurueck" : "", fertig ? "ist-fertig" : ""].join(" ");
  const zeile = useRef(null);
  useEffect(() => {
    if ((aend === "neu" || aend === "zurueck") && zeile.current?.scrollIntoView) {
      zeile.current.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [aend]);
  const erledigen = async () => {
    setLaeuft(true);
    await a.ticket("erledigt", x.id, { absender: x.abteilung || "Leitstand" }, vid);
    setLaeuft(false);
  };
  return (
    <div className="tk-gruppe" style={{ "--tiefe": tiefe }}>
      <div className={klasse} ref={zeile}>
        <StatusPunkt status={x.status} />
        <div className="tk-haupt wachsen">
          <div className="tk-zeile1">
            <span className="tk-aktion">{t.w("aktion", x.aktion)}</span>
            <span className={`tk-ergebnis ${zurueck ? "durch" : ""}`}>{ohneCodes(x.ergebnis || x.id)}</span>
            {x.abteilung && x.abteilung !== elternAbt && <span className="chip umriss">{t.w("abteilung", x.abteilung)}</span>}
          </div>
          <div className="tk-zeile2">
            {x.an && x.an !== x.abteilung && <span>{ohneCodes(x.an)}</span>}
            {x.arbeitsstand && <span className="leise">{ohneCodes(x.arbeitsstand)}</span>}
            {(zurueck || x.status === "blockiert" || x.status === "wartet_freigabe") && x.grund && (
              <span className={zurueck ? "tk-grund" : "leise"}>{zurueck ? `${t.w("status", x.status)}, ${t("ticket.grund")} ` : ""}{ohneCodes(x.grund)}</span>
            )}
            {x.rueckbau && x.rueckbau !== "keiner" && <span className={`chip ${["fertig", "erledigt"].includes(x.rueckbau) ? "" : x.rueckbau === "gescheitert" ? "dringend" : "hoch"}`}>{t("ticket.rueckbau")}: {t.w("rueckbau", x.rueckbau)}</span>}
          </div>
        </div>
        <div className="tk-rechts">
          {aend && <span className={`tk-marke m-${aend}`}>{t(aend === "neu" ? "ticket.neu" : aend === "zurueck" ? "ticket.zurueck" : "ticket.geaendert")}</span>}
          {x.betrag_eur != null && <span className="mono tk-betrag">{euro(x.betrag_eur)}</span>}
          {x.frist && !ENDGUELTIG.has(x.status) && <span className="mono leise" title={zeitpunkt(x.frist, t.sprache)}>{uhrzeit(x.frist)}</span>}
          {kannErledigt && (
            <button className="tk-ok-btn" disabled={laeuft} onClick={erledigen} title={t("rollen.erledigt")}>
              {laeuft ? <span className="lade" /> : "✓"}
            </button>
          )}
          <span className="tk-status">{t.w("status", x.status)}</span>
        </div>
      </div>
      {(x.kinder || []).length > 0 && (
        <div className="tk-kinder">
          {x.kinder.map((k) => <TicketZeile key={k.id} x={k} tiefe={tiefe + 1} aenderungen={aenderungen} elternAbt={x.abteilung} vid={vid} a={a} />)}
        </div>
      )}
    </div>
  );
}

function StatusPunkt({ status }) {
  const zeichen = { erledigt: "✓", zurueckgezogen: "↺", blockiert: "!", wartet_freigabe: "€" }[status] || "";
  return <span className={`sp sp-${status}`} aria-hidden>{zeichen}</span>;
}

// ------------------------------------------------------------------------------------------------ Freigaben (kompakt & filterbar)

function Freigaben() {
  const { s, a } = useArbio();
  const t = useT();
  const en = t.sprache === "en";
  // Ruhiger Standard: zeigt nur die Freigabe des aktuellen Vorgangs (nicht alle 5 gestapelt).
  const [alleZeigen, setAlleZeigen] = useState(false);
  const alle = Object.values(s.vorgaenge).flatMap(freigabenAus)
    .sort((x, y) => (x.vorgang_id === s.auswahl ? -1 : 0) - (y.vorgang_id === s.auswahl ? -1 : 0));
  const zumAktuellen = alle.filter((f) => f.vorgang_id === s.auswahl);

  if (!alle.length) {
    return (
      <section className="freigaben-ruhig">
        <span className="punkt lime" />
        <span className="klein">{t("freigaben.leer")}</span>
      </section>
    );
  }
  if (!alleZeigen && !zumAktuellen.length) {
    return (
      <section className="freigaben-ruhig freigaben-hinweis">
        <span className="punkt rot" />
        <span className="klein wachsen">
          {en ? `${alle.length} approval(s) in other cases` : `${alle.length} offene Freigaben in anderen Fällen`}
        </span>
        <button className="knopf klein" onClick={() => setAlleZeigen(true)}>
          {en ? "Show all" : "Zeigen"}
        </button>
      </section>
    );
  }
  const liste = alleZeigen ? alle : zumAktuellen;
  return (
    <section className="freigaben karte hat">
      <div className="fg-kopf-zeile">
        <h2 className="titel" style={{ margin: 0 }}>{t("freigaben")}<span className="zahl-dunkel">{alle.length}</span></h2>
        {alle.length > zumAktuellen.length && (
          <div className="mini-tabs">
            {zumAktuellen.length > 0 && (
              <button className={!alleZeigen ? "an" : ""} onClick={() => setAlleZeigen(false)}>V{s.auswahl}</button>
            )}
            <button className={alleZeigen ? "an" : ""} onClick={() => setAlleZeigen(true)}>
              {en ? `All (${alle.length})` : `Alle (${alle.length})`}
            </button>
          </div>
        )}
      </div>
      <div className="fg-liste scroll">
        {liste.map((f) => <FreigabeKarte key={f.ticket_id} f={f} a={a} t={t} aktuell={f.vorgang_id === s.auswahl} />)}
      </div>
    </section>
  );
}

function FreigabeKarte({ f, a, t, aktuell }) {
  const [laeuft, setLaeuft] = useState(null);
  const [grundOffen, setGrundOffen] = useState(false);
  const [grund, setGrund] = useState("");
  const ohneBetrag = f.betrag_eur == null;
  const [betrag, setBetrag] = useState("");
  const betragZahl = Number(String(betrag).replace(",", "."));
  const gesperrt = !!f.buchung_ohne_betrag;
  const betragOk = !gesperrt && (!ohneBetrag || (betrag !== "" && Number.isFinite(betragZahl) && betragZahl >= 0));
  const wer = f.bei || "lead";
  const los = async (aktion) => {
    setLaeuft(aktion);
    const extra = { absender: t.w("abteilung", wer) };
    if (aktion === "freigeben") extra.betrag_eur = ohneBetrag ? betragZahl : f.betrag_eur;
    if (aktion === "ablehnen" && grund.trim()) extra.text = grund.trim();
    await a.ticket(aktion, f.ticket_id, extra, f.vorgang_id);
    setLaeuft(null);
    setGrundOffen(false);
  };
  return (
    <div className={`fg ${aktuell ? "" : "fremd"}`}>
      <div className="fg-oben">
        <div className="fg-betrag mono">{f.betrag_eur != null ? euro(f.betrag_eur) : "—"}</div>
        <button className="fg-vorgang leise klein" onClick={() => a.waehlen(f.vorgang_id)}>V{f.vorgang_id} {ohneCodes(f.vorgang_titel)}</button>
      </div>
      <div className="fg-wofuer">{ohneCodes(f.wofuer)}</div>
      {f.grund && <div className="fg-grund leise">{ohneCodes(f.grund)}</div>}
      <div className="fg-bei leise klein">{t("freigaben.bei")} {t.w("abteilung", wer)}{f.seit ? ` ${t("freigaben.seit")} ` : ""}{f.seit && <span className="mono">{uhrzeit(f.seit)}</span>}</div>
      {ohneBetrag && !gesperrt && (
        <div className="zeile fg-betrag-feld">
          <input className="feld mono wachsen" inputMode="decimal" placeholder={t.sprache === "en" ? "Amount € (required to approve)" : "Betrag € (zum Freigeben nötig)"}
            value={betrag} onChange={(e) => setBetrag(e.target.value)} onKeyDown={(e) => e.key === "Enter" && betragOk && los("freigeben")} />
        </div>
      )}
      {grundOffen && (
        <input className="feld fg-feld" autoFocus placeholder={t("freigaben.grund_ablehnen")} value={grund}
          onChange={(e) => setGrund(e.target.value)} onKeyDown={(e) => e.key === "Enter" && los("ablehnen")} />
      )}
      {f.buchung_ohne_betrag && <div className="fg-warnung">{t.sprache === "en" ? "Price missing in the backend: approving would create a booking without an amount. Reject or clarify the price first." : "Preis fehlt im Backend: Freigeben würde eine Buchung ohne Betrag anlegen. Bitte ablehnen oder den Preis erst klären."}</div>}
      <div className="fg-knoepfe">
        <button className="knopf dunkel" disabled={!!laeuft || !betragOk} onClick={() => los("freigeben")}
          title={betragOk ? "" : (t.sprache === "en" ? "Enter an amount first" : "Erst einen Betrag eintragen")}>
          {laeuft === "freigeben" ? <span className="lade hell" /> : t("freigaben.freigeben")}
        </button>
        <button className="knopf" disabled={!!laeuft} onClick={() => (grundOffen ? los("ablehnen") : setGrundOffen(true))}>
          {laeuft === "ablehnen" ? <span className="lade" /> : t("freigaben.ablehnen")}
        </button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Rechts: Protokoll & Fakten-Tabs

const WICHTIGE_ARTEN = new Set([
  "FAKT", "WEG", "NEU", "ZURÜCK", "ZURUECK", "GEGENZUG", "FREIGABE",
  "BUCHUNG", "LAGER", "GELÖST", "ABSCHLUSS", "WIDERSPR", "BLOCKER", "LAGE",
]);

function RechtsInspektor({ v }) {
  const t = useT();
  const en = t.sprache === "en";
  const [tab, setTab] = useState("protokoll"); // "protokoll" | "fakten"
  const [nurWichtig, setNurWichtig] = useState(true);

  const zeilenAlle = useMemo(() => (v.protokoll || []).map((z, i) => zeileLesen(z, i + 1)), [v.protokoll]);
  const zeilen = useMemo(
    () => (nurWichtig ? zeilenAlle.filter((z) => WICHTIGE_ARTEN.has(String(z.art || "").toUpperCase())) : zeilenAlle),
    [zeilenAlle, nurWichtig],
  );
  const k = v.kette || {};
  const fakten = v.faktenblatt || [];
  const hatKette = Boolean(k.gast_bis || k.naechste_anreise);
  const tagebuch = (v.tagebuch || []).filter((e) => !INTERNE_FAKTEN.has(e.fakt));

  const box = useRef(null);
  const anzahl = useRef(zeilen.length);
  const vid = useRef(v.id);
  const neuAb = vid.current === v.id ? anzahl.current : zeilen.length;
  useEffect(() => {
    anzahl.current = zeilen.length;
    vid.current = v.id;
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [zeilen.length, v.id, tab]);

  return (
    <section className="inspektor karte">
      <div className="insp-kopf">
        <div className="mini-tabs">
          <button className={tab === "protokoll" ? "an" : ""} onClick={() => setTab("protokoll")}>
            {t("protokoll")} <span className="mono leise">{zeilen.length}</span>
          </button>
          <button className={tab === "fakten" ? "an" : ""} onClick={() => setTab("fakten")}>
            {en ? "Facts & chain" : "Fakten & Kette"}
          </button>
        </div>
        {tab === "protokoll" && zeilenAlle.length > zeilen.length && (
          <button className="insp-filter klein" onClick={() => setNurWichtig(false)}>
            {en ? `All (${zeilenAlle.length})` : `Alle (${zeilenAlle.length})`}
          </button>
        )}
        {tab === "protokoll" && !nurWichtig && (
          <button className="insp-filter klein" onClick={() => setNurWichtig(true)}>
            {en ? "Key only" : "Kompakt"}
          </button>
        )}
      </div>

      {tab === "protokoll" ? (
        <div className="prot-liste scroll" ref={box}>
          {!zeilen.length && <div className="leer">{t("protokoll.leer")}</div>}
          {zeilen.map((z, i) => (
            <div key={`${v.id}-${i}`} className={`prot ton-${zeilenTon(z.art)} ${i >= neuAb ? "frisch" : ""}`}>
              <span className="mono prot-zeit">{z.zeit}</span>
              <span className="mono prot-art">{z.art}</span>
              <span className="prot-text" title={ohneCodes(z.text)}>{ohneCodes(z.text).replace(/\{"[^]*\}/g, "{…}")}</span>
            </div>
          ))}
        </div>
      ) : (
        <div className="insp-fakten scroll">
          {hatKette && (
            <div className="insp-block">
              <div className="titel">{t("kette")}</div>
              <div className="kette">
                {k.gast_bis && <div><small>{t("kette.gast_bis")}</small><span className="mono">{datum(k.gast_bis, t.sprache)}</span></div>}
                {k.luecke_tage != null && <div><small>{t("kette.luecke")}</small><span className="mono">{k.luecke_tage} {t("kette.tage")}</span></div>}
                {k.naechste_anreise && <div className={k.anreise_gefaehrdet ? "gefahr" : ""}><small>{k.anreise_gefaehrdet ? t("kette.gefaehrdet") : t("kette.naechste")}</small><span className="mono">{datum(k.naechste_anreise, t.sprache)}</span></div>}
              </div>
            </div>
          )}
          {fakten.length > 0 && (
            <div className="insp-block">
              <div className="titel">{t("fakten")}</div>
              <ul className="fakten">{fakten.map((f, i) => <li key={i}>{ohneCodes(f)}</li>)}</ul>
            </div>
          )}
          {tagebuch.length > 0 && (
            <div className="insp-block">
              <div className="titel">{en ? "Extracted timeline" : "Tagebuch / Fakten-Verlauf"}</div>
              <div className="tb-liste">
                {tagebuch.map((e, i) => (
                  <div key={e.nr ?? i} className="tb-zeile">
                    <span className="mono leise">{uhrzeit(e.zeit)}</span>
                    <span className="mono fett">{ohneCodes(faktText(e.fakt, e.wert))}</span>
                    <span className="leise klein">{ohneCodes(e.absender || e.rolle || "")}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          {!hatKette && !fakten.length && !tagebuch.length && (
            <div className="leer">{en ? "No facts recorded yet." : "Noch keine Fakten erfasst."}</div>
          )}
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Gespräch (Voice + Folge-Chat durchgehend)

const TOOL_TEXT = {
  de: {
    identify_caller: "Anrufer erkannt", search_knowledge: "Wissen nachgeschlagen", get_reservation: "Buchung gelesen",
    create_case: "Vorgang gemeldet", move_cleaning: "Reinigung verschoben", relocate_guest: "Umzug geprüft",
    handle_emergency: "Notfall gemeldet", offer_goodwill: "Kulanz angefragt", inform_next_guest: "Nächsten Gast informiert",
    update_lexikon: "Wissen ergänzt", confirm_resolution: "Lösung / Entwarnung", send_access_code: "Zugang per SMS",
    create_job: "Auftrag an die Pipeline", check_availability: "Freie Wohnungen geprüft", check_cleaning_plan: "Reinigungsplan gelesen",
    get_lock_status: "Schloss geprüft", get_stay_context: "Aufenthalt gelesen", notify_person: "Person benachrichtigt",
    remote_unlock: "Tür aus der Ferne geöffnet", send_access_instructions_sms: "Zugang per SMS geschickt",
    switch_language: "Sprache gewechselt", end_call: "Gespräch beendet",
  },
  en: {
    identify_caller: "Caller identified", search_knowledge: "Looked up knowledge", get_reservation: "Read booking",
    create_case: "Case reported", move_cleaning: "Cleaning moved", relocate_guest: "Move checked",
    handle_emergency: "Emergency reported", offer_goodwill: "Goodwill requested", inform_next_guest: "Next guest informed",
    update_lexikon: "Knowledge added", confirm_resolution: "Resolution confirmed", send_access_code: "Access by SMS",
    create_job: "Job sent to the pipeline", check_availability: "Checked free flats", check_cleaning_plan: "Read cleaning plan",
    get_lock_status: "Checked lock", get_stay_context: "Read stay", notify_person: "Notified person",
    remote_unlock: "Unlocked remotely", send_access_instructions_sms: "Sent access by SMS",
    switch_language: "Switched language", end_call: "Call ended",
  },
};

function toolText(text, sprache) {
  const name = String(text || "").trim().split(/[\s({]/)[0];
  return TOOL_TEXT[sprache]?.[name] || TOOL_TEXT.de[name] || name.replace(/_/g, " ");
}

function Gespraech({ v }) {
  const { s, a } = useArbio();
  const t = useT();
  const en = t.sprache === "en";
  const box = useRef(null);

  const phone = useWebPhone({ onUpdate: () => a.neuLaden() });
  const [phoneInfo, setPhoneInfo] = useState(null);
  const [gastId, setGastId] = useState("");
  const [qrOffen, setQrOffen] = useState(false);
  const [chatCallId, setChatCallId] = useState(null);
  const [chatLaeuft, setChatLaeuft] = useState(false);
  // Startet standardmäßig mit einem komplett leeren Chat (für neuen Kunden/Fall), ohne alte S01-Nachrichten einzublenden.
  const [leererChat, setLeererChat] = useState(true);

  const liveServer = s.modus === "echt" || s.modus === "beispiel";

  useEffect(() => {
    if (!liveServer) return;
    let aus = false;
    telefonGaeste().then((d) => {
      if (aus || !d) return;
      setPhoneInfo(d);
      if (d.guests?.length && !gastId) setGastId(d.guests[0].id);
    });
    return () => { aus = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [liveServer]);

  useEffect(() => {
    if (s.anrufReihe.length === 0) setChatCallId(null);
  }, [s.anrufReihe.length]);

  const gaeste = phoneInfo?.guests || [];
  const gewaehlterGast = gaeste.find((g) => g.id === gastId) || gaeste[0] || null;
  const istNeuModus = !gewaehlterGast || gewaehlterGast.scenario === "NEU" || String(gewaehlterGast.id || "").startsWith("unknown-");
  const gastVorgaenge = useMemo(() => {
    if (!gewaehlterGast || String(gewaehlterGast.id || "").startsWith("unknown-")) return [];
    return s.liste.filter((x) => x.gast?.reservierung_id === gewaehlterGast.id && x.fallart !== "hinweis");
  }, [s.liste, gewaehlterGast]);

  // Alle Gespräche desselben Gastes (z. B. erst Telefonat, später Folge-Chat „oh geht doch!“) durchgehend anzeigen!
  const { zeilen, aktivAnruf, kopfWer } = useMemo(() => {
    const gewaehlteRid = gewaehlterGast && !String(gewaehlterGast.id || "").startsWith("unknown-") ? gewaehlterGast.id : null;
    const passendeIds = s.anrufReihe.filter((id) => {
      const c = s.anrufe[id];
      if (!c) return false;
      if (id === phone.callId || id === chatCallId) return true;
      if (!leererChat && gewaehlteRid && c.call?.reservation_id === gewaehlteRid) return true;
      return false;
    });
    if (!passendeIds.length) {
      // Im Leeren-Chat-Modus oder wenn ein anderer Gast gewählt ist: NIEMALS fremde Vorgangs-Nachrichten einblenden!
      const passtZuV = Boolean(v && gewaehlteRid && v.gast?.reservierung_id === gewaehlteRid);
      if (leererChat || istNeuModus || !passtZuV) {
        return { zeilen: [], aktivAnruf: null, kopfWer: gewaehlterGast?.name || null };
      }
      return { zeilen: eingaenge(v, s.protokoll), aktivAnruf: null, kopfWer: v.gast?.name || null };
    }
    const zusammen = [];
    passendeIds.forEach((id, idx) => {
      const c = s.anrufe[id];
      if (!c) return;
      if (passendeIds.length > 1) {
        const k = c.call?.channel === "text" ? t("gespraech.text") : c.call?.channel === "phone" ? t("gespraech.anruf") : t("gespraech.browser");
        zusammen.push({ rolle: "trenner", text: k, seq: `sep-${id}-${idx}` });
      }
      c.zeilen.forEach((z, j) => zusammen.push({ ...z, seq: `${id}-${z.seq ?? j}` }));
    });
    const letzter = s.anrufe[passendeIds[passendeIds.length - 1]];
    return {
      zeilen: zusammen,
      aktivAnruf: letzter,
      kopfWer: letzter?.call?.guest_name || gewaehlterGast?.name || null,
    };
  }, [s.anrufReihe, s.anrufe, s.protokoll, v, phone.callId, chatCallId, gewaehlterGast, leererChat, istNeuModus, t]);

  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [zeilen.length, chatLaeuft]);

  const neuerChat = async () => {
    if (chatCallId) await chatBeenden(chatCallId);
    setChatCallId(null);
    setLeererChat(true);
  };

  const telefonAktiv = phone.status !== "idle";
  const neuGaeste = gaeste.filter((g) => g.scenario === "NEU" || String(g.id || "").startsWith("unknown-"));
  const sitGaeste = gaeste.filter((g) => g.scenario !== "NEU" && !String(g.id || "").startsWith("unknown-"));

  return (
    <section className="gespraech">
      <div className="gs-kopf">
        <h2 className="titel" style={{ margin: 0 }}>{aktivAnruf ? t("gespraech") : (en ? "Guest chat & call" : "Gast-Chat & Anruf")}</h2>
        <div className="zeile" style={{ gap: 6 }}>
          {(aktivAnruf || telefonAktiv) && (
            <span className={`gs-status ${aktivAnruf?.aktiv || telefonAktiv ? "live" : ""}`}>
              <i />{telefonAktiv ? phone.elapsed : aktivAnruf?.aktiv ? t("gespraech.live") : t("gespraech.beendet")}
            </span>
          )}
          {liveServer && !telefonAktiv && (
            <button className="knopf klein" onClick={neuerChat} title={en ? "Start a clean blank chat" : "Komplett leeren neuen Chat starten"}>
              + {en ? "New chat" : "Neuer Chat"}
            </button>
          )}
        </div>
      </div>

      {liveServer && (
        <div className="gs-dock">
          {gaeste.length > 0 && (
            <select
              className="feld gs-gast-wahl"
              value={gastId}
              disabled={telefonAktiv}
              onChange={(e) => {
                const id = e.target.value;
                setGastId(id);
                if (chatCallId) { chatBeenden(chatCallId); setChatCallId(null); }
                const g = gaeste.find((x) => x.id === id);
                const neu = !g || g.scenario === "NEU" || String(id).startsWith("unknown-");
                setLeererChat(neu);
                if (!neu) {
                  const passend = s.liste.find((x) => x.gast?.reservierung_id === id && x.fallart !== "hinweis");
                  if (passend) a.waehlen(passend.id);
                }
              }}
              aria-label={en ? "Select guest" : "Gast wählen"}
            >
              {neuGaeste.length > 0 && (
                <optgroup label={en ? "New empty chat" : "Neuer leerer Chat"}>
                  {neuGaeste.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.scenario === "NEU" ? `+ Neuer Fall · ${g.name} (${g.detail.split("·")[0].trim()})` : `+ ${g.name} · ${g.detail}`}
                    </option>
                  ))}
                </optgroup>
              )}
              {sitGaeste.length > 0 && (
                <optgroup label={en ? "All 14 Arbio situations (S01–S14)" : "Alle 14 Arbio-Situationen (S01–S14)"}>
                  {sitGaeste.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.scenario} · {g.name} ({g.detail.split("·")[0].trim()})
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          )}
          {!istNeuModus && gastVorgaenge.length > 0 && (
            <div className="gs-gast-faelle">
              {gastVorgaenge.slice(0, 3).map((x) => (
                <button
                  key={x.id}
                  className={`gs-fall-pill ${s.auswahl === x.id ? "an" : ""}`}
                  onClick={() => { setLeererChat(false); a.waehlen(x.id); }}
                  title={`V${x.id} ${ohneCodes(x.titel)}`}
                >
                  <span className="mono">V{x.id}</span> {ohneCodes(x.titel)}
                </button>
              ))}
            </div>
          )}
          {!telefonAktiv ? (
            <div className="gs-dock-zeile">
              <button
                className="knopf klein dunkel gs-call-btn"
                onClick={() => phone.anrufen(gewaehlterGast, { elevenLabsBereit: Boolean(phoneInfo?.ready) })}
                title={phoneInfo?.ready
                  ? (en ? "Call Clara via neural voice (Gradium)" : "Clara direkt per Mikrofon anrufen (Gradium)")
                  : (en ? "Call Clara via browser voice" : "Clara direkt per Browser-Mikrofon anrufen")}
              >
                <svg viewBox="0 0 24 24" width="13" height="13" fill="currentColor" aria-hidden>
                  <path d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z" />
                </svg>
                {en ? "Call Clara" : "Anrufen"}
              </button>
              <button
                className={`knopf klein ${qrOffen ? "dunkel" : ""}`}
                onClick={() => setQrOffen((x) => !x)}
                title={en ? "Phone QR code" : "QR-Code fürs Handy"}
              >
                QR
              </button>
            </div>
          ) : (
            <div className="gs-call-live">
              <span className={`gs-call-dot ${phone.talking ? "spricht" : ""}`} />
              <span className="mono klein wachsen">
                {phone.status === "connecting" ? (en ? "Connecting …" : "Verbinde …")
                  : phone.status === "ringing" ? (en ? "Ringing …" : "Klingelt …")
                    : phone.talking ? `${phone.elapsed} · Clara` : phone.elapsed}
              </span>
              <button className={`knopf klein ${phone.muted ? "dunkel" : ""}`} onClick={phone.toggleMute}>
                {phone.muted ? (en ? "Muted" : "Stumm") : (en ? "Mute" : "Mikro")}
              </button>
              <button className="knopf klein gs-hang-btn" onClick={phone.auflegen}>
                {en ? "Hang up" : "Auflegen"}
              </button>
            </div>
          )}
          {phone.error && <div className="fehlerkasten klein" style={{ padding: "6px 8px" }}>{phone.error}</div>}
          {qrOffen && (
            <div className="gs-qr">
              <img src={`${basis()}/phone/qr.svg`} alt="QR-Code Web-Telefon" width="124" height="124" />
              <div className="klein leise">
                {en ? "Scan to call from your phone" : "Mit dem Handy scannen und anrufen"}
                {phoneInfo?.url && <div className="mono" style={{ marginTop: 2, wordBreak: "break-all" }}>{phoneInfo.url}</div>}
              </div>
            </div>
          )}
        </div>
      )}

      {kopfWer && (
        <div className="gs-wer">
          <span className="fett">{ohneCodes(kopfWer)}</span>
          <span className="leise"> · {aktivAnruf?.call?.channel === "phone" ? t("gespraech.anruf") : aktivAnruf?.call?.channel === "text" ? t("gespraech.text") : t("gespraech.browser")}</span>
        </div>
      )}

      <div className="gs-liste scroll" ref={box}>
        {!zeilen.length && !chatLaeuft && (
          <div className="leer">
            {liveServer
              ? (en ? "Start with Call Clara above — or write a chat message below." : "Oben direkt mit Clara telefonieren — oder unten per Chat schreiben (z. B. „oh geht doch!“).")
              : t("gespraech.leer")}
          </div>
        )}
        {zeilen.map((z, i) => <GsZeile key={z.seq ?? i} z={z} sprache={t.sprache} t={t} />)}
        {chatLaeuft && (
          <div className="gs-blase agent gs-denkt">
            <span className="lade hell" /> {en ? "Clara is replying …" : "Clara antwortet …"}
          </div>
        )}
      </div>

      <GastSchreiben
        v={v}
        a={a}
        t={t}
        liveServer={liveServer}
        gewaehlterGast={gewaehlterGast}
        chatCallId={chatCallId}
        setChatCallId={setChatCallId}
        laeuft={chatLaeuft}
        setLaeuft={setChatLaeuft}
      />
    </section>
  );
}

function GsZeile({ z, sprache, t }) {
  if (z.rolle === "trenner") {
    return <div className="gs-trenner mono"><span>{z.text}</span></div>;
  }
  if (z.rolle === "tool" || z.rolle === "system") {
    return (
      <div className="gs-tool">
        <i className="punkt lime" />
        <span>{z.rolle === "tool" ? toolText(z.text, sprache) : ohneCodes(z.text)}</span>
        {z.zeit && <span className="mono leise">{uhrzeit(z.zeit)}</span>}
      </div>
    );
  }
  const gast = z.rolle === "guest" || z.rolle === "gast" || z.rolle === "user";
  return (
    <div className={`gs-blase ${gast ? "gast" : "agent"}`}>
      <div className="gs-text">{ohneCodes(z.text)}</div>
      <div className="gs-fuss">{gast ? t("gespraech.gast") : t("gespraech.agent")}{z.zeit ? " · " : ""}<span className="mono">{uhrzeit(z.zeit)}</span></div>
    </div>
  );
}

function eingaenge(v, global = []) {
  if (!v) return [];
  const aus = [];
  const roh = (v.protokoll || []).map((x, i) => zeileLesen(x, i + 1));
  const gl = global || [];
  gl.forEach((z, i) => {
    const n = gl[i + 1];
    if (String(z.art).toUpperCase() === "EINGANG" && z.vorgang_id == null && n && n.vorgang_id === v.id
      && String(n.art).toUpperCase() === "ZUORDNEN" && !roh.some((r) => r.zeit === z.zeit && r.text === z.text)) roh.unshift(z);
  });
  roh.forEach((z, i) => {
    if (String(z.art).toUpperCase() === "EINGANG") {
      const m = z.text.match(/^\S+ von (.+?) \(([^)]+)\): (.*)$/s);
      const [wer, rolle, text] = m ? [m[1], m[2], m[3]] : [z.text.split(": ")[0], "", z.text.split(": ").slice(1).join(": ") || z.text];
      const istGast = rolle ? /gast|guest/i.test(rolle) : /gast|guest/i.test(wer) || wer === v.gast?.name;
      if (/^(system|uhr|pipeline)$/i.test(rolle) || /^(uhr|pipeline)$/i.test(wer) || /\((system|uhr)\)/i.test(z.text)) return;
      aus.push({ rolle: istGast ? "guest" : "system", text: istGast ? text : `${wer}: ${text}`, zeit: z.zeit, seq: `p${z.nr ?? i}` });
    }
  });
  for (const { ticket } of alleTickets(v.tickets)) {
    if (["nachricht", "angebot"].includes(ticket.aktion) && ["ausgefuehrt", "erledigt"].includes(ticket.status)) {
      const txt = ticket.text || ticket.ergebnis;
      if (txt) aus.push({ rolle: "agent", text: txt, zeit: ticket.gesendet_um || "", seq: `m-${ticket.id}` });
    }
  }
  const schonDa = new Set(aus.map((x) => `${uhrzeit(x.zeit)}`));
  (v.tagebuch || []).forEach((e) => {
    if (e.rolle === "gast" || ["system", "pipeline", "uhr"].includes(String(e.rolle).toLowerCase())
      || /^(pipeline|uhr)$/i.test(e.absender || "") || schonDa.has(uhrzeit(e.zeit))) return;
    aus.push({ rolle: "system", text: `${e.absender}: ${faktText(e.fakt, e.wert)}`, zeit: e.zeit, seq: `t${e.nr}` });
  });
  return aus.sort((x, y) => String(uhrzeit(x.zeit)).localeCompare(String(uhrzeit(y.zeit))));
}

function faktText(fakt, wert) {
  const w = String(wert ?? "");
  if (w.startsWith("[")) {
    try {
      const arr = JSON.parse(w);
      if (Array.isArray(arr)) return `${fakt.replace(/_/g, " ")}: ${arr.map((x) => String(x).replace(/_/g, " ")).join(", ")}`;
    } catch { /* egal */ }
  }
  if (w.startsWith("{")) {
    try {
      const o = JSON.parse(w);
      const teile = [o.art, o.wert, o.faellig && `bis ${o.faellig}`].filter(Boolean).map((x) => String(x).replace(/_/g, " "));
      return `${fakt.replace(/_/g, " ")}: ${teile.join(" ") || "…"}`;
    } catch {
      return `${fakt.replace(/_/g, " ")}`;
    }
  }
  return `${fakt.replace(/_/g, " ")} = ${w.replace(/_/g, " ")}`;
}

function GastSchreiben({ v, a, t, liveServer, gewaehlterGast, chatCallId, setChatCallId, laeuft, setLaeuft }) {
  const [text, setText] = useState("");
  const senden = async () => {
    const x = text.trim();
    if (!x || laeuft) return;
    setLaeuft(true);
    setText("");
    try {
      if (liveServer) {
        const res = await chatSenden({
          call_id: chatCallId || undefined,
          guest: gewaehlterGast?.id || "unknown-de",
          sim_now: !chatCallId ? gewaehlterGast?.sim_now || undefined : undefined,
          text: x,
        });
        if (res?.call_id) setChatCallId(res.call_id);
        await a.neuLaden();
      } else {
        const r = await a.signal({
          quelle: "chat", absender: v?.gast?.name || "Gast", rolle: "gast", text: x,
          reservierung_id: v?.gast?.reservierung_id, wohnung_id: v?.wohnung?.id, vorgang_id: v?.id,
        });
        if (!r) setText(x);
      }
    } catch (e) {
      a.melden("fehler", e?.message || String(e));
      setText(x);
    } finally {
      setLaeuft(false);
    }
  };
  return (
    <div className="gs-eingabe">
      <input className="feld wachsen" value={text} placeholder={t("gespraech.schreiben")} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && senden()} disabled={laeuft} />
      <button className="knopf dunkel" disabled={!text.trim() || laeuft} onClick={senden}>{laeuft ? <span className="lade hell" /> : t("gespraech.senden")}</button>
    </div>
  );
}
