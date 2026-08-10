// Lists dashboard strings that exist in English but not in French (and the
// reverse), and top-level keys defined twice in one language (the later one
// silently wins). Run: node scripts/check_i18n.mjs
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
// Duplicate top-level keys: scan each language block's source text.
const block = src.slice(start, end);
const frAt = block.search(/\n  fr: \{/);
const dupes = [["en", block.slice(0, frAt)], ["fr", block.slice(frAt)]].flatMap(([lang, text]) => {
  const keys = [...text.matchAll(/(?:^|[{,]\s*)\n?    (\w+):/gm)].map((m) => m[1]);
  const seen = new Set();
  return keys.filter((k) => seen.has(k) || !seen.add(k)).map((k) => `${lang}.${k}`);
});
const missingFr = [...en].filter((k) => !fr.has(k));
const missingEn = [...fr].filter((k) => !en.has(k));
console.log(`missing in fr: ${missingFr.join(", ") || "none"}`);
console.log(`missing in en: ${missingEn.join(", ") || "none"}`);
console.log(`defined twice: ${dupes.join(", ") || "none"}`);
process.exit(missingFr.length || missingEn.length || dupes.length ? 1 : 0);
