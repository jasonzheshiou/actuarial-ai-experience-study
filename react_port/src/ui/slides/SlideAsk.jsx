// SlideAsk.jsx — Ask the Data: one question answered against the figures on this
// page, with the retrieved lines shown alongside. Without an endpoint, the figures
// themselves are shown instead of an invented answer.
// Three working rules here (user instructions): the model may NAME a chart but
// never draws one — the app builds every drawing from its own tables; the recent
// thread rides along as context (the model never keeps state itself); and the
// user can delete any message or roll the thread back to an earlier question.
import React, { useEffect, useRef, useState } from "react";
import { loadJSON, saveJSON } from "../persist.js";
import { Info, Warn, MD, Note } from "../common.jsx";
import { loadLLMSettings, saveLLMSettings, llmReady, chat } from "../../core/llm.js";
import { useDemo } from "../demo.js";
import { contextPack, SYSTEM_RULES, summaryPack, yearPack, findingsPack } from "../llmpacks.js";
import { LLMSettings } from "../LLMSettings.jsx";
import { byYearFor, byFactorFor, summaryFor, RECOVERY } from "../../core/stats-engine.js";
import { LABELS, measureLabel } from "../slices.js";
import { LineBand, BarAE, MultiLine } from "../charts.jsx";

const CHAT_KEY = "eid.chat";
const CHART_RULES =
  "\n\nCharts: the app draws charts, you never draw or ASCII-art one. If a chart " +
  "would genuinely help the answer, end your reply with up to two lines of the " +
  "exact form: CHART <kind> <argument>. Kinds: 'ae_year <line name or ALL>' " +
  "A/E by year; 'claims_expected <line name>' claims vs expected by year; " +
  "'lines_summary' one A/E bar per line, whole window; 'factors <line name>' " +
  "A/E by level for that line's factor split. The app replaces those lines with " +
  "the real drawing computed from its own tables — so name only what the figures support.";
const MEMORY_RULE =
  "\n\nConversation memory: the messages before yours are this thread's context. " +
  "You may refer to what was said, but every number you state must come from the " +
  "Figures block, never from the conversation.";

// The packs show display names ("Income Protection") while the tables store codes
// ("IP") — accept either, plus loose wording. Data tables live on store.frames when
// a wrapper store is passed, mirroring the pack builders.
const dataOf = (store) => (store && store.frames) ? store.frames : (store || {});
function matchLine(store, arg) {
  const a = String(arg || "").trim().toLowerCase();
  if (!a || a === "all" || a === "whole book" || a === "overall" || a === "book") return "All";
  if (a.includes("termin") || a.includes("recovery")) return RECOVERY;
  const rev = new Map(Object.entries(LABELS).map(([k, v]) => [String(v).toLowerCase(), k]));
  const codes = [...new Set(byYearFor(dataOf(store), "All").map((r) => String(r.Benefit)))];
  return codes.find((c) => c.toLowerCase() === a)
    || rev.get(a)
    || codes.find((c) => { const l = measureLabel(c).toLowerCase(); return l.includes(a) || a.includes(l); })
    || [...rev.entries()].find(([disp]) => disp !== "all measures" && (disp.includes(a) || a.includes(disp)))?.[1]
    || null;
}

// The model only names {kind, arg}; every point drawn below comes from the
// store's own tables — same numbers the screens show.
function buildChart(store, kind, arg) {
  try {
    if (kind === "ae_year") {
      const scope = matchLine(store, arg);
      if (!scope) return { error: `no line named “${arg}” in this bundle` };
      const rows = byYearFor(dataOf(store), scope)
        .map((r) => ({ Year: Math.trunc(Number(r.Year)), AERatio: Number(r.AERatio), ClaimCount: r.ClaimCount, ExpectedClaims: r.ExpectedClaims }))
        .filter((d) => Number.isFinite(d.Year) && Number.isFinite(d.AERatio));
      if (!rows.length) return { error: "no yearly rows for that line" };
      return { el: <LineBand rows={rows} title={`A/E by year — ${scope === "All" ? "whole book" : measureLabel(scope)}`} /> };
    }
    if (kind === "claims_expected") {
      const scope = matchLine(store, arg) || "All";
      const rows = byYearFor(dataOf(store), scope).filter((r) => Number.isFinite(Number(r.Year)));
      const pts = (key) => rows.map((r) => ({ x: Math.trunc(Number(r.Year)), y: Number(r[key]) })).filter((p) => Number.isFinite(p.y));
      const series = [{ name: "claims", color: "var(--amber)", points: pts("ClaimCount") },
        { name: "expected", color: "var(--blue)", points: pts("ExpectedClaims") }].filter((s) => s.points.length);
      if (!series.length) return { error: "no claims/expected rows" };
      return { el: <MultiLine title={`claims vs expected by year — ${scope === "All" ? "whole book" : measureLabel(scope)}`} series={series} parity={null} yFmt={(v) => String(Math.round(v))} /> };
    }
    if (kind === "lines_summary") {
      const seen = new Map();
      for (const r of summaryFor(dataOf(store), "All")) if (Number.isFinite(Number(r.AERatio))) seen.set(String(r.Benefit), Number(r.AERatio));
      const rows = [...seen.entries()].map(([label, value]) => ({ label, value }));
      if (!rows.length) return { error: "no summary rows" };
      return { el: <BarAE rows={rows} title="A/E by line — whole window" /> };
    }
    if (kind === "factors") {
      const scope = matchLine(store, arg);
      if (!scope) return { error: `no line named “${arg}”` };
      const seen = new Map();
      for (const r of byFactorFor(dataOf(store), scope)) if (Number.isFinite(Number(r.AERatio))) seen.set(String(r.Level), Number(r.AERatio));
      const rows = [...seen.entries()].map(([label, value]) => ({ label, value }));
      if (!rows.length) return { error: "no factor rows for that line" };
      return { el: <BarAE rows={rows} title={`A/E by level — ${measureLabel(scope)}`} /> };
    }
  } catch (e) { return { error: String((e && e.message) || e) }; }
  return { error: `unknown chart kind “${kind}”` };
}

const parseCharts = (text) => {
  const specs = [];
  const kept = [];
  for (const line of String(text).split("\n")) {
    const m = line.trim().match(/^CHART\s+([a-z_]+)\s*([^\n]*)$/i);
    if (m) specs.push({ kind: m[1].toLowerCase(), arg: m[2].trim() });
    else kept.push(line);
  }
  return { text: kept.join("\n").trim(), specs };
};

export function SlideAsk({ store, state }) {
  const [settings, setSettings] = useState(loadLLMSettings);
  const demo = useDemo();
  const [msgs, setMsgs] = useState(() => loadJSON(CHAT_KEY, []).map((m, i) => ({ id: i + 1, ...m })));
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef(null);
  const setS = (patch) => { const s = { ...settings, ...patch }; setSettings(s); saveLLMSettings(s); };

  // One thread, like the Streamlit original: it survives refreshes in localStorage (the same
  // storage the controls use). Changing the view does not hide it; each answer carries its
  // own figure pack, so the citation beside an old answer still shows what it was drawn from.
  // The last six exchanges also ride into the next request as context (user choice) —
  // the model still may only quote numbers from the current Figures block.
  useEffect(() => { saveJSON(CHAT_KEY, msgs.slice(-40).map(({ id, ...m }) => m)); }, [msgs]);

  const scroll = () => setTimeout(() => endRef.current && endRef.current.scrollIntoView({ behavior: "smooth" }), 30);

  const ask = async (question) => {
    const text = (question ?? q).trim();
    if (!text || busy) return;
    setQ("");
    const nid = Date.now() + Math.random();
    setMsgs((m) => [...m, { id: nid, who: "user", text }]);
    if (demo) {
      const key = text.toLowerCase().replace(/\s+/g, " ").trim();
      let answer = null;
      for (let i = msgs.length - 1; i > 0; i--) {
        const prev = msgs[i - 1];
        if (msgs[i].who === "ai" && !msgs[i].error && prev && prev.who === "user"
            && String(prev.text).toLowerCase().replace(/\s+/g, " ").trim() === key) { answer = msgs[i]; break; }
      }
      setMsgs((m) => answer
        ? [...m, { id: nid + 1, who: "ai", text: answer.text, pack: answer.pack, replay: true }]
        : [...m, { id: nid + 1, who: "ai", error: true, text: "Demo mode — no saved answer matches this question, and no request is sent." }]);
      scroll();
      return;
    }
    if (!llmReady(settings)) {
      setMsgs((m) => [...m, {
        id: nid + 1, who: "ai", error: true,
        text: "No model endpoint is enabled, so nothing is generated. Here are the figures the answer would be drawn from — the pack below is exactly what would be sent.",
        pack: contextPack(store, state.measure, store.stats),
      }]);
      scroll();
      return;
    }
    setBusy(true);
    try {
      const pack = contextPack(store, state.measure, store.stats);
      const hist = msgs.filter((m) => !m.error && m.text).slice(-6)
        .map((m) => ({ role: m.who === "user" ? "user" : "assistant", content: String(m.text).slice(0, 900) }));
      const { text: answer } = await chat(settings, [
        { role: "system", content: SYSTEM_RULES + "\n\nFigures:\n" + pack + CHART_RULES + MEMORY_RULE },
        ...hist,
        { role: "user", content: text },
      ]);
      setMsgs((m) => [...m, { id: nid + 1, who: "ai", text: answer, pack }]);
    } catch (e) {
      setMsgs((m) => [...m, { id: nid + 1, who: "ai", error: true, text: String((e && e.message) || e) }]);
    } finally {
      setBusy(false);
      scroll();
    }
  };

  const del = (id) => setMsgs((m) => m.filter((x) => x.id !== id));
  const rewind = (id, text) => {
    setMsgs((m) => m.slice(0, Math.max(0, m.findIndex((x) => x.id === id))));
    setQ(text);
  };

  return (
    <>
      <h2 className="slide-h">Ask the Data</h2>
      <hr className="hair" />
      <Note>
        Questions are answered from the figures on this page and the statistical screen
        only — the same lines are shown beside each answer so every citation can be
        checked. Nothing is looked up outside the bundle. The recent thread is kept as
        context for follow-ups, and any chart you ask for is drawn by the app from its
        own tables, never by the model.
      </Note>
      <LLMSettings settings={settings} set={setS} />
      <div className="eid-chat">
        {msgs.length === 0 && (
          <Info>Ask things like “which line is running worst against assumption and why?” — or end with a chart request like “show it as a graph by year”.</Info>
        )}
        {msgs.map((m) => {
          const parsed = m.error ? { text: "**" + m.text + "**", specs: [] } : parseCharts(m.text);
          return (
            <div key={m.id} className={"eid-msg " + m.who} style={{ position: "relative" }}>
              <div className="who">{m.who === "user" ? "you" : settings.model}{m.replay ? <span className="eid-dim" style={{ marginLeft: ".5rem", fontSize: ".72rem" }}>↩ replayed from record</span> : null}</div>
              <MD text={parsed.text} />
              {parsed.specs.map((s, i) => {
                const c = buildChart(store, s.kind, s.arg);
                return c.error
                  ? <div key={i} className="eid-status"><Warn />{` chart “${s.kind} ${s.arg}” not drawn: ${c.error}`}</div>
                  : <div key={i} style={{ maxWidth: 680, margin: ".4rem 0 .2rem" }}>{c.el}</div>;
              })}
              {m.pack && <details className="eid-exp"><summary>Lines the answer could cite</summary><div className="exp-body"><pre className="eid-pre">{m.pack}</pre></div></details>}
              <span style={{ position: "absolute", top: 2, right: 2, display: "inline-flex", gap: ".3rem" }}>
                {m.who === "user" && (
                  <button className="eid-btn" style={{ padding: "0 .4rem", fontSize: ".7rem", opacity: .6 }} title="rewind: edit this question and ask again"
                    onClick={() => rewind(m.id, m.text)}>↺</button>
                )}
                <button className="eid-btn" style={{ padding: "0 .4rem", fontSize: ".7rem", opacity: .6 }} title="remove this message"
                  onClick={() => del(m.id)}>✕</button>
              </span>
            </div>
          );
        })}
        {busy && <div className="eid-status"><span className="eid-spin" /> consulting the figures…</div>}
        <div ref={endRef} />
      </div>
      <form style={{ display: "flex", gap: ".6rem", marginTop: ".8rem" }}
        onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input type="text" value={q} placeholder="Ask about this bundle's experience… append 'as a graph' for a chart"
          onChange={(e) => setQ(e.target.value)} />
        <button className="eid-btn primary" type="submit" disabled={busy || !q.trim()}>Ask</button>
        <button className="eid-btn" type="button" disabled={!msgs.length} title="Forget this thread on this measure"
          onClick={() => { saveJSON(CHAT_KEY, []); setMsgs([]); }}>Clear</button>
      </form>
    </>
  );
}
