// Kalender: wer wann in welche Wohnung kommt (Gäste, Reinigung, Technik, Field Ops), Aufbau wie im
// ArbioOS-Dashboard. Daten: /api/ops/kalender (Datenpaket + offene Pipeline-Aufträge mit Frist).
import { useEffect, useMemo, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { opsKalender } from "../daten/api.js";
import { useT } from "../i18n.js";
import { Icon } from "../komponenten/Icons.jsx";
import { Kopf, Segmente } from "./SchaedenFinanzen.jsx";
import "./schaeden.css";
import "./kalender.css";

const START = 6;
const ENDE = 24;
const ARTEN = ["reinigung", "technik", "fieldops", "anreise", "abreise", "freigabe"];
const ART_DE = { reinigung: "Reinigung", technik: "Technik", fieldops: "Field Ops", anreise: "Anreise", abreise: "Abreise", freigabe: "Wartet auf Freigabe" };
const ART_EN = { reinigung: "Cleaning", technik: "Technician", fieldops: "Field Ops", anreise: "Arrival", abreise: "Departure", freigabe: "Awaiting approval" };

function useDaten() {
  const { s } = useArbio();
  const [d, setD] = useState(null);
  const [fehler, setFehler] = useState(null);
  useEffect(() => {
    let aus = false;
    opsKalender().then((x) => !aus && setD(x)).catch((e) => !aus && setFehler(e?.message || String(e)));
    return () => { aus = true; };
  }, [s.version]);
  return { d, fehler };
}

const pos = (h) => `${((Math.max(START, Math.min(ENDE, h)) - START) / (ENDE - START)) * 100}%`;

export default function Kalender({ gehe }) {
  const { a } = useArbio();
  const t = useT();
  const en = t.sprache === "en";
  const ART = en ? ART_EN : ART_DE;
  const { d, fehler } = useDaten();
  const [ansicht, setAnsicht] = useState(0);
  const [stadt, setStadt] = useState(0);
  const [wahl, setWahl] = useState(null);
  const STAEDTE = en ? ["All", "Berlin", "Wien"] : ["Alle", "Berlin", "Wien"];

  const wohnungen = useMemo(
    () => (d?.wohnungen || []).filter((w) => stadt === 0 || w.stadt === STAEDTE[stadt]),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [d, stadt],
  );
  const name = (id) => (d?.wohnungen || []).find((w) => w.id === id)?.name || id;
  const termine = (d?.termine || []).filter((x) => wohnungen.some((w) => w.id === x.wohnung));
  const naechste = termine.filter((x) => x.ende >= (d?.jetzt_stunde || 0)).sort((x, y) => x.start - y.start);

  const datum = d ? new Date(`${d.tag}T12:00:00`).toLocaleDateString(en ? "en-GB" : "de-DE", { weekday: "long", day: "numeric", month: "long" }) : "";
  const jetzt = d ? String(d.jetzt).slice(11, 16) : "";
  const stunden = Array.from({ length: (ENDE - START) / 2 + 1 }, (_, i) => START + i * 2);

  const oeffneFall = (vid) => { a.waehlen(vid); gehe?.("live"); };

  return (
    <div className="sf-seite">
      <header className="sf-kopf">
        <h1>{en ? "Calendar" : "Kalender"}</h1>
        <p>{en ? "Who comes to which apartment when: guests, cleaning, technicians, field ops" : "Wer wann in welche Wohnung kommt: Gäste, Reinigung, Technik, Field Ops"}</p>
      </header>
      <div className="sf-inhalt">
        <div className="sf-filter">
          <Segmente items={en ? ["Today", "Week"] : ["Heute", "Woche"]} wert={ansicht} onWahl={setAnsicht} soft />
          <Segmente items={STAEDTE} wert={stadt} onWahl={setStadt} />
          <div className="kal-legende">
            {ARTEN.filter((x) => x !== "abreise").map((k) => <span key={k}><i className={`ev-${k}`} />{ART[k]}</span>)}
          </div>
        </div>

        {fehler && <div className="fehlerkasten">{fehler}</div>}
        {!d && !fehler && <div className="leer"><span className="lade" /> {en ? "Loading …" : "Wird geladen …"}</div>}

        {d && ansicht === 0 && (
          <section className="dashboard-card kal-karte">
            <Kopf titel={datum} unter={en ? "The agent books every visit itself and gets the confirmation" : "Alle Termine bucht der Agent selbst und holt die Zusage ein"}>
              <span className="sf-anzahl">{en ? "now" : "jetzt"} {jetzt}</span>
            </Kopf>
            <div className="kal">
              <div className="kal-zeile kal-kopfzeile">
                <span />
                <div className="kal-stunden">{stunden.map((h) => <span key={h} style={{ left: pos(h) }}>{String(h % 24).padStart(2, "0")}:00</span>)}</div>
              </div>
              {wohnungen.map((w) => (
                <div className="kal-zeile" key={w.id}>
                  <div className="kal-wohnung"><strong>{w.kurz}</strong><small>{w.stadt}</small></div>
                  <div className="kal-spur">
                    {stunden.map((h) => <i key={h} className="kal-raster" style={{ left: pos(h) }} />)}
                    <i className="kal-jetzt" style={{ left: pos(d.jetzt_stunde) }} />
                    {termine.filter((x) => x.wohnung === w.id).map((x) => (
                      <button type="button" key={x.id} className={`kal-ev ev-${x.art} ${x.live ? "ist-live" : ""}`}
                        data-active={wahl?.id === x.id} title={`${x.von} ${x.titel} · ${x.wer || ""}`}
                        style={{ left: pos(x.start), width: `calc(${pos(x.ende)} - ${pos(x.start)})` }}
                        onClick={() => setWahl(x)}>
                        <span>{x.art === "reinigung" || x.art === "anreise" || x.art === "abreise" ? ART[x.art] : x.titel}</span>
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
            {wahl ? (
              <div className="kal-detail">
                <div className="kal-detail-kopf">
                  <span className={`kal-punkt ev-${wahl.art}`} />
                  <div><strong>{wahl.titel}</strong><small>{name(wahl.wohnung)} · {wahl.von} {en ? "to" : "bis"} {wahl.bis}</small></div>
                  <span className={`status-pill ${wahl.status === "Freigabe" ? "pill-approval" : wahl.status === "offen" ? "pill-muted" : "pill-done"}`}>{wahl.status}</span>
                </div>
                <div className="kal-detail-raster">
                  <div><span className="kal-label">{en ? "Who" : "Wer"}</span><p>{wahl.wer || "–"}</p></div>
                  <div><span className="kal-label">{en ? "Type" : "Art"}</span><p>{ART[wahl.art]}{wahl.live ? (en ? " · from the live pipeline" : " · aus der Live-Pipeline") : ""}</p></div>
                  {wahl.vorgang_id != null && (
                    <div className="voll"><button type="button" className="knopf klein" onClick={() => oeffneFall(wahl.vorgang_id)}>
                      <Icon name="arrow" size={13} /> {en ? "Open case" : "Fall öffnen"} V{wahl.vorgang_id}
                    </button></div>
                  )}
                </div>
              </div>
            ) : (
              <div className="kal-detail leer-hinweis">{en ? "Click an appointment to see details and the case behind it." : "Auf einen Termin klicken, um Details und den Fall dahinter zu sehen."}</div>
            )}
          </section>
        )}

        {d && ansicht === 1 && (
          <section className="dashboard-card kal-karte">
            <Kopf titel={`${en ? "Week" : "Woche"} ${new Date(`${d.woche.tage[0]}T12:00:00`).toLocaleDateString(en ? "en-GB" : "de-DE", { day: "numeric", month: "long" })} – ${new Date(`${d.woche.tage[6]}T12:00:00`).toLocaleDateString(en ? "en-GB" : "de-DE", { day: "numeric", month: "long" })}`}
              unter={en ? "Bookings from the PMS" : "Buchungen aus dem PMS"} />
            <div className="kal">
              <div className="kal-zeile woche-kopf">
                <span />
                <div className="woche-tage">{d.woche.tage.map((tag) => <span key={tag}>{new Date(`${tag}T12:00:00`).toLocaleDateString(en ? "en-GB" : "de-DE", { weekday: "short", day: "numeric" })}</span>)}</div>
              </div>
              {wohnungen.map((w) => (
                <div className="kal-zeile" key={w.id}>
                  <div className="kal-wohnung"><strong>{w.kurz}</strong><small>{w.stadt}</small></div>
                  <div className="kal-spur woche-spur">
                    {Array.from({ length: 7 }, (_, i) => <i key={i} className="kal-raster" style={{ left: `${(i / 7) * 100}%` }} />)}
                    {d.woche.buchungen.filter((b) => b.wohnung === w.id).map((b, i) => (
                      <span key={i} className="buchung" title={`${b.gast} · ${b.kanal}`}
                        style={{ left: `calc(${(b.von / 7) * 100}% + 2px)`, width: `calc(${((b.bis - b.von) / 7) * 100}% - 4px)` }}>
                        <strong>{b.gast}</strong><small>{b.kanal}</small>
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {d && (
          <section className="dashboard-card">
            <Kopf titel={en ? "Next appointments" : "Nächste Termine"} unter={en ? "From now on, with the person's confirmation" : "Ab jetzt, mit Zusage der Person"}>
              <span className="sf-anzahl">{naechste.length} {en ? "appointments" : "Termine"}</span>
            </Kopf>
            {naechste.length === 0 ? <p className="sf-leer">{en ? "Nothing planned for the rest of the day." : "Für den Rest des Tages ist nichts geplant."}</p> : (
              <div className="kal-liste">
                {naechste.map((x) => (
                  <button type="button" key={x.id} className="kal-eintrag" onClick={() => { setAnsicht(0); setWahl(x); }}>
                    <span className="kal-zeit">{x.von}</span>
                    <span className={`kal-punkt ev-${x.art}`} />
                    <span className="kal-text"><strong>{x.titel}{x.live ? (en ? " · live" : " · live") : ""}</strong><small>{name(x.wohnung)}{x.wer ? ` · ${x.wer}` : ""}</small></span>
                    <span className={`status-pill ${x.status === "Freigabe" ? "pill-approval" : x.status === "offen" ? "pill-muted" : "pill-done"}`}>{x.status}</span>
                  </button>
                ))}
              </div>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
