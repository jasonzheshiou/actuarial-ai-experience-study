// reportkit.js — port of slide_08_report_builder's _prompts.py + _secgen.py + _build.py
// contract to the browser. The catalogue of prompted sections, the draft state machine
// (none | stale | current, decided by prompt hash + view hash, never by time), the
// one-at-a-time generation jobs that survive navigating away (module-level, like
// Streamlit's daemon threads writing straight to the record), and the deterministic
// document frame the model-written sections sit inside. Every string here is copied
// byte-for-byte from the python build. EXCEPT the report-hash line and the eid.reports
// build ledger: the audit requirement (prove the report traces back to the exact bytes
// that produced it) goes beyond what Streamlit writes, so those additions are React-only
// by user instruction.
import { useSyncExternalStore } from "react";
import { loadJSON, saveJSON } from "./persist.js";
import { sha256Hex } from "./reporthash.js";

const SECTIONS_KEY = "eid.sections";
const GLOBAL_KEY = "eid.gsections";
const DRAFTS_KEY = "eid.drafts";
const REPORTS_KEY = "eid.reports";

// ---------------------------------------------------------------- the catalogue
export const DEFAULT_SECTIONS = [
  {
    section_id: "executive_summary",
    title: "1. Executive summary",
    prompt: "Write the executive summary that opens an experience investigation report. It is a condensation and preview of the sections that follow — a reader of this summary alone must know what the report found and what it recommends, without reading on. Cover them in the order the sections do: (1) the overall experience — actual-versus-expected A/E by year for Death, IP income protection incidence and TPD, and IP claim termination against the assumed curves; (2) the deep dive — the reviewer's curated insights; (3) conclusions and next steps. Keep it direction-led: for each headline finding say which benefit runs above or below assumption and whether it is stable, deteriorating or broken — the report's charts carry the numbers, so quote at most one figure in this whole summary, the single one the recommendation turns on, cited by finding id. State a direction (above/below assumption) only where the evidence's own level reading carries a verdict — severity material or watch; a line whose level finding says no verdict is offered, or that the result is consistent with assumption, must be described as in line with assumption or not distinguishable from it, never as running above or below it. Name only the lines with something to report — a benefit that is consistent with assumption does not need a sentence. Introduce no analysis, figure or opinion beyond what the sections it previews are built from; the closing summary at the end of the report does the synthesising, not this. Short markdown, no headings.",
  },
  {
    section_id: "overall_experience",
    title: "2. Overall experience",
    prompt: "Write the Overall experience section of an experience investigation report: actual-versus-expected experience, in A/E by year, for the incidence of Death, IP (income protection) and TPD claims and for IP claim termination against the assumed termination curves. Each benefit's chart follows directly after its text, so the text's job is the reading, not the re-listing of numbers: say what is happening and what it means, and let the chart carry the year-by-year detail. Structure it exactly like this: (a) open with two or three sentences on the overall direction across the benefits — which run above or below assumption and which is the decision-driver; (b) then one subsection per benefit, as markdown level-3 headings: '### Death', '### IP income protection', '### TPD' — each of two to four sentences giving the direction (above or below assumption, and whether that deviation is significant or within noise) — but say above or below only when the level finding issues a verdict (severity material or watch); where the finding says no verdict is offered or the result is consistent with assumption, write the line as in line with assumption or not distinguishable from it, never as running above or below —, the shape (steady, drifting, or broken at a particular year), and the practical implication; quote at most one number per benefit — the overall A/E, when it is materially off assumption — cited by finding id, and describe the year pattern in words against the benefit's chart instead of restating years. In the IP subsection, close with its own one or two sentences on claim termination: whether claims are terminating faster or slower than the assumed curves; (c) close the section with a short 'Overall' wrap-up paragraph pulling the benefits together in direction terms. Every number you do quote must come from the evidence and carry its finding id citation; every number you do not quote belongs to the charts.",
  },
  {
    section_id: "deep_dive",
    title: "3. Deep dive — curated insights",
    prompt: "Write the deep-dive section of an experience investigation report. Write ONLY from the reviewer's curated insights — the items under CURATED REVIEWER INSIGHTS in the evidence. Do not introduce calculated findings, opinions or figures that no curated insight raises. Structure: one subsection per benefit ('### Death', '### IP income protection', '### TPD', '### Across the book' for cross-cutting insights) containing the curated insights for that benefit; give each insight its own bolded lead line and a short block — what the reviewer saw and what it implies, in direction-led words. Keep quoted figures minimal, at most one per insight and only where the figure itself is the point; say the rest in words and name which benefit's chart shows it. Each chart appears once for all the insights that share it: do not re-describe a chart for each insight; if several insights come from one chart, point them all at that one chart. End each insight's block with the finding it rests on, written exactly as the id given after 'calculated figures it cites' (for example: id=shape|IP) — the report draws that finding's figure beside the first citation, so the id is what attaches the chart; never invent an id and never cite a finding the insight does not rest on. If no curated insights are present, say so plainly in one sentence and stop — do not invent content. Close with a short 'Overall' paragraph: what the reviewer's insights, read together, mean for the book.",
  },
  {
    section_id: "overall_summary",
    title: "4. Overall summary and next steps",
    prompt: "Write the closing section of an experience investigation report: the overall summary and next steps. This is NOT a repeat of the executive summary that opened the report — that previewed the findings; this section synthesises and closes, in direction terms: conclusions belong in words, not in figures quoted again. Three parts: (a) what we conclude — the combined reading of the overall experience and the deep-dive insights: where the book genuinely differs from pricing assumptions and what that does to the view of future experience, each conclusion stated as a direction and a shape and tied to its cited finding id or curated insight rather than a restated number — quote a figure only where the number itself is the conclusion; (b) what must not be concluded — the honest limits: results short of full credibility, findings classed as watch rather than material, and what the detectors did NOT find, each tied to its citation rather than a quoted interval, and each with one short clause saying what it means for what the reader does next — a limit is only useful if the reader knows what it changes; (c) next steps — three to six concrete actions, each tied to a specific finding or curated insight (quote its citation), ordered by importance, naming any data or analysis a step depends on and what to monitor to confirm or reverse the conclusion. End on the monitoring point. Short markdown; no new figures beyond the evidence.",
  },
];

const asRows = (entries) => entries.map((e, index) => ({
  section_id: String(e.section_id),
  title: String(e.title || ""),
  prompt: String(e.prompt || ""),
  included: e.included !== false,
  position: e.position != null ? e.position : index,
}));

// The hash's only job is an equality decision (was the draft written from *this*
// prompt / *this* view?) — cyrb53 in 14 hex is enough for that and stays sync.
function h16(str) {
  let h1 = 0xdeadbeef; let h2 = 0x41c6ce57;
  for (let i = 0; i < str.length; i++) {
    const ch = str.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 2654435761);
    h2 = Math.imul(h2 ^ ch, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(16).padStart(14, "0");
}
export const promptSha = (title, prompt) => h16(`${title}\n${prompt}`);
export const cfgSha = (view) => h16(Object.keys(view).sort().map((k) => `${k}=${view[k] ?? ""}`).join("|"));

function bucket(key, sha) {
  const all = loadJSON(key, {}) || {};
  return all[sha] || null;
}
function putBucket(key, sha, value) {
  const all = loadJSON(key, {}) || {};
  if (value === undefined) delete all[sha]; else all[sha] = value;
  saveJSON(key, all);
}

export function catalog(sha) {
  let rows = bucket(SECTIONS_KEY, sha);
  if (rows && rows.length) return rows.slice().sort((a, b) => a.position - b.position);
  const globalRows = loadJSON(GLOBAL_KEY, null);
  const seed = (globalRows && globalRows.length) ? globalRows : asRows(DEFAULT_SECTIONS);
  putBucket(SECTIONS_KEY, sha, seed);
  return seed.slice().sort((a, b) => a.position - b.position);
}
export function saveCatalog(sha, rows) { putBucket(SECTIONS_KEY, sha, rows); }
export function globalCatalog() { return loadJSON(GLOBAL_KEY, null) || asRows(DEFAULT_SECTIONS); }
export function saveGlobal(rows) { saveJSON(GLOBAL_KEY, rows); }
export function restoreGlobalBuiltins() { const s = asRows(DEFAULT_SECTIONS); saveJSON(GLOBAL_KEY, s); return s.length; }
export function loadGlobalInto(sha) { const seed = globalCatalog(); putBucket(SECTIONS_KEY, sha, seed); return seed.length; }
export function restoreBuiltins(sha) { const seed = asRows(DEFAULT_SECTIONS); putBucket(SECTIONS_KEY, sha, seed); return seed.length; }

export function saveSection(sha, sectionId, { title, prompt, included, position }) {
  const rows = loadJSON(SECTIONS_KEY, {})?.[sha] || catalog(sha);
  const i = rows.findIndex((r) => r.section_id === sectionId);
  const row = { section_id: sectionId, title: (title || "").trim() || "Untitled section", prompt, included: included !== false, position: position != null ? position : (i >= 0 ? rows[i].position : rows.length) };
  if (i >= 0) rows[i] = row; else rows.push(row);
  putBucket(SECTIONS_KEY, sha, rows);
}
let customSeq = 0;
export function addSection(sha, title, prompt) {
  const rows = loadJSON(SECTIONS_KEY, {})?.[sha] || catalog(sha);
  const sectionId = `custom-${Date.now().toString(36)}${(customSeq++).toString(36)}`;
  rows.push({ section_id: sectionId, title: (title || "").trim() || "New section", prompt, included: true, position: 10000 });
  putBucket(SECTIONS_KEY, sha, rows);
  return sectionId;
}
export function removeSection(sha, sectionId) {
  const rows = (loadJSON(SECTIONS_KEY, {})?.[sha] || []).filter((r) => r.section_id !== sectionId);
  putBucket(SECTIONS_KEY, sha, rows);
  const d = bucket(DRAFTS_KEY, sha) || {};
  delete d[sectionId];
  putBucket(DRAFTS_KEY, sha, d);
}
export function toggleSection(sha, sectionId, included) {
  const rows = loadJSON(SECTIONS_KEY, {})?.[sha] || [];
  const r = rows.find((x) => x.section_id === sectionId);
  if (r) { r.included = included; putBucket(SECTIONS_KEY, sha, rows); }
}

// ---------------------------------------------------------------- the drafts
export function loadDraft(sha, sectionId) {
  return (bucket(DRAFTS_KEY, sha) || {})[sectionId] || null;
}
export function saveDraft(sha, sectionId, draft) {
  const d = bucket(DRAFTS_KEY, sha) || {};
  d[sectionId] = draft;
  putBucket(DRAFTS_KEY, sha, d);
}
export function draftState(section, draft, cfgShaValue) {
  if (!draft) return "none";
  if (draft.prompt_sha === promptSha(section.title, section.prompt) && draft.cfg_sha === cfgShaValue) return "current";
  return "stale";
}

// ---------------------------------------------------------------- the job manager
// Module-level like _secgen's _JOBS: a finishing section lands its draft even if the
// Report Builder page navigated away while the model was thinking.
const JOBS = new Map();
let jversion = 0;
const jlisteners = new Set();
function jbump() { jversion += 1; jlisteners.forEach((f) => f()); }
export function useJobs() { useSyncExternalStore((fn) => { jlisteners.add(fn); return () => jlisteners.delete(fn); }, () => jversion, () => jversion); }
export function runningJob(sha) { for (const j of JOBS.values()) if (j.sha === sha && j.status === "running") return j; return null; }
export function jobFor(sha, sectionId) { return JOBS.get(`${sha}|${sectionId}`) || null; }

let RUNNER = null; // set by the Report Builder before starting a job (closes over store/settings)

export function startSection(sha, section, { cfgShaValue, thinking, cascade = false, runner }) {
  if (runner) RUNNER = runner;
  const key = `${sha}|${section.section_id}`;
  const current = JOBS.get(key);
  if (current && current.status === "running") return current;
  for (const k of [...JOBS.keys()].filter((k) => JOBS.get(k).status !== "running").slice(-8)) JOBS.delete(k);
  const job = {
    sha, section_id: section.section_id, title: section.title,
    prompt_sha: promptSha(section.title, section.prompt), cfg_sha: cfgShaValue,
    thinking, cascade, status: "running", started: Date.now(), finished: null, error: "", note: "",
  };
  JOBS.set(key, job);
  jbump();
  (async () => {
    try {
      const out = await RUNNER(section, job);
      saveDraft(sha, section.section_id, {
        prompt_sha: job.prompt_sha, cfg_sha: job.cfg_sha,
        body: out.body, created: new Date().toISOString().replace("T", " ").slice(0, 16),
        diag: { model: out.model, tokens: out.tokens, checked: out.checked, thinking },
      });
      job.status = "done";
      job.note = `${(out.tokens || 0).toLocaleString("en-US")} tokens`;
      if (cascade) {
        const nxt = nextMissing(sha, job.cfg_sha);
        if (nxt) {
          const next = { ...nxt };
          setTimeout(() => startSection(sha, next, { cfgShaValue: job.cfg_sha, thinking, cascade: true }), 60);
        }
      }
    } catch (err) {
      job.status = "error";
      job.error = String(err && err.message ? err.message : err).slice(0, 140);
    } finally {
      job.finished = Date.now();
      jbump();
    }
  })();
  return job;
}

export function nextMissing(sha, cfgShaValue) {
  for (const section of catalog(sha)) {
    if (!section.included) continue;
    if (draftState(section, loadDraft(sha, section.section_id), cfgShaValue) !== "current") return section;
  }
  return null;
}

export const hm = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;

// ---------------------------------------------------------------- the curated block
export const CURATED_LABEL = "CURATED REVIEWER INSIGHTS FOR THIS BOOK (each was written by the reviewer after reviewing a figure, with the date it was recorded; treat each as the reviewer's own recorded observation — quote its figures only as given here, never invent new ones):";

export function curatedBlock(entries) {
  if (!entries || !entries.length) return "";
  const icon = (k) => (k === "stat" ? "📊" : "🤖");
  return entries.map((entry) => {
    const cites = entry.matches ? ` — calculated figures it cites: ${entry.matches}` : "";
    return `- ${icon(entry.kind)} ${entry.kind} insight on ${entry.subject || entry.ref}: ${entry.headline}${cites}. Recorded ${String(entry.created).slice(0, 10)}.`;
  }).join("\n");
}

// ---------------------------------------------------------------- insight capture
export function insightCaptured(body, entry) {
  const lowered = body.toLowerCase();
  if (entry.ref && lowered.includes(entry.ref.toLowerCase())) return true;
  const subject = entry.subject || "";
  if (subject && lowered.includes(`[curated insight ${subject.toLowerCase()}`)) return true;
  const headline = entry.headline || "";
  if (headline && lowered.includes(headline.toLowerCase())) return true;
  const numbers = headline.match(/\d+(?:\.\d+)?/g) || [];
  if (numbers.length && numbers.every((n) => body.includes(n))) return true;
  const stop = ["overall", "above", "below", "that", "with", "from", "this", "into", "upon", "against", "runs", "assumption", "materially", "curves"];
  const words = (headline.toLowerCase().match(/[a-z]{4,}/g) || []).filter((w) => !stop.includes(w));
  if (words.length && words.filter((w) => lowered.includes(w)).length / words.length >= 0.8) return true;
  return false;
}

// ---------------------------------------------------------------- the frame
const g4 = (x) => String(parseFloat(Number(x).toPrecision(4)));
const fmtInt = (v) => (v == null ? "n/a" : Math.round(Number(v)).toLocaleString("en-US"));
const signedClaims = (v) => `${v > 0 ? "+" : ""}${Math.round(v).toLocaleString("en-AU")}`;
function sizeLine(size) {
  if (!size) return "";
  const bits = [];
  if (size.excess_claims != null) bits.push(`${signedClaims(size.excess_claims)} claims`);
  if (size.share_of_expected != null) bits.push(`${(size.share_of_expected * 100).toFixed(1)}% of expected`);
  if (size.exposure != null) bits.push(`${fmtInt(size.exposure)} ${size.exposure_unit || ""}`.trim());
  if (size.money != null) bits.push(`${fmtInt(size.money)} ${size.money_basis || ""}`.trim());
  return bits.join(" · ");
}

// ctx = { view: {measure, factor, window, confidence, numerator_basis, rate_scale,
//                 fingerprint}, stats (report|null), knowledge: {stat, llm, entries}|null,
//         dataSha, facts, modelNote, generated }
export function chassisScope(ctx) {
  const v = ctx.view;
  const split = v.factor === "No factor" || !v.factor ? "the whole book without a factor split" : `split by **${v.factor}**`;
  return [
    "# Experience investigation — A/E review",
    "",
    `**Prepared** ${ctx.generated}`,
    "",
    `**Experience lines**: ${v.measure}  `,
    `**Presentation**: ${split}  `,
    `**Study window**: ${v.window}  `,
    `**Confidence level**: ${v.confidence} · **Numerator basis**: ${v.numerator_basis} · **Rate basis**: ${v.rate_scale}  `,
    `**Bundle**: \`${v.fingerprint}\``,
    "",
    "## Purpose and basis",
    "",
    "- **What this report is for** — compare the book's actual experience with the pricing assumptions over the study window above, so the reviewer can decide which assumptions still stand and which warrant a re-rate. The charts carry the figures; the text carries the direction and what it means.",
    "- **Who it is for** — the pricing and experience-study actuary and anyone acting on their review. It is an internal experience investigation, not a statutory statement or an audit opinion.",
    "- **What is in scope** — actual-versus-expected claim incidence for the benefit lines above and the termination pattern of disabled claims. It is not a valuation, a re-pricing, or a profit test.",
    "- **What it was built from** — the aggregate fact sheet calculated from this bundle's own data and assumption tables; no policy- or claim-level detail appears anywhere in it, and reviewer-curated insights are labelled where they are used.",
    "",
    "## Read this first",
    "",
    "- Expected is priced cell by cell from the bundle's own assumption tables, so a line can genuinely sit off 1.000; it is not scaled to the claim targets here.",
    "- The four incidence lines are per policy person-years. The IP termination line is per disabled claim-year: its A/E is comparable with theirs, its rates are not.",
    "- Termination has no assumed basis in this bundle, so lapse is described and never compared to an assumption.",
    "- Narrowing the study window re-prices exposure over the selected years only, so a narrowed figure will not equal the bundle's published report summed over the same years.",
  ].join("\n");
}

export function chassisData(ctx) {
  const v = ctx.view;
  return [
    "## Data",
    "",
    `- **Source and identity** — one closed bundle \`${v.fingerprint}\`, its contents hashed \`${ctx.dataSha || "unhashed"}\`. The reviewer's knowledge base is bound to that same hash, so this document and the curation behind it describe the same bytes and nothing else. Study window: ${v.window}; experience lines: ${v.measure}.`,
    "- **What it contains** — annual actual claim counts by benefit, the exposure they ran against (per policy person-year; the IP termination line per disabled claim-year), and expected claims re-priced cell by cell from this bundle's own assumption tables. Where a factor cut is selected, the same three series recomputed per level of that factor.",
    `- **What it holds at report level only** — policy- and claim-level detail never leaves the calculation layer: it is not in the charts, not in the fact sheet given to the language model (that is ${ctx.facts} aggregate calculated lines), and not in this document. Every figure quoted anywhere here is an aggregate.`,
    "- **Data quality measured alongside** — years under the 30 policy-year cohort floor are excluded from shape and trend tests wherever enough years remain; exposure whose attained age or occupation fell outside the pricing tables is measured by the coverage check at pricing time; and no line is claimed as tested unless its claim count carries the credibility the methodology states.",
  ].join("\n");
}

export function chassisMethod(ctx) {
  if (!ctx.stats || !ctx.stats.banner) return "";
  const b = ctx.stats.banner;
  const k = ctx.knowledge;
  let review;
  if (k) {
    const statCount = k.entries.filter((e) => e.kind !== "llm").length;
    const llmCount = k.entries.filter((e) => e.kind === "llm").length;
    review = `- **What entered this report from the model** — nothing by itself. A model output or calculated finding is report content only once the reviewer has added it to the report knowledge base; this build carries ${statCount} calculated finding(s) and ${llmCount} model recommendation(s) the reviewer endorsed, each bound to this bundle's data hash and dated. Consensus entries are the model's own wording that repeated independent samplings agreed on, which the reviewer then signed. The deep dive writes only from this selection.`;
  } else {
    review = "- **What entered this report from the model** — nothing by itself; the knowledge base could not be opened for this build, so the sections fell back to the full calculated run, and that fallback is exactly what this line discloses.";
  }
  const threshold = fmtInt(ctx.threshold);
  return [
    "## Methodology",
    "",
    "### How the A/E is calculated",
    "",
    "- Expected claims are priced **cell by cell** — age × gender × occupation × year — as exposure × the rate this bundle's own assumption tables assign to the cell, summed up to each reported line. A/E is the line's actual claim count divided by that expected count over the same cells: **1.000 means experience exactly at the priced assumption**, and expected is never scaled to hit targets.",
    "- Incidence lines count claims per policy person-year; the IP termination line counts terminations per disabled claim-year. The ratios are comparable across the two; the underlying rates are not.",
    "",
    "### The statistical model behind each claim",
    "",
    `- **Level** — a Poisson deviance test of A/E = 1 on the line's claims, divided by the line's own measured overdispersion (raw claim counts scatter more than Poisson alone, and pretending otherwise would manufacture significance), with a Byar interval widened to the same dispersion. A verdict is issued only when test and interval agree; **MATERIAL** means p below α/10 with α = ${g4(b.alpha)} (${g4(b.confidence_level * 100)}% confidence).`,
    "- **Shape** — five candidate shapes (constant, linear drift, a step at one year, a block, and a level carrying free year-to-year noise) scored by penalised likelihood, and the winner judged against hundreds of shapeless lines simulated from that line's own data — so searching for a break year is paid for inside the calibration rather than hidden from it.",
    "- **Break and trend** — a break search is an exhaustive single-split likelihood-ratio test across the year grid, dispersion-adjusted, with its rival splits and a leave-one-year-out sensitivity disclosed beside it; the robust trend figure is a Theil–Sen slope corroborated by Mann–Kendall.",
    "- **Termination recovery** — per-diagnosis Poisson deviance of observed recovery against the assumed recovery curves, with Bonferroni-adjusted p-values shown because every diagnosis screened is a chance to find a worst one.",
    `- **Multiplicity and credibility** — every search is counted in full: **${fmtInt(b.tests_run)} tests** were run for this view, of which about ${g4(b.expected_by_chance)} would appear by chance even if every assumption were exactly right. A line is fully credible from about ${threshold} claims; below that a result is measured and described, not claimed.`,
    "",
    "### How the language model was fed",
    "",
    `- The model never sees the raw data. Its entire numeric world is the fact sheet — ${ctx.facts} aggregate calculated lines — and for each section only the lines matching that section's question and citations are attached; the lines that were dropped are recorded in the section's provenance footer.`,
    "- The model calculates nothing and quotes nothing from memory: every number it writes is checked mechanically against the evidence it was given before the draft is kept, and each section's footer records the model, the token count, what was retrieved, and whether any figure failed that check. The exact prompt behind every model-written section is printed in this document's appendix.",
    review,
  ].join("\n");
}

export function chassisCharts() {
  // Adaptation (documented): the browser download carries no figure files — the charts
  // are drawn live on the dashboard's own pages — so this states that instead of
  // pointing at figures/ beside the file.
  return [
    "## Charts",
    "",
    "_No chart files travel with this download. The A/E paths and factor-cut charts are drawn live on the dashboard's own pages from the same calculated frames._",
  ].join("\n");
}

export function chassisAppendix(ctx) {
  if (!ctx.stats || !ctx.stats.banner) return "";
  const b = ctx.stats.banner;
  const curated = ctx.knowledge !== null;
  const known = curated
    ? ctx.stats.findings.filter((f) => ctx.knowledge.stat.includes(f.id))
    : ctx.stats.findings;
  const kindText = { test: "tested", descriptive: "measured, not tested", caveat: "a statement about the evidence" };
  const lines = ["## Appendix — methods and provenance", "", "### Methods used", ""];
  const seen = new Map();
  for (const f of known) if (!seen.has(f.detector)) seen.set(f.detector, f.method);
  for (const [detector, method] of [...seen.entries()].sort()) lines.push(`- **${detector}** — ${method || "no method recorded"}`);
  lines.push("", "### How these results should be read", "");
  lines.push(`- Significance level **α = ${g4(b.alpha)}** (${g4(b.confidence_level * 100)}% confidence). MATERIAL means p below α/10 = ${g4(b.alpha / 10)}.`);
  lines.push(`- **${fmtInt(b.tests_run)} tests** were run for this view. A book matching its assumption exactly would still produce about ${g4(b.expected_by_chance)} of these by chance alone.`);
  lines.push("- Not every result is a hypothesis test. Findings marked *measured, not tested* have no p-value; those marked *a statement about the evidence* describe how much the other findings can be relied on.");
  lines.push("", "### Findings, with the kind of claim each is making", "");
  if (curated) lines.push("_Only the findings added to the report knowledge base are listed. The screen calculated the full run behind this view; the counts are in the provenance footer._", "");
  lines.push("| Finding | Kind | Severity | Size | Headline |", "|---|---|---|---|---|");
  for (const f of known) {
    lines.push(`| \`${f.id}\` | ${kindText[f.kind] || f.kind} | ${f.finalSeverity || f.severity} | ${sizeLine(f.size) || "—"} | ${String(f.headline || "").replace(/\|/g, "/")} |`);
  }
  lines.push("", "### Detectors run", "", (b.detectors_run || []).join(", ") || "none", "");
  lines.push(`Cache key \`${b.key}\` · calculated ${b.created} · ${Math.round(b.duration_ms || 0)} ms`);
  const errors = b.detector_errors || {};
  if (Object.keys(errors).length) {
    lines.push("", "### Detector failures", "");
    for (const [d, m] of Object.entries(errors)) lines.push(`- \`${d}\` — ${m}`);
  }
  // The python s90_appendix embeds footer(ctx) here AND build_prompted appends it
  // again — the live Streamlit document prints the provenance footer twice.
  // Reproduced deliberately so the browser download matches it byte-for-byte.
  lines.push("", footer(ctx));
  return lines.join("\n");
}

export function footer(ctx) {
  const b = (ctx.stats && ctx.stats.banner) || {};
  const lines = ["---", "", `- **Bundle fingerprint**: \`${ctx.view.fingerprint || "unknown"}\``];
  lines.push(`- **View**: ${ctx.view.measure} · ${ctx.view.factor} · ${ctx.view.window} · ${ctx.view.confidence}`);
  if (ctx.stats) {
    const c = b.counts || {};
    lines.push(`- **Statistics**: ${ctx.stats.findings.length} findings (${c.material || 0} material, ${c.watch || 0} watch) across ${(b.detectors_run || []).length || ctx.stats.detectorsRun || 0} deterministic detectors`);
  }
  if (ctx.knowledge !== null) {
    lines.push(`- **Report knowledge base**: this document is written only from the insights added to the knowledge base — ${ctx.knowledge.stat.length} calculated finding(s) and ${ctx.knowledge.llm.length} model recommendation(s), curated by the reviewer from the ${ctx.stats ? ctx.stats.findings.length : 0} findings this view calculated.`);
    if (ctx.dataSha) lines.push(`- **Data snapshot**: the curation above belongs to these exact bytes (content \`${ctx.dataSha}\`) — change the data and the knowledge base starts fresh against the new one.`);
  }
  lines.push(`- **Fact sheet**: ${ctx.facts} aggregate lines; no policy- or claim-level data`);
  lines.push(`- **Model**: ${ctx.modelNote || "not used"}`);
  lines.push("- Deterministic findings were calculated by the dashboard's own statistical screen and reproduce under rerun. Model commentary, where present, is machine-generated and was not independently verified.");
  lines.push(`- Generated ${ctx.generated}`);
  return lines.join("\n");
}

export function buildPrompted(ctx, entries, promptsUsed, curated = []) {
  const blocks = [chassisScope(ctx)];
  let anchored = false;
  entries.forEach((entry, i) => {
    let body = (entry.body || "").trim();
    if (curated.length && entry.id === "deep_dive") {
      const missed = curated.filter((e) => !insightCaptured(body, e));
      if (missed.length) {
        body += "\n\n**Recorded insights, added here exactly as filed** (the model-written text above did not carry them):\n\n"
          + missed.map((e) => `- ${e.kind === "stat" ? "📊" : "🤖"} **${e.subject || e.ref}** — ${e.headline}  \n  _${e.kind} · ref \`${e.ref}\` · recorded ${String(e.created).slice(0, 10)}_`).join("\n");
      }
    }
    body = body.replace(/^## (?!#)/gm, "### ");
    const title = entry.title || entry.id;
    const heading = /^\d+\.\s/.test(title || "") ? title : `${i + 1}. ${title}`;
    let text = `## ${heading}\n\n> ⚠ Model-generated section — written from the prompt in the appendix; figures were machine-checked against the fact sheet, not independently verified.\n\n${body}`;
    const prov = (entry.provenance || "").trim();
    blocks.push(text + (prov ? `\n\n_${prov}_` : ""));
    if (entry.id === "executive_summary") {
      const parts = [chassisData(ctx), chassisMethod(ctx)].filter(Boolean);
      blocks.push(...parts);
      anchored = true;
    }
  });
  if (!anchored) blocks.splice(1, 0, chassisData(ctx), chassisMethod(ctx));
  const charts = chassisCharts();
  if (charts) blocks.push(charts);
  const appendix = chassisAppendix(ctx);
  if (appendix) blocks.push(appendix);
  if (promptsUsed.length) {
    const lines = ["## Appendix — section prompts used", "", "Each model-written section above was produced by asking the model the prompt below against the fact sheet the statistical screen computed.", ""];
    for (const p of promptsUsed) { lines.push(`**${p.title}**`, "", `> ${p.prompt}`, ""); }
    blocks.push(lines.join("\n").trim());
  }
  blocks.push(footer(ctx));
  return blocks.filter(Boolean).join("\n\n").trim() + "\n";
}

// ---------------------------------------------------------------- report hashing
// Lives in reporthash.js so it is importable in Node (this module pulls in React and
// localStorage). Re-exported here so existing import sites are unchanged.
export { sha256Hex, finalizeReport } from "./reporthash.js";

// Append-only build ledger: the trace from a report back to its data and inputs.
export function recordBuild(entry) {
  const l = loadJSON(REPORTS_KEY, []) || [];
  l.push(entry);
  saveJSON(REPORTS_KEY, l.slice(-50));
}
export function builds() { return (loadJSON(REPORTS_KEY, []) || []).slice().reverse(); }
export function forgetBuilds() { saveJSON(REPORTS_KEY, []); }

// ------------------------------------------------- the ONE saved report per data snapshot
// By user rule: a data snapshot has at most one report — save it, replace it, or
// it has none — and the saved record hashes every input that produced it: the
// data bytes, the calculated statistical screen, every recorded LLM
// recommendation, every saved insight, and every section prompt and body. The
// audit trail shows exactly that record, so "no report" and "this report" are
// the only states a reviewer can ever see.
export const SAVED_KEY = "eid.savedreport";

export function savedReport(dataSha) {
  if (!dataSha) return null;
  const m = loadJSON(SAVED_KEY, {}) || {};
  return m[dataSha] || null;
}

export async function saveReport(dataSha, rec) {
  const m = loadJSON(SAVED_KEY, {}) || {};
  const prev = m[dataSha] || null;
  rec.replaces = prev ? { sha256: prev.sha256, saved_at: prev.saved_at } : null;
  m[dataSha] = rec;
  saveJSON(SAVED_KEY, m);
  return rec;
}

export function removeReport(dataSha) {
  const m = loadJSON(SAVED_KEY, {}) || {};
  if (!m[dataSha]) return false;
  delete m[dataSha];
  saveJSON(SAVED_KEY, m);
  return true;
}

/** Hash everything the saved report must answer for. Every hash is SHA-256 over
 *  a canonical JSON of exactly the fields named, so re-computation is checkable. */
export async function reportInputsHashes({ store, dataSha, fingerprint, included, drafts, kbEntries, recsRaw }) {
  const stats = store.stats;
  const statsDigest = stats
    ? JSON.stringify((stats.findings || []).map((f) => [f.id, f.found ? 1 : 0, f.severity, f.headline]))
    : "";
  let recs = null;
  try { recs = recsRaw ? JSON.parse(recsRaw) : null; } catch { recs = null; }
  const recsText = recs
    ? JSON.stringify((recs.runs || []).map((r) => ({ ok: !!r.ok, recs: r.recommendations || null })))
    : "";
  const insights = [];
  for (const e of kbEntries || []) {
    insights.push({
      kind: e.kind, ref: e.ref, subject: e.subject || "", headline: e.headline || "",
      sha: await sha256Hex(JSON.stringify({ kind: e.kind, ref: e.ref, subject: e.subject || "",
        headline: e.headline || "", matches: e.matches || "", created: e.created })),
    });
  }
  const sections = [];
  for (const s of included || []) {
    const d = (drafts || {})[s.section_id];
    sections.push({
      id: s.section_id, title: s.title,
      prompt_sha: promptSha(s.title, s.prompt),
      body_sha: d && d.body ? await sha256Hex(d.body) : "",
      model: d && d.diag ? d.diag.model : "",
    });
  }
  return {
    data: { data_sha: dataSha, fingerprint: fingerprint || "" },
    stats: {
      key: stats ? stats.key || stats.reportKey || "" : "",
      sha: await sha256Hex(statsDigest),
      n_findings: stats && stats.findings ? stats.findings.length : 0,
    },
    recommendations: recs ? {
      samplings: (recs.meta && recs.meta.samplings) || 0,
      answered: (recs.meta && recs.meta.answered) || 0,
      signature: JSON.stringify((recs.meta && recs.meta.signature) || null),
      sha: await sha256Hex(recsText),
    } : null,
    insights, sections,
  };
}
