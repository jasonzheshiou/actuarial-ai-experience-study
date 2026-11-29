// assumption.js — port of transform_03_assumption.py: re-presentation of the
// Layer-B tables (never window- or config-dependent).
import { BENEFITS } from "./ae.js";
import { RECOVERY, recoveryCurves } from "./recovery.js";

export function buildAssumptionFrames(bundle) {
  const act = bundle.actuarial || {};
  const tables = act.expected_incidence_age_tables || {};
  const defaults = act.expected_incidence_default_rates || {};
  const gender = act.gender_factors || {};
  const occupation = act.occupation_multipliers || {};

  const assumption_incidence = [], assumption_multipliers = [];
  for (const b of BENEFITS) {
    const tbl = tables[b];
    if (!tbl) continue;
    for (const [age, rate] of Object.entries(tbl).sort((x, y) => Number(x[0]) - Number(y[0]))) {
      assumption_incidence.push({ Benefit: b, Age: Number(age), RatePer1000: Number(rate) });
    }
    assumption_multipliers.push({ Benefit: b, Factor: "Gender — Female", Value: Number(gender[b] ?? 1) });
    assumption_multipliers.push({ Benefit: b, Factor: "Gender — Male", Value: 1.0 });
    assumption_multipliers.push({
      Benefit: b, Factor: "Outside table ages",
      Value: defaults[b] == null ? null : Number(defaults[b]),
    });
    for (const occ of Object.keys(occupation).sort()) {
      assumption_multipliers.push({
        Benefit: b, Factor: `Occupation — ${occ}`,
        Value: Number(occupation[occ][b] ?? 1),
      });
    }
  }

  const assumption_recovery = [];
  const curves = recoveryCurves(act);
  if (curves) {
    for (const diag of Object.keys(curves).sort()) {
      curves[diag].forEach((r, m) => {
        assumption_recovery.push({ Benefit: RECOVERY, Diagnosis: diag, DurationMonth: m, AssumedRate: Number(r) });
      });
    }
  }
  return { assumption_incidence, assumption_multipliers, assumption_recovery };
}
