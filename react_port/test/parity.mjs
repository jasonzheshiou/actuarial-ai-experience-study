// parity.mjs — compare the JS A/E core against the Python frame dumps.
// Usage: node test/parity.mjs [frame...]
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { buildAE } from "../src/core/ae.js";
import { buildTermination } from "../src/core/termination.js";
import { buildRecovery, policyDimMap } from "../src/core/recovery.js";
import { buildAssumptionFrames } from "../src/core/assumption.js";
import { tableFromColumnar } from "../src/core/data.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");

const raw = JSON.parse(readFileSync(path.join(root, "sample/bundle.json"), "utf8"));
const bundle = {
  meta: raw.meta,
  actuarial: raw.actuarial,
  exposure: tableFromColumnar(raw.exposure),
  claims: Object.fromEntries(Object.entries(raw.claims).map(([b, t]) => [b, tableFromColumnar(t)])),
};

const cfg = {
  confidence_level: 0.95,
  full_credibility_threshold: 1082.41,
  scale_factor: 1000,
  min_cohort_size: 30,
  numerator_basis: "incurred",
  study_start: 20150101,
  study_end: 20241231,
};

const t0 = Date.now();
const frames = buildAE(bundle, cfg);
Object.assign(frames, buildTermination(frames.grids, cfg));
Object.assign(frames, buildRecovery(bundle.claims.IP, policyDimMap(bundle.exposure), bundle.actuarial?.assumed_recovery_curves?.IP, cfg));
Object.assign(frames, buildAssumptionFrames(bundle));
console.log(`buildAE: ${Date.now() - t0} ms`);

function keyOf(r, keys) { return keys.map((k) => r[k]).join("|"); }
function loadFrame(name) {
  const txt = readFileSync(path.join(root, "parity", `frame__${name}.json`), "utf8");
  return JSON.parse(txt.replace(/(?<=[:,\[])\s*NaN(?=\s*[,\]}])/g, " null"));
}
function numEq(a, b, tol = 1e-6) {
  if (a == null && b == null) return true;
  if (a == null || b == null) return false;
  if (typeof a === "number" && typeof b === "number") {
    if (!Number.isFinite(a) || !Number.isFinite(b)) return a === b;
    return Math.abs(a - b) <= tol * Math.max(1, Math.abs(b));
  }
  return String(a) === String(b);
}

const specs = {
  ae_summary: ["Benefit"],
  ae_by_year: ["Benefit", "Year"],
  ae_by_factor: ["Benefit", "Dimension", "Level"],
  ae_by_factor_year: ["Benefit", "Dimension", "Level", "Year"],
  ae_spine: ["Benefit", "Age", "Gender", "OccupationClass", "Year"],
  credibility_scores: ["Benefit", "Dimension", "Level", "Year"],
  chi_squared_test: ["Benefit"],
  assumption_coverage: ["Benefit"],
  lapse_by_year: ["Benefit", "Year"],
  lapse_by_factor: ["Benefit", "Dimension", "Level"],
  lapse_by_factor_year: ["Benefit", "Dimension", "Level", "Year"],
  lapse_by_duration: ["Benefit", "DurationBand"],
  lapse_summary: ["Benefit"],
  recovery_summary: ["Level"],
  recovery_by_year: ["Year"],
  recovery_by_factor: ["Dimension", "Level"],
  recovery_by_factor_year: ["Dimension", "Level", "Year"],
  assumption_incidence: ["Benefit", "Age"],
  assumption_multipliers: ["Benefit", "Factor"],
  assumption_recovery: ["Benefit", "Diagnosis", "DurationMonth"],
};

const only = process.argv.slice(2);
let totalBad = 0;
for (const [name, keys] of Object.entries(specs)) {
  if (only.length && !only.includes(name)) continue;
  const py = loadFrame(name.replace(/__?/g, (m) => m));
  const rowsPy = py.rows, cols = py.columns;
  const js = frames[name];
  const pyMap = new Map(rowsPy.map((r) => [keyOf(r, keys), r]));
  const jsMap = new Map(js.map((r) => [keyOf(r, keys), r]));
  let bad = 0, checks = 0, samples = [];
  for (const [k, rowPy] of pyMap) {
    const rowJs = jsMap.get(k);
    if (!rowJs) { bad++; if (samples.length < 5) samples.push({ key: k, missing: "js" }); continue; }
    for (const c of cols) {
      if (c.startsWith("_")) continue;
      checks++;
      if (!numEq(rowJs[c], rowPy[c], c === "PValue" ? 1e-3 : 1e-6)) {
        bad++;
        if (samples.length < 8) samples.push({ key: k, col: c, py: rowPy[c], js: rowJs[c] });
      }
    }
  }
  for (const k of jsMap.keys()) if (!pyMap.has(k)) { bad++; if (samples.length < 8) samples.push({ key: k, missing: "py" }); }
  totalBad += bad;
  console.log(`${name}: rows py=${rowsPy.length} js=${js.length} · checks=${checks} · bad=${bad}`);
  for (const s of samples) console.log("    ", JSON.stringify(s).slice(0, 220));
}
console.log(totalBad ? `FAIL (${totalBad})` : "ALL PASS");
process.exit(totalBad ? 1 : 0);
