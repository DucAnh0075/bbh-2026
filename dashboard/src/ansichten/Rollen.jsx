// Bereich 4 „Rollen" (INTEGRATION.md §6 Punkt 4): Umschalter Leitstand, Handwerker, Reinigung, Lager, Finanzen, Gast.
// Jede Rolle sieht nur ihre Tickets (/abteilung/{name}) und kann „erledigt" oder einen Fakt melden.
// Der Leitstand sieht alle Vorgänge und die offenen Freigaben. Die Gast-Sicht ist ein Handy (GastHandy.jsx).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { useT } from "../i18n.js";
import { abteilungLesen, alleTickets, ENDGUELTIG, freigabenAus } from "../daten/normalisieren.js";
import { euro, lesbar as ohneCodes, uhrzeit, zeitpunkt } from "../format.js";
import GastHandy from "./GastHandy.jsx";
import "./rollen.css";

export const ROLLEN = ["leitstand", "handwerker", "reinigung", "lager", "finanzen", "gast"];
// So meldet sich die Rolle als Absender (Daten, deshalb immer deutsch).
const ABSENDER = { leitstand: "Leitstand", handwerker: "Handwerker", reinigung: "Reinigung", lager: "Lager", finanzen: "Finanzen" };

// Texte, die es in i18n.js (noch) nicht gibt. Vorrang hat immer i18n.js.
const LOKAL = {
  de: {
    "rollen.vorgaenge": "Alle Vorgänge",
    "rollen.keine_vorgaenge": "Noch keine Vorgänge. Sobald ein Gast etwas meldet, erscheinen sie hier.",
    "rollen.freigaben_offen": "Offene Freigaben",
    "rollen.laedt": "Tickets werden geladen …",
    "rollen.fehler": "Tickets konnten nicht geladen werden.",
    "rollen.nochmal": "Nochmal versuchen",
    "rollen.offen": "Offen",
    "rollen.abgeschlossen": "Abgeschlossen",
    "rollen.an": "an",
    "rollen.vorgang": "Vorgang",
    "rollen.abbrechen": "Abbrechen",
    "rollen.vorschlaege": "Vorschläge",
    "rollen.gemeldet": "gemeldet",
    "rollen.sub.leitstand": "Alle Vorgänge auf einen Blick. Ein Klick öffnet den Vorgang live.",
    "rollen.sub.handwerker": "Nur die Aufträge, die bei Handwerkern liegen.",
    "rollen.sub.reinigung": "Nur die Aufgaben der Reinigung.",
    "rollen.sub.lager": "Nur Entnahmen und Rückgaben im Lager.",
    "rollen.sub.finanzen": "Nur Buchungen und Freigaben für die Finanzen.",
    "rollen.sub.gast": "",
    "rollen.wartet_freigabe": "wartet auf Freigabe",
    "rollen.nichts_offen": "Nichts offen für diese Rolle.",
    "rollen.freigaben_zahl": "Freigaben offen",
    "rollen.freigabe_eins": "Freigabe offen",
    "rollen.tickets_zahl": "Tickets offen",
  },
  en: {
    "rollen.vorgaenge": "All cases",
    "rollen.keine_vorgaenge": "No cases yet. As soon as a guest reports something, they appear here.",
    "rollen.freigaben_offen": "Open approvals",
    "rollen.laedt": "Loading tickets …",
    "rollen.fehler": "Could not load the tickets.",
    "rollen.nochmal": "Try again",
    "rollen.offen": "Open",
    "rollen.abgeschlossen": "Closed",
    "rollen.an": "to",
    "rollen.vorgang": "Case",
    "rollen.abbrechen": "Cancel",
    "rollen.vorschlaege": "Suggestions",
    "rollen.gemeldet": "reported",
    "rollen.sub.leitstand": "Every case at a glance. A click opens it live.",
    "rollen.sub.handwerker": "Only the jobs assigned to technicians.",
    "rollen.sub.reinigung": "Only the cleaning team's tasks.",
    "rollen.sub.lager": "Only stock withdrawals and returns.",
    "rollen.sub.finanzen": "Only bookings and approvals for finance.",
    "rollen.sub.gast": "",
    "rollen.wartet_freigabe": "awaiting approval",
    "rollen.nichts_offen": "Nothing open for this role.",
    "rollen.freigaben_zahl": "approvals pending",
    "rollen.freigabe_eins": "approval pending",
    "rollen.tickets_zahl": "open tickets",
  },
};

/** t() mit lokaler Ersatztabelle. */
export function useTL() {
  const t = useT();
  return useMemo(() => {
    const f = (k) => {
      const v = t(k);
      if (v !== k) return v;
      return LOKAL[t.sprache]?.[k] ?? LOKAL.de[k] ?? k;
    };
    f.w = t.w;
    f.sprache = t.sprache;
    return f;
  }, [t]);
}

function rolleAusHash() {
  const teile = (window.location.hash || "").replace(/^#\/?/, "").split("/");
  if (teile[0] === "rollen" && ROLLEN.includes(teile[1])) return teile[1];
  try {
    const r = sessionStorage.getItem("arbio.rolle");
    if (ROLLEN.includes(r)) return r;
  } catch { /* egal */ }
  return "leitstand";
}

export default function Rollen({ gehe }) {
  const t = useTL();
  const { s } = useArbio();
  const [rolle, setRolle] = useState(rolleAusHash);

  useEffect(() => {
    const f = () => {
      const teile = (window.location.hash || "").replace(/^#\/?/, "").split("/");
      if (teile[0] === "rollen" && ROLLEN.includes(teile[1])) setRolle(teile[1]);
    };
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);

  useEffect(() => {
    const ziel = `#rollen/${rolle}`;
    if (window.location.hash !== ziel) window.history.replaceState(null, "", ziel);
    try { sessionStorage.setItem("arbio.rolle", rolle); } catch { /* egal */ }
  }, [rolle]);

  const freigabenZahl = Object.values(s.vorgaenge).flatMap(freigabenAus).length;

  return (
    <div className="rl">
      <div className="rl-kopf">
        <div className="rl-umschalter" role="tablist">
          {ROLLEN.map((r) => (
            <button key={r} role="tab" aria-selected={rolle === r} className={rolle === r ? "an" : ""} onClick={() => setRolle(r)}>
              {t(`rollen.${r}`)}
              {r === "leitstand" && freigabenZahl > 0 && <span className="rl-zahl mono">{freigabenZahl}</span>}
            </button>
          ))}
        </div>
        {t(`rollen.sub.${rolle}`) && <span className="leise rl-unterzeile">{t(`rollen.sub.${rolle}`)}</span>}
      </div>
      <div className="rl-flaeche">
        {rolle === "leitstand" ? <Leitstand gehe={gehe} />
          : rolle === "gast" ? <GastHandy />
          : <Abteilung key={rolle} rolle={rolle} />}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ Leitstand */

function dringTon(d) {
  return d === "dringend" ? "dringend" : d === "hoch" ? "hoch" : "";
}

function Leitstand({ gehe }) {
  const t = useTL();
  const { s, a } = useArbio();
  const freigaben = Object.values(s.vorgaenge).flatMap(freigabenAus);

  return (
    <div className="rl-leitstand">
      <section className="karte rl-spalte">
        <h2 className="titel">{t("rollen.vorgaenge")} <span className="mono leise">{s.liste.length || ""}</span></h2>
        {s.liste.length === 0 ? (
          <div className="leer">{t("rollen.keine_vorgaenge")}</div>
        ) : (
          <div className="scroll rl-liste">
            {s.liste.map((v) => {
              const fz = Array.isArray(v.freigaben_offen) ? v.freigaben_offen.length : Number(v.freigaben_offen) || 0;
              const rep = v.dringlichkeit?.reparatur;
              const stufe = Number(v.stufe) || 0;
              return (
                <button key={v.id} className={`rl-vorgang ${s.auswahl === v.id ? "gewaehlt" : ""}`}
                  onClick={() => { a.waehlen(v.id); gehe("live"); }} title={t("rollen.oeffnen")}>
                  <span className="mono leise rl-vid">V{v.id}</span>
                  <span className="rl-vorgang-haupt">
                    <span className="fett abschneiden">{ohneCodes(v.titel)}</span>
                    <span className="leise klein abschneiden">
                      {[v.wohnung?.name, v.gast?.name].filter(Boolean).map(ohneCodes).join(" · ")}
                    </span>
                  </span>
                  <span className="rl-vorgang-chips">
                    {rep && <span className={`chip ${dringTon(rep)}`}>{t.w("dringlichkeit", rep)}</span>}
                    {v.weg?.aktuell && <span className="chip umriss">{t.w("weg", v.weg.aktuell)}</span>}
                  </span>
                  <span className="rl-stufe" title={`${t("stufe")}: ${t(`stufe.${stufe}`)}`}>
                    {[1, 2, 3, 4, 5].map((n) => <i key={n} className={n <= stufe ? "an" : ""} />)}
                    <small className="leise">{t(`stufe.${stufe}`)}</small>
                  </span>
                  <span className="rl-zahlen klein">
                    <span><b className="mono">{v.offene_tickets ?? 0}</b> <span className="leise">{t("rollen.tickets_zahl")}</span></span>
                    {fz > 0 && <span className="rl-fz"><b className="mono">{fz}</b> {t(fz === 1 ? "rollen.freigabe_eins" : "rollen.freigaben_zahl")}</span>}
                  </span>
                  <span className="rl-status"><span className="chip">{t.w("status", v.status)}</span></span>
                  <span className="rl-pfeil leise" aria-hidden>›</span>
                </button>
              );
            })}
          </div>
        )}
      </section>

      <section className="karte rl-spalte rl-freigaben">
        <h2 className="titel">{t("rollen.freigaben_offen")} {freigaben.length > 0 && <span className="mono leise">{freigaben.length}</span>}</h2>
        {freigaben.length === 0 ? (
          <div className="leer">{t("freigaben.leer")}</div>
        ) : (
          <div className="scroll rl-liste">
            {freigaben.map((f) => <FreigabeKarte key={f.ticket_id} f={f} />)}
          </div>
        )}
      </section>
    </div>
  );
}

function FreigabeKarte({ f }) {
  const t = useTL();
  const { a } = useArbio();
  const [laeuft, setLaeuft] = useState(null);
  // Ohne Betrag setzt der Lead ihn beim Freigeben (Spec §17.6); nie eine Freigabe ohne Betrag schicken.
  const ohneBetrag = f.betrag_eur == null;
  const [betrag, setBetrag] = useState("");
  const zahl = Number(String(betrag).replace(",", "."));
  const gesperrt = !!f.buchung_ohne_betrag;
  const betragOk = !gesperrt && (!ohneBetrag || (betrag !== "" && Number.isFinite(zahl) && zahl >= 0));
  const klick = async (aktion) => {
    setLaeuft(aktion);
    const extra = { absender: ABSENDER.leitstand };
    if (aktion === "freigeben") extra.betrag_eur = ohneBetrag ? zahl : f.betrag_eur;
    await a.ticket(aktion, f.ticket_id, extra, f.vorgang_id);
    setLaeuft(null);
  };
  return (
    <div className="rl-freigabe">
      <div className="zeile">
        <span className="rl-betrag mono">{euro(f.betrag_eur) || "–"}</span>
        <span className="wachsen" />
        <span className="leise klein">V{f.vorgang_id} · {ohneCodes(f.vorgang_titel)}</span>
      </div>
      <div className="fett">{ohneCodes(f.wofuer)}</div>
      {f.grund && <div className="leise klein">{ohneCodes(f.grund)}</div>}
      <div className="leise klein">
        {f.bei && <>{t("freigaben.bei")} <span className="rl-dunkel">{t.w("abteilung", f.bei)}</span></>}
        {f.seit && <> · {t("freigaben.seit")} <span className="mono">{uhrzeit(f.seit)}</span></>}
      </div>
      {ohneBetrag && !gesperrt && (
        <input className="feld mono" style={{ marginTop: 8, width: "100%" }} inputMode="decimal"
          placeholder={t.sprache === "en" ? "Amount € (required to approve)" : "Betrag € (zum Freigeben nötig)"}
          value={betrag} onChange={(e) => setBetrag(e.target.value)} />
      )}
      {f.buchung_ohne_betrag && <div className="fg-warnung">{t.sprache === "en" ? "Price missing in the backend: approving would create a booking without an amount. Reject or clarify the price first." : "Preis fehlt im Backend: Freigeben würde eine Buchung ohne Betrag anlegen. Bitte ablehnen oder den Preis erst klären."}</div>}
      <div className="zeile rl-knoepfe">
        <button className="knopf dunkel" disabled={!!laeuft || !betragOk} onClick={() => klick("freigeben")}>
          {laeuft === "freigeben" ? <span className="lade" /> : t("freigaben.freigeben")}
        </button>
        <button className="knopf" disabled={!!laeuft} onClick={() => klick("ablehnen")}>
          {laeuft === "ablehnen" ? <span className="lade" /> : t("freigaben.ablehnen")}
        </button>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ Abteilungen */

/** Ersatz, falls die Quelle kein /abteilung kann: aus den geladenen Vorgängen ableiten (wie bruecke_json.abteilung). */
function abteilungAusVorgaengen(vorgaenge, name) {
  const n = name.toLowerCase();
  const aus = [];
  for (const v of Object.values(vorgaenge || {})) {
    for (const { ticket } of alleTickets(v.tickets)) {
      if ([ticket.abteilung, ticket.an, ticket.freigabe_bei].some((x) => String(x || "").toLowerCase() === n)) {
        aus.push({ ...ticket, vorgang_id: v.id, vorgang_titel: v.titel });
      }
    }
  }
  return aus;
}

function fristWert(t) {
  return t.frist ? String(t.frist) : "9999";
}

function Abteilung({ rolle }) {
  const t = useTL();
  const { s, a } = useArbio();
  const [tickets, setTickets] = useState(null); // null = noch nie geladen
  const [fehler, setFehler] = useState("");
  const [versuch, setVersuch] = useState(0);
  const vorgaengeRef = useRef(s.vorgaenge);
  vorgaengeRef.current = s.vorgaenge;

  useEffect(() => {
    let aus = false;
    (async () => {
      const q = a.quelle();
      try {
        const roh = q?.abteilung ? await q.abteilung(rolle) : abteilungAusVorgaengen(vorgaengeRef.current, rolle);
        if (!aus) { setTickets(abteilungLesen(roh)); setFehler(""); }
      } catch (e) {
        if (aus) return;
        if (e?.status === 404) { setTickets(abteilungAusVorgaengen(vorgaengeRef.current, rolle)); setFehler(""); }
        else setFehler(e?.message || String(e));
      }
    })();
    return () => { aus = true; };
  }, [rolle, s.version, versuch, a]);

  const { offen, fertig } = useMemo(() => {
    const liste = tickets || [];
    const o = liste.filter((x) => !ENDGUELTIG.has(x.status)).sort((x, y) => fristWert(x).localeCompare(fristWert(y)));
    const f = liste.filter((x) => ENDGUELTIG.has(x.status));
    return { offen: o, fertig: f };
  }, [tickets]);

  if (tickets === null && fehler) {
    return (
      <div className="rl-mitte">
        <div className="fehlerkasten">{t("rollen.fehler")} <span className="klein">({fehler})</span></div>
        <button className="knopf" onClick={() => setVersuch((n) => n + 1)}>{t("rollen.nochmal")}</button>
      </div>
    );
  }
  if (tickets === null) return <div className="leer gross"><span className="lade" /> {t("rollen.laedt")}</div>;

  return (
    <section className="karte rl-abteilung">
      {fehler && <div className="fehlerkasten klein rl-hinweis">{t("rollen.fehler")} ({fehler})</div>}
      {tickets.length === 0 ? (
        <div className="leer gross">{t("rollen.leer")}</div>
      ) : (
        <div className="scroll rl-tickets">
          <div className="rl-gruppe titel">{t("rollen.offen")} <span className="mono">{offen.length}</span></div>
          {offen.length === 0 && <div className="leer">{t("rollen.nichts_offen")}</div>}
          {offen.map((x) => <TicketZeile key={x.id} tk={x} rolle={rolle} />)}
          {fertig.length > 0 && <div className="rl-gruppe titel">{t("rollen.abgeschlossen")} <span className="mono">{fertig.length}</span></div>}
          {fertig.map((x) => <TicketZeile key={x.id} tk={x} rolle={rolle} fertig />)}
        </div>
      )}
    </section>
  );
}

function statusTon(st) {
  if (st === "wartet_freigabe" || st === "blockiert") return "hoch";
  return "";
}

/** Vorschläge je Rolle für das Fakt-Formular. */
function vorschlaege(rolle, tk) {
  // Teil = erstes großgeschriebenes Wort nach dem ersten („Melden, ob Mischbatterie im Lager ist“), sonst das erste.
  const woerter = String(tk.ergebnis || "").replace(/[.,:;!?]/g, " ").split(/\s+/).filter(Boolean);
  const teil = woerter.slice(1).find((w) => /^[A-ZÄÖÜ][a-zäöüß]/.test(w) && w !== "Lager") || woerter[0] || "";
  // Faktnamen wie im Backend (Tagebuch): defekt=nein heißt behoben, teil_noetig, kosten_eur (über Limit -> Freigabe).
  if (rolle === "lager") return [{ fakt: "teil_im_lager", wert: "ja", bezug: teil }, { fakt: "teil_im_lager", wert: "nein", bezug: teil }];
  if (rolle === "handwerker") return [{ fakt: "defekt", wert: "nein", bezug: "" }, { fakt: "teil_noetig", wert: teil || "Mischbatterie", bezug: "" },
    { fakt: "kosten_eur", wert: "450", bezug: "" }];
  if (rolle === "reinigung") return [{ fakt: "bezugsfertig", wert: "ja", bezug: "" }, { fakt: "bezugsfertig", wert: "nein", bezug: "" }];
  return [];
}

function TicketZeile({ tk, rolle, fertig = false }) {
  const t = useTL();
  const { a } = useArbio();
  const [formOffen, setFormOffen] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  const [ok, setOk] = useState(false);
  const okTimer = useRef(null);
  useEffect(() => () => clearTimeout(okTimer.current), []);

  const zeigeOk = useCallback(() => {
    setOk(true);
    clearTimeout(okTimer.current);
    okTimer.current = setTimeout(() => setOk(false), 2200);
  }, []);

  const erledigt = async () => {
    setLaeuft(true);
    const r = await a.ticket("erledigt", tk.id, { absender: ABSENDER[rolle] }, tk.vorgang_id);
    setLaeuft(false);
    if (r) zeigeOk();
  };

  const kannErledigt = tk.status === "offen" || tk.status === "ausgefuehrt";
  const an = tk.an && tk.an !== tk.abteilung ? tk.an : null;

  return (
    <div className={`rl-ticket ${fertig ? "fertig" : ""} ${tk.status === "zurueckgezogen" ? "zurueck" : ""}`}>
      <div className="rl-ticket-zeile">
        <span className="rl-aktion klein">{t.w("aktion", tk.aktion)}</span>
        <span className="rl-ticket-haupt">
          <span className="rl-ergebnis fett">{ohneCodes(tk.ergebnis || tk.id)}</span>
          <span className="leise klein abschneiden">
            {an && <>{t("rollen.an")} {ohneCodes(t.w("abteilung", an))} · </>}
            <span className="mono">V{tk.vorgang_id}</span> {ohneCodes(tk.vorgang_titel || "")}
            {tk.status === "zurueckgezogen" && tk.grund && <> · {t("ticket.grund")} {ohneCodes(tk.grund)}</>}
          </span>
        </span>
        <span className="rl-frist mono klein">{tk.frist ? zeitpunkt(tk.frist, t.sprache) : ""}</span>
        <span className="rl-betragzelle mono">{euro(tk.betrag_eur)}</span>
        <span className="rl-statuszelle"><span className={`chip ${statusTon(tk.status)}`}>{t.w("status", tk.status)}</span></span>
        <span className="rl-tun">
          {ok && <span className="chip system rl-ok" role="status">✓</span>}
          {!fertig && kannErledigt && (
            <button className="knopf klein dunkel" disabled={laeuft} onClick={erledigt}>
              {laeuft ? <span className="lade" /> : t("rollen.erledigt")}
            </button>
          )}
          {tk.status !== "zurueckgezogen" && (
            <button className={`knopf klein ${formOffen ? "an" : ""}`} onClick={() => setFormOffen(!formOffen)}>{t("rollen.fakt")}</button>
          )}
        </span>
      </div>
      {formOffen && (
        <FaktFormular tk={tk} rolle={rolle} schliessen={() => setFormOffen(false)} gemeldet={() => { setFormOffen(false); zeigeOk(); }} />
      )}
    </div>
  );
}

function FaktFormular({ tk, rolle, schliessen, gemeldet }) {
  const t = useTL();
  const { a } = useArbio();
  const vor = vorschlaege(rolle, tk);
  const [fakt, setFakt] = useState("");
  const [wert, setWert] = useState("");
  const [bezug, setBezug] = useState("");
  const [laeuft, setLaeuft] = useState(false);
  const wertRef = useRef(null);
  const faktRef = useRef(null);
  useEffect(() => { faktRef.current?.focus(); }, []);

  const uebernehmen = (v) => {
    setFakt(v.fakt);
    setWert(v.wert);
    setBezug(v.bezug);
    if (!v.wert) setTimeout(() => wertRef.current?.focus(), 0);
  };

  const senden = async (e) => {
    e.preventDefault();
    if (!fakt.trim() || !wert.trim()) return;
    setLaeuft(true);
    const body = { vorgang_id: tk.vorgang_id, fakt: fakt.trim(), wert: wert.trim(), rolle, absender: ABSENDER[rolle] };
    if (bezug.trim()) body.bezug = bezug.trim();
    const r = await a.fakt(body);
    setLaeuft(false);
    if (r) gemeldet();
  };

  return (
    <form className="rl-fakt" onSubmit={senden}>
      {vor.length > 0 && (
        <div className="zeile rl-vorschlaege">
          <span className="leise klein">{t("rollen.vorschlaege")}</span>
          {vor.map((v) => (
            <button type="button" key={v.fakt + v.wert} className="chip umriss rl-vorschlag mono" onClick={() => uebernehmen(v)}>
              {v.fakt}={v.wert || "…"}{v.bezug ? ` · ${v.bezug}` : ""}
            </button>
          ))}
        </div>
      )}
      <div className="zeile">
        <input ref={faktRef} className="feld mono" placeholder={t("rollen.fakt.fakt")} value={fakt} onChange={(e) => setFakt(e.target.value)} />
        <input ref={wertRef} className="feld mono rl-wert" placeholder={t("rollen.fakt.wert")} value={wert} onChange={(e) => setWert(e.target.value)} />
        <input className="feld" placeholder={t("rollen.fakt.bezug")} value={bezug} onChange={(e) => setBezug(e.target.value)} />
        <button type="submit" className="knopf dunkel klein" disabled={laeuft || !fakt.trim() || !wert.trim()}>
          {laeuft ? <span className="lade" /> : t("rollen.fakt.senden")}
        </button>
        <button type="button" className="knopf klein" onClick={schliessen}>{t("rollen.abbrechen")}</button>
      </div>
    </form>
  );
}
