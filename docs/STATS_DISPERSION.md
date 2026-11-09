# Dispersion: how much evidence a year of bad luck is worth

Every test on the statistical screen used to ask the same question: *is this gap bigger than
counting error allows?* On an actuarial book that is the wrong shape of question. Claims on a
line are not independent draws around the assumption. A reinsurance treaty, a pricing change,
a claims-handling initiative, a re-underwritten cohort, a catastrophe year — all of these move
whole years of a line together, and nothing in the expected basis knows they happened. Ignore
that and a line with five thousand claims a year looks precise enough to make a 0.5% deviation
look decisive, and the screen fills with findings that are the portfolio breathing.

This is what [`_dispersion.py`](../pipeline/insights/stats/_dispersion.py) measures, and why the
screen's numbers moved when it went in.

## What φ is

For each line, φ is the ratio of the scatter actually present in that line's A/E path to the
scatter Poisson counting alone would produce. φ = 1 means the line is as quiet as its claim
counts account for. φ = 30 means the years move thirty times as much as the counts justify, and
that evidence of a deviation is worth thirty times less than the raw deviance suggests.

Every deviance-based test in the package takes φ as a divisor before it becomes a p-value — the
textbook quasi-Poisson correction, which was cheap here because every test was already a
deviance test, so the correction is one divisor rather than a rewrite:

| Where it enters | What changes |
|---|---|
| `one_sample_test` (level, factor outliers, recovery) | deviance ÷ φ |
| `two_rate_test` (period shift, cell-vs-rest-of-book) | deviance ÷ φ |
| `best_single_changepoint` | deviance gain ÷ φ, so a break must beat ordinary movement, not just counting error. The break *year* is unaffected — a constant divisor cannot reorder candidates |
| Intervals (`Byar`) | log half-widths × √φ, so the interval beside a corrected test no longer promises precision the test refuses to grant |
| Leave-one-year-out sensitivity | the same test at the same standard |
| Evidence precision floor (d40) | ±1.96/√claims × √φ — "±0.0% precision" on a volatile line stops being a claim |
| Mann–Kendall, Theil–Sen, Gini, χ²/d.f. goodness-of-fit | **unchanged** — dispersion inflates variance, not the ordering of years, so scaling a rank statistic would be arithmetic with no referent |

φ is a property of the **line**, estimated from the whole line's unsplit year series. A cell
inherits its line's φ as a floor: year effects are book-wide, and a cell with nine claims in a
year has no standing to assume they missed it. That is stated in the method text of every
finding that relies on it.

## How it is measured

`y_t = log((A_t + 0.5) / E_t)` per year, then:

1. **Shape first.** The best-fitting simple shape is subtracted from the log path: a constant, a
   Theil–Sen trend, a step, or two steps. Steps must *earn* their degrees of freedom — see the
   floors below — otherwise ten noisy points get fitted as a story.
2. **Robust scale.** The scatter left behind is `1.4826 × MAD` of the residuals, not the standard
   deviation: a shock is a handful of years, and a mean-of-squares estimate widens around it.
3. **Poisson reference.** Divided by `√mean(1/A_t)`, the counting-error scale for those same
   years. Their square is the raw φ.
4. **Small-sample correction.** Selecting the best of several shapes on ten points throws away
   real scatter — badly. The size of that bias is measured at runtime by Monte Carlo: run the
   same estimator on 240 synthetic Poisson-only series of the same length, whose true φ is 1 by
   construction, and the median shortfall is the divisor. 10 years costs ×1.86, 6 years ×3.41.
   No constant in the module was chosen by eye, and the correction is verified volume-invariant
   between 100 and 30,000 claims a year.
5. **Guard rails.** `φ ∈ [1, 40]`, and below six priced years nothing is estimated at all: the
   line reports `credible=False`, keeps φ = 1, and the screen says so. The floor is the
   asymmetric one that matters — **a line's dispersion can silence a finding, never create
   one.** Nothing in this layer is allowed to be more confident than counting error because it
   fitted ten points.

### Why shape comes first

Measuring raw scatter is not enough, and the arithmetic is uncomfortable rather than subtle. A
three-year ×1.5 shock inside ten years raises the naive scatter of the log path fivefold; a
five-year shock sixtyfold. An estimator that reads that as φ has agreed to be blind on exactly
the lines it was built to examine: the shock excuses itself by the noise it caused.

Removing shape fixes it, but only if the shape models are strong enough, and every shape added
cuts the other way — a model flexible enough to absorb a shock is flexible enough to absorb
noise. So the step and two-step candidates are accepted only on measured evidence. Best
deviance gain over ten years, measured on a thousand-claim line:

| | best one-step gain | best two-step gain |
|---|---|---|
| pure Poisson noise | 9.8 (99th pct) | 12.1 |
| σ = 0.05 year-to-year volatility | 36.0 | 45.7 |
| σ = 0.10 volatility | 95.5 | 125.5 |
| planted ×1.28 shock, 2 years | 72.7 (median) | 140.3 |
| planted ×1.5 shock, 3 years | 419 | — |

The floors sit in the gap: **45** for one step, **60** for two. Volatility is not fitted as
structure; anything the corpus plants on a line of this size is modelled as the shape it is.
The two floors are independent — a short block in the middle of a series cannot be isolated by
one boundary at all, so the two-step must be judged on its own bar rather than as an upgrade on
an accepted one. (It was nested at first, and a two-year mid-window shock was therefore
impossible to model: its own φ inflated to 5.4 and swallowed it. That is the failure mode this
whole layer exists to prevent, hiding inside the fix for it.)

### What the estimator actually reads

Monte Carlo, 100–120 draws each, ten years, a thousand claims a year:

| planted truth | true φ | median φ̂ | ratio |
|---|---|---|---|
| pure Poisson | 1.0 | 1.00 | 1.00 |
| Poisson on a thin line (300/yr) | 1.0 | 1.00 | 1.00 |
| +5%/yr drift | 1.0 | 1.00 | 1.00 |
| ×1.5 shock, 2 years | 1.0 | 1.00 | 1.00 |
| ×1.28 shock, 2 years | 1.0 | 1.00 | 1.00 |
| ×1.5 shock, 5 years | 1.0 | 1.00 | 1.00 |
| ×0.62 drop, 3 years | 1.0 | 1.00 | 1.00 |
| drift *and* shock together | 1.0 | 4.26 | 4.26 |
| σ = 0.05 | 3 | 4.08 | 1.36 |
| σ = 0.10 | 11 | 6.88 | 0.63 |
| σ = 0.20 | 41 | 14.8 | 0.36 |

And on the shipped bundle, whose four planted controls are a clean line, a volatile line, a
drifting line and a shocked line — the ready-made test set:

| line | planted | naive raw scatter | φ now | shape it explained itself with |
|---|---|---|---|---|
| Death | *(nothing)* | 0.98 | **1.00** | trend |
| TPD | +0.10/yr drift | 28 (drift read as noise) | **1.00** | trend |
| IP | ×1.5 shock 2020–22 | 59–68 (shock read as noise) | **1.12** | two steps |
| CI | σ = 0.20 volatility | 33–39 | **13.3** | two steps |

The two contaminated readings are the deliverable: drift and shock are subtracted rather than
counted, while genuine volatility is still caught.

## What it did to the screen

Shipped bundle `mixed_signals_d1v1s1r1_20260921_173756`:

| | before | after |
|---|---|---|
| controls found, strict | 3/4 | **3/4** |
| controls found, loose | 4/4 | **4/4** |
| problem claims | 25 | **21** |
| precision | 12.0% | **14.3%** |
| precision on planted-shape claims | 25.0% | **30.0%** |

Validation corpus, 19 generated books (3 unscorable), 38 planted controls:

| | before | after |
|---|---|---|
| strict recall | 26/38 (68.4%) | 25/38 (65.8%) |
| loose recall | 34/38 (89.5%) | 31/38 (81.6%) |
| claims per book | 11.95 | **9.63** |
| precision | 11.5% | **13.7%** |
| precision on planted-shape claims | 30.6% | **32.9%** |
| claims on clean lines | 70 (1.67/line) | **56 (1.33/line)** |
| off-vocabulary claims | 142 | **107** |
| duplicates | 19 | 18 |

The recall cost is smaller than it looks. Three of the four lost loose credits were claims that
should never have counted — a volatile line "found" because a period-shift test fired on its
noise, a cell claim that happened to land on the right line. One strict loss is real and is
named below. The precision gain is where the leak was: 21% fewer claims, and **20% fewer false
claims on lines with nothing planted**, which is the number that decides whether a reviewer
trusts the screen.

## What it cost, stated plainly

1. **A short shock on a thin line is read as volatility.** The floors are absolute deviance
   units, so required evidence scales with the size of the line. In one corpus book Death runs
   528 claims a year and carries a planted ×1.28 two-year shock; its best two-step gain is ~29
   against a floor of 60, so the shape is refused, φ reads 5.4, and the shock falls below the
   level test. That is the one strict control lost. It is not fixable by tuning the floor:
   at that volume a ×1.28 two-year block and σ≈0.06 year noise are *the same likelihood*, so any
   bar low enough to catch the first will fit the second as structure and give back the precision
   this step bought. The bar is where the measurement says the two separate, and the cost is one
   control in thirty-eight.
2. **Strongly volatile lines are under-read**, by about half at σ = 0.20: the two-step shape eats
   part of the genuine noise. Tests there are therefore ~√2 more confident than they should be.
   The proper fix is the missing shape — a line that volatile should be *reported* as volatile
   rather than half-excused, which is step 3 of the plan, not a lower floor here.
3. **Drift plus shock together over-reads** (φ ≈ 4), so a marginal effect sitting on a deteriorating
   line gets suppressed. Detectable effects of that description still clear easily; marginal ones
   are the ones the screen was never entitled to claim anyway.

## Where you see it

* The statistics tab has a section, **How noisy each line actually is**, with each line's φ, its
  90% interval, the shape allowed for, how many years and claims it rests on, and what the screen
  did as a result. A corrected p-value with no published divisor is an unfalsifiable assertion.
* Each finding carries `dispersion_phi` in its statistics and names φ in its method text, and the
  engine hands every detector the same measured value, so a finding quotes the number in the
  appendix rather than a second estimate made on the way to it. A test enforces that agreement.
* The report's dispersion note heads the block a model is prompted with, so the LLM layer can say
  *why* something failed to clear — "the line moves this much in an ordinary year" — instead of
  reporting a bare non-result.

Cost: ~2.6 ms to estimate a line, plus ~0.6 s once per distinct history length for the bias
calibration, cached for the process.

## What deliberately did not change

No detector was added, no shape vocabulary was extended, no threshold was raised, and nothing was
made *more* significant. Volatility is still 0 of 7 in the corpus, because there is still no
shape in the vocabulary for a screen to claim — measuring it is the precondition for naming it,
not the naming. The remaining steps of the plan stand: a single shape contest per line (including
step-then-revert and volatility), null-calibrated floors replacing α/10, materiality gates before
a finding is emitted, and one claim per line with the rest folded into the card.
