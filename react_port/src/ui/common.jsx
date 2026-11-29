// common.jsx — shared UI atoms: tabs, tables, boxes, markdown-lite, formatters.
import React from "react";
import { useKnowledge, has, toggle, toggleButtonLabel, toggleHelp } from "./knowledge.js";

export const fmt3 = (v) => v == null ? "—" : Number(v).toFixed(3);
export const fmt2 = (v) => v == null ? "—" : Number(v).toFixed(2);
export const fmtInt = (v) => v == null ? "—" : Math.round(Number(v)).toLocaleString("en-AU");
export const fmt1 = (v) => v == null ? "—" : Number(v).toFixed(1);

export function SegTabs({ options, index, set }) {
  return (
    <div className="eid-seg" role="tablist">
      {options.map((o, i) => (
        <button key={o} role="tab" aria-selected={i === index} className={i === index ? "on" : ""} onClick={() => set(i)}>
          {o}
        </button>
      ))}
    </div>
  );
}

export function Info({ children }) { return <div className="eid-info"><MD text={children} /></div>; }
export function Warn({ children }) { return <div className="eid-box warn"><MD text={children} /></div>; }
export function Note({ children }) { return <div className="eid-help" style={{ fontStyle: "normal" }}><MD text={children} /></div>; }

/** Markdown-lite: paragraphs, **bold**, `code`. */
export function MD({ text }) {
  const out = [];
  let rest = String(text ?? "").trim();
  const push = (chunk, key) => out.push(<p key={key}>{inline(chunk)}</p>);
  let i = 0;
  for (const part of rest.split(/\n\s*\n/)) {
    const line = part.trim();
    if (line) push(line, i++);
  }
  return <div className="eid-md">{out}</div>;
}
export function inline(text) {
  return String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((tok, i) => {
    if (tok.startsWith("**") && tok.endsWith("**")) return <b key={i}>{tok.slice(2, -2)}</b>;
    if (tok.startsWith("`") && tok.endsWith("`")) return <code key={i} className="mono">{tok.slice(1, -1)}</code>;
    return <React.Fragment key={i}>{tok}</React.Fragment>;
  });
}

/** Numeric table with declared columns: {key,label,fmt?,num?,pill?}. */
export function DataTable({ rows, cols, caption }) {
  if (!rows || !rows.length) return null;
  return (
    <>
      {caption ? <div className="eid-help" style={{ fontStyle: "normal", marginBottom: ".2rem" }}><MD text={caption} /></div> : null}
      <div style={{ overflowX: "auto" }}>
        <table className="eid-table">
          <thead>
            <tr>{cols.map((c) => <th key={c.key} className={c.num === false ? "" : "num"}>{c.label}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {cols.map((c) => {
                  const v = r[c.key];
                  if (c.pill) {
                    return <td key={c.key} className={c.num ? "" : undefined}>
                      <span className={`pill ${v ? "pos" : "neg"}`}>{v ? "yes" : "suppressed"}</span>
                    </td>;
                  }
                  return <td key={c.key} className={c.num === false ? "" : "num"}>{c.fmt ? c.fmt(v, r) : v}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function Expander({ title, open = false, children }) {
  return (
    <details className="eid-exp" open={open}>
      <summary>{title}</summary>
      <div className="exp-body">{children}</div>
    </details>
  );
}

export function StatusLine({ ms, stale, frames }) {
  return (
    <div className="eid-status">
      {stale
        ? <><span className="eid-spin" /> recomputing the pipeline…</>
        : <>Ready · {frames} frames built in {ms} ms</>}
    </div>
  );
}

// Port of _knowledge_ui.py: the one button that moves an insight into the report
// knowledge base. Same widget on every card of both slides — added means added,
// a second press takes it back out, and the label is the state.
export function KnowledgeToggle({ kind, refId, dataSha, scope = "", factor = "", subject = "", headline = "", matches = "", fingerprint = "" }) {
  useKnowledge();
  const known = has(kind, refId, dataSha);
  return (
    <div style={{ margin: ".45rem 0 .15rem 0" }}>
      <button
        className="eid-btn"
        style={{ fontSize: ".88rem" }}
        title={toggleHelp(known)}
        onClick={() => toggle({ kind, ref: refId, dataSha, scope, factor, subject, headline, matches, fingerprint })}
      >{toggleButtonLabel(known)}</button>
    </div>
  );
}
