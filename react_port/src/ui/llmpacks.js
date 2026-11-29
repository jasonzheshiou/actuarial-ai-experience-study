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
