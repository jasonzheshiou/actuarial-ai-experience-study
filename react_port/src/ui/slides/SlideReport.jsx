// SlideReport.jsx — an investigation note assembled from independently removable
// sections, exactly as the Streamlit builder promises: deterministic sections need no
// model; the analyst narrative is the one optional model section.
import React, { useState } from "react";
import { Note, Warn, Info } from "../common.jsx";
import { loadLLMSettings, saveLLMSettings, llmReady, chat } from "../../core/llm.js";
import { contextPack, SYSTEM_RULES, measureLabel } from "../llmpacks.js";
import { LABELS } from "../slices.js";

const r3 = (v) => v == null ? "n/a" : Number(v).toFixed(3);
const r1 = (v) => v == null ? "n/a" : Number(v).toFixed(1);
const i0 = (v) => v == null ? "n/a" : Math.round(Number(v)).toLocaleString("en-US");

function mdTable(headers, rows) {
  return "| " + headers.join(" | ") + " |\n|" + headers.map(() => "---").join("|") + "|\n" +
    rows.map((r) => "| " + r.join(" | ") + " |").join("\n");
}

function buildReport(store, state, picked, narrative) {
  const meta = store.bundle.meta;
  const scope = state.measure;
  const rows = [...store.frames.ae_summary, ...store.frames.recovery_summary]
    .filter((r) => scope === "All" || r.Benefit === scope);
  const out = [];
  out.push("# Experience investigation — " + LABELS[scope] + " note");
  out.push("*Built in-browser from the embedded bundle. Bundle `" + meta.fingerprint +
    "` (" + i0(meta.n_policies) + " policies, sample scale " + (meta.sample_scale || 1) +
    "), study window " + meta.study_start + " → " + meta.study_end +
    ". Numerator basis: " + store.cfg.numerator_basis + "; confidence " + store.cfg.confidence_level +
    "; scale per " + i0(store.cfg.scale_factor) + " exposure years.*\n");
  if (picked.headline) {
    out.push("## Headline against assumption\n");
    out.push(mdTable(["Line", "A/E", "Byar CI", "Observed", "Expected", "Exposure years"],
      rows.map((r) => [LABELS[r.Benefit] || r.Benefit, r3(r.AERatio),
        r3(r.LowerCI) + "–" + r3(r.UpperCI), i0(r.ClaimCount), r1(r.ExpectedClaims), i0(r.PersonYears)])));
    out.push("\nA/E above 1.0 means more events than the bundle's own assumption predicted; a CI that still crosses 1.0 is not evidence of anything.\n");
  }
  if (picked.years) {
    out.push("## Yearly path\n");
    const yrs = [...store.frames.ae_by_year, ...store.frames.recovery_by_year]
      .filter((r) => scope === "All" || r.Benefit === scope);
    for (const b of [...new Set(yrs.map((r) => r.Benefit))]) {
      out.push("**" + (LABELS[b] || b) + "**\n");
      out.push(mdTable(["Year", "A/E", "CI", "Observed", "Expected", "Exposure"],
        yrs.filter((r) => r.Benefit === b).sort((a, c) => a.Year - c.Year)
          .map((r) => [r.Year, r3(r.AERatio), r3(r.LowerCI) + "–" + r3(r.UpperCI),
            i0(r.ClaimCount), r1(r.ExpectedClaims), i0(r.PersonYears)])));
      out.push("");
    }
  }
  if (picked.stats && store.stats && store.stats.findings.length) {
    const sev = { material: "MATERIAL", watch: "WATCH", info: "info" };
    out.push("## Statistical screen\n");
    out.push(store.stats.findings
      .filter((f) => (f.finalSeverity || f.severity) === "material" || (f.finalSeverity || f.severity) === "watch")
      .filter((f) => !f.benefit || scope === "All" || f.benefit === scope)
      .map((f) => "- **[" + (sev[f.finalSeverity || f.severity] || "") + "]** " + (f.headline || ""))
      .join("\n") + "\n");
  } else if (picked.stats) {
    out.push("## Statistical screen\n\n*Not run for this view; run it on the Statistical Screen page before building if findings are wanted.*\n");
  }
  if (picked.narrative) {
    out.push("## Analyst narrative\n");
    out.push(narrative || "*No model was configured for this build, so the narrative section is empty.*\n");
  }
  out.push("## Method appendix\n");
  out.push("Expected incidence per cell = assumed rate per 1,000 at the cell's attained age × gender factor × occupation multiplier × in-force person-years; IP termination priced per disabled claim-month against the assumed recovery curves. Intervals are Byar's Poisson approximation on the observed count at the configured confidence level. Narrowing the window re-prices exposure and expected claims over the selected years only. Source: the React port of the Experience Investigation Dashboard; every figure above was computed in the browser from the embedded bundle.");
  return out.join("\n");
}

export function SlideReport({ store, state }) {
  const [picked, setPicked] = useState({ headline: true, years: true, stats: true, narrative: false });
  const [settings, setSettings] = useState(loadLLMSettings);
  const [narrative, setNarrative] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [text, setText] = useState("");
  const setS = (p) => { const s = { ...settings, ...p }; setSettings(s); saveLLMSettings(s); };

  const build = async () => {
    setError("");
    let nar = "";
    if (picked.narrative && llmReady(settings)) {
      setBusy(true);
      try {
        const pack = contextPack(store, state.measure, store.stats);
        const { text: t } = await chat(settings, [
          { role: "system", content: SYSTEM_RULES },
          { role: "user", content: "Write a short analyst narrative (three short paragraphs) opening an investigation note on these figures:\n\n" + pack },
        ]);
        nar = t;
      } catch (e) { setError(String((e && e.message) || e)); } finally { setBusy(false); }
    }
    setNarrative(nar);
    setText(buildReport(store, state, picked, nar));
  };

  const download = () => {
    const blob = new Blob([text], { type: "text/markdown" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "experience-investigation-" + state.measure.toLowerCase().replace(/\s+/g, "-") + ".md";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <>
      <h2 className="slide-h">Report Builder</h2>
      <hr className="hair" />
      <Note>
        One document, assembled from independently removable sections. The statistics are
        recomputed as part of every build, so what downloads is exactly what this view
        says right now — including the method appendix and bundle fingerprint a reviewer
        needs to check it.
      </Note>
      <div style={{ display: "grid", gap: ".35rem", margin: "1rem 0" }}>
        {[["headline", "Headline against assumption"], ["years", "Yearly path"],
          ["stats", "Statistical screen findings"], ["narrative", "Analyst narrative (model-generated, optional)"]].map(([k, l]) => (
          <label key={k} style={{ display: "flex", gap: ".5rem", alignItems: "center", fontSize: ".95rem" }}>
            <input type="checkbox" checked={picked[k]} onChange={(e) => setPicked((p) => ({ ...p, [k]: e.target.checked }))} /> {l}
          </label>
        ))}
      </div>
      {picked.narrative && <div style={{ maxWidth: "640px" }}><LLMBox settings={settings} set={setS} /></div>}
      <div style={{ display: "flex", gap: ".7rem", margin: "1rem 0" }}>
        <button className="eid-btn primary" onClick={build} disabled={busy}>{busy ? "Building…" : "Build report"}</button>
        {text && <button className="eid-btn" onClick={download}>Download markdown</button>}
      </div>
      {error && <Warn>{error}</Warn>}
      {text ? <pre className="eid-pre" style={{ maxHeight: "60vh", overflow: "auto" }}>{text}</pre>
        : <Info>The preview appears here after each build.</Info>}
    </>
  );
}

function LLMBox({ settings, set }) {
  return llmReady(settings)
    ? <Note>Model: <code>{settings.model}</code> at <code>{settings.baseUrl}</code> — configured on the LLM Recommendations page.</Note>
    : <Info>The narrative section needs the model enabled (LLM Recommendations page); the rest of the report works without it.</Info>;
}
