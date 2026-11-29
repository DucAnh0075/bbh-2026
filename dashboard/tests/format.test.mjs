import test from "node:test";
import assert from "node:assert/strict";
import { ohneCodes, uhrzeit, zeitpunkt, euro, dauer, lesbar } from "../src/format.js";

test("keine Codes auf dem Bildschirm", () => {
  assert.equal(ohneCodes("Code ist 4711, Tür 12345678"), "Code ist ••••, Tür ••••");
  assert.equal(ohneCodes("Ersatzcode [geheim:box-2] im Versand"), "Ersatzcode •••• im Versand");
  assert.equal(ohneCodes("Platzhalter {geheim:tuer}"), "Platzhalter ••••");
  assert.equal(ohneCodes("am 2026-12-03 um 10:00, V1/handwerker/auftrag#1"), "am 2026-12-03 um 10:00, V1/handwerker/auftrag#1");
  assert.equal(ohneCodes("Dezember 2026, 180 €"), "Dezember 2026, 180 €");
  assert.equal(ohneCodes(null), "");
});

test("Zeiten und Beträge", () => {
  assert.equal(uhrzeit("2026-12-03T10:05:00+01:00"), "10:05");
  assert.equal(zeitpunkt("2026-12-03T10:05:00+01:00"), "Do 03.12. 10:05");
  assert.equal(euro(-95), "−95 €");
  assert.equal(euro(null), "");
  assert.equal(dauer("2026-12-03T09:00:00+01:00", "2026-12-03T11:10:00+01:00"), "2 Std. 10 Min.");
  assert.equal(dauer("2026-12-01T09:00:00+01:00", "2026-12-03T11:10:00+01:00"), "2 T. 2 Std.");
});

test("lesbar: snake_case weg, IDs und Fakten bleiben", () => {
  assert.equal(lesbar("dusche_defekt in Haus 3 beheben und `defekt=nein` melden"), "dusche defekt in Haus 3 beheben und defekt=nein melden");
  assert.equal(lesbar("Gast informieren: umzug_abgesagt"), "Gast informieren: umzug abgesagt");
  assert.equal(lesbar("V1/zentrale_planung/hold#1: Hold aufgehoben"), "V1/zentrale_planung/hold#1: Hold aufgehoben");
});
