// Gast-Sicht (INTEGRATION.md §6 Punkt 4): Smartphone-Perspektive mit Live-KI-Chat, Anruf-Funktion
// und Live-Pipeline-Reaktion rechts daneben — sowohl für brandneue Kunden/Fälle als auch laufende S01–S14-Fälle.
import { useEffect, useMemo, useRef, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { chatBeenden, chatSenden, telefonGaeste } from "../daten/api.js";
import { useWebPhone } from "../daten/webphone.js";
import { useT } from "../i18n.js";
import { alleTickets, gastNachrichten } from "../daten/normalisieren.js";
import { euro, ohneCodes, uhrzeit, zeitpunkt } from "../format.js";
import { ArbioSymbol } from "../komponenten/ArbioLogo.jsx";

const LOKAL = {
  de: {
    "gast.erklaerung": "So sieht der Gast seinen Fall: nur Stand und Nachrichten. Keine Abteilungen, keine Beträge, keine Codes.",
    "gast.erklaerung2": "Schreib als neuer oder bestehender Kunde — hier siehst du live, welche Vorgänge, Tickets, Kosten und Abteilungen sich gerade verändern.",
    "gast.schreiben": "Nachricht schreiben …",
    "gast.senden": "Senden",
    "gast.keine_buchung": "Noch kein offener Vorgang für diesen Gast.",
    "gast.laedt": "Lädt …",
    "gast.fehler": "Stand konnte nicht geladen werden.",
    "gast.kein_stand": "Noch keine offene Anfrage — schreib einfach los!",
    "gast.version": "Version",
    "gast.online": "antwortet meist sofort",
  },
  en: {
    "gast.erklaerung": "This is how the guest sees the case: only status and messages. No departments, no amounts, no codes.",
    "gast.erklaerung2": "Write as a new or existing customer — see live which cases, tickets, costs and departments change right away.",
    "gast.schreiben": "Write a message …",
    "gast.senden": "Send",
    "gast.keine_buchung": "No open case for this guest yet.",
    "gast.laedt": "Loading …",
    "gast.fehler": "Could not load the status.",
    "gast.kein_stand": "No open request yet — just start typing!",
    "gast.version": "Version",
    "gast.online": "usually replies right away",
  },
};

const NEUER_FALL_GAESTE = [
  { id: "rsv-844fbcc19919", name: "Tobias Keller", detail_de: "Neuer Fall · Kanalblick Loft (im Haus, kein Defekt)", detail_en: "New case · Kanalblick Loft (in-house, clean)", language: "de" },
  { id: "unknown-de", name: "Neuer Gast (unbekannt, DE)", detail_de: "Spricht Deutsch · ganz ohne bestehende Zuordnung", detail_en: "Speaks German · unverified new caller", language: "de" },
  { id: "unknown-en", name: "New Guest (unknown, EN)", detail_de: "Spricht Englisch · ganz ohne bestehende Zuordnung", detail_en: "Speaks English · unverified new caller", language: "en" },
];

function abteilungZuRolle(abt) {
  const n = String(abt || "").toLowerCase();
  if (n === "lead_objektbetreuung") return "objektbetreuung";
  if (n === "lead_gaesteservice") return "gaesteservice";
  if (n === "telefonservice_extern") return "gaestekommunikation";
  if (["objektbetreuung", "gaestekommunikation", "gaesteservice", "zentrale_planung",
    "handwerker", "reinigung", "lager", "finanzen"].includes(n)) return n;
  return "leitstand";
}

function useTG() {
  const t = useT();
  return useMemo(() => {
    const f = (k) => {
      const v = t(k);
      return v !== k ? v : LOKAL[t.sprache]?.[k] ?? LOKAL.de[k] ?? k;
    };
    f.w = t.w;
    f.sprache = t.sprache;
    return f;
  }, [t]);
}

// Eigene Nachrichten dieser Sitzung je Gast-ID (überlebt den Wechsel der Rolle oder Seite).
const EIGENE = new Map();

function mitErsetzt(nachrichten) {
  const liste = gastNachrichten(nachrichten);
  if (liste.some((n) => n.ticket)) return liste;
  const verbraucht = new Set();
  return liste.map((n, i) => {
    const v = Number(n.version) || 1;
    const j = liste.findIndex((m, k) => k > i && !verbraucht.has(k) && Number(m.version) === v + 1);
    if (j >= 0) verbraucht.add(j);
    return { ...n, ersetzt: j >= 0 };
  });
}

function schnappschuss(vorgaenge) {
  const out = {};
  for (const [id, v] of Object.entries(vorgaenge || {})) {
    const tickets = {};
    for (const { ticket } of alleTickets(v.tickets || [])) {
      tickets[ticket.id] = { status: ticket.status, abteilung: ticket.abteilung, ergebnis: ticket.ergebnis, betrag_eur: ticket.betrag_eur };
    }
    out[id] = {
      id: v.id,
      titel: v.titel,
      status: v.status,
      weg: v.weg?.aktuell || null,
      obligo: Number(v.finanzen?.zugesagt_eur || 0),
      fakten: (v.tagebuch || []).length,
      tickets,
    };
  }
  return out;
}

function vergleiche(vorher, nachherVorgaenge) {
  const nachher = schnappschuss(nachherVorgaenge);
  const eintraege = [];
  for (const [id, neu] of Object.entries(nachher)) {
    const alt = vorher[id];
    const v = nachherVorgaenge[id];
    if (!alt) {
      const abts = [...new Set(Object.values(neu.tickets).map((t) => abteilungZuRolle(t.abteilung)).filter((x) => x !== "leitstand"))];
      eintraege.push({
        art: "neu",
        vid: neu.id,
        titel: neu.titel,
        status: neu.status,
        obligo: neu.obligo,
        abteilungen: abts,
        details: Object.entries(neu.tickets).map(([tid, tk]) => ({ art: "neu", tid, ...tk })),
      });
      continue;
    }
    const details = [];
    for (const [tid, tk] of Object.entries(neu.tickets)) {
      const atk = alt.tickets[tid];
      if (!atk) details.push({ art: "neu", tid, ...tk });
      else if (atk.status !== tk.status) details.push({ art: tk.status === "zurueckgezogen" ? "zurueck" : "geaendert", tid, von: atk.status, ...tk });
    }
    const geaendert = alt.status !== neu.status || alt.obligo !== neu.obligo || alt.weg !== neu.weg || details.length > 0 || neu.fakten > alt.fakten;
    if (geaendert) {
      const abts = [...new Set(details.map((d) => abteilungZuRolle(d.abteilung)).filter((x) => x !== "leitstand"))];
      const letzteFakten = (v?.tagebuch || []).slice(alt.fakten).filter((e) => e.fakt && !["lage", "lage_schluessel"].includes(e.fakt));
      eintraege.push({
        art: neu.status === "erledigt" && alt.status !== "erledigt" ? "erledigt" : "geaendert",
        vid: neu.id,
        titel: neu.titel,
        status: neu.status,
        altStatus: alt.status,
        obligo: neu.obligo,
        altObligo: alt.obligo,
        fakten: letzteFakten,
        abteilungen: abts,
        details,
      });
    }
  }
  return eintraege;
}

export default function GastHandy({ gehe, waehlePerspektive }) {
  const t = useTG();
  const en = t.sprache === "en";
  const { s, a } = useArbio();
  const liveServer = s.modus === "echt" || s.modus === "beispiel";

  // Laufende Arbio-Buchungen aus der Pipeline (ohne Doppelte, ohne „Hinweis“-Spam im Label).
  const buchungen = useMemo(() => {
    const m = new Map();
    for (const v of s.liste) {
      const rid = v.gast?.reservierung_id;
      if (!rid) continue;
      if (!m.has(rid)) m.set(rid, { rid, name: v.gast?.name || rid, vorgaenge: [] });
      m.get(rid).vorgaenge.push(v);
    }
    return [...m.values()];
  }, [s.liste]);

  // Standardmäßig direkt „Tobias Keller (Neuer Fall · im Haus)“, damit Jonas sofort einen neuen Fall testen kann!
  const [rid, setRid] = useState("rsv-844fbcc19919");
  const [phoneInfo, setPhoneInfo] = useState(null);
  const [aenderungsLog, setAenderungsLog] = useState([]);
  const vorherRef = useRef(null);
  const vorgaengeRef = useRef(s.vorgaenge);
  vorgaengeRef.current = s.vorgaenge;

  useEffect(() => {
    if (!liveServer) return;
    let aus = false;
    telefonGaeste().then((d) => { if (!aus && d) setPhoneInfo(d); });
    return () => { aus = true; };
  }, [liveServer]);

  const istUnbekannt = String(rid || "").startsWith("unknown-");
  const neuGast = NEUER_FALL_GAESTE.find((g) => g.id === rid) || null;
  const buchung = buchungen.find((b) => b.rid === rid) || null;
  const gastName = buchung?.name || neuGast?.name || rid;
  const vorgangId = buchung
    ? (buchung.vorgaenge.find((v) => v.id === s.auswahl) || buchung.vorgaenge[buchung.vorgaenge.length - 1])?.id ?? null
    : null;

  const phone = useWebPhone({
    onUpdate: async () => {
      const vor = vorherRef.current || schnappschuss(vorgaengeRef.current);
      await a.neuLaden();
      setTimeout(() => {
        const diff = vergleiche(vor, vorgaengeRef.current);
        if (diff.length) {
          vorherRef.current = schnappschuss(vorgaengeRef.current);
          setAenderungsLog((alt) => [...diff.map((d) => ({ ...d, zeit: new Date().toISOString(), seq: Math.random() })), ...alt].slice(0, 12));
        }
      }, 250);
    },
  });

  const [sicht, setSicht] = useState(null);
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");
  useEffect(() => {
    if (!rid || istUnbekannt) { setSicht({ vorgaenge: [], nachrichten: [] }); setLaedt(false); setFehler(""); return; }
    let aus = false;
    setLaedt(true);
    (async () => {
      try {
        const q = a.quelle();
        if (!q?.gast) throw new Error("—");
        const d = await q.gast(rid);
        if (!aus) { setSicht(d || {}); setFehler(""); }
      } catch (e) {
        if (!aus) setFehler(e?.message || String(e));
      } finally {
        if (!aus) setLaedt(false);
      }
    })();
    return () => { aus = true; };
  }, [rid, istUnbekannt, s.version, a]);

  useEffect(() => { setSicht(null); }, [rid]);

  const [eigene, setEigene] = useState(() => EIGENE.get(rid) || []);
  useEffect(() => { setEigene(EIGENE.get(rid) || []); }, [rid]);

  // Auch Live-Sprachanruf-Zeilen dieses Gastes im Handy-Chat sichtbar machen!
  const telefonZeilen = useMemo(() => {
    const out = [];
    for (const id of s.anrufReihe) {
      const c = s.anrufe[id];
      if (!c) continue;
      if (id === phone.callId || (!istUnbekannt && c.call?.reservation_id === rid && c.call?.channel === "phone")) {
        c.zeilen.forEach((z, idx) => {
          if (z.rolle === "guest" || z.rolle === "gast" || z.rolle === "agent") {
            out.push({
              zeit: z.zeit || "",
              text: z.text,
              von: z.rolle === "agent" ? "arbio" : "gast",
              seq: z.seq ?? idx,
              _k: `call-${id}-${z.seq ?? idx}`,
            });
          }
        });
      }
    }
    return out;
  }, [s.anrufReihe, s.anrufe, phone.callId, rid, istUnbekannt]);

  const verlauf = useMemo(() => {
    const arbio = mitErsetzt(sicht?.nachrichten || []).map((n, i) => ({ ...n, von: "arbio", _k: `a${i}` }));
    const selbst = eigene.map((n, i) => ({ ...n, von: n.von || "gast", _k: `g${i}` }));
    return [...arbio, ...telefonZeilen, ...selbst].sort((x, y) => String(x.zeit || "").localeCompare(String(y.zeit || "")) || (x.seq ?? 0) - (y.seq ?? 0));
  }, [sicht, eigene, telefonZeilen]);

  const [text, setText] = useState("");
  const [sendet, setSendet] = useState(false);
  const [chatId, setChatId] = useState(null);
  useEffect(() => { setChatId(null); }, [rid]);

  const neuerChat = async () => {
    if (chatId) await chatBeenden(chatId);
    setChatId(null);
    EIGENE.delete(rid);
    setEigene([]);
  };

  const senden = async (e) => {
    e.preventDefault();
    const inhalt = text.trim();
    if (!inhalt || !rid || sendet) return;
    setSendet(true);
    const vor = schnappschuss(vorgaengeRef.current);
    let ok = false;
    let antwortText = null;
    let neueRid = rid;
    if (liveServer) {
      try {
        const res = await chatSenden({ call_id: chatId || undefined, guest: rid, text: inhalt });
        if (res?.call_id) setChatId(res.call_id);
        if (res?.reply) antwortText = res.reply;
        if (istUnbekannt && res?.reservation_id) neueRid = res.reservation_id;
        ok = true;
        await a.neuLaden();
      } catch {
        ok = false;
      }
    }
    if (!ok) {
      const body = { quelle: "chat", absender: gastName, rolle: "gast", text: inhalt };
      if (!istUnbekannt) body.reservierung_id = rid;
      if (vorgangId != null) body.vorgang_id = vorgangId;
      ok = Boolean(await a.signal(body));
    }
    setSendet(false);
    if (ok) {
      const jetzt = s.jetzt || new Date().toISOString();
      const extra = [{ zeit: jetzt, text: inhalt, von: "gast", seq: Date.now() }];
      if (antwortText) extra.push({ zeit: jetzt, text: antwortText, von: "arbio", seq: Date.now() + 1 });
      const neu = [...(EIGENE.get(rid) || []), ...extra];
      EIGENE.set(rid, neu);
      setEigene(neu);
      setText("");
      if (neueRid !== rid) setRid(neueRid);
      setTimeout(() => {
        const diff = vergleiche(vor, vorgaengeRef.current);
        if (diff.length) {
          setAenderungsLog((alt) => [...diff.map((d) => ({ ...d, zeit: jetzt, seq: Date.now() + Math.random() })), ...alt].slice(0, 12));
        }
      }, 200);
    }
  };

  const unten = useRef(null);
  useEffect(() => { unten.current?.scrollIntoView({ block: "end" }); }, [verlauf.length, sendet]);

  const stand = sicht?.vorgaenge || [];
  const telefonAktiv = phone.status !== "idle";
  const andereBuchungen = buchungen.filter((b) => !NEUER_FALL_GAESTE.some((g) => g.id === b.rid));

  const anrufenKlick = () => {
    vorherRef.current = schnappschuss(vorgaengeRef.current);
    const ziel = (phoneInfo?.guests || []).find((g) => g.id === rid) || {
      id: rid,
      name: gastName,
      language: neuGast?.language || "de",
    };
    phone.anrufen(ziel, { elevenLabsBereit: Boolean(phoneInfo?.ready) });
  };

  return (
    <div className="gh">
      <aside className="gh-seite gh-links">
        <label className="gh-wahl">
          <span className="titel">{t("gast.waehlen")}</span>
          <select className="feld" value={rid} onChange={(e) => setRid(e.target.value)} disabled={telefonAktiv}>
            <optgroup label={en ? "New customer / clean case" : "Neuer Kunde / neuer Fall"}>
              {NEUER_FALL_GAESTE.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name} · {en ? g.detail_en : g.detail_de}
                </option>
              ))}
            </optgroup>
            {andereBuchungen.length > 0 && (
              <optgroup label={en ? "Existing Arbio cases (S01–S14)" : "Laufende Arbio-Fälle (S01–S14)"}>
                {andereBuchungen.map((b) => {
                  const kern = b.vorgaenge.filter((v) => v.fallart !== "hinweis");
                  const titelListe = (kern.length ? kern : b.vorgaenge).slice(0, 2).map((v) => ohneCodes(v.titel)).join(", ");
                  return (
                    <option key={b.rid} value={b.rid}>
                      {ohneCodes(b.name)} · {titelListe}
                    </option>
                  );
                })}
              </optgroup>
            )}
          </select>
        </label>
        <div className="zeile" style={{ marginTop: 10 }}>
          {liveServer && !telefonAktiv && (
            <button className="knopf klein dunkel" onClick={anrufenKlick}>
              {en ? "Call Clara" : "Clara anrufen"}
            </button>
          )}
          {telefonAktiv && (
            <button className="knopf klein gs-hang-btn" onClick={phone.auflegen}>
              {en ? `Hang up (${phone.elapsed})` : `Auflegen (${phone.elapsed})`}
            </button>
          )}
          <button className="knopf klein" onClick={neuerChat} disabled={sendet}>
            {en ? "New chat" : "Neuer Chat"}
          </button>
        </div>
        {phone.error && <div className="fehlerkasten klein" style={{ marginTop: 8 }}>{phone.error}</div>}
        <p className="leise gh-satz">{t("gast.erklaerung")}</p>
      </aside>

      <div className="gh-handy" aria-label="Handy des Gastes">
        <div className="gh-bildschirm">
          <div className="gh-statusleiste mono"><span>{s.jetzt ? uhrzeit(s.jetzt) : ""}</span><span className="gh-kerbe" /><span>●●●</span></div>
          <div className="gh-kopf">
            <span className="gh-avatar" style={{ display: "inline-flex", alignItems: "center", justifyContent: "center" }}>
              <ArbioSymbol height={15} color="#ffffff" />
            </span>
            <span className="gh-kopf-text wachsen">
              <b>{t("gast.handy.titel")}</b>
              <small className="leise">{telefonAktiv ? (phone.talking ? `Clara spricht · ${phone.elapsed}` : `Anruf läuft · ${phone.elapsed}`) : t("gast.online")}</small>
            </span>
            {liveServer && (
              <button
                className={`knopf klein ${telefonAktiv ? "gs-hang-btn" : "dunkel"}`}
                onClick={telefonAktiv ? phone.auflegen : anrufenKlick}
                title={telefonAktiv ? (en ? "Hang up" : "Auflegen") : (en ? "Call Clara" : "Anrufen")}
              >
                {telefonAktiv ? "✕" : "☎"}
              </button>
            )}
          </div>

          <div className="gh-stand">
            <div className="gh-stand-titel">{t("gast.status")}</div>
            {fehler && !sicht ? (
              <div className="fehlerkasten klein">{t("gast.fehler")}</div>
            ) : !sicht && laedt ? (
              <div className="leise klein"><span className="lade" /> {t("gast.laedt")}</div>
            ) : stand.length === 0 ? (
              <div className="leise klein">{t("gast.kein_stand")}</div>
            ) : (
              stand.map((v, i) => (
                <div key={i} className="gh-anfrage">
                  <div className="zeile">
                    <b className="wachsen abschneiden">{ohneCodes(v.titel)}</b>
                    <span className="chip">{t.w("status", v.status)}</span>
                  </div>
                  {v.naechster_schritt && (
                    <div className="klein"><span className="leise">{t("gast.naechster")}: </span>{ohneCodes(v.naechster_schritt)}</div>
                  )}
                  {v.naechstes_update && (
                    <div className="klein"><span className="leise">{t("gast.update")}: </span><span className="mono">{zeitpunkt(v.naechstes_update, t.sprache)}</span></div>
                  )}
                </div>
              ))
            )}
          </div>

          <div className="gh-chat scroll">
            {verlauf.length === 0 && !laedt && !sendet && (
              <div className="leer">
                {en
                  ? "Write a problem (e.g. 'The shower only has cold water') — then later 'Oh it works again!'."
                  : "Schreib ein Problem (z. B. „Die Dusche hat nur kaltes Wasser“) — und später „Oh geht doch wieder!“."}
              </div>
            )}
            {verlauf.map((n) => (
              <div key={n._k} className={`gh-blase ${n.von} ${n.ersetzt ? "ersetzt" : ""}`}>
                <div className="gh-blase-text">{ohneCodes(n.text)}</div>
                <div className="gh-blase-fuss mono">
                  {n.ersetzt && <span className="gh-ersetzt">{t("gast.ersetzt")} · </span>}
                  {n.von === "arbio" && n.version > 1 && !n.ersetzt && <span>v{n.version} · </span>}
                  {uhrzeit(n.zeit)}
                </div>
              </div>
            ))}
            {sendet && (
              <div className="gh-blase arbio">
                <span className="lade" /> {en ? "Clara is replying …" : "Clara antwortet …"}
              </div>
            )}
            <div ref={unten} />
          </div>

          <form className="gh-eingabe" onSubmit={senden}>
            <input className="feld gh-feld" value={text} onChange={(e) => setText(e.target.value)}
              placeholder={t("gast.schreiben")} disabled={sendet} />
            <button type="submit" className="gh-senden" disabled={!text.trim() || sendet} aria-label={t("gast.senden")}>
              {sendet ? <span className="lade" /> : "↑"}
            </button>
          </form>
        </div>
      </div>

      <aside className="gh-seite gh-rechts">
        <div className="gh-live-kopf">
          <span className="titel" style={{ margin: 0 }}>{en ? "Live Pipeline impact" : "Live-Reaktion in der Pipeline"}</span>
          {aenderungsLog.length > 0 && (
            <button className="insp-filter klein" onClick={() => setAenderungsLog([])}>
              {en ? "Clear" : "Leeren"}
            </button>
          )}
        </div>
        {aenderungsLog.length === 0 ? (
          <p className="leise gh-satz" style={{ marginTop: 8 }}>{t("gast.erklaerung2")}</p>
        ) : (
          <div className="gh-diff-liste scroll">
            {aenderungsLog.map((d) => (
              <div key={d.seq} className={`gh-diff-karte ${d.art}`}>
                <div className="zeile">
                  <span className={`chip ${d.art === "neu" || d.art === "erledigt" ? "system" : ""}`}>
                    {d.art === "neu" ? (en ? "NEW CASE" : "NEUER FALL")
                      : d.art === "erledigt" ? (en ? "CLOSED" : "ERLEDIGT")
                        : (en ? "UPDATED" : "GEÄNDERT")}
                  </span>
                  <button className="rl-vid-link mono" onClick={() => { a.waehlen(d.vid); gehe?.("live"); }}>
                    V{d.vid}
                  </button>
                  <b className="wachsen abschneiden klein">{ohneCodes(d.titel)}</b>
                </div>

                {d.details?.length > 0 && (
                  <div className="gh-diff-details">
                    {d.details.map((tk) => (
                      <div key={tk.tid} className={`gh-diff-zeile ${tk.art}`}>
                        <span className="mono">{tk.art === "neu" ? "+" : tk.art === "zurueck" ? "↩" : "↻"}</span>
                        <span className="wachsen">{t.w("abteilung", tk.abteilung)}: {ohneCodes(tk.ergebnis || tk.tid)}</span>
                        <span className="chip">{t.w("status", tk.status)}</span>
                      </div>
                    ))}
                  </div>
                )}

                {(d.obligo > 0 || (d.altObligo != null && d.altObligo !== d.obligo)) && (
                  <div className="gh-diff-fin mono klein">
                    {en ? "Committed:" : "Obligo:"}{" "}
                    {d.altObligo != null && d.altObligo !== d.obligo ? `${euro(d.altObligo)} → ${euro(d.obligo)}` : euro(d.obligo)}
                  </div>
                )}

                {d.fakten?.length > 0 && (
                  <div className="gh-diff-fakten">
                    {d.fakten.slice(-4).map((f, i) => (
                      <span key={i} className="chip mono">{f.fakt}={ohneCodes(f.wert)}</span>
                    ))}
                  </div>
                )}

                <div className="gh-diff-links">
                  {gehe && (
                    <button className="knopf klein" onClick={() => { a.waehlen(d.vid); gehe("live"); }}>
                      {en ? "Open in Live ↗" : "Im Live-Leitstand ↗"}
                    </button>
                  )}
                  {waehlePerspektive && d.abteilungen?.map((abt) => (
                    <button key={abt} className="knopf klein" onClick={() => waehlePerspektive(abt)}>
                      {t.w("abteilung", abt)} ↗
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </aside>
    </div>
  );
}
