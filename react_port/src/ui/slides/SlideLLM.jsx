// SlideLLM.jsx — LLM Recommendations: recommendations from the computed figures via an
// OpenAI-compatible endpoint, plus the raw prompt/response for audit.
import React, { useState } from "react";
import { loadJSON, saveJSON } from "../persist.js";
import { SegTabs, Info, Warn, MD, Note } from "../common.jsx";
import { loadLLMSettings, saveLLMSettings, llmReady, chat } from "../../core/llm.js";
import { contextPack, SYSTEM_RULES } from "../llmpacks.js";
import { measureLabel } from "../slices.js";
import { LLMSettings } from "../LLMSettings.jsx";

const TABS = ["Recommendations", "Prompt and raw response"];

const RECS_KEY = "eid.recs";

export function SlideLLM({ store, state }) {
  const [tab, setTab] = useState(0);
  const [settings, setSettings] = useState(loadLLMSettings);
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState(() => loadJSON(RECS_KEY, null)?.answer || null);
  const [error, setError] = useState("");
  const [prompt, setPrompt] = useState(() => loadJSON(RECS_KEY, null)?.prompt || "");

  const setS = (patch) => { const s = { ...settings, ...patch }; setSettings(s); saveLLMSettings(s); };

  const run = async () => {
    if (!llmReady(settings)) return;
    setBusy(true); setError(""); setAnswer(null);
    const pack = contextPack(store, state.measure, store.stats);
    const userPrompt =
      "Figures for the current view:\n\n" + pack +
      "\n\nGiven only these figures, list the two or three things an underwriter should " +
      "act on first, each with the figure that supports it and the action you would take. " +
      "Say what would change your reading.";
    setPrompt(SYSTEM_RULES + "\n\n===\n\n" + userPrompt);
    try {
      const { text } = await chat(settings, [
        { role: "system", content: SYSTEM_RULES },
        { role: "user", content: userPrompt },
      ]);
      setAnswer(text);
      saveJSON(RECS_KEY, { answer: text, prompt: SYSTEM_RULES + "\n\n===\n\n" + userPrompt, at: Date.now() });
    } catch (e) {
      setError(String((e && e.message) || e));
    } finally {
      setBusy(false);
    }
  };


  return (
    <>
      <h2 className="slide-h">LLM Recommendations</h2>
      <hr className="hair" />
      <Note>
        The model is sent exactly the figures on this page — nothing else — and every
        number it cites must come from them. It reads the same figures the dashboard
        computed; it does not re-derive anything.
      </Note>
      <SegTabs options={TABS} index={tab} set={setTab} />
      <LLMSettings settings={settings} set={setS} />
      {tab === 0 ? (
        <>
          <div style={{ display: "flex", gap: ".8rem", alignItems: "center", margin: "1rem 0" }}>
            <button className="eid-btn primary" disabled={!llmReady(settings) || busy} onClick={run}>
              {busy ? "Asking the model…" : "Ask for recommendations"}
            </button>
            <span className="eid-dim" style={{ fontSize: ".85rem" }}>
              scope: {measureLabel(state.measure)} · {store.stats ? "findings included" : "statistical screen not run — A/E figures only"}
            </span>
          </div>
          {error && <Warn>{error}</Warn>}
          {answer ? (
            <div className="eid-msg ai">
              <div className="who">{settings.model}</div>
              <MD text={answer} />
            </div>
          ) : !busy && !llmReady(settings) ? (
            <Info>Enable the model above (endpoint and model are enough) to generate recommendations.</Info>
          ) : null}
        </>
      ) : (
        prompt ? (
          <>
            <h3>Prompt sent</h3>
            <pre className="eid-pre">{prompt}</pre>
            <h3>Raw response</h3>
            <pre className="eid-pre">{answer || error || "(nothing yet — run it on the other tab)"}</pre>
          </>
        ) : <Info>The prompt is recorded here after each run, so what the model was shown is auditable.</Info>
      )}
    </>
  );
}
