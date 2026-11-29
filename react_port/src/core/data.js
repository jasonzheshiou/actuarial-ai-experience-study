// data.js — decode the embedded sample bundle into columnar tables.
import { ungzip } from "pako";

export function b64ToBytes(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

export function decodeEmbedded(b64) {
  if (!b64) throw new Error("no embedded data");
  const bytes = ungzip(b64ToBytes(b64));
  const json = new TextDecoder("utf-8").decode(bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes));
  const raw = JSON.parse(json);
  return {
    meta: raw.meta,
    assumptions: raw.assumptions,
    actuarial: raw.actuarial || {},
    benchmarks: raw.benchmarks || {},
    exposure: tableFromColumnar(raw.exposure),
    claims: Object.fromEntries(
      Object.entries(raw.claims).map(([b, t]) => [b, tableFromColumnar(t)])
    ),
  };
}

/**
 * Tbl = { cols: {name: {vals: Array, dict: string[]|null}}, n }
 * vals: numbers for numeric columns, dictionary *codes* when dict != null.
 */
export function tableFromColumnar(enc) {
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

/** Decoded string value at row i of column name. */
export function sv(t, name, i) {
  const c = t.cols[name];
  if (!c) return "";
  return c.dict ? c.dict[c.vals[i]] : c.vals[i];
}
export function nv(t, name, i) {
  const c = t.cols[name];
  return c ? c.vals[i] : 0;
}

/** Array view of a column (codes if dict-encoded). */
export function col(t, name) { return t.cols[name]?.vals ?? []; }
export function dictOf(t, name) { return t.cols[name]?.dict ?? null; }

/** int YYYYMMDD → {y, m, d} */
export function ymd(v) {
  const y = Math.floor(v / 10000), m = Math.floor(v / 100) % 100, d = v % 100;
  return { y, m, d };
}
export function ymdInt(y, m, d) { return y * 10000 + (m || 1) * 100 + (d || 1); }
export function isoFromYmd(v) {
  if (!v) return "";
  const { y, m, d } = ymd(v);
  return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** Whole days between two int dates (UTC epoch based). */
const MS = 86400000;
export function dateToMs(v) { const { y, m, d } = ymd(v); return Date.UTC(y, (m || 1) - 1, d || 1); }
export function msToYmd(ms) {
  const dt = new Date(ms);
  return ymdInt(dt.getUTCFullYear(), dt.getUTCMonth() + 1, dt.getUTCDate());
}
export function daysBetween(a, b) { return Math.round((dateToMs(b) - dateToMs(a)) / MS); }
export function addDays(v, days) { return msToYmd(dateToMs(v) + days * MS); }

/** groupBy: keys → Map("a|b" → [indices]); also returns key strings. */
export function groupBy(t, keys) {
  const groups = new Map();
  const arrays = keys.map((k) => col(t, k));
  for (let i = 0; i < t.n; i++) {
    let key = "";
    for (let j = 0; j < keys.length; j++) key += (j ? "\u0001" : "") + arrays[j][i];
    let g = groups.get(key);
    if (!g) { g = []; groups.set(key, g); }
    g.push(i);
  }
  return groups;
}
