// Leitet aus den echten Pipeline-Vorgängen, Tickets, Finanzbuchungen und Lagerbewegungen
// klare, menschenlesbare Abteilungs-Benachrichtigungen ab („Finanzen informiert“,
// „Finanzen storniert“, „Lager entnommen“, „Handwerker abgesagt“ usw.).
import { alleTickets } from "./normalisieren.js";
import { euro, lesbar, uhrzeit } from "../format.js";

function abteilungName(abt, en) {
  const de = {
    finanzen: "Finanzen",
    lager: "Lager",
    handwerker: "Handwerker",
    objektbetreuung: "Objektbetreuung",
    reinigung: "Reinigung",
    zentrale_planung: "Zentrale Planung",
    gaestekommunikation: "Gästekommunikation",
    gaesteservice: "Gästeservice",
    hausverwaltung: "Hausverwaltung",
    lead_objektbetreuung: "Lead Objektbetreuung",
    lead_gaesteservice: "Lead Gästeservice",
  };
  const enMap = {
    finanzen: "Finance",
    lager: "Warehouse",
    handwerker: "Technician",
    objektbetreuung: "Property Care",
    reinigung: "Cleaning",
    zentrale_planung: "Central Ops",
    gaestekommunikation: "Guest Comms",
    gaesteservice: "Guest Service",
    hausverwaltung: "Building Mgmt",
    lead_objektbetreuung: "Lead Property Care",
    lead_gaesteservice: "Lead Guest Service",
  };
  const k = String(abt || "").toLowerCase();
  return (en ? enMap[k] : de[k]) || lesbar(k);
}

/**
 * Erzeugt chronologische Abteilungs-Benachrichtigungen für einen einzelnen Vorgang.
 * Jede Benachrichtigung hat: { id, zeit, abteilung, abteilung_key, titel, detail, ton, vorgang_id, vorgang_titel }
 */
export function benachrichtigungenFuerVorgang(v, en = false) {
  if (!v) return [];
  const aus = [];
  const gesehen = new Set();
  const rein = (item) => {
    if (gesehen.has(item.id)) return;
    gesehen.add(item.id);
    aus.push(item);
  };

  const zeitFallback = uhrzeit(v.eroeffnet_um) || "";
  const tickets = alleTickets(v.tickets || []).map((x) => x.ticket);

  // 1. Haus-Cluster-Warnung (bevor Gebäude-Ticket entsteht)
  if (v.haus_lage?.status === "orange") {
    rein({
      id: `cluster-${v.id}`,
      zeit: zeitFallback,
      abteilung_key: "objektbetreuung",
      abteilung: en ? "Building Cluster" : "Haus-Cluster",
      titel: en ? "Cluster warning: 2 reports in same building" : "Cluster-Warnung: 2 Meldungen im selben Haus",
      detail: lesbar(v.haus_lage.hinweis),
      ton: "approval",
      vorgang_id: v.id,
      vorgang_titel: v.titel,
    });
  }

  // 2. Lager-Entnahme (0 € Kauf)
  if (v.lager_widget) {
    const lw = v.lager_widget;
    const bewZeit = lw.bewegungen?.[0]?.zeit ? uhrzeit(lw.bewegungen[0].zeit) : zeitFallback;
    rein({
      id: `lager-${v.id}-${lw.teil}`,
      zeit: bewZeit,
      abteilung_key: "lager",
      abteilung: `${abteilungName("lager", en)}${lw.region ? ` ${lw.region}` : ""}`,
      titel: en ? `Warehouse stock withdrawn (${lw.teil} ${lw.delta})` : `Lager entnommen: ${lw.teil} (${lw.delta})`,
      detail: en
        ? `0 € purchase · remaining stock: ${lw.bestand_neu}`
        : `Kein Kauf (0 €) · Restbestand: ${lw.bestand_neu}`,
      ton: "done",
      vorgang_id: v.id,
      vorgang_titel: v.titel,
    });
  }

  // 3. Tickets nach Abteilung in klare Ereignisse übersetzen
  for (const t of tickets) {
    const abtKey = t.abteilung || "objektbetreuung";
    const abt = abteilungName(abtKey, en);
    const zurueck = t.status === "zurueckgezogen";
    const fertig = t.status === "erledigt";
    const wartet = t.status === "wartet_freigabe";
    const tZeit = uhrzeit(t.gesendet_um) || zeitFallback;

    // Buchungen separat sauber aus v.finanzen ableiten (inkl. Gegenbuchung)
    if (t.aktion === "buchung") continue;
    // Lagerentnahme bereits oben über lager_widget abgedeckt
    if (t.aktion === "lagerentnahme" && v.lager_widget) continue;

    let titel = "";
    let detail = lesbar(t.an && t.an !== t.abteilung ? `${t.an} · ${t.ergebnis}` : t.ergebnis);
    let ton = zurueck ? "cancelled" : wartet ? "approval" : fertig ? "done" : "new";

    if (t.id.includes("/hausverwaltung#")) {
      titel = en ? "Building management notified" : "Hausverwaltung informiert";
      detail = en ? "1 building order instead of separate unit jobs" : "1 Auftrag fürs Haus statt Einzelaufträgen";
    } else if (t.id.includes("/proaktiv_")) {
      titel = en ? "Guest proactively messaged" : "Gast proaktiv angeschrieben";
      detail = lesbar(t.text || t.ergebnis);
      ton = "done";
    } else if (t.aktion === "termin") {
      titel = zurueck
        ? (en ? "Calendar slot cancelled" : "Kalendertermin gestrichen")
        : (en ? "Calendar slot booked" : "Kalendertermin eingetragen");
      detail = zurueck ? (en ? "Guest reported resolved" : "Rückbau · Gast meldet behoben") : lesbar(t.ergebnis);
    } else if (t.aktion === "auftrag" && abtKey === "handwerker") {
      titel = zurueck
        ? (en ? "Technician cancelled" : "Handwerker abgesagt")
        : wartet
          ? (en ? "Technician awaiting approval" : "Handwerker wartet auf Freigabe")
          : (en ? "Technician dispatched" : "Handwerker beauftragt");
      detail = lesbar(t.an && t.an !== "handwerker" ? t.an : t.ergebnis);
      if (t.betrag_eur != null && !zurueck) detail += ` · ${euro(t.betrag_eur)}`;
    } else if (t.aktion === "auftrag" && t.id.includes("/ersatz/")) {
      titel = en ? "Property Care notified (bring spare)" : "Objektbetreuung informiert (Ersatz bringen)";
      detail = en ? "On-site delivery from regional warehouse" : "Vor-Ort-Lieferung aus regionalem Lager";
      ton = "done";
    } else if (t.aktion === "hold") {
      titel = zurueck
        ? (en ? "Hold released" : "Hold aufgehoben")
        : fertig
          ? (en ? "Hold converted to booking" : "Hold in Buchung überführt")
          : (en ? "Central Ops: apartment Hold placed" : "Zentrale Planung: Hold gesetzt");
    } else if (t.aktion === "angebot") {
      titel = en ? "Relocation offer sent to guest" : "Umzugsangebot an Gast gesendet";
    } else if (t.aktion === "umbuchung") {
      titel = fertig
        ? (en ? "Central Ops: booking moved" : "Zentrale Planung: Umbuchung erledigt")
        : (en ? "Central Ops: rebooking queued" : "Zentrale Planung: Umbuchung vorbereitet");
    } else if (t.aktion === "code_umziehen") {
      titel = fertig
        ? (en ? "Access codes activated for new flat" : "Zugangscodes für neue Wohnung aktiviert")
        : (en ? "Access codes queued" : "Zugangscodes vorbereitet");
    } else if (t.aktion === "verkuerzen") {
      titel = en ? "Central Ops: stay shortened (guest leaves early)" : "Zentrale Planung: Aufenthalt verkürzt (Gast reist ab)";
    } else if (t.aktion === "erstattung") {
      const betrag = t.betrag_eur != null ? ` (${euro(t.betrag_eur)})` : "";
      titel = wartet
        ? (en ? `Guest Service: refund awaiting approval${betrag}` : `Gästeservice: Erstattung wartet auf Freigabe${betrag}`)
        : (en ? `Guest Service: unused nights refunded${betrag}` : `Gästeservice: Restnächte erstattet${betrag}`);
    } else if (t.aktion === "sperre") {
      titel = en ? "Apartment blocked until repaired" : "Wohnung gesperrt bis zur Reparatur";
    } else if (t.id.includes("/abreise_vorziehen")) {
      titel = en ? "Cleaning: departure cleaning moved up" : "Reinigung: Abreise-Reinigung vorgezogen";
    } else if (abtKey === "reinigung") {
      titel = fertig
        ? (en ? "Cleaning confirmed ready" : "Reinigung bestätigt (Bezugscheck OK)")
        : zurueck
          ? (en ? "Cleaning cancelled" : "Reinigung abgesagt")
          : (en ? "Cleaning dispatched" : "Reinigung informiert");
    } else if (t.aktion === "nachricht") {
      titel = en ? "Guest informed" : "Gast informiert";
      detail = lesbar(t.text || t.ergebnis);
    } else {
      titel = zurueck
        ? `${abt} ${en ? "cancelled" : "storniert"}`
        : wartet
          ? `${abt}: ${en ? "approval required" : "Freigabe nötig"}`
          : `${abt} ${en ? "notified" : "informiert"}`;
    }

    rein({
      id: `tk-${t.id}`,
      zeit: tZeit,
      abteilung_key: abtKey,
      abteilung: abt,
      titel,
      detail,
      ton,
      vorgang_id: v.id,
      vorgang_titel: v.titel,
    });
  }

  // 4. Finanzbuchungen (Obligo vorgemerkt + Gegenbuchung / Storno!)
  const buchungen = v.finanzen?.buchungen || [];
  for (const b of buchungen) {
    const istGegen = Boolean(b.bezug) || Number(b.betrag_eur) < 0;
    const bZeit = uhrzeit(b.zeit) || zeitFallback;
    rein({
      id: `fin-${v.id}-${b.id || b.ticket}-${istGegen ? "gegen" : "orig"}`,
      zeit: bZeit,
      abteilung_key: "finanzen",
      abteilung: abteilungName("finanzen", en),
      titel: istGegen
        ? (en ? `Finance reversed (${euro(b.betrag_eur)})` : `Finanzen storniert (${euro(b.betrag_eur)})`)
        : (en ? `Finance notified (${euro(b.betrag_eur)} reserved)` : `Finanzen informiert (${euro(b.betrag_eur)} vorgemerkt)`),
      detail: istGegen
        ? (en ? `Counter-booking to ${b.bezug || "original"} · Net 0 €` : `Gegenbuchung zu ${b.bezug || "Original"} · Saldo 0 €`)
        : lesbar(b.grund || b.art),
      ton: istGegen ? "cancelled" : "info",
      vorgang_id: v.id,
      vorgang_titel: v.titel,
    });
  }

  return aus;
}

/**
 * Aggregiert alle aktuellen Abteilungs-Benachrichtigungen über die aktiven Fälle
 * (neueste zuerst, begrenzt für eine ruhige, spam-freie Oberfläche).
 */
export function alleBenachrichtigungen(vorgaengeMap, { fokusVid = null, en = false, limit = 24 } = {}) {
  const liste = Object.values(vorgaengeMap || {}).filter(
    (v) => v && v.fallart !== "hinweis" && v.fallart !== "wissenskonflikt",
  );
  // Neueste Vorgänge zuerst, aktueller Fokus-Vorgang ganz oben
  liste.sort((a, b) => {
    if (fokusVid != null) {
      if (a.id === fokusVid) return -1;
      if (b.id === fokusVid) return 1;
    }
    return b.id - a.id;
  });

  const gesamt = [];
  for (const v of liste) {
    const eintraege = benachrichtigungenFuerVorgang(v, en).reverse();
    for (const e of eintraege) {
      gesamt.push(e);
      if (gesamt.length >= limit) return gesamt;
    }
  }
  return gesamt;
}
