// ae.js — port of pipeline/helpers/_exposure_basis.py + _assumption.py + _scoring.py
// + transform_00_ae.py. Policy-year exposure grids priced against the bundle's own
// Layer-B assumption; A/E views aggregated from the same cells every time.
import { col, ymd, ymdInt, dateToMs } from "./data.js";
import { normPpf, chi2sf } from "./stats.js";

export const BENEFITS = ["Death", "CI", "TPD", "IP"];
export const DAYS_PER_YEAR = 365.25;
export const HAS_COLUMN = { Death: "has_death", CI: "has_ci", TPD: "has_tpd", IP: "has_ip" };
export const LAPSE_COLUMN = {
  Death: "death_lapse_date", CI: "ci_lapse_date", TPD: "tpd_lapse_date", IP: "ip_lapse_date",
};
export const POLICY_DIMS = ["Gender", "OccupationClass", "SmokerStatus", "State", "DistributionChannel", "PremiumType", "InsideSuper"];
const RAW_DIM_COL = {
  Gender: "gender", OccupationClass: "occupation_class", SmokerStatus: "smoker_status",
  State: "state", DistributionChannel: "distribution_channel", PremiumType: "premium_type",
  InsideSuper: "inside_super",
};
export const DIM_LABELS = {
  Gender: "Gender", OccupationClass: "Occupation Class", SmokerStatus: "Smoker Status",
  State: "State", DistributionChannel: "Distribution Channel", PremiumType: "Premium Type",
  InsideSuper: "Inside Super", PrimaryDiagnosisCategory: "Diagnosis",
};
export function labelFor(canonical) { return DIM_LABELS[canonical] || canonical; }

/** Canonical per-cell claim counts by onset year via the policy-position lookup. */
export const CLAIM_ONSET = { claim_onset_date: 1 };

export function ageBandLabel(age) {
  if (age == null || Number.isNaN(age)) return "Unknown";
  age = Math.trunc(age);
  if (age >= 65) return "60-64";
  if (age < 20) return "Under 20";
  const lo = 20 + 5 * Math.floor((age - 20) / 5);
  return `${lo}-${lo + 4}`;
}

// ───────────────────────── assumption layer ─────────────────────────
export function buildAssumptions(actuarial) {
  const out = {};
  const tables = actuarial?.expected_incidence_age_tables || {};
  const defaults = actuarial?.expected_incidence_default_rates || {};
  const gender = actuarial?.gender_factors || {};
  const occupation = actuarial?.occupation_multipliers || {};
  for (const b of BENEFITS) {
    const table = tables[b] || {};
    const pairs = Object.entries(table)
      .map(([a, r]) => [parseInt(a, 10), parseFloat(r)])
      .filter(([a, r]) => Number.isFinite(a) && Number.isFinite(r))
      .sort((x, y) => x[0] - y[0]);
    if (!pairs.length) continue;
    out[b] = {
      benefit: b,
      ages: pairs.map((p) => p[0]),
      rates: pairs.map((p) => p[1]),
      defaultRate: defaults[b] == null ? null : parseFloat(defaults[b]),
      genderFactor: parseFloat(gender[b] ?? 1.0),
      occMult: Object.fromEntries(
        Object.entries(occupation).map(([occ, per]) => [String(occ), parseFloat((per || {})[b] ?? 1.0)])
      ),
    };
  }
  return {
    benefits: out,
    calibrateToTarget: Boolean(actuarial?.calibrate_to_target ?? true),
  };
}

function npInterp(x, xs, ys) {
  const n = xs.length;
  if (x <= xs[0]) return ys[0];
  if (x >= xs[n - 1]) return ys[n - 1];
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (xs[mid] <= x) lo = mid; else hi = mid; }
  const t = (x - xs[lo]) / (xs[hi] - xs[lo]);
  return ys[lo] + t * (ys[hi] - ys[lo]);
}

/** expected claims per cell + diagnostics (mirrors AssumptionModel.expected_claims). */
export function expectedClaims(cells, benefit, model) {
  const a = model.benefits[benefit];
  const n = cells.age.length;
  if (!a || !n) return { expected: new Array(n).fill(0), note: { priced: 0 } };
  const expected = new Float64Array(n);
  let ageOut = 0, ageOutPy = 0, occUn = 0, occUnPy = 0, total = 0;
  for (let i = 0; i < n; i++) {
    const age = cells.age[i];
    let base;
    if (a.defaultRate == null) {
      base = npInterp(age, a.ages, a.rates);
      if (age < a.ages[0] || age > a.ages[a.ages.length - 1]) { ageOut++; ageOutPy += cells.personYears[i]; }
    } else {
      const inside = age >= a.ages[0] && age <= a.ages[a.ages.length - 1];
      base = inside ? npInterp(age, a.ages, a.rates) : a.defaultRate;
      if (!inside) { ageOut++; ageOutPy += cells.personYears[i]; }
    }
    const gender = cells.genders[i];
    const g = gender === "Female" ? a.genderFactor : 1.0;
    const occ = cells.occs[i];
    let o = 1.0, unm = false;
    if (Object.prototype.hasOwnProperty.call(a.occMult, occ)) o = a.occMult[occ];
    else unm = true;
    if (unm) { occUn++; occUnPy += cells.personYears[i]; }
    const e = (base * g * o) / 1000.0 * cells.personYears[i];
    expected[i] = e; total += e;
  }
  return {
    expected: Array.from(expected),
    note: {
      priced: n, total_expected: total,
      age_out_of_range: ageOut, age_out_of_range_person_years: ageOutPy,
      occupation_unmatched: occUn, occupation_unmatched_person_years: occUnPy,
      clamped_ages: a.defaultRate == null,
    },
  };
}

// ───────────────────────── exposure grid ─────────────────────────
/**
 * Port of build_cells(): per-benefit policy × study-year in-force grid.
 * exposure: compact Tbl (raw canonical snake_case cols); start/end: int YYYYMMDD.
 */
export function buildCells(exp, benefit, startYmd, endYmd) {
  let [start, end] = [startYmd, endYmd];
  if (end < start) [start, end] = [end, start];
  const hasArr = col(exp, HAS_COLUMN[benefit]);
  const posOf = [];
  for (let i = 0; i < exp.n; i++) if (hasArr[i]) posOf.push(i);

  const years = [];
  for (let y = Math.floor(start / 10000); y <= Math.floor(end / 10000); y++) years.push(y);
  const nYears = years.length;
  const yearStarts = years.map((y) => Math.max(dateToMs(ymdInt(y, 1, 1)), dateToMs(start)));
  const yearEnds = years.map((y) => Math.min(dateToMs(ymdInt(y, 12, 31)), dateToMs(end)));

  const policyIds = [];
  const policyGenders = [], policyOccs = [], dimCodes = {}, dimLevels = {};
  for (const d of POLICY_DIMS) { dimCodes[d] = []; dimLevels[d] = null; }
  const dimRaw = Object.fromEntries(POLICY_DIMS.map((d) => [d, decodeCol(exp, RAW_DIM_COL[d])]));
  const levelMaps = {};
  for (const d of POLICY_DIMS) {
    const levels = [...new Set(dimRaw[d])].sort();
    levelMaps[d] = new Map(levels.map((l, i) => [l, i]));
    dimLevels[d] = levels;
  }

  const dobMs = col(exp, "date_of_birth").map((v) => (v ? dateToMs(v) : null));
  const issueMs = col(exp, "policy_issue_date").map((v) => (v ? dateToMs(v) : null));
  const expiryMs = col(exp, "policy_expiry_date").map((v) => (v ? dateToMs(v) : null));
  const lapseMs = col(exp, LAPSE_COLUMN[benefit]).map((v) => (v ? dateToMs(v) : null));

  const policyPos = [], yearIdx = [], ageArr = [], personYears = [];
  const lapsedArr = [], policyIssue = [], policyLapse = [], policyEffExpiry = [];
  const lookup = new Int32Array(Math.max(posOf.length * nYears, 1)).fill(-1);

  posOf.forEach((raw, p) => {
    policyIds.push(strAt(exp, "policy_id", raw));
    policyGenders.push(strAt(exp, "gender", raw));
    policyOccs.push(strAt(exp, "occupation_class", raw));
    for (const d of POLICY_DIMS) dimCodes[d].push(levelMaps[d].get(strAt(exp, RAW_DIM_COL[d], raw)) ?? 0);
    const issue = issueMs[raw];
    const expiry = expiryMs[raw];
    const lapse = lapseMs[raw];
    lapsedArr.push(lapse != null);
    // eff expiry = fmin(expiry, lapse) — NaT ignored; NaT if both missing.
    let eff = null;
    if (expiry != null && lapse != null) eff = Math.min(expiry, lapse);
    else eff = expiry != null ? expiry : lapse;
    policyIssue.push(issue); policyLapse.push(lapse); policyEffExpiry.push(eff);
    if (eff == null || issue == null || dobMs[raw] == null) return;
    for (let yi = 0; yi < nYears; yi++) {
      const gs = Math.max(issue, yearStarts[yi]);
      const ge = Math.min(eff, yearEnds[yi]);
      const days = Math.round((ge - gs) / 86400000) + 1;
      if (!(days > 0)) continue;
      const cell = personYears.length;
      lookup[p * nYears + yi] = cell;
      policyPos.push(p); yearIdx.push(yi);
      personYears.push(days / DAYS_PER_YEAR);
      ageArr.push(Math.floor((dateToMs(ymdInt(years[yi], 1, 1)) - dobMs[raw]) / 86400000 / 365));
    }
  });

  return {
    benefit, studyYears: years, yearIdx, policyPos, age: ageArr, personYears,
    policyIds, dimCodes, dimLevels, lookup, nYears,
    genders: policyPos.map((p) => policyGenders[p]), occs: policyPos.map((p) => policyOccs[p]),
    policyGenders, policyOccs,
    lapsed: lapsedArr,
    policyIssue, policyLapse, policyEffExpiry,
    expected: [], assumptionNote: {},
    nCells: personYears.length,
  };
}

function decodeCol(tbl, name) {
  const c = tbl.cols[name];
  if (!c) return new Array(tbl.n).fill("");
  const raw = c.dict ? c.vals.map((ci) => c.dict[ci] ?? "") : c.vals.map((v) => String(v));
  if (name === "inside_super") return raw.map(yesNo);
  return raw;
}
const SUPER_TRUE = new Set(["Yes", "True", "TRUE", "true", "1"]);
function yesNo(v) { return SUPER_TRUE.has(String(v)) ? "Yes" : "No"; }
function strAt(tbl, name, i) {
  const c = tbl.cols[name];
  if (!c) return "";
  const v = c.dict ? (c.dict[c.vals[i]] ?? "") : String(c.vals[i]);
  if (name === "inside_super") return yesNo(v);
  return String(v);
}
export const cellLevels = decodeCol; // convenience for raw cols

/** claim counts per cell (port of PolicyYearCells.claim_counts). */
export function claimCounts(cells, claims, basis = "incurred") {
  const counts = new Array(cells.nCells).fill(0);
  if (!claims || !claims.n || !cells.nCells) return { counts, unmatched: 0 };
  const posOf = new Map();
  cells.policyIds.forEach((id, i) => posOf.set(id, i));
  const yIdxOf = new Map();
  cells.studyYears.forEach((y, i) => yIdxOf.set(y, i));
  const outcomes = basis === "accepted" ? decodeCol(claims, "claim_outcome") : null;
  const onset = col(claims, "claim_onset_date");
  const policyIds = decodeCol(claims, "policy_id");
  let unmatched = 0;
  for (let i = 0; i < claims.n; i++) {
    if (outcomes && outcomes[i] !== "Accepted") continue;
    const p = posOf.get(policyIds[i]);
    const year = Math.floor(onset[i] / 10000);
    const yi = p == null ? undefined : yIdxOf.get(year);
    const cell = p == null || yi === undefined ? -1 : cells.lookup[p * cells.nYears + yi];
    if (cell == null || cell < 0) { unmatched++; continue; }
    counts[cell]++;
  }
  return { counts, unmatched };
}

// ───────────────────────── grouping / pricing ─────────────────────────
/** group cells by dims (Year/Age/AgeBand/policy dim names); returns row objects. */
export function groupCells(cells, dims, counts = null) {
  const hasExp = cells.expected && cells.expected.length === cells.nCells;
  if (!dims.length) {
    const row = {
      PersonYears: cells.personYears.reduce((s, v) => s + v, 0),
      ClaimCount: counts ? counts.reduce((s, v) => s + v, 0) : 0,
      Cells: cells.nCells,
    };
    if (hasExp) row.ExpectedClaims = cells.expected.reduce((s, v) => s + v, 0);
    return [row];
  }
  const codeArrays = dims.map((d) => cellCodes(cells, d));
  const levelLists = dims.map((d) => cellLevelLabels(cells, d));
  const groups = new Map();
  for (let i = 0; i < cells.nCells; i++) {
    let key = "";
    for (let j = 0; j < dims.length; j++) key += (j ? "\u0001" : "") + codeArrays[j][i];
    let g = groups.get(key);
    if (!g) { g = codeArrays.map((ca) => ca[i]).concat([0, 0, 0, 0]); groups.set(key, g); }
    g[dims.length] += cells.personYears[i];
    g[dims.length + 1] += counts ? counts[i] : 0;
    g[dims.length + 2] += 1;
    if (hasExp) g[dims.length + 3] += cells.expected[i];
  }
  const keys = [...groups.keys()].sort(cmpCodes(dims.length));
  return keys.map((key) => {
    const g = groups.get(key);
    const row = {};
    for (let j = 0; j < dims.length; j++) {
      const numeric = dims[j] === "Year" || dims[j] === "Age";
      row[dims[j]] = numeric ? Number(levelLists[j][g[j]]) : levelLists[j][g[j]];
    }
    row.PersonYears = g[dims.length];
    row.ClaimCount = g[dims.length + 1];
    row.Cells = g[dims.length + 2];
    if (hasExp) row.ExpectedClaims = g[dims.length + 3];
    return row;
  });
}
function cmpCodes(k) {
  // codes are numeric (int); compare by tuple order, same as pandas categorical sort
  return (a, b) => {
    const ca = a.split("").map(Number), cb = b.split("").map(Number);
    for (let i = 0; i < k; i++) { if (ca[i] !== cb[i]) return ca[i] - cb[i]; }
    return 0;
  };
}
function cellCodes(cells, d) {
  if (d === "Year") return cells.yearIdx;
  if (d === "Age") {
    const uniq = [...new Set(cells.age)].sort((a, b) => a - b);
    const map = new Map(uniq.map((a, i) => [a, i]));
    return cells.age.map((a) => map.get(a));
  }
  if (d === "AgeBand") {
    const labels = cells.age.map(ageBandLabel);
    const uniq = dedupeOrder(labels);
    const map = new Map(uniq.map((a, i) => [a, i]));
    return labels.map((l) => map.get(l));
  }
  const canonical = d; // policy dims arrive as canonical names
  const perPolicy = cells.dimCodes[canonical];
  if (!perPolicy) throw new Error(`Unknown grouping dimension ${d}`);
  return cells.policyPos.map((p) => perPolicy[p]);
}
function cellLevelLabels(cells, d) {
  if (d === "Year") return cells.studyYears.map(String);
  if (d === "Age") return [...new Set(cells.age)].sort((a, b) => a - b).map(String);
  if (d === "AgeBand") { const seen = []; for (const a of cells.age) { const b = ageBandLabel(a); if (!seen.includes(b)) seen.push(b); } return seen; }
  return cells.dimLevels[d];
}
function dedupeOrder(arr) { return [...new Set(arr)]; }

// ───────────────────────── scoring (_scoring.py port) ─────────────────────────
export function oeTableWithCI(observed, expected, confidence) {
  const alpha = 1 - confidence;
  const z = normPpf(1 - alpha / 2);
  const rows = [];
  for (let i = 0; i < observed.length; i++) {
    const obs = Number(observed[i]), exp = Number(expected[i]);
    const usable = Number.isFinite(obs) && Number.isFinite(exp) && exp > 0;
    if (!usable) { rows.push({ AERatio: null, LowerCI: null, UpperCI: null }); continue; }
    const ratio = obs / exp;
    const lower = obs > 0
      ? obs * Math.pow(1 - 1 / (9 * Math.max(obs, 1e-9)) - z / (3 * Math.sqrt(Math.max(obs, 1e-9))), 3) / exp
      : 0;
    const upper = (obs + 1) * Math.pow(1 - 1 / (9 * (obs + 1)) + z / (3 * Math.sqrt(obs + 1)), 3) / exp;
    rows.push({ AERatio: ratio, LowerCI: lower, UpperCI: upper });
  }
  return rows;
}
export function credibilityZ(counts, threshold) {
  const t = threshold && isFinite(threshold) ? threshold : 1082.41;
  return counts.map((c) => Math.max(0, Math.min(Number(c) / t, 1)));
}
export function credibilityWeightedAE(observed, expected, credibility) {
  return observed.map((_, i) => {
    const o = Number(observed[i]), e = Number(expected[i]);
    const usable = Number.isFinite(o) && Number.isFinite(e) && e > 0;
    const z = Number(credibility[i]) || 0;
    return usable ? z * (o / e) + (1 - z) : null;
  });
}
export function chiSquaredFromCounts(observed, expected) {
  let chi = 0, used = 0;
  for (let i = 0; i < observed.length; i++) {
    const o = Number(observed[i]), e = Number(expected[i]);
    if (Number.isFinite(o) && Number.isFinite(e) && e > 0) { chi += (o - e) ** 2 / e; used++; }
  }
  const excluded = observed.length - used;
  if (used < 2) {
    return { ChiSquared: null, PValue: null, DegreesOfFreedom: Math.max(used - 1, 0), CellsUsed: used, CellsExcluded: excluded };
  }
  const dof = used - 1;
  return { ChiSquared: round2(chi), PValue: chi2sf(chi, dof), DegreesOfFreedom: dof, CellsUsed: used, CellsExcluded: excluded };
}
const round2 = (x) => Math.round(x * 100) / 100;

// ───────────────────────── transform_00_ae equivalent ─────────────────────────
export function rateDimensions(benefit) {
  return benefit === "IP" || benefit === "CI" || benefit === "TPD" || benefit === "Death" ? [...POLICY_DIMS] : [];
}

function scored(priced, dims, cfg, { dimension = "", levelCol = "" } = {}) {
  const ci = oeTableWithCI(priced.map((r) => r.ClaimCount), priced.map((r) => r.ExpectedClaims), cfg.confidence_level);
  const z = credibilityZ(priced.map((r) => r.ClaimCount), cfg.full_credibility_threshold);
  const w = credibilityWeightedAE(priced.map((r) => r.ClaimCount), priced.map((r) => r.ExpectedClaims), z);
  return priced.map((r, i) => ({
    ...r,
    ...ci[i],
    Level: levelCol && r[levelCol] != null ? String(r[levelCol])
      : (dims.length > 1 ? dims.map((d) => String(r[d])).join(" | ") : String(r[dims[0]])),
    Dimension: dimension || dims.map((d) => labelFor(d)).join(" + "),
    CredibilityZ: z[i],
    WeightedAE: w[i],
    MeetsMinCohort: r.PersonYears >= cfg.min_cohort_size,
    ObservedRate: r.PersonYears ? (r.ClaimCount / r.PersonYears) * cfg.scale_factor : null,
    AssumptionRate: r.PersonYears ? (r.ExpectedClaims / r.PersonYears) * cfg.scale_factor : null,
  }));
}

/**
 * Build every A/E frame for a bundle. cfg: {confidence_level, full_credibility_threshold,
 * scale_factor, numerator_basis, min_cohort_size, study_start, study_end} (dates int YYYYMMDD).
 */
export function buildAE(bundle, cfg) {
  const model = buildAssumptions(bundle.actuarial);
  const benefits = BENEFITS.filter((b) => bundle.claims[b] && bundle.claims[b].n >= 0);
  const targets = bundle.meta.targets || {};
  const frames = {
    ae_summary: [], ae_by_year: [], ae_by_factor: [], ae_by_factor_year: [],
    ae_spine: [], credibility_scores: [], chi_squared_test: [], assumption_coverage: [],
  };
  const grids = {};
  for (const benefit of benefits) {
    const cells = buildCells(bundle.exposure, benefit, cfg.study_start, cfg.study_end);
    const { expected, note } = expectedClaims(cells, benefit, model);
    cells.expected = expected; cells.assumptionNote = note;
    grids[benefit] = cells;
    const claims = bundle.claims[benefit];
    if (!cells.nCells || !claims) continue;
    const { counts, unmatched } = claimCounts(cells, claims, cfg.numerator_basis);
    cells.counts = counts; cells.unmatched = unmatched;

    const year = scored(groupCells(cells, ["Year"], counts), ["Year"], cfg).map((r) => ({ Benefit: benefit, ...r }));
    frames.ae_by_year.push(...year);

    const dimFrames = {};
    for (const dim of rateDimensions(benefit)) {
      const single = scored(groupCells(cells, [dim], counts), [dim], cfg).map((r) => ({ Benefit: benefit, ...r }));
      dimFrames[dim] = single;
      const both = scored(
        groupCells(cells, [dim, "Year"], counts), [dim, "Year"], cfg,
        { dimension: labelFor(dim), levelCol: dim },
      ).map((r) => ({ Benefit: benefit, ...r }));
      frames.ae_by_factor_year.push(...both);
      frames.credibility_scores.push(...both.map((r) => ({
        Benefit: r.Benefit, Dimension: r.Dimension, Level: r.Level, PersonYears: r.PersonYears,
        ClaimCount: r.ClaimCount, ExpectedClaims: r.ExpectedClaims, AERatio: r.AERatio,
        CredibilityZ: r.CredibilityZ, WeightedAE: r.WeightedAE, MeetsMinCohort: r.MeetsMinCohort,
      })));
    }
    frames.byFactorDim = frames.byFactorDim || {};
    frames.byFactorDim[benefit] = dimFrames;
    for (const dim of rateDimensions(benefit)) frames.ae_by_factor.push(...dimFrames[dim]);

    const spine = groupCells(cells, ["Age", "Gender", "OccupationClass", "Year"], counts).map((r) => ({
      Benefit: benefit, ...r, Actual: r.ClaimCount,
      AE: r.ExpectedClaims > 0 ? r.ClaimCount / r.ExpectedClaims : null,
    }));
    frames.ae_spine.push(...spine);

    const chi = chiSquaredFromCounts(spine.map((r) => r.Actual), spine.map((r) => r.ExpectedClaims));
    chi.Benefit = benefit; chi.NumeratorBasis = cfg.numerator_basis;
    frames.chi_squared_test.push(chi);

    const observed = spine.reduce((s, r) => s + r.Actual, 0);
    const expectedSum = spine.reduce((s, r) => s + r.ExpectedClaims, 0);
    const py = spine.reduce((s, r) => s + r.PersonYears, 0);
    const overall = oeTableWithCI([observed], [expectedSum], cfg.confidence_level)[0];
    const z = credibilityZ([observed], cfg.full_credibility_threshold)[0];
    const target = Number(targets[benefit] || 0) || 0;
    frames.ae_summary.push({
      Benefit: benefit,
      ClaimCount: observed,
      ExpectedClaims: expectedSum,
      PersonYears: py,
      AERatio: expectedSum > 0 ? observed / expectedSum : null,
      LowerCI: overall.LowerCI, UpperCI: overall.UpperCI,
      CredibilityZ: z,
      WeightedAE: credibilityWeightedAE([observed], [expectedSum], [z])[0],
      ObservedRate: py ? (observed / py) * cfg.scale_factor : null,
      AssumptionRate: py ? (expectedSum / py) * cfg.scale_factor : null,
      UnmatchedClaims: unmatched,
      NumeratorBasis: cfg.numerator_basis,
      ConfidenceLevel: cfg.confidence_level,
      ClaimTarget: target,
      TargetOverAssumption: expectedSum > 0 ? target / expectedSum : null,
      ExperienceVsTarget: target > 0 ? observed / target : null,
      CalibratedToTarget: model.calibrateToTarget,
    });

    const noteObj = cells.assumptionNote || {};
    frames.assumption_coverage.push({
      Benefit: benefit,
      PersonYears: py,
      Cells: spine.length,
      AgeOutsideTablePersonYears: Number(noteObj.age_out_of_range_person_years || 0),
      OccupationUnmatchedPersonYears: Number(noteObj.occupation_unmatched_person_years || 0),
      AgesClampedRatherThanDefaulted: Boolean(noteObj.clamped_ages),
    });
  }
  frames.grids = grids;
  return frames;
}
