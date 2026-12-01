// SlideLLM.jsx — LLM Recommendations, in the Streamlit panel's own format:
// the reading analyst's JSON contract and the ledger fact sheet (recengine.js +
// llmpacks.js), a run row (Generate / reasoning depth / samplings / cost line), and a
// consensus view ported from slide_06's _render.py: one point per (subject, identity),
// a count bar "7 / 10 · 70%" beside it, the cited finding's figure between the point
// and the model's own sentence, and a "Show advice from" share slider. Repeated wordings
// are NOT re-listed — they are counted.
import React, { useEffect, useMemo, useRef, useState } from "react";
import { loadJSON, saveJSON } from "../persist.js";
import { SegTabs, Info, Warn, Note, Expander, KnowledgeToggle } from "../common.jsx";
import { STAT, LLM, dataIdentity, has as kbHas, entries as kbEntries, useKnowledge } from "../knowledge.js";
import { loadLLMSettings, saveLLMSettings, llmReady, chat } from "../../core/llm.js";
import { ledgerPack, findingsPack } from "../llmpacks.js";
import { measureLabel } from "../slices.js";
import { LLMSettings } from "../LLMSettings.jsx";
import { DetailChart, DetailTable, sevColour } from "./SlideStats.jsx";
import {
  READING_ANALYST, systemPrompt, userPrompt, extractJson, asRecommendation,
  checkRecommendations, assembleItems, buildClaims, splitClaims, subjectsFor,
  resolveCitations, pickFigureFinding, hm,
} from "../recengine.js";

const TABS = ["Recommendations", "Prompt and raw response"];
const RECS_KEY = "eid.recs";
const SHARE_KEY = "eid.share"; // "Show advice from" threshold, persisted across visits
const CALLS_KEY = "eid.llmcalls";
const ALL_SUBJECTS = "All subjects"; // Streamlit's ALL_SUBJECTS

function factSheetText(store, scope, factor) {
  return ledgerPack(store, scope, factor);
}
function findingsTextFor(store) {
  const parts = findingsPack(store.stats, "All");
  return parts.join("\n\n");
}

// ------------------------------------------------------------------ claim block
// Port of _claim_block: count bar + "N / total · P%" at the right, the point's identity
// at the left, the kind/analysts/wordings/95%-range line under it, the cited finding's
// figure between the point and the model's sentence, and an honest absence of a picture
// when the claim cites nothing calculated. ⚠ marks a point whose share clears the
// threshold but whose range straddles half — listed, not yet solid.
function ClaimBlock({ claim, shown, share, showSubject, listAll, store, batches }) {
  useKnowledge();
  const { dataSha, fingerprint } = dataIdentity(store.bundle);
  const cited = resolveCitations(claim.citations, store.stats);
  const statement = `${claim.subject} · ${claim.identity}. ${claim.wording}`;
  const figure = cited.length ? pickFigureFinding(cited, statement) : null;
  const detail = figure && figure.detail;
  const hasPlot = detail && detail.plot && Object.keys(detail.plot).length;
  const hasRows = detail && detail.rows && detail.rows.length;
  const [loP, hiP] = [Math.round(claim.interval[1] * 100), Math.round(claim.interval[2] * 100)];
  const straddles = claim.share * 100 >= share && !claim.firm;
  const ref = `consensus|${claim.subject}|${claim.identity}`;
  const known = kbHas(LLM, ref, dataSha);
  const statSet = new Set(kbEntries(STAT, dataSha).map((e) => e.ref));
  const overlap = cited.map((f) => f.id).filter((id) => statSet.has(id));
  const width = Math.max(2, Math.round(120 * claim.share));
  return (
    <div className="eid-box">
      <div style={{ display: "flex", gap: "1rem", alignItems: "flex-start", margin: ".4rem 0" }}>
        <div style={{ flex: 1, borderLeft: `4px solid ${shown ? "#2f6f8f" : "#d8dfe7"}`, paddingLeft: ".7rem" }}>
          <b>
            {claim.insight
              ? <>{claim.benefit || claim.subject} {claim.insight}{claim.period ? ` ${claim.period}` : ""}</>
              : (showSubject ? `${claim.subject} · ` : "") + claim.identity}
            {cited.length ? <span className="eid-dim" style={{ fontSize: ".84em" }}>{"  · 📊 same as Statistical Screen"}</span> : null}
          </b>
          <div className="eid-dim" style={{ fontSize: ".86rem" }}>
            {claim.kind} · {claim.analysts.join(", ")} · {claim.wordings.length} wording(s)
            {" · 95% range "}{loP}–{hiP}%
            {claim.insight ? ` · grouped as: ${claim.subject} — ${claim.identity}` : ""}
          </div>
        </div>
        <div style={{ textAlign: "right" }}>
          <div style={{ background: "#e9eef3", borderRadius: 3, height: 15, width: 120, marginLeft: "auto" }}>
            <div style={{ background: shown ? "#2f6f8f" : "#b9c4d0", width, height: 15, borderRadius: 3 }} />
          </div>
          <div style={{ fontSize: "1.05rem", fontWeight: 600 }}>
            {claim.count} / {claim.total}
            <span className="eid-dim" style={{ fontWeight: 400 }}> · {Math.round(claim.share * 100)}%</span>
          </div>
        </div>
        <div style={{ paddingTop: ".2rem" }}>{straddles ? "⚠" : ""}</div>
      </div>
      {hasPlot ? <DetailChart detail={detail} color={sevColour(figure)} />
        : hasRows ? <DetailTable detail={detail} /> : null}
      <Note>{`“${claim.wording}”`}</Note>
      {claim.figures.length ? (
        <Note>{`figures quoted: ${claim.figures.slice(0, 4).map((x) => `\`${x}\``).join(", ")}`}</Note>
      ) : null}
      {claim.unsourced.length ? (
        <Warn>{`Figures here that were not in the block given to the model: ${claim.unsourced.map((v) => "`" + v + "`").join(", ")}. Treat as unverified.`}</Warn>
      ) : null}
      {listAll && !shown ? (
        <Note>{`hidden: ${claim.count} of ${claim.total} is under ${share}%`}</Note>
      ) : null}
      {claim.sentences.length > 1 ? (
        <Expander title={`The ${claim.sentences.length} sentences behind this point`}>
          {claim.sentences.map((s, i) => {
            const rec = s; // one per sampling that made this point
            const actions = (rec.actions || []).map((a) =>
              a && typeof a === "object" ? String(a.text ?? a.headline ?? JSON.stringify(a)) : String(a));
            return (
              <div key={i} style={{ marginBottom: ".6rem" }}>
                <Note>{`**sampling ${s.batch + 1}** — _${s.headline}_ · priority ${s.priority} · confidence ${s.confidence}`}</Note>
                {s.rationale ? <div style={{ paddingLeft: "1.2rem", fontSize: ".9rem" }}>{s.rationale}</div> : null}
                {actions.map((a, j) => <div key={j} style={{ paddingLeft: "2rem", fontSize: ".9rem" }}>• {a}</div>)}
              </div>
            );
          })}
        </Expander>
      ) : null}
      {overlap.length && !known ? (
        <Note>{`📚 The same insight is already in the report knowledge base as calculated ${overlap.length === 1 ? "finding" : "findings"} ${overlap.slice(0, 3).map((f) => "`" + f + "`").join(", ")} — adding this claim writes what the samplings agree on beside it, not a second copy of the finding.`}</Note>
      ) : null}
      <KnowledgeToggle
        kind={LLM} refId={ref} dataSha={dataSha} fingerprint={fingerprint}
        subject={claim.subject} headline={claim.wording} matches={cited.map((f) => f.id).join(", ")}
      />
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
  const [subject, setSubject] = useState(ALL_SUBJECTS);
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

  const factSheet = useMemo(() => factSheetText(store, state.measure, state.factor),
    [store, state.measure, state.factor]);
  const findings = useMemo(() => findingsTextFor(store), [store]);
  const signature = useMemo(() => JSON.stringify([
    state.measure, state.factor, store.stats?.banner?.key || null, factSheet.length,
  ]), [state.measure, state.factor, store.stats, factSheet.length]);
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
    setBusy(true); setError("");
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
        const parsed = extractJson(text);
        const finish = raw?.choices?.[0]?.finish_reason || null;
        if (finish === "length") {
          out.push({ ok: false, seconds: dt / 1000, error: `Cut off at the completion ceiling (${(settings.maxTokens || 65536).toLocaleString()} tokens asked for) before finishing. Narrow the view or lower the fact-sheet budget so the prompt leaves room for the whole answer.`, system: sys, user: usr, rawText: text });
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
    // Generations append: a press adds its samplings to the set already on screen,
    // so ten presses of one sampling show "7 / 10" counts together. A view change
    // (different signature) starts a fresh set instead of mixing views.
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
    if (!m.answered) setError("No sampling answered cleanly — the raw replies are on the transparency tab.");
    setBusy(false); setProgress(null);
  };

  const perSampling = runs.filter((r) => r.ok && r.recommendations).map((r) => assembleItems(r.recommendations, store.stats));
  const claimsAll = perSampling.length ? buildClaims(perSampling) : [];
  const subjectList = perSampling.length ? [ALL_SUBJECTS, ...subjectsFor(perSampling)] : [ALL_SUBJECTS];
  const claims = perSampling.length
    ? (subject === ALL_SUBJECTS ? claimsAll : buildClaims(perSampling, subject)) : [];
  const { adopted, exempt, hidden } = claims.length
    ? splitClaims(claims, share / 100) : { adopted: [], exempt: [], hidden: [] };
  const showSubject = subject === ALL_SUBJECTS;
  // A slider that changes nothing looks broken, so the caption speaks in the record's
  // own numbers about where the next move would bite (port of _render.py).
  const pts = claims.map((c) => Math.round(c.share * 100)).sort((a, b) => b - a);
  let sliderMsg = "";
  if (pts.length) {
    const listedP = pts.filter((p) => p >= share);
    const hidP = pts.filter((p) => p < share);
    sliderMsg = `🎚️ At ${share}% this view lists **${listedP.length + exempt.length} of ${pts.length}** recorded points`;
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
  const shownSet = new Set([...adopted, ...exempt]);
  const elapsedNow = busy && startedAt.current ? Math.round((Date.now() - startedAt.current) / 1000) : 0;

  return (
    <>
      <h2 className="slide-h">LLM Recommendations</h2>
      <hr className="hair" />
      <Note>
        One analyst pass — **the material reading** — over the calculated findings and
        the view's ledger fact sheet (the same lines the Streamlit panel sends: whole-book
        levels, the year path, the factor cut, the goodness-of-fit tests, the recovery line).
        The model must answer in JSON, may quote only figures it was given, and any figure
        it invents is named on its point. It reads the same figures the dashboard computed;
        it does not re-derive anything.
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
          {!perSampling.length && !busy && !runs.length && llmReady(settings) ? (
            <Info>Nothing generated yet — press **Generate recommendations** to ask the model for this view's advice.</Info>
          ) : null}
          {perSampling.length ? (
            <>
              <div style={{ display: "flex", gap: ".8rem", alignItems: "end", flexWrap: "wrap", margin: ".8rem 0 .4rem 0" }}>
                <label style={{ fontSize: ".85rem" }} title="Advice is counted per subject: a TPD point and a CI point are answers about different things. All subjects lists them together, each labelled with its own line.">Subject
                  <select className="eid-input" style={{ marginLeft: ".4rem" }} value={subject} disabled={busy}
                    onChange={(e) => setSubject(e.target.value)}>
                    {subjectList.map((s) => <option key={s} value={s}>{s}</option>)}
                  </select>
                </label>
                <label style={{ fontSize: ".85rem" }} title="The share of samplings a point needs before it is listed as advice. Half is the default because half is what a reader reads as a majority. It is a presentation choice; nothing is deleted by falling below it. The 95% range printed beside every count says how much that small sample can actually support — no second threshold needed.">Show advice from {share}%
                  <input type="range" min="5" max="100" step="5" value={share} disabled={busy}
                    style={{ marginLeft: ".4rem", verticalAlign: "middle" }}
                    onChange={(e) => setShare(Number(e.target.value))} />
                </label>
              </div>
              <Note>{`**${perSampling.length}** comparable sampling(s) for this view · a point is listed when **at least ${share}%** of the samplings made it`}</Note>
              {sliderMsg ? <Note>{sliderMsg}</Note> : null}
              {!adopted.length && !exempt.length ? (
                <Warn>{`No point reached ${share}% of ${perSampling.length} samplings. That is not an empty result: the model disagreed with itself, which is the strongest signal here that this view needs a person rather than a sentence. Highest support was ${Math.max(0, ...claims.map((c) => c.count))} of ${perSampling.length}.`}</Warn>
              ) : null}
              {adopted.map((c, i) => <ClaimBlock key={`a-${i}`} claim={c} shown share={share} showSubject={showSubject} store={store} batches={perSampling} />)}
              {exempt.length ? (
                <>
                  <Note>**Below the threshold and listed anyway, because these are instructions.** A check that came back in a third of the samplings is a weak statement about the data and a perfectly reasonable thing still to do.</Note>
                  {exempt.map((c, i) => <ClaimBlock key={`e-${i}`} claim={c} shown={false} share={share} showSubject={showSubject} store={store} batches={perSampling} />)}
                </>
              ) : null}
              {hidden.length ? (
                <>
                  <Note>{`${hidden.length} point(s) raised by fewer than ${share}% of the samplings are not shown here — Everything recorded below.`}</Note>
                  <Expander title={`Everything recorded (${claims.length})`}>
                    {claims.map((c, i) => <ClaimBlock key={`r-${i}`} claim={c} shown={shownSet.has(c)} share={share} showSubject={showSubject} listAll store={store} batches={perSampling} />)}
                  </Expander>
                </>
              ) : null}
            </>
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
