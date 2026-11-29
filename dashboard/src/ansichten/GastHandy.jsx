// Gast-Sicht (INTEGRATION.md §6 Punkt 4): ein Handy mit Chat und Stand der Anfrage.
// Liest nur /gast/{reservierung_id}: keine Abteilungen, keine Beträge, keine Codes.
import { useEffect, useMemo, useRef, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { chatSenden } from "../daten/api.js";
import { useT } from "../i18n.js";
import { gastNachrichten } from "../daten/normalisieren.js";
import { ohneCodes, uhrzeit, zeitpunkt } from "../format.js";
import { ArbioSymbol } from "../komponenten/ArbioLogo.jsx";

const LOKAL = {
  de: {
    "gast.erklaerung": "So sieht der Gast seinen Fall: nur Stand und Nachrichten. Keine Abteilungen, keine Beträge, keine Codes.",
    "gast.erklaerung2": "Was der Gast hier schreibt, geht als Signal in die Pipeline.",
    "gast.schreiben": "Nachricht schreiben …",
    "gast.senden": "Senden",
    "gast.keine_buchung": "Noch keine Buchung mit einem Vorgang.",
    "gast.laedt": "Lädt …",
    "gast.fehler": "Stand konnte nicht geladen werden.",
    "gast.kein_stand": "Keine offene Anfrage.",
    "gast.version": "Version",
    "gast.online": "antwortet meist sofort",
  },
  en: {
    "gast.erklaerung": "This is how the guest sees the case: only status and messages. No departments, no amounts, no codes.",
    "gast.erklaerung2": "Whatever the guest writes here goes into the pipeline as a signal.",
    "gast.schreiben": "Write a message …",
    "gast.senden": "Send",
    "gast.keine_buchung": "No booking with a case yet.",
    "gast.laedt": "Loading …",
    "gast.fehler": "Could not load the status.",
    "gast.kein_stand": "No open request.",
    "gast.version": "Version",
    "gast.online": "usually replies right away",
  },
};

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

// Eigene Nachrichten dieser Sitzung je Reservierung (überlebt den Wechsel der Rolle oder Seite).
const EIGENE = new Map();

/**
 * Nachrichten mit „ersetzt"-Markierung. Hat der Server `ticket` mitgeliefert, entscheidet gastNachrichten.
 * Sonst (heute: nur zeit, text, version) gilt: eine Nachricht mit Version n ist ersetzt, wenn später eine mit n+1 kommt.
 */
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

export default function GastHandy() {
  const t = useTG();
  const { s, a } = useArbio();

  // Buchungen aus den Vorgängen, ohne Doppelte.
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

  const vorschlag = () => {
    const gewaehlt = s.liste.find((v) => v.id === s.auswahl)?.gast?.reservierung_id;
    return gewaehlt || buchungen[0]?.rid || "";
  };
  const [rid, setRid] = useState(vorschlag);
  useEffect(() => {
    if (!rid || !buchungen.some((b) => b.rid === rid)) setRid(vorschlag());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [buchungen]);

  const buchung = buchungen.find((b) => b.rid === rid) || null;
  const vorgangId = buchung
    ? (buchung.vorgaenge.find((v) => v.id === s.auswahl) || buchung.vorgaenge[buchung.vorgaenge.length - 1])?.id ?? null
    : null;

  const [sicht, setSicht] = useState(null);
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");
  useEffect(() => {
    if (!rid) return;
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
  }, [rid, s.version, a]);
  // Beim Wechsel der Buchung die alte Sicht nicht stehen lassen.
  useEffect(() => { setSicht(null); }, [rid]);

  const [eigene, setEigene] = useState(() => EIGENE.get(rid) || []);
  useEffect(() => { setEigene(EIGENE.get(rid) || []); }, [rid]);

  const verlauf = useMemo(() => {
    const arbio = mitErsetzt(sicht?.nachrichten || []).map((n, i) => ({ ...n, von: "arbio", _k: `a${i}` }));
    const selbst = eigene.map((n, i) => ({ ...n, von: n.von || "gast", _k: `g${i}` }));
    return [...arbio, ...selbst].sort((x, y) => String(x.zeit || "").localeCompare(String(y.zeit || "")) || (x.seq ?? 0) - (y.seq ?? 0));
  }, [sicht, eigene]);

  const [text, setText] = useState("");
  const [sendet, setSendet] = useState(false);
  const [chatId, setChatId] = useState(null);
  useEffect(() => { setChatId(null); }, [rid]);
  const senden = async (e) => {
    e.preventDefault();
    const inhalt = text.trim();
    if (!inhalt || !buchung || sendet) return;
    setSendet(true);
    const liveServer = s.modus === "echt" || s.modus === "beispiel";
    let ok = false;
    let antwortText = null;
    if (liveServer) {
      try {
        const res = await chatSenden({ call_id: chatId || undefined, guest: rid, text: inhalt });
        if (res?.call_id) setChatId(res.call_id);
        if (res?.reply) antwortText = res.reply;
        ok = true;
        await a.neuLaden();
      } catch {
        ok = false;
      }
    }
    if (!ok) {
      const body = { quelle: "chat", absender: buchung.name, rolle: "gast", text: inhalt, reservierung_id: rid };
      if (vorgangId != null) body.vorgang_id = vorgangId;
      ok = Boolean(await a.signal(body));
    }
    setSendet(false);
    if (ok) {
      const jetzt = s.jetzt || new Date().toISOString();
      const extra = [{ zeit: jetzt, text: inhalt, seq: Date.now() }];
      if (antwortText) extra.push({ zeit: jetzt, text: antwortText, von: "arbio", seq: Date.now() + 1 });
      const neu = [...(EIGENE.get(rid) || []), ...extra];
      EIGENE.set(rid, neu);
      setEigene(neu);
      setText("");
    }
  };

  const unten = useRef(null);
  useEffect(() => { unten.current?.scrollIntoView({ block: "end" }); }, [verlauf.length]);

  const stand = sicht?.vorgaenge || [];

  return (
    <div className="gh">
      <aside className="gh-seite gh-links">
        <label className="gh-wahl">
          <span className="titel">{t("gast.waehlen")}</span>
          {buchungen.length === 0 ? (
            <span className="leise">{t("gast.keine_buchung")}</span>
          ) : (
            <select className="feld" value={rid} onChange={(e) => setRid(e.target.value)}>
              {buchungen.map((b) => (
                <option key={b.rid} value={b.rid}>{ohneCodes(b.name)} · {b.vorgaenge.map((v) => ohneCodes(v.titel)).join(", ")}</option>
              ))}
            </select>
          )}
        </label>
        <p className="leise gh-satz">{t("gast.erklaerung")}</p>
      </aside>

      <div className="gh-handy" aria-label="Handy des Gastes">
        <div className="gh-bildschirm">
          <div className="gh-statusleiste mono"><span>{s.jetzt ? uhrzeit(s.jetzt) : ""}</span><span className="gh-kerbe" /><span>●●●</span></div>
          <div className="gh-kopf">
            <span className="gh-avatar" style={{ display: "inline-flex", alignItems: "center", justifyContent: "center" }}>
              <ArbioSymbol height={15} color="#ffffff" />
            </span>
            <span className="gh-kopf-text">
              <b>{t("gast.handy.titel")}</b>
              <small className="leise">{t("gast.online")}</small>
            </span>
          </div>

          <div className="gh-stand">
            <div className="gh-stand-titel">{t("gast.status")}</div>
            {!buchung ? (
              <div className="leise klein">{t("gast.keine_buchung")}</div>
            ) : fehler && !sicht ? (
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
            {buchung && verlauf.length === 0 && !laedt && <div className="leer">{t("gast.handy.leer")}</div>}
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
            <div ref={unten} />
          </div>

          <form className="gh-eingabe" onSubmit={senden}>
            <input className="gh-feld" value={text} onChange={(e) => setText(e.target.value)} placeholder={t("gast.schreiben")} disabled={!buchung} />
            <button type="submit" className="gh-senden" disabled={!text.trim() || !buchung || sendet} aria-label={t("gast.senden")}>
              {sendet ? <span className="lade" /> : "↑"}
            </button>
          </form>
        </div>
      </div>

      <aside className="gh-seite gh-rechts">
        <p className="leise gh-satz">{t("gast.erklaerung2")}</p>
      </aside>
    </div>
  );
}
