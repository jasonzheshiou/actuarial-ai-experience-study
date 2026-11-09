# Step 7 — a pocket is only news if it moved differently from its own line

After step 6 the screen claimed 148 things per 19 books, and **66 of them were factor-level
pockets** — "Occupation Class = SA at 1.40× its pricing" — a class the scorer has no vocabulary
for and could never credit. Two possible diagnoses, and they need different work: either the rubric
was blind, or the claims were wrong.

## 0. First, is there anything to match?

Every control in the corpus, enumerated from the generator's own notes:

```
6 × ci_shock_factor          3 × ip_volatility_sigma
5 × death_drift_slope_per_year   2 × tpd_drift_slope_per_year
4 × tpd_shock_factor         2 × ip_recovery_diagnosis
4 × ip_shock_factor          1 × ci_drift_slope_per_year
3 × ip_drift_slope_per_year  1 × death_volatility_sigma
3 × ci_volatility_sigma      1 × death_shock_factor
```

Thirty-eight controls, every one keyed on a benefit line. The only factor-keyed plant in
existence (`ip_recovery_diagnosis`) is a recovery factor *applied through* a diagnosis, and its
truth unit is still line-level. **There is no cell-level ground truth to score against**, so a
"cell vocabulary" in the rubric would have matched nothing, and each of those 66 claims was a false
positive for this corpus by construction. The lever could only be the detector.

That is a real limit on the evaluation, and it should be said plainly: pocket claims can be judged
here for *coherence and error* but never for *accuracy*. What follows therefore attacks the parts
that are checkable without ground truth — what the statistic actually measures, and what the screen
is entitled to conclude from having looked in twenty-eight places.

## 1. What the parity test was actually measuring

`d30` asked whether a level met its own pricing: deviance of actual against expected, over parity,
widened by the line's dispersion. That is a legitimate quantity and a misleading claim, because a
level's expectation is a year-by-year thing while its claims arrive in whatever years the level is
written in. Plant a shock on the line — ×1.5 over 2020–2022, the corpus's commonest control — and
every level whose exposure leans into those years comes in above parity, sharply and consistently,
with nothing wrong about it. The largest "pockets" in the old stream were exactly that:

| the corpus's loudest pockets | against its own pricing | against its own line | old verdict | new verdict |
| --- | --- | --- | --- | --- |
| CI · Occupation Class = SA | 1.400× | 1.060× | MATERIAL | watch |
| IP · Smoker Status = Smoker | 1.224× | 1.046× | MATERIAL | watch |
| IP · Occupation Class = Blue Collar | 0.902× | 0.959× | MATERIAL | watch |
| TPD · Occupation Class = White Collar | 0.896× | 0.946× | MATERIAL | watch |
| **IP Termination · Diagnosis = Other** | 0.654× | **0.690×** | MATERIAL | **MATERIAL** |

The last row is why this is a fix and not a silencer: a planted diagnosis offset still clears
everything after conditioning, because it genuinely moves apart from its line. No threshold move
could have produced that column — several of the artefacts were bigger than the real finding.

There is a second, duller problem with claiming a pocket on a line already claimed at line level:
"this level ran 1.21× where its line ran 1.15×" is a restatement of the line's claim at another
granularity, which is another reason the scorer could only hear noise.

## 2. The conditioned statistic

`pipeline/insights/stats/_pockets.py`. Ask what the level would have run at **had it moved exactly
with its own line in each year**:

```
Ê_level = Σ_years  E_level,y × A/E_line,y         (A/E_line,y from the line's own yearly path)
statistic = deviance(claims, Ê_level) ÷ φ
```

Years the two frames do not share come out of **both** sides of the test, never pro-rated: inventing
exposure and then grading a claim about it is worse than a smaller test, and the card publishes
`coverage_vs_line` to say how much of the level was left. A level with under half its exposure
outside the line's describable years gets no conditioned test at all, and says so — a floor
measured on a minority of the data cannot judge a claim about all of it.

The null is drawn, not tabulated: this line's measured year-to-year noise, applied to the
conditioned expectation at this pocket's own size, run through the same deviance, 2,000 draws,
floors as order statistics from the same `floors_from` every other calibrated test uses. A pocket
cannot describe its own dispersion — 500 claims across ten years measures nothing — so it inherits
the line's, which is what the analytic χ² had quietly assumed all along; the difference is that now
it is priced rather than assumed. Sanity check, pinned in the tests: on genuinely Poisson data the
simulated floor reproduces χ²₁'s 5% point (3.84).

Sanity check on the confound itself, also pinned: a level that merely rode its line's shock reads
1.28× against parity and 1.00× against the line, and the conditioned test calls it nothing.

## 3. Charging the twenty-eight tests that were actually run

`d30` screens every level of a measure — 28 per line on these books — and reports the three worst.
It has always *published* that number (`tests_run`, and the detail table carries all 28); it never
*paid* for it. Screening 28 levels at α = 0.05 produces a 1.15× about once a line by construction,
and three claims per line was exactly where those landed.

Step 5 had deliberately excluded pockets from the multiplicity gate, for a correct reason: their p
was an analytic χ² under measured overdispersion, so correcting it would have been arithmetic on
the wrong distribution. That reason lapsed the moment the p became a permutation p. Pockets now take
the stream gate, and their family is the **levels screened**, not the line's handful of line-level
tests — so a watch must clear p ≤ 0.0018 rather than 0.05, and the gate says "across 28 tests on
this level" when it withholds one.

## 4. Measured

| | claims |
| --- | --- |
| entering step 7, on the parity basis | 66 |
| same statistic against its own simulated null (no conditioning) | 50 |
| conditioned on the line's own yearly experience | 33 |
| plus the multiplicity of the levels actually screened | **3** |

Roughly half the reduction is the conditioning and half is the multiplicity charge — and the two
are not interchangeable: conditioning removes a *wrong statement*, the gate removes a *statement
the screen had no right to make*.

Whole-corpus, with the same scorer and the same 38 controls:

| corpus, 19 books | after step 6 | after step 7 |
| --- | --- | --- |
| controls credited (strict) | 34 / 38 | **34 / 38** |
| problem claims | 148 | **83** |
| precision | 23.0% | **41.0%** |
| false positives per book | 6.0 | 2.6 |
| claims per book | 7.8 | 4.4 |
| cell-level claims | 68 | 3 |
| claims on lines with nothing planted | 50 | 14 |
| duplicates | 13 | 13 |
| loose recall / right dates | 94.7% / 25 | 94.7% / 25 |

No control moved, loose recall and right dates identical: the 65 claims removed were not carrying
any credit.

Shipped book (CI volatility, TPD drift, IP shock, IP Termination Mental Health offset, Death clean):

| shipped book | after step 6 | after step 7 |
| --- | --- | --- |
| controls credited | 4 / 4 | **4 / 4** |
| problem claims | 14 | **11** |
| precision | 28.6% | **36.4%** |
| claims on the clean line (Death) | 2 | **0** |
| duplicates | 3 | 3 |
| goodness-of-fit / factor claims | 6 | 3 |
| engine duration | 11.0 s | 11.5 s |

Death — the line generated untouched — no longer produces a single claim on this screen. It used to
produce two pocket claims and four goodness-of-fit "rejections".

The three surviving pockets on the shipped book are `Diagnosis = Mental Health` at 0.799× against
its line (−1,153 claims, the planted offset), plus `Other` +222 and `Cardiovascular` +140 — the
same event seen three ways, because a re-weighting of one diagnosis pushes claims into its
neighbours. On the corpus the third survivor is exactly that: a pocket claim marked *duplicate of
the claim already credited* to the recovery control.

## 5. A defect found on the way

`d30` published `p_vs_parity: 0.0` for its strongest findings — `round(1.1e-137, 6)`. Zero is the
worst figure to put in a ledger a model quotes from: it reads as "no evidence" to a reader skimming
the column and licenses "p = 0" as a sentence no test supports. The goodness-of-fit detector already
had the rule (below 1e-6 the exponent is the figure); the convention is now one function,
`_stats.tight_p`, used by both, and the Mental Health pocket prints `1.149e-137`.

Proving this up also produced a self-inflicted error worth recording: the first probe read
`stats.get("p_vs_parity") or 1.0`, which turned every overwhelming p into **1.0** — the exact trap
the goodness-of-fit module's docstring warns about, walked into while auditing it. It made a good
result look like a bad one until the arithmetic was recomputed independently of the published
figure.

## 6. What did not change

Cost: the engine went from 11.0 s to 11.5 s on the shipped book — fifteen calibrated nulls, at most
three per measure, because only the *reported* levels are conditioned. Screening is unchanged: all
28 levels per line are still interrogated, ranked and displayed; the majority are simply not graded
against a simulated null, because nothing is published from them.

Two defects surfaced on the way, both worth recording because neither was in the code being changed.

- **The card formatter was crashing.** `_format.format_statistics` unpacked every entry of its label
  table as a pair, and the table had acquired three-element entries in step 5 and bare labels in step
  6. Twenty-four of the shipped book's twenty-seven cards raised `ValueError`. The screen had been
  "verified" by a health check and a look at one card, and the first tab happened to render the cards
  that still worked. `tests/test_slide_format.py` now renders every finding of a real report and
  checks the shape of every label entry, which is the only version of "the screen renders" that
  cannot rot: it goes through the same function the screen goes through.
- **A p-value of exactly zero.** See below.

- No other detector's statistic, and no interval. Parity and rest-of-book tests are still computed
  and published on every pocket card, labelled as context — a level's own pricing is still worth
  knowing, it is just not the claim.
- Which levels get *screened* and *displayed*: all of them, as before, with the same ranking score.
  Only the claim's basis and the multiplicity moved.
- The scorer, its rubric and the corpus are untouched, so every number above is comparable with
  steps 1–6.
- Materiality gates (step 5) still weigh what survives; the pocket size bars are unchanged.

## 7. What is left

The 83 claims now partition as: 34 credited controls · 16 wrong shape · 14 on lines with nothing
planted · 13 duplicates of a claim already credited · 4 wrong window · 1 wrong direction · 1 cell
claim the rubric cannot express (2 more sit in the buckets above).

Deliberately not done:

- **No one-claim rule across pockets.** The three IP Termination survivors are one event at three
  levels of one dimension, and the corpus shows the same. Step 6's ownership rule was about shape
  families; pockets have no equivalent. This is now the obvious next cut, and it is not made here
  because the honest rule for "which level owns a re-weighting" needs the same measurement step 6
  needed, and that measurement has not been taken.
- **No cell-level ground truth.** Adding cell controls to the generator would make pockets
  scoreable for accuracy instead of only for coherence; it also invalidates every baseline in these
  documents, so it is a deliberate decision rather than a task.
- **No correction across dimensions.** 28 levels per measure is the family the gate charges. A book
  with five measures is really 140 chances, and the gate is per line — the conservative choice,
  since charging the book instead would take a bite the corpus cannot size.

## 8. Where the numbers come from

```bash
.venv/bin/python -m evaluation.score_screen --bundles corpus \
    --out evaluation/results/corpus_step7_pockets.json \
    --dump-claims evaluation/results/claims_step7.csv
.venv/bin/python -m evaluation.score_screen \
    --bundle data/mixed_signals_d1v1s1r1_20260921_173756 --explain
.venv/bin/python -m pytest tests/test_pockets.py -q
```

Modules: `pipeline/insights/stats/_pockets.py`, `d30_factor_outlier.py`,
`_materiality.py` (pockets charged with their own family), `_calibration.py` (`calibrate` now takes
a conditioning note), `_stats.py` (`tight_p`). Engine `METHOD_VERSION` remains
`2026-11-one-claim-per-line` — this step changes what is claimed, so cached reports must be
re-triggered.

Previous steps: [`STATS_NULL_FLOORS.md`](STATS_NULL_FLOORS.md) (4),
[`STATS_MATERIALITY.md`](STATS_MATERIALITY.md) (5),
[`STATS_ONE_CLAIM.md`](STATS_ONE_CLAIM.md) (6), [`SCREEN_SCORING.md`](SCREEN_SCORING.md) (the rubric).
