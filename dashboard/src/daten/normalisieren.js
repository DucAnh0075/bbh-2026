// Reine Funktionen über den Vertragsdaten (INTEGRATION.md §5, Feldformen von Session 2 in OFFEN.md).
// Keine React-Abhängigkeit, damit sie unter `node --test` laufen.

export const ENDGUELTIG = new Set(["erledigt", "zurueckgezogen"]);

/** Baum -> flache Liste [{ticket, tiefe, eltern}] in Baumreihenfolge. */
export function alleTickets(tickets, tiefe = 0, eltern = null, aus = []) {
  for (const t of tickets || []) {
    aus.push({ ticket: t, tiefe, eltern });
    alleTickets(t.kinder, tiefe + 1, t.id, aus);
  }
  return aus;
}

export function ticketFinden(vorgang, id) {
  return alleTickets(vorgang?.tickets).find((x) => x.ticket.id === id)?.ticket || null;
}

/**
 * Offene Freigaben eines Vorgangs: Einträge aus `freigaben_offen` ({ticket_id, betrag_eur, wofuer, bei, seit, grund}),
 * dazu Tickets mit Status `wartet_freigabe`, die dort fehlen.
 */
/** Hängt unter dem Ticket eine Buchung ohne Betrag? Freigeben würde sie ausführen (Finanzbuch ohne Betrag). */
export function buchungOhneBetrag(ticket) {
  return alleTickets(ticket?.kinder || []).some((x) => x.ticket.aktion === "buchung" && x.ticket.betrag_eur == null
    && !ENDGUELTIG.has(x.ticket.status));
}

export function freigabenAus(vorgang) {
  if (!vorgang) return [];
  const aus = [];
  const gesehen = new Set();
  for (const f of vorgang.freigaben_offen || []) {
    if (!f || typeof f !== "object") continue;
    const id = f.ticket_id || f.ticket || f.id;
    const t = ticketFinden(vorgang, id);
    aus.push({
      ticket_id: id,
      betrag_eur: f.betrag_eur ?? t?.betrag_eur ?? null,
      wofuer: f.wofuer || t?.ergebnis || id,
      bei: f.bei || t?.freigabe_bei || null,
      seit: f.seit || null,
      grund: f.grund || t?.grund || "",
      vorgang_id: vorgang.id,
      vorgang_titel: vorgang.titel,
      buchung_ohne_betrag: buchungOhneBetrag(t),
    });
    gesehen.add(id);
  }
  for (const { ticket: t } of alleTickets(vorgang.tickets)) {
    if (t.status === "wartet_freigabe" && !gesehen.has(t.id)) {
      aus.push({
        ticket_id: t.id, betrag_eur: t.betrag_eur ?? null, wofuer: t.ergebnis || t.id, bei: t.freigabe_bei || null,
        seit: null, grund: t.grund || "", vorgang_id: vorgang.id, vorgang_titel: vorgang.titel,
        buchung_ohne_betrag: buchungOhneBetrag(t),
      });
    }
  }
  return aus;
}

/**
 * Was hat sich zwischen zwei Ständen eines Vorgangs geändert?
 * tickets: {id: "neu" | "zurueck" | "geaendert"}; weg: true, wenn der gewählte Weg gewechselt hat.
 */
export function diffVorgang(alt, neu) {
  const tickets = {};
  if (!alt || !neu) return { tickets, weg: false, stufe: false };
  const vorher = new Map(alleTickets(alt.tickets).map((x) => [x.ticket.id, x.ticket]));
  for (const { ticket: t } of alleTickets(neu.tickets)) {
    const a = vorher.get(t.id);
    if (!a) tickets[t.id] = t.status === "zurueckgezogen" ? "zurueck" : "neu";
    else if (a.status !== "zurueckgezogen" && t.status === "zurueckgezogen") tickets[t.id] = "zurueck";
    else if (a.status !== t.status || a.ergebnis !== t.ergebnis || a.frist !== t.frist || a.rueckbau !== t.rueckbau
      || a.arbeitsstand !== t.arbeitsstand || a.betrag_eur !== t.betrag_eur) tickets[t.id] = "geaendert";
  }
  return {
    tickets,
    weg: (alt.weg?.aktuell || null) !== (neu.weg?.aktuell || null),
    stufe: (alt.stufe || 0) !== (neu.stufe || 0),
  };
}

/**
 * Hält die Reihenfolge stabil: einmal gesehene Tickets behalten ihren Platz, neue kommen hinten dazu.
 * `reihenfolge` ist eine Map id -> Index, die der Aufrufer über die Zeit behält.
 */
export function stabilSortieren(tickets, reihenfolge) {
  const liste = [...(tickets || [])];
  for (const t of liste) if (!reihenfolge.has(t.id)) reihenfolge.set(t.id, reihenfolge.size);
  liste.sort((a, b) => reihenfolge.get(a.id) - reihenfolge.get(b.id));
  return liste.map((t) => ({ ...t, kinder: stabilSortieren(t.kinder, reihenfolge) }));
}

/** Oberste Tickets nach Abteilung gruppieren, Gruppen in der Reihenfolge ihres ersten Tickets. */
export function nachAbteilung(tickets) {
  const gruppen = new Map();
  for (const t of tickets || []) {
    const a = t.abteilung || "sonstige";
    if (!gruppen.has(a)) gruppen.set(a, []);
    gruppen.get(a).push(t);
  }
  return [...gruppen.entries()].map(([abteilung, liste]) => ({
    abteilung,
    tickets: liste,
    offen: alleTickets(liste).filter((x) => !ENDGUELTIG.has(x.ticket.status)).length,
  }));
}

/** "09:40  ZURÜCK    zentrale_planung/hold#1, weil Weg wechselt" -> {zeit, art, text} */
export function zeileLesen(z, nr) {
  if (z && typeof z === "object") return { nr: z.nr ?? nr, zeit: z.zeit || "", art: z.art || "", text: z.text || "", vorgang_id: z.vorgang_id ?? null };
  const m = String(z || "").trim().match(/^(\d{1,2}:\d{2})\s+(\S+)\s+(.*)$/);
  if (!m) return { nr, zeit: "", art: "", text: String(z || ""), vorgang_id: null };
  return { nr, zeit: m[1], art: m[2], text: m[3], vorgang_id: null };
}

/** /protokoll liefert {zeilen, naechste} (Session 2); ältere Formen: Liste. */
export function protokollLesen(daten) {
  const roh = Array.isArray(daten) ? daten : daten?.zeilen || [];
  return roh.map((z, i) => zeileLesen(z, i + 1));
}

/** Art einer Protokollzeile -> Ton für die Darstellung. */
export function zeilenTon(art) {
  const a = String(art || "").toUpperCase();
  if (a.startsWith("ZURÜCK") || a.startsWith("ZURUECK") || a === "STORNO" || a === "GEGENZUG") return "zurueck";
  if (a === "NEU" || a === "WEG" || a === "GEÄNDERT" || a === "GEAENDERT" || a === "PRIO" || a === "LAGE" || a === "LAGER") return "system";
  if (a === "FREIGABE" || a === "CLUSTER") return "freigabe";
  if (a === "EINGANG" || a === "FAKT") return "eingang";
  if (a === "IGNORIERT") return "leise";
  return "";
}

/** Finanzen in eine feste Form: {je_vorgang, buchungen, summe}. */
export function finanzenLesen(daten) {
  // Ohne `id` (Echtmodus 01:00) zählt das Finanzbuch B1, B2, … in Buchungsreihenfolge; `bezug` nennt diese IDs.
  const buchungen = (daten?.buchungen || []).map((b, i) => ({ ...b, id: b.id ?? `B${i + 1}`, _i: i }));
  const je = daten?.je_vorgang || [];
  const summe = daten?.summe || {
    zugesagt_eur: je.reduce((s, x) => s + (x.zugesagt_eur || 0), 0),
    gebucht_eur: je.reduce((s, x) => s + (x.gebucht_eur || 0), 0),
  };
  return { buchungen, je_vorgang: je, summe };
}

/**
 * Gegenbuchungen neben ihr Original stellen. Eine Buchung mit `bezug` verweist auf die `id` oder das `ticket`
 * des Originals. Ergebnis: [{original, gegen: [..]}] in Zeitfolge der Originale; verwaiste Gegenbuchungen allein.
 */
export function buchungenPaaren(buchungen) {
  const liste = buchungen || [];
  const schluessel = (b) => [b.id, b.ticket].filter(Boolean);
  const originale = liste.filter((b) => !b.bezug);
  const paare = originale.map((o) => ({ original: o, gegen: [] }));
  const index = new Map();
  paare.forEach((p) => schluessel(p.original).forEach((k) => index.set(k, p)));
  const verwaist = [];
  for (const b of liste.filter((x) => x.bezug)) {
    const p = index.get(b.bezug);
    if (p) p.gegen.push(b);
    else verwaist.push({ original: b, gegen: [], verwaist: true });
  }
  return [...paare, ...verwaist];
}

/** Lager: {bestand: [{teil, menge}], bewegungen}. Nimmt {bestand: {teil: n}} oder eine Liste. */
export function lagerLesen(daten) {
  const b = daten?.bestand || {};
  const bestand = Array.isArray(b)
    ? b.map((x) => ({ teil: x.teil || x.name, menge: x.menge ?? x.bestand ?? 0 }))
    : Object.entries(b).filter(([k]) => !k.startsWith("_")).map(([teil, menge]) => ({ teil, menge }));
  return { bestand, bewegungen: daten?.bewegungen || [] };
}

/** /abteilung/{name}: flache Liste (Session 2) oder {tickets: [...]}. */
export function abteilungLesen(daten) {
  return Array.isArray(daten) ? daten : daten?.tickets || [];
}

/** /waechter: Liste oder {funde: [...]}. */
export function waechterLesen(daten) {
  return Array.isArray(daten) ? daten : daten?.funde || daten?.waechter || [];
}

/** Gastnachrichten: nach Zeit, ältere Versionen derselben Nachricht als ersetzt markiert. */
export function gastNachrichten(nachrichten) {
  const liste = [...(nachrichten || [])].sort((a, b) => String(a.zeit).localeCompare(String(b.zeit)));
  return liste.map((n, i) => ({
    ...n,
    ersetzt: liste.slice(i + 1).some((m) => m.ticket && n.ticket && m.ticket.split(".v")[0] === n.ticket.split(".v")[0]),
  }));
}

/**
 * Zahlenleiste für das Ende der Demo: was die Pipeline getan hat und was Menschen entscheiden mussten.
 * {vorgaenge, tickets, zurueckgezogen, gegenbuchungen, entscheidungen, entscheidungen_offen, automatisch}
 */
export function bilanz(vorgaenge, buchungen = []) {
  const liste = Object.values(vorgaenge || {});
  const tickets = liste.flatMap((v) => alleTickets(v.tickets).map((x) => x.ticket));
  // Eine Freigabe kann auf mehreren Tickets stehen (Nachtrag und Auftrag): nach Person und Zeit zählen.
  const freigaben = new Set(tickets.filter((t) => t.freigabe && typeof t.freigabe === "object")
    .map((t) => `${t.freigabe.von || ""}|${t.freigabe.zeit || t.id}`));
  const entschieden = freigaben.size
    + tickets.filter((t) => t.status === "zurueckgezogen" && /^abgelehnt/.test(t.grund || "")).length;
  const offen = liste.flatMap(freigabenAus).length;
  return {
    vorgaenge: liste.length,
    tickets: tickets.length,
    zurueckgezogen: tickets.filter((t) => t.status === "zurueckgezogen").length,
    gegenbuchungen: (buchungen || []).filter((b) => b.bezug).length,
    entscheidungen: entschieden,
    entscheidungen_offen: offen,
    automatisch: Math.max(0, tickets.length - entschieden - offen),
  };
}
