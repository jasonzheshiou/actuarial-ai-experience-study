# Step 6 — one claim per line, and the cell test that was rejecting everything

Two changes, both from the same census: after step 5 the screen still produced 214 problem claims
to find 34 controls, and the residual breakdown said most of the noise was not measurement error
but *duplication and misattribution* — 28 claims the scorer could only call duplicates of a claim
already credited, 25 claims naming the wrong shape because a probe that cannot tell shapes apart
asserted one, and 90 claims the rubric cannot express at all, nearly all of them cell-level
goodness-of-fit rejections.

Both changes are about who is allowed to say what. Neither adds a statistic.

---

## 1. One claim per line, per shape family

### The rule

`pipeline/insights/stats/_ownership.py`. Four detectors — `level`, `period_shift`, `changepoint`,
`trend` — can each claim the same line, and they are not four stories: they are four probes of one
event, all four lighting up whenever something is happening. The shape contest (`d15_shape`, step 3)
is the only detector that fits shapes against each other and calibrates the margin, so it owns the
line's claim whenever it makes one. The others do not vanish; they become the card's published
evidence.

Formally: **at most one claim per line per shape family**, owned by the probe best equipped to have
found it.

| family | who owns it | folded into it |
| --- | --- | --- |
| the family the card named | the shape card | every aspect claim reading that family |
| `step` (if the card did not name it) | `changepoint` — a searched break | `period_shift`, a split fixed at the midpoint |
| `drift` | `trend` | — |
| `offset` | `level` | — |

`step` and `shock` are one family: both say *the level changed at a time*, and which of them it was
is precisely the distinction the contest exists to adjudicate. `volatility` is its own family — the
contest's word for "no shape, just scatter" — and volatility claims bill no excess claims (step 5).

### The exception, and why it costs more than it saves

**A claim reading a *different* family from its line's card is kept.** The contest is wrong
sometimes, and when it is, the contradicting probe is often the only correct claim on the line. The
corpus has the case: a line whose truth is a drift, where the contest fitted a shock in 2021–2024
and `trend` named the drift across the whole window — `trend` was the only claim that matched.
Folding on ownership alone would have buried the right answer under the wrong one.

So the screen keeps both readings and says the line contradicts itself: the aspect finding gets a
`shape_disagreement` statistic, the card lists what was folded into it, and the appendix table
"Two readings, neither dropped" names every line where this happens. On the shipped book that is
three lines — CI (two probes read a step where the card reads volatility), TPD (same, against
drift), IP (the level probe reads an offset where the card reads shock).

### Measured cost: none

Predicted cost was five of thirty-three credited controls. That prediction was wrong, and the way
it was wrong is worth writing down: the scorer credits one control *once*, so when the folded claim
had been the row carrying the credit, the credit simply moved to the claim that survived. Reading
the scorer's output is not the same as running it.

| corpus, 19 books | after step 5 | after step 6 |
| --- | --- | --- |
| controls credited (strict) | 34 / 38 | **34 / 38** |
| problem claims | 214 | **148** |
| precision | 15.9% | **23.0%** |
| claims per book | 11.3 | 7.8 |
| false positives per book | 9.5 | 6.0 |
| duplicate claims | 28 | 13 |
| shape precision (in-vocabulary claims) | 27.4% | 42.5% |
| claims on clean lines | 55 | 50 |
| loose recall / right dates | 94.7% / 25 | 94.7% / 25 |

Recall unchanged to the control; **31% of the claim stream gone** for it. Duplicate claims fall to
13 because survivors still overlap across *families* on disagreeing lines — that is the exception
spending its premium, and it is a smaller number than the 19 disagreement lines because several
lines had two probes reading the same wrong family, which the per-family rule then collapsed.

### Folding is demotion, never deletion

A folded finding keeps its statistics, its evidence card and its place in the report; it drops to
context, records `folded_into`, and its headline ends "*not claimed separately: it is evidence for
this line's shock finding*". The card names what absorbed it (`folded_evidence`, `folded_claims`),
so the claim that swallowed three probes shows its working instead of appearing from nowhere. Every
figure a model may quote stays in the ledger, so the invention guard is unaffected.

---

## 2. The cell goodness-of-fit was not measuring what it claimed

### What it was doing

`d50_hypothesis` read back a χ² computed by `transform_00_ae` across ~6,200 priced policy-year
cells and printed MATERIAL whenever the analytic p rejected. On the shipped book that meant
"shape rejected" on all four lines, including **Death — the line generated untouched, with nothing
planted anywhere on it** — at χ² 6,000 and Cohen's w = 1.095.

Two faults, both measured:

**It pooled years.** A whole-year movement inflates a pooled cell χ², because the expectation is
not free to follow the year it is in. Conditioning on year: inside each year, rescale every cell's
expectation to that year's own observed total, then ask whether the *spread across factors*
matches the spread the assumption priced.

**The cells are mostly empty.** Of Death's 6,229 cells, **76% hold less than one expected claim**
(IP, the busiest line: 36%). A cell with 0 claims against an expected 0.8 contributes
(0−0.8)²/0.8 ≈ 0.8 points *by construction*; six thousand of those sum to a statistic of about six
thousand whether or not anything is happening. That is the whole of the "rejection":

| line | observed (within-year) | its own null's median | percentile |
| --- | --- | --- | --- |
| Death — nothing planted | 5,984 | 6,218 | 16.5 |
| IP — shock planted 2020–22 | 6,184 | 6,200 | 45 |

Both *inside* their null. The χ² table, consulted at 6,200 d.f., called both p ≈ 0.

### The fix

`pipeline/insights/stats/_cellshape.py`:

```
χ²_within = Σ_years Σ_cells_in_year (O − E·f_year)² / (E·f_year),   f_year = ΣO/ΣE within the year
df        = Σ_years (cells in year − 1)
```

graded not against the χ² table but against **1,000 simulated versions of this book's own
expectation** — Poisson counts drawn around it, put through the same conditional statistic. The
thin cells, the roundings and the structural zeros cost the null exactly what they cost the
observation, which is the only reason the comparison means anything. This is step 4's argument
moved to the cell test: when the reference distribution is a fiction, measure one. The floors come
from the same order-statistic helper as every other calibrated test (`floors_from`), so a published
floor and a permutation p are two readings of one count.

Conditioning has a second payoff: it makes the test *immune* to the year-to-year overdispersion
that the level tests fight with φ (step 2) and simulated floors (step 4). Year-level noise cannot
survive a rescaling to the year's own total, so what is left is the within-year question the cell
test was meant to ask. The cell nulls are registered in the same calibration registry as the rest,
so the appendix that lists what each verdict was held to now includes them.

The evidence table changed too: the Pareto of cell contributions is now computed on the same
conditional residuals, so the rows displayed add up to the χ² the headline quotes. The pooled
figure is still published, cross-checked against the recomputed cell sum, and labelled as the
number that rejects everything.

### What it can and cannot see — measured, not fitted

| planted within-year mix shift | statistic | p | verdict | extra claims |
| --- | --- | --- | --- | --- |
| nothing (thin-cell book) | 2,920 | 0.81 | info | — |
| **all cells × 1.15, whole book** | 2,853 | 0.95 | **info** | +10.0% |
| 20% of cells × 1.6, 2 years | 3,015 | 0.41 | info | +3.7% |
| 20% of cells × 1.6, 3 years | 2,981 | 0.56 | info | +6.4% |
| 20% of cells × 3.0, 3 years | 3,599 | 0.001 | **material** | +24.9% |
| 5% of cells × 6.0, 2 years | 4,055 | 0.001 | **material** | +10.5% |

Three readings, in order of importance:

1. **Row 2 is the point of conditioning.** A pure level move — 10% extra claims everywhere — is
   invisible to the shape test. Before, it was one of the largest rejections on the book. A level
   move is the level detector's claim, not this one's.
2. **The test has power when the anomaly is big enough**: ×3 on a fifth of the cells, or ×6 on a
   twentieth, are MATERIAL. That is the sensitivity this screen can honestly claim.
3. **A ×1.6 shift on a fifth of cells is below its reach** and the screen says "nothing" instead of
   printing a rejection it cannot localise. The null spread here is ~170 χ² points of pure
   thin-cell noise; that is the floor of detectability at this cell granularity, and no
   re-thresholding changes it. Making sparse mix shifts visible needs a different statistic — the
   factor × year interaction on *aggregated* margins (hundreds of claims per cell, not 0.8) — which
   is a different question, needs a corpus that plants mix shifts to validate against, and is
   deliberately not built here rather than built unvalidated.

Cost, measured on the shipped book: the whole screen went from 10.0 s to 11.0 s with all four cell
nulls running. This is the only place in the screen where a draw costs O(cells) rather than
O(years) — 6,200 cells × 1,000 draws, vectorised in blocks of 256 — which is why the cell null runs
1,000 draws where the line nulls run 2,000. The floor is ±20% at that count, and nothing on this
data is decided at a finer resolution than that: every line landed at p 0.28–0.82, nowhere near a
boundary.

---

## 3. What changed on the shipped book

Ground truth: CI σ=0.20 volatility, TPD +0.10/yr drift, IP ×1.5 shock 2020–22, IP Termination
Mental Health ×0.70 level offset, Death clean.

As the scorer counts it:

| shipped book | before step 6 | after |
| --- | --- | --- |
| controls credited (strict) | 4 / 4 | **4 / 4** |
| problem claims | 22 | **14** |
| precision | 18.2% | **28.6%** |
| in-vocabulary claims | 11 at 27.3% | 8 at **50.0%** |
| duplicate claims | 5 | 3 |
| claims on clean lines | 4 | 2 |
| right dates | 4 / 4 | 4 / 4 |

Folds on this book: 5 (IP's break and period split into its shock; TPD's trend into its drift;
TPD's midpoint split into its searched break; CI's). Lines left with two readings: 3 — CI and TPD
(probes reading a step where the card reads volatility and drift) and IP (level reading an offset
where the card reads shock). Goodness-of-fit claims went from four MATERIAL to none: every line sat
inside its own null, Death at the 16th percentile of a distribution the screen used to call p ≈ 0.

Nothing planted was lost, and the screen is now quietest exactly where it was most wrong: Death used
to print Cohen's w = 1.09 as a rejection, which is now known to be what a clean line looks like when
76% of its cells hold under one expected claim.

---

## 4. What did not change

- No statistic used by any other detector, and no interval. The level, shape, changepoint and trend
  tests are untouched; what changed is which of them is allowed to *claim*.
- The materiality gates (step 5) still apply, now to a smaller stream: ownership runs first, so the
  stream gate's family count counts claims that actually exist.
- The scorer and its rubric are unchanged, which is what makes the before/after comparable.
- Factor-level and recovery claims are outside the ownership rule on purpose: they claim a *slice*
  (one occupation class, one diagnosis), not the line's shape, and one line can legitimately have
  several. The pocket gate bounds those.
- The corpus, the rubric and the shipped book are the same artefacts as steps 1–5.

## 5. What is left

> Superseded by step 7: the cell-level block below was the next thing fixed, in
> [`STATS_POCKETS.md`](STATS_POCKETS.md). Kept as measured, because the reasoning is what led there.

The 148 claims now partition cleanly by what kind of statement they are:

| | count | whose problem |
| --- | --- | --- |
| credited controls | 34 | — |
| cell-level claims (66 factor pockets, 2 goodness-of-fit) | 68 | the rubric has no vocabulary for a cell claim, so they can never be credited — they are pocket-gated, and the 2 that remain genuinely cleared a material floor |
| duplicates across families on disagreeing lines | 13 | the price of the disagreement exception |
| line claims that miss on shape, window or direction, or name a line with nothing planted | 33 | resolution and threshold: the contest's own p floor is 1/201, and 50 claims sit on lines where nothing was planted |

Deliberately not done, and why:

- **No p-based family-wise correction across a line's tests.** The shape contest's p floor is
  1/201 (200 draws), coarser than any Šidák correction the corpus would demand. Raising the
  contest to 2,000 draws is a 10× runtime on the one detector whose null must refit shapes.
- **No factor × year interaction test.** See §2.3: unvalidatable by this corpus.
- **No fold across families.** Measured the other way this time: whole-line folding looked free only
  because of a scorer-marking artefact; the cross-family fold is the one that would really have
  buried a control.

## 6. Where the numbers come from

```bash
# corpus, before / after
.venv/bin/python -m evaluation.score_screen --bundles corpus \
    --out evaluation/results/corpus_step5_materiality.json \
    --dump-claims evaluation/results/claims_step5.csv
.venv/bin/python -m evaluation.score_screen --bundles corpus \
    --out evaluation/results/corpus_step6_oneclaim.json \
    --dump-claims evaluation/results/claims_step6.csv
.venv/bin/python -m evaluation.score_screen \
    --bundle data/mixed_signals_d1v1s1r1_20260921_173756 --explain

# the cell test's sensitivity table, and the thin-cell measurement
.venv/bin/python -m pytest tests/test_cellshape.py -q
# the ownership rule, including the shipped book's one-claim-per-family property
.venv/bin/python -m pytest tests/test_ownership.py -q
```

Modules: `pipeline/insights/stats/_ownership.py`, `pipeline/insights/stats/_cellshape.py`,
`pipeline/insights/stats/d50_hypothesis.py`, `pipeline/insights/stats/_calibration.py`
(`floors_from` is now the one definition of a floor), `pipeline/slides/slide_05_statistical_screen/_render_tables.py`
("One claim per line"). Engine `METHOD_VERSION` is `2026-11-one-claim-per-line`, which invalidates
cached reports: the screen has to be re-triggered to see any of this.

Earlier steps: [`STATS_NULL_FLOORS.md`](STATS_NULL_FLOORS.md) (step 4),
[`STATS_MATERIALITY.md`](STATS_MATERIALITY.md) (step 5),
[`SCREEN_SCORING.md`](SCREEN_SCORING.md) (the rubric all of this is measured against).
