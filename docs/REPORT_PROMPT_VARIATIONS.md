# Report Builder — Section Prompt Variations (for review)

**Status: proposals only — nothing applied.** Each variation is a complete, paste-ready replacement for a section prompt in the Report Builder section editor. To try one: paste it into the section's prompt box, press **Generate** on that section, then Build. Saving a new prompt marks the old draft stale — Build will refuse it until regenerated (full-depth regeneration ≈ 4–5 min/section).

Diagnosis this set is built on: the current prompts produce competent but flat output — no governing thought, no "so what" per paragraph, hedged middles, numbers without anchors. The variations below force the communication moves that fix that, borrowed from the sources listed next.

## Sources mined

| Source | What it contributes |
|---|---|
| [infometa analytics-reporting skill](https://www.skillsdirectory.com/skills/infometa-analytics-reporting) | answer-first report spine; exec summary = 2–4 **bold-topic-sentence bullets**; "start major segments with the takeaway, not setup prose"; pair every important number with a plain-English interpretation; every claim gets a validation note; close with a recommended next step |
| [Pyramid Principle guide (Minto)](https://github.com/nimrodfisher/data-analytics-skills/blob/main/04-data-storytelling-visualization/executive-summary-generator/references/pyramid_principle_guide.md) | governing thought → parallel key lines → evidence; key lines are arguments not data; SCR when the reader needs context before believing the answer; "stating the topic instead of the answer" is the classic failure |
| [data-story skill](https://github.com/SkillMedev/skills/refs/heads/main/skills/data-story/SKILL.md) | headline → trend → implication → action; **ration the numbers (~3)**; round to two significant figures; every number answers "compared to what?"; small-sample percentages are noise (matches our 30-policy-year floor); finding-led chart reading, not label-led |
| [Good actuarial reports (IFoA blog)](https://blog.actuaries.org.uk/good-actuarial-reports-before-writing/) | every limit states what it means for the reader; purpose and basis up front; honesty about what the data cannot support |

## Hard constraints every variation obeys (built into the app)

1. **Retrieval matches the prompt's subject words** — every prompt must name *Death, IP income protection, TPD, IP claim termination, A/E* or the per-question retrieval won't fetch the right calculated facts.
2. **Figure placement looks for benefit names in the text** (Death / IP / TPD / termination) — the prose must keep saying them so the right chart lands beside the right passage.
3. **Every quoted number carries its finding-id citation** and comes from the evidence — never invented.
4. **Number-light is deliberate**: the charts carry the year-by-year detail; the text carries direction, shape, and meaning.
5. **Tables are weak right now** — the preview and HTML export render markdown tables poorly and graphs are plain SVGs. Default rule: no tables; bold lead-ins and short bullets instead. Two variations (marked ⚠) use one compact table anyway, to exercise the upgrade path when table/graph rendering improves.
6. Markdown only, **no `#` or `##` headings** (the report supplies them); `###` subsections are where charts slot in.
7. Deep-dive variations write **only from the reviewer's curated insights** and cite each as `[curated insight …]` so nothing gets silently dropped.

---

## 1. Executive summary

*Current weakness: it walks the sections in order like a table of contents. Nothing leads; a busy reader still has to assemble the verdict.*

### V1.1 — Governing thought (Minto)

```text
Write the executive summary that opens this experience investigation of Death, IP income
protection incidence, TPD incidence and IP claim termination against pricing assumptions.
Open with a single governing thought: one declarative sentence saying what the book's
experience says and what the reader should now believe or do — never "this report covers".
Support it with exactly three key lines, parallel in structure (all findings or all
consequences, not a mix), one previewing the overall experience (A/E direction for Death,
IP incidence, TPD and IP termination), one the deep-dive curated insights, one the
conclusions and next steps. Key lines carry arguments, not year-by-year detail. Quote at
most one figure in the whole summary — the single one the recommendation turns on — with
its finding-id citation and a plain-English meaning in the same breath. Everything from
the evidence only. Keep the benefit names in the text so their charts place correctly.
Under 200 words, markdown, no headings.
```

### V1.2 — Bold-lead bullets (infometa spine)

```text
Write the executive summary for this experience investigation of Death, IP income
protection, TPD and IP claim termination A/E. Structure: one opening sentence answering
the report's question outright (are we running above or below assumption, and what is the
recommendation?), then three to five bullets, each starting with a bold topic sentence
that is itself a finding — not a label — followed by at most two sentences of support.
Order the bullets as the report's sections run: overall experience first (name Death, IP
incidence, TPD, IP termination so their charts place), then the reviewer's curated
insights, then the recommendation. A reader of these bullets alone must know what the
report found and what it recommends. At most one quoted figure across the whole summary,
with its finding-id citation; every other statement in direction-and-shape words. Nothing
beyond the evidence; markdown; no headings.
```

### V1.3 — 90-second decision memo

```text
Write the executive summary of this experience investigation as a decision memo for a
pricing actuary with ninety seconds. Four labelled moves in plain markdown (bold lead
words, no headings): **Verdict** — one sentence on what Death, IP income protection
incidence, TPD and IP claim termination A/E say against pricing assumptions. **Why** —
three short reasons in direction-and-shape words, each with its finding-id citation, one
per pillar of the report (overall experience, curated insights, statistical confidence).
**One number** — the single figure the decision turns on, rounded to two significant
figures, in context (compared to what, over what period), with its finding id. **First
move** — the one action the evidence supports now. Keep the benefit names in the text so
charts place beside the right passages. Evidence only; under 180 words.
```

### V1.4 — Exception-first

```text
Write the executive summary of this experience investigation of Death, IP income
protection, TPD and IP claim termination. Open with the exceptions: the benefits whose
actual-versus-expected experience genuinely differs from pricing assumption, worst first,
each with its direction, its shape (steady drift, broken at a year, or stable deviation)
and its finding-id citation. Then one sentence for whatever is running at assumption —
"as priced" deserves only that. Then one sentence previewing the reviewer's curated
insights and one stating the report's recommendation. The point of this summary is what
should change; do not spread word-count over what is fine. At most one quoted figure,
rounded, with its finding id and what it means in plain English. Everything from the
evidence; benefit names kept in the text for chart placement; under 190 words; no headings.
```

### V1.5 — Three-number ration (data-story)

```text
Write the executive summary of this experience investigation of Death, IP income
protection incidence, TPD and IP claim termination A/E against assumption. A reader
retains about three numbers; you may quote exactly three in this summary, no more. Choose
them because the recommendation depends on them, round each to two significant figures,
and give every one its comparison ("compared to what, over what period") plus a plain-
English meaning in the same sentence, each with its finding-id citation. Everything else
— the remaining A/E directions for Death, IP, TPD and termination, the deep-dive
curated insights, the recommendation — is in direction-and-shape words, previewing the
report's sections in their order. Open with the headline finding as a single sentence
that could stand alone as the whole story. Evidence only; benefit names kept in the text
so charts place; under 200 words; no headings.
```

### V1.6 — SCR (context before the answer)

```text
Write the executive summary of this experience investigation of Death, IP income
protection, TPD and IP claim termination using situation–complication–resolution, for
readers who will not accept the conclusion without first sharing the context. Situation:
two sentences on what the book is and what was tested against pricing assumptions.
Complication: two or three sentences on what the actual-versus-expected experience of
Death, IP incidence, TPD and IP claim termination shows that breaks the pricing picture —
direction and shape for each, cited by finding id, no year lists. Resolution: the
answer — what to believe and the recommendation, including the reviewer's curated
insights' bearing on it. Quote at most one figure, rounded, with its finding id and plain
meaning. Keep benefit names in the text for chart placement. Evidence only; under 200
words; markdown, no headings.
```

### V1.7 — Three-reader triad

```text
Write the executive summary of this experience investigation of Death, IP income
protection, TPD and IP claim termination A/E. Open with one sentence stating the report's
answer outright. Then three short labelled takes in bold lead words — **For pricing**: what
Death, IP incidence, TPD or IP termination experience does to the pricing view; **For
claims and experience owners**: what it means for handling, termination and monitoring;
**For the committee**: what to decide now and what risk they are accepting by waiting.
Each take is two sentences maximum, direction-led, every claim tied to its finding-id
citation or a curated insight. Close with one line telling the reader where each claim is
evidenced in the sections that follow. At most one quoted figure total, rounded, with its
finding id. Benefit names kept in the text so charts place; evidence only; under 190
words; no headings.
```

### V1.8 — Myth-buster

```text
Write the executive summary of this experience investigation of Death, IP income
protection, TPD and IP claim termination. Open by naming the belief the reader would
reasonably hold going in — that pricing assumptions still describe the book — and what the
evidence did to it: the naive expectation in one clause, the actual direction of the
A/E in the next. Then walk the surprises in order of how much they change the picture:
which of Death, IP income protection incidence, TPD runs above or below assumption and
whether each is drifting, broken at a year, or steady; what IP claim termination against
the assumed curves adds; what the reviewer's curated insights conclude. Each surprise
gets its finding-id citation. At most one quoted figure, rounded, with its plain meaning.
Close with the single recommendation. Benefit names kept in the text so charts place;
evidence only; under 200 words; no headings.
```

### V1.9 — Risk-register frame

```text
Write the executive summary of this experience investigation of Death, IP income
protection, TPD and IP claim termination as a risk register in prose. One opening line:
the overall verdict on the book's experience against pricing assumptions. Then three to
five items ordered by how much they threaten the plan, each a bold lead naming the
benefit — Death, IP incidence, TPD or IP termination — followed by: the direction and
shape of the deviation, how confident the analysis is in plain words (material, watch,
or within noise), what it threatens if it continues, and its finding-id citation. Close
with the mitigation the report recommends first. At most one quoted figure across the
whole summary, rounded, with its finding id. No tables — prose lines only. Benefit names
kept in the text so charts place; evidence only; under 200 words; no headings.
```

### V1.10 — "If you read nothing else"

```text
Write the executive summary of this experience investigation of Death, IP income
protection, TPD and IP claim termination A/E. Open with the words "If you read nothing
else:" followed by exactly four numbered lines that carry the whole report: line 1 the
overall verdict in one sentence; lines 2–3 the two findings the decision turns on, each
naming its benefit, its direction, its shape and its finding-id citation; line 4 the one
action to take now. If a third pillar exists — the reviewer's curated insights — fold it
into the verdict line or a fifth numbered line rather than adding prose. Then one closing
sentence mapping where the full evidence sits (overall experience, deep dive, next
steps). Zero or one quoted figure in the numbered lines, rounded, with its finding id.
Benefit names kept in the text so charts place; evidence only; under 170 words.
```

---

## 2. Overall experience

*Current weakness: every benefit gets the same template paragraph, so it reads as four interchangeable blocks; charts sit beside text that half-restates them.*

### V2.1 — Verdict-word opener (sharpened baseline)

```text
Write the Overall experience section: actual-versus-expected A/E by year for Death, IP
(income protection) incidence and TPD incidence, and IP claim termination against the
assumed curves. Open with two sentences naming the decision-driver among the benefits and
the overall direction of the book. Then one `###` subsection per benefit — '### Death',
'### IP income protection', '### TPD' — each opening with a two-word verdict the text
then defends (for example "Steadily above assumption", "Broken since 2019", "Within
noise"). Under the verdict: what the deviation is, whether the detectors class it material
or watch, its shape in words against the chart that follows, and one practical
consequence — at most one quoted number for the benefit, the overall A/E when materially
off, rounded, with its finding-id citation. The IP subsection closes with its own lines on
claim termination against the assumed curves. Close the section with a short 'Overall'
paragraph in direction terms. The charts carry the years; the text carries the reading.
```

### V2.2 — Traffic-light board

```text
Write the Overall experience section for Death, IP income protection incidence, TPD and
IP claim termination A/E. Open with a status line giving every benefit a plain status
word — deteriorating, improving, as-priced, or watch — in one sentence each, worst first,
so a reader can scan the book's health in ten seconds. Then `###` subsections per
benefit justifying its status word: the evidence for that label (direction, shape,
whether material or watch per the detectors), what would move it a light either way, and
at most one quoted figure, rounded, with its finding-id citation. The IP benefit's
subsection includes claim termination against the assumed curves as its own reading.
Close with 'Overall': the book's status in direction terms and which light matters most.
No tables; the charts follow each benefit's text — keep benefit names in the prose so
charts place. Quote years in words only where a break happened in one.
```

### V2.3 — Question-led Q&A

```text
Write the Overall experience section as a short answer to the four questions a pricing
actuary actually asks, for Death, IP income protection incidence, TPD and IP claim
termination. Open with the single question the whole section answers. Then one `###`
subsection per question phrased as a question — '### Is Death incidence worse than
priced?', '### Is IP incidence worse than priced?', '### Is TPD worse than priced?' —
each answer coming in the first word or two of its first sentence (Yes/No/"Not yet"),
then two or three sentences of why: direction, shape, material-or-watch confidence, the
practical implication, at most one quoted figure rounded with its finding-id citation.
Fold IP claim termination against the assumed curves into the IP answer. Close with
'Overall': the one-sentence answer to the opening question. Charts follow the text that
discusses them — keep benefit names in the prose. Restating year lists is forbidden;
describe shape instead.
```

### V2.4 — Decision-driver ranking

```text
Write the Overall experience section for Death, IP income protection incidence, TPD
incidence and IP claim termination A/E against assumption. First sentence: which benefit
carries the most weight for the decision being made and why — size of deviation,
credibility, and how load-bearing its assumption is. Cover the benefits in order of that
weight, not fixed order, one `###` subsection each (IP subsection includes claim
termination vs the assumed curves). Each subsection: what the experience shows, its shape
in words, whether the deviation clears materiality or is watch, what it does to the
forward view, at most one quoted figure rounded with its finding-id citation. A benefit
that clears assumption gets three sentences, not five — length must signal importance.
Close with 'Overall' in direction terms. Keep benefit names in the text so charts place
after the right passages; the charts carry the years.
```

### V2.5 — Driver lens (level, shape, break)

```text
Write the Overall experience section for Death, IP income protection, TPD and IP claim
termination A/E organised by what kind of deviation the detectors found, not by benefit:
`### Where the level is wrong` (benefits running consistently above or below assumption,
each named with its direction and finding-id citation), `### Where it has broken or is
drifting` (breaks at a specific year or steady drift, naming benefit and year in words),
`### Where it tracks assumption` (one short line per clear benefit). Within each, state
material-or-watch confidence in plain words and one consequence. Quote at most one number
per benefit mentioned, rounded, with its finding id. Then a short 'Overall' paragraph
translating the three lenses back into the book's condition and which benefit's
assumption needs action first. Keep benefit names throughout so the benefit charts place
after the passages that name them; the charts carry year-by-year detail.
```

### V2.6 — Comparison-anchored

```text
Write the Overall experience section for Death, IP income protection incidence, TPD and
IP claim termination A/E. Rule of this section: no number stands alone — every statement
of size names what it is compared to: the assumption (A/E of 1.000), the book's own
history, or the credibility threshold it must clear. Structure: opening two sentences on
the book's direction versus assumption; then `### Death`, '### IP income protection',
'### TPD' — each with direction, shape (steady, drifting, broken at a named year), and
the anchored reading, e.g. "above assumption by enough that a small book would still
notice" — at most one quoted figure per benefit, rounded, cited by finding id, with its
comparison in the same sentence. IP subsection closes with termination against the
assumed curves, framed against what the curves assume. Close 'Overall' in direction
terms. Charts follow their benefit's text; benefit names stay in the prose.
```

### V2.7 — Chart-caption style

```text
Write the Overall experience section for Death, IP income protection incidence, TPD and
IP claim termination vs the assumed curves, written on the premise that each benefit's
chart appears directly below its text. Write each `###` subsection — '### Death', '### IP
income protection', '### TPD' — as a caption that tells the reader what to see in the
chart below and what it means, never repeating what the chart shows: the first sentence
states the finding as a title would ("IP incidence has drifted above assumption since
2019"); then two sentences on why the finding matters and how confident the detectors are
(material, watch, noise); then the one practical implication. One IP sentence closes the
IP block on termination against the assumed curves. At most one quoted figure in the
whole section — the one the decision turns on — rounded, with its finding id. Open with
two sentences on the book overall; close with 'Overall' in direction terms. Keep benefit
names in the prose so charts place; no year lists; no tables.
```

### V2.8 — Verdict plus confidence in words

```text
Write the Overall experience section for Death, IP income protection incidence, TPD and
IP claim termination A/E, with statistical confidence translated into plain words
everywhere: "material" means far enough off assumption that acting is warranted, "watch"
means the signal is real but small, "within noise" means the data cannot tell. Structure:
two opening sentences on the book's overall direction; then `### Death`, '### IP income
protection', '### TPD' — each exactly: the finding in direction-and-shape words; its
confidence word and what that confidence entitles the reader to do; at most one quoted
figure rounded with its finding-id citation where materially off. The IP block closes
with claim termination against the assumed curves and its own confidence word. Close
'Overall': which benefits' deviations the reader should act on versus merely track.
Charts follow the text naming each benefit; the charts carry the year detail; no tables.
```

### V2.9 — Exception report

```text
Write the Overall experience section for Death, IP income protection incidence, TPD and
IP claim termination A/E as an exception report. Line one: how many of the four measures
raise an exception and how many clear. Then give full `###` subsections only to the
exceptions — benefits whose A/E is materially off assumption or shows a break or drift —
each with direction, shape, what clears the exception (materiality or the detectors'
break test), the practical consequence, and at most one quoted figure rounded with its
finding id. Benefits running as priced get one line each in a short 'No exceptions'
paragraph — naming them matters, restating their charts does not. Handle IP claim
termination against the assumed curves as its own possible exception. Close 'Overall':
the exception list as a watch-list in direction terms. Keep every benefit name in the
text so charts place after the passages discussing them; years in words, no year lists.
```

### V2.10 — Compact scorecard ⚠ (depends on better table rendering)

```text
Write the Overall experience section for Death, IP income protection incidence, TPD and
IP claim termination A/E. Open with one compact markdown table of at most four columns
and five rows — Benefit | Reading | Shape | So what — one row per benefit plus the IP
termination line, every cell a handful of words, no numbers except one overall A/E per
benefit rounded to two decimals. Immediately after the table, one `###` subsection per
benefit expanding its row: two or three sentences of direction, shape, material-or-watch
confidence and consequence, at most one quoted figure each with its finding-id citation,
the chart following each benefit's text. IP termination closes the IP subsection against
the assumed curves. Close 'Overall' naming which row of the scorecard the decision turns
on. Keep benefit names in prose for chart placement. [⚠ test this only once table
rendering in the preview/export is upgraded.]
```

---

## 3. Deep dive — curated insights

*Current weakness: it re-narrates each insight in the reviewer's own shape; the section restates instead of translating insight into reader consequence.*

### V3.1 — Saw / Means / Do

```text
Write the deep-dive section using ONLY the reviewer's curated insights (the items under
CURATED REVIEWER INSIGHTS); cite each as [curated insight ...]. Group them into `###`
subsections by benefit — '### Death', '### IP income protection', '### TPD', '### Across
the book'. Within each, give every insight three beats on one line each, with bold lead
words: **Saw** — what the reviewer observed, in direction words, tagged with the
[curated insight ...] citation; **Means** — what it does to the view of the benefit, in
plain English; **Do** — the action or monitoring point it implies, or "monitor" when only
that is supported. At most one figure per insight, only where the figure is the point,
rounded. Each benefit's chart appears once — several insights sharing a chart point at
the same chart once. Close 'Overall': what the insights together change about the book.
Benefit names kept in the prose so charts place.
```

### V3.2 — Theme clusters

```text
Write the deep-dive section from ONLY the reviewer's curated insights, cited as
[curated insight ...]. Instead of benefit-by-benefit, cluster the insights into two to
four cross-cutting themes that fit the actual insights — for example '### Incidence is
moving against us', '### The recovery story', '### Where the book is behaving' — each
theme a `###` heading whose first sentence states the theme's claim outright, not its
topic. Under each heading, two to four sentences weaving that theme's insights, each
tagged with its [curated insight ...] citation and naming its benefit (Death, IP income
protection, TPD) so the right chart follows the passage. At most one figure per insight,
only where the figure is the point, rounded. Charts shared by several insights appear
once. Close 'Overall': what the themes, read together, change about the book's forward
view, and which theme the reader should act on first.
```

### V3.3 — Evidence ladder

```text
Write the deep-dive section from ONLY the reviewer's curated insights, cited as
[curated insight ...]. Open with one sentence naming the anchor insight — the one the
deep dive stands on — and why its evidence is the strongest. Then `### Death`, '### IP
income protection', '### TPD', '### Across the book', and within each subsection order
the insights strongest-evidence first: what was seen (one line, tagged citation), how
solidly it is supported in plain words (materiality, credibility, or the reviewer's
consensus note), and what it implies. Insights resting on thinner evidence get softer
verbs — "suggests" not "shows" — and say what would firm them up. At most one figure per
insight, rounded, only when the figure is the finding. One chart per chart, shared by the
insights that use it. Close 'Overall': where the ladder's top and bottom leave the reader.
Benefit names kept in the prose so charts place.
```

### V3.4 — Chart gallery

```text
Write the deep-dive section organised by the charts the reviewer built, from ONLY the
curated insights cited as [curated insight ...]. One `###` block per distinct chart
(Death experience, IP income protection incidence, TPD, IP claim termination — as the
insights require): the block's first sentence states in words what that chart shows —
title it like a finding, not a label ("IP incidence widened its gap to assumption after
2020"); then one short line per insight the chart supports, each ending with its
[curated insight ...] citation and its one-clause consequence; then one line on what the
chart does not show. No insight goes unmentioned; an insight spanning two charts lives
under its best one with a pointer. At most one figure per insight, rounded, only where
the figure is the point. Close 'Overall': what the gallery proves together. Benefit names
in prose so charts place next to their block.
```

### V3.5 — Assumption-breaker frame

```text
Write the deep-dive section from ONLY the reviewer's curated insights, cited as
[curated insight ...]. For each insight use the same three-move frame: name the working
assumption it touches (how pricing or the prior view expects Death, IP income protection,
TPD or IP claim termination to behave), then the direction the insight found instead,
then the revised view in one plain-English clause — "the assumption that X no longer
holds at this confidence" or "tightens". Structure: `### Death`, '### IP income
protection', '### TPD', '### Across the book'; each insight one bold lead sentence (the
broken assumption in five words or fewer) plus two supporting sentences, tagged with its
[curated insight ...] citation. At most one figure per insight, rounded, only when it is
the finding; charts shared appear once. Close 'Overall': the short list of assumptions
the deep dive asks the reader to stop taking for granted. Benefit names in prose for
chart placement.
```

### V3.6 — Bold-card digest

```text
Write the deep-dive section from ONLY the reviewer's curated insights, cited as
[curated insight ...], optimised for scanning. Under `### Death`, '### IP income
protection', '### TPD', '### Across the book', render each insight as a card of exactly
three sentences: sentence one is a bolded headline that states the insight itself as a
finding with its consequence fused in (not a label — a reader skimming only the bolded
lines gets the whole section); sentence two gives what supports it in words, tagged
[curated insight ...]; sentence three gives the so-what for the reader. At most one
figure across the whole section beyond what a curated insight itself quotes; rounded;
with its citation. Each chart appears once for the insights sharing it. Close 'Overall'
in two sentences. Benefit names kept in the prose so charts place after their passages.
```

### V3.7 — Impact translator

```text
Write the deep-dive section from ONLY the reviewer's curated insights, cited as
[curated insight ...]. Organise `### Death`, '### IP income protection', '### TPD',
'### Across the book' as now, but the organising move is consequence: every insight must
end by naming what it feeds — "a pricing input to revisit", "a claims-handling question",
"a reserve or provisioning question", or "a monitoring point only" — chosen honestly from
what the insight supports. Each insight: one line of what was seen (tagged citation), one
line of direction-and-shape meaning for its benefit, one clause naming what it feeds and
who should receive it. At most one figure per insight, rounded, only where it is the
finding. Charts once per chart. Close 'Overall': the consolidated list of what feeds
pricing, claims, and monitoring — the reader's distribution list for the deep dive.
Benefit names in prose so charts place.
```

### V3.8 — Investigation diary

```text
Write the deep-dive section as the reviewer's line of inquiry, using ONLY the curated
insights cited as [curated insight ...]. Tell it in the order the investigation actually
unfolds: what first raised the question about the book, what that led the reviewer to
check in Death, IP income protection, TPD or IP claim termination next, what confirmed or
surprised, and where the trail stopped — connecting insights with short because/so
clauses rather than isolated blocks. Structure as `### Following the first signal`,
'### What the follow-up showed', '### Where it landed', or split by benefit if the trail
is genuinely parallel; follow the insights, not a template. Plain narrative prose, at
most one figure per insight rounded with its citation, each insight tagged. Shared charts
shown once. Close 'Overall': what the investigation established and the open question it
leaves. Benefit names kept in the prose so charts place.
```

### V3.9 — Stakeholder translation

```text
Write the deep-dive section from ONLY the reviewer's curated insights, cited as
[curated insight ...]. Under `### Death`, '### IP income protection', '### TPD',
'### Across the book', give each insight as: one sentence of what was seen (tagged
citation, direction-led); then a one-line translation for the one reader it matters to
most — the pricing actuary (what input it questions), the claims or experience owner
(what handling or termination question it raises), or the committee (what risk it puts on
the table) — chosen per insight, not repeated for all three. At most one figure per
insight, rounded, only where the figure is the point. Each chart appears once for the
insights sharing it; say "the chart below/above" once per chart. Close 'Overall': the
insights sorted by reader, one line each. Benefit names kept in the prose so charts
place beside their passages.
```

### V3.10 — Question that found it

```text
Write the deep-dive section from ONLY the reviewer's curated insights, cited as
[curated insight ...]. Present each insight as the question that surfaced it, then the
answer: structure `### Death`, '### IP income protection', '### TPD', '### Across the
book'; within each, open each insight with the question in italics (for example, "Is IP
incidence's gap to assumption widening?"), then answer it in two plain sentences, tagged
[curated insight ...], closing with one clause on what the answer changes. The questions
must make the reader feel why each insight was worth finding — a section of answers the
reader did not think to ask is a section that fails. At most one figure per insight,
rounded, only where the figure is the answer; charts once per chart, shared by their
questions. Close 'Overall': the three questions this deep dive leaves the reader able to
answer about the book. Benefit names in prose so charts place.
```

---

## 4. Overall summary and next steps

*Current weakness: honest but inert — limits read as legal hedging and next steps float free of owners and triggers. Synthesis is asserted, not earned.*

### V4.1 — Synthesis baseline v2

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination. This is NOT a repeat of the executive summary: that
previewed; this earns the verdict, in direction terms, no re-quoting. Three parts.
(a) What we now conclude — three to four conclusions synthesising overall experience and
the reviewer's curated insights together, each a direction-plus-shape sentence tied to its
finding-id citation or [curated insight ...] tag, each ending in one clause on what it
does to the forward view. (b) What must not be concluded — sub-credibility results, watch-
level findings, and what the detectors did not find, each tied to its citation and each
with a plain "so this means you should not..." clause. (c) Next steps — three to five
actions ordered by importance, each tied to the finding or insight that motivates it,
naming who should own it, what it depends on, and the trigger that would confirm or
reverse the conclusion. End on the monitoring point. At most one quoted figure in total.
```

### V4.2 — Believe / Do split

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination as two hard-edged blocks. '### What you should now believe'
— four or five numbered belief statements the evidence entitles the reader to hold, each
one direction-plus-shape sentence naming its benefit, each ending with its finding-id
citation or [curated insight ...] tag, each falsifiable (something that would show it
wrong). '### What you should do' — the matching actions, numbered in the same order so
belief and action pair up, each with owner (pricing, claims, monitoring), effort in one
word (cheap / moderate / substantial), and when it should happen relative to the next
review cycle. Between the blocks, one sentence on what must not be concluded from this
report, tied to its citations. No re-quoted figures; direction words only; charts and
appendices carry the detail. End on the single monitoring point.
```

### V4.3 — Confidence tiers

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination by confidence tier, so the reader's attention follows the
evidence's strength. '### Act now' — conclusions the detectors class material: direction,
shape, benefit, finding-id citation, and the action each warrants. '### Watch' — real but
sub-material signals: what to monitor, at what interval, and the threshold that would
promote each to act. '### Note only' — sub-credibility results and what the detectors did
NOT find, each with one clause on why it stays here and what would change that. Every
tier closes conclusions in direction words, tied to finding-id citations or [curated
insight ...] tags, no re-quoted figures. End with one line on how the tiers merge into a
single next review step. The reviewer's curated insights must appear in whichever tier
their evidence supports — this is the section where the deep dive earns or loses its
ranking.
```

### V4.4 — Pre-mortem

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination as a pre-mortem. Open: "Suppose this book's next year of
experience contradicted this report — the reasons below are why it would have happened."
Then three to five failure modes drawn honestly from the evidence's limits: conclusions
resting near the credibility floor, watch-level findings the report treated as direction,
coverage gaps, and what the detectors did not find — each stated as how the report would
have been wrong, tied to its finding-id citation or [curated insight ...] tag, and each
answered by the early-warning signal that would catch it in time. Close with 'Next steps'
derived from the failure modes: the actions and monitoring points that make those
contradictions impossible to miss, ordered by importance, each tied to its citation.
Direction words only; no re-quoted figures. End on the monitoring point.
```

### V4.5 — Open-questions ledger

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination as a ledger of what remains open. Open with two sentences on
what the report did settle — the conclusions, direction-led, tied to their finding-id
citations or [curated insight ...] tags — then turn to what it could not settle. '###
Open questions': three to five entries, each: the question in plain words; why this
dataset cannot answer it (credibility floor, exposure years, coverage — never vague);
what data or analysis would; and roughly when that could realistically be run. Order the
entries by how much the answer would change the book's management. '### Next steps':
the two or three moves worth making now despite the open questions, each tied to its
citation and its trigger. Direction words only; no re-quoted figures; end on which open
question matters most.
```

### V4.6 — Monitoring plan

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination around keeping the report alive. '### Conclusions' — three
or four sentences, the report's settled readings, direction-and-shape words, each tied to
its finding-id citation or [curated insight ...] tag. '### What not to conclude' — one
compact paragraph of limits with their citations, each limit phrased as what the reader
should not yet do. '### Monitoring plan' — the section's centre: four to six named
monitors, each: the measure (which benefit's A/E, which termination curve), what to watch
(direction and rough sensitivity in words, no intervals), the trigger that means the
conclusion is slipping, and the action the trigger fires, tied to its citation. Order by
which conclusion each monitor protects. No re-quoted figures; end on the one to check
first and at which next review.
```

### V4.7 — Reversal conditions

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination built around intellectual honesty: every conclusion carries
the evidence that would overturn it. For each of three to four conclusions: the conclusion
in direction words (which benefit, which direction, what shape), its finding-id citation
or [curated insight ...] tag, then 'Reversed if' — the specific observation in coming
data that would overturn it (an A/E direction sustained through the next review, a break
test flipping, credibility crossing the threshold — stated in words, not intervals). Then
'### What follows': next steps chosen so that if any conclusion reverses the reader learns
it early — monitoring points and analysis runs, each tied to a reversal condition. Close
with what must not be concluded now, one line each with citations. Direction words only;
no re-quoted figures; end on the reversal condition most likely to fire.
```

### V4.8 — Handover letter

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination as a handover letter to the next analyst to run it — plain
prose, addressed to "you", still disciplined: no new figures beyond what the report
already quoted, every claim carrying its finding-id citation or [curated insight ...]
tag. Cover, in this order: what this run established about the book and what it means
for the forward view (direction words, synthesis of overall experience and the deep-dive
insights); what you should not re-litigate (settled conclusions) versus what must not be
over-read (the limits, each with its citation and what it stops the reader doing); and
what to chase first next cycle — two or three named analyses or data requests with their
why. Close with the one monitoring point not to skip before the next review.
```

### V4.9 — Action trade-offs ⚠ (depends on better table rendering)

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination. '### Conclusions and limits' first — three direction-led
conclusions with their finding-id citations, and the two limits that most constrain them,
each saying what it stops the reader concluding. '### Next steps' as one compact markdown
table, at most five rows and four columns — Action | Tied to | Cost or effort | What it
buys — every cell a phrase, no numbers, each 'Tied to' a finding-id citation or [curated
insight ...] tag. Under the table, one recommendation sentence naming the first action
and why it leads. End on the monitoring point as its own line. [⚠ the table makes this
variation testable only once table rendering in the preview and HTML export improves —
hold until then.]
```

### V4.10 — Bookend close

```text
Write the closing section of this experience investigation of Death, IP income protection,
TPD and IP claim termination as a deliberate bookend to the executive summary that opened
the report. The summary opened with a previewed answer; this section tells the reader how
the evidence changed the force of that answer: '### How the picture firmed' — what the
overall experience and the deep-dive insights established beyond what the opening could
claim, each tied to its finding-id citation or [curated insight ...] tag; '### How the
picture stayed soft' — where the closing is more cautious than the opener sounded: sub-
credibility results, watch-level signals, detector non-findings, each with its citation
and what the caution means for the reader's next action. '### Then do this' — three to
five ordered actions tied to their evidence, each with its trigger. Direction words only;
no re-quoted figures; end on the monitoring point.
```

---

## Applying a choice

Once you pick: the winning variant per section gets edited into `DEFAULT_SECTIONS` in
[pipeline/slides/slide_08_report_builder/_prompts.py](../pipeline/slides/slide_08_report_builder/_prompts.py),
the live/global prompt rows migrated, and the four sections regenerated (≈15–20 min total).
You can also test a variant live first — paste it into the section editor for the current
bundle, press Generate on that section, and read the draft without touching the defaults.
Recommendation: shortlist **two per section**, test both live side by side, then adopt.
