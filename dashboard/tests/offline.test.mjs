import test from "node:test";
import assert from "node:assert/strict";
import { offlineQuelle } from "../src/daten/offline.js";
import { alleTickets, diffVorgang, buchungenPaaren, freigabenAus } from "../src/daten/normalisieren.js";
import { ohneCodes } from "../src/format.js";

const GAST = "rsv-mini00000001";

/** Quelle bis Schritt n vorspielen. */
async function bis(n) {
  const q = offlineQuelle();
  for (let i = 0; i < n; i++) assert.equal((await q.schritt()).ok, true, `Schritt ${i + 1}`);
  return q;
}

const ticket = (v, id) => alleTickets(v.tickets).find((x) => x.ticket.id === id)?.ticket;

/** Alle Leseantworten der Quelle. */
async function alles(q) {
  const liste = await q.vorgaenge();
  const vorgaenge = await Promise.all(liste.map((v) => q.vorgang(v.id)));
  const abteilungen = await Promise.all(
    ["handwerker", "reinigung", "lager", "finanzen", "zentrale_planung", "gaestekommunikation", "gaesteservice", "lead_gaesteservice"].map((a) => q.abteilung(a)),
  );
  return {
    status: await q.status(), liste, vorgaenge, abteilungen, gast: await q.gast(GAST), finanzen: await q.finanzen(),
    lager: await q.lager(), waechter: await q.waechter(), protokoll: await q.protokoll(0), info: q.schritteInfo(),
  };
}

test("Form der Quelle wie apiQuelle", async () => {
  const q = offlineQuelle();
  assert.equal(q.art, "offline");
  for (const m of ["status", "vorgaenge", "vorgang", "abteilung", "gast", "finanzen", "lager", "waechter", "protokoll",
    "signal", "ticket", "fakt", "uhr", "zuruecksetzen", "schritt", "abonnieren"]) {
    assert.equal(typeof q[m], "function", m);
  }
  const st = await q.status();
  assert.equal(st.modus, "offline");
  assert.equal(st.jetzt, "2026-12-03T08:55:00+01:00");
  assert.deepEqual(await q.vorgaenge(), []);
  const w = await q.waechter();
  assert.equal(w.length, 1);
  assert.equal(w[0].art, "schloss_akku");
  const info = q.schritteInfo();
  assert.equal(info.name, "Dusche in drei Akten");
  assert.equal(info.schritt, 0);
  assert.equal(info.gesamt, 10);
  assert.ok(info.naechster);
  await assert.rejects(q.vorgang(1), (e) => e.status === 404);
});

test("alle Schritte laufen durch, Ticket-IDs bleiben stabil", async () => {
  const q = offlineQuelle();
  let ids = new Set();
  for (let i = 1; i <= 10; i++) {
    const r = await q.schritt();
    assert.equal(r.ok, true);
    assert.equal(r.schritt, i);
    assert.equal(r.gesamt, 10);
    assert.ok(r.zeilen.length > 0, `Schritt ${i} schreibt Protokoll`);
    const jetzt = new Set();
    for (const { id } of await q.vorgaenge()) for (const { ticket: t } of alleTickets((await q.vorgang(id)).tickets)) jetzt.add(t.id);
    for (const id of ids) assert.ok(jetzt.has(id), `Ticket ${id} verschwindet nicht in Schritt ${i}`);
    ids = jetzt;
  }
  assert.equal((await q.schritt()).ok, false);
  assert.equal(q.schritteInfo().naechster, null);
  const v1 = await q.vorgang(1);
  assert.equal(v1.stufe, 5);
  assert.equal(v1.status, "offen", "Kulanz noch nicht entschieden");
  assert.equal((await q.status()).jetzt, "2026-12-03T12:30:00+01:00");
});

test("Schritt 3: Weg wechselt, Hold zurück", async () => {
  const q = await bis(3);
  const v = await q.vorgang(1);
  assert.equal(v.weg.aktuell, "reparatur_jetzt");
  assert.equal(v.weg.vorher, "umzug");
  assert.equal(v.dringlichkeit.reparatur, "dringend");
  const hold = ticket(v, "V1/zentrale_planung/hold#1");
  assert.equal(hold.status, "zurueckgezogen");
  assert.equal(hold.rueckbau, "fertig");
  assert.ok(hold.grund);
  assert.equal(ticket(v, "V1/reinigung/bezugscheck#1").status, "zurueckgezogen");
  assert.equal(ticket(v, "V1/zentrale_planung/umbuchung#1").status, "zurueckgezogen");
  assert.equal(ticket(v, "V1/handwerker/auftrag#1").geaendert, true);
  assert.equal(v.kostenkarte, undefined);
  assert.equal(v.weg.kostenkarte.find((k) => k.gewaehlt).weg, "reparatur_jetzt");
  const v2 = await q.vorgang(2);
  assert.equal(v2.titel, "Schaden im Bezugscheck");
  assert.equal(v2.wohnung.name, "Musterhof 2");
  const p = await q.protokoll(0);
  assert.ok(p.zeilen.some((z) => z.zeit === "09:40" && z.art === "ZURÜCK" && z.text === "zentrale_planung/hold#1, weil Weg wechselt"));
  // Gast sieht v1 und v2 derselben Nachricht
  const g = await q.gast(GAST);
  assert.deepEqual(g.nachrichten.map((n) => n.version), [1, 2]);
  assert.equal(g.nachrichten[1].ticket.split(".v")[0], g.nachrichten[0].ticket.split(".v")[0]);
});

test("diffVorgang meldet zwischen Schritt 2 und 3 hold#1 als zurück", async () => {
  const q = await bis(2);
  const alt = await q.vorgang(1);
  await q.schritt();
  const neu = await q.vorgang(1);
  const d = diffVorgang(alt, neu);
  assert.equal(d.tickets["V1/zentrale_planung/hold#1"], "zurueck");
  assert.equal(d.tickets["V1/reinigung/bezugscheck#1"], "zurueck");
  assert.equal(d.tickets["V1/handwerker/auftrag#1"], "geaendert");
  assert.equal(d.tickets["V1/gaestekommunikation/gast_info/rsv-mini00000001#1.v2"], "neu");
  assert.equal(d.weg, true);
  assert.equal(alt.weg.aktuell, "umzug", "alter Stand bleibt unverändert");
});

test("Schritt 7: jede Gegenbuchung hat genau ein Original, zusammen null", async () => {
  const q = await bis(7);
  const f = await q.finanzen();
  const gegen = f.buchungen.filter((b) => b.bezug);
  assert.ok(gegen.length >= 1);
  for (const g of gegen) {
    const originale = f.buchungen.filter((b) => !b.bezug && (b.ticket === g.bezug || (b.id && b.id === g.bezug)));
    assert.equal(originale.length, 1, `Original zu ${g.ticket}`);
    assert.equal(originale[0].betrag_eur + g.betrag_eur, 0);
  }
  const paare = buchungenPaaren(f.buchungen);
  assert.ok(paare.every((p) => !p.verwaist));
  assert.deepEqual(f.summe, { zugesagt_eur: 180, gebucht_eur: 95 }); // Spec §7: ein Lagerteil
  const v = await q.vorgang(1);
  assert.equal(ticket(v, "V1/handwerker/rueckgabe#1").status, "erledigt");
  assert.equal(ticket(v, "V1/handwerker/auftrag#1/teilkauf").rueckbau, "fertig");
  assert.equal(ticket(v, "V1/handwerker/auftrag#1/teilkauf/ausgabe").rueckbau, "fertig");
});

test("Schritt 6 entspricht vorgang.json: Teilkauf zurück, Rückgabe und Entnahme neu", async () => {
  const q = await bis(6);
  const v = await q.vorgang(1);
  const kauf = ticket(v, "V1/handwerker/auftrag#1/teilkauf");
  assert.equal(kauf.status, "zurueckgezogen");
  assert.equal(kauf.rueckbau, "laeuft");
  assert.equal(ticket(v, "V1/handwerker/auftrag#1/teilkauf/ausgabe").rueckbau, "wartet_auf_rueckgabe");
  assert.equal(ticket(v, "V1/handwerker/rueckgabe#1").status, "ausgefuehrt");
  assert.equal(ticket(v, "V1/handwerker/auftrag#1").ergebnis, "Dusche reparieren, Teil aus dem Lager");
  assert.equal(ticket(v, "V1/lager/anfrage#1").grund, "keine Antwort in 20 Min.");
  const tb = v.tagebuch.find((e) => e.fakt === "teil_im_lager");
  assert.equal(tb.zeit, "2026-12-03T11:20:00+01:00");
  assert.ok(tb.gilt_ab.startsWith("2026-12-02"), "gilt seit gestern");
  const l = await q.lager();
  assert.equal(l.bestand.Mischbatterie, 1);
  assert.deepEqual(l.bewegungen.map((b) => [b.art, b.teil, b.menge, b.ticket]), [["entnahme", "Mischbatterie", 1, "V1/lager/entnahme#1"]]);
});

test("Lager am Ende: Mischbatterie 1", async () => {
  const q = await bis(10);
  assert.equal((await q.lager()).bestand.Mischbatterie, 1);
});

test("Freigeben der Kulanz: Eintrag weg, Erstattung an den Gast, Vorgang erledigt", async () => {
  const q = await bis(10);
  let v = await q.vorgang(1);
  assert.equal(v.freigaben_offen.length, 1);
  assert.equal(freigabenAus(v)[0].ticket_id, "V1/gaesteservice/kulanz#1");
  assert.equal((await q.abteilung("lead_gaesteservice")).length, 1);
  const r = await q.ticket("freigeben", { id: "V1/gaesteservice/kulanz#1", absender: "Leitstand" });
  assert.equal(r.ok, true);
  v = await q.vorgang(1);
  assert.deepEqual(v.freigaben_offen, []);
  assert.equal(ticket(v, "V1/gaesteservice/kulanz#1").status, "ausgefuehrt");
  assert.equal(ticket(v, "V1/gaesteservice/kulanz#1").freigabe.von, "Leitstand");
  const f = await q.finanzen();
  assert.ok(f.buchungen.some((b) => b.art === "erstattung" && b.betrag_eur === 40 && !b.bezug));
  assert.equal(v.status, "erledigt");
  assert.equal((await q.vorgaenge()).find((x) => x.id === 1).freigaben_offen.length, 0);
  await assert.rejects(q.ticket("freigeben", { id: "V1/gaesteservice/kulanz#1" }), (e) => e.status === 400);
});

test("Ablehnen zieht zurück, mit Grund", async () => {
  const q = await bis(8);
  await q.ticket("ablehnen", { id: "V1/gaesteservice/kulanz#1", text: "nicht nötig", absender: "Lead" });
  const v = await q.vorgang(1);
  const t = ticket(v, "V1/gaesteservice/kulanz#1");
  assert.equal(t.status, "zurueckgezogen");
  assert.equal(t.grund, "abgelehnt: nicht nötig");
  assert.deepEqual(v.freigaben_offen, []);
  await q.schritt();
  await q.schritt();
  assert.equal((await q.vorgang(1)).status, "erledigt", "nichts mehr offen nach Gast-Bestätigung");
});

test("Klicks: erledigt, Fakt, Signal, Uhr, Zurücksetzen", async () => {
  const q = await bis(4);
  await assert.rejects(q.ticket("erledigt", { id: "V1/zentrale_planung/hold#1" }), (e) => e.status === 400);
  await assert.rejects(q.ticket("erledigt", { id: "V9/x#1" }), (e) => e.status === 404);
  const r = await q.ticket("erledigt", { id: "V1/lager/anfrage#1", absender: "Lager" });
  assert.equal(r.ticket.status, "erledigt");
  assert.equal(r.zeilen[0].art, "ERLEDIGT");
  await q.fakt({ vorgang_id: 1, fakt: "teil_im_lager", wert: "ja", rolle: "lager", absender: "Lager" });
  assert.equal((await q.vorgang(1)).tagebuch.at(-1).fakt, "teil_im_lager");
  await assert.rejects(q.fakt({ vorgang_id: 1 }), (e) => e.status === 400);
  const s = await q.signal({ quelle: "chat", absender: "Gast M1", rolle: "gast", text: "Wann kommt jemand?", reservierung_id: GAST });
  assert.equal(s.zeilen[0].art, "EINGANG");
  assert.equal(s.zeilen[0].vorgang_id, 1);
  assert.equal((await q.protokoll(0)).zeilen.at(-1).text, "Gast M1: Wann kommt jemand?");
  const u = await q.uhr({ plus_minuten: 30 });
  assert.equal(u.jetzt, "2026-12-03T10:50:00+01:00");
  await q.uhr({ auf: "2026-12-03T11:00:00+01:00" });
  assert.equal((await q.status()).jetzt, "2026-12-03T11:00:00+01:00");
  await q.zuruecksetzen();
  assert.equal(q.schritteInfo().schritt, 0);
  assert.deepEqual(await q.vorgaenge(), []);
  assert.equal((await q.lager()).bestand.Mischbatterie, 2);
});

test("abonnieren meldet Änderungen, Abmelden stoppt", async () => {
  const q = offlineQuelle();
  const ereignisse = [];
  const ab = q.abonnieren((e) => ereignisse.push(e));
  await q.schritt();
  await new Promise((r) => setTimeout(r, 5));
  assert.ok(ereignisse.some((e) => e.art === "vorgang" && e.vorgang_id === 1));
  assert.ok(ereignisse.some((e) => e.art === "protokoll"));
  ab();
  const n = ereignisse.length;
  await q.schritt();
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(ereignisse.length, n);
});

test("tiefe Kopien: Antworten sind nie dasselbe Objekt", async () => {
  const q = await bis(1);
  const a = await q.vorgang(1);
  const b = await q.vorgang(1);
  assert.notEqual(a, b);
  assert.notEqual(a.tickets, b.tickets);
  a.tickets[0].status = "kaputt";
  a.finanzen.buchungen.length = 0;
  const c = await q.vorgang(1);
  assert.notEqual(c.tickets[0].status, "kaputt");
  assert.equal(c.finanzen.buchungen.length, 1);
});

test("keine frei stehenden Ziffernfolgen ab 4 Stellen (außer Jahren und IDs)", async () => {
  const funde = [];
  const pruefen = (x, pfad) => {
    if (typeof x === "string") {
      if (ohneCodes(x) !== x) funde.push(`${pfad}: ${x}`);
    } else if (typeof x === "number") {
      if (Number.isInteger(x) && Math.abs(x) >= 1000 && !/^20[2-3]\d$/.test(String(x))) funde.push(`${pfad}: ${x}`);
    } else if (Array.isArray(x)) x.forEach((y, i) => pruefen(y, `${pfad}[${i}]`));
    else if (x && typeof x === "object") for (const [k, y] of Object.entries(x)) pruefen(y, `${pfad}.${k}`);
  };
  const q = offlineQuelle();
  pruefen(await alles(q), "s0");
  for (let i = 1; i <= 10; i++) {
    pruefen(await q.schritt(), `schritt${i}`);
    pruefen(await alles(q), `s${i}`);
  }
  pruefen(await q.ticket("freigeben", { id: "V1/gaesteservice/kulanz#1", absender: "Leitstand" }), "freigeben");
  pruefen(await alles(q), "ende");
  assert.deepEqual(funde, []);
});
