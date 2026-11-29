// stats.js — probability functions the pipeline needs, matching scipy values.
// Byar bounds use norm.ppf; goodness-of-fit uses the chi-square upper tail; the
// statistical screen detectors use the rest.

/** Standard normal quantile: bisection on the high-accuracy erf CDF (full double precision). */
export function normPpf(p) {
  if (p <= 0 || p >= 1) return p === 0 ? -Infinity : p === 1 ? Infinity : NaN;
  if (p === 0.5) return 0;
  const neg = p < 0.5;
  const pp = neg ? 1 - p : p;
  let lo = 0, hi = 1;
  while (normCdf(hi) < pp) hi *= 2;
  for (let i = 0; i < 60; i++) {
    const mid = (lo + hi) / 2;
    if (normCdf(mid) < pp) lo = mid; else hi = mid;
  }
  const q = (lo + hi) / 2;
  return neg ? -q : q;
}

/** One Newton correction using the high-accuracy erf cdf. */
function qRefine(q0, p) {
  const pdf = Math.exp(-q0 * q0 / 2) / Math.sqrt(2 * Math.PI);
  return q0 - (normCdf(q0) - p) / pdf;
}

export function normCdf(x) {
  return 0.5 * (1 + erf(x / Math.SQRT2));
}

/** High-accuracy erf via Machin's scaled series (|x| ≤ 6). */
export function erf(x) {
  if (!Number.isFinite(x)) return x > 0 ? 1 : x < 0 ? -1 : NaN;
  const s = Math.sign(x);
  x = Math.abs(x);
  if (x > 6) return s;
  let term = x, sum = x, pow2 = 1;
  for (let n = 1; n < 400; n++) {
    pow2 *= 2;
    term = (pow2 * Math.pow(x, 2 * n + 1)) / term_product(n);
    sum += term;
    if (Math.abs(term) < Math.abs(sum) * 1e-17) break;
  }
  return s * (2 / Math.sqrt(Math.PI)) * Math.exp(-x * x) * sum;
}
function term_product(n) { // 1·3·5·…·(2n+1)
  let p = 1;
  for (let k = 1; k <= n; k++) p *= 2 * k + 1;
  return p;
}

/** Lanczos log-gamma. */
export function lgamma(x) {
  const g = [76.18009172947146, -86.50532032941677, 24.01409824083091,
    -1.231739572450155, 0.1208650973866179e-2, -0.5395239384953e-5];
  let xx = x, y = x, tmp = x + 5.5;
  tmp -= (x + 0.5) * Math.log(tmp);
  let ser = 1.000000000190015;
  for (let j = 0; j < 6; j++) ser += g[j] / ++y;
  return -tmp + Math.log((2.5066282746310005 * ser) / xx);
}

/** Regularised upper incomplete gamma Q(a,x) = 1 - P(a,x). NR series + CF. */
export function gammpQ(a, x) {
  if (x < 0 || a <= 0) return NaN;
  if (x === 0) return 1;
  if (x < a + 1) return 1 - gammaPSer(a, x);
  return gammaQCF(a, x);
}
function gammaPSer(a, x) {
  const ITMAX = 200, EPS = 3e-14;
  let ap = a, sum = 1 / a, del = sum;
  for (let n = 0; n < ITMAX; n++) {
    ap++; del *= x / ap; sum += del;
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
    d = an * d + b; if (Math.abs(d) < FPMIN) d = FPMIN;
    c = b + an / c; if (Math.abs(c) < FPMIN) c = FPMIN;
    d = 1 / d;
    const del = d * c; h *= del;
    if (Math.abs(del - 1) < EPS) break;
  }
  return Math.exp(-x + a * Math.log(x) - lgamma(a)) * h;
}

/** chi2.sf — upper tail. */
export function chi2sf(x, k) {
  if (x <= 0) return 1;
  return gammpQ(k / 2, x / 2);
}
export function chi2cdf(x, k) { return 1 - chi2sf(x, k); }

/** chi2.ppf by bisection on the tail. */
export function chi2ppf(p, k) {
  let lo = 0, hi = Math.max(k * 4 + 100, 200);
  while (chi2sf(hi, k) > p) hi *= 2;
  for (let i = 0; i < 200; i++) {
    const mid = (lo + hi) / 2;
    if (chi2sf(mid, k) > p) lo = mid; else hi = mid;
  }
  return (lo + hi) / 2;
}

/** Student t survival (two-tail helpers) via incomplete beta. */
export function betacf(a, b, x) {
  const MAXIT = 300, EPS = 3e-14, FPMIN = 1e-300;
  let qab = a + b, qap = a + 1, qam = a - 1;
  let c = 1, d = 1 - qab * x / qap;
  if (Math.abs(d) < FPMIN) d = FPMIN;
  d = 1 / d; let h = d;
  for (let m = 1; m <= MAXIT; m++) {
    const m2 = 2 * m;
    let aa = m * (b - m) * x / ((qam + m2) * (a + m2));
    d = 1 + aa * d; if (Math.abs(d) < FPMIN) d = FPMIN;
    c = 1 + aa / c; if (Math.abs(c) < FPMIN) c = FPMIN;
    d = 1 / d; h *= d * c;
    aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2));
    d = 1 + aa * d; if (Math.abs(d) < FPMIN) d = FPMIN;
    c = 1 + aa / c; if (Math.abs(c) < FPMIN) c = FPMIN;
    d = 1 / d;
    const del = d * c; h *= del;
    if (Math.abs(del - 1) < EPS) break;
  }
  return h;
}
export function betai(a, b, x) {
  if (x <= 0) return 0;
  if (x >= 1) return 1;
  const bt = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log(1 - x));
  if (x < (a + 1) / (a + b + 2)) return bt * betacf(a, b, x) / a;
  return 1 - bt * betacf(b, a, 1 - x) / b;
}
/** Two-sided p for Student t. */
export function tSf2(t, df) { return betai(df / 2, 0.5, df / (df + t * t)); }

/** Poisson upper/lower exact tail for observed k against mean mu. */
export function poissonSf(k, mu) { // P(X > k)
  if (k < 0) return 1;
  // regularised upper gamma identity: P(X<=k) = Q(k+1, mu)  →  P(X>k) = P(k+1, mu)
  return 1 - gammpQ(k + 1, mu);
}
export function poissonCdf(k, mu) { return gammpQ(k + 1, mu); }

/** Two-sided mid-p Poisson test p-value (screen d00 uses poisson exact style). */
export function poissonTwoSidedP(obs, exp) {
  if (exp <= 0) return NaN;
  if (obs === exp) return 1;
  if (obs > exp) {
    const pUpper = 1 - poissonCdf(obs - 1, exp); // P(X >= obs)
    const pLower = poissonCdf(Math.floor(exp - (obs - exp)), exp); // mirror side
    return Math.min(1, 2 * Math.min(pUpper, pLower));
  }
  const pLower = poissonCdf(obs, exp); // P(X <= obs)
  const pUpper = 1 - poissonCdf(Math.ceil(exp + (exp - obs)) - 1, exp);
  return Math.min(1, 2 * Math.min(pLower, pUpper));
}

export function sum(a) { let s = 0; for (const v of a) s += v; return s; }
export function mean(a) { return a.length ? sum(a) / a.length : NaN; }
export function std(a) {
  const m = mean(a); let s = 0;
  for (const v of a) s += (v - m) * (v - m);
  return Math.sqrt(s / (a.length - 1));
}
