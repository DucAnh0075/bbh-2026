// Live-Ansicht (Hauptbildschirm der Demo): links das Gespräch, Mitte ein Vorgang mit Weg, Kosten und Ticket-Baum,
// rechts die Entscheidungen, was wir wissen, und das Protokoll. Passt ohne Seiten-Scrollen auf einen Laptop.
import { useEffect, useMemo, useRef, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { useT } from "../i18n.js";
import { ENDGUELTIG, freigabenAus, nachAbteilung, stabilSortieren, zeileLesen, zeilenTon } from "../daten/normalisieren.js";
import { datum, euro, lesbar, uhrzeit, zeitpunkt } from "../format.js";

/** Freitext für den Bildschirm: ohne Codes und ohne Markdown-Backticks. */
const ohneCodes = lesbar;

export default function Live() {
  const { s } = useArbio();
  const v = s.auswahl != null ? s.vorgaenge[s.auswahl] : null;
  return (
    <div className="live">
      <Gespraech v={v} />
      <section className="live-mitte">
        <VorgangReiter />
        {v ? <Vorgang v={v} /> : <VorgangLeer />}
      </section>
      <aside className="live-rechts">
        <Freigaben />
        {v && <Wissen v={v} />}
        {v && <Protokoll v={v} />}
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
      <div className="leer-symbol" aria-hidden>◎</div>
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

function VorgangReiter() {
  const { s, a } = useArbio();
  const t = useT();
  const leiste = useRef(null);
  // Der gewählte Reiter bleibt sichtbar, auch bei vielen Vorgängen.
  useEffect(() => {
    const an = leiste.current?.querySelector(".reiter-knopf.an");
    if (an?.scrollIntoView) an.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
  }, [s.auswahl, s.liste.length]);
  if (!s.liste.length) return null;
  return (
    <div className="reiter scroll" role="tablist" ref={leiste}>
      {s.liste.map((x) => {
        const geaendert = s.aenderungen[x.id] && Object.keys(s.aenderungen[x.id]).length > 0;
        const freigaben = Array.isArray(x.freigaben_offen) ? x.freigaben_offen.length : Number(x.freigaben_offen || 0);
        return (
          <button key={x.id} role="tab" aria-selected={s.auswahl === x.id}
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
        title={t.sprache === "en" ? "Follow the case that changes" : "Dem Vorgang folgen, der sich ändert"}>
        {t.sprache === "en" ? "follow" : "folgen"}
      </button>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Vorgang

function Vorgang({ v }) {
  return (
    <div className="vorgang">
      <VorgangKopf v={v} />
      <WegKosten v={v} />
      <Baum v={v} />
    </div>
  );
}

function VorgangKopf({ v }) {
  const t = useT();
  const d = v.dringlichkeit || {};
  return (
    <header className="vk">
      <div className="vk-oben">
        <div className="wachsen">
          <div className="vk-meta">
            <span className="mono">V{v.id}</span>
            {v.fallart && <span>{t.w("fallart", v.fallart)}</span>}
            {v.objekt && <span>· {ohneCodes(v.objekt)}</span>}
            {v.wohnung?.name && <span>· {ohneCodes(v.wohnung.name)}</span>}
            {v.gast?.name && <span>· {ohneCodes(v.gast.name)}{v.gast.sprache ? ` (${v.gast.sprache})` : ""}</span>}
          </div>
          <h1 className="vk-titel">{ohneCodes(v.titel)}</h1>
        </div>
        <Stufe stufe={v.stufe} status={v.status} />
      </div>
      <div className="vk-dring">
        {d.gast && <span className={`chip ${d.gast === "hoch" ? "hoch" : ""}`}>{t("dringlichkeit.gast")}: {t.w("dringlichkeit", d.gast)}</span>}
        {d.reparatur && <span className={`chip ${d.reparatur === "dringend" ? "dringend" : d.reparatur === "hoch" ? "hoch" : ""}`}>{t("dringlichkeit.reparatur")}: {t.w("dringlichkeit", d.reparatur)}</span>}
        {d.grund && <span className="vk-grund">{ohneCodes(d.grund)}</span>}
      </div>
    </header>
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

function Baum({ v }) {
  const { s } = useArbio();
  const t = useT();
  // Reihenfolge je Vorgang merken, damit nichts springt, wenn das Backend anders sortiert.
  const reihen = useRef({});
  if (!reihen.current[v.id]) reihen.current[v.id] = new Map();
  const tickets = useMemo(() => stabilSortieren(v.tickets || [], reihen.current[v.id]), [v.tickets, v.id]);
  const gruppen = nachAbteilung(tickets);
  const aenderungen = s.aenderungen[v.id] || {};
  // Was sich gerade geändert hat, als ein Satz über dem Baum (verschwindet mit der Hervorhebung).
  const zaehl = { neu: 0, zurueck: 0, geaendert: 0 };
  for (const x of Object.values(aenderungen)) zaehl[x.art] = (zaehl[x.art] || 0) + 1;
  const en = t.sprache === "en";
  const teile = [
    zaehl.neu && `${zaehl.neu} ${en ? "new" : "neu"}`,
    zaehl.zurueck && `${zaehl.zurueck} ${en ? "withdrawn" : "zurückgezogen"}`,
    zaehl.geaendert && `${zaehl.geaendert} ${en ? "changed" : "geändert"}`,
  ].filter(Boolean);
  return (
    <section className="baum">
      <h2 className="titel">
        {t("baum")}
        {teile.length > 0 && <span key={teile.join()} className="baum-gerade">{en ? "Just now" : "Gerade"}: {teile.join(" · ")}</span>}
      </h2>
      <div className="baum-liste scroll">
        {!gruppen.length && <div className="leer">{t("baum.leer")}</div>}
        {gruppen.map((g) => (
          <div key={g.abteilung} className="abt">
            <div className="abt-kopf">
              <span className="abt-name">{t.w("abteilung", g.abteilung)}</span>
              {g.offen > 0 && <span className="abt-offen mono">{g.offen} {t("baum.offen")}</span>}
            </div>
            {g.tickets.map((x) => <TicketZeile key={x.id} x={x} tiefe={0} aenderungen={aenderungen} elternAbt={g.abteilung} />)}
          </div>
        ))}
      </div>
    </section>
  );
}

function TicketZeile({ x, tiefe, aenderungen, elternAbt }) {
  const t = useT();
  const aend = aenderungen[x.id]?.art || null;
  const zurueck = x.status === "zurueckgezogen";
  const fertig = x.status === "erledigt";
  const klasse = ["tk", `st-${x.status}`, aend ? `t-${aend}` : "", zurueck ? "ist-zurueck" : "", fertig ? "ist-fertig" : ""].join(" ");
  const zeile = useRef(null);
  // Neues oder zurückgezogenes Ticket außerhalb des Bildes: sanft ins Bild holen (nur so weit wie nötig).
  useEffect(() => {
    if ((aend === "neu" || aend === "zurueck") && zeile.current?.scrollIntoView) {
      zeile.current.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [aend]);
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
          <span className="tk-status">{t.w("status", x.status)}</span>
        </div>
      </div>
      {(x.kinder || []).length > 0 && (
        <div className="tk-kinder">
          {x.kinder.map((k) => <TicketZeile key={k.id} x={k} tiefe={tiefe + 1} aenderungen={aenderungen} elternAbt={x.abteilung} />)}
        </div>
      )}
    </div>
  );
}

function StatusPunkt({ status }) {
  const zeichen = { erledigt: "✓", zurueckgezogen: "↺", blockiert: "!", wartet_freigabe: "€" }[status] || "";
  return <span className={`sp sp-${status}`} aria-hidden>{zeichen}</span>;
}

// ------------------------------------------------------------------------------------------------ Freigaben

function Freigaben() {
  const { s, a } = useArbio();
  const t = useT();
  const alle = Object.values(s.vorgaenge).flatMap(freigabenAus)
    .sort((x, y) => (x.vorgang_id === s.auswahl ? -1 : 0) - (y.vorgang_id === s.auswahl ? -1 : 0));
  return (
    <section className={`freigaben karte ${alle.length ? "hat" : ""}`}>
      <h2 className="titel">{t("freigaben")}{alle.length > 0 && <span className="zahl-dunkel">{alle.length}</span>}</h2>
      {!alle.length && <div className="freigaben-leer">{t("freigaben.leer")}</div>}
      {alle.map((f) => <FreigabeKarte key={f.ticket_id} f={f} a={a} t={t} aktuell={f.vorgang_id === s.auswahl} />)}
    </section>
  );
}

function FreigabeKarte({ f, a, t, aktuell }) {
  const [laeuft, setLaeuft] = useState(null);
  const [grundOffen, setGrundOffen] = useState(false);
  const [grund, setGrund] = useState("");
  // Ohne Betrag setzt der Lead ihn beim Freigeben (Spec §17.6); eine Freigabe ohne Betrag schickt die Oberfläche nie.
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

// ------------------------------------------------------------------------------------------------ Wissen

function Wissen({ v }) {
  const t = useT();
  const k = v.kette || {};
  const fakten = (v.faktenblatt || []).slice(0, 4);
  const hatKette = k.gast_bis || k.naechste_anreise;
  if (!hatKette && !fakten.length) return null;
  return (
    <section className="wissen karte">
      {hatKette && (
        <>
          <h2 className="titel">{t("kette")}</h2>
          <div className="kette">
            {k.gast_bis && <div><small>{t("kette.gast_bis")}</small><span className="mono">{datum(k.gast_bis, t.sprache)}</span></div>}
            {k.luecke_tage != null && <div><small>{t("kette.luecke")}</small><span className="mono">{k.luecke_tage} {t("kette.tage")}</span></div>}
            {k.naechste_anreise && <div className={k.anreise_gefaehrdet ? "gefahr" : ""}><small>{k.anreise_gefaehrdet ? t("kette.gefaehrdet") : t("kette.naechste")}</small><span className="mono">{datum(k.naechste_anreise, t.sprache)}</span></div>}
          </div>
        </>
      )}
      {fakten.length > 0 && (
        <>
          <h2 className="titel" style={{ marginTop: hatKette ? 12 : 0 }}>{t("fakten")}</h2>
          <ul className="fakten">{fakten.map((f, i) => <li key={i}>{ohneCodes(f)}</li>)}</ul>
        </>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Protokoll

function Protokoll({ v }) {
  const t = useT();
  const zeilen = (v.protokoll || []).map((z, i) => zeileLesen(z, i + 1));
  const box = useRef(null);
  const anzahl = useRef(zeilen.length);
  const vid = useRef(v.id);
  const neuAb = vid.current === v.id ? anzahl.current : zeilen.length;
  useEffect(() => {
    anzahl.current = zeilen.length;
    vid.current = v.id;
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [zeilen.length, v.id]);
  return (
    <section className="protokoll karte">
      <h2 className="titel">{t("protokoll")}</h2>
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
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Gespräch

const TOOL_TEXT = {
  de: {
    identify_caller: "Anrufer erkannt", search_knowledge: "Wissen nachgeschlagen", get_reservation: "Buchung gelesen",
    create_case: "Vorgang gemeldet", move_cleaning: "Reinigung verschoben", relocate_guest: "Umzug geprüft",
    handle_emergency: "Notfall gemeldet", offer_goodwill: "Kulanz angefragt", inform_next_guest: "Nächsten Gast informiert",
    update_lexikon: "Wissen ergänzt", confirm_resolution: "Lösung bestätigt", send_access_code: "Zugang per SMS",
    create_job: "Auftrag an die Pipeline", check_availability: "Freie Wohnungen geprüft", check_cleaning_plan: "Reinigungsplan gelesen",
    get_lock_status: "Schloss geprüft", get_stay_context: "Aufenthalt gelesen", notify_person: "Person benachrichtigt",
    remote_unlock: "Tür aus der Ferne geöffnet", send_access_instructions_sms: "Zugang per SMS geschickt",
    switch_language: "Sprache gewechselt", end_call: "Gespräch beendet",
  },
  en: {
    identify_caller: "Caller identified", search_knowledge: "Looked up knowledge", get_reservation: "Read booking",
    create_case: "Case reported", move_cleaning: "Cleaning moved", relocate_guest: "Move checked",
    handle_emergency: "Emergency reported", offer_goodwill: "Goodwill requested", inform_next_guest: "Next guest informed",
    update_lexikon: "Knowledge added", confirm_resolution: "Fix confirmed", send_access_code: "Access by SMS",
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
  const box = useRef(null);
  // Anruf zum gewählten Vorgang (gleiche Reservierung), sonst der neueste.
  const callId = useMemo(() => {
    const rid = v?.gast?.reservierung_id;
    const passend = [...s.anrufReihe].reverse().find((id) => rid && s.anrufe[id]?.call?.reservation_id === rid);
    if (passend) return passend;
    // Ein fremder Anruf nur, solange er läuft (dann gehört er gleich zu einem neuen Vorgang); sonst die Eingänge.
    const neuester = s.anrufReihe[s.anrufReihe.length - 1];
    return neuester && (s.anrufe[neuester]?.aktiv || !v) ? neuester : null;
  }, [s.anrufReihe, s.anrufe, v?.gast?.reservierung_id]);
  const anruf = callId ? s.anrufe[callId] : null;
  const zeilen = anruf ? anruf.zeilen : eingaenge(v, s.protokoll);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [zeilen.length, callId]);
  const kanal = anruf?.call?.channel;
  return (
    <section className="gespraech">
      <div className="gs-kopf">
        <h2 className="titel" style={{ margin: 0 }}>{anruf ? t("gespraech") : t("gespraech.eingang")}</h2>
        {anruf && (
          <span className={`gs-status ${anruf.aktiv ? "live" : ""}`}>
            <i />{anruf.aktiv ? t("gespraech.live") : t("gespraech.beendet")}
          </span>
        )}
      </div>
      {anruf && (
        <div className="gs-wer">
          <span className="fett">{ohneCodes(anruf.call?.guest_name) || "—"}</span>
          <span className="leise"> · {kanal === "phone" ? t("gespraech.anruf") : kanal === "text" ? t("gespraech.text") : t("gespraech.browser")}</span>
        </div>
      )}
      <div className="gs-liste scroll" ref={box}>
        {!zeilen.length && <div className="leer">{t("gespraech.leer")}</div>}
        {zeilen.map((z, i) => <GsZeile key={z.seq ?? i} z={z} sprache={t.sprache} t={t} />)}
      </div>
      <GastSchreiben v={v} a={a} t={t} />
    </section>
  );
}

function GsZeile({ z, sprache, t }) {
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

/** Ohne Anruf: was zum Vorgang hereinkam (EINGANG-Zeilen) und was das Tagebuch festhält. */
function eingaenge(v, global = []) {
  if (!v) return [];
  const aus = [];
  const roh = (v.protokoll || []).map((x, i) => zeileLesen(x, i + 1));
  // Erste Meldung: Die EINGANG-Zeile trägt im Echtmodus noch keine vorgang_id; sie steht im globalen Protokoll
  // direkt vor „ZUORDNEN V<id>: neuer Vorgang“.
  const gl = global || [];
  gl.forEach((z, i) => {
    const n = gl[i + 1];
    if (String(z.art).toUpperCase() === "EINGANG" && z.vorgang_id == null && n && n.vorgang_id === v.id
      && String(n.art).toUpperCase() === "ZUORDNEN" && !roh.some((r) => r.zeit === z.zeit && r.text === z.text)) roh.unshift(z);
  });
  roh.forEach((z, i) => {
    if (String(z.art).toUpperCase() === "EINGANG") {
      // Formen: "Gast M1: Text" oder "chat von Gast (gast): Text"
      const m = z.text.match(/^\S+ von (.+?) \(([^)]+)\): (.*)$/s);
      const [wer, rolle, text] = m ? [m[1], m[2], m[3]] : [z.text.split(": ")[0], "", z.text.split(": ").slice(1).join(": ") || z.text];
      const istGast = rolle ? /gast|guest/i.test(rolle) : /gast|guest/i.test(wer) || wer === v.gast?.name;
      if (/^(system|uhr|pipeline)$/i.test(rolle) || /^(uhr|pipeline)$/i.test(wer) || /\((system|uhr)\)/i.test(z.text)) return;
      aus.push({ rolle: istGast ? "guest" : "system", text: istGast ? text : `${wer}: ${text}`, zeit: z.zeit, seq: `p${z.nr ?? i}` });
    }
  });
  // Fakten aus dem Tagebuch nur, wenn zur selben Minute keine Eingangszeile desselben Absenders steht (sonst doppelt).
  const schonDa = new Set(aus.map((x) => `${uhrzeit(x.zeit)}`));
  (v.tagebuch || []).forEach((e) => {
    if (e.rolle === "gast" || ["system", "pipeline", "uhr"].includes(String(e.rolle).toLowerCase())
      || /^(pipeline|uhr)$/i.test(e.absender || "") || schonDa.has(uhrzeit(e.zeit))) return;
    aus.push({ rolle: "system", text: `${e.absender}: ${faktText(e.fakt, e.wert)}`, zeit: e.zeit, seq: `t${e.nr}` });
  });
  return aus.sort((x, y) => String(uhrzeit(x.zeit)).localeCompare(String(uhrzeit(y.zeit))));
}

/** Fakt lesbar: Werte, die als JSON kommen (z. B. eine Zusage), werden zu „zusage: spaet checkout 12:30“. */
function faktText(fakt, wert) {
  const w = String(wert ?? "");
  if (w.startsWith("{")) {
    try {
      const o = JSON.parse(w);
      const teile = [o.art, o.wert, o.faellig && `bis ${o.faellig}`].filter(Boolean).map((x) => String(x).replace(/_/g, " "));
      return `${fakt}: ${teile.join(" ") || "…"}`;
    } catch {
      return `${fakt}`;
    }
  }
  return `${fakt} = ${w}`;
}

function GastSchreiben({ v, a, t }) {
  const [text, setText] = useState("");
  const [laeuft, setLaeuft] = useState(false);
  const senden = async () => {
    const x = text.trim();
    if (!x || laeuft) return;
    setLaeuft(true);
    const r = await a.signal({
      quelle: "chat", absender: v?.gast?.name || "Gast", rolle: "gast", text: x,
      reservierung_id: v?.gast?.reservierung_id, wohnung_id: v?.wohnung?.id, vorgang_id: v?.id,
    });
    setLaeuft(false);
    if (r) setText("");
  };
  return (
    <div className="gs-eingabe">
      <input className="feld wachsen" value={text} placeholder={t("gespraech.schreiben")} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && senden()} />
      <button className="knopf dunkel" disabled={!text.trim() || laeuft} onClick={senden}>{laeuft ? <span className="lade hell" /> : t("gespraech.senden")}</button>
    </div>
  );
}
