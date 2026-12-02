// SlideStats.jsx — "Statistical Screen": calculated findings, no model involved.
// Faithful React port of pipeline/slides/slide_05_statistical_screen/ (__init__.py,
// _trigger.py, _render_findings.py, _render_evidence.py, _format.py, _render_tables.py).
// Presentation only: every number, word of headline and statistic comes from
// core/stats-engine.js; this file decides order, wording shells and what folds away.
//
// Adaptations from Streamlit (documented): the "Recorded as run #N" line is absent
// (nothing is written to disk); the per-finding knowledge toggle lives in the browser's
// localStorage knowledge base (knowledge.js); the plotly figures render through the
// port's SVG chart components.
import React, { useMemo, useState } from "react";
import { LineBand, MultiLine, BarAE } from "../charts.jsx";
import { SegTabs, DataTable, Expander, Info, Warn, Note, MD, fmtInt, KnowledgeToggle } from "../common.jsx";
import { STAT, dataIdentity, has as kbHas, adviceForFinding } from "../knowledge.js";
import { assembleItems, buildClaims, resolveCitations } from "../recengine.js";
import { formatFindingsPack } from "../../core/stats-engine.js";

export { formatFindingsPack };

const TABS = ["Calculated findings", "Other results", "Detectors and raw statistics"];
const MATERIAL = "material", WATCH = "watch", INFO = "info";
const _LABELS_SEV = { [MATERIAL]: "Material", [WATCH]: "Watch", [INFO]: "Context" };
const _RULE_COLOUR = { [MATERIAL]: "#c0392b", [WATCH]: "#e5a50a", [INFO]: "#b0b7bd" };
const KIND_LABEL = { test: "Tested", descriptive: "Descriptive", caveat: "Caveat" };

// The eleven models, copied from the detector modules' LABEL / WHAT_IT_TESTS / INFERENCE.
const MODELS = [
  ["level", "Whole-window level against assumption",
   "Whether each line's A/E over the whole window is distinguishable from 1.000, and how many claims the book is off its assumption by.",
   "Poisson deviance test of A/E = 1, corrected for the line's measured overdispersion, cross-checked against the Byar counting-error interval — the two must agree or the verdict is withheld."],
  ["trend", "Path over the study window",
   "Whether the line's A/E path over the window is really drifting up or down rather than wobbling year to year, and how many claims that drift is worth.",
   "Theil–Sen robust slope for the size and direction of the drift, Mann–Kendall rank test for whether the year ordering carries signal, and a leave-one-year-out check that no single year carries the trend."],
  ["shape", "Shape of the line's deviation",
   "Whether one named shape — level, drift, step, block, or extra year-to-year scatter with no level change — explains this line better than its own average and counting error, with the shape and its window chosen by penalised likelihood and calibrated against simulated lines that have no shape in them.",
   "Model selection by quasi-BIC (penalised likelihood) across five candidate shapes, with significance calibrated by Monte-Carlo simulation of shapeless lines rather than a χ², because the shape's window was searched for."],
  ["changepoint", "Single break point in the year path",
   "Whether the line's A/E path steps from one level to another at one identifiable year, or whether the biggest step to be found is no bigger than noise.",
   "Poisson likelihood-ratio scan of every candidate split year — the deviance fall over one constant level, dispersion-corrected and tested on 1 d.f., graded against a simulated floor because the split was searched for, not nominated."],
  ["factor_outlier", "Factor levels against the book",
   "Whether each factor level's A/E differs from 1.00, and whether it differs from the rest of its own line — so a level can be off its pricing, unusual within this book, both, or neither.",
   "Dispersion-corrected one-sample Poisson deviance tests of each level against 1.00 plus two-rate Poisson tests of each level against the measure's own overall A/E, with results ranked by deviation weighted by credibility."],
  ["evidence", "Credibility and evidence budget",
   "Whether this view has enough claims behind each number to carry the conclusion being drawn from it — nothing about the experience itself.",
   "No test of the experience, a test of the evidence: classical limited-fluctuation credibility (claims ÷ full-credibility requirement) with the Byar interval half-width quoted as the relative precision."],
  ["hypothesis", "Goodness of fit against the assumption",
   "Whether the *shape* of the experience — how claims spread across age, gender, occupation class and year — matches the shape the assumption priced, which is a different question from whether the overall level matched.",
   "The χ² goodness-of-fit the pricing transform already ran across the ~6,200 priced policy-year cells, read back with Cohen's w, the smallest departure the test could detect, and a Pareto of the per-cell (O−E)²/E contributions driving the statistic."],
  ["period_shift", "First half of window against second half",
   "Whether the first half of the window ran at a different level from the second half, with the split fixed at the middle year instead of chosen by the data.",
   "Two-rate Poisson deviance test of the first half against the second half at a midpoint fixed before the data was looked at — immune to split-shopping — with each half's interval and a leave-one-year-out check."],
  ["concentration", "Concentration of excess claims",
   "Whether the excess claims sit in a handful of factor levels or are spread across the whole cut — which decides whether to investigate a segment or the pricing basis.",
   "Gini coefficient and top-level share of the non-negative excess (actual minus expected claims, floored at zero), shown with the cumulative Pareto curve — a measurement of size, deliberately with no p-value."],
  ["recovery", "IP termination against the assumed curves",
   "Whether IP terminations are running at the rate the bundle's assumed recovery curves predict — in total, over the years, and for each diagnosis the curves are keyed on.",
   "The level and trend machinery re-applied to claim-year exposure: dispersion-corrected Poisson deviance on the overall recovery A/E, Theil–Sen/Mann–Kendall drift over the years, and one-sample tests per diagnosis."],
  ["coverage", "Pricing coverage of the assumption tables",
   "How much of the Expected side was priced from the assumption tables as opposed to extrapolated from them — which sets how much weight every other finding here can carry.",
   "Exposure-weighted share of the Expected side priced on the assumption tables versus clamped at their edges or defaulted off them, plus the unmatched-claims share — a caveat on evidence quality, not a test of the experience."],
];

const _WHAT = {
  0: "**What this tab does.** Statistical models run over the current view to identify the insights worth investigating; this tab keeps only the findings the screen judged **material** — worst and biggest first, each with its chart. Everything else is on **Other results**.",
  1: "**What this tab does.** Statistical models run over the current view to identify the insights worth investigating; this tab is the rest of the picture — watch items, context, and the tests that ran and came back clean — so an empty page can be told apart from an untested one. The headline results are on **Calculated findings**.",
  2: "**What this tab does.** The machinery page: which detectors ran, how long each took, any that failed, and the raw stored report.",
};

// ---------------------------------------------------------------- presentation maps
const _TOPICS = {
  shape: "What shape the deviation has",
  level: "Sitting against the assumption",
  trend: "Movement across the window",
  changepoint: "Movement across the window",
  period_shift: "Movement across the window",
  hypothesis: "Does the assumption's shape fit",
  factor_outlier: "Where the excess sits",
  concentration: "Where the excess sits",
  evidence: "What this data can support",
  coverage: "What this data can support",
  lapse: "Terminations",
  recovery: "Recovery experience",
};
const _TOPIC_ORDER = [
  "What shape the deviation has",
  "Sitting against the assumption",
  "Movement across the window",
  "Recovery experience",
  "Does the assumption's shape fit",
  "Where the excess sits",
  "Terminations",
  "What this data can support",
];
const _INSIGHT = {
  level: "Level against assumption",
  trend: "Drift across the window",
  changepoint: "Best single break",
  period_shift: "First half against second",
  shape: "Shape of the deviation",
  hypothesis: "Assumed shape tested",
  concentration: "Where the excess sits",
  factor_outlier: "Level standing out in its line",
  evidence: "What the data can support",
  coverage: "Pricing coverage",
  recovery: "Termination against the assumed curve",
  lapse: "Policy terminations",
};
const _SHAPE_WORDS = { drift: "drift", trend: "drift", shock: "spike", break: "step", step: "step", spike: "spike" };

const g4g = (v) => (v == null ? "—" : String(Number(Number(v).toPrecision(4))));
const pct0 = (v) => `${(v * 100).toFixed(0)}%`;
const signedClaims = (v) => `${v > 0 ? "+" : ""}${Math.round(v).toLocaleString("en-AU")}`;

export const sevOf = (f) => f.finalSeverity || f.severity;
export const sevColour = (f) => _RULE_COLOUR[sevOf(f)] || "#b0b7bd";

function oneLine(size) {
  if (!size) return "";
  const bits = [];
  if (size.excess_claims != null) bits.push(`${signedClaims(size.excess_claims)} claims`);
  if (size.share_of_expected != null) bits.push(`${(size.share_of_expected * 100).toFixed(1)}% of expected`);
  if (size.exposure != null) bits.push(`${fmtInt(size.exposure)} ${size.exposure_unit || ""}`.trim());
  if (size.money != null) bits.push(`${fmtInt(size.money)} ${size.money_basis || ""}`.trim());
  return bits.join(" · ");
}

// ---------------------------------------------------------------- small helpers
function _lineAndCut(f) {
  const subject = String(f.subject || "");
  const measure = String(f.measure || "") || subject.split(" · ")[0];
  let cut;
  if (subject.includes(" · ")) cut = subject.split(" · ")[1];
  else {
    const dim = String((f.statistics || {}).dimension || "");
    const level = String((f.statistics || {}).level || "");
    cut = dim && level ? `${dim} = ${level}` : (dim || "Overall");
  }
  return [measure || subject || "All", cut];
}

function _studyWindow(store) {
  const s = store || {};
  const start = s.cfg?.study_start || s.bundle?.meta?.study_start;
  const end = s.cfg?.study_end || s.bundle?.meta?.study_end;
  if (!start || !end) return "";
  return `${String(start).slice(0, 4)} → ${String(end).slice(0, 4)}`;
}

function _period(f, store) {
  const st = f.statistics || {};
  for (const [first, last] of [["first_year", "last_year"], ["window_first_year", "window_last_year"]]) {
    if (st[first] && st[last]) return `${st[first]} → ${st[last]}`;
  }
  if (st.break_year) return `break at ${st.break_year}`;
  for (const key of ["terminations_window", "expected_window"]) {
    const value = st[key];
    if (typeof value === "string" && value.trim() && !value.trim().replace(".", "").match(/^\d+$/)) return value.trim();
  }
  if (st.midpoint_year) return `either side of ${st.midpoint_year}`;
  if (st.years_tested) return `${st.years_tested} years tested`;
  return _studyWindow(store) || "whole window";
}

function _sign(value, up, down) {
  const v = Number(value || 0);
  return Number.isNaN(v) ? up : (v > 0 ? up : down);
}

function _phrase(f) {
  const st = f.statistics || {};
  const d = f.detector;
  if (d === "level" || d === "factor_outlier" || d === "recovery") {
    const reference = st.book_ae != null ? st.book_ae : 1.0;
    const ae = st.ae;
    const side = _sign((ae != null && reference != null) ? ae - reference
      : ((f.size && f.size.excess_claims) || 0), "above", "below");
    const word = { level: "level", factor_outlier: "level", recovery: "termination" }[d];
    const tail = { level: "assumption", factor_outlier: "the book", recovery: "the assumed curve" }[d];
    return `${word} ${side} ${tail}`;
  }
  if (d === "trend") return `drift ${_sign(st.slope_per_year, "up", "down")}`;
  if (d === "shape") {
    const shape = _SHAPE_WORDS[String(st.shape || "").split(" ")[0]] || String(st.shape || "shape");
    return `${shape} ${_sign(st.magnitude != null ? st.magnitude : (st.magnitude_pct != null ? st.magnitude_pct : 1), "up", "down")}`;
  }
  if (d === "changepoint") {
    return `break ${_sign(Number(st.ae_after ?? 1) - Number(st.ae_before ?? 1), "up", "down")} at ${st.break_year ?? "?"}`;
  }
  if (d === "period_shift") return `second half ${_sign(Number(st.late_ae ?? 1) - Number(st.early_ae ?? 1), "higher", "lower")}`;
  if (d === "concentration") {
    const share = Number(st.top3_share || 0);
    return share >= 0.5 ? "excess concentrated in a few levels" : "excess spread across levels";
  }
  if (d === "evidence") {
    return Number(st.claims_over_requirement || 0) >= 1
      ? "claims above the full-credibility requirement"
      : "short of the full-credibility requirement";
  }
  if (d === "coverage") return `${Number(st.share_off_table || 0).toFixed(2)}% of exposure sits off the pricing table`;
  if (d === "hypothesis") return "assumed shape does not fit";
  return _INSIGHT[d] || d.replace("_", " ");
}

function _yearsOf(f, store) {
  const st = f.statistics || {};
  for (const [first, last] of [["first_year", "last_year"], ["window_first_year", "window_last_year"]]) {
    if (st[first] && st[last]) return `${st[first]} to ${st[last]}`;
  }
  if (st.early_years && st.late_years) return `${st.early_years} against ${st.late_years}`;
  if (st.break_year) return "";
  for (const key of ["terminations_window", "expected_window"]) {
    const value = st[key];
    if (typeof value === "string" && value.trim() && !value.trim().replace(".", "").match(/^\d+$/)) return value.trim();
  }
  return (_studyWindow(store) || "whole window").replace(" → ", " to ");
}

export function _plain(f, store) {
  const [measure, cut] = _lineAndCut(f);
  const cutText = String(cut).toLowerCase() === "overall" ? "overall" : String(cut);
  return `**${measure}** ${cutText} ${_phrase(f)} ${_yearsOf(f, store)}`.trim();
}

function _weight(f) {
  const size = f.size;
  if (!size) return 0.0;
  for (const v of [size.excess_claims, size.share_of_expected, size.exposure]) {
    if (v != null) return Math.abs(Number(v));
  }
  return 0.0;
}

function _biggest(report) {
  const sized = report.findings.filter((f) => f.size && f.size.excess_claims != null);
  if (!sized.length) return "—";
  const worst = sized.reduce((a, b) => (Math.abs(b.size.excess_claims) > Math.abs(a.size.excess_claims) ? b : a));
  return signedClaims(worst.size.excess_claims);
}

// ---------------------------------------------------------------- ranking and cards
const TIER = { [MATERIAL]: 2, [WATCH]: 1, [INFO]: 0 };
function rankFindings(report) {
  const sorted = report.findings.slice().sort((a, b) =>
    TIER[sevOf(b)] - TIER[sevOf(a)] || _weight(b) - _weight(a) || String(a.id).localeCompare(String(b.id)));
  const rank = new Map();
  sorted.forEach((f, i) => rank.set(f.id, sorted.length - i));
  return rank;
}

function _cards(visible, rank) {
  const grouped = new Map();
  for (const f of visible) {
    const key = `${_TOPICS[f.detector] || "Other"}|${f.measure}`;
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(f);
  }
  const cards = [];
  for (const [key, items] of grouped) {
    const topic = key.slice(0, key.lastIndexOf("|"));
    const measure = key.slice(key.lastIndexOf("|") + 1);
    // Python ranks cards by the severity tier of the card's worst finding
    // (max(item.rank) = SEVERITY_ORDER), not by list position.
    const rmax = Math.max(...items.map((f) => TIER[sevOf(f)] ?? 0));
    cards.push({
      topic, measure, rank: rmax,
      findings: items.slice().sort((a, b) => ((TIER[sevOf(b)] ?? 0) - (TIER[sevOf(a)] ?? 0)) || String(a.detector).localeCompare(String(b.detector))),
      weight: Math.max(...items.map(_weight)),
    });
  }
  const order = new Map(_TOPIC_ORDER.map((n, i) => [n, i]));
  return cards.sort((a, b) => b.rank - a.rank || (order.get(a.topic) ?? 90) - (order.get(b.topic) ?? 90) || b.weight - a.weight || String(a.measure).localeCompare(String(b.measure)));
}

// ---------------------------------------------------------------- figure identity
function _graphKey(f) {
  const detail = f.detail;
  if (!detail) return null;
  let payload;
  if (detail.plot && Object.keys(detail.plot).length) {
    const spec = { ...detail.plot };
    delete spec.title;
    payload = { plot: spec, rows: detail.rows };
  } else if (detail.rows && detail.rows.length) {
    payload = { columns: detail.columns, rows: detail.rows, source: detail.source };
  } else return null;
  try { return JSON.stringify(payload); } catch { return null; }
}

function _graphBlocks(findings) {
  const keyed = findings.map((f) => [f, _graphKey(f)]);
  const counts = {};
  for (const [, k] of keyed) if (k) counts[k] = (counts[k] || 0) + 1;
  const blocks = [];
  const claimed = new Set();
  for (const [f, k] of keyed) {
    if (!k || counts[k] < 2) blocks.push([f]);
    else if (!claimed.has(k)) {
      claimed.add(k);
      blocks.push(keyed.filter(([, kk]) => kk === k).map(([ff]) => ff));
    }
  }
  return blocks;
}

// ---------------------------------------------------------------- evidence charts
export function DetailChart({ detail, color }) {
  const spec = detail && detail.plot;
  if (!spec || !Object.keys(spec).length || !detail.rows || !detail.rows.length) return null;
  const kind = String(spec.kind || "");
  try {
    if (kind === "series" || kind === "step") {
      const band = spec.band || {};
      const data = detail.rows
        .map((r) => ({
          Year: Number(r[spec.x]), AERatio: Number(r[spec.y?.key]),
          LowerCI: band.lower ? r[band.lower] : null, UpperCI: band.upper ? r[band.upper] : null,
          Fitted: spec.y2 ? r[spec.y2.key] : null,
          ClaimCount: r.claims, ExpectedClaims: r.expected_claims != null ? r.expected_claims : r.expected,
        }))
        .filter((d) => Number.isFinite(d.Year) && Number.isFinite(d.AERatio));
      if (!data.length) return null;
      const title = (spec.y && spec.y.label) || "";
      if (spec.y2 && data.some((d) => Number.isFinite(Number(d.Fitted)))) {
        return <MultiLine title={title} parity={spec.reference_y ?? 1.0} series={[
          { name: String((spec.y && spec.y.label) || "observed"), color, points: data.map((d) => ({ x: d.Year, y: d.AERatio })) },
          { name: String(spec.y2.label || "fitted"), color: "var(--dim)", points: data.filter((d) => Number.isFinite(Number(d.Fitted))).map((d) => ({ x: d.Year, y: Number(d.Fitted) })) },
        ]} />;
      }
      return <LineBand rows={data} title={title} color={color}
        segments={(spec.segments || []).filter((s) => s && s.y != null)}
        markers={(spec.markers || []).filter((m) => m && m.x != null)} />;
    }
    if (kind === "bars" || kind === "pareto" || kind === "interval") {
      const band = spec.band || {};
      let rows = detail.rows.map((r) => ({
        label: String(r[spec.x]), value: r[spec.y?.key] == null ? null : Number(r[spec.y.key]),
        lo: band.lower ? r[band.lower] : null, hi: band.upper ? r[band.upper] : null,
      }));
      // Relevant-level focus: a factor finding is about one dimension (Diagnosis, State…),
      // so the picture draws that dimension's levels and stops sprawling across every factor
      // in the cut — 28 bars read as noise. The full screening stays in the evidence table.
      let title = spec.y?.label || "";
      const total = rows.length;
      if (spec.focus_dimension && spec.focus_dimension !== "None") {
        const pre = spec.focus_dimension + " = ";
        const same = rows.filter((r) => r.label.startsWith(pre));
        if (same.length >= 2) {
          // The title already names the dimension — "Diagnosis = Mental Health" on every
          // bar is a third of the label spent saying what the caption said.
          rows = same.map((r) => ({ ...r, label: r.label.slice(pre.length) }));
          title += ` — ${spec.focus_dimension} levels (${total} screened, table below)`;
        }
      }
      if (rows.length > 14) { rows = rows.slice(0, 14); title += ` — first 14 of ${total}, rest in the table`; }
      return <BarAE rows={rows} title={title} color={color} />;
    }
  } catch { /* a bad spec must not take the slide down */ }
  return null;
}

export function DetailTable({ detail }) {
  if (!detail || !detail.rows || !detail.rows.length) {
    return detail && detail.note ? <Note>{detail.note}</Note> : null;
  }
  const cols = (detail.columns && detail.columns.length
    ? detail.columns.filter((c) => c.key in detail.rows[0])
    : Object.keys(detail.rows[0]).map((key) => ({ key, label: key.replace(/_/g, " ") }))
  ).map((c) => ({
    key: c.key, label: c.label || c.key, num: false,
    fmt: c.decimals != null && c.decimals > 0 ? ((v) => (v == null ? "—" : Number(v).toFixed(c.decimals))) : undefined,
  }));
  const bits = [];
  if (detail.source) bits.push(`Source: \`${detail.source}\``);
  if (detail.rows_total != null && detail.rows_total > detail.rows.length) bits.push(`showing ${fmtInt(detail.rows.length)} of ${fmtInt(detail.rows_total)} rows`);
  if (detail.note) bits.push(detail.note);
  return (
    <>
      <DataTable rows={detail.rows} cols={cols} />
      {bits.length ? <Note>{bits.join(" · ")}</Note> : null}
    </>
  );
}

// ---------------------------------------------------------------- statistic wording (_format.py)
const _PRIORITY = [
  "p_null_calibrated", "calibrated_p", "null_watch_floor", "null_material_floor",
  "null_maximum", "graded_by",
  "chi2_within_year", "df_within_year", "cells_thin_share",
  "shape_disagreement", "folded_into", "folded_evidence",
  "ae_vs_line", "deviance_vs_line", "expected_vs_line", "excess_vs_line",
  "p_value", "mann_kendall_p", "p_vs_parity", "p_vs_rest_of_book",
  "ae", "lower_ci", "upper_ci", "book_ae",
  "claims", "expected_claims", "excess_claims", "person_years", "credibility_z",
];
const _STAT_LABELS = {
  ae: ["A/E ratio", "actual ÷ expected"], lower_ci: ["Interval lower", ""], upper_ci: ["Interval upper", ""],
  interval_excludes_parity: ["Interval excludes 1.00", ""], interval_and_test_agree: ["Interval and test agree", ""],
  claims: ["Actual claims", ""], expected_claims: ["Expected claims", "priced from the bundle's tables"],
  excess_claims: ["Off assumption", "actual − expected, in claims"],
  person_years: ["Exposure", "policy-years unless stated otherwise"],
  credibility_z: ["Credibility Z", "1.00 = full credibility"], deviance: ["Deviance", "Poisson deviance statistic"],
  chi_squared: ["χ²", ""], chi2_per_dof: ["χ² per degree of freedom", "1.00 means no departure at all"],
  cohens_w: ["Effect size (Cohen's w)", "size of the departure, independent of cell count"],
  detectable_w: ["Smallest detectable effect", "anything smaller than this could not be seen"],
  degrees_of_freedom: ["Degrees of freedom", ""], cells_used: ["Cells in the test", ""],
  cells_excluded: ["Cells excluded", ""], share_excluded: ["Share of cells excluded", ""],
  numerator_basis: ["Claim basis", ""], rejected: ["Shape rejected", ""],
  p_value: ["p-value", "probability of a departure this big if the assumption were right"],
  p_null_calibrated: ["p vs this line's own noise", "share of simulated shapeless decades that reached this far"],
  calibrated_p: ["p vs this line's own noise", "share of simulated shapeless decades that found a shape this good"],
  graded_by: ["Verdict judged against", ""],
  null_watch_floor: ["A shapeless line reaches (5% of decades)", ""],
  null_material_floor: ["A shapeless line reaches (0.5% of decades)", ""],
  null_maximum: ["Best of the shapeless decades", ""], null_draws: ["Shapeless decades simulated", ""],
  materiality_effect: ["Claim size", "in this claim's own units — A/E deviation, ratio, total drift"],
  materiality_excess_claims: ["Worth", "claims", "the excess this claim is asserting"],
  materiality_coverage_share: ["Share of its line", "how much of the line this claim speaks for"],
  materiality_family_tests: ["Tests on this line", "how many bites the line had at a claim"],
  materiality_family_alpha: ["Per-test α after the line's own multiplicity", "Šidák across the line's tests"],
  materiality_withheld: ["Withheld as immaterial", "the bar this departed departure failed"],
  materiality_passes: ["Cleared the materiality bars", "1 = claimed, 0 = reported as context"],
  expected_vs_line: ["Expected if it moved with its line", "re-priced by the line's own yearly A/E"],
  ae_vs_line: ["A/E vs its own line", ""], excess_vs_line: ["Excess vs its own line", "claims"],
  claims_tested: ["Claims tested", "within the line's window"],
  coverage_vs_line: ["Coverage of the level", "share of its expectation inside the line's years"],
  years_tested: ["Years tested", ""],
  deviance_vs_line: ["Deviance vs its own line", "the test statistic; the two floors beside it say what this line's noise reaches"],
  p_vs_parity: ["p vs assumption", "context only: includes the line's own movement"],
  folded_into: ["Folded into", ""], folded_evidence: ["Evidence folded in", ""], folded_claims: ["Evidence folded in", ""],
  shape_disagreement: ["Contradicts its own shape card", ""],
  withheld_from: ["Claimed as", "the tier it was before the materiality gate withheld it"],
  dispersion_phi: ["Dispersion φ", "what this line's deviances were divided by"],
  alpha: ["Significance level α", "the line p must fall under"],
  alpha_used: ["Significance level α", "the line p must fall under"],
  slope_per_year: ["Trend per year", "change in A/E per year"], total_change: ["Total change over window", ""],
  slope_lower: ["Trend interval lower", ""], slope_upper: ["Trend interval upper", ""],
  mann_kendall_tau: ["Mann–Kendall τ", "−1 to +1; how consistently it moves one way"],
  mann_kendall_p: ["Mann–Kendall p-value", ""], first_year_ae: ["First year A/E", ""], last_year_ae: ["Last year A/E", ""],
  years_observed: ["Years observed", ""], years_dropped_by_min_cohort: ["Years dropped as too thin", ""],
  sensitive_years: ["Verdict flips without these years", "delete this year and the answer changes"],
  worst_year: ["Year the verdict leans on", ""], worst_year_p: ["p-value without that year", ""],
  break_year: ["Break year", ""], ae_before: ["A/E before the break", ""], ae_after: ["A/E after the break", ""],
  ratio_shift: ["Shift at the break", ""], early_ae: ["First half A/E", ""], late_ae: ["Second half A/E", ""],
  early_years: ["First half", ""], late_years: ["Second half", ""],
  ratio_late_over_early: ["Second half ÷ first half", ""], dimension: ["Factor", ""], level: ["Level", ""],
  book_ae: ["Whole line A/E", ""], deviation_from_book: ["Off the line by", ""],
  p_vs_rest_of_book: ["p vs rest of the line", ""], ratio_vs_rest_of_book: ["vs rest of the line", ""],
  levels_screened: ["Levels screened to find this", "testing many levels finds extremes by chance"],
  gini_of_excess: ["Concentration (Gini)", "0 = spread evenly, 1 = all in one place"],
  top3_share: ["Top 3 levels' share", ""], total_excess_claims: ["Total excess claims", ""],
  largest_level: ["Largest single level", ""], lapse_share: ["Policies lapsed", ""],
  mean_annualised_lapse_rate: ["Mean annual lapse rate", ""], policies_attached: ["Policies attached", ""],
  policies_lapsed: ["Policies lapsed", ""], median_duration_at_lapse_years: ["Median years to lapse", ""],
  full_credibility_claims: ["Claims needed for full credibility", ""],
  claims_over_requirement: ["Claims vs that requirement", ""], interval_half_width: ["Interval half-width", ""],
  relative_precision: ["Precision of the A/E", ""],
  share_off_table: ["Exposure priced off-table", "priced by clamping, not from the tables"],
  share_unmatched: ["Claims unmatched", ""], terminations: ["Terminations", ""],
  expected_terminations: ["Expected terminations", ""],
  disabled_claim_years: ["Disabled claim-years", "NOT comparable with policy-years"],
  observed_rate: ["Observed rate", ""], assumption_rate: ["Assumed rate", ""], exposure_unit: ["Exposure unit", ""],
  significant: ["Significant", ""], duplicates: ["Also reported by", ""],
  versus_book_chi_squared: ["χ² vs rest of the line", ""], versus_book_p_value: ["p vs rest of the line", ""],
};
const _PERCENT_HINTS = ["share", "precision", "lapse_share", "lapse_rate", "share_of"];
const _P_KEYS = ["p_value", "mann_kendall_p", "p_vs_parity", "p_vs_rest_of_book", "worst_year_p"];
const _prettify = (k) => k.replace(/_/g, " ").trim().replace(/^./, (c) => c.toUpperCase());

function statText(key, value, alpha) {
  if (value == null) return "not available";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (Array.isArray(value)) return value.length ? value.map(String).join(", ") : "none";
  if (typeof value === "object") {
    const ks = Object.keys(value);
    return ks.length ? ks.map((k) => `${k}=${value[k]}`).join(", ") : "none";
  }
  const number = Number(value);
  if (Number.isNaN(number)) return String(value);
  if (!Number.isFinite(number)) return "not available";
  if (_P_KEYS.includes(key)) {
    const shown = number < 1e-4 ? number.toExponential(2) : number.toFixed(4);
    return `${shown}  (${number < alpha ? "under α" : "above α"} = ${g4g(alpha)})`;
  }
  if (key === "interval_excludes_parity" || key.endsWith("_ci")) return number.toFixed(3);
  if (_PERCENT_HINTS.some((h) => key.includes(h))) return `${(number * 100).toFixed(1)}%`;
  if (key.startsWith("ae") || key.endsWith("_ae") || key === "ratio_shift" || key === "deviation_from_book") return number.toFixed(3);
  if (["credibility_z", "gini_of_excess", "chi2_per_dof", "cohens_w", "detectable_w"].includes(key)) return number.toFixed(3);
  if (Math.abs(number) >= 1000) return Math.round(number).toLocaleString("en-AU");
  if (Number.isInteger(number)) return number.toLocaleString("en-AU");
  return String(Number(number.toPrecision(4)));
}

function formatStatistics(f, alpha, confidence) {
  const stats = f.statistics || {};
  const useAlpha = Number(stats.alpha || stats.alpha_used || alpha);
  const keys = _PRIORITY.filter((k) => k in stats)
    .concat(Object.keys(stats).filter((k) => !_PRIORITY.includes(k)).sort());
  const out = [];
  for (const key of keys) {
    const entry = _STAT_LABELS[key] || [_prettify(key), ""];
    const label = entry[0];
    const hint = entry.slice(1).filter(Boolean).join(" ");
    if (!label) continue;
    out.push([label, statText(key, stats[key], useAlpha), hint]);
  }
  return out;
}

function crossCheckWarning(f) {
  if (f.cross_check === false) {
    return "The confidence interval and the significance test disagree, so this finding does not claim the experience is off its assumption. Treat it as a defect to investigate, not as a result.";
  }
  if (f.cross_check == null && f.kind === "test") return "No independent check was available for this figure.";
  return "";
}

function kindLine(f, alpha) {
  if (f.kind === "descriptive") return "Descriptive — measured, not tested. Nothing here is significant or not.";
  if (f.kind === "caveat") return "Caveat about the evidence — it weakens other findings rather than describing experience.";
  if (f.kind === "test") return `Tested against α = ${g4g(alpha)} — p-value below α means the data rejects the assumption.`;
  return "";
}

// ---------------------------------------------------------------- findings tabs
function FindingDetail({ f, report, store }) {
  const meta = [_LABELS_SEV[sevOf(f)] || sevOf(f), `\`${f.detector}\``, KIND_LABEL[f.kind] || f.kind];
  if (oneLine(f.size)) meta.push(oneLine(f.size));
  if (f.tests_run > 1) meta.push(`${f.tests_run} tests behind this`);
  const claim = kindLine(f, report.banner.alpha);
  const numbers = formatStatistics(f, report.banner.alpha, report.banner.confidence_level);
  const frames = store?.frames || {};
  const dup = (f.statistics || {}).duplicates;
  return (
    <details className="eid-exp">
      <summary>{`Details — ${_INSIGHT[f.detector] || f.detector}`}</summary>
      <div className="exp-body">
        <MD text={`**What was found** — ${f.headline}`} />
        <Note>{meta.join(" · ")}</Note>
        {f.what_it_tests ? <Note>{"Asking: " + f.what_it_tests}</Note> : null}
        {claim ? <Note>{claim}</Note> : null}
        <MD text={`**The numbers** · ${pct0(report.banner.confidence_level)} interval`} />
        <ul className="eid-audit">
          {numbers.map(([label, text, hint], i) => (
            <li key={i}><b>{label}</b> — {text}{hint ? <i> ({hint})</i> : null}</li>
          ))}
        </ul>
        {!(f.detail && f.detail.rows && f.detail.rows.length) ? (
          <Note>This finding has no per-row evidence behind it — it is a single calculated figure. The method below names what it did use.</Note>
        ) : null}
        {f.detail && f.detail.rows && f.detail.rows.length ? (
          <Expander title={`Evidence rows (${fmtInt(f.detail.rows.length)})`}>
            <DetailTable detail={f.detail} />
          </Expander>
        ) : null}
        {f.method ? <MD text={`**How it was calculated** — ${f.method}`} /> : null}
        {f.evidence && f.evidence.length ? (
          <MD text={"**Source frames** — " + f.evidence.map((e) => `\`${e}\``).join(", ")} />
        ) : null}
        {f.evidence && f.evidence.length ? f.evidence.map((reference) => {
          const [key, , cell] = String(reference).split(":");
          const frame = frames[key];
          if (!Array.isArray(frame) || !frame.length) return null;
          const excerpt = cell && frame[0].Benefit != null
            ? (frame.filter((r) => String(r.Benefit) === cell).slice(0, 8))
            : frame.slice(0, 8);
          if (!excerpt.length) return null;
          const cols = Object.keys(excerpt[0]).map((k) => ({ key: k, label: k, num: false }));
          return (
            <div key={reference}>
              <Note>{`\`${reference}\` — ${fmtInt(frame.length)} rows, first ${excerpt.length}:`}</Note>
              <DataTable rows={excerpt} cols={cols} />
            </div>
          );
        }) : null}
        {dup ? <Note>{`Same fact as \`${dup}\` — restated on this line's own basis.`}</Note> : null}
        <MD text="**Raw values**" />
        <pre className="eid-pre">{JSON.stringify(f.statistics, null, 2)}</pre>
      </div>
    </details>
  );
}

function SensitivityNote({ f }) {
  const flips = (f.statistics || {}).sensitive_years;
  if (!flips || !flips.length) return null;
  const worst = (f.statistics || {}).worst_year;
  const extra = worst != null && !flips.includes(worst) ? ` The largest move comes from deleting ${worst}.` : "";
  return <Warn>{`Deleting ${flips.join(", ")} changes this verdict.${extra} The verdict does not rest on one year — but it is one year away from resting on it.`}</Warn>;
}

export function FindingLine({ f, store }) {
  return (
    <div style={{ borderLeft: `4px solid ${_RULE_COLOUR[sevOf(f)] || "#b0b7bd"}`, paddingLeft: ".7rem", margin: ".6rem 0 .2rem 0", fontSize: "1.02rem" }}>
      <MD text={_plain(f, store)} />
    </div>
  );
}

// What the repeated model samplings agree on, indexed by the calculated findings
// each claim cites: the statistical card can then say "the model independently
// landed here too" without the reviewer having added anything yet. Cached by
// (recordings, view) — rebuilding costs one pass over the recorded samplings.
let _consIndex = { key: "", map: new Map() };
function consensusByFinding(store) {
  let raw = "";
  try { raw = localStorage.getItem("eid.recs") || ""; } catch { return _consIndex.map; }
  if (!raw || !store || !store.stats) return _consIndex.map;
  const key = raw.length + "|" + String((store.stats.banner && store.stats.banner.key) || "") + "|" + String(store.measure || "") + "|" + String(store.factor || "");
  if (_consIndex.key === key) return _consIndex.map;
  const map = new Map();
  try {
    const s = JSON.parse(raw);
    const batches = (s.runs || []).filter((r) => r.ok && r.recommendations).map((r) => assembleItems(r.recommendations, store.stats));
    if (batches.length) {
      for (const c of buildClaims(batches, null, store.stats)) {
        for (const fd of resolveCitations(c.citations, store.stats)) {
          if (!map.has(fd.id)) map.set(fd.id, { count: c.count, total: c.total, identity: c.identity, subject: c.subject });
        }
      }
    }
  } catch { /* a torn recording must not take the slide down */ }
  _consIndex = { key, map };
  return map;
}

function FindingTail({ f, report, store }) {
  const warning = crossCheckWarning(f);
  // Port of _render_comment's knowledge block: the report button on every finding,
  // bound to the bundle's content hash, plus the backlink when curated advice cites
  // this finding — the numbers half and the commentary half of one insight.
  const { dataSha, fingerprint } = dataIdentity(store.bundle);
  const advice = adviceForFinding(f.id, dataSha);
  return (
    <>
      {warning ? <Warn>{warning}</Warn> : null}
      <SensitivityNote f={f} />
      <FindingDetail f={f} report={report} store={store} />
      <KnowledgeToggle
        kind={STAT} refId={f.id} dataSha={dataSha} fingerprint={fingerprint}
        scope={String(store.measure || "")} factor={String(store.factor || "")}
        subject={String(f.subject || f.measure || "")} headline={f.headline || ""}
      />
      {advice.length ? (
        <Note>🤖 A model recommendation for this same insight is already in the report knowledge base — it will appear as labelled commentary beside these numbers, not as a second finding.</Note>
      ) : consensusByFinding(store).get(f.id) ? (() => { const c = consensusByFinding(store).get(f.id); return (
        <Note>{`🤖 The LLM Recommendations tab independently reached this same insight — the samplings stated it ${c.count} of ${c.total} times (“${c.subject}: ${c.identity}”).`}</Note>
      ); })() : null}
    </>
  );
}

function FindingComment({ f, report, store }) {
  return (
    <>
      <FindingLine f={f} store={store} />
      <FindingTail f={f} report={report} store={store} />
    </>
  );
}

function FindingOne({ f, report, store }) {
  const colour = _RULE_COLOUR[sevOf(f)] || "#b0b7bd";
  return (
    <div className="eid-finding">
      <FindingLine f={f} store={store} />
      {f.detail && f.detail.plot && Object.keys(f.detail.plot).length ? <DetailChart detail={f.detail} color={colour} />
        : f.detail && f.detail.rows && f.detail.rows.length ? <DetailTable detail={f.detail} /> : null}
      <FindingTail f={f} report={report} store={store} />
    </div>
  );
}

function FindingShared({ findings, report, store }) {
  const colour = _RULE_COLOUR[sevOf(findings[0])] || "#b0b7bd";
  const first = findings[0];
  return (
    <div className="eid-finding">
      {findings.map((f) => <FindingComment key={f.id} f={f} report={report} store={store} />)}
      <Note>{`The ${findings.length} results above share this one figure.`}</Note>
      {first.detail && first.detail.plot && Object.keys(first.detail.plot).length
        ? <DetailChart detail={first.detail} color={colour} />
        : first.detail && first.detail.rows && first.detail.rows.length ? <DetailTable detail={first.detail} /> : null}
    </div>
  );
}

function FindingCard({ card, report, store }) {
  const found = card.findings.filter((f) => f.found !== false);
  const quiet = card.findings.filter((f) => f.found === false);
  const tests = card.findings.reduce((a, f) => a + Math.max(1, f.tests_run || 1), 0);
  return (
    <div className="eid-box">
      <h4 style={{ margin: ".2rem 0" }}>{`${card.topic} — ${card.measure}`}</h4>
      <Note>{`${found.length} supporting result${found.length !== 1 ? "s" : ""} · ${tests} test${tests !== 1 ? "s" : ""} run to get here`}</Note>
      {_graphBlocks(found).map((block, i) => block.length === 1
        ? <FindingOne key={i} f={block[0]} report={report} store={store} />
        : <FindingShared key={i} findings={block} report={report} store={store} />)}
      {quiet.length ? (
        <Note>{`Nothing to report on this line — ${quiet.map((f) => _INSIGHT[f.detector] || f.detector.replace("_", " ")).join(", ")} came back inside noise.`}</Note>
      ) : null}
    </div>
  );
}

function CleanTests({ quiet, store }) {
  if (!quiet.length) return null;
  const rows = quiet.map((f) => {
    const [line, cut] = _lineAndCut(f);
    return { Line: line, Cut: cut, Question: _INSIGHT[f.detector] || f.detector.replace("_", " "), Period: _period(f, store) || "—", Tests: Math.max(1, f.tests_run || 1) };
  });
  return (
    <Expander title={`Tests that came back clean (${quiet.length})`}>
      <Note>These ran properly and found nothing beyond noise. They are listed so that an empty page above is not mistaken for an untested one.</Note>
      <DataTable rows={rows} cols={[
        { key: "Line", label: "Line", num: false }, { key: "Cut", label: "Cut", num: false },
        { key: "Question", label: "Question", num: false }, { key: "Period", label: "Period", num: false },
        { key: "Tests", label: "Tests" },
      ]} />
    </Expander>
  );
}

function FindingsTab({ report, store, scope }) {
  const inScope = scope === "material" ? [MATERIAL] : [WATCH, INFO];
  const counts = report.banner.counts || { material: 0, watch: 0, info: 0 };
  const rank = useMemo(() => rankFindings(report), [report]);
  const visible = report.findings.slice()
    .filter((f) => inScope.includes(sevOf(f)))
    .sort((a, b) => (rank.get(b.id) || 0) - (rank.get(a.id) || 0));
  const cards = _cards(visible, rank);
  return (
    <>
      {scope === "material" ? (
        <>
          <div className="eid-metrics">
            <div className="eid-metric" title="Separate results for this view. Not the same as separate facts: one deterioration can be found by five different tests.">
              <div className="lbl">Findings</div><div className="val">{report.findings.length}</div>
            </div>
            <div className="eid-metric" title={`Tested findings with p below α/10 = ${g4g(report.banner.alpha / 10)}, or a size band this much above ordinary for descriptive ones. Read alongside Size.`}>
              <div className="lbl">Material</div><div className="val">{counts.material}</div>
            </div>
            <div className="eid-metric" title={`Tested findings with p below α = ${g4g(report.banner.alpha)}, or a mid-sized descriptive result, or a finding whose two checks disagreed.`}>
              <div className="lbl">Watch</div><div className="val">{counts.watch}</div>
            </div>
            <div className="eid-metric" title="Measured, or an explicit 'no signal'. Silence here is not the same as absence — these are the tests that ran and came back clean.">
              <div className="lbl">Context</div><div className="val">{counts.info}</div>
            </div>
            <div className="eid-metric" title="The biggest finding in claim terms. Severity says how sure the screen is; this says how much it moves.">
              <div className="lbl">Size of largest</div><div className="val">{_biggest(report)}</div>
            </div>
          </div>
          <Note>
            {`${counts.material} material · ${counts.watch} watch · ${counts.info} context from ${report.banner.detectors_run.length} detectors · **${fmtInt(report.testsRun)} tests at α = ${g4g(report.banner.alpha)}** (a book that matched its assumption exactly would still produce about ${g4g(report.banner.expected_by_chance)} of these by chance).`}
          </Note>
        </>
      ) : (
        <Note>
          {`**${(counts.watch || 0) + (counts.info || 0)}** results the screen did not judge material — ${counts.watch} watch, ${counts.info} context — of ${report.findings.length} in the run. The **${counts.material}** material ones are on the **Calculated findings** tab. Each row below is one line and its chart — results drawn from the same figure are listed together, one after another, above the single figure they share — and opening a row gives the figures, the method and the rows.`}
        </Note>
      )}
      <hr className="hair" />
      {!visible.length ? (
        <Info>{scope !== "material"
          ? "Nothing here the screen judged watch or context."
          : "No finding on this view reached the material threshold. The other results are on the **Other results** tab."}</Info>
      ) : (
        <>
          {scope === "material" ? (
            <Note>{visible.length < report.findings.length
              ? `**${visible.length} material**, worst and biggest first. The other ${report.findings.length - visible.length} are on the **Other results** tab.`
              : `All ${report.findings.length} findings, worst and biggest first.`}</Note>
          ) : null}
          {cards.map((c, i) => <FindingCard key={i} card={c} report={report} store={store} />)}
          {scope !== "material" ? <CleanTests quiet={visible.filter((f) => f.found === false)} store={store} /> : null}
        </>
      )}
    </>
  );
}

// ---------------------------------------------------------------- detectors tab
function DetectorsTab({ report, store }) {
  const per = {};
  for (const f of report.findings) {
    const b = per[f.detector] || (per[f.detector] = { total: 0, material: 0, watch: 0, kinds: new Set(), tests: 0 });
    b.total += 1; b.tests += Math.max(1, f.tests_run || 1);
    b.kinds.add(KIND_LABEL[f.kind] || f.kind);
    if (sevOf(f) === MATERIAL) b.material += 1; else if (sevOf(f) === WATCH) b.watch += 1;
  }
  const ids = [...new Set([...Object.keys(per), ...report.detectorRun, ...Object.keys(report.detectorErrors)])].sort();
  const detRows = ids.map((id) => {
    const c = per[id] || { total: 0, material: 0, watch: 0, kinds: new Set(), tests: 0 };
    return {
      Detector: id, Status: id in report.detectorErrors ? "failed" : "ok",
      "Time (ms)": report.detectorMs[id] ?? 0, Findings: c.total, "Tests run": c.tests,
      Material: c.material, Watch: c.watch,
      "Kind of claim": [...c.kinds].sort().join(", ") || "—",
      Error: report.detectorErrors[id] || "",
    };
  });
  const disp = report.dispersion || {};
  const dispRows = Object.keys(disp)
    .sort((a, b) => Number(disp[b].phi || 1) - Number(disp[a].phi || 1))
    .map((name) => {
      const m = disp[name];
      const phi = Number(m.phi || 1), low = (m.phiInterval || [1, 1])[0], high = (m.phiInterval || [1, 1])[1];
      const credible = !!m.credible;
      return {
        Line: name, "Shape allowed for": m.shapeModel || "—", Years: m.years || 0,
        Claims: fmtInt(m.claims || 0), "φ (dispersion)": Number(phi).toFixed(2),
        "90% interval": credible ? `${Number(low).toFixed(1)}–${Number(high).toFixed(1)}` : "—",
        "Intervals widened ×": Math.sqrt(Math.max(1, phi)).toFixed(2),
        "What the screen did": (phi > 1 + 1e-12 ? "deviances divided by φ" : "plain Poisson test")
          + (credible ? "" : ` (${m.note})`),
      };
    });
  const cal = report.calibration || {};
  const calRows = Object.keys(cal).sort().map((key) => {
    const e = cal[key];
    if (!e.calibrated) {
      return { Line: e.line, Test: e.test, Statistic: e.statistic, "On this line": "—", "Null 5%": "—", "Null 0.5%": "—", "Verdict earned": "not calibrated" };
    }
    const observed = Number(e.observed || 0), watch = Number(e.watch_floor_5pct || 0), material = Number(e.material_floor_1e3 || 0);
    return {
      Line: e.line, Test: e.test, Statistic: e.statistic, "On this line": observed.toFixed(2),
      "Null 5%": watch.toFixed(2), "Null 0.5%": material.toFixed(2),
      "Verdict earned": observed > material ? "material" : observed > watch ? "watch" : "nothing",
    };
  });
  const withheld = report.findings.filter((f) => (f.statistics || {}).materiality_withheld).map((f) => ({
    Line: f.measure, Detector: f.detector,
    Size: Number(f.statistics.materiality_effect || 0).toFixed(3),
    "In claims": f.statistics.materiality_excess_claims != null ? fmtInt(f.statistics.materiality_excess_claims) : "—",
    "Of its line": f.statistics.materiality_coverage_share != null ? `${(f.statistics.materiality_coverage_share * 100).toFixed(1)}%` : "—",
    "Bar it missed": f.statistics.materiality_withheld,
  }));
  const own = report.ownership || {};
  const folded = own.folded || own.folds || [];
  const disagreements = own.disagreements || [];
  const fp = store.bundle?.meta?.fingerprint || "bundle";

  const flatRows = report.findings.map((f) => ({
    detector: f.detector, kind: f.kind, severity: sevOf(f), subject: f.subject,
    size: oneLine(f.size), headline: f.headline,
  }));
  const downloadJson = () => {
    try {
      const blob = new Blob([JSON.stringify({ scope: report.banner.scope, banner: report.banner, findings: report.findings, dispersion: report.dispersion, calibration: report.calibration }, null, 1)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = `statistical_screen_${fp}_${String(report.reportKey).slice(0, 10)}.json`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch { /* download refused; the table above remains */ }
  };
  const autoCols = (rows) => Object.keys(rows[0] || {}).map((k) => ({ key: k, label: k, num: false }));
  return (
    <>
      <h3>Detectors run</h3>
      {detRows.length ? <DataTable rows={detRows} cols={autoCols(detRows)} /> : null}
      <div className="eid-metrics">
        <div className="eid-metric"><div className="lbl">Total time (ms)</div><div className="val">{Math.round(report.banner.duration_ms || 0)}</div></div>
        <div className="eid-metric"><div className="lbl">Detectors ok</div><div className="val">{report.banner.detectors_run.length}</div></div>
        <div className="eid-metric"><div className="lbl">Detectors failed</div><div className="val">{Object.keys(report.detectorErrors).length}</div></div>
        <div className="eid-metric"><div className="lbl">Findings</div><div className="val">{report.findings.length}</div></div>
        <div className="eid-metric"><div className="lbl">Tests run</div><div className="val">{fmtInt(report.testsRun)}</div></div>
      </div>
      <Note>{`Calculated at ${report.banner.created} for measure \`${report.banner.scope}\` / factor \`${report.banner.factor}\`, bundle \`${fp}\`, at α = ${g4g(report.banner.alpha)} (${pct0(report.banner.confidence_level)} confidence). Cache key \`${report.reportKey}\`.`}</Note>
      <Note>{`A book that matched its assumption exactly would still produce roughly ${g4g(report.banner.expected_by_chance)} findings at this α, because ${fmtInt(report.testsRun)} tests were run. Compare a count of findings with that number before calling it a signal.`}</Note>
      {dispRows.length ? (
        <>
          <hr className="hair" />
          <h3>How noisy each line actually is</h3>
          {dispRows.length ? <DataTable rows={dispRows} cols={autoCols(dispRows)} /> : null}
          <Note>{report.dispersionNote}</Note>
          <Note>φ is the scatter a line's own A/E path carries beyond counting error, measured from the line itself: the residuals left after the best of a constant, a trend, a step or two steps has been taken out of log A/E, with steps required to earn their deviance so that ordinary volatility is not fitted as structure. Every deviance test on a line is divided by its φ before becoming a p-value, and its intervals widened by √φ, so a year of bad luck on a volatile line is not read as a discovery. φ is floored at 1: this can silence a finding, never create one. Where a line has too few priced years to measure, it is said so rather than guessed.</Note>
        </>
      ) : null}
      {calRows.length ? (
        <>
          <hr className="hair" />
          <h3>What nothing reaches, line by line</h3>
          {calRows.length ? <DataTable rows={calRows} cols={autoCols(calRows)} /> : null}
          <Note>{report.calibrationNote}</Note>
          <Note>Read a row as: draw that column's statistic on a thousand versions of this line with nothing happening in them, and the 5% column is the largest one turn in twenty produced. A statistic must clear those numbers to be called a finding, which is why a break found by searching — the largest of many candidates — has a higher bar than a split fixed in advance, and a thin line has a higher bar than a thick one. Where the line has too few years to describe its own noise the floor is refused and the detector falls back to the analytic test, saying so on the card.</Note>
        </>
      ) : null}
      <hr className="hair" />
      <h3>Detected, not claimed</h3>
      {withheld.length ? <DataTable rows={withheld} cols={autoCols(withheld)} />
        : <Note>Nothing was withheld: every claim cleared the size and pocket bars.</Note>}
      <Note>The bars, stated in each claim's own units: a movement must be at least changepoint 0.05, hypothesis 0.03, level 0.02, period_shift 0.05, recovery 0.10, shape 0.05, trend 0.06, and worth at least 10 claims. A cell-level claim must be a pocket someone could re-rate: at least 25 claims and 5% of its line. A "watch" must beat what its own line's tests reach by chance. Volatility is exempt from all three: it describes how a line moves rather than that it moved, and is held to its dispersion interval instead.</Note>
      {(folded.length || disagreements.length) ? (
        <>
          <hr className="hair" />
          <h3>One claim per line</h3>
          {folded.length ? (
            <>
              <DataTable rows={folded.map((e) => ({ Line: e.line, Probe: e.detector, Shape: e.shape, "Became evidence for": e.into, Why: e.reason }))}
                cols={[{ key: "Line", label: "Line", num: false }, { key: "Probe", label: "Probe", num: false }, { key: "Shape", label: "Shape", num: false }, { key: "Became evidence for", label: "Became evidence for", num: false }, { key: "Why", label: "Why", num: false }]} />
              <Note>Folded means demoted, not deleted: each of these keeps its statistics and its evidence card, and the claim that absorbed them lists them. The shape contest owns a line's shape because it is the only probe that fits shapes against each other; a searched break owns a step over a split fixed at the midpoint.</Note>
            </>
          ) : null}
          {disagreements.length ? (
            <>
              <Warn>Two readings, neither dropped:</Warn>
              {disagreements.map((line, i) => <Note key={i}>{`• ${line}`}</Note>)}
              <Note>Where a probe reads a different shape family from the card, both stay claimed: the contest is wrong sometimes, and the contradicting probe is then the only claim that matches what was planted. A contradiction the reader can see beats a tidy screen.</Note>
            </>
          ) : null}
        </>
      ) : null}
      <hr className="hair" />
      <h3>Raw statistics as calculated</h3>
      {flatRows.length ? (
        <>
          <div style={{ overflowX: "auto", maxHeight: "420px", overflowY: "auto" }}>
            <DataTable rows={flatRows} cols={autoCols(flatRows)} />
          </div>
          <Note>{"`stat_p_value` mixes different tests — a Poisson deviance p, a Mann–Kendall p and a half-window p are not the same quantity even when they share a column name. Read it with the `detector` column, or open the finding on the first tab for the named version."}</Note>
          <button className="eid-btn" onClick={downloadJson}>Download findings as JSON</button>
          <Note>The export carries each finding's own evidence rows, so the file is reviewable without the dashboard. The figures a model is allowed to quote are the headline and the named statistics only — evidence rows are shown to people, not quoted by models, which is what keeps the invention check strict.</Note>
        </>
      ) : <Info>Nothing calculated yet.</Info>}
    </>
  );
}

// ---------------------------------------------------------------- slide shell
export function SlideStats({ store, state, set, runStats, clearStats, initialTab = 0 }) {
  const [tab, setTab] = useState(initialTab);
  const report = store.stats;
  const banner = report?.banner || {};
  const counts = banner.counts || {};
  const errors = report ? Object.entries(report.detectorErrors || {}) : [];
  return (
    <>
      <h2 className="slide-h">Statistical Screen</h2>
      <hr className="hair" />
      <MD text={_WHAT[tab] + " No AI is involved — every number is calculated deterministically from the bundle."} />
      <Expander title={`The ${MODELS.length} statistical models behind this screen`}>
        <Note>The inference each one actually runs, and what it is for. All run deterministically over the current view when statistics are calculated.</Note>
        <ul className="eid-audit">
          {MODELS.map(([id, label, ask, how]) => (
            <li key={id}><b>{label || id}</b> — {how}<br />{"What it's for: " + ask}</li>
          ))}
        </ul>
      </Expander>
      <hr className="hair" />
      <div style={{ display: "flex", gap: ".8rem", alignItems: "center", flexWrap: "wrap", margin: ".4rem 0" }}>
        <button className="eid-btn" disabled={store.statsBusy || !store.frames}
          onClick={() => runStats && runStats()}>Calculate statistics</button>
        {report && clearStats ? (
          <button className="eid-btn" title="Discard the cached report — a refresh will then start clean."
            disabled={store.statsBusy} onClick={() => clearStats()}>Clear cached result</button>
        ) : null}
        <label title="Off by default so a manual result is not replaced mid-investigation." style={{ cursor: "pointer" }}>
          <input type="checkbox" checked={!!state.recalcAuto}
            onChange={(e) => set({ recalcAuto: e.target.checked })} /> Recalculate when view changes
        </label>
      </div>
      {store.statsError ? <Warn>{`The statistical screen failed: ${store.statsError}`}</Warn> : null}
      {store.statsBusy ? <div className="eid-status"><span className="eid-spin" /> Running the statistical screen…</div> : null}
      {!report && !store.statsBusy && !store.statsError ? (
        <Info>Nothing calculated yet. Press **Calculate statistics** to run the deterministic tests against this view.</Info>
      ) : null}
      {report ? (
        <>
          <Info>{`✅ ${report.findings.length} findings (■ ${counts.material} · ▲ ${counts.watch} · ⓘ ${counts.info}) from ${banner.detectors_run.length} detectors · ${fmtInt(report.testsRun)} tests at α=${g4g(banner.alpha)} · ${Math.round(banner.duration_ms || 0)} ms at ${banner.created} · key \`${String(report.reportKey).slice(0, 10)}\``}</Info>
          {store.statsRestoredAt ? <Note>This report was restored from an earlier run ({new Date(store.statsRestoredAt).toLocaleString()}), kept because the view and configuration are unchanged — press <b>Calculate statistics</b> to run it again.</Note> : null}
          {errors.length ? <Warn>{"Detector(s) failed and reported no findings: " + errors.map(([k, v]) => `\`${k}\` — ${v}`).join("; ")}</Warn> : null}
          <hr className="hair" />
          <SegTabs options={TABS} index={tab} set={setTab} />
          <hr className="hair" />
          {tab === 2 ? <DetectorsTab report={report} store={store} />
            : tab === 1 ? <FindingsTab report={report} store={store} scope="other" />
            : <FindingsTab report={report} store={store} scope="material" />}
        </>
      ) : null}
    </>
  );
}

export default SlideStats;
