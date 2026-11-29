// SlideAudit.jsx — the trail of this browser build, in the input / done / output shape
// the Streamlit audit page uses. The embedded build has no cross-session record store:
// the trail is what the pipeline wrote during this page's last computation.
import React from "react";
import { MD, Note, Info } from "../common.jsx";
import { measureLabel, FACTOR_NONE } from "../slices.js";

export function SlideAudit({ store, state }) {
  const rows = store.frames.audit_census || [];
  const fp = (store.bundle.meta.fingerprint || "").slice(0, 12);
  const grouped = {};
  for (const r of rows) (grouped[r.kind] = grouped[r.kind] || []).push(r);
  const order = [["bundle", "What went in"], ["config", "Analysis settings"],
    ["expected", "Expected side"], ["exclusion", "Exclusions"]];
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
    </>
  );
}
