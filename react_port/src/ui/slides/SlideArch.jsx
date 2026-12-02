// SlideArch.jsx — the final slide, in the house idiom (user instructions):
// every tab is one or two Input → Manipulation → Output blocks with bold flow
// arrows; ▣ cyan marks a component another slide produces (its own tab expands
// it); when a tab needs two blocks, block 1 wraps around INTO block 2 (arrow)
// so the chain reads 1 → 2 and the last panel carries a FINAL badge — the slide's
// actual deliverable. Manipulation panel is violet when the browser computes it,
// orange when a language model does. Live numbers come from the store.
// All colours ride the dashboard's own theme variables (styles.css), so the
// panel sits on the same paper — dark or light — as every other slide.
// NB: SVG presentation attributes do not evaluate CSS variables, so every
// var() colour is passed through `style`.
import React, { useId, useState } from "react";

const KIND = { data: "var(--blue)", compute: "var(--violet)", model: "var(--orange)", evidence: "var(--green)" };
const INK = "var(--prose)";
const REF = "var(--teal)";
const PW = 252;
const GAP = 58;
const X0 = 16;
const bh = (b) => 30 + 15.5 * Math.max(b.i.length, b.m.length, b.o.length) + 12;
const xs = [X0, X0 + PW + GAP, X0 + 2 * (PW + GAP)];

function Block({ b, y, uid, finalOut }) {
  const kinds = ["data", b.mk || "compute", "evidence"];
  const heads = ["INPUT", "MANIPULATION", "OUTPUT"];
  const cols = [b.i, b.m, b.o];
  const h = bh(b);
  return (
    <g>
      <text x={X0} y={y + 12} style={{ fill: "var(--dim)" }} fontSize="10.5" fontWeight="650" letterSpacing=".6">{b.t}</text>
      {[0, 1].map((i) => (
        <line key={`h${i}`} x1={xs[i] + PW + 5} y1={y + 20 + h / 2} x2={xs[i + 1] - 10} y2={y + 20 + h / 2}
          style={{ stroke: "var(--amber)", strokeOpacity: .28 }} strokeWidth="7" strokeLinecap="round" />
      ))}
      {[0, 1].map((i) => (
        <line key={`a${i}`} x1={xs[i] + PW + 5} y1={y + 20 + h / 2} x2={xs[i + 1] - 10} y2={y + 20 + h / 2}
          style={{ stroke: "var(--ink)" }} strokeWidth="2.6" strokeLinecap="round" markerEnd={`url(#a${uid})`} />
      ))}
      {cols.map((lines, ci) => (
        <g key={ci}>
          <rect x={xs[ci]} y={y + 20} width={PW} height={h} rx={10}
            style={{ fill: "var(--panel)", stroke: KIND[kinds[ci]], strokeWidth: finalOut && ci === 2 ? 2.4 : 1.3 }} />
          <text x={xs[ci] + 12} y={y + 40} style={{ fill: KIND[kinds[ci]] }} fontSize="9.5" fontWeight="700" letterSpacing="1.4">{heads[ci]}</text>
          {finalOut && ci === 2 ? (
            <g>
              <rect x={xs[2] + PW - 54} y={y + 30} width={44} height={14} rx={7} style={{ fill: REF }} />
              <text x={xs[2] + PW - 32} y={y + 40.5} style={{ fill: "var(--paper)" }} fontSize="8.5" fontWeight="800" textAnchor="middle" letterSpacing=".8">FINAL</text>
            </g>
          ) : null}
          {lines.map((ln, li) => (
            <g key={li}>
              <circle cx={xs[ci] + 16} cy={y + 55 + li * 15.5} r={2.2} style={{ fill: ln.startsWith("▣") ? REF : KIND[kinds[ci]] }} />
              <text x={xs[ci] + 25} y={y + 59 + li * 15.5} fontSize="10.5"
                style={{ fill: ln.startsWith("▣") ? REF : INK, fontWeight: ln.startsWith("▣") ? 650 : 400 }}>{ln}</text>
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
  // NB: blocks[1] only exists on two-block tabs — computing bh(blocks[1])
  // unconditionally crashed every single-block tab (undefined.b.i).
  const aBot = multi ? tops[0] + 20 + bh(blocks[0]) : 0;
  const bMidY = multi ? tops[1] + 20 + bh(blocks[1]) / 2 : 0;
  const wrap = multi ? `M ${xs[2] + PW / 2} ${aBot} V ${aBot + 22} H 8 V ${bMidY} H ${X0 - 3}` : null;
  return (
    <svg viewBox={`0 0 920 ${H}`} width="100%" style={{ display: "block" }} fontFamily="ui-sans-serif, system-ui">
      <defs>
        <marker id={`a${uid}`} viewBox="0 0 10 10" refX="7.5" refY="5" markerWidth="8.5" markerHeight="8.5" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" style={{ fill: "var(--ink)" }} />
        </marker>
        <marker id={`c${uid}`} viewBox="0 0 10 10" refX="7.5" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" style={{ fill: REF }} />
        </marker>
      </defs>
      <rect width={920} height={H} rx={12} style={{ fill: "var(--paper)", stroke: "var(--hair)" }} />
      {multi ? (
        <g>
          <path d={wrap} style={{ fill: "none", stroke: REF, strokeOpacity: .3 }} strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
          <path d={wrap} style={{ fill: "none", stroke: REF }} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" markerEnd={`url(#c${uid})`} />
          <text x={xs[2] + PW / 2 - 10} y={aBot + 18} style={{ fill: REF }} fontSize="9.5" fontWeight="650" textAnchor="end">1 feeds 2 · {link}</text>
        </g>
      ) : null}
      {blocks.map((b, i) => (
        <Block key={i} b={multi ? { ...b, t: `${i + 1} · ${b.t}` } : b} y={tops[i]} uid={uid} finalOut={multi && i === blocks.length - 1} />
      ))}
    </svg>
  );
}

/** Concept G (user pick): the whole system on one page — three stage bands
 *  DATA → ENGINES → OUTPUTS with the audit ledger as a full-height column the
 *  whole flow feeds. Bands read top-down; every ▣ line names a slide that
 *  expands on its own tab. Colours ride theme vars like the rest of the slide. */
function OverallMap() {
  const uid = useId().replace(/[^a-zA-Z0-9]/g, "");
  const H = 476;
  // Band rows name the ACTUAL slides (user request) so the map doubles as a
  // "where do I find it" guide: teal ▣ = opens on that slide's tab.
  const bands = [
    { y: 16, h: 96, c: KIND.data, head: "DATA — ① inputs only, no slide lives here — every read stamped with the data hash",
      rows: [["policy records · claim events · exposure — the actual side", INK],
        ["assumption rate tables · study settings — the expected side", INK],
        ["▣ pipeline: cleaned frames — every slide computes on these", REF]] },
    { y: 140, h: 166, c: KIND.compute, head: "ENGINES — ② the seven working slides, each logged as it runs",
      rows: [["▣ Actual Rate — claims ÷ exposure, exact interval", REF],
        ["▣ Assumption Rate — expected counts on today's mix", REF],
        ["▣ Experience vs Assumption — actual ÷ expected by line · year", REF],
        ["▣ Statistical Screen — seven detectors → findings + evidence charts", REF],
        ["▣ LLM Recommendations — 1 prompt · N samplings · consensus → endorse", KIND.model],
        ["▣ Ask the Data — answers + charts, drawn only from the fact packs", REF],
        ["▣ Report Builder — writes + assembles only endorsed, checked rows", REF]] },
    { y: 334, h: 118, c: KIND.evidence, head: "OUTPUTS — ③ artefacts, each naming the slide that delivers it",
      rows: [["A/E charts + findings — ▣ Statistical Screen · ▣ Experience vs Assumption", REF],
        ["recommendations + answers — ▣ LLM Recommendations · ▣ Ask the Data", REF],
        ["report document — hashed on save · FINAL — ▣ Report Builder", REF],
        ["retention clock runs on records, never on sealed output", "var(--dim)"]] },
  ];
  const audit = ["read log · dataSha", "calc log · inputs", "prompt · model · tokens", "endorsements · who", "doc hash · when", "retention · purge"];
  const linkY = [64, 223, 393];
  return (
    <svg viewBox={`0 0 920 ${H}`} width="100%" style={{ display: "block" }} fontFamily="ui-sans-serif, system-ui">
      <defs>
        <marker id={`d${uid}`} viewBox="0 0 10 10" refX="7.5" refY="5" markerWidth="8.5" markerHeight="8.5" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" style={{ fill: "var(--ink)" }} />
        </marker>
        <marker id={`t${uid}`} viewBox="0 0 10 10" refX="7.5" refY="5" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0 0L10 5L0 10z" style={{ fill: REF }} />
        </marker>
      </defs>
      <rect width={920} height={H} rx={12} style={{ fill: "var(--paper)", stroke: "var(--hair)" }} />
      {bands.map((b, i) => (
        <g key={i}>
          <rect x={16} y={b.y} width={640} height={b.h} rx={8} style={{ fill: "var(--panel)", stroke: b.c, strokeWidth: 1.4 }} />
          <text x={28} y={b.y + 20} style={{ fill: b.c }} fontSize="10.5" fontWeight="700">{b.head}</text>
          {b.rows.map(([ln, c], li) => (
            <text key={li} x={30} y={b.y + 42 + li * 18} fontSize="10" style={{ fill: c, fontWeight: ln.startsWith("▣") ? 650 : 400 }}>{ln}</text>
          ))}
        </g>
      ))}
      {[112, 306].map((y, i) => (
        <line key={i} x1={336} y1={y} x2={336} y2={y + 24} style={{ stroke: "var(--ink)" }} strokeWidth="2.6" strokeLinecap="round" markerEnd={`url(#d${uid})`} />
      ))}
      <rect x={686} y={16} width={218} height={420} rx={8} style={{ fill: "none", stroke: REF, strokeWidth: 1.4 }} />
      <text x={700} y={36} style={{ fill: REF }} fontSize="10.5" fontWeight="700">AUDIT TRAIL</text>
      {audit.map((ln, i) => (
        <text key={i} x={700} y={56 + i * 18} fontSize="9.5" style={{ fill: "var(--dim)" }}>{ln}</text>
      ))}
      <line x1={700} y1={176} x2={890} y2={176} style={{ stroke: "var(--hair)" }} strokeWidth="1" />
      <text x={700} y={196} fontSize="9.5" style={{ fill: "var(--dim)" }}>you read the ledger in:</text>
      <text x={700} y={214} fontSize="9.5" style={{ fill: REF, fontWeight: 650 }}>▣ Audit Trail — replay every row</text>
      <text x={700} y={230} fontSize="9.5" style={{ fill: REF, fontWeight: 650 }}>▣ Records &amp; Purging — retention</text>
      {linkY.map((y, i) => (
        <line key={i} x1={660} y1={y} x2={682} y2={y} style={{ stroke: REF, strokeOpacity: .8 }} strokeWidth="1.4" strokeDasharray="3 3" markerEnd={`url(#t${uid})`} />
      ))}
      <text x={16} y={468} style={{ fill: "var(--dim)" }} fontSize="9.5">the audit ledger is not a fourth stage — it is a copy of what every stage touched, kept on the same data hash</text>
    </svg>
  );
}

export function SlideArch({ store }) {  // Opens on Experience vs Assumption — the first thing a reviewer reads (user choice).
  const [tab, setTab] = useState("ae");
  const nf = store.stats && store.stats.findings ? store.stats.findings.length : 62;
  // Architecture states the design, not this bundle's run: samplings is a
  // knob (any N), so the diagram writes N rather than the sample's 11.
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
        i: ["▣ LLM consensus — N samplings' claims"],
        m: ["match 1's findings ↔ claim identity", "count: stated by N of M samplings"],
        o: ["finding card notes the LLM said it too", "claim reads “same as Statistical Screen”"] }] },
    llm: { link: "the N answers", blocks: [
      { t: "INDEPENDENT SAMPLINGS — SAME FACTS, FRESH EACH TIME", mk: "model",
        i: ["▣ Fact packs — the screens' own numbers", "one prompt asked N fresh times"],
        m: ["JSON contract v2: benefit · insight · period", "every figure matched back to the facts", "unsourced claims kept, marked"],
        o: ["N answers recorded in eid.recs"] },
      { t: "CONSENSUS INTO CLAIMS",
        i: ["▣ the sampled answers (from 1)"],
        m: ["identity = subject + verdict-aware wording", "adopt where the vote clears the threshold"],
        o: ["claim cards, adopted + recorded", "each links to the same finding"] }] },
    ask: { blocks: [{ t: "ONE QUESTION — FIGURES RETRIEVED, THREAD IS CONTEXT",
      i: ["your plain-language question", "recent thread rides along (context only)"],
      m: ["retrieve ▣ fact packs for that question", "model composes numbers from the packs only", "a chart ask names it — the app draws from its own tables"],
      o: ["answer + the app's own charts", "thread you can delete, rewind and re-ask"] }] },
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
  const order = [["overall", "Overall"], ["ae", "Experience vs Assumption"], ["actual", "Actual Rate"], ["assumption", "Assumption Rate"],
    ["stats", "Statistical Screen"], ["llm", "LLM Recommendations"], ["ask", "Ask the Data"],
    ["report", "Report Builder"], ["audit", "Audit Trail"], ["records", "Records & Purging"]];
  return (
    <>
      <h2 className="slide-h">Architecture</h2>
      <hr className="hair" />
      <div style={{ display: "flex", gap: ".4rem", flexWrap: "wrap", margin: ".6rem 0 .9rem 0" }}>
        {order.map(([id, label]) => (
          <button key={id} className="eid-btn" onClick={() => setTab(id)}
            style={tab === id ? { borderColor: "var(--teal)", color: "var(--teal)" } : { opacity: .75 }}>
            {label}
          </button>
        ))}
      </div>
      {tab === "overall" ? <OverallMap key="overall" /> : <Imo key={tab} {...DIAGRAMS[tab]} />}
      <div style={{ display: "flex", gap: "1rem", marginTop: ".55rem", fontSize: ".78rem", color: "var(--dim)", flexWrap: "wrap" }}>
        <span><b style={{ color: "var(--teal)" }}>▣</b> = another slide or component feeds this — its own tab expands it</span>
        <span><b style={{ color: "var(--teal)" }}>cyan wrap</b> = step 1 feeds step 2 · <b>FINAL</b> = this slide's deliverable</span>
        <span style={{ marginLeft: "auto", display: "inline-flex", alignItems: "center", gap: ".35rem" }}>
          <i style={{ width: 10, height: 10, borderRadius: 2, background: "var(--violet)", display: "inline-block" }} /> computed here
          <i style={{ width: 10, height: 10, borderRadius: 2, background: "var(--orange)", display: "inline-block", marginLeft: ".6rem" }} /> language model
        </span>
      </div>
    </>
  );
}
