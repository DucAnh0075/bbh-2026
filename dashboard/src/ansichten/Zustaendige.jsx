// Zuständige: wer für welche Wohnung und welches Gewerk zuständig ist, Aufbau wie im ArbioOS-Dashboard.
// Daten: /api/ops/zustaendige (Lexikon/Datenpaket + Kontakte der AI aus der Pipeline).
import { useEffect, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { opsZustaendige } from "../daten/api.js";
import { useT } from "../i18n.js";
import { Icon } from "../komponenten/Icons.jsx";
import { Donut, Kopf, Kpi, Segmente } from "./SchaedenFinanzen.jsx";
import "./schaeden.css";
import "./kalender.css";

const ICON = { reinigung: "broom", fieldops: "user", heizung: "flame", sanitaer: "droplet", elektro: "zap",
  hausverwaltung: "building", pm: "users" };
const GRUPPEN = ["Partner", "Arbio-Team", "Hausverwaltung", "Eigentümer", "Extern"];
const GRUPPEN_EN = { Partner: "Partners", "Arbio-Team": "Arbio team", Hausverwaltung: "Building mgmt", "Eigentümer": "Owners", Extern: "External" };
const KANAL_TON = ["green", "pink", "darkGreen", "amber"];

export default function Zustaendige() {
  const { s } = useArbio();
  const t = useT();
  const en = t.sprache === "en";
  const [d, setD] = useState(null);
  const [fehler, setFehler] = useState(null);
  const [tab, setTab] = useState(0);
  const [stadt, setStadt] = useState(0);
  useEffect(() => {
    let aus = false;
    opsZustaendige().then((x) => !aus && setD(x)).catch((e) => !aus && setFehler(e?.message || String(e)));
    return () => { aus = true; };
  }, [s.version]);

  const TABS = [en ? "Per apartment" : "Pro Wohnung", ...GRUPPEN.map((g) => (en ? GRUPPEN_EN[g] : g))];
  const STAEDTE = en ? ["All", "Berlin", "Wien"] : ["Alle", "Berlin", "Wien"];
  const inStadt = (x) => stadt === 0 || (x.stadt || x.region || "") === STAEDTE[stadt] || !(x.stadt || x.region);
  const kontakte = d?.kontakte || 0;
  const bestaetigt = d?.bestaetigt || 0;
  const quote = kontakte ? Math.round((bestaetigt / kontakte) * 100) : 0;
  const kanaele = (d?.kanaele || []).filter((k) => k.wert > 0);
  const gruppe = tab > 0 ? GRUPPEN[tab - 1] : null;
  const personen = (d?.personen || []).filter((p) => p.gruppe === gruppe && inStadt(p));

  return (
    <div className="sf-seite">
      <header className="sf-kopf">
        <h1>{en ? "Responsible" : "Zuständige"}</h1>
        <p>{en ? "Who is responsible for which apartment and trade. The AI contacts everyone itself."
          : "Wer für welche Wohnung und welches Gewerk zuständig ist. Die AI kontaktiert alle selbst."}</p>
      </header>
      <div className="sf-inhalt">
        <div className="sf-filter">
          <Segmente items={TABS} wert={tab} onWahl={setTab} soft />
          <Segmente items={STAEDTE} wert={stadt} onWahl={setStadt} />
        </div>
        {fehler && <div className="fehlerkasten">{fehler}</div>}
        {!d && !fehler && <div className="leer"><span className="lade" /> {en ? "Loading …" : "Wird geladen …"}</div>}

        {d && (
          <>
            <div className="sf-ueberblick">
              <div className="sf-kpis">
                <Kpi label={en ? "AI contacts today" : "Kontakte der AI heute"} wert={kontakte} positiv detail={en ? "▲ none of them manual" : "▲ keiner davon manuell"} />
                <Kpi label={en ? "Confirmed" : "Bestätigt"} wert={<>{bestaetigt}<small className="sf-klein"> {en ? "of" : "von"} {kontakte}</small></>}
                  detail={`${quote} % ${en ? "have already reported back" : "haben schon zurückgemeldet"}`} />
                <Kpi label={en ? "Apartments covered" : "Wohnungen abgedeckt"} wert={d.wohnungen.length}
                  detail={en ? "every trade has a named person" : "jedes Gewerk hat eine feste Person"} />
                <Kpi label={en ? "Open questions" : "Offene Rückfragen"} wert={d.rueckfragen.length}
                  detail={d.rueckfragen.slice(0, 4).join(", ") || (en ? "none" : "keine")} />
              </div>
              <section className="sf-ai">
                <h2><span className="sf-ai-a">A</span>{en ? "Responsible. At a glance." : "Zuständige. Auf einen Blick."}</h2>
                <div className="sf-ai-zeilen">
                  <span>{en ? "Result" : "Ergebnis"}</span>
                  <span>{bestaetigt} {en ? "of" : "von"} {kontakte} {en ? "contacts have already confirmed." : "Kontakten haben schon zugesagt."}</span>
                  <span>{en ? "Why" : "Warum"}</span>
                  <span>{en ? "The AI contacts the right person per apartment and follows up until someone confirms." : "Die AI kontaktiert die richtige Person pro Wohnung und fragt nach, bis jemand zusagt."}</span>
                  <span>{en ? "ArbioOS takes care" : "ArbioOS kümmert sich"}</span>
                  <span>{d.rueckfragen.length
                    ? `${en ? "Follows up with" : "Fasst nach bei"} ${d.rueckfragen.slice(0, 3).join(", ")}.`
                    : (en ? "No open questions right now." : "Gerade keine offenen Rückfragen.")}</span>
                </div>
              </section>
            </div>

            <section className="dashboard-card">
              {tab === 0 ? (
                <>
                  <Kopf titel={en ? "Responsibility per apartment" : "Zuständigkeit pro Wohnung"} unter={en ? "From the Lexikon" : "Aus dem Lexikon"}>
                    <span className="sf-anzahl">{en ? "Rules of each person are in their group's tab" : "Regeln der Personen stehen im Tab der Gruppe"}</span>
                  </Kopf>
                  <div className="zu-raster">
                    {d.wohnungen.filter(inStadt).map((w) => (
                      <div className="zu-karte" key={w.id}>
                        <div className="zu-kopf"><strong>{w.name}</strong><small>{w.stadt}</small></div>
                        {w.rollen.map((r) => (
                          <div className="zu-zeile" key={r.key}>
                            <Icon name={ICON[r.key] || "user"} size={13} /><span>{r.label}</span>
                            <strong>{r.name}{r.zusatz ? <small className="leise"> · {r.zusatz}</small> : null}</strong>
                          </div>
                        ))}
                        {w.eigentuemer?.name && (
                          <div className="zu-eigentuemer">
                            <span>{en ? "Owner" : "Eigentümer"}</span><strong>{w.eigentuemer.name}</strong>
                            {w.eigentuemer.regel && <small>{w.eigentuemer.regel}</small>}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <>
                  <Kopf titel={TABS[tab]} unter={gruppe === "Eigentümer"
                    ? (en ? "Owners only hear from us through property management" : "Eigentümer hören nur über das Property Management von uns")
                    : (en ? "How the AI reaches them" : "Wie die AI sie erreicht")}>
                    <span className="sf-anzahl">{personen.length} {en ? "entries" : "Einträge"}</span>
                  </Kopf>
                  <div className="sf-scroll">
                    <table className="sf-tabelle">
                      <thead><tr><th>Name</th><th>{en ? "Role" : "Rolle"}</th><th>Region</th><th>{en ? "Reachable" : "Erreichbar"}</th><th>{en ? "Languages" : "Sprachen"}</th></tr></thead>
                      <tbody>
                        {personen.map((p) => (
                          <tr key={p.name}>
                            <td className="umbruch"><strong>{p.name}</strong></td>
                            <td className="umbruch">{p.rolle}</td>
                            <td>{p.region || "–"}</td>
                            <td className="umbruch">{p.erreichbar || "–"}</td>
                            <td>{(p.sprachen || []).join(", ") || "–"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </section>

            <div className="sf-reihe zu-reihe">
              <section className="dashboard-card sf-karte">
                <Kopf titel={en ? "Contacts by channel" : "Kontakte nach Kanal"} unter={en ? "Today" : "Heute"}>
                  <div className="sf-summe"><span>{en ? "Confirmed" : "Bestätigt"}</span><strong>{quote} %</strong></div>
                </Kopf>
                <Donut teile={kanaele.map((k, i) => ({ p: k.label, v: k.wert, ton: KANAL_TON[i % KANAL_TON.length] }))} />
                <div className="sf-zahler">
                  {kanaele.map((k, i) => (
                    <div key={k.label}><span className={`sf-punkt ton-${KANAL_TON[i % KANAL_TON.length]}`} />{k.label}<span className="sf-rechts">{k.wert}</span></div>
                  ))}
                </div>
              </section>
              <section className="dashboard-card sf-karte">
                <Kopf titel={en ? "Confirmation rate" : "Bestätigungsquote"} unter={en ? "A contact only counts once the person has reported back" : "Ein Kontakt zählt erst, wenn die Person zurückgemeldet hat"} />
                <div className="zu-quote">
                  <div><div className="gross">{quote} %</div><small>{en ? "of contacts have confirmed" : "der Kontakte haben bestätigt"}</small></div>
                  <div style={{ textAlign: "right" }}><small>{en ? "Target" : "Ziel"}</small><strong style={{ fontSize: 21, fontWeight: 400 }}>90 %</strong></div>
                </div>
                <div className="zu-balken"><span className="sf-balken"><span style={{ width: `${quote}%`, background: "var(--chart-green)" }} /></span><span>{en ? "Confirmed" : "Bestätigt"} {bestaetigt}</span></div>
                <div className="zu-balken"><span className="sf-balken"><span style={{ width: `${100 - quote}%`, background: "var(--chart-amber)" }} /></span><span>{en ? "Open" : "Offen"} {kontakte - bestaetigt}</span></div>
              </section>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
