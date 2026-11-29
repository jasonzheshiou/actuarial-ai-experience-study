// SlideLLM.jsx — LLM Recommendations, in the Streamlit panel's own format:
// the reading analyst's JSON contract (recengine.js), a run row (Generate /
// reasoning depth / samplings / cost line), status captions, recommendation cards
// that reuse the Statistical Screen's grammar (insight line, verified figure,
// honest badges), the unsourced-figure check, and a transparency tab with the
// exact prompt and reply of every call.
import React, { useEffect, useMemo, useRef, useState } from "react";
import { loadJSON, saveJSON } from "../persist.js";
import { SegTabs, Info, Warn, MD, Note, Expander, inline, KnowledgeToggle } from "../common.jsx";
import { STAT, LLM, dataIdentity, has as kbHas, entries as kbEntries, llmRef, useKnowledge } from "../knowledge.js";
import { loadLLMSettings, saveLLMSettings, llmReady, chat } from "../../core/llm.js";
import { summaryPack, yearPack, findingsPack } from "../llmpacks.js";
import { measureLabel } from "../slices.js";
import { LLMSettings } from "../LLMSettings.jsx";
import { DetailChart, DetailTable, sevColour, _plain, FindingLine } from "./SlideStats.jsx";
import {
  READING_ANALYST, systemPrompt, userPrompt, extractJson, asRecommendation,
  checkRecommendations, assembleItems, consensusGroups, hm, wilson,
} from "../recengine.js";

const TABS = ["Recommendations", "Prompt and raw response"];
const RECS_KEY = "eid.recs";
const SHARE_KEY = "eid.share"; // "Show advice from" threshold, persisted across visits
const CALLS_KEY = "eid.llmcalls";

const PRIORITY_COLOUR = { 1: "#c0392b", 2: "#e5a50a", 3: "#b0b7bd" };
const PRIORITY_LABEL = { 1: "1 · act now", 2: "2 · near term", 3: "3 · monitor" };

function factSheetText(store, scope) {
  return [...summaryPack(store, scope), ...yearPack(store, scope)].join("\n");
}
function findingsTextFor(store) {
  const parts = findingsPack(store.stats, "All");
  return parts.join("\n\n");
}

// ---------------------------------------------------------------------- cards
// The insight line in the screen's own words: the finding's own _plain when a
// citation resolved, the model's claim shaped the same way when it did not.
function plainLine(item, store) {
  if (item.keyFinding) return _plain(item.keyFinding, store);
  const rec = item.rec;
  const subject = String(rec.subject || "All");
  const [mRaw, , cutPart] = subject.split(" · ");
  const measure = mRaw || "All";
  const cut = cutPart || "overall";
  let clause = String(rec.headline || "").split(/[;.]/, 1)[0].trim();
  if (clause.toLowerCase().startsWith(measure.toLowerCase())) clause = clause.slice(measure.length).trim() || clause;
  const meta = store?.bundle?.meta || {};
  const span = meta.study_start && meta.study_end
    ? `${String(meta.study_start).slice(0, 4)} to ${String(meta.study_end).slice(0, 4)}` : "";
  return `**${measure}** ${cut} ${clause}${span ? " " + span : ""}`.trim();
}

function evidenceNote(item) {
  const rec = item.rec;
  if (item.findings.length) {
    const ids = item.findings.slice(0, 4).map((f) => `\`${f.id}\``).join(", ");
    const more = item.findings.length > 4 ? ` (+${item.findings.length - 4} more)` : "";
    return `📊 **Statistical evidence** — identified on the Statistical Screen by: ${ids}${more}.`;
  }
  if (item.unmatched.length) {
    return `🧾 **Fact-sheet figures only** — the numbers are real and verified, but no calculated finding tested this claim; it is the model's own reading (cites: ${item.unmatched.slice(0, 4).map((c) => `\`${c}\``).join(", ")}).`;
  }
  if (rec.citations.length) {
    return `🆕 **New** — the model cited ${rec.citations.slice(0, 4).map((c) => `\`${c}\``).join(", ")}, which this view's statistics do not contain.`;
  }
  return "🆕 **New** — nothing cited: the model's own reading beyond what the statistical screen established.";
}

function RecBody({ item, group, store }) {
  const rec = item.rec;
  // Port of _render_cards' knowledge block: the same report button the statistical
  // screen puts on its cards, and the same-insight cross-talk captions — advice is
  // the same insight as any finding its citations resolved to, so say who is
  // already curated before the reviewer decides.
  useKnowledge();
  const { dataSha, fingerprint } = dataIdentity(store.bundle);
  const ref = llmRef(READING_ANALYST.id, rec.id);
  const known = kbHas(LLM, ref, dataSha);
  const matched = item.findings.map((f) => f.id).join(", ");
  const statSet = new Set(kbEntries(STAT, dataSha).map((e) => e.ref));
  const overlap = item.findings.map((f) => f.id).filter((id) => statSet.has(id));
  // Restore-tolerant: a run stored by an older build may hold object-shaped actions.
  const actions = (rec.actions || []).map((a) =>
    a && typeof a === "object" ? String(a.text ?? a.headline ?? JSON.stringify(a)) : String(a));
  return (
    <>
      <Note>{`The model's own wording — _${rec.headline}_`}</Note>
      {actions.map((a, i) => <div key={i} style={{ paddingLeft: "1.2rem" }}>• {a}</div>)}
      {rec.rationale ? <Note>{`_${rec.rationale}_`}</Note> : null}
      {group.total > 0 ? <Note>{`Made by ${group.count} of ${group.total} samplings · ${Math.round((group.count / group.total) * 100)}% · 95% range ${Math.round(wilson(group.count, group.total)[1] * 100)}–${Math.round(wilson(group.count, group.total)[2] * 100)}%.`}</Note> : null}
      <Note>{evidenceNote(item)}</Note>
      {rec.unsourced.length ? (
        <Warn>{`⚠️ Figure(s) not present in the fact sheet given to the model: ${rec.unsourced.map((v) => "`" + v + "`").join(", ")}. Treat this item as unverified — do not copy it into a report.`}</Warn>
      ) : null}
      <Expander title="Details — model's own wording and citations">
        <Note>{`**Analyst** \`reading\` · **id** \`${rec.id}\` · **confidence** ${rec.confidence}`}</Note>
        <Note>{rec.citations.length ? "**Cites** " + rec.citations.map((c) => `\`${c}\``).join(", ") : "**Cites** nothing."}</Note>
      </Expander>
      {overlap.length && !known ? (
        <Note>{`📚 The same insight is already in the report knowledge base as calculated ${overlap.length === 1 ? "finding" : "findings"} ${overlap.slice(0, 3).map((f) => "`" + f + "`").join(", ")} — adding this advice writes the model's reading beside it, not a second copy of the finding.`}</Note>
      ) : overlap.length ? (
        <Note>{`Both are curated for this data: ${overlap.slice(0, 3).map((f) => "`" + f + "`").join(", ")} contribute the numbers in their section; this advice contributes the model's commentary, labelled as such.`}</Note>
      ) : null}
      <KnowledgeToggle
        kind={LLM} refId={ref} dataSha={dataSha} fingerprint={fingerprint}
        subject={String(rec.subject || "")} headline={rec.headline || ""} matches={matched}
      />
    </>
  );
}

function RecCard({ group, store }) {
  const item = group.item;
  const rec = item.rec;
  const colour = PRIORITY_COLOUR[rec.priority] || "#b0b7bd";
  const f = item.keyFinding;
  const detail = f && f.detail;
  const hasPlot = detail && detail.plot && Object.keys(detail.plot).length;
  const hasRows = detail && detail.rows && detail.rows.length;
  return (
    <div className="eid-box">
      <div style={{ borderLeft: `4px solid ${colour}`, paddingLeft: ".7rem", margin: ".6rem 0 .2rem 0", fontSize: "1.02rem" }}>
        {inline(plainLine(item, store))}
        <span className="eid-dim" style={{ fontSize: ".84em" }}>
          &nbsp;&nbsp;· {PRIORITY_LABEL[rec.priority] || String(rec.priority)}
          {item.findings.length ? " · 📊 same as Statistical Screen" : ""}
        </span>
      </div>
      {hasPlot ? <DetailChart detail={detail} color={sevColour(f)} />
        : hasRows ? <DetailTable detail={detail} /> : null}
      <RecBody item={item} group={group} store={store} />
    </div>
  );
}

// ---------------------------------------------------------------------- slide
export function SlideLLM({ store, state }) {
  const [tab, setTab] = useState(0);
  const [settings, setSettings] = useState(loadLLMSettings);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [progress, setProgress] = useState(null);
  const [samplings, setSamplings] = useState(1);
  const [share, setShareState] = useState(() => { const v = Number(loadJSON(SHARE_KEY, 50)); return v >= 5 && v <= 100 ? v : 50; });
  const setShare = (v) => { setShareState(v); saveJSON(SHARE_KEY, v); };
  const saved = useMemo(() => loadJSON(RECS_KEY, null), []);
  const [runs, setRuns] = useState(saved?.runs || []);
  const [meta, setMeta] = useState(saved?.meta || null);
  const startedAt = useRef(0);
  const [, tick] = useState(0);

  const depth = settings.thinking === "fast" ? "fast" : "full";
  const setS = (patch) => { const s = { ...settings, ...patch }; setSettings(s); saveLLMSettings(s); };

  useEffect(() => {
    if (!busy) return;
    const iv = setInterval(() => tick((t) => t + 1), 1000);
    return () => clearInterval(iv);
  }, [busy]);

  const factSheet = useMemo(() => factSheetText(store, state.measure), [store, state.measure]);
  const findings = useMemo(() => findingsTextFor(store), [store]);
  const signature = useMemo(() => JSON.stringify([
    state.measure, store.stats?.banner?.key || null, factSheet.length,
  ]), [state.measure, store.stats, factSheet.length]);
  const stale = runs.length > 0 && meta && meta.signature !== signature;

  const costLine = () => {
    const hist = loadJSON(CALLS_KEY, []) || [];
    const detail = `Prompt per call: fact sheet ${factSheet.length.toLocaleString()} + findings ${findings.length.toLocaleString()} characters, scope \`material+watch\`, 1 analyst(s) in series.`;
    if (!hist.length) {
      return `**No recorded calls at these settings yet** — the first run is the measurement. ${detail}`;
    }
    const sorted = hist.slice().sort((a, b) => a - b);
    const median = sorted[Math.floor(sorted.length / 2)] / 1000;
    const total = median * Math.max(1, samplings);
    let line = `**≈ ${hm(total)}** for ${samplings} sampling(s) — ${hm(median)} each, measured from ${hist.length} recorded call(s). ` +
      "The local server answers one request at a time, so this is a queue, not a parallel batch.";
    if (total > 3600) line += " Over an hour of model time — worth checking the count is what you want before pressing.";
    return line + "\n\n" + detail;
  };

  const run = async () => {
    if (!llmReady(settings)) return;
    setBusy(true); setError(""); setRuns([]); setMeta(null);
    const metaM = store.bundle?.meta || {};
    const view = {
      measure: measureLabel(state.measure),
      factor: state.factor || "No factor",
      window: `${String(metaM.study_start || "?").slice(0, 4)} to ${String(metaM.study_end || "?").slice(0, 4)}`,
      confidence: store.stats ? `${Math.round((store.stats.banner?.confidence_level || 0.95) * 100)}%` : "95%",
    };
    const sys = systemPrompt(READING_ANALYST);
    const usr = userPrompt(READING_ANALYST, factSheet, findings, view);
    const out = [];
    startedAt.current = Date.now();
    for (let i = 1; i <= samplings; i++) {
      setProgress({ i, n: samplings });
      const t0 = Date.now();
      try {
        const { text, raw } = await chat(settings, [
          { role: "system", content: sys },
          { role: "user", content: usr },
        ], { maxTokens: depth === "fast" ? Math.min(settings.maxTokens || 65536, 16384) : undefined });
        const dt = Date.now() - t0;
        (function recordCall(ms) { const h = loadJSON(CALLS_KEY, []) || []; h.push(ms); saveJSON(CALLS_KEY, h.slice(-20)); })(dt);
        const choice = raw?.choices?.[0] || {};
        const finish = String(choice.finish_reason || "");
        if (finish === "length") {
          out.push({ ok: false, seconds: dt / 1000, rawText: text, system: sys, user: usr, usage: raw?.usage || null, model: raw?.model || settings.model,
            error: `Cut off at the completion ceiling (${(settings.maxTokens || 65536).toLocaleString()} tokens asked for) before finishing. Narrow the view so the prompt leaves room for the whole answer.` });
          continue;
        }
        let parsed;
        try { parsed = extractJson(text); } catch (e) {
          out.push({ ok: false, seconds: dt / 1000, rawText: text, system: sys, user: usr, usage: raw?.usage || null, model: raw?.model || settings.model, error: `Unparseable reply: ${e.message}` });
          continue;
        }
        const recs = checkRecommendations(
          (Array.isArray(parsed?.recommendations) ? parsed.recommendations : []).map((r) => asRecommendation(r, READING_ANALYST.id)),
          factSheet, findings);
        out.push({ ok: true, seconds: dt / 1000, recommendations: recs, rawText: text, system: sys, user: usr, usage: raw?.usage || null, model: raw?.model || settings.model, finish });
      } catch (e) {
        out.push({ ok: false, seconds: (Date.now() - t0) / 1000, error: String((e && e.message) || e), system: sys, user: usr });
      }
    }
    const elapsed = (Date.now() - startedAt.current) / 1000;
    const answered = out.filter((r) => r.ok).length;
    // Generations append: a press adds its samplings to the set already on screen,
    // so ten presses of one sampling show "Made by N of 10 samplings." together.
    // A view change (different signature) starts a fresh set instead of mixing views.
    const prev = loadJSON(RECS_KEY, null);
    const carry = prev && prev.meta && prev.meta.signature === signature && Array.isArray(prev.runs) ? prev.runs : [];
    const all = carry.concat(out).slice(-50);
    const m = {
      at: Date.now(),
      seconds: elapsed + (carry.length && prev.meta ? prev.meta.seconds || 0 : 0),
      samplings: all.length,
      answered: all.filter((r) => r.ok).length,
      signature,
    };
    setRuns(all); setMeta(m);
    saveJSON(RECS_KEY, { runs: all, meta: m });
    if (!answered) setError("No sampling answered cleanly — the raw replies are on the transparency tab.");
    setBusy(false); setProgress(null);
  };

  const perSampling = runs.filter((r) => r.ok && r.recommendations).map((r) => assembleItems(r.recommendations, store.stats));
  const groups = perSampling.length ? consensusGroups(perSampling) : [];
  // Threshold port of _render.py's "Show advice from": a point is listed when at
  // least share% of the samplings made it; falling below hides nothing, it only
  // moves the point to Everything recorded. Streamlit exempts instruction-kind
  // claims from the threshold; this analyst emits advice only, so nothing is exempt.
  const scored = groups.map((g) => ({ g, pct: g.total ? (g.count / g.total) * 100 : 0 }));
  const listed = scored.filter((s) => s.pct >= share);
  const hidden = scored.filter((s) => s.pct < share);
  const pts = scored.map((s) => Math.round(s.pct)).sort((a, b) => b - a);
  let sliderMsg = "";
  if (pts.length) {
    // A slider that changes nothing looks broken — the caption speaks in the
    // record's own numbers about where the next move would bite (port of _render.py).
    const listedP = pts.filter((p) => p >= share);
    const hidP = pts.filter((p) => p < share);
    sliderMsg = `🎚️ At ${share}% this view lists **${listedP.length} of ${pts.length}** recorded points`;
    if (listedP.length) {
      const nxt = Math.min(...listedP);
      sliderMsg += ` — shares ${nxt}% to ${Math.max(...listedP)}%`;
      if (nxt + 5 <= 100) sliderMsg += `; raising to ${nxt + 5}% would move the ${nxt}% point(s) to Everything recorded`;
    }
    if (hidP.length) {
      const nearest = hidP[0];
      const reach = Math.floor(nearest / 5) * 5;
      sliderMsg += reach >= 5
        ? `. The nearest hidden point sits at ${nearest}% — lower the slider to ${reach}% to list it`
        : `. The nearest hidden point sits at ${nearest}%, below this slider's reach`;
    }
  }
  const elapsedNow = busy && startedAt.current ? Math.round((Date.now() - startedAt.current) / 1000) : 0;

  return (
    <>
      <h2 className="slide-h">LLM Recommendations</h2>
      <hr className="hair" />
      <Note>
        One analyst pass — **the material reading** — over the calculated findings and
        the view's fact sheet. The model must answer in JSON, may quote only figures it
        was given, and any figure it invents is named on its card. It reads the same
        figures the dashboard computed; it does not re-derive anything.
      </Note>
      <SegTabs options={TABS} index={tab} set={setTab} />
      <LLMSettings settings={settings} set={setS} />
      {tab === 0 ? (
        <>
          {llmReady(settings) ? (
            <Info>{`Model \`${settings.model}\` at \`${settings.baseUrl}\` — requests are sent at **max_tokens=${(settings.maxTokens || 65536).toLocaleString()}** inside a **${(settings.contextLength || 0).toLocaleString()}** token window (this build sends what its settings say; it does not probe the server).`}</Info>
          ) : (
            <Warn>🔌 The model is switched off (enable it in the settings above). The Statistical Screen still gives you every number behind these recommendations.</Warn>
          )}
          <div style={{ display: "flex", gap: ".8rem", alignItems: "end", flexWrap: "wrap", margin: "1rem 0" }}>
            <button className="eid-btn primary" disabled={!llmReady(settings) || busy} onClick={run}>
              {busy && progress ? `Generating… ${progress.i - 1}/${progress.n}` : "Generate recommendations"}
            </button>
            <label style={{ fontSize: ".85rem" }}>Reasoning depth
              <select className="eid-input" style={{ marginLeft: ".4rem" }} value={depth}
                disabled={busy}
                onChange={(e) => setS({ thinking: e.target.value })}>
                <option value="fast">fast — no thinking tokens</option>
                <option value="full">full reasoning</option>
              </select>
            </label>
            <label style={{ fontSize: ".85rem" }}>Samplings: {samplings}
              <input type="range" min="1" max="25" value={samplings} disabled={busy}
                style={{ marginLeft: ".4rem", verticalAlign: "middle" }}
                onChange={(e) => setSamplings(Number(e.target.value))} />
            </label>
            <label style={{ fontSize: ".85rem" }} title="The share of samplings a point needs before it is listed as advice. Half is the default because half is what a reader reads as a majority. It is a presentation choice; nothing is deleted by falling below it. The 95% range printed beside every count says how much that small sample can actually support — no second threshold needed.">Show advice from {share}%
              <input type="range" min="5" max="100" step="5" value={share} disabled={busy}
                style={{ marginLeft: ".4rem", verticalAlign: "middle" }}
                onChange={(e) => setShare(Number(e.target.value))} />
            </label>
          </div>
          <Note>{costLine()}</Note>
          {busy ? <Info>{`Generating — sampling ${progress ? progress.i : 1} of ${samplings} (${elapsedNow} s). The call runs from this tab; the result is stored when it lands.`}</Info> : null}
          {!busy && meta ? (
            <Note>{`✅ Last generation: ${meta.samplings} sampling(s), ${meta.answered} answered each, ${hm(meta.seconds)}${meta.at ? ` (${new Date(meta.at).toLocaleString()})` : ""}.`}</Note>
          ) : null}
          {stale ? <Warn>This advice was generated for a different view or an earlier statistics run — regenerate to match the screen.</Warn> : null}
          {error ? <Warn>{error}</Warn> : null}
          {runs.map((r, i) => r.ok ? null : (
            <Warn key={i}>{`Sampling ${i + 1} failed — ${r.error || "no answer"}${r.rawText ? " The raw reply is on the transparency tab." : ""}`}</Warn>
          ))}
          {perSampling.length ? (
            <Note>{`**${perSampling.length}** comparable sampling(s) for this view · a point is listed when **at least ${share}%** of the samplings made it`}</Note>
          ) : null}
          {sliderMsg ? <Note>{sliderMsg}</Note> : null}
          {perSampling.length && !listed.length ? (
            <Warn>{`No point reached ${share}% of ${perSampling.length} samplings. That is not an empty result: the model disagreed with itself, which is the strongest signal here that this view needs a person rather than a sentence. Highest support was ${scored.reduce((m, s) => Math.max(m, s.g.count), 0)} of ${perSampling.length}.`}</Warn>
          ) : null}
          {listed.map(({ g }, i) => <RecCard key={`${g.key}-${i}`} group={g} store={store} />)}
          {hidden.length ? (
            <>
              <Note>{`${hidden.length} point(s) raised by fewer than ${share}% of the samplings are not shown here — Everything recorded below.`}</Note>
              <Expander title={`Everything recorded (${scored.length})`}>
                {hidden.map(({ g }, i) => <RecCard key={`${g.key}-h-${i}`} group={g} store={store} />)}
              </Expander>
            </>
          ) : null}
          {!groups.length && !busy && !runs.length && llmReady(settings) ? (
            <Info>Nothing generated yet — press **Generate recommendations** to ask the model for this view's advice.</Info>
          ) : null}
        </>
      ) : (
        runs.length ? (
          runs.map((r, i) => (
            <div key={i}>
              <Expander title={`Sampling ${i + 1} — prompt sent`}>
                <pre className="eid-pre">{`${r.system}\n\n=== USER ===\n\n${r.user}`}</pre>
              </Expander>
              <Expander title={`Sampling ${i + 1} — raw reply`}>
                <Note>
                  {`${r.model || settings.model} · ${r.usage ? `**${(r.usage.total_tokens || 0).toLocaleString()} tokens** · prompt ${(r.usage.prompt_tokens || 0).toLocaleString()} · completion ${(r.usage.completion_tokens || 0).toLocaleString()}` : "no usage reported"} · ${hm(r.seconds || 0)}${r.finish ? ` · finish: ${r.finish}` : ""}`}
                </Note>
                <pre className="eid-pre">{r.rawText || r.error || "(no text)"}</pre>
              </Expander>
            </div>
          ))
        ) : <Info>The prompt and raw reply of every call are recorded here, so what the model was shown is auditable.</Info>
      )}
    </>
  );
}
