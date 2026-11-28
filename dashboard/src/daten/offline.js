// Offline-Demo ohne Server: spielt „Dusche in drei Akten" (Spec §8, Kette §7) Schritt für Schritt ab.
// Gleiche Form wie apiQuelle() in api.js und wie der Beispielmodus des Servers (voice-agent/app/bruecke_beispiel.py,
// bruecke_json.py). Nur erfundene Miniwelt: Musterhof 1/2/3, Gast M1, Installateur Muster. Nichts aus dem Datenpaket.
//
// Jeder Schritt ändert den Stand so, wie es das Backend täte: neue Tickets, geänderte Tickets (`geaendert: true`),
// zurückgezogene Tickets mit Grund und Rückbau, Wegwechsel, Buchungen mit Gegenbuchung. Ticket-IDs bleiben über alle
// Schritte gleich. Jede Antwort ist eine tiefe Kopie, damit die Oberfläche alte und neue Stände vergleichen kann.

import { ApiFehler } from "./api.js";

const NAME = "Dusche in drei Akten";
const TAG = "2026-12-03";
const T = (hhmm, tag = TAG) => `${tag}T${hhmm}:00+01:00`;
const START_ZEIT = T("08:55");

/** Erfundene Lager-Bestände (wie backend/beispieldaten/lager.json). */
const LAGER_START = { Mischbatterie: 2, Fernseher: 1, Heizlüfter: 3 };

/** Ein Wächter-Fund (wie in bruecke_beispiel.py): Schloss-Akku Lindenweg 11. */
const WAECHTER = [{
  art: "schloss_akku",
  wohnung: { id: "unt-mini00000005", name: "Lindenweg 11", haus: "8002.8103.8203" },
  erkannt_um: T("08:30"),
  unentdeckt_seit: T("22:10", "2026-12-02"),
  vorgang_id: null,
  text: "Akku des Wohnungsschlosses bei 9 %",
}];

const OFFEN = new Set(["offen", "wartet_freigabe", "wartet_beruhigung", "ausgefuehrt", "blockiert"]);

const WOHNUNG = {
  m1: { id: "unt-mini00000001", name: "Musterhof 1", haus: "8001.8101.8201" },
  m2: { id: "unt-mini00000002", name: "Musterhof 2", haus: "8001.8101.8202" },
};
const GAST_M1 = { reservierung_id: "rsv-mini00000001", name: "Gast M1", sprache: "it" };
const HANDWERKER = "Installateur Muster";
const NACHRICHT = "V1/gaestekommunikation/gast_info/rsv-mini00000001#1"; // Stamm, Version hängt als .vN dran

const kopie = (x) => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)));

function fehler(text, status = 400) {
  return new ApiFehler(text, status);
}

/** Ticket in der Form von vorgang.json. */
function ticket(id, abteilung, an, aktion, ergebnis, extra = {}) {
  return {
    id, abteilung, an, aktion, ergebnis, frist: null, status: "offen", arbeitsstand: "", rueckbau: null, grund: "",
    betrag_eur: null, freigabe: null, geaendert: false, kinder: [], ...extra,
  };
}

function* alle(tickets) {
  for (const t of tickets || []) {
    yield t;
    yield* alle(t.kinder);
  }
}

const schluessel = (id) => (String(id).includes("/") ? String(id).split("/").slice(1).join("/") : String(id));
const hhmm = (iso) => String(iso).match(/T(\d{2}:\d{2})/)?.[1] || "00:00";

function kostenkarte(gewaehlt) {
  return [
    { weg: "reparatur_jetzt", betrag_eur: 180, posten: "Anfahrt", entscheider: "lead_objektbetreuung" },
    { weg: "umzug", betrag_eur: 320, posten: "3 Hold-Nächte, 2 Reinigungen", entscheider: "zentrale_planung" },
    { weg: "storno_angebot", betrag_eur: 450, posten: "3 Restnächte", entscheider: "lead_gaesteservice" },
  ].map((k) => ({ ...k, gewaehlt: k.weg === gewaehlt }));
}

// ---------------------------------------------------------------------------------------------- Zustand

function zustandNeu() {
  const z = {
    schritt: 0,
    jetzt: START_ZEIT,
    vorgaenge: {}, // id -> Vorgang (Form vorgang.json)
    zeilen: [], // Protokoll {nr, zeit, art, text, vorgang_id}
    lager: { ...LAGER_START },
    bewegungen: [],
  };
  zeile(z, "WÄCHTER", "Lindenweg 11: Akku des Wohnungsschlosses bei 9 %", null, T("08:30"));
  return z;
}

/** Protokollzeile im Format "09:40  ZURÜCK    zentrale_planung/hold#1, weil Weg wechselt". */
function zeile(z, art, text, vid, zeit = z.jetzt) {
  const roh = `${hhmm(zeit)}  ${art.padEnd(9)} ${text}`;
  const nr = z.zeilen.length + 1;
  const m = roh.match(/^(\d{1,2}:\d{2})\s+(\S+)\s+(.*)$/);
  const eintrag = { nr, zeit: m[1], art: m[2], text: m[3], vorgang_id: vid ?? null };
  z.zeilen.push(eintrag);
  if (vid != null && z.vorgaenge[vid]) z.vorgaenge[vid].protokoll.push(roh);
  return eintrag;
}

function finden(z, tid) {
  for (const v of Object.values(z.vorgaenge)) {
    for (const t of alle(v.tickets)) if (t.id === tid) return { v, t };
  }
  return null;
}

/** Ticket anlegen, falls es noch fehlt (Schritte bleiben wiederholbar). eltern = ID oder null. */
function neu(z, v, t, eltern = null, zeitText = "") {
  if (finden(z, t.id)) return finden(z, t.id).t;
  if (eltern) {
    const e = finden(z, eltern);
    if (!e) throw fehler(`Eltern-Ticket ${eltern} fehlt`, 500);
    e.t.kinder.push(t);
  } else {
    v.tickets.push(t);
  }
  zeile(z, "NEU", schluessel(t.id) + zeitText, v.id);
  return t;
}

/** Bestehendes Ticket ändern; setzt `geaendert`. Gibt false, wenn es das Ticket nicht gibt. */
function aendern(z, tid, patch) {
  const hit = finden(z, tid);
  if (!hit) return false;
  Object.assign(hit.t, patch, { geaendert: true });
  return hit.t;
}

/** Ticket zurückziehen (nur wenn es noch nicht zurückgezogen ist), mit Grund und Rückbau. */
function zurueck(z, tid, grund, extra = {}, zeilenGrund = grund) {
  const hit = finden(z, tid);
  if (!hit || hit.t.status === "zurueckgezogen") return false;
  Object.assign(hit.t, { status: "zurueckgezogen", grund }, extra, { geaendert: true });
  zeile(z, "ZURÜCK", `${schluessel(tid)}, weil ${zeilenGrund}`, hit.v.id);
  return hit.t;
}

function tagebuch(v, eintrag) {
  const tb = v.tagebuch;
  tb.push({ nr: tb.length + 1, bezug: "", wirkung: "uebernommen", ...eintrag });
}

/** Buchung ins Finanzbuch des Vorgangs (einmal je Ticket und Art) und Salden neu rechnen. */
function buchen(v, b) {
  const f = v.finanzen;
  if (!f.buchungen.some((x) => x.ticket === b.ticket && x.art === b.art)) f.buchungen.push({ bezug: null, ...b });
  salden(v);
}

function salden(v) {
  const f = v.finanzen;
  f.zugesagt_eur = f.buchungen.filter((b) => b.art === "obligo").reduce((s, b) => s + (b.betrag_eur || 0), 0);
  f.gebucht_eur = f.buchungen.filter((b) => b.art !== "obligo").reduce((s, b) => s + (b.betrag_eur || 0), 0);
}

/** Neue Runde: `geaendert` gilt nur für den letzten Abgleich. */
function runde(z) {
  for (const v of Object.values(z.vorgaenge)) for (const t of alle(v.tickets)) t.geaendert = false;
}

/** Ist der Gast bestätigt (Stufe 5) und nichts mehr zu entscheiden, wird der Vorgang erledigt. */
function abschliessen(z, v) {
  if (!v || v.status === "erledigt" || (v.stufe || 0) < 5) return false;
  if ((v.freigaben_offen || []).length) return false;
  v.status = "erledigt";
  zeile(z, "ERLEDIGT", `Vorgang V${v.id} ${v.titel}`, v.id);
  return true;
}

function nachricht(z, v, version, ergebnis, text, grund) {
  return neu(z, v, ticket(`${NACHRICHT}.v${version}`, "gaestekommunikation", GAST_M1.name, "nachricht", ergebnis, {
    status: "erledigt", arbeitsstand: "gesendet", grund, text, version, gesendet_um: z.jetzt,
  }));
}

// ---------------------------------------------------------------------------------------------- Schritte

const SCHRITTE = [
  {
    zeit: "09:00",
    kurz: { de: "09:00 Gast M1: Dusche nur kalt", en: "09:00 Guest M1: shower only cold" },
    aus(z) {
      const v = {
        id: 1, titel: "Dusche kalt", fallart: "defekt", objekt: "dusche", status: "offen", stufe: 0, runde: 1,
        wohnung: { ...WOHNUNG.m1 }, gast: { ...GAST_M1 },
        dringlichkeit: { gast: "hoch", reparatur: "mittel", grund: "Antwort des Gastes fehlt: Umzug nach Musterhof 2 angeboten", quelle: "regel" },
        weg: { aktuell: "umzug", vorher: null, grund: "Ausweich Musterhof 2 frei bis 06.12., gleiches Haus", kostenkarte: kostenkarte("umzug") },
        kette: { gast_bis: "2026-12-06", luecke_tage: 3, naechste_anreise: "2026-12-09", anreise_gefaehrdet: false },
        faktenblatt: ["Mischbatterie zuletzt 2024 getauscht", "1 frühere Meldung zur Dusche in dieser Wohnung", "Lager: Mischbatterie 2 Stück"],
        tickets: [], freigaben_offen: [], finanzen: { zugesagt_eur: 0, gebucht_eur: 0, buchungen: [] }, tagebuch: [], protokoll: [],
      };
      z.vorgaenge[1] = v;
      zeile(z, "EINGANG", "Gast M1: Dusche nur kalt", 1);
      tagebuch(v, { zeit: z.jetzt, rolle: "gast", absender: GAST_M1.name, fakt: "defekt", wert: "ja", bezug: "dusche" });
      zeile(z, "PRIO", "Gast hoch, Reparatur mittel, weil Antwort des Gastes fehlt", 1);
      zeile(z, "WEG", "umzug, weil Ausweich Musterhof 2 frei", 1);
      neu(z, v, ticket("V1/zentrale_planung/hold#1", "zentrale_planung", "zentrale_planung", "hold", "Musterhof 2 halten", {
        status: "ausgefuehrt", arbeitsstand: "gehalten", grund: "Ausweich für den Umzug",
      }));
      neu(z, v, ticket(`${NACHRICHT}.v1`, "gaestekommunikation", GAST_M1.name, "angebot", "Umzug nach Musterhof 2 angeboten", {
        status: "erledigt", arbeitsstand: "gesendet", grund: "Weg Umzug", version: 1, gesendet_um: z.jetzt,
        text: "Ihre Dusche ist leider kaputt. Wir bieten Ihnen heute den Umzug nach Musterhof 2 im selben Haus an. Passt das für Sie?",
      }));
      neu(z, v, ticket("V1/handwerker/auftrag#1", "handwerker", HANDWERKER, "auftrag", "Dusche reparieren", {
        frist: T("14:00"), grund: "Reparatur mittel",
      }));
      neu(z, v, ticket("V1/handwerker/auftrag#1/obligo", "finanzen", "finanzen", "buchung", "Obligo Anfahrt", {
        status: "erledigt", arbeitsstand: "gebucht", grund: "Auftrag erteilt", betrag_eur: 180,
      }), "V1/handwerker/auftrag#1", ": 180 €");
      buchen(v, { zeit: z.jetzt, art: "obligo", betrag_eur: 180, ticket: "V1/handwerker/auftrag#1/obligo" });
      return [1];
    },
  },
  {
    zeit: "09:10",
    kurz: { de: "09:10 Gast stimmt dem Umzug zu", en: "09:10 Guest agrees to move" },
    aus(z) {
      const v = z.vorgaenge[1];
      zeile(z, "EINGANG", "Gast M1: Ja, wir ziehen gern um", 1);
      tagebuch(v, { zeit: z.jetzt, rolle: "gast", absender: GAST_M1.name, fakt: "umzug_zustimmung", wert: "ja", bezug: WOHNUNG.m2.id });
      zeile(z, "FAKT", "umzug_zustimmung = ja (Gast M1)", 1);
      v.dringlichkeit = { ...v.dringlichkeit, reparatur: "niedrig", grund: "Gast zieht nach Musterhof 2 um, Reparatur bis zur nächsten Anreise am 09.12." };
      zeile(z, "PRIO", "Reparatur niedrig, weil Gast umzieht", 1);
      neu(z, v, ticket("V1/reinigung/bezugscheck#1", "reinigung", "reinigung", "bezugscheck", "Musterhof 2 vor dem Umzug prüfen", {
        frist: T("10:30"), grund: "Umzug zugestimmt",
      }));
      neu(z, v, ticket("V1/zentrale_planung/umbuchung#1", "zentrale_planung", "zentrale_planung", "umbuchung", "Gast M1 nach Musterhof 2 umbuchen", {
        status: "wartet_beruhigung", grund: "wartet auf den Bezugscheck",
      }));
      if (aendern(z, "V1/handwerker/auftrag#1", { frist: T("12:00", "2026-12-08"), grund: "Reparatur niedrig, Wohnung nach dem Umzug leer" })) {
        zeile(z, "GEÄNDERT", "handwerker/auftrag#1: Frist 08.12. 12:00", 1);
      }
      return [1];
    },
  },
  {
    zeit: "09:40",
    kurz: { de: "09:40 Scan der Reinigung in Musterhof 2: Schaden", en: "09:40 Cleaner's scan in Musterhof 2: damage" },
    aus(z) {
      // Eigener Vorgang für den Schaden.
      const v2 = {
        id: 2, titel: "Schaden im Bezugscheck", fallart: "schaden", objekt: "waschbecken", status: "offen", stufe: 0, runde: 1,
        wohnung: { ...WOHNUNG.m2 }, gast: null,
        dringlichkeit: { gast: "normal", reparatur: "mittel", grund: "Wohnung leer, nächste Anreise am 09.12.", quelle: "regel" },
        weg: {
          aktuell: "reparatur_spaeter", vorher: null, grund: "Wohnung leer bis 09.12.",
          kostenkarte: [{ weg: "reparatur_spaeter", betrag_eur: 120, posten: "Anfahrt", entscheider: "lead_objektbetreuung", gewaehlt: true }],
        },
        kette: { gast_bis: null, luecke_tage: null, naechste_anreise: "2026-12-09", anreise_gefaehrdet: false },
        faktenblatt: ["Scan der Reinigung um 09:40", "Riss im Waschbecken, Foto im Scan"],
        tickets: [], freigaben_offen: [], finanzen: { zugesagt_eur: 0, gebucht_eur: 0, buchungen: [] }, tagebuch: [], protokoll: [],
      };
      z.vorgaenge[2] = v2;
      zeile(z, "EINGANG", "Reinigung: Scan Musterhof 2, Riss im Waschbecken", 2);
      tagebuch(v2, { zeit: z.jetzt, rolle: "reinigung", absender: "Reinigung", fakt: "schaden", wert: "ja", bezug: WOHNUNG.m2.id });
      zeile(z, "NEU", "Vorgang V2 Schaden im Bezugscheck", 2);
      neu(z, v2, ticket("V2/objektbetreuung/schaden#1", "objektbetreuung", "objektbetreuung", "auftrag", "Schaden aus dem Scan aufnehmen", {
        status: "erledigt", arbeitsstand: "aufgenommen", grund: "Scan der Reinigung",
      }));
      neu(z, v2, ticket("V2/handwerker/auftrag#1", "handwerker", HANDWERKER, "auftrag", "Waschbecken prüfen und tauschen", {
        frist: T("12:00", "2026-12-08"), grund: "Reparatur vor der nächsten Anreise",
      }));

      // V1 rechnet neu: kein Ausweich mehr.
      const v = z.vorgaenge[1];
      v.weg = { aktuell: "reparatur_jetzt", vorher: "umzug", grund: "Ausweich fällt weg: Schaden im Bezugscheck", kostenkarte: kostenkarte("reparatur_jetzt") };
      zeile(z, "WEG", "reparatur_jetzt, weil Ausweich fällt weg", 1);
      v.dringlichkeit = {
        gast: "hoch", reparatur: "dringend", quelle: "regel",
        grund: "Dusche ist Grundfunktion, kein Ausweich bis 06.12. (geprüft: Musterhof 2 eigener offener Vorgang; Musterhof 3 belegt ab 05.12.)",
      };
      zeile(z, "PRIO", "dringend, weil Dusche Grundfunktion und kein Ausweich", 1);
      zurueck(z, "V1/zentrale_planung/hold#1", "Weg wechselt auf Reparatur jetzt", { arbeitsstand: "aufgehoben", rueckbau: "fertig" }, "Weg wechselt");
      zurueck(z, "V1/reinigung/bezugscheck#1", "Weg wechselt auf Reparatur jetzt", {}, "Weg wechselt");
      zurueck(z, "V1/zentrale_planung/umbuchung#1", "Weg wechselt auf Reparatur jetzt", {}, "Weg wechselt");
      if (aendern(z, "V1/handwerker/auftrag#1", { frist: T("10:00"), status: "ausgefuehrt", arbeitsstand: "bestätigt", grund: "Reparatur jetzt" })) {
        zeile(z, "GEÄNDERT", "handwerker/auftrag#1: sofort, Frist 10:00", 1);
      }
      nachricht(z, v, 2, "Handwerker kommt heute, kein Umzug",
        "Planänderung: Musterhof 2 ist doch nicht frei. Der Handwerker kommt heute Vormittag zu Ihnen, ein Umzug ist nicht nötig.",
        "Weg geändert");
      v.stufe = 0;
      return [2, 1];
    },
  },
  {
    zeit: "10:20",
    kurz: { de: "10:20 Handwerker braucht eine Mischbatterie", en: "10:20 Plumber needs a mixer tap" },
    aus(z) {
      const v = z.vorgaenge[1];
      zeile(z, "EINGANG", "Installateur Muster: brauche eine Mischbatterie", 1);
      tagebuch(v, { zeit: z.jetzt, rolle: "handwerker", absender: HANDWERKER, fakt: "teil_noetig", wert: "Mischbatterie", bezug: "dusche" });
      if (aendern(z, "V1/handwerker/auftrag#1", { arbeitsstand: "vor Ort" })) zeile(z, "GEÄNDERT", "handwerker/auftrag#1: vor Ort", 1);
      neu(z, v, ticket("V1/lager/anfrage#1", "lager", "lager", "frage", "Mischbatterie im Lager?", {
        frist: T("10:40"), grund: "Handwerker braucht das Teil",
      }), null, ", Frist 20 Min.");
      return [1];
    },
  },
  {
    zeit: "10:40",
    kurz: { de: "10:40 Frist des Lagers läuft ab", en: "10:40 Warehouse deadline expires" },
    aus(z) {
      const v = z.vorgaenge[1];
      zurueck(z, "V1/lager/anfrage#1", "keine Antwort in 20 Min.");
      neu(z, v, ticket("V1/handwerker/auftrag#1/teilkauf", "handwerker", HANDWERKER, "teilkauf", "Mischbatterie kaufen", {
        status: "ausgefuehrt", arbeitsstand: "gekauft", grund: "Lager antwortet nicht", betrag_eur: 95,
      }), "V1/handwerker/auftrag#1", ": 95 €");
      neu(z, v, ticket("V1/handwerker/auftrag#1/teilkauf/ausgabe", "finanzen", "finanzen", "buchung", "Ausgabe Mischbatterie", {
        status: "erledigt", arbeitsstand: "gebucht", grund: "Teil gekauft", betrag_eur: 95,
      }), "V1/handwerker/auftrag#1/teilkauf", ": 95 €");
      buchen(v, { zeit: z.jetzt, art: "ausgabe", betrag_eur: 95, ticket: "V1/handwerker/auftrag#1/teilkauf/ausgabe" });
      return [1];
    },
  },
  {
    zeit: "11:20",
    kurz: { de: "11:20 Lager: Mischbatterie liegt seit gestern hier", en: "11:20 Warehouse: mixer tap here since yesterday" },
    aus(z) {
      const v = z.vorgaenge[1];
      tagebuch(v, { zeit: z.jetzt, gilt_ab: T("18:00", "2026-12-02"), rolle: "lager", absender: "Lager", fakt: "teil_im_lager", wert: "ja", bezug: "Mischbatterie" });
      zeile(z, "FAKT", "teil_im_lager = ja (Lager), gilt seit gestern", 1);
      zurueck(z, "V1/handwerker/auftrag#1/teilkauf", "Teil im Lager (Lager, 11:20)", { rueckbau: "laeuft" }, "Teil im Lager");
      aendern(z, "V1/handwerker/auftrag#1/teilkauf/ausgabe", { rueckbau: "wartet_auf_rueckgabe" });
      neu(z, v, ticket("V1/handwerker/rueckgabe#1", "handwerker", HANDWERKER, "rueckgabe", "Mischbatterie an den Lieferanten zurückgeben", {
        frist: T("18:00"), status: "ausgefuehrt", arbeitsstand: "angefragt", grund: "Teil im Lager",
      }));
      const entnahme = neu(z, v, ticket("V1/lager/entnahme#1", "lager", "lager", "lagerentnahme", "Mischbatterie an Installateur Muster", {
        status: "erledigt", arbeitsstand: "ausgegeben", grund: "Teil im Lager",
      }), null, ": Mischbatterie 2 → 1");
      if (!z.bewegungen.some((b) => b.ticket === entnahme.id)) {
        z.lager.Mischbatterie = (z.lager.Mischbatterie || 0) - 1;
        z.bewegungen.push({ zeit: z.jetzt, art: "entnahme", teil: "Mischbatterie", menge: 1, ticket: entnahme.id, vorgang_id: 1 });
      }
      neu(z, v, ticket("V1/lager/entnahme#1/verrechnung", "finanzen", "finanzen", "buchung", "Verrechnung Lagerteil Mischbatterie", {
        status: "erledigt", arbeitsstand: "gebucht", grund: "Teil aus dem Lager", betrag_eur: 95,
      }), "V1/lager/entnahme#1", ": 95 €");
      buchen(v, { zeit: z.jetzt, art: "verrechnung", betrag_eur: 95, ticket: "V1/lager/entnahme#1/verrechnung" });
      if (aendern(z, "V1/handwerker/auftrag#1", { ergebnis: "Dusche reparieren, Teil aus dem Lager" })) {
        zeile(z, "GEÄNDERT", "handwerker/auftrag#1: Teil aus dem Lager", 1);
      }
      v.faktenblatt = v.faktenblatt.map((f) => (f.startsWith("Lager:") ? "Lager: Mischbatterie 1 Stück" : f));
      return [1];
    },
  },
  {
    zeit: "11:30",
    kurz: { de: "11:30 Rückgabe an den Lieferanten erledigt", en: "11:30 Return to supplier done" },
    aus(z) {
      const v = z.vorgaenge[1];
      const r = finden(z, "V1/handwerker/rueckgabe#1")?.t;
      if (r && r.status !== "erledigt") {
        Object.assign(r, { status: "erledigt", arbeitsstand: "zurückgegeben", geaendert: true });
        zeile(z, "ERLEDIGT", `handwerker/rueckgabe#1 (${HANDWERKER})`, 1);
      }
      const ausgabe = "V1/handwerker/auftrag#1/teilkauf/ausgabe";
      neu(z, v, ticket("V1/handwerker/rueckgabe#1/gutschrift", "finanzen", "finanzen", "buchung", "Gutschrift Mischbatterie", {
        status: "erledigt", arbeitsstand: "gebucht", grund: "Rückgabe erledigt", betrag_eur: -95, bezug: ausgabe,
      }), "V1/handwerker/rueckgabe#1", ": −95 €, Bezug teilkauf/ausgabe");
      buchen(v, { zeit: z.jetzt, art: "gutschrift", betrag_eur: -95, ticket: "V1/handwerker/rueckgabe#1/gutschrift", bezug: ausgabe });
      aendern(z, "V1/handwerker/auftrag#1/teilkauf", { rueckbau: "fertig", arbeitsstand: "zurückgegeben" });
      aendern(z, ausgabe, { rueckbau: "fertig" });
      return [1];
    },
  },
  {
    zeit: "11:45",
    kurz: { de: "11:45 Kulanz für Gast M1 wartet auf Freigabe", en: "11:45 Goodwill for guest M1 awaits approval" },
    aus(z) {
      const v = z.vorgaenge[1];
      const id = "V1/gaesteservice/kulanz#1";
      const schon = finden(z, id);
      const t = neu(z, v, ticket(id, "gaesteservice", "gaesteservice", "kulanz", "Kulanz 1 Nacht", {
        status: "wartet_freigabe", betrag_eur: 40, freigabe_bei: "lead_gaesteservice",
        grund: "Dusche seit dem Morgen kalt, Umzug angeboten und zurückgenommen",
      }));
      if (!schon && t.status === "wartet_freigabe") {
        v.freigaben_offen.push({ ticket_id: id, betrag_eur: 40, wofuer: "Kulanz 1 Nacht für Gast M1", bei: "lead_gaesteservice", seit: z.jetzt, grund: "Kulanz braucht eine Freigabe" });
        zeile(z, "FREIGABE", "gaesteservice/kulanz#1 wartet auf lead_gaesteservice: 40 €", 1);
      }
      return [1];
    },
  },
  {
    zeit: "12:00",
    kurz: { de: "12:00 Handwerker: behoben", en: "12:00 Plumber: fixed" },
    aus(z) {
      const v = z.vorgaenge[1];
      zeile(z, "EINGANG", "Installateur Muster: Dusche repariert", 1);
      tagebuch(v, { zeit: z.jetzt, rolle: "handwerker", absender: HANDWERKER, fakt: "ergebnis", wert: "behoben", bezug: "dusche" });
      const a = finden(z, "V1/handwerker/auftrag#1")?.t;
      if (a && a.status !== "erledigt" && a.status !== "zurueckgezogen") {
        Object.assign(a, { status: "erledigt", arbeitsstand: "behoben", geaendert: true });
        zeile(z, "ERLEDIGT", `handwerker/auftrag#1 (${HANDWERKER})`, 1);
      }
      v.stufe = Math.max(v.stufe || 0, 2);
      nachricht(z, v, 3, "Dusche läuft wieder",
        "Gute Nachricht: Die Dusche läuft wieder. Können Sie kurz bestätigen, dass warmes Wasser kommt?",
        "Funktion wiederhergestellt");
      return [1];
    },
  },
  {
    zeit: "12:30",
    kurz: { de: "12:30 Gast M1: Dusche läuft", en: "12:30 Guest M1: shower works" },
    aus(z) {
      const v = z.vorgaenge[1];
      zeile(z, "EINGANG", "Gast M1: Dusche läuft, danke", 1);
      tagebuch(v, { zeit: z.jetzt, rolle: "gast", absender: GAST_M1.name, fakt: "behoben_bestaetigt", wert: "ja", bezug: "dusche" });
      zeile(z, "FAKT", "behoben_bestaetigt = ja (Gast M1)", 1);
      v.stufe = 5;
      if (!abschliessen(z, v) && v.status !== "erledigt") {
        zeile(z, "FREIGABE", "V1 bleibt offen, bis gaesteservice/kulanz#1 entschieden ist", 1);
      }
      return [1];
    },
  },
];

// ---------------------------------------------------------------------------------------------- Lesesichten

function listeneintrag(v) {
  return {
    id: v.id, titel: v.titel, fallart: v.fallart, objekt: v.objekt, status: v.status, stufe: v.stufe,
    wohnung: v.wohnung, gast: v.gast, dringlichkeit: v.dringlichkeit,
    weg: { aktuell: v.weg?.aktuell ?? null },
    offene_tickets: [...alle(v.tickets)].filter((t) => OFFEN.has(t.status)).length,
    freigaben_offen: v.freigaben_offen || [],
  };
}

function versionAus(id) {
  const m = String(id || "").match(/\.v(\d+)$/);
  return m ? Number(m[1]) : 1;
}

function gastSicht(vorgaenge, rid) {
  const sicht = [];
  const nachrichten = [];
  for (const v of vorgaenge) {
    if (v.gast?.reservierung_id !== rid) continue;
    const tickets = [...alle(v.tickets)];
    const texte = tickets.filter((t) => ["nachricht", "angebot"].includes(t.aktion) && t.status !== "zurueckgezogen");
    const fristen = tickets.filter((t) => t.frist && OFFEN.has(t.status)).map((t) => t.frist).sort();
    sicht.push({ titel: v.titel, status: v.status, naechster_schritt: texte.at(-1)?.ergebnis ?? null, naechstes_update: fristen[0] ?? null });
    const ersatz = v.tagebuch.at(-1)?.zeit ?? null;
    for (const t of texte) {
      if (!["ausgefuehrt", "erledigt"].includes(t.status)) continue;
      nachrichten.push({ zeit: t.gesendet_um || ersatz, text: t.text || t.ergebnis, version: t.version || versionAus(t.id), ticket: t.id });
    }
  }
  nachrichten.sort((a, b) => String(a.zeit || "").localeCompare(String(b.zeit || "")));
  return { reservierung_id: rid, vorgaenge: sicht, nachrichten };
}

function finanzSicht(vorgaenge) {
  const buchungen = [];
  const je = [];
  for (const v of vorgaenge) {
    const f = v.finanzen || {};
    je.push({ vorgang_id: v.id, titel: v.titel, zugesagt_eur: f.zugesagt_eur || 0, gebucht_eur: f.gebucht_eur || 0 });
    for (const b of f.buchungen || []) buchungen.push({ ...b, vorgang_id: v.id });
  }
  buchungen.sort((a, b) => String(a.zeit || "").localeCompare(String(b.zeit || "")));
  return {
    buchungen, je_vorgang: je,
    summe: { zugesagt_eur: je.reduce((s, x) => s + x.zugesagt_eur, 0), gebucht_eur: je.reduce((s, x) => s + x.gebucht_eur, 0) },
  };
}

// ---------------------------------------------------------------------------------------------- Quelle

/** Offline-Quelle: gleiche Methoden wie apiQuelle(), dazu schritt() und schritteInfo(). */
export function offlineQuelle() {
  let z = zustandNeu();
  const hoerer = new Set();

  const liste = () => Object.values(z.vorgaenge).sort((a, b) => a.id - b.id);
  const vorgangHolen = (id) => {
    const v = z.vorgaenge[Number(id)];
    if (!v) throw fehler(`Vorgang ${id} gibt es nicht`, 404);
    return v;
  };
  const senden = (ereignisse) => {
    if (!ereignisse.length || !hoerer.size) return;
    const kopien = ereignisse.map(kopie);
    setTimeout(() => {
      for (const e of kopien) for (const cb of [...hoerer]) {
        try { cb(e); } catch { /* ein kaputter Hörer stoppt die anderen nicht */ }
      }
    }, 0);
  };
  /** Führt eine Änderung aus und meldet die neuen Protokollzeilen und betroffenen Vorgänge. */
  const aendernMit = (fn) => {
    const vorher = z.zeilen.length;
    const { antwort, vids = [], art = "vorgang", extra = {} } = fn();
    const neueZeilen = z.zeilen.slice(vorher);
    const ereignisse = vids.map((vid) => ({ art, vorgang_id: vid, ...extra }));
    if (neueZeilen.length) ereignisse.push({ art: "protokoll", vorgang_id: neueZeilen.at(-1).vorgang_id, nr: neueZeilen.at(-1).nr });
    senden(ereignisse);
    return kopie({ ok: true, ...antwort, zeilen: neueZeilen });
  };

  const info = () => {
    const n = SCHRITTE[z.schritt];
    return {
      name: NAME, schritt: z.schritt, gesamt: SCHRITTE.length,
      naechster: n ? n.kurz.de : null, naechster_en: n ? n.kurz.en : null, naechste_zeit: n ? T(n.zeit) : null,
    };
  };

  return {
    art: "offline",

    async status() {
      return kopie({ modus: "offline", jetzt: z.jetzt, szenario: info() });
    },
    async vorgaenge() {
      return kopie(liste().map(listeneintrag));
    },
    async vorgang(id) {
      return kopie(vorgangHolen(id));
    },
    async abteilung(name) {
      const n = String(name || "").trim().toLowerCase();
      const aus = [];
      for (const v of liste()) {
        for (const t of alle(v.tickets)) {
          const treffer = [t.abteilung, t.an, t.freigabe_bei].map((x) => String(x || "").toLowerCase());
          if (treffer.includes(n)) aus.push({ ...t, vorgang_id: v.id, vorgang_titel: v.titel });
        }
      }
      return kopie(aus);
    },
    async gast(rid) {
      return kopie(gastSicht(liste(), rid));
    },
    async finanzen() {
      return kopie(finanzSicht(liste()));
    },
    async lager() {
      return kopie({ bestand: z.lager, bewegungen: z.bewegungen });
    },
    async waechter() {
      return kopie(WAECHTER);
    },
    async protokoll(seit = 0) {
      const ab = Number(seit) || 0;
      return kopie({ zeilen: z.zeilen.filter((x) => x.nr >= ab), naechste: (z.zeilen.at(-1)?.nr || 0) + 1 });
    },

    async signal(body = {}) {
      const fehlt = ["quelle", "absender", "rolle"].filter((k) => !body[k]);
      if (fehlt.length) throw fehler("Felder fehlen: " + fehlt.join(", "));
      let vid = body.vorgang_id != null ? Number(body.vorgang_id) : null;
      if (vid != null && !z.vorgaenge[vid]) throw fehler(`Vorgang ${vid} gibt es nicht`, 404);
      if (vid == null && body.reservierung_id) vid = liste().find((v) => v.gast?.reservierung_id === body.reservierung_id)?.id ?? null;
      if (vid == null && body.wohnung_id) vid = liste().find((v) => v.wohnung?.id === body.wohnung_id)?.id ?? null;
      const text = body.text || (body.scan ? "Scan" : body.kalender ? "Kalender" : body.quelle);
      return aendernMit(() => {
        zeile(z, "EINGANG", `${body.absender}: ${text}`, vid);
        return { antwort: { offline: true, vorgang_ids: vid != null ? [vid] : [] }, vids: [], art: "protokoll" };
      });
    },

    async ticket(aktion, body = {}) {
      const tid = String(body.id || "").trim();
      if (!tid) throw fehler("Feld id fehlt");
      const hit = finden(z, tid);
      if (!hit) throw fehler(`Ticket ${tid} gibt es nicht`, 404);
      const { v, t } = hit;
      const absender = body.absender || "Oberfläche";
      const offen = (v.freigaben_offen || []).filter((f) => f.ticket_id === t.id);
      if (aktion === "erledigt") {
        if (t.status === "zurueckgezogen") throw fehler("Ticket ist zurückgezogen");
        return aendernMit(() => {
          Object.assign(t, { status: "erledigt", geaendert: true });
          if (body.text) t.notiz = body.text;
          zeile(z, "ERLEDIGT", `${schluessel(t.id)} (${absender})`, v.id);
          return { antwort: { ticket: t }, vids: [v.id], art: "ticket", extra: { ticket_id: t.id, status: t.status } };
        });
      }
      if (aktion === "freigeben") {
        if (t.status !== "wartet_freigabe" && !offen.length) throw fehler("Ticket wartet nicht auf Freigabe");
        return aendernMit(() => {
          const betrag = body.betrag_eur ?? t.betrag_eur ?? offen[0]?.betrag_eur ?? null;
          Object.assign(t, { status: "ausgefuehrt", geaendert: true, betrag_eur: betrag });
          t.freigabe = { von: absender, zeit: z.jetzt, betrag_eur: betrag, umfang: "einmal" };
          v.freigaben_offen = (v.freigaben_offen || []).filter((f) => f.ticket_id !== t.id);
          zeile(z, "FREIGABE", `${schluessel(t.id)} freigegeben von ${absender}` + (typeof betrag === "number" ? `: ${betrag} €` : ""), v.id);
          if (["kulanz", "entschaedigung", "erstattung"].includes(t.aktion) && typeof betrag === "number") {
            // Erstattung an den Gast: eine Ausgabe für Arbio (positiver Betrag), eigene Buchung.
            const kid = `${t.id}/erstattung`;
            neu(z, v, ticket(kid, "finanzen", "finanzen", "buchung", `Erstattung an ${v.gast?.name || "den Gast"}`, {
              status: "erledigt", arbeitsstand: "gebucht", grund: "Kulanz freigegeben", betrag_eur: Math.abs(betrag),
            }), t.id, `: ${Math.abs(betrag)} €`);
            buchen(v, { zeit: z.jetzt, art: "erstattung", betrag_eur: Math.abs(betrag), ticket: kid, an: v.gast?.name || null });
          } else {
            for (const k of t.kinder || []) {
              if (k.status !== "offen") continue;
              k.status = "ausgefuehrt";
              if (k.aktion === "buchung" && k.betrag_eur) buchen(v, { zeit: z.jetzt, art: "obligo", betrag_eur: k.betrag_eur, ticket: k.id });
            }
          }
          abschliessen(z, v);
          return { antwort: { ticket: t }, vids: [v.id], art: "freigabe", extra: { ticket_id: t.id, status: t.status } };
        });
      }
      if (aktion === "ablehnen") {
        if (t.status !== "wartet_freigabe" && !offen.length) throw fehler("Ticket wartet nicht auf Freigabe");
        return aendernMit(() => {
          const grund = body.text || "abgelehnt";
          Object.assign(t, { status: "zurueckgezogen", grund: `abgelehnt: ${grund}`, geaendert: true });
          for (const k of t.kinder || []) {
            if (k.status === "offen") Object.assign(k, { status: "zurueckgezogen", grund: "Eltern-Ticket abgelehnt" });
          }
          v.freigaben_offen = (v.freigaben_offen || []).filter((f) => f.ticket_id !== t.id);
          zeile(z, "ZURÜCK", `${schluessel(t.id)}, weil abgelehnt (${absender}): ${grund}`, v.id);
          abschliessen(z, v);
          return { antwort: { ticket: t }, vids: [v.id], art: "freigabe", extra: { ticket_id: t.id, status: t.status } };
        });
      }
      throw fehler(`unbekannte Aktion ${aktion}`, 404);
    },

    async fakt(body = {}) {
      const fehlt = ["vorgang_id", "fakt", "wert", "rolle", "absender"].filter((k) => body[k] == null || body[k] === "");
      if (fehlt.length) throw fehler("Felder fehlen: " + fehlt.join(", "));
      const v = vorgangHolen(body.vorgang_id);
      return aendernMit(() => {
        tagebuch(v, {
          zeit: z.jetzt, ...(body.gilt_ab ? { gilt_ab: body.gilt_ab } : {}), rolle: body.rolle, absender: body.absender, fakt: body.fakt, wert: String(body.wert),
          bezug: body.bezug || "",
        });
        zeile(z, "FAKT", `${body.fakt} = ${body.wert} (${body.absender})`, v.id);
        return { antwort: { eintrag: v.tagebuch.at(-1) }, vids: [v.id] };
      });
    },

    async uhr(body = {}) {
      if (body.auf) {
        const ms = Date.parse(String(body.auf));
        if (Number.isNaN(ms)) throw fehler("auf ist keine ISO-Zeit");
        z.jetzt = String(body.auf).match(/[+-]\d{2}:\d{2}$|Z$/) ? String(body.auf) : `${String(body.auf).slice(0, 19)}+01:00`;
      } else if (body.plus_minuten != null) {
        z.jetzt = plusMinuten(z.jetzt, Number(body.plus_minuten));
      } else {
        throw fehler("plus_minuten oder auf angeben");
      }
      senden([{ art: "uhr", vorgang_id: null, jetzt: z.jetzt }]);
      return kopie({ ok: true, jetzt: z.jetzt, zeilen: [] });
    },

    async zuruecksetzen() {
      z = zustandNeu();
      senden([{ art: "reset", vorgang_id: null }]);
      return kopie({ ok: true, jetzt: z.jetzt });
    },

    /** Nächster Schritt der Geschichte. Am Ende: {ok: false, ende: true}. */
    async schritt() {
      const s = SCHRITTE[z.schritt];
      if (!s) return { ok: false, ende: true, schritt: z.schritt, gesamt: SCHRITTE.length };
      const zeit = T(s.zeit);
      const vorher = z.zeilen.length;
      runde(z);
      const alt = z.jetzt;
      z.jetzt = zeit; // Zeilen und Zeitstempel des Schritts tragen die Zeit der Geschichte
      const vids = s.aus(z) || [];
      z.jetzt = Date.parse(alt) > Date.parse(zeit) ? alt : zeit; // vorgespulte Uhr läuft nicht zurück
      z.schritt += 1;
      const neueZeilen = z.zeilen.slice(vorher);
      const ereignisse = vids.map((vid) => ({ art: "vorgang", vorgang_id: vid, schritt: z.schritt }));
      if (neueZeilen.length) ereignisse.push({ art: "protokoll", vorgang_id: neueZeilen.at(-1).vorgang_id, nr: neueZeilen.at(-1).nr });
      ereignisse.push({ art: "uhr", vorgang_id: null, jetzt: z.jetzt });
      senden(ereignisse);
      return kopie({ ok: true, schritt: z.schritt, gesamt: SCHRITTE.length, jetzt: z.jetzt, zeilen: neueZeilen, vorgang_ids: vids });
    },

    /** Synchron: wo steht die Geschichte, was kommt als Nächstes. */
    schritteInfo() {
      return info();
    },

    /** Ereignisse wie /strom: cb({art, vorgang_id, ...}). Gibt die Abmeldefunktion zurück. */
    abonnieren(cb, beiStatus) {
      hoerer.add(cb);
      setTimeout(() => beiStatus?.("ok"), 0);
      return () => hoerer.delete(cb);
    },
  };
}

/** "2026-12-03T10:00:00+01:00" + 30 -> "2026-12-03T10:30:00+01:00" (Versatz der Angabe bleibt). */
function plusMinuten(iso, minuten) {
  const m = String(iso).match(/([+-])(\d{2}):(\d{2})$/);
  const versatz = m ? (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3])) : 0;
  const d = new Date(Date.parse(iso) + (minuten + versatz) * 60000);
  const p = (n) => String(n).padStart(2, "0");
  const zone = m ? `${m[1]}${m[2]}:${m[3]}` : "Z";
  return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}T${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}${zone}`;
}
