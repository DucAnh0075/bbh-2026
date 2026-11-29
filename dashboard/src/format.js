// Formatierung und Schutz: Zeiten, Beträge, und nie ein Zugangscode auf dem Bildschirm.

const GEHEIM = /\[geheim:[^\]]*\]|\{geheim:[^}]*\}/g;
// Ziffernfolgen von 4 bis 8 Stellen, die allein stehen (kein Datum, keine Uhrzeit, keine ID).
const CODE = /(?<![\w\-:./#+€$])\d{4,8}(?![\w\-:./%])/g;
const JAHR = /^20[2-3]\d$/;

/** Ersetzt Geheim-Platzhalter und frei stehende Codes durch Punkte. */
export function ohneCodes(text) {
  if (text == null) return "";
  return String(text)
    .replace(GEHEIM, "••••")
    .replace(CODE, (m) => (JAHR.test(m) ? m : "••••"));
}

/** "2026-12-03T10:00:00+01:00" -> "10:00" (Ortszeit der Angabe, nicht des Browsers). */
export function uhrzeit(iso) {
  if (!iso) return "";
  const m = String(iso).match(/T(\d{2}):(\d{2})/);
  if (m) return `${m[1]}:${m[2]}`;
  const k = String(iso).match(/^(\d{2}):(\d{2})/);
  return k ? `${k[1]}:${k[2]}` : String(iso);
}

const TAGE = { de: ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"], en: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] };

/** "2026-12-03T10:00:00+01:00" -> "Do 03.12. 10:00" */
export function zeitpunkt(iso, sprache = "de") {
  if (!iso) return "";
  const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/);
  if (!m) return String(iso);
  const tag = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay();
  const datum = sprache === "en" ? `${m[3]}/${m[2]}` : `${m[3]}.${m[2]}.`;
  return `${TAGE[sprache === "en" ? "en" : "de"][tag]} ${datum}${m[4] ? ` ${m[4]}:${m[5]}` : ""}`;
}

/** "2026-12-06" -> "06.12." */
export function datum(iso, sprache = "de") {
  const m = String(iso || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return iso || "";
  return sprache === "en" ? `${m[3]}/${m[2]}` : `${m[3]}.${m[2]}.`;
}

/** 180 -> "180 €", -95 -> "−95 €", null -> "" */
export function euro(betrag) {
  if (betrag == null || betrag === "") return "";
  const n = Number(betrag);
  if (Number.isNaN(n)) return String(betrag);
  const s = Math.abs(n).toLocaleString("de-DE", { maximumFractionDigits: 2 });
  return `${n < 0 ? "−" : ""}${s} €`;
}

/** Minuten zwischen zwei ISO-Zeiten, als "2 Std. 10 Min." */
export function dauer(vonIso, bisIso, sprache = "de") {
  const a = Date.parse(vonIso), b = Date.parse(bisIso);
  if (Number.isNaN(a) || Number.isNaN(b)) return "";
  let min = Math.max(0, Math.round((b - a) / 60000));
  const tage = Math.floor(min / 1440); min -= tage * 1440;
  const std = Math.floor(min / 60); min -= std * 60;
  const en = sprache === "en";
  const teile = [];
  if (tage) teile.push(en ? `${tage} d` : `${tage} T.`);
  if (std) teile.push(en ? `${std} h` : `${std} Std.`);
  if (!tage && (min || !std)) teile.push(en ? `${min} min` : `${min} Min.`);
  return teile.join(" ");
}

/** Kurzform einer Ticket-ID: "V1/handwerker/auftrag#1/teilkauf" -> "teilkauf" */
export function kurzId(id) {
  const s = String(id || "");
  const teile = s.split("/");
  return teile[teile.length - 1] || s;
}

/** Fließtext lesbar machen: Wörter mit Unterstrich (snake_case) ohne Unterstrich, Backticks weg.
 *  Ticket-IDs (mit / oder #) und Fakt=Wert-Paare bleiben, wie sie sind. */
export function lesbar(text) {
  return ohneCodes(text)
    .replace(/`/g, "")
    .split(/(\s+)/)
    .map((w) => (/[/#=]/.test(w) ? w : w.replace(/([A-Za-zÄÖÜäöüß])_(?=[A-Za-zÄÖÜäöüß])/g, "$1 ")))
    .join("");
}
