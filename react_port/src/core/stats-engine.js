// stats-engine.js — JavaScript port of pipeline/insights/stats/_engine.py and its
// modules (calibration, dispersion, shapes, cellshape, pockets, materiality,
// ownership, _stats) plus the eleven detectors.
//
// Deterministic: same frames + cfg + scope → same findings, every run.
//
// PRNG note (documented deviation): the Python engine draws its nulls from NumPy's
// PCG64 (default_rng(seed)); a bit-exact PCG64 is not reimplemented here, so every
// simulated quantity (null floors, calibrated p-values, shape margins, cell floors,
// bias-corrected φ) comes from a different — but deterministic and seeded-from-the-
// same-constants — stream (sfc32). Statistically these are the same experiments
// (same draws, same seeds as documentation, same estimator), so numerics land within
// Monte-Carlo noise; the parity harness compares them at documented tolerances and
// requires severity and counts to match exactly.
//
// Entry points:
//   runStatEngine(frames, cfg, scope) → {findings, banner, testsRun, familyAlpha,
//                                        detectorsRun, reportKey, dispersion,
//                                        calibration, materiality, ownership,
//                                        forPrompt(scope)}
//   formatFindingsPack(report, scope) → text block (SPEC §F.6 for_prompt mirror)
import { normCdf, normPpf, chi2sf, chi2cdf, lgamma } from "./stats.js";
const normSf = (x) => 1 - normCdf(x);

export const METHOD_VERSION = "2026-11-pockets-conditioned-on-line";
export const KIND_TEST = "test";
export const KIND_DESCRIPTIVE = "descriptive";
export const KIND_CAVEAT = "caveat";
export const KIND_LABEL = { test: "Tested", descriptive: "Descriptive", caveat: "Caveat" };
const INFO = "info", WATCH = "watch", MATERIAL = "material";
const SEVERITY_ORDER = { info: 0, watch: 1, material: 2 };
const MAX_EVIDENCE_ROWS = 40;
export const FACTOR_NONE = "No factor";
export const RECOVERY = "IP Termination";

// ---------------------------------------------------------------- basic helpers
export function alphaFor(confidence) { return pyRound(1.0 - confidence, 10); }
export function materialLevel(alpha) { return pyRound(alpha / 10.0, 10); }
export function familyAlpha(tests, alpha = 0.05) {
  if (tests <= 0) return null;
  return pyRound(1.0 - Math.pow(1.0 - alpha, 1.0 / tests), 6);
}
const isNum = (v) => typeof v === "number" && Number.isFinite(v);
export function num(v, d = null) { // Python `_round`: round for display; NaN/absent → null
  const x = toFloat(v);
  if (x == null) return null;
  return d == null ? x : pyRound(x, d);
}
function toFloat(value) {
  if (value == null || value === "" || typeof value === "boolean") return null;
  const x = Number(value);
  return Number.isFinite(x) ? x : null;
}
function nz(v, dflt = 0.0) { const x = toFloat(v); return x == null ? dflt : x; }

// Python round(): banker's rounding on the exact double.
export function pyRound(v, d = 0) {
  if (!isNum(v)) return v;
  const neg = v < 0; const x = Math.abs(v);
  const m = Math.pow(10, d);
  const scaled = x * m;
  const fl = Math.floor(scaled);
  const frac = scaled - fl;
  let r;
  if (frac > 0.5) r = fl + 1;
  else if (frac < 0.5) r = fl;
  else r = (fl % 2 === 0) ? fl : fl + 1; // exact tie → even
  const out = r / m;
  return neg ? -out : out;
}
// Half-even fixed-point formatting (Python's f"{v:.3f}" / f"{v:+,.0f}").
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
    else { const last = f === 0 ? ip.charCodeAt(ip.length - 1) - 48 : keep.charCodeAt(f - 1) - 48; up = last % 2 === 1; }
  }
  if (up) { // decimal increment on strings
    let d = (f === 0 ? ip : ip + keep).split("");
    let i = d.length - 1;
    while (i >= 0) {
      if (d[i] === "9") { d[i] = "0"; i--; }
      else { d[i] = String(+d[i] + 1); break; }
    }
    if (i < 0) d.unshift("1");
    const joined = d.join("");
    ip = joined.slice(0, ip.length); keep = joined.slice(ip.length);
  }
  if (f > 0) keep = keep.replace(/0+$/, "");
  let out = f > 0 && keep ? `${ip}.${keep}` : ip;
  if (neg && parseFloat(out) !== 0) out = "-" + out;
  return out;
}
function commaGroup(s) {
  let neg = false; if (s[0] === "-") { neg = true; s = s.slice(1); }
  const parts = s.split(".");
  parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return (neg ? "-" : "") + parts.join(".");
}
export function fFixed(v, f = 2) { return fixedStr(toFloat(v) ?? 0, f); }          // {v:.3f}
export function fSign(v, f = 2) { const x = toFloat(v) ?? 0; return (x < 0 ? "-" : "+") + fixedStr(Math.abs(x), f); } // {v:+.3f}
export function f0(v) { return commaGroup(fixedStr(toFloat(v) ?? 0, 0)); }          // {v:,.0f}
export function s0(v) { const x = toFloat(v) ?? 0; return (x < 0 ? "-" : "+") + commaGroup(fixedStr(Math.abs(x), 0)); } // {v:+,.0f}
export function f4c(v) { return commaGroup(fixedStr(toFloat(v) ?? 0, 4)); }
export function pct(v, f = 0) { return fixedStr((toFloat(v) ?? 0) * 100, f) + "%"; } // {v:.0%}
export function pyG(v, p = 6) { // Python %g at precision p
  const x = toFloat(v); if (x == null) return String(v);
  if (x === 0) return "0";
  const neg = x < 0; const a = Math.abs(x);
  const e = Math.floor(Math.log10(a));
  let out;
  if (e < -4 || e >= p) out = a.toExponential(Math.max(0, p - 1)).replace(/e([+-])(\d)$/,"e$10$2");
  else out = a.toFixed(Math.max(0, p - 1 - e));
  if (out.includes(".")) out = out.replace(/0+$/, "").replace(/\.$/, "");
  return (neg && parseFloat(out) !== 0 ? "-" : "") + out;
}
export function g4(v) { return pyG(v, 4); }
export function tightP(p) { // _stats.tight_p
  const x = toFloat(p); if (x == null) return null;
  if (x < 1e-6) return Number(x.toExponential(3));
  return pyRound(x, 6);
}

// ------------------------------------------------------------------- PRNG layer
// sfc32 — deterministic 32-bit stream seeded from a numeric token (documented
// replacement for np.random.default_rng(seed); see header note).
export function sfc32(seed) {
  let a = (seed >>> 0) || 0x9e3779b9, b = (seed * 0x6c078965 + 1) >>> 0;
  let c = (seed * 0x9e3779b1 + 7) >>> 0, d = (seed * 0x85ebca6b + 13) >>> 0;
  for (let i = 0; i < 8; i++) { a >>>= 0; nextUint(); } // warm up
  function nextUint() {
    a >>>= 0; b >>>= 0; c >>>= 0; d >>>= 0;
    let t = (a + b) | 0; a = b ^ (b >>> 9); b = (c + (c << 3)) | 0;
    c = (c << 21) | (c >>> 11); d = (d + 1) | 0; t = (t + d) | 0; c = (c + t) | 0;
    return t >>> 0;
  }
  let spare = null;
  const rnd = () => nextUint() / 4294967296;
  rnd.normal = () => {
    if (spare != null) { const s = spare; spare = null; return s; }
    let u1 = rnd(); if (u1 < 1e-12) u1 = 1e-12;
    const r = Math.sqrt(-2 * Math.log(u1)), th = 2 * Math.PI * rnd();
    spare = r * Math.sin(th);
    return r * Math.cos(th);
  };
  function poisson(lambda) {
    if (!(lambda > 0)) return 0;
    if (lambda <= 40) return knuth(lambda);
    const pieces = Math.ceil(lambda / 40);
    const each = lambda / pieces;
    let s = 0; for (let i = 0; i < pieces; i++) s += knuth(each);
    return s;
  }
  function knuth(lam) {
    const L = Math.exp(-lam); let k = 0, p = 1;
    do { k++; p *= rnd(); } while (p > L);
    return k - 1;
  }
  rnd.poisson = poisson; rnd.poissonN = (lam, n) => { const a = new Array(n); for (let i = 0; i < n; i++) a[i] = poisson(lam); return a; };
  return rnd;
}

// ------------------------------------------------------------------- _stats.py
export function poissonDeviance(observed, expected) {
  const o = toFloat(observed) ?? 0.0; let e = toFloat(expected) ?? 0.0;
  if (e <= 0.0) return o > 0.0 ? Infinity : 0.0;
  if (o <= 0.0) return 2.0 * e;
  return 2.0 * (o * Math.log(o / e) - (o - e));
}
function twoRateDeviance(oc, ec, or_, er_) {
  const totalE = ec + er_; if (totalE <= 0) return { chiSquared: 0, pValue: 1.0, ratio: null, adequate: false };
  const pooled = (oc + or_) / totalE;
  if (pooled <= 0) return { chiSquared: 0, pValue: 1.0, ratio: null, adequate: false };
  const dev = poissonDeviance(oc, pooled * ec) + poissonDeviance(or_, pooled * er_);
  const chi = dev / 1.0;
  return { chiSquared: chi, pValue: chi2sf(chi, 1), ratio: pooled, adequate: true };
}
export function twoRateTest(claimsCell, expectedCell, claimsRest, expectedRest, phi = 1.0) {
  const a = toFloat(claimsCell) ?? 0.0, ae = toFloat(expectedCell) ?? 0.0;
  const b = toFloat(claimsRest) ?? 0.0, be = toFloat(expectedRest) ?? 0.0;
  if (!(ae > 0) || !(be > 0)) return { chiSquared: 0.0, pValue: 1.0, ratio: null, adequate: false };
  const dev = poissonDeviance(a, (a + b) / (ae + be) * ae) + poissonDeviance(b, (a + b) / (ae + be) * be);
  const chi = dev / Math.max(1.0, phi);
  const ratio = (a / ae) / (b / be);
  return { chiSquared: chi, pValue: chi2sf(chi, 1), ratio, adequate: true };
}
export function oneSampleTest(observed, expected, phi = 1.0) {
  const o = toFloat(observed) ?? 0.0; let e = toFloat(expected) ?? 0.0;
  if (!(e > 0)) return { chiSquared: 0.0, pValue: 1.0 };
  const dev = poissonDeviance(o, e);
  const chi = dev / Math.max(1.0, toFloat(phi) || 1.0);
  return { chiSquared: dev, chi2: chi, pValue: chi2sf(chi, 1) };
}
function poissonSfInt(k, lam) { // 1 - CDF(k-1) for integer k, via deviance-free sum (bias use is internal only)
  let cdf = 0, pmf = Math.exp(-lam);
  for (let i = 0; i <= k - 1; i++) { cdf += pmf; pmf *= lam / (i + 1); }
  return 1 - cdf;
}
export function dispersionWidenedInterval(ae, lower, upper, phi) {
  const l = toFloat(lower), u = toFloat(upper), p = Math.max(1.0, toFloat(phi) || 1.0);
  if (l == null || u == null) return [l, u];
  const widen = Math.sqrt(p);
  return [ae - (ae - l) * widen, ae + (u - ae) * widen];
}
export function ciExcludesParity(lower, upper) {
  const l = toFloat(lower), u = toFloat(upper);
  if (l == null || u == null) return null;
  return !(l <= 1.0 && 1.0 <= u);
}
export function intervalAgreesWithTest(lower, upper, pValue, alpha) {
  const exc = ciExcludesParity(lower, upper);
  if (exc == null) return null;
  const sig = (toFloat(pValue) ?? 1.0) < alpha;
  return exc === sig;
}
export function mannKenall(ratios) {
  const values = [];
  for (const value of ratios) { const x = toFloat(value); if (x != null) values.push(x); }
  const n = values.length;
  if (n < 3) return null;
  let s = 0;
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
    const d = values[j] - values[i];
    if (d > 0) s += 1; else if (d < 0) s -= 1;
  }
  const counts = new Map();
  for (const v of values) counts.set(v, (counts.get(v) || 0) + 1);
  let tieSum = 0;
  for (const t of counts.values()) if (t > 1) tieSum += t * (t - 1) * (2 * t + 5);
  const varS = (n * (n - 1) * (2 * n + 5) - tieSum) / 18;
  if (!(varS > 0)) return null;
  const z = (s > 0 ? s - 1 : s < 0 ? s + 1 : 0) / Math.sqrt(varS);
  const p = 2 * normSf(Math.abs(z));
  const nPairs = (n * (n - 1)) / 2;
  return { s: Math.trunc(s), varS, z, pValue: Math.min(1.0, p), tau: s / nPairs, n };
}
function rankDataMin(a) { // scipy rankdata(method='min')
  const idx = a.map((v, i) => i).sort((x, y) => a[x] - a[y] || x - y);
  const r = new Array(a.length);
  for (let pos = 0; pos < idx.length;) {
    let j = pos;
    while (j + 1 < idx.length && a[idx[j + 1]] === a[idx[pos]]) j++;
    for (let k = pos; k <= j; k++) r[idx[k]] = pos + 1;
    pos = j + 1;
  }
  return r;
}
function nanMedian(vals) {
  const finite = vals.filter(Number.isFinite).slice().sort((a, b) => a - b);
  if (!finite.length) return NaN;
  const mid = Math.floor((finite.length - 1) / 2);
  const h = ((finite.length - 1) / 2) - mid;
  return finite[mid] + h * (finite[mid + 1] - finite[mid]);
}
export function theilsenSlope(xs, ys, confidence = 0.95) {
  const x = [], y = [];
  for (let i = 0; i < Math.min(xs.length, ys.length); i++) {
    const vx = toFloat(xs[i]), vy = toFloat(ys[i]);
    if (vx != null && vy != null) { x.push(vx); y.push(vy); }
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
    let tX = 0; { const c = new Map(); for (const v of x) c.set(v, (c.get(v) || 0) + 1); for (const t of c.values()) if (t > 1) tX += t * (t - 1) * (2 * t + 5); }
    const sigsq = (n * (n - 1) * (2 * n + 5) - tX) / 18;
    const sigma = Math.sqrt(Math.max(0, sigsq));
    const finite = slopes.filter(Number.isFinite);
    const sorted = finite.slice().sort((a, b) => a - b);
    const nt = sorted.length;
    let lo = null, hi = null;
    if (nt > 1) {
      const z = normPpf(1 - (1 - confidence) / 2.0);
      let rl = Math.trunc((nt - z * sigma) / 2.0);
      let ru = Math.trunc((nt + z * sigma) / 2.0);
      rl = Math.min(Math.max(rl, 0), nt - 1); ru = Math.min(ru, nt - 1);
      lo = sorted[rl]; hi = sorted[ru];
    }
    const span = (Math.max(...x) - Math.min(...x));
    return {
      slopePerYear: slope, intercept, slopeLower: lo, slopeUpper: hi,
      totalChange: slope * span,
      ciMethod: lo != null ? "kendall-tau" : "point", years: n,
    };
  } catch (e) { return null; }
}
export function gini(values) {
  const vals = [];
  for (const value of values) { const x = toFloat(value); if (x != null) vals.push(Math.abs(x)); }
  const n = vals.length; const total = vals.reduce((a, b) => a + b, 0.0);
  if (n === 0 || total <= 0) return 0.0;
  vals.sort((a, b) => a - b);
  let weighted = 0.0;
  vals.forEach((v, i) => { weighted += (i + 1) * v; });
  return (2.0 * weighted) / (n * total) - (n + 1) / n;
}
function giniSigned(values) {
  const vals = [];
  for (const value of values) { const x = toFloat(value); if (x != null) vals.push(x); }
  const n = vals.length; const total = vals.reduce((a, b) => a + b, 0.0);
  if (n === 0 || total === 0) return 0.0;
  vals.sort((a, b) => a - b);
  let weighted = 0.0;
  vals.forEach((v, i) => { weighted += (i + 1) * v; });
  return (2.0 * weighted) / (n * total) - (n + 1) / n;
}
export function topShare(values, k) {
  const vals = [];
  for (const value of values) { const x = toFloat(value); if (x != null) vals.push(Math.abs(x)); }
  const total = vals.reduce((a, b) => a + b, 0.0);
  if (total <= 0) return 0.0;
  vals.sort((a, b) => b - a);
  let top = 0.0;
  for (let i = 0; i < Math.min(k, vals.length); i++) top += vals[i];
  return top / total;
}
export function leaveOneOut(years, observed, expected, alpha, pOf) {
  const n = years.length;
  if (n < 4) return {};
  const baseline = pOf(observed, expected);
  const sensitive = [];
  let worstYear = null, worstDelta = 0.0, worstP = baseline;
  for (let i = 0; i < n; i++) {
    const obs = observed.filter((_, j) => j !== i);
    const exp = expected.filter((_, j) => j !== i);
    const p = pOf(obs, exp);
    if (p == null || !Number.isFinite(p)) continue;
    if ((p < alpha) !== (baseline < alpha)) sensitive.push(years[i]);
    const delta = Math.abs(p - baseline);
    if (delta > worstDelta) { worstDelta = delta; worstYear = years[i]; worstP = p; }
  }
  return { baselineP: baseline, worstYear, worstP, sensitiveYears: sensitive };
}

// ----------------------------------------------------------------- context
const COL = (rows) => (rows && rows.length ? Object.keys(rows[0]) : []);
function rowsOf(store, key) { return store[key] || []; }
function scopeRows(rows, scope, col = "Benefit") {
  if (scope === "All") return rows;
  return rows.filter((r) => String(r[col]) === scope);
}
export function summaryFor(store, scope) {
  const base = scopeRows(rowsOf(store, "ae_summary"), scope);
  if (scope === "All" || scope === RECOVERY) return base.concat(rowsOf(store, "recovery_summary"));
  return base;
}
export function byYearFor(store, scope) {
  const base = scopeRows(rowsOf(store, "ae_by_year"), scope);
  if (scope === "All" || scope === RECOVERY) return base.concat(rowsOf(store, "recovery_by_year"));
  return base;
}
export function byFactorFor(store, scope) {
  const base = scopeRows(rowsOf(store, "ae_by_factor"), scope);
  if (scope === "All" || scope === RECOVERY) return base.concat(rowsOf(store, "recovery_by_factor"));
  return base;
}
export function byFactorYearFor(store, scope) {
  const base = scopeRows(rowsOf(store, "ae_by_factor_year"), scope);
  if (scope === "All" || scope === RECOVERY) return base.concat(rowsOf(store, "recovery_by_factor_year"));
  return base;
}
function measureLines(rows) { // unique Benefit values, first-appearance order
  const seen = new Map();
  for (const r of rows) seen.set(String(r.Benefit), true);
  return [...seen.keys()];
}
export function linePath(store, measure) {
  const rows = byYearFor(store, "All").filter((r) => String(r.Benefit) === measure)
    .slice().sort((a, b) => nz(a.Year) - nz(b.Year));
  return {
    years: rows.map((r) => Math.trunc(nz(r.Year))),
    claims: rows.map((r) => nz(r.ClaimCount)),
    expected: rows.map((r) => nz(r.ExpectedClaims)),
  };
}

export function makeContext(frames, cfg, scope = "All", factor = FACTOR_NONE, fingerprint = "reactsample") {
  return {
    store: frames, cfg, scope, factor,
    fingerprint,
    confidence: cfg.confidence_level ?? 0.95,
    minCohort: cfg.min_cohort_size ?? 30,
    calibration: new Map(),
    dispersion: {},
    lines: [],
    isAll: scope === "All",
    isSplit: factor && factor !== FACTOR_NONE,
  };
}
const covers = (ctx, m) => ctx.scope === "All" || ctx.scope === m;
const phiFor = (ctx, m) => (ctx.dispersion[m] ? ctx.dispersion[m].phi : 1.0);
const dispersionFor = (ctx, m) => ctx.dispersion[m] || null;
export function exposureUnit(measure) { return measure === RECOVERY ? "disabled claim-years" : "policy-years"; }
export const asFactorNone = (v) => (v == null || v === "" || String(v) === "None" || String(v) === "nan" ? FACTOR_NONE : String(v));

// ------------------------------------------------------------------- _dispersion
const DISP_MIN_YEARS = 6, PHI_FLOOR = 1.0, PHI_CAP = 40.0, MAD_TO_SD = 1.4826,
  PHI_INTERVAL = 0.90, CONTINUITY = 0.5, STEP_FLOOR_45 = 45, STEP_FLOOR_60 = 60,
  BIAS_DRAWS = 240, BIAS_SEED = 20261021, BIAS_VOLUME = 1000.0;
function lineDispersionObject(o) {
  return {
    line: o.line, years: o.years, claims: o.claims,
    phi: pyRound(o.phi, 3), phiRaw: pyRound(o.phiRaw, 3),
    phiLower: o.phiLower, phiUpper: o.phiUpper,
    phiInterval: [pyRound(o.phiLower, 3), pyRound(o.phiUpper, 3)],
    residualScale: pyRound(o.residualScale, 5), poissonScale: pyRound(o.poissonScale, 5),
    shapeModel: o.shapeModel, detrendSlopePerYear: pyRound(o.detrendSlope, 6),
    credible: o.credible, note: o.note,
    get varianceFactor() { return this.phi; },
    describe() { return this.note; },
  };
}
export function chi2Ppf(p, dof) { // scipy chi2.ppf (from stats.js)
  return chi2PpfImpl(p, dof);
}
function chi2PpfImpl(p, dof) {
  // Wilson–Hilferty inverse, refined by bisection against chi2cdf from stats.js
  let lo = 0, hi = Math.max(50, dof * 50);
  const f = (x) => chi2cdfFast(x, dof);
  for (let i = 0; i < 80; i++) { const mid = (lo + hi) / 2; if (f(mid) < p) lo = mid; else hi = mid; }
  return (lo + hi) / 2;
}
const chi2cdfFast = (x, dof) => chi2cdf(x, dof);

function bestSegmentation(logged, weights, expected, nBreaks, poissonScale) {
  // candidates per spec: break positions with block >= continuity floor and at
  // least one year between breakpoints; levels weighted (weights = 1/counting-error var).
  const n = logged.length;
  const minBlock = Math.max(1, Math.ceil(0.5)); // CONTINUITY years floor — spec uses >=1 with continuity
  let best = null;
  const gen = (breaks) => {
    const segBounds = [0, ...breaks, n];
    let dev = 0.0; let fit = new Array(n);
    for (let s = 0; s < segBounds.length - 1; s++) {
      const a = segBounds[s], b = segBounds[s + 1];
      let wsum = 0, vsum = 0;
      for (let i = a; i < b; i++) { wsum += weights[i]; vsum += weights[i] * logged[i]; }
      const level = wsum > 0 ? vsum / wsum : 0;
      for (let i = a; i < b; i++) fit[i] = level;
      for (let i = a; i < b; i++) { const r = logged[i] - level; dev += weights[i] * r * r; }
    }
    return { fit, dev };
  };
  const tryBreaks = (breaks) => {
    if (breaks.some((b, i) => b - (i === 0 ? 0 : breaks[i - 1]) < minBlock)) return;
    if (n - breaks[breaks.length - 1] < minBlock) return;
    const { fit, dev } = gen(breaks);
    const mad = MAD_TO_SD * median(logged.map((v, i) => Math.abs(v - fit[i])));
    const scale = Math.max(mad, CONTINUITY * poissonScale);
    if (!best || scale < best.scale - 1e-12) best = { breaks: breaks.slice(), fit, scale, dev };
  };
  if (nBreaks === 1) { for (let b = minBlock; b <= n - minBlock; b++) tryBreaks([b]); }
  else if (nBreaks === 2) {
    for (let b1 = minBlock; b1 <= n - 2 * minBlock; b1++)
      for (let b2 = b1 + minBlock; b2 <= n - minBlock; b2++) tryBreaks([b1, b2]);
  }
  return best;
}
function median(arr) {
  const a = arr.slice().sort((x, y) => x - y);
  if (!a.length) return NaN;
  const m = Math.floor((a.length - 1) / 2);
  return a[m] + ((a.length - 1) / 2 - m) * (a[m + 1] - a[m]);
}
function meanArr(a) { return a.reduce((x, y) => x + y, 0) / a.length; }

const STEP_DEVIANCE_FLOOR = 45.0, SECOND_STEP_FLOOR = 60.0;
function poissonDevianceC(observed, expected) {
  let total = 0;
  for (let i = 0; i < observed.length; i++) {
    const o = Math.max(observed[i], 0.0) + CONTINUITY;
    const e = Math.max(expected[i], CONTINUITY);
    total += o * Math.log(o / e) - o + e;
  }
  return 2.0 * total;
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
  let bestLevels = null, bestGain = 0.0;
  const consider = (levels) => {
    const gain = nullDev - fittedDeviance(observed, expected, levels);
    if (gain > bestGain) { bestLevels = levels; bestGain = gain; }
  };
  if (breaks === 1) {
    for (let cut = 2; cut <= n - 2; cut++) {
      const a = median(logged.slice(0, cut)), b = median(logged.slice(cut));
      consider(logged.map((_, i) => (i < cut ? a : b)));
    }
  } else {
    for (let cut = 2; cut <= n - 4; cut++)
      for (let second = cut + 2; second <= n - 2; second++) {
        const a = median(logged.slice(0, cut)), b = median(logged.slice(cut, second)), c = median(logged.slice(second));
        consider(logged.map((_, i) => (i < cut ? a : i < second ? b : c)));
      }
  }
  return { levels: bestLevels, gain: bestGain };
}
export function rawPhi(years, logged, obs, expected, poissonScale) {
  // _raw_phi: MAD-based scale of residuals for best of constant / theilsen / step /
  // double-step; steps accepted only when their deviance gain clears their floor.
  const n = logged.length;
  const candidates = [{ name: "constant", levels: new Array(n).fill(median(logged)), slope: 0.0 }];
  const tl = theilsenSlope(years, logged);
  if (tl) candidates.push({ name: "trend", levels: years.map((yr) => tl.intercept + tl.slopePerYear * nz(yr)), slope: tl.slopePerYear });
  const one = bestSegmentationGain(logged, obs, expected, 1);
  if (one.levels && one.gain > STEP_DEVIANCE_FLOOR) candidates.push({ name: "step", levels: one.levels, slope: 0.0 });
  const two = bestSegmentationGain(logged, obs, expected, 2);
  if (two.levels && two.gain > SECOND_STEP_FLOOR) candidates.push({ name: "two steps", levels: two.levels, slope: 0.0 });
  let best = null;
  for (const c of candidates) {
    const dev = logged.map((v, i) => v - c.levels[i]);
    const devMed = median(dev);
    const mad = MAD_TO_SD * median(dev.map((v) => Math.abs(v - devMed)));
    if (best == null || mad < best.mad - 1e-15) best = { ...c, mad };
  }
  if (poissonScale <= 0 || best.mad <= 0) return { phi: 0.0, model: best.name, scale: 0.0, slope: best.slope };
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
  if (values.length < BIAS_DRAWS / 2) return 1.0;
  return 1.0 / Math.max(1e-6, median(values));
}
function phiInterval(corrected, dof) {
  if (dof <= 0 || corrected <= 0) return [1.0, 1.0];
  const tail = (1.0 - PHI_INTERVAL) / 2.0;
  const high = chi2Ppf(1.0 - tail, dof);
  const low = chi2Ppf(tail, dof);
  if (high <= 0 || low <= 0) return [1.0, 1.0];
  return [Math.max(PHI_FLOOR, (corrected * dof) / high), (corrected * dof) / low];
}
export function dispersionEstimate(line, years, obs, expected) {
  const yr = [], ob = [], ex = [];
  for (let i = 0; i < years.length; i++) {
    const y = years[i], o = toFloat(obs[i]), e = toFloat(expected[i]);
    if (y == null || o == null || e == null || !(e > 0) || o < 0) continue;
    yr.push(y); ob.push(o); ex.push(e);
  }
  const n = yr.length;
  const claims = ob.reduce((a, b) => a + b, 0);
  const poissonScale = n ? Math.sqrt(meanArr(ob.map((o) => 1 / Math.max(o, 0.5)))) : 0.0;
  if (n < DISP_MIN_YEARS) {
    return lineDispersionObject({
      line, years: n, claims, phi: PHI_FLOOR, phiRaw: PHI_FLOOR,
      phiLower: PHI_FLOOR, phiUpper: PHI_FLOOR, residualScale: 0, poissonScale,
      shapeModel: "constant", detrendSlope: 0, credible: false,
      note: `only ${n} priced years, 6 needed`,
    });
  }
  if (poissonScale <= 0) {
    return lineDispersionObject({ line, years: n, claims, phi: PHI_FLOOR, phiRaw: PHI_FLOOR, phiLower: PHI_FLOOR, phiUpper: PHI_FLOOR, residualScale: 0, poissonScale, shapeModel: "constant", detrendSlope: 0, credible: false, note: "no claims to measure scatter from" });
  }
  const logged = ob.map((o, i) => Math.log((o + 0.5) / ex[i]));
  const raw = rawPhi(yr, logged, ob, ex, poissonScale);
  const corrected = raw.phi * biasFactor(n);
  const [ivLo, ivHi] = phiInterval(corrected, Math.max(1, n - 2));
  const upper = Math.max(ivHi, ivLo, corrected);
  return lineDispersionObject({
    line, years: n, claims,
    phi: Math.min(Math.max(corrected, PHI_FLOOR), PHI_CAP),
    phiRaw: raw.phi,
    phiLower: Math.max(PHI_FLOOR, ivLo),
    phiUpper: Math.min(PHI_CAP, Math.max(upper, PHI_FLOOR)),
    residualScale: raw.scale, poissonScale,
    shapeModel: raw.model, detrendSlope: raw.slope,
    credible: true,
    note: `φ=${pyG(raw.phi, 4)} raw × ${pyG(biasFactor(n), 4)} small-sample correction = ${pyG(corrected, 4)}; ${raw.model}`,
  });
}
function f3(v) { return fixedStr(toFloat(v) ?? 0, 3); }
function f4(v) { return fixedStr(toFloat(v) ?? 0, 4); }
function f6(v) { return fixedStr(toFloat(v) ?? 0, 6); }
export function summariseDispersion(dispersions) {
  const items = Object.entries(dispersions).filter(([, d]) => d.credible);
  if (!items.length) return "counting error only (no line had enough priced years)";
  const widest = items.slice().sort((a, b) => (Math.abs(b[1].phi - 1) - Math.abs(a[1].phi - 1)) || a[0].localeCompare(b[0]))[0];
  return `widest φ=${f3(widest[1].phi)} (${widest[0]}); ` + items.map(([k, d]) => `${k}=${f3(d.phi)}`).join(", ");
}

// ------------------------------------------------------------- _calibration.py
const NULL_DRAWS = 2000, NULL_SEED = 20261028, MIN_NULL_YEARS = 6;
function byarInterval(c, e, confidence) {
  if (!(e > 0) || !(c > 0)) return [null, null];
  const tail = (1 - confidence) / 2;
  const lo = chi2Ppf(tail, 2 * c) / 2 / e;
  const hi = chi2Ppf(1 - tail, 2 * (c + 1)) / 2 / e;
  return [lo, hi];
}
function f1(v) { return fixedStr(toFloat(v) ?? 0, 1); }
function f2(v) { return fixedStr(toFloat(v) ?? 0, 2); }
function makeNullCalibration(o) {
  return {
    ...o,
    get draws() { return o.nullDraws; },
    pValue(stat) {
      if (!o.calibrated || !o.values || !o.values.length) return null;
      const v = stat == null ? o.observed : stat;
      let beaten = 0;
      for (const x of o.values) if (x >= v) beaten++;
      return (beaten + 1) / (o.values.length + 1);
    },
    short() {
      return o.calibrated
        ? `a shapeless decade reaches ${f3(o.watchFloor)} five times in a hundred and ${f3(o.materialFloor)} once in a thousand`
        : `no null could be simulated here (${o.note})`;
    },
    describe() {
      return o.calibrated
        ? `${o.line}/${o.test}: ${o.statistic} — a shapeless decade reaches ${f3(o.watchFloor)} 5% of the time and ${f3(o.materialFloor)} once in a thousand (max of ${o.nullDraws}: ${f3(o.maximum)})`
        : `${o.line}/${o.test}: not calibrated (${o.note})`;
    },
  };
}
function floorsFrom(values, alpha) {
  const sorted = values.slice().sort((a, b) => a - b);
  const draws = sorted.length;
  const tail = (t) => Math.max(1, Math.min(draws, Math.ceil(draws * t)));
  const watch = sorted[draws - tail(alpha)];
  const material = sorted[draws - tail(alpha / 10.0)];
  return [watch, material, sorted[draws - 1]];
}
function calibrate(ctx, line, test, { statistic, years, observed, expected, phi, statisticOf, level, alpha, draws = NULL_DRAWS, seed = NULL_SEED, note = "" }) {
  const yr = [], ob = [], ex = [];
  for (let i = 0; i < years.length; i++) {
    const o = toFloat(observed[i]), e = toFloat(expected[i]);
    if (o == null || e == null || !(e > 0)) continue;
    yr.push(years[i]); ob.push(o); ex.push(e);
  }
  const n = yr.length;
  if (n < MIN_NULL_YEARS) {
    return makeNullCalibration({
      line, test, statistic, watchFloor: null, materialFloor: null, maximum: null,
      observed: null, nullDraws: 0, years: n, phi, sigmaYear: 0.0, calibrated: false,
      note: `${n} usable years, 6 needed`,
    });
  }
  const sigmaSq = Math.max(phi - 1.0, 0.0) * meanArr(ob.map((o) => 1 / Math.max(o, 0.5)));
  const sigma = Math.sqrt(sigmaSq);
  const sumExp = ex.reduce((a, b) => a + b, 0);
  const fittedLevel = level === "level" ? 1.0 : Math.max(ob.reduce((a, b) => a + b, 0) / (sumExp > 0 ? sumExp : 1), 1e-9);
  const observedStat = statisticOf(ob);
  const base = ex.map((e) => Math.max(e * fittedLevel, 1e-9));
  const rng = sfc32(((seed + 7919 * n + (Math.trunc(fittedLevel * 1000) % 1000)) % 4294967296) >>> 0);
  const values = [];
  for (let d = 0; d < draws; d++) {
    const counts = sigma > 0
      ? base.map((b) => rng.poisson(b * Math.exp(rng.normal() * sigma)))
      : base.map((b) => rng.poisson(b));
    const v = statisticOf(counts);
    if (Number.isFinite(v)) values.push(v);
  }
  if (values.length < 10) {
    return makeNullCalibration({
      line, test, statistic, watchFloor: null, materialFloor: null, maximum: null,
      observed: observedStat, nullDraws: draws, years: n, phi, sigmaYear: sigma,
      calibrated: false, note: "no null could be simulated here",
    });
  }
  const [watch, material0, maximum] = floorsFrom(values, alpha);
  const material = Math.max(material0, watch);
  const tailNote = `${note ? note + "; " : ""}level ${level === "level" ? "held at parity" : "free"} under the null, σ=${f3(sigma)}/yr from φ=${f2(phi)}`;
  return makeNullCalibration({
    line, test, statistic, watchFloor: watch, materialFloor: material, maximum,
    observed: observedStat, nullDraws: draws, years: n, phi, sigmaYear: sigma,
    calibrated: true, note: tailNote, values,
  });
}
export function nullFloors(ctx, line, test, opts) {
  const key = `${line}|${test}`;
  if (!ctx.calibration.has(key)) ctx.calibration.set(key, calibrate(ctx, line, test, opts));
  return ctx.calibration.get(key);
}
export function floorsOnCard(floors) {
  return floors.calibrated
    ? { null_watch_floor: pyRound(floors.watchFloor, 3), null_material_floor: pyRound(floors.materialFloor, 3), null_maximum: pyRound(floors.maximum, 3), null_draws: floors.draws }
    : { null_watch_floor: null, null_material_floor: null, null_maximum: null, null_draws: 0 };
}
export function published(floors) { return floorsOnCard(floors); }
export function summariseCalibration(cals) {
  const items = [...cals.values()].filter((c) => c.calibrated && c.test !== "cell_shape");
  if (!items.length) return "no test was judged against a simulated null";
  const strictest = items.reduce((a, b) => (b.materialFloor > a.materialFloor ? b : a));
  return `${items.length} test/line pairs judged against ${items[0].draws}-draw nulls; strictest material floor: ${strictest.line}/${strictest.test}, which must clear ${f3(strictest.materialFloor)}`;
}

// --------------------------------------------------------------------- _shapes
// Faithful port of _shapes.py contest (see SPEC §B.4 / pipeline/insights/stats/_shapes.py).
const SHAPES_MIN_YEARS = 6, SHAPES_MIN_BLOCK = 2, SHAPES_MIN_TAIL = 1;
const SHAPES_LOCATION_COST = 1.0, SHAPES_NULL_DRAWS = 200, SHAPES_NULL_SEED = 20261020;
const SHAPES_MIN_SIGMA_SQ = 1e-6;
const PHI_FLOOR_ABOVE = 1.0, MATERIAL_DOUBLING = 2.0;

const meanA = (a) => a.reduce((x, y) => x + y, 0) / a.length;
function quantileLinear(sortedVals, q) { if (!sortedVals.length) return null; const pos = (sortedVals.length - 1) * q; const lo = Math.floor(pos), hi = Math.ceil(pos); return sortedVals[lo] + (sortedVals[hi] - sortedVals[lo]) * (pos - lo); }
function wAvg(vals, wts) { let sw = 0, sv = 0; for (let i = 0; i < vals.length; i++) { sw += wts[i]; sv += wts[i] * vals[i]; } return sw > 0 ? sv / sw : 0; }

function logRatio(obs, exp) { return obs.map((o, i) => Math.log((o + 0.5) / exp[i])); }
function countingVariance(obs) { return obs.map((o) => 1 / Math.max(o, 0.5)); }

function flatFit(t, r, weights, shape, location) {
  const n = r.length;
  if (shape === "flat") { const m = wAvg(r, weights); return new Array(n).fill(m); }
  if (shape === "drift") {
    const sw = weights.reduce((a, b) => a + b, 0);
    if (sw <= 0) { const m = meanA(r); return new Array(n).fill(m); }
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
    return r.map((_, i) => (i >= cut ? after : before));
  }
  const [start, end] = location;
  const inside = wAvg(r.map((v, i) => [v, i]).filter(([, i]) => i >= start && i <= end).map(([v]) => v), r.map((_, i) => weights[i]).filter((_, i) => i >= start && i <= end));
  const outside = wAvg(r.map((v, i) => [v, i]).filter(([, i]) => i < start || i > end).map(([v]) => v), r.map((_, i) => weights[i]).filter((_, i) => i < start || i > end));
  return r.map((_, i) => (i >= start && i <= end ? inside : outside));
}
function sigmaSq(resid, counting) { return Math.max(0, meanA(resid.map((x) => x * x)) - meanA(counting)); }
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
  let params = { flat: 1.0, drift: 2.0, step: 2.0, shock: 2.0 }[shape];
  if (shape === "step" || shape === "shock") params += SHAPES_LOCATION_COST * (location ? location.length : 0);
  if (volatile) params += 1.0;
  return { fit, sigmaSq: sigma_sq, loglik: loglik(r, fit, variance), params };
}
function bestLocation(shape, r, weights) {
  const n = r.length;
  const base = wAvg(r, weights);
  let bestFit = r.reduce((acc, v) => acc + weights[0] * (v - base) ** 2, 0); // same weights
  let best = null;
  const score = (fit) => r.reduce((acc, v, i) => acc + weights[i] * (v - fit[i]) ** 2, 0);
  bestFit = score(new Array(n).fill(base));
  if (shape === "step") {
    for (let cut = SHAPES_MIN_TAIL; cut <= n - SHAPES_MIN_TAIL; cut++) {
      const sc = score(flatFit(r.map((_, i) => i), r, weights, "step", [cut]));
      if (sc < bestFit - 1e-12) { bestFit = sc; best = [cut]; }
    }
  } else {
    for (let start = 0; start <= n - SHAPES_MIN_BLOCK - SHAPES_MIN_TAIL - 1; start++)
      for (let end = start + SHAPES_MIN_BLOCK - 1; end < n - SHAPES_MIN_TAIL; end++) {
        const sc = score(flatFit(r.map((_, i) => i), r, weights, "shock", [start, end]));
        if (sc < bestFit - 1e-12) { bestFit = sc; best = [start, end]; }
      }
  }
  return best;
}
function windowOf(shape, location, fit, labels) {
  const n = fit.length;
  if (shape === "flat") return { mask: new Array(n).fill(true), first: labels[0], last: labels[n - 1], baselineLog: 0.0 };
  if (shape === "drift") return { mask: new Array(n).fill(true), first: labels[0], last: labels[n - 1], baselineLog: fit[0] };
  if (shape === "step") {
    const cut = location[0];
    return { mask: r => r.map((_, i) => i >= cut), first: labels[cut], last: labels[n - 1], baselineLog: median(fit.slice(0, cut)), cut };
  }
  const [start, end] = location;
  return { first: labels[start], last: labels[end], baselineLog: median(fit.map((v, i) => [v, i]).filter(([, i]) => i < start || i > end).map(([v]) => v)), start, end };
}
function labelOf(shape, first, last, fit, sigma_sq, location) {
  const noise = sigma_sq > SHAPES_MIN_SIGMA_SQ ? ` +σ=${f3(Math.sqrt(Math.max(sigma_sq, 0)))}/yr` : "";
  if (shape === "flat") return `flat at ${f3(Math.exp(median(fit)))}× assumption${noise}`;
  if (shape === "drift") {
    const slope = fit.length > 1 ? Math.exp(fit[fit.length - 1] - fit[0]) : 1.0;
    return `drift ${fSign((slope - 1) * 100, 0)}% over ${first}–${last}${noise}`;
  }
  if (shape === "step") {
    const before = Math.exp(median(fit.slice(0, location[0]))), after = Math.exp(median(fit.slice(location[0])));
    return `step at ${first}: ${f3(before)}× → ${f3(after)}×${noise}`;
  }
  const inside = fit.slice(location[0], location[1] + 1).concat([]);
  const outside = fit.slice(0, location[0]).concat(fit.slice(location[1] + 1));
  return `shock ${first}–${last} ×${f2(Math.exp(median(inside) - median(outside)))}${noise}`;
}
function directionOf(shape, fit, location) {
  if (shape === "flat") { const lv = median(fit); return lv > 0 ? "up" : lv < 0 ? "down" : ""; }
  if (shape === "drift") { const d = fit.length > 1 ? fit[fit.length - 1] - fit[0] : 0; return d > 0 ? "up" : d < 0 ? "down" : ""; }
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
  const mask = shape === "flat" || shape === "drift" ? new Array(fit.length).fill(true)
    : shape === "step" ? fit.map((_, i) => i >= location[0])
    : fit.map((_, i) => i >= location[0] && i <= location[1]);
  let excess = 0;
  for (let i = 0; i < fit.length; i++) if (mask[i]) excess += observed[i] - expected[i] * Math.exp(win.baselineLog);
  return {
    shape, volatile, label: labelOf(shape, win.first, win.last, fit, ss, location),
    firstYear: win.first, lastYear: win.last, direction: directionOf(shape, fit, location),
    magnitude: magnitudeOf(shape, fit, ss, location), nParams: params, loglik: ll,
    qbic: -2 * ll + params * Math.log(r.length), sigmaYear: Math.sqrt(ss),
    excessClaims: excess, level: Math.exp(median(fit)), baselineLevel: Math.exp(win.baselineLog),
    location: location ? location.slice() : null,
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
  const nullSigmaSq = Math.max(dispersionPhi - 1.0, 0.0) * meanA(obs.map((o) => 1 / Math.max(o, 0.5)));
  const margins = nullMargins(t, r, obs, exp, nullSigmaSq, n);
  const beatenCount = (m) => margins.filter((v) => v >= m).length;
  fits = fits.map((f) => ({ ...f, calibratedP: (beatenCount(f.margin) + 1) / (margins.length + 1) }));
  const ranked = fits.slice().sort((a, b) => a.qbic - b.qbic);
  return {
    line, years: n, fits, best: ranked[0], baselineQbic,
    noiseFloor: meanA(countingVariance(obs)),
    nullMargin: quantileLinear(margins.slice().sort((a, b) => a - b), 0.95),
    interpretable: true, note: "",
    runnerUp: () => ranked.filter((f) => f !== ranked[0])[0] || null,
    shapelessLabel: () => {
      const plain = fits.filter((f) => f.shape === "flat");
      return plain.length ? plain.slice().sort((a, b) => a.qbic - b.qbic)[0].label : "flat at counting error";
    },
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
// -------------------------------------------------------------------- _cellshape
const CELL_NULL_DRAWS = 1000, CELL_NULL_SEED = 20261028, THIN_CELL_EXPECTED = 1.0;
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
      year: Math.trunc(nz(r.Year)), claims: o, expected: e,
      label: `Age ${r.Age} · ${r.Gender} · Occ ${r.OccupationClass} · ${Math.trunc(nz(r.Year))}`,
      personYears: nz(r.PersonYears),
    });
    personYears += nz(r.PersonYears);
  }
  if (!cells.length) return null;
  // lexsort: primary year, secondary label
  cells.sort((a, b) => (a.year - b.year) || String(a.label).localeCompare(String(b.label)) || (a.year - b.year));
  const years = [], bounds = [], group = [], claims = [], expected = [];
  cells.forEach((c, i) => {
    if (i === 0 || c.year !== cells[i - 1].year) { bounds.push(i); years.push(c.year); }
    group.push(years.length - 1);
    claims.push(c.claims); expected.push(c.expected);
  });
  const yearExpected = bounds.map((b, gi) => {
    let s = 0; for (let i = b; i < (bounds[gi + 1] ?? cells.length); i++) s += expected[i];
    return s;
  });
  const counts = bounds.map((b, gi) => (bounds[gi + 1] ?? cells.length) - b);
  const df = counts.reduce((acc, c, gi) => acc + (c > 1 && yearExpected[gi] > 0 ? c - 1 : 0), 0);
  return {
    line: measure, claims, expected, group, bounds, years,
    labels: cells.map((c) => c.label),
    personYears, cells: cells.length,
    totalClaims: claims.reduce((a, b) => a + b, 0),
    totalExpected: expected.reduce((a, b) => a + b, 0),
    df,
    thinShare: expected.filter((e) => e < THIN_CELL_EXPECTED).length / expected.length,
    yearExpected,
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
      if (scaled > 0) { const d = counts[i] - scaled; total += (d * d) / scaled; }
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
      if (scaled > 0) { const d = table.claims[i] - scaled; out[i] = (d * d) / scaled; }
    }
  }
  return out;
}
function cellCalibrate(table, { alpha, draws = CELL_NULL_DRAWS, seed = CELL_NULL_SEED, statistic = "within-year shape χ²", note = "" }) {
  const observed = conditionalChi2(table.claims, table);
  const rng = sfc32(seed >>> 0);
  const values = new Array(draws);
  for (let d = 0; d < draws; d++) {
    const counts = table.expected.map((e) => rng.poisson(e));
    values[d] = conditionalChi2(counts, table);
  }
  const [watch, material, maximum] = floorsFrom(values, alpha, 10.0);
  return makeNullCalibration({
    line: table.line, test: "cell_shape", statistic, watchFloor: watch, materialFloor: material,
    maximum, observed, nullDraws: draws, years: table.years.length, phi: 1.0, sigmaYear: 0.0,
    calibrated: true,
    note: note || `${table.cells.toLocaleString("en-US")} cells across ${table.years.length} years, ${table.df.toLocaleString("en-US")} d.f. after conditioning on year`,
    values,
  });
}

// ---------------------------------------------------------------------- _pockets
const POCKET_TEST = "factor_vs_line";
const POCKET_STATISTIC = "deviance of the pocket against its own line's year-by-year experience";
function pocketCondition(ctx, measure, dimension, level) {
  const fy = byFactorYearFor(ctx.store, ctx.scope).filter((r) =>
    String(r.Benefit) === measure && asFactorNone(r.Dimension) === dimension && String(r.Level) === level);
  if (!fy.length) return null;
  const lp = linePath(ctx.store, measure);
  const lineAe = new Map();
  lp.years.forEach((y, i) => { if (lp.expected[i] > 0) lineAe.set(y, lp.claims[i] / lp.expected[i]); });
  const parityByYear = new Map(), claimsByYear = new Map(), expectedParityByYear = new Map();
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
    line: measure, dimension, level, years,
    expectedYear: expYear, claimsYear,
    expectedTotal: expTotal, parityTotal, expectedAll,
    claims: claimsYear.reduce((a, b) => a + b, 0),
    coverage: expectedAll > 0 ? parityTotal / expectedAll : 0.0,
    aeVsLine() { return this.expectedTotal > 0 ? this.claims / this.expectedTotal : null; },
  };
}
function pocketGrade(ctx, measure, dimension, level, phi, alpha, pocket = null) {
  pocket = pocket || pocketCondition(ctx, measure, dimension, level);
  if (!pocket || !(pocket.expectedTotal > 0) || pocket.years.length < 3) return null;
  if (pocket.coverage < 0.5) return null;
  return calibrate(null, `${measure} · ${dimension}=${level}`, POCKET_TEST, {
    statistic: POCKET_STATISTIC, years: pocket.years, observed: pocket.claimsYear,
    expected: pocket.expectedYear, phi,
    statisticOf: (counts) => poissonDeviance(counts.reduce((a, b) => a + b, 0), pocket.expectedTotal) / Math.max(1.0, phi),
    level: "level", alpha, draws: NULL_DRAWS,
    note: `${pocket.years.length} years, ${pct(pocket.coverage)} of the level's expectation inside the line's window; expectation re-priced by the line's own yearly A/E`,
  });
}

// ------------------------------------------------------------------- _materiality
const MIN_MOVEMENT_CLAIMS = 10;
const TOLERANCES = { level: 0.02, period_shift: 0.05, changepoint: 0.05, trend: 0.06, shape: 0.05, recovery: 0.10 };
const POCKET_DETECTORS = new Set(["factor_outlier", "hypothesis"]);
const MIN_POCKET_CLAIMS = 25, MIN_POCKET_SHARE = 0.05;
const WATCH_LINE_BUDGET = 0.05;
function effectOf(f) {
  const s = f.statistics;
  switch (f.detector) {
    case "level": return num(s.ae, 4);
    case "period_shift": return num(s.ae_early_window, 4);
    case "changepoint": return num(s.ae_after, 4);
    case "trend": return num(s.total_change, 4);
    case "shape": return num(s.level_ae, 4) ?? num(s.ae_vs_fitted, 4);
    case "recovery": return s.overall_straight_line ? num(s.ae, 4) : num(s.total_change, 4);
    case "factor_outlier": case "hypothesis": return num(s.expected_vs_line, 4) != null ? num(s.expected_vs_line, 4) : num(s.ae, 4);
    case "coverage": return num(s.share, 4);
  }
  return null;
}
function excessOf(f) {
  if (f.size && f.size.excess_claims != null) return f.size.excess_claims;
  const s = f.statistics;
  for (const k of ["excess_claims_after", "excess_claims", "excess_claims_window"]) {
    if (num(s[k], 1) != null) return num(s[k], 1);
  }
  return null;
}
function pocketShareBasis(f, ctx) {
  const s = f.statistics;
  if (f.detector === "hypothesis") {
    const lineClaims = lineClaims(ctx, f.measure);
    const tested = num(s.total_claims_in_test, 1);
    return tested != null && lineClaims > 0 ? tested / lineClaims : null;
  }
  const lineExp = lineExpected(ctx, f.measure);
  const cellExp = num(s.expected_claims, 1);
  return cellExp != null && lineExp > 0 ? cellExp / lineExp : null;
}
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
function gradedOnInterval(f) { return String(f.statistics.claim_basis || "") === "volatility"; }
function isPocket(f) { return POCKET_DETECTORS.has(f.detector); }
function effectOfF(f) {
  const st = f.statistics, d = f.detector;
  const numv = (x) => { const v = toFloat(x); return v == null ? null : v; };
  if (d === "level") { const ae = numv(st.ae); return ae != null ? Math.abs(ae - 1.0) : 0.0; }
  if (d === "period_shift") { const r = numv(st.ratio_late_over_early); return r != null ? Math.abs(r - 1.0) : 0.0; }
  if (d === "changepoint") { const r = numv(st.ratio_shift); return r != null ? Math.abs(r - 1.0) : 0.0; }
  if (d === "trend") return Math.abs(numv(st.total_change) ?? 0.0);
  if (d === "shape") {
    if (String(st.shape) === "volatility") { const phi = numv(st.dispersion_phi); return phi != null ? Math.abs(phi - 1.0) : 0.0; }
    return Math.abs(numv(st.magnitude) ?? 0.0);
  }
  if (d === "recovery") { let ae = numv(st.weighted_ae); if (ae == null) ae = numv(st.ae); return ae != null ? Math.abs(ae - 1.0) : 0.0; }
  if (d === "factor_outlier") {
    const al = numv(st.ae_vs_line);
    if (al != null) return Math.abs(al - 1.0);
    return Math.abs(numv(st.deviation_from_book) ?? 0.0);
  }
  if (d === "hypothesis") return Math.abs(numv(st.cohens_w) ?? 0.0);
  return 0.0;
}
function excessOfF(f) {
  const ex = f.size ? toFloat(f.size.excess_claims) : null;
  return ex == null ? null : Math.abs(ex);
}
function pocketShareF(f, lineExpected, lineClaims) {
  const st = f.statistics;
  if (f.detector === "hypothesis") {
    const inside = toFloat(st.total_claims_in_test);
    if (inside != null && lineClaims) return inside / lineClaims;
    return null;
  }
  const cellExpected = toFloat(st.expected_claims);
  if (cellExpected != null && lineExpected) return Math.abs(cellExpected) / lineExpected;
  return null;
}
function sidak(tests, alpha) {
  if (tests <= 1) return alpha;
  return 1.0 - Math.pow(1.0 - alpha, 1.0 / tests);
}
function assessF(f, alpha, familyTests, lineExpected, lineClaims) {
  const st = f.statistics;
  const effect = effectOfF(f);
  const excess = excessOfF(f);
  const coverage = pocketShareF(f, lineExpected, lineClaims);
  const gates = [];
  const pocket = isPocket(f);
  if (pocket) {
    const known = [];
    if (excess != null) known.push({ name: "pocket", bar: `≥ ${fixedStr(MIN_POCKET_CLAIMS, 0)} claims`, observed: `${fixedStr(excess, 0)} claims`, passes: excess >= MIN_POCKET_CLAIMS });
    if (coverage != null) known.push({ name: "pocket share", bar: `≥ ${fixedStr(MIN_POCKET_SHARE * 100, 0)}% of the line (${f.detector === "hypothesis" ? "claims tested / claims in the line" : "cell expected / line expected"})`, observed: `${fixedStr(coverage * 100, 1)}%`, passes: coverage >= MIN_POCKET_SHARE });
    if (known.length) gates.push(...known);
    else gates.push({ name: "pocket", bar: "not judgeable from this finding", observed: "no claim count and no line denominator published", passes: true });
  } else if (!gradedOnInterval(f)) {
    const tolerance = TOLERANCES[f.detector];
    if (tolerance != null) gates.push({
      name: "size",
      bar: `≥ ${fixedStr(tolerance, 2)} in its own units and ≥ ${fixedStr(MIN_MOVEMENT_CLAIMS, 0)} claims`,
      observed: `${fixedStr(effect, 3)}, ${fixedStr(excess ?? 0, 0)} claims`,
      passes: effect >= tolerance && (excess == null || excess >= MIN_MOVEMENT_CLAIMS),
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
      bar: `p ≤ ${fixedStr(family, 4)} (one spurious watch every ${fixedStr(1.0 / 0.05, 0)} clean ${pocket ? "levels" : "lines"}, across ${familyTestsFor} tests on this ${pocket ? "level" : "line"})`,
      observed: `p = ${fixedStr(p, 4)}`,
      passes: p <= family,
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
    f.headline = `${f.headline} — not claimed: ${verdict.gates.filter((g) => !g.passes).map((g) => `${g.name} ${g.bar}, this is ${g.observed}`).join("; ")}.`;
  }
  const famAlpha = {};
  for (const f of findings) if (f.kind === KIND_TEST && f.measure) famAlpha[f.measure] = true;
  const counts = {};
  for (const f of findings) if (f.kind === KIND_TEST && f.measure) counts[f.measure] = (counts[f.measure] || 0) + 1;
  for (const m of Object.keys(counts)) famAlpha[m] = num(sidak(counts[m], ctx.alpha), 6);
  return famAlpha;
}

const ASPECT_DETECTORS = new Set(["level", "period_shift", "changepoint", "trend"]);
const ASPECT_FAMILY = { level: "offset", period_shift: "step", changepoint: "step", trend: "drift" };
const CARD_FAMILY = { step: "step", shock: "step", drift: "drift", volatility: "scatter", flat: "offset" };
const FAMILY_OWNER = { changepoint: 0, level: 0, trend: 0, period_shift: 1 };
function ownershipFmt(value) {
  const v = toFloat(value);
  if (v == null || Number.isNaN(v)) return "\u2014";
  if (Number.isInteger(v) && v >= 1000 && v <= 2200) return String(Math.trunc(v));
  if (Math.abs(v) >= 1000) return Math.round(v).toLocaleString("en-US");
  return String(Number(v.toPrecision(3)));
}
function ownershipStates(f) {
  const st = f.statistics || {};
  switch (f.detector) {
    case "level": return "level: whole-window A/E " + ownershipFmt(st.ae);
    case "period_shift": return "period shift: halves " + ownershipFmt(st.early_ae) + " \u2192 " + ownershipFmt(st.late_ae) + ", ratio " + ownershipFmt(st.ratio_late_over_early);
    case "changepoint": return "changepoint: best break " + ownershipFmt(st.break_year) + ", A/E " + ownershipFmt(st.ae_before) + " \u2192 " + ownershipFmt(st.ae_after);
    case "trend": return "trend: " + ownershipFmt(st.slope_per_year) + "/yr over the window, \u03c4 " + ownershipFmt(st.tau);
    default: return String(f.detector);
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
  const cards = new Map();
  for (const f of findings) {
    const shape = cardShapeOf(f);
    if (shape != null) cards.set(String(f.measure), [shape, String(f.id)]);
  }
  const claims = findings.filter((f) => ASPECT_DETECTORS.has(String(f.detector)) && (f.severity === MATERIAL || f.severity === WATCH));
  const groups = new Map();
  for (const f of claims) {
    const key = String(f.measure) + "|" + familyOfClaim(f);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(f);
  }
  const folds = [];
  const disagreements = new Set();
  for (const [key, members] of groups) {
    const line = key.split("|")[0];
    const family = key.slice(line.length + 1);
    const card = cards.get(line);
    const cardShapeName = card ? card[0] : null;
    const cardFam = cardShapeName != null ? (CARD_FAMILY[cardShapeName] ?? cardShapeName) : null;
    let ownerId, ownerLabel, shape, rest;
    if (cardShapeName != null && cardFam === family) {
      ownerId = card[1]; ownerLabel = "shape finding"; shape = cardShapeName; rest = members;
    } else {
      const sorted = members.slice().sort((a, b) => {
        const ra = FAMILY_OWNER[a.detector] != null ? FAMILY_OWNER[a.detector] : 9;
        const rb = FAMILY_OWNER[b.detector] != null ? FAMILY_OWNER[b.detector] : 9;
        return ra - rb || String(a.detector).localeCompare(String(b.detector)) || String(a.id).localeCompare(String(b.id));
      });
      ownerId = String(sorted[0].id); ownerLabel = String(sorted[0].detector); shape = family; rest = sorted.slice(1);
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
    const byOwner = new Map();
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
    id: "", detector: "", subject: "", measure: "", severity: INFO, headline: "",
    statistics: {}, method: "", evidence: [], kind: KIND_TEST, what_it_tests: "",
    detail: null, size: null, tests_run: 1, found: true, cross_check: null,
  }, o);
}
function lineYearsClaimsExpected(ctx, measure) {
  return linePath(ctx.store, measure);
}
const YEAR_COLS = [
  { key: "year", label: "Year", unit: "" },
  { key: "ae", label: "A/E", unit: "ratio", decimals: 3 },
  { key: "lower_ci", label: "Lower CI", unit: "ratio", decimals: 3 },
  { key: "upper_ci", label: "Upper CI", unit: "ratio", decimals: 3 },
  { key: "claims", label: "Claims", unit: "claims", decimals: 0 },
  { key: "expected_claims", label: "Expected", unit: "claims", decimals: 0 },
];

// ---------------------------------------------------------------- evidence details
// Ports of the per-detector EvidenceDetail payloads in pipeline/insights/stats/d*.py.
// Every finding that has a picture to show gets one here — Streamlit renders a figure
// for each of them; a React card without detail is a missing chart, not a smaller one.
const YEAR_COLS_FULL = [...YEAR_COLS, { key: "person_years", label: "Exposure", unit: "", decimals: 1 }];
const FACTOR_COLS = [
  { key: "level", label: "Level" }, { key: "ae", label: "A/E", unit: "ratio", decimals: 3 },
  { key: "lower_ci", label: "Lower", unit: "ratio", decimals: 3 }, { key: "upper_ci", label: "Upper", unit: "ratio", decimals: 3 },
  { key: "claims", label: "Actual", unit: "claims", decimals: 0 }, { key: "expected_claims", label: "Expected", unit: "claims", decimals: 0 },
  { key: "person_years", label: "Exposure", unit: "policy-years", decimals: 0 },
  { key: "credibility_z", label: "Credibility", unit: "ratio", decimals: 3 },
  { key: "deviation_from_book", label: "Off book A/E", unit: "ratio", decimals: 3 },
  { key: "rank", label: "Rank", unit: "count", decimals: 0 }, { key: "reported", label: "Reported", unit: "count", decimals: 0 },
];
const CELL_COLS = [
  { key: "cell", label: "Cell (Age · Gender · Occ · Year)" },
  { key: "actual", label: "Actual", unit: "claims", decimals: 1 },
  { key: "expected", label: "Expected", unit: "claims", decimals: 4 },
  { key: "contribution", label: "χ² contribution", unit: "points", decimals: 3 },
  { key: "share_of_chi2", label: "Share of χ²", unit: "share", decimals: 4 },
  { key: "cumulative", label: "Cumulative share", unit: "share", decimals: 4 },
];
const RECOVERY_SUM_COLS = [
  { key: "line", label: "Line", unit: "", decimals: 0 },
  { key: "ae", label: "A/E", unit: "ratio", decimals: 3 },
  { key: "lower_ci", label: "Lower", unit: "ratio", decimals: 3 },
  { key: "upper_ci", label: "Upper", unit: "ratio", decimals: 3 },
  { key: "terminations", label: "Actual terminations", unit: "claims", decimals: 0 },
  { key: "expected_terminations", label: "Expected terminations", unit: "claims", decimals: 0 },
  { key: "disabled_claim_years", label: "Exposure", unit: "disabled claim-years", decimals: 1 },
  { key: "credibility_z", label: "Credibility Z", unit: "ratio", decimals: 3 },
  { key: "weighted_ae", label: "Credibility-weighted A/E", unit: "ratio", decimals: 3 },
];
const RECOVERY_YEAR_COLS = [
  { key: "year", label: "Year", unit: "years", decimals: 0 },
  { key: "ae", label: "A/E", unit: "ratio", decimals: 3 },
  { key: "lower_ci", label: "Lower", unit: "ratio", decimals: 3 },
  { key: "upper_ci", label: "Upper", unit: "ratio", decimals: 3 },
  { key: "terminations", label: "Actual terminations", unit: "claims", decimals: 0 },
  { key: "expected_terminations", label: "Expected terminations", unit: "claims", decimals: 0 },
  { key: "disabled_claim_years", label: "Exposure", unit: "disabled claim-years", decimals: 1 },
];
const DIAGNOSIS_COLS = [
  { key: "diagnosis", label: "Diagnosis", unit: "", decimals: 0 },
  { key: "ae", label: "A/E", unit: "ratio", decimals: 3 },
  { key: "lower_ci", label: "Lower", unit: "ratio", decimals: 3 },
  { key: "upper_ci", label: "Upper", unit: "ratio", decimals: 3 },
  { key: "terminations", label: "Actual terminations", unit: "claims", decimals: 0 },
  { key: "expected_terminations", label: "Expected terminations", unit: "claims", decimals: 0 },
  { key: "disabled_claim_years", label: "Exposure", unit: "disabled claim-years", decimals: 1 },
  { key: "deviance", label: "Deviance vs 1.00", unit: "count", decimals: 2 },
  { key: "credibility_z", label: "Credibility Z", unit: "ratio", decimals: 3 },
];
const CONCENTRATION_COLS = [
  { key: "level", label: "Level", unit: "" },
  { key: "excess_claims", label: "Excess claims", unit: "claims", decimals: 0 },
  { key: "deviation_claims", label: "Actual − expected", unit: "claims", decimals: 0 },
  { key: "cumulative_share", label: "Cumulative share", unit: "percent" },
  { key: "claims", label: "Actual", unit: "claims", decimals: 0 },
  { key: "expected_claims", label: "Expected", unit: "claims", decimals: 0 },
  { key: "person_years", label: "Person-years", unit: "policy-years" },
  { key: "credibility_z", label: "Credibility Z", unit: "ratio" },
];
const COVERAGE_COLS = [
  { key: "basis", label: "Priced from", unit: "" },
  { key: "person_years", label: "Person-years", unit: "policy-years" },
  { key: "share", label: "Share of exposure", unit: "percent" },
];

// The A/E year path with CIs and exposure, the same rows d15/_rows builds.
function yearDetailRows(ctx, measure) {
  const byYear = byYearFor(ctx.store, "All").filter((r) => String(r.Benefit) === measure);
  const ci = new Map(byYear.map((r) => [Math.trunc(nz(r.Year)), r]));
  return yearRows(ctx, measure).map((r) => ({
    ...r, person_years: num((ci.get(r.year) || {}).PersonYears, 1),
  }));
}
function detailSourceKey(measure) { return String(measure) === RECOVERY ? "recovery_by_year" : "ae_by_year"; }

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
      statistic: "deviance/φ of the window total against the assumption",
      years: lp.years, observed: lp.claims, expected: lp.expected, phi,
      statisticOf: (counts) => poissonDeviance(counts.reduce((a, b) => a + b, 0), expectedTotal(lp)) / Math.max(1.0, phi),
      level: "level",
      alpha,
    });
    let calibratedP = floors.pValue(dev), gradedBy;
    if (calibratedP == null) { calibratedP = pValue; gradedBy = `χ², not calibrated (${floors.note})`; }
    else gradedBy = "null-calibrated";
    const [lq, uq] = dispersionWidenedInterval(ratio, lower, upper, phi);
    const excludes = ciExcludesParity(lq, uq);
    const agrees = intervalAgreesWithTest(lq, uq, pValue, alpha);
    const direction = ratio > 1.0 ? "adverse" : ratio < 1.0 ? "favourable" : "at assumption";
    let severity, verdict;
    if (agrees == null) { severity = INFO; verdict = "not measurable at this confidence"; }
    else if (agrees === false) { severity = WATCH; verdict = `the ${levelPct} interval and the significance test disagree, so no verdict is offered`; }
    else if (calibratedP <= strong) { severity = MATERIAL; verdict = `materially ${direction}`; }
    else if (calibratedP < alpha) { severity = WATCH; verdict = `${direction} at the ${levelPct} level`; }
    else { severity = INFO; verdict = "consistent with assumption"; }
    if (severity === INFO && pValue < alpha && calibratedP >= alpha) {
      verdict += ` — the counting-error test called that a signal (p=${g4(pValue)}), but a line like this with nothing in it reaches this far more often than 1 time in ${pyG(1 / alpha, 6)}`;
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
      id: `level|${measure}`, detector: "level", subject: measure, measure, severity,
      headline: `${measure} ran at ${f3(ratio)}× expected over the window, which is ${verdict}; the book is ${s0(claims - expected)} claims off its assumption on ${f0(claims)} actual against ${f0(expected)} expected (calibrated p=${g4(calibratedP)}, counting-error p=${g4(pValue)}).`,
      statistics: {
        ae: num(ratio, 4), lower_ci: num(lq, 4), upper_ci: num(uq, 4),
        dispersion_phi: num(phi, 3), claims: num(claims, 1), expected_claims: num(expected, 1),
        excess_claims: num(claims - expected, 1), person_years: num(exposure, 1),
        credibility_z: num(row.CredibilityZ, 4), deviance: num(dev, 2),
        p_value: num(pValue, 6), p_null_calibrated: num(calibratedP, 6), graded_by: gradedBy,
        ...floorsOnCard(floors), alpha: num(alpha, 6),
        counting_error_interval: [num(lower, 4), num(upper, 4)],
        interval_excludes_parity: excludes == null ? null : Boolean(excludes),
        interval_and_test_agree: agrees == null ? null : Boolean(agrees),
        sensitive_years: sensitivity.sensitiveYears || [],
        worst_year: sensitivity.worstYear ?? null, worst_year_p: num(sensitivity.worstP, 6) ?? null,
      },
      method: `Poisson deviance test of A/E = 1 on ${f0(claims)} claims vs ${f0(expected)} expected, divided by the line's measured dispersion φ=${f2(phi)} (${dispObj ? dispObj.shapeModel : "constant"} allowed for), at α=${pyG(alpha)} (MATERIAL below α/${pyG(0.005)}); ${levelPct} interval widened to the same dispersion; verdict withheld unless interval and test agree. Sensitivity = the same test with each year deleted in turn.`,
      evidence: ["ae_summary", "ae_by_year"], kind: KIND_TEST,
      size: { excess_claims: num(claims - expected, 1), share_of_expected: expected > 0 ? num(Math.abs(claims - expected) / expected, 4) : null, exposure: exposure ? num(exposure, 1) : null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      tests_run: 1, cross_check: agrees == null ? null : Boolean(agrees),
      detail: { source: "ae_by_year", columns: YEAR_COLS, rows: yearRows(ctx, measure), plot: { kind: "series", x: "year", y: { key: "ae", label: "A/E by year" }, band: { lower: "lower_ci", upper: "upper_ci" }, reference_y: 1.0, y_unit: "A/E" }, note: "", rows_total: yearRows(ctx, measure).length },
    }));
  }
  return out;
}
function expectedTotal(lp) { return lp.expected.reduce((a, b) => a + b, 0); }
function oneSampleTestWithPhi(claims, expected, phi) {
  if (!(expected > 0)) return { chiSquared: 0, pValue: 1 };
  const dev = poissonDeviance(claims, expected);
  const p = dev === Infinity ? 0 : chi2sf(dev / Math.max(1.0, phi), 1);
  return { chiSquared: dev / Math.max(1.0, phi), pValue: p };
}
function yearRows(ctx, measure) {
  const lp = lineYearsClaimsExpected(ctx, measure);
  const byYear = byYearFor(ctx.store, "All").filter((r) => String(r.Benefit) === measure);
  const ci = new Map(byYear.map((r) => [Math.trunc(nz(r.Year)), [r.LowerCI, r.UpperCI]]));
  return lp.years.map((y, i) => ({
    year: y, ae: num(lp.claims[i] / (lp.expected[i] || NaN), 4),
    lower_ci: num((ci.get(y) || [])[0], 4), upper_ci: num((ci.get(y) || [])[1], 4),
    claims: num(lp.claims[i], 1), expected_claims: num(lp.expected[i], 1),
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
      statistic: "|Mann–Kendall z| of the A/E path",
      years: ys, observed: cl, expected: ex, phi: phiFor(ctx, measure),
      statisticOf: (counts) => {
        const path = counts.map((c, i) => c / Math.max(ex[i], 1e-9));
        const mk = mannKenall(path);
        return mk ? Math.abs(mk.z) : 0;
      },
      alpha,
    });
    let calibratedP = floors.pValue(Math.abs(kendall.z)), gradedBy;
    if (calibratedP == null) { calibratedP = pValue; gradedBy = `normal approximation, not calibrated (${floors.note})`; }
    else gradedBy = "null-calibrated";
    const significant = calibratedP < alpha;
    const sens = (() => {
      const sensitive = []; let worstYear = null, worstDelta = 0.0, worstP = calibratedP;
      if (rs.length >= 4) {
        for (let i = 0; i < rs.length; i++) {
          const rs2 = rs.filter((_, j) => j !== i);
          const mk2 = mannKenall(rs2);
          if (!mk2) continue;
          const p2 = floors.pValue(Math.abs(mk2.z)) ?? mk2.pValue;
          if ((p2 < alpha) !== (calibratedP < alpha)) sensitive.push(ys[i]);
          const delta = Math.abs(p2 - calibratedP);
          if (delta > worstDelta) { worstDelta = delta; worstYear = ys[i]; worstP = p2; }
        }
      }
      return { sensitive, worstYear, worstP };
    })();
    let routesAgree = null;
    if (slope.slopePerYear !== 0 && kendall.s !== 0) routesAgree = (slope.slopePerYear > 0) === (kendall.s > 0);
    let severity;
    if (routesAgree === false) severity = INFO;
    else if (significant && calibratedP <= strong && Math.abs(drift) >= MATERIAL_DRIFT) severity = MATERIAL;
    else if (significant && Math.abs(drift) >= WATCH_DRIFT) severity = WATCH;
    else severity = INFO;
    const phrase = Math.abs(drift) > 1e-9
      ? `${drift > 0 ? "deteriorating" : "improving"} by about ${fSign(drift, 3)} in A/E across ${slope.years} years (${fSign(slope.slopePerYear, 4)} per year)`
      : `flat, with no measurable drift across ${slope.years} years`;
    let tail;
    if (routesAgree === false) tail = "the robust slope and Mann–Kendall point in opposite directions, so no direction is claimed";
    else {
      const gradedPhrase = floors.calibrated
        ? `calibrated p=${f4(calibratedP)} (counting-error p=${f4(pValue)}, ${floors.describe()})`
        : `p=${f4(pValue)} on the normal approximation, ${floors.note}`;
      tail = `Mann–Kendall τ=${fSign(kendall.tau, 2)}, ${gradedPhrase} (${significant ? "signal" : "no signal"} at ${levelPct})`;
    }
    const windowClaims = cl.reduce((a, b) => a + b, 0), windowExpected = ex.reduce((a, b) => a + b, 0);
    const excess = windowClaims - windowExpected;
    out.push(F({
      id: `trend|${measure}`, detector: "trend", subject: measure, measure, severity,
      found: significant,
      headline: `${measure} is ${phrase}; ${tail}.`,
      statistics: {
        slope_per_year: num(slope.slopePerYear, 5), intercept: num(slope.intercept, 4),
        total_change: num(drift, 4), slope_lower: num(slope.slopeLower, 5), slope_upper: num(slope.slopeUpper, 5),
        mann_kendall_tau: num(kendall.tau, 4), mann_kendall_s: kendall.s, mann_kendall_z: num(kendall.z, 4),
        mann_kendall_n: kendall.n, mann_kendall_p: num(pValue, 6), p_null_calibrated: num(calibratedP, 6),
        graded_by: gradedBy, ...floorsOnCard(floors), alpha: num(alpha, 6),
        claims_window: num(windowClaims, 1), expected_window: num(windowExpected, 1),
        excess_claims: num(excess, 1), years_observed: slope.years, significant: Boolean(significant),
        first_year_ae: num(rs[0], 4), last_year_ae: num(rs[rs.length - 1], 4),
        first_year: Math.trunc(ys[0]), last_year: Math.trunc(ys[ys.length - 1]),
        years_in_window: lp.years.length, years_dropped_by_min_cohort: 0,
        min_cohort_fallback_used: false,
        sensitive_years: sens.sensitive, worst_year: sens.worstYear != null ? Math.trunc(sens.worstYear) : null,
        worst_year_p: sens.worstP != null ? num(sens.worstP, 6) : null,
      },
      method: `Theil–Sen robust slope of AERatio on Year with its distribution-free interval, corroborated by tie-corrected Mann–Kendall on the same yearly ratios; years below the ${ctx.minCohort} claim cohort floor are excluded while at least 4 years remain. Judged at α=${pyG(alpha)} (MATERIAL below α/${pyG(0.005)} and |total drift| ≥ ${pyG(MATERIAL_DRIFT)}). Sensitivity = Mann–Kendall with each year deleted in turn.`,
      evidence: ["ae_by_year", "ae_summary"], kind: KIND_TEST,
      size: { excess_claims: num(excess, 1), share_of_expected: windowExpected > 0 ? num(Math.abs(excess) / windowExpected, 4) : null, exposure: null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      tests_run: 1, cross_check: routesAgree,
      windowStart: ys[0], windowEnd: ys[ys.length - 1],
      detail: { source: "ae_by_year", columns: YEAR_COLS, rows: yearRows(ctx, measure), plot: { kind: "series", x: "year", y: { key: "ae", label: `${measure} A/E by year` }, y2: { key: "fitted", label: "Theil–Sen fit" }, band: { lower: "lower_ci", upper: "upper_ci" }, reference_y: 1.0, y_unit: "A/E" }, note: "", rows_total: 0 },
    }));
  }
  return out;
}

function d15Shape(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  for (const row of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(row.Benefit ?? "?");
    let block = byYearFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure)
      .slice().sort((a, b) => nz(a.Year) - nz(b.Year));
    let usable = block.filter((r) => r.MeetsMinCohort !== false);
    if (usable.length < SHAPES_MIN_YEARS) usable = block;
    const dropped = block.length - usable.length;
    if (usable.length < SHAPES_MIN_YEARS) continue;
    const contest = shapeContest(measure, usable.map((r) => nz(r.Year)),
      usable.map((r) => nz(r.ClaimCount)), usable.map((r) => nz(r.ExpectedClaims)),
      phiFor(ctx, measure));
    if (!contest.interpretable) continue;
    const disp = dispersionFor(ctx, measure);
    const [basis, best, severity] = claimFor(contest, disp, alpha, strong);
    const runner = contest.runnerUp();
    const gap = runner ? num(runner.qbic - best.qbic, 2) : null;
    const phi = disp ? disp.phi : 1.0;
    const claims = usable.reduce((a, r) => a + nz(r.ClaimCount), 0);
    const expected = usable.reduce((a, r) => a + nz(r.ExpectedClaims), 0);
    const exposure = usable.reduce((a, r) => a + nz(r.PersonYears), 0) || null;
    out.push(F({
      id: `shape|${measure}`, detector: "shape", subject: measure, measure, severity,
      found: basis === "shape",
      headline: basis === "shape"
        ? `${measure}: ${best.label}, ${f1(best.margin)} points better than ${contest.shapelessLabel()} — better than a shapeless line reaches 19 times in twenty (${f1(contest.nullMargin)}); calibrated p=${g4(best.calibratedP)}.`
        : basis === "volatility"
          ? `${measure}: no shape beat its own noise — the line is ${best.label}, and its dispersion (${f2(phi)}× counting error at the pessimistic end ${f2(disp ? disp.phiLower : 1)}) is ${severity === MATERIAL ? "at least a doubling" : "wider"} than the counts explain.`
          : `${measure}: ${best.label}; nothing here beat what this line's own noise buys (calibrated p=${g4(best.calibratedP)}).`,
      statistics: {
        claim_basis: basis,
        shape: basis === "volatility" ? "volatility" : basis === "shape" ? best.shape : "none",
        shape_label: best.label, direction: best.direction,
        window_first_year: best.firstYear, window_last_year: best.lastYear,
        years_used: contest.years, years_dropped_by_min_cohort: dropped,
        magnitude: num(best.magnitude, 4),
        magnitude_pct: basis === "shape" && best.shape === "drift" ? pyRound(best.magnitude * 100, 2) : "",
        fitted_level: num(best.level, 4), baseline_level: num(best.baselineLevel, 4),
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
        claims: num(claims, 1), expected_claims: num(expected, 1),
        person_years: exposure != null ? num(exposure, 1) : null,
      },
      method: `Five shapes fitted to log A/E — level, drift, step, block, and a level with free year-to-year variance — each scored by −2·logL + k·log n on a variance of 1/claims plus any fitted year-to-year variance, with one parameter charged per searched break position. Winner: ${best.label}, ${f1(best.margin)} better than the best explanation with no shape in it (${contest.shapelessLabel()}). That margin is judged against ${f1(contest.nullMargin)} — the best a shapeless line drawn ${SHAPES_NULL_DRAWS} times from this line's own level, counting error and year-to-year scatter managed after the same search — rather than against a χ², because the break position was searched for and the search is paid for inside the calibration instead of by a multiplicity count (tests_run is one contest, not nine tests). This line's dispersion from the dispersion table is φ=${f2(phi)}; the free-variance fit measures the same scatter a second way, and the two disagreeing is worth seeing rather than smoothing.`,
      evidence: [`ae_by_year:${measure}`], kind: KIND_TEST, tests_run: 1,
      basis, windowStart: best.firstYear, windowEnd: best.lastYear,
      // Mirrors d15_shape.py: only a claimed shape costs claims — a volatility finding
      // bills nobody, so excess/share stay null there and the card weight falls to exposure.
      size: { excess_claims: basis === "volatility" ? null : num(best.excessClaims, 1), share_of_expected: basis === "volatility" || expected <= 0 ? null : pyRound(Math.abs(best.excessClaims) / expected, 4), exposure: exposure != null ? num(exposure, 1) : null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      // d15's EvidenceDetail: the year path with the winning shape drawn on it — fitted
      // level segments for step/shock, start/end markers for drift, nothing for flat.
      detail: (() => {
        const yrs = usable.map((r) => Math.trunc(nz(r.Year)));
        const first = yrs[0], last = yrs[yrs.length - 1];
        const from = Math.trunc(nz(best.firstYear)), to = Math.trunc(nz(best.lastYear));
        let segments = [], markers = [];
        if (best.shape === "step" && from > first) {
          segments = [{ y: num(best.baselineLevel, 4), from_x: first, to_x: from - 1, label: "before" },
            { y: num(best.level, 4), from_x: from, to_x: last, label: best.label }];
          markers = [{ x: from, label: "step starts" }];
        } else if (best.shape === "shock" || best.shape === "block") {
          segments = [
            from > first ? { y: num(best.baselineLevel, 4), from_x: first, to_x: from - 1, label: "before" } : null,
            { y: num(best.level, 4), from_x: from, to_x: Math.min(to, last), label: best.label },
            to < last ? { y: num(best.baselineLevel, 4), from_x: to + 1, to_x: last, label: "after" } : null,
          ].filter(Boolean);
          markers = [{ x: from, label: "shock starts" }];
        } else if (best.shape === "drift") {
          markers = [{ x: from, label: "drift start" }, { x: to, label: "drift end" }];
        }
        const rows = yearDetailRows(ctx, measure);
        return { source: detailSourceKey(measure), columns: YEAR_COLS_FULL, rows: rows.slice(0, MAX_EVIDENCE_ROWS), rows_total: rows.length,
          plot: { kind: "series", x: "year", y: { key: "ae", label: `${measure} A/E by year` }, band: { lower: "lower_ci", upper: "upper_ci" }, segments, markers, y_unit: "A/E" }, note: "" };
      })(),
    }));
  }
  return out;
}

function bestSingleChangepoint(years, claims, expected, phi, minYearsEitherSide = 1) {
  const rows = [];
  for (let i = 0; i < years.length; i++) {
    if (expected[i] > 0) rows.push([years[i], claims[i], expected[i]]);
  }
  const n = rows.length;
  if (n < 2 * minYearsEitherSide) return null;
  const sumO = rows.reduce((a, r) => a + r[1], 0), sumE = rows.reduce((a, r) => a + r[2], 0);
  const nullLevel = sumO / sumE;
  let nullDev = 0;
  for (const [, o, e] of rows) { const d = poissonDeviance(o, e * nullLevel); nullDev += d === Infinity ? 0 : d; }
  let best = null;
  for (let k = minYearsEitherSide; k <= n - minYearsEitherSide; k++) {
    const pre = rows.slice(0, k), post = rows.slice(k);
    const preO = pre.reduce((a, r) => a + r[1], 0), preE = pre.reduce((a, r) => a + r[2], 0);
    const postO = post.reduce((a, r) => a + r[1], 0), postE = post.reduce((a, r) => a + r[2], 0);
    const alt = rows.map((r, i) => (i < k ? poissonDeviance(r[1], r[2] * (preO / preE)) : poissonDeviance(r[1], r[2] * (postO / postE))))
      .reduce((a, d) => a + (d === Infinity ? 0 : d), 0);
    const improvement = nullDev - alt;
    if (!best || improvement > best.improvement) best = { k, improvement, year: rows[k][0], preO, preE, postO, postE };
  }
  if (!best || best.improvement <= 0) return best ? { ...best, pValue: 1, improvement: 0 } : null;
  const p = chi2sf(best.improvement / Math.max(1.0, phi), 1);
  return { ...best, pValue: p };
}
function splitProfilePy(years, claims, expected, minYears = 2) {
  const rows = [];
  for (let i = 0; i < years.length; i++) {
    if (nz(expected[i]) > 0.0) rows.push({ year: nz(years[i]), c: nz(claims[i]), e: nz(expected[i]) });
  }
  const n = rows.length;
  if (n < 2 * minYears) return [];
  const sumE = rows.reduce((a, r) => a + r.e, 0);
  const sumC = rows.reduce((a, r) => a + r.c, 0);
  const nullLevel = sumE > 0 ? sumC / sumE : 0.0;
  const nullDev = rows.reduce((a, r) => a + poissonDeviance(r.c, r.e * nullLevel), 0);
  const profile = [];
  for (let split = minYears; split <= n - minYears; split++) {
    const preObs = rows.slice(0, split).reduce((a, r) => a + r.c, 0);
    const preExp = rows.slice(0, split).reduce((a, r) => a + r.e, 0);
    const postObs = rows.slice(split).reduce((a, r) => a + r.c, 0);
    const postExp = rows.slice(split).reduce((a, r) => a + r.e, 0);
    if (preExp <= 0 || postExp <= 0) continue;
    const altDev = rows.reduce((a, r, index) => a + poissonDeviance(r.c, r.e * (index < split ? preObs / preExp : postObs / postExp)), 0);
    const improvement = Math.max(0.0, nullDev - altDev);
    profile.push({
      split, year: rows[split].year, lastYearBefore: rows[split - 1].year,
      claimsBefore: preObs, expectedBefore: preExp, claimsAfter: postObs, expectedAfter: postExp,
      aeBefore: preObs / preExp, aeAfter: postObs / postExp,
      devianceImprovement: improvement,
      pValue: chi2sf(improvement / Math.max(1.0, 1.0), 1),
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
    const block = byYearFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure)
      .slice().sort((a, b) => nz(a.Year) - nz(b.Year));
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
    const gradedStatistic = bestImprovement / Math.max(1.0, phi);
    const significance = chi2sf(gradedStatistic, 1);
    const floors = nullFloors(ctx, measure, "changepoint", {
      statistic: "best single-split deviance gain / φ",
      years, observed: claims, expected, phi,
      statisticOf: (counts) => {
        const p = splitProfilePy(counts.map((_, i) => i), counts, expected, MIN_EITHER_SIDE);
        const w = winnerOf(p.profile);
        return w ? w.devianceImprovement / Math.max(1.0, phi) : 0;
      },
      alpha,
    });
    let calibratedP = floors.pValue(gradedStatistic), gradedBy;
    if (calibratedP == null) { calibratedP = significance; gradedBy = `χ²₁, not calibrated (${floors.note})`; }
    else gradedBy = "null-calibrated";
    const significant = calibratedP < alpha;
    let severity;
    if (!agrees) severity = INFO;
    else if (calibratedP <= strong) severity = MATERIAL;
    else if (significant) severity = WATCH;
    else severity = INFO;
    // sensitivity: verdict flips + break moves when one year is deleted
    const sensitivity = (() => {
      const n = years.length;
      const res = { sensitive_years: [], worst_year: null, worst_p: null, moves: {} };
      if (n < 4) return res;
      const pOf = (c, e) => {
        const p = splitProfilePy(c.map((_, i) => i), c, e, MIN_EITHER_SIDE);
        const w = winnerOf(p.profile);
        if (!w) return 1.0;
        const stat = w.devianceImprovement / Math.max(1.0, phi);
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
        if ((pi < alpha) !== (baseline < alpha)) res.sensitive_years.push(years[i]);
        const shift = Math.abs(pi - baseline);
        if (shift > worstShift) { worstShift = shift; res.worst_p = pi; res.worst_year = years[i]; }
        const p2 = splitProfilePy(years.filter((_, j) => j !== i), restC, restE, MIN_EITHER_SIDE);
        const w2 = winnerOf(p2.profile);
        if (w2 && w2.year !== best.year) res.moves[String(years[i])] = w2.year;
      }
      return res;
    })();
    const excessAfter = best.claimsAfter - best.expectedAfter;
    out.push(F({
      id: `changepoint|${measure}`, detector: "changepoint", subject: measure, measure, severity,
      found: Boolean(significant),
      headline: significant
        ? `${measure}: the best single break falls between ${best.lastYearBefore} and ${best.year}, A/E moving ${f3(best.aeBefore)} → ${f3(best.aeAfter)} (${fSign(best.aeAfter / best.aeBefore, 2)}× step), worth ${f2(gradedStatistic)} deviance where ${floors.short()} (graded p=${f4(calibratedP)}, counting-error p=${f4(significance)}). Of ${profile.length} candidate splits the runner-up${runnerUp ? ` at ${runnerUp.year} improves the fit by ${f2(runnerUp.devianceImprovement)} against the winner's ${f2(bestImprovement)}` : " is not comparable"}${sensitivity.sensitive_years.length ? `; it does not survive dropping ${sensitivity.sensitive_years.join(", ")}` : ""}.`
        : `${measure}: no break stands out beyond what noise explains — the best of ${profile.length} candidate splits (at ${best.year}) is worth ${f2(gradedStatistic)} deviance after its dispersion, where ${floors.short()} (graded p=${f4(calibratedP)} against α=${pyG(alpha)}); ${withinHalf} other split(s) come within half of it, so the ${f3(best.aeBefore)} → ${f3(best.aeAfter)} step between ${best.lastYearBefore} and ${best.year} is not evidence the experience turned.`,
      statistics: {
        break_year: best.year, last_year_before: best.lastYearBefore,
        ae_before: num(best.aeBefore, 4), ae_after: num(best.aeAfter, 4),
        ratio_shift: num(best.aeAfter / best.aeBefore, 4),
        overall_ae: num(prof.sumC / prof.sumE, 4),
        claims_before: num(best.claimsBefore, 1), expected_before: num(best.expectedBefore, 1),
        claims_after: num(best.claimsAfter, 1), expected_after: num(best.expectedAfter, 1),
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
        break_year_if_year_dropped: sensitivity.moves,
      },
      method: `Exhaustive single-split Poisson likelihood-ratio on the year grid (one constant A/E per side versus one for the whole series), 1 d.f., deviance gain divided by the line's measured dispersion φ=${f2(phi)}, splits requiring at least ${MIN_EITHER_SIDE} usable years either side. ${profile.length} candidate splits were scored, so this finding counted as ${profile.length} tests, not one; ${withinHalf} of the ${profile.length - 1} rivals came within half the winner's deviance gain, and that ratio is how to read whether the break was found or manufactured. Judged at α=${pyG(alpha)} (MATERIAL below α/10); years below the ${f0(ctx.minCohort)} claim cohort floor are excluded while at least ${MIN_USABLE} remain. Sensitivity = the same split search re-run with each year deleted in turn, reporting both a flipped verdict and any break year that moves. Size is stated for the period after the break, since that is the period a pricing decision inherits.`,
      evidence: ["ae_by_year"], kind: KIND_TEST, tests_run: 1,
      size: { excess_claims: num(excessAfter, 1), share_of_expected: best.expectedAfter > 0 ? num(Math.abs(excessAfter) / best.expectedAfter, 4) : null, exposure: null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      windowStart: best.year, windowEnd: years[years.length - 1],
      // d20's _step_detail: the yearly path plus the two fitted levels and a break marker —
      // left off when the break is not the finding, because drawing it would be the visual
      // equivalent of a sentence the headline just said does not hold.
      detail: (() => {
        const ratios = years.map((y, i) => (expected[i] > 0 ? claims[i] / expected[i] : null));
        const rows = years.map((y, i) => ({ year: Math.trunc(y), ae: num(ratios[i], 4), claims: num(claims[i], 1), expected_claims: num(expected[i], 1) }))
          .sort((a, b) => a.year - b.year).slice(0, MAX_EVIDENCE_ROWS);
        const plot = { kind: "step", x: "year", y: { key: "ae", label: `${measure} A/E by year` }, reference_y: 1.0, y_unit: "A/E" };
        if (rows.length && severity !== INFO && significant) {
          const first = rows[0].year, last = rows[rows.length - 1].year;
          plot.segments = [
            { y: num(best.aeBefore, 4), from_x: first, to_x: Math.min(last, best.lastYearBefore), label: `fitted ${f3(best.aeBefore)} before` },
            { y: num(best.aeAfter, 4), from_x: Math.max(first, best.year), to_x: last, label: `fitted ${f3(best.aeAfter)} after` },
          ];
          plot.markers = [{ x: best.year, label: "break" }];
        }
        return { source: "ae_by_year", columns: YEAR_COLS, rows, rows_total: rows.length, plot, note: "" };
      })(),
    }));
  }
  return out;
}

function levelRowsFor(ctx, measure) {
  return byFactorFor(ctx.store, "All").filter((r) => String(r.Benefit) === measure);
}
function d30FactorOutlier(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  for (const srow of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(srow.Benefit ?? "?");
    const bookClaims = nz(srow.ClaimCount), bookExpected = nz(srow.ExpectedClaims);
    const bookAe = bookExpected > 0 ? bookClaims / bookExpected : 1.0;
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
        dimension: asFactorNone(r.Dimension), level: String(r.Level), claims, expected,
        personYears: nz(r.PersonYears), z: nz(r.CredibilityZ),
        lowerCI: r.LowerCI, upperCI: r.UpperCI, ae: claims / expected,
      });
    }
    if (!items.length) continue;
    for (const it of items) {
      const tst = oneSampleTestWithPhi(it.claims, it.expected, phi);
      it.deviance = tst.chiSquared; it.pParity = tst.pValue;
      const restClaims = Math.max(0.0, bookClaims - it.claims);
      const restExpected = Math.max(0.0, bookExpected - it.expected);
      it.versus = twoRateTest(it.claims, it.expected, restClaims, restExpected, phi);
      const [lq, uq] = dispersionWidenedInterval(it.ae, it.lowerCI, it.upperCI, phi);
      it.lowerQ = lq; it.upperQ = uq;
      it.agrees = intervalAgreesWithTest(lq, uq, it.pParity, alpha);
      it.deviation = it.ae - bookAe;
      it.score = Math.abs(it.deviation) * Math.max(it.z, 0.05);
      it.pocket = pocketCondition(ctx, measure, it.dimension, it.level);
      it.cal = pocketGrade(ctx, measure, it.dimension, it.level, phi, alpha, it.pocket);
    }
    items.sort((a, b) => (-a.score + b.score) || a.dimension.localeCompare(b.dimension) || a.level.localeCompare(b.level));
    items.forEach((it, i) => { it.rank = i + 1; it.reported = it.rank <= 3; });
    const MAXP = 3;
    for (const it of items.slice(0, MAXP)) {
      const pk = it.pocket, cal = it.cal;
      const pLine = cal ? cal.pValue() : null;
      let severity, gradedBy;
      if (pLine != null) {
        gradedBy = "null-calibrated, conditioned on its own line";
        severity = pLine <= strong ? MATERIAL : pLine < alpha ? WATCH : INFO;
      } else {
        gradedBy = "not graded — pocket outside the line's window";
        severity = INFO;
      }
      const expectedVsLine = pk ? pk.expectedTotal : null;
      const excessVsLine = pk ? pk.claims - pk.expectedTotal : null;
      out.push(F({
        id: `factor_outlier|${measure}|${it.dimension}|${it.level}`, detector: "factor_outlier",
        subject: `${measure} · ${it.dimension}=${it.level}`, measure, severity,
        found: severity !== INFO,
        headline: pk && pLine != null
          ? `${measure} at ${it.dimension}=${it.level}: ${f0(pk.claims)} claims against ${f0(pk.expectedTotal)} expected had it moved exactly with its own line — ${f3(pk.aeVsLine())}× conditioned on the line (${fSign(excessVsLine, 0)} claims), calibrated p=${g4(pLine)}. Against its own pricing it is ${f3(it.ae)}× (p=${g4(it.pParity)}); its line's null reaches this far ${f1(cal.watchFloor)} five times in a hundred.`
          : `${measure} at ${it.dimension}=${it.level}: ${f3(it.ae)}× its own pricing on ${f0(it.claims)} claims (p=${g4(it.pParity)}); most of its exposure lies outside the years this line describes, so no conditioned verdict is offered.`,
        statistics: {
          dimension: it.dimension, level: it.level, ae: num(it.ae, 4),
          book_ae: num(bookAe, 4), deviation_from_book: num(it.deviation, 4),
          claims: num(it.claims, 1), expected_claims: num(it.expected, 1),
          person_years: num(it.personYears, 1), credibility_z: num(it.z, 4),
          dispersion_phi: num(phi, 3), lower_ci: num(it.lowerQ, 4), upper_ci: num(it.upperQ, 4),
          deviance_vs_parity: num(it.deviance, 2), p_vs_parity: tightP(it.pParity),
          ratio_vs_rest_of_book: it.versus.adequate ? num(it.versus.ratio, 4) : null,
          p_vs_rest_of_book: it.versus.adequate ? tightP(it.versus.pValue) : null,
          versus_book_chi_squared: it.versus.adequate ? num(it.versus.chiSquared, 2) : null,
          book_claims: num(bookClaims, 1), book_expected: num(bookExpected, 1),
          levels_screened: items.length, rank_of_this_level: it.rank,
          score: num(it.score, 4), pooled_dimensions: true,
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
          ...(cal ? floorsOnCard(cal) : floorsOnCard({ calibrated: false })),
        },
        method: `Pocket re-priced against its own line: expected = this level's exposure × the line's own A/E in each shared year (${pk ? pk.years.length : 0} years, ${pk ? pct(pk.coverage) : "—"} of its expectation inside the line's window); the deviance of observed against that conditioned expectation / φ=${f2(phi)} is judged against ${NULL_DRAWS} Poisson paths of the same conditioned expectation. The parity χ² against its own pricing is published for continuity but the graded claim is "off its own line".`,
        evidence: ["ae_by_factor_year", "ae_by_factor"], kind: KIND_TEST,
        tests_run: items.length,
        size: { excess_claims: num(excessVsLine, 1), share_of_expected: null, exposure: num(it.personYears, 1), exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
        // d30's _detail: the whole screening, worst first, reported survivors marked —
        // three bars out of forty look alarming in a way forty bars hugging the book do not.
        detail: { source: "ae_by_factor", columns: FACTOR_COLS,
          rows: items.slice(0, MAX_EVIDENCE_ROWS).map((d) => ({
            level: d.dimension && d.dimension !== "None" ? `${d.dimension} = ${d.level}` : d.level,
            ae: num(d.ae, 4), lower_ci: num(d.lowerQ, 4), upper_ci: num(d.upperQ, 4),
            claims: num(d.claims, 1), expected_claims: num(d.expected, 1),
            person_years: num(d.personYears, 1), credibility_z: num(d.z, 4),
            deviation_from_book: num(d.deviation, 4), rank: d.rank, reported: d.reported ? 1 : 0,
          })),
          rows_total: items.length,
          plot: { kind: "bars", x: "level", y: { key: "ae", label: `${measure} A/E by level, furthest from book first` },
            reference_y: num(bookAe, 4) || 1.0, reference_label: "book A/E", y_unit: "A/E",
            x_label: "level (within its dimension)", focus_dimension: it.dimension },
          note: "" },
      }));
    }
  }
  return out;
}

const THIN_Z = 0.5;
function precisionFloor(claims, phi = 1.0) { return claims > 0 ? (1.96 / Math.sqrt(claims)) / 2 * Math.sqrt(Math.max(1.0, phi)) : Infinity; }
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
    if (intervalSuspect) { severity = MATERIAL; verdict = "a tighter interval than this many claims can support — do not trust any precision figure on this line"; }
    else if (ratioToFull >= 1.0 && precision <= 0.05) { severity = INFO; verdict = "well above full credibility"; }
    else if (ratioToFull >= 0.3) { severity = WATCH; verdict = "partially credible — direction is usable, magnitude is not"; }
    else { severity = MATERIAL; verdict = "too thin to carry a conclusion on its own"; }
    const precisionText = intervalSuspect
      ? `an interval no tighter than ±${pct(floor, 1)} is defensible`
      : `the ${pct(ctx.confidence, 0)} interval pins A/E to ±${pct(precision, 1)}`;
    out.push(F({
      id: `evidence|${measure}`, detector: "evidence",
      subject: `${measure} evidence`, measure, severity, kind: KIND_CAVEAT, tests_run: 0,
      headline: `${measure}: ${f0(claims)} claims is ${f2(ratioToFull)}× the ${f0(threshold)}-claim full-credibility requirement (Z=${f2(z)}); ${precisionText}, so this is ${verdict}.`,
      statistics: {
        claims: num(claims, 1), expected_claims: num(expected, 1),
        full_credibility_claims: num(threshold, 2), claims_over_requirement: num(ratioToFull, 4),
        credibility_z: num(z, 4), ae: num(ae, 4),
        interval_half_width: num(halfWidth, 4), relative_precision: num(precision, 4),
        precision_floor: num(floor, 4), dispersion_phi: num(phi, 3),
        interval_too_tight: Boolean(intervalSuspect), person_years: num(exposure, 1),
        p_value: num(pValue, 6), alpha: num(alpha, 6),
      },
      method: `Classical limited-fluctuation credibility Z = claims ÷ ${f2(threshold)}, with Byar interval half-width as a relative precision. A precision below ${pct(floor, 1)} on ${f0(claims)} claims cannot be supported by that many claims (Poisson floor 1.96÷√claims, halved for tolerance) and is reported as a defect, not as evidence.`,
      evidence: ["ae_summary"],
      detail: { source: "ae_summary",
        columns: [
          { key: "claims", label: "Actual claims", unit: "claims" },
          { key: "expected_claims", label: "Expected claims", unit: "claims" },
          { key: "required_claims", label: "Needed for full credibility", unit: "claims" },
          { key: "credibility_z", label: "Credibility Z", unit: "ratio" },
          { key: "relative_precision", label: "Interval precision", unit: "percent" }],
        rows: [{ claims: num(claims, 1), expected_claims: num(expected, 1), required_claims: num(threshold, 1),
          credibility_z: num(z, 4), relative_precision: num(precision, 4) }],
        rows_total: 1,
        plot: { kind: "interval", x: "claims", y: { key: "credibility_z", label: "Credibility Z" },
          reference_y: 1.0, reference_label: "full credibility", y_unit: "credibility Z" },
        note: `Z below ${THIN_Z} is thin: the direction of a movement may be usable, the size of it is not.` },
      size: { excess_claims: null, share_of_expected: null, exposure: exposure ? num(exposure, 1) : null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      cross_check: intervalSuspect ? null : intervalAgreesWithTest(lower, upper, pValue, alpha),
    }));
  }
  const cut = byFactorFor(ctx.store, ctx.scope);
  if (cut.length) {
    const totalExpected = cut.reduce((a, r) => a + nz(r.ExpectedClaims), 0.0);
    const thin = cut.filter((r) => nz(r.CredibilityZ) < THIN_Z);
    const thinExpected = thin.reduce((a, r) => a + nz(r.ExpectedClaims), 0.0);
    const suppressed = cut.filter((r) => r.MeetsMinCohort === false);
    const share = totalExpected > 0 ? thinExpected / totalExpected : 0.0;
    const severity = share >= 0.5 ? MATERIAL : share >= 0.2 ? WATCH : INFO;
    const weakest = cut.slice().sort((a, b) => (nz(a.CredibilityZ) - nz(b.CredibilityZ)) || String(a.Level).localeCompare(String(b.Level))).slice(0, MAX_EVIDENCE_ROWS);
    out.push(F({
      id: "evidence|cut", detector: "evidence",
      subject: `Factor cut · ${ctx.factor}`, measure: "All", severity, kind: KIND_CAVEAT, tests_run: 0,
      headline: `Across the ${cut.length} reported cells of this cut, ${pct(share)} of expected claims sit in cells below Z=${THIN_Z} and ${suppressed.length} cells were suppressed for thinness${share >= 0.5 ? "; conclusions from the tails of this cut are not supportable." : "."}`,
      statistics: {
        cells: cut.length, thin_cells: thin.length, suppressed_cells: suppressed.length,
        expected_claims_in_cut: num(totalExpected, 1), expected_claims_below_z: num(thinExpected, 1),
        expected_claims_in_suppressed: num(suppressed.reduce((a, r) => a + nz(r.ExpectedClaims), 0.0), 1),
        share_below_z: num(share, 4), thin_z_threshold: THIN_Z,
        thinnest_levels: thin.slice().sort((a, b) => nz(a.CredibilityZ) - nz(b.CredibilityZ)).slice(0, 5)
          .map((r) => `${r.Benefit} · ${asFactorNone(r.Dimension)}=${r.Level}`),
      },
      method: `Share of expected claims in cells with credibility Z < ${THIN_Z}, plus a count of cells failing the minimum-cohort suppression rule. Graded on how much of the cut is unusable, not on a hypothesis test — no p-value applies.`,
      evidence: ["ae_by_factor"],
      detail: { source: "ae_by_factor", columns: [], rows: weakest.map((r) => ({
        level: `${r.Benefit} · ${asFactorNone(r.Dimension)}=${r.Level}`, credibility_z: num(r.CredibilityZ, 3),
        expected_claims: num(r.ExpectedClaims, 1), claims: num(r.ClaimCount, 1),
        person_years: num(r.PersonYears, 1), reported: r.MeetsMinCohort !== false })), plot: {}, note: "", rows_total: cut.length },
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
    let gradedP, gradedBy;
    if (calibratedP == null) { gradedP = chi2P; gradedBy = "analytic χ², no null"; }
    else { gradedP = calibratedP; gradedBy = "null-calibrated"; }
    let severity = INFO;
    if (gradedP != null) severity = gradedP <= strong ? MATERIAL : gradedP < alpha ? WATCH : INFO;
    const contribs = contributions(table);
    let chiWithin = 0; for (const v of contribs) chiWithin += v;
    const ordered = table.labels.map((l, i) => [l, table.claims[i], table.expected[i], contribs[i]])
      .sort((a, b) => (b[3] - a[3]) || String(a[0]).localeCompare(String(b[0])));
    const top3Share = chiWithin > 0 ? ordered.slice(0, 3).reduce((a, o) => a + o[3], 0) / chiWithin : null;
    out.push(F({
      id: `hypothesis|${measure}`, detector: "hypothesis",
      subject: `${measure} goodness of fit`, measure, severity,
      found: severity !== INFO,
      headline: `${measure}: within-year χ²=${f0(chiWithin)} on ${table.df.toLocaleString("en-US")} d.f. — ${severity === INFO ? "the cells disagree with the assumption no more than expectation alone makes them" : "the cells disagree with the assumption beyond what expectation alone makes them"}; its own null reaches ${f0(floors.watchFloor)} five times in a hundred (Cohen's w ${f3(Math.sqrt(Math.max(chiWithin, 0) / table.totalClaims))}).`,
      statistics: {
        chi2_within_year: num(chiWithin, 2),
        df_within_year: table.df,
        p_null_calibrated: calibratedP,
        graded_by: gradedBy,
        cells_thin_share: num(table.thinShare, 4),
        cohens_w_within: table.totalClaims > 0 ? num(Math.sqrt(Math.max(chiWithin, 0) / table.totalClaims), 4) : null,
        cohens_w_null: table.totalClaims > 0 ? num(Math.sqrt(floors.watchFloor / table.totalClaims), 4) : null,
        ...floorsOnCard(floors),
        chi_squared: num(chi2Val, 2), degrees_of_freedom: toFloat(chiRow.DegreesOfFreedom) ?? null,
        p_value: tightP(chi2P),
        cells_used: toFloat(chiRow.CellsUsed) ?? table.cells,
        cells_excluded: toFloat(chiRow.CellsExcluded) ?? null,
        share_excluded: num(toFloat(chiRow.CellsExcluded) != null && toFloat(chiRow.CellsUsed) ? toFloat(chiRow.CellsExcluded) / (toFloat(chiRow.CellsExcluded) + toFloat(chiRow.CellsUsed)) : 0, 4), numerator_basis: ctx.cfg.numerator_basis ?? "",
        rejected: severity === MATERIAL || severity === WATCH,
        total_claims_in_test: num(table.totalClaims, 1),
        total_expected: num(table.totalExpected, 1),
        person_years: num(table.personYears, 1),
        top3_share_of_chi2: num(top3Share, 4),
      },
      method: `Goodness of fit on the priced cells (Age × Gender × Occupation × Year), tested inside each year: within year y every cell's expectation is rescaled to that year's own observed total, so whole-year movement is not evidence here. The statistic is judged against ${floors.draws.toLocaleString("en-US")} simulated versions of this book's own expectation drawn as Poisson counts and put through the same conditional statistic, not against the χ² table: with ${pct(table.thinShare)} of cells holding under one expected claim the table means nothing here, and the simulation prices the thin cells instead. ${floors.describe()}.`,
      evidence: ["ae_spine", "chi_squared_test"], kind: KIND_TEST, tests_run: 1,
      detail: (() => {
        let cum = 0;
        const rows = ordered.map((o) => {
          cum += o[3];
          return {
            cell: o[0], actual: num(o[1], 1), expected: num(o[2], 4), contribution: num(o[3], 3),
            share_of_chi2: chiWithin > 0 ? num(o[3] / chiWithin, 4) : null,
            cumulative: chiWithin > 0 ? num(cum / chiWithin, 4) : null,
          };
        });
        return { source: "ae_spine", columns: CELL_COLS, rows: rows.slice(0, MAX_EVIDENCE_ROWS),
          rows_total: rows.length,
          plot: { kind: "pareto", x: "cell", y: { key: "contribution", label: "Cells by within-year χ² contribution" }, cumulative: "cumulative", y_unit: "χ² points", x_label: "cell (Age · Gender · Occ · Year)" },
          note: "Bars are each cell's share of the within-year χ²; the whole screening is here, not just the survivors." };
      })(),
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
      statistic: "deviance/φ between the halves at the fixed midpoint",
      years: lp.years, observed: lp.claims, expected: lp.expected, phi,
      statisticOf: (counts) => {
        const ec = counts.slice(0, mid).reduce((a, b) => a + b, 0);
        const lc = counts.slice(mid).reduce((a, b) => a + b, 0);
        const pooled = (ec + lc) / (eE + lE);
        const d = poissonDeviance(ec, eE * pooled) + poissonDeviance(lc, lE * pooled);
        return (d === Infinity ? 0 : d) / Math.max(1.0, phi);
      },
      alpha,
    });
    const stat = floors.observed;
    let calibratedP = floors.pValue(stat), gradedBy;
    if (calibratedP == null) { calibratedP = two.pValue; gradedBy = `χ²₁, not calibrated (${floors.note})`; }
    else gradedBy = "null-calibrated";
    const significant = calibratedP < alpha;
    const blk = byYearFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure)
      .slice().sort((a, b) => nz(a.Year) - nz(b.Year));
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
      const sensitive = [...(partA.sensitiveYears || []), ...(partB.sensitiveYears || [])].sort((a, b) => a - b);
      let best = null;
      for (const part of [partA, partB]) {
        if (!part || part.worstYear == null || part.worstP == null) continue;
        const shift = Math.abs(part.worstP - baseline);
        const cand = [shift, -part.worstYear, part.worstP, part.worstYear];
        const cmp = best == null ? 1 : (cand[0] !== best[0] ? cand[0] - best[0] : cand[1] - best[1]);
        if (cmp > 0) best = cand;
      }
      return { sensitive, worstYear: best ? best[3] : null, worstP: best ? best[2] : null };
    })();
    out.push(F({
      id: `period_shift|${measure}`, detector: "period_shift", subject: measure, measure,
      severity: INFO, found: significant,
      headline: significant
        ? `${measure}: the halves of the window disagree beyond this line's noise (${f3(earlyAe)}× then ${f3(lateAe)}×, calibrated p=${g4(calibratedP)}); severity is owned by the shape and changepoint cards.`
        : `${measure}: the halves of the window (${f3(earlyAe)}× then ${f3(lateAe)}×) agree within this line's own noise (calibrated p=${g4(calibratedP)}).`,
      statistics: {
        early_years: `${lp.years[0]}-${lp.years[mid - 1]}`, late_years: `${lp.years[mid]}-${lp.years[n - 1]}`,
        early_ae: num(earlyAe, 4), late_ae: num(lateAe, 4),
        ratio_late_over_early: num(lateAe / earlyAe, 4),
        chi_squared: num(two.chiSquared, 2), p_value: num(two.pValue, 6),
        p_null_calibrated: num(calibratedP, 6), graded_by: gradedBy,
        ...floorsOnCard(floors), alpha: num(alpha, 6),
        early_claims: num(eC, 1), late_claims: num(lC, 1),
        early_expected: num(eE, 1), late_expected: num(lE, 1),
        early_lower_ci: num(dispersionWidenedInterval(earlyAe, ...byarInterval(eC, eE, ctx.confidence), phi)[0], 4),
        early_upper_ci: num(dispersionWidenedInterval(earlyAe, ...byarInterval(eC, eE, ctx.confidence), phi)[1], 4),
        late_lower_ci: num(dispersionWidenedInterval(lateAe, ...byarInterval(lC, lE, ctx.confidence), phi)[0], 4),
        late_upper_ci: num(dispersionWidenedInterval(lateAe, ...byarInterval(lC, lE, ctx.confidence), phi)[1], 4),
        early_person_years: num(eP, 1), late_person_years: num(lP, 1),
        excess_claims_vs_early: num(lC - lE * earlyAe, 1),
        expected_at_early_rate: num(lE * earlyAe, 1),
        dispersion_phi: num(phi, 3), significant: Boolean(significant),
        midpoint_year: Math.trunc(lp.years[mid - 1]), years_used: n,
        years_dropped_by_min_cohort: 0,
        sensitive_years: sens.sensitive, worst_year: sens.worstYear != null ? Math.trunc(sens.worstYear) : null,
        worst_year_p: sens.worstP != null ? num(sens.worstP, 6) : null,
      },
      method: `Pooled two-period deviance test (first ${mid} years vs last ${n - mid} at the fixed midpoint), divided by φ=${f2(phi)} and judged against the line's own ${NULL_DRAWS}-draw quiet-book null. Severity is owned by the movement cards; this card only reports the two-window comparison.`,
      evidence: ["ae_by_year"], kind: KIND_TEST, tests_run: 1,
      // d60's detail: the year path with each half's fitted level and a fixed-midpoint marker.
      detail: { source: detailSourceKey(measure), columns: YEAR_COLS_FULL,
        rows: yearDetailRows(ctx, measure).slice(0, MAX_EVIDENCE_ROWS), rows_total: n,
        plot: { kind: "series", x: "year", y: { key: "ae", label: `${measure} A/E by year` },
          band: { lower: "lower_ci", upper: "upper_ci" },
          segments: [
            { y: num(earlyAe, 4), from_x: lp.years[0], to_x: lp.years[mid - 1], label: `first half fitted ${f3(earlyAe)}` },
            { y: num(lateAe, 4), from_x: lp.years[mid], to_x: lp.years[n - 1], label: `second half fitted ${f3(lateAe)}` },
          ],
          markers: [{ x: lp.years[mid - 1], label: "fixed midpoint" }], y_unit: "A/E" },
        note: "" },
    }));
  }
  return out;
}

function d70Concentration(ctx) {
  const out = [];
  for (const srow of summaryFor(ctx.store, ctx.scope)) {
    const measure = String(srow.Benefit ?? "?");
    const rows = byFactorFor(ctx.store, ctx.scope).filter((r) => String(r.Benefit) === measure)
      .filter((r) => r.MeetsMinCohort !== false);
    if (!rows.length) continue;
    let totalExcess = 0, adverseLevels = 0, favTotal = 0;
    const per = [];
    for (const r of rows) {
      const ex = nz(r.ClaimCount) - nz(r.ExpectedClaims);
      if (ex > 0) { totalExcess += ex; adverseLevels++; per.push([asFactorNone(r.Dimension), String(r.Level), ex]); }
      else favTotal += -ex;
      if (ex < 0) per.push([asFactorNone(r.Dimension), String(r.Level), ex]);
    }
    per.sort((a, b) => b[2] - a[2]);
    const top3 = per.slice(0, 3).reduce((a, o) => a + Math.max(0, o[2]), 0);
    const top3Share = totalExcess > 0 ? top3 / totalExcess : null;
    const g = giniSigned(rows.map((r) => Math.max(0, nz(r.ClaimCount) - nz(r.ExpectedClaims))));
    const severity = top3Share != null && top3Share >= 0.5 ? MATERIAL : top3Share != null && top3Share >= 0.35 ? WATCH : INFO;
    out.push(F({
      id: `concentration|${measure}`, detector: "concentration", subject: measure, measure, severity,
      found: severity !== INFO,
      headline: `${measure}: adverse excess (${f0(totalExcess)} claims across ${adverseLevels} of ${rows.length} levels) is ${severity === INFO ? "spread across many levels" : "concentrated in a few levels"} — top 3 levels hold ${top3Share != null ? pct(top3Share) : "—"} of it; Gini ${f3(g)}${per.length ? `; largest: ${per[0][1]} (${per[0][0]}) at ${f0(per[0][2])} claims` : ""}.`,
      statistics: {
        total_excess_claims: num(totalExcess, 1), levels: rows.length,
        gini_of_excess: num(g, 4), top3_share: num(top3Share, 4),
        largest_level: per.length ? per[0][1] : null,
        largest_level_dimension: per.length ? per[0][0] : null,
        largest_level_excess: per.length ? num(per[0][2], 1) : null,
        adverse_levels: adverseLevels,
        top_levels: per.slice(0, 3).map((o) => ({ dimension: o[0], level: o[1], excess: num(o[2], 1) })),
        claims_total: num(rows.reduce((a, r) => a + nz(r.ClaimCount), 0), 1),
        expected_claims_total: num(rows.reduce((a, r) => a + nz(r.ExpectedClaims), 0), 1),
        favourable_deviation_claims: num(-favTotal, 1),
      },
      method: `Gini and top-3 share of the positive part of (claims − expected) across the ${rows.length} factor levels screened for the line. A high share means the adverse deviation sits in a few named levels; a low share means it is everywhere (a basis problem, not a level problem).`,
      evidence: ["ae_by_factor"], kind: KIND_DESCRIPTIVE, tests_run: 0,
      size: { excess_claims: num(totalExcess, 1), share_of_expected: null, exposure: null, exposure_unit: exposureUnit(measure), money: null, money_basis: "" },
      // d70's detail: every level's excess, biggest first, with the running share the
      // steep-flat/ shallow judgement is made from.
      detail: (() => {
        const lv = rows.map((r) => {
          const ex = nz(r.ClaimCount) - nz(r.ExpectedClaims);
          return { dim: asFactorNone(r.Dimension), lvl: String(r.Level), ex, claims: nz(r.ClaimCount),
            expected: nz(r.ExpectedClaims), py: nz(r.PersonYears), z: nz(r.CredibilityZ) };
        }).sort((a, b) => b.ex - a.ex);
        let cum = 0;
        const drows = lv.map((d) => {
          cum += Math.max(0, d.ex);
          return { level: `${d.dim} = ${d.lvl}`, excess_claims: num(Math.max(0, d.ex), 1), deviation_claims: num(d.ex, 1),
            cumulative_share: totalExcess > 0 ? num(cum / totalExcess, 4) : null,
            claims: num(d.claims, 1), expected_claims: num(d.expected, 1),
            person_years: num(d.py, 1), credibility_z: num(d.z, 3) };
        });
        return { source: "ae_by_factor", columns: CONCENTRATION_COLS, rows: drows.slice(0, MAX_EVIDENCE_ROWS),
          rows_total: drows.length,
          plot: { kind: "pareto", x: "level", x_label: "Factor level", y: { key: "excess_claims", label: "Excess claims" }, cumulative: "cumulative_share", y_unit: "excess claims" },
          note: "Bars are each level's excess over expectation; a steep line that flattens early is concentration and a shallow line is a basis problem." };
      })(),
    }));
  }
  return out;
}

function d80Recovery(ctx) {
  const out = [];
  const alpha = ctx.alpha, strong = materialLevel(alpha);
  const EXPOSURE_UNIT = "disabled claim-years";
  const rows = rowsOf(ctx.store, "recovery_summary");
  if (!rows.length || !covers(ctx, RECOVERY)) return out;
  const row = rows[0];
  const claims = nz(row.ClaimCount), expected = nz(row.ExpectedClaims), ae = nz(row.AERatio);
  const lower = nz(row.LowerCI), upper = nz(row.UpperCI), exposure = nz(row.PersonYears);
  const phi = phiFor(ctx, RECOVERY);
  const tst = oneSampleTestWithPhi(claims, expected, phi);
  const pValue = tst.pValue;
  const [lq, uq] = dispersionWidenedInterval(ae, lower, upper, phi);
  const excludes = ciExcludesParity(lq, uq);
  const agrees = intervalAgreesWithTest(lq, uq, pValue, alpha);
  const direction = ae > 1 ? "slower than assumed" : ae < 1 ? "faster than assumed" : "on assumption";
  let severity, verdict;
  if (agrees == null) { severity = INFO; verdict = "not measurable at this confidence"; }
  else if (agrees === false) { severity = WATCH; verdict = `the ${pct(ctx.confidence, 0)} interval and the significance test disagree, so no verdict is offered`; }
  else if (pValue < strong) { severity = MATERIAL; verdict = `materially ${direction}`; }
  else if (pValue < alpha) { severity = WATCH; verdict = `${direction} at the ${pct(ctx.confidence, 0)} level`; }
  else { severity = INFO; verdict = "consistent with the assumed curves"; }
  out.push(F({
    id: "recovery|overall", detector: "recovery", subject: "IP termination", measure: RECOVERY,
    severity,
    headline: `IP termination is running at ${f3(ae)}× the assumed recovery curves (${f0(claims)} terminations against ${f0(expected)} expected over ${fixedStr(exposure, 1)} ${EXPOSURE_UNIT}), which is ${verdict}; ${pct(ctx.confidence, 0)} interval ${f3(lq)}–${f3(uq)}, p=${g4(pValue)}. The book is ${s0(claims - expected)} terminations off the assumed curves.`,
    statistics: {
      ae: num(ae, 4), lower_ci: num(lq, 4), upper_ci: num(uq, 4), dispersion_phi: num(phi, 3),
      terminations: num(claims, 1), expected_terminations: num(expected, 1),
      disabled_claim_years: num(exposure, 2),
      observed_rate: num(row.ObservedRate, 4), assumption_rate: num(row.AssumptionRate, 4),
      deviance: num(tst.chiSquared, 2), p_value: num(pValue, 6),
      exposure_unit: EXPOSURE_UNIT, alpha: num(alpha, 6),
      credibility_z: num(row.CredibilityZ, 4), weighted_ae: num(row.WeightedAE, 4),
      excess_claims: num(claims - expected, 1),
      interval_excludes_parity: excludes == null ? null : Boolean(excludes),
      interval_and_test_agree: agrees == null ? null : Boolean(agrees),
      duplicates: "level|IP Termination",
    },
    method: `Poisson deviance test of A/E = 1 on monthly disabled-claim cells priced against the bundle's assumed recovery curves; exposure is claim-years. This is the recovery-basis restatement of the whole-window level finding (duplicates level|IP Termination), asked of the recovery frames rather than the incidence ones. ${pct(ctx.confidence, 0)} Byar interval; no significance verdict is offered unless the interval and the test agree.`,
    evidence: ["recovery_summary"], kind: KIND_TEST, tests_run: 1,
    size: { excess_claims: num(claims - expected, 1), share_of_expected: expected > 0 ? num(Math.abs(claims - expected) / expected, 4) : null, exposure: num(exposure, 1), exposure_unit: EXPOSURE_UNIT, money: null, money_basis: "" },
    cross_check: agrees == null ? null : Boolean(agrees),
    // d80's whole-window detail: the A/E point with its widened interval as a whisker.
    detail: { source: "recovery_summary", columns: RECOVERY_SUM_COLS,
      rows: [{ line: "IP termination", ae: num(ae, 4), lower_ci: num(lq, 4), upper_ci: num(uq, 4),
        terminations: num(claims, 1), expected_terminations: num(expected, 1),
        disabled_claim_years: num(exposure, 2), credibility_z: num(row.CredibilityZ, 4),
        weighted_ae: num(row.WeightedAE, 4) }],
      rows_total: 1,
      plot: { kind: "interval", x: "line", y: { key: "ae", label: "IP termination A/E with its interval" },
        band: { lower: "lower_ci", upper: "upper_ci" }, reference_y: 1.0, y_unit: "A/E" },
      note: `The dot is the whole-window A/E, the whisker its ${pct(ctx.confidence, 0)} interval, the dotted line parity at 1.000. This finding restates what the level finding says about the same line, computed on the recovery basis.` },
  }));
  const lp = linePath(ctx.store, RECOVERY);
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
      id: "recovery|path", detector: "recovery", subject: "IP termination trend", measure: RECOVERY,
      severity: INFO, found: significant,
      headline: `IP termination's A/E path is ${significant ? `trending ${drift >= 0 ? "up" : "down"} by ${pct(Math.abs(drift), 0)} across ${slope.years} years` : "flat across the window"} (Mann–Kendall p=${g4(mk ? mk.pValue : 1)}).`,
      statistics: {
        slope_per_year: num(slope.slopePerYear, 5), slope_lower: num(slope.slopeLower, 5),
        slope_upper: num(slope.slopeUpper, 5), total_change: num(drift, 4),
        mann_kendall_tau: mk ? num(mk.tau, 4) : null, mann_kendall_p: mk ? num(mk.pValue, 6) : null,
        years_observed: slope.years, alpha: num(alpha, 6), significant: Boolean(significant),
        years_used: slope.years, years_dropped_by_min_cohort: 0,
        terminations_window: num(lp.claims.reduce((a, b) => a + b, 0), 1),
        expected_window: num(lp.expected.reduce((a, b) => a + b, 0), 1),
        disabled_claim_years: num(exposure, 2),
        sensitive_years: pathSens.sensitiveYears || [],
        worst_year: pathSens.worstYear != null ? Math.trunc(pathSens.worstYear) : null,
        worst_year_p: pathSens.worstP != null ? num(pathSens.worstP, 6) : null,
      },
      method: "Theil–Sen robust slope of the recovery A/E path with its distribution-free interval, corroborated by tie-corrected Mann–Kendall on the same yearly ratios.",
      evidence: ["recovery_by_year"], kind: KIND_TEST, tests_run: 1,
      // d80's path detail: the recovery year path with each year's own Byar interval band.
      detail: (() => {
        const byYear = rowsOf(ctx.store, "recovery_by_year");
        const ci = new Map(byYear.map((r) => [Math.trunc(nz(r.Year)), r]));
        const rows = lp.years.map((y, i) => {
          const src = ci.get(Math.trunc(y)) || {};
          return { year: Math.trunc(y), ae: num(lp.expected[i] > 0 ? lp.claims[i] / lp.expected[i] : NaN, 4),
            lower_ci: num(src.LowerCI, 4), upper_ci: num(src.UpperCI, 4),
            terminations: num(lp.claims[i], 1), expected_terminations: num(lp.expected[i], 1),
            disabled_claim_years: num(src.PersonYears, 1) };
        }).filter((r) => r.ae != null).slice(0, MAX_EVIDENCE_ROWS);
        return { source: "recovery_by_year", columns: RECOVERY_YEAR_COLS, rows, rows_total: rows.length,
          plot: { kind: "series", x: "year", y: { key: "ae", label: "Recovery A/E by year" }, band: { lower: "lower_ci", upper: "upper_ci" }, reference_y: 1.0, y_unit: "A/E" },
          note: "The shaded band is each year's own Byar interval, not the trend interval; wide bands mean a thin year, not a wild one." };
      })(),
    }));
  }
  {
    let byFactor = rowsOf(ctx.store, "recovery_by_factor");
    if (byFactor.length) {
      let diagnosis = byFactor.filter((r) => String(r.Dimension) === "Diagnosis");
      if (!diagnosis.length) diagnosis = byFactor;
      let usable = diagnosis.filter((r) => r.MeetsMinCohort !== false);
      if (!usable.length) usable = diagnosis;
      const phi2 = phiFor(ctx, RECOVERY);
      const screened = [];
      for (const r of usable) {
        const claims = nz(r.ClaimCount), expected = nz(r.ExpectedClaims);
        if (!(expected > 0)) continue;
        const t = oneSampleTestWithPhi(claims, expected, phi2);
        const ae = claims / expected;
        const z = nz(r.CredibilityZ);
        screened.push({
          level: String(r.Level), ae, claims, expected,
          lower: r.LowerCI, upper: r.UpperCI,
          dev: t.chiSquared, p: t.pValue, z,
          weightedAe: r.WeightedAE == null ? null : num(r.WeightedAE, 4),
          exposure: nz(r.PersonYears),
          score: Math.abs(ae - 1) * Math.max(z, 0.05),
        });
      }
      if (screened.length) {
        let worst = screened[0];
        for (const it of screened) if (it.score > worst.score) worst = it;
        const screenedCount = screened.length;
        const bonf = Math.min(1.0, worst.p * screenedCount);
        const severity = worst.p < strong ? MATERIAL : worst.p < alpha ? WATCH : INFO;
        out.push(F({
          id: "recovery|diagnosis", detector: "recovery",
          subject: `IP termination \u00b7 Diagnosis = ${worst.level}`, measure: RECOVERY,
          severity, found: severity !== INFO,
          headline: `The recovery assumption is keyed on diagnosis, and the widest gap is \u2018${worst.level}\u2019 at ${f3(worst.ae)}\u00d7 on ${f0(worst.claims)} terminations vs ${f0(worst.expected)} expected over ${fixedStr(worst.exposure, 1)} disabled claim-years (p=${g4(worst.p)}), the worst of ${screenedCount} diagnoses screened.`,
          statistics: {
            diagnosis: worst.level, ae: num(worst.ae, 4),
            terminations: num(worst.claims, 1), expected_terminations: num(worst.expected, 1),
            p_value: tightP(worst.p), diagnoses_observed: usable.length, alpha: num(alpha, 6),
            deviance: num(worst.dev, 2), disabled_claim_years: num(worst.exposure, 2),
            credibility_z: num(worst.z, 4), weighted_ae: worst.weightedAe,
            excess_claims: num(worst.claims - worst.expected, 1),
            levels_screened: screenedCount, p_value_bonferroni: tightP(bonf),
          },
          method: `Per-diagnosis Poisson deviance on the recovery cells, ranked by |A/E \u2212 1| \u00d7 credibility; Diagnosis has an expected side only for recovery, because that is where the assumption is keyed on it. ${screenedCount} diagnoses were tested at \u03b1=${alpha}, so this is ${screenedCount} chances to find a worst one: the Bonferroni-adjusted p is shown beside the raw one and every diagnosis screened is in the table, with its exposure, so a gap on four terminations is not mistaken for one on four hundred.`,
          evidence: ["recovery_by_factor"], kind: KIND_TEST, tests_run: screenedCount,
          size: { excess_claims: num(worst.claims - worst.expected, 1), share_of_expected: worst.expected > 0 ? num(Math.abs(worst.claims - worst.expected) / worst.expected, 4) : null, exposure: num(worst.exposure, 1), exposure_unit: EXPOSURE_UNIT, money: null, money_basis: "" },
          // d80's diagnosis detail: every diagnosis the assumed curves are keyed on,
          // ordered by how far it is off 1.000, exposure beside every bar.
          detail: { source: "recovery_by_factor", columns: DIAGNOSIS_COLS,
            rows: screened.slice().sort((a, b) => Math.abs(b.ae - 1) - Math.abs(a.ae - 1)).slice(0, MAX_EVIDENCE_ROWS).map((d) => ({
              diagnosis: d.level, ae: num(d.ae, 4), lower_ci: num(d.lower, 4), upper_ci: num(d.upper, 4),
              terminations: num(d.claims, 1), expected_terminations: num(d.expected, 1),
              disabled_claim_years: num(d.exposure, 2), deviance: num(d.dev, 2), credibility_z: num(d.z, 4),
            })),
            rows_total: screened.length,
            plot: { kind: "bars", x: "diagnosis", y: { key: "ae", label: "Recovery A/E by diagnosis" }, reference_y: 1.0, y_unit: "A/E" },
            note: "Every diagnosis the assumed curves are keyed on, ordered by how far it is off 1.000; the dotted line is parity." },
        }));
      }
    }
  }
  return out;
}

function dA0Coverage(ctx) {
  const out = [];
  for (const r of (ctx.store.assumption_coverage || [])) {
    const measure = String(r.Benefit);
    if (!covers(ctx, measure)) continue;
    const personYears = nz(r.PersonYears);
    const outsideAge = nz(r.AgeOutsideTablePersonYears);
    const unmatched = nz(r.OccupationUnmatchedPersonYears);
    const off = outsideAge + unmatched;
    const onTable = Math.max(0.0, personYears - off);
    const share = personYears > 0 ? off / personYears : 0.0;
    const clamped = Boolean(r.AgesClampedRatherThanDefaulted);
    const severity = share >= 0.5 ? MATERIAL : share >= 0.2 ? WATCH : INFO;
    const handling = clamped ? "clamped to the table edge" : "defaulted outside the table";
    const reading = share < 0.01 ? "priced almost entirely from the tables" : share < 0.2 ? "mostly table-priced with a small defaulted remainder" : "heavily reliant on defaults outside the tables";
    out.push(F({
      id: `coverage|${measure}`, detector: "coverage",
      subject: `${measure} pricing coverage`, measure, severity, kind: KIND_CAVEAT, tests_run: 0,
      headline: `${measure}: ${fixedStr(share * 100, 2)}% of ${f0(personYears)} person-years could not be priced directly from the tables (${f0(outsideAge)} person-years outside the age table, ${f0(unmatched)} with no occupation multiplier), handled by ${handling} — so Expected is ${reading}.`,
      statistics: {
        person_years: num(personYears, 1), person_years_on_table: num(onTable, 1),
        person_years_outside_age_table: num(outsideAge, 1),
        person_years_occupation_unmatched: num(unmatched, 1),
        person_years_off_table: num(off, 1), share_off_table: num(share, 6),
        ages_clamped: clamped,
      },
      method: "Coverage recorded during pricing by transform_00_ae: person-years whose attained age or occupation fell outside the bundle's Layer-B tables. The share is exposure-weighted, not Expected-weighted — this frame cannot say how much of the Expected claim count the clamping moved, and the two are not the same number.",
      evidence: ["assumption_coverage"],
      // dA0's detail: where the exposure was actually priced from, as three bars.
      detail: { source: "assumption_coverage", columns: COVERAGE_COLS, rows_total: 3,
        rows: [
          { basis: "On the tables", person_years: num(onTable, 1), share: personYears > 0 ? num(onTable / personYears, 4) : null },
          { basis: "Outside the age table (clamped)", person_years: num(outsideAge, 1), share: personYears > 0 ? num(outsideAge / personYears, 4) : null },
          { basis: "No occupation multiplier", person_years: num(unmatched, 1), share: personYears > 0 ? num(unmatched / personYears, 4) : null },
        ],
        plot: { kind: "bars", x: "basis", x_label: "How the exposure was priced", y: { key: "person_years", label: "Person-years" }, y_unit: "person-years" },
        note: "This is about the pricing tables, not the experience. An A/E with a large clamped share is weaker evidence about the underlying mortality than the same ratio priced entirely on-table." },
    }));
  }
  return out;
}

const DETECTORS = [
  ["level", "Poisson deviance test of the whole-window A/E against 1.0, divided by the line's measured dispersion and judged against the line's own simulated null.", d00Level],
  ["trend", "Theil–Sen + Mann–Kendall robust trend of the yearly A/E, judged against the line's own quiet-book null.", d10Trend],
  ["shape", "Contest of flat / drift / step / shock (each with and without extra line noise) on the A/E path, winner graded against the line's shapeless-decade null.", d15Shape],
  ["changepoint", "Best single year-break deviance improvement, split-searched and judged against the line's quiet-book null.", d20Changepoint],
  ["factor_outlier", "Each factor level re-priced against its own line's year-by-year A/E (pocket) and graded against its seeded null.", d30FactorOutlier],
  ["evidence", "Interval-vs-disparity audit: is the counting-error interval narrower than the line's own noise supports?", d40Evidence],
  ["hypothesis", "Within-year cell-shape goodness of fit conditioned on year totals, judged against 1,000 Poisson re-draws of the line's own expectation.", d50Hypothesis],
  ["period_shift", "First-half vs second-half pooled deviance test at the fixed midpoint, judged against the line's own null.", d60PeriodShift],
  ["concentration", "Gini and top-5 share of adverse per-level excess across factor levels.", d70Concentration],
  ["recovery", "Recovery line: whole-window test or robust drift of the termination A/E against the straight-line assumption.", d80Recovery],
  ["coverage", "Share of claims inside the priced assumption grid (what the statistics can speak for).", dA0Coverage],
];

// ===================================================================== engine
export function runStatEngine(frames, cfg, scope = "All") {
  const t0 = Date.now();
  const ctx = makeContext(frames, cfg || {}, scope);
  const alpha = alphaFor(ctx.confidence);
  ctx.alpha = alpha;
  const findings = [];
  const errors = {};
  const ran = [];
  const timings = {};
  // dispersion first, before any detector asks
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
    } catch (e) { errors[id] = String(e && e.message ? e.message : e); }
    timings[id] = Date.now() - s;
  }
  const ownership = applyOwnership(findings, ctx);
  const familyAlphaMap = applyGates(findings, ctx);
  const testsRun = findings.reduce((a, f) => a + Math.max(1, f.tests_run || 1), 0);
  const counts = { info: 0, watch: 0, material: 0 };
  for (const f of findings) counts[f.finalSeverity || f.severity] = (counts[f.finalSeverity || f.severity] || 0) + 1;
  const created = new Date().toISOString().replace("T", " ").slice(0, 19);
  const reportKey = `stat_screen|${ctx.fingerprint || "js"}|${hashKey(ctx, cfg)}`;
  const banner = {
    scope, factor: FACTOR_NONE, confidence_level: ctx.confidence, alpha: num(alpha, 6),
    created, duration_ms: Date.now() - t0, key: reportKey,
    tests_run: testsRun, expected_by_chance: pyRound(testsRun * alpha, 1),
    counts, detectors_run: ran, detectors_ran_count: ran.length,
    detector_errors: errors, family_alpha: familyAlphaMap, n_findings: findings.length,
  };
  const calibration = {};
  for (const [k, c] of ctx.calibration) {
    calibration[k] = {
      line: c.line, test: c.test, statistic: c.statistic,
      watch_floor_5pct: num(c.watchFloor, 3), material_floor_1e3: num(c.materialFloor, 3),
      null_max: num(c.maximum, 3), observed: num(c.observed, 3), draws: c.draws,
      years: c.years, phi: num(c.phi, 3), note: c.note, calibrated: c.calibrated,
    };
  }
  const dispersionOut = {};
  for (const [k, d] of Object.entries(ctx.dispersion)) dispersionOut[k] = d;
  const report = {
    findings, banner, testsRun, familyAlpha: familyAlphaMap,
    detectorsRun: ran.length, reportKey,
    dispersion: dispersionOut, dispersionNote: summariseDispersion(ctx.dispersion),
    calibration, calibrationNote: summariseCalibration(ctx.calibration),
    materiality: {}, materialityNote: "", ownership, ownershipNote: "",
    detectorRun: ran, detectorErrors: errors, detectorMs: timings,
    forPrompt: (s) => formatFindingsPack(report, s),
  };
  return report;
}
function hashKey(ctx, cfg) {
  let h = 2166136261;
  const s = `${ctx.scope}|${JSON.stringify(cfg || {})}|${METHOD_VERSION}`;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
  return h.toString(16).padStart(8, "0") + "00000000";
}

// ------------------------------------------------- findings pack (SPEC §F.6)
const _SCOPE_SEVERITIES = { all: null, "material+watch": [MATERIAL, WATCH], material: [MATERIAL] };
export function formatFindingsPack(report, scope = "all") {
  const findings = Array.isArray(report.findings) ? report.findings : [];
  const banner = report.banner || {};
  const lines = [];
  if (report.dispersionNote) lines.push(`dispersion, what each deviance was divided by: ${report.dispersionNote}`);
  lines.push(`one claim per line: the level card carries the whole-window verdict; shape owns timing when it names a later window; factor-level pockets answer "off its own line", not "off pricing"`);
  lines.push(`materiality gates: pocket claims must reach ${MIN_POCKET_CLAIMS} conditioned claims and ${pct(MIN_POCKET_SHARE)} of the line; watch requires ${pyG(WATCH_LINE_BUDGET)} of the line's tests to support it`);
  lines.push(`null-calibrated floors: ${report.calibrationNote}`);
  const allowed = _SCOPE_SEVERITIES[scope] === undefined ? null : _SCOPE_SEVERITIES[scope];
  for (const f of findings) {
    // Python render_text filters and prints the RAW severity; the final (damped) one is a
    // presentation grade for screens, not the model's citable line. And the line carries
    // the finding id — without `id=` the model invents citation tokens ("MATERIAL tes IP",
    // "CALCULATED FINDING tes IP") that never resolve twice, and consensus cannot group.
    if (allowed && !allowed.includes(f.severity)) continue;
    const stats = Object.entries(f.statistics || {}).map(([k, v]) => `${k}=${pyNumRepr(v)}`).join(", ");
    lines.push(`- id=${f.id} kind=${f.kind || KIND_TEST} severity=${f.severity} subject=${f.subject || "?"} headline=${f.headline || ""}${stats ? ` | ${stats}` : ""}`);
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
