// Kopiert das gebaute Bündel an den Ort, an dem voice-agent/app/dashboard es sucht.
import { copyFileSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const hier = dirname(fileURLToPath(import.meta.url));
const quelle = join(hier, "..", "dist", "index.html");
const ziel = join(hier, "..", "..", "arbioos-dashboard_1.html");
const html = readFileSync(quelle, "utf8");
if (!html.includes('name="arbioos-bundle"')) throw new Error("Marker arbioos-bundle fehlt im Bündel");
copyFileSync(quelle, ziel);
console.log(`Bündel kopiert: ${ziel} (${Math.round(html.length / 1024)} KB)`);
