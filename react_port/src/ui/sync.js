// sync.js — mirrors this browser's eid.* results to the dev server's shared snapshot
// and hydrates from it on boot, so "refresh the page" (or open a fresh browser on
// this box) finds the previous results waiting instead of an empty screen.
// localStorage stays the working store: the server is a durable mirror, and every
// network path here fails silently back to localStorage-only (file://, offline, uismoke).
const SYNCAT = "eid.syncat"; // key -> last write stamp this browser knows about
const PUSH_EVERY = 1200; // ms debounce after the last save

const stamp = () => { try { return JSON.parse(localStorage.getItem(SYNCAT)) || {}; } catch { return {}; } };
const writeStamp = (m) => { try { localStorage.setItem(SYNCAT, JSON.stringify(m)); } catch { /* ignore */ } };

const localKeys = () => {
  const out = [];
  try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (k && k.startsWith("eid.") && k !== SYNCAT) out.push(k); } } catch { /* ignore */ }
  return out;
};

const canFetch = () => typeof fetch === "function" && typeof location !== "undefined" && /^https?:/.test(location.protocol);

/** Called once before the app mounts: adopt any server key newer than what we hold. */
export async function hydrateFromServer(timeoutMs = 2500) {
  if (!canFetch()) return false;
  try {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), timeoutMs);
    const r = await fetch("/__eid-state", { cache: "no-store", signal: ctl.signal });
    clearTimeout(t);
    if (!r.ok) return false;
    const s = await r.json();
    if (!s || !s.keys) return false;
    const mine = stamp();
    let adopted = 0;
    for (const [k, at] of Object.entries(s.at || {})) {
      if (!k.startsWith("eid.") || k === SYNCAT) continue;
      if ((mine[k] || 0) >= at) continue; // ours is same-or-newer
      try {
        localStorage.setItem(k, JSON.stringify(s.keys[k]));
        mine[k] = at; adopted++;
      } catch { /* quota — keep going */ }
    }
    // Keys we hold that the server has never seen: claim them now so the first push
    // from a pre-sync browser doesn't stamp 0 and get refused.
    let claimed = false;
    const now = Date.now();
    for (const k of localKeys()) if (!mine[k]) { mine[k] = now; claimed = true; }
    if (adopted || claimed) writeStamp(mine);
    return adopted > 0;
  } catch {
    return false;
  }
}

/** persist.js calls this after any successful eid.* save. */
export function touched(key) {
  if (!key || !key.startsWith("eid.") || key === SYNCAT) return;
  const mine = stamp();
  mine[key] = Date.now();
  writeStamp(mine);
  schedulePush();
}

let timer = null;
function schedulePush() {
  if (!canFetch()) return;
  if (timer) clearTimeout(timer);
  timer = setTimeout(pushNow, PUSH_EVERY);
}

/** Push every local key with its newest stamp; the server keeps the winner per key. */
export async function pushNow() {
  timer = null;
  if (!canFetch()) return;
  try {
    const mine = stamp();
    const keys = {}, at = {};
    const present = new Set(localKeys());
    for (const k of present) {
      try {
        keys[k] = JSON.parse(localStorage.getItem(k));
        at[k] = mine[k] || (mine[k] = Date.now());
      } catch { /* skip malformed */ }
    }
    // Keys this browser used to hold and has since dropped (purge, Forget records):
    // announce the deletion so the mirror does not resurrect them on the next load.
    for (const k of Object.keys(mine)) if (!present.has(k)) { keys[k] = null; at[k] = mine[k]; delete mine[k]; }
    writeStamp(mine);
    const r = await fetch("/__eid-state", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ keys, at }) });
    if (!r.ok && typeof console !== "undefined") console.warn("eid state mirror refused:", r.status);
  } catch {
    /* offline — localStorage still holds everything */
  }
}
