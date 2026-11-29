// SlideAsk.jsx — Ask the Data: one question answered against the figures on this
// page, with the retrieved lines shown alongside. Without an endpoint, the figures
// themselves are shown instead of an invented answer.
import React, { useEffect, useRef, useState } from "react";
import { loadJSON, saveJSON } from "../persist.js";
import { Info, Warn, MD, Note } from "../common.jsx";
import { loadLLMSettings, saveLLMSettings, llmReady, chat } from "../../core/llm.js";
import { contextPack, SYSTEM_RULES, summaryPack, yearPack, findingsPack } from "../llmpacks.js";
import { LLMSettings } from "../LLMSettings.jsx";

const CHAT_KEY = "eid.chat";

export function SlideAsk({ store, state }) {
  const [settings, setSettings] = useState(loadLLMSettings);
  const [msgs, setMsgs] = useState(() => loadJSON(CHAT_KEY, []));
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef(null);
  const setS = (patch) => { const s = { ...settings, ...patch }; setSettings(s); saveLLMSettings(s); };

  // One thread, like the Streamlit original: it survives refreshes in localStorage (the same
  // storage the controls use). Changing the view does not hide it; each answer carries its
  // own figure pack, so the citation beside an old answer still shows what it was drawn from.
  useEffect(() => { saveJSON(CHAT_KEY, msgs.slice(-40)); }, [msgs]);

  const scroll = () => setTimeout(() => endRef.current && endRef.current.scrollIntoView({ behavior: "smooth" }), 30);

  const ask = async (question) => {
    const text = (question ?? q).trim();
    if (!text || busy) return;
    setQ("");
    setMsgs((m) => [...m, { who: "user", text }]);
    if (!llmReady(settings)) {
      setMsgs((m) => [...m, {
        who: "ai", error: true,
        text: "No model endpoint is enabled, so nothing is generated. Here are the figures the answer would be drawn from — the pack below is exactly what would be sent.",
        pack: contextPack(store, state.measure, store.stats),
      }]);
      scroll();
      return;
    }
    setBusy(true);
    try {
      const pack = contextPack(store, state.measure, store.stats);
      const { text: answer } = await chat(settings, [
        { role: "system", content: SYSTEM_RULES + "\n\nFigures:\n" + pack },
        { role: "user", content: text },
      ]);
      setMsgs((m) => [...m, { who: "ai", text: answer, pack }]);
    } catch (e) {
      setMsgs((m) => [...m, { who: "ai", error: true, text: String((e && e.message) || e) }]);
    } finally {
      setBusy(false);
      scroll();
    }
  };

  return (
    <>
      <h2 className="slide-h">Ask the Data</h2>
      <hr className="hair" />
      <Note>
        Questions are answered from the figures on this page and the statistical screen
        only — the same lines are shown beside each answer so every citation can be
        checked. Nothing is looked up outside the bundle.
      </Note>
      <LLMSettings settings={settings} set={setS} />
      <div className="eid-chat">
        {msgs.length === 0 && (
          <Info>Ask things like “which line is running worst against assumption and why?” or “is IP deterioration still going?”</Info>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={"eid-msg " + m.who}>
            <div className="who">{m.who === "user" ? "you" : settings.model}</div>
            {m.error ? <MD text={"**" + m.text + "**"} /> : <MD text={m.text} />}
            {m.pack && <details className="eid-exp"><summary>Lines the answer could cite</summary><div className="exp-body"><pre className="eid-pre">{m.pack}</pre></div></details>}
          </div>
        ))}
        {busy && <div className="eid-status"><span className="eid-spin" /> consulting the figures…</div>}
        <div ref={endRef} />
      </div>
      <form style={{ display: "flex", gap: ".6rem", marginTop: ".8rem" }}
        onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input type="text" value={q} placeholder="Ask about this bundle's experience…"
          onChange={(e) => setQ(e.target.value)} />
        <button className="eid-btn primary" type="submit" disabled={busy || !q.trim()}>Ask</button>
        <button className="eid-btn" type="button" disabled={!msgs.length} title="Forget this thread on this measure"
          onClick={() => { saveJSON(CHAT_KEY, []); setMsgs([]); }}>Clear</button>
      </form>
    </>
  );
}
