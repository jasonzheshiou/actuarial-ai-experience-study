// SlideAudit.jsx — the trail of this browser build, in the input / done / output shape
// the Streamlit audit page uses. The embedded build has no cross-session record store:
// the trail is what the pipeline wrote during this page's last computation.
// The saved report section is user-specified: a data snapshot has at most ONE report —
// the audit shows *no report* or *the saved report and every hash behind it* (data,
// statistical screen, recorded recommendations, each saved insight, each section).
import React, { useState } from "react";
import { MD, Note, Info, Expander } from "../common.jsx";
import { measureLabel, FACTOR_NONE } from "../slices.js";
import { savedReport } from "../reportkit.js";
import { dataIdentity } from "../knowledge.js";
import { loadJSON } from "../persist.js";

const mono = { wordBreak: "break-all" };
const short = (s, n = 16) => String(s || "—").slice(0, n);

export function SlideAudit({ store, state }) {
  const rows = store.frames.audit_census || [];
  const fp = (store.bundle.meta.fingerprint || "").slice(0, 12);
  const { dataSha } = dataIdentity(store.bundle);
  const saved = savedReport(dataSha);
  const grouped = {};
  for (const r of rows) (grouped[r.kind] = grouped[r.kind] || []).push(r);
  const order = [["bundle", "What went in"], ["config", "Analysis settings"],
    ["expected", "Expected side"], ["exclusion", "Exclusions"]];
  const recMeta = loadJSON("eid.recs", null)?.meta;
  return (
    <>
      <h2 className="slide-h">Audit Trail</h2>
      <hr className="hair" />
      <MD text={`Every stage below is drawn the same way: **what went in**, **what was done to it**, **what came out**. Each line was **written by the component it describes** — the loader that read a file, the transform that dropped a row, the rule that withheld a cell. Where something was never recorded, the page says so; nothing is reconstructed from similar wording.`} />
      <Note>
        {`Following the current selection: **${measureLabel(state.measure)} / ${state.factor || FACTOR_NONE}** · bundle \`${fp || "unresolved"}\``}
      </Note>
      <Info>
        This is the browser build: the trail covers the pipeline run behind the numbers on
        screen (${rows.length} entries, built ${store.ms} ms ago). Nothing is written to disk and nothing survives a page reload.
      </Info>
      {order.filter(([k]) => (grouped[k] || []).length).map(([k, title]) => (
        <section key={k}>
          <h3>{title}</h3>
          <ul className="eid-audit">
            {grouped[k].map((r, i) => <li key={i} className="mono">{r.detail}</li>)}
          </ul>
        </section>
      ))}

      <section>
        <h3>The saved report</h3>
        {!saved ? (
          <MD text={`**No report is saved for this data.** A data snapshot carries at most one report — build one in the Report Builder and press **Save this report**, and every hash below appears here: the document itself, the data bytes, the statistical screen, every recorded recommendation, every saved insight.`} />
        ) : (
          <>
            <MD text={`This is the **one report for these data** — saved from the Report Builder, replaceable only by saving another build. Every hash was computed at save time over exactly the inputs named; re-computing any of them against a different input proves the record was not made from it.`} />
            <table className="eid-table" style={{ fontSize: ".82rem" }}>
              <tbody>
                <tr><td>**Report hash (sha256)**</td><td className="mono" style={mono}>{saved.sha256}</td></tr>
                <tr><td>**Saved · built**</td><td className="mono">{`${String(saved.saved_at).replace("T", " ").slice(0, 16)} · built ${String(saved.built_at).replace("T", " ").slice(0, 16)}${saved.replaces ? ` · replaces ${short(saved.replaces.sha256, 12)}… (saved ${String(saved.replaces.saved_at).slice(0, 10)})` : ""}`}</td></tr>
                <tr><td>**Document**</td><td>{`${saved.chars.toLocaleString("en-US")} characters · ${saved.n_sections} sections · written by ${saved.model}`}</td></tr>
                <tr><td>**Built for**</td><td>{`${saved.view} · settings hash \`${saved.cfg_sha}\``}</td></tr>
                <tr><td>**Data used**</td><td className="mono" style={mono}>{`${short(saved.data && saved.data.data_sha)} · fingerprint ${short(saved.data && saved.data.fingerprint, 12)}`}</td></tr>
                <tr><td>**Statistical screen**</td><td className="mono" style={mono}>{`key \`${short(saved.stats && saved.stats.key, 48)}\` · ${saved.stats && saved.stats.n_findings} findings · hash ${short(saved.stats && saved.stats.sha)}`}</td></tr>
                <tr><td>**LLM recommendations recorded**</td><td className="mono" style={mono}>{saved.recommendations
                  ? `${saved.recommendations.answered}/${saved.recommendations.samplings} samplings · signature \`${saved.recommendations.signature}\` · hash ${short(saved.recommendations.sha)}`
                  : "none recorded when the report was saved"}</td></tr>
              </tbody>
            </table>
            <Expander summary={`The ${saved.insights.length} saved insight hashes this report answers to`}>
              {saved.insights.length ? (
                <table className="eid-table" style={{ fontSize: ".8rem" }}>
                  <thead><tr><th>Kind</th><th>Insight</th><th style={{ whiteSpace: "nowrap" }}>Hash (sha256)</th></tr></thead>
                  <tbody>
                    {saved.insights.map((e, i) => (
                      <tr key={i}>
                        <td>{e.kind === "stat" ? "📊 stat" : "🤖 rec"}</td>
                        <td>{`${e.ref}${e.subject ? ` — ${e.subject}` : ""}${e.headline ? `: ${String(e.headline).slice(0, 80)}` : ""}`}</td>
                        <td className="mono" style={mono}>{e.sha}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <Info>No saved insights were in the knowledge base when this report was saved.</Info>}
            </Expander>
            <Expander summary={`The ${saved.sections.length} section hashes (prompt + body) inside it`}>
              <table className="eid-table" style={{ fontSize: ".8rem" }}>
                <thead><tr><th>Section</th><th>Prompt hash</th><th>Body hash</th><th>Model</th></tr></thead>
                <tbody>
                  {saved.sections.map((s, i) => (
                    <tr key={i}>
                      <td>{s.title}</td>
                      <td className="mono">{short(s.prompt_sha, 16)}</td>
                      <td className="mono" style={mono}>{short(s.body_sha, 24)}…</td>
                      <td>{s.model}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Expander>
          </>
        )}
      </section>

      <section>
        <h3>Model calls recorded</h3>
        <ul className="eid-audit">
          <li className="mono">{recMeta
            ? `Recommendations: ${recMeta.answered}/${recMeta.samplings} samplings answered · ${Math.round(recMeta.seconds)} s total · generated under view ${recMeta.signature}`
            : "Recommendations: none recorded in this browser (eid.recs is empty)"}</li>
          <li className="mono">Report sections: each section's draft carries its model, token count, prompt hash and view hash; the built document repeats them in its prompts appendix.</li>
        </ul>
      </section>
    </>
  );
}
