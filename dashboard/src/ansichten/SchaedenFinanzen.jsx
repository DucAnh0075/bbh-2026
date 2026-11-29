// Schäden und Finanzen: Aufbau wie im ArbioOS-Dashboard (Kennzahlen, AI-Karte, Kosten pro Wohnung, Wer zahlt,
// Schadenstabelle), gefüllt aus den echten Pipeline-Vorgängen. Finanzbuch und Lager bleiben als eigene Reiter.
import { useMemo, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { alleTickets } from "../daten/normalisieren.js";
import { useT } from "../i18n.js";
import { euro, lesbar, ohneCodes, uhrzeit } from "../format.js";
import Buecher from "./Buecher.jsx";
import "./schaeden.css";

const SCHADEN = new Set(["defekt", "gebaeude", "befall", "ursache"]);
const ZAHLER = ["Eigentümer", "Hausverwaltung", "Arbio", "Kaution Gast"];
const ZAHLER_TON = { Eigentümer: "green", Hausverwaltung: "amber", Arbio: "darkGreen", "Kaution Gast": "pink" };
const ZAHLER_EN = { Eigentümer: "Owner", Hausverwaltung: "Building mgmt", Arbio: "Arbio", "Kaution Gast": "Guest deposit" };
const OFFEN = new Set(["offen", "wartet", "versendet", "angenommen", "in_arbeit", "wartet_freigabe", "ausgefuehrt"]);

const stadtVon = (v) => (String(v?.wohnung?.haus || "").startsWith("7002") ? "Wien" : "Berlin");

function tickets(v) {
  return alleTickets(v.tickets || []).map((x) => x.ticket);
}

/** Was der Fall kostet: gebucht, sonst zugesagt, sonst wartende Freigaben, sonst der gewählte Weg. Lager = 0 €. */
function kosten(v) {
  if (v.lager_widget) return 0;
  const f = v.finanzen || {};
  if (Number(f.gebucht_eur) > 0) return Number(f.gebucht_eur);
  if (Number(f.zugesagt_eur) > 0) return Number(f.zugesagt_eur);
  const frei = (v.freigaben_offen || []).reduce((n, x) => n + (Number(x.betrag_eur) || 0), 0);
  if (frei > 0) return frei;
  const gewaehlt = (v.weg?.kostenkarte || []).find((k) => k.gewaehlt);
  if (gewaehlt && v.status !== "erledigt") return Number(gewaehlt.betrag_eur) || 0;
  return 0;
}

/** Wer zahlt, nach den Regeln aus HOW_WE_WORK / AI-Policy (Haus → Hausverwaltung, Lager/Kulanz → Arbio). */
function zahler(v) {
  if (v.lager_widget) return "Arbio";
  if (v.fallart === "gebaeude" || v.umfang === "haus") return "Hausverwaltung";
  if (/storno|hotel|umzug|entschaedigung/.test(String(v.weg?.aktuell || ""))) return "Arbio";
  return "Eigentümer";
}

function wer(v) {
  const ts = tickets(v);
  const hw = ts.find((t) => t.aktion === "auftrag" && t.abteilung === "handwerker");
  const t = hw || ts.find((x) => x.aktion === "auftrag") || ts.find((x) => OFFEN.has(x.status));
  if (!t) return "–";
  return lesbar(t.an && t.an !== t.abteilung ? t.an : t.abteilung);
}

function status(v, en) {
  if (v.status === "erledigt") return { ton: "done", text: en ? "Done" : "Erledigt" };
  if ((v.freigaben_offen || []).length) return { ton: "approval", text: en ? "Approval" : "Freigabe" };
  const hw = tickets(v).find((t) => t.aktion === "auftrag" && t.abteilung === "handwerker" && OFFEN.has(t.status));
  const zeit = uhrzeit(hw?.frist);
  if (zeit) return { ton: v.dringlichkeit?.reparatur === "dringend" ? "urgent" : "progress", text: `${en ? "Today" : "Heute"} ${zeit}` };
  return { ton: "progress", text: en ? "Open" : "Offen" };
}

function loesung(v, t) {
  if (v.lager_widget) return `${v.lager_widget.teil || ""} ${t.sprache === "en" ? "from stock" : "aus dem Lager"}`.trim();
  const w = v.weg?.aktuell;
  return w ? t.w("weg", w) : "–";
}

export default function SchaedenFinanzen() {
  const { s } = useArbio();
  const t = useT();
  const en = t.sprache === "en";
  const TABS = en ? ["Damages", "Ledger", "Stock"] : ["Schäden", "Finanzbuch", "Lager"];
  const STAEDTE = en ? ["All", "Berlin", "Wien"] : ["Alle", "Berlin", "Wien"];
  const [tab, setTab] = useState(0);
  const [stadt, setStadt] = useState(0);

  const d = useMemo(() => {
    const alle = Object.values(s.vorgaenge || {}).filter((v) => SCHADEN.has(v.fallart));
    const inStadt = (v) => stadt === 0 || stadtVon(v) === STAEDTE[stadt];
    const faelle = alle.filter(inStadt).map((v) => ({ v, kosten: kosten(v), zahler: zahler(v) }));
    const offen = faelle.filter((x) => x.v.status !== "erledigt");
    const proWohnung = new Map();
    faelle.forEach((x) => {
      const name = ohneCodes(x.v.wohnung?.name || (en ? "Building" : "Haus"));
      const e = proWohnung.get(name) || { name, kosten: 0, n: 0 };
      e.kosten += x.kosten;
      e.n += 1;
      proWohnung.set(name, e);
    });
    const wohnungen = [...proWohnung.values()].sort((a, b) => b.kosten - a.kosten);
    const zahlerSumme = ZAHLER.map((p) => ({ p, v: faelle.filter((x) => x.zahler === p).reduce((n, x) => n + x.kosten, 0) }))
      .filter((x) => x.v > 0);
    const buchungen = Object.values(s.vorgaenge || {}).flatMap((v) => v.finanzen?.buchungen || []);
    const storniert = buchungen.filter((b) => b.bezug).reduce((n, b) => n + Math.abs(Number(b.betrag_eur) || 0), 0);
    const freigabe = offen.reduce((n, x) => n + (x.v.freigaben_offen || []).reduce((m, f) => m + (Number(f.betrag_eur) || 0), 0), 0);
    return {
      faelle, offen, wohnungen, zahlerSumme,
      kostenOffen: offen.reduce((n, x) => n + x.kosten, 0),
      ausLager: faelle.filter((x) => x.v.lager_widget).length,
      storniert, freigabe,
      groesster: [...faelle].sort((a, b) => b.kosten - a.kosten)[0],
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.vorgaenge, stadt, en]);

  return (
    <div className="sf-seite">
      <header className="sf-kopf">
        <h1>{en ? "Damages and finance" : "Schäden und Finanzen"}</h1>
        <p>{en ? "What is broken, how it gets fixed, what it costs and what is already in stock"
          : "Was kaputt ist, wie es behoben wird, was es kostet und was schon auf Lager liegt"}</p>
      </header>
      <div className="sf-inhalt">
        <div className="sf-filter">
          <Segmente items={TABS} wert={tab} onWahl={setTab} soft />
          {tab === 0 && <Segmente items={STAEDTE} wert={stadt} onWahl={setStadt} />}
        </div>

        {tab === 0 && (
          <>
            <div className="sf-ueberblick">
              <div className="sf-kpis">
                <Kpi label={en ? "Open damages" : "Offene Schäden"} wert={d.offen.length}
                  detail={(() => {
                    const n = new Set(d.offen.map((x) => x.v.wohnung?.name)).size;
                    return en ? `${n} ${n === 1 ? "apartment" : "apartments"} affected` : `${n} ${n === 1 ? "Wohnung" : "Wohnungen"} betroffen`;
                  })()} />
                <Kpi label={en ? "Open cost" : "Kosten offen"} wert={euro(d.kostenOffen)}
                  detail={d.freigabe ? `${en ? "of which" : "davon"} ${euro(d.freigabe)} ${en ? "awaiting approval" : "wartet auf Freigabe"}` : (en ? "nothing awaiting approval" : "keine Freigabe offen")} />
                <Kpi label={en ? "From stock" : "Aus dem Lager"} wert={d.ausLager} positiv
                  detail={en ? "▲ stock before purchase · 0 € buy" : "▲ Lager vor Einkauf · 0 € Kauf"} />
                <Kpi label={en ? "Cancelled" : "Storniert"} wert={euro(d.storniert)} badge={en ? "Reversal" : "Rückbau"}
                  detail={en ? "Reversals next to their original" : "Gegenbuchung neben dem Original"} />
              </div>
              <section className="sf-ai">
                <h2><span className="sf-ai-a">A</span>{en ? "Finance. At a glance." : "Finanzen. Auf einen Blick."}</h2>
                <div className="sf-ai-zeilen">
                  {d.groesster && d.groesster.kosten > 0 ? (
                    <>
                      <span>{en ? "Result" : "Ergebnis"}</span>
                      <span>{ohneCodes(d.groesster.v.titel)} {en ? "in" : "in"} {ohneCodes(d.groesster.v.wohnung?.name || "")} {en ? "is the largest item at" : "ist mit"} {euro(d.groesster.kosten)}{en ? "." : " der größte Posten."}</span>
                      <span>{en ? "Why" : "Warum"}</span>
                      <span>{lesbar(d.groesster.v.weg?.grund || d.groesster.v.dringlichkeit?.grund || "–")}</span>
                    </>
                  ) : (
                    <>
                      <span>{en ? "Result" : "Ergebnis"}</span>
                      <span>{d.faelle.length ? (en ? "No costs so far." : "Bisher keine Kosten.") : (en ? "No damages reported yet." : "Noch keine Schäden gemeldet.")}</span>
                    </>
                  )}
                  <span>{en ? "ArbioOS takes care" : "ArbioOS kümmert sich"}</span>
                  <span>{d.ausLager
                    ? (en ? `${d.ausLager}× from stock instead of buying new.` : `${d.ausLager}× aus dem Lager statt aus dem Einkauf.`)
                    : (en ? "Checks the warehouse before anything is bought." : "Prüft das Lager, bevor etwas gekauft wird.")}
                    {d.offen.some((x) => (x.v.freigaben_offen || []).length) ? (en ? " Approvals wait with the leads." : " Freigaben liegen beim Lead.") : ""}</span>
                </div>
              </section>
            </div>

            <div className="sf-reihe">
              <section className="dashboard-card sf-karte">
                <Kopf titel={en ? "Cost per apartment" : "Kosten pro Wohnung"}
                  unter={en ? "Open and done today, the more expensive the warmer" : "Offen und heute erledigt, je teurer desto wärmer"} />
                {d.wohnungen.length === 0 ? <p className="sf-leer">{en ? "No damages yet." : "Noch keine Schäden."}</p> : (
                  <div className="sf-kostenzeilen">
                    {d.wohnungen.map((w) => {
                      const max = Math.max(1, ...d.wohnungen.map((x) => x.kosten));
                      return (
                        <div className="sf-kostenzeile" key={w.name}>
                          <span className="abschneiden">{w.name}</span>
                          <span className="sf-balken"><span style={{ width: `${(w.kosten / max) * 100}%`, background: waerme(w.kosten, max) }} /></span>
                          <span>{euro(w.kosten)}</span>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>
              <section className="dashboard-card sf-karte">
                <Kopf titel={en ? "Who pays" : "Wer zahlt"} unter={en ? "By Lexikon and AI policy" : "Nach Lexikon und AI-Policy"}>
                  <div className="sf-summe"><span>{en ? "Total" : "Summe"}</span><strong>{euro(d.zahlerSumme.reduce((n, x) => n + x.v, 0))}</strong></div>
                </Kopf>
                <Donut teile={d.zahlerSumme} />
                <div className="sf-zahler">
                  {d.zahlerSumme.map((x) => (
                    <div key={x.p}><span className={`sf-punkt ton-${ZAHLER_TON[x.p]}`} />{en ? ZAHLER_EN[x.p] : x.p}<span className="sf-rechts">{euro(x.v)}</span></div>
                  ))}
                </div>
              </section>
            </div>

            <section className="dashboard-card">
              <Kopf titel={en ? "Damages per apartment" : "Schäden pro Wohnung"}>
                <span className="sf-anzahl">{d.faelle.length} {en ? "entries" : "Einträge"}</span>
              </Kopf>
              {d.faelle.length === 0 ? <p className="sf-leer">{en ? "As soon as a guest reports a defect it shows up here." : "Sobald ein Gast einen Defekt meldet, steht er hier."}</p> : (
                <div className="sf-scroll">
                  <table className="sf-tabelle">
                    <thead>
                      <tr>
                        <th>{en ? "Apartment" : "Wohnung"}</th><th>{en ? "Problem" : "Problem"}</th><th>{en ? "Solution" : "Lösung"}</th>
                        <th>{en ? "Who" : "Wer"}</th><th className="rechts">{en ? "Cost" : "Kosten"}</th><th className="rechts">Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.faelle
                        .slice()
                        .sort((a, b) => String(a.v.wohnung?.name || "").localeCompare(String(b.v.wohnung?.name || "")) || a.v.id - b.v.id)
                        .map((x, i, liste) => {
                          const st = status(x.v, en);
                          const erste = i === 0 || liste[i - 1].v.wohnung?.name !== x.v.wohnung?.name;
                          return (
                            <tr key={x.v.id} className={erste ? "gruppe" : ""}>
                              <td>{erste ? ohneCodes(x.v.wohnung?.name || "–") : ""}</td>
                              <td className="umbruch"><strong>{ohneCodes(x.v.titel)}</strong><small>V{x.v.id} · {t.w("fallart", x.v.fallart)}</small></td>
                              <td className="umbruch">{loesung(x.v, t)}{x.v.lager_widget && <small className="positiv">{en ? "from" : "aus"} {en ? "stock" : "Lager"} {x.v.lager_widget.region || ""}, 0 € {en ? "purchase" : "Kauf"}</small>}</td>
                              <td className="umbruch">{wer(x.v)}</td>
                              <td className="rechts">{euro(x.kosten)}<small>{en ? ZAHLER_EN[x.zahler] : x.zahler}</small></td>
                              <td className="rechts"><span className={`status-pill pill-${st.ton}`}>{st.text}</span></td>
                            </tr>
                          );
                        })}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}

        {tab === 1 && <Buecher nur="finanzen" />}
        {tab === 2 && <Buecher nur="lager" />}
      </div>
    </div>
  );
}

export function Segmente({ items, wert, onWahl, soft = false }) {
  return (
    <div className={`segmented ${soft ? "segmented-soft" : ""}`} role="group">
      {items.map((x, i) => (
        <button type="button" key={x} className="portal-segment" data-active={wert === i} aria-pressed={wert === i} onClick={() => onWahl(i)}>{x}</button>
      ))}
    </div>
  );
}

export function Kpi({ label, wert, detail, badge, positiv }) {
  return (
    <section className="dashboard-card sf-kpi">
      <div className="sf-kpi-label"><span>{label}</span>{badge && <span className="sf-badge">{badge}</span>}</div>
      <div className="sf-kpi-wert">{wert}</div>
      <div className={`sf-kpi-detail ${positiv ? "positiv" : ""}`}>{detail}</div>
    </section>
  );
}

export function Kopf({ titel, unter, children }) {
  return (
    <div className="sf-kartenkopf">
      <div><h2>{titel}</h2>{unter && <p>{unter}</p>}</div>
      {children}
    </div>
  );
}

export function Donut({ teile }) {
  const summe = teile.reduce((n, x) => n + x.v, 0);
  const r = 80;
  const u = 2 * Math.PI * r;
  let start = 0;
  return (
    <div className="sf-donut">
      <svg viewBox="0 0 200 200" aria-hidden="true">
        <circle cx="100" cy="100" r={r} fill="none" stroke="var(--secondary)" strokeWidth="14" />
        {summe > 0 && teile.map((x) => {
          const laenge = (x.v / summe) * u;
          const luecke = teile.length > 1 ? 6 : 0;
          const el = (
            <circle key={x.p} cx="100" cy="100" r={r} fill="none" className={`ton-${x.ton || ZAHLER_TON[x.p]}`} stroke="var(--tone)"
              strokeWidth="14" strokeLinecap="round" strokeDasharray={`${Math.max(0, laenge - luecke)} ${u}`}
              strokeDashoffset={-start} transform="rotate(-90 100 100)" />
          );
          start += laenge;
          return el;
        })}
      </svg>
      <span className="sf-donut-mitte">{euro(summe)}</span>
    </div>
  );
}

// Pastellskala wie im ArbioOS-Dashboard: grün → orange → rot, je teurer desto wärmer.
function waerme(wert, max) {
  const t = max <= 0 ? 0 : Math.min(1, wert / max);
  const stops = [[0.93, 0.05, 140], [0.88, 0.09, 120], [0.86, 0.1, 75], [0.8, 0.12, 50], [0.72, 0.13, 25]];
  const idx = t * (stops.length - 1);
  const i = Math.floor(idx);
  const f = idx - i;
  const a = stops[i];
  const b = stops[Math.min(i + 1, stops.length - 1)];
  const mix = (k) => a[k] + (b[k] - a[k]) * f;
  return `oklch(${mix(0).toFixed(3)} ${mix(1).toFixed(3)} ${mix(2).toFixed(0)})`;
}
