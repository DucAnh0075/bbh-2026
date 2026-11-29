import assert from "node:assert/strict";
import test from "node:test";
import { benachrichtigungenFuerVorgang } from "../src/daten/benachrichtigungen.js";

test("Abteilungs-Benachrichtigungen: Rückbau erzeugt Finanzen storniert, Handwerker abgesagt, Termin gestrichen", () => {
  const v = {
    id: 6,
    titel: "Fenster defekt",
    eroeffnet_um: "2026-11-28T10:05:00+01:00",
    tickets: [
      {
        id: "V6/handwerker/auftrag#1",
        abteilung: "handwerker",
        an: "Installateur Wagner",
        aktion: "auftrag",
        ergebnis: "Fenster reparieren",
        status: "zurueckgezogen",
        betrag_eur: 180,
        kinder: [
          {
            id: "V6/handwerker/termin#1",
            abteilung: "handwerker",
            aktion: "termin",
            ergebnis: "Kalendertermin Installateur Wagner",
            status: "zurueckgezogen",
            kinder: [],
          },
          {
            id: "V6/finanzen/obligo#1",
            abteilung: "finanzen",
            aktion: "buchung",
            ergebnis: "Obligo",
            status: "zurueckgezogen",
            kinder: [],
          },
        ],
      },
    ],
    finanzen: {
      zugesagt_eur: 0,
      gebucht_eur: 0,
      buchungen: [
        { id: "B1", zeit: "2026-11-28T10:05:00+01:00", art: "obligo", betrag_eur: 180, bezug: null, grund: "Obligo" },
        { id: "B2", zeit: "2026-11-28T10:40:00+01:00", art: "storno", betrag_eur: -180, bezug: "B1", grund: "Gegenbuchung" },
      ],
    },
  };
  const liste = benachrichtigungenFuerVorgang(v, false);
  const titel = liste.map((x) => x.titel);
  assert.ok(titel.some((x) => x.includes("Handwerker abgesagt")), `fehlt Handwerker abgesagt in ${titel}`);
  assert.ok(titel.some((x) => x.includes("Kalendertermin gestrichen")), `fehlt Termin gestrichen in ${titel}`);
  assert.ok(titel.some((x) => x.includes("Finanzen informiert")), `fehlt Finanzen informiert in ${titel}`);
  assert.ok(titel.some((x) => x.includes("Finanzen storniert")), `fehlt Finanzen storniert in ${titel}`);
});

test("Abteilungs-Benachrichtigungen: Regionaler Lager-Treffer zeigt Entnahme mit 0 € Kauf", () => {
  const v = {
    id: 5,
    titel: "Fernseher defekt",
    eroeffnet_um: "2026-11-28T10:00:00+01:00",
    lager_widget: {
      region: "Wien",
      teil: "Fernseher",
      delta: -1,
      bestand_neu: 0,
      kauf_betrag_eur: 0,
      vor_ort: true,
      bewegungen: [{ zeit: "2026-11-28T10:00:00+01:00" }],
    },
    tickets: [
      {
        id: "V5/objektbetreuung/ersatz/Fernseher#1",
        abteilung: "objektbetreuung",
        aktion: "auftrag",
        ergebnis: "Ersatz bringen",
        status: "ausgefuehrt",
        kinder: [],
      },
    ],
    finanzen: { buchungen: [] },
  };
  const liste = benachrichtigungenFuerVorgang(v, false);
  assert.ok(liste.some((x) => x.titel.includes("Lager entnommen: Fernseher (-1)")));
  assert.ok(liste.some((x) => x.titel.includes("Objektbetreuung informiert")));
});
