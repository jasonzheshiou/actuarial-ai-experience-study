// SlideReport.jsx — the Report Builder, ported from slide_08_report_builder: two tabs
// (Preview & build / Section prompts). Model-written sections sit inside a fixed
// deterministic frame (reportkit.js); nothing enters the document that the reviewer
// did not tick in, and a section's stored text is only reusable when it was written
// from the current prompt under the current settings — hashes decide, never time.
import React, { useEffect, useMemo, useState } from "react";
import { SegTabs, Info, Warn, Note, Expander, MD, ReportMD } from "../common.jsx";
import { DetailChart, DetailTable, sevColour } from "./SlideStats.jsx";
import { loadLLMSettings, llmReady, chat } from "../../core/llm.js";
import { summaryPack, yearPack, findingsPack, SYSTEM_RULES } from "../llmpacks.js";
import { measureLabel } from "../slices.js";
import { STAT, LLM, dataIdentity, entries as kbEntries, remove as kbRemove } from "../knowledge.js";
import {
  catalog, saveSection, addSection, removeSection, toggleSection, loadDraft, draftState,
  cfgSha, startSection, jobFor, useJobs, nextMissing, hm,
  curatedBlock, CURATED_LABEL, buildPrompted, finalizeReport, recordBuild, promptSha,
  loadGlobalInto, restoreBuiltins, globalCatalog, restoreGlobalBuiltins,
  savedReport, saveReport, removeReport, reportInputsHashes,
} from "../reportkit.js";

const i0 = (v) => (v == null ? "n/a" : Math.round(Number(v)).toLocaleString("en-US"));
const ymd = (v) => (v ? `${Math.floor(v / 10000)}-${String(Math.floor(v / 100) % 100).padStart(2, "0")}-${String(v % 100).padStart(2, "0")}` : "");
const pad = (n) => String(n).padStart(2, "0");
const stamp = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
const fmtInt = (v) => (v == null ? "n/a" : Math.round(Number(v)).toLocaleString("en-US"));

// The KB panel that sits at the top of the build tab (verbatim strings from _render).
function kbPanel(selection, dataSha, bump) {
  const nStat = selection.stat.length;
  const nLLM = selection.llm.length;
  const snapshot = dataSha && !dataSha.startsWith("fp:") ? ` (data \`${dataSha.slice(0, 12)}\`)` : "";
  if (!selection.entries.length) {
    return (
      <Warn>{`📚 **The report knowledge base is empty for this data.** The curated advice has nothing to say, because advice enters a report only once a reviewer adds it — use **📚 Add to report** on the Statistical Screen or the LLM Recommendations slide. Prompted sections are separate: they write from the calculated fact sheet for their prompt.`
        + (dataSha ? `\n\n_Current data: \`${dataSha}\`._` : "")}</Warn>
    );
  }
  const rows = selection.entries.map((e) => (
    <div key={`${e.kind}|${e.ref}`} style={{ margin: ".5rem 0" }}>
      <MD text={`${e.kind === STAT ? "📊" : "🤖"} **${e.subject || e.ref}** — ${e.headline || ""}`} />
      <div className="eid-dim" style={{ fontSize: ".84rem" }}>
        <MD text={
          `\`${e.ref}\` · added ${e.created}` +
          (e.kind === LLM && e.matches ? (() => {
            const ids = e.matches.split(", ").filter(Boolean);
            const also = ids.filter((id) => selection.stat.includes(id));
            return " · same insight as 📊 " + ids.slice(0, 3).map((id) => `\`${id}\``).join(", ")
              + (also.length ? " (also curated)" : " — the finding itself is not curated");
          })() : "")
        } />
      </div>
      <button
        className="eid-btn" style={{ marginTop: ".25rem", fontSize: ".84rem" }}
        title="Take this out of the report knowledge base; the report will no longer write it."
        onClick={() => { kbRemove(e.kind, e.ref, dataSha); bump(); }}
      >Remove</button>
    </div>
  ));
  return (
    <>
      <Info>{`📚 **Report knowledge base**${snapshot} — ${nStat} calculated finding${nStat === 1 ? "" : "s"} and ${nLLM} model recommendation${nLLM === 1 ? "" : "s"} curated by the reviewer. Prompted sections write from the calculated fact sheet; this curation is what the record shows the reviewer chose to stand behind.`}</Info>
      <Expander title="Knowledge base contents">{rows}</Expander>
    </>
  );
}

function makeRunner(store, sha, thinking, setNote) {
  return async (section) => {
    const settings = loadLLMSettings();
    if (!llmReady(settings)) throw new Error("no model configured — set one on the LLM Recommendations page");
    if (!store.stats) throw new Error("the statistical screen has not been calculated for this view");
    const scope = store.measure;
    const lines = [...summaryPack(store, scope), ...yearPack(store, scope), ...findingsPack(store.stats, scope)];
    const evidence = lines.join("\n");
    const cb = curatedBlock(kbEntries(null, sha));
    const user = `${section.prompt}\n\nFACT SHEET — the calculated figures for this view:\n${evidence}`
      + (cb ? `\n\n${CURATED_LABEL}\n${cb}` : "");
    const { text, raw } = await chat(settings, [
      { role: "system", content: SYSTEM_RULES },
      { role: "user", content: user },
    ], { maxTokens: thinking === "fast" ? Math.min(settings.maxTokens || 65536, 16384) : undefined });
    const body = String(text).trim();
    const norm = evidence.replace(/,/g, "");
    const nums = (body.match(/\d+(?:\.\d+)?/g) || []).filter((n, i, a) => a.indexOf(n) === i && n.length > 2);
    const flagged = nums.filter((n) => !norm.includes(n));
    const checked = flagged.length ? `flagged: ${flagged.slice(0, 6).join(", ")}` : "clean";
    const tokens = raw && raw.usage ? (raw.usage.total_tokens || 0) : 0;
    setNote({ key: section.section_id, text: `Section “${section.title}” written — ${tokens.toLocaleString("en-US")} tokens; figures ${checked}.` });
    return { body, model: settings.model, tokens, checked };
  };
}

function SectionRow({ store, dataSha, section, cfgValue, thinking, note, setNote, figIndex }) {
  const [, force] = useState(0);
  const tick = () => force((n) => n + 1);
  const draft = loadDraft(dataSha, section.section_id);
  const job = jobFor(dataSha, section.section_id);
  const state = draftState(section, draft, cfgValue);
  const running = job && job.status === "running";
  const [inc, setInc] = useState(section.included !== false);
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, [running]);
  const generate = (cascade) => startSection(dataSha, section, {
    cfgShaValue: cfgValue, thinking, cascade,
    runner: makeRunner(store, dataSha, thinking, setNote),
  });
  let caption;
  if (running) caption = `✍️ Writing “${section.title}”… ${hm(Date.now() - job.started)} so far. This page refreshes on its own; leaving it changes nothing.`;
  else if (job && job.status === "error") caption = `Section “${section.title}” failed: ${job.error}`;
  else if (state === "current") caption = `✅ written ${draft.created} · ${draft.diag.model} · ${fmtInt(draft.diag.tokens)} tokens · figures ${draft.diag.checked}`;
  else if (state === "stale") caption = "⚠️ a draft exists, but the prompt or the analysis settings changed since it was written — regenerate before building";
  else caption = "· not generated yet";
  return (
    <div className="eid-box" style={{ margin: ".55rem 0", padding: ".5rem .7rem" }}>
      <div style={{ display: "flex", alignItems: "center", gap: ".6rem", flexWrap: "wrap" }}>
        <label style={{ display: "flex", alignItems: "center", gap: ".4rem", margin: 0 }}
          title="Include this section in the built document.">
          <input type="checkbox" checked={inc} style={{ width: "auto" }}
            onChange={(e) => { toggleSection(dataSha, section.section_id, e.target.checked); setInc(e.target.checked); }} />
          <b>{section.title}</b>
        </label>
        <span className="eid-dim" style={{ fontSize: ".82rem" }}>{caption}</span>
        <span style={{ marginLeft: "auto", display: "flex", gap: ".45rem" }}>
          <button className="eid-btn" style={{ fontSize: ".84rem" }} disabled={running}
            title="Ask the model to write this section from its prompt, against the facts the statistical screen calculated for it. One section at a time — the endpoint answers serially."
            onClick={() => generate(false)}
          >{running ? "Generating…" : state === "current" ? "Redo" : "Generate"}</button>
        </span>
      </div>
      {draft && !running ? (
        <Expander title="Section text">
          <div style={{ maxHeight: "26rem", overflow: "auto", paddingRight: ".4rem" }}><ReportMD text={draft.body} figureOf={figIndex.figureOf} knownIds={figIndex.ids} /></div>
        </Expander>
      ) : null}
      {note.key === section.section_id && note.text ? <Note>{note.text}</Note> : null}
    </div>
  );
}

export function SlideReport({ store, state }) {
  const { dataSha } = dataIdentity(store.bundle);
  const [tab, setTab] = useState(0);
  const [, setKbTick] = useState(0);
  const bump = () => setKbTick((t) => t + 1);
  const [thinking, setThinking] = useState(() => localStorage.getItem("eid.reportdepth") || "full");
  const [built, setBuilt] = useState(null);
  const [err, setErr] = useState("");
  const [note, setNote] = useState({});
  const [addTitle, setAddTitle] = useState("");
  const [addPrompt, setAddPrompt] = useState("");
  const [editing, setEditing] = useState(null);
  useJobs();

  const kbList = kbEntries(null, dataSha);
  const selection = {
    stat: kbList.filter((e) => e.kind === STAT).map((e) => e.ref),
    llm: kbList.filter((e) => e.kind === LLM).map((e) => e.ref),
    entries: kbList,
  };
  const meta = store.bundle.meta || {};
  const view = {
    measure: measureLabel(store.measure) || store.measure,
    factor: store.factor || "No factor",
    window: `${ymd(store.cfg.study_start)} to ${ymd(store.cfg.study_end)}`,
    confidence: `${Math.round((store.cfg.confidence_level || 0.95) * 100)}%`,
    numerator_basis: store.cfg.numerator_basis,
    rate_scale: `per ${i0(store.cfg.scale_factor)}`,
  };
  const cfgValue = cfgSha(view);
  // A section body cites calculated findings inline ("id=level|IP"); the viewer
  // turns each citation into that finding's own figure, drawn once beside its
  // first citation. Ids are matched longest-first so "…|IP Termination and
  // recovery" cannot be stolen by the shorter "…|IP".
  const figIndex = useMemo(() => {
    const byId = {};
    for (const f of (store.stats && store.stats.findings) || []) byId[f.id] = f;
    const ids = Object.keys(byId).sort((a, b) => b.length - a.length);
    const figureOf = (fid) => {
      const f = byId[fid];
      if (!f || !f.detail || !f.detail.rows || !f.detail.rows.length) return null;
      return (f.detail.plot && Object.keys(f.detail.plot).length)
        ? <DetailChart detail={f.detail} color={sevColour(f)} />
        : <DetailTable detail={f.detail} />;
    };
    return { ids, figureOf };
  }, [store.stats]);
  const sections = catalog(dataSha);
  const facts = [...summaryPack(store, store.measure), ...yearPack(store, store.measure), ...(store.stats ? findingsPack(store.stats, store.measure) : [])]
    .join("\n").split("\n").length;
  const settings = loadLLMSettings();

  const build = async () => {
    setErr("");
    const included = sections.filter((s) => s.included !== false);
    if (!included.length) { setErr("Tick at least one section to include first."); return; }
    const bad = included.filter((s) => draftState(s, loadDraft(dataSha, s.section_id), cfgValue) !== "current");
    if (bad.length) {
      setErr(`Not built — these included sections have no current text: ${bad.map((s) => `“${s.title}”`).join(", ")}. Press **Generate** (or *Generate the missing ones*) and build again once each shows ✅. Building with gaps would publish a document that silently leaves questions unanswered.`);
      return;
    }
    const entries = included.map((s) => {
      const d = loadDraft(dataSha, s.section_id);
      return {
        id: s.section_id, title: s.title, body: d.body,
        provenance: `Written by \`${d.diag.model}\` on ${d.created} from the section prompt; evidence: the view's aggregate fact sheet (${facts} lines); figures ${d.diag.checked}; answer complete: yes`,
      };
    });
    const promptsUsed = included.map((s) => ({ title: s.title, prompt: s.prompt }));
    const ctx = {
      view: { ...view, fingerprint: meta.fingerprint },
      stats: store.stats,
      knowledge: selection,
      dataSha,
      facts,
      modelNote: settings.model,
      threshold: store.cfg.full_credibility_threshold ?? 1082.41,
      generated: stamp(new Date()),
    };
    const raw = buildPrompted(ctx, entries, promptsUsed, selection.entries);
    // Hash the deterministic build; the hash line is appended after hashing, so the hash
    // never covers itself. recordBuild keeps the trace from this hash back to the inputs.
    finalizeReport(raw).then(({ text, sha256 }) => {
      recordBuild({
        at: new Date().toISOString(), sha256, dataSha,
        fingerprint: meta.fingerprint || "",
        view: `${measureLabel(store.measure)} / ${store.factor || "No factor"}`,
        n_sections: entries.length, facts, model: settings.model,
        kb_stat: selection.entries.filter((e) => e.kind === STAT).map((e) => e.ref),
        kb_llm: selection.entries.filter((e) => e.kind === LLM).map((e) => e.ref),
        prompts_used: promptsUsed.map((p) => ({ title: p.title, prompt_sha: promptSha(p.title, p.prompt) })),
      });
      setBuilt({ text, sha256, at: new Date(), n: entries.length });
    });
  };

  const download = () => {
    const name = `experience_report_${String(meta.fingerprint || "view").slice(0, 16)}`;
    const url = URL.createObjectURL(new Blob([built.text], { type: "text/markdown" }));
    const a = document.createElement("a");
    a.href = url; a.download = `${name}.md`; a.click();
    URL.revokeObjectURL(url);
  };

  // The one saved report for this data: save → replace → remove, never two.
  const [savedTick, setSavedTick] = useState(0);
  const saved = (() => { void savedTick; return savedReport(dataSha); })();
  const doSaveReport = async () => {
    const inc = sections.filter((s) => s.included !== false);
    const drafts = {};
    for (const s of inc) { const d = loadDraft(dataSha, s.section_id); if (d) drafts[s.section_id] = d; }
    let recsRaw = "";
    try { recsRaw = localStorage.getItem("eid.recs") || ""; } catch { recsRaw = ""; }
    const inputs = await reportInputsHashes({
      store, dataSha, fingerprint: meta.fingerprint,
      included: inc, drafts, kbEntries: selection.entries, recsRaw,
    });
    await saveReport(dataSha, {
      sha256: built.sha256, chars: built.text.length, n_sections: built.n,
      built_at: built.at ? new Date(built.at).toISOString() : new Date().toISOString(),
      saved_at: new Date().toISOString(),
      view: `${view.measure} / ${view.factor}`, cfg_sha: cfgValue, model: settings.model,
      text: built.text, ...inputs,
    });
    setSavedTick((t) => t + 1);
    setNote({ text: saved
      ? "The saved report was replaced — the audit trail now carries only this document and its input hashes."
      : "The report is saved — the audit trail shows exactly this document and every input hash behind it. One report per data snapshot; saving again replaces it." });
  };
  const doRemoveReport = () => {
    removeReport(dataSha);
    setSavedTick((t) => t + 1);
    setNote({ text: "The saved report was removed — this data now has no report on record." });
  };

  const addNew = (title, prompt, clear) => {
    if (!title.trim() && !prompt.trim()) return;
    addSection(dataSha, title, prompt);
    clear();
    setNote({ text: `Section “${title.trim() || "New section"}” added to this bundle` });
  };

  const runMissing = () => {
    const nxt = nextMissing(dataSha, cfgValue);
    if (!nxt) { setNote({ text: "Every included section already has current text." }); return; }
    startSection(dataSha, nxt, {
      cfgShaValue: cfgValue, thinking, cascade: true,
      runner: makeRunner(store, dataSha, thinking, setNote),
    });
  };

  return (
    <>
      <h2 className="slide-h">Report Builder</h2>
      <hr className="hair" />
      <Info>One document, assembled from independently removable sections. The statistics are recomputed as part of every build, so what downloads is exactly what this view says right now — including the method appendix and bundle fingerprint a reviewer needs to check it.</Info>
      <SegTabs options={["Preview & build", "Section prompts"]} index={tab} set={setTab} />

      {tab === 0 ? (
        <>
          {kbPanel(selection, dataSha, bump)}
          <div style={{ margin: ".8rem 0 .2rem 0" }}>
            <label style={{ fontSize: ".85rem" }}
              title="How the model writes each section, same as Ask the Data: full reasoning is markedly better on judgement sections and takes minutes; fast answers in seconds. Applies to sections generated while it is set.">
              Reasoning depth for section generation&nbsp;
              <select className="eid-input" style={{ marginLeft: ".3rem", width: "auto" }} value={thinking}
                onChange={(e) => { setThinking(e.target.value); localStorage.setItem("eid.reportdepth", e.target.value); }}>
                <option value="fast">fast — no thinking tokens</option>
                <option value="full">full reasoning</option>
              </select>
            </label>
          </div>
          <MD text={"**Sections in this report** — tick the ones to include; press **Generate** to have the model write one from its prompt (the prompt tab edits what each says). Generation is safe to leave: finishing sections land in the record even if you navigate away."} />
          {!llmReady(settings) ? <Warn>The model is not configured — set an endpoint on the LLM Recommendations page before writing sections.</Warn> : null}
          {sections.map((s) => (
            <SectionRow key={s.section_id} store={store} dataSha={dataSha} section={s}
              cfgValue={cfgValue} thinking={thinking} note={note} setNote={setNote} figIndex={figIndex} />
          ))}
          <div style={{ margin: ".7rem 0" }}>
            <button className="eid-btn"
              title="Starts the first missing section now, and the chain starts the next when each finishes — it runs in this page, so navigating elsewhere in the app lets it finish; closing the tab stops it. Sections already written from the current prompt are left alone."
              onClick={runMissing}
            >Generate the missing ones (one at a time)</button>
          </div>
          <Expander title="Add a section">
            <label>New section title
              <input className="eid-input" placeholder="e.g. Reinsurance impact" value={addTitle} onChange={(e) => setAddTitle(e.target.value)} />
            </label>
            <label style={{ marginTop: ".5rem", display: "block" }}>What the model should write
              <textarea className="eid-input" rows={4} placeholder="Describe the section — the words decide which calculated facts the model sees." value={addPrompt} onChange={(e) => setAddPrompt(e.target.value)} />
            </label>
            <button className="eid-btn" style={{ marginTop: ".5rem" }}
              onClick={() => addNew(addTitle, addPrompt, () => { setAddTitle(""); setAddPrompt(""); })}>Add section</button>
          </Expander>
          <div style={{ display: "flex", gap: ".7rem", margin: "1rem 0" }}>
            <button className="eid-btn primary" onClick={build}>Build report</button>
            {built ? <button className="eid-btn" onClick={download}>Download Markdown</button> : null}
          </div>
          {err ? <Warn>{err}</Warn> : null}
          {note.text && !note.key ? <Note>{note.text}</Note> : null}
          {built ? (
            <>
              <div className="eid-dim" style={{ fontSize: ".85rem", margin: ".3rem 0" }}>
                {`${built.text.length.toLocaleString("en-US")} characters · ${built.n} sections · generated ${stamp(built.at)} for ${view.measure} / ${view.factor} · sha256 \`${(built.sha256 || "").slice(0, 16)}…\``}
              </div>
              <div style={{ maxHeight: "60vh", overflow: "auto", border: "1px solid var(--hair)", borderRadius: 4, padding: "0 .9rem .6rem" }}><ReportMD text={built.text} figureOf={figIndex.figureOf} knownIds={figIndex.ids} /></div>
              <div className="eid-box" style={{ marginTop: ".6rem" }}>
                {saved ? (
                  <>
                    <b>{built.sha256 === saved.sha256
                      ? "✅ The saved report — this build is the document on record"
                      : "⚠️ A saved report exists for this data, but this build is a different document"}</b>
                    <div className="eid-dim" style={{ fontSize: ".85rem", margin: ".3rem 0" }}>
                      {`Report hash ${String(saved.sha256).slice(0, 16)}… · data ${String(saved.data && saved.data.data_sha || "").slice(0, 16)} · saved ${String(saved.saved_at).replace("T", " ").slice(0, 16)}`}
                      {saved.replaces ? ` · replaces ${String(saved.replaces.sha256).slice(0, 12)}…` : ""}
                    </div>
                    <div style={{ display: "flex", gap: ".6rem", flexWrap: "wrap" }}>
                      {built.sha256 !== saved.sha256 ? <button className="eid-btn primary" onClick={doSaveReport}>Replace the saved report</button> : null}
                      <button className="eid-btn" onClick={doRemoveReport}>Remove the saved report</button>
                    </div>
                  </>
                ) : (
                  <>
                    <b>No saved report for this data</b>
                    <div className="eid-dim" style={{ fontSize: ".85rem", margin: ".3rem 0" }}>
                      Saving records exactly this document as the one report for these data — hashed against the data bytes, the calculated statistical screen, every recorded recommendation and every saved insight. The Audit Trail then shows this report and nothing else; saving again replaces it.
                    </div>
                    <button className="eid-btn primary" onClick={doSaveReport}>Save this report</button>
                  </>
                )}
              </div>
            </>
          ) : saved ? (
            <div className="eid-box">
              <b>📚 The saved report for this data</b>
              <div className="eid-dim" style={{ fontSize: ".85rem", margin: ".3rem 0" }}>
                {`Report hash ${String(saved.sha256).slice(0, 16)}… · ${saved.chars.toLocaleString("en-US")} characters · ${saved.n_sections} sections · saved ${String(saved.saved_at).replace("T", " ").slice(0, 16)}`}
              </div>
              <div style={{ display: "flex", gap: ".6rem", flexWrap: "wrap" }}>
                <button className="eid-btn" onClick={() => setBuilt({ text: saved.text, sha256: saved.sha256, at: new Date(saved.saved_at), n: saved.n_sections })}>Show the saved report</button>
                <button className="eid-btn" onClick={doRemoveReport}>Remove the saved report</button>
              </div>
            </div>
          ) : (
            <Info>Nothing built yet — generate the sections you ticked, then press Build report.</Info>
          )}
        </>
      ) : (
        <>
          <MD text={`Each section's prompt is the instruction the model is given, and its words also decide *which calculated facts the model is shown* — the same per-question retrieval Ask the Data uses. Prompts for this bundle (data \`${dataSha ? dataSha.slice(0, 12) : "—"}\`) live in the record and survive restarts; the global defaults below are what a new bundle starts life with.`} />
          {sections.map((s) => (
            <div key={s.section_id} className="eid-box" style={{ margin: ".5rem 0", padding: ".5rem .7rem" }}>
              <div style={{ display: "flex", alignItems: "center", gap: ".6rem" }}>
                <b>{s.title || "Untitled section"}</b>
                {s.included === false ? <span className="eid-dim" style={{ fontSize: ".82rem" }}><MD text="_not ticked into the report_" /></span> : null}
                <span style={{ marginLeft: "auto", display: "flex", gap: ".45rem" }}>
                  <button className="eid-btn" style={{ fontSize: ".84rem" }} onClick={() => setEditing({ ...s })}>Edit</button>
                  <button className="eid-btn" style={{ fontSize: ".84rem" }}
                    onClick={() => { removeSection(dataSha, s.section_id); setNote({ text: `“${s.title}” removed` }); }}>Delete</button>
                </span>
              </div>
              {editing && editing.section_id === s.section_id ? (
                <div style={{ marginTop: ".5rem" }}>
                  <label style={{ display: "block" }}>Title
                    <input className="eid-input" value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} />
                  </label>
                  <label style={{ marginTop: ".5rem", display: "block" }}>Prompt — what the model should write for this section
                    <textarea className="eid-input" rows={7} value={editing.prompt} onChange={(e) => setEditing({ ...editing, prompt: e.target.value })} />
                  </label>
                  <div style={{ display: "flex", gap: ".45rem", marginTop: ".5rem" }}>
                    <button className="eid-btn"
                      onClick={() => { saveSection(dataSha, editing.section_id, { title: editing.title, prompt: editing.prompt }); setNote({ text: `“${editing.title}” saved` }); setEditing(null); }}>Save</button>
                    <button className="eid-btn" onClick={() => setEditing(null)}>Cancel</button>
                  </div>
                </div>
              ) : (
                <div className="eid-dim" style={{ fontSize: ".85rem", marginTop: ".3rem", whiteSpace: "pre-wrap" }}>{s.prompt}</div>
              )}
            </div>
          ))}
          <div style={{ margin: ".7rem 0", display: "flex", gap: ".6rem", flexWrap: "wrap" }}>
            <button className="eid-btn" onClick={() => setNote({ text: `Global defaults loaded — ${loadGlobalInto(dataSha)}` })}>Load global defaults over this bundle</button>
            <button className="eid-btn" onClick={() => setNote({ text: `Built-in sections restored — ${restoreBuiltins(dataSha)}` })}>Restore built-in defaults</button>
          </div>
          <Expander title="Add a section">
            <input className="eid-input" placeholder="A section the report should have" value={addTitle} onChange={(e) => setAddTitle(e.target.value)} />
            <textarea className="eid-input" rows={4} style={{ marginTop: ".5rem" }} placeholder="What the model should write, and which measures or figures it concerns" value={addPrompt} onChange={(e) => setAddPrompt(e.target.value)} />
            <button className="eid-btn" style={{ marginTop: ".5rem" }}
              onClick={() => addNew(addTitle, addPrompt, () => { setAddTitle(""); setAddPrompt(""); })}>Add section</button>
          </Expander>
          <h3>Global defaults</h3>
          {globalCatalog().map((g) => (
            <div key={g.section_id} className="eid-dim" style={{ fontSize: ".85rem", margin: ".25rem 0" }}>
              {g.included === false ? "○ " : "● "}<b>{g.title}</b>
            </div>
          ))}
          <button className="eid-btn" style={{ marginTop: ".5rem" }}
            onClick={() => { restoreGlobalBuiltins(); setNote({ text: "Global defaults restored to the built-ins" }); }}>Restore global defaults to built-ins</button>
        </>
      )}
    </>
  );
}
