// test/uismoke-entry.mjs
import React4 from "react";
import { renderToString } from "react-dom/server";
import { readFileSync } from "node:fs";

// src/core/data.js
import { ungzip } from "pako";
function tableFromColumnar(enc) {
  const cols = {};
  let n = null;
  for (const name of enc._cols) {
    const c = enc[name];
    if (c && typeof c === "object" && c.d) {
      cols[name] = { vals: c.i, dict: c.d };
      n = n ?? c.i.length;
    } else {
      cols[name] = { vals: c, dict: null };
      n = n ?? c.length;
    }
  }
  return { cols, n: n ?? 0 };
}
function col(t, name) {
  return t.cols[name]?.vals ?? [];
}
function ymd(v) {
  const y = Math.floor(v / 1e4), m = Math.floor(v / 100) % 100, d = v % 100;
  return { y, m, d };
}
function ymdInt(y, m, d) {
  return y * 1e4 + (m || 1) * 100 + (d || 1);
}
function dateToMs(v) {
  const { y, m, d } = ymd(v);
  return Date.UTC(y, (m || 1) - 1, d || 1);
}

// src/core/stats.js
function normPpf(p) {
  if (p <= 0 || p >= 1) return p === 0 ? -Infinity : p === 1 ? Infinity : NaN;
  if (p === 0.5) return 0;
  const neg = p < 0.5;
  const pp = neg ? 1 - p : p;
  let lo = 0, hi = 1;
  while (normCdf(hi) < pp) hi *= 2;
  for (let i = 0; i < 60; i++) {
    const mid = (lo + hi) / 2;
    if (normCdf(mid) < pp) lo = mid;
    else hi = mid;
  }
  const q = (lo + hi) / 2;
  return neg ? -q : q;
}
function normCdf(x) {
  return 0.5 * (1 + erf(x / Math.SQRT2));
}
function erf(x) {
  if (!Number.isFinite(x)) return x > 0 ? 1 : x < 0 ? -1 : NaN;
  const s = Math.sign(x);
  x = Math.abs(x);
  if (x > 6) return s;
  let term = x, sum = x, pow2 = 1;
  for (let n = 1; n < 400; n++) {
    pow2 *= 2;
    term = pow2 * Math.pow(x, 2 * n + 1) / term_product(n);
    sum += term;
    if (Math.abs(term) < Math.abs(sum) * 1e-17) break;
  }
  return s * (2 / Math.sqrt(Math.PI)) * Math.exp(-x * x) * sum;
}
function term_product(n) {
  let p = 1;
  for (let k = 1; k <= n; k++) p *= 2 * k + 1;
  return p;
}
function lgamma(x) {
  const g = [
    76.18009172947146,
    -86.50532032941678,
    24.01409824083091,
    -1.231739572450155,
    0.001208650973866179,
    -5395239384953e-18
  ];
  let xx = x, y = x, tmp = x + 5.5;
  tmp -= (x + 0.5) * Math.log(tmp);
  let ser = 1.000000000190015;
  for (let j = 0; j < 6; j++) ser += g[j] / ++y;
  return -tmp + Math.log(2.5066282746310007 * ser / xx);
}
function gammpQ(a, x) {
  if (x < 0 || a <= 0) return NaN;
  if (x === 0) return 1;
  if (x < a + 1) return 1 - gammaPSer(a, x);
  return gammaQCF(a, x);
}
function gammaPSer(a, x) {
  const ITMAX = 200, EPS = 3e-14;
  let ap = a, sum = 1 / a, del = sum;
  for (let n = 0; n < ITMAX; n++) {
    ap++;
    del *= x / ap;
    sum += del;
    if (Math.abs(del) < Math.abs(sum) * EPS) break;
  }
  return sum * Math.exp(-x + a * Math.log(x) - lgamma(a));
}
function gammaQCF(a, x) {
  const ITMAX = 300, EPS = 3e-14, FPMIN = 1e-300;
  let b = x + 1 - a;
  let c = 1 / FPMIN, d = 1 / b, h = d;
  for (let i = 1; i <= ITMAX; i++) {
    const an = -i * (i - a);
    b += 2;
    d = an * d + b;
    if (Math.abs(d) < FPMIN) d = FPMIN;
    c = b + an / c;
    if (Math.abs(c) < FPMIN) c = FPMIN;
    d = 1 / d;
    const del = d * c;
    h *= del;
    if (Math.abs(del - 1) < EPS) break;
  }
  return Math.exp(-x + a * Math.log(x) - lgamma(a)) * h;
}
function chi2sf(x, k) {
  if (x <= 0) return 1;
  return gammpQ(k / 2, x / 2);
}
function chi2cdf(x, k) {
  return 1 - chi2sf(x, k);
}

// src/core/ae.js
var BENEFITS = ["Death", "CI", "TPD", "IP"];
var DAYS_PER_YEAR = 365.25;
var HAS_COLUMN = { Death: "has_death", CI: "has_ci", TPD: "has_tpd", IP: "has_ip" };
var LAPSE_COLUMN = {
  Death: "death_lapse_date",
  CI: "ci_lapse_date",
  TPD: "tpd_lapse_date",
  IP: "ip_lapse_date"
};
var POLICY_DIMS = ["Gender", "OccupationClass", "SmokerStatus", "State", "DistributionChannel", "PremiumType", "InsideSuper"];
var RAW_DIM_COL = {
  Gender: "gender",
  OccupationClass: "occupation_class",
  SmokerStatus: "smoker_status",
  State: "state",
  DistributionChannel: "distribution_channel",
  PremiumType: "premium_type",
  InsideSuper: "inside_super"
};
var DIM_LABELS = {
  Gender: "Gender",
  OccupationClass: "Occupation Class",
  SmokerStatus: "Smoker Status",
  State: "State",
  DistributionChannel: "Distribution Channel",
  PremiumType: "Premium Type",
  InsideSuper: "Inside Super",
  PrimaryDiagnosisCategory: "Diagnosis"
};
function labelFor(canonical) {
  return DIM_LABELS[canonical] || canonical;
}
function ageBandLabel(age) {
  if (age == null || Number.isNaN(age)) return "Unknown";
  age = Math.trunc(age);
  if (age >= 65) return "60-64";
  if (age < 20) return "Under 20";
  const lo = 20 + 5 * Math.floor((age - 20) / 5);
  return `${lo}-${lo + 4}`;
}
function buildAssumptions(actuarial) {
  const out = {};
  const tables = actuarial?.expected_incidence_age_tables || {};
  const defaults = actuarial?.expected_incidence_default_rates || {};
  const gender = actuarial?.gender_factors || {};
  const occupation = actuarial?.occupation_multipliers || {};
  for (const b of BENEFITS) {
    const table = tables[b] || {};
    const pairs = Object.entries(table).map(([a, r]) => [parseInt(a, 10), parseFloat(r)]).filter(([a, r]) => Number.isFinite(a) && Number.isFinite(r)).sort((x, y) => x[0] - y[0]);
    if (!pairs.length) continue;
    out[b] = {
      benefit: b,
      ages: pairs.map((p) => p[0]),
      rates: pairs.map((p) => p[1]),
      defaultRate: defaults[b] == null ? null : parseFloat(defaults[b]),
      genderFactor: parseFloat(gender[b] ?? 1),
      occMult: Object.fromEntries(
        Object.entries(occupation).map(([occ, per]) => [String(occ), parseFloat((per || {})[b] ?? 1)])
      )
    };
  }
  return {
    benefits: out,
    calibrateToTarget: Boolean(actuarial?.calibrate_to_target ?? true)
  };
}
function npInterp(x, xs, ys) {
  const n = xs.length;
  if (x <= xs[0]) return ys[0];
  if (x >= xs[n - 1]) return ys[n - 1];
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) {
    const mid = lo + hi >> 1;
    if (xs[mid] <= x) lo = mid;
    else hi = mid;
  }
  const t = (x - xs[lo]) / (xs[hi] - xs[lo]);
  return ys[lo] + t * (ys[hi] - ys[lo]);
}
function expectedClaims(cells, benefit, model) {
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
      if (age < a.ages[0] || age > a.ages[a.ages.length - 1]) {
        ageOut++;
        ageOutPy += cells.personYears[i];
      }
    } else {
      const inside = age >= a.ages[0] && age <= a.ages[a.ages.length - 1];
      base = inside ? npInterp(age, a.ages, a.rates) : a.defaultRate;
      if (!inside) {
        ageOut++;
        ageOutPy += cells.personYears[i];
      }
    }
    const gender = cells.genders[i];
    const g = gender === "Female" ? a.genderFactor : 1;
    const occ = cells.occs[i];
    let o = 1, unm = false;
    if (Object.prototype.hasOwnProperty.call(a.occMult, occ)) o = a.occMult[occ];
    else unm = true;
    if (unm) {
      occUn++;
      occUnPy += cells.personYears[i];
    }
    const e = base * g * o / 1e3 * cells.personYears[i];
    expected[i] = e;
    total += e;
  }
  return {
    expected: Array.from(expected),
    note: {
      priced: n,
      total_expected: total,
      age_out_of_range: ageOut,
      age_out_of_range_person_years: ageOutPy,
      occupation_unmatched: occUn,
      occupation_unmatched_person_years: occUnPy,
      clamped_ages: a.defaultRate == null
    }
  };
}
function buildCells(exp, benefit, startYmd, endYmd) {
  let [start, end] = [startYmd, endYmd];
  if (end < start) [start, end] = [end, start];
  const hasArr = col(exp, HAS_COLUMN[benefit]);
  const posOf = [];
  for (let i = 0; i < exp.n; i++) if (hasArr[i]) posOf.push(i);
  const years = [];
  for (let y = Math.floor(start / 1e4); y <= Math.floor(end / 1e4); y++) years.push(y);
  const nYears = years.length;
  const yearStarts = years.map((y) => Math.max(dateToMs(ymdInt(y, 1, 1)), dateToMs(start)));
  const yearEnds = years.map((y) => Math.min(dateToMs(ymdInt(y, 12, 31)), dateToMs(end)));
  const policyIds = [];
  const policyGenders = [], policyOccs = [], dimCodes = {}, dimLevels = {};
  for (const d of POLICY_DIMS) {
    dimCodes[d] = [];
    dimLevels[d] = null;
  }
  const dimRaw = Object.fromEntries(POLICY_DIMS.map((d) => [d, decodeCol(exp, RAW_DIM_COL[d])]));
  const levelMaps = {};
  for (const d of POLICY_DIMS) {
    const levels = [...new Set(dimRaw[d])].sort();
    levelMaps[d] = new Map(levels.map((l, i) => [l, i]));
    dimLevels[d] = levels;
  }
  const dobMs = col(exp, "date_of_birth").map((v) => v ? dateToMs(v) : null);
  const issueMs = col(exp, "policy_issue_date").map((v) => v ? dateToMs(v) : null);
  const expiryMs = col(exp, "policy_expiry_date").map((v) => v ? dateToMs(v) : null);
  const lapseMs = col(exp, LAPSE_COLUMN[benefit]).map((v) => v ? dateToMs(v) : null);
  const policyPos = [], yearIdx = [], ageArr = [], personYears = [];
  const lapsedArr = [], policyIssue = [], policyLapse = [], policyEffExpiry = [];
  const lookup = new Int32Array(Math.max(posOf.length * nYears, 1)).fill(-1);
  posOf.forEach((raw2, p) => {
    policyIds.push(strAt(exp, "policy_id", raw2));
    policyGenders.push(strAt(exp, "gender", raw2));
    policyOccs.push(strAt(exp, "occupation_class", raw2));
    for (const d of POLICY_DIMS) dimCodes[d].push(levelMaps[d].get(strAt(exp, RAW_DIM_COL[d], raw2)) ?? 0);
    const issue = issueMs[raw2];
    const expiry = expiryMs[raw2];
    const lapse = lapseMs[raw2];
    lapsedArr.push(lapse != null);
    let eff = null;
    if (expiry != null && lapse != null) eff = Math.min(expiry, lapse);
    else eff = expiry != null ? expiry : lapse;
    policyIssue.push(issue);
    policyLapse.push(lapse);
    policyEffExpiry.push(eff);
    if (eff == null || issue == null || dobMs[raw2] == null) return;
    for (let yi = 0; yi < nYears; yi++) {
      const gs = Math.max(issue, yearStarts[yi]);
      const ge = Math.min(eff, yearEnds[yi]);
      const days = Math.round((ge - gs) / 864e5) + 1;
      if (!(days > 0)) continue;
      const cell = personYears.length;
      lookup[p * nYears + yi] = cell;
      policyPos.push(p);
      yearIdx.push(yi);
      personYears.push(days / DAYS_PER_YEAR);
      ageArr.push(Math.floor((dateToMs(ymdInt(years[yi], 1, 1)) - dobMs[raw2]) / 864e5 / 365));
    }
  });
  return {
    benefit,
    studyYears: years,
    yearIdx,
    policyPos,
    age: ageArr,
    personYears,
    policyIds,
    dimCodes,
    dimLevels,
    lookup,
    nYears,
    genders: policyPos.map((p) => policyGenders[p]),
    occs: policyPos.map((p) => policyOccs[p]),
    policyGenders,
    policyOccs,
    lapsed: lapsedArr,
    policyIssue,
    policyLapse,
    policyEffExpiry,
    expected: [],
    assumptionNote: {},
    nCells: personYears.length
  };
}
function decodeCol(tbl, name) {
  const c = tbl.cols[name];
  if (!c) return new Array(tbl.n).fill("");
  const raw2 = c.dict ? c.vals.map((ci) => c.dict[ci] ?? "") : c.vals.map((v) => String(v));
  if (name === "inside_super") return raw2.map(yesNo);
  return raw2;
}
var SUPER_TRUE = /* @__PURE__ */ new Set(["Yes", "True", "TRUE", "true", "1"]);
function yesNo(v) {
  return SUPER_TRUE.has(String(v)) ? "Yes" : "No";
}
function strAt(tbl, name, i) {
  const c = tbl.cols[name];
  if (!c) return "";
  const v = c.dict ? c.dict[c.vals[i]] ?? "" : String(c.vals[i]);
  if (name === "inside_super") return yesNo(v);
  return String(v);
}
function claimCounts(cells, claims, basis = "incurred") {
  const counts = new Array(cells.nCells).fill(0);
  if (!claims || !claims.n || !cells.nCells) return { counts, unmatched: 0 };
  const posOf = /* @__PURE__ */ new Map();
  cells.policyIds.forEach((id, i) => posOf.set(id, i));
  const yIdxOf = /* @__PURE__ */ new Map();
  cells.studyYears.forEach((y, i) => yIdxOf.set(y, i));
  const outcomes = basis === "accepted" ? decodeCol(claims, "claim_outcome") : null;
  const onset = col(claims, "claim_onset_date");
  const policyIds = decodeCol(claims, "policy_id");
  let unmatched = 0;
  for (let i = 0; i < claims.n; i++) {
    if (outcomes && outcomes[i] !== "Accepted") continue;
    const p = posOf.get(policyIds[i]);
    const year = Math.floor(onset[i] / 1e4);
    const yi = p == null ? void 0 : yIdxOf.get(year);
    const cell = p == null || yi === void 0 ? -1 : cells.lookup[p * cells.nYears + yi];
    if (cell == null || cell < 0) {
      unmatched++;
      continue;
    }
    counts[cell]++;
  }
  return { counts, unmatched };
}
function groupCells(cells, dims, counts = null) {
  const hasExp = cells.expected && cells.expected.length === cells.nCells;
  if (!dims.length) {
    const row = {
      PersonYears: cells.personYears.reduce((s, v) => s + v, 0),
      ClaimCount: counts ? counts.reduce((s, v) => s + v, 0) : 0,
      Cells: cells.nCells
    };
    if (hasExp) row.ExpectedClaims = cells.expected.reduce((s, v) => s + v, 0);
    return [row];
  }
  const codeArrays = dims.map((d) => cellCodes(cells, d));
  const levelLists = dims.map((d) => cellLevelLabels(cells, d));
  const groups = /* @__PURE__ */ new Map();
  for (let i = 0; i < cells.nCells; i++) {
    let key = "";
    for (let j = 0; j < dims.length; j++) key += (j ? "" : "") + codeArrays[j][i];
    let g = groups.get(key);
    if (!g) {
      g = codeArrays.map((ca) => ca[i]).concat([0, 0, 0, 0]);
      groups.set(key, g);
    }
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
  return (a, b) => {
    const ca = a.split("").map(Number), cb = b.split("").map(Number);
    for (let i = 0; i < k; i++) {
      if (ca[i] !== cb[i]) return ca[i] - cb[i];
    }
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
  const canonical = d;
  const perPolicy = cells.dimCodes[canonical];
  if (!perPolicy) throw new Error(`Unknown grouping dimension ${d}`);
  return cells.policyPos.map((p) => perPolicy[p]);
}
function cellLevelLabels(cells, d) {
  if (d === "Year") return cells.studyYears.map(String);
  if (d === "Age") return [...new Set(cells.age)].sort((a, b) => a - b).map(String);
  if (d === "AgeBand") {
    const seen = [];
    for (const a of cells.age) {
      const b = ageBandLabel(a);
      if (!seen.includes(b)) seen.push(b);
    }
    return seen;
  }
  return cells.dimLevels[d];
}
function dedupeOrder(arr) {
  return [...new Set(arr)];
}
function oeTableWithCI(observed, expected, confidence) {
  const alpha = 1 - confidence;
  const z = normPpf(1 - alpha / 2);
  const rows = [];
  for (let i = 0; i < observed.length; i++) {
    const obs = Number(observed[i]), exp = Number(expected[i]);
    const usable = Number.isFinite(obs) && Number.isFinite(exp) && exp > 0;
    if (!usable) {
      rows.push({ AERatio: null, LowerCI: null, UpperCI: null });
      continue;
    }
    const ratio = obs / exp;
    const lower = obs > 0 ? obs * Math.pow(1 - 1 / (9 * Math.max(obs, 1e-9)) - z / (3 * Math.sqrt(Math.max(obs, 1e-9))), 3) / exp : 0;
    const upper = (obs + 1) * Math.pow(1 - 1 / (9 * (obs + 1)) + z / (3 * Math.sqrt(obs + 1)), 3) / exp;
    rows.push({ AERatio: ratio, LowerCI: lower, UpperCI: upper });
  }
  return rows;
}
function credibilityZ(counts, threshold) {
  const t = threshold && isFinite(threshold) ? threshold : 1082.41;
  return counts.map((c) => Math.max(0, Math.min(Number(c) / t, 1)));
}
function credibilityWeightedAE(observed, expected, credibility) {
  return observed.map((_, i) => {
    const o = Number(observed[i]), e = Number(expected[i]);
    const usable = Number.isFinite(o) && Number.isFinite(e) && e > 0;
    const z = Number(credibility[i]) || 0;
    return usable ? z * (o / e) + (1 - z) : null;
  });
}
function chiSquaredFromCounts(observed, expected) {
  let chi = 0, used = 0;
  for (let i = 0; i < observed.length; i++) {
    const o = Number(observed[i]), e = Number(expected[i]);
    if (Number.isFinite(o) && Number.isFinite(e) && e > 0) {
      chi += (o - e) ** 2 / e;
      used++;
    }
  }
  const excluded = observed.length - used;
  if (used < 2) {
    return { ChiSquared: null, PValue: null, DegreesOfFreedom: Math.max(used - 1, 0), CellsUsed: used, CellsExcluded: excluded };
  }
  const dof = used - 1;
  return { ChiSquared: round2(chi), PValue: chi2sf(chi, dof), DegreesOfFreedom: dof, CellsUsed: used, CellsExcluded: excluded };
}
var round2 = (x) => Math.round(x * 100) / 100;
function rateDimensions(benefit) {
  return benefit === "IP" || benefit === "CI" || benefit === "TPD" || benefit === "Death" ? [...POLICY_DIMS] : [];
}
function scored(priced, dims, cfg2, { dimension = "", levelCol = "" } = {}) {
  const ci = oeTableWithCI(priced.map((r) => r.ClaimCount), priced.map((r) => r.ExpectedClaims), cfg2.confidence_level);
  const z = credibilityZ(priced.map((r) => r.ClaimCount), cfg2.full_credibility_threshold);
  const w = credibilityWeightedAE(priced.map((r) => r.ClaimCount), priced.map((r) => r.ExpectedClaims), z);
  return priced.map((r, i) => ({
    ...r,
    ...ci[i],
    Level: levelCol && r[levelCol] != null ? String(r[levelCol]) : dims.length > 1 ? dims.map((d) => String(r[d])).join(" | ") : String(r[dims[0]]),
    Dimension: dimension || dims.map((d) => labelFor(d)).join(" + "),
    CredibilityZ: z[i],
    WeightedAE: w[i],
    MeetsMinCohort: r.PersonYears >= cfg2.min_cohort_size,
    ObservedRate: r.PersonYears ? r.ClaimCount / r.PersonYears * cfg2.scale_factor : null,
    AssumptionRate: r.PersonYears ? r.ExpectedClaims / r.PersonYears * cfg2.scale_factor : null
  }));
}
function buildAE(bundle2, cfg2) {
  const model = buildAssumptions(bundle2.actuarial);
  const benefits = BENEFITS.filter((b) => bundle2.claims[b] && bundle2.claims[b].n >= 0);
  const targets = bundle2.meta.targets || {};
  const frames2 = {
    ae_summary: [],
    ae_by_year: [],
    ae_by_factor: [],
    ae_by_factor_year: [],
    ae_spine: [],
    credibility_scores: [],
    chi_squared_test: [],
    assumption_coverage: []
  };
  const grids = {};
  for (const benefit of benefits) {
    const cells = buildCells(bundle2.exposure, benefit, cfg2.study_start, cfg2.study_end);
    const { expected, note } = expectedClaims(cells, benefit, model);
    cells.expected = expected;
    cells.assumptionNote = note;
    grids[benefit] = cells;
    const claims = bundle2.claims[benefit];
    if (!cells.nCells || !claims) continue;
    const { counts, unmatched } = claimCounts(cells, claims, cfg2.numerator_basis);
    cells.counts = counts;
    cells.unmatched = unmatched;
    const year = scored(groupCells(cells, ["Year"], counts), ["Year"], cfg2).map((r) => ({ Benefit: benefit, ...r }));
    frames2.ae_by_year.push(...year);
    const dimFrames = {};
    for (const dim of rateDimensions(benefit)) {
      const single = scored(groupCells(cells, [dim], counts), [dim], cfg2).map((r) => ({ Benefit: benefit, ...r }));
      dimFrames[dim] = single;
      const both = scored(
        groupCells(cells, [dim, "Year"], counts),
        [dim, "Year"],
        cfg2,
        { dimension: labelFor(dim), levelCol: dim }
      ).map((r) => ({ Benefit: benefit, ...r }));
      frames2.ae_by_factor_year.push(...both);
      frames2.credibility_scores.push(...both.map((r) => ({
        Benefit: r.Benefit,
        Dimension: r.Dimension,
        Level: r.Level,
        PersonYears: r.PersonYears,
        ClaimCount: r.ClaimCount,
        ExpectedClaims: r.ExpectedClaims,
        AERatio: r.AERatio,
        CredibilityZ: r.CredibilityZ,
        WeightedAE: r.WeightedAE,
        MeetsMinCohort: r.MeetsMinCohort
      })));
    }
    frames2.byFactorDim = frames2.byFactorDim || {};
    frames2.byFactorDim[benefit] = dimFrames;
    for (const dim of rateDimensions(benefit)) frames2.ae_by_factor.push(...dimFrames[dim]);
    const spine = groupCells(cells, ["Age", "Gender", "OccupationClass", "Year"], counts).map((r) => ({
      Benefit: benefit,
      ...r,
      Actual: r.ClaimCount,
      AE: r.ExpectedClaims > 0 ? r.ClaimCount / r.ExpectedClaims : null
    }));
    frames2.ae_spine.push(...spine);
    const chi = chiSquaredFromCounts(spine.map((r) => r.Actual), spine.map((r) => r.ExpectedClaims));
    chi.Benefit = benefit;
    chi.NumeratorBasis = cfg2.numerator_basis;
    frames2.chi_squared_test.push(chi);
    const observed = spine.reduce((s, r) => s + r.Actual, 0);
    const expectedSum = spine.reduce((s, r) => s + r.ExpectedClaims, 0);
    const py = spine.reduce((s, r) => s + r.PersonYears, 0);
    const overall = oeTableWithCI([observed], [expectedSum], cfg2.confidence_level)[0];
    const z = credibilityZ([observed], cfg2.full_credibility_threshold)[0];
    const target = Number(targets[benefit] || 0) || 0;
    frames2.ae_summary.push({
      Benefit: benefit,
      ClaimCount: observed,
      ExpectedClaims: expectedSum,
      PersonYears: py,
      AERatio: expectedSum > 0 ? observed / expectedSum : null,
      LowerCI: overall.LowerCI,
      UpperCI: overall.UpperCI,
      CredibilityZ: z,
      WeightedAE: credibilityWeightedAE([observed], [expectedSum], [z])[0],
      ObservedRate: py ? observed / py * cfg2.scale_factor : null,
      AssumptionRate: py ? expectedSum / py * cfg2.scale_factor : null,
      UnmatchedClaims: unmatched,
      NumeratorBasis: cfg2.numerator_basis,
      ConfidenceLevel: cfg2.confidence_level,
      ClaimTarget: target,
      TargetOverAssumption: expectedSum > 0 ? target / expectedSum : null,
      ExperienceVsTarget: target > 0 ? observed / target : null,
      CalibratedToTarget: model.calibrateToTarget
    });
    const noteObj = cells.assumptionNote || {};
    frames2.assumption_coverage.push({
      Benefit: benefit,
      PersonYears: py,
      Cells: spine.length,
      AgeOutsideTablePersonYears: Number(noteObj.age_out_of_range_person_years || 0),
      OccupationUnmatchedPersonYears: Number(noteObj.occupation_unmatched_person_years || 0),
      AgesClampedRatherThanDefaulted: Boolean(noteObj.clamped_ages)
    });
  }
  frames2.grids = grids;
  return frames2;
}

// src/core/termination.js
var DURATION_EDGES = [0, 1, 2, 5, 10, Infinity];
var DURATION_LABELS = ["<1 yr", "1-2 yrs", "2-5 yrs", "5-10 yrs", "10 yrs+"];
var DAY = 864e5;
var SEP = "";
function durationBand(yrs) {
  for (let i = 0; i < 5; i++) if (yrs >= DURATION_EDGES[i] && yrs < DURATION_EDGES[i + 1]) return DURATION_LABELS[i];
  return null;
}
var round3 = (x) => Math.round(x * 1e3) / 1e3;
function startOfDay(ymd2) {
  return Date.UTC(Math.floor(ymd2 / 1e4), Math.floor(ymd2 / 100) % 100 - 1, ymd2 % 100);
}
function endOfDay(ymd2) {
  return Date.UTC(Math.floor(ymd2 / 1e4), Math.floor(ymd2 / 100) % 100 - 1, ymd2 % 100) + 86399999;
}
function rateRow(py, lapses, cfg2) {
  return {
    PersonYears: py,
    Lapses: lapses,
    AnnualisedLapseRate: py > 0 ? lapses / py : null,
    MeetsMinCohort: py >= cfg2.min_cohort_size
  };
}
function inForceAt(cells, year) {
  const jan1 = Date.UTC(year, 0, 1);
  let n = 0;
  for (let p = 0; p < cells.policyIssue.length; p++) {
    if (cells.policyIssue[p] != null && cells.policyIssue[p] <= jan1 && cells.policyEffExpiry[p] != null && cells.policyEffExpiry[p] >= jan1) n++;
  }
  return n;
}
function lapseOne(cells, cfg2) {
  const startMs = startOfDay(cfg2.study_start), endMs = endOfDay(cfg2.study_end);
  const inWindow = [];
  cells.policyLapse.forEach((ms, p) => {
    if (ms != null && ms >= startMs && ms <= endMs) inWindow.push(p);
  });
  const lapYear = inWindow.map((p) => ({ p, y: new Date(cells.policyLapse[p]).getUTCFullYear() }));
  const byYear = /* @__PURE__ */ new Map();
  lapYear.forEach(({ y }) => byYear.set(y, (byYear.get(y) || 0) + 1));
  const exposedYear = groupCells(cells, ["Year"]);
  const lapse_by_year = exposedYear.map((r) => ({
    Benefit: cells.benefit,
    Year: r.Year,
    ...rateRow(r.PersonYears, byYear.get(r.Year) || 0, cfg2),
    InForceAtYearStart: inForceAt(cells, r.Year)
  }));
  const lapse_by_factor = [], lapse_by_factor_year = [];
  for (const dim of POLICY_DIMS) {
    const levels = cells.dimLevels[dim];
    const codesPerPolicy = cells.dimCodes[dim];
    const cLY = /* @__PURE__ */ new Map(), cL = /* @__PURE__ */ new Map();
    lapYear.forEach(({ p, y }) => {
      const lvl = levels[codesPerPolicy[p]];
      cLY.set(`${lvl}${SEP}${y}`, (cLY.get(`${lvl}${SEP}${y}`) || 0) + 1);
      cL.set(lvl, (cL.get(lvl) || 0) + 1);
    });
    const expLY = groupCells(cells, [dim, "Year"]);
    const totals = /* @__PURE__ */ new Map();
    for (const r of expLY) {
      lapse_by_factor_year.push({
        Benefit: cells.benefit,
        Level: String(r[dim]),
        Year: r.Year,
        ...rateRow(r.PersonYears, cLY.get(`${r[dim]}${SEP}${r.Year}`) || 0, cfg2),
        Dimension: labelFor(dim)
      });
      const t = totals.get(r[dim]) || { py: 0 };
      t.py += r.PersonYears;
      totals.set(r[dim], t);
    }
    for (const [lvl, t] of totals) {
      lapse_by_factor.push({
        Benefit: cells.benefit,
        Level: String(lvl),
        ...rateRow(t.py, cL.get(lvl) || 0, cfg2),
        Dimension: labelFor(dim)
      });
    }
  }
  const durations = inWindow.map((p) => (cells.policyLapse[p] - cells.policyIssue[p]) / DAY / 365.25);
  const bandRows = [];
  const totalLapses = inWindow.length;
  for (let i = 0; i < DURATION_LABELS.length; i++) {
    const inBand = durations.filter((d) => durationBand(d) === DURATION_LABELS[i]);
    if (!inBand.length) continue;
    bandRows.push({
      Benefit: cells.benefit,
      DurationBand: DURATION_LABELS[i],
      Lapses: inBand.length,
      MeanDurationYears: round3(inBand.reduce((s, v) => s + v, 0) / inBand.length),
      ShareOfLapsed: totalLapses ? inBand.length / totalLapses : null
    });
  }
  const totalPy = exposedYear.reduce((s, r) => s + r.PersonYears, 0);
  const sortedD = [...durations].sort((a, b) => a - b);
  const median2 = sortedD.length ? sortedD.length % 2 ? sortedD[(sortedD.length - 1) / 2] : (sortedD[sortedD.length / 2 - 1] + sortedD[sortedD.length / 2]) / 2 : null;
  const attached = cells.policyIds.length;
  const lapse_summary = {
    Benefit: cells.benefit,
    PoliciesAttached: attached,
    PoliciesLapsed: totalLapses,
    LapseShare: attached ? totalLapses / attached : null,
    TotalPersonYears: totalPy,
    MeanAnnualisedLapseRate: totalPy ? totalLapses / totalPy : null,
    MedianDurationAtLapseYears: median2,
    MeanDurationAtLapseYears: sortedD.length ? sortedD.reduce((s, v) => s + v, 0) / sortedD.length : null,
    AssumedLapseBasisInBundle: false
  };
  return { lapse_by_year, lapse_by_factor, lapse_by_factor_year, lapse_by_duration: bandRows, lapse_summary: [lapse_summary] };
}
function buildTermination(grids, cfg2) {
  const out = { lapse_by_year: [], lapse_by_factor: [], lapse_by_factor_year: [], lapse_by_duration: [], lapse_summary: [] };
  for (const benefit of Object.keys(grids)) {
    const r = lapseOne(grids[benefit], cfg2);
    for (const k of Object.keys(out)) out[k].push(...r[k]);
  }
  return out;
}

// src/core/recovery.js
var RECOVERY = "IP Termination";
var RECOVERED_LABEL = "Recovery/Return to Work";
var MONTH_DAYS = 30;
var DIAG_DIM = "PrimaryDiagnosisCategory";
function ymdToMs(ymd2) {
  return Date.UTC(Math.floor(ymd2 / 1e4), Math.floor(ymd2 / 100) % 100 - 1, ymd2 % 100);
}
function recoveryCurves(actuarial) {
  const all2 = actuarial?.assumed_recovery_curves || {};
  return all2.IP || null;
}
function buildRecovery(claims, policyDims, curves, cfg2) {
  const n = claims.n;
  const durArr = colRaw(claims, "claim_duration_months");
  const onsetArr = colRaw(claims, "claim_onset_date");
  const termArr = colRaw(claims, "termination_reason");
  const diagArr = colRaw(claims, "primary_diagnosis_category");
  const policyArr = colRaw(claims, "policy_id");
  const startMs = ymdToMs(cfg2.study_start);
  const endMs = ymdToMs(cfg2.study_end);
  const diagNames = Object.keys(curves).sort();
  const width = Math.max(...diagNames.map((d) => curves[d].length));
  const diagIdx = new Map(diagNames.map((d, i) => [d, i]));
  const curvesFlat = diagNames.map((d) => curves[d].map(Number));
  const usableClaims = [];
  for (let i = 0; i < n; i++) {
    const dur = Math.trunc(Number(durArr[i]) || 0);
    const di = diagIdx.get(diagArr[i]);
    const onset = onsetArr[i];
    if (di === void 0 || !(dur > 0) || !(onset && ymdToMs(onset) < endMs)) continue;
    usableClaims.push({ i, dur, di, onsetMs: ymdToMs(onset), recovered: strAt2(claims, "termination_reason", i) === RECOVERED_LABEL });
  }
  const groups = { year: /* @__PURE__ */ new Map(), summary: /* @__PURE__ */ new Map() };
  const byDim = /* @__PURE__ */ new Map();
  const dims = ["Gender", "OccupationClass", "SmokerStatus", "State", "DistributionChannel", "PremiumType", "InsideSuper", DIAG_DIM];
  for (const d of dims) byDim.set(d, { level: /* @__PURE__ */ new Map(), levelYear: /* @__PURE__ */ new Map() });
  for (const c of usableClaims) {
    const curve = curvesFlat[c.di];
    const pd = policyDims[policyArr[c.i]] || {};
    const dimVals = { ...pd, [DIAG_DIM]: diagArr[c.i] };
    for (let m = 0; m < width; m++) {
      const startM = c.onsetMs + m * MONTH_DAYS * 864e5;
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
    if (!g) {
      g = mk();
      map.set(key, g);
    }
    g.cells++;
    if (Number.isFinite(rate)) g.expected += rate;
    if (ev) g.events++;
  }
  function mk() {
    return { cells: 0, expected: 0, events: 0 };
  }
  function frame(g) {
    return {
      ClaimCount: g.events,
      ExpectedClaims: g.expected,
      PersonYears: g.cells / 12,
      Cells: g.cells
    };
  }
  function scored2(base, dims2, { dimension = "", levelCol = "" } = {}) {
    const ci = oeTableWithCI(base.map((r) => r.ClaimCount), base.map((r) => r.ExpectedClaims), cfg2.confidence_level);
    const z = credibilityZ(base.map((r) => r.ClaimCount), cfg2.full_credibility_threshold);
    const w = credibilityWeightedAE(base.map((r) => r.ClaimCount), base.map((r) => r.ExpectedClaims), z);
    return base.map((r, k) => ({
      ...r,
      ...ci[k],
      Level: levelCol && r[levelCol] != null ? String(r[levelCol]) : dims2.length > 1 ? dims2.map((d) => String(r[d])).join(" | ") : String(r[dims2[0]]),
      Dimension: dimension || dims2.map((d) => labelFor(d)).join(" + "),
      CredibilityZ: z[k],
      WeightedAE: w[k],
      MeetsMinCohort: r.PersonYears >= cfg2.min_cohort_size,
      ObservedRate: r.PersonYears ? r.ClaimCount / r.PersonYears * cfg2.scale_factor : null,
      AssumptionRate: r.PersonYears ? r.ExpectedClaims / r.PersonYears * cfg2.scale_factor : null,
      Benefit: RECOVERY
    }));
  }
  const byYearRows = [...groups.year.entries()].sort((a, b) => a[0] - b[0]).map(([y, g]) => ({ Year: y, ...frame(g) }));
  const recovery_by_year = scored2(byYearRows, ["Year"], { dimension: "Experience year" }).map((r) => ({ ...r, Level: String(r.Year) }));
  const recovery_by_factor = [], recovery_by_factor_year = [];
  for (const d of dims) {
    const { level, levelYear } = byDim.get(d);
    const levelOrder = [...level.keys()];
    const rows = levelOrder.map((lvl) => ({ [d === DIAG_DIM ? DIAG_DIM : d]: lvl, ...frame(level.get(lvl)) }));
    rows.sort((a, b) => cmpLevel(a[d === DIAG_DIM ? DIAG_DIM : d], b[d === DIAG_DIM ? DIAG_DIM : d]));
    recovery_by_factor.push(...scored2(rows, [d], { dimension: labelFor(d), levelCol: d }));
    const lyRows = [...levelYear.entries()].map(([k, g]) => {
      const [lvl, year] = splitLast(k);
      return { [d]: lvl, Year: Number(year), ...frame(g) };
    });
    lyRows.sort((a, b) => cmpLevel(a[d], b[d]) || a.Year - b.Year);
    recovery_by_factor_year.push(...scored2(lyRows, [d, "Year"], { dimension: labelFor(d), levelCol: d }));
  }
  const summaryRow = { ...frame(groups.summary.get("all")), Level: "All durations", Dimension: "All durations" };
  const recovery_summary = scored2([summaryRow], ["Level"], {}).map((r) => ({
    ...r,
    Level: "All durations",
    Dimension: "All durations"
  }));
  recovery_summary.forEach((r) => {
    delete r.Cells;
  });
  return { recovery_summary, recovery_by_year, recovery_by_factor, recovery_by_factor_year };
}
function splitLast(k) {
  const i = k.lastIndexOf("");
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
function strAt2(tbl, name, i) {
  const c = tbl.cols[name];
  if (!c) return "";
  return String(c.dict ? c.dict[c.vals[i]] ?? "" : c.vals[i]);
}
function policyDimMap(exp) {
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

// src/core/assumption.js
function buildAssumptionFrames(bundle2) {
  const act = bundle2.actuarial || {};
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
    assumption_multipliers.push({ Benefit: b, Factor: "Gender \u2014 Female", Value: Number(gender[b] ?? 1) });
    assumption_multipliers.push({ Benefit: b, Factor: "Gender \u2014 Male", Value: 1 });
    assumption_multipliers.push({
      Benefit: b,
      Factor: "Outside table ages",
      Value: defaults[b] == null ? null : Number(defaults[b])
    });
    for (const occ of Object.keys(occupation).sort()) {
      assumption_multipliers.push({
        Benefit: b,
        Factor: `Occupation \u2014 ${occ}`,
        Value: Number(occupation[occ][b] ?? 1)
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

// src/core/pipeline.js
function buildAll(bundle2, cfg2) {
  const frames2 = buildAE(bundle2, cfg2);
  const grids = frames2.grids;
  delete frames2.grids;
  frames2._grids = grids;
  Object.assign(frames2, buildTermination(grids, cfg2));
  const curves = bundle2.actuarial?.assumed_recovery_curves?.IP || null;
  const recovery = curves ? buildRecovery(bundle2.claims.IP, policyDimMap(bundle2.exposure), curves, cfg2) : {
    recovery_summary: [],
    recovery_by_year: [],
    recovery_by_factor: [],
    recovery_by_factor_year: []
  };
  Object.assign(frames2, recovery);
  frames2.recovery_available = recovery.recovery_by_year.length > 0;
  Object.assign(frames2, buildAssumptionFrames(bundle2));
  frames2.benefits_available = Object.keys(grids);
  frames2.study_period = [cfg2.study_start, cfg2.study_end];
  frames2.audit_census = buildCensus(bundle2, cfg2, frames2);
  return frames2;
}
function buildCensus(bundle2, cfg2, frames2) {
  const rows = [];
  const stamp = (/* @__PURE__ */ new Date()).toISOString().replace("T", " ").slice(0, 19);
  rows.push({ at: stamp, kind: "bundle", detail: `Loaded embedded sample bundle ${bundle2.meta.fingerprint} (${bundle2.meta.n_policies.toLocaleString("en-AU")} policies, sample of ${bundle2.meta.source_fingerprint})` });
  for (const b of Object.keys(frames2.ae_summary.reduce((m, r) => (m[r.Benefit] = 1, m), {}))) {
    const cov = frames2.assumption_coverage.find((r) => r.Benefit === b) || {};
    const s = frames2.ae_summary.find((r) => r.Benefit === b) || {};
    rows.push({
      at: stamp,
      kind: "expected",
      detail: `${b} expected side \u2014 ${Number(cov.Cells || 0).toLocaleString("en-AU")} cells priced; ${(s.ExpectedClaims || 0).toLocaleString("en-AU", { maximumFractionDigits: 1 })} expected claims` + (cov.AgeOutsideTablePersonYears ? `; ${Math.round(cov.AgeOutsideTablePersonYears).toLocaleString("en-AU")} person-years outside the priced age range` : "")
    });
    const unm = s.UnmatchedClaims || 0;
    if (unm) rows.push({ at: stamp, kind: "exclusion", detail: `${b}: ${unm.toLocaleString("en-AU")} claims fell outside the in-force grid and were excluded from observed counts` });
  }
  if (frames2.recovery_available) {
    rows.push({ at: stamp, kind: "expected", detail: "IP termination priced per disabled claim-month against the bundle's assumed recovery curves" });
  }
  rows.push({ at: stamp, kind: "config", detail: `window ${cfg2.study_start}\u2192${cfg2.study_end} \xB7 confidence ${cfg2.confidence_level} \xB7 numerator ${cfg2.numerator_basis} \xB7 scale ${cfg2.scale_factor} \xB7 full credibility ${cfg2.full_credibility_threshold} \xB7 min cohort ${cfg2.min_cohort_size}` });
  return rows;
}

// src/core/stats-engine.js
var normSf = (x) => 1 - normCdf(x);
var METHOD_VERSION = "2026-11-pockets-conditioned-on-line";
var KIND_TEST = "test";
var KIND_DESCRIPTIVE = "descriptive";
var KIND_CAVEAT = "caveat";
var INFO = "info";
var WATCH = "watch";
var MATERIAL = "material";
var MAX_EVIDENCE_ROWS = 40;
var FACTOR_NONE = "No factor";
var RECOVERY2 = "IP Termination";
function alphaFor(confidence) {
  return pyRound(1 - confidence, 10);
}
function materialLevel(alpha) {
  return pyRound(alpha / 10, 10);
}
var isNum = (v) => typeof v === "number" && Number.isFinite(v);
function num(v, d = null) {
  const x = toFloat(v);
  if (x == null) return null;
  return d == null ? x : pyRound(x, d);
}
function toFloat(value) {
  if (value == null || value === "" || typeof value === "boolean") return null;
  const x = Number(value);
  return Number.isFinite(x) ? x : null;
}
function nz(v, dflt = 0) {
  const x = toFloat(v);
  return x == null ? dflt : x;
}
function pyRound(v, d = 0) {
  if (!isNum(v)) return v;
  const neg = v < 0;
  const x = Math.abs(v);
  const m = Math.pow(10, d);
  const scaled = x * m;
  const fl = Math.floor(scaled);
  const frac = scaled - fl;
  let r;
  if (frac > 0.5) r = fl + 1;
  else if (frac < 0.5) r = fl;
  else r = fl % 2 === 0 ? fl : fl + 1;
  const out = r / m;
  return neg ? -out : out;
}
function fixedStr(v, f) {
  if (v == null || !Number.isFinite(v)) return String(v);
  const neg = Object.is(v, -0) ? false : v < 0;
  const s = Math.abs(v).toFixed(55);
  let [ip, fp] = s.split(".");
  fp = (fp || "").padEnd(f + 35, "0");
  let keep = fp.slice(0, f);
  const nxt = fp.slice(f);
  let up = false;
  const nd = nxt[0];
  if (nd > "5") up = true;
  else if (nd === "5") {
    if (/[^0]/.test(nxt.slice(1))) up = true;
    else {
      const last = f === 0 ? ip.charCodeAt(ip.length - 1) - 48 : keep.charCodeAt(f - 1) - 48;
      up = last % 2 === 1;
    }
  }
  if (up) {
    let d = (f === 0 ? ip : ip + keep).split("");
    let i = d.length - 1;
    while (i >= 0) {
      if (d[i] === "9") {
        d[i] = "0";
        i--;
      } else {
        d[i] = String(+d[i] + 1);
        break;
      }
    }
    if (i < 0) d.unshift("1");
    const joined = d.join("");
    ip = joined.slice(0, ip.length);
    keep = joined.slice(ip.length);
  }
  if (f > 0) keep = keep.replace(/0+$/, "");
  let out = f > 0 && keep ? `${ip}.${keep}` : ip;
  if (neg && parseFloat(out) !== 0) out = "-" + out;
  return out;
}
function commaGroup(s) {
  let neg = false;
  if (s[0] === "-") {
    neg = true;
    s = s.slice(1);
  }
  const parts = s.split(".");
  parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return (neg ? "-" : "") + parts.join(".");
}
function fSign(v, f = 2) {
  const x = toFloat(v) ?? 0;
  return (x < 0 ? "-" : "+") + fixedStr(Math.abs(x), f);
}
function f0(v) {
  return commaGroup(fixedStr(toFloat(v) ?? 0, 0));
}
function s0(v) {
  const x = toFloat(v) ?? 0;
  return (x < 0 ? "-" : "+") + commaGroup(fixedStr(Math.abs(x), 0));
}
function pct(v, f = 0) {
  return fixedStr((toFloat(v) ?? 0) * 100, f) + "%";
}
function pyG(v, p = 6) {
  const x = toFloat(v);
  if (x == null) return String(v);
  if (x === 0) return "0";
  const neg = x < 0;
  const a = Math.abs(x);
  const e = Math.floor(Math.log10(a));
  let out;
  if (e < -4 || e >= p) out = a.toExponential(Math.max(0, p - 1)).replace(/e([+-])(\d)$/, "e$10$2");
  else out = a.toFixed(Math.max(0, p - 1 - e));
  if (out.includes(".")) out = out.replace(/0+$/, "").replace(/\.$/, "");
  return (neg && parseFloat(out) !== 0 ? "-" : "") + out;
}
function g4(v) {
  return pyG(v, 4);
}
function tightP(p) {
  const x = toFloat(p);
  if (x == null) return null;
  if (x < 1e-6) return Number(x.toExponential(3));
  return pyRound(x, 6);
}
function sfc32(seed) {
  let a = seed >>> 0 || 2654435769, b = seed * 1812433253 + 1 >>> 0;
  let c = seed * 2654435761 + 7 >>> 0, d = seed * 2246822507 + 13 >>> 0;
  for (let i = 0; i < 8; i++) {
    a >>>= 0;
    nextUint();
  }
  function nextUint() {
    a >>>= 0;
    b >>>= 0;
    c >>>= 0;
    d >>>= 0;
    let t = a + b | 0;
    a = b ^ b >>> 9;
    b = c + (c << 3) | 0;
    c = c << 21 | c >>> 11;
    d = d + 1 | 0;
    t = t + d | 0;
    c = c + t | 0;
    return t >>> 0;
  }
  let spare = null;
  const rnd = () => nextUint() / 4294967296;
  rnd.normal = () => {
    if (spare != null) {
      const s = spare;
      spare = null;
      return s;
    }
    let u1 = rnd();
    if (u1 < 1e-12) u1 = 1e-12;
    const r = Math.sqrt(-2 * Math.log(u1)), th = 2 * Math.PI * rnd();
    spare = r * Math.sin(th);
    return r * Math.cos(th);
  };
  function poisson(lambda) {
    if (!(lambda > 0)) return 0;
    if (lambda <= 40) return knuth(lambda);
    const pieces = Math.ceil(lambda / 40);
    const each = lambda / pieces;
    let s = 0;
    for (let i = 0; i < pieces; i++) s += knuth(each);
    return s;
  }
  function knuth(lam) {
    const L = Math.exp(-lam);
    let k = 0, p = 1;
    do {
      k++;
      p *= rnd();
    } while (p > L);
    return k - 1;
  }
  rnd.poisson = poisson;
  rnd.poissonN = (lam, n) => {
    const a2 = new Array(n);
    for (let i = 0; i < n; i++) a2[i] = poisson(lam);
    return a2;
  };
  return rnd;
}
function poissonDeviance(observed, expected) {
  const o = toFloat(observed) ?? 0;
  let e = toFloat(expected) ?? 0;
  if (e <= 0) return o > 0 ? Infinity : 0;
  if (o <= 0) return 2 * e;
  return 2 * (o * Math.log(o / e) - (o - e));
}
function twoRateTest(claimsCell, expectedCell, claimsRest, expectedRest, phi = 1) {
  const a = toFloat(claimsCell) ?? 0, ae = toFloat(expectedCell) ?? 0;
  const b = toFloat(claimsRest) ?? 0, be = toFloat(expectedRest) ?? 0;
  if (!(ae > 0) || !(be > 0)) return { chiSquared: 0, pValue: 1, ratio: null, adequate: false };
  const dev = poissonDeviance(a, (a + b) / (ae + be) * ae) + poissonDeviance(b, (a + b) / (ae + be) * be);
  const chi = dev / Math.max(1, phi);
  const ratio = a / ae / (b / be);
  return { chiSquared: chi, pValue: chi2sf(chi, 1), ratio, adequate: true };
}
function dispersionWidenedInterval(ae, lower, upper, phi) {
  const l = toFloat(lower), u = toFloat(upper), p = Math.max(1, toFloat(phi) || 1);
  if (l == null || u == null) return [l, u];
  const widen = Math.sqrt(p);
  return [ae - (ae - l) * widen, ae + (u - ae) * widen];
}
function ciExcludesParity(lower, upper) {
  const l = toFloat(lower), u = toFloat(upper);
  if (l == null || u == null) return null;
  return !(l <= 1 && 1 <= u);
}
function intervalAgreesWithTest(lower, upper, pValue, alpha) {
  const exc = ciExcludesParity(lower, upper);
  if (exc == null) return null;
  const sig = (toFloat(pValue) ?? 1) < alpha;
  return exc === sig;
}
function mannKenall(ratios) {
  const values = [];
  for (const value of ratios) {
    const x = toFloat(value);
    if (x != null) values.push(x);
  }
  const n = values.length;
  if (n < 3) return null;
  let s = 0;
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
    const d = values[j] - values[i];
    if (d > 0) s += 1;
    else if (d < 0) s -= 1;
  }
  const counts = /* @__PURE__ */ new Map();
  for (const v of values) counts.set(v, (counts.get(v) || 0) + 1);
  let tieSum = 0;
  for (const t of counts.values()) if (t > 1) tieSum += t * (t - 1) * (2 * t + 5);
  const varS = (n * (n - 1) * (2 * n + 5) - tieSum) / 18;
  if (!(varS > 0)) return null;
  const z = (s > 0 ? s - 1 : s < 0 ? s + 1 : 0) / Math.sqrt(varS);
  const p = 2 * normSf(Math.abs(z));
  const nPairs = n * (n - 1) / 2;
  return { s: Math.trunc(s), varS, z, pValue: Math.min(1, p), tau: s / nPairs, n };
}
function nanMedian(vals) {
  const finite = vals.filter(Number.isFinite).slice().sort((a, b) => a - b);
  if (!finite.length) return NaN;
  const mid = Math.floor((finite.length - 1) / 2);
  const h = (finite.length - 1) / 2 - mid;
  return finite[mid] + h * (finite[mid + 1] - finite[mid]);
}
function theilsenSlope(xs, ys, confidence = 0.95) {
  const x = [], y = [];
  for (let i = 0; i < Math.min(xs.length, ys.length); i++) {
    const vx = toFloat(xs[i]), vy = toFloat(ys[i]);
    if (vx != null && vy != null) {
      x.push(vx);
      y.push(vy);
    }
  }
  const n = x.length;
  if (n < 3) return null;
  try {
    const slopes = [];
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      if (x[j] !== x[i]) slopes.push((y[j] - y[i]) / (x[j] - x[i]));
    }
    const med = (arr) => nanMedian(arr);
    const slope = med(slopes);
    const intercept = med(y) - slope * med(x);
    const sortX = x.slice().sort((a, b) => a - b);
    const sortY = y.slice().sort((a, b) => a - b);
    let tX = 0;
    {
      const c = /* @__PURE__ */ new Map();
      for (const v of x) c.set(v, (c.get(v) || 0) + 1);
      for (const t of c.values()) if (t > 1) tX += t * (t - 1) * (2 * t + 5);
    }
    const sigsq = (n * (n - 1) * (2 * n + 5) - tX) / 18;
    const sigma = Math.sqrt(Math.max(0, sigsq));
    const finite = slopes.filter(Number.isFinite);
    const sorted = finite.slice().sort((a, b) => a - b);
    const nt = sorted.length;
    let lo = null, hi = null;
    if (nt > 1) {
      const z = normPpf(1 - (1 - confidence) / 2);
      let rl = Math.trunc((nt - z * sigma) / 2);
      let ru = Math.trunc((nt + z * sigma) / 2);
      rl = Math.min(Math.max(rl, 0), nt - 1);
      ru = Math.min(ru, nt - 1);
      lo = sorted[rl];
      hi = sorted[ru];
    }
    const span = Math.max(...x) - Math.min(...x);
    return {
      slopePerYear: slope,
      intercept,
      slopeLower: lo,
      slopeUpper: hi,
      totalChange: slope * span,
      ciMethod: lo != null ? "kendall-tau" : "point",
      years: n
    };
  } catch (e) {
    return null;
  }
}
function giniSigned(values) {
  const vals = [];
  for (const value of values) {
    const x = toFloat(value);
    if (x != null) vals.push(x);
  }
  const n = vals.length;
  const total = vals.reduce((a, b) => a + b, 0);
  if (n === 0 || total === 0) return 0;
  vals.sort((a, b) => a - b);
  let weighted = 0;
  vals.forEach((v, i) => {
    weighted += (i + 1) * v;
  });
  return 2 * weighted / (n * total) - (n + 1) / n;
}
function leaveOneOut(years, observed, expected, alpha, pOf) {
  const n = years.length;
  if (n < 4) return {};
  const baseline = pOf(observed, expected);
  const sensitive = [];
  let worstYear = null, worstDelta = 0, worstP = baseline;
  for (let i = 0; i < n; i++) {
    const obs = observed.filter((_, j) => j !== i);
    const exp = expected.filter((_, j) => j !== i);
    const p = pOf(obs, exp);
    if (p == null || !Number.isFinite(p)) continue;
    if (p < alpha !== baseline < alpha) sensitive.push(years[i]);
    const delta = Math.abs(p - baseline);
    if (delta > worstDelta) {
      worstDelta = delta;
      worstYear = years[i];
      worstP = p;
    }
  }
  return { baselineP: baseline, worstYear, worstP, sensitiveYears: sensitive };
}
function rowsOf(store2, key) {
  return store2[key] || [];
}
function scopeRows(rows, scope, col2 = "Benefit") {
  if (scope === "All") return rows;
  return rows.filter((r) => String(r[col2]) === scope);
}
function summaryFor(store2, scope) {
  const base = scopeRows(rowsOf(store2, "ae_summary"), scope);
  if (scope === "All" || scope === RECOVERY2) return base.concat(rowsOf(store2, "recovery_summary"));
  return base;
}
function byYearFor(store2, scope) {
  const base = scopeRows(rowsOf(store2, "ae_by_year"), scope);
  if (scope === "All" || scope === RECOVERY2) return base.concat(rowsOf(store2, "recovery_by_year"));
  return base;
}
function byFactorFor(store2, scope) {
  const base = scopeRows(rowsOf(store2, "ae_by_factor"), scope);
  if (scope === "All" || scope === RECOVERY2) return base.concat(rowsOf(store2, "recovery_by_factor"));
  return base;
}
function byFactorYearFor(store2, scope) {
  const base = scopeRows(rowsOf(store2, "ae_by_factor_year"), scope);
  if (scope === "All" || scope === RECOVERY2) return base.concat(rowsOf(store2, "recovery_by_factor_year"));
  return base;
}
function linePath(store2, measure) {
  const rows = byYearFor(store2, "All").filter((r) => String(r.Benefit) === measure).slice().sort((a, b) => nz(a.Year) - nz(b.Year));
  return {
    years: rows.map((r) => Math.trunc(nz(r.Year))),
    claims: rows.map((r) => nz(r.ClaimCount)),
    expected: rows.map((r) => nz(r.ExpectedClaims))
  };
}
function makeContext(frames2, cfg2, scope = "All", factor = FACTOR_NONE, fingerprint = "reactsample") {
  return {
    store: frames2,
    cfg: cfg2,
    scope,
    factor,
    fingerprint,
    confidence: cfg2.confidence_level ?? 0.95,
    minCohort: cfg2.min_cohort_size ?? 30,
    calibration: /* @__PURE__ */ new Map(),
    dispersion: {},
    lines: [],
    isAll: scope === "All",
    isSplit: factor && factor !== FACTOR_NONE
  };
}
var covers = (ctx, m) => ctx.scope === "All" || ctx.scope === m;
var phiFor = (ctx, m) => ctx.dispersion[m] ? ctx.dispersion[m].phi : 1;
var dispersionFor = (ctx, m) => ctx.dispersion[m] || null;
function exposureUnit(measure) {
  return measure === RECOVERY2 ? "disabled claim-years" : "policy-years";
}
var asFactorNone = (v) => v == null || v === "" || String(v) === "None" || String(v) === "nan" ? FACTOR_NONE : String(v);
var DISP_MIN_YEARS = 6;
var PHI_FLOOR = 1;
var PHI_CAP = 40;
var MAD_TO_SD = 1.4826;
var PHI_INTERVAL = 0.9;
var CONTINUITY = 0.5;
var BIAS_DRAWS = 240;
var BIAS_SEED = 20261021;
var BIAS_VOLUME = 1e3;
function lineDispersionObject(o) {
  return {
    line: o.line,
    years: o.years,
    claims: o.claims,
    phi: pyRound(o.phi, 3),
    phiRaw: pyRound(o.phiRaw, 3),
    phiLower: o.phiLower,
    phiUpper: o.phiUpper,
    phiInterval: [pyRound(o.phiLower, 3), pyRound(o.phiUpper, 3)],
    residualScale: pyRound(o.residualScale, 5),
    poissonScale: pyRound(o.poissonScale, 5),
    shapeModel: o.shapeModel,
    detrendSlopePerYear: pyRound(o.detrendSlope, 6),
    credible: o.credible,
    note: o.note,
    get varianceFactor() {
      return this.phi;
    },
    describe() {
      return this.note;
    }
  };
}
function chi2Ppf(p, dof) {
  return chi2PpfImpl(p, dof);
}
function chi2PpfImpl(p, dof) {
  let lo = 0, hi = Math.max(50, dof * 50);
  const f = (x) => chi2cdfFast(x, dof);
  for (let i = 0; i < 80; i++) {
    const mid = (lo + hi) / 2;
    if (f(mid) < p) lo = mid;
    else hi = mid;
  }
  return (lo + hi) / 2;
}
var chi2cdfFast = (x, dof) => chi2cdf(x, dof);
function median(arr) {
  const a = arr.slice().sort((x, y) => x - y);
  if (!a.length) return NaN;
  const m = Math.floor((a.length - 1) / 2);
  return a[m] + ((a.length - 1) / 2 - m) * (a[m + 1] - a[m]);
}
function meanArr(a) {
  return a.reduce((x, y) => x + y, 0) / a.length;
}
var STEP_DEVIANCE_FLOOR = 45;
var SECOND_STEP_FLOOR = 60;
function poissonDevianceC(observed, expected) {
  let total = 0;
  for (let i = 0; i < observed.length; i++) {
    const o = Math.max(observed[i], 0) + CONTINUITY;
    const e = Math.max(expected[i], CONTINUITY);
    total += o * Math.log(o / e) - o + e;
  }
  return 2 * total;
}
function fittedDeviance(observed, expected, levels) {
  const shift = median(levels);
  const fitted = expected.map((e, i) => e * Math.exp(levels[i] - shift));
  const sumO = observed.reduce((a, b) => a + b, 0);
  const sumF = fitted.reduce((a, b) => a + b, 0);
  const scale = sumO / Math.max(sumF, 1e-9);
  return poissonDevianceC(observed, fitted.map((f) => f * scale));
}
function bestSegmentationGain(logged, observed, expected, breaks) {
  const n = logged.length;
  const nullDev = poissonDevianceC(observed, expected);
  let bestLevels = null, bestGain = 0;
  const consider = (levels) => {
    const gain = nullDev - fittedDeviance(observed, expected, levels);
    if (gain > bestGain) {
      bestLevels = levels;
      bestGain = gain;
    }
  };
  if (breaks === 1) {
    for (let cut = 2; cut <= n - 2; cut++) {
      const a = median(logged.slice(0, cut)), b = median(logged.slice(cut));
      consider(logged.map((_, i) => i < cut ? a : b));
    }
  } else {
    for (let cut = 2; cut <= n - 4; cut++)
      for (let second = cut + 2; second <= n - 2; second++) {
        const a = median(logged.slice(0, cut)), b = median(logged.slice(cut, second)), c = median(logged.slice(second));
        consider(logged.map((_, i) => i < cut ? a : i < second ? b : c));
      }
  }
  return { levels: bestLevels, gain: bestGain };
}
function rawPhi(years, logged, obs, expected, poissonScale) {
  const n = logged.length;
  const candidates = [{ name: "constant", levels: new Array(n).fill(median(logged)), slope: 0 }];
  const tl = theilsenSlope(years, logged);
  if (tl) candidates.push({ name: "trend", levels: years.map((yr) => tl.intercept + tl.slopePerYear * nz(yr)), slope: tl.slopePerYear });
  const one = bestSegmentationGain(logged, obs, expected, 1);
  if (one.levels && one.gain > STEP_DEVIANCE_FLOOR) candidates.push({ name: "step", levels: one.levels, slope: 0 });
  const two = bestSegmentationGain(logged, obs, expected, 2);
  if (two.levels && two.gain > SECOND_STEP_FLOOR) candidates.push({ name: "two steps", levels: two.levels, slope: 0 });
  let best = null;
  for (const c of candidates) {
    const dev = logged.map((v, i) => v - c.levels[i]);
    const devMed = median(dev);
    const mad = MAD_TO_SD * median(dev.map((v) => Math.abs(v - devMed)));
    if (best == null || mad < best.mad - 1e-15) best = { ...c, mad };
  }
  if (poissonScale <= 0 || best.mad <= 0) return { phi: 0, model: best.name, scale: 0, slope: best.slope };
  return { phi: (best.mad / poissonScale) ** 2, model: best.name, scale: best.mad, slope: best.slope };
}
function biasFactor(years) {
  const n = Math.trunc(years);
  const rng = sfc32(BIAS_SEED + n);
  const values = [];
  for (let draw = 0; draw < BIAS_DRAWS; draw++) {
    const obs = rng.poissonN(BIAS_VOLUME, n);
    const logged = obs.map((o) => Math.log((o + 0.5) / BIAS_VOLUME));
    const ps = Math.sqrt(meanArr(obs.map((o) => 1 / Math.max(o, 0.5))));
    const phi = rawPhi(Array.from({ length: n }, (_, i) => i), logged, obs, new Array(n).fill(BIAS_VOLUME), ps).phi;
    if (Number.isFinite(phi) && phi > 0) values.push(phi);
  }
  if (values.length < BIAS_DRAWS / 2) return 1;
  return 1 / Math.max(1e-6, median(values));
}
function phiInterval(corrected, dof) {
  if (dof <= 0 || corrected <= 0) return [1, 1];
  const tail = (1 - PHI_INTERVAL) / 2;
  const high = chi2Ppf(1 - tail, dof);
  const low = chi2Ppf(tail, dof);
  if (high <= 0 || low <= 0) return [1, 1];
  return [Math.max(PHI_FLOOR, corrected * dof / high), corrected * dof / low];
}
function dispersionEstimate(line, years, obs, expected) {
  const yr = [], ob = [], ex = [];
  for (let i = 0; i < years.length; i++) {
    const y = years[i], o = toFloat(obs[i]), e = toFloat(expected[i]);
    if (y == null || o == null || e == null || !(e > 0) || o < 0) continue;
    yr.push(y);
    ob.push(o);
    ex.push(e);
  }
  const n = yr.length;
  const claims = ob.reduce((a, b) => a + b, 0);
  const poissonScale = n ? Math.sqrt(meanArr(ob.map((o) => 1 / Math.max(o, 0.5)))) : 0;
  if (n < DISP_MIN_YEARS) {
    return lineDispersionObject({
      line,
      years: n,
      claims,
      phi: PHI_FLOOR,
      phiRaw: PHI_FLOOR,
      phiLower: PHI_FLOOR,
      phiUpper: PHI_FLOOR,
      residualScale: 0,
      poissonScale,
      shapeModel: "constant",
      detrendSlope: 0,
      credible: false,
      note: `only ${n} priced years, 6 needed`
    });
  }
  if (poissonScale <= 0) {
    return lineDispersionObject({ line, years: n, claims, phi: PHI_FLOOR, phiRaw: PHI_FLOOR, phiLower: PHI_FLOOR, phiUpper: PHI_FLOOR, residualScale: 0, poissonScale, shapeModel: "constant", detrendSlope: 0, credible: false, note: "no claims to measure scatter from" });
  }
  const logged = ob.map((o, i) => Math.log((o + 0.5) / ex[i]));
  const raw2 = rawPhi(yr, logged, ob, ex, poissonScale);
  const corrected = raw2.phi * biasFactor(n);
  const [ivLo, ivHi] = phiInterval(corrected, Math.max(1, n - 2));
  const upper = Math.max(ivHi, ivLo, corrected);
  return lineDispersionObject({
    line,
    years: n,
    claims,
    phi: Math.min(Math.max(corrected, PHI_FLOOR), PHI_CAP),
    phiRaw: raw2.phi,
    phiLower: Math.max(PHI_FLOOR, ivLo),
    phiUpper: Math.min(PHI_CAP, Math.max(upper, PHI_FLOOR)),
    residualScale: raw2.scale,
    poissonScale,
    shapeModel: raw2.model,
    detrendSlope: raw2.slope,
    credible: true,
    note: `\u03C6=${pyG(raw2.phi, 4)} raw \xD7 ${pyG(biasFactor(n), 4)} small-sample correction = ${pyG(corrected, 4)}; ${raw2.model}`
  });
}
function f3(v) {
  return fixedStr(toFloat(v) ?? 0, 3);
}
function f4(v) {
  return fixedStr(toFloat(v) ?? 0, 4);
}
function summariseDispersion(dispersions) {
  const items = Object.entries(dispersions).filter(([, d]) => d.credible);
  if (!items.length) return "counting error only (no line had enough priced years)";
  const widest = items.slice().sort((a, b) => Math.abs(b[1].phi - 1) - Math.abs(a[1].phi - 1) || a[0].localeCompare(b[0]))[0];
  return `widest \u03C6=${f3(widest[1].phi)} (${widest[0]}); ` + items.map(([k, d]) => `${k}=${f3(d.phi)}`).join(", ");
}
var NULL_DRAWS = 2e3;
var NULL_SEED = 20261028;
var MIN_NULL_YEARS = 6;
function byarInterval(c, e, confidence) {
  if (!(e > 0) || !(c > 0)) return [null, null];
  const tail = (1 - confidence) / 2;
  const lo = chi2Ppf(tail, 2 * c) / 2 / e;
  const hi = chi2Ppf(1 - tail, 2 * (c + 1)) / 2 / e;
  return [lo, hi];
}
function f1(v) {
  return fixedStr(toFloat(v) ?? 0, 1);
}
function f2(v) {
  return fixedStr(toFloat(v) ?? 0, 2);
}
function makeNullCalibration(o) {
  return {
    ...o,
    get draws() {
      return o.nullDraws;
    },
    pValue(stat) {
      if (!o.calibrated || !o.values || !o.values.length) return null;
      const v = stat == null ? o.observed : stat;
      let beaten = 0;
      for (const x of o.values) if (x >= v) beaten++;
      return (beaten + 1) / (o.values.length + 1);
    },
    short() {
      return o.calibrated ? `a shapeless decade reaches ${f3(o.watchFloor)} five times in a hundred and ${f3(o.materialFloor)} once in a thousand` : `no null could be simulated here (${o.note})`;
    },
    describe() {
      return o.calibrated ? `${o.line}/${o.test}: ${o.statistic} \u2014 a shapeless decade reaches ${f3(o.watchFloor)} 5% of the time and ${f3(o.materialFloor)} once in a thousand (max of ${o.nullDraws}: ${f3(o.maximum)})` : `${o.line}/${o.test}: not calibrated (${o.note})`;
    }
  };
}
function floorsFrom(values, alpha) {
  const sorted = values.slice().sort((a, b) => a - b);
  const draws = sorted.length;
  const tail = (t) => Math.max(1, Math.min(draws, Math.ceil(draws * t)));
  const watch = sorted[draws - tail(alpha)];
  const material = sorted[draws - tail(alpha / 10)];
  return [watch, material, sorted[draws - 1]];
}
function calibrate(ctx, line, test, { statistic, years, observed, expected, phi, statisticOf, level, alpha, draws = NULL_DRAWS, seed = NULL_SEED, note = "" }) {
  const yr = [], ob = [], ex = [];
  for (let i = 0; i < years.length; i++) {
    const o = toFloat(observed[i]), e = toFloat(expected[i]);
    if (o == null || e == null || !(e > 0)) continue;
    yr.push(years[i]);
    ob.push(o);
    ex.push(e);
  }
  const n = yr.length;
  if (n < MIN_NULL_YEARS) {
    return makeNullCalibration({
      line,
      test,
      statistic,
      watchFloor: null,
      materialFloor: null,
      maximum: null,
      observed: null,
      nullDraws: 0,
      years: n,
      phi,
      sigmaYear: 0,
      calibrated: false,
      note: `${n} usable years, 6 needed`
    });
  }
  const sigmaSq2 = Math.max(phi - 1, 0) * meanArr(ob.map((o) => 1 / Math.max(o, 0.5)));
  const sigma = Math.sqrt(sigmaSq2);
  const sumExp = ex.reduce((a, b) => a + b, 0);
  const fittedLevel = level === "level" ? 1 : Math.max(ob.reduce((a, b) => a + b, 0) / (sumExp > 0 ? sumExp : 1), 1e-9);
  const observedStat = statisticOf(ob);
  const base = ex.map((e) => Math.max(e * fittedLevel, 1e-9));
  const rng = sfc32((seed + 7919 * n + Math.trunc(fittedLevel * 1e3) % 1e3) % 4294967296 >>> 0);
  const values = [];
  for (let d = 0; d < draws; d++) {
    const counts = sigma > 0 ? base.map((b) => rng.poisson(b * Math.exp(rng.normal() * sigma))) : base.map((b) => rng.poisson(b));
    const v = statisticOf(counts);
    if (Number.isFinite(v)) values.push(v);
  }
  if (values.length < 10) {
    return makeNullCalibration({
      line,
      test,
      statistic,
      watchFloor: null,
      materialFloor: null,
      maximum: null,
      observed: observedStat,
      nullDraws: draws,
      years: n,
      phi,
      sigmaYear: sigma,
      calibrated: false,
      note: "no null could be simulated here"
    });
  }
  const [watch, material0, maximum] = floorsFrom(values, alpha);
  const material = Math.max(material0, watch);
  const tailNote = `${note ? note + "; " : ""}level ${level === "level" ? "held at parity" : "free"} under the null, \u03C3=${f3(sigma)}/yr from \u03C6=${f2(phi)}`;
  return makeNullCalibration({
    line,
    test,
    statistic,
    watchFloor: watch,
    materialFloor: material,
    maximum,
    observed: observedStat,
    nullDraws: draws,
    years: n,
    phi,
    sigmaYear: sigma,
    calibrated: true,
    note: tailNote,
    values
  });
}
function nullFloors(ctx, line, test, opts) {
  const key = `${line}|${test}`;
  if (!ctx.calibration.has(key)) ctx.calibration.set(key, calibrate(ctx, line, test, opts));
  return ctx.calibration.get(key);
}
function floorsOnCard(floors) {
  return floors.calibrated ? { null_watch_floor: pyRound(floors.watchFloor, 3), null_material_floor: pyRound(floors.materialFloor, 3), null_maximum: pyRound(floors.maximum, 3), null_draws: floors.draws } : { null_watch_floor: null, null_material_floor: null, null_maximum: null, null_draws: 0 };
}
function summariseCalibration(cals) {
  const items = [...cals.values()].filter((c) => c.calibrated && c.test !== "cell_shape");
  if (!items.length) return "no test was judged against a simulated null";
  const strictest = items.reduce((a, b) => b.materialFloor > a.materialFloor ? b : a);
  return `${items.length} test/line pairs judged against ${items[0].draws}-draw nulls; strictest material floor: ${strictest.line}/${strictest.test}, which must clear ${f3(strictest.materialFloor)}`;
}
var SHAPES_MIN_YEARS = 6;
var SHAPES_MIN_BLOCK = 2;
var SHAPES_MIN_TAIL = 1;
var SHAPES_LOCATION_COST = 1;
var SHAPES_NULL_DRAWS = 200;
var SHAPES_NULL_SEED = 20261020;
var SHAPES_MIN_SIGMA_SQ = 1e-6;
var PHI_FLOOR_ABOVE = 1;
var MATERIAL_DOUBLING = 2;
var meanA = (a) => a.reduce((x, y) => x + y, 0) / a.length;
function quantileLinear(sortedVals, q) {
  if (!sortedVals.length) return null;
  const pos = (sortedVals.length - 1) * q;
  const lo = Math.floor(pos), hi = Math.ceil(pos);
  return sortedVals[lo] + (sortedVals[hi] - sortedVals[lo]) * (pos - lo);
}
function wAvg(vals, wts) {
  let sw = 0, sv = 0;
  for (let i = 0; i < vals.length; i++) {
    sw += wts[i];
    sv += wts[i] * vals[i];
  }
  return sw > 0 ? sv / sw : 0;
}
function logRatio(obs, exp) {
  return obs.map((o, i) => Math.log((o + 0.5) / exp[i]));
}
function countingVariance(obs) {
  return obs.map((o) => 1 / Math.max(o, 0.5));
}
function flatFit(t, r, weights, shape, location) {
  const n = r.length;
  if (shape === "flat") {
    const m = wAvg(r, weights);
    return new Array(n).fill(m);
  }
  if (shape === "drift") {
    const sw = weights.reduce((a, b) => a + b, 0);
    if (sw <= 0) {
      const m = meanA(r);
      return new Array(n).fill(m);
    }
    const mt = wAvg(t, weights), mr = wAvg(r, weights);
    const den = wAvg(t.map((x, i) => (x - mt) ** 2), weights);
    if (den <= 0) return new Array(n).fill(mr);
    const slope = wAvg(t.map((x, i) => (x - mt) * (r[i] - mr)), weights) / den;
    return t.map((x) => mr + slope * (x - mt));
  }
  if (shape === "step") {
    const cut = location[0];
    const before = wAvg(r.slice(0, cut), weights.slice(0, cut));
    const after = wAvg(r.slice(cut), weights.slice(cut));
    return r.map((_, i) => i >= cut ? after : before);
  }
  const [start, end] = location;
  const inside = wAvg(r.map((v, i) => [v, i]).filter(([, i]) => i >= start && i <= end).map(([v]) => v), r.map((_, i) => weights[i]).filter((_, i) => i >= start && i <= end));
  const outside = wAvg(r.map((v, i) => [v, i]).filter(([, i]) => i < start || i > end).map(([v]) => v), r.map((_, i) => weights[i]).filter((_, i) => i < start || i > end));
  return r.map((_, i) => i >= start && i <= end ? inside : outside);
}
function sigmaSq(resid, counting) {
  return Math.max(0, meanA(resid.map((x) => x * x)) - meanA(counting));
}
function loglik(r, fit, variance) {
  let ll = 0;
  for (let i = 0; i < r.length; i++) ll += -0.5 * ((r[i] - fit[i]) ** 2 / variance[i] + Math.log(2 * Math.PI * variance[i]));
  return ll;
}
function fitOne(shape, t, r, observed, volatile, location) {
  const counting = countingVariance(observed);
  let sigma_sq = 0, fit = flatFit(t, r, counting.map((c) => 1 / c), shape, location);
  if (volatile) {
    for (let k = 0; k < 2; k++) {
      fit = flatFit(t, r, counting.map((c) => 1 / (c + sigma_sq)), shape, location);
      sigma_sq = sigmaSq(r.map((v, i) => v - fit[i]), counting);
    }
  }
  const variance = counting.map((c) => c + sigma_sq);
  let params = { flat: 1, drift: 2, step: 2, shock: 2 }[shape];
  if (shape === "step" || shape === "shock") params += SHAPES_LOCATION_COST * (location ? location.length : 0);
  if (volatile) params += 1;
  return { fit, sigmaSq: sigma_sq, loglik: loglik(r, fit, variance), params };
}
function bestLocation(shape, r, weights) {
  const n = r.length;
  const base = wAvg(r, weights);
  let bestFit = r.reduce((acc, v) => acc + weights[0] * (v - base) ** 2, 0);
  let best = null;
  const score = (fit) => r.reduce((acc, v, i) => acc + weights[i] * (v - fit[i]) ** 2, 0);
  bestFit = score(new Array(n).fill(base));
  if (shape === "step") {
    for (let cut = SHAPES_MIN_TAIL; cut <= n - SHAPES_MIN_TAIL; cut++) {
      const sc = score(flatFit(r.map((_, i) => i), r, weights, "step", [cut]));
      if (sc < bestFit - 1e-12) {
        bestFit = sc;
        best = [cut];
      }
    }
  } else {
    for (let start = 0; start <= n - SHAPES_MIN_BLOCK - SHAPES_MIN_TAIL - 1; start++)
      for (let end = start + SHAPES_MIN_BLOCK - 1; end < n - SHAPES_MIN_TAIL; end++) {
        const sc = score(flatFit(r.map((_, i) => i), r, weights, "shock", [start, end]));
        if (sc < bestFit - 1e-12) {
          bestFit = sc;
          best = [start, end];
        }
      }
  }
  return best;
}
function windowOf(shape, location, fit, labels) {
  const n = fit.length;
  if (shape === "flat") return { mask: new Array(n).fill(true), first: labels[0], last: labels[n - 1], baselineLog: 0 };
  if (shape === "drift") return { mask: new Array(n).fill(true), first: labels[0], last: labels[n - 1], baselineLog: fit[0] };
  if (shape === "step") {
    const cut = location[0];
    return { mask: (r) => r.map((_, i) => i >= cut), first: labels[cut], last: labels[n - 1], baselineLog: median(fit.slice(0, cut)), cut };
  }
  const [start, end] = location;
  return { first: labels[start], last: labels[end], baselineLog: median(fit.map((v, i) => [v, i]).filter(([, i]) => i < start || i > end).map(([v]) => v)), start, end };
}
function labelOf(shape, first, last, fit, sigma_sq, location) {
  const noise = sigma_sq > SHAPES_MIN_SIGMA_SQ ? ` +\u03C3=${f3(Math.sqrt(Math.max(sigma_sq, 0)))}/yr` : "";
  if (shape === "flat") return `flat at ${f3(Math.exp(median(fit)))}\xD7 assumption${noise}`;
  if (shape === "drift") {
    const slope = fit.length > 1 ? Math.exp(fit[fit.length - 1] - fit[0]) : 1;
    return `drift ${fSign((slope - 1) * 100, 0)}% over ${first}\u2013${last}${noise}`;
  }
  if (shape === "step") {
    const before = Math.exp(median(fit.slice(0, location[0]))), after = Math.exp(median(fit.slice(location[0])));
    return `step at ${first}: ${f3(before)}\xD7 \u2192 ${f3(after)}\xD7${noise}`;
  }
  const inside = fit.slice(location[0], location[1] + 1).concat([]);
  const outside = fit.slice(0, location[0]).concat(fit.slice(location[1] + 1));
  return `shock ${first}\u2013${last} \xD7${f2(Math.exp(median(inside) - median(outside)))}${noise}`;
}
function directionOf(shape, fit, location) {
  if (shape === "flat") {
    const lv = median(fit);
    return lv > 0 ? "up" : lv < 0 ? "down" : "";
  }
  if (shape === "drift") {
    const d = fit.length > 1 ? fit[fit.length - 1] - fit[0] : 0;
    return d > 0 ? "up" : d < 0 ? "down" : "";
  }
  let delta;
  if (shape === "step") delta = median(fit.slice(location[0])) - median(fit.slice(0, location[0]));
  else {
    const inside = fit.slice(location[0], location[1] + 1);
    const outside = fit.slice(0, location[0]).concat(fit.slice(location[1] + 1));
    delta = median(inside) - median(outside);
  }
  return delta > 0 ? "up" : delta < 0 ? "down" : "";
}
function magnitudeOf(shape, fit, sigma_sq, location) {
  if (shape === "flat") return Math.exp(median(fit));
  if (shape === "drift") return fit.length > 1 ? Math.exp(fit[fit.length - 1] - fit[0]) - 1 : 0;
  if (shape === "step") return Math.exp(median(fit.slice(location[0])) - median(fit.slice(0, location[0])));
  const inside = fit.slice(location[0], location[1] + 1);
  const outside = fit.slice(0, location[0]).concat(fit.slice(location[1] + 1));
  return Math.exp(median(inside) - median(outside));
}
function evaluateShape(shape, volatile, location, t, r, observed, expected, labels) {
  const { fit, sigmaSq: ss, loglik: ll, params } = fitOne(shape, t, r, observed, volatile, location);
  const win = windowOf(shape, location, fit, labels);
  const mask = shape === "flat" || shape === "drift" ? new Array(fit.length).fill(true) : shape === "step" ? fit.map((_, i) => i >= location[0]) : fit.map((_, i) => i >= location[0] && i <= location[1]);
  let excess = 0;
  for (let i = 0; i < fit.length; i++) if (mask[i]) excess += observed[i] - expected[i] * Math.exp(win.baselineLog);
  return {
    shape,
    volatile,
    label: labelOf(shape, win.first, win.last, fit, ss, location),
    firstYear: win.first,
    lastYear: win.last,
    direction: directionOf(shape, fit, location),
    magnitude: magnitudeOf(shape, fit, ss, location),
    nParams: params,
    loglik: ll,
    qbic: -2 * ll + params * Math.log(r.length),
    sigmaYear: Math.sqrt(ss),
    excessClaims: excess,
    level: Math.exp(median(fit)),
    baselineLevel: Math.exp(win.baselineLog),
    location: location ? location.slice() : null
  };
}
function scoreShape(shape, volatile, location, t, r, observed) {
  const { loglik: ll, params } = fitOne(shape, t, r, observed, volatile, location);
  return { shape, volatile, qbic: -2 * ll + params * Math.log(r.length) };
}
function searchMargin(t, r, observed) {
  const weights = countingVariance(observed).map((c) => 1 / c);
  const scores = [scoreShape("flat", false, null, t, r, observed)];
  for (const shape of ["drift", "step", "shock"]) {
    const location = shape === "drift" ? null : bestLocation(shape, r, weights);
    scores.push(scoreShape(shape, false, location, t, r, observed));
    scores.push(scoreShape(shape, true, location, t, r, observed));
  }
  scores.push(scoreShape("flat", true, null, t, r, observed));
  const baseline = Math.min(...scores.filter((f) => f.shape === "flat").map((f) => f.qbic));
  return baseline - Math.min(...scores.map((f) => f.qbic));
}
function nullMargins(t, r, observed, expected, noiseSigmaSq, n) {
  const rng = sfc32((SHAPES_NULL_SEED + n) % 4294967296);
  const level = median(r);
  const quiet = expected.map((e) => Math.max(e * Math.exp(level), 1e-9));
  const margins = [];
  for (let d = 0; d < SHAPES_NULL_DRAWS; d++) {
    const eff = noiseSigmaSq > 0 ? rng.normal : null;
    const draws = quiet.map((q, i) => {
      const e2 = eff ? q * Math.exp(rng.normal() * Math.sqrt(noiseSigmaSq)) : q;
      return Math.max(rng.poisson(Math.max(e2, 1e-9)), 0.5);
    });
    margins.push(searchMargin(t, logRatio(draws, expected), draws));
  }
  return margins;
}
function shapeContest(line, years, observed, expected, dispersionPhi) {
  const keep = [];
  for (let i = 0; i < years.length; i++) {
    const o = toFloat(observed[i]), e = toFloat(expected[i]), y = years[i];
    if (isNum(o) && isNum(e) && e > 0 && o > 0 && isNum(y)) keep.push(i);
  }
  const tAll = keep.map((i) => years[i]), obs = keep.map((i) => observed[i]), exp = keep.map((i) => expected[i]);
  const n = keep.length;
  if (n < SHAPES_MIN_YEARS) {
    return { line, years: n, fits: [], best: { shape: "flat", label: "not enough years", isShape: false }, baselineQbic: 0, noiseFloor: 0, interpretable: false, note: `${n} usable years, 6 needed` };
  }
  const r = logRatio(obs, exp);
  const t = Array.from({ length: n }, (_, i) => i);
  const weights = countingVariance(obs).map((c) => 1 / c);
  let fits = [evaluateShape("flat", false, null, t, r, obs, exp, tAll)];
  for (const shape of ["drift", "step", "shock"]) {
    const location = shape === "drift" ? null : bestLocation(shape, r, weights);
    for (const volatile of [false, true]) fits.push(evaluateShape(shape, volatile, location, t, r, obs, exp, tAll));
  }
  fits.push(evaluateShape("flat", true, null, t, r, obs, exp, tAll));
  const baselineQbic = Math.min(...fits.filter((f) => f.shape === "flat").map((f) => f.qbic));
  fits = fits.map((f) => ({ ...f, margin: baselineQbic - f.qbic, isShape: f.shape !== "flat" }));
  const nullSigmaSq = Math.max(dispersionPhi - 1, 0) * meanA(obs.map((o) => 1 / Math.max(o, 0.5)));
  const margins = nullMargins(t, r, obs, exp, nullSigmaSq, n);
  const beatenCount = (m) => margins.filter((v) => v >= m).length;
  fits = fits.map((f) => ({ ...f, calibratedP: (beatenCount(f.margin) + 1) / (margins.length + 1) }));
  const ranked = fits.slice().sort((a, b) => a.qbic - b.qbic);
  return {
    line,
    years: n,
    fits,
    best: ranked[0],
    baselineQbic,
    noiseFloor: meanA(countingVariance(obs)),
    nullMargin: quantileLinear(margins.slice().sort((a, b) => a - b), 0.95),
    interpretable: true,
    note: "",
    runnerUp: () => ranked.filter((f) => f !== ranked[0])[0] || null,
    shapelessLabel: () => {
      const plain = fits.filter((f) => f.shape === "flat");
      return plain.length ? plain.slice().sort((a, b) => a.qbic - b.qbic)[0].label : "flat at counting error";
    }
  };
}
function marginOf(contest, shape, volatile = false) {
  const fam = contest.fits.filter((f) => f.shape === shape && f.volatile === volatile);
  return fam.length ? num(Math.max(...fam.map((f) => f.margin)), 2) : null;
}
function claimFor(contest, dispersion, alpha, strong) {
  const best = contest.best;
  if (best.isShape) {
    if (best.calibratedP <= strong) return ["shape", best, MATERIAL];
    if (best.calibratedP < alpha) return ["shape", best, WATCH];
  }
  if (dispersion && dispersion.credible && dispersion.phiLower > PHI_FLOOR_ABOVE) {
    return ["volatility", best, dispersion.phiLower >= MATERIAL_DOUBLING ? MATERIAL : WATCH];
  }
  return ["none", best, INFO];
}
var CELL_NULL_DRAWS = 1e3;
var CELL_NULL_SEED = 20261028;
var THIN_CELL_EXPECTED = 1;
function cellsFor(ctx, measure) {
  const frame = ctx.store.ae_spine || [];
  const rows = frame.filter((r) => String(r.Benefit) === measure);
  if (!rows.length) return null;
  const cells = [];
  let personYears = 0;
  for (const r of rows) {
    const o = toFloat(r.Actual ?? r.ClaimCount), e = toFloat(r.ExpectedClaims);
    if (o == null || e == null || !(e > 0)) continue;
    cells.push({
      year: Math.trunc(nz(r.Year)),
      claims: o,
      expected: e,
      label: `Age ${r.Age} \xB7 ${r.Gender} \xB7 Occ ${r.OccupationClass} \xB7 ${Math.trunc(nz(r.Year))}`,
      personYears: nz(r.PersonYears)
    });
    personYears += nz(r.PersonYears);
  }
  if (!cells.length) return null;
  cells.sort((a, b) => a.year - b.year || String(a.label).localeCompare(String(b.label)) || a.year - b.year);
  const years = [], bounds = [], group = [], claims = [], expected = [];
  cells.forEach((c, i) => {
    if (i === 0 || c.year !== cells[i - 1].year) {
      bounds.push(i);
      years.push(c.year);
    }
    group.push(years.length - 1);
    claims.push(c.claims);
    expected.push(c.expected);
  });
  const yearExpected = bounds.map((b, gi) => {
    let s = 0;
    for (let i = b; i < (bounds[gi + 1] ?? cells.length); i++) s += expected[i];
    return s;
  });
  const counts = bounds.map((b, gi) => (bounds[gi + 1] ?? cells.length) - b);
  const df = counts.reduce((acc, c, gi) => acc + (c > 1 && yearExpected[gi] > 0 ? c - 1 : 0), 0);
  return {
    line: measure,
    claims,
    expected,
    group,
    bounds,
    years,
    labels: cells.map((c) => c.label),
    personYears,
    cells: cells.length,
    totalClaims: claims.reduce((a, b) => a + b, 0),
    totalExpected: expected.reduce((a, b) => a + b, 0),
    df,
    thinShare: expected.filter((e) => e < THIN_CELL_EXPECTED).length / expected.length,
    yearExpected
  };
}
function conditionalChi2(counts, table) {
  let total = 0;
  for (let gi = 0; gi < table.bounds.length; gi++) {
    const a = table.bounds[gi], b = table.bounds[gi + 1] ?? table.claims.length;
    let yearTotal = 0;
    for (let i = a; i < b; i++) yearTotal += counts[i];
    const ey = table.yearExpected[gi];
    const factor = ey > 0 ? yearTotal / ey : 0;
    for (let i = a; i < b; i++) {
      const scaled = table.expected[i] * factor;
      if (scaled > 0) {
        const d = counts[i] - scaled;
        total += d * d / scaled;
      }
    }
  }
  return total;
}
function contributions(table) {
  const out = new Array(table.claims.length).fill(0);
  for (let gi = 0; gi < table.bounds.length; gi++) {
    const a = table.bounds[gi], b = table.bounds[gi + 1] ?? table.claims.length;
    let yearTotal = 0;
    for (let i = a; i < b; i++) yearTotal += table.claims[i];
    const ey = table.yearExpected[gi];
    const factor = ey > 0 ? yearTotal / ey : 0;
    for (let i = a; i < b; i++) {
      const scaled = table.expected[i] * factor;
      if (scaled > 0) {
        const d = table.claims[i] - scaled;
        out[i] = d * d / scaled;
      }
    }
  }
  return out;
}
function cellCalibrate(table, { alpha, draws = CELL_NULL_DRAWS, seed = CELL_NULL_SEED, statistic = "within-year shape \u03C7\xB2", note = "" }) {
  const observed = conditionalChi2(table.claims, table);
  const rng = sfc32(seed >>> 0);
  const values = new Array(draws);
  for (let d = 0; d < draws; d++) {
    const counts = table.expected.map((e) => rng.poisson(e));
    values[d] = conditionalChi2(counts, table);
  }
  const [watch, material, maximum] = floorsFrom(values, alpha, 10);
  return makeNullCalibration({
    line: table.line,
    test: "cell_shape",
    statistic,
    watchFloor: watch,
    materialFloor: material,
    maximum,
    observed,
    nullDraws: draws,
    years: table.years.length,
    phi: 1,
    sigmaYear: 0,
    calibrated: true,
    note: note || `${table.cells.toLocaleString("en-US")} cells across ${table.years.length} years, ${table.df.toLocaleString("en-US")} d.f. after conditioning on year`,
    values
  });
}
var POCKET_TEST = "factor_vs_line";
var POCKET_STATISTIC = "deviance of the pocket against its own line's year-by-year experience";
function pocketCondition(ctx, measure, dimension, level) {
  const fy = byFactorYearFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure && asFactorNone(r.Dimension) === dimension && String(r.Level) === level);
  if (!fy.length) return null;
  const lp = linePath(ctx.store, measure);
  const lineAe = /* @__PURE__ */ new Map();
  lp.years.forEach((y, i) => {
    if (lp.expected[i] > 0) lineAe.set(y, lp.claims[i] / lp.expected[i]);
  });
  const parityByYear = /* @__PURE__ */ new Map(), claimsByYear = /* @__PURE__ */ new Map(), expectedParityByYear = /* @__PURE__ */ new Map();
  let expectedAll = 0;
  for (const row of fy) {
    const y = Math.trunc(nz(row.Year));
    const e = nz(row.ExpectedClaims), c = nz(row.ClaimCount);
    expectedAll += e;
    parityByYear.set(y, (parityByYear.get(y) || 0) + c);
    expectedParityByYear.set(y, (expectedParityByYear.get(y) || 0) + e);
  }
  const years = [...parityByYear.keys()].filter((y) => lineAe.has(y)).sort((a, b) => a - b);
  if (!years.length) return null;
  const expYear = years.map((y) => (expectedParityByYear.get(y) || 0) * lineAe.get(y));
  const claimsYear = years.map((y) => parityByYear.get(y) || 0);
  const parityTotal = years.reduce((s, y) => s + (expectedParityByYear.get(y) || 0), 0);
  const expTotal = expYear.reduce((a, b) => a + b, 0);
  return {
    line: measure,
    dimension,
    level,
    years,
    expectedYear: expYear,
    claimsYear,
    expectedTotal: expTotal,
    parityTotal,
    expectedAll,
    claims: claimsYear.reduce((a, b) => a + b, 0),
    coverage: expectedAll > 0 ? parityTotal / expectedAll : 0,
    aeVsLine() {
      return this.expectedTotal > 0 ? this.claims / this.expectedTotal : null;
    }
  };
}
function pocketGrade(ctx, measure, dimension, level, phi, alpha, pocket = null) {
  pocket = pocket || pocketCondition(ctx, measure, dimension, level);
  if (!pocket || !(pocket.expectedTotal > 0) || pocket.years.length < 3) return null;
  if (pocket.coverage < 0.5) return null;
  return calibrate(null, `${measure} \xB7 ${dimension}=${level}`, POCKET_TEST, {
    statistic: POCKET_STATISTIC,
    years: pocket.years,
    observed: pocket.claimsYear,
    expected: pocket.expectedYear,
    phi,
    statisticOf: (counts) => poissonDeviance(counts.reduce((a, b) => a + b, 0), pocket.expectedTotal) / Math.max(1, phi),
    level: "level",
    alpha,
    draws: NULL_DRAWS,
    note: `${pocket.years.length} years, ${pct(pocket.coverage)} of the level's expectation inside the line's window; expectation re-priced by the line's own yearly A/E`
  });
}
var MIN_MOVEMENT_CLAIMS = 10;
var TOLERANCES = { level: 0.02, period_shift: 0.05, changepoint: 0.05, trend: 0.06, shape: 0.05, recovery: 0.1 };
var POCKET_DETECTORS = /* @__PURE__ */ new Set(["factor_outlier", "hypothesis"]);
var MIN_POCKET_CLAIMS = 25;
var MIN_POCKET_SHARE = 0.05;
var WATCH_LINE_BUDGET = 0.05;
function lineExpected(ctx, measure) {
  const lp = linePath(ctx.store, measure);
  return lp.expected.reduce((a, b) => a + b, 0);
}
function lineClaims(ctx, measure) {
  const lp = linePath(ctx.store, measure);
  return lp.claims.reduce((a, b) => a + b, 0);
}
function gradedP(f) {
  const s = f.statistics;
  for (const key of ["p_null_calibrated", "calibrated_p", "p_value", "mann_kendall_p", "p_vs_parity"]) {
    const x = toFloat(s[key]);
    if (x != null) return x;
  }
  return null;
}
function gradedOnInterval(f) {
  return String(f.statistics.claim_basis || "") === "volatility";
}
function isPocket(f) {
  return POCKET_DETECTORS.has(f.detector);
}
function effectOfF(f) {
  const st = f.statistics, d = f.detector;
  const numv = (x) => {
    const v = toFloat(x);
    return v == null ? null : v;
  };
  if (d === "level") {
    const ae = numv(st.ae);
    return ae != null ? Math.abs(ae - 1) : 0;
  }
  if (d === "period_shift") {
    const r = numv(st.ratio_late_over_early);
    return r != null ? Math.abs(r - 1) : 0;
  }
  if (d === "changepoint") {
    const r = numv(st.ratio_shift);
    return r != null ? Math.abs(r - 1) : 0;
  }
  if (d === "trend") return Math.abs(numv(st.total_change) ?? 0);
  if (d === "shape") {
    if (String(st.shape) === "volatility") {
      const phi = numv(st.dispersion_phi);
      return phi != null ? Math.abs(phi - 1) : 0;
    }
    return Math.abs(numv(st.magnitude) ?? 0);
  }
  if (d === "recovery") {
    let ae = numv(st.weighted_ae);
    if (ae == null) ae = numv(st.ae);
    return ae != null ? Math.abs(ae - 1) : 0;
  }
  if (d === "factor_outlier") {
    const al = numv(st.ae_vs_line);
    if (al != null) return Math.abs(al - 1);
    return Math.abs(numv(st.deviation_from_book) ?? 0);
  }
  if (d === "hypothesis") return Math.abs(numv(st.cohens_w) ?? 0);
  return 0;
}
function excessOfF(f) {
  const ex = f.size ? toFloat(f.size.excess_claims) : null;
  return ex == null ? null : Math.abs(ex);
}
function pocketShareF(f, lineExpected2, lineClaims2) {
  const st = f.statistics;
  if (f.detector === "hypothesis") {
    const inside = toFloat(st.total_claims_in_test);
    if (inside != null && lineClaims2) return inside / lineClaims2;
    return null;
  }
  const cellExpected = toFloat(st.expected_claims);
  if (cellExpected != null && lineExpected2) return Math.abs(cellExpected) / lineExpected2;
  return null;
}
function sidak(tests, alpha) {
  if (tests <= 1) return alpha;
  return 1 - Math.pow(1 - alpha, 1 / tests);
}
function assessF(f, alpha, familyTests, lineExpected2, lineClaims2) {
  const st = f.statistics;
  const effect = effectOfF(f);
  const excess = excessOfF(f);
  const coverage = pocketShareF(f, lineExpected2, lineClaims2);
  const gates = [];
  const pocket = isPocket(f);
  if (pocket) {
    const known = [];
    if (excess != null) known.push({ name: "pocket", bar: `\u2265 ${fixedStr(MIN_POCKET_CLAIMS, 0)} claims`, observed: `${fixedStr(excess, 0)} claims`, passes: excess >= MIN_POCKET_CLAIMS });
    if (coverage != null) known.push({ name: "pocket share", bar: `\u2265 ${fixedStr(MIN_POCKET_SHARE * 100, 0)}% of the line (${f.detector === "hypothesis" ? "claims tested / claims in the line" : "cell expected / line expected"})`, observed: `${fixedStr(coverage * 100, 1)}%`, passes: coverage >= MIN_POCKET_SHARE });
    if (known.length) gates.push(...known);
    else gates.push({ name: "pocket", bar: "not judgeable from this finding", observed: "no claim count and no line denominator published", passes: true });
  } else if (!gradedOnInterval(f)) {
    const tolerance = TOLERANCES[f.detector];
    if (tolerance != null) gates.push({
      name: "size",
      bar: `\u2265 ${fixedStr(tolerance, 2)} in its own units and \u2265 ${fixedStr(MIN_MOVEMENT_CLAIMS, 0)} claims`,
      observed: `${fixedStr(effect, 3)}, ${fixedStr(excess ?? 0, 0)} claims`,
      passes: effect >= tolerance && (excess == null || excess >= MIN_MOVEMENT_CLAIMS)
    });
  }
  const p = gradedP(f);
  const calibrated = String(st.graded_by || "").startsWith("null-calibrated");
  let familyTestsFor = familyTests;
  if (pocket && calibrated) familyTestsFor = Math.trunc(toFloat(st.levels_screened) || familyTests || 0);
  const family = familyTestsFor ? sidak(familyTestsFor, alpha) : null;
  if (f.severity === WATCH && p != null && family != null && (calibrated && (!pocket || familyTestsFor))) {
    gates.push({
      name: "stream",
      bar: `p \u2264 ${fixedStr(family, 4)} (one spurious watch every ${fixedStr(1 / 0.05, 0)} clean ${pocket ? "levels" : "lines"}, across ${familyTestsFor} tests on this ${pocket ? "level" : "line"})`,
      observed: `p = ${fixedStr(p, 4)}`,
      passes: p <= family
    });
  }
  return { gates, effect, excess, coverage, familyTestsFor, family };
}
function materialityStats(v) {
  const out = { materiality_effect: num(v.effect, 4), materiality_passes: v.gates.every((g) => g.passes) ? 1 : 0 };
  if (v.excess != null) out.materiality_excess_claims = num(v.excess, 1);
  if (v.coverage != null) out.materiality_coverage_share = num(v.coverage, 4);
  if (v.familyTestsFor) out.materiality_family_tests = v.familyTestsFor;
  if (v.family != null) out.materiality_family_alpha = num(v.family, 6);
  if (!v.gates.every((g) => g.passes)) out.materiality_withheld = v.gates.filter((g) => !g.passes).map((g) => `${g.name} ${g.bar}, this is ${g.observed}`).join("; ");
  return out;
}
function applyGates(findings, ctx) {
  const family = {};
  for (const f of findings) {
    if (gradedP(f) != null && !isPocket(f)) family[f.measure] = (family[f.measure] || 0) + 1;
  }
  for (const f of findings) {
    if (f.severity !== MATERIAL && f.severity !== WATCH) continue;
    const verdict = assessF(f, ctx.alpha, family[f.measure] || 1, lineExpected(ctx, f.measure), lineClaims(ctx, f.measure));
    if (verdict.gates.every((g) => g.passes)) {
      Object.assign(f.statistics, materialityStats(verdict));
      continue;
    }
    f.statistics.withheld_from = f.severity;
    Object.assign(f.statistics, materialityStats(verdict));
    f.severity = INFO;
    f.headline = `${f.headline} \u2014 not claimed: ${verdict.gates.filter((g) => !g.passes).map((g) => `${g.name} ${g.bar}, this is ${g.observed}`).join("; ")}.`;
  }
  const famAlpha = {};
  for (const f of findings) if (f.kind === KIND_TEST && f.measure) famAlpha[f.measure] = true;
  const counts = {};
  for (const f of findings) if (f.kind === KIND_TEST && f.measure) counts[f.measure] = (counts[f.measure] || 0) + 1;
  for (const m of Object.keys(counts)) famAlpha[m] = num(sidak(counts[m], ctx.alpha), 6);
  return famAlpha;
}
var ASPECT_DETECTORS = /* @__PURE__ */ new Set(["level", "period_shift", "changepoint", "trend"]);
var ASPECT_FAMILY = { level: "offset", period_shift: "step", changepoint: "step", trend: "drift" };
var CARD_FAMILY = { step: "step", shock: "step", drift: "drift", volatility: "scatter", flat: "offset" };
var FAMILY_OWNER = { changepoint: 0, level: 0, trend: 0, period_shift: 1 };
function ownershipFmt(value) {
  const v = toFloat(value);
  if (v == null || Number.isNaN(v)) return "\u2014";
  if (Number.isInteger(v) && v >= 1e3 && v <= 2200) return String(Math.trunc(v));
  if (Math.abs(v) >= 1e3) return Math.round(v).toLocaleString("en-US");
  return String(Number(v.toPrecision(3)));
}
function ownershipStates(f) {
  const st = f.statistics || {};
  switch (f.detector) {
    case "level":
      return "level: whole-window A/E " + ownershipFmt(st.ae);
    case "period_shift":
      return "period shift: halves " + ownershipFmt(st.early_ae) + " \u2192 " + ownershipFmt(st.late_ae) + ", ratio " + ownershipFmt(st.ratio_late_over_early);
    case "changepoint":
      return "changepoint: best break " + ownershipFmt(st.break_year) + ", A/E " + ownershipFmt(st.ae_before) + " \u2192 " + ownershipFmt(st.ae_after);
    case "trend":
      return "trend: " + ownershipFmt(st.slope_per_year) + "/yr over the window, \u03C4 " + ownershipFmt(st.tau);
    default:
      return String(f.detector);
  }
}
function cardShapeOf(f) {
  if (String(f.detector) !== "shape") return null;
  if (!(f.severity === MATERIAL || f.severity === WATCH)) return null;
  const shape = f.statistics && f.statistics.shape != null ? String(f.statistics.shape) : "";
  return shape && shape !== "flat" ? shape : null;
}
function familyOfClaim(f) {
  const cs = cardShapeOf(f);
  if (cs != null) return CARD_FAMILY[cs] ?? cs;
  return ASPECT_FAMILY[String(f.detector)] ?? "";
}
function applyOwnership(findings, ctx) {
  const cards = /* @__PURE__ */ new Map();
  for (const f of findings) {
    const shape = cardShapeOf(f);
    if (shape != null) cards.set(String(f.measure), [shape, String(f.id)]);
  }
  const claims = findings.filter((f) => ASPECT_DETECTORS.has(String(f.detector)) && (f.severity === MATERIAL || f.severity === WATCH));
  const groups = /* @__PURE__ */ new Map();
  for (const f of claims) {
    const key = String(f.measure) + "|" + familyOfClaim(f);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(f);
  }
  const folds = [];
  const disagreements = /* @__PURE__ */ new Set();
  for (const [key, members] of groups) {
    const line = key.split("|")[0];
    const family = key.slice(line.length + 1);
    const card = cards.get(line);
    const cardShapeName = card ? card[0] : null;
    const cardFam = cardShapeName != null ? CARD_FAMILY[cardShapeName] ?? cardShapeName : null;
    let ownerId, ownerLabel, shape, rest;
    if (cardShapeName != null && cardFam === family) {
      ownerId = card[1];
      ownerLabel = "shape finding";
      shape = cardShapeName;
      rest = members;
    } else {
      const sorted = members.slice().sort((a, b) => {
        const ra = FAMILY_OWNER[a.detector] != null ? FAMILY_OWNER[a.detector] : 9;
        const rb = FAMILY_OWNER[b.detector] != null ? FAMILY_OWNER[b.detector] : 9;
        return ra - rb || String(a.detector).localeCompare(String(b.detector)) || String(a.id).localeCompare(String(b.id));
      });
      ownerId = String(sorted[0].id);
      ownerLabel = String(sorted[0].detector);
      shape = family;
      rest = sorted.slice(1);
    }
    for (const f of rest) {
      f.statistics.folded_into = ownerId;
      f.statistics.withheld_from = String(f.severity);
      f.severity = "info";
      f.headline = f.headline + " \u2014 not claimed separately: it is evidence for this line's " + ownerLabel + ".";
      folds.push({ line, detector: String(f.detector), into: ownerId, shape, reason: "both read " + family + " on this line" });
    }
    if (cardShapeName != null && cardFam !== family) {
      disagreements.add(line + ": " + family + " claimed by " + members.map((m) => String(m.detector)).sort().join(", ") + " while the shape card reads " + cardShapeName);
    }
  }
  for (const f of claims) {
    const card = cards.get(String(f.measure));
    const cardShapeName = card ? card[0] : null;
    if (cardShapeName != null && (CARD_FAMILY[cardShapeName] ?? cardShapeName) !== familyOfClaim(f)) {
      f.statistics.shape_disagreement = f.detector + " reads " + familyOfClaim(f) + "; this line's shape card reads " + cardShapeName + " \u2014 both are claimed because the screen cannot tell which reading is right";
    }
  }
  if (folds.length) {
    const byOwner = /* @__PURE__ */ new Map();
    for (const f of findings) {
      const target = f.statistics && f.statistics.folded_into;
      if (target) {
        const k = String(target);
        if (!byOwner.has(k)) byOwner.set(k, []);
        byOwner.get(k).push(ownershipStates(f));
      }
    }
    for (const f of findings) {
      const evidence = byOwner.get(String(f.id));
      if (evidence && evidence.length) {
        f.statistics.folded_evidence = evidence.join("; ");
        f.statistics.folded_claims = evidence.length;
      }
    }
  }
  return { folds, disagreements: [...disagreements].sort() };
}
function F(o) {
  return Object.assign({
    id: "",
    detector: "",
    subject: "",
    measure: "",
    severity: INFO,
    headline: "",
    statistics: {},
    method: "",
    evidence: [],
    kind: KIND_TEST,
    what_it_tests: "",
    detail: null,
    size: null,
    tests_run: 1,
    found: true,
    cross_check: null
  }, o);
}
function lineYearsClaimsExpected(ctx, measure) {
  return linePath(ctx.store, measure);
}
var YEAR_COLS = [
  { key: "year", label: "Year", unit: "" },
  { key: "ae", label: "A/E", unit: "ratio", decimals: 3 },
  { key: "lower_ci", label: "Lower CI", unit: "ratio", decimals: 3 },
  { key: "upper_ci", label: "Upper CI", unit: "ratio", decimals: 3 },
  { key: "claims", label: "Claims", unit: "claims", decimals: 0 },
  { key: "expected_claims", label: "Expected", unit: "claims", decimals: 0 }
];
function d00Level(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  const levelPct = pct(ctx.confidence, 0);
  for (const row of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(row.Benefit ?? "?");
    const claims = nz(row.ClaimCount), expected = nz(row.ExpectedClaims), ratio = nz(row.AERatio);
    const lower = nz(row.LowerCI), upper = nz(row.UpperCI), exposure = nz(row.PersonYears);
    const phi = phiFor(ctx, measure);
    const { chiSquared: dev, pValue } = oneSampleTestWithPhi(claims, expected, phi);
    const lp = lineYearsClaimsExpected(ctx, measure);
    const floors = nullFloors(ctx, measure, "level", {
      statistic: "deviance/\u03C6 of the window total against the assumption",
      years: lp.years,
      observed: lp.claims,
      expected: lp.expected,
      phi,
      statisticOf: (counts) => poissonDeviance(counts.reduce((a, b) => a + b, 0), expectedTotal(lp)) / Math.max(1, phi),
      level: "level",
      alpha
    });
    let calibratedP = floors.pValue(dev), gradedBy;
    if (calibratedP == null) {
      calibratedP = pValue;
      gradedBy = `\u03C7\xB2, not calibrated (${floors.note})`;
    } else gradedBy = "null-calibrated";
    const [lq, uq] = dispersionWidenedInterval(ratio, lower, upper, phi);
    const excludes = ciExcludesParity(lq, uq);
    const agrees = intervalAgreesWithTest(lq, uq, pValue, alpha);
    const direction = ratio > 1 ? "adverse" : ratio < 1 ? "favourable" : "at assumption";
    let severity, verdict;
    if (agrees == null) {
      severity = INFO;
      verdict = "not measurable at this confidence";
    } else if (agrees === false) {
      severity = WATCH;
      verdict = `the ${levelPct} interval and the significance test disagree, so no verdict is offered`;
    } else if (calibratedP <= strong) {
      severity = MATERIAL;
      verdict = `materially ${direction}`;
    } else if (calibratedP < alpha) {
      severity = WATCH;
      verdict = `${direction} at the ${levelPct} level`;
    } else {
      severity = INFO;
      verdict = "consistent with assumption";
    }
    if (severity === INFO && pValue < alpha && calibratedP >= alpha) {
      verdict += ` \u2014 the counting-error test called that a signal (p=${g4(pValue)}), but a line like this with nothing in it reaches this far more often than 1 time in ${pyG(1 / alpha, 6)}`;
    }
    const sensitivity = leaveOneOut(lp.years, lp.claims, lp.expected, alpha, (o, e) => {
      const co = o.reduce((a, b) => a + b, 0), ce = e.reduce((a, b) => a + b, 0);
      if (!(ce > 0)) return 1;
      const d2 = poissonDeviance(co, ce);
      const stat = d2 === Infinity ? 0 : d2 / Math.max(1, phi);
      const cp = floors.pValue(stat);
      return cp != null ? cp : chi2sf(stat, 1);
    });
    const dispObj = dispersionFor(ctx, measure);
    out.push(F({
      id: `level|${measure}`,
      detector: "level",
      subject: measure,
      measure,
      severity,
      headline: `${measure} ran at ${f3(ratio)}\xD7 expected over the window, which is ${verdict}; the book is ${s0(claims - expected)} claims off its assumption on ${f0(claims)} actual against ${f0(expected)} expected (calibrated p=${g4(calibratedP)}, counting-error p=${g4(pValue)}).`,
      statistics: {
        ae: num(ratio, 4),
        lower_ci: num(lq, 4),
        upper_ci: num(uq, 4),
        dispersion_phi: num(phi, 3),
        claims: num(claims, 1),
        expected_claims: num(expected, 1),
        excess_claims: num(claims - expected, 1),
        person_years: num(exposure, 1),
        credibility_z: num(row.CredibilityZ, 4),
        deviance: num(dev, 2),
        p_value: num(pValue, 6),
        p_null_calibrated: num(calibratedP, 6),
        graded_by: gradedBy,
        ...floorsOnCard(floors),
        alpha: num(alpha, 6),
        counting_error_interval: [num(lower, 4), num(upper, 4)],
        interval_excludes_parity: excludes == null ? null : Boolean(excludes),
        interval_and_test_agree: agrees == null ? null : Boolean(agrees),
        sensitive_years: sensitivity.sensitiveYears || [],
        worst_year: sensitivity.worstYear ?? null,
        worst_year_p: num(sensitivity.worstP, 6) ?? null
      },
      method: `Poisson deviance test of A/E = 1 on ${f0(claims)} claims vs ${f0(expected)} expected, divided by the line's measured dispersion \u03C6=${f2(phi)} (${dispObj ? dispObj.shapeModel : "constant"} allowed for), at \u03B1=${pyG(alpha)} (MATERIAL below \u03B1/${pyG(5e-3)}); ${levelPct} interval widened to the same dispersion; verdict withheld unless interval and test agree. Sensitivity = the same test with each year deleted in turn.`,
      evidence: ["ae_summary", "ae_by_year"],
      kind: KIND_TEST,
      size: { excess_claims: num(claims - expected, 1), share_of_expected: expected > 0 ? num(Math.abs(claims - expected) / expected, 4) : null, exposure: exposure ? num(exposure, 1) : null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      tests_run: 1,
      cross_check: agrees == null ? null : Boolean(agrees),
      detail: { source: "ae_by_year", columns: YEAR_COLS, rows: yearRows(ctx, measure), plot: { kind: "series", x: "year", y: { key: "ae", label: "A/E by year" }, band: { lower: "lower_ci", upper: "upper_ci" }, reference_y: 1, y_unit: "A/E" }, note: "", rows_total: yearRows(ctx, measure).length }
    }));
  }
  return out;
}
function expectedTotal(lp) {
  return lp.expected.reduce((a, b) => a + b, 0);
}
function oneSampleTestWithPhi(claims, expected, phi) {
  if (!(expected > 0)) return { chiSquared: 0, pValue: 1 };
  const dev = poissonDeviance(claims, expected);
  const p = dev === Infinity ? 0 : chi2sf(dev / Math.max(1, phi), 1);
  return { chiSquared: dev / Math.max(1, phi), pValue: p };
}
function yearRows(ctx, measure) {
  const lp = lineYearsClaimsExpected(ctx, measure);
  const byYear = byYearFor(ctx.store, "All").filter((r) => String(r.Benefit) === measure);
  const ci = new Map(byYear.map((r) => [Math.trunc(nz(r.Year)), [r.LowerCI, r.UpperCI]]));
  return lp.years.map((y, i) => ({
    year: y,
    ae: num(lp.claims[i] / (lp.expected[i] || NaN), 4),
    lower_ci: num((ci.get(y) || [])[0], 4),
    upper_ci: num((ci.get(y) || [])[1], 4),
    claims: num(lp.claims[i], 1),
    expected_claims: num(lp.expected[i], 1)
  }));
}
function d10Trend(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  const levelPct = pct(ctx.confidence, 0);
  const MATERIAL_DRIFT = 0.06, WATCH_DRIFT = 0.03;
  for (const row of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(row.Benefit ?? "?");
    const lp = lineYearsClaimsExpected(ctx, measure);
    const ratios = lp.years.map((y, i) => lp.expected[i] > 0 ? lp.claims[i] / lp.expected[i] : null);
    const ok = ratios.map((v, i) => v != null && lp.expected[i] > 0);
    const ys = lp.years.filter((_, i) => ok[i]), rs = ratios.filter((_, i) => ok[i]);
    const cl = lp.claims.filter((_, i) => ok[i]), ex = lp.expected.filter((_, i) => ok[i]);
    if (rs.length < 3) continue;
    const slope = theilsenSlope(ys, rs);
    const kendall = mannKenall(rs);
    if (!slope || !kendall) continue;
    const drift = slope.totalChange;
    const pValue = kendall.pValue;
    const floors = nullFloors(ctx, measure, "trend", {
      statistic: "|Mann\u2013Kendall z| of the A/E path",
      years: ys,
      observed: cl,
      expected: ex,
      phi: phiFor(ctx, measure),
      statisticOf: (counts) => {
        const path2 = counts.map((c, i) => c / Math.max(ex[i], 1e-9));
        const mk = mannKenall(path2);
        return mk ? Math.abs(mk.z) : 0;
      },
      alpha
    });
    let calibratedP = floors.pValue(Math.abs(kendall.z)), gradedBy;
    if (calibratedP == null) {
      calibratedP = pValue;
      gradedBy = `normal approximation, not calibrated (${floors.note})`;
    } else gradedBy = "null-calibrated";
    const significant = calibratedP < alpha;
    const sens = (() => {
      const sensitive = [];
      let worstYear = null, worstDelta = 0, worstP = calibratedP;
      if (rs.length >= 4) {
        for (let i = 0; i < rs.length; i++) {
          const rs2 = rs.filter((_, j) => j !== i);
          const mk2 = mannKenall(rs2);
          if (!mk2) continue;
          const p2 = floors.pValue(Math.abs(mk2.z)) ?? mk2.pValue;
          if (p2 < alpha !== calibratedP < alpha) sensitive.push(ys[i]);
          const delta = Math.abs(p2 - calibratedP);
          if (delta > worstDelta) {
            worstDelta = delta;
            worstYear = ys[i];
            worstP = p2;
          }
        }
      }
      return { sensitive, worstYear, worstP };
    })();
    let routesAgree = null;
    if (slope.slopePerYear !== 0 && kendall.s !== 0) routesAgree = slope.slopePerYear > 0 === kendall.s > 0;
    let severity;
    if (routesAgree === false) severity = INFO;
    else if (significant && calibratedP <= strong && Math.abs(drift) >= MATERIAL_DRIFT) severity = MATERIAL;
    else if (significant && Math.abs(drift) >= WATCH_DRIFT) severity = WATCH;
    else severity = INFO;
    const phrase = Math.abs(drift) > 1e-9 ? `${drift > 0 ? "deteriorating" : "improving"} by about ${fSign(drift, 3)} in A/E across ${slope.years} years (${fSign(slope.slopePerYear, 4)} per year)` : `flat, with no measurable drift across ${slope.years} years`;
    let tail;
    if (routesAgree === false) tail = "the robust slope and Mann\u2013Kendall point in opposite directions, so no direction is claimed";
    else {
      const gradedPhrase = floors.calibrated ? `calibrated p=${f4(calibratedP)} (counting-error p=${f4(pValue)}, ${floors.describe()})` : `p=${f4(pValue)} on the normal approximation, ${floors.note}`;
      tail = `Mann\u2013Kendall \u03C4=${fSign(kendall.tau, 2)}, ${gradedPhrase} (${significant ? "signal" : "no signal"} at ${levelPct})`;
    }
    const windowClaims = cl.reduce((a, b) => a + b, 0), windowExpected = ex.reduce((a, b) => a + b, 0);
    const excess = windowClaims - windowExpected;
    out.push(F({
      id: `trend|${measure}`,
      detector: "trend",
      subject: measure,
      measure,
      severity,
      found: significant,
      headline: `${measure} is ${phrase}; ${tail}.`,
      statistics: {
        slope_per_year: num(slope.slopePerYear, 5),
        intercept: num(slope.intercept, 4),
        total_change: num(drift, 4),
        slope_lower: num(slope.slopeLower, 5),
        slope_upper: num(slope.slopeUpper, 5),
        mann_kendall_tau: num(kendall.tau, 4),
        mann_kendall_s: kendall.s,
        mann_kendall_z: num(kendall.z, 4),
        mann_kendall_n: kendall.n,
        mann_kendall_p: num(pValue, 6),
        p_null_calibrated: num(calibratedP, 6),
        graded_by: gradedBy,
        ...floorsOnCard(floors),
        alpha: num(alpha, 6),
        claims_window: num(windowClaims, 1),
        expected_window: num(windowExpected, 1),
        excess_claims: num(excess, 1),
        years_observed: slope.years,
        significant: Boolean(significant),
        first_year_ae: num(rs[0], 4),
        last_year_ae: num(rs[rs.length - 1], 4),
        first_year: Math.trunc(ys[0]),
        last_year: Math.trunc(ys[ys.length - 1]),
        years_in_window: lp.years.length,
        years_dropped_by_min_cohort: 0,
        min_cohort_fallback_used: false,
        sensitive_years: sens.sensitive,
        worst_year: sens.worstYear != null ? Math.trunc(sens.worstYear) : null,
        worst_year_p: sens.worstP != null ? num(sens.worstP, 6) : null
      },
      method: `Theil\u2013Sen robust slope of AERatio on Year with its distribution-free interval, corroborated by tie-corrected Mann\u2013Kendall on the same yearly ratios; years below the ${ctx.minCohort} claim cohort floor are excluded while at least 4 years remain. Judged at \u03B1=${pyG(alpha)} (MATERIAL below \u03B1/${pyG(5e-3)} and |total drift| \u2265 ${pyG(MATERIAL_DRIFT)}). Sensitivity = Mann\u2013Kendall with each year deleted in turn.`,
      evidence: ["ae_by_year", "ae_summary"],
      kind: KIND_TEST,
      size: { excess_claims: num(excess, 1), share_of_expected: windowExpected > 0 ? num(Math.abs(excess) / windowExpected, 4) : null, exposure: null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      tests_run: 1,
      cross_check: routesAgree,
      windowStart: ys[0],
      windowEnd: ys[ys.length - 1],
      detail: { source: "ae_by_year", columns: YEAR_COLS, rows: yearRows(ctx, measure), plot: { kind: "series", x: "year", y: { key: "ae", label: `${measure} A/E by year` }, y2: { key: "fitted", label: "Theil\u2013Sen fit" }, band: { lower: "lower_ci", upper: "upper_ci" }, reference_y: 1, y_unit: "A/E" }, note: "", rows_total: 0 }
    }));
  }
  return out;
}
function d15Shape(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  for (const row of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(row.Benefit ?? "?");
    let block = byYearFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure).slice().sort((a, b) => nz(a.Year) - nz(b.Year));
    let usable = block.filter((r) => r.MeetsMinCohort !== false);
    if (usable.length < SHAPES_MIN_YEARS) usable = block;
    const dropped = block.length - usable.length;
    if (usable.length < SHAPES_MIN_YEARS) continue;
    const contest = shapeContest(
      measure,
      usable.map((r) => nz(r.Year)),
      usable.map((r) => nz(r.ClaimCount)),
      usable.map((r) => nz(r.ExpectedClaims)),
      phiFor(ctx, measure)
    );
    if (!contest.interpretable) continue;
    const disp = dispersionFor(ctx, measure);
    const [basis, best, severity] = claimFor(contest, disp, alpha, strong);
    const runner = contest.runnerUp();
    const gap = runner ? num(runner.qbic - best.qbic, 2) : null;
    const phi = disp ? disp.phi : 1;
    const claims = usable.reduce((a, r) => a + nz(r.ClaimCount), 0);
    const expected = usable.reduce((a, r) => a + nz(r.ExpectedClaims), 0);
    const exposure = usable.reduce((a, r) => a + nz(r.PersonYears), 0) || null;
    out.push(F({
      id: `shape|${measure}`,
      detector: "shape",
      subject: measure,
      measure,
      severity,
      found: basis === "shape",
      headline: basis === "shape" ? `${measure}: ${best.label}, ${f1(best.margin)} points better than ${contest.shapelessLabel()} \u2014 better than a shapeless line reaches 19 times in twenty (${f1(contest.nullMargin)}); calibrated p=${g4(best.calibratedP)}.` : basis === "volatility" ? `${measure}: no shape beat its own noise \u2014 the line is ${best.label}, and its dispersion (${f2(phi)}\xD7 counting error at the pessimistic end ${f2(disp ? disp.phiLower : 1)}) is ${severity === MATERIAL ? "at least a doubling" : "wider"} than the counts explain.` : `${measure}: ${best.label}; nothing here beat what this line's own noise buys (calibrated p=${g4(best.calibratedP)}).`,
      statistics: {
        claim_basis: basis,
        shape: basis === "volatility" ? "volatility" : basis === "shape" ? best.shape : "none",
        shape_label: best.label,
        direction: best.direction,
        window_first_year: best.firstYear,
        window_last_year: best.lastYear,
        years_used: contest.years,
        years_dropped_by_min_cohort: dropped,
        magnitude: num(best.magnitude, 4),
        magnitude_pct: basis === "shape" && best.shape === "drift" ? pyRound(best.magnitude * 100, 2) : "",
        fitted_level: num(best.level, 4),
        baseline_level: num(best.baselineLevel, 4),
        sigma_year: num(best.sigmaYear, 4),
        dispersion_phi: num(phi, 3),
        dispersion_phi_lower: disp ? num(disp.phiLower, 3) : null,
        dispersion_phi_upper: disp ? num(disp.phiUpper, 3) : null,
        dispersion_years: disp ? disp.years : 0,
        margin_over_flat: num(best.margin, 2),
        null_margin_95: num(contest.nullMargin, 2),
        calibrated_p: num(best.calibratedP, 6),
        alpha: num(alpha, 6),
        runner_up: runner ? runner.label : "",
        runner_up_margin: gap != null ? gap : "",
        margin_drift: marginOf(contest, "drift"),
        margin_step: marginOf(contest, "step"),
        margin_shock: marginOf(contest, "shock"),
        margin_volatility: marginOf(contest, "flat", true),
        excess_claims: num(best.excessClaims, 1),
        claims: num(claims, 1),
        expected_claims: num(expected, 1),
        person_years: exposure != null ? num(exposure, 1) : null
      },
      method: `Five shapes fitted to log A/E \u2014 level, drift, step, block, and a level with free year-to-year variance \u2014 each scored by \u22122\xB7logL + k\xB7log n on a variance of 1/claims plus any fitted year-to-year variance, with one parameter charged per searched break position. Winner: ${best.label}, ${f1(best.margin)} better than the best explanation with no shape in it (${contest.shapelessLabel()}). That margin is judged against ${f1(contest.nullMargin)} \u2014 the best a shapeless line drawn ${SHAPES_NULL_DRAWS} times from this line's own level, counting error and year-to-year scatter managed after the same search \u2014 rather than against a \u03C7\xB2, because the break position was searched for and the search is paid for inside the calibration instead of by a multiplicity count (tests_run is one contest, not nine tests). This line's dispersion from the dispersion table is \u03C6=${f2(phi)}; the free-variance fit measures the same scatter a second way, and the two disagreeing is worth seeing rather than smoothing.`,
      evidence: [`ae_by_year:${measure}`],
      kind: KIND_TEST,
      tests_run: 1,
      basis,
      windowStart: best.firstYear,
      windowEnd: best.lastYear,
      // Mirrors d15_shape.py: only a claimed shape costs claims — a volatility finding
      // bills nobody, so excess/share stay null there and the card weight falls to exposure.
      size: { excess_claims: basis === "volatility" ? null : num(best.excessClaims, 1), share_of_expected: basis === "volatility" || expected <= 0 ? null : pyRound(Math.abs(best.excessClaims) / expected, 4), exposure: exposure != null ? num(exposure, 1) : null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      detail: { source: "ae_by_year", columns: YEAR_COLS, rows: yearRows(ctx, measure), plot: { kind: "step", x: "year", y: { key: "ae", label: `${measure} A/E by year` }, reference_y: 1, y_unit: "A/E" }, note: "", rows_total: yearRows(ctx, measure).length }
    }));
  }
  return out;
}
function splitProfilePy(years, claims, expected, minYears = 2) {
  const rows = [];
  for (let i = 0; i < years.length; i++) {
    if (nz(expected[i]) > 0) rows.push({ year: nz(years[i]), c: nz(claims[i]), e: nz(expected[i]) });
  }
  const n = rows.length;
  if (n < 2 * minYears) return [];
  const sumE = rows.reduce((a, r) => a + r.e, 0);
  const sumC = rows.reduce((a, r) => a + r.c, 0);
  const nullLevel = sumE > 0 ? sumC / sumE : 0;
  const nullDev = rows.reduce((a, r) => a + poissonDeviance(r.c, r.e * nullLevel), 0);
  const profile = [];
  for (let split = minYears; split <= n - minYears; split++) {
    const preObs = rows.slice(0, split).reduce((a, r) => a + r.c, 0);
    const preExp = rows.slice(0, split).reduce((a, r) => a + r.e, 0);
    const postObs = rows.slice(split).reduce((a, r) => a + r.c, 0);
    const postExp = rows.slice(split).reduce((a, r) => a + r.e, 0);
    if (preExp <= 0 || postExp <= 0) continue;
    const altDev = rows.reduce((a, r, index) => a + poissonDeviance(r.c, r.e * (index < split ? preObs / preExp : postObs / postExp)), 0);
    const improvement = Math.max(0, nullDev - altDev);
    profile.push({
      split,
      year: rows[split].year,
      lastYearBefore: rows[split - 1].year,
      claimsBefore: preObs,
      expectedBefore: preExp,
      claimsAfter: postObs,
      expectedAfter: postExp,
      aeBefore: preObs / preExp,
      aeAfter: postObs / postExp,
      devianceImprovement: improvement,
      pValue: chi2sf(improvement / Math.max(1, 1), 1)
    });
  }
  return { profile, rows, nullLevel, sumC, sumE };
}
function winnerOf(profile) {
  let best = null;
  for (const row of profile) if (best == null || row.devianceImprovement > best.devianceImprovement) best = row;
  return best;
}
function d20Changepoint(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  const MIN_EITHER_SIDE = 2, MIN_USABLE = 4;
  for (const row of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(row.Benefit ?? "?");
    const phi = phiFor(ctx, measure);
    const block = byYearFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure).slice().sort((a, b) => nz(a.Year) - nz(b.Year));
    const filtered = block.filter((r) => r.MeetsMinCohort !== false);
    const dropped = block.length - filtered.length;
    const fallback = filtered.length < MIN_USABLE;
    const usable = fallback ? block : filtered;
    const years = usable.map((r) => Math.trunc(nz(r.Year)));
    const claims = usable.map((r) => nz(r.ClaimCount));
    const expected = usable.map((r) => nz(r.ExpectedClaims));
    if (years.length < 2 * MIN_EITHER_SIDE) continue;
    const prof = splitProfilePy(years, claims, expected, MIN_EITHER_SIDE);
    const best = winnerOf(prof.profile);
    if (!best) continue;
    const profile = prof.profile;
    const agrees = Boolean(best);
    const rivals = profile.filter((r) => r !== best);
    const runnerUp = winnerOf(rivals);
    const bestImprovement = best.devianceImprovement;
    const withinHalf = rivals.filter((r) => r.devianceImprovement >= 0.5 * bestImprovement).length;
    const gradedStatistic = bestImprovement / Math.max(1, phi);
    const significance = chi2sf(gradedStatistic, 1);
    const floors = nullFloors(ctx, measure, "changepoint", {
      statistic: "best single-split deviance gain / \u03C6",
      years,
      observed: claims,
      expected,
      phi,
      statisticOf: (counts) => {
        const p = splitProfilePy(counts.map((_, i) => i), counts, expected, MIN_EITHER_SIDE);
        const w = winnerOf(p.profile);
        return w ? w.devianceImprovement / Math.max(1, phi) : 0;
      },
      alpha
    });
    let calibratedP = floors.pValue(gradedStatistic), gradedBy;
    if (calibratedP == null) {
      calibratedP = significance;
      gradedBy = `\u03C7\xB2\u2081, not calibrated (${floors.note})`;
    } else gradedBy = "null-calibrated";
    const significant = calibratedP < alpha;
    let severity;
    if (!agrees) severity = INFO;
    else if (calibratedP <= strong) severity = MATERIAL;
    else if (significant) severity = WATCH;
    else severity = INFO;
    const sensitivity = (() => {
      const n = years.length;
      const res = { sensitive_years: [], worst_year: null, worst_p: null, moves: {} };
      if (n < 4) return res;
      const pOf = (c, e) => {
        const p = splitProfilePy(c.map((_, i) => i), c, e, MIN_EITHER_SIDE);
        const w = winnerOf(p.profile);
        if (!w) return 1;
        const stat = w.devianceImprovement / Math.max(1, phi);
        const cp = floors.pValue(stat);
        return cp != null ? cp : chi2sf(stat, 1);
      };
      const baseline = pOf(claims, expected);
      res.worst_p = baseline;
      let worstShift = 0;
      for (let i = 0; i < n; i++) {
        const restC = claims.filter((_, j) => j !== i);
        const restE = expected.filter((_, j) => j !== i);
        const pi = pOf(restC, restE);
        if (pi < alpha !== baseline < alpha) res.sensitive_years.push(years[i]);
        const shift = Math.abs(pi - baseline);
        if (shift > worstShift) {
          worstShift = shift;
          res.worst_p = pi;
          res.worst_year = years[i];
        }
        const p2 = splitProfilePy(years.filter((_, j) => j !== i), restC, restE, MIN_EITHER_SIDE);
        const w2 = winnerOf(p2.profile);
        if (w2 && w2.year !== best.year) res.moves[String(years[i])] = w2.year;
      }
      return res;
    })();
    const excessAfter = best.claimsAfter - best.expectedAfter;
    out.push(F({
      id: `changepoint|${measure}`,
      detector: "changepoint",
      subject: measure,
      measure,
      severity,
      found: Boolean(significant),
      headline: significant ? `${measure}: the best single break falls between ${best.lastYearBefore} and ${best.year}, A/E moving ${f3(best.aeBefore)} \u2192 ${f3(best.aeAfter)} (${fSign(best.aeAfter / best.aeBefore, 2)}\xD7 step), worth ${f2(gradedStatistic)} deviance where ${floors.short()} (graded p=${f4(calibratedP)}, counting-error p=${f4(significance)}). Of ${profile.length} candidate splits the runner-up${runnerUp ? ` at ${runnerUp.year} improves the fit by ${f2(runnerUp.devianceImprovement)} against the winner's ${f2(bestImprovement)}` : " is not comparable"}${sensitivity.sensitive_years.length ? `; it does not survive dropping ${sensitivity.sensitive_years.join(", ")}` : ""}.` : `${measure}: no break stands out beyond what noise explains \u2014 the best of ${profile.length} candidate splits (at ${best.year}) is worth ${f2(gradedStatistic)} deviance after its dispersion, where ${floors.short()} (graded p=${f4(calibratedP)} against \u03B1=${pyG(alpha)}); ${withinHalf} other split(s) come within half of it, so the ${f3(best.aeBefore)} \u2192 ${f3(best.aeAfter)} step between ${best.lastYearBefore} and ${best.year} is not evidence the experience turned.`,
      statistics: {
        break_year: best.year,
        last_year_before: best.lastYearBefore,
        ae_before: num(best.aeBefore, 4),
        ae_after: num(best.aeAfter, 4),
        ratio_shift: num(best.aeAfter / best.aeBefore, 4),
        overall_ae: num(prof.sumC / prof.sumE, 4),
        claims_before: num(best.claimsBefore, 1),
        expected_before: num(best.expectedBefore, 1),
        claims_after: num(best.claimsAfter, 1),
        expected_after: num(best.expectedAfter, 1),
        excess_claims_before: num(best.claimsBefore - best.expectedBefore, 1),
        excess_claims_after: num(excessAfter, 1),
        deviance_improvement: num(bestImprovement, 2),
        deviance_graded: num(gradedStatistic, 2),
        dispersion_phi: num(phi, 3),
        p_value: num(significance, 6),
        p_null_calibrated: num(calibratedP, 6),
        graded_by: gradedBy,
        ...floorsOnCard(floors),
        alpha: num(alpha, 6),
        significant: Boolean(significant),
        n_candidate_splits: profile.length,
        improvement_of_best: num(bestImprovement, 2),
        second_best_year: runnerUp ? runnerUp.year : null,
        second_best_improvement: runnerUp ? num(runnerUp.devianceImprovement, 2) : null,
        splits_within_half_of_best: withinHalf,
        rival_splits: profile.length - 1,
        years_in_window: block.length,
        years_dropped_by_min_cohort: dropped,
        min_cohort_fallback_used: Boolean(fallback),
        sensitive_years: sensitivity.sensitive_years,
        worst_year: sensitivity.worst_year,
        worst_year_p: sensitivity.worst_p != null ? num(sensitivity.worst_p, 6) : null,
        break_year_moves: Object.keys(sensitivity.moves).length > 0,
        break_year_if_year_dropped: sensitivity.moves
      },
      method: `Exhaustive single-split Poisson likelihood-ratio on the year grid (one constant A/E per side versus one for the whole series), 1 d.f., deviance gain divided by the line's measured dispersion \u03C6=${f2(phi)}, splits requiring at least ${MIN_EITHER_SIDE} usable years either side. ${profile.length} candidate splits were scored, so this finding counted as ${profile.length} tests, not one; ${withinHalf} of the ${profile.length - 1} rivals came within half the winner's deviance gain, and that ratio is how to read whether the break was found or manufactured. Judged at \u03B1=${pyG(alpha)} (MATERIAL below \u03B1/10); years below the ${f0(ctx.minCohort)} claim cohort floor are excluded while at least ${MIN_USABLE} remain. Sensitivity = the same split search re-run with each year deleted in turn, reporting both a flipped verdict and any break year that moves. Size is stated for the period after the break, since that is the period a pricing decision inherits.`,
      evidence: ["ae_by_year"],
      kind: KIND_TEST,
      tests_run: 1,
      size: { excess_claims: num(excessAfter, 1), share_of_expected: best.expectedAfter > 0 ? num(Math.abs(excessAfter) / best.expectedAfter, 4) : null, exposure: null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      windowStart: best.year,
      windowEnd: years[years.length - 1]
    }));
  }
  return out;
}
function d30FactorOutlier(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  for (const srow of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(srow.Benefit ?? "?");
    const bookClaims = nz(srow.ClaimCount), bookExpected = nz(srow.ExpectedClaims);
    const bookAe = bookExpected > 0 ? bookClaims / bookExpected : 1;
    const rows = byFactorFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure);
    let block = rows.filter((r) => r.MeetsMinCohort !== false);
    if (!block.length) block = rows;
    const phi = phiFor(ctx, measure);
    const lp = lineYearsClaimsExpected(ctx, measure);
    const lineExp = lp.expected.reduce((a, b) => a + b, 0);
    const items = [];
    for (const r of block) {
      const claims = nz(r.ClaimCount), expected = nz(r.ExpectedClaims);
      items.push({
        dimension: asFactorNone(r.Dimension),
        level: String(r.Level),
        claims,
        expected,
        personYears: nz(r.PersonYears),
        z: nz(r.CredibilityZ),
        lowerCI: r.LowerCI,
        upperCI: r.UpperCI,
        ae: claims / expected
      });
    }
    if (!items.length) continue;
    for (const it of items) {
      const tst = oneSampleTestWithPhi(it.claims, it.expected, phi);
      it.deviance = tst.chiSquared;
      it.pParity = tst.pValue;
      const restClaims = Math.max(0, bookClaims - it.claims);
      const restExpected = Math.max(0, bookExpected - it.expected);
      it.versus = twoRateTest(it.claims, it.expected, restClaims, restExpected, phi);
      const [lq, uq] = dispersionWidenedInterval(it.ae, it.lowerCI, it.upperCI, phi);
      it.lowerQ = lq;
      it.upperQ = uq;
      it.agrees = intervalAgreesWithTest(lq, uq, it.pParity, alpha);
      it.deviation = it.ae - bookAe;
      it.score = Math.abs(it.deviation) * Math.max(it.z, 0.05);
      it.pocket = pocketCondition(ctx, measure, it.dimension, it.level);
      it.cal = pocketGrade(ctx, measure, it.dimension, it.level, phi, alpha, it.pocket);
    }
    items.sort((a, b) => -a.score + b.score || a.dimension.localeCompare(b.dimension) || a.level.localeCompare(b.level));
    items.forEach((it, i) => {
      it.rank = i + 1;
      it.reported = it.rank <= 3;
    });
    const MAXP = 3;
    for (const it of items.slice(0, MAXP)) {
      const pk = it.pocket, cal = it.cal;
      const pLine = cal ? cal.pValue() : null;
      let severity, gradedBy;
      if (pLine != null) {
        gradedBy = "null-calibrated, conditioned on its own line";
        severity = pLine <= strong ? MATERIAL : pLine < alpha ? WATCH : INFO;
      } else {
        gradedBy = "not graded \u2014 pocket outside the line's window";
        severity = INFO;
      }
      const expectedVsLine = pk ? pk.expectedTotal : null;
      const excessVsLine = pk ? pk.claims - pk.expectedTotal : null;
      out.push(F({
        id: `factor_outlier|${measure}|${it.dimension}|${it.level}`,
        detector: "factor_outlier",
        subject: `${measure} \xB7 ${it.dimension}=${it.level}`,
        measure,
        severity,
        found: severity !== INFO,
        headline: pk && pLine != null ? `${measure} at ${it.dimension}=${it.level}: ${f0(pk.claims)} claims against ${f0(pk.expectedTotal)} expected had it moved exactly with its own line \u2014 ${f3(pk.aeVsLine())}\xD7 conditioned on the line (${fSign(excessVsLine, 0)} claims), calibrated p=${g4(pLine)}. Against its own pricing it is ${f3(it.ae)}\xD7 (p=${g4(it.pParity)}); its line's null reaches this far ${f1(cal.watchFloor)} five times in a hundred.` : `${measure} at ${it.dimension}=${it.level}: ${f3(it.ae)}\xD7 its own pricing on ${f0(it.claims)} claims (p=${g4(it.pParity)}); most of its exposure lies outside the years this line describes, so no conditioned verdict is offered.`,
        statistics: {
          dimension: it.dimension,
          level: it.level,
          ae: num(it.ae, 4),
          book_ae: num(bookAe, 4),
          deviation_from_book: num(it.deviation, 4),
          claims: num(it.claims, 1),
          expected_claims: num(it.expected, 1),
          person_years: num(it.personYears, 1),
          credibility_z: num(it.z, 4),
          dispersion_phi: num(phi, 3),
          lower_ci: num(it.lowerQ, 4),
          upper_ci: num(it.upperQ, 4),
          deviance_vs_parity: num(it.deviance, 2),
          p_vs_parity: tightP(it.pParity),
          ratio_vs_rest_of_book: it.versus.adequate ? num(it.versus.ratio, 4) : null,
          p_vs_rest_of_book: it.versus.adequate ? tightP(it.versus.pValue) : null,
          versus_book_chi_squared: it.versus.adequate ? num(it.versus.chiSquared, 2) : null,
          book_claims: num(bookClaims, 1),
          book_expected: num(bookExpected, 1),
          levels_screened: items.length,
          rank_of_this_level: it.rank,
          score: num(it.score, 4),
          pooled_dimensions: true,
          interval_and_test_agree: it.agrees == null ? null : Boolean(it.agrees),
          alpha: num(alpha, 6),
          expected_vs_line: num(expectedVsLine, 1),
          ae_vs_line: pk ? num(pk.aeVsLine(), 4) : null,
          excess_vs_line: num(excessVsLine, 1),
          claims_tested: pk ? num(pk.claims, 1) : null,
          coverage_vs_line: pk ? num(pk.coverage, 4) : null,
          years_tested: pk ? pk.years.length : null,
          deviance_vs_line: cal ? num(cal.observed, 2) : null,
          p_null_calibrated: pLine,
          graded_by: gradedBy,
          ...cal ? floorsOnCard(cal) : floorsOnCard({ calibrated: false })
        },
        method: `Pocket re-priced against its own line: expected = this level's exposure \xD7 the line's own A/E in each shared year (${pk ? pk.years.length : 0} years, ${pk ? pct(pk.coverage) : "\u2014"} of its expectation inside the line's window); the deviance of observed against that conditioned expectation / \u03C6=${f2(phi)} is judged against ${NULL_DRAWS} Poisson paths of the same conditioned expectation. The parity \u03C7\xB2 against its own pricing is published for continuity but the graded claim is "off its own line".`,
        evidence: ["ae_by_factor_year", "ae_by_factor"],
        kind: KIND_TEST,
        tests_run: items.length,
        size: { excess_claims: num(excessVsLine, 1), share_of_expected: null, exposure: num(it.personYears, 1), exposure_unit: exposureUnit(measure), money: null, money_basis: "" }
      }));
    }
  }
  return out;
}
var THIN_Z = 0.5;
function precisionFloor(claims, phi = 1) {
  return claims > 0 ? 1.96 / Math.sqrt(claims) / 2 * Math.sqrt(Math.max(1, phi)) : Infinity;
}
function d40Evidence(ctx) {
  const out = [];
  const alpha = alphaFor(ctx.confidence);
  const threshold = ctx.cfg.full_credibility_threshold ?? 1082.41;
  for (const row of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(row.Benefit ?? "?");
    const claims = nz(row.ClaimCount), expected = nz(row.ExpectedClaims), ae = nz(row.AERatio);
    const lower = nz(row.LowerCI), upper = nz(row.UpperCI), exposure = nz(row.PersonYears);
    const z = nz(row.CredibilityZ);
    const phi = phiFor(ctx, measure);
    const tst = oneSampleTestWithPhi(claims, expected, phi);
    const pValue = tst.pValue;
    const halfWidth = Math.abs(upper - lower) / 2;
    const precision = ae > 0 ? halfWidth / ae : null;
    const floor = precisionFloor(claims, phi);
    const ratioToFull = threshold > 0 ? claims / threshold : 0;
    const intervalSuspect = precision != null && precision < floor;
    let severity, verdict;
    if (intervalSuspect) {
      severity = MATERIAL;
      verdict = "a tighter interval than this many claims can support \u2014 do not trust any precision figure on this line";
    } else if (ratioToFull >= 1 && precision <= 0.05) {
      severity = INFO;
      verdict = "well above full credibility";
    } else if (ratioToFull >= 0.3) {
      severity = WATCH;
      verdict = "partially credible \u2014 direction is usable, magnitude is not";
    } else {
      severity = MATERIAL;
      verdict = "too thin to carry a conclusion on its own";
    }
    const precisionText = intervalSuspect ? `an interval no tighter than \xB1${pct(floor, 1)} is defensible` : `the ${pct(ctx.confidence, 0)} interval pins A/E to \xB1${pct(precision, 1)}`;
    out.push(F({
      id: `evidence|${measure}`,
      detector: "evidence",
      subject: `${measure} evidence`,
      measure,
      severity,
      kind: KIND_CAVEAT,
      tests_run: 0,
      headline: `${measure}: ${f0(claims)} claims is ${f2(ratioToFull)}\xD7 the ${f0(threshold)}-claim full-credibility requirement (Z=${f2(z)}); ${precisionText}, so this is ${verdict}.`,
      statistics: {
        claims: num(claims, 1),
        expected_claims: num(expected, 1),
        full_credibility_claims: num(threshold, 2),
        claims_over_requirement: num(ratioToFull, 4),
        credibility_z: num(z, 4),
        ae: num(ae, 4),
        interval_half_width: num(halfWidth, 4),
        relative_precision: num(precision, 4),
        precision_floor: num(floor, 4),
        dispersion_phi: num(phi, 3),
        interval_too_tight: Boolean(intervalSuspect),
        person_years: num(exposure, 1),
        p_value: num(pValue, 6),
        alpha: num(alpha, 6)
      },
      method: `Classical limited-fluctuation credibility Z = claims \xF7 ${f2(threshold)}, with Byar interval half-width as a relative precision. A precision below ${pct(floor, 1)} on ${f0(claims)} claims cannot be supported by that many claims (Poisson floor 1.96\xF7\u221Aclaims, halved for tolerance) and is reported as a defect, not as evidence.`,
      evidence: ["ae_summary"],
      size: { excess_claims: null, share_of_expected: null, exposure: exposure ? num(exposure, 1) : null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      cross_check: intervalSuspect ? null : intervalAgreesWithTest(lower, upper, pValue, alpha)
    }));
  }
  const cut = byFactorFor(ctx.store, ctx.scope);
  if (cut.length) {
    const totalExpected = cut.reduce((a, r) => a + nz(r.ExpectedClaims), 0);
    const thin = cut.filter((r) => nz(r.CredibilityZ) < THIN_Z);
    const thinExpected = thin.reduce((a, r) => a + nz(r.ExpectedClaims), 0);
    const suppressed = cut.filter((r) => r.MeetsMinCohort === false);
    const share = totalExpected > 0 ? thinExpected / totalExpected : 0;
    const severity = share >= 0.5 ? MATERIAL : share >= 0.2 ? WATCH : INFO;
    const weakest = cut.slice().sort((a, b) => nz(a.CredibilityZ) - nz(b.CredibilityZ) || String(a.Level).localeCompare(String(b.Level))).slice(0, MAX_EVIDENCE_ROWS);
    out.push(F({
      id: "evidence|cut",
      detector: "evidence",
      subject: `Factor cut \xB7 ${ctx.factor}`,
      measure: "All",
      severity,
      kind: KIND_CAVEAT,
      tests_run: 0,
      headline: `Across the ${cut.length} reported cells of this cut, ${pct(share)} of expected claims sit in cells below Z=${THIN_Z} and ${suppressed.length} cells were suppressed for thinness${share >= 0.5 ? "; conclusions from the tails of this cut are not supportable." : "."}`,
      statistics: {
        cells: cut.length,
        thin_cells: thin.length,
        suppressed_cells: suppressed.length,
        expected_claims_in_cut: num(totalExpected, 1),
        expected_claims_below_z: num(thinExpected, 1),
        expected_claims_in_suppressed: num(suppressed.reduce((a, r) => a + nz(r.ExpectedClaims), 0), 1),
        share_below_z: num(share, 4),
        thin_z_threshold: THIN_Z,
        thinnest_levels: thin.slice().sort((a, b) => nz(a.CredibilityZ) - nz(b.CredibilityZ)).slice(0, 5).map((r) => `${r.Benefit} \xB7 ${asFactorNone(r.Dimension)}=${r.Level}`)
      },
      method: `Share of expected claims in cells with credibility Z < ${THIN_Z}, plus a count of cells failing the minimum-cohort suppression rule. Graded on how much of the cut is unusable, not on a hypothesis test \u2014 no p-value applies.`,
      evidence: ["ae_by_factor"],
      detail: { source: "ae_by_factor", columns: [], rows: weakest.map((r) => ({
        level: `${r.Benefit} \xB7 ${asFactorNone(r.Dimension)}=${r.Level}`,
        credibility_z: num(r.CredibilityZ, 3),
        expected_claims: num(r.ExpectedClaims, 1),
        claims: num(r.ClaimCount, 1),
        person_years: num(r.PersonYears, 1),
        reported: r.MeetsMinCohort !== false
      })), plot: {}, note: "", rows_total: cut.length }
    }));
  }
  return out;
}
function d50Hypothesis(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  for (const srow of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(srow.Benefit ?? "?");
    const table = cellsFor(ctx, measure);
    if (!table) continue;
    const floors = cellCalibrate(table, { alpha });
    ctx.calibration.set(`${measure}|cell_shape`, floors);
    const calibratedP = floors.pValue();
    const chiRow = (ctx.store.chi_squared_test || []).find((r) => String(r.Benefit) === measure) || {};
    const chi2Val = toFloat(chiRow.ChiSquared), chi2P = toFloat(chiRow.PValue);
    let gradedP2, gradedBy;
    if (calibratedP == null) {
      gradedP2 = chi2P;
      gradedBy = "analytic \u03C7\xB2, no null";
    } else {
      gradedP2 = calibratedP;
      gradedBy = "null-calibrated";
    }
    let severity = INFO;
    if (gradedP2 != null) severity = gradedP2 <= strong ? MATERIAL : gradedP2 < alpha ? WATCH : INFO;
    const contribs = contributions(table);
    let chiWithin = 0;
    for (const v of contribs) chiWithin += v;
    const ordered = table.labels.map((l, i) => [l, table.claims[i], table.expected[i], contribs[i]]).sort((a, b) => b[3] - a[3] || String(a[0]).localeCompare(String(b[0])));
    const top3Share = chiWithin > 0 ? ordered.slice(0, 3).reduce((a, o) => a + o[3], 0) / chiWithin : null;
    out.push(F({
      id: `hypothesis|${measure}`,
      detector: "hypothesis",
      subject: `${measure} goodness of fit`,
      measure,
      severity,
      found: severity !== INFO,
      headline: `${measure}: within-year \u03C7\xB2=${f0(chiWithin)} on ${table.df.toLocaleString("en-US")} d.f. \u2014 ${severity === INFO ? "the cells disagree with the assumption no more than expectation alone makes them" : "the cells disagree with the assumption beyond what expectation alone makes them"}; its own null reaches ${f0(floors.watchFloor)} five times in a hundred (Cohen's w ${f3(Math.sqrt(Math.max(chiWithin, 0) / table.totalClaims))}).`,
      statistics: {
        chi2_within_year: num(chiWithin, 2),
        df_within_year: table.df,
        p_null_calibrated: calibratedP,
        graded_by: gradedBy,
        cells_thin_share: num(table.thinShare, 4),
        cohens_w_within: table.totalClaims > 0 ? num(Math.sqrt(Math.max(chiWithin, 0) / table.totalClaims), 4) : null,
        cohens_w_null: table.totalClaims > 0 ? num(Math.sqrt(floors.watchFloor / table.totalClaims), 4) : null,
        ...floorsOnCard(floors),
        chi_squared: num(chi2Val, 2),
        degrees_of_freedom: toFloat(chiRow.DegreesOfFreedom) ?? null,
        p_value: tightP(chi2P),
        cells_used: toFloat(chiRow.CellsUsed) ?? table.cells,
        cells_excluded: toFloat(chiRow.CellsExcluded) ?? null,
        share_excluded: num(toFloat(chiRow.CellsExcluded) != null && toFloat(chiRow.CellsUsed) ? toFloat(chiRow.CellsExcluded) / (toFloat(chiRow.CellsExcluded) + toFloat(chiRow.CellsUsed)) : 0, 4),
        numerator_basis: ctx.cfg.numerator_basis ?? "",
        rejected: severity === MATERIAL || severity === WATCH,
        total_claims_in_test: num(table.totalClaims, 1),
        total_expected: num(table.totalExpected, 1),
        person_years: num(table.personYears, 1),
        top3_share_of_chi2: num(top3Share, 4)
      },
      method: `Goodness of fit on the priced cells (Age \xD7 Gender \xD7 Occupation \xD7 Year), tested inside each year: within year y every cell's expectation is rescaled to that year's own observed total, so whole-year movement is not evidence here. The statistic is judged against ${floors.draws.toLocaleString("en-US")} simulated versions of this book's own expectation drawn as Poisson counts and put through the same conditional statistic, not against the \u03C7\xB2 table: with ${pct(table.thinShare)} of cells holding under one expected claim the table means nothing here, and the simulation prices the thin cells instead. ${floors.describe()}.`,
      evidence: ["ae_spine", "chi_squared_test"],
      kind: KIND_TEST,
      tests_run: 1,
      detail: { source: "ae_spine", columns: [], rows: ordered.slice(0, MAX_EVIDENCE_ROWS).map((o) => ({ cell: o[0], claims: num(o[1], 1), expected: num(o[2], 4), contribution: num(o[3], 3) })), plot: {}, note: "", rows_total: ordered.length }
    }));
  }
  return out;
}
function d60PeriodShift(ctx) {
  const out = [];
  const alpha = ctx.alpha;
  for (const row of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(row.Benefit ?? "?");
    const lp = lineYearsClaimsExpected(ctx, measure);
    const n = lp.years.length;
    if (n < 2) continue;
    const mid = Math.floor(n / 2);
    const eC = lp.claims.slice(0, mid).reduce((a, b) => a + b, 0);
    const eE = lp.expected.slice(0, mid).reduce((a, b) => a + b, 0);
    const lC = lp.claims.slice(mid).reduce((a, b) => a + b, 0);
    const lE = lp.expected.slice(mid).reduce((a, b) => a + b, 0);
    if (!(eE > 0) || !(lE > 0)) continue;
    const earlyAe = eC / eE, lateAe = lC / lE;
    const two = twoRateTest(eC, eE, lC, lE, phiFor(ctx, measure));
    const phi = phiFor(ctx, measure);
    const floors = nullFloors(ctx, measure, "period_shift", {
      statistic: "deviance/\u03C6 between the halves at the fixed midpoint",
      years: lp.years,
      observed: lp.claims,
      expected: lp.expected,
      phi,
      statisticOf: (counts) => {
        const ec = counts.slice(0, mid).reduce((a, b) => a + b, 0);
        const lc = counts.slice(mid).reduce((a, b) => a + b, 0);
        const pooled = (ec + lc) / (eE + lE);
        const d = poissonDeviance(ec, eE * pooled) + poissonDeviance(lc, lE * pooled);
        return (d === Infinity ? 0 : d) / Math.max(1, phi);
      },
      alpha
    });
    const stat = floors.observed;
    let calibratedP = floors.pValue(stat), gradedBy;
    if (calibratedP == null) {
      calibratedP = two.pValue;
      gradedBy = `\u03C7\xB2\u2081, not calibrated (${floors.note})`;
    } else gradedBy = "null-calibrated";
    const significant = calibratedP < alpha;
    const blk = byYearFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure).slice().sort((a, b) => nz(a.Year) - nz(b.Year));
    const eP = blk.slice(0, mid).reduce((a, r) => a + nz(r.PersonYears), 0);
    const lP = blk.slice(mid).reduce((a, r) => a + nz(r.PersonYears), 0);
    const sens = (() => {
      const base = twoRateTest(eC, eE, lC, lE, phi);
      const baseline = base.pValue;
      const grade = (res) => floors.pValue(res.chiSquared) ?? res.pValue;
      const sumA = (a) => a.reduce((x, y) => x + y, 0);
      const eY = lp.years.slice(0, mid), eCv = lp.claims.slice(0, mid), eEv = lp.expected.slice(0, mid);
      const lY = lp.years.slice(mid), lCv = lp.claims.slice(mid), lEv = lp.expected.slice(mid);
      const partA = leaveOneOut(eY, eCv, eEv, alpha, (c, e) => grade(twoRateTest(sumA(c), sumA(e), lC, lE, phi)));
      const partB = leaveOneOut(lY, lCv, lEv, alpha, (c, e) => grade(twoRateTest(eC, eE, sumA(c), sumA(e), phi)));
      const sensitive = [...partA.sensitiveYears || [], ...partB.sensitiveYears || []].sort((a, b) => a - b);
      let best = null;
      for (const part of [partA, partB]) {
        if (!part || part.worstYear == null || part.worstP == null) continue;
        const shift = Math.abs(part.worstP - baseline);
        const cand = [shift, -part.worstYear, part.worstP, part.worstYear];
        const cmp = best == null ? 1 : cand[0] !== best[0] ? cand[0] - best[0] : cand[1] - best[1];
        if (cmp > 0) best = cand;
      }
      return { sensitive, worstYear: best ? best[3] : null, worstP: best ? best[2] : null };
    })();
    out.push(F({
      id: `period_shift|${measure}`,
      detector: "period_shift",
      subject: measure,
      measure,
      severity: INFO,
      found: significant,
      headline: significant ? `${measure}: the halves of the window disagree beyond this line's noise (${f3(earlyAe)}\xD7 then ${f3(lateAe)}\xD7, calibrated p=${g4(calibratedP)}); severity is owned by the shape and changepoint cards.` : `${measure}: the halves of the window (${f3(earlyAe)}\xD7 then ${f3(lateAe)}\xD7) agree within this line's own noise (calibrated p=${g4(calibratedP)}).`,
      statistics: {
        early_years: `${lp.years[0]}-${lp.years[mid - 1]}`,
        late_years: `${lp.years[mid]}-${lp.years[n - 1]}`,
        early_ae: num(earlyAe, 4),
        late_ae: num(lateAe, 4),
        ratio_late_over_early: num(lateAe / earlyAe, 4),
        chi_squared: num(two.chiSquared, 2),
        p_value: num(two.pValue, 6),
        p_null_calibrated: num(calibratedP, 6),
        graded_by: gradedBy,
        ...floorsOnCard(floors),
        alpha: num(alpha, 6),
        early_claims: num(eC, 1),
        late_claims: num(lC, 1),
        early_expected: num(eE, 1),
        late_expected: num(lE, 1),
        early_lower_ci: num(dispersionWidenedInterval(earlyAe, ...byarInterval(eC, eE, ctx.confidence), phi)[0], 4),
        early_upper_ci: num(dispersionWidenedInterval(earlyAe, ...byarInterval(eC, eE, ctx.confidence), phi)[1], 4),
        late_lower_ci: num(dispersionWidenedInterval(lateAe, ...byarInterval(lC, lE, ctx.confidence), phi)[0], 4),
        late_upper_ci: num(dispersionWidenedInterval(lateAe, ...byarInterval(lC, lE, ctx.confidence), phi)[1], 4),
        early_person_years: num(eP, 1),
        late_person_years: num(lP, 1),
        excess_claims_vs_early: num(lC - lE * earlyAe, 1),
        expected_at_early_rate: num(lE * earlyAe, 1),
        dispersion_phi: num(phi, 3),
        significant: Boolean(significant),
        midpoint_year: Math.trunc(lp.years[mid - 1]),
        years_used: n,
        years_dropped_by_min_cohort: 0,
        sensitive_years: sens.sensitive,
        worst_year: sens.worstYear != null ? Math.trunc(sens.worstYear) : null,
        worst_year_p: sens.worstP != null ? num(sens.worstP, 6) : null
      },
      method: `Pooled two-period deviance test (first ${mid} years vs last ${n - mid} at the fixed midpoint), divided by \u03C6=${f2(phi)} and judged against the line's own ${NULL_DRAWS}-draw quiet-book null. Severity is owned by the movement cards; this card only reports the two-window comparison.`,
      evidence: ["ae_by_year"],
      kind: KIND_TEST,
      tests_run: 1
    }));
  }
  return out;
}
function d70Concentration(ctx) {
  const out = [];
  for (const srow of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(srow.Benefit ?? "?");
    const rows = byFactorFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure).filter((r) => r.MeetsMinCohort !== false);
    if (!rows.length) continue;
    let totalExcess = 0, adverseLevels = 0, favTotal = 0;
    const per = [];
    for (const r of rows) {
      const ex = nz(r.ClaimCount) - nz(r.ExpectedClaims);
      if (ex > 0) {
        totalExcess += ex;
        adverseLevels++;
        per.push([asFactorNone(r.Dimension), String(r.Level), ex]);
      } else favTotal += -ex;
      if (ex < 0) per.push([asFactorNone(r.Dimension), String(r.Level), ex]);
    }
    per.sort((a, b) => b[2] - a[2]);
    const top3 = per.slice(0, 3).reduce((a, o) => a + Math.max(0, o[2]), 0);
    const top3Share = totalExcess > 0 ? top3 / totalExcess : null;
    const g = giniSigned(rows.map((r) => Math.max(0, nz(r.ClaimCount) - nz(r.ExpectedClaims))));
    const severity = top3Share != null && top3Share >= 0.5 ? MATERIAL : top3Share != null && top3Share >= 0.35 ? WATCH : INFO;
    out.push(F({
      id: `concentration|${measure}`,
      detector: "concentration",
      subject: measure,
      measure,
      severity,
      found: severity !== INFO,
      headline: `${measure}: adverse excess (${f0(totalExcess)} claims across ${adverseLevels} of ${rows.length} levels) is ${severity === INFO ? "spread across many levels" : "concentrated in a few levels"} \u2014 top 3 levels hold ${top3Share != null ? pct(top3Share) : "\u2014"} of it; Gini ${f3(g)}${per.length ? `; largest: ${per[0][1]} (${per[0][0]}) at ${f0(per[0][2])} claims` : ""}.`,
      statistics: {
        total_excess_claims: num(totalExcess, 1),
        levels: rows.length,
        gini_of_excess: num(g, 4),
        top3_share: num(top3Share, 4),
        largest_level: per.length ? per[0][1] : null,
        largest_level_dimension: per.length ? per[0][0] : null,
        largest_level_excess: per.length ? num(per[0][2], 1) : null,
        adverse_levels: adverseLevels,
        top_levels: per.slice(0, 3).map((o) => ({ dimension: o[0], level: o[1], excess: num(o[2], 1) })),
        claims_total: num(rows.reduce((a, r) => a + nz(r.ClaimCount), 0), 1),
        expected_claims_total: num(rows.reduce((a, r) => a + nz(r.ExpectedClaims), 0), 1),
        favourable_deviation_claims: num(-favTotal, 1)
      },
      method: `Gini and top-3 share of the positive part of (claims \u2212 expected) across the ${rows.length} factor levels screened for the line. A high share means the adverse deviation sits in a few named levels; a low share means it is everywhere (a basis problem, not a level problem).`,
      evidence: ["ae_by_factor"],
      kind: KIND_DESCRIPTIVE,
      tests_run: 0,
      size: { excess_claims: num(totalExcess, 1), share_of_expected: null, exposure: null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" }
    }));
  }
  return out;
}
function d80Recovery(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  const EXPOSURE_UNIT = "disabled claim-years";
  const rows = rowsOf(ctx.store, "recovery_summary");
  if (!rows.length || !covers(ctx, RECOVERY2)) return out;
  const row = rows[0];
  const claims = nz(row.ClaimCount), expected = nz(row.ExpectedClaims), ae = nz(row.AERatio);
  const lower = nz(row.LowerCI), upper = nz(row.UpperCI), exposure = nz(row.PersonYears);
  const phi = phiFor(ctx, RECOVERY2);
  const tst = oneSampleTestWithPhi(claims, expected, phi);
  const pValue = tst.pValue;
  const [lq, uq] = dispersionWidenedInterval(ae, lower, upper, phi);
  const excludes = ciExcludesParity(lq, uq);
  const agrees = intervalAgreesWithTest(lq, uq, pValue, alpha);
  const direction = ae > 1 ? "slower than assumed" : ae < 1 ? "faster than assumed" : "on assumption";
  let severity, verdict;
  if (agrees == null) {
    severity = INFO;
    verdict = "not measurable at this confidence";
  } else if (agrees === false) {
    severity = WATCH;
    verdict = `the ${pct(ctx.confidence, 0)} interval and the significance test disagree, so no verdict is offered`;
  } else if (pValue < strong) {
    severity = MATERIAL;
    verdict = `materially ${direction}`;
  } else if (pValue < alpha) {
    severity = WATCH;
    verdict = `${direction} at the ${pct(ctx.confidence, 0)} level`;
  } else {
    severity = INFO;
    verdict = "consistent with the assumed curves";
  }
  out.push(F({
    id: "recovery|overall",
    detector: "recovery",
    subject: "IP termination",
    measure: RECOVERY2,
    severity,
    headline: `IP termination is running at ${f3(ae)}\xD7 the assumed recovery curves (${f0(claims)} terminations against ${f0(expected)} expected over ${fixedStr(exposure, 1)} ${EXPOSURE_UNIT}), which is ${verdict}; ${pct(ctx.confidence, 0)} interval ${f3(lq)}\u2013${f3(uq)}, p=${g4(pValue)}. The book is ${s0(claims - expected)} terminations off the assumed curves.`,
    statistics: {
      ae: num(ae, 4),
      lower_ci: num(lq, 4),
      upper_ci: num(uq, 4),
      dispersion_phi: num(phi, 3),
      terminations: num(claims, 1),
      expected_terminations: num(expected, 1),
      disabled_claim_years: num(exposure, 2),
      observed_rate: num(row.ObservedRate, 4),
      assumption_rate: num(row.AssumptionRate, 4),
      deviance: num(tst.chiSquared, 2),
      p_value: num(pValue, 6),
      exposure_unit: EXPOSURE_UNIT,
      alpha: num(alpha, 6),
      credibility_z: num(row.CredibilityZ, 4),
      weighted_ae: num(row.WeightedAE, 4),
      excess_claims: num(claims - expected, 1),
      interval_excludes_parity: excludes == null ? null : Boolean(excludes),
      interval_and_test_agree: agrees == null ? null : Boolean(agrees),
      duplicates: "level|IP Termination"
    },
    method: `Poisson deviance test of A/E = 1 on monthly disabled-claim cells priced against the bundle's assumed recovery curves; exposure is claim-years. This is the recovery-basis restatement of the whole-window level finding (duplicates level|IP Termination), asked of the recovery frames rather than the incidence ones. ${pct(ctx.confidence, 0)} Byar interval; no significance verdict is offered unless the interval and the test agree.`,
    evidence: ["recovery_summary"],
    kind: KIND_TEST,
    tests_run: 1,
    size: { excess_claims: num(claims - expected, 1), share_of_expected: expected > 0 ? num(Math.abs(claims - expected) / expected, 4) : null, exposure: num(exposure, 1), exposure_unit: EXPOSURE_UNIT, money: null, money_basis: "" },
    cross_check: agrees == null ? null : Boolean(agrees)
  }));
  const lp = linePath(ctx.store, RECOVERY2);
  const ratios = lp.years.map((y, i) => lp.expected[i] > 0 ? lp.claims[i] / lp.expected[i] : null);
  const ok = ratios.map((v) => v != null);
  const ys = lp.years.filter((_, i) => ok[i]), rs = ratios.filter((_, i) => ok[i]);
  const slope = theilsenSlope(ys, rs);
  if (slope) {
    const mk = mannKenall(rs);
    const pathCounts = lp.claims.filter((_, i) => ok[i]);
    const pathSens = leaveOneOut(ys, rs, pathCounts, alpha, (series) => {
      const k = mannKenall(series);
      return k ? k.pValue : 1;
    });
    const drift = slope.totalChange;
    const significant = mk ? mk.pValue < alpha : false;
    out.push(F({
      id: "recovery|path",
      detector: "recovery",
      subject: "IP termination trend",
      measure: RECOVERY2,
      severity: INFO,
      found: significant,
      headline: `IP termination's A/E path is ${significant ? `trending ${drift >= 0 ? "up" : "down"} by ${pct(Math.abs(drift), 0)} across ${slope.years} years` : "flat across the window"} (Mann\u2013Kendall p=${g4(mk ? mk.pValue : 1)}).`,
      statistics: {
        slope_per_year: num(slope.slopePerYear, 5),
        slope_lower: num(slope.slopeLower, 5),
        slope_upper: num(slope.slopeUpper, 5),
        total_change: num(drift, 4),
        mann_kendall_tau: mk ? num(mk.tau, 4) : null,
        mann_kendall_p: mk ? num(mk.pValue, 6) : null,
        years_observed: slope.years,
        alpha: num(alpha, 6),
        significant: Boolean(significant),
        years_used: slope.years,
        years_dropped_by_min_cohort: 0,
        terminations_window: num(lp.claims.reduce((a, b) => a + b, 0), 1),
        expected_window: num(lp.expected.reduce((a, b) => a + b, 0), 1),
        disabled_claim_years: num(exposure, 2),
        sensitive_years: pathSens.sensitiveYears || [],
        worst_year: pathSens.worstYear != null ? Math.trunc(pathSens.worstYear) : null,
        worst_year_p: pathSens.worstP != null ? num(pathSens.worstP, 6) : null
      },
      method: "Theil\u2013Sen robust slope of the recovery A/E path with its distribution-free interval, corroborated by tie-corrected Mann\u2013Kendall on the same yearly ratios.",
      evidence: ["recovery_by_year"],
      kind: KIND_TEST,
      tests_run: 1
    }));
  }
  {
    let byFactor = rowsOf(ctx.store, "recovery_by_factor");
    if (byFactor.length) {
      let diagnosis = byFactor.filter((r) => String(r.Dimension) === "Diagnosis");
      if (!diagnosis.length) diagnosis = byFactor;
      let usable = diagnosis.filter((r) => r.MeetsMinCohort !== false);
      if (!usable.length) usable = diagnosis;
      const phi2 = phiFor(ctx, RECOVERY2);
      const screened = [];
      for (const r of usable) {
        const claims2 = nz(r.ClaimCount), expected2 = nz(r.ExpectedClaims);
        if (!(expected2 > 0)) continue;
        const t = oneSampleTestWithPhi(claims2, expected2, phi2);
        const ae2 = claims2 / expected2;
        const z = nz(r.CredibilityZ);
        screened.push({
          level: String(r.Level),
          ae: ae2,
          claims: claims2,
          expected: expected2,
          dev: t.chiSquared,
          p: t.pValue,
          z,
          weightedAe: r.WeightedAE == null ? null : num(r.WeightedAE, 4),
          exposure: nz(r.PersonYears),
          score: Math.abs(ae2 - 1) * Math.max(z, 0.05)
        });
      }
      if (screened.length) {
        let worst = screened[0];
        for (const it of screened) if (it.score > worst.score) worst = it;
        const screenedCount = screened.length;
        const bonf = Math.min(1, worst.p * screenedCount);
        const severity2 = worst.p < strong ? MATERIAL : worst.p < alpha ? WATCH : INFO;
        out.push(F({
          id: "recovery|diagnosis",
          detector: "recovery",
          subject: `IP termination \xB7 Diagnosis = ${worst.level}`,
          measure: RECOVERY2,
          severity: severity2,
          found: severity2 !== INFO,
          headline: `The recovery assumption is keyed on diagnosis, and the widest gap is \u2018${worst.level}\u2019 at ${f3(worst.ae)}\xD7 on ${f0(worst.claims)} terminations vs ${f0(worst.expected)} expected over ${fixedStr(worst.exposure, 1)} disabled claim-years (p=${g4(worst.p)}), the worst of ${screenedCount} diagnoses screened.`,
          statistics: {
            diagnosis: worst.level,
            ae: num(worst.ae, 4),
            terminations: num(worst.claims, 1),
            expected_terminations: num(worst.expected, 1),
            p_value: tightP(worst.p),
            diagnoses_observed: usable.length,
            alpha: num(alpha, 6),
            deviance: num(worst.dev, 2),
            disabled_claim_years: num(worst.exposure, 2),
            credibility_z: num(worst.z, 4),
            weighted_ae: worst.weightedAe,
            excess_claims: num(worst.claims - worst.expected, 1),
            levels_screened: screenedCount,
            p_value_bonferroni: tightP(bonf)
          },
          method: `Per-diagnosis Poisson deviance on the recovery cells, ranked by |A/E \u2212 1| \xD7 credibility; Diagnosis has an expected side only for recovery, because that is where the assumption is keyed on it. ${screenedCount} diagnoses were tested at \u03B1=${alpha}, so this is ${screenedCount} chances to find a worst one: the Bonferroni-adjusted p is shown beside the raw one and every diagnosis screened is in the table, with its exposure, so a gap on four terminations is not mistaken for one on four hundred.`,
          evidence: ["recovery_by_factor"],
          kind: KIND_TEST,
          tests_run: screenedCount,
          size: { excess_claims: num(worst.claims - worst.expected, 1), share_of_expected: worst.expected > 0 ? num(Math.abs(worst.claims - worst.expected) / worst.expected, 4) : null, exposure: num(worst.exposure, 1), exposure_unit: EXPOSURE_UNIT, money: null, money_basis: "" }
        }));
      }
    }
  }
  return out;
}
function dA0Coverage(ctx) {
  const out = [];
  for (const r of ctx.store.assumption_coverage || []) {
    const measure = String(r.Benefit);
    if (!covers(ctx, measure)) continue;
    const personYears = nz(r.PersonYears);
    const outsideAge = nz(r.AgeOutsideTablePersonYears);
    const unmatched = nz(r.OccupationUnmatchedPersonYears);
    const off = outsideAge + unmatched;
    const onTable = Math.max(0, personYears - off);
    const share = personYears > 0 ? off / personYears : 0;
    const clamped = Boolean(r.AgesClampedRatherThanDefaulted);
    const severity = share >= 0.5 ? MATERIAL : share >= 0.2 ? WATCH : INFO;
    const handling = clamped ? "clamped to the table edge" : "defaulted outside the table";
    const reading = share < 0.01 ? "priced almost entirely from the tables" : share < 0.2 ? "mostly table-priced with a small defaulted remainder" : "heavily reliant on defaults outside the tables";
    out.push(F({
      id: `coverage|${measure}`,
      detector: "coverage",
      subject: `${measure} pricing coverage`,
      measure,
      severity,
      kind: KIND_CAVEAT,
      tests_run: 0,
      headline: `${measure}: ${fixedStr(share * 100, 2)}% of ${f0(personYears)} person-years could not be priced directly from the tables (${f0(outsideAge)} person-years outside the age table, ${f0(unmatched)} with no occupation multiplier), handled by ${handling} \u2014 so Expected is ${reading}.`,
      statistics: {
        person_years: num(personYears, 1),
        person_years_on_table: num(onTable, 1),
        person_years_outside_age_table: num(outsideAge, 1),
        person_years_occupation_unmatched: num(unmatched, 1),
        person_years_off_table: num(off, 1),
        share_off_table: num(share, 6),
        ages_clamped: clamped
      },
      method: "Coverage recorded during pricing by transform_00_ae: person-years whose attained age or occupation fell outside the bundle's Layer-B tables. The share is exposure-weighted, not Expected-weighted \u2014 this frame cannot say how much of the Expected claim count the clamping moved, and the two are not the same number.",
      evidence: ["assumption_coverage"]
    }));
  }
  return out;
}
var DETECTORS = [
  ["level", "Poisson deviance test of the whole-window A/E against 1.0, divided by the line's measured dispersion and judged against the line's own simulated null.", d00Level],
  ["trend", "Theil\u2013Sen + Mann\u2013Kendall robust trend of the yearly A/E, judged against the line's own quiet-book null.", d10Trend],
  ["shape", "Contest of flat / drift / step / shock (each with and without extra line noise) on the A/E path, winner graded against the line's shapeless-decade null.", d15Shape],
  ["changepoint", "Best single year-break deviance improvement, split-searched and judged against the line's quiet-book null.", d20Changepoint],
  ["factor_outlier", "Each factor level re-priced against its own line's year-by-year A/E (pocket) and graded against its seeded null.", d30FactorOutlier],
  ["evidence", "Interval-vs-disparity audit: is the counting-error interval narrower than the line's own noise supports?", d40Evidence],
  ["hypothesis", "Within-year cell-shape goodness of fit conditioned on year totals, judged against 1,000 Poisson re-draws of the line's own expectation.", d50Hypothesis],
  ["period_shift", "First-half vs second-half pooled deviance test at the fixed midpoint, judged against the line's own null.", d60PeriodShift],
  ["concentration", "Gini and top-5 share of adverse per-level excess across factor levels.", d70Concentration],
  ["recovery", "Recovery line: whole-window test or robust drift of the termination A/E against the straight-line assumption.", d80Recovery],
  ["coverage", "Share of claims inside the priced assumption grid (what the statistics can speak for).", dA0Coverage]
];
function runStatEngine(frames2, cfg2, scope = "All") {
  const t0 = Date.now();
  const ctx = makeContext(frames2, cfg2 || {}, scope);
  const alpha = alphaFor(ctx.confidence);
  ctx.alpha = alpha;
  const findings = [];
  const errors = {};
  const ran = [];
  const timings = {};
  for (const row of summaryFor(ctx.store, scope)) {
    const measure = String(row.Benefit ?? "?");
    const lp = lineYearsClaimsExpected(ctx, measure);
    ctx.dispersion[measure] = dispersionEstimate(measure, lp.years, lp.claims, lp.expected);
    ctx.lines.push(measure);
  }
  for (const [id, what, fn] of DETECTORS) {
    const s = Date.now();
    try {
      const found = fn(ctx) || [];
      ran.push(id);
      for (const f of found) {
        f.what_it_tests = what;
        if (f.statistics.alpha_used == null) f.statistics.alpha_used = num(alpha, 6);
        findings.push(f);
      }
    } catch (e) {
      errors[id] = String(e && e.message ? e.message : e);
    }
    timings[id] = Date.now() - s;
  }
  const ownership = applyOwnership(findings, ctx);
  const familyAlphaMap = applyGates(findings, ctx);
  const testsRun = findings.reduce((a, f) => a + Math.max(1, f.tests_run || 1), 0);
  const counts = { info: 0, watch: 0, material: 0 };
  for (const f of findings) counts[f.finalSeverity || f.severity] = (counts[f.finalSeverity || f.severity] || 0) + 1;
  const created = (/* @__PURE__ */ new Date()).toISOString().replace("T", " ").slice(0, 19);
  const reportKey = `stat_screen|${ctx.fingerprint || "js"}|${hashKey(ctx, cfg2)}`;
  const banner = {
    scope,
    factor: FACTOR_NONE,
    confidence_level: ctx.confidence,
    alpha: num(alpha, 6),
    created,
    duration_ms: Date.now() - t0,
    key: reportKey,
    tests_run: testsRun,
    expected_by_chance: pyRound(testsRun * alpha, 1),
    counts,
    detectors_run: ran,
    detectors_ran_count: ran.length,
    detector_errors: errors,
    family_alpha: familyAlphaMap,
    n_findings: findings.length
  };
  const calibration = {};
  for (const [k, c] of ctx.calibration) {
    calibration[k] = {
      line: c.line,
      test: c.test,
      statistic: c.statistic,
      watch_floor_5pct: num(c.watchFloor, 3),
      material_floor_1e3: num(c.materialFloor, 3),
      null_max: num(c.maximum, 3),
      observed: num(c.observed, 3),
      draws: c.draws,
      years: c.years,
      phi: num(c.phi, 3),
      note: c.note,
      calibrated: c.calibrated
    };
  }
  const dispersionOut = {};
  for (const [k, d] of Object.entries(ctx.dispersion)) dispersionOut[k] = d;
  const report2 = {
    findings,
    banner,
    testsRun,
    familyAlpha: familyAlphaMap,
    detectorsRun: ran.length,
    reportKey,
    dispersion: dispersionOut,
    dispersionNote: summariseDispersion(ctx.dispersion),
    calibration,
    calibrationNote: summariseCalibration(ctx.calibration),
    materiality: {},
    materialityNote: "",
    ownership,
    ownershipNote: "",
    detectorRun: ran,
    detectorErrors: errors,
    detectorMs: timings,
    forPrompt: (s) => formatFindingsPack(report2, s)
  };
  return report2;
}
function hashKey(ctx, cfg2) {
  let h = 2166136261;
  const s = `${ctx.scope}|${JSON.stringify(cfg2 || {})}|${METHOD_VERSION}`;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return h.toString(16).padStart(8, "0") + "00000000";
}
var _SCOPE_SEVERITIES = { all: null, "material+watch": [MATERIAL, WATCH], material: [MATERIAL] };
function formatFindingsPack(report2, scope = "all") {
  const findings = Array.isArray(report2.findings) ? report2.findings : [];
  const banner = report2.banner || {};
  const lines = [];
  if (report2.dispersionNote) lines.push(`dispersion, what each deviance was divided by: ${report2.dispersionNote}`);
  lines.push(`one claim per line: the level card carries the whole-window verdict; shape owns timing when it names a later window; factor-level pockets answer "off its own line", not "off pricing"`);
  lines.push(`materiality gates: pocket claims must reach ${MIN_POCKET_CLAIMS} conditioned claims and ${pct(MIN_POCKET_SHARE)} of the line; watch requires ${pyG(WATCH_LINE_BUDGET)} of the line's tests to support it`);
  lines.push(`null-calibrated floors: ${report2.calibrationNote}`);
  const allowed = _SCOPE_SEVERITIES[scope] === void 0 ? null : _SCOPE_SEVERITIES[scope];
  for (const f of findings) {
    const sev = f.finalSeverity || f.severity;
    if (allowed && !allowed.includes(sev)) continue;
    const kind = (f.kind || KIND_TEST).slice(0, 3);
    const stats = Object.entries(f.statistics || {}).map(([k, v]) => `${k}=${pyNumRepr(v)}`).join(", ");
    lines.push(`- [${sev.toUpperCase()}] ${kind} ${f.subject || "?"}: ${f.headline || ""}${stats ? ` (${stats})` : ""}`);
  }
  return lines.join("\n");
}
function pyNumRepr(v) {
  if (v == null) return "None";
  if (typeof v === "boolean") return v ? "True" : "False";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return "nan";
    if (Number.isInteger(v)) return String(v);
    let s = String(v);
    if (s.length > 12) s = v.toPrecision(6).replace(/0+$/, "").replace(/\.$/, "");
    return s;
  }
  if (Array.isArray(v)) return `[${v.map(pyNumRepr).join(", ")}]`;
  return String(v);
}

// src/ui/slides/SlideStats.jsx
import React3, { useMemo, useState } from "react";

// src/ui/charts.jsx
import React from "react";
var M = { l: 46, r: 14, t: 26, b: 30 };
function ticks(min, max, count = 5) {
  if (!Number.isFinite(min) || !Number.isFinite(max) || min === max) return [min || 0];
  const span = max - min;
  const step0 = Math.pow(10, Math.floor(Math.log10(span / count)));
  const err = span / count / step0;
  const step = step0 * (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1);
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step) out.push(Number(v.toFixed(10)));
  return out;
}
function niceDomain(min, max, pad = 0.08) {
  const span = max - min || Math.abs(max) || 1;
  return [min - span * pad, max + span * pad];
}
function ScaleX(xs, w) {
  return (v) => M.l + (v - xs[0]) / (xs[xs.length - 1] - xs[0] || 1) * (w - M.l - M.r);
}
function ScaleY(dom, h) {
  return (v) => h - M.b - (v - dom[0]) / (dom[1] - dom[0] || 1) * (h - M.t - M.b);
}
function ChartBase({ w = 640, h = 300, xdom, ydom, title, yFmt, xFmt, children }) {
  const x = ScaleX(xdom, w);
  const y = ScaleY(ydom, h);
  const yT = ticks(ydom[0], ydom[1], 5);
  const xT = xdom.length <= 12 ? xdom.filter((_, i) => i % Math.ceil(xdom.length / 10) === 0) : ticks(xdom[0], xdom[xdom.length - 1], 6);
  return /* @__PURE__ */ React.createElement("div", { className: "eid-chart" }, title ? /* @__PURE__ */ React.createElement("div", { className: "ct" }, title) : null, /* @__PURE__ */ React.createElement("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": typeof title === "string" ? title : "chart" }, yT.map((t) => /* @__PURE__ */ React.createElement("g", { key: `y${t}` }, /* @__PURE__ */ React.createElement("line", { x1: M.l, x2: w - M.r, y1: y(t), y2: y(t), stroke: "var(--hair)", strokeWidth: "1" }), /* @__PURE__ */ React.createElement("text", { x: M.l - 6, y: y(t) + 3, textAnchor: "end", fontSize: "10", fill: "var(--faint)", fontFamily: "var(--mono)" }, (yFmt || ((v) => String(Math.round(v * 100) / 100)))(t)))), xT.map((t) => /* @__PURE__ */ React.createElement("text", { key: `x${t}`, x: x(t), y: h - 8, textAnchor: "middle", fontSize: "10", fill: "var(--faint)", fontFamily: "var(--mono)" }, (xFmt || ((v) => String(v)))(t))), children({ x, y, w, h })));
}
var path = (pts) => pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(2)},${p[1].toFixed(2)}`).join("");
function LineBand({ rows, title, color = "var(--amber)", height = 300, fmt3 = true }) {
  const data = [...rows].sort((a, b) => a.Year - b.Year);
  if (!data.length) return null;
  const xs = data.map((d) => d.Year);
  const ys = data.flatMap((d) => [d.AERatio, d.LowerCI, d.UpperCI].filter((v) => v != null));
  const [lo, hi] = niceDomain(Math.min(...ys, 0), Math.max(...ys, 1));
  return /* @__PURE__ */ React.createElement(
    ChartBase,
    {
      w: 660,
      h: height,
      xdom: xs,
      ydom: [lo, hi],
      title,
      yFmt: (v) => v.toFixed(fmt3 ? 1 : 1),
      xFmt: (v) => String(v)
    },
    ({ x, y }) => /* @__PURE__ */ React.createElement(React.Fragment, null, /* @__PURE__ */ React.createElement(
      "polygon",
      {
        points: [
          ...data.map((d) => `${x(d.Year)},${y(d.UpperCI ?? d.AERatio)}`),
          ...[...data].reverse().map((d) => `${x(d.Year)},${y(d.LowerCI ?? d.AERatio)}`)
        ].join(" "),
        fill: "color-mix(in srgb, var(--amber) 14%, transparent)",
        stroke: "none"
      }
    ), /* @__PURE__ */ React.createElement("line", { x1: M.l, x2: 660 - M.r, y1: y(1), y2: y(1), stroke: "var(--dim)", strokeDasharray: "2 3" }), /* @__PURE__ */ React.createElement("text", { x: 660 - M.r, y: y(1) - 4, textAnchor: "end", fontSize: "9.5", fill: "var(--dim)", fontFamily: "var(--mono)" }, "parity (1.0)"), /* @__PURE__ */ React.createElement("path", { d: path(data.map((d) => [x(d.Year), y(d.AERatio)])), fill: "none", stroke: color, strokeWidth: "1.8" }), data.map((d) => /* @__PURE__ */ React.createElement("circle", { key: d.Year, cx: x(d.Year), cy: y(d.AERatio), r: "2.6", fill: color }, /* @__PURE__ */ React.createElement("title", null, `${d.Year} \xB7 A/E ${d.AERatio.toFixed(3)} \xB7 obs ${fmtInt(d.ClaimCount)} / exp ${Math.round(d.ExpectedClaims).toLocaleString("en-AU")}`))))
  );
}
function MultiLine({ series, title, ref = 1, height = 340, yFmt }) {
  const all2 = series.flatMap((s) => s.points);
  if (!all2.length) return null;
  const xs = [...new Set(all2.map((p) => p.x))].sort((a, b) => a - b);
  const ys = all2.map((p) => p.y).filter((v) => v != null);
  const [lo, hi] = niceDomain(Math.min(...ys, ref), Math.max(...ys, ref));
  return /* @__PURE__ */ React.createElement(React.Fragment, null, /* @__PURE__ */ React.createElement(ChartBase, { w: 660, h: height, xdom: xs, ydom: [lo, hi], title, yFmt: yFmt || ((v) => v.toFixed(2)) }, ({ x, y }) => /* @__PURE__ */ React.createElement(React.Fragment, null, /* @__PURE__ */ React.createElement("line", { x1: M.l, x2: 660 - M.r, y1: y(ref), y2: y(ref), stroke: "var(--dim)", strokeDasharray: "2 3" }), /* @__PURE__ */ React.createElement("text", { x: 660 - M.r, y: y(ref) - 4, textAnchor: "end", fontSize: "9.5", fill: "var(--dim)", fontFamily: "var(--mono)" }, "parity (1.0)"), series.map((s) => /* @__PURE__ */ React.createElement("g", { key: s.name }, /* @__PURE__ */ React.createElement("path", { d: path(s.points.map((p) => [x(p.x), y(p.y)])), fill: "none", stroke: s.color, strokeWidth: "1.6" }), s.points.map((p) => /* @__PURE__ */ React.createElement("circle", { key: p.x, cx: x(p.x), cy: y(p.y), r: "2.2", fill: s.color }, /* @__PURE__ */ React.createElement("title", null, `${s.name} \xB7 ${p.x} \xB7 ${p.y.toFixed(3)}`))))))), /* @__PURE__ */ React.createElement("div", { style: { display: "flex", flexWrap: "wrap", gap: ".35rem 1rem", marginTop: ".4rem" } }, series.map((s) => /* @__PURE__ */ React.createElement("span", { key: s.name, className: "eid-chip" }, /* @__PURE__ */ React.createElement("i", { style: { background: s.color } }), s.name))));
}
function BarAE({ rows, title, height = 320, color = "var(--amber)" }) {
  if (!rows.length) return null;
  const ys = rows.flatMap((r) => [r.value, r.lo, r.hi].filter((v) => v != null));
  const [lo, hi] = niceDomain(Math.min(...ys, 0), Math.max(...ys, 1));
  const w = Math.max(660, rows.length * 46);
  const bw = (w - M.l - M.r) / rows.length;
  return /* @__PURE__ */ React.createElement(ChartBase, { w, h: height, xdom: rows.map((_, i) => i), ydom: [lo, hi], title, yFmt: (v) => v.toFixed(2) }, ({ x, y }) => /* @__PURE__ */ React.createElement(React.Fragment, null, /* @__PURE__ */ React.createElement("line", { x1: M.l, x2: w - M.r, y1: y(1), y2: y(1), stroke: "var(--dim)", strokeDasharray: "2 3" }), rows.map((r, i) => {
    const cx = M.l + bw * (i + 0.5);
    const y0 = y(Math.max(r.value, 0)), y1 = y(0);
    return /* @__PURE__ */ React.createElement("g", { key: i }, /* @__PURE__ */ React.createElement("rect", { x: cx - bw * 0.3, width: bw * 0.6, y: Math.min(y0, y(0)), height: Math.abs(y1 - y0), fill: r.color || color, opacity: "0.85" }, /* @__PURE__ */ React.createElement("title", null, `${r.label}: ${r.value == null ? "n/a" : r.value.toFixed(3)}`)), r.lo != null && /* @__PURE__ */ React.createElement("line", { x1: cx, x2: cx, y1: y(r.hi), y2: y(r.lo), stroke: "var(--prose)", strokeWidth: "1", opacity: "0.55" }), /* @__PURE__ */ React.createElement("text", { x: cx, y: height - 6, transform: `rotate(-38 ${cx} ${height - 6})`, textAnchor: "end", fontSize: "9.5", fill: "var(--faint)", fontFamily: "var(--mono)" }, r.label));
  })));
}
function fmtInt(v) {
  return (v ?? 0).toLocaleString("en-AU");
}

// src/ui/common.jsx
import React2 from "react";

// src/ui/persist.js
function loadJSON(key, fallback) {
  try {
    const v = JSON.parse(localStorage.getItem(key));
    return v === null || v === void 0 ? fallback : v;
  } catch {
    return fallback;
  }
}
function saveJSON(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

// src/ui/knowledge.js
import { useSyncExternalStore } from "react";
var KEY = "eid.knowledge";
var STAT = "stat";
var LLM = "llm";
var cache = null;
var snapshot = 0;
var listeners = /* @__PURE__ */ new Set();
function all() {
  if (!cache) cache = loadJSON(KEY, {}) || {};
  return cache;
}
function commit() {
  saveJSON(KEY, cache);
  snapshot += 1;
  listeners.forEach((fn) => fn());
}
function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
function useKnowledge() {
  useSyncExternalStore(subscribe, () => snapshot, () => snapshot);
}
function dataIdentity(bundle2) {
  const meta = bundle2 && bundle2.meta || {};
  const fingerprint = String(meta.fingerprint || "");
  const content = String(meta.source_fingerprint || "");
  return {
    dataSha: content || (fingerprint ? `fp:${fingerprint}` : ""),
    fingerprint
  };
}
function entries(kind, dataSha) {
  const list = (all()[dataSha] || []).slice();
  return kind ? list.filter((e) => e.kind === kind) : list;
}
function has(kind, ref, dataSha) {
  return (all()[dataSha] || []).some((e) => e.kind === kind && e.ref === ref);
}
function toggleButtonLabel(known) {
  return known ? "\u2705 In the report \u2014 click to remove" : "\u{1F4DA} Add to report";
}
function toggleHelp(known) {
  return known ? "This insight is in the report knowledge base for this data; the Report Builder writes it. Click again to take it back out." : "Add this insight to the report knowledge base. The Report Builder writes only what has been added here \u2014 nothing that was merely calculated counts until you add it. The addition belongs to this data snapshot: change the data and the knowledge base starts fresh, associated with the new bytes.";
}
function toggle(entry) {
  const { dataSha, kind, ref } = entry;
  const list = all();
  const arr = list[dataSha] || (list[dataSha] = []);
  const idx = arr.findIndex((e) => e.kind === kind && e.ref === ref);
  if (idx >= 0) {
    arr.splice(idx, 1);
  } else {
    arr.push({
      kind,
      ref,
      dataSha: void 0,
      // stored per-snapshot bucket; not duplicated inside the row
      scope: entry.scope || "",
      factor: entry.factor || "",
      subject: entry.subject || "",
      headline: entry.headline || "",
      matches: entry.matches || "",
      fingerprint: entry.fingerprint || "",
      created: (/* @__PURE__ */ new Date()).toISOString()
    });
  }
  if (!arr.length) delete list[dataSha];
  commit();
}
function adviceForFinding(findingId, dataSha) {
  return entries(LLM, dataSha).filter((e) => String(e.matches || "").split(",").map((s) => s.trim()).filter(Boolean).includes(findingId));
}

// src/ui/common.jsx
var fmtInt2 = (v) => v == null ? "\u2014" : Math.round(Number(v)).toLocaleString("en-AU");
function SegTabs({ options, index, set }) {
  return /* @__PURE__ */ React2.createElement("div", { className: "eid-seg", role: "tablist" }, options.map((o, i) => /* @__PURE__ */ React2.createElement("button", { key: o, role: "tab", "aria-selected": i === index, className: i === index ? "on" : "", onClick: () => set(i) }, o)));
}
function Info({ children }) {
  return /* @__PURE__ */ React2.createElement("div", { className: "eid-info" }, /* @__PURE__ */ React2.createElement(MD, { text: children }));
}
function Warn({ children }) {
  return /* @__PURE__ */ React2.createElement("div", { className: "eid-box warn" }, /* @__PURE__ */ React2.createElement(MD, { text: children }));
}
function Note({ children }) {
  return /* @__PURE__ */ React2.createElement("div", { className: "eid-help", style: { fontStyle: "normal" } }, /* @__PURE__ */ React2.createElement(MD, { text: children }));
}
function MD({ text }) {
  const out = [];
  let rest = String(text ?? "").trim();
  const push = (chunk, key) => out.push(/* @__PURE__ */ React2.createElement("p", { key }, inline(chunk)));
  let i = 0;
  for (const part of rest.split(/\n\s*\n/)) {
    const line = part.trim();
    if (line) push(line, i++);
  }
  return /* @__PURE__ */ React2.createElement("div", { className: "eid-md" }, out);
}
function inline(text) {
  return String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((tok, i) => {
    if (tok.startsWith("**") && tok.endsWith("**")) return /* @__PURE__ */ React2.createElement("b", { key: i }, tok.slice(2, -2));
    if (tok.startsWith("`") && tok.endsWith("`")) return /* @__PURE__ */ React2.createElement("code", { key: i, className: "mono" }, tok.slice(1, -1));
    return /* @__PURE__ */ React2.createElement(React2.Fragment, { key: i }, tok);
  });
}
function DataTable({ rows, cols, caption }) {
  if (!rows || !rows.length) return null;
  return /* @__PURE__ */ React2.createElement(React2.Fragment, null, caption ? /* @__PURE__ */ React2.createElement("div", { className: "eid-help", style: { fontStyle: "normal", marginBottom: ".2rem" } }, /* @__PURE__ */ React2.createElement(MD, { text: caption })) : null, /* @__PURE__ */ React2.createElement("div", { style: { overflowX: "auto" } }, /* @__PURE__ */ React2.createElement("table", { className: "eid-table" }, /* @__PURE__ */ React2.createElement("thead", null, /* @__PURE__ */ React2.createElement("tr", null, cols.map((c) => /* @__PURE__ */ React2.createElement("th", { key: c.key, className: c.num === false ? "" : "num" }, c.label)))), /* @__PURE__ */ React2.createElement("tbody", null, rows.map((r, i) => /* @__PURE__ */ React2.createElement("tr", { key: i }, cols.map((c) => {
    const v = r[c.key];
    if (c.pill) {
      return /* @__PURE__ */ React2.createElement("td", { key: c.key, className: c.num ? "" : void 0 }, /* @__PURE__ */ React2.createElement("span", { className: `pill ${v ? "pos" : "neg"}` }, v ? "yes" : "suppressed"));
    }
    return /* @__PURE__ */ React2.createElement("td", { key: c.key, className: c.num === false ? "" : "num" }, c.fmt ? c.fmt(v, r) : v);
  })))))));
}
function Expander({ title, open = false, children }) {
  return /* @__PURE__ */ React2.createElement("details", { className: "eid-exp", open }, /* @__PURE__ */ React2.createElement("summary", null, title), /* @__PURE__ */ React2.createElement("div", { className: "exp-body" }, children));
}
function KnowledgeToggle({ kind, refId, dataSha, scope = "", factor = "", subject = "", headline = "", matches = "", fingerprint = "" }) {
  useKnowledge();
  const known = has(kind, refId, dataSha);
  return /* @__PURE__ */ React2.createElement("div", { style: { margin: ".45rem 0 .15rem 0" } }, /* @__PURE__ */ React2.createElement(
    "button",
    {
      className: "eid-btn",
      style: { fontSize: ".88rem" },
      title: toggleHelp(known),
      onClick: () => toggle({ kind, ref: refId, dataSha, scope, factor, subject, headline, matches, fingerprint })
    },
    toggleButtonLabel(known)
  ));
}

// src/ui/slides/SlideStats.jsx
var TABS = ["Calculated findings", "Other results", "Detectors and raw statistics"];
var MATERIAL2 = "material";
var WATCH2 = "watch";
var INFO2 = "info";
var _LABELS_SEV = { [MATERIAL2]: "Material", [WATCH2]: "Watch", [INFO2]: "Context" };
var _RULE_COLOUR = { [MATERIAL2]: "#c0392b", [WATCH2]: "#e5a50a", [INFO2]: "#b0b7bd" };
var KIND_LABEL = { test: "Tested", descriptive: "Descriptive", caveat: "Caveat" };
var MODELS = [
  [
    "level",
    "Whole-window level against assumption",
    "Whether each line's A/E over the whole window is distinguishable from 1.000, and how many claims the book is off its assumption by.",
    "Poisson deviance test of A/E = 1, corrected for the line's measured overdispersion, cross-checked against the Byar counting-error interval \u2014 the two must agree or the verdict is withheld."
  ],
  [
    "trend",
    "Path over the study window",
    "Whether the line's A/E path over the window is really drifting up or down rather than wobbling year to year, and how many claims that drift is worth.",
    "Theil\u2013Sen robust slope for the size and direction of the drift, Mann\u2013Kendall rank test for whether the year ordering carries signal, and a leave-one-year-out check that no single year carries the trend."
  ],
  [
    "shape",
    "Shape of the line's deviation",
    "Whether one named shape \u2014 level, drift, step, block, or extra year-to-year scatter with no level change \u2014 explains this line better than its own average and counting error, with the shape and its window chosen by penalised likelihood and calibrated against simulated lines that have no shape in them.",
    "Model selection by quasi-BIC (penalised likelihood) across five candidate shapes, with significance calibrated by Monte-Carlo simulation of shapeless lines rather than a \u03C7\xB2, because the shape's window was searched for."
  ],
  [
    "changepoint",
    "Single break point in the year path",
    "Whether the line's A/E path steps from one level to another at one identifiable year, or whether the biggest step to be found is no bigger than noise.",
    "Poisson likelihood-ratio scan of every candidate split year \u2014 the deviance fall over one constant level, dispersion-corrected and tested on 1 d.f., graded against a simulated floor because the split was searched for, not nominated."
  ],
  [
    "factor_outlier",
    "Factor levels against the book",
    "Whether each factor level's A/E differs from 1.00, and whether it differs from the rest of its own line \u2014 so a level can be off its pricing, unusual within this book, both, or neither.",
    "Dispersion-corrected one-sample Poisson deviance tests of each level against 1.00 plus two-rate Poisson tests of each level against the measure's own overall A/E, with results ranked by deviation weighted by credibility."
  ],
  [
    "evidence",
    "Credibility and evidence budget",
    "Whether this view has enough claims behind each number to carry the conclusion being drawn from it \u2014 nothing about the experience itself.",
    "No test of the experience, a test of the evidence: classical limited-fluctuation credibility (claims \xF7 full-credibility requirement) with the Byar interval half-width quoted as the relative precision."
  ],
  [
    "hypothesis",
    "Goodness of fit against the assumption",
    "Whether the *shape* of the experience \u2014 how claims spread across age, gender, occupation class and year \u2014 matches the shape the assumption priced, which is a different question from whether the overall level matched.",
    "The \u03C7\xB2 goodness-of-fit the pricing transform already ran across the ~6,200 priced policy-year cells, read back with Cohen's w, the smallest departure the test could detect, and a Pareto of the per-cell (O\u2212E)\xB2/E contributions driving the statistic."
  ],
  [
    "period_shift",
    "First half of window against second half",
    "Whether the first half of the window ran at a different level from the second half, with the split fixed at the middle year instead of chosen by the data.",
    "Two-rate Poisson deviance test of the first half against the second half at a midpoint fixed before the data was looked at \u2014 immune to split-shopping \u2014 with each half's interval and a leave-one-year-out check."
  ],
  [
    "concentration",
    "Concentration of excess claims",
    "Whether the excess claims sit in a handful of factor levels or are spread across the whole cut \u2014 which decides whether to investigate a segment or the pricing basis.",
    "Gini coefficient and top-level share of the non-negative excess (actual minus expected claims, floored at zero), shown with the cumulative Pareto curve \u2014 a measurement of size, deliberately with no p-value."
  ],
  [
    "recovery",
    "IP termination against the assumed curves",
    "Whether IP terminations are running at the rate the bundle's assumed recovery curves predict \u2014 in total, over the years, and for each diagnosis the curves are keyed on.",
    "The level and trend machinery re-applied to claim-year exposure: dispersion-corrected Poisson deviance on the overall recovery A/E, Theil\u2013Sen/Mann\u2013Kendall drift over the years, and one-sample tests per diagnosis."
  ],
  [
    "coverage",
    "Pricing coverage of the assumption tables",
    "How much of the Expected side was priced from the assumption tables as opposed to extrapolated from them \u2014 which sets how much weight every other finding here can carry.",
    "Exposure-weighted share of the Expected side priced on the assumption tables versus clamped at their edges or defaulted off them, plus the unmatched-claims share \u2014 a caveat on evidence quality, not a test of the experience."
  ]
];
var _WHAT = {
  0: "**What this tab does.** Statistical models run over the current view to identify the insights worth investigating; this tab keeps only the findings the screen judged **material** \u2014 worst and biggest first, each with its chart. Everything else is on **Other results**.",
  1: "**What this tab does.** Statistical models run over the current view to identify the insights worth investigating; this tab is the rest of the picture \u2014 watch items, context, and the tests that ran and came back clean \u2014 so an empty page can be told apart from an untested one. The headline results are on **Calculated findings**.",
  2: "**What this tab does.** The machinery page: which detectors ran, how long each took, any that failed, and the raw stored report."
};
var _TOPICS = {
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
  recovery: "Recovery experience"
};
var _TOPIC_ORDER = [
  "What shape the deviation has",
  "Sitting against the assumption",
  "Movement across the window",
  "Recovery experience",
  "Does the assumption's shape fit",
  "Where the excess sits",
  "Terminations",
  "What this data can support"
];
var _INSIGHT = {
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
  lapse: "Policy terminations"
};
var _SHAPE_WORDS = { drift: "drift", trend: "drift", shock: "spike", break: "step", step: "step", spike: "spike" };
var g4g = (v) => v == null ? "\u2014" : String(Number(Number(v).toPrecision(4)));
var pct0 = (v) => `${(v * 100).toFixed(0)}%`;
var signedClaims = (v) => `${v > 0 ? "+" : ""}${Math.round(v).toLocaleString("en-AU")}`;
var sevOf = (f) => f.finalSeverity || f.severity;
function oneLine(size) {
  if (!size) return "";
  const bits = [];
  if (size.excess_claims != null) bits.push(`${signedClaims(size.excess_claims)} claims`);
  if (size.share_of_expected != null) bits.push(`${(size.share_of_expected * 100).toFixed(1)}% of expected`);
  if (size.exposure != null) bits.push(`${fmtInt2(size.exposure)} ${size.exposure_unit || ""}`.trim());
  if (size.money != null) bits.push(`${fmtInt2(size.money)} ${size.money_basis || ""}`.trim());
  return bits.join(" \xB7 ");
}
function _lineAndCut(f) {
  const subject = String(f.subject || "");
  const measure = String(f.measure || "") || subject.split(" \xB7 ")[0];
  let cut;
  if (subject.includes(" \xB7 ")) cut = subject.split(" \xB7 ")[1];
  else {
    const dim = String((f.statistics || {}).dimension || "");
    const level = String((f.statistics || {}).level || "");
    cut = dim && level ? `${dim} = ${level}` : dim || "Overall";
  }
  return [measure || subject || "All", cut];
}
function _studyWindow(store2) {
  const s = store2 || {};
  const start = s.cfg?.study_start || s.bundle?.meta?.study_start;
  const end = s.cfg?.study_end || s.bundle?.meta?.study_end;
  if (!start || !end) return "";
  return `${String(start).slice(0, 4)} \u2192 ${String(end).slice(0, 4)}`;
}
function _period(f, store2) {
  const st = f.statistics || {};
  for (const [first, last] of [["first_year", "last_year"], ["window_first_year", "window_last_year"]]) {
    if (st[first] && st[last]) return `${st[first]} \u2192 ${st[last]}`;
  }
  if (st.break_year) return `break at ${st.break_year}`;
  for (const key of ["terminations_window", "expected_window"]) {
    const value = st[key];
    if (typeof value === "string" && value.trim() && !value.trim().replace(".", "").match(/^\d+$/)) return value.trim();
  }
  if (st.midpoint_year) return `either side of ${st.midpoint_year}`;
  if (st.years_tested) return `${st.years_tested} years tested`;
  return _studyWindow(store2) || "whole window";
}
function _sign(value, up, down) {
  const v = Number(value || 0);
  return Number.isNaN(v) ? up : v > 0 ? up : down;
}
function _phrase(f) {
  const st = f.statistics || {};
  const d = f.detector;
  if (d === "level" || d === "factor_outlier" || d === "recovery") {
    const reference = st.book_ae != null ? st.book_ae : 1;
    const ae = st.ae;
    const side = _sign(ae != null && reference != null ? ae - reference : f.size && f.size.excess_claims || 0, "above", "below");
    const word = { level: "level", factor_outlier: "level", recovery: "termination" }[d];
    const tail = { level: "assumption", factor_outlier: "the book", recovery: "the assumed curve" }[d];
    return `${word} ${side} ${tail}`;
  }
  if (d === "trend") return `drift ${_sign(st.slope_per_year, "up", "down")}`;
  if (d === "shape") {
    const shape = _SHAPE_WORDS[String(st.shape || "").split(" ")[0]] || String(st.shape || "shape");
    return `${shape} ${_sign(st.magnitude != null ? st.magnitude : st.magnitude_pct != null ? st.magnitude_pct : 1, "up", "down")}`;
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
    return Number(st.claims_over_requirement || 0) >= 1 ? "claims above the full-credibility requirement" : "short of the full-credibility requirement";
  }
  if (d === "coverage") return `${Number(st.share_off_table || 0).toFixed(2)}% of exposure sits off the pricing table`;
  if (d === "hypothesis") return "assumed shape does not fit";
  return _INSIGHT[d] || d.replace("_", " ");
}
function _yearsOf(f, store2) {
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
  return (_studyWindow(store2) || "whole window").replace(" \u2192 ", " to ");
}
function _plain(f, store2) {
  const [measure, cut] = _lineAndCut(f);
  const cutText = String(cut).toLowerCase() === "overall" ? "overall" : String(cut);
  return `**${measure}** ${cutText} ${_phrase(f)} ${_yearsOf(f, store2)}`.trim();
}
function _weight(f) {
  const size = f.size;
  if (!size) return 0;
  for (const v of [size.excess_claims, size.share_of_expected, size.exposure]) {
    if (v != null) return Math.abs(Number(v));
  }
  return 0;
}
function _biggest(report2) {
  const sized = report2.findings.filter((f) => f.size && f.size.excess_claims != null);
  if (!sized.length) return "\u2014";
  const worst = sized.reduce((a, b) => Math.abs(b.size.excess_claims) > Math.abs(a.size.excess_claims) ? b : a);
  return signedClaims(worst.size.excess_claims);
}
var TIER = { [MATERIAL2]: 2, [WATCH2]: 1, [INFO2]: 0 };
function rankFindings(report2) {
  const sorted = report2.findings.slice().sort((a, b) => TIER[sevOf(b)] - TIER[sevOf(a)] || _weight(b) - _weight(a) || String(a.id).localeCompare(String(b.id)));
  const rank = /* @__PURE__ */ new Map();
  sorted.forEach((f, i) => rank.set(f.id, sorted.length - i));
  return rank;
}
function _cards(visible, rank) {
  const grouped = /* @__PURE__ */ new Map();
  for (const f of visible) {
    const key = `${_TOPICS[f.detector] || "Other"}|${f.measure}`;
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(f);
  }
  const cards = [];
  for (const [key, items] of grouped) {
    const topic = key.slice(0, key.lastIndexOf("|"));
    const measure = key.slice(key.lastIndexOf("|") + 1);
    const rmax = Math.max(...items.map((f) => TIER[sevOf(f)] ?? 0));
    cards.push({
      topic,
      measure,
      rank: rmax,
      findings: items.slice().sort((a, b) => (TIER[sevOf(b)] ?? 0) - (TIER[sevOf(a)] ?? 0) || String(a.detector).localeCompare(String(b.detector))),
      weight: Math.max(...items.map(_weight))
    });
  }
  const order = new Map(_TOPIC_ORDER.map((n, i) => [n, i]));
  return cards.sort((a, b) => b.rank - a.rank || (order.get(a.topic) ?? 90) - (order.get(b.topic) ?? 90) || b.weight - a.weight || String(a.measure).localeCompare(String(b.measure)));
}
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
  try {
    return JSON.stringify(payload);
  } catch {
    return null;
  }
}
function _graphBlocks(findings) {
  const keyed = findings.map((f) => [f, _graphKey(f)]);
  const counts = {};
  for (const [, k] of keyed) if (k) counts[k] = (counts[k] || 0) + 1;
  const blocks = [];
  const claimed = /* @__PURE__ */ new Set();
  for (const [f, k] of keyed) {
    if (!k || counts[k] < 2) blocks.push([f]);
    else if (!claimed.has(k)) {
      claimed.add(k);
      blocks.push(keyed.filter(([, kk]) => kk === k).map(([ff]) => ff));
    }
  }
  return blocks;
}
function DetailChart({ detail, color }) {
  const spec = detail && detail.plot;
  if (!spec || !Object.keys(spec).length || !detail.rows || !detail.rows.length) return null;
  const kind = String(spec.kind || "");
  try {
    if (kind === "series" || kind === "step") {
      const band = spec.band || {};
      const data = detail.rows.map((r) => ({
        Year: Number(r[spec.x]),
        AERatio: Number(r[spec.y?.key]),
        LowerCI: band.lower ? r[band.lower] : null,
        UpperCI: band.upper ? r[band.upper] : null,
        Fitted: spec.y2 ? r[spec.y2.key] : null,
        ClaimCount: r.claims,
        ExpectedClaims: r.expected_claims != null ? r.expected_claims : r.expected
      })).filter((d) => Number.isFinite(d.Year) && Number.isFinite(d.AERatio));
      if (!data.length) return null;
      const title = spec.y && spec.y.label || "";
      if (spec.y2 && data.some((d) => Number.isFinite(Number(d.Fitted)))) {
        return /* @__PURE__ */ React3.createElement(MultiLine, { title, ref: spec.reference_y ?? 1, series: [
          { name: String(spec.y && spec.y.label || "observed"), color, points: data.map((d) => ({ x: d.Year, y: d.AERatio })) },
          { name: String(spec.y2.label || "fitted"), color: "var(--dim)", points: data.filter((d) => Number.isFinite(Number(d.Fitted))).map((d) => ({ x: d.Year, y: Number(d.Fitted) })) }
        ] });
      }
      return /* @__PURE__ */ React3.createElement(LineBand, { rows: data, title, color });
    }
    if (kind === "bars" || kind === "pareto") {
      const band = spec.band || {};
      const rows = detail.rows.map((r) => ({
        label: String(r[spec.x]),
        value: r[spec.y?.key] == null ? null : Number(r[spec.y.key]),
        lo: band.lower ? r[band.lower] : null,
        hi: band.upper ? r[band.upper] : null
      }));
      return /* @__PURE__ */ React3.createElement(BarAE, { rows, title: spec.y?.label || "", color });
    }
  } catch {
  }
  return null;
}
function DetailTable({ detail }) {
  if (!detail || !detail.rows || !detail.rows.length) {
    return detail && detail.note ? /* @__PURE__ */ React3.createElement(Note, null, detail.note) : null;
  }
  const cols = (detail.columns && detail.columns.length ? detail.columns.filter((c) => c.key in detail.rows[0]) : Object.keys(detail.rows[0]).map((key) => ({ key, label: key.replace(/_/g, " ") }))).map((c) => ({
    key: c.key,
    label: c.label || c.key,
    num: false,
    fmt: c.decimals != null && c.decimals > 0 ? ((v) => v == null ? "\u2014" : Number(v).toFixed(c.decimals)) : void 0
  }));
  const bits = [];
  if (detail.source) bits.push(`Source: \`${detail.source}\``);
  if (detail.rows_total != null && detail.rows_total > detail.rows.length) bits.push(`showing ${fmtInt2(detail.rows.length)} of ${fmtInt2(detail.rows_total)} rows`);
  if (detail.note) bits.push(detail.note);
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement(DataTable, { rows: detail.rows, cols }), bits.length ? /* @__PURE__ */ React3.createElement(Note, null, bits.join(" \xB7 ")) : null);
}
var _PRIORITY = [
  "p_null_calibrated",
  "calibrated_p",
  "null_watch_floor",
  "null_material_floor",
  "null_maximum",
  "graded_by",
  "chi2_within_year",
  "df_within_year",
  "cells_thin_share",
  "shape_disagreement",
  "folded_into",
  "folded_evidence",
  "ae_vs_line",
  "deviance_vs_line",
  "expected_vs_line",
  "excess_vs_line",
  "p_value",
  "mann_kendall_p",
  "p_vs_parity",
  "p_vs_rest_of_book",
  "ae",
  "lower_ci",
  "upper_ci",
  "book_ae",
  "claims",
  "expected_claims",
  "excess_claims",
  "person_years",
  "credibility_z"
];
var _STAT_LABELS = {
  ae: ["A/E ratio", "actual \xF7 expected"],
  lower_ci: ["Interval lower", ""],
  upper_ci: ["Interval upper", ""],
  interval_excludes_parity: ["Interval excludes 1.00", ""],
  interval_and_test_agree: ["Interval and test agree", ""],
  claims: ["Actual claims", ""],
  expected_claims: ["Expected claims", "priced from the bundle's tables"],
  excess_claims: ["Off assumption", "actual \u2212 expected, in claims"],
  person_years: ["Exposure", "policy-years unless stated otherwise"],
  credibility_z: ["Credibility Z", "1.00 = full credibility"],
  deviance: ["Deviance", "Poisson deviance statistic"],
  chi_squared: ["\u03C7\xB2", ""],
  chi2_per_dof: ["\u03C7\xB2 per degree of freedom", "1.00 means no departure at all"],
  cohens_w: ["Effect size (Cohen's w)", "size of the departure, independent of cell count"],
  detectable_w: ["Smallest detectable effect", "anything smaller than this could not be seen"],
  degrees_of_freedom: ["Degrees of freedom", ""],
  cells_used: ["Cells in the test", ""],
  cells_excluded: ["Cells excluded", ""],
  share_excluded: ["Share of cells excluded", ""],
  numerator_basis: ["Claim basis", ""],
  rejected: ["Shape rejected", ""],
  p_value: ["p-value", "probability of a departure this big if the assumption were right"],
  p_null_calibrated: ["p vs this line's own noise", "share of simulated shapeless decades that reached this far"],
  calibrated_p: ["p vs this line's own noise", "share of simulated shapeless decades that found a shape this good"],
  graded_by: ["Verdict judged against", ""],
  null_watch_floor: ["A shapeless line reaches (5% of decades)", ""],
  null_material_floor: ["A shapeless line reaches (0.5% of decades)", ""],
  null_maximum: ["Best of the shapeless decades", ""],
  null_draws: ["Shapeless decades simulated", ""],
  materiality_effect: ["Claim size", "in this claim's own units \u2014 A/E deviation, ratio, total drift"],
  materiality_excess_claims: ["Worth", "claims", "the excess this claim is asserting"],
  materiality_coverage_share: ["Share of its line", "how much of the line this claim speaks for"],
  materiality_family_tests: ["Tests on this line", "how many bites the line had at a claim"],
  materiality_family_alpha: ["Per-test \u03B1 after the line's own multiplicity", "\u0160id\xE1k across the line's tests"],
  materiality_withheld: ["Withheld as immaterial", "the bar this departed departure failed"],
  materiality_passes: ["Cleared the materiality bars", "1 = claimed, 0 = reported as context"],
  expected_vs_line: ["Expected if it moved with its line", "re-priced by the line's own yearly A/E"],
  ae_vs_line: ["A/E vs its own line", ""],
  excess_vs_line: ["Excess vs its own line", "claims"],
  claims_tested: ["Claims tested", "within the line's window"],
  coverage_vs_line: ["Coverage of the level", "share of its expectation inside the line's years"],
  years_tested: ["Years tested", ""],
  deviance_vs_line: ["Deviance vs its own line", "the test statistic; the two floors beside it say what this line's noise reaches"],
  p_vs_parity: ["p vs assumption", "context only: includes the line's own movement"],
  folded_into: ["Folded into", ""],
  folded_evidence: ["Evidence folded in", ""],
  folded_claims: ["Evidence folded in", ""],
  shape_disagreement: ["Contradicts its own shape card", ""],
  withheld_from: ["Claimed as", "the tier it was before the materiality gate withheld it"],
  dispersion_phi: ["Dispersion \u03C6", "what this line's deviances were divided by"],
  alpha: ["Significance level \u03B1", "the line p must fall under"],
  alpha_used: ["Significance level \u03B1", "the line p must fall under"],
  slope_per_year: ["Trend per year", "change in A/E per year"],
  total_change: ["Total change over window", ""],
  slope_lower: ["Trend interval lower", ""],
  slope_upper: ["Trend interval upper", ""],
  mann_kendall_tau: ["Mann\u2013Kendall \u03C4", "\u22121 to +1; how consistently it moves one way"],
  mann_kendall_p: ["Mann\u2013Kendall p-value", ""],
  first_year_ae: ["First year A/E", ""],
  last_year_ae: ["Last year A/E", ""],
  years_observed: ["Years observed", ""],
  years_dropped_by_min_cohort: ["Years dropped as too thin", ""],
  sensitive_years: ["Verdict flips without these years", "delete this year and the answer changes"],
  worst_year: ["Year the verdict leans on", ""],
  worst_year_p: ["p-value without that year", ""],
  break_year: ["Break year", ""],
  ae_before: ["A/E before the break", ""],
  ae_after: ["A/E after the break", ""],
  ratio_shift: ["Shift at the break", ""],
  early_ae: ["First half A/E", ""],
  late_ae: ["Second half A/E", ""],
  early_years: ["First half", ""],
  late_years: ["Second half", ""],
  ratio_late_over_early: ["Second half \xF7 first half", ""],
  dimension: ["Factor", ""],
  level: ["Level", ""],
  book_ae: ["Whole line A/E", ""],
  deviation_from_book: ["Off the line by", ""],
  p_vs_rest_of_book: ["p vs rest of the line", ""],
  ratio_vs_rest_of_book: ["vs rest of the line", ""],
  levels_screened: ["Levels screened to find this", "testing many levels finds extremes by chance"],
  gini_of_excess: ["Concentration (Gini)", "0 = spread evenly, 1 = all in one place"],
  top3_share: ["Top 3 levels' share", ""],
  total_excess_claims: ["Total excess claims", ""],
  largest_level: ["Largest single level", ""],
  lapse_share: ["Policies lapsed", ""],
  mean_annualised_lapse_rate: ["Mean annual lapse rate", ""],
  policies_attached: ["Policies attached", ""],
  policies_lapsed: ["Policies lapsed", ""],
  median_duration_at_lapse_years: ["Median years to lapse", ""],
  full_credibility_claims: ["Claims needed for full credibility", ""],
  claims_over_requirement: ["Claims vs that requirement", ""],
  interval_half_width: ["Interval half-width", ""],
  relative_precision: ["Precision of the A/E", ""],
  share_off_table: ["Exposure priced off-table", "priced by clamping, not from the tables"],
  share_unmatched: ["Claims unmatched", ""],
  terminations: ["Terminations", ""],
  expected_terminations: ["Expected terminations", ""],
  disabled_claim_years: ["Disabled claim-years", "NOT comparable with policy-years"],
  observed_rate: ["Observed rate", ""],
  assumption_rate: ["Assumed rate", ""],
  exposure_unit: ["Exposure unit", ""],
  significant: ["Significant", ""],
  duplicates: ["Also reported by", ""],
  versus_book_chi_squared: ["\u03C7\xB2 vs rest of the line", ""],
  versus_book_p_value: ["p vs rest of the line", ""]
};
var _PERCENT_HINTS = ["share", "precision", "lapse_share", "lapse_rate", "share_of"];
var _P_KEYS = ["p_value", "mann_kendall_p", "p_vs_parity", "p_vs_rest_of_book", "worst_year_p"];
var _prettify = (k) => k.replace(/_/g, " ").trim().replace(/^./, (c) => c.toUpperCase());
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
    return `${shown}  (${number < alpha ? "under \u03B1" : "above \u03B1"} = ${g4g(alpha)})`;
  }
  if (key === "interval_excludes_parity" || key.endsWith("_ci")) return number.toFixed(3);
  if (_PERCENT_HINTS.some((h) => key.includes(h))) return `${(number * 100).toFixed(1)}%`;
  if (key.startsWith("ae") || key.endsWith("_ae") || key === "ratio_shift" || key === "deviation_from_book") return number.toFixed(3);
  if (["credibility_z", "gini_of_excess", "chi2_per_dof", "cohens_w", "detectable_w"].includes(key)) return number.toFixed(3);
  if (Math.abs(number) >= 1e3) return Math.round(number).toLocaleString("en-AU");
  if (Number.isInteger(number)) return number.toLocaleString("en-AU");
  return String(Number(number.toPrecision(4)));
}
function formatStatistics(f, alpha, confidence) {
  const stats = f.statistics || {};
  const useAlpha = Number(stats.alpha || stats.alpha_used || alpha);
  const keys = _PRIORITY.filter((k) => k in stats).concat(Object.keys(stats).filter((k) => !_PRIORITY.includes(k)).sort());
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
  if (f.kind === "descriptive") return "Descriptive \u2014 measured, not tested. Nothing here is significant or not.";
  if (f.kind === "caveat") return "Caveat about the evidence \u2014 it weakens other findings rather than describing experience.";
  if (f.kind === "test") return `Tested against \u03B1 = ${g4g(alpha)} \u2014 p-value below \u03B1 means the data rejects the assumption.`;
  return "";
}
function FindingDetail({ f, report: report2, store: store2 }) {
  const meta = [_LABELS_SEV[sevOf(f)] || sevOf(f), `\`${f.detector}\``, KIND_LABEL[f.kind] || f.kind];
  if (oneLine(f.size)) meta.push(oneLine(f.size));
  if (f.tests_run > 1) meta.push(`${f.tests_run} tests behind this`);
  const claim = kindLine(f, report2.banner.alpha);
  const numbers = formatStatistics(f, report2.banner.alpha, report2.banner.confidence_level);
  const frames2 = store2?.frames || {};
  const dup = (f.statistics || {}).duplicates;
  return /* @__PURE__ */ React3.createElement("details", { className: "eid-exp" }, /* @__PURE__ */ React3.createElement("summary", null, `Details \u2014 ${_INSIGHT[f.detector] || f.detector}`), /* @__PURE__ */ React3.createElement("div", { className: "exp-body" }, /* @__PURE__ */ React3.createElement(MD, { text: `**What was found** \u2014 ${f.headline}` }), /* @__PURE__ */ React3.createElement(Note, null, meta.join(" \xB7 ")), f.what_it_tests ? /* @__PURE__ */ React3.createElement(Note, null, "Asking: " + f.what_it_tests) : null, claim ? /* @__PURE__ */ React3.createElement(Note, null, claim) : null, /* @__PURE__ */ React3.createElement(MD, { text: `**The numbers** \xB7 ${pct0(report2.banner.confidence_level)} interval` }), /* @__PURE__ */ React3.createElement("ul", { className: "eid-audit" }, numbers.map(([label, text, hint], i) => /* @__PURE__ */ React3.createElement("li", { key: i }, /* @__PURE__ */ React3.createElement("b", null, label), " \u2014 ", text, hint ? /* @__PURE__ */ React3.createElement("i", null, " (", hint, ")") : null))), !(f.detail && f.detail.rows && f.detail.rows.length) ? /* @__PURE__ */ React3.createElement(Note, null, "This finding has no per-row evidence behind it \u2014 it is a single calculated figure. The method below names what it did use.") : null, f.detail && f.detail.rows && f.detail.rows.length ? /* @__PURE__ */ React3.createElement(Expander, { title: `Evidence rows (${fmtInt2(f.detail.rows.length)})` }, /* @__PURE__ */ React3.createElement(DetailTable, { detail: f.detail })) : null, f.method ? /* @__PURE__ */ React3.createElement(MD, { text: `**How it was calculated** \u2014 ${f.method}` }) : null, f.evidence && f.evidence.length ? /* @__PURE__ */ React3.createElement(MD, { text: "**Source frames** \u2014 " + f.evidence.map((e) => `\`${e}\``).join(", ") }) : null, f.evidence && f.evidence.length ? f.evidence.map((reference) => {
    const [key, , cell] = String(reference).split(":");
    const frame = frames2[key];
    if (!Array.isArray(frame) || !frame.length) return null;
    const excerpt = cell && frame[0].Benefit != null ? frame.filter((r) => String(r.Benefit) === cell).slice(0, 8) : frame.slice(0, 8);
    if (!excerpt.length) return null;
    const cols = Object.keys(excerpt[0]).map((k) => ({ key: k, label: k, num: false }));
    return /* @__PURE__ */ React3.createElement("div", { key: reference }, /* @__PURE__ */ React3.createElement(Note, null, `\`${reference}\` \u2014 ${fmtInt2(frame.length)} rows, first ${excerpt.length}:`), /* @__PURE__ */ React3.createElement(DataTable, { rows: excerpt, cols }));
  }) : null, dup ? /* @__PURE__ */ React3.createElement(Note, null, `Same fact as \`${dup}\` \u2014 restated on this line's own basis.`) : null, /* @__PURE__ */ React3.createElement(MD, { text: "**Raw values**" }), /* @__PURE__ */ React3.createElement("pre", { className: "eid-pre" }, JSON.stringify(f.statistics, null, 2))));
}
function SensitivityNote({ f }) {
  const flips = (f.statistics || {}).sensitive_years;
  if (!flips || !flips.length) return null;
  const worst = (f.statistics || {}).worst_year;
  const extra = worst != null && !flips.includes(worst) ? ` The largest move comes from deleting ${worst}.` : "";
  return /* @__PURE__ */ React3.createElement(Warn, null, `Deleting ${flips.join(", ")} changes this verdict.${extra} The verdict does not rest on one year \u2014 but it is one year away from resting on it.`);
}
function FindingLine({ f, store: store2 }) {
  return /* @__PURE__ */ React3.createElement("div", { style: { borderLeft: `4px solid ${_RULE_COLOUR[sevOf(f)] || "#b0b7bd"}`, paddingLeft: ".7rem", margin: ".6rem 0 .2rem 0", fontSize: "1.02rem" } }, /* @__PURE__ */ React3.createElement(MD, { text: _plain(f, store2) }));
}
function FindingComment({ f, report: report2, store: store2 }) {
  const warning = crossCheckWarning(f);
  const { dataSha, fingerprint } = dataIdentity(store2.bundle);
  const advice = adviceForFinding(f.id, dataSha);
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement(FindingLine, { f, store: store2 }), warning ? /* @__PURE__ */ React3.createElement(Warn, null, warning) : null, /* @__PURE__ */ React3.createElement(SensitivityNote, { f }), /* @__PURE__ */ React3.createElement(FindingDetail, { f, report: report2, store: store2 }), /* @__PURE__ */ React3.createElement(
    KnowledgeToggle,
    {
      kind: STAT,
      refId: f.id,
      dataSha,
      fingerprint,
      scope: String(store2.measure || ""),
      factor: String(store2.factor || ""),
      subject: String(f.subject || f.measure || ""),
      headline: f.headline || ""
    }
  ), advice.length ? /* @__PURE__ */ React3.createElement(Note, null, "\u{1F916} A model recommendation for this same insight is already in the report knowledge base \u2014 it will appear as labelled commentary beside these numbers, not as a second finding.") : null);
}
function FindingOne({ f, report: report2, store: store2 }) {
  const colour = _RULE_COLOUR[sevOf(f)] || "#b0b7bd";
  return /* @__PURE__ */ React3.createElement("div", { className: "eid-finding" }, /* @__PURE__ */ React3.createElement(FindingLine, { f, store: store2 }), f.detail && f.detail.plot && Object.keys(f.detail.plot).length ? /* @__PURE__ */ React3.createElement(DetailChart, { detail: f.detail, color: colour }) : f.detail && f.detail.rows && f.detail.rows.length ? /* @__PURE__ */ React3.createElement(DetailTable, { detail: f.detail }) : null, /* @__PURE__ */ React3.createElement(FindingComment, { f, report: report2, store: store2 }));
}
function FindingShared({ findings, report: report2, store: store2 }) {
  const colour = _RULE_COLOUR[sevOf(findings[0])] || "#b0b7bd";
  const first = findings[0];
  return /* @__PURE__ */ React3.createElement("div", { className: "eid-finding" }, findings.map((f) => /* @__PURE__ */ React3.createElement(FindingComment, { key: f.id, f, report: report2, store: store2 })), /* @__PURE__ */ React3.createElement(Note, null, `The ${findings.length} results above share this one figure.`), first.detail && first.detail.plot && Object.keys(first.detail.plot).length ? /* @__PURE__ */ React3.createElement(DetailChart, { detail: first.detail, color: colour }) : first.detail && first.detail.rows && first.detail.rows.length ? /* @__PURE__ */ React3.createElement(DetailTable, { detail: first.detail }) : null);
}
function FindingCard({ card, report: report2, store: store2 }) {
  const found = card.findings.filter((f) => f.found !== false);
  const quiet = card.findings.filter((f) => f.found === false);
  const tests = card.findings.reduce((a, f) => a + Math.max(1, f.tests_run || 1), 0);
  return /* @__PURE__ */ React3.createElement("div", { className: "eid-box" }, /* @__PURE__ */ React3.createElement("h4", { style: { margin: ".2rem 0" } }, `${card.topic} \u2014 ${card.measure}`), /* @__PURE__ */ React3.createElement(Note, null, `${found.length} supporting result${found.length !== 1 ? "s" : ""} \xB7 ${tests} test${tests !== 1 ? "s" : ""} run to get here`), _graphBlocks(found).map((block, i) => block.length === 1 ? /* @__PURE__ */ React3.createElement(FindingOne, { key: i, f: block[0], report: report2, store: store2 }) : /* @__PURE__ */ React3.createElement(FindingShared, { key: i, findings: block, report: report2, store: store2 })), quiet.length ? /* @__PURE__ */ React3.createElement(Note, null, `Nothing to report on this line \u2014 ${quiet.map((f) => _INSIGHT[f.detector] || f.detector.replace("_", " ")).join(", ")} came back inside noise.`) : null);
}
function CleanTests({ quiet, store: store2 }) {
  if (!quiet.length) return null;
  const rows = quiet.map((f) => {
    const [line, cut] = _lineAndCut(f);
    return { Line: line, Cut: cut, Question: _INSIGHT[f.detector] || f.detector.replace("_", " "), Period: _period(f, store2) || "\u2014", Tests: Math.max(1, f.tests_run || 1) };
  });
  return /* @__PURE__ */ React3.createElement(Expander, { title: `Tests that came back clean (${quiet.length})` }, /* @__PURE__ */ React3.createElement(Note, null, "These ran properly and found nothing beyond noise. They are listed so that an empty page above is not mistaken for an untested one."), /* @__PURE__ */ React3.createElement(DataTable, { rows, cols: [
    { key: "Line", label: "Line", num: false },
    { key: "Cut", label: "Cut", num: false },
    { key: "Question", label: "Question", num: false },
    { key: "Period", label: "Period", num: false },
    { key: "Tests", label: "Tests" }
  ] }));
}
function FindingsTab({ report: report2, store: store2, scope }) {
  const inScope = scope === "material" ? [MATERIAL2] : [WATCH2, INFO2];
  const counts = report2.banner.counts || { material: 0, watch: 0, info: 0 };
  const rank = useMemo(() => rankFindings(report2), [report2]);
  const visible = report2.findings.slice().filter((f) => inScope.includes(sevOf(f))).sort((a, b) => (rank.get(b.id) || 0) - (rank.get(a.id) || 0));
  const cards = _cards(visible, rank);
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, scope === "material" ? /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement("div", { className: "eid-metrics" }, /* @__PURE__ */ React3.createElement("div", { className: "eid-metric", title: "Separate results for this view. Not the same as separate facts: one deterioration can be found by five different tests." }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Findings"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, report2.findings.length)), /* @__PURE__ */ React3.createElement("div", { className: "eid-metric", title: `Tested findings with p below \u03B1/10 = ${g4g(report2.banner.alpha / 10)}, or a size band this much above ordinary for descriptive ones. Read alongside Size.` }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Material"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, counts.material)), /* @__PURE__ */ React3.createElement("div", { className: "eid-metric", title: `Tested findings with p below \u03B1 = ${g4g(report2.banner.alpha)}, or a mid-sized descriptive result, or a finding whose two checks disagreed.` }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Watch"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, counts.watch)), /* @__PURE__ */ React3.createElement("div", { className: "eid-metric", title: "Measured, or an explicit 'no signal'. Silence here is not the same as absence \u2014 these are the tests that ran and came back clean." }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Context"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, counts.info)), /* @__PURE__ */ React3.createElement("div", { className: "eid-metric", title: "The biggest finding in claim terms. Severity says how sure the screen is; this says how much it moves." }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Size of largest"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, _biggest(report2)))), /* @__PURE__ */ React3.createElement(Note, null, `${counts.material} material \xB7 ${counts.watch} watch \xB7 ${counts.info} context from ${report2.banner.detectors_run.length} detectors \xB7 **${fmtInt2(report2.testsRun)} tests at \u03B1 = ${g4g(report2.banner.alpha)}** (a book that matched its assumption exactly would still produce about ${g4g(report2.banner.expected_by_chance)} of these by chance).`)) : /* @__PURE__ */ React3.createElement(Note, null, `**${(counts.watch || 0) + (counts.info || 0)}** results the screen did not judge material \u2014 ${counts.watch} watch, ${counts.info} context \u2014 of ${report2.findings.length} in the run. The **${counts.material}** material ones are on the **Calculated findings** tab. Each row below is one line and its chart \u2014 results drawn from the same figure are listed together, one after another, above the single figure they share \u2014 and opening a row gives the figures, the method and the rows.`), /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), !visible.length ? /* @__PURE__ */ React3.createElement(Info, null, scope !== "material" ? "Nothing here the screen judged watch or context." : "No finding on this view reached the material threshold. The other results are on the **Other results** tab.") : /* @__PURE__ */ React3.createElement(React3.Fragment, null, scope === "material" ? /* @__PURE__ */ React3.createElement(Note, null, visible.length < report2.findings.length ? `**${visible.length} material**, worst and biggest first. The other ${report2.findings.length - visible.length} are on the **Other results** tab.` : `All ${report2.findings.length} findings, worst and biggest first.`) : null, cards.map((c, i) => /* @__PURE__ */ React3.createElement(FindingCard, { key: i, card: c, report: report2, store: store2 })), scope !== "material" ? /* @__PURE__ */ React3.createElement(CleanTests, { quiet: visible.filter((f) => f.found === false), store: store2 }) : null));
}
function DetectorsTab({ report: report2, store: store2 }) {
  const per = {};
  for (const f of report2.findings) {
    const b = per[f.detector] || (per[f.detector] = { total: 0, material: 0, watch: 0, kinds: /* @__PURE__ */ new Set(), tests: 0 });
    b.total += 1;
    b.tests += Math.max(1, f.tests_run || 1);
    b.kinds.add(KIND_LABEL[f.kind] || f.kind);
    if (sevOf(f) === MATERIAL2) b.material += 1;
    else if (sevOf(f) === WATCH2) b.watch += 1;
  }
  const ids = [.../* @__PURE__ */ new Set([...Object.keys(per), ...report2.detectorRun, ...Object.keys(report2.detectorErrors)])].sort();
  const detRows = ids.map((id) => {
    const c = per[id] || { total: 0, material: 0, watch: 0, kinds: /* @__PURE__ */ new Set(), tests: 0 };
    return {
      Detector: id,
      Status: id in report2.detectorErrors ? "failed" : "ok",
      "Time (ms)": report2.detectorMs[id] ?? 0,
      Findings: c.total,
      "Tests run": c.tests,
      Material: c.material,
      Watch: c.watch,
      "Kind of claim": [...c.kinds].sort().join(", ") || "\u2014",
      Error: report2.detectorErrors[id] || ""
    };
  });
  const disp = report2.dispersion || {};
  const dispRows = Object.keys(disp).sort((a, b) => Number(disp[b].phi || 1) - Number(disp[a].phi || 1)).map((name) => {
    const m = disp[name];
    const phi = Number(m.phi || 1), low = (m.phiInterval || [1, 1])[0], high = (m.phiInterval || [1, 1])[1];
    const credible = !!m.credible;
    return {
      Line: name,
      "Shape allowed for": m.shapeModel || "\u2014",
      Years: m.years || 0,
      Claims: fmtInt2(m.claims || 0),
      "\u03C6 (dispersion)": Number(phi).toFixed(2),
      "90% interval": credible ? `${Number(low).toFixed(1)}\u2013${Number(high).toFixed(1)}` : "\u2014",
      "Intervals widened \xD7": Math.sqrt(Math.max(1, phi)).toFixed(2),
      "What the screen did": (phi > 1 + 1e-12 ? "deviances divided by \u03C6" : "plain Poisson test") + (credible ? "" : ` (${m.note})`)
    };
  });
  const cal = report2.calibration || {};
  const calRows = Object.keys(cal).sort().map((key) => {
    const e = cal[key];
    if (!e.calibrated) {
      return { Line: e.line, Test: e.test, Statistic: e.statistic, "On this line": "\u2014", "Null 5%": "\u2014", "Null 0.5%": "\u2014", "Verdict earned": "not calibrated" };
    }
    const observed = Number(e.observed || 0), watch = Number(e.watch_floor_5pct || 0), material = Number(e.material_floor_1e3 || 0);
    return {
      Line: e.line,
      Test: e.test,
      Statistic: e.statistic,
      "On this line": observed.toFixed(2),
      "Null 5%": watch.toFixed(2),
      "Null 0.5%": material.toFixed(2),
      "Verdict earned": observed > material ? "material" : observed > watch ? "watch" : "nothing"
    };
  });
  const withheld = report2.findings.filter((f) => (f.statistics || {}).materiality_withheld).map((f) => ({
    Line: f.measure,
    Detector: f.detector,
    Size: Number(f.statistics.materiality_effect || 0).toFixed(3),
    "In claims": f.statistics.materiality_excess_claims != null ? fmtInt2(f.statistics.materiality_excess_claims) : "\u2014",
    "Of its line": f.statistics.materiality_coverage_share != null ? `${(f.statistics.materiality_coverage_share * 100).toFixed(1)}%` : "\u2014",
    "Bar it missed": f.statistics.materiality_withheld
  }));
  const own = report2.ownership || {};
  const folded = own.folded || own.folds || [];
  const disagreements = own.disagreements || [];
  const fp = store2.bundle?.meta?.fingerprint || "bundle";
  const flatRows = report2.findings.map((f) => ({
    detector: f.detector,
    kind: f.kind,
    severity: sevOf(f),
    subject: f.subject,
    size: oneLine(f.size),
    headline: f.headline
  }));
  const downloadJson = () => {
    try {
      const blob = new Blob([JSON.stringify({ scope: report2.banner.scope, banner: report2.banner, findings: report2.findings, dispersion: report2.dispersion, calibration: report2.calibration }, null, 1)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `statistical_screen_${fp}_${String(report2.reportKey).slice(0, 10)}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5e3);
    } catch {
    }
  };
  const autoCols = (rows) => Object.keys(rows[0] || {}).map((k) => ({ key: k, label: k, num: false }));
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement("h3", null, "Detectors run"), detRows.length ? /* @__PURE__ */ React3.createElement(DataTable, { rows: detRows, cols: autoCols(detRows) }) : null, /* @__PURE__ */ React3.createElement("div", { className: "eid-metrics" }, /* @__PURE__ */ React3.createElement("div", { className: "eid-metric" }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Total time (ms)"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, Math.round(report2.banner.duration_ms || 0))), /* @__PURE__ */ React3.createElement("div", { className: "eid-metric" }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Detectors ok"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, report2.banner.detectors_run.length)), /* @__PURE__ */ React3.createElement("div", { className: "eid-metric" }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Detectors failed"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, Object.keys(report2.detectorErrors).length)), /* @__PURE__ */ React3.createElement("div", { className: "eid-metric" }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Findings"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, report2.findings.length)), /* @__PURE__ */ React3.createElement("div", { className: "eid-metric" }, /* @__PURE__ */ React3.createElement("div", { className: "lbl" }, "Tests run"), /* @__PURE__ */ React3.createElement("div", { className: "val" }, fmtInt2(report2.testsRun)))), /* @__PURE__ */ React3.createElement(Note, null, `Calculated at ${report2.banner.created} for measure \`${report2.banner.scope}\` / factor \`${report2.banner.factor}\`, bundle \`${fp}\`, at \u03B1 = ${g4g(report2.banner.alpha)} (${pct0(report2.banner.confidence_level)} confidence). Cache key \`${report2.reportKey}\`.`), /* @__PURE__ */ React3.createElement(Note, null, `A book that matched its assumption exactly would still produce roughly ${g4g(report2.banner.expected_by_chance)} findings at this \u03B1, because ${fmtInt2(report2.testsRun)} tests were run. Compare a count of findings with that number before calling it a signal.`), dispRows.length ? /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), /* @__PURE__ */ React3.createElement("h3", null, "How noisy each line actually is"), dispRows.length ? /* @__PURE__ */ React3.createElement(DataTable, { rows: dispRows, cols: autoCols(dispRows) }) : null, /* @__PURE__ */ React3.createElement(Note, null, report2.dispersionNote), /* @__PURE__ */ React3.createElement(Note, null, "\u03C6 is the scatter a line's own A/E path carries beyond counting error, measured from the line itself: the residuals left after the best of a constant, a trend, a step or two steps has been taken out of log A/E, with steps required to earn their deviance so that ordinary volatility is not fitted as structure. Every deviance test on a line is divided by its \u03C6 before becoming a p-value, and its intervals widened by \u221A\u03C6, so a year of bad luck on a volatile line is not read as a discovery. \u03C6 is floored at 1: this can silence a finding, never create one. Where a line has too few priced years to measure, it is said so rather than guessed.")) : null, calRows.length ? /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), /* @__PURE__ */ React3.createElement("h3", null, "What nothing reaches, line by line"), calRows.length ? /* @__PURE__ */ React3.createElement(DataTable, { rows: calRows, cols: autoCols(calRows) }) : null, /* @__PURE__ */ React3.createElement(Note, null, report2.calibrationNote), /* @__PURE__ */ React3.createElement(Note, null, "Read a row as: draw that column's statistic on a thousand versions of this line with nothing happening in them, and the 5% column is the largest one turn in twenty produced. A statistic must clear those numbers to be called a finding, which is why a break found by searching \u2014 the largest of many candidates \u2014 has a higher bar than a split fixed in advance, and a thin line has a higher bar than a thick one. Where the line has too few years to describe its own noise the floor is refused and the detector falls back to the analytic test, saying so on the card.")) : null, /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), /* @__PURE__ */ React3.createElement("h3", null, "Detected, not claimed"), withheld.length ? /* @__PURE__ */ React3.createElement(DataTable, { rows: withheld, cols: autoCols(withheld) }) : /* @__PURE__ */ React3.createElement(Note, null, "Nothing was withheld: every claim cleared the size and pocket bars."), /* @__PURE__ */ React3.createElement(Note, null, `The bars, stated in each claim's own units: a movement must be at least changepoint 0.05, hypothesis 0.03, level 0.02, period_shift 0.05, recovery 0.10, shape 0.05, trend 0.06, and worth at least 10 claims. A cell-level claim must be a pocket someone could re-rate: at least 25 claims and 5% of its line. A "watch" must beat what its own line's tests reach by chance. Volatility is exempt from all three: it describes how a line moves rather than that it moved, and is held to its dispersion interval instead.`), folded.length || disagreements.length ? /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), /* @__PURE__ */ React3.createElement("h3", null, "One claim per line"), folded.length ? /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement(
    DataTable,
    {
      rows: folded.map((e) => ({ Line: e.line, Probe: e.detector, Shape: e.shape, "Became evidence for": e.into, Why: e.reason })),
      cols: [{ key: "Line", label: "Line", num: false }, { key: "Probe", label: "Probe", num: false }, { key: "Shape", label: "Shape", num: false }, { key: "Became evidence for", label: "Became evidence for", num: false }, { key: "Why", label: "Why", num: false }]
    }
  ), /* @__PURE__ */ React3.createElement(Note, null, "Folded means demoted, not deleted: each of these keeps its statistics and its evidence card, and the claim that absorbed them lists them. The shape contest owns a line's shape because it is the only probe that fits shapes against each other; a searched break owns a step over a split fixed at the midpoint.")) : null, disagreements.length ? /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement(Warn, null, "Two readings, neither dropped:"), disagreements.map((line, i) => /* @__PURE__ */ React3.createElement(Note, { key: i }, `\u2022 ${line}`)), /* @__PURE__ */ React3.createElement(Note, null, "Where a probe reads a different shape family from the card, both stay claimed: the contest is wrong sometimes, and the contradicting probe is then the only claim that matches what was planted. A contradiction the reader can see beats a tidy screen.")) : null) : null, /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), /* @__PURE__ */ React3.createElement("h3", null, "Raw statistics as calculated"), flatRows.length ? /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement("div", { style: { overflowX: "auto", maxHeight: "420px", overflowY: "auto" } }, /* @__PURE__ */ React3.createElement(DataTable, { rows: flatRows, cols: autoCols(flatRows) })), /* @__PURE__ */ React3.createElement(Note, null, "`stat_p_value` mixes different tests \u2014 a Poisson deviance p, a Mann\u2013Kendall p and a half-window p are not the same quantity even when they share a column name. Read it with the `detector` column, or open the finding on the first tab for the named version."), /* @__PURE__ */ React3.createElement("button", { className: "eid-btn", onClick: downloadJson }, "Download findings as JSON"), /* @__PURE__ */ React3.createElement(Note, null, "The export carries each finding's own evidence rows, so the file is reviewable without the dashboard. The figures a model is allowed to quote are the headline and the named statistics only \u2014 evidence rows are shown to people, not quoted by models, which is what keeps the invention check strict.")) : /* @__PURE__ */ React3.createElement(Info, null, "Nothing calculated yet."));
}
function SlideStats({ store: store2, state, set, runStats, clearStats, initialTab = 0 }) {
  const [tab, setTab] = useState(initialTab);
  const report2 = store2.stats;
  const banner = report2?.banner || {};
  const counts = banner.counts || {};
  const errors = report2 ? Object.entries(report2.detectorErrors || {}) : [];
  return /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement("h2", { className: "slide-h" }, "Statistical Screen"), /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), /* @__PURE__ */ React3.createElement(MD, { text: _WHAT[tab] + " No AI is involved \u2014 every number is calculated deterministically from the bundle." }), /* @__PURE__ */ React3.createElement(Expander, { title: `The ${MODELS.length} statistical models behind this screen` }, /* @__PURE__ */ React3.createElement(Note, null, "The inference each one actually runs, and what it is for. All run deterministically over the current view when statistics are calculated."), /* @__PURE__ */ React3.createElement("ul", { className: "eid-audit" }, MODELS.map(([id, label, ask, how]) => /* @__PURE__ */ React3.createElement("li", { key: id }, /* @__PURE__ */ React3.createElement("b", null, label || id), " \u2014 ", how, /* @__PURE__ */ React3.createElement("br", null), "What it's for: " + ask)))), /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), /* @__PURE__ */ React3.createElement("div", { style: { display: "flex", gap: ".8rem", alignItems: "center", flexWrap: "wrap", margin: ".4rem 0" } }, /* @__PURE__ */ React3.createElement(
    "button",
    {
      className: "eid-btn",
      disabled: store2.statsBusy || !store2.frames,
      onClick: () => runStats && runStats()
    },
    "Calculate statistics"
  ), report2 && clearStats ? /* @__PURE__ */ React3.createElement(
    "button",
    {
      className: "eid-btn",
      title: "Discard the cached report \u2014 a refresh will then start clean.",
      disabled: store2.statsBusy,
      onClick: () => clearStats()
    },
    "Clear cached result"
  ) : null, /* @__PURE__ */ React3.createElement("label", { title: "Off by default so a manual result is not replaced mid-investigation.", style: { cursor: "pointer" } }, /* @__PURE__ */ React3.createElement(
    "input",
    {
      type: "checkbox",
      checked: !!state.recalcAuto,
      onChange: (e) => set({ recalcAuto: e.target.checked })
    }
  ), " Recalculate when view changes")), store2.statsError ? /* @__PURE__ */ React3.createElement(Warn, null, `The statistical screen failed: ${store2.statsError}`) : null, store2.statsBusy ? /* @__PURE__ */ React3.createElement("div", { className: "eid-status" }, /* @__PURE__ */ React3.createElement("span", { className: "eid-spin" }), " Running the statistical screen\u2026") : null, !report2 && !store2.statsBusy && !store2.statsError ? /* @__PURE__ */ React3.createElement(Info, null, "Nothing calculated yet. Press **Calculate statistics** to run the deterministic tests against this view.") : null, report2 ? /* @__PURE__ */ React3.createElement(React3.Fragment, null, /* @__PURE__ */ React3.createElement(Info, null, `\u2705 ${report2.findings.length} findings (\u25A0 ${counts.material} \xB7 \u25B2 ${counts.watch} \xB7 \u24D8 ${counts.info}) from ${banner.detectors_run.length} detectors \xB7 ${fmtInt2(report2.testsRun)} tests at \u03B1=${g4g(banner.alpha)} \xB7 ${Math.round(banner.duration_ms || 0)} ms at ${banner.created} \xB7 key \`${String(report2.reportKey).slice(0, 10)}\``), store2.statsRestoredAt ? /* @__PURE__ */ React3.createElement(Note, null, "This report was restored from an earlier run (", new Date(store2.statsRestoredAt).toLocaleString(), "), kept because the view and configuration are unchanged \u2014 press ", /* @__PURE__ */ React3.createElement("b", null, "Calculate statistics"), " to run it again.") : null, errors.length ? /* @__PURE__ */ React3.createElement(Warn, null, "Detector(s) failed and reported no findings: " + errors.map(([k, v]) => `\`${k}\` \u2014 ${v}`).join("; ")) : null, /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), /* @__PURE__ */ React3.createElement(SegTabs, { options: TABS, index: tab, set: setTab }), /* @__PURE__ */ React3.createElement("hr", { className: "hair" }), tab === 2 ? /* @__PURE__ */ React3.createElement(DetectorsTab, { report: report2, store: store2 }) : tab === 1 ? /* @__PURE__ */ React3.createElement(FindingsTab, { report: report2, store: store2, scope: "other" }) : /* @__PURE__ */ React3.createElement(FindingsTab, { report: report2, store: store2, scope: "material" })) : null);
}
var SlideStats_default = SlideStats;

// test/uismoke-entry.mjs
var raw = JSON.parse(readFileSync(new URL("../sample/bundle.json", import.meta.url), "utf8"));
var bundle = { meta: raw.meta, actuarial: raw.actuarial, exposure: tableFromColumnar(raw.exposure), claims: Object.fromEntries(Object.entries(raw.claims).map(([b, t]) => [b, tableFromColumnar(t)])) };
var cfg = { confidence_level: 0.95, full_credibility_threshold: 1082.41, scale_factor: 1e3, min_cohort_size: 30, numerator_basis: "incurred", study_start: 20150101, study_end: 20241231 };
var frames = buildAll(bundle, cfg);
var report = runStatEngine(frames, cfg, "All");
var store = { bundle, cfg, frames, stats: report, statsKey: "k", statsBusy: false, statsError: "" };
var html = renderToString(React4.createElement(SlideStats, { store, state: { recalcAuto: false }, set() {
}, bundle, runStats() {
} }));
for (const tab of [1, 2]) {
  const h = renderToString(React4.createElement(SlideStats, { store, state: {}, set() {
  }, bundle, runStats() {
  }, initialTab: tab }));
  if (h.length < 5e3) throw new Error("tab " + tab + " too short");
}
for (const scope of ["Death", "CI", "TPD", "IP", "IP Termination"]) {
  const rep = runStatEngine(frames, cfg, scope);
  for (const tab of [0, 1, 2]) renderToString(React4.createElement(SlideStats, { store: { ...store, stats: rep }, state: {}, set() {
  }, bundle, runStats() {
  }, initialTab: tab }));
}
if (typeof SlideStats_default !== "function") throw new Error("default export missing");
var pack = formatFindingsPack(report, "material+watch");
if (!pack.includes("[MATERIAL]")) throw new Error("pack empty");
var html2 = renderToString(React4.createElement(SlideStats, { store: { ...store, stats: null }, state: {}, set() {
}, bundle, runStats() {
} }));
if (!html2.includes("Nothing calculated yet")) throw new Error("empty state missing");
console.log("RENDER OK", html.length, "chars;", pack.split("\n").length, "pack lines");
