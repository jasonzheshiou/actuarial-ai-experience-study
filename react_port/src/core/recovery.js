// recovery.js — port of transform_02_recovery.py (the IP termination line).
// Monthly disabled-claim grid priced against the bundle's assumed recovery curves.
// PersonYears here are DISABLED CLAIM-YEARS (cells / 12), not policy-years.
import { labelFor, oeTableWithCI, credibilityZ, credibilityWeightedAE } from "./ae.js";

export const RECOVERY = "IP Termination";
const RECOVERED_LABEL = "Recovery/Return to Work";
const MONTH_DAYS = 30;
const DIAG_DIM = "PrimaryDiagnosisCategory";

function ymdToMs(ymd) { return Date.UTC(Math.floor(ymd / 10000), Math.floor(ymd / 100) % 100 - 1, ymd % 100); }

export function recoveryCurves(actuarial) {
  const all = actuarial?.assumed_recovery_curves || {};
  return all.IP || null;
}

/**
 * Build the four recovery frames. claims: compact Tbl of IP claims (raw snake_case
 * cols). policyDims: Map policyId -> {dim: level}. cfg as elsewhere.
 */
export function buildRecovery(claims, policyDims, curves, cfg) {
  const n = claims.n;
  const durArr = colRaw(claims, "claim_duration_months");
  const onsetArr = colRaw(claims, "claim_onset_date");
  const termArr = colRaw(claims, "termination_reason");
  const diagArr = colRaw(claims, "primary_diagnosis_category");
  const policyArr = colRaw(claims, "policy_id");
  const startMs = ymdToMs(cfg.study_start);
  const endMs = ymdToMs(cfg.study_end);
  const diagNames = Object.keys(curves).sort();
  const width = Math.max(...diagNames.map((d) => curves[d].length));
  const diagIdx = new Map(diagNames.map((d, i) => [d, i]));
  const curvesFlat = diagNames.map((d) => curves[d].map(Number));

  // claim-level attributes
  const usableClaims = [];
  for (let i = 0; i < n; i++) {
    const dur = Math.trunc(Number(durArr[i]) || 0);
    const di = diagIdx.get(diagArr[i]);
    const onset = onsetArr[i];
    if (di === undefined || !(dur > 0) || !(onset && ymdToMs(onset) < endMs)) continue;
    usableClaims.push({ i, dur, di, onsetMs: ymdToMs(onset), recovered: strAt(claims, "termination_reason", i) === RECOVERED_LABEL });
  }

  // month grid, grouped on demand
  const groups = { year: new Map(), summary: new Map() };
  const byDim = new Map(); // dim -> Map(level -> agg) / Map(level|year -> agg)
  const dims = ["Gender", "OccupationClass", "SmokerStatus", "State", "DistributionChannel", "PremiumType", "InsideSuper", DIAG_DIM];
  for (const d of dims) byDim.set(d, { level: new Map(), levelYear: new Map() });

  for (const c of usableClaims) {
    const curve = curvesFlat[c.di];
    const pd = policyDims[policyArr[c.i]] || {};
    const dimVals = { ...pd, [DIAG_DIM]: diagArr[c.i] };
    for (let m = 0; m < width; m++) {
      const startM = c.onsetMs + m * MONTH_DAYS * 86400000;
      if (startM < startMs || startM >= endMs) continue;
      if (!(c.dur > m)) continue;
      const rate = m < curve.length ? curve[m] : NaN;
      const isEvent = c.recovered && c.dur - 1 === m;
      const year = new Date(startM).getUTCFullYear();
      add(groups.year, year, rate, isEvent);
      add(groups.summary, "all", rate, isEvent);
      for (const d of dims) {
        const v = dimVals[d];
        if (v == null) continue;
        add(byDim.get(d).level, v, rate, isEvent);
        add(byDim.get(d).levelYear, `${v}${year}`, rate, isEvent);
      }
    }
  }
  function add(map, key, rate, ev) {
    let g = map.get(key);
    if (!g) { g = mk(); map.set(key, g); }
    g.cells++;
    if (Number.isFinite(rate)) g.expected += rate;
    if (ev) g.events++;
  }
  function mk() { return { cells: 0, expected: 0, events: 0 }; }

  function frame(g) {
    return {
      ClaimCount: g.events, ExpectedClaims: g.expected,
      PersonYears: g.cells / 12, Cells: g.cells,
    };
  }
  function scored(base, dims2, { dimension = "", levelCol = "" } = {}) {
    const ci = oeTableWithCI(base.map((r) => r.ClaimCount), base.map((r) => r.ExpectedClaims), cfg.confidence_level);
    const z = credibilityZ(base.map((r) => r.ClaimCount), cfg.full_credibility_threshold);
    const w = credibilityWeightedAE(base.map((r) => r.ClaimCount), base.map((r) => r.ExpectedClaims), z);
    return base.map((r, k) => ({
      ...r, ...ci[k],
      Level: levelCol && r[levelCol] != null ? String(r[levelCol])
        : (dims2.length > 1 ? dims2.map((d) => String(r[d])).join(" | ") : String(r[dims2[0]])),
      Dimension: dimension || dims2.map((d) => labelFor(d)).join(" + "),
      CredibilityZ: z[k], WeightedAE: w[k],
      MeetsMinCohort: r.PersonYears >= cfg.min_cohort_size,
      ObservedRate: r.PersonYears ? (r.ClaimCount / r.PersonYears) * cfg.scale_factor : null,
      AssumptionRate: r.PersonYears ? (r.ExpectedClaims / r.PersonYears) * cfg.scale_factor : null,
      Benefit: RECOVERY,
    }));
  }

  const byYearRows = [...groups.year.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([y, g]) => ({ Year: y, ...frame(g) }));
  const recovery_by_year = scored(byYearRows, ["Year"], { dimension: "Experience year" })
    .map((r) => ({ ...r, Level: String(r.Year) }));

  const recovery_by_factor = [], recovery_by_factor_year = [];
  for (const d of dims) {
    const { level, levelYear } = byDim.get(d);
    const levelOrder = [...level.keys()];
    const rows = levelOrder.map((lvl) => ({ [d === DIAG_DIM ? DIAG_DIM : d]: lvl, ...frame(level.get(lvl)) }));
    rows.sort((a, b) => cmpLevel(a[d === DIAG_DIM ? DIAG_DIM : d], b[d === DIAG_DIM ? DIAG_DIM : d]));
    recovery_by_factor.push(...scored(rows, [d], { dimension: labelFor(d), levelCol: d }));
    const lyRows = [...levelYear.entries()].map(([k, g]) => {
      const [lvl, year] = splitLast(k);
      return { [d]: lvl, Year: Number(year), ...frame(g) };
    });
    lyRows.sort((a, b) => cmpLevel(a[d], b[d]) || a.Year - b.Year);
    recovery_by_factor_year.push(...scored(lyRows, [d, "Year"], { dimension: labelFor(d), levelCol: d }));
  }
  const summaryRow = { ...frame(groups.summary.get("all")), Level: "All durations", Dimension: "All durations" };
  const recovery_summary = scored([summaryRow], ["Level"], {}).map((r) => ({
    ...r, Level: "All durations", Dimension: "All durations",
  }));
  // summary frame has no Cells column in the Python output
  recovery_summary.forEach((r) => { delete r.Cells; });

  return { recovery_summary, recovery_by_year, recovery_by_factor, recovery_by_factor_year };
}
function splitLast(k) {
  const i = k.lastIndexOf("\u0001");
  return [k.slice(0, i), k.slice(i + 1)];
}
function cmpLevel(a, b) {
  const na = Number(a), nb = Number(b);
  if (Number.isFinite(na) && Number.isFinite(nb)) return na - nb;
  return String(a) < String(b) ? -1 : String(a) > String(b) ? 1 : 0;
}
function colRaw(tbl, name) {
  const c = tbl.cols[name];
  if (!c) return new Array(tbl.n).fill(null);
  return c.dict ? c.vals.map((ci) => c.dict[ci] ?? null) : c.vals;
}
function strAt(tbl, name, i) {
  const c = tbl.cols[name];
  if (!c) return "";
  return String(c.dict ? (c.dict[c.vals[i]] ?? "") : c.vals[i]);
}

/** Map of policyId -> {policy dim levels} from the exposure table. */
export function policyDimMap(exp) {
  const ids = colRaw(exp, "policy_id");
  const dims = ["Gender", "OccupationClass", "SmokerStatus", "State", "DistributionChannel", "PremiumType", "InsideSuper"];
  const cols = Object.fromEntries(dims.map((d) => {
    const snake = d.charAt(0).toLowerCase() + d.slice(1).replace(/([A-Z])/g, "_$1").toLowerCase();
    return [d, colRaw(exp, snake)];
  }));
  const map = {};
  for (let i = 0; i < exp.n; i++) {
    if (map[ids[i]]) continue;
    map[ids[i]] = Object.fromEntries(dims.map((d) => {
      let v = cols[d][i];
      if (d === "InsideSuper") v = ["Yes", "True", "TRUE", "true", "1", 1, true].includes(v) ? "Yes" : "No";
      return [d, v];
    }));
  }
  return map;
}
