// SlideArch.jsx — the final slide, in the house idiom (user instructions):
// every tab is one or two Input → Manipulation → Output blocks with bold flow
// arrows; ▣ cyan marks a component another slide produces (its own tab expands
// it); when a tab needs two blocks, block 1 wraps around INTO block 2 (arrow)
// so the chain reads 1 → 2 and the last panel carries a FINAL badge — the slide's
// actual deliverable. Manipulation panel is pink when a language model does it,
// violet when the browser computes it. Live numbers come from the store.
import React, { useId, useState } from "react";
import { loadJSON } from "../persist.js";

const KIND = { data: "#3b82f6", compute: "#8b5cf6", model: "#ec4899", evidence: "#22c55e" };
const FILL = { data: "#101a33", compute: "#150f33", model: "#2a1030", evidence: "#0f2430" };
const INK = { data: "#cfe0ff", compute: "#ded3ff", model: "#f5d6e8", evidence: "#bbf7d0" };
const REF = "#22d3ee";
const PW = 252;
const GAP = 58;
const X0 = 16;
const bh = (b) => 30 + 15.5 * Math.max(b.i.length, b.m.length, b.o.length) + 12;
const xs = [X0, X0 + PW + GAP, X0 + 2 * (PW + GAP)];

function Block({ b, y, uid, numbered, finalOut }) {
  const kinds = ["data", b.mk || "compute", "evidence"];
  const heads = ["INPUT", "MANIPULATION", "OUTPUT"];
  const cols = [b.i, b.m, b.o];
  const h = bh(b);
  return (
    <g>
      <text x={X0} y={y + 12} fill="#8b96b3" fontSize="10.5" fontWeight="650" letterSpacing=".6">{b.t}</text>
      {/* NB: no SVG filter on arrow groups — a horizontal line has a zero-height
          bounding box and filtered zero-bbox elements do not render. Glow is
          hand-rolled: a wide translucent pass under a bright thin one. */}
      {[0, 1].map((i) => (
        <line key={`h${i}`} x1={xs[i] + PW + 5} y1={y + 20 + h / 2} x2={xs[i + 1] - 10} y2={y + 20 + h / 2}
          stroke="#3b82f6" strokeOpacity=".45" strokeWidth="7" strokeLinecap="round" />
      ))}
      {[0, 1].map((i) => (
        <line key={`a${i}`} x1={xs[i] + PW + 5} y1={y + 20 + h / 2} x2={xs[i + 1] - 10} y2={y + 20 + h / 2}
          stroke="#c8d8f5" strokeWidth="2.6" strokeLinecap="round" markerEnd={`url(#a${uid})`} />
      ))}
      {cols.map((lines, ci) => (
        <g key={ci}>
          <rect x={xs[ci]} y={y + 20} width={PW} height={h} rx={10} fill={FILL[kinds[ci]]} stroke={KIND[kinds[ci]]} strokeWidth={finalOut && ci === 2 ? 2.4 : 1.3} />
          <text x={xs[ci] + 12} y={y + 40} fill={KIND[kinds[ci]]} fontSize="9.5" fontWeight="700" letterSpacing="1.4">{heads[ci]}</text>
          {finalOut && ci === 2 ? (
            <g>
              <rect x={xs[2] + PW - 54} y={y + 30} width={44} height={14} rx={7} fill={REF} />
              <text x={xs[2] + PW - 32} y={y + 40.5} fill="#06222a" fontSize="8.5" fontWeight="800" textAnchor="middle" letterSpacing=".8">FINAL</text>
            </g>
          ) : null}
          {lines.map((ln, li) => (
            <g key={li}>
              <circle cx={xs[ci] + 16} cy={y + 55 + li * 15.5} r={2.2} fill={ln.startsWith("▣") ? REF : KIND[kinds[ci]]} />
              <text x={xs[ci] + 25} y={y + 59 + li * 15.5} fontSize="10.5" fill={ln.startsWith("▣") ? REF : INK[kinds[ci]]}
                fontWeight={ln.startsWith("▣") ? "650" : "400"}>{ln}</text>
            </g>
          ))}
        </g>
      ))}
    </g>
  );
}

function Imo({ blocks, link }) {
  const uid = useId().replace(/[^a-zA-Z0-9]/g, "");
  const tops = [];
  let y = 10;
  for (const b of blocks) { tops.push(y); y += 20 + bh(b) + 24; }
  const H = y + 4;
  const multi = blocks.length > 1;
  const aBot = tops[0] + 20 + bh(blocks[0]);
  const bMidY = tops[1] + 20 + bh(blocks[1]) / 2;
  return (
    <svg viewBox={`0 0 920 ${H}`} width="100%" style={{ display: "block" }} fontFamily="ui-sans-serif, system-ui">
      <defs>
        <marker id={`a${uid}`} viewBox="0 0 10 10" refX="7.5" refY="5" markerWidth="8.5" markerHeight="8.5" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" fill="#cfe0ff" />
        </marker>
        <marker id={`c${uid}`} viewBox="0 0 10 10" refX="7.5" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" fill={REF} />
        </marker>
      </defs>
      <rect width={920} height={H} fill="#0b1020" rx={12} />
      {multi ? (
        <g>
          <path d={`M ${xs[2] + PW / 2} ${aBot} V ${aBot + 22} H 8 V ${bMidY} H ${X0 - 3}`}
            fill="none" stroke={REF} strokeOpacity=".5" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
          <path d={`M ${xs[2] + PW / 2} ${aBot} V ${aBot + 22} H 8 V ${bMidY} H ${X0 - 3}`}
            fill="none" stroke={REF} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" markerEnd={`url(#c${uid})`} />
          <text x={xs[2] + PW / 2 - 10} y={aBot + 18} fill={REF} fontSize="9.5" fontWeight="650" textAnchor="end">1 feeds 2 · {link}</text>
        </g>
      ) : null}
      {blocks.map((b, i) => (
        <Block key={i} b={multi ? { ...b, t: `${i + 1} · ${b.t}` } : b} y={tops[i]} uid={uid} finalOut={multi && i === blocks.length - 1} />
      ))}
    </svg>
  );
}

export function SlideArch({ store }) {
  const [tab, setTab] = useState("stats");
  const nf = store.stats && store.stats.findings ? store.stats.findings.length : 62;
  const recsMeta = (loadJSON("eid.recs", null) || {}).meta;
  const N = recsMeta ? recsMeta.samplings : 11;
  const DIAGRAMS = {
    ae: { blocks: [{ t: "LINE A/E READING",
      i: ["▣ Data pipeline — cleaned frames", "▣ Expected basis — assumption × mix", "window · confidence · scale settings"],
      m: ["actual ÷ expected by line and year", "exact interval on each A/E", "withhold below credibility 1,082"],
      o: ["A/E chart per line · year", "severity colour + cells that say why withheld"] }] },
    actual: { blocks: [{ t: "OBSERVED INCIDENCE",
      i: ["▣ Data pipeline — claims + exposure", "line · year selection on screen"],
      m: ["incidence = claims ÷ exposure", "exact Poisson interval — no shortcut"],
      o: ["actual-rate chart by line", "observed numbers → every ▣ fact pack"] }] },
    assumption: { blocks: [{ t: "THE EXPECTED SIDE",
      i: ["assumption tables — rate · age · class · trend", "▣ Data pipeline — membership mix"],
      m: ["expected counts = mix × rates per year", "indexed to the current mix, basis stated"],
      o: ["expected line + counts", "▣ Expected basis — consumed by every A/E"] }] },
    stats: { link: "the findings ↔ matching claims", blocks: [
      { t: "DETECTION — ONE RUN PER VIEW + SETTINGS",
        i: ["▣ Data pipeline — frames", "▣ Expected basis", "view + settings hash = cache key"],
        m: ["seven detectors: level · shape · trend", "recovery · concentration · evidence · dispersion", "severity only where separable"],
        o: [`${nf} findings — cards + evidence figures`, "cached until data or settings change"] },
      { t: "CROSS-LINK WITH THE LLM VIEW",
        i: [`▣ LLM consensus — ${N} samplings' claims`],
        m: ["match 1's findings ↔ claim identity", "count: stated by N of M samplings"],
        o: ["finding card notes the LLM said it too", "claim reads “same as Statistical Screen”"] }] },
    llm: { link: `the ${N} answers`, blocks: [
      { t: "INDEPENDENT SAMPLINGS — SAME FACTS, FRESH EACH TIME", mk: "model",
        i: ["▣ Fact packs — the screens' own numbers", `one prompt asked ${N} fresh times`],
        m: ["JSON contract v2: benefit · insight · period", "every figure matched back to the facts", "unsourced claims kept, marked"],
        o: [`${N} answers recorded in eid.recs`] },
      { t: "CONSENSUS INTO CLAIMS",
        i: ["▣ the sampled answers (from 1)"],
        m: ["identity = subject + verdict-aware wording", "adopt where the vote clears the threshold"],
        o: ["claim cards, adopted + recorded", "each links to the same finding"] }] },
    ask: { blocks: [{ t: "ONE QUESTION — RETRIEVED, NEVER REMEMBERED",
      i: ["your plain-language question"],
      m: ["retrieve ▣ fact packs for that question", "model composes from the packs only"],
      o: ["answer + the app's own charts", "nothing remembered between questions"] }] },
    report: { link: "the drafts", blocks: [
      { t: "WRITING — ONE CLICK, TOP TO BOTTOM", mk: "model",
        i: ["section prompts — editable per bundle", "▣ Fact packs + curated KB insights", "the sections already written above"],
        m: ["model writes each section in turn", "must agree with everything above", "every number checked vs the fact sheet"],
        o: ["section drafts — model · tokens · hashes"] },
      { t: "ASSEMBLY — DETERMINISTIC, HASHED",
        i: ["▣ the drafts (from 1), all fresh", "▣ Statistical Screen + KB + view"],
        m: ["deterministic frame: method · stats", "· KB · prompts appendix", "SHA-256 over the whole document"],
        o: ["built document + hash line", "one saved report per data hash"] }] },
    audit: { blocks: [{ t: "WRITTEN BY EACH STAGE, READ BY YOU",
      i: ["▣ what every stage already logged", "▣ the saved report — none, or exactly one"],
      m: ["grouped as input · done · output", "computes nothing of its own"],
      o: ["the audit list for this run", "saved report + every input's hash"] }] },
    records: { blocks: [{ t: "EVERYTHING THIS BROWSER HOLDS, ON THE TABLE",
      i: ["every eid.* store + its count"],
      m: ["contents shown per store", "purge one store or all, by scope"],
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
      <div style={{ display: "flex", gap: "1rem", marginTop: ".55rem", fontSize: ".78rem", color: "var(--dim, #8892a6)", flexWrap: "wrap" }}>
        <span><b style={{ color: "#22d3ee" }}>▣</b> = another slide or component feeds this — its own tab expands it</span>
        <span><b style={{ color: "#22d3ee" }}>cyan wrap</b> = step 1 feeds step 2 · <b>FINAL</b> = this slide's deliverable</span>
        <span style={{ marginLeft: "auto", display: "inline-flex", alignItems: "center", gap: ".35rem" }}>
          <i style={{ width: 10, height: 10, borderRadius: 2, background: KIND.compute, display: "inline-block" }} /> computed here
          <i style={{ width: 10, height: 10, borderRadius: 2, background: KIND.model, display: "inline-block", marginLeft: ".6rem" }} /> language model
        </span>
      </div>
    </>
  );
}
