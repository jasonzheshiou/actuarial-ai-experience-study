// persist.js — localStorage JSON cache with the safety net on: a quota exception or a
// malformed entry degrades to "nothing cached" rather than a broken page. This is the
// same storage the controls and the sidebar already use; results join it here.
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
    return true;
  } catch {
    return false; // quota exceeded, private mode — caching off, app unaffected
  }
}

export function dropJSON(key) {
  try {
    localStorage.removeItem(key);
  } catch {
    /* ignore */
  }
}
