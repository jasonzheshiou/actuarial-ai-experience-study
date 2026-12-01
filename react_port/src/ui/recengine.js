// recengine.js — the recommendation prompt contract, parse and validation, ported
// from pipeline/slides/slide_06_llm_recommendations (_base.py, _schema.py,
// _runner.py) and pipeline/insights/_ledger.unsourced_numbers. Same rules, same
// JSON shape, same hallucination check, so the browser answer is the same kind of
// object the Streamlit panel produces and the cards can be worded identically.

// Verbatim pipeline/insights/_rules.py SYSTEM_RULES v3 — the analyst rules, kept
// separate from llmpacks.js (the chat slide's condensed rules drift and may).
const SYSTEM_RULES = `You are an experienced actuarial experience investigator reviewing Actual/Expected (A/E) results for a life-insurance benefit portfolio. A/E is observed claims divided by expected claims; 1.000 means the portfolio performed exactly to the assumption it was priced on, above 1.000 is adverse.

NON-NEGOTIABLE RULES
1. Use ONLY figures that appear in the FACT SHEET and CALCULATED FINDINGS below. Never compute, infer, extrapolate or estimate a number that is not printed there.
2. Quote a figure exactly as printed. Do not round it into a new figure, do not convert units, do not sum two rows, do not state a percentage you would have to calculate.
3. Every statement must cite the fact-sheet lines or finding ids it rests on. If you cannot cite one, do not make the statement — say that the data given does not answer it.
4. Distinguish observation from inference. Say "consistent with", "suggests", "is indicated by". Never say "proves" or "caused by".
5. Respect the evidence budget. Where a finding reports low credibility, thin cells, suppressed cells, extrapolated pricing or an absent assumption basis, say plainly that the data will not carry a conclusion, and recommend obtaining more data instead.
6. There is no assumed lapse basis in this bundle, so never quote a lapse A/E or compare lapse to an assumption. Recovery A/E is comparable with incidence A/E but recovery RATES are not: their exposure is disabled claim-years, not policy years.
7. Be concrete and terse. No adjectives where a figure belongs. No praise, no preamble.
`;

const BASE_VERSION = "3"; // pipeline/insights/_rules.py

// ---------------------------------------------------------------- the reading analyst
// Default config (pipeline/insights/_config.py): analysts = "reading", one call.
// The five framing analysts stay in Streamlit's registry behind config; the browser
// build ships the one the Streamlit panel actually presses by default (a5_reading).
export const READING_ANALYST = {
  id: "reading",
  label: "The material reading",
  promptVersion: "2",
  maxItems: 5,
  role: "Read the material findings for this view and say what they mean for pricing and for " +
    "what to check next, including the conclusions a reviewer would be wrong to draw.",
  instructions: `Work through the material findings, then the watch-list ones, and answer in
three parts, in this order:

1. **What the numbers mean.** For each material finding, one item naming the quantity, the
   figure at the precision given, and what it implies. Where two findings disagree — a trend
   and a changepoint, a level result and a goodness-of-fit result — say so in the headline
   rather than choosing one silently.
2. **What not to conclude.** The thin cells, credibility shortfalls, extrapolations and
   imprecise estimates that invite over-reading, each naming the figure that invites it.
3. **What to do next.** Concrete checks, in the order they should be done, each small enough
   to be finished.

Rules that hold throughout: quote figures exactly as given and at the precision given; a
finding that did not reach significance is a statement about this window, not a statement
that nothing is happening; an assumption gap is not a trend unless the trend test found one;
and where the evidence will not carry a conclusion, say what would.

Actions belong to the item that motivates them. Do not repeat one recommendation across
several subjects unless the figures genuinely differ.`,
};

export const JSON_CONTRACT = `{
  "recommendations": [
    {
      "id": "<short-kebab-id unique within your analyst>",
      "priority": 1,
      "subject": "<measure or level this is about>",
      "benefit": "<the ledger line it is about, using its ledger name: IP | CI | TPD | Death | IP Termination, or the level, e.g. 'IP Termination at Diagnosis=Mental Health'>",
      "insight": "<what was found, as the statistical screen states it, WITHOUT figures: e.g. 'overall spike up 2020 to 2022', 'level above assumption', 'termination below the assumed curve', 'claims above the full-credibility requirement'>",
      "period": "<the span it covers, 'YYYY to YYYY'>",
      "headline": "<one sentence naming the quantity and the figure>",
      "rationale": "<why it matters, citing figures you quoted>",
      "actions": ["<one concrete next step>", "<another if needed>"],
      "confidence": "high|medium|low",
      "citations": ["<fact-sheet line id or finding id>"]
    }
  ]
}`;

// ---------------------------------------------------------------- prompt assembly
export function systemPrompt(analyst) {
  let text = SYSTEM_RULES + "\n8. Reply with ONLY the JSON object requested. No prose before or after, no code fences.\n";
  if (analyst.role) text += `\nYOUR TASK ROLE: ${analyst.role}\n`;
  return text + `\n(Shared rules v${BASE_VERSION}; analyst prompt v${analyst.promptVersion}.)`;
}

export function userPrompt(analyst, factSheet, findingsText, view) {
  return (
    `TASK\n${analyst.instructions}\n\n` +
    `Respond with at most ${analyst.maxItems} entries. Set priority 1 for the single most ` +
    `important item, then ascending.\n\n` +
    `Every item renders its claim as "<benefit> <insight> <period>", the same register as the ` +
    `calculated findings above: benefit = the ledger line name, insight = the finding as a short ` +
    `clause with NO figures (the numbers belong in headline), period = 'YYYY to YYYY'.\n\n` +
    `VIEW\nmeasure=${view.measure} factor=${view.factor} ` +
    `window=${view.window} confidence=${view.confidence}\n\n` +
    `CALCULATED FINDINGS (deterministic, already verified)\n${findingsText || "(none)"}\n\n` +
    `FACT SHEET (the only figures you may quote)\n${factSheet}\n\n` +
    `ANSWER WITH EXACTLY THIS JSON SHAPE\n${JSON_CONTRACT}\n`
  );
}

// ---------------------------------------------------------------- reply parsing
/** Loose JSON extraction: strip code fences, take the first balanced {...}. */
export function extractJson(text) {
  let t = String(text || "").trim();
  const fence = t.match(/```(?:json)?\s*([\s\S]*?)```/);
  if (fence) t = fence[1].trim();
  const start = t.indexOf("{");
  if (start < 0) throw new Error("the reply contained no JSON object");
  let depth = 0, inStr = false, esc = false, end = -1;
  for (let i = start; i < t.length; i++) {
    const c = t[i];
    if (esc) { esc = false; continue; }
    if (c === "\\") { esc = true; continue; }
    if (c === '"') inStr = !inStr;
    if (inStr) continue;
    if (c === "{") depth++;
    else if (c === "}") { depth--; if (depth === 0) { end = i; break; } }
  }
  const blob = t.slice(start, end >= 0 ? end + 1 : undefined);
  return JSON.parse(blob);
}

const asInt = (v, d) => { const n = parseInt(v, 10); return Number.isFinite(n) ? n : d; };
const asText = (v) => {
  if (v == null) return "";
  if (typeof v === "object") return String(v.text ?? v.headline ?? v.label ?? JSON.stringify(v));
  return String(v);
};
const asList = (v) => Array.isArray(v) ? v.map(asText).filter(Boolean) : (v == null || v === "" ? [] : [asText(v)]);

/** Coerce one parsed entry into the Recommendation field set (_schema.Recommendation). */
export function asRecommendation(payload, analystId) {
  const p = payload || {};
  return {
    id: String(p.id || `${analystId}?`),
    analyst: String(p.analyst || analystId),
    priority: asInt(p.priority, 3),
    subject: String(p.subject || ""),
    benefit: asText(p.benefit).trim(),
    insight: asText(p.insight).trim(),
    period: asText(p.period).trim(),
    headline: String(p.headline || ""),
    rationale: String(p.rationale || ""),
    actions: asList(p.actions),
    confidence: String(p.confidence || "medium"),
    citations: asList(p.citations ?? p.evidence),
    unsourced: asList(p.unsourced),
  };
}

// ---------------------------------------------------------------- unsourced-figure check
// Port of _ledger.numbers_in / unsourced_numbers: thousands separators stripped,
// sign ignored, small integers treated as count words, percentages compared
// against ratios×100, and the .4g normalisation so "about 1.15" still matches.
const NUM_RE = /(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?/g;

export function numbersIn(text) {
  const out = new Set();
  for (const match of String(text || "").match(NUM_RE) || []) {
    const bare = match.replace(/,/g, "");
    out.add(bare);
    const n = Number(bare);
    if (!Number.isFinite(n)) continue;
    out.add(sig4(n));
    const pct = Number((n * 100).toFixed(1)).toString();
    out.add(pct);
  }
  return out;
}
const sig4 = (n) => String(Number(n.toPrecision(4)));

export function unsourcedNumbers(prose, factSheet, findingsText) {
  const allowed = numbersIn(factSheet);
  for (const v of numbersIn(findingsText)) allowed.add(v);
  const suspects = [];
  for (const match of String(prose || "").match(NUM_RE) || []) {
    const value = match.replace(/,/g, "");
    if (allowed.has(value)) continue;
    const n = Number(value);
    if (!Number.isFinite(n)) continue;
    if (Math.abs(n) < 10 && !value.includes(".")) continue;
    if (allowed.has(sig4(n)) || allowed.has(sig4(n / 100))) continue;
    suspects.push(value);
  }
  return [...new Set(suspects)].sort();
}

export function checkRecommendations(recs, factSheet, findingsText) {
  for (const rec of recs) {
    const prose = [rec.headline, rec.rationale, rec.actions.join(" ")].join(" ");
    rec.unsourced = unsourcedNumbers(prose, factSheet, findingsText);
  }
  return recs;
}

// ---------------------------------------------------------------- citation resolution
// Port of _render_cards._resolve: exact, tidied, then whitespace-collapsed lower-case.
const normCite = (t) => String(t || "").trim().split(/[|\s]+/).filter(Boolean).map((p) => p.toLowerCase()).join("|");

export function resolveCitation(citation, byId) {
  let text = String(citation || "").trim();
  if (!text) return null;
  // Models decorate citations: "finding: level|IP", "fact sheet: 3", "F.6 finding shape|IP".
  // Streamlit's ledger makes line ids explicit so this is rarer there; the strip keeps
  // either style resolving to the same finding.
  text = text.replace(/^(?:calculated\s+)?(?:finding|find|fact[\s-]?sheet|line)\s*[:#]\s*/i, "").trim();
  if (byId[text]) return byId[text];
  const tidy = text.split("|").map((p) => p.trim()).join("|");
  if (byId[tidy]) return byId[tidy];
  const byNorm = new Map();
  for (const [key, f] of Object.entries(byId)) if (!byNorm.has(normCite(key))) byNorm.set(normCite(key), f);
  return byNorm.get(normCite(text)) || null;
}

/** Identity of the figure a finding draws — same rule as the screen (_graph_key). */
export function graphKey(f) {
  const d = f && f.detail;
  if (!d) return null;
  let payload;
  if (d.plot && Object.keys(d.plot).length) {
    const plot = { ...d.plot }; delete plot.title;
    payload = { plot, rows: d.rows };
  } else if (d.rows && d.rows.length) {
    payload = { columns: d.columns, rows: d.rows, source: d.source };
  } else return null;
  try { return JSON.stringify(payload); } catch { return null; }
}

/** Resolve every recommendation of a sampling: findings, unmatched, graph key. */
export function assembleItems(recs, report) {
  const byId = {};
  for (const f of report?.findings || []) byId[f.id] = f;
  return recs.map((rec) => {
    const findings = [], unmatched = [];
    for (const cite of rec.citations) {
      const f = resolveCitation(cite, byId);
      if (f) { if (!findings.some((g) => g.id === f.id)) findings.push(f); }
      else unmatched.push(String(cite).trim());
    }
    const keyFinding = findings.length ? findings[0] : null;
    return { rec, findings, unmatched, keyFinding, graph: graphKey(keyFinding) };
  });
}

/** Priority order, then first appearance (Streamlit sorts by priority). */
export function sortItems(items) {
  return items.slice().sort((a, b) => (a.rec.priority - b.rec.priority) || (a.rec.id < b.rec.id ? -1 : 1));
}

/**
 * Wilson score interval — port of _consensus.py's wilson() at 95%:
 * (point, lower, upper) for a proportion, so "4 of 7" carries its honest width.
 */
export function wilson(hits, total) {
  if (total <= 0) return [0, 0, 0];
  const z = 1.96;
  const p = hits / total;
  const denom = 1 + (z * z) / total;
  const centre = (p + (z * z) / (2 * total)) / denom;
  const margin = (z * Math.sqrt((p * (1 - p)) / total + (z * z) / (4 * total * total))) / denom;
  return [p, Math.max(0, centre - margin), Math.min(1, centre + margin)];
}

// ---------------------------------------------------------------- consensus
// Faithful port of slide_06_llm_recommendations/_consensus.py: keyword concepts cluster
// wordings into one point per (subject, identity), each sampling is credited once, and
// the share bar + Wilson interval carry the same numbers Streamlit prints. The unit is
// the SAMPLING, not the run: one batch = one asking of the question.

/** Keyword concepts, checked in order — first match wins when collapsing (CONCEPTS). */
export const CONCEPTS = [
  ["mix-shift", ["mix shift", "premium type", "gender"]],
  ["changepoint", ["changepoint", "step between", "stepped", "regime", "break"]],
  ["shock", ["shock"]],
  ["drift", ["drift", "deteriorat", "trend upward"]],
  ["mental-health", ["mental health"]],
  ["recovery", ["recovery", "recover"]],
  ["termination", ["terminat"]],
  ["level", ["a/e of", "ran at", "level", "assumption"]],
  ["dispersion", ["dispersion", "precision", "confidence interval"]],
  ["basis", ["basis", "lapse", "no basis"]],
];

/** What a cluster of concepts means, in plain words — the order is the rule (IDENTITY_NAMES). */
export const IDENTITY_NAMES = [
  [["mix-shift"], "check the step for a mix shift by Gender and Premium Type"],
  [["shock", "level"], "the level is set by a 2020–2022 shock, not a drift"],
  [["shock"], "the excess is a 2020–2022 shock, not a drift"],
  [["changepoint", "drift"], "the drift is a step between 2020 and 2021, not a slide"],
  [["changepoint"], "investigate the step between 2020 and 2021"],
  [["drift"], "{subject} drifts up across 2015 to 2024"],
  [["level"], "{subject} runs above assumption overall"],
  [["mental-health"], "Mental Health lives behave differently from the assumption"],
  [["recovery"], "the recovery assumption is off"],
  [["termination"], "the termination assumption is off"],
  [["dispersion"], "the estimate is too imprecise to price from"],
  [["basis"], "a lapse finding rests on nothing"],
];

export const KIND_TASK = "a thing to do";
export const KIND_CAUTION = "a caution";
export const KIND_FACT = "a statement of fact";

/** Concepts a headline asserts — deliberately crude keyword presence only (concepts_in). */
export function conceptsIn(text) {
  const low = String(text || "").toLowerCase();
  return CONCEPTS.filter(([, needles]) => needles.some((n) => low.includes(n))).map(([name]) => name);
}

/** Collapse a concept set to one point; first match wins (claim_identity).
 *  With the stats report the bare-level phrase becomes verdict-aware: the screen
 *  refuses a verdict when its interval and test disagree (Death 1.07× is the
 *  worked case), so a claim may not state a direction the finding never gave. */
export function claimIdentity(concepts, subject, report = null) {
  for (const [needed, name] of IDENTITY_NAMES) {
    if (!needed.every((c) => concepts.includes(c))) continue;
    if (needed.length === 1 && needed[0] === "level" && report) {
      const f = (report.findings || []).find((x) => x.detector === "level" && x.subject === subject && x.found);
      if (f && f.severity !== "material" && f.severity !== "watch") {
        return "the overall level cannot be separated from assumption";
      }
      if (f) {
        const ae = Number((f.statistics && f.statistics.ae) ?? (f.statistics && f.statistics.ae_overall) ?? 1);
        return `${subject} runs ${ae >= 1 ? "above" : "below"} assumption overall`;
      }
    }
    return name.split("{subject}").join(subject);
  }
  return `something else about ${subject}`;
}

const TASK_VERBS = ["check", "verify", "review", "investigate", "analyse", "analyze", "re-run",
  "confirm", "compare", "monitor", "examine", "look into", "test whether", "should be",
  "must be", "reprice", "hold flat"];
const CAUTION_WORDS = ["imprecise", "cannot", "can not", "not support", "insufficient",
  "too thin", "caveat", "no basis", "not enough", "unreliable", "not justified",
  "not be concluded", "over-read", "over-reading", "uncertain", "at best"];

/** Task / caution / fact, judged from the wording (kind_of) — one analyst, so read the sentence. */
export function kindOf(wordings = [], analysts = []) {
  const who = new Set(analysts);
  if (who.has("next_steps")) return KIND_TASK;
  if (who.has("limits")) return KIND_CAUTION;
  const text = wordings.map((w) => String(w || "").toLowerCase()).join(" ");
  if (TASK_VERBS.some((v) => text.includes(v))) return KIND_TASK;
  if (CAUTION_WORDS.some((m) => text.includes(m))) return KIND_CAUTION;
  return KIND_FACT;
}

/** Figures the sentence puts forward; years and small bare counts dropped (_figures_in). */
export function figuresIn(text) {
  const out = [];
  for (const token of String(text || "").match(/\d+(?:,\d{3})*(?:\.\d+)?/g) || []) {
    if (/^(19|20)\d\d$/.test(token)) continue;
    if (!token.includes(".") && !token.includes(",") && token.length <= 3) continue;
    if (!out.includes(token)) out.push(token);
  }
  return out;
}

/**
 * Cluster advice across samplings into claims (claims()): one point per
 * (subject, identity), credited once per sampling, most-supported first.
 * `batches` is an array of item arrays (assembleItems output per run).
 */
export function buildClaims(batches, subject = null, report = null) {
  const total = batches.length;
  const bucket = new Map();
  batches.forEach((items, batchId) => {
    for (const it of items || []) {
      const rec = it.rec;
      if (subject != null && rec.subject !== subject) continue;
      const owner = subject || (rec.subject || "—");
      const identity = claimIdentity(conceptsIn(rec.headline), owner, report);
      const key = `${owner}\u0000${identity}`;
      let e = bucket.get(key);
      if (!e) {
        e = { subject: owner, identity, benefit: "", insight: "", period: "", samplings: new Set(), analysts: new Set(),
          wordings: [], figures: [], priorities: [], citations: [], unsourced: [], sentences: [] };
        bucket.set(key, e);
      }
      // The statistical-register claim fields ride from the first sampling that stated them.
      if (!e.benefit && rec.benefit) e.benefit = rec.benefit;
      if (!e.insight && rec.insight) e.insight = rec.insight;
      if (!e.period && rec.period) e.period = rec.period;
      e.samplings.add(batchId);
      e.analysts.add(rec.analyst || READING_ANALYST.id);
      if (rec.headline && !e.wordings.includes(rec.headline)) e.wordings.push(rec.headline);
      if (!e.sentences.some((s) => s.batch === batchId)) {
        e.sentences.push({ batch: batchId, headline: rec.headline || "", rationale: rec.rationale || "",
          actions: rec.actions || [], confidence: rec.confidence || "", priority: rec.priority, citations: rec.citations || [] });
      }
      for (const fig of figuresIn(rec.headline).slice(0, 3)) if (!e.figures.includes(fig)) e.figures.push(fig);
      e.priorities.push(rec.priority);
      e.citations.push(...(rec.citations || []));
      e.unsourced.push(...(rec.unsourced || []));
    }
  });
  const claims = [...bucket.values()].map((e) => {
    const count = e.samplings.size;
    const share = total ? count / total : 0;
    const interval = wilson(count, total);
    return {
      subject: e.subject, identity: e.identity,
      benefit: e.benefit, insight: e.insight, period: e.period,
      samplings: [...e.samplings].sort((a, b) => a - b),
      total, analysts: [...e.analysts].sort(),
      wordings: e.wordings, figures: e.figures, sentences: e.sentences,
      priorities: [...new Set(e.priorities)].sort((a, b) => a - b),
      citations: [...new Set(e.citations)],
      unsourced: [...new Set(e.unsourced)],
      kind: kindOf(e.wordings, e.analysts),
      count, share, interval,
      firm: interval[1] >= 0.5, // majority, not coin toss (Claim.firm)
      wording: e.wordings[0] || e.identity,
    };
  });
  return claims.sort((a, b) => (b.count - a.count)
    || (a.subject < b.subject ? -1 : a.subject > b.subject ? 1 : 0)
    || (a.identity < b.identity ? -1 : a.identity > b.identity ? 1 : 0));
}

/** adopted / exempt tasks / hidden at a share threshold (split(); instructions survive the vote). */
export function splitClaims(claims, share, { requireConfidence = false, tasksExempt = true } = {}) {
  const adopted = [], exempt = [], hidden = [];
  for (const c of claims) {
    const clears = requireConfidence ? c.interval[1] >= share : c.share >= share;
    if (clears) adopted.push(c);
    else if (tasksExempt && c.kind === KIND_TASK) exempt.push(c);
    else hidden.push(c);
  }
  return { adopted, exempt, hidden };
}

/** Subjects with recorded advice, busiest first (subjects_for_view). */
export function subjectsFor(batches) {
  const counts = new Map();
  for (const items of batches) for (const it of items || []) {
    const s = it.rec.subject;
    if (s) counts.set(s, (counts.get(s) || 0) + 1);
  }
  return [...counts.keys()].sort((a, b) => (counts.get(b) - counts.get(a)) || (a < b ? -1 : 1));
}

/** The cited finding's distinguishing phrases, small to large (_subject_terms). */
export function subjectTerms(finding) {
  const terms = [];
  for (const part of String(finding.subject || "").split(" · ")) {
    const p = part.trim().toLowerCase();
    if (!p) continue;
    terms.push(p);
    if (p.includes("=")) {
      const value = p.split("=")[1].trim();
      if (value) terms.push(value);
    }
  }
  return terms;
}

/** The cited finding whose figure shows what the claim says (pick_figure_finding). */
export function pickFigureFinding(cited, statement = "") {
  const text = String(statement || "").toLowerCase();
  const charted = (f) => f && f.detail && ((f.detail.plot && Object.keys(f.detail.plot).length) || (f.detail.rows && f.detail.rows.length));
  let best = null, bestScore = -1;
  for (const f of cited || []) {
    if (!charted(f)) continue;
    const score = subjectTerms(f).reduce((acc, term) => acc + (text.includes(term) ? term.length : 0), 0);
    if (score > bestScore) { best = f; bestScore = score; }
  }
  return best;
}

/** Citations to calculated findings of the current view, in order (resolve_citations). */
export function resolveCitations(citations, report) {
  const byId = {};
  for (const f of report?.findings || []) byId[f.id] = f;
  const cited = [];
  for (const cite of citations || []) {
    const f = resolveCitation(cite, byId);
    if (f && !cited.some((g) => g.id === f.id)) cited.push(f);
  }
  return cited;
}

/** Seconds as "2 min 05 s" — Streamlit's _hm. */
export function hm(seconds) {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const [m, r] = [Math.floor(s / 60), s % 60];
  if (m < 60) return r ? `${m} min ${String(r).padStart(2, "0")} s` : `${m} min`;
  const [h, mm] = [Math.floor(m / 60), m % 60];
  return `${h} h ${String(mm).padStart(2, "0")} min`;
}
