// Lists dashboard strings that exist in English but not in French (and the
// reverse). Run: node scripts/check_i18n.mjs
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../frontend/app.js", import.meta.url), "utf8");
const start = src.indexOf("const STR = {");
let depth = 0, end = start;
for (let i = src.indexOf("{", start); i < src.length; i++) {
  if (src[i] === "{") depth++;
  else if (src[i] === "}" && --depth === 0) { end = i + 1; break; }
}
const STR = Function(`return ${src.slice(src.indexOf("{", start), end)}`)();

const flat = (o, p = "") => Object.entries(o).flatMap(([k, v]) =>
  v && typeof v === "object" ? flat(v, `${p}${k}.`) : [`${p}${k}`]);
const en = new Set(flat(STR.en)), fr = new Set(flat(STR.fr));
const missingFr = [...en].filter((k) => !fr.has(k));
const missingEn = [...fr].filter((k) => !en.has(k));
console.log(`missing in fr: ${missingFr.join(", ") || "none"}`);
console.log(`missing in en: ${missingEn.join(", ") || "none"}`);
process.exit(missingFr.length || missingEn.length ? 1 : 0);
