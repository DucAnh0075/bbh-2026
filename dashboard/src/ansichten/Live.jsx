// Live-Ansicht: Progressive-Disclosure-Leitstand — im aktiven Fall klappen ausschließlich
// die Widgets auf, die durch das aktuelle Gespräch / Ereignis tatsächlich ausgelöst werden.
import { useEffect, useMemo, useRef, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { basis, chatBeenden, chatSenden, telefonGaeste } from "../daten/api.js";
import { useWebPhone } from "../daten/webphone.js";
import { useT } from "../i18n.js";
import { alleTickets, buchungenPaaren, ENDGUELTIG, freigabenAus, nachAbteilung, stabilSortieren, zeileLesen, zeilenTon } from "../daten/normalisieren.js";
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
  const { s, a } = useArbio();
  const t = useT();
  const en = t.sprache === "en";
  const [inspektorOffen, setInspektorOffen] = useState(false);
  const [warteAufChat, setWarteAufChat] = useState(false);

  const vRoh = s.auswahl != null ? s.vorgaenge[s.auswahl] : null;
  const v = warteAufChat ? null : vRoh;
  const oeffneAbt = (abt) => (waehlePerspektive ? waehlePerspektive(abt) : gehe?.(`rollen/${abt}`));

  // Freigaben strikt für den aktuellen Fall (andere Fälle nur als dezenter Hinweis-Pill, nie als Spam-Liste).
  const alleFreigaben = useMemo(
    () => Object.values(s.vorgaenge).flatMap(freigabenAus),
    [s.vorgaenge],
  );
  const aktuelleFreigaben = useMemo(
    () => (v ? alleFreigaben.filter((f) => f.vorgang_id === v.id) : []),
    [alleFreigaben, v],
  );
  const zeigeRechts = Boolean(aktuelleFreigaben.length > 0 || (inspektorOffen && v));

  // Sobald ein neues Signal / Szenario-Schritt einen Vorgang berührt, leeren Wartezustand wieder verlassen.
  const letzteAuswahl = useRef(s.auswahl);
  const letzteVersion = useRef(s.version);
  useEffect(() => {
    if (warteAufChat && (s.auswahl !== letzteAuswahl.current || s.szenario?.schritt > 0)) {
      if (s.auswahl != null) setWarteAufChat(false);
    }
    letzteAuswahl.current = s.auswahl;
    letzteVersion.current = s.version;
  }, [s.auswahl, s.version, s.szenario?.schritt, warteAufChat]);

  const starteHausDemo = async () => {
    setWarteAufChat(false);
    await a.szenarioLaden("ein_haus_drei_wohnungen");
    await a.schritt("ein_haus_drei_wohnungen", false);
  };

  return (
    <div className={`live ${zeigeRechts ? "mit-rechts" : "ohne-rechts"}`}>
      <Gespraech
        v={v}
        warteAufChat={warteAufChat}
        onNeuerChat={() => setWarteAufChat(true)}
        onChatAktiv={() => setWarteAufChat(false)}
      />

      <section className="live-mitte">
        <KopfLeiste
          v={v}
          warteAufChat={warteAufChat}
          onWaehlen={(id) => { setWarteAufChat(false); a.waehlen(id); }}
          inspektorOffen={inspektorOffen}
          onToggleInspektor={() => setInspektorOffen((x) => !x)}
          andereFreigaben={alleFreigaben.length - aktuelleFreigaben.length}
          onOeffneErsteFreigabe={() => {
            const f = alleFreigaben.find((x) => x.vorgang_id !== v?.id);
            if (f) { setWarteAufChat(false); a.waehlen(f.vorgang_id); }
          }}
          onStarteHausDemo={starteHausDemo}
          en={en}
        />

        {s.szenario?.name && (
          <DemoPlaybar
            info={s.szenario}
            onWeiter={async () => { setWarteAufChat(false); await a.schritt(); }}
            onNeustart={async () => { setWarteAufChat(false); await a.szenarioLaden(s.szenario.name); await a.schritt(s.szenario.name, false); }}
            en={en}
          />
        )}

        <div className="buehne scroll">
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
      </section>

      {zeigeRechts && (
        <aside className="live-rechts">
          {aktuelleFreigaben.length > 0 && <Freigaben liste={aktuelleFreigaben} />}
          {inspektorOffen && v && (
            <RechtsInspektor v={v} schliessen={() => setInspektorOffen(false)} />
          )}
        </aside>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Kopf-Leiste (ruhig, kein Spam)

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
  if (x.fallart === "hinweis" || x.fallart === "wissenskonflikt") g -= 40;
  return g;
}

function KopfLeiste({
  v, warteAufChat, onWaehlen, inspektorOffen, onToggleInspektor,
  andereFreigaben, onOeffneErsteFreigabe, onStarteHausDemo, en,
}) {
  const { s, a } = useArbio();
  const [laedtDemo, setLaedtDemo] = useState(false);

  const { sichtbarListe, schnellReiter } = useMemo(() => {
    const kern = s.liste.filter((x) => x.fallart !== "hinweis" && x.fallart !== "wissenskonflikt");
    const sortiert = [...kern].sort((x, y) => vorgangGewicht(y, s.aenderungen) - vorgangGewicht(x, s.aenderungen) || y.id - x.id);
    const top = [];
    const rein = (x) => { if (x && !top.some((y) => y.id === x.id)) top.push(x); };
    if (!warteAufChat) rein(s.liste.find((x) => x.id === s.auswahl));
    for (const x of sortiert) {
      if (top.length >= 4) break;
      rein(x);
    }
    return { sichtbarListe: sortiert, schnellReiter: top };
  }, [s.liste, s.auswahl, s.aenderungen, warteAufChat]);

  const optText = (x) => `V${x.id} · ${ohneCodes(x.titel)}${x.wohnung?.name ? ` (${ohneCodes(x.wohnung.name)})` : ""}`;

  const demoStart = async () => {
    setLaedtDemo(true);
    try { await onStarteHausDemo(); } finally { setLaedtDemo(false); }
  };

  return (
    <div className="reiter" role="tablist">
      {sichtbarListe.length > 4 && (
        <select
          className="feld reiter-wahl"
          value={warteAufChat ? "" : (s.auswahl ?? "")}
          onChange={(e) => e.target.value && onWaehlen(Number(e.target.value))}
          aria-label={en ? "Jump to case" : "Vorgang auswählen"}
        >
          {warteAufChat && <option value="">{en ? "Waiting for chat …" : "Neuer Chat …"}</option>}
          {sichtbarListe.map((x) => <option key={x.id} value={x.id}>{optText(x)}</option>)}
        </select>
      )}
      {schnellReiter.map((x) => {
        const aktiv = !warteAufChat && s.auswahl === x.id;
        const geaendert = s.aenderungen[x.id] && Object.keys(s.aenderungen[x.id]).length > 0;
        const freigaben = Array.isArray(x.freigaben_offen) ? x.freigaben_offen.length : Number(x.freigaben_offen || 0);
        return (
          <button
            key={x.id}
            role="tab"
            aria-selected={aktiv}
            title={`V${x.id} ${ohneCodes(x.titel)}${x.wohnung?.name ? ` · ${ohneCodes(x.wohnung.name)}` : ""}`}
            className={`reiter-knopf ${aktiv ? "an" : ""} ${geaendert ? "regt" : ""} ${x.status === "erledigt" ? "fertig" : ""}`}
            onClick={() => onWaehlen(x.id)}
          >
            <span className="mono leise">V{x.id}</span>
            <span className="abschneiden">{ohneCodes(x.titel)}</span>
            {x.dringlichkeit?.reparatur === "dringend" && <i className="punkt rot" />}
            {freigaben > 0 && <span className="reiter-zahl">{freigaben}</span>}
          </button>
        );
      })}

      <div className="reiter-rechts">
        {!s.szenario?.name && s.modus === "echt" && (
          <button className="knopf klein demo-trigger" disabled={laedtDemo} onClick={demoStart}>
            <i className="punkt lime" />
            {laedtDemo ? <span className="lade" /> : (en ? "Demo: One House, 3 Flats" : "Demo: Ein Haus, 3 Wohnungen")}
          </button>
        )}
        {andereFreigaben > 0 && (
          <button className="reiter-pill-fg" onClick={onOeffneErsteFreigabe} title={en ? "Open pending approval" : "Offene Freigabe in anderem Fall öffnen"}>
            <i className="punkt rot" />
            <span className="mono">{andereFreigaben}</span>
          </button>
        )}
        {v && (
          <button
            className={`knopf klein ${inspektorOffen ? "dunkel" : ""}`}
            onClick={onToggleInspektor}
            title={en ? "Toggle audit log & facts" : "Protokoll & Fakten ein-/ausblenden"}
          >
            {en ? "Log" : "Protokoll"}
          </button>
        )}
        <button
          className={`reiter-folgen ${s.folgen ? "an" : ""}`}
          onClick={() => a.folgen(!s.folgen)}
          title={en ? "Follow the case that changes" : "Dem Vorgang folgen, der sich ändert"}
        >
          {en ? "follow" : "folgen"}
        </button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Demo-Playbar (kompakt)

function DemoPlaybar({ info, onWeiter, onNeustart, en }) {
  const [laeuft, setLaeuft] = useState(false);
  const gesamt = Number(info.gesamt) || 0;
  const schritt = Number(info.schritt) || 0;
  const fertig = gesamt > 0 && schritt >= gesamt;
  const titel = info.name === "ein_haus_drei_wohnungen"
    ? (en ? "One House, Three Flats" : "Ein Haus, drei Wohnungen")
    : info.name === "dusche"
      ? (en ? "Shower in Three Acts" : "Dusche in drei Akten")
      : String(info.name || "").replace(/_/g, " ");

  const weiter = async () => {
    setLaeuft(true);
    try { await onWeiter(); } finally { setLaeuft(false); }
  };
  const neu = async () => {
    setLaeuft(true);
    try { await onNeustart(); } finally { setLaeuft(false); }
  };

  return (
    <div className="playbar">
      <div className="playbar-oben">
        <div className="playbar-meta">
          <span className="playbar-badge mono">{titel}</span>
          <span className="mono leise">{schritt}/{gesamt}</span>
          {info.aktuell && <span className="playbar-aktuell abschneiden">{ohneCodes(info.aktuell)}</span>}
        </div>
        <div className="playbar-aktionen">
          {schritt > 0 && (
            <button className="knopf klein" disabled={laeuft} onClick={neu}>
              {en ? "Restart" : "Von vorn"}
            </button>
          )}
          <button className="knopf klein dunkel playbar-btn" disabled={laeuft || fertig} onClick={weiter}>
            {laeuft ? <span className="lade hell" /> : fertig ? (en ? "Completed" : "Fertig") : (en ? "Next step →" : "Nächster Schritt →")}
          </button>
        </div>
      </div>
      <div className="playbar-schritte" aria-hidden>
        {Array.from({ length: gesamt }, (_, i) => (
          <i key={i} className={i < schritt ? "voll" : i === schritt ? "jetzt" : ""} />
        ))}
      </div>
      {!fertig && info.naechster && (
        <div className="playbar-vorschau klein leise abschneiden">
          {en ? "Next: " : "Als Nächstes: "}{ohneCodes(info.naechster)}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Leere Bühne (clean, kein Spam)

function BuehneLeer({ warteAufChat, onStarteHausDemo, szenario, onWeiter, en }) {
  const [laeuft, setLaeuft] = useState(false);
  const start = async () => {
    setLaeuft(true);
    try { await onStarteHausDemo(); } finally { setLaeuft(false); }
  };
  return (
    <div className="buehne-leer">
      <div className="buehne-leer-karte">
        <ArbioSymbol height={30} color="var(--fg-stark)" />
        <h2>{warteAufChat ? (en ? "Clean workspace ready" : "Bereit für den nächsten Fall") : (en ? "Live operations stage" : "Live-Leitstand")}</h2>
        <p className="leise">
          {en
            ? "Write a message or call Clara on the left. Only the widgets actually triggered by the conversation expand here."
            : "Schreib links als Gast oder ruf Clara an. Hier klappen ausschließlich die Widgets auf, die dieser Fall gerade auslöst."}
        </p>
        <div className="buehne-leer-aktionen">
          {szenario?.name && szenario.schritt < szenario.gesamt ? (
            <button className="knopf dunkel" disabled={laeuft} onClick={onWeiter}>
              {en ? "Continue scenario →" : "Nächster Szenario-Schritt →"}
            </button>
          ) : (
            <button className="knopf dunkel" disabled={laeuft} onClick={start}>
              {laeuft ? <span className="lade hell" /> : (en ? "Play Demo: One House, Three Flats →" : "Demo starten: Ein Haus, drei Wohnungen →")}
            </button>
          )}
        </div>
        <div className="buehne-leer-punkte mono klein leise">
          <span>Cluster-Erkennung</span>
          <span>·</span>
          <span>Lager-Treffer 0 €</span>
          <span>·</span>
          <span>Rückbau &amp; Gegenbuchung</span>
          <span>·</span>
          <span>Proaktiv</span>
          <span>·</span>
          <span>Stadt-Auslastung &amp; Umzug</span>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Aktive Fall-Bühne (NUR getriggerte Widgets!)

function VorgangBuehne({ v, oeffneAbt, gehe, onSpringeZu, szenario, en }) {
  const { s } = useArbio();
  const ticketsFlach = useMemo(() => alleTickets(v.tickets || []).map((x) => x.ticket), [v.tickets]);

  // Prüfen, welche Widgets durch DIESEN Fall tatsächlich getriggert wurden:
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

  // Weg & Kosten nur zeigen, wenn eine echte Pfad-Entscheidung ansteht (nicht bei 0-€-Lagerentnahme oder erledigtem Rückbau).
  const zeigeWeg = Boolean(
    v.weg?.kostenkarte?.length > 1
    && !hatLagerTreffer
    && !(v.status === "erledigt" && hatRueckbau)
    && !hatAuslastung,
  );

  // Andere Vorgänge aus der Demo für den Bücher-Check-Schritt 7 zusammenfassen
  const buecherKontext = useMemo(() => {
    if (!istBuecherCheck) return null;
    const alle = Object.values(s.vorgaenge || {});
    const tv = alle.find((x) => x.lager_widget);
    const fenster = alle.find((x) => (x.finanzen?.buchungen || []).some((b) => b.bezug));
    return { tv, fenster };
  }, [istBuecherCheck, s.vorgaenge]);

  return (
    <div className="vorgang-buehne">
      <VorgangKopf v={v} oeffneAbt={oeffneAbt} />

      <div className="widget-stapel">
        {istBuecherCheck && buecherKontext && (
          <BuecherCheckWidget kontext={buecherKontext} gehe={gehe} onSpringeZu={onSpringeZu} en={en} />
        )}

        {hatHausCluster && (
          <HausClusterWidget lage={v.haus_lage} aktiverVid={v.id} onSpringeZu={onSpringeZu} en={en} />
        )}

        {hatLagerTreffer && (
          <LagerTrefferWidget lager={v.lager_widget} oeffneAbt={oeffneAbt} en={en} />
        )}

        {hatTerminFinanz && (
          <TerminFinanzWidget
            v={v}
            auftrag={auftragTicket}
            termin={terminTicket}
            buchungen={buchungen}
            hatRueckbau={hatRueckbau}
            en={en}
          />
        )}

        {hatProaktiv && (
          <ProaktivWidget nachrichten={v.proaktiv_nachrichten} en={en} />
        )}

        {hatAuslastung && (
          <AuslastungWidget auslastung={v.auslastung || []} stand={v.umzug_stand} en={en} />
        )}

        {zeigeWeg && <WegKosten v={v} />}

        <AktiveTickets v={v} oeffneAbt={oeffneAbt} hatSpezialWidget={hatHausCluster || hatLagerTreffer || hatTerminFinanz || hatAuslastung} en={en} />
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Fall-Kopf (kompakt)

function kurzGrund(text) {
  if (!text) return "";
  return ohneCodes(text).replace(/\s*\(geprüft:[^)]*\)\.?/gi, "").replace(/^dringend,\s*weil:\s*/i, "").trim();
}

function VorgangKopf({ v, oeffneAbt }) {
  const t = useT();
  const d = v.dringlichkeit || {};
  const grundKurz = kurzGrund(d.grund);
  const zeigeDring = d.gast === "hoch" || d.reparatur === "dringend" || d.reparatur === "hoch";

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
      {(zeigeDring || (grundKurz && v.fallart !== "gebaeude")) && (
        <div className="vk-dring">
          {d.gast === "hoch" && <span className="chip hoch">{t("dringlichkeit.gast")}: {t.w("dringlichkeit", d.gast)}</span>}
          {(d.reparatur === "dringend" || d.reparatur === "hoch") && (
            <span className={`chip ${d.reparatur === "dringend" ? "dringend" : "hoch"}`}>
              {t("dringlichkeit.reparatur")}: {t.w("dringlichkeit", d.reparatur)}
            </span>
          )}
          {grundKurz && <span className="vk-grund abschneiden" title={ohneCodes(d.grund)}>{grundKurz}</span>}
        </div>
      )}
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

// ------------------------------------------------------------------------------------------------ Widget 1: Haus-Cluster

function HausClusterWidget({ lage, aktiverVid, onSpringeZu, en }) {
  const ton = lage.status === "gruen" ? "gruen" : lage.status === "orange" ? "orange" : "rot";
  const etikett = ton === "gruen"
    ? (en ? "Building resolved" : "Haus-Lage grün")
    : ton === "orange"
      ? (en ? "Cluster alert" : "Cluster-Warnung")
      : lage.gebaeude_vid
        ? (en ? `Building ticket V${lage.gebaeude_vid}` : `Gebäude-Ticket V${lage.gebaeude_vid}`)
        : (en ? "Building watch" : "Haus-Überwachung");

  return (
    <section className={`widget wg-haus ton-${ton}`}>
      <div className="wg-kopf">
        <div className="wg-titel-zeile">
          <span className={`wg-dot dot-${ton}`} />
          <span className="wg-label mono">{en ? "BUILDING STATUS" : "HAUS-CLUSTER"}</span>
          <span className={`wg-pill pill-${ton}`}>{etikett}</span>
          {lage.stadt && <span className="leise klein">· {lage.stadt}</span>}
        </div>
        {lage.gebaeude_vid && lage.gebaeude_vid !== aktiverVid && (
          <button className="knopf klein" onClick={() => onSpringeZu(lage.gebaeude_vid)}>
            V{lage.gebaeude_vid} {en ? "Building ticket" : "Gebäude-Ticket"} ↗
          </button>
        )}
      </div>

      <div className="wg-leitsatz">{ohneCodes(lage.hinweis)}</div>

      <div className="haus-grid">
        {(lage.wohnungen || []).map((w) => {
          const klickbar = Boolean(w.vid && w.vid !== aktiverVid);
          return (
            <button
              key={w.id}
              type="button"
              disabled={!klickbar}
              onClick={() => klickbar && onSpringeZu(w.vid)}
              className={`haus-unit st-${w.status} ${w.aktiv ? "fokus" : ""} ${klickbar ? "klickbar" : ""}`}
            >
              <div className="haus-unit-oben">
                <span className="haus-kuerzel mono">{w.kuerzel}</span>
                <span className="haus-unit-name abschneiden">{ohneCodes(w.name)}</span>
                <span className={`wg-dot dot-unit-${w.status}`} />
              </div>
              {w.gast && <div className="haus-unit-gast leise klein abschneiden">{ohneCodes(w.gast)}</div>}
              <div className="haus-unit-stand klein">{ohneCodes(w.status_text)}</div>
            </button>
          );
        })}
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Widget 2: Lager-Treffer (0 € Kauf)

function LagerTrefferWidget({ lager, oeffneAbt, en }) {
  return (
    <section className="widget wg-lager">
      <div className="wg-kopf">
        <div className="wg-titel-zeile">
          <span className="wg-dot dot-lime" />
          <span className="wg-label mono">{en ? "REGIONAL WAREHOUSE HIT" : "LAGER-TREFFER"}</span>
          <span className="wg-pill pill-lime">{en ? "Stock withdrawal · 0 € purchase" : "Entnahme statt Kauf · 0 €"}</span>
        </div>
        {oeffneAbt && (
          <button className="knopf klein" onClick={() => oeffneAbt("lager")}>
            {en ? "Warehouse" : "Lager"} ↗
          </button>
        )}
      </div>

      <div className="lager-kpi-reihe">
        <div className="lager-kpi">
          <small>{en ? "Region" : "Lager der Region"}</small>
          <div className="lager-kpi-wert">{lager.region || "Wien"}</div>
        </div>
        <div className="lager-kpi">
          <small>{en ? "Item & stock" : "Artikel & Bestand"}</small>
          <div className="lager-kpi-wert mono">
            {ohneCodes(lager.teil)} <span className="lager-delta">{lager.delta}</span>
            <span className="leise klein"> ({en ? "left" : "Rest"}: {lager.bestand_neu})</span>
          </div>
        </div>
        <div className="lager-kpi">
          <small>{en ? "Purchase cost" : "Kaufbetrag"}</small>
          <div className="lager-kpi-wert mono">{euro(lager.kauf_betrag_eur ?? 0)}</div>
        </div>
      </div>

      {lager.auftrag_ergebnis && (
        <div className="lager-aktion">
          <span className="chip system">{lager.vor_ort ? (en ? "On site" : "Vor Ort") : (en ? "Delivery" : "Lieferung")}</span>
          <span className="wachsen">{ohneCodes(lager.auftrag_ergebnis)}</span>
          <span className="mono leise klein">{lager.auftrag_status}</span>
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Widget 3: Termin, Finance & Saga-Rückbau

function TerminFinanzWidget({ v, auftrag, termin, buchungen, hatRueckbau, en }) {
  const paare = useMemo(() => buchungenPaaren(buchungen), [buchungen]);
  const netto = Number(v.finanzen?.zugesagt_eur || 0) + Number(v.finanzen?.gebucht_eur || 0);
  const istNull = hatRueckbau && Math.abs(netto) < 0.01;

  return (
    <section className={`widget wg-finanz ${istNull ? "ist-rueckbau" : ""}`}>
      <div className="wg-kopf">
        <div className="wg-titel-zeile">
          <span className={`wg-dot ${istNull ? "dot-dunkel" : "dot-amber"}`} />
          <span className="wg-label mono">
            {istNull
              ? (en ? "ROLLBACK & REVERSAL" : "RÜCKBAU & GEGENBUCHUNG")
              : (en ? "APPOINTMENT & FINANCE" : "TERMIN & FINANCE")}
          </span>
          {istNull ? (
            <span className="wg-pill pill-dunkel">{en ? "Guest resolved · 0 € net" : "Gast meldet behoben · 0 € Saldo"}</span>
          ) : (
            <span className="wg-pill pill-amber">{en ? "Reserved" : "Vorgemerkt"} · {euro(netto)}</span>
          )}
        </div>
      </div>

      {(auftrag || termin) && (
        <div className="tf-zeilen">
          {auftrag && (
            <div className={`tf-zeile ${auftrag.status === "zurueckgezogen" ? "gestrichen" : ""}`}>
              <span className="tf-typ mono">{en ? "TECHNICIAN" : "HANDWERKER"}</span>
              <span className="tf-text wachsen">
                {ohneCodes(auftrag.an || auftrag.ergebnis)}
                {auftrag.status === "zurueckgezogen" && (
                  <span className="tf-grund"> · {en ? "Cancelled" : "Absage gesendet"}</span>
                )}
              </span>
              <span className="mono klein leise">{auftrag.status}</span>
            </div>
          )}
          {termin && (
            <div className={`tf-zeile ${termin.status === "zurueckgezogen" ? "gestrichen" : ""}`}>
              <span className="tf-typ mono">{en ? "CALENDAR" : "KALENDERTERMIN"}</span>
              <span className="tf-text wachsen">
                {ohneCodes(termin.ergebnis)}
                {termin.status === "zurueckgezogen" && (
                  <span className="tf-grund"> · {en ? "Slot removed" : "Termin gestrichen"}</span>
                )}
              </span>
              <span className="mono klein leise">{termin.status}</span>
            </div>
          )}
        </div>
      )}

      {paare.length > 0 && (
        <div className="tf-buchungen">
          {paare.map((p, idx) => (
            <div key={p.original.id || idx} className="tf-buchung-paar">
              <div className="tf-b-zeile">
                <span className="mono leise klein">{p.original.id}</span>
                <span className="wachsen">{ohneCodes(p.original.grund || p.original.art)}</span>
                <span className="mono">{euro(p.original.betrag_eur)}</span>
              </div>
              {p.gegen.map((g, gi) => (
                <div key={g.id || gi} className="tf-b-zeile gegen">
                  <span className="mono leise klein">{g.id}</span>
                  <span className="wachsen">{ohneCodes(g.grund || (en ? "Counter-booking" : "Gegenbuchung"))}</span>
                  <span className="mono">{euro(g.betrag_eur)}</span>
                </div>
              ))}
            </div>
          ))}
          <div className="tf-saldo">
            <span className="leise klein">
              {istNull
                ? (en ? "Nothing deleted · original and reversal side by side" : "Nichts gelöscht · Original und Gegenbuchung bleiben sichtbar")
                : (en ? "Current commitment" : "Aktuelle Vormerkung")}
            </span>
            <span className={`mono fett ${istNull ? "saldo-null" : ""}`}>
              {en ? "Net" : "Saldo"}: {euro(netto)}
            </span>
          </div>
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Widget 4: Proaktive Nachfrage

function ProaktivWidget({ nachrichten, en }) {
  return (
    <section className="widget wg-proaktiv">
      <div className="wg-kopf">
        <div className="wg-titel-zeile">
          <span className="wg-dot dot-lime" />
          <span className="wg-label mono">{en ? "PROACTIVE OUTREACH" : "PROAKTIVE NACHRICHT"}</span>
          <span className="wg-pill pill-lime">{en ? "Triggered by open building ticket" : "Automatisch · Gebäude-Ticket offen"}</span>
        </div>
      </div>
      <div className="proaktiv-liste">
        {nachrichten.map((n) => (
          <div key={n.id} className="proaktiv-karte">
            <div className="proaktiv-meta klein leise">
              {n.zeit && <span className="mono">{uhrzeit(n.zeit)}</span>}
              {n.an_gast && <span>· {en ? "To" : "An"} <strong>{ohneCodes(n.an_gast)}</strong></span>}
              {n.wohnung && <span>({ohneCodes(n.wohnung)})</span>}
              <span className="proaktiv-status mono">{en ? "Sent" : "Gesendet"}</span>
            </div>
            <blockquote className="proaktiv-zitat">„{ohneCodes(n.text)}“</blockquote>
          </div>
        ))}
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Widget 5: Stadt-Auslastung & Umzug

function AuslastungWidget({ auslastung, stand, en }) {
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
    <section className={`widget wg-auslastung ${stand?.umgezogen ? "ist-fertig" : ""}`}>
      <div className="wg-kopf">
        <div className="wg-titel-zeile">
          <span className={`wg-dot ${stand?.umgezogen ? "dot-gruen" : "dot-lime"}`} />
          <span className="wg-label mono">{en ? "CITY OCCUPANCY & RELOCATION" : "STADT-AUSLASTUNG & UMZUG"}</span>
          {stadt && <span className="wg-pill pill-neutral">{stadt}</span>}
          {stand?.umgezogen && (
            <span className="wg-pill pill-gruen">{en ? "Hold → Booking · Codes active" : "Hold → Buchung · Codes aktiv"}</span>
          )}
        </div>
      </div>

      {gewaehlt && (
        <div className={`ausl-held ${stand?.umgezogen ? "gruen" : ""}`}>
          <div className="ausl-held-oben">
            <div>
              <div className="ausl-held-name">{ohneCodes(gewaehlt.name)}</div>
              <div className="klein leise">
                {ohneCodes(gewaehlt.grund)} · {gewaehlt.plaetze} {en ? "guests" : "Plätze"} · {gewaehlt.betten} {en ? "bed(s)" : "Bett(en)"}
              </div>
            </div>
            <span className={`wg-pill ${stand?.umgezogen ? "pill-gruen" : "pill-lime"}`}>
              {stand?.umgezogen ? (en ? "Relocated" : "Umgebucht") : (en ? "Chosen · Hold" : "Gewählt · Hold")}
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
        <div className="ausl-liste">
          <div className="ausl-liste-kopf klein leise mono">
            {en ? `Excluded units in ${stadt || "city"} (each with reason)` : `Ausgeschlossene Wohnungen in ${stadt || "der Stadt"} (je mit Begründung)`}
          </div>
          {ausgeschlossen.map((u) => (
            <div key={u.wohnung_id} className="ausl-zeile">
              <span className="ausl-name">{ohneCodes(u.name)}</span>
              <span className="ausl-grund klein leise">{ohneCodes(u.grund)}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Widget 6: Bücher-Abgleich (Schritt 7 · 10:45)

function BuecherCheckWidget({ kontext, gehe, onSpringeZu, en }) {
  const { tv, fenster } = kontext;
  return (
    <section className="widget wg-buecher">
      <div className="wg-kopf">
        <div className="wg-titel-zeile">
          <span className="wg-dot dot-gruen" />
          <span className="wg-label mono">{en ? "BOOKS RECONCILED" : "BÜCHER STIMMEN"}</span>
          <span className="wg-pill pill-gruen">10:45 · {en ? "Zero discrepancy" : "Lager & Finance sauber"}</span>
        </div>
        {gehe && (
          <button className="knopf klein" onClick={() => gehe("buecher")}>
            {en ? "Open Books" : "Bücher öffnen"} ↗
          </button>
        )}
      </div>
      <div className="buecher-check-grid">
        <button type="button" className="bc-karte" onClick={() => tv && onSpringeZu(tv.id)}>
          <div className="bc-etikett mono">{en ? "WAREHOUSE" : "LAGER WIEN"}</div>
          <div className="bc-wert mono">Fernseher · −1</div>
          <div className="klein leise">{en ? "Withdrawn from regional stock · 0 € purchase" : "Entnahme statt Kauf · 0,00 € Kaufbetrag"}</div>
        </button>
        <button type="button" className="bc-karte" onClick={() => fenster && onSpringeZu(fenster.id)}>
          <div className="bc-etikett mono">{en ? "FINANCE LEDGER" : "FINANZBUCH"}</div>
          <div className="bc-wert mono">0,00 €</div>
          <div className="klein leise">{en ? "Window +180 € & reversal −180 € side by side" : "Fenster +180 € & Gegenbuchung −180 € = 0 €"}</div>
        </button>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Widget 7: Weg und Kosten (nur bei echter Pfadwahl)

function WegKosten({ v }) {
  const { s } = useArbio();
  const t = useT();
  const w = v.weg || {};
  const karte = w.kostenkarte || [];
  const blitz = !!s.wegWechsel[v.id];
  if (!w.aktuell && !karte.length) return null;
  const sortiert = [...karte].sort((a, b) => (b.gewaehlt ? 1 : 0) - (a.gewaehlt ? 1 : 0));
  return (
    <section className="widget wg-weg">
      <div className="wg-kopf">
        <div className="wg-titel-zeile">
          <span className="wg-dot dot-dunkel" />
          <span className="wg-label mono">{t("weg")}</span>
        </div>
      </div>
      <div className="weg-reihe">
        {sortiert.map((k) => (
          <div key={k.weg} className={`weg-karte ${k.gewaehlt || k.weg === w.aktuell ? "gewaehlt" : ""} ${blitz && (k.gewaehlt || k.weg === w.aktuell) ? "blitz" : ""}`}>
            <div className="zeile">
              <span className="weg-name">{t.w("weg", k.weg)}</span>
              {(k.gewaehlt || k.weg === w.aktuell) && <span className="chip system">{t("weg.gewaehlt")}</span>}
            </div>
            {k.betrag_eur != null && <div className="weg-betrag mono">{euro(k.betrag_eur)}</div>}
            {k.posten && <div className="weg-posten abschneiden" title={ohneCodes(k.posten)}>{ohneCodes(k.posten)}</div>}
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
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Widget 8: Aktive Tickets (kompakt & aufklappbar)

function filterAktiv(liste) {
  return (liste || [])
    .map((x) => ({ ...x, kinder: filterAktiv(x.kinder) }))
    .filter((x) => !ENDGUELTIG.has(x.status) || x.kinder.length > 0);
}

function AktiveTickets({ v, oeffneAbt, hatSpezialWidget, en }) {
  const { s, a } = useArbio();
  const t = useT();
  const reihen = useRef({});
  if (!reihen.current[v.id]) reihen.current[v.id] = new Map();

  const tickets = useMemo(() => stabilSortieren(v.tickets || [], reihen.current[v.id]), [v.tickets, v.id]);
  const alleFlach = useMemo(() => alleTickets(tickets), [tickets]);
  const aktiveFlach = useMemo(() => alleFlach.filter((x) => !ENDGUELTIG.has(x.ticket.status)), [alleFlach]);

  // Wenn ein Spezial-Widget (Haus/Lager/Rückbau/Auslastung) schon die Hauptstory zeigt,
  // bleiben rein abgeschlossene Tickets dezent eingeklappt bis man sie aufklappt.
  const [alleZeigen, setAlleZeigen] = useState(false);
  const [offen, setOffen] = useState(!hatSpezialWidget || aktiveFlach.length > 0);

  useEffect(() => {
    setOffen(!hatSpezialWidget || aktiveFlach.length > 0);
    setAlleZeigen(false);
  }, [v.id, hatSpezialWidget, aktiveFlach.length]);

  const sichtbar = useMemo(
    () => (alleZeigen || !aktiveFlach.length ? tickets : filterAktiv(tickets)),
    [tickets, alleZeigen, aktiveFlach.length],
  );
  const gruppen = nachAbteilung(sichtbar);
  const aenderungen = s.aenderungen[v.id] || {};

  if (!alleFlach.length) return null;

  return (
    <section className="widget wg-tickets">
      <div className="wg-kopf">
        <button type="button" className="wg-toggle" onClick={() => setOffen((x) => !x)}>
          <span className="wg-label mono">{en ? "TRIGGERED TICKETS" : "AUSGELÖSTE TICKETS"}</span>
          <span className="mono klein leise">
            {aktiveFlach.length > 0
              ? `${aktiveFlach.length} ${en ? "active" : "aktiv"} · ${alleFlach.length} ${en ? "total" : "gesamt"}`
              : `${alleFlach.length} ${en ? "completed / withdrawn" : "abgeschlossen / zurück"}`}
          </span>
          <span className="leise klein">{offen ? "▴" : "▾"}</span>
        </button>
        {offen && aktiveFlach.length > 0 && aktiveFlach.length < alleFlach.length && (
          <div className="mini-tabs">
            <button className={!alleZeigen ? "an" : ""} onClick={() => setAlleZeigen(false)}>{en ? "Active" : "Aktiv"}</button>
            <button className={alleZeigen ? "an" : ""} onClick={() => setAlleZeigen(true)}>{en ? "All" : "Alle"}</button>
          </div>
        )}
      </div>

      {offen && (
        <div className="baum-liste">
          {gruppen.map((g) => (
            <div key={g.abteilung} className="abt">
              <div className="abt-kopf">
                {oeffneAbt ? (
                  <button className="abt-link" onClick={() => oeffneAbt(abteilungZuRolle(g.abteilung))}>
                    <span className="abt-name">{t.w("abteilung", g.abteilung)}</span>
                    <span className="abt-pfeil">↗</span>
                  </button>
                ) : (
                  <span className="abt-name">{t.w("abteilung", g.abteilung)}</span>
                )}
                {g.offen > 0 && <span className="abt-offen mono">{g.offen} {t("baum.offen")}</span>}
              </div>
              {g.tickets.map((x) => (
                <TicketZeile key={x.id} x={x} tiefe={0} aenderungen={aenderungen} elternAbt={g.abteilung} vid={v.id} a={a} />
              ))}
            </div>
          ))}
        </div>
      )}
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
  const erledigen = async () => {
    setLaeuft(true);
    await a.ticket("erledigt", x.id, { absender: x.abteilung || "Leitstand" }, vid);
    setLaeuft(false);
  };
  return (
    <div className="tk-gruppe" style={{ "--tiefe": tiefe }}>
      <div className={klasse}>
        <StatusPunkt status={x.status} />
        <div className="tk-haupt wachsen">
          <div className="tk-zeile1">
            <span className="tk-aktion">{t.w("aktion", x.aktion)}</span>
            <span className={`tk-ergebnis ${zurueck ? "durch" : ""}`}>{ohneCodes(x.ergebnis || x.id)}</span>
            {x.abteilung && x.abteilung !== elternAbt && <span className="chip umriss">{t.w("abteilung", x.abteilung)}</span>}
          </div>
          <div className="tk-zeile2">
            {x.an && x.an !== x.abteilung && <span>{ohneCodes(x.an)}</span>}
            {(zurueck || x.status === "blockiert" || x.status === "wartet_freigabe") && x.grund && (
              <span className={zurueck ? "tk-grund" : "leise"}>{zurueck ? `${t.w("status", x.status)}, ${t("ticket.grund")} ` : ""}{ohneCodes(x.grund)}</span>
            )}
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

// ------------------------------------------------------------------------------------------------ Freigaben (nur aktiver Fall!)

function Freigaben({ liste }) {
  const { a } = useArbio();
  const t = useT();
  return (
    <section className="freigaben karte hat">
      <div className="fg-kopf-zeile">
        <h2 className="titel" style={{ margin: 0 }}>{t("freigaben")}<span className="zahl-dunkel">{liste.length}</span></h2>
      </div>
      <div className="fg-liste scroll">
        {liste.map((f) => <FreigabeKarte key={f.ticket_id} f={f} a={a} t={t} />)}
      </div>
    </section>
  );
}

function FreigabeKarte({ f, a, t }) {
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
    <div className="fg">
      <div className="fg-oben">
        <div className="fg-betrag mono">{f.betrag_eur != null ? euro(f.betrag_eur) : "—"}</div>
        <span className="leise klein mono">V{f.vorgang_id}</span>
      </div>
      <div className="fg-wofuer">{ohneCodes(f.wofuer)}</div>
      {f.grund && <div className="fg-grund leise">{ohneCodes(f.grund)}</div>}
      <div className="fg-bei leise klein">{t("freigaben.bei")} {t.w("abteilung", wer)}</div>
      {ohneBetrag && !gesperrt && (
        <div className="zeile fg-betrag-feld">
          <input className="feld mono wachsen" inputMode="decimal" placeholder={t.sprache === "en" ? "Amount €" : "Betrag €"}
            value={betrag} onChange={(e) => setBetrag(e.target.value)} onKeyDown={(e) => e.key === "Enter" && betragOk && los("freigeben")} />
        </div>
      )}
      {grundOffen && (
        <input className="feld fg-feld" autoFocus placeholder={t("freigaben.grund_ablehnen")} value={grund}
          onChange={(e) => setGrund(e.target.value)} onKeyDown={(e) => e.key === "Enter" && los("ablehnen")} />
      )}
      <div className="fg-knoepfe">
        <button className="knopf dunkel" disabled={!!laeuft || !betragOk} onClick={() => los("freigeben")}>
          {laeuft === "freigeben" ? <span className="lade hell" /> : t("freigaben.freigeben")}
        </button>
        <button className="knopf" disabled={!!laeuft} onClick={() => (grundOffen ? los("ablehnen") : setGrundOffen(true))}>
          {laeuft === "ablehnen" ? <span className="lade" /> : t("freigaben.ablehnen")}
        </button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ Rechts: Protokoll-Drawer (nur auf Klick)

const INTERNE_FAKTEN = new Set(["lage_schluessel", "lage", "frist_abgelaufen", "erledigt", "weg"]);
const WICHTIGE_ARTEN = new Set([
  "FAKT", "WEG", "NEU", "ZURÜCK", "ZURUECK", "GEGENZUG", "FREIGABE",
  "BUCHUNG", "LAGER", "GELÖST", "ABSCHLUSS", "WIDERSPR", "BLOCKER", "LAGE", "VERKNÜPFT", "NACHRICHT",
]);

function RechtsInspektor({ v, schliessen }) {
  const t = useT();
  const en = t.sprache === "en";
  const [tab, setTab] = useState("protokoll");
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
  useEffect(() => {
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
            {en ? "Facts" : "Fakten"}
          </button>
        </div>
        <div className="zeile" style={{ gap: 4 }}>
          {tab === "protokoll" && zeilenAlle.length > zeilen.length && (
            <button className="insp-filter klein" onClick={() => setNurWichtig(false)}>
              {en ? `All (${zeilenAlle.length})` : `Alle (${zeilenAlle.length})`}
            </button>
          )}
          {tab === "protokoll" && !nurWichtig && (
            <button className="insp-filter klein" onClick={() => setNurWichtig(true)}>
              {en ? "Key" : "Kompakt"}
            </button>
          )}
          <button className="insp-filter klein" onClick={schliessen} aria-label="Schließen">×</button>
        </div>
      </div>

      {tab === "protokoll" ? (
        <div className="prot-liste scroll" ref={box}>
          {!zeilen.length && <div className="leer">{t("protokoll.leer")}</div>}
          {zeilen.map((z, i) => (
            <div key={`${v.id}-${i}`} className={`prot ton-${zeilenTon(z.art)}`}>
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
          {tagebuch.length > 0 && (
            <div className="insp-block">
              <div className="titel">{en ? "Extracted facts" : "Erkannte Fakten"}</div>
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
          {fakten.length > 0 && (
            <div className="insp-block">
              <div className="titel">{t("fakten")}</div>
              <ul className="fakten">{fakten.map((f, i) => <li key={i}>{ohneCodes(f)}</li>)}</ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Gespräch (Voice + Chat durchgehend)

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

function Gespraech({ v, warteAufChat, onNeuerChat, onChatAktiv }) {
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

  // Wenn ein Demo-Szenario läuft und ein Gast-Fall fokussiert ist, Dropdown sanft mitführen.
  useEffect(() => {
    if (demoAktiv && v?.gast?.reservierung_id && phoneInfo?.guests?.some((g) => g.id === v.gast.reservierung_id)) {
      setGastId(v.gast.reservierung_id);
      setLeererChat(false);
    }
  }, [demoAktiv, v?.gast?.reservierung_id, phoneInfo]);

  useEffect(() => {
    if (s.anrufReihe.length === 0) setChatCallId(null);
  }, [s.anrufReihe.length]);

  const gaeste = phoneInfo?.guests || [];
  const gewaehlterGast = gaeste.find((g) => g.id === gastId) || gaeste[0] || null;
  const istNeuModus = !gewaehlterGast || gewaehlterGast.scenario === "NEU" || String(gewaehlterGast.id || "").startsWith("unknown-");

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
      if (demoAktiv && v) {
        return { zeilen: eingaenge(v, s.protokoll), aktivAnruf: null, kopfWer: v.gast?.name || v.wohnung?.name || null };
      }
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
  }, [s.anrufReihe, s.anrufe, s.protokoll, v, phone.callId, chatCallId, gewaehlterGast, leererChat, istNeuModus, demoAktiv, t]);

  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [zeilen.length, chatLaeuft]);

  const neuerChat = async () => {
    if (chatCallId) await chatBeenden(chatCallId);
    setChatCallId(null);
    setLeererChat(true);
    onNeuerChat?.();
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
            <button className="knopf klein dunkel" onClick={neuerChat} title={en ? "Start a clean blank chat" : "Komplett leeren neuen Chat starten"}>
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
                if (neu) {
                  onNeuerChat?.();
                } else {
                  const passend = s.liste.find((x) => x.gast?.reservierung_id === id && x.fallart !== "hinweis");
                  if (passend) { onChatAktiv?.(); a.waehlen(passend.id); }
                }
              }}
              aria-label={en ? "Select guest" : "Gast wählen"}
            >
              {neuGaeste.length > 0 && (
                <optgroup label={en ? "New empty chat" : "Neuer leerer Chat"}>
                  {neuGaeste.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.scenario === "NEU" ? `Neu · ${g.name} (${g.detail})` : `Neu · ${g.name} (${g.detail})`}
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

          {!telefonAktiv ? (
            <div className="gs-dock-zeile">
              <button
                className="knopf klein dunkel gs-call-btn"
                onClick={() => phone.anrufen(gewaehlterGast, { elevenLabsBereit: Boolean(phoneInfo?.ready) })}
                title={phoneInfo?.ready
                  ? (en ? "Call Clara via neural voice (Gradium)" : "Clara per Mikrofon anrufen (Gradium)")
                  : (en ? "Call Clara via browser voice" : "Clara per Browser-Mikrofon anrufen")}
              >
                <svg viewBox="0 0 24 24" width="13" height="13" fill="currentColor" aria-hidden>
                  <path d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z" />
                </svg>
                {en ? "Call Clara" : "Anrufen"}
              </button>
              <button className={`knopf klein ${qrOffen ? "dunkel" : ""}`} onClick={() => setQrOffen((x) => !x)}>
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
              ? (en ? "Write as the guest below or call Clara above." : "Unten als Gast schreiben oder oben direkt mit Clara telefonieren.")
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
        onChatAktiv={() => { setLeererChat(false); onChatAktiv?.(); }}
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

function GastSchreiben({ v, a, t, liveServer, gewaehlterGast, chatCallId, setChatCallId, laeuft, setLaeuft, onChatAktiv }) {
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
        onChatAktiv?.();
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
