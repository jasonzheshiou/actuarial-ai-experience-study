// knowledge.js — the reviewer's curated set of insights, ported from
// pipeline/insights/_knowledge.py + slides/_knowledge_ui.py. Same contract: the
// Report Builder writes only what lives here, every entry is bound to the data it was
// curated against (new bundle bytes → a fresh empty knowledge base), and a second
// press takes an insight back out. The Streamlit build keeps this in its own SQLite
// file; the browser build keeps it in localStorage under `eid.knowledge`, keyed by
// the same identity idea: the bundle's content identity, not the view.
import { loadJSON, saveJSON } from "./persist.js";
import { useSyncExternalStore } from "react";

const KEY = "eid.knowledge";

export const STAT = "stat";
export const LLM = "llm";
/** A saved report — at most ONE per data snapshot, carrying every input hash. */
export const REPORT = "report";

let cache = null;
let snapshot = 0;
const listeners = new Set();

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

/** Re-render the calling component whenever the knowledge base changes. */
export function useKnowledge() {
  useSyncExternalStore(subscribe, () => snapshot, () => snapshot);
}

/**
 * data_identity(store) in the browser: the generator's source fingerprint stands in
 * for the SHA-256 of the file bytes (the embedded bundle IS those bytes) — kept as
 * bare 16 hex like the Python one, with the `fp:` fallback prefix preserved because
 * the panel tests it. No identity at all → "" and the panel says so.
 */
export function dataIdentity(bundle) {
  const meta = (bundle && bundle.meta) || {};
  const fingerprint = String(meta.fingerprint || "");
  const content = String(meta.source_fingerprint || "");
  return {
    dataSha: content || (fingerprint ? `fp:${fingerprint}` : ""),
    fingerprint,
  };
}

export function entries(kind, dataSha) {
  const list = (all()[dataSha] || []).slice();
  return kind ? list.filter((e) => e.kind === kind) : list;
}

export function has(kind, ref, dataSha) {
  return (all()[dataSha] || []).some((e) => e.kind === kind && e.ref === ref);
}

/** Verbatim from _knowledge_ui.py — the label is the state. */
export function toggleButtonLabel(known) {
  return known ? "✅ In the report — click to remove" : "📚 Add to report";
}

export function toggleHelp(known) {
  return known
    ? "This insight is in the report knowledge base for this data; the " +
      "Report Builder writes it. Click again to take it back out."
    : "Add this insight to the report knowledge base. The Report Builder " +
      "writes only what has been added here — nothing that was merely " +
      "calculated counts until you add it. The addition belongs to this " +
      "data snapshot: change the data and the knowledge base starts " +
      "fresh, associated with the new bytes.";
}

export function toggle(entry) {
  const { dataSha, kind, ref } = entry;
  const list = all();
  const arr = list[dataSha] || (list[dataSha] = []);
  const idx = arr.findIndex((e) => e.kind === kind && e.ref === ref);
  if (idx >= 0) {
    arr.splice(idx, 1);
  } else {
    arr.push({
      kind, ref,
      dataSha: undefined, // stored per-snapshot bucket; not duplicated inside the row
      scope: entry.scope || "", factor: entry.factor || "",
      subject: entry.subject || "", headline: entry.headline || "",
      matches: entry.matches || "",
      fingerprint: entry.fingerprint || "",
      created: new Date().toISOString(),
    });
  }
  if (!arr.length) delete list[dataSha];
  commit();
}

/** `_knowledge.remove(kind, ref, data_sha)` — take one curated insight back out. */
export function remove(kind, ref, dataSha) {
  const list = all();
  const arr = list[dataSha];
  if (!arr) return false;
  const idx = arr.findIndex((e) => e.kind === kind && e.ref === ref);
  if (idx < 0) return false;
  arr.splice(idx, 1);
  if (!arr.length) delete list[dataSha];
  commit();
  return true;
}

/** LLM refs are `analyst|rec-id` within a data snapshot (verbatim contract). */
export const llmRef = (analyst, id) => `${analyst}|${id}`;

/** The recorded proof that an advice entry is the same insight as a finding. */
export function adviceForFinding(findingId, dataSha) {
  return entries(LLM, dataSha).filter((e) =>
    String(e.matches || "").split(",").map((s) => s.trim()).filter(Boolean).includes(findingId));
}

export function removeEntries(dataSha) {
  const list = all();
  delete list[dataSha];
  commit();
}
