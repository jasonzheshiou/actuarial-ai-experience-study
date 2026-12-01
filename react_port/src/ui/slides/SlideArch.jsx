// SlideArch.jsx — the final slide: one neon flow diagram per tab, showing how
// each slide actually computes. User-chosen style (concept C, dark neon):
// console-dark panels, glow-gradient connectors WITH ARROWS, and colour that
// names the layer — blue data, violet compute, pink language model, green
// evidence, grey the reviewer's own actions. Numbers are live where the store
// has them (fingerprint, finding count, samplings).
import React, { useId, useState } from "react";
import { loadJSON } from "../persist.js";
import { dataIdentity } from "../knowledge.js";

const KIND = { data: "#3b82f6", compute: "#8b5cf6", model: "#ec4899", evidence: "#22c55e", user: "#94a3b8" };
const FILL = { data: "#101a33", compute: "#150f33", model: "#2a1030", evidence: "#0f2430", user: "#141a26" };
const INK = { data: "#cfe0ff", compute: "#ded3ff", model: "#f5d6e8", evidence: "#bbf7d0", user: "#dbe4f0" };
const SUB = { data: "#7f93c4", compute: "#8f86c8", model: "#c893b4", evidence: "#6fbf94", user: "#9aa7bd" };

const box = (x, y, w, h, kind, label, sub, dashed) => (
  <g>
    <rect x={x} y={y} width={w} height={h} rx={10} fill={FILL[kind]} stroke={KIND[kind]} strokeWidth={1.3}
      strokeDasharray={dashed ? "5 4" : undefined} />
    <text x={x + w / 2} y={y + (sub ? h / 2 - 3 : h / 2 + 4)} fill={INK[kind]} fontSize="12.5" fontWeight="600" textAnchor="middle">{label}</text>
    {sub ? <text x={x + w / 2} y={y + h / 2 + 15} fill={SUB[kind]} fontSize="9.5" textAnchor="middle">{sub}</text> : null}
  </g>
);

function Diagram({ chart, steps, feeds = [], back }) {
  const uid = useId().replace(/[^a-zA-Z0-9]/g, "");
  const W = 920;
  const pad = 14;
  const n = steps.length;
  const gap = 34;
  const w = (W - pad * 2 - gap * (n - 1)) / n;
  const y = 84;
  const h = 62;
  const x = (i) => pad + i * (w + gap);
  const cx = (i) => x(i) + w / 2;
  const fy = 172;
  const fh = 44;
  const rail = 240;
  const H = back ? 262 : (feeds.length ? 232 : 172);
  const mid = (i) => ({ x1: x(i) + w, x2: x(i + 1) });
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: "block" }} fontFamily="ui-sans-serif, system-ui">
      <defs>
        {steps.slice(0, -1).map((s, i) => (
          <linearGradient key={i} id={`e${uid}g${i}`} x1="0" x2="1">
            <stop offset="0" stopColor={KIND[s.kind]} /><stop offset="1" stopColor={KIND[steps[i + 1].kind]} />
          </linearGradient>
        ))}
        <marker id={`e${uid}a`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" fill="#c8d3ee" />
        </marker>
        <filter id={`e${uid}w`}><feGaussianBlur stdDeviation="3" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
      </defs>
      <rect width={W} height={H} fill="#0b1020" rx={12} />
      <text x={pad + 4} y={30} fill="#e6edf7" fontSize="14.5" fontWeight="650">{chart}</text>
      <g filter={`url(#e${uid}w)`} strokeWidth="2.4" fill="none">
        {steps.slice(0, -1).map((s, i) => (
          <line key={i} x1={mid(i).x1 + 2} y1={y + h / 2} x2={mid(i).x2 - 9} y2={y + h / 2}
            stroke={`url(#e${uid}g${i})`} markerEnd={`url(#e${uid}a)`} />
        ))}
        {feeds.map((f, i) => (
          <line key={`f${i}`} x1={cx(f.col)} y1={fy - 8} x2={cx(f.col)} y2={y + h + 9}
            stroke={KIND[steps[f.col].kind]} strokeOpacity=".8" markerEnd={`url(#e${uid}a)`} />
        ))}
        {back ? (
          <path d={`M ${cx(back.from)} ${y + h} V ${rail} H ${cx(back.to)} V ${y + h + 9}`}
            stroke={KIND.evidence} strokeWidth="1.6" strokeDasharray="6 5" markerEnd={`url(#e${uid}a)`} fill="none" />
        ) : null}
      </g>
      {back ? <text x={(cx(back.from) + cx(back.to)) / 2} y={rail + 4} fill="#6fbf94" fontSize="9.5" textAnchor="middle">{back.label}</text> : null}
      {steps.map((s, i) => box(x(i), y, w, h, s.kind, s.label, s.sub))}
      {feeds.map((f, i) => box(cx(f.col) - 92, fy, 184, fh, f.kind, f.label, f.sub, f.dashed))}
    </svg>
  );
}

const LEGEND = [
  ["data", "data"], ["compute", "computed here"], ["model", "language model"], ["evidence", "evidence"], ["user", "your action"],
];

export function SlideArch({ store }) {
  const [tab, setTab] = useState("stats");
  const fp = String(store.bundle.meta.fingerprint || "").slice(0, 12) || "unresolved";
  const { dataSha } = dataIdentity(store.bundle);
  const nf = store.stats && store.stats.findings ? store.stats.findings.length : 62;
  const recsMeta = (loadJSON("eid.recs", null) || {}).meta;
  const samplings = recsMeta ? recsMeta.samplings : 11;
  const fpS = (String(dataSha || "").slice(0, 16)) || "—";
  const DIAGRAMS = {
    ae: { chart: "Experience vs Assumption — how a line's chart is produced", steps: [
      { label: "Workbook", sub: "xlsx · 39,622 policies", kind: "data" },
      { label: "Clean + frames", sub: "exclusions logged, never hidden", kind: "compute" },
      { label: "Actual ÷ Expected", sub: "by line · year · interval", kind: "compute" },
      { label: "Credibility gate", sub: "credible ≥ 1,082 claims", kind: "compute" },
      { label: "A/E charts", sub: "severity-coloured, hoverable", kind: "evidence" },
    ], feeds: [{ col: 2, label: "Assumption basis", sub: "rates × exposure mix", kind: "data" }] },
    actual: { chart: "Actual Rate — where the observed numbers come from", steps: [
      { label: "Workbook", sub: "policies · claims · exposure", kind: "data" },
      { label: "Frames", sub: `hashed ${fp}…`, kind: "compute" },
      { label: "Claims ÷ exposure", sub: "per line · year", kind: "compute" },
      { label: "Exact intervals", sub: "Poisson CIs, no normal shortcut", kind: "compute" },
      { label: "Actual-rate charts", sub: "incidence by line and year", kind: "evidence" },
    ] },
    assumption: { chart: "Assumption Rate — what “expected” is built from", steps: [
      { label: "Assumption tables", sub: "rate · age · class · trend index", kind: "data" },
      { label: "Member mix", sub: "from the same frames", kind: "data" },
      { label: "Expected counts", sub: "mix × rates per year", kind: "compute" },
      { label: "Expected vs actual", sub: "indexed comparison lines", kind: "evidence" },
    ] },
    stats: { chart: "Statistical Screen — seven detectors, one honest verdict per line", steps: [
      { label: "Workbook", sub: "one file, hashed once", kind: "data" },
      { label: "Data hash", sub: `${fpS}…`, kind: "compute" },
      { label: "Expected + A/E CI", sub: "mix · credibility 1,082", kind: "compute" },
      { label: "Detectors × 7", sub: "level · shape · trend · recovery…", kind: "compute" },
      { label: `${nf} findings`, sub: "severity cards · evidence tables", kind: "evidence" },
    ], back: { from: 4, to: 3, label: `same findings cited by LLM Recommendations · ${samplings} samplings · symmetric` } },
    llm: { chart: "LLM Recommendations — many independent samplings, one consensus", steps: [
      { label: "View signature", sub: "measure · factor · settings", kind: "compute" },
      { label: `${samplings} samplings`, sub: "same facts, asked fresh each time", kind: "model" },
      { label: "JSON contract v2", sub: "benefit · insight · period", kind: "model" },
      { label: "Consensus vote", sub: "identity keys · threshold", kind: "compute" },
      { label: "Claim cards", sub: "adopted + recorded, charts cited", kind: "evidence" },
    ], feeds: [{ col: 0, label: "Fact sheet", sub: "the statistical screen's own numbers", kind: "data" }] },
    ask: { chart: "Ask the Data — every answer is retrieved, never remembered", steps: [
      { label: "Your question", sub: "typed in plain language", kind: "user" },
      { label: "Fact retrieval", sub: "per-question fact packs", kind: "compute" },
      { label: "Model answers", sub: "facts only, contract-checked", kind: "model" },
      { label: "Answer + figures", sub: "same charts as the screens", kind: "evidence" },
    ] },
    report: { chart: "Report Builder — one build writes the whole document top to bottom", steps: [
      { label: "Section prompts", sub: "editable per bundle", kind: "user" },
      { label: "Sequential build", sub: "each section reads the ones above", kind: "model" },
      { label: "Figure check", sub: "every number vs fact sheet", kind: "compute" },
      { label: "Assemble + SHA-256", sub: "hash printed in the document", kind: "compute" },
      { label: "One saved report", sub: "per data hash — save · replace · remove", kind: "evidence" },
    ], feeds: [{ col: 2, label: "Fact sheet", sub: "summary · years · findings packs", kind: "data" }] },
    audit: { chart: "Audit Trail — input, done, output, written by each stage", steps: [
      { label: "Census rows", sub: "what went in · exclusions", kind: "compute" },
      { label: "Pipeline ledger", sub: "each stage wrote its own line", kind: "compute" },
      { label: "The saved report", sub: "none, or exactly one — never two", kind: "evidence" },
      { label: "Input hashes", sub: "data · stats · recs · insights · sections", kind: "evidence" },
    ], feeds: [{ col: 2, label: "Report Builder save", sub: `keyed to ${fpS.slice(0, 12)}…`, kind: "user", dashed: true }] },
    records: { chart: "Records and Purging — nothing hides in the browser", steps: [
      { label: "eid.* stores", sub: "every localStorage record named", kind: "compute" },
      { label: "Records table", sub: "counts + contents per store", kind: "evidence" },
      { label: "Purge controls", sub: "one record or all, by scope", kind: "user" },
      { label: "Clean slate", sub: "caches and drafts cleared", kind: "compute" },
    ] },
  };
  const order = [["ae", "Experience vs Assumption"], ["actual", "Actual Rate"], ["assumption", "Assumption Rate"],
    ["stats", "Statistical Screen"], ["llm", "LLM Recommendations"], ["ask", "Ask the Data"],
    ["report", "Report Builder"], ["audit", "Audit Trail"], ["records", "Records & Purging"]];
  return (
    <>
      <h2 className="slide-h">Architecture</h2>
      <hr className="hair" />
      <div style={{ display: "flex", gap: ".4rem", flexWrap: "wrap", margin: ".6rem 0 .9rem 0" }}>
        {order.map(([id, label]) => (
          <button key={id} className="eid-btn" onClick={() => setTab(id)}
            style={tab === id ? { borderColor: "#22d3ee", color: "#22d3ee" } : { opacity: .75 }}>
            {label}
          </button>
        ))}
      </div>
      <Diagram key={tab} {...DIAGRAMS[tab]} />
      <div style={{ display: "flex", gap: "1rem", marginTop: ".55rem", fontSize: ".78rem", color: "var(--dim, #8892a6)" }}>
        {LEGEND.map(([k, label]) => (
          <span key={k} style={{ display: "inline-flex", alignItems: "center", gap: ".35rem" }}>
            <i style={{ width: 10, height: 10, borderRadius: 2, background: KIND[k], display: "inline-block" }} /> {label}
          </span>
        ))}
        <span style={{ marginLeft: "auto" }}>arrows = direction of flow · dashed = cross-slide link</span>
      </div>
    </>
  );
}
