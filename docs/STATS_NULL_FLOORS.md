# Null-calibrated floors — what nothing reaches, measured instead of assumed

Step 4 of raising the screen's accuracy and precision. Steps: [scoring harness](SCREEN_SCORING.md)
→ [per-line dispersion](STATS_DISPERSION.md) → [shape contest](STATS_SHAPES.md) → **this**.

Every verdict on this screen was a comparison against a χ² quantile, and every MATERIAL was
"clears α divided by ten", where the divisor ten was a number chosen because it felt
appropriately strict. Neither was measured. A χ² quantile answers a question about a model —
*if counts were Poisson around this expectation, with one break and no more, where would the
deviance land 5% of the time?* — and the answer stops being true the moment the counts are
overdispersed, the years are thin, or the break was hunted for instead of nominated. α/10 was
worse still: the same constant for a 40,000-claim line and a 60-claim one.

Now the screen draws the answer. For each line and each test it simulates that line with
nothing happening in it — its own expectation, its own level where the level is not the thing
under test, its own measured year-to-year scatter — runs **the same statistic the detector
runs** through every simulated decade, and takes the quantiles. Those are the floors, and they
are published next every number they judge.

## What the null is, per test

| Test | Statistic graded | What is free under the null | What that buys |
|---|---|---|---|
| `level` | deviance/φ of the window total against the assumption | nothing — parity is the hypothesis being tested | counting error plus the line's scatter moving the total |
| `period_shift` | two-rate deviance between the halves at the fixed midpoint | the line's level | the two halves drifting apart on their own |
| `changepoint` | best single break's deviance gain/φ, split searched | the line's level | **the search itself** — how far the best of many splits travels on nothing |
| `trend` | \|Mann–Kendall z\| of the A/E path | the line's level | the rank statistic's lumpy null at ten points, and its scale |

`_calibration.py` holds all of it. The statistic is not re-implemented for the simulation —
the detector's own callable is applied to the simulated path, because a calibration built
from a re-implementation would be measuring the re-implementation.

Floors are expressed as a **permutation p** and the α conventions are kept. That is deliberate:
severity thresholds, interval-agreement checks and every leave-one-year-out pass compare
against α and α/10, and swapping in raw floors would have meant touching all of them and
re-explaining the page. Instead the p they are compared against became an honest one, and the
floors ride along as the same figure with its units put back on.

The floors are **order statistics of the same draws that define the grade**, so the published
threshold and the verdict are literally one count, not two estimators of a tail. `material`
means: no more than one draw in a hundred came this way. A permutation p cannot go below
1/(draws+1) = 0.0005, which is coarser than the χ² figures it replaces and far more concrete
— "nothing in two thousand shapeless decades came close" is a claim the drawing supports.

## The floors reproduce theory where theory holds, which is what makes them trustworthy

| Line | Level watch floor | χ²₁ at 5% | Break watch floor | χ²₁ at 5% |
|---|---|---|---|---|
| clean, 1000 claims/yr | 3.7 | 3.84 | 5.0 | 3.84 |
| thin, 60 claims/yr | 3.4 | 3.84 | 6.2 | 3.84 |
| volatile, σ≈0.15 (φ≈13) | 5.6 | 3.84 | 6.9 | 3.84 |

Thick and well-behaved lands on the textbook, which is the check that the generator is right —
if that row were wrong, every "the null says otherwise" elsewhere would be an artefact of the
drawing rather than a fact about the data. The departures are the point:

- **A searched break has a measurably higher bar**, 30–80% above the χ²₁ threshold. It should:
  the winner is the largest of several correlated candidates, and a χ²₁ tail knows nothing
  about that. This is multiplicity charged by measurement instead of by a Bonferroni guess.
- **A volatile line's window total wanders** more than φ alone allowed: its floor is 5.6, not
  3.84. So CI's whole-window level now needs 47% more deviance to be called a level shift.
- **The rank test's floor is slightly kinder than its own formula.** At ten years the
  achievable Mann–Kendall z values are lumpy and the tie-corrected normal approximation is
  conservative: the floor came out 1.79–1.97 where the formula says 1.96. So a couple of
  trend findings are now WATCH that the old p suppressed. The calibration goes both ways; it
  is not a tightening everywhere, and pretending otherwise would be the same sin as α/10.
- Being rank-based, the trend floor is **invariant to the line's volume and scatter**, and
  rightly so — adding noise to a shapeless decade reorders nothing in expectation.

One claim I had to retract on the way: at 500 draws the thin line's MATERIAL floor looked 66%
stricter than χ² (13.1 vs 7.9). That was two points estimating a 99.5th percentile, not a
discovery; with the draws counted properly it is ~8.1, close to theory. The material floor
still reads ~10% low against an 8,000-draw reference, which is why 2,000 is the floor of
tolerance here rather than a convenience.

## What the null exposed: the break test had never measured a break

The audit that motivated this step printed, for the shipped book's IP line, a changepoint
statistic of **285.80** — identical to its level statistic, and a "shapeless" null that
routinely reached 342. A break test whose null cannot distinguish a break from a level offset
is not a break test.

`best_single_changepoint` fitted each side's level and then asked for the deviance around it —
computed on the **segment totals**. Around their own totals the fit is exact, so the deviance
was identically zero, every candidate split tied at "the line's distance from parity", and the
reported break year was whichever year the scan happened to reach first:

```
step at 2020:  split 2017: 580.82  split 2018: 580.82  …  split 2023: 580.82
picked break: 2018
```

The fix is the comparison the function's own docstring described: residual deviance summed
**year by year** around the fitted level, one level versus two, so the split that actually
explains the movement wins. `d20_changepoint` carries a second copy of the scan (it scores
every candidate to show the runner-up) and had the same bug written out as
`poisson_deviance(pre_obs, pre_obs)`; both are fixed and pinned to agree to 1e-9, because the
detector refuses a verdict when its two routes disagree.

What that had been doing to the output: every line sitting off assumption was emitting a
MATERIAL break claim at its first candidate year. On the shipped book, IP Termination — which is
a level offset and nothing else — claimed a break at 2017. After the fix:

| | before | after |
|---|---|---|
| IP break | 2017, "improvement" 285.80 (= its level deviance) | **2020**, improvement 219.32 graded to 6.1 after φ |
| IP Termination break | MATERIAL at 2017 | **info** — 0.79 deviance where nothing reaches 6.8 |
| Break claims credited across the corpus | 15 | **24** |

## Costs

+5.0 s on a five-line book: 4.5 s → 9.4 s. Most of it is the break search, at ~0.6 s per
line, because two thousand decades each have to be searched over every split. `NULL_DRAWS`
(2,000) is the knob: halving it halves the cost and makes the material floor meaningfully
noisier, which is the wrong direction for the strictest tier on the page.

Two thousand draws also means a permutation p bottoms out at 0.0005 and a statistic beating
*everything* is reported as beating everything, not as `1e-40`. That is a loss of false
precision, and worth it.

## Where you see it

- **Appendix — "What nothing reaches, line by line"**: every line/test pair, the statistic on
  this line, the 5% and 0.5% floors, the largest the null managed, and the verdict those
  numbers earn.
- **Every graded card**: `p vs this line's own noise`, the two floors, and *Verdict judged
  against* — which says `null-calibrated` or names why it fell back to the analytic test.
- **The prompt block** gains a header line, so a model summarising the screen cannot present a
  calibrated p as if it were a χ² one.
- `METHOD_VERSION` is now `2026-10-null-floors`, which invalidates cached reports: several
  hundred findings changed severity or subject.

## What deliberately did not change

- **The cell χ² tests (`d30_factor_outlier`, `d50_hypothesis`) are not calibrated.** They
  ignore the year, which is step 6's reconditioning; calibrating the current form would be
  measuring a statistic that is about to be rewritten.
- **The recovery line's tests are not calibrated** either. Its "years" are claim-year
  durations along a recovery curve, and its null is a different object that deserves its own
  treatment rather than a borrowed one.
- **Intervals are still Byar widened by √φ, and still checked against the analytic test.**
  That check exists to catch arithmetic errors — the interval and the χ² are the same model,
  so if they disagree one of them is wrong. Grading severity by a stricter measured floor
  means a card can now say "the interval excludes parity while the verdict is nothing", and
  that is not a contradiction: the interval is the anti-conservative one.
- **The shape contest keeps its own calibration** ([step 3](STATS_SHAPES.md)): same drawing
  machinery, different null — shapes against shapeless, rather than a statistic against
  nothing. Both now share one null generator so "this line's noise" cannot mean two things.
- **α and α/10 stay.** They are conventions, and conventions are allowed; what was not allowed
  any more was applying them to a p that assumed a model the data does not satisfy.
- **The leave-one-year-out checks now use the same null as the verdict they are checking.**
  Judging a sensitivity flip by a χ² threshold while the headline was graded by a measured one
  would have had the sensitivity column answering a different question from the card.

## What it did to the score

Shipped book (`data/mixed_signals_d1v1s1r1_20260921_173756`):

| | step 3 | step 4 |
|---|---|---|
| controls found, strict | 4/4 | 4/4 |
| claims · precision | 24 · 16.7% | 25 · 16.0% |
| claims in the planted vocabulary | 13 at 30.8% | 14 at 28.6% |
| severity split (mat/watch/info) | 19 · 10 · 45 | 17 · 12 · 45 |
| IP's break | claimed at 2017 | claimed at **2020**, inside the planted block |
| IP Termination's break | MATERIAL (false) | not claimed |

Corpus, 19 books / 38 planted controls:

| | step 3 | step 4 |
|---|---|---|
| strict recall | 33/38 (86.8%) | **34/38 (89.5%)** |
| loose recall | 36/38 (94.7%) | 36/38 (94.7%) |
| claims | 229 | 240 |
| precision | 14.41% | 14.17% |
| duplicate claims | 37 | **30** |
| claims with the right dates | 25/33 | 25/34 |
| break claims credited / false | 15 / 16 | **24 / 23** |
| level claims credited / false | 16 / 16 | 16 / 15 |

Duplicates fell by seven because level-offset lines stopped emitting a break claim alongside
their level claim. Break credits nearly doubled — the detector is now seeing movement it was
blind to. Precision wobbled down 0.24 points because seeing more real movement also means
more claims about movements the planted rubric files under a different shape name: a drift
that reads as a step is a true observation and a false claim at once, and the corpus picked up
seven of those. That is exactly the debt step 6 exists to pay — one claim per line, with the
shape contest as the verdict and the single-question detectors folded into its card as
evidence instead of competing with it.
