// Unified ArbioOS Owner-Dashboard (orientiert 1:1 an der offiziellen ArbioOS-Portal-Optik):
// Mitte: ruhiges weißes Owner-Dashboard mit progressiv aufklappenden Widget-Karten + Live-Abteilungs-Benachrichtigungen.
// Rechts: ArbioOS AgentPanel (dunkle AI-Gradient-Karte für Gradium-Voice + Chat + Live-Benachrichtigungs-Feed „Im Hintergrund“).
import { useEffect, useMemo, useRef, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { basis, chatBeenden, chatNeu, chatSenden, telefonGaeste } from "../daten/api.js";
import { useWebPhone } from "../daten/webphone.js";
import { useT } from "../i18n.js";
import { alleTickets, buchungenPaaren, ENDGUELTIG, freigabenAus, zeileLesen, zeilenTon } from "../daten/normalisieren.js";
import { alleBenachrichtigungen, benachrichtigungenFuerVorgang } from "../daten/benachrichtigungen.js";
import { datum, euro, lesbar, uhrzeit } from "../format.js";
import { ArbioSymbol } from "../komponenten/ArbioLogo.jsx";
import { Icon } from "../komponenten/Icons.jsx";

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

export default function Live({ gehe, waehlePerspektive, neuerFallSignal = 0 }) {
  const { s, a } = useArbio();
  const t = useT();
  const en = t.sprache === "en";

  const [panelOffen, setPanelOffen] = useState(true);
  const [warteAufChat, setWarteAufChat] = useState(false);
  const basisIdsRef = useRef(new Set());
  const basisSchrittRef = useRef(0);

  const vRoh = s.auswahl != null ? s.vorgaenge[s.auswahl] : null;
  const v = warteAufChat ? null : vRoh;
  const oeffneAbt = (abt) => (waehlePerspektive ? waehlePerspektive(abt) : gehe?.(`rollen/${abt}`));

  const starteLeerenChatModus = () => {
    basisIdsRef.current = new Set((s.liste || []).map((x) => x.id));
    basisSchrittRef.current = Number(s.szenario?.schritt || 0);
    setPanelOffen(true);
    setWarteAufChat(true);
    a.folgen(true);
  };

  // Reaktion auf „Neuen Fall starten“ in der linken ArbioOS-Sidebar
  const letztesSignal = useRef(neuerFallSignal);
  useEffect(() => {
    if (neuerFallSignal !== letztesSignal.current) {
      letztesSignal.current = neuerFallSignal;
      starteLeerenChatModus();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [neuerFallSignal]);

  // Leeren Wartezustand NUR verlassen, wenn tatsächlich ein NEUER Fall entstanden ist oder ein neuer Demo-Schritt lief
  useEffect(() => {
    if (!warteAufChat) return;
    const neuerFall = (s.liste || []).find(
      (x) => !basisIdsRef.current.has(x.id) && x.fallart !== "hinweis" && x.fallart !== "wissenskonflikt",
    );
    if (neuerFall) {
      setWarteAufChat(false);
      a.waehlen(neuerFall.id);
      a.folgen(true); // weiter dem Gespräch folgen: Anruf → Chat → nächster Defekt → Storno
      return;
    }
    const aktSchritt = Number(s.szenario?.schritt || 0);
    if (aktSchritt > basisSchrittRef.current) {
      setWarteAufChat(false);
    }
  }, [warteAufChat, s.liste, s.szenario?.schritt, a]);

  const starteHausDemo = async () => {
    setWarteAufChat(false);
    await a.szenarioLaden("ein_haus_drei_wohnungen");
    await a.schritt("ein_haus_drei_wohnungen", false);
  };

  return (
    <div className={`owner-layout ${panelOffen ? "mit-agent" : "ohne-agent"}`}>
      <div className="owner-stage scroll">
        <OwnerKopf
          v={v}
          warteAufChat={warteAufChat}
          panelOffen={panelOffen}
          onOeffnePanel={() => setPanelOffen(true)}
          onWaehlen={(id) => { setWarteAufChat(false); a.waehlen(id); }}
          en={en}
        />

        <div className="owner-content">
          {!warteAufChat && s.szenario?.name && (
            <DemoPlaybar
              info={s.szenario}
              onWeiter={async () => { setWarteAufChat(false); await a.schritt(); }}
              onNeustart={async () => {
                setWarteAufChat(false);
                await a.szenarioLaden(s.szenario.name);
                await a.schritt(s.szenario.name, false);
              }}
              en={en}
            />
          )}

          {v ? (
            <VorgangBuehne
              v={v}
              oeffneAbt={oeffneAbt}
              gehe={gehe}
              onSpringeZu={(vid) => { setWarteAufChat(false); a.waehlen(vid); }}
              szenario={s.szenario}
              en={en}
            />
          ) : (
            <BuehneLeer
              warteAufChat={warteAufChat}
              onStarteHausDemo={starteHausDemo}
              szenario={s.szenario}
              onWeiter={() => { setWarteAufChat(false); a.schritt(); }}
              en={en}
            />
          )}
        </div>
      </div>

      {panelOffen && (
        <AgentPanel
          v={v}
          warteAufChat={warteAufChat}
          neuerFallSignal={neuerFallSignal}
          onNeuerChat={starteLeerenChatModus}
          onChatAktiv={() => {}}
          onSchliessen={() => setPanelOffen(false)}
          onSpringeZu={(vid) => { setWarteAufChat(false); a.waehlen(vid); }}
        />
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Owner-Header + ruhiger Case-Strip

function vorgangGewicht(x, aenderungen) {
  let g = 0;
  if (aenderungen[x.id] && Object.keys(aenderungen[x.id]).length > 0) g += 200;
  if (x.status === "erledigt") g -= 100;
  const fg = Array.isArray(x.freigaben_offen) ? x.freigaben_offen.length : Number(x.freigaben_offen || 0);
  if (fg > 0) g += 80;
  if (x.fallart === "gebaeude") g += 50;
  if (x.dringlichkeit?.reparatur === "dringend") g += 40;
  else if (x.dringlichkeit?.reparatur === "hoch") g += 20;
  if (["defekt", "gebaeude", "befall", "doppelbuchung"].includes(x.fallart)) g += 15;
  return g;
}

function OwnerKopf({ v, warteAufChat, panelOffen, onOeffnePanel, onWaehlen, en }) {
  const { s, a } = useArbio();
  const t = useT();

  const { sichtbarListe, chips } = useMemo(() => {
    const kern = s.liste.filter((x) => x.fallart !== "hinweis" && x.fallart !== "wissenskonflikt");
    const sortiert = [...kern].sort((x, y) => vorgangGewicht(y, s.aenderungen) - vorgangGewicht(x, s.aenderungen) || y.id - x.id);
    const top = [];
    const rein = (x) => { if (x && !top.some((y) => y.id === x.id)) top.push(x); };
    if (!warteAufChat) rein(s.liste.find((x) => x.id === s.auswahl));
    for (const x of sortiert) {
      if (top.length >= 4) break;
      rein(x);
    }
    return { sichtbarListe: sortiert, chips: top };
  }, [s.liste, s.auswahl, s.aenderungen, warteAufChat]);

  const statusTon = v?.status === "erledigt"
    ? "pill-done"
    : v?.dringlichkeit?.reparatur === "dringend"
      ? "pill-urgent"
      : v?.freigaben_offen?.length
        ? "pill-approval"
        : "pill-progress";

  return (
    <header className="owner-header">
      <div className="owner-header-top">
        <div className="wachsen">
          {v ? (
            <>
              <div className="owner-title-row">
                <h1>{ohneCodes(v.titel)}</h1>
                <span className={`status-pill ${statusTon}`}>
                  {v.status === "erledigt" ? (en ? "Resolved" : "Erledigt") : t(`stufe.${Math.max(0, Math.min(5, Number(v.stufe) || 0))}`)}
                </span>
              </div>
              <p className="owner-sub">
                <span className="mono">V{v.id}</span>
                {v.wohnung?.name && <> · {ohneCodes(v.wohnung.name)}</>}
                {v.gast?.name && <> · {ohneCodes(v.gast.name)}{v.gast.sprache ? ` (${v.gast.sprache})` : ""}</>}
                {v.dringlichkeit?.reparatur && <> · {t("dringlichkeit")}: {t.w("dringlichkeit", v.dringlichkeit.reparatur)}</>}
              </p>
            </>
          ) : (
            <>
              <h1>{en ? "Owner Dashboard" : "Owner-Dashboard"}</h1>
              <p className="owner-sub">
                {en
                  ? "Every triggered action and department notification appears here in real time."
                  : "Alle ausgelösten Widgets und Abteilungs-Benachrichtigungen laufen hier in Echtzeit zusammen."}
              </p>
            </>
          )}
        </div>

        <div className="owner-header-right">
          {warteAufChat && sichtbarListe.length > 0 && (
            <button type="button" className="knopf klein" onClick={() => onWaehlen(sichtbarListe[0].id)}>
              {en ? `Existing cases (${sichtbarListe.length})` : `Offene Fälle (${sichtbarListe.length})`}
            </button>
          )}
          <button
            type="button"
            className={`reiter-folgen ${s.folgen ? "an" : ""}`}
            onClick={() => a.folgen(!s.folgen)}
            title={en ? "Auto-follow active case" : "Automatisch dem geänderten Fall folgen"}
          >
            {en ? "Auto-follow" : "Folgen"}
          </button>
          {!panelOffen && (
            <button type="button" className="portal-pill" onClick={onOeffnePanel}>
              <span className="agent-dot" />
              <span>Nam · Agent</span>
            </button>
          )}
        </div>
      </div>

      {!warteAufChat && sichtbarListe.length > 0 && (
        <div className="case-strip-row">
          {sichtbarListe.length > 4 && (
            <select
              className="case-select"
              value={warteAufChat ? "" : (s.auswahl ?? "")}
              onChange={(e) => e.target.value && onWaehlen(Number(e.target.value))}
              aria-label={en ? "Jump to case" : "Fall wählen"}
            >
              {warteAufChat && <option value="">{en ? "New chat …" : "Neuer Chat …"}</option>}
              {sichtbarListe.map((x) => (
                <option key={x.id} value={x.id}>
                  V{x.id} · {ohneCodes(x.titel)}{x.wohnung?.name ? ` (${ohneCodes(x.wohnung.name)})` : ""}
                </option>
              ))}
            </select>
          )}
          <div className="case-strip" role="tablist">
            {chips.map((x) => {
              const aktiv = !warteAufChat && s.auswahl === x.id;
              const fg = Array.isArray(x.freigaben_offen) ? x.freigaben_offen.length : Number(x.freigaben_offen || 0);
              const pillCls = x.status === "erledigt"
                ? "pill-done"
                : fg > 0
                  ? "pill-approval"
                  : x.dringlichkeit?.reparatur === "dringend"
                    ? "pill-urgent"
                    : "pill-progress";
              return (
                <button
                  key={x.id}
                  type="button"
                  role="tab"
                  aria-selected={aktiv}
                  data-active={aktiv}
                  className="case-chip"
                  onClick={() => onWaehlen(x.id)}
                >
                  <div className="case-chip-top">
                    <span className="mono klein leise">V{x.id}</span>
                    <span className={`status-pill ${pillCls}`}>
                      {x.status === "erledigt" ? (en ? "Done" : "Erledigt") : fg > 0 ? `${fg} ${en ? "Approval" : "Freigabe"}` : (en ? "Active" : "Aktiv")}
                    </span>
                  </div>
                  <strong className="abschneiden">{ohneCodes(x.titel)}</strong>
                  <small className="abschneiden">{ohneCodes(x.wohnung?.name || x.gast?.name || "")}</small>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </header>
  );
}

// ------------------------------------------------------------------------------------------------ Demo-Playbar im ArbioOS-Card-Stil

function DemoPlaybar({ info, onWeiter, onNeustart, en }) {
  const [laeuft, setLaeuft] = useState(false);
  const gesamt = Number(info.gesamt) || 0;
  const schritt = Number(info.schritt) || 0;
  const fertig = gesamt > 0 && schritt >= gesamt;
  const prozent = gesamt ? Math.round((schritt / gesamt) * 100) : 0;
  const titel = info.name === "ein_haus_drei_wohnungen"
    ? (en ? "One House, Three Flats" : "Ein Haus, drei Wohnungen")
    : info.name === "dusche"
      ? (en ? "Shower in Three Acts" : "Dusche in drei Akten")
      : String(info.name || "").replace(/_/g, " ");

  const weiter = async () => { setLaeuft(true); try { await onWeiter(); } finally { setLaeuft(false); } };
  const neu = async () => { setLaeuft(true); try { await onNeustart(); } finally { setLaeuft(false); } };

  return (
    <section className="dashboard-card playbar-card">
      <div className="playbar-oben">
        <div className="playbar-meta">
          <span className="status-pill pill-done">{titel}</span>
          <span className="mono klein leise">{schritt}/{gesamt}</span>
          {info.aktuell && <span className="playbar-aktuell abschneiden">{ohneCodes(info.aktuell)}</span>}
        </div>
        <div className="playbar-aktionen">
          {schritt > 0 && (
            <button type="button" className="knopf klein" disabled={laeuft} onClick={neu}>
              {en ? "Restart" : "Von vorn"}
            </button>
          )}
          <button type="button" className="portal-button playbar-next" disabled={laeuft || fertig} onClick={weiter}>
            {laeuft ? <span className="lade hell" /> : fertig ? (en ? "Completed" : "Fertig") : (en ? "Next step →" : "Nächster Schritt →")}
          </button>
        </div>
      </div>
      <div className="progress-track">
        <span style={{ width: `${prozent}%` }} />
      </div>
      {!fertig && info.naechster && (
        <div className="playbar-vorschau klein leise abschneiden">
          {en ? "Next up: " : "Als Nächstes: "}{ohneCodes(info.naechster)}
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Leere Bühne (clean, kein Spam)

function BuehneLeer({ warteAufChat, onStarteHausDemo, szenario, onWeiter, en }) {
  const [laeuft, setLaeuft] = useState(false);
  const start = async () => { setLaeuft(true); try { await onStarteHausDemo(); } finally { setLaeuft(false); } };
  return (
    <div className="buehne-leer">
      <section className="dashboard-card buehne-leer-karte">
        <ArbioSymbol height={28} color="var(--primary)" />
        <h2>{warteAufChat ? (en ? "Ready for a new guest" : "Bereit für einen neuen Fall") : (en ? "ArbioOS Owner Dashboard" : "ArbioOS Owner-Dashboard")}</h2>
        <p className="leise">
          {en
            ? "Write or call Nam on the right. Only the cards triggered by the conversation appear here, with live department notifications."
            : "Schreib rechts als Gast oder ruf Nam an. Hier klappen nur die Karten auf, die das Gespräch auslöst — inkl. Live-Benachrichtigungen je Abteilung."}
        </p>
        <div className="buehne-leer-aktionen">
          {warteAufChat ? (
            <span className="status-pill pill-done">
              {en ? "Waiting for your first guest message or call →" : "Wartet auf deine erste Gast-Nachricht oder Anruf rechts →"}
            </span>
          ) : szenario?.name && szenario.schritt < szenario.gesamt ? (
            <button type="button" className="portal-button" disabled={laeuft} onClick={onWeiter}>
              {en ? "Continue scenario →" : "Nächster Szenario-Schritt →"}
            </button>
          ) : (
            <button type="button" className="portal-button" disabled={laeuft} onClick={start}>
              {laeuft ? <span className="lade hell" /> : (en ? "Demo: One House, Three Flats →" : "Demo starten: Ein Haus, drei Wohnungen →")}
            </button>
          )}
        </div>
        <div className="buehne-leer-pills">
          <span className="status-pill pill-high">Haus-Cluster</span>
          <span className="status-pill pill-done">Lager 0 €</span>
          <span className="status-pill pill-progress">Rückbau &amp; 0 € Saldo</span>
          <span className="status-pill pill-done">Proaktiv</span>
          <span className="status-pill pill-done">Auslastung &amp; Umzug</span>
        </div>
      </section>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Aktive Fall-Bühne (NUR getriggerte ArbioOS-Karten!)

function VorgangBuehne({ v, oeffneAbt, gehe, onSpringeZu, szenario, en }) {
  const { s } = useArbio();
  const ticketsFlach = useMemo(() => alleTickets(v.tickets || []).map((x) => x.ticket), [v.tickets]);
  const freigaben = useMemo(() => freigabenAus(v), [v]);
  const fallNotifs = useMemo(() => benachrichtigungenFuerVorgang(v, en), [v, en]);

  const hatHausCluster = Boolean(v.haus_lage);
  const hatLagerTreffer = Boolean(v.lager_widget);
  const hatProaktiv = Boolean(v.proaktiv_nachrichten?.length);
  const hatAuslastung = Boolean(v.auslastung?.length || v.umzug_stand);

  const terminTicket = ticketsFlach.find((t) => t.aktion === "termin");
  const auftragTicket = ticketsFlach.find((t) => t.aktion === "auftrag" && t.abteilung === "handwerker");
  const buchungen = v.finanzen?.buchungen || [];
  const hatRueckbau = ticketsFlach.some((t) => t.status === "zurueckgezogen") || buchungen.some((b) => b.bezug);
  const hatTerminFinanz = Boolean(buchungen.length > 0 || terminTicket || (auftragTicket && hatRueckbau));
  const istBuecherCheck = szenario?.name === "ein_haus_drei_wohnungen" && szenario?.schritt === 7;

  const zeigeWeg = Boolean(
    v.weg?.kostenkarte?.length > 1
    && !hatLagerTreffer
    && !(v.status === "erledigt" && hatRueckbau)
    && !hatAuslastung,
  );

  const buecherKontext = useMemo(() => {
    if (!istBuecherCheck) return null;
    const alle = Object.values(s.vorgaenge || {});
    return {
      tv: alle.find((x) => x.lager_widget),
      fenster: alle.find((x) => (x.finanzen?.buchungen || []).some((b) => b.bezug)),
    };
  }, [istBuecherCheck, s.vorgaenge]);

  return (
    <div className="widget-stapel">
      {freigaben.length > 0 && <FreigabenCard liste={freigaben} en={en} />}

      {istBuecherCheck && buecherKontext && (
        <BuecherCheckCard kontext={buecherKontext} gehe={gehe} onSpringeZu={onSpringeZu} en={en} />
      )}

      {hatHausCluster && (
        <HausClusterCard lage={v.haus_lage} aktiverVid={v.id} onSpringeZu={onSpringeZu} en={en} />
      )}

      {hatLagerTreffer && (
        <LagerTrefferCard lager={v.lager_widget} oeffneAbt={oeffneAbt} en={en} />
      )}

      {hatTerminFinanz && (
        <TerminFinanzCard
          v={v}
          auftrag={auftragTicket}
          termin={terminTicket}
          buchungen={buchungen}
          hatRueckbau={hatRueckbau}
          en={en}
        />
      )}

      {hatProaktiv && (
        <ProaktivCard nachrichten={v.proaktiv_nachrichten} en={en} />
      )}

      {hatAuslastung && (
        <AuslastungCard auslastung={v.auslastung || []} stand={v.umzug_stand} en={en} />
      )}

      {zeigeWeg && <WegKostenCard v={v} />}

      {fallNotifs.length > 0 && (
        <AbteilungsBenachrichtigungenCard liste={fallNotifs} oeffneAbt={oeffneAbt} en={en} />
      )}

      <ProtokollKlappe v={v} en={en} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Card: Inline Freigabe (nur wenn nötig)

function FreigabenCard({ liste, en }) {
  const { a } = useArbio();
  const t = useT();
  return (
    <section className="dashboard-card card-approval">
      <div className="card-heading">
        <div>
          <h2>{en ? "Approval required" : "Freigabe erforderlich"}</h2>
          <p>{en ? "1 click in the Owner Dashboard — departments are notified automatically." : "1 Klick im Owner-Dashboard — alle Abteilungen werden automatisch informiert."}</p>
        </div>
        <span className="status-pill pill-approval">{liste.length} {en ? "pending" : "offen"}</span>
      </div>
      <div className="fg-stack">
        {liste.map((f) => <FreigabeZeile key={f.ticket_id} f={f} a={a} t={t} />)}
      </div>
    </section>
  );
}

function FreigabeZeile({ f, a, t }) {
  const [laeuft, setLaeuft] = useState(null);
  const [grundOffen, setGrundOffen] = useState(false);
  const [grund, setGrund] = useState("");
  const ohneBetrag = f.betrag_eur == null;
  const [betrag, setBetrag] = useState("");
  const betragZahl = Number(String(betrag).replace(",", "."));
  const betragOk = !f.buchung_ohne_betrag && (!ohneBetrag || (betrag !== "" && Number.isFinite(betragZahl) && betragZahl >= 0));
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
    <div className="fg-inline">
      <div className="wachsen">
        <div className="zeile">
          <span className="fg-inline-betrag mono">{f.betrag_eur != null ? euro(f.betrag_eur) : "—"}</span>
          <strong className="fett">{ohneCodes(f.wofuer)}</strong>
        </div>
        {f.grund && <div className="klein leise">{ohneCodes(f.grund)}</div>}
        {ohneBetrag && (
          <input className="feld mono" style={{ marginTop: 8, width: 160 }} inputMode="decimal" placeholder="Betrag €"
            value={betrag} onChange={(e) => setBetrag(e.target.value)} />
        )}
        {grundOffen && (
          <input className="feld" style={{ marginTop: 8, width: "100%" }} autoFocus placeholder={t("freigaben.grund_ablehnen")}
            value={grund} onChange={(e) => setGrund(e.target.value)} onKeyDown={(e) => e.key === "Enter" && los("ablehnen")} />
        )}
      </div>
      <div className="zeile">
        <button type="button" className="portal-button" disabled={!!laeuft || !betragOk} onClick={() => los("freigeben")}>
          {laeuft === "freigeben" ? <span className="lade hell" /> : t("freigaben.freigeben")}
        </button>
        <button type="button" className="portal-pill" disabled={!!laeuft} onClick={() => (grundOffen ? los("ablehnen") : setGrundOffen(true))}>
          {laeuft === "ablehnen" ? <span className="lade" /> : t("freigaben.ablehnen")}
        </button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Card 1: Haus-Cluster (A · B · C)

function HausClusterCard({ lage, aktiverVid, onSpringeZu, en }) {
  const ton = lage.status === "gruen" ? "gruen" : lage.status === "orange" ? "orange" : "rot";
  const pillCls = ton === "gruen" ? "pill-done" : ton === "orange" ? "pill-high" : "pill-urgent";
  const pillText = ton === "gruen"
    ? (en ? "Building resolved" : "Haus-Lage grün")
    : ton === "orange"
      ? (en ? "Cluster alert · 2 reports" : "Cluster-Warnung · 2 Meldungen")
      : lage.gebaeude_vid
        ? (en ? `Building ticket V${lage.gebaeude_vid}` : `Gebäude-Ticket V${lage.gebaeude_vid}`)
        : (en ? "Building watch" : "Haus-Überwachung");

  return (
    <section className={`dashboard-card card-haus ton-${ton}`}>
      <div className="card-heading">
        <div>
          <h2>{en ? "Building overview" : "Haus-Übersicht"}{lage.stadt ? ` · ${lage.stadt}` : ""}</h2>
          <p>{ohneCodes(lage.hinweis)}</p>
        </div>
        <div className="zeile">
          <span className={`status-pill ${pillCls}`}>{pillText}</span>
          {lage.gebaeude_vid && lage.gebaeude_vid !== aktiverVid && (
            <button type="button" className="knopf klein" onClick={() => onSpringeZu(lage.gebaeude_vid)}>
              V{lage.gebaeude_vid} ↗
            </button>
          )}
        </div>
      </div>

      <div className="haus-grid">
        {(lage.wohnungen || []).map((w) => {
          const klickbar = Boolean(w.vid && w.vid !== aktiverVid);
          return (
            <button
              key={w.id}
              type="button"
              disabled={!klickbar}
              onClick={() => klickbar && onSpringeZu(w.vid)}
              className={`window-tile haus-unit st-${w.status} ${w.aktiv ? "fokus" : ""} ${klickbar ? "klickbar" : ""}`}
            >
              <div className="haus-unit-oben">
                <span className="haus-kuerzel mono">{w.kuerzel}</span>
                <span className="haus-unit-name abschneiden">{ohneCodes(w.name)}</span>
                <span className={`unit-dot dot-${w.status}`} />
              </div>
              {w.gast && <div className="klein leise abschneiden">{ohneCodes(w.gast)}</div>}
              <div className="haus-unit-stand klein">{ohneCodes(w.status_text)}</div>
            </button>
          );
        })}
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Card 2: Lager-Treffer (0 € Kauf)

function LagerTrefferCard({ lager, oeffneAbt, en }) {
  return (
    <section className="dashboard-card">
      <div className="card-heading">
        <div>
          <h2>{en ? "Regional warehouse match" : "Lager-Treffer in der Region"}</h2>
          <p>{en ? "Taken directly from local inventory instead of ordering new equipment." : "Direkt aus dem regionalen Bestand entnommen statt neu gekauft."}</p>
        </div>
        <div className="zeile">
          <span className="status-pill pill-done">{en ? "0 € purchase" : "Entnahme · 0 € Kauf"}</span>
          {oeffneAbt && (
            <button type="button" className="knopf klein" onClick={() => oeffneAbt("lager")}>
              {en ? "Inventory" : "Lager"} ↗
            </button>
          )}
        </div>
      </div>

      <div className="window-grid">
        <div className="window-tile">
          <span>{en ? "Regional warehouse" : "Lager der Region"}</span>
          <div className="window-value">{lager.region || "Wien"}</div>
          <p>{en ? "Local depot matched automatically" : "Automatisch vor Ort gefunden"}</p>
        </div>
        <div className="window-tile">
          <span>{en ? "Stock movement" : "Artikel & Bestand"}</span>
          <div className="window-value mono">
            {ohneCodes(lager.teil)} <small className="positive">{lager.delta}</small>
          </div>
          <p>{en ? `Remaining stock: ${lager.bestand_neu}` : `Neuer Restbestand: ${lager.bestand_neu}`}</p>
        </div>
        <div className="window-tile">
          <span>{en ? "Purchase cost" : "Kaufbetrag"}</span>
          <div className="window-value mono">{euro(lager.kauf_betrag_eur ?? 0)}</div>
          <p>{en ? "No external purchase required" : "Kein Kauf nötig"}</p>
        </div>
      </div>

      {lager.auftrag_ergebnis && (
        <div className="tile-bar">
          <span className="status-pill pill-done">{lager.vor_ort ? (en ? "On site" : "Vor Ort") : (en ? "Delivery" : "Lieferung")}</span>
          <span className="wachsen">{ohneCodes(lager.auftrag_ergebnis)}</span>
          <span className="mono klein leise">{lager.auftrag_status}</span>
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Card 3: Termin, Finance & Rückbau

function TerminFinanzCard({ v, auftrag, termin, buchungen, hatRueckbau, en }) {
  const paare = useMemo(() => buchungenPaaren(buchungen), [buchungen]);
  const netto = Number(v.finanzen?.zugesagt_eur || 0) + Number(v.finanzen?.gebucht_eur || 0);
  const istNull = hatRueckbau && Math.abs(netto) < 0.01;

  return (
    <section className="dashboard-card">
      <div className="card-heading">
        <div>
          <h2>{istNull ? (en ? "Rollback & counter-booking" : "Rückbau & Gegenbuchung") : (en ? "Appointment & Finance" : "Termin & Finance")}</h2>
          <p>
            {istNull
              ? (en ? "Guest reported resolved — appointment cancelled and original fee reversed." : "Gast meldet behoben — Termin gestrichen und Gebühr per Gegenbuchung zurückgesetzt.")
              : (en ? "Technician dispatched, calendar slot reserved, call-out fee committed." : "Handwerker beauftragt, Kalendertermin eingetragen, Gebühr in Finance vorgemerkt.")}
          </p>
        </div>
        <span className={`status-pill ${istNull ? "pill-done" : "pill-approval"}`}>
          {istNull ? (en ? "Net 0,00 €" : "Saldo 0,00 €") : `${en ? "Committed" : "Vorgemerkt"} · ${euro(netto)}`}
        </span>
      </div>

      {(auftrag || termin) && (
        <div className="check-rows">
          {auftrag && (
            <div className={`check-row ${auftrag.status === "zurueckgezogen" ? "is-cancelled" : ""}`}>
              <div>
                <span className="check-label">{ohneCodes(auftrag.an || auftrag.ergebnis)}</span>
                <span className="cell-sub">{auftrag.status === "zurueckgezogen" ? (en ? "Cancellation sent to technician" : "Absage an Handwerker gesendet") : (en ? "Technician job active" : "Handwerker beauftragt")}</span>
              </div>
              <span className={`status-pill ${auftrag.status === "zurueckgezogen" ? "pill-urgent" : "pill-progress"}`}>
                {auftrag.status === "zurueckgezogen" ? (en ? "Cancelled" : "Abgesagt") : (en ? "Active" : "Aktiv")}
              </span>
            </div>
          )}
          {termin && (
            <div className={`check-row ${termin.status === "zurueckgezogen" ? "is-cancelled" : ""}`}>
              <div>
                <span className="check-label">{ohneCodes(termin.ergebnis)}</span>
                <span className="cell-sub">{termin.status === "zurueckgezogen" ? (en ? "Calendar slot removed" : "Kalendertermin gestrichen") : (en ? "Scheduled in calendar" : "Im Kalender eingetragen")}</span>
              </div>
              <span className={`status-pill ${termin.status === "zurueckgezogen" ? "pill-urgent" : "pill-progress"}`}>
                {termin.status === "zurueckgezogen" ? (en ? "Removed" : "Gestrichen") : (en ? "Booked" : "Gebucht")}
              </span>
            </div>
          )}
        </div>
      )}

      {paare.length > 0 && (
        <div className="ledger-box">
          {paare.map((p, idx) => (
            <div key={p.original.id || idx} className="ledger-pair">
              <div className="ledger-row">
                <span className="mono klein leise">{p.original.id}</span>
                <span className="wachsen">{ohneCodes(p.original.grund || p.original.art)}</span>
                <span className="mono">{euro(p.original.betrag_eur)}</span>
              </div>
              {p.gegen.map((g, gi) => (
                <div key={g.id || gi} className="ledger-row gegen">
                  <span className="mono klein leise">{g.id}</span>
                  <span className="wachsen">{ohneCodes(g.grund || (en ? "Reversal" : "Gegenbuchung"))}</span>
                  <span className="mono positive">{euro(g.betrag_eur)}</span>
                </div>
              ))}
            </div>
          ))}
          <div className="ledger-foot">
            <span className="klein leise">
              {istNull
                ? (en ? "Nothing deleted · original and counter-booking stay visible" : "Nichts gelöscht · Original und Gegenbuchung bleiben nebeneinander sichtbar")
                : (en ? "Reserved in finance ledger" : "Im Finanzbuch vorgemerkt")}
            </span>
            <strong className="mono">{en ? "Net" : "Saldo"}: {euro(netto)}</strong>
          </div>
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Card 4: Proaktive Nachricht

function ProaktivCard({ nachrichten, en }) {
  return (
    <section className="dashboard-card">
      <div className="card-heading">
        <div>
          <h2>{en ? "Proactive guest check" : "Proaktive Nachfrage"}</h2>
          <p>{en ? "Automatically sent because the building heating ticket is still open." : "Automatisch ausgelöst, weil das Gebäude-Ticket noch offen ist."}</p>
        </div>
        <span className="status-pill pill-done">{en ? "Sent automatically" : "Automatisch gesendet"}</span>
      </div>
      <div className="proaktiv-stack">
        {nachrichten.map((n) => (
          <div key={n.id} className="proaktiv-item">
            <div className="proaktiv-meta klein leise">
              {n.zeit && <span className="mono">{uhrzeit(n.zeit)}</span>}
              {n.an_gast && <> · {en ? "To" : "An"} <strong>{ohneCodes(n.an_gast)}</strong></>}
              {n.wohnung && <> ({ohneCodes(n.wohnung)})</>}
            </div>
            <blockquote className="arbio-quote">„{ohneCodes(n.text)}“</blockquote>
          </div>
        ))}
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Card 5: Stadt-Auslastung & Umzug

function AuslastungCard({ auslastung, stand, en }) {
  const gewaehlt = auslastung.find((x) => x.gewaehlt);
  const ausgeschlossen = auslastung.filter((x) => !x.gewaehlt);
  const stadt = gewaehlt?.stadt || auslastung[0]?.stadt || "";

  const schritte = stand ? [
    { name: "Hold", aktiv: Boolean(stand.hold), fertig: stand.hold === "erledigt" || stand.umgezogen },
    { name: en ? "Offer" : "Angebot", aktiv: Boolean(stand.angebot), fertig: stand.angebot === "erledigt" && Boolean(stand.reinigung || stand.umgezogen) },
    { name: en ? "Cleaning" : "Reinigung", aktiv: Boolean(stand.reinigung), fertig: stand.reinigung === "erledigt" },
    { name: en ? "Booked & codes" : "Buchung & Codes", aktiv: Boolean(stand.umbuchung || stand.codes), fertig: Boolean(stand.umgezogen) },
  ] : [];

  return (
    <section className="dashboard-card">
      <div className="card-heading">
        <div>
          <h2>{en ? "City occupancy & relocation" : "Stadt-Auslastung & Umzug"}{stadt ? ` · ${stadt}` : ""}</h2>
          <p>{en ? "Every apartment checked with explicit reason; chosen flat moves from Hold to Booking." : "Jede Wohnung der Stadt begründet geprüft; gewählte Wohnung läuft über Hold zur Buchung."}</p>
        </div>
        <span className={`status-pill ${stand?.umgezogen ? "pill-done" : "pill-progress"}`}>
          {stand?.umgezogen ? (en ? "Hold → Booking · Codes active" : "Hold → Buchung · Codes aktiv") : (en ? "Hold placed" : "Hold gesetzt")}
        </span>
      </div>

      {gewaehlt && (
        <div className={`ausl-hero ${stand?.umgezogen ? "is-done" : ""}`}>
          <div className="ausl-hero-top">
            <div>
              <div className="ausl-hero-name">{ohneCodes(gewaehlt.name)}</div>
              <div className="klein leise">
                {ohneCodes(gewaehlt.grund)} · {gewaehlt.plaetze} {en ? "guests" : "Plätze"} · {gewaehlt.betten} {en ? "bed(s)" : "Bett(en)"}
              </div>
            </div>
            <span className={`status-pill ${stand?.umgezogen ? "pill-done" : "pill-approval"}`}>
              {stand?.umgezogen ? (en ? "Relocated" : "Umgebucht") : (en ? "Selected · Hold" : "Gewählt · Hold")}
            </span>
          </div>

          {schritte.length > 0 && (
            <div className="ausl-stepper">
              {schritte.map((st, idx) => (
                <div key={st.name} className={`ausl-step ${st.fertig ? "fertig" : st.aktiv ? "aktiv" : ""}`}>
                  <span className="ausl-step-nr mono">{st.fertig ? "✓" : idx + 1}</span>
                  <span>{st.name}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {ausgeschlossen.length > 0 && (
        <div className="table-scroll">
          <table className="city-table">
            <thead>
              <tr>
                <th>{en ? "Apartment" : "Wohnung"}</th>
                <th>{en ? "Capacity" : "Größe"}</th>
                <th className="align-right">{en ? "Exclusion reason" : "Begründung"}</th>
              </tr>
            </thead>
            <tbody>
              {ausgeschlossen.map((u) => (
                <tr key={u.wohnung_id}>
                  <td className="cell-strong">{ohneCodes(u.name)}</td>
                  <td className="cell-muted">{u.plaetze} {en ? "guests" : "Plätze"} · {u.betten} {en ? "bed" : "Bett"}</td>
                  <td className="align-right cell-muted">{ohneCodes(u.grund)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Card 6: Bücher-Abgleich (10:45)

function BuecherCheckCard({ kontext, gehe, onSpringeZu, en }) {
  const { tv, fenster } = kontext;
  return (
    <section className="dashboard-card">
      <div className="card-heading">
        <div>
          <h2>{en ? "Books reconciled · 10:45" : "Bücher stimmen · 10:45"}</h2>
          <p>{en ? "Warehouse withdrawal and finance reversal match with zero discrepancy." : "Lagerentnahme und Gegenbuchung im Finanzbuch sind sauber abgeglichen."}</p>
        </div>
        <div className="zeile">
          <span className="status-pill pill-done">{en ? "Verified" : "Abgeglichen"}</span>
          {gehe && (
            <button type="button" className="knopf klein" onClick={() => gehe("buecher")}>
              {en ? "Open ledger" : "Bücher"} ↗
            </button>
          )}
        </div>
      </div>
      <div className="window-grid two-col">
        <button type="button" className="window-tile is-clickable" style={{ textAlign: "left", border: 0 }} onClick={() => tv && onSpringeZu(tv.id)}>
          <span>{en ? "Regional Warehouse" : "Lager Wien"}</span>
          <div className="window-value mono">Fernseher −1</div>
          <p>{en ? "Taken from stock · 0,00 € purchase" : "Entnahme statt Kauf · 0,00 € Kaufbetrag"}</p>
        </button>
        <button type="button" className="window-tile is-clickable" style={{ textAlign: "left", border: 0 }} onClick={() => fenster && onSpringeZu(fenster.id)}>
          <span>{en ? "Finance Ledger" : "Finanzbuch"}</span>
          <div className="window-value mono">0,00 €</div>
          <p>{en ? "Window +180 € & counter-booking −180 €" : "Fenster +180 € & Gegenbuchung −180 €"}</p>
        </button>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Card 7: Weg & Kosten

function WegKostenCard({ v }) {
  const t = useT();
  const w = v.weg || {};
  const karte = w.kostenkarte || [];
  if (!karte.length) return null;
  const sortiert = [...karte].sort((a, b) => (b.gewaehlt ? 1 : 0) - (a.gewaehlt ? 1 : 0));
  return (
    <section className="dashboard-card">
      <div className="card-heading">
        <div>
          <h2>{t("weg")}</h2>
          {w.grund && <p>{ohneCodes(w.grund)}</p>}
        </div>
      </div>
      <div className="weg-grid">
        {sortiert.map((k) => (
          <div key={k.weg} className={`window-tile weg-tile ${k.gewaehlt || k.weg === w.aktuell ? "gewaehlt" : ""}`}>
            <div className="zeile" style={{ justifyContent: "space-between" }}>
              <span className="fett">{t.w("weg", k.weg)}</span>
              {(k.gewaehlt || k.weg === w.aktuell) && <span className="status-pill pill-done">{t("weg.gewaehlt")}</span>}
            </div>
            {k.betrag_eur != null && <div className="window-value mono">{euro(k.betrag_eur)}</div>}
            {k.posten && <p>{ohneCodes(k.posten)}</p>}
          </div>
        ))}
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Card 8: Abteilungs-Benachrichtigungen (Kernfeature!)

function AbteilungsBenachrichtigungenCard({ liste, oeffneAbt, en }) {
  return (
    <section className="dashboard-card">
      <div className="card-heading">
        <div>
          <h2>{en ? "Department notifications" : "Benachrichtigungen an Abteilungen"}</h2>
          <p>{en ? "Tracked directly in the Owner Dashboard — optional click opens that department." : "Direkt hier nachverfolgbar — kein Perspektiven-Wechsel nötig (Klick öffnet optional die Abteilung)."}</p>
        </div>
        <span className="status-pill pill-muted">{liste.length}</span>
      </div>
      <ul className="dept-notif-list">
        {liste.map((n) => (
          <li key={n.id} className={`dept-notif-row ton-${n.ton}`}>
            <span className="feed-icon">
              <Icon name={n.ton === "cancelled" ? "ban" : n.ton === "done" ? "check" : n.ton === "approval" ? "alert" : "info"} size={12} />
            </span>
            <div className="dept-notif-body">
              <div className="dept-notif-top">
                <strong>{n.titel}</strong>
                <span className="status-pill pill-muted">{n.abteilung}</span>
              </div>
              {n.detail && <div className="klein leise">{n.detail}</div>}
            </div>
            <div className="dept-notif-right">
              {n.zeit && <span className="mono klein leise">{n.zeit}</span>}
              {oeffneAbt && (
                <button
                  type="button"
                  className="dept-jump-btn klein"
                  onClick={() => oeffneAbt(abteilungZuRolle(n.abteilung_key))}
                  title={en ? "Open department perspective" : "Optional: Abteilungs-Perspektive öffnen"}
                >
                  ↗
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Eingeklapptes technisches Protokoll

const INTERNE_FAKTEN = new Set(["lage_schluessel", "lage", "frist_abgelaufen", "erledigt", "weg"]);

function ProtokollKlappe({ v, en }) {
  const [offen, setOffen] = useState(false);
  const zeilen = useMemo(() => (v.protokoll || []).map((z, i) => zeileLesen(z, i + 1)), [v.protokoll]);
  const tagebuch = useMemo(() => (v.tagebuch || []).filter((e) => !INTERNE_FAKTEN.has(e.fakt)), [v.tagebuch]);
  const k = v.kette || {};

  return (
    <section className="dashboard-card prot-klappe">
      <button type="button" className="prot-klappe-btn" onClick={() => setOffen((x) => !x)}>
        <span className="klein leise">{en ? "Technical audit log & facts" : "Technisches Protokoll & Fakten"}</span>
        <span className="mono klein leise">{zeilen.length} {en ? "entries" : "Einträge"} {offen ? "▴" : "▾"}</span>
      </button>
      {offen && (
        <div className="prot-klappe-inhalt">
          {(k.gast_bis || k.naechste_anreise) && (
            <div className="prot-kette klein">
              {k.gast_bis && <span>Gast bis <strong className="mono">{datum(k.gast_bis, en ? "en" : "de")}</strong></span>}
              {k.luecke_tage != null && <span>· Lücke <strong className="mono">{k.luecke_tage} Tage</strong></span>}
              {k.naechste_anreise && <span>· Nächste Anreise <strong className="mono">{datum(k.naechste_anreise, en ? "en" : "de")}</strong></span>}
            </div>
          )}
          {tagebuch.length > 0 && (
            <div className="prot-fakten-chips">
              {tagebuch.slice(-8).map((e, i) => (
                <span key={e.nr ?? i} className="chip mono">
                  {ohneCodes(e.fakt.replace(/_/g, " "))} = {ohneCodes(String(e.wert || "").replace(/_/g, " "))}
                </span>
              ))}
            </div>
          )}
          <div className="prot-liste">
            {zeilen.slice(-18).map((z, i) => (
              <div key={`${v.id}-${i}`} className={`prot ton-${zeilenTon(z.art)}`}>
                <span className="mono prot-zeit">{z.zeit}</span>
                <span className="mono prot-art">{z.art}</span>
                <span className="prot-text">{ohneCodes(z.text).replace(/\{"[^]*\}/g, "{…}")}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Rechts: ArbioOS AgentPanel (1:1 Portal-Look!)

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
    create_job: "Job sent to pipeline", check_availability: "Checked free flats", check_cleaning_plan: "Read cleaning plan",
    get_lock_status: "Checked lock", get_stay_context: "Read stay", notify_person: "Notified person",
    remote_unlock: "Unlocked remotely", send_access_instructions_sms: "Sent access by SMS",
    switch_language: "Switched language", end_call: "Call ended",
  },
};

function toolText(text, sprache) {
  const name = String(text || "").trim().split(/[\s({]/)[0];
  return TOOL_TEXT[sprache]?.[name] || TOOL_TEXT.de[name] || name.replace(/_/g, " ");
}

const UNBEKANNT = "unknown-en"; // Rückfall, falls der Server keinen Demo-Anrufer meldet

function AgentPanel({ v, warteAufChat, neuerFallSignal, onNeuerChat, onChatAktiv, onSchliessen, onSpringeZu }) {
  const { s, a } = useArbio();
  const t = useT();
  const en = t.sprache === "en";
  const box = useRef(null);

  const phone = useWebPhone({ onUpdate: () => { onChatAktiv?.(); a.neuLaden(); } });
  const [phoneInfo, setPhoneInfo] = useState(null);
  const [gastId, setGastId] = useState("");
  const [qrOffen, setQrOffen] = useState(false);
  const [chatCallId, setChatCallId] = useState(null);
  const [chatLaeuft, setChatLaeuft] = useState(false);
  const [leererChat, setLeererChat] = useState(true);
  const [text, setText] = useState("");
  // Nach „Neuen Fall starten“: keine Gästeliste mehr, nur noch „Nam anrufen“ (bis zum Neuladen oder Demo-Start)
  const [nurNam, setNurNam] = useState(false);
  // Gespräche, die es vor „Neuen Fall starten“ schon gab: im neuen Fall zeigt der Chat nur, was danach passiert
  const basisAnrufe = useRef(new Set());

  const liveServer = s.modus === "echt" || s.modus === "beispiel";
  const demoAktiv = Boolean(s.szenario?.name && s.szenario.schritt > 0 && !warteAufChat);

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

  // Reaktion auf „Neuen Fall starten“ in der Sidebar -> direkt auf leeren neuen Kunden wechseln!
  const letztesSig = useRef(neuerFallSignal);
  useEffect(() => {
    if (neuerFallSignal !== letztesSig.current) {
      letztesSig.current = neuerFallSignal;
      if (chatCallId) chatBeenden(chatCallId);
      setChatCallId(null);
      setLeererChat(true);
      setNurNam(true);
      basisAnrufe.current = new Set(s.anrufReihe);
      chatNeu();
      setGastId(phoneInfo?.anrufer?.id || UNBEKANNT);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [neuerFallSignal, chatCallId, phoneInfo]);

  // Beim Demo-Szenario Gast-Dropdown sanft mitführen
  useEffect(() => {
    if (demoAktiv && v?.gast?.reservierung_id && phoneInfo?.guests?.some((g) => g.id === v.gast.reservierung_id)) {
      setGastId(v.gast.reservierung_id);
      setLeererChat(false);
      setNurNam(false);
    }
  }, [demoAktiv, v?.gast?.reservierung_id, phoneInfo]);

  useEffect(() => {
    if (s.anrufReihe.length === 0) setChatCallId(null);
  }, [s.anrufReihe.length]);

  const gaeste = phoneInfo?.guests || [];
  // Neuer Fall: es ruft der Demo-Anrufer (Jensen Huang) an; Nam kennt ihn nicht und fragt nach dem Namen
  const gewaehlterGast = nurNam
    ? phoneInfo?.anrufer || { id: UNBEKANNT, name: "", language: "en", scenario: "-", sim_now: null }
    : gaeste.find((g) => g.id === gastId) || gaeste[0] || null;
  const istNeuModus = !gewaehlterGast || gewaehlterGast.scenario === "NEU" || String(gewaehlterGast.id || "").startsWith("unknown-");
  const telefonAktiv = phone.status !== "idle";

  const { zeilen, aktivAnruf } = useMemo(() => {
    const gewaehlteRid = gewaehlterGast && !String(gewaehlterGast.id || "").startsWith("unknown-") ? gewaehlterGast.id : null;
    const passendeIds = s.anrufReihe.filter((id) => {
      const c = s.anrufe[id];
      if (!c) return false;
      // Neuer Fall: alles, was seitdem reinkam – Anruf vom Handy, Anruf hier, Chat – ist EIN Gespräch
      if (nurNam) return !basisAnrufe.current.has(id) && c.zeilen.length > 0;
      if (id === phone.callId || id === chatCallId) return true;
      if (!leererChat && gewaehlteRid && c.call?.reservation_id === gewaehlteRid) return true;
      return false;
    });
    if (!passendeIds.length) {
      if (demoAktiv && v) return { zeilen: eingaenge(v, s.protokoll), aktivAnruf: null };
      const passtZuV = Boolean(v && gewaehlteRid && v.gast?.reservierung_id === gewaehlteRid);
      if (leererChat || istNeuModus || !passtZuV) return { zeilen: [], aktivAnruf: null };
      return { zeilen: eingaenge(v, s.protokoll), aktivAnruf: null };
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
    return { zeilen: zusammen, aktivAnruf: s.anrufe[passendeIds[passendeIds.length - 1]] };
  }, [s.anrufReihe, s.anrufe, s.protokoll, v, phone.callId, chatCallId, gewaehlterGast, leererChat, istNeuModus, demoAktiv, t, nurNam]);

  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [zeilen.length, chatLaeuft]);

  const feed = useMemo(
    () => (warteAufChat ? [] : alleBenachrichtigungen(s.vorgaenge, { fokusVid: v?.id ?? s.auswahl, en, limit: 12 })),
    [warteAufChat, s.vorgaenge, v?.id, s.auswahl, en],
  );

  const neuerChat = async () => {
    if (chatCallId) await chatBeenden(chatCallId);
    await a.zuruecksetzen(false); // wie „Neuen Fall starten“: ganzes Dashboard leer, nur der Live-Fall zählt
    setChatCallId(null);
    setLeererChat(true);
    setNurNam(true);
    basisAnrufe.current = new Set(s.anrufReihe);
    chatNeu();
    setGastId(phoneInfo?.anrufer?.id || UNBEKANNT);
    onNeuerChat?.();
  };

  const senden = async (e) => {
    e?.preventDefault();
    const x = text.trim();
    if (!x || chatLaeuft) return;
    setChatLaeuft(true);
    setText("");
    try {
      if (liveServer) {
        const letzte = aktivAnruf?.call?.call_id;
        const weiter = chatCallId && (!nurNam || !letzte || letzte === chatCallId) ? chatCallId : undefined;
        const res = await chatSenden({
          call_id: weiter,
          guest: gewaehlterGast?.id || "unknown-de",
          sim_now: !weiter ? gewaehlterGast?.sim_now || undefined : undefined,
          text: x,
        });
        if (res?.call_id) setChatCallId(res.call_id);
        setLeererChat(false);
        onChatAktiv?.();
        await a.neuLaden();
      } else {
        const r = await a.signal({
          quelle: "chat", absender: v?.gast?.name || "Gast", rolle: "gast", text: x,
          reservierung_id: v?.gast?.reservierung_id, wohnung_id: v?.wohnung?.id, vorgang_id: v?.id,
        });
        if (!r) setText(x);
      }
    } catch (err) {
      a.melden("fehler", err?.message || String(err));
      setText(x);
    } finally {
      setChatLaeuft(false);
    }
  };


  const neuGaeste = gaeste.filter((g) => g.scenario === "NEU" || String(g.id || "").startsWith("unknown-"));
  const sitGaeste = gaeste.filter((g) => g.scenario !== "NEU" && !String(g.id || "").startsWith("unknown-"));
  return (
    <aside className="agent-panel" aria-label="ArbioOS Agent">
      <div className="agent-head">
        <div className="agent-title">
          <span className={`agent-dot ${telefonAktiv || aktivAnruf?.aktiv ? "is-live" : ""}`} />
          <span>ArbioOS Agent</span>
          <small>{telefonAktiv ? (en ? "on call" : "im Gespräch") : chatLaeuft ? (en ? "typing" : "schreibt") : (en ? "ready" : "bereit")}</small>
        </div>
        <div className="agent-head-actions">
          {liveServer && !telefonAktiv && (
            <button type="button" className="portal-icon-button" onClick={neuerChat} title={en ? "New blank chat" : "Neuer leerer Chat"} aria-label="Neuer Chat">
              <Icon name="plus" size={14} />
            </button>
          )}
          <button type="button" className="portal-icon-button" onClick={onSchliessen} title={en ? "Collapse panel" : "Panel ausblenden"} aria-label="Schließen">
            <Icon name="panelRight" size={14} />
          </button>
        </div>
      </div>

      {/* Signature dunkle ArbioOS Agent-Karte */}
      {liveServer && (
        <div className="agent-call">
          {gaeste.length > 0 && !nurNam && (
            <select
              className="agent-select"
              value={gastId}
              disabled={telefonAktiv}
              onChange={(e) => {
                const id = e.target.value;
                setGastId(id);
                if (chatCallId) { chatBeenden(chatCallId); setChatCallId(null); }
                chatNeu(); // anderer Gast = neues Gespräch, kein Kontext vom vorigen
                const g = gaeste.find((x) => x.id === id);
                const neu = !g || g.scenario === "NEU" || String(id).startsWith("unknown-");
                setLeererChat(neu);
                if (neu) {
                  onNeuerChat?.();
                } else {
                  const passend = s.liste.find((x) => x.gast?.reservierung_id === id && x.fallart !== "hinweis");
                  if (passend) { onChatAktiv?.(); a.waehlen(passend.id); a.folgen(true); }
                }
              }}
              aria-label={en ? "Select guest" : "Gast wählen"}
            >
              {neuGaeste.length > 0 && (
                <optgroup label={en ? "New empty chat" : "Neuer leerer Chat"}>
                  {neuGaeste.map((g) => <option key={g.id} value={g.id}>Neu · {g.name} ({g.detail})</option>)}
                </optgroup>
              )}
              {sitGaeste.length > 0 && (
                <optgroup label={en ? "All 14 Arbio situations (S01–S14)" : "Alle 14 Arbio-Situationen (S01–S14)"}>
                  {sitGaeste.map((g) => <option key={g.id} value={g.id}>{g.scenario} · {g.name} ({g.detail.split("·")[0].trim()})</option>)}
                </optgroup>
              )}
            </select>
          )}

          {telefonAktiv ? (
            <>
              <div className="call-who">
                <span className="call-avatar">N</span>
                <div>
                  <strong>Nam</strong>
                  <small>{phone.talking ? "Nam spricht …" : "Gradium Voice aktiv"}</small>
                </div>
                <span className="call-timer">{phone.elapsed}</span>
              </div>
              <div className={`wave ${phone.talking ? "spricht" : ""}`} aria-hidden="true">
                {Array.from({ length: 24 }, (_, i) => <i key={i} style={{ animationDelay: `${(i % 7) * 0.11}s` }} />)}
              </div>
              <div className="call-actions">
                <button type="button" className="call-btn hang" onClick={phone.auflegen}>
                  <Icon name="phoneOff" size={14} />{en ? "Hang up" : "Auflegen"}
                </button>
                <button type="button" className="call-btn ghost" onClick={phone.toggleMute}>
                  {phone.muted ? (en ? "Unmute" : "Stumm") : (en ? "Mute" : "Mikro")}
                </button>
              </div>
            </>
          ) : (
            <div className="call-actions">
              <button
                type="button"
                className="call-btn wachsen"
                onClick={() => phone.anrufen(gewaehlterGast, { elevenLabsBereit: Boolean(phoneInfo?.ready) })}
              >
                <Icon name="phone" size={14} />
                {en ? "Call Nam" : "Nam anrufen"}
              </button>
              <button type="button" className="call-btn ghost" onClick={() => setQrOffen((x) => !x)}>
                QR
              </button>
            </div>
          )}

          {phone.error && <div className="agent-err">{phone.error}</div>}
          {qrOffen && (
            <div className="agent-qr">
              <img src={`${basis()}/phone/qr.svg`} alt="QR-Code Web-Telefon" width="108" height="108" />
              <div className="klein">
                {en ? "Scan to call from phone" : "Mit dem Handy anrufen"}
                {phoneInfo?.url && <div className="mono" style={{ opacity: 0.75, wordBreak: "break-all", marginTop: 2 }}>{phoneInfo.url}</div>}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Transkript / Chat-Verlauf */}
      <div className="agent-transcript scroll" ref={box}>
        {!zeilen.length && !chatLaeuft && (
          <p className="transcript-empty">
            {en ? "Write as the guest below or start a call with Nam above." : "Schreib unten als Gast oder ruf oben direkt bei Nam an."}
          </p>
        )}
        {zeilen.map((z, i) => <BubbleZeile key={z.seq ?? i} z={z} sprache={t.sprache} t={t} />)}
        {chatLaeuft && (
          <div className="bubble agent">
            <span className="zeile"><span className="lade hell" />{en ? "Nam is replying …" : "Nam antwortet …"}</span>
          </div>
        )}
      </div>

      {/* Pill-Eingabefeld wie im ArbioOS-Portal */}
      <form className="agent-input" onSubmit={senden}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={t("gespraech.schreiben")}
          disabled={chatLaeuft}
          aria-label="Nachricht als Gast"
        />
        <button type="submit" className="portal-icon-button chat-send" disabled={!text.trim() || chatLaeuft} aria-label={t("gespraech.senden")}>
          {chatLaeuft ? <span className="lade" /> : <Icon name="send" size={14} />}
        </button>
      </form>

      {/* Live-Benachrichtigungen „Im Hintergrund“ (direkt aus dem ArbioOS AgentPanel!) */}
      <div className="agent-feed">
        <div className="feed-head">
          <span>{en ? "Notifications · Departments" : "Im Hintergrund · Benachrichtigungen"}</span>
          <span className="mono">{feed.length}</span>
        </div>
        {!feed.length ? (
          <div className="klein leise" style={{ padding: "8px 0" }}>
            {en ? "Department updates appear here automatically." : "Abteilungs-Meldungen erscheinen hier automatisch."}
          </div>
        ) : (
          <ul>
            {feed.map((f) => (
              <li key={f.id} className={`feed-item ${f.ton}`} onClick={() => onSpringeZu?.(f.vorgang_id)}>
                <span className="feed-icon">
                  <Icon name={f.ton === "cancelled" ? "ban" : f.ton === "done" ? "check" : f.ton === "approval" ? "alert" : "info"} size={11} />
                </span>
                <span className="feed-text">
                  <strong>{f.titel}</strong>
                  {f.detail && <small className="abschneiden">{f.detail}</small>}
                </span>
                <span className="feed-time">{f.zeit || `V${f.vorgang_id}`}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </aside>
  );
}

function BubbleZeile({ z, sprache, t }) {
  if (z.rolle === "trenner") {
    return <div className="gs-trenner mono"><span>{z.text}</span></div>;
  }
  if (z.rolle === "tool" || z.rolle === "system") {
    return (
      <div className="gs-tool">
        <i className="live-dot" />
        <span>{z.rolle === "tool" ? toolText(z.text, sprache) : ohneCodes(z.text)}</span>
        {z.zeit && <span className="mono leise">{uhrzeit(z.zeit)}</span>}
      </div>
    );
  }
  const gast = z.rolle === "guest" || z.rolle === "gast" || z.rolle === "user";
  return (
    <div className={`bubble ${gast ? "gast" : "agent"}`}>
      <span>{ohneCodes(z.text)}</span>
      <small>{gast ? t("gespraech.gast") : "Nam"}{z.zeit ? ` · ${uhrzeit(z.zeit)}` : ""}</small>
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
  return aus.sort((x, y) => String(uhrzeit(x.zeit)).localeCompare(String(uhrzeit(y.zeit))));
}
