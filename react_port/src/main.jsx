// main.jsx — entry: decode the embedded sample bundle, mount the dashboard shell.
import { createRoot } from "react-dom/client";
import React, { useEffect, useState } from "react";
import { decodeEmbedded } from "./core/data.js";
import { hydrateFromServer } from "./ui/sync.js";
import { seedRecord } from "./core/seed.js";
import { App } from "./ui/App.jsx";

function Boot() {
  const [state, setState] = useState({ phase: "loading" });
  useEffect(() => {
    (async () => {
      try {
        // Adopt any previously run results (statistics, recommendations, knowledge
        // base, drafts) the server is holding before the first render reads storage.
        const [bundle] = await Promise.all([
          decodeEmbedded(window.__EID_DATA__ || ""),
          seedRecord().then(() => hydrateFromServer()),
        ]);
        setState({ phase: "ready", bundle });
      } catch (e) {
        setState({ phase: "error", error: String(e && e.stack || e) });
      }
    })();
  }, []);
  if (state.phase === "loading") return <div className="eid-root" style={{ padding: "3rem" }}><span className="eid-spin" /> loading the experience bundle…</div>;
  if (state.phase === "error") return <div className="eid-root" style={{ padding: "3rem" }}><div className="eid-box err"><div className="bt">Could not load the sample bundle</div><pre className="eid-pre">{state.error}</pre></div></div>;
  return <App bundle={state.bundle} />;
}

const rootEl = document.getElementById("eid-root");
rootEl.classList.add("eid-root");
createRoot(rootEl).render(<Boot />);
