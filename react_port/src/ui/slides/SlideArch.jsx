// SlideArch.jsx — the final slide, rebuilt to the house idiom (user request):
// every tab reads as Input → Manipulation → Output panels — the same shape the
// Audit Trail uses for every stage — one block per pipeline step, more blocks
// where a slide really does more than one thing. Dark-neon palette kept (style C),
// arrows kept; colour names the layer: blue input, violet computed here,
// pink language model, green output. Numbers are live where the store has them.
import React, { useId, useState } from "react";
import { loadJSON } from "../persist.js";
import { dataIdentity } from "../knowledge.js";

const KIND = { data: "#3b82f6", compute: "#8b5cf6", model: "#ec4899", evidence: "#22c55e" };
const FILL = { data: "#101a33", compute: "#150f33", model: "#2a1030", evidence: "#0f2430" };
const INK = { data: "#cfe0ff", compute: "#ded3ff", model: "#f5d6e8", evidence: "#bbf7d0" };

const PW = 272;
const GAP = 36;
const X0 = 14;

function Block({ b, y, uid }) {
  const kinds = ["data", b.mk || "compute", "evidence"];
  const heads = ["INPUT", "MANIPULATION", "OUTPUT"];
  const cols = [b.i, b.m, b.o];
  const rows = Math.max(b.i.length, b.m.length, b.o.length);
  const h = 30 + 15.5 * rows + 12;
  const xs = [X0, X0 + PW + GAP, X0 + 2 * (PW + GAP)];
  const midY = y + 20 + h / 2;
  const mk = b.mk || "compute";
  const yid = Math.round(y);
  return (
    <g>
      <defs>
        <linearGradient id={`be${uid}0${yid}`} x1="0" x2="1"><stop offset="0" stopColor={KIND.data} /><stop offset="1" stopColor={KIND[mk]} /></linearGradient>
        <linearGradient id={`be${uid}1${yid}`} x1="0" x2="1"><stop offset="0" stopColor={KIND[mk]} /><stop offset="1" stopColor={KIND.evidence} /></linearGradient>
      </defs>
      <text x={X0} y={y + 12} fill="#8b96b3" fontSize="10.5" fontWeight="650" letterSpacing=".6">{b.t}</text>
      <g filter={`url(#g${uid})`} strokeWidth="2.2" fill="none">
        {[0, 1].map((i) => (
          <line key={i} x1={xs[i] + PW + 3} y1={midY} x2={xs[i + 1] - 9} y2={midY}
            stroke={`url(#be${uid}${i}${yid})`} markerEnd={`url(#a${uid})`} />
        ))}
      </g>
      {cols.map((lines, ci) => (
        <g key={ci}>
          <rect x={xs[ci]} y={y + 20} width={PW} height={h} rx={10} fill={FILL[kinds[ci]]} stroke={KIND[kinds[ci]]} strokeWidth={1.3} />
          <text x={xs[ci] + 12} y={y + 40} fill={KIND[kinds[ci]]} fontSize="9.5" fontWeight="700" letterSpacing="1.4">{heads[ci]}</text>
          {lines.map((ln, li) => (
            <g key={li}>
              <circle cx={xs[ci] + 16} cy={y + 55 + li * 15.5} r={2.2} fill={KIND[kinds[ci]]} />
              <text x={xs[ci] + 25} y={y + 59 + li * 15.5} fill={INK[kinds[ci]]} fontSize="10.5">{ln}</text>
            </g>
          ))}
        </g>
      ))}
    </g>
  );
}

function Imo({ blocks }) {
  const uid = useId().replace(/[^a-zA-Z0-9]/g, "");
  const H = blocks.reduce((acc, b) => acc + 20 + 30 + 15.5 * Math.max(b.i.length, b.m.length, b.o.length) + 12 + 22, 26);
  let y = 10;
  return (
    <svg viewBox={`0 0 920 ${H}`} width="100%" style={{ display: "block" }} fontFamily="ui-sans-serif, system-ui">
      <defs>
        <marker id={`a${uid}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" fill="#c8d3ee" />
        </marker>
        <filter id={`g${uid}`}><feGaussianBlur stdDeviation="3" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
      </defs>
      <rect width={920} height={H} fill="#0b1020" rx={12} />
      {blocks.map((b, i) => {
        const node = <Block key={i} b={b} y={y} uid={uid} />;
        y += 20 + 30 + 15.5 * Math.max(b.i.length, b.m.length, b.o.length) + 12 + 22;
        return node;
      })}
    </svg>
  );
}

export function SlideArch({ store }) {
  const [tab, setTab] = useState("stats");
  const { dataSha } = dataIdentity(store.bundle);
  const nf = store.stats && store.stats.findings ? store.stats.findings.length : 62;
  const recsMeta = (loadJSON("eid.recs", null) || {}).meta;
  const N = recsMeta ? recsMeta.samplings : 11;
  const fpS = (String(dataSha || "").slice(0, 16)) || "—";
  const DIAGRAMS = {
    ae: { blocks: [{ t: "LINE A/E READING",
      i: ["cleaned claims + exposure frames", "39,622 policies · one hashed data file", "assumption rates × mix → expected", "window · confidence · scale settings"],
      m: ["actual ÷ expected by line and year", "exact Poisson interval on each A/E", "withhold where claims < 1,082", "no verdict where not separable"],
      o: ["A/E chart per line · year", "interval + credibility on hover", "withheld cells say why"] }] },
    actual: { blocks: [{ t: "OBSERVED INCIDENCE",
      i: ["claim counts + earned exposure", "same hashed frames every tab uses", "line · year selection on screen"],
      m: ["incidence = claims ÷ exposure", "exact interval — no normal shortcut", "scaled per the rate-scale setting"],
      o: ["actual-rate chart by line", "observed numbers into every fact pack"] }] },
    assumption: { blocks: [{ t: "THE EXPECTED SIDE",
      i: ["assumption tables: rate · age · class", "trend index per year", "membership mix from the same frames"],
      m: ["expected = mix × rates per year", "indexed to the current mix", "the basis is stated, never assumed"],
      o: ["expected counts + expected line", "the expected side of every A/E"] }] },
    stats: { blocks: [
      { t: "DETECTION — CACHED PER VIEW + SETTINGS",
        i: ["frames + the expected basis", "view + settings hash → cache key", "every figure on the screen"],
        m: ["seven detectors run over the lines", "level · shape · trend · recovery", "concentration · evidence · dispersion", "severity only where separable"],
        o: [`${nf} findings with severity`, "evidence table + figure per finding", "cached in eid.statscache"] },
      { t: "CROSS-LINK WITH THE LLM VIEW",
        i: [`consensus claims (eid.recs · ${N} samplings)`, "this run's finding ids"],
        m: ["match claim ↔ finding identity", "count: stated by N of M samplings"],
        o: ["the finding card gains the LLM note", "the claim reads “same as Statistical Screen”"] }] },
    llm: { blocks: [
      { t: `${N} INDEPENDENT SAMPLINGS — SAME FACTS, FRESH EACH TIME`, mk: "model",
        i: ["fact pack = the screen's own numbers", `one prompt asked ${N} fresh times`, "gateway model, serial answers"],
        m: ["answer on the JSON contract v2:", "benefit · insight · period + claim", "every figure matched back to the facts", "unsourced claims kept, marked"],
        o: ["per-sampling recommendations", "recorded in eid.recs with meta"] },
      { t: "CONSENSUS INTO CLAIMS",
        i: ["all sampling recommendations", "the screen's own verdicts"],
        m: ["identity key = subject + verdict-aware identity", "adopt where the vote clears the threshold", "identity wording copies the screen's verdict"],
        o: ["claim cards: adopted + recorded", "each links back to the same finding"] }] },
    ask: { blocks: [{ t: "ONE QUESTION — RETRIEVED, NEVER REMEMBERED",
      i: ["your plain-language question", "question matched against fact packs", "the same numbers every screen uses"],
      m: ["model composes from the packs only", "may not bring outside numbers in", "answer contract-checked before display"],
      o: ["answer + the app's own charts", "nothing remembered between questions"] }] },
    report: { blocks: [
      { t: "WRITING — ONE CLICK, TOP TO BOTTOM", mk: "model",
        i: ["section prompts, editable per bundle", "fact packs + curated KB insights", "the sections already written above"],
        m: ["model writes each section in turn", "must agree with everything above", "every number checked vs the fact sheet", "draft records model · tokens · hashes"],
        o: ["section drafts in the record", "citations → the finding's figure"] },
      { t: "ASSEMBLY — DETERMINISTIC, HASHED",
        i: ["all current drafts, all fresh", "statistics screen + KB + view"],
        m: ["deterministic frame: method · stats", "· KB · prompts appendix", "SHA-256 over the whole document", "Save hashes every input used"],
        o: ["built document + hash line", `one saved report per data hash ${fpS.slice(0, 12)}…`] }] },
    audit: { blocks: [{ t: "WRITTEN BY EACH STAGE, READ BY YOU",
      i: ["the ledger each stage wrote while running", "the saved report — none, or exactly one"],
      m: ["grouped as input · done · output", "this page computes nothing itself", "hashes re-checkable offline"],
      o: ["the audit list for this run", "saved report's hash table:", "data · stats · recs · every insight · every section"] }] },
    records: { blocks: [{ t: "EVERYTHING THIS BROWSER HOLDS, ON THE TABLE",
      i: ["every eid.* localStorage store", "count + last-written stamp each"],
      m: ["contents shown per store", "purge one store or all, by scope", "caches clear the same way"],
      o: ["an honest record list", "purged stores vanish from every tab"] }] },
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
      <Imo key={tab} {...DIAGRAMS[tab]} />
      <div style={{ display: "flex", gap: "1rem", marginTop: ".55rem", fontSize: ".78rem", color: "var(--dim, #8892a6)" }}>
        <span>every block reads <b>input → manipulation → output</b> — the Audit Trail's own idiom</span>
        <span style={{ marginLeft: "auto", display: "inline-flex", alignItems: "center", gap: ".35rem" }}>
          <i style={{ width: 10, height: 10, borderRadius: 2, background: KIND.data, display: "inline-block" }} /> input
          <i style={{ width: 10, height: 10, borderRadius: 2, background: KIND.compute, display: "inline-block", marginLeft: ".6rem" }} /> computed here
          <i style={{ width: 10, height: 10, borderRadius: 2, background: KIND.model, display: "inline-block", marginLeft: ".6rem" }} /> language model
          <i style={{ width: 10, height: 10, borderRadius: 2, background: KIND.evidence, display: "inline-block", marginLeft: ".6rem" }} /> output
        </span>
      </div>
    </>
  );
}
