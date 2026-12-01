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

/** Full markdown-lite for report bodies: headings, lists, tables, quotes, rules.
 *  Deliberately no _italic_: identifiers like full_credibility_threshold would
 *  italicise themselves.
 *  figureOf/knownIds: findings cited inline as "id=<finding id>" are turned into
 *  a small 📊 chip, and the finding's own figure is inserted once, right after
 *  the block that first cites it — the model writes the body, the app draws. */
export function ReportMD({ text, figureOf = null, knownIds = [] }) {
  const lines = String(text ?? "").replace(/\r/g, "").split("\n")
    .filter((l) => !l.startsWith("> \u26a0 Model-generated section"));
  const blocks = [];
  let i = 0, key = 0;
  const cited = new Set();
  const takeCites = (raw) => {
    if (!figureOf || !/id=|\|/.test(raw)) return { text: raw, figs: [] };
    const figs = [];
    let out = raw;
    for (const id of knownIds) {
      // Four citation shapes the models actually write: "id=level|IP" (what the
      // prompts ask for), "[level|IP]", `level|IP` and (level|IP). All become
      // chip + figure; none stays as raw text.
      for (const token of [`id=${id}`, "`[id=" + id + "]`", "`[" + id + "]`", `[id=${id}]`, `[${id}]`, "`" + id + "`", "(" + id + ")"]) {
        if (out.includes(token)) {
          out = out.split(token).join("");
          if (!cited.has(id)) { cited.add(id); figs.push(id); }
        }
      }
    }
    // Empty citation shells are dead markup: the model sometimes nests delimiters
    // ("`[id=level|IP]`") and stripping the inner token leaves [] or `[]` behind.
    out = out.replace(/\s*\bid=[^\s]+/g, "").replace(/`?\[\s*\]`?/g, "");
    if (figs.length) out = out.replace(/ +([.,;:])/g, "$1");
    return { text: out.trim(), figs };
  };
  const figure = (fid) => (
    <div key={`f${key++}`} style={{ margin: ".1rem 0 .8rem", maxWidth: 700 }}>{figureOf ? figureOf(fid) : null}</div>
  );
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const h = line.match(/^(#{1,4})\s+(.*)/);
    if (h) {
      const lvl = h[1].length;
      const style = { margin: lvl <= 2 ? "1.1rem 0 .4rem" : ".9rem 0 .3rem", fontSize: lvl === 1 ? "1.4rem" : lvl === 2 ? "1.2rem" : "1.05rem" };
      const body = <>{inline(h[2])}</>;
      blocks.push(lvl === 1 ? <h2 key={key++} style={style}>{body}</h2>
        : lvl === 2 ? <h3 key={key++} style={style}>{body}</h3>
        : lvl === 3 ? <h4 key={key++} style={style}>{body}</h4>
        : <h5 key={key++} style={style}>{body}</h5>);
      i++; continue;
    }
    if (/^\s*([-*_])\s*\1\s*\1[\s\-*_]*$/.test(line)) { blocks.push(<hr key={key++} style={{ border: 0, borderTop: "1px solid var(--hair)", margin: ".8rem 0" }} />); i++; continue; }
    if (/^>\s?/.test(line)) {
      const quote = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) { quote.push(lines[i].replace(/^>\s?/, "")); i++; }
      const q = takeCites(quote.join(" "));
      blocks.push(<blockquote key={key++} style={{ borderLeft: "3px solid var(--hair)", margin: ".4rem 0", paddingLeft: ".8rem", color: "var(--dim)" }}>{inline(q.text)}</blockquote>);
      for (const fid of q.figs) blocks.push(figure(fid));
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        const t = takeCites(lines[i].replace(/^\s*[-*]\s+/, ""));
        items.push(t); i++;
      }
      blocks.push(<ul key={key++} style={{ margin: ".3rem 0 .5rem", paddingLeft: "1.3rem" }}>{items.map((t, j) => (
        <li key={j} style={{ marginBottom: ".2rem" }}>{inline(t.text)}
          {t.figs.map((fid) => <React.Fragment key={fid}> <code className="mono eid-dim" style={{ fontSize: ".8em" }}>📊 {fid}</code></React.Fragment>)}
          {t.figs.map((fid) => figure(fid))}
        </li>))}</ul>);
      continue;
    }
    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
        const t = takeCites(lines[i].replace(/^\s*\d+[.)]\s+/, ""));
        items.push(t); i++;
      }
      blocks.push(<ol key={key++} style={{ margin: ".3rem 0 .5rem", paddingLeft: "1.4rem" }}>{items.map((t, j) => (
        <li key={j} style={{ marginBottom: ".2rem" }}>{inline(t.text)}
          {t.figs.map((fid) => <React.Fragment key={fid}> <code className="mono eid-dim" style={{ fontSize: ".8em" }}>📊 {fid}</code>{figure(fid)}</React.Fragment>)}
        </li>))}</ol>);
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|[\s:\-|]+\|\s*$/.test(lines[i + 1])) {
      const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) { rows.push(lines[i]); i++; }
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      blocks.push(
        <div key={key++} style={{ overflowX: "auto" }}>
          <table className="eid-table">
            <thead><tr>{cells(rows[0]).map((c, j) => <th key={j}>{inline(c)}</th>)}</tr></thead>
            <tbody>{rows.slice(2).map((r, ri) => <tr key={ri}>{cells(r).map((c, ci) => <td key={ci}>{inline(c)}</td>)}</tr>)}</tbody>
          </table>
        </div>);
      continue;
    }
    const para = [line]; i++;
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|\s*[-*]\s|\s*\d+[.)]\s|\s*\||>)/.test(lines[i])) { para.push(lines[i]); i++; }
    const p = takeCites(para.join(" "));
    blocks.push(<p key={key++} style={{ margin: ".35rem 0" }}>{inline(p.text)}
      {p.figs.map((fid) => <React.Fragment key={fid}> <code className="mono eid-dim" style={{ fontSize: ".8em" }}>📊 {fid}</code></React.Fragment>)}
    </p>);
    for (const fid of p.figs) blocks.push(figure(fid));
  }
  return <div className="eid-md">{blocks}</div>;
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
