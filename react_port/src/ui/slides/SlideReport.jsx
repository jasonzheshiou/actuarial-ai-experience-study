// SlideReport.jsx — the Report Builder, written the way Streamlit writes it: only what
// the reviewer added to the knowledge base becomes report content; nothing that was
// merely calculated counts. The browser build writes the curated set deterministically
// (the forced "exactly as filed" block Streamlit appends when a model section misses an
// insight IS the browser build); Streamlit's four prompted model-written sections,
// their prompts tab, HTML/zip exports stay in the Streamlit app (documented adaptation).
import React, { useState } from "react";
import { Info, Warn, Expander, MD } from "../common.jsx";
import { STAT, LLM, dataIdentity, entries as kbEntries, remove } from "../knowledge.js";

const icon = (kind) => (kind === "stat" ? "📊" : "🤖");
const pad = (n) => String(n).padStart(2, "0");
const stamp = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;

function kbPanel(selection, dataSha, setKbTick) {
  const nStat = selection.stat.length;
  const nLLM = selection.llm.length;
  const snapshot = dataSha && !dataSha.startsWith("fp:") ? ` (data \`${dataSha.slice(0, 12)}\`)` : "";
  const rows = selection.entries.map((e) => (
    <div key={`${e.kind}|${e.ref}`} style={{ margin: ".5rem 0" }}>
      <MD text={`${icon(e.kind)} **${e.subject || e.ref}** — ${e.headline || ""}`} />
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
        onClick={() => { remove(e.kind, e.ref, dataSha); setKbTick((t) => t + 1); }}
      >Remove</button>
    </div>
  ));
  if (!selection.entries.length) {
    return (
      <Warn>{`📚 **The report knowledge base is empty for this data.** The curated advice has nothing to say, because advice enters a report only once a reviewer adds it — use **📚 Add to report** on the Statistical Screen or the LLM Recommendations slide.`
        + (dataSha ? `\n\n_Current data: \`${dataSha}\`._` : "")}</Warn>
    );
  }
  return (
    <>
      <Info>{`📚 **Report knowledge base**${snapshot} — ${nStat} calculated finding${nStat === 1 ? "" : "s"} and ${nLLM} model recommendation${nLLM === 1 ? "" : "s"} curated by the reviewer. This curation is what the record shows the reviewer chose to stand behind.`}</Info>
      <Expander title="Knowledge base contents">{rows}</Expander>
    </>
  );
}

function buildDocument(store, selection, dataSha) {
  const meta = store.bundle.meta || {};
  const stats = store.stats;
  const out = [];
  const sections = [];

  // 1 — scope + identity, the chassis lines the Streamlit build binds the document to.
  const viewLine = `- **View**: ${store.measure || "All"} · ${store.factor || "No factor"} · window ${meta.study_start || "?"} to ${meta.study_end || "?"} · confidence ${store.cfg.confidence_level}`;
  out.push("# Experience investigation — A/E review\n");
  out.push("## Purpose and basis\n");
  out.push(`- **Source and identity** — one closed bundle \`${meta.fingerprint || "unknown"}\`, its contents hashed \`${dataSha || "unhashed"}\`. The reviewer's knowledge base is bound to that same hash, so this document and the curation behind it describe the same bytes and nothing else.`);
  out.push(viewLine + "\n");
  sections.push("scope");

  // 2 — curated calculated findings, in curation order (created, id), each with the
  // figures the current calculated run holds for it when the run is present.
  out.push("## Curated findings\n");
  const run = (stats && stats.findings) || [];
  const byId = new Map(run.map((f) => [f.id, f]));
  const statEntries = selection.entries.filter((e) => e.kind === STAT);
  if (!statEntries.length) {
    out.push("_Nothing from this view has been added to the report knowledge base._\n");
  } else {
    for (const e of statEntries) {
      const f = byId.get(e.ref);
      const sev = f ? (f.finalSeverity || f.severity || "").toUpperCase() : "";
      out.push(`- **[${sev}]** ${f ? f.headline : e.headline}`);
      if (f && f.method) out.push(`  _Method: ${f.method}_`);
      if (!f) out.push("  _Recorded against an earlier run of this view — rerun Calculate statistics to refresh the figures._");
    }
    out.push("");
  }
  sections.push("curated findings");

  // 3 — the forced block, verbatim format: every curated entry exactly as filed.
  out.push("## Recorded insights, added here exactly as filed\n");
  if (!selection.entries.length) {
    out.push("_Nothing has been added to the report knowledge base, so there is nothing to record here._\n");
  } else {
    for (const e of selection.entries) {
      out.push(`- ${icon(e.kind)} **${e.subject || e.ref}** — ${e.headline || ""}  `);
      out.push(`  _${e.kind} · ref \`${e.ref}\` · recorded ${String(e.created).slice(0, 10)}_`);
    }
    out.push("");
  }
  sections.push("recorded insights");

  // footer — the same disclosure lines the Streamlit footer carries.
  const banner = (stats && stats.banner) || {};
  const counts = banner.counts;
  const detectors = new Set(run.map((f) => f.detector).filter(Boolean)).size;
  out.push("---\n");
  out.push(`- **Bundle fingerprint**: \`${meta.fingerprint || "unknown"}\``);
  out.push(viewLine.replace("- **View**: ", "- **View**: "));
  if (counts) {
    out.push(`- **Statistics**: ${((stats && stats.findings) || []).length} findings (${counts.material} material, ${counts.watch} watch) across ${detectors || "—"} deterministic detectors`);
  }
  out.push(`- **Report knowledge base**: this document is written only from the insights added to the knowledge base — ${selection.stat.length} calculated finding${selection.stat.length === 1 ? "" : "s"} and ${selection.llm.length} model recommendation${selection.llm.length === 1 ? "" : "s"}, curated by the reviewer${run.length ? ` from the ${run.length} findings this view calculated` : ""}.`);
  if (dataSha) out.push(`- **Data snapshot**: the curation above belongs to these exact bytes (content \`${dataSha}\`) — change the data and the knowledge base starts fresh against the new one.`);
  out.push("- **Model**: not used — this embedded build writes the curated set deterministically.");
  out.push("- Deterministic findings were calculated by the dashboard's own statistical screen and reproduce under rerun.");
  out.push(`- Generated ${stamp(new Date())}`);
  return { text: out.join("\n") + "\n", sections: sections.length };
}

export function SlideReport({ store, state }) {
  const { dataSha } = dataIdentity(store.bundle);
  const [text, setText] = useState("");
  const [builtAt, setBuiltAt] = useState(null);
  const [kbTick, setKbTick] = useState(0);
  void kbTick; // knowledge edits re-render this panel through the tick

  const list = kbEntries(null, dataSha);
  const selection = {
    stat: list.filter((e) => e.kind === STAT).map((e) => e.ref),
    llm: list.filter((e) => e.kind === LLM).map((e) => e.ref),
    entries: list,
  };

  const build = () => {
    const doc = buildDocument(store, selection, dataSha);
    setText(doc.text);
    setBuiltAt(new Date());
  };
  const download = () => {
    const name = `experience_report_${String(store.bundle.meta.fingerprint || "view").slice(0, 16)}`;
    const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
    const a = document.createElement("a");
    a.href = url; a.download = name + ".md"; a.click();
    URL.revokeObjectURL(url);
  };

  const nothingCurated = !selection.entries.length;
  return (
    <>
      <h2 className="slide-h">Report Builder</h2>
      <hr className="hair" />
      <Info>One document, assembled from what the reviewer curated. The statistics are recomputed as part of every build, so what downloads is exactly what this view says right now — including the method appendix and bundle fingerprint a reviewer needs to check it.</Info>
      {kbPanel(selection, dataSha, setKbTick)}
      <div style={{ display: "flex", gap: ".7rem", margin: "1rem 0" }}>
        <button className="eid-btn primary" onClick={build} disabled={nothingCurated}>Build report</button>
        {text && <button className="eid-btn" onClick={download}>Download Markdown</button>}
      </div>
      {nothingCurated ? (
        <Info>Nothing to build yet — the Report Builder writes only what has been added to the knowledge base. Add insights on the Statistical Screen or the LLM Recommendations page first.</Info>
      ) : text ? (
        <>
          <div className="eid-dim" style={{ fontSize: ".85rem", margin: ".3rem 0" }}>
            {`${text.length.toLocaleString("en-US")} characters · ${builtAt ? "generated " + stamp(builtAt) + " for " + (store.measure || "All") + " / " + (store.factor || "No factor") : ""}`}
          </div>
          <pre className="eid-pre" style={{ maxHeight: "60vh", overflow: "auto" }}>{text}</pre>
        </>
      ) : (
        <Info>Nothing built yet — press Build report.</Info>
      )}
    </>
  );
}
