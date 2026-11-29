// persist.js — localStorage JSON cache with the safety net on: a quota exception or a
// malformed entry degrades to "nothing cached" rather than a broken page. This is the
// same storage the controls and the sidebar already use; results join it here.
// Every successful write (and every drop) is mirrored to the dev server by sync.js so
// results outlive the browser that made them; both hooks are inert without a server.
import { touched } from "./sync.js";

export function loadJSON(key, fallback) {
  try {
    const v = JSON.parse(localStorage.getItem(key));
    return v === null || v === undefined ? fallback : v;
  } catch {
    return fallback;
  }
}

export function saveJSON(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    touched(key);
    return true;
  } catch {
    return false; // quota exceeded, private mode — caching off, app unaffected
  }
}

export function dropJSON(key) {
  try {
    localStorage.removeItem(key);
    touched(key); // announced as a deletion on the next mirror push
  } catch {
    /* ignore */
  }
}
