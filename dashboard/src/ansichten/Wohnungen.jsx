// Wohnungen: die Welt hinter den Vorgängen. Jede Wohnung mit ihrem Lexikon (Wissen, Zugang, Ausstattung,
// Plan, Buchungen, Postfach), dazu die Arbio-Situationen S01–S14, das Team und das Ops-Postfach.
// Daten: GET /api/pipeline/welt (zur Laufzeit aus dem Datenpaket, nie im Repo). Codes immer als ••••.
import { useEffect, useMemo, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { useT } from "../i18n.js";
import { datum, lesbar as ohneCodes, zeitpunkt } from "../format.js";
import "./wohnungen.css";

const LOKAL = {
  de: {
    titel: "Wohnungen", satz: "Alles, was ArbioOS über jede Wohnung weiß: das Lexikon, aus dem Gastantworten und Tickets entstehen.",
    "reiter.wohnungen": "Wohnungen", "reiter.situationen": "Situationen", "reiter.team": "Team", "reiter.postfach": "Postfach",
    laedt: "Wohnungen werden geladen …", fehler: "Konnte nicht geladen werden", nur_echt: "Wohnungen gibt es nur mit Live-Pipeline und Arbio-Datenpaket (PIPELINE=an, ARBIO_PACK_DIR).",
    gast_jetzt: "Gast jetzt", frei: "frei", anreise: "Anreise", abreise: "Abreise", naechste: "Nächste Anreise", vorgaenge: "Vorgänge", offen: "offen",
    stoerung: "Störung", akku: "Akku", "t.ueberblick": "Überblick", "t.wissen": "Wissen", "t.zugang": "Zugang", "t.ausstattung": "Ausstattung",
    "t.plan": "Reinigung & Reparatur", "t.post": "Postfach", kette: "Buchungskette", gespraech: "Letzte Nachrichten", eckdaten: "Eckdaten",
    personen: "Personen", betten: "Betten", stock: "Stock", heizung: "Heizung", warmwasser: "Warmwasser", parken: "Parken", checkout: "Check-out bis",
    notizen: "Notizen des Teams", faq: "FAQ", ebene: { wohnung: "Wohnung", haus: "Haus", anlage: "Anlage", stadt: "Stadt" }, von: "von", ki: "KI darf nutzen",
    ki_nein: "nicht für KI", schritte: "Check-in-Schritte", schloesser: "Schlösser", zuletzt: "zuletzt online", codes: "aktive Codes", keine: "Nichts eingetragen.",
    geplant: "geplant", fertig: "erledigt", situation_laden: "Szenario abspielen", situation_hinweis: "lädt das Szenario und setzt die Demo zurück",
    zur_wohnung: "Wohnung öffnen", zum_vorgang: "Vorgang öffnen", ereignisse: "Ereignisse nach", ungelesen: "ungelesen", gelesen: "gelesen", anhang: "Anhang",
    betrifft: "betrifft", verfuegbar: "Erreichbar", sprachen: "Sprachen", schnappschuss: "Datenstand", alle: "alle",
    lage_res: { jetzt: "wohnt", anreise_heute: "Anreise heute", abreise_heute: "Abreise heute", kommt: "kommt", war: "war" },
    status_ausst: { operational: "in Ordnung", out_of_order: "defekt", maintenance: "Wartung", not_available: "nicht da", to_be_replaced: "wird ersetzt" },
  },
  en: {
    titel: "Apartments", satz: "Everything ArbioOS knows about each apartment: the lexicon that guest replies and tickets are built from.",
    "reiter.wohnungen": "Apartments", "reiter.situationen": "Situations", "reiter.team": "Team", "reiter.postfach": "Mailbox",
    laedt: "Loading apartments …", fehler: "Could not load", nur_echt: "Apartments need the live pipeline and the Arbio data pack (PIPELINE=an, ARBIO_PACK_DIR).",
    gast_jetzt: "Guest now", frei: "vacant", anreise: "Arrival", abreise: "Departure", naechste: "Next arrival", vorgaenge: "Cases", offen: "open",
    stoerung: "Fault", akku: "Battery", "t.ueberblick": "Overview", "t.wissen": "Knowledge", "t.zugang": "Access", "t.ausstattung": "Equipment",
    "t.plan": "Cleaning & repairs", "t.post": "Mailbox", kette: "Booking chain", gespraech: "Latest messages", eckdaten: "Key facts",
    personen: "Guests", betten: "Beds", stock: "Floor", heizung: "Heating", warmwasser: "Hot water", parken: "Parking", checkout: "Check-out by",
    notizen: "Team notes", faq: "FAQ", ebene: { wohnung: "Unit", haus: "Building", anlage: "Property", stadt: "City" }, von: "by", ki: "AI may use",
    ki_nein: "not for AI", schritte: "Check-in steps", schloesser: "Locks", zuletzt: "last seen", codes: "active codes", keine: "Nothing recorded.",
    geplant: "planned", fertig: "done", situation_laden: "Play scenario", situation_hinweis: "loads the scenario and resets the demo",
    zur_wohnung: "Open apartment", zum_vorgang: "Open case", ereignisse: "events after", ungelesen: "unread", gelesen: "read", anhang: "Attachment",
    betrifft: "concerns", verfuegbar: "Available", sprachen: "Languages", schnappschuss: "Data as of", alle: "all",
    lage_res: { jetzt: "staying", anreise_heute: "arrives today", abreise_heute: "leaves today", kommt: "upcoming", war: "past" },
    status_ausst: { operational: "working", out_of_order: "broken", maintenance: "maintenance", not_available: "missing", to_be_replaced: "to be replaced" },
  },
};

const OFFEN = new Set(["offen", "neu", "in_arbeit", "wartet", "wartet_freigabe", "blockiert"]);
const kurzRes = (id, en) => (id ? `${en ? "booking" : "Buchung"} …${String(id).slice(-4)}` : "");
const tag = (iso, s) => (iso ? datum(iso, s) : "–");

export default function Wohnungen({ gehe }) {
  const t0 = useT();
  const en = t0.sprache === "en";
  const L = LOKAL[en ? "en" : "de"];
  const { s, a } = useArbio();
  const [zustand, setZustand] = useState({ welt: null, fehler: null, status: null });
  const [reiter, setReiter] = useState("wohnungen");
  const [wahl, setWahl] = useState(null);

  useEffect(() => {
    const q = a.quelle();
    if (!q || typeof q.welt !== "function") { setZustand({ welt: null, fehler: null, status: 404 }); return undefined; }
    let aus = false;
    q.welt()
      .then((w) => !aus && setZustand({ welt: w, fehler: null, status: 200 }))
      .catch((e) => !aus && setZustand((z) => ({ welt: z.welt, fehler: e?.message || String(e), status: e?.status ?? null })));
    return () => { aus = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.version, s.modus]);

  const welt = zustand.welt;
  const wohnungen = welt?.wohnungen || [];
  const aktiv = wohnungen.find((w) => w.id === wahl) || wohnungen[0] || null;
  const verfuegbar = s.szenario?.verfuegbar || [];

  const oeffnen = (id) => { setWahl(id); setReiter("wohnungen"); };
  const szenario = (sid) => {
    const name = `paket/${sid.toLowerCase()}`;
    a.szenarioLaden(name).then(() => gehe?.("live"));
  };
  const kannSpielen = (sid) => verfuegbar.includes(`paket/${sid.toLowerCase()}`);

  if (zustand.status === 404 || (!welt && zustand.fehler && zustand.status === 404)) {
    return <div className="wo-seite"><div className="leer gross">{L.nur_echt}</div></div>;
  }
  if (!welt) {
    return (
      <div className="wo-seite">
        {zustand.fehler ? <div className="fehlerkasten">{L.fehler}: {zustand.fehler}</div> : <div className="leer"><span className="lade" /> {L.laedt}</div>}
      </div>
    );
  }

  const z = welt.zahlen || {};
  return (
    <div className="wo-seite">
      <header className="wo-kopf">
        <div>
          <h1>{L.titel}</h1>
          <p className="leise">{L.satz}</p>
        </div>
        <div className="wo-zahlen mono">
          <span><b>{z.wohnungen}</b> {L["reiter.wohnungen"]}</span>
          <span><b>{z.reservierungen}</b> {en ? "bookings" : "Buchungen"}</span>
          <span><b>{z.wissen}</b> {L["t.wissen"]}</span>
          <span><b>{z.plan}</b> {en ? "jobs" : "Aufträge"}</span>
          <span><b>{z.schloesser}</b> {L.schloesser}</span>
          <span><b>{z.personen}</b> {L["reiter.team"]}</span>
          <span><b>{z.mails}</b> Mails</span>
          {welt.schnappschuss && <span className="leise">{L.schnappschuss} {zeitpunkt(welt.schnappschuss, t0.sprache)}</span>}
        </div>
      </header>

      <div className="wo-reiter" role="tablist">
        {["wohnungen", "situationen", "team", "postfach"].map((r) => (
          <button key={r} role="tab" aria-selected={reiter === r} className={reiter === r ? "an" : ""} onClick={() => setReiter(r)}>
            {L[`reiter.${r}`]}
            <span className="mono">{r === "wohnungen" ? wohnungen.length : r === "situationen" ? welt.situationen.length : r === "team" ? welt.personen.length : welt.mails.length}</span>
          </button>
        ))}
      </div>

      {reiter === "wohnungen" && (
        <div className="wo-raster">
          <ul className="wo-liste scroll">
            {wohnungen.map((w) => <WohnungKarte key={w.id} w={w} L={L} en={en} sprache={t0.sprache} an={aktiv?.id === w.id} waehlen={() => setWahl(w.id)} />)}
          </ul>
          {aktiv && (
            <Lexikon w={aktiv} welt={welt} L={L} en={en} sprache={t0.sprache} gehe={gehe} a={a}
              szenario={szenario} kannSpielen={kannSpielen} />
          )}
        </div>
      )}

      {reiter === "situationen" && (
        <ul className="wo-situationen scroll">
          {welt.situationen.map((sit) => (
            <li key={sit.id} className="karte wo-situation">
              <div className="wo-sit-kopf">
                <span className="chip system mono">{sit.id}</span>
                <strong>{sit.titel}</strong>
                <span className="leise klein">{sit.ereignisse} {L.ereignisse} 10:00</span>
              </div>
              <p>{ohneCodes(sit.lage)}</p>
              <div className="wo-sit-fuss">
                {sit.wohnungen.map((wid) => {
                  const w = wohnungen.find((x) => x.id === wid);
                  return w ? <button key={wid} className="knopf klein" onClick={() => oeffnen(wid)}>{w.name} →</button> : null;
                })}
                {kannSpielen(sit.id) && (
                  <button className="knopf klein dunkel" title={L.situation_hinweis} onClick={() => szenario(sit.id)}>▶ {L.situation_laden}</button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      {reiter === "team" && <Team personen={welt.personen} L={L} />}

      {reiter === "postfach" && <Postfach mails={welt.mails} wohnungen={wohnungen} L={L} sprache={t0.sprache} oeffnen={oeffnen} />}
    </div>
  );
}

function WohnungKarte({ w, L, en, sprache, an, waehlen }) {
  const offen = w.vorgaenge.filter((v) => OFFEN.has(v.status) || !["erledigt", "geloest", "zurueckgezogen"].includes(v.status)).length;
  const akkuTief = w.schloesser.find((x) => typeof x.akku === "number" && x.akku <= 20);
  return (
    <li>
      <button className={`karte wo-karte ${an ? "an" : ""}`} onClick={waehlen}>
        <div className="wo-karte-kopf">
          <strong className="abschneiden">{w.name}</strong>
          <span className="leise klein">{w.stadt}</span>
        </div>
        <div className="wo-karte-gast klein">
          {w.gast_jetzt ? (
            <span><i className="punkt lime" />{L.gast_jetzt}: <b>{w.gast_jetzt.gast}</b> · {L.abreise} {tag(w.gast_jetzt.abreise, sprache)}</span>
          ) : (
            <span className="leise"><i className="punkt" />{L.frei}{w.naechste_anreise ? ` · ${L.naechste} ${tag(w.naechste_anreise.anreise, sprache)}` : ""}</span>
          )}
        </div>
        <div className="wo-karte-chips">
          {w.situationen.map((sid) => <span key={sid} className="chip umriss mono">{sid}</span>)}
          {offen > 0 && <span className="chip hoch">{offen} {L.vorgaenge}</span>}
          {w.stoerungen.length > 0 && <span className="chip dringend">{w.stoerungen.length} {L.stoerung}</span>}
          {akkuTief && <span className="chip dringend">{L.akku} {akkuTief.akku} %</span>}
          {w.mails.length > 0 && <span className="chip umriss">✉ {w.mails.length}</span>}
        </div>
      </button>
    </li>
  );
}

function Lexikon({ w, welt, L, en, sprache, gehe, a, szenario, kannSpielen }) {
  const [tab, setTab] = useState("ueberblick");
  useEffect(() => setTab("ueberblick"), [w.id]);
  const mails = useMemo(() => welt.mails.filter((m) => w.mails.includes(m.id)), [welt.mails, w.mails]);
  const tabs = [
    ["ueberblick", null], ["wissen", w.wissen.length + w.faqs.length], ["zugang", w.check_in.length], ["ausstattung", w.ausstattung.length],
    ["plan", w.plan.length], ["post", mails.length],
  ];
  return (
    <section className="karte wo-lexikon">
      <header className="wo-lex-kopf">
        <div>
          <h2>{w.name}</h2>
          <div className="leise">{[w.anlage, w.lage, w.stadt].filter(Boolean).join(" · ")}</div>
        </div>
        <div className="wo-lex-sit">
          {w.situationen.map((sid) => (
            kannSpielen(sid)
              ? <button key={sid} className="knopf klein dunkel" title={L.situation_hinweis} onClick={() => szenario(sid)}>▶ {sid}</button>
              : <span key={sid} className="chip umriss mono">{sid}</span>
          ))}
        </div>
      </header>
      <nav className="wo-tabs">
        {tabs.map(([k, n]) => (
          <button key={k} className={tab === k ? "an" : ""} onClick={() => setTab(k)}>
            {L[`t.${k}`]}{n != null && <span className="mono">{n}</span>}
          </button>
        ))}
      </nav>
      <div className="wo-lex-inhalt scroll">
        {tab === "ueberblick" && <Ueberblick w={w} L={L} en={en} sprache={sprache} gehe={gehe} a={a} />}
        {tab === "wissen" && <Wissen w={w} L={L} sprache={sprache} />}
        {tab === "zugang" && <Zugang w={w} L={L} sprache={sprache} />}
        {tab === "ausstattung" && <Ausstattung w={w} L={L} />}
        {tab === "plan" && <Plan w={w} L={L} en={en} sprache={sprache} />}
        {tab === "post" && <MailListe mails={mails} L={L} sprache={sprache} />}
      </div>
    </section>
  );
}

function Feld({ k, v }) {
  if (v == null || v === "") return null;
  return <div className="wo-feld"><small>{k}</small><span>{v}</span></div>;
}

function Ueberblick({ w, L, en, sprache, gehe, a }) {
  return (
    <div className="wo-block">
      {w.beschreibung && <p className="wo-beschreibung">{w.beschreibung}</p>}
      <h3 className="titel">{L.eckdaten}</h3>
      <div className="wo-felder">
        <Feld k={L.personen} v={w.plaetze} />
        <Feld k={L.betten} v={w.betten} />
        <Feld k={L.stock} v={w.stockwerk} />
        <Feld k="m²" v={w.flaeche} />
        <Feld k={L.heizung} v={w.heizung} />
        <Feld k={L.warmwasser} v={w.warmwasser} />
        <Feld k={L.parken} v={w.parken} />
        <Feld k={L.checkout} v={w.checkout_zeit} />
        <Feld k="★" v={w.bewertung} />
      </div>

      {w.vorgaenge.length > 0 && (
        <>
          <h3 className="titel">{L.vorgaenge}</h3>
          <div className="wo-chips-zeile">
            {w.vorgaenge.map((v) => (
              <button key={v.id} className="knopf klein" onClick={() => { a.waehlen(v.id); gehe?.("live"); }}>
                <span className="mono">V{v.id}</span> {ohneCodes(v.symptom || v.fallart || "")} · <span className="leise">{v.status}</span> →
              </button>
            ))}
          </div>
        </>
      )}

      <h3 className="titel">{L.kette}</h3>
      {w.kette.length === 0 ? <div className="leise">{L.keine}</div> : (
        <table className="wo-tabelle">
          <tbody>
            {w.kette.map((r) => (
              <tr key={r.id} className={r.aktiv ? "" : "durch"}>
                <td className="mono">{tag(r.anreise, sprache)} – {tag(r.abreise, sprache)}</td>
                <td><b>{r.gast}</b> <span className="leise">· {r.personen}{r.babys ? ` +${r.babys}` : ""}{r.haustiere ? " 🐾" : ""} · {r.sprache}</span></td>
                <td className="leise">{r.kanal}</td>
                <td><span className={`chip ${r.lage === "jetzt" ? "system" : "umriss"}`}>{L.lage_res[r.lage] || r.lage}</span></td>
                <td className={`klein ${r.zahlstatus === "paid" ? "leise" : "warn-text"}`}>{r.zahlstatus}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {w.gespraech.length > 0 && (
        <>
          <h3 className="titel">{L.gespraech} · {kurzRes(w.gast_jetzt?.id, en)}</h3>
          <ul className="wo-chat">
            {w.gespraech.map((n, i) => (
              <li key={i} className={n.rolle === "gast" ? "gast" : "team"}>
                <small className="leise">{n.absender} · {zeitpunkt(n.zeit, sprache)}</small>
                <div>{ohneCodes(n.text)}</div>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function Wissen({ w, L, sprache }) {
  return (
    <div className="wo-block">
      {w.notizen && (<><h3 className="titel">{L.notizen}</h3><p className="wo-notiz">{ohneCodes(w.notizen)}</p></>)}
      {w.faqs.length > 0 && (
        <>
          <h3 className="titel">{L.faq}</h3>
          {w.faqs.map((f, i) => <div key={i} className="wo-eintrag"><b>{f.titel}</b><p>{ohneCodes(f.text)}</p></div>)}
        </>
      )}
      <h3 className="titel">{L["t.wissen"]}</h3>
      {w.wissen.length === 0 && <div className="leise">{L.keine}</div>}
      {w.wissen.map((k) => (
        <details key={k.id} className="wo-eintrag">
          <summary>
            <span className="chip umriss">{L.ebene[k.ebene] || k.ebene}</span> <b>{k.titel}</b>
            <span className="leise klein"> · {L.von} {k.autor || "?"} · {tag(k.datum, sprache)}{k.revision ? ` · v${k.revision}` : ""} · {k.ki_erlaubt ? L.ki : L.ki_nein}</span>
          </summary>
          <p className="wo-text">{ohneCodes(k.text)}</p>
        </details>
      ))}
    </div>
  );
}

function Zugang({ w, L, sprache }) {
  return (
    <div className="wo-block">
      <h3 className="titel">{L.schritte}</h3>
      <ol className="wo-schritte">
        {w.check_in.map((c, i) => (
          <li key={i}>
            <b>{c.name}</b>{c.text && <span> · {ohneCodes(c.text)}</span>}
            {c.anleitung.map((x, j) => <p key={j} className="leise">{ohneCodes(x)}</p>)}
          </li>
        ))}
      </ol>
      <h3 className="titel">{L.schloesser}</h3>
      {w.schloesser.length === 0 ? <div className="leise">{L.keine}</div> : (
        <table className="wo-tabelle">
          <tbody>
            {w.schloesser.map((x) => (
              <tr key={x.id}>
                <td><b>{x.name}</b> <span className="leise">· {x.art}</span></td>
                <td><span className={`chip ${x.status === "online" ? "umriss" : "dringend"}`}>{x.status}</span></td>
                <td className={`mono ${typeof x.akku === "number" && x.akku <= 20 ? "warn-text" : ""}`}>{typeof x.akku === "number" ? `${L.akku} ${x.akku} %` : "–"}</td>
                <td className="leise klein">{L.zuletzt} {zeitpunkt(x.zuletzt, sprache)}</td>
                <td className="leise klein">{x.codes_aktiv} {L.codes} (••••)</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function Ausstattung({ w, L }) {
  const sortiert = [...w.ausstattung].sort((x, y) => (x.status === "operational") - (y.status === "operational"));
  return (
    <table className="wo-tabelle">
      <tbody>
        {sortiert.map((g, i) => (
          <tr key={i}>
            <td><b>{g.name}</b>{g.ort && <span className="leise"> · {g.ort}</span>}</td>
            <td><span className={`chip ${g.status === "operational" ? "umriss" : "dringend"}`}>{L.status_ausst[g.status] || g.status}</span></td>
            <td className="leise klein">{ohneCodes(g.notiz || "")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Plan({ w, L, en, sprache }) {
  const [nurOffen, setNurOffen] = useState(false);
  const liste = [...w.plan].reverse().filter((p) => !nurOffen || p.status !== "finished");
  return (
    <div className="wo-block">
      <label className="klein leise"><input type="checkbox" checked={nurOffen} onChange={(e) => setNurOffen(e.target.checked)} /> {en ? "only not started" : "nur offene"}</label>
      <table className="wo-tabelle">
        <tbody>
          {liste.map((p) => (
            <tr key={p.id}>
              <td className="mono klein">{zeitpunkt(p.geplant, sprache)}</td>
              <td><span className="chip umriss">{p.art === "housekeeping" ? (en ? "cleaning" : "Reinigung") : (en ? "repair" : "Reparatur")}</span></td>
              <td><b>{p.name}</b>{p.notiz && <div className="leise klein">{ohneCodes(p.notiz)}</div>}</td>
              <td className="klein">{p.wer}</td>
              <td className="klein">{p.status === "finished" ? `${L.fertig} ${zeitpunkt(p.fertig, sprache)}` : <span className="warn-text">{L.geplant}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MailListe({ mails, L, sprache, wohnungen, oeffnen }) {
  if (!mails.length) return <div className="leise">{L.keine}</div>;
  return (
    <ul className="wo-mails">
      {mails.map((m) => {
        const betroffen = (wohnungen || []).filter((w) => w.mails.includes(m.id));
        return (
          <li key={m.id} className="wo-mail">
            <details>
              <summary>
                <span className={`chip ${m.gelesen ? "umriss" : "dringend"}`}>{m.gelesen ? L.gelesen : L.ungelesen}</span>
                <b> {m.betreff}</b>
                <span className="leise klein"> · {m.von} · {zeitpunkt(m.zeit, sprache)}</span>
              </summary>
              <p className="wo-text">{ohneCodes(m.text)}</p>
              {m.anhaenge.filter(Boolean).map((x) => <div key={x} className="leise klein">📎 {L.anhang}: {x}</div>)}
            </details>
            {betroffen.length > 0 && (
              <div className="wo-chips-zeile">
                <span className="leise klein">{L.betrifft}</span>
                {betroffen.map((w) => <button key={w.id} className="knopf klein" onClick={() => oeffnen(w.id)}>{w.name} →</button>)}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Postfach({ mails, wohnungen, L, sprache, oeffnen }) {
  return <div className="wo-spalte scroll"><MailListe mails={mails} wohnungen={wohnungen} L={L} sprache={sprache} oeffnen={oeffnen} /></div>;
}

function Team({ personen, L }) {
  const [typ, setTyp] = useState(null);
  const typen = [...new Set(personen.map((p) => p.typ))];
  const liste = personen.filter((p) => !typ || p.typ === typ);
  return (
    <div className="wo-spalte scroll">
      <div className="wo-chips-zeile">
        <button className={`chip ${!typ ? "system" : "umriss"} wo-filter`} onClick={() => setTyp(null)}>{L.alle} {personen.length}</button>
        {typen.map((x) => (
          <button key={x} className={`chip ${typ === x ? "system" : "umriss"} wo-filter`} onClick={() => setTyp(typ === x ? null : x)}>
            {x} {personen.filter((p) => p.typ === x).length}
          </button>
        ))}
      </div>
      <table className="wo-tabelle">
        <tbody>
          {liste.map((p) => (
            <tr key={p.id}>
              <td><b>{p.name}</b><div className="leise klein">{p.typ}{p.team ? ` · ${p.team}` : ""}{p.stadt ? ` · ${p.stadt}` : ""}</div></td>
              <td className="klein">{ohneCodes(p.beschreibung || "")}</td>
              <td className="klein">{p.verfuegbar && <><small className="leise">{L.verfuegbar}</small> {p.verfuegbar}</>}</td>
              <td className="klein leise">{p.sprachen.join(", ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
