// build.mjs — bundle src/main.jsx + styles.css + sample data into ONE self-contained
// HTML file (dist/experience-investigation.html) that can later be embedded as an
// iframe (or its body inlined) under stack.html. React is bundled in; the only
// external requests are Google Fonts, exactly like stack.html does.
import { build } from "esbuild";
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));

const result = await build({
  entryPoints: [path.join(here, "src/main.jsx")],
  bundle: true,
  format: "iife",
  target: "es2020",
  minify: true,
  jsx: "automatic",
  loader: { ".js": "jsx" },
  define: { "process.env.NODE_ENV": '"production"' },
  write: false,
  logLevel: "warning",
});
const js = result.outputFiles[0].text;

const css = readFileSync(path.join(here, "src/styles.css"), "utf8");

// Sample bundle: gzipped JSON so the single file stays small.
let dataB64 = "";
const dataPath = path.join(here, "sample/bundle.json");
if (existsSync(dataPath)) {
  const gz = gzipSync(readFileSync(dataPath), { level: 9 });
  dataB64 = gz.toString("base64");
  console.log(`sample/bundle.json: ${(gz.length / 1024).toFixed(0)} KiB gzipped`);
}

// The shipped record (recommendations, chats, drafts, call ledger) so a fresh browser
// anywhere can demo from real results — see src/core/seed.js.
let seedB64 = "";
const seedPath = path.join(here, "seed/records.b64");
if (existsSync(seedPath)) {
  seedB64 = readFileSync(seedPath, "utf8").trim();
  console.log(`seed/records.b64: ${(seedB64.length / 1024).toFixed(0)} KiB`);
}

const template = readFileSync(path.join(here, "template.html"), "utf8");
// Function replacers, not strings: a minified bundle can contain "$&" or "$'"
// (esbuild happily names a variable "$"), and a string replacement would expand
// those as the matched placeholder, shredding the JS from the inside.
const html = template
  .replaceAll("/*__CSS__*/", () => css)
  .replaceAll("__DATA_B64__", () => dataB64)
  .replaceAll("__SEED_B64__", () => seedB64)
  .replace("/*__JS__*/", () => js);

mkdirSync(path.join(here, "dist"), { recursive: true });
const out = path.join(here, "dist/experience-investigation.html");
writeFileSync(out, html);
console.log(`wrote ${out} (${(html.length / 1024 / 1024).toFixed(2)} MB)`);
