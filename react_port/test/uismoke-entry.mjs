import React from "react";
import { renderToString } from "react-dom/server";
import { readFileSync } from "node:fs";
import { buildAll } from "../src/core/pipeline.js";
import { runStatEngine, formatFindingsPack } from "../src/core/stats-engine.js";
import { tableFromColumnar } from "../src/core/data.js";
import SlideStats, { SlideStats as Named } from "../src/ui/slides/SlideStats.jsx";

const raw = JSON.parse(readFileSync(new URL("../sample/bundle.json", import.meta.url), "utf8"));
const bundle = { meta: raw.meta, actuarial: raw.actuarial, exposure: tableFromColumnar(raw.exposure), claims: Object.fromEntries(Object.entries(raw.claims).map(([b, t]) => [b, tableFromColumnar(t)])) };
const cfg = { confidence_level: 0.95, full_credibility_threshold: 1082.41, scale_factor: 1000, min_cohort_size: 30, numerator_basis: "incurred", study_start: 20150101, study_end: 20241231 };
const frames = buildAll(bundle, cfg);
const report = runStatEngine(frames, cfg, "All");
const store = { bundle, cfg, frames, stats: report, statsKey: "k", statsBusy: false, statsError: "" };
const html = renderToString(React.createElement(Named, { store, state: { recalcAuto: false }, set() {}, bundle, runStats() {} }));
for (const tab of [1, 2]) {
  const h = renderToString(React.createElement(Named, { store, state: {}, set() {}, bundle, runStats() {}, initialTab: tab }));
  if (h.length < 5000) throw new Error("tab " + tab + " too short");
}
for (const scope of ["Death", "CI", "TPD", "IP", "IP Termination"]) {
  const rep = runStatEngine(frames, cfg, scope);
  for (const tab of [0, 1, 2]) renderToString(React.createElement(Named, { store: { ...store, stats: rep }, state: {}, set() {}, bundle, runStats() {}, initialTab: tab }));
}
if (typeof SlideStats !== "function") throw new Error("default export missing");
const pack = formatFindingsPack(report, "material+watch");
if (!pack.includes("severity=material")) throw new Error("pack empty");
if (!pack.includes("id=")) throw new Error("pack lines carry no finding id — citations cannot resolve");
const html2 = renderToString(React.createElement(Named, { store: { ...store, stats: null }, state: {}, set() {}, bundle, runStats() {} }));
if (!html2.includes("Nothing calculated yet")) throw new Error("empty state missing");
console.log("RENDER OK", html.length, "chars;", pack.split("\n").length, "pack lines");
