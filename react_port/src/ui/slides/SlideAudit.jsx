// SlideAudit.jsx — the trail of this browser build, in the input / done / output shape
// the Streamlit audit page uses. The embedded build has no cross-session record store:
// the trail is what the pipeline wrote during this page's last computation.
// The last two sections go beyond Streamlit by user instruction: the audit must prove a
// built report traces back to its exact data, so the Report Builder logs every build
// (eid.reports) with a SHA-256 of the document itself, and it is listed here.
import React, { useState } from "react";
import { MD, Note, Info, Expander } from "../common.jsx";
import { measureLabel, FACTOR_NONE } from "../slices.js";
import { builds, forgetBuilds } from "../reportkit.js";
import { loadJSON } from "../persist.js";

export function SlideAudit({ store, state }) {
  const [refresh, setRefresh] = useState(0);
  const rows = store.frames.audit_census || [];
  const fp = (store.bundle.meta.fingerprint || "").slice(0, 12);
  const grouped = {};
  for (const r of rows) (grouped[r.kind] = grouped[r.kind] || []).push(r);
  const order = [["bundle", "What went in"], ["config", "Analysis settings"],
    ["expected", "Expected side"], ["exclusion", "Exclusions"]];
  const reportRows = builds();
  void refresh;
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
        <h3>Report builds and their lineage</h3>
        {reportRows.length ? (
          <>
            <MD text={`Each line was written by the Report Builder at the moment a document was assembled in this browser. The **report hash** is SHA-256 of every character of that document above its own hash line, so the chain *report hash → data content hash → curated insights → prompt hashes* stays checkable after the fact: \`head -n -1 the-downloaded-file.md | sha256sum\` must reproduce the hash printed in the report's own footer.`} />
            <table className="eid-table" style={{ fontSize: ".8rem" }}>
              <thead>
                <tr><th>Built</th><th>Report hash (sha256)</th><th>Data</th><th>View</th><th>Sections · model</th><th>KB fed in</th></tr>
              </thead>
              <tbody>
                {reportRows.map((b) => (
                  <tr key={b.sha256}>
                    <td className="mono">{String(b.at).replace("T", " ").slice(0, 16)}</td>
                    <td className="mono" style={{ wordBreak: "break-all" }}>{b.sha256}</td>
                    <td className="mono">{`${(b.dataSha || "").slice(0, 16)}${b.fingerprint ? ` · ${String(b.fingerprint).slice(0, 12)}` : ""}`}</td>
                    <td>{b.view}</td>
                    <td>{`${b.n_sections} · ${b.model}`}</td>
                    <td>{`${(b.kb_stat || []).length} 📊 ${(b.kb_stat || []).join(", ") || "—"} · ${(b.kb_llm || []).length} 🤖 ${(b.kb_llm || []).join(", ") || "—"}`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Expander summary="What each column proves">
              <ul className="eid-audit">
                <li>**Report hash** — SHA-256 over the built document itself, printed in its footer; re-hashing the downloaded file reproduces it, so any later edit of the file is detectable.</li>
                <li>**Data** — the content hash of the bytes behind the numbers (and the bundle fingerprint); every figure in the document derives from those bytes and nothing else.</li>
                <li>**Sections** — which prompted sections were included and which model wrote them; the document's prompts appendix repeats each prompt and its hash.</li>
                <li>**KB fed in** — exactly which curated insights (📊 stat ref / 🤖 rec ref, named by finding id) were in the knowledge base panel when the build ran. The document quotes them in its knowledge base section, and anything the model's prose dropped is carried verbatim in the deep-dive's missed-insight block.</li>
              </ul>
            </Expander>
            <div style={{ display: "flex", gap: ".7rem", alignItems: "center", marginTop: ".5rem" }}>
              <button className="eid-btn" onClick={() => setRefresh((r) => r + 1)}>Refresh ledger</button>
              <button className="eid-btn" onClick={() => { forgetBuilds(); setRefresh((r) => r + 1); }}>Forget all build records</button>
              <span className="eid-dim" style={{ fontSize: ".8rem" }}>Forgetting clears only this browser's ledger; documents already downloaded keep their hash line.</span>
            </div>
          </>
        ) : (
          <MD text={`**No report has been built in this browser yet.** Build one in the Report Builder and its lineage appears here.`} />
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
