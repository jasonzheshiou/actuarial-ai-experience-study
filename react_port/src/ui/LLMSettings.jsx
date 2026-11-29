// LLMSettings.jsx — the OpenAI-compatible endpoint box shared by the LLM slides.
import React from "react";
import { llmReady } from "../core/llm.js";

export function LLMSettings({ settings, set }) {
  return (
    <details className="eid-exp" open={!llmReady(settings)}>
      <summary>Model endpoint (OpenAI-compatible)</summary>
      <div className="exp-body">
        <div style={{ display: "grid", gap: ".6rem", gridTemplateColumns: "1fr 1fr", marginTop: ".4rem" }}>
          <label className="eid-field" style={{ margin: 0 }}>
            <label>Base URL</label>
            <input type="text" value={settings.baseUrl} placeholder="http://192.168.1.59:8080/v1"
              onChange={(e) => set({ baseUrl: e.target.value })} />
          </label>
          <label className="eid-field" style={{ margin: 0 }}>
            <label>Model</label>
            <input type="text" value={settings.model} placeholder="Qwen3.8-Flash-Next"
              onChange={(e) => set({ model: e.target.value })} />
          </label>
          <label className="eid-field" style={{ margin: 0 }}>
            <label>API key (optional)</label>
            <input type="password" value={settings.apiKey} onChange={(e) => set({ apiKey: e.target.value })} />
          </label>
          <label className="eid-field" style={{ margin: 0 }}>
            <label>Temperature: {settings.temperature}</label>
            <input type="range" min="0" max="1" step="0.1" value={settings.temperature}
              onChange={(e) => set({ temperature: parseFloat(e.target.value) })} />
          </label>
        </div>
        <label style={{ display: "flex", gap: ".45rem", alignItems: "center", marginTop: ".7rem", fontSize: ".95rem" }}>
          <input type="checkbox" checked={settings.enabled} onChange={(e) => set({ enabled: e.target.checked })} />
          Enable model calls from this page
        </label>
        <div className="eid-help">
          Calls go straight from your browser to that address — nothing is proxied or
          stored here. Many local model servers omit CORS headers, so if a call fails
          with "Failed to fetch", run the shipped helper `node scripts/llm-proxy.mjs`
          and point the base URL at <code>http://127.0.0.1:8788/v1</code>. The final
          embedded sample build leaves model calls disabled.
        </div>
      </div>
    </details>
  );
}
