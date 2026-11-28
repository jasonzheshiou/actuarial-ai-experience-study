# Executive Summary — 10 Variations Built on the Background → Summary → Recommendation Spine

**Status: proposals only — nothing applied.** Each variation is a paste-ready executive-summary
prompt; the generated sections land in `records/reports/variants/exec10/` (see
`EXEC_SUMMARY_SHOWCASE.md` there for the actual prose).

## What writing skill is the 3-part shape?

Your sketch — *(1) what we did and over what period, (2) what we found benefit by benefit,
(3) what to do* — has a name, and several cousins:

| Name | Origin | How your sketch maps to it |
|---|---|---|
| **SCQA** (Situation → Complication → Question → Answer) | Barbara Minto / McKinsey, [Pyramid Principle guide](https://github.com/nimrodfisher/data-analytics-skills/blob/main/04-data-storytelling-visualization/executive-summary-generator/references/pyramid_principle_guide.md) | Situation = background (book, period, what was tested); Complication = "IP shocked then recovered, TPD drifting adverse, termination sustained adverse"; Answer = the recommendation |
| **Policy-memo triad** (context → findings → recommendations) | Harvard HKS / Stanford law [white-paper guidelines](http://law.stanford.edu/wp-content/uploads/2018/04/White-Papers-Guidelines.pdf); a [good memo](https://projects.iq.harvard.edu/files/hks-communications-program/files/ho_herman-exec-summary_2-14-13.pdf) "signposts the answer, then supports it" | Exactly your three numbered beats — the standard form for briefing a decision-maker |
| **BLUF** (Bottom Line Up Front) | US Army writing standard, [explained for content structure](https://surferseo.com/blog/bluf-method-for-ai-crawlers/) | The recommendation appears in sentence one or the section is not BLUF-compliant; background follows as support |
| **Inverted pyramid** | Journalism | Most decision-relevant fact first ("TPD and termination are the problems"), context and detail beneath |
| **Answer-first report spine** | [infometa analytics-reporting skill](https://www.skillsdirectory.com/skills/infometa-analytics-reporting) | "Question → decision-useful answer → findings with evidence → caveats → recommended next step"; "start major segments with the takeaway, not setup prose" |
| **Data-story arc** | [data-story skill](https://github.com/SkillMedev/skills/refs/heads/main/skills/data-story/SKILL.md) | Per-benefit beat = headline finding → trend/shape → implication → action; ration the numbers (~3) |
| **Experience-report convention** | [IFoA good-actuarial-reports blog](https://blog.actuaries.org.uk/good-actuarial-reports-before-writing/), Galer & Sun (ASN 2017) [experience investigations paper](https://actuaries.asn.au/Library/Events/SUM/2017/6b.GalerSun.pdf) | Scope and period → findings by benefit vs assumption → recommendations on the assumption basis; every limit states what it means for the reader |

## What the research + our own 40 generated drafts exposed (fixed in all 10 prompts)

1. **The model misreads the termination sign.** "Termination A/E 0.88" was written as
   *"terminations were faster than expected"* (draft `executive_summary__v05`) and called
   *"favourable"* (v01, v09). For IP, **below 1 means claims are NOT recovering — benefits
   paid longer — which is adverse**. Fix: an explicit **direction glossary** is embedded in
   every variation — incidence above 1 = adverse; termination below 1 = adverse — because
   everyday language connotation ("below expectation" = good) is exactly what misleads.
2. **CI was never named in the prompts**, so retrieval never surfaced it and the summary
   omitted it — your story covers "Death and CI are mostly as expected". Fix: Death, CI, IP
   income protection, TPD, and IP claim termination are all named (also feeds the
   subject-word matching the per-question retrieval runs on).
3. **No background beat existed** — the old prompts jumped straight to findings. Fix: every
   variation opens with what was investigated, over what period, and at what scale, read
   from the evidence.
4. **Shape vocabulary is taught, not assumed**: "as expected" (level within noise) · "a
   shock that recovered" (break with a return toward assumption) · "a growing adverse
   trend" (drift) · "sustained adverse across the whole period" (stable deviation). Your
   sentences show these four in one book — the prompts ask for exactly this kind of reading.

## Shared skeleton (all 10 variations)

**Beat 1 — Background**: one or two sentences: experience investigation of which benefits,
which book, study period from the evidence, tested against pricing assumptions.
**Beat 2 — What we found**: one reading per benefit using the shape vocabulary + glossary
directions; the story the charts will show, direction-led; at most 1–2 figures quoted,
each with its finding-id citation and its plain meaning.
**Beat 3 — Recommendation**: where to strengthen the assumption base or take action,
ordered by the weight of evidence, tied to citations, each saying what it means for the
reader next.

Every variation keeps: evidence-only, benefit names in the text (charts place by them),
no `#`/`##` headings, `###` allowed only if the variation asks.

---

### E1 — SCQA, pure

```text
Write the executive summary of this experience investigation as a situation–complication–
answer. SITUATION (two sentences): what was investigated — the incidence experience of
Death, CI (critical illness), IP income protection and TPD claims and IP claim
termination against pricing assumptions — naming the study period and book scale from the
evidence. COMPLICATION: how each benefit's actual-versus-expected experience departed
from the pricing picture, benefit by benefit in direction-and-shape words: name which run
as expected, which shocked at a point and returned toward assumption, which is drifting
adverse, and which deviates steadily across the whole period. GLOSSARY — for incidence
(Death, CI, IP, TPD) an A/E above 1 is adverse; for IP claim termination an A/E BELOW 1
is adverse (claims recovering more slowly than priced = benefits paid for longer) and
above 1 is favourable — never describe a below-1 termination A/E as good news. ANSWER:
the recommendation that follows — where the assumption basis should be strengthened first,
ordered by weight of evidence, each tied to its finding-id citation. Quote at most two
figures, rounded, each with its finding id and plain meaning. Everything from the
evidence; markdown; no headings.
```

### E2 — BLUF (recommendation first)

```text
Write the executive summary of this experience investigation BLUF-style — the bottom line
first. Open with one or two sentences stating the recommendation outright: which
benefits' assumptions need strengthening first (read from the evidence) and what acting
on them protects. Only then give the background in two sentences: this is an experience
investigation of Death, CI, IP income protection and TPD incidence and IP claim
termination against pricing assumptions, over the study period and book scale the
evidence states. Then the support: each benefit's finding in one direction-and-shape
clause — as expected / a shock that recovered / an adverse trend / a sustained deviation
across the period. GLOSSARY you must apply when choosing the words adverse or favourable:
incidence A/E above 1 = adverse; IP claim termination A/E below 1 = adverse because
claims are not recovering as priced and benefits run longer — below-1 termination is
never good news. Cite every claim by finding id; at most two quoted figures, rounded,
each with its plain meaning. Keep benefit names in the text so charts place; evidence
only; under 220 words; no headings.
```

### E3 — Three-beat house standard (the literal sketch)

```text
Write the executive summary of this experience investigation in exactly three labelled
beats (bold lead words, no headings). **What we did** — one or two sentences: the scope
(incidence A/E for Death, CI, IP income protection and TPD; termination against the
assumed curves for IP), the study period and portfolio scale from the evidence, tested
against pricing assumptions. **What we found** — the book's story in three to five
sentences, each naming its benefit and its shape: which benefits are mostly as expected;
whether any showed a shock at a point that has since come back toward assumption; whether
any shows an adverse trend; whether any deviated the same way across the entire period —
using this glossary: incidence A/E above 1 = adverse (more claims than priced); IP claim
termination A/E below 1 = ADVERSE (claims terminating more slowly than priced, benefits
paid longer) — never call a below-1 termination favourable. **What we recommend** —
strengthen the assumption basis for the benefits whose evidence is persistent and
material, in order, each tied to its finding-id citation and one clause on what it means
for what the reader does next. At most two figures quoted, rounded, cited, each with its
plain meaning. Evidence only; under 230 words.
```

### E4 — Inverted pyramid with a lede

```text
Write the executive summary of this experience investigation as a news lede followed by
descending detail. THE LEDE: one sentence carrying the whole story's point — which
benefits are the problems and which are as expected, with the recommendation implied
(everything below answers the lede). THE SUPPORT (two to three sentences): the
background a first-time reader needs — an experience investigation of Death, CI, IP
income protection, TPD incidence and IP claim termination against pricing assumptions,
over the study period and scale the evidence states. THE DETAIL (four short lines, one
per concern): each benefit's reading in direction-and-shape words — as expected, a shock
that recovered, a growing adverse trend, a deviation sustained across the whole period —
each with its finding-id citation. GLOSSARY for direction words: incidence A/E above 1 =
adverse; termination A/E below 1 = adverse (recovery slower than priced = paying longer),
never favourable. THE CLOSE: the recommendation — which assumption bases to strengthen
first and why. At most two quoted figures, rounded, each with plain meaning. Evidence
only; markdown; no headings; under 220 words.
```

### E5 — Narrative arc ("the book behaved, with exceptions")

```text
Write the executive summary of this experience investigation as a short narrative, three
movements. MOVEMENT 1 — the expectation: what the pricing assumptions said this book of
Death, CI, IP income protection and TPD claims should do, and what experience was
investigated over the study period (name period and scale from the evidence). MOVEMENT 2
— what actually happened: tell the story the A/E revealed, benefit by benefit — which
benefits stayed close to the script, which suffered a shock and whether it came back,
which has been quietly deteriorating, and how IP claim termination moved against the
assumed curves; apply the glossary throughout: for incidence, above 1 is adverse; for
termination, BELOW 1 is adverse — claims not recovering means benefits paid longer — so a
below-1 termination A/E is bad news told calmly, never a favourable result. MOVEMENT 3 —
what we do about it: the recommendation in one or two sentences — where to strengthen the
experience assumption basis first, tied to the finding-id citations that carry it.
Direction-led; at most two figures quoted, rounded, each with its plain meaning; markdown,
no headings; under 230 words; evidence only.
```

### E6 — Verdict ledger (scannable)

```text
Write the executive summary of this experience investigation for a reader who scans. Line
1 (one sentence): the background — an experience investigation of Death, CI, IP income
protection and TPD incidence and IP claim termination against pricing assumptions, over
the study period and book scale from the evidence. Lines 2–6: one bullet per measure, each
a verdict ledger entry: bold benefit name, then its verdict as a shape word — as expected
/ shocked then recovered / adverse trend / sustained deviation / favourable — then one
plain clause of what that verdict costs or saves. GLOSSARY that governs every verdict:
incidence A/E above 1 = adverse; IP claim termination A/E below 1 = ADVERSE (recovery
slower than priced = benefits paid for longer) and above 1 = favourable — get this sign
right or the summary lies. Each bullet ends with its finding-id citation. Final line —
bold "Recommendation:" — where to strengthen the assumption basis first, ordered by
weight of evidence, one clause each on what it means next. Zero or one quoted figure
total; everything else in words; evidence only; under 200 words.
```

### E7 — Committee memo (audience-anchored)

```text
Write the executive summary of this experience investigation addressed to the pricing and
experience committee — a memo to decision-makers, not an essay. Open with what the
committee is being asked to accept or act on, one sentence. Then the background sentence:
this run investigated the incidence experience of Death, CI, IP income protection and TPD
and IP claim termination against pricing assumptions, for the study period and portfolio
scale stated in the evidence. Then "the findings that matter", three to five sentences,
one per benefit, each stated as what it means for the committee's decisions — which
assumptions can stand, which shocked and recovered, which is trending adverse, which has
deviated the same way for the entire period — applying the glossary: incidence above 1
adverse; IP termination below 1 adverse (benefits running longer than priced), never
called favourable. Each sentence carries its finding-id citation. Close "the decisions we
recommend": strengthen the assumption basis for exactly the benefits whose evidence is
persistent, ordered by importance, each with the action and what to monitor. At most two
figures quoted, rounded, with plain meaning. Evidence only; markdown; no headings; under
230 words.
```

### E8 — Progressive disclosure (three sentences, then five)

```text
Write the executive summary of this experience investigation in two depths so readers stop
where they are satisfied. DEPTH ONE — exactly three sentences: (1) background: this is an
experience investigation of Death, CI, IP income protection and TPD incidence and IP claim
termination against pricing assumptions over the study period the evidence states; (2) the
finding that drives everything, in direction-and-shape words with its finding-id citation;
(3) the recommendation in one clause. DEPTH TWO — five one-line bullets, one per measure
(Death, CI, IP incidence, TPD, IP termination): its verdict as a shape word — as expected,
shocked then recovered, adverse trend, sustained deviation — with its citation. GLOSSARY
for every verdict wording: incidence A/E above 1 = adverse; termination A/E below 1 =
ADVERSE (recovery slower than priced = benefits paid longer), never favourable. At most
one quoted figure in the whole summary, rounded, with its plain meaning. Benefit names in
the text so charts place; evidence only; under 190 words; no headings.
```

### E9 — Held / broke / moving (three-bucket complication)

```text
Write the executive summary of this experience investigation sorting the book into three
buckets under a background sentence (what was investigated — Death, CI, IP income
protection, TPD incidence and IP claim termination against pricing assumptions, over the
evidence's study period and scale). '### Held' — the benefits behaving as priced: name
them, one clause each, citations; keep it short, the reader needs no detail about
nothing. '### Broke' — benefits that shocked at a point: what broke, when in words, and
whether experience came back toward assumption afterwards; citations. '### Moving' —
benefits with a growing adverse trend or a deviation sustained across the whole period:
name the direction and shape, and say plainly what the sustained cost of each is; for IP
claim termination remember the glossary: below 1 = claims recovering more slowly than
priced = benefits paid for longer = ADVERSE, never favourable. Then one recommendation
paragraph: where to strengthen the assumption basis first — the Moving bucket's
persistent items lead — ordered by weight of evidence, each tied to its citation and one
clause on what it means for the reader's next action. At most two figures quoted,
rounded, with plain meaning. Evidence only; under 230 words.
```

### E10 — Answer-first with a meaning dictionary (recommended default)

```text
Write the executive summary of this experience investigation, three beats in order. BEAT 1
BACKGROUND: one or two sentences stating what was investigated (incidence A/E for Death,
CI, IP income protection and TPD; IP claim termination against the assumed curves), the
study period and portfolio scale from the evidence, and that the test is against pricing
assumptions. BEAT 2 WHAT WE FOUND: the book's story in three to five sentences —
direction and shape for each benefit in turn: which are mostly as expected; any shock
that has since come back; any adverse trend growing over time; any deviation held
steadily across the entire period. Before writing, internalise the meaning dictionary
that governs every word choice: incidence A/E above 1 = adverse (more claims than
priced); IP claim termination A/E below 1 = ADVERSE (terminations slower than priced =
benefits paid for longer) and above 1 = favourable — an untrained reader reads
"termination below expectation" as good news; correcting that is this summary's job.
BEAT 3 RECOMMENDATION: strengthen the assumption basis for the benefits whose deviations
are material and persistent — lead with the sustained-adverse ones — each recommendation
tied to its finding-id citation with one clause saying what it changes for what the
reader does next. At most two figures quoted, rounded, cited, each with plain meaning;
keep benefit names in the text so their charts place; evidence only; no headings; under
230 words.
```

---

## Recommendation from the evidence

If one has to be pre-judged: **E10** is the house standard — it is your sketch verbatim,
carries the meaning dictionary that fixes the observed termination misreads, names CI, and
keeps the citation and number discipline the figure-checker enforces. **E6** and **E8** are
the best scannable alternates; **E2 (BLUF)** is the boldest change of voice for committee
readers. Generate all ten and compare the prose before adopting.
