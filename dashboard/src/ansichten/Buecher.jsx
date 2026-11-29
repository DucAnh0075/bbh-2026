// Bücher (INTEGRATION.md §6.5): links das Finanzbuch, rechts das Lager. Der Beweis am Ende der Demo.
import { useEffect, useRef, useState } from "react";
import { useArbio } from "../daten/store.jsx";
import { bilanz } from "../daten/normalisieren.js";
import { useT } from "../i18n.js";
import { buchungenPaaren, finanzenLesen, lagerLesen } from "../daten/normalisieren.js";
import { euro, ohneCodes, uhrzeit, zeitpunkt } from "../format.js";
import "./buecher.css";

const HALTEN_MS = 3000;

// Lokale Texte, die (noch) nicht in i18n.js stehen.
const LOKAL = {
  de: {
    "buecher.je_vorgang": "Je Vorgang",
    "buecher.zeit": "Zeit",
    "buecher.art": "Art",
    "buecher.betrag": "Betrag",
    "buecher.ticket": "Ticket",
    "buecher.vorgang": "Vorgang",
    "buecher.teil": "Teil",
    "buecher.menge": "Menge",
    "buecher.kein_bestand": "Kein Bestand erfasst.",
    "buecher.keine_vorgaenge": "Noch keine Vorgänge mit Beträgen.",
    "buecher.laedt": "Bücher werden geladen …",
    "buecher.fehler": "Konnte nicht geladen werden",
    "buecher.verwaist": "Original nicht gefunden",
  },
  en: {
    "buecher.je_vorgang": "Per case",
    "buecher.zeit": "Time",
    "buecher.art": "Type",
    "buecher.betrag": "Amount",
    "buecher.ticket": "Ticket",
    "buecher.vorgang": "Case",
    "buecher.teil": "Part",
    "buecher.menge": "Qty",
    "buecher.kein_bestand": "No stock recorded.",
    "buecher.keine_vorgaenge": "No cases with amounts yet.",
    "buecher.laedt": "Loading books …",
    "buecher.fehler": "Could not load",
    "buecher.verwaist": "Original not found",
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

/** Lädt eine Sicht aus der Quelle neu, sobald sich Daten ändern. Alte Daten bleiben beim Nachladen stehen. */
function useSicht(lesen, umformen) {
  const { s, a } = useArbio();
  const [zustand, setZustand] = useState({ daten: null, fehler: null });
  useEffect(() => {
    const q = a.quelle();
    if (!q || typeof q[lesen] !== "function") return undefined;
    let aus = false;
    q[lesen]()
      .then((roh) => !aus && setZustand({ daten: umformen(roh), fehler: null }))
      .catch((e) => !aus && setZustand((z) => ({ daten: z.daten, fehler: e?.message || String(e) })));
    return () => { aus = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.version, s.modus]);
  return zustand;
}

/** Merkt sich die vorherigen Schlüssel/Werte und liefert die Menge der frisch geänderten, 3 s lang. */
function useFrisch(werte) {
  const vorher = useRef(null);
  const timer = useRef(new Set());
  const [frisch, setFrisch] = useState(() => new Set());
  const signatur = werte ? JSON.stringify(werte) : null;
  useEffect(() => () => timer.current.forEach(clearTimeout), []);
  useEffect(() => {
    if (!werte) return;
    const alt = vorher.current;
    vorher.current = werte;
    if (!alt) return; // erster Stand: nichts hervorheben
    const neu = Object.keys(werte).filter((k) => alt[k] !== werte[k]);
    if (!neu.length) return;
    setFrisch((f) => new Set([...f, ...neu]));
    const id = setTimeout(() => {
      timer.current.delete(id);
      setFrisch((f) => {
        const rest = new Set(f);
        neu.forEach((k) => rest.delete(k));
        return rest;
      });
    }, HALTEN_MS);
    timer.current.add(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signatur]);
  return frisch;
}

/** Gleiche Schlüssel durchzählen, damit sie stabil bleiben, auch wenn vorne etwas dazukommt. */
function eindeutig(liste) {
  const n = new Map();
  return liste.map((k) => {
    const i = n.get(k) || 0;
    n.set(k, i + 1);
    return i ? `${k}#${i}` : k;
  });
}

const buchungsSchluessel = (b) => String(b.id || `${b.ticket || ""}|${b.art || ""}|${b.zeit || ""}|${b.betrag_eur ?? b.betrag ?? ""}`);
const betragVon = (b) => Number(b?.betrag_eur ?? b?.betrag ?? 0) || 0;

/** "V1/handwerker/auftrag#1/teilkauf/ausgabe" -> "auftrag#1/teilkauf" (ohne V-Präfix und ohne Art am Ende). */
function ticketKurz(id, art) {
  const teile = String(id || "").split("/").filter(Boolean);
  if (/^V\d+$/.test(teile[0] || "")) teile.shift();
  if (teile.length > 1 && art && teile[teile.length - 1] === art) teile.pop();
  return teile.slice(-2).join("/");
}

/** `nur`: "finanzen" oder "lager" zeigt nur diese Spalte (Reiter in „Schäden und Finanzen“). */
export default function Buecher({ nur } = {}) {
  const t = useText();
  const fin = useSicht("finanzen", finanzenLesen);
  const lag = useSicht("lager", lagerLesen);
  return (
    <div className={`bu-rahmen ${nur ? "bu-eingebettet" : ""}`}>
      {nur !== "lager" && <Bilanz buchungen={fin.daten?.buchungen} />}
      <div className={`bu-seite ${nur ? "bu-eine" : ""}`}>
        {nur !== "lager" && <Finanzbuch t={t} zustand={fin} />}
        {nur !== "finanzen" && <Lager t={t} zustand={lag} />}
      </div>
    </div>
  );
}

const BILANZ = {
  de: { vorgaenge: "Vorgänge", tickets: "Tickets angelegt", zurueckgezogen: "selbst zurückgezogen", gegenbuchungen: "Gegenbuchungen",
    automatisch: "ohne Handarbeit", entscheidungen: "Entscheidungen durch Menschen", offen: "offen", satz: "Null Handarbeit außer echten Entscheidungen." },
  en: { vorgaenge: "Cases", tickets: "Tickets created", zurueckgezogen: "withdrawn by itself", gegenbuchungen: "Reversals",
    automatisch: "without manual work", entscheidungen: "Human decisions", offen: "open", satz: "Zero manual work except real decisions." },
};

/** Zahlenleiste: was die Pipeline getan hat, und die kurze Liste echter Entscheidungen. */
function Bilanz({ buchungen }) {
  const { s } = useArbio();
  const t = useT();
  const L = BILANZ[t.sprache] || BILANZ.de;
  const b = bilanz(s.vorgaenge, buchungen || []);
  if (!b.vorgaenge) return null;
  return (
    <div className="bu-bilanz" aria-label="Bilanz">
      <div className="bu-b"><span className="mono">{b.vorgaenge}</span><small>{L.vorgaenge}</small></div>
      <div className="bu-b"><span className="mono">{b.tickets}</span><small>{L.tickets}</small></div>
      <div className="bu-b system"><span className="mono">{b.automatisch}</span><small>{L.automatisch}</small></div>
      <div className="bu-b"><span className="mono">{b.zurueckgezogen}</span><small>{L.zurueckgezogen}</small></div>
      <div className="bu-b"><span className="mono">{b.gegenbuchungen}</span><small>{L.gegenbuchungen}</small></div>
      <div className="bu-b mensch"><span className="mono">{b.entscheidungen}{b.entscheidungen_offen ? <em> +{b.entscheidungen_offen} {L.offen}</em> : null}</span><small>{L.entscheidungen}</small></div>
      <div className="bu-satz">{L.satz}</div>
    </div>
  );
}

function Zustand({ t, zustand, children }) {
  if (zustand.daten) {
    return (
      <>
        {zustand.fehler && <div className="fehlerkasten bu-fehler-klein">{t("buecher.fehler")}: {zustand.fehler}</div>}
        {children}
      </>
    );
  }
  if (zustand.fehler) return <div className="fehlerkasten">{t("buecher.fehler")}: {zustand.fehler}</div>;
  return <div className="leer"><span className="lade" /> {t("buecher.laedt")}</div>;
}

// ------------------------------------------------------------------ Finanzbuch

function Finanzbuch({ t, zustand }) {
  const d = zustand.daten;
  const buchungen = d?.buchungen || [];
  const alleJe = d?.je_vorgang || [];
  const titel = Object.fromEntries(alleJe.map((x) => [x.vorgang_id, x.titel]));
  // Nur Vorgänge mit Geld bekommen eine Kachel (bei 70 Vorgängen sonst eine Wand aus 0 €).
  const je = alleJe.filter((x) => Number(x.zugesagt_eur || 0) !== 0 || Number(x.gebucht_eur || 0) !== 0);

  // Hervorheben: neue Buchungen und geänderte Salden.
  const werte = d
    ? {
        ...Object.fromEntries(buchungen.map((b) => [`b:${buchungsSchluessel(b)}`, betragVon(b)])),
        ...Object.fromEntries(je.flatMap((x) => [[`z:${x.vorgang_id}`, x.zugesagt_eur ?? 0], [`g:${x.vorgang_id}`, x.gebucht_eur ?? 0]])),
        "z:summe": d.summe?.zugesagt_eur ?? 0,
        "g:summe": d.summe?.gebucht_eur ?? 0,
      }
    : null;
  const frisch = useFrisch(werte);

  const paare = buchungenPaaren(buchungen).sort((x, y) => String(x.original.zeit || "").localeCompare(String(y.original.zeit || "")));

  return (
    <section className="karte bu-spalte">
      <h2 className="titel">{t("buecher.finanzen")}</h2>
      <Zustand t={t} zustand={zustand}>
        <div className="bu-salden">
          {je.length === 0 && <div className="leise klein">{t("buecher.keine_vorgaenge")}</div>}
          {je.length > 0 && <div className="bu-summe-erst">{je.length > 1 && (
            <div className="bu-saldo bu-summe">
              <div className="bu-saldo-kopf">{t("buecher.summe")}{alleJe.length > je.length ? <span className="leise"> · {je.length}/{alleJe.length}</span> : null}</div>
              <Zahl t={t} k="buecher.zugesagt" wert={d.summe?.zugesagt_eur} frisch={frisch.has("z:summe")} />
              <Zahl t={t} k="buecher.gebucht" wert={d.summe?.gebucht_eur} frisch={frisch.has("g:summe")} />
            </div>
          )}</div>}
          {je.map((x) => (
            <div key={x.vorgang_id} className="bu-saldo">
              <div className="bu-saldo-kopf abschneiden" title={ohneCodes(x.titel)}>
                <span className="mono leise">V{x.vorgang_id}</span> {ohneCodes(x.titel)}
              </div>
              <Zahl t={t} k="buecher.zugesagt" wert={x.zugesagt_eur} frisch={frisch.has(`z:${x.vorgang_id}`)} />
              <Zahl t={t} k="buecher.gebucht" wert={x.gebucht_eur} frisch={frisch.has(`g:${x.vorgang_id}`)} />
            </div>
          ))}
        </div>

        <div className="scroll bu-tabelle-rahmen">
          {paare.length === 0 ? (
            <div className="leer">{t("buecher.keine_buchungen")}</div>
          ) : (
            <table className="bu-tabelle">
              <thead>
                <tr>
                  <th>{t("buecher.zeit")}</th>
                  <th>{t("buecher.art")}</th>
                  <th className="rechts">{t("buecher.betrag")}</th>
                  <th>{t("buecher.ticket")}</th>
                  <th>{t("buecher.vorgang")}</th>
                </tr>
              </thead>
              <tbody>
                {paare.map((p) => {
                  const summe = betragVon(p.original) + p.gegen.reduce((s, g) => s + betragVon(g), 0);
                  const aufgehoben = p.gegen.length > 0 && Math.abs(summe) < 0.005;
                  return [
                    <BuchungZeile key={buchungsSchluessel(p.original)} t={t} b={p.original} titel={titel}
                      frisch={frisch.has(`b:${buchungsSchluessel(p.original)}`)} verwaist={p.verwaist} />,
                    ...p.gegen.map((g, i) => (
                      <BuchungZeile key={`${buchungsSchluessel(g)}#${i}`} t={t} b={g} titel={titel} gegen
                        frisch={frisch.has(`b:${buchungsSchluessel(g)}`)}
                        hinweis={aufgehoben && i === p.gegen.length - 1 ? t("buecher.netto_null") : null} />
                    )),
                  ];
                })}
              </tbody>
            </table>
          )}
        </div>
        <p className="leise bu-beweis">{t("buecher.beweis")}</p>
      </Zustand>
    </section>
  );
}

function Zahl({ t, k, wert, frisch }) {
  return (
    <div className={`bu-zahl ${frisch ? "frisch" : ""}`}>
      <small>{t(k)}</small>
      <span className="mono">{euro(wert ?? 0)}</span>
    </div>
  );
}

function BuchungZeile({ t, b, titel, gegen, hinweis, frisch, verwaist }) {
  const betrag = betragVon(b);
  const zeit = b.zeit ? (String(b.zeit).includes("T") ? zeitpunkt(b.zeit, t.sprache) : uhrzeit(b.zeit)) : "–";
  return (
    <tr className={`${gegen ? "gegen" : ""} ${frisch ? "frisch" : ""}`}>
      <td className="mono leise nowrap">{zeit}</td>
      <td className="nowrap">
        {gegen && <span className="bu-pfeil" aria-hidden>↳</span>}
        {t.w("buchung", b.art)}
        {verwaist && <span className="leise klein"> · {t("buecher.verwaist")}</span>}
        {hinweis && <span className="bu-null">{hinweis}</span>}
      </td>
      <td className={`mono rechts nowrap ${betrag < 0 ? "negativ" : ""}`}>{euro(betrag)}</td>
      <td className="mono klein leise abschneiden bu-ticket" title={ohneCodes(b.ticket || b.ticket_id || "")}>
        {ohneCodes(ticketKurz(b.ticket || b.ticket_id, b.art))}
      </td>
      <td className="mono klein nowrap" title={ohneCodes(titel[b.vorgang_id] || "")}>{b.vorgang_id != null ? `V${b.vorgang_id}` : "–"}</td>
    </tr>
  );
}

// ------------------------------------------------------------------ Lager

function Lager({ t, zustand }) {
  const d = zustand.daten;
  const bestand = d?.bestand || [];
  const bewegungen = d?.bewegungen || [];
  const schluessel = eindeutig(bewegungen.map((m) => `m:${m.ticket || ""}|${m.art || ""}|${m.zeit || ""}|${m.teil || ""}`));
  const werte = d
    ? {
        ...Object.fromEntries(bestand.map((x) => [`t:${x.teil}`, x.menge])),
        ...Object.fromEntries(bewegungen.map((m, i) => [schluessel[i], m.menge])),
      }
    : null;
  const frisch = useFrisch(werte);

  return (
    <section className="karte bu-spalte">
      <h2 className="titel">{t("buecher.lager")}</h2>
      <Zustand t={t} zustand={zustand}>
        <div className="bu-unter">{t("buecher.bestand")}</div>
        {bestand.length === 0 ? (
          <div className="leise klein bu-luft">{t("buecher.kein_bestand")}</div>
        ) : (
          <div className="bu-kacheln">
            {bestand.map((x) => (
              <div key={x.teil} className={`bu-kachel ${frisch.has(`t:${x.teil}`) ? "frisch" : ""}`}>
                <span className="mono bu-menge">{x.menge}</span>
                <span className="abschneiden" title={ohneCodes(x.teil)}>{ohneCodes(x.teil)}</span>
              </div>
            ))}
          </div>
        )}

        <div className="bu-unter">{t("buecher.bewegungen")}</div>
        <div className="scroll bu-tabelle-rahmen">
          {bewegungen.length === 0 ? (
            <div className="leer">{t("buecher.keine_bewegungen")}</div>
          ) : (
            <table className="bu-tabelle">
              <thead>
                <tr>
                  <th>{t("buecher.zeit")}</th>
                  <th>{t("buecher.art")}</th>
                  <th>{t("buecher.teil")}</th>
                  <th className="rechts">{t("buecher.menge")}</th>
                  <th>{t("buecher.ticket")}</th>
                  <th>{t("buecher.vorgang")}</th>
                </tr>
              </thead>
              <tbody>
                {bewegungen.map((m, i) => {
                  const k = schluessel[i];
                  const n = Number(m.menge ?? 0) || 0;
                  const minus = n < 0 || (n > 0 && /entnahme|abgang|verbrauch/.test(String(m.art || "")));
                  const zahl = Math.abs(n);
                  return (
                    <tr key={k} className={frisch.has(k) ? "frisch" : ""}>
                      <td className="mono leise nowrap">{m.zeit ? (String(m.zeit).includes("T") ? zeitpunkt(m.zeit, t.sprache) : uhrzeit(m.zeit)) : "–"}</td>
                      <td className="nowrap">{t.w("bewegung", m.art)}</td>
                      <td className="abschneiden">{ohneCodes(m.teil)}</td>
                      <td className={`mono rechts nowrap ${minus ? "negativ" : ""}`}>{minus ? "−" : "+"}{zahl}</td>
                      <td className="mono klein leise abschneiden bu-ticket" title={ohneCodes(m.ticket || "")}>{ohneCodes(ticketKurz(m.ticket, m.art))}</td>
                      <td className="mono klein nowrap">{m.vorgang_id != null ? `V${m.vorgang_id}` : "–"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </Zustand>
    </section>
  );
}
