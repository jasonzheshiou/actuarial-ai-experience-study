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
  promptVersion: "1",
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
  const text = String(citation || "").trim();
  if (!text) return null;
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

/**
 * Consensus across samplings — adapted from _consensus.py's concept matching to a
 * citation/identity key: same finding ids (or same leading headline words when
 * nothing resolved) means the same point. With one sampling every claim is "1 of 1".
 */
export function consensusGroups(perSampling) {
  const groups = [];
  const byKey = new Map();
  perSampling.forEach((items, samplingIndex) => {
    const seen = new Set();
    for (const item of items) {
      const rec = item.rec;
      const key = (item.findings.length
        ? item.findings.map((f) => f.id).sort().join("+")
        : rec.headline.toLowerCase().replace(/[^a-z0-9 ]/g, "").split(/\s+/).slice(0, 6).join(" "))
        + "|" + rec.subject.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      if (!byKey.has(key)) {
        const g = { key, count: 0, total: perSampling.length, item, samplings: [] };
        byKey.set(key, g); groups.push(g);
      }
      const g = byKey.get(key);
      g.count += 1; g.samplings.push(samplingIndex);
    }
  });
  return groups.sort((a, b) =>
    (a.item.rec.priority - b.item.rec.priority) || (b.count - a.count));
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
