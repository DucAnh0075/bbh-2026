import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { diffVorgang, freigabenAus, buchungenPaaren, stabilSortieren, nachAbteilung, protokollLesen, lagerLesen } from "../src/daten/normalisieren.js";

const lies = (n) => JSON.parse(readFileSync(new URL(`../../backend/docs/api-beispiel/${n}`, import.meta.url), "utf8"));
const v1 = lies("vorgang.json");
const v2 = lies("vorgang-freigabe.json");

test("Diff erkennt neu, zurückgezogen, geändert und Wegwechsel", () => {
  const alt = structuredClone(v1);
  alt.tickets = alt.tickets.filter((t) => t.id !== "V1/lager/entnahme#1");
  alt.tickets.find((t) => t.id === "V1/zentrale_planung/hold#1").status = "ausgefuehrt";
  alt.tickets[0].frist = "2026-12-03T15:00:00+01:00";
  alt.weg = { ...alt.weg, aktuell: "umzug" };
  const d = diffVorgang(alt, v1);
  assert.equal(d.tickets["V1/lager/entnahme#1"], "neu");
  assert.equal(d.tickets["V1/zentrale_planung/hold#1"], "zurueck");
  assert.equal(d.tickets["V1/handwerker/auftrag#1"], "geaendert");
  assert.equal(d.weg, true);
  assert.deepEqual(diffVorgang(v1, structuredClone(v1)).tickets, {});
});

test("Freigaben aus freigaben_offen und wartenden Tickets", () => {
  const f = freigabenAus(v2);
  assert.equal(f.length, 1);
  assert.equal(f[0].betrag_eur, 570);
  assert.equal(f[0].bei, "lead_objektbetreuung");
  assert.equal(freigabenAus(v1).length, 0);
  const ohneListe = { ...v2, freigaben_offen: [] };
  assert.equal(freigabenAus(ohneListe)[0].ticket_id, "V2/handwerker/auftrag#1");
});

test("Gegenbuchung steht neben ihrem Original", () => {
  const p = buchungenPaaren([
    { id: "b1", art: "ausgabe", betrag_eur: 95, ticket: "T/ausgabe" },
    { id: "b2", art: "obligo", betrag_eur: 180, ticket: "T/obligo" },
    { id: "b3", art: "gutschrift", betrag_eur: -95, ticket: "T/gutschrift", bezug: "T/ausgabe" },
    { id: "b4", art: "storno", betrag_eur: -10, bezug: "gibt-es-nicht" },
  ]);
  assert.equal(p[0].gegen[0].id, "b3");
  assert.equal(p[1].gegen.length, 0);
  assert.equal(p[2].verwaist, true);
});

test("Reihenfolge bleibt stabil, Gruppen nach Abteilung", () => {
  const r = new Map();
  const a = stabilSortieren(v1.tickets, r);
  const umgedreht = stabilSortieren([...v1.tickets].reverse(), r);
  assert.deepEqual(umgedreht.map((t) => t.id), a.map((t) => t.id));
  const g = nachAbteilung(a);
  assert.deepEqual(g.map((x) => x.abteilung), ["handwerker", "lager", "zentrale_planung", "gaestekommunikation"]);
});

test("Protokoll und Lager lesen beide Formen", () => {
  assert.equal(protokollLesen(v1.protokoll)[2].art, "WEG");
  assert.equal(protokollLesen({ zeilen: [{ nr: 7, zeit: "09:00", art: "NEU", text: "x" }] })[0].nr, 7);
  assert.deepEqual(lagerLesen({ bestand: { Mischbatterie: 1, _hinweis: "x" } }).bestand, [{ teil: "Mischbatterie", menge: 1 }]);
});

import { bilanz } from "../src/daten/normalisieren.js";
test("Bilanz zählt Tickets, Rückzüge, Gegenbuchungen, Entscheidungen", () => {
  const b = bilanz({ 1: v1, 2: v2 }, [{ bezug: null }, { bezug: "x" }]);
  assert.equal(b.vorgaenge, 2);
  assert.equal(b.tickets, 12);
  assert.equal(b.zurueckgezogen, 2);
  assert.equal(b.gegenbuchungen, 1);
  assert.equal(b.entscheidungen_offen, 1);
  assert.equal(b.automatisch, 11);
});

import { finanzenLesen } from "../src/daten/normalisieren.js";
test("Buchungen ohne id: B1, B2, … und Gegenbuchung findet ihr Original", () => {
  const f = finanzenLesen({ buchungen: [
    { art: "obligo", betrag_eur: 180, ticket: "V1/finanzen/obligo#1", bezug: null },
    { art: "ausgabe", betrag_eur: 95, ticket: "V1/finanzen/ausgabe#1", bezug: null },
    { art: "gutschrift", betrag_eur: -95, ticket: "V1/finanzen/gutschrift#1", bezug: "B2" },
  ] });
  const p = buchungenPaaren(f.buchungen);
  assert.equal(p[1].gegen[0].art, "gutschrift");
  assert.equal(p.length, 2);
});

test("Freigabe mit Buchung ohne Betrag wird erkannt", () => {
  const v = { id: 9, titel: "x", freigaben_offen: [{ ticket_id: "V9/handwerker/teilkauf#1", betrag_eur: null }],
    tickets: [{ id: "V9/handwerker/teilkauf#1", aktion: "teilkauf", status: "wartet_freigabe", betrag_eur: null,
      kinder: [{ id: "V9/finanzen/ausgabe#1", aktion: "buchung", status: "offen", betrag_eur: null, kinder: [] }] }] };
  assert.equal(freigabenAus(v)[0].buchung_ohne_betrag, true);
  assert.equal(freigabenAus(v2)[0].buchung_ohne_betrag, false);
});
