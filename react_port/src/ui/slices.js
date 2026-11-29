// slices.js — store slicing helpers (port of pipeline/helpers/_measure.py view layer).
export const ALL = "All";
export const RECOVERY = "IP Termination";
export const BENEFITS = ["Death", "CI", "TPD", "IP"];
export const MEASURES = [...BENEFITS, RECOVERY];
export const LABELS = {
  Death: "Death", CI: "Trauma / CI", TPD: "TPD", IP: "Income Protection",
  [RECOVERY]: "IP termination", [ALL]: "All measures",
};
export const COLORS = {
  Death: "#7d8ea1", CI: "#c96a6e", TPD: "#6f92c8", IP: "#5fa579",
  [RECOVERY]: "#d98b52", [ALL]: "#9b8cff",
};
export const measureLabel = (m) => LABELS[m] || m;

export const FACTOR_NONE = "No factor";
export const FACTOR_CANON = {
  Gender: "Gender", "Occupation Class": "OccupationClass", "Smoker Status": "SmokerStatus",
  State: "State", "Distribution Channel": "DistributionChannel", "Premium Type": "PremiumType",
  "Inside Super": "InsideSuper", Diagnosis: "PrimaryDiagnosisCategory",
};
export const FACTOR_OPTIONS = (hasRecovery) =>
  [FACTOR_NONE, "Gender", "Occupation Class", "Smoker Status", "State",
    "Distribution Channel", "Premium Type", "Inside Super", ...(hasRecovery ? ["Diagnosis"] : [])];

export const isRecovery = (scope) => scope === RECOVERY;
export const benefitsInScope = (scope) =>
  scope === ALL ? BENEFITS : isRecovery(scope) ? [] : [scope];

/** Order comparator: BENEFITS order first, extras by name (order_benefit analogue). */
export function benefitOrder(b) {
  const i = BENEFITS.indexOf(b);
  return i >= 0 ? i : BENEFITS.length + (b || "").charCodeAt(0) / 1000;
}
export function sortRows(rows, keys) {
  return [...rows].sort((a, b) => {
    for (const k of keys) {
      const av = a[k], bv = b[k];
      const c = typeof av === "number" && typeof bv === "number" ? av - bv
        : String(av) < String(bv) ? -1 : String(av) > String(bv) ? 1 : 0;
      if (c) return c;
    }
    return benefitOrder(a.Benefit) - benefitOrder(b.Benefit);
  });
}

const withMeasure = (rows) => rows.map((r) => ({ ...r, Measure: measureLabel(r.Benefit) }));

const byB = (a, b) => benefitOrder(a.Benefit) - benefitOrder(b.Benefit);
function orderB(rows) {
  return [...rows].sort((a, b) => benefitOrder(a.Benefit) - benefitOrder(b.Benefit));
}

export function summaryFor(store, scope) {
  const rows = [...store.frames.ae_summary, ...store.frames.recovery_summary];
  return orderB(withMeasure(scope === ALL ? rows : rows.filter((r) => r.Benefit === scope)));
}

export function byYearFor(store, scope) {
  const rows = [...store.frames.ae_by_year, ...store.frames.recovery_by_year];
  const kept = scope === ALL ? rows : rows.filter((r) => r.Benefit === scope);
  return orderB(withMeasure(kept));
}

export function byFactorFor(store, scope, factor) {
  const rows = [...store.frames.ae_by_factor, ...store.frames.recovery_by_factor]
    .filter((r) => r.Dimension === factor);
  const kept = scope === ALL ? rows : rows.filter((r) => r.Benefit === scope);
  return orderB(withMeasure(kept));
}

export function byFactorYearFor(store, scope, factor) {
  const rows = [...store.frames.ae_by_factor_year, ...store.frames.recovery_by_factor_year]
    .filter((r) => r.Dimension === factor);
  const kept = scope === ALL ? rows : rows.filter((r) => r.Benefit === scope);
  return orderB(withMeasure(kept));
}

/** Provenance caption text parts (scope_caption). */
export function scopeParts(store, scope) {
  const meta = store.bundle.meta || {};
  const controls = Object.entries(meta.controls || {}).filter(([, v]) => v && v.length);
  return {
    scope: measureLabel(scope),
    fingerprint: meta.fingerprint || "?",
    start: meta.study_start, end: meta.study_end,
    basis: meta.expected_basis || "unknown",
    controls: controls.map(([k, v]) => `${k} (${v.length})`).join(", "),
  };
}
export function fmtScopeHTML(p) {
  return `Scope: <b>${p.scope}</b> · bundle <span class="fp">${p.fingerprint}</span> · ${p.start} → ${p.end} · expected basis: ${p.basis}${p.controls ? ` · controls: ${p.controls}` : ""}`;
}
