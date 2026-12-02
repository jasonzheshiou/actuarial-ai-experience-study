// demo.js — runtime demo mode. Model actions (Generate recommendations, Ask, Build
// report) replay the results already recorded in the record instead of calling the
// endpoint. The live call paths in core/llm.js stay untouched — demo mode only
// decides, at each action, whether to ask the model or reread the record.
// Toggle: the checkbox in the endpoint box, or append ?demo=1 to the URL so a demo
// is one link; the choice persists in localStorage.
import React, { useEffect, useState } from "react";

const KEY = "eid.demo";
let cached = null;

export function demoOn() {
  if (cached === null) {
    const urlOn = /[?&]demo=1\b/.test(window.location.search);
    let stored = false;
    try { stored = localStorage.getItem(KEY) === "1"; } catch { stored = false; }
    cached = urlOn || stored;
    try { localStorage.setItem(KEY, cached ? "1" : "0"); } catch { /* private mode */ }
  }
  return cached;
}

export function setDemo(on) {
  cached = on;
  try { localStorage.setItem(KEY, on ? "1" : "0"); } catch { /* private mode */ }
  window.dispatchEvent(new Event("eid-demo"));
}

export function useDemo() {
  const [on, setOn] = useState(demoOn);
  useEffect(() => {
    const f = () => setOn(demoOn());
    window.addEventListener("eid-demo", f);
    return () => window.removeEventListener("eid-demo", f);
  }, []);
  return on;
}
