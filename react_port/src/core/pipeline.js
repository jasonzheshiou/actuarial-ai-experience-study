// pipeline.js — one call that builds every frame the slides read, mirroring the
// loader+transform order of the Streamlit pipeline.
import { buildAE } from "./ae.js";
import { buildTermination } from "./termination.js";
import { buildRecovery, policyDimMap } from "./recovery.js";
import { buildAssumptionFrames } from "./assumption.js";

export function buildAll(bundle, cfg) {
  const frames = buildAE(bundle, cfg);
  const grids = frames.grids;
  delete frames.grids;
  frames._grids = grids; // kept for the stats engine; not a display frame
  Object.assign(frames, buildTermination(grids, cfg));
  const curves = bundle.actuarial?.assumed_recovery_curves?.IP || null;
  const recovery = curves ? buildRecovery(bundle.claims.IP, policyDimMap(bundle.exposure), curves, cfg) : {
    recovery_summary: [], recovery_by_year: [], recovery_by_factor: [], recovery_by_factor_year: [],
  };
  Object.assign(frames, recovery);
  frames.recovery_available = recovery.recovery_by_year.length > 0;
  Object.assign(frames, buildAssumptionFrames(bundle));
  frames.benefits_available = Object.keys(grids);
  frames.study_period = [cfg.study_start, cfg.study_end];
  frames.audit_census = buildCensus(bundle, cfg, frames);
  return frames;
}

/** Light audit census: provenance lines shown by the Audit Trail slide. */
function buildCensus(bundle, cfg, frames) {
  const rows = [];
  const stamp = new Date().toISOString().replace("T", " ").slice(0, 19);
  rows.push({ at: stamp, kind: "bundle", detail: `Loaded embedded sample bundle ${bundle.meta.fingerprint} (${bundle.meta.n_policies.toLocaleString("en-AU")} policies, sample of ${bundle.meta.source_fingerprint})` });
  for (const b of Object.keys(frames.ae_summary.reduce((m, r) => (m[r.Benefit] = 1, m), {}))) {
    const cov = frames.assumption_coverage.find((r) => r.Benefit === b) || {};
    const s = frames.ae_summary.find((r) => r.Benefit === b) || {};
    rows.push({
      at: stamp, kind: "expected",
      detail: `${b} expected side — ${Number(cov.Cells || 0).toLocaleString("en-AU")} cells priced; ` +
        `${(s.ExpectedClaims || 0).toLocaleString("en-AU", { maximumFractionDigits: 1 })} expected claims` +
        (cov.AgeOutsideTablePersonYears ? `; ${Math.round(cov.AgeOutsideTablePersonYears).toLocaleString("en-AU")} person-years outside the priced age range` : ""),
    });
    const unm = s.UnmatchedClaims || 0;
    if (unm) rows.push({ at: stamp, kind: "exclusion", detail: `${b}: ${unm.toLocaleString("en-AU")} claims fell outside the in-force grid and were excluded from observed counts` });
  }
  if (frames.recovery_available) {
    rows.push({ at: stamp, kind: "expected", detail: "IP termination priced per disabled claim-month against the bundle's assumed recovery curves" });
  }
  rows.push({ at: stamp, kind: "config", detail: `window ${cfg.study_start}→${cfg.study_end} · confidence ${cfg.confidence_level} · numerator ${cfg.numerator_basis} · scale ${cfg.scale_factor} · full credibility ${cfg.full_credibility_threshold} · min cohort ${cfg.min_cohort_size}` });
  return rows;
}
