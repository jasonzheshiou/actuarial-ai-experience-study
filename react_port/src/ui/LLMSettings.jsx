// LLMSettings.jsx — the OpenAI-compatible endpoint box shared by the LLM slides.
import React from "react";
import { llmReady } from "../core/llm.js";
import { useDemo, setDemo } from "./demo.js";

export function LLMSettings({ settings, set }) {
  const demo = useDemo();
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
            <label>Thinking effort</label>
            <select value={settings.reasoningEffort || "xhigh"} onChange={(e) => set({ reasoningEffort: e.target.value })}>
              <option value="low">low</option><option value="medium">medium</option>
              <option value="high">high</option><option value="xhigh">xhigh (session default)</option>
            </select>
          </label>
          <label className="eid-field" style={{ margin: 0 }}>
            <label>Max completion tokens</label>
            <input type="number" min="256" max="65536" step="256" value={settings.maxTokens ?? 65536}
              onChange={(e) => set({ maxTokens: parseInt(e.target.value || "65536", 10) })} />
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
        <label style={{ display: "flex", gap: ".45rem", alignItems: "center", marginTop: ".45rem", fontSize: ".95rem" }}>
          <input type="checkbox" checked={demo} onChange={(e) => setDemo(e.target.checked)} />
          <b>Demo mode</b> — model actions replay the saved results; no request is sent
        </label>
        <div className="eid-help">
          Defaults mirror the owner's harness session: <b>xhigh thinking</b>, up to
          <b> {(settings.maxTokens ?? 65536).toLocaleString()} completion tokens</b> within the
          model's <b>{(settings.contextLength ?? 262144).toLocaleString()}-token</b> context.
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
