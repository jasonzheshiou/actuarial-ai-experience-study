// llmpacks.js — deterministic text packs built from the computed frames, sent to the
// model verbatim. Everything the model may cite lives here, in plain lines.
import { measureLabel } from "./slices.js";

const r3 = (v) => v == null ? "n/a" : Number(v).toFixed(3);
const r1 = (v) => v == null ? "n/a" : Number(v).toFixed(1);
const i0 = (v) => v == null ? "n/a" : Math.round(Number(v)).toLocaleString("en-US");

/** Headline fact sheet: one line per summary row, whole window. */
export function summaryPack(store, scope) {
  const rows = [...store.frames.ae_summary, ...store.frames.recovery_summary]
    .filter((r) => scope === "All" || r.Benefit === scope);
  return rows.map((r) =>
    "- " + measureLabel(r.Benefit) + ": A/E " + r3(r.AERatio) +
    " (Byar CI " + r3(r.LowerCI) + "-" + r3(r.UpperCI) + ")" +
    " over " + i0(r.PersonYears) + " exposure years, observed " + i0(r.ClaimCount) +
    " vs expected " + i0(r.ExpectedClaims) + ", actual rate " + r1(r.ObservedRate) +
    " per 1,000, assumed rate " + r1(r.AssumptionRate) + " per 1,000.");
}

/** Yearly path, one block per benefit. */
export function yearPack(store, scope) {
  const out = [];
  const rows = [...store.frames.ae_by_year, ...store.frames.recovery_by_year]
    .filter((r) => scope === "All" || r.Benefit === scope);
  for (const b of [...new Set(rows.map((r) => r.Benefit))]) {
    const line = rows.filter((r) => r.Benefit === b).sort((a, c) => a.Year - c.Year)
      .map((r) => r.Year + " A/E " + r3(r.AERatio) +
        " (obs " + i0(r.ClaimCount) + "/exp " + r1(r.ExpectedClaims) + ")").join("; ");
    out.push("- " + measureLabel(b) + " by year: " + line);
  }
  return out;
}

/** Statistical findings for the prompt: the engine's own §F.6 serialiser
 *  (material + watch), falling back to a plain headline list for old reports. */
export function findingsPack(stats, scope) {
  if (!stats) return [];
  if (typeof stats.forPrompt === "function") {
    const text = stats.forPrompt("material+watch");
    return String(text || "").trim() ? [String(text)] : [];
  }
  if (!stats.findings) return [];
  // Same line format as formatFindingsPack (python render_text): the id is the
  // citable handle; a pack without ids makes citations unresolvable across samplings.
  return stats.findings
    .filter((f) => f.severity === "material" || f.severity === "watch")
    .filter((f) => !f.benefit || scope === "All" || f.benefit === scope)
    .map((f) => `- id=${f.id} kind=${f.kind || "test"} severity=${f.severity} subject=${f.subject || "?"} headline=${f.headline || ""}`);
}

/**
 * The fact sheet in the Streamlit's own ledger format — port of insights/_ledger.py
 * build(). This, not the display packs, is what the model is allowed to read: BUNDLE,
 * WINDOW, VIEW, then whole-book levels, the year path, the factor cut in view, the
 * goodness-of-fit tests, the recovery line — every digit citable by line id. The prose
 * packs above only feed the report builder; the recommendation prompt needs these
 * exact lines or the model never sees the factor/fit detail and its advice comes back
 * thinner than the screen's.
 */
export function ledgerPack(store, scope, factor, maxFacts = 240) {
  const frames = store.frames || {};
  const cfg = store.cfg || {};
  const meta = store.bundle.meta || {};
  // _f: float or "na"; fixed 6 for p-values, trailing zeros stripped otherwise.
  const f = (v, digits = 4) => {
    if (v == null || v === "" || Number.isNaN(Number(v))) return "na";
    const n = Number(v);
    if (digits >= 6) return n.toFixed(6);
    return n.toFixed(digits).replace(/0+$/, "").replace(/\.$/, "");
  };
  const lines = [];
  lines.push(`BUNDLE fingerprint=${meta.fingerprint || ""}`);
  lines.push(
    `WINDOW from=${cfg.study_start} to=${cfg.study_end} ` +
    `confidence=${cfg.confidence_level} numerator_basis=${cfg.numerator_basis} ` +
    `rate_scale=${Math.round(Number(cfg.scale_factor) || 0)} min_cohort=${cfg.min_cohort_size} ` +
    `full_credibility_claims=${cfg.full_credibility_threshold ?? "na"}`);
  lines.push(`VIEW measure=${scope} factor=${factor || "No factor"}`);
  let counted = 0;
  const inScope = (r) => scope === "All" || r.Benefit === scope;

  const summary = [...(frames.ae_summary || []), ...(frames.recovery_summary || [])].filter(inScope);
  if (summary.length) {
    lines.push("MEASURE_LEVEL measure|claims|expected|ae|ci_low|ci_high|person_years|credibility_z");
    for (const r of summary) {
      lines.push(`LEVEL ${r.Benefit}|${f(r.ClaimCount)}|${f(r.ExpectedClaims)}|${f(r.AERatio)}`
        + `|${f(r.LowerCI)}|${f(r.UpperCI)}|${f(r.PersonYears)}|${f(r.CredibilityZ, 3)}`);
      counted++;
    }
  }

  const byYear = [...(frames.ae_by_year || []), ...(frames.recovery_by_year || [])].filter(inScope);
  if (byYear.length) {
    lines.push("YEAR_PATH measure|year|claims|expected|ae|ci_low|ci_high");
    for (const b of [...new Set(byYear.map((r) => r.Benefit))]) {
      const rows = byYear.filter((r) => r.Benefit === b).sort((x, y) => x.Year - y.Year).slice(0, 12);
      for (const r of rows) {
        lines.push(`YEAR ${b}|${r.Year}|${f(r.ClaimCount)}|${f(r.ExpectedClaims)}|${f(r.AERatio)}`);
        counted++;
      }
    }
  }

  if (factor && factor !== "No factor") {
    const cut = [...(frames.ae_by_factor || []), ...(frames.recovery_by_factor || [])]
      .filter((r) => r.Dimension === factor && inScope(r));
    if (cut.length) {
      lines.push(`FACTOR_CUT factor=${factor} level|claims|expected|ae|ci_low|ci_high|person_years|z`);
      const ordered = cut.slice().sort((a, b) => Math.abs(b.AERatio - 1) - Math.abs(a.AERatio - 1));
      for (const r of ordered.slice(0, 30)) {
        lines.push(`CUT ${r.Benefit}|${r.Level}|${f(r.ClaimCount)}|${f(r.ExpectedClaims)}|${f(r.AERatio)}`
          + `|${f(r.LowerCI)}|${f(r.UpperCI)}|${f(r.PersonYears)}|${f(r.CredibilityZ, 3)}`);
        counted++;
      }
    }
  }

  const chi = (frames.chi_squared_test || []).filter((r) => (scope === "All" ? true : r.Benefit === scope));
  if (chi.length) {
    lines.push("GOODNESS_OF_FIT measure|chi_squared|dof|p_value|cells_used");
    for (const r of chi) {
      lines.push(`FIT ${r.Benefit}|${f(r.ChiSquared, 1)}|${Math.round(r.DegreesOfFreedom || 0)}`
        + `|${f(r.PValue, 6)}|${Math.round(r.CellsUsed || 0)}`);
      counted++;
    }
  }

  if (scope === "All" || scope === "IP Termination") {
    const rec = (frames.recovery_summary || [])[0];
    if (rec) {
      lines.push(`RECOVERY overall|claims=${f(rec.ClaimCount)}|expected=${f(rec.ExpectedClaims)}`
        + `|ae=${f(rec.AERatio)}|ci=${f(rec.LowerCI)}-${f(rec.UpperCI)}`
        + `|exposure_disabled_claim_years=${f(rec.PersonYears, 2)}`);
      counted++;
    }
  }

  // LAPSE lines appear only when the bundle shows lapse (config features.show_lapse);
  // this build keeps Streamlit's default — off, because no assumed lapse basis exists.

  let truncated = false;
  if (counted > maxFacts) {
    const keep = lines.slice(0, maxFacts + 6);
    keep.push(`TRUNCATED shown=${keep.length - 6} of data_line_total=${counted}`);
    lines.length = 0; lines.push(...keep);
    truncated = true;
  }
  let text = lines.join("\n");
  if (truncated) text += "\nNOTE the fact sheet was truncated to the configured budget; do not extrapolate beyond shown rows.";
  return text;
}

export function contextPack(store, scope, stats) {
  const meta = store.bundle.meta || {};
  return [
    "Experience Investigation dashboard — embedded React build.",
    "Bundle " + meta.fingerprint + ", sample scale " + (meta.sample_scale || 1) +
    " (" + i0(meta.n_policies) + " policies), study window " + meta.study_start +
    " to " + meta.study_end + ", scope: " + measureLabel(scope) + ".",
    ...summaryPack(store, scope),
    ...yearPack(store, scope),
    ...(stats ? findingsPack(stats, scope) : ["(statistical screen not run — no findings supplied)"]),
  ].join("\n");
}

export const SYSTEM_RULES =
  "You are an actuarial analyst reviewing insurance claim experience against the " +
  "assumption shipped with the data bundle. Answer ONLY from the figures given. Quote " +
  "every number you use from those figures; never invent or extrapolate a figure that " +
  "is not present. If the figures do not answer the question, say so plainly. Be " +
  "concise, use short sentences, plain English. A/E above 1.0 is adverse (worse than " +
  "assumed) for claims incidence; for IP termination a rate below 1.0 means members " +
  "recover slower than assumed.";
