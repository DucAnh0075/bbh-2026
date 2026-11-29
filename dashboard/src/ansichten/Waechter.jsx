// Wächter (INTEGRATION.md §6.6): was das System gefunden hat, bevor jemand es gemeldet hat.
import { useEffect, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { useT } from "../i18n.js";
import { waechterLesen } from "../daten/normalisieren.js";
import { dauer, lesbar as ohneCodes, zeitpunkt } from "../format.js";
import "./waechter.css";

const LOKAL = {
  de: {
    "waechter.satz": "Das System hat das gefunden, bevor ein Gast es gemeldet hat.",
    "waechter.marker": "vom System gefunden",
    "waechter.laedt": "Wächter werden geladen …",
    "waechter.fehler": "Konnte nicht geladen werden",
    "waechter.oeffnen": "Vorgang öffnen",
    "waechter.kein_vorgang": "noch kein Vorgang",
    "waechter.anzahl": "Funde",
  },
  en: {
    "waechter.satz": "The system found this before a guest reported it.",
    "waechter.marker": "found by the system",
    "waechter.laedt": "Loading watchers …",
    "waechter.fehler": "Could not load",
    "waechter.oeffnen": "Open case",
    "waechter.kein_vorgang": "no case yet",
    "waechter.anzahl": "findings",
  },
};

function useText() {
  const t = useT();
  const tt = (k) => {
    const v = t(k);
    return v === k ? LOKAL[t.sprache]?.[k] ?? LOKAL.de[k] ?? k : v;
  };
  tt.w = t.w;
  tt.sprache = t.sprache;
  return tt;
}

/** Buchungs-IDs sind für die Jury Rauschen: „rsv-02979f46a940“ -> „Buchung …a940“. */
function kuerzen(text, en) {
  return String(text || "").replace(/\brsv-[0-9a-z]{6,}\b/gi, (m) => `${en ? "booking" : "Buchung"} …${m.slice(-4)}`);
}

function wohnungName(w) {
  if (!w) return "";
  if (typeof w === "string") return w;
  return w.name || w.adresse || w.id || "";
}

export default function Waechter({ gehe }) {
  const t = useText();
  const { s, a } = useArbio();
  const [zustand, setZustand] = useState({ funde: null, fehler: null });

  useEffect(() => {
    const q = a.quelle();
    if (!q || typeof q.waechter !== "function") return undefined;
    let aus = false;
    q.waechter()
      .then((roh) => !aus && setZustand({ funde: waechterLesen(roh), fehler: null }))
      .catch((e) => !aus && setZustand((z) => ({ funde: z.funde, fehler: e?.message || String(e) })));
    return () => { aus = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.version, s.modus]);

  const [filter, setFilter] = useState(null);
  const alle = zustand.funde || [];
  // Am längsten unentdeckt zuerst: das ist der Moment, den ein Ticket-Tool nicht zeigt.
  const lange = (f) => Date.parse(f.erkannt_um || s.jetzt || 0) - Date.parse(f.unentdeckt_seit || f.erkannt_um || 0);
  const funde = alle.filter((f) => !filter || f.art === filter).sort((x, y) => (lange(y) || 0) - (lange(x) || 0));
  const arten = Object.entries(alle.reduce((m, f) => ({ ...m, [f.art]: (m[f.art] || 0) + 1 }), {})).sort((x, y) => y[1] - x[1]);

  return (
    <div className="wa-seite">
      <div className="wa-spalte">
        <header className="wa-kopf">
          <h1>{t("waechter.titel")}</h1>
          <p className="leise">{t("waechter.satz")}</p>
        </header>

        {alle.length > 0 && (
          <div className="wa-uebersicht">
            <button className={`wa-gesamt ${!filter ? "an" : ""}`} onClick={() => setFilter(null)}>
              <span className="mono">{alle.length}</span> {t("waechter.anzahl")}
            </button>
            {arten.map(([art, n]) => (
              <button key={art} className={`chip ${filter === art ? "system" : "umriss"} wa-filter`} onClick={() => setFilter(filter === art ? null : art)}>
                {t.w("waechter", art)} <span className="mono">{n}</span>
              </button>
            ))}
          </div>
        )}

        {zustand.fehler && (
          <div className={`fehlerkasten ${zustand.funde ? "wa-fehler-klein" : ""}`}>{t("waechter.fehler")}: {zustand.fehler}</div>
        )}
        {!zustand.funde && !zustand.fehler && <div className="leer"><span className="lade" /> {t("waechter.laedt")}</div>}
        {zustand.funde && funde.length === 0 && <div className="leer gross">{t("waechter.leer")}</div>}

        {funde.length > 0 && (
          <ul className="wa-liste scroll">
            {funde.map((f, i) => {
              const erkannt = f.erkannt_um || s.jetzt;
              const lang = dauer(f.unentdeckt_seit, erkannt, t.sprache);
              return (
                <li key={`${f.art}|${wohnungName(f.wohnung)}|${f.erkannt_um}|${i}`} className="karte wa-fund">
                  <div className="wa-text">
                    <div className="wa-zeile1">
                      <span className="wa-art">{t.w("waechter", f.art)}</span>
                      {wohnungName(f.wohnung) && <span className="leise">· {ohneCodes(wohnungName(f.wohnung))}</span>}
                    </div>
                    {f.text && <div className="wa-beschreibung">{kuerzen(ohneCodes(f.text), t.sprache === "en")}</div>}
                    <div className="wa-fuss">
                      <span className="wa-marker"><i />{t("waechter.marker")}</span>
                      {f.erkannt_um && (
                        <span className="leise">{t("waechter.erkannt")} <span className="mono">{zeitpunkt(f.erkannt_um, t.sprache)}</span></span>
                      )}
                      {f.vorgang_id != null ? (
                        <button className="knopf klein" onClick={() => { a.waehlen(f.vorgang_id); gehe?.("live"); }}>
                          {t("waechter.oeffnen")} <span className="mono">V{f.vorgang_id}</span> →
                        </button>
                      ) : (
                        <span className="leise">{t("waechter.kein_vorgang")}</span>
                      )}
                    </div>
                  </div>
                  <div className="wa-dauer">
                    <small>{t("waechter.unentdeckt")}</small>
                    <span className="mono">{lang || "–"}</span>
                    {f.unentdeckt_seit && <span className="mono leise klein">{zeitpunkt(f.unentdeckt_seit, t.sprache)}</span>}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
