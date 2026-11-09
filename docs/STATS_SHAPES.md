# Shape: one answer per line, chosen in the open

The screen asks a line nine questions and prints nine cards: is its level off, did it break,
has it drifted, has the second half moved, is a cell out of line, does the assumption's shape
fit. Each answer is defensible on its own. What no card said was the thing an underwriter acts
on — **what actually happened to this line, where and when**. A line does not have nine
deviations. It has one, with a shape, and the shape is the actionable part: "IP has been
running high since 2015" is an observation; "IP ran ×1.5 from 2020 to 2022 and came back" is
an investigation, with a date, a direction and a size.

This is the layer that answers that question, and the one that finally lets the screen say the
word *volatile*. Before it, extra year-to-year scatter could be measured and divided by
(see [STATS_DISPERSION.md](STATS_DISPERSION.md)) but never *stated*, so a volatile line
arrived as several confident shape claims about a movement that had not happened. On the
scoring corpus that gap was total: **0 of 7 planted volatility controls were named**, while 5
of them produced a wrong shape claim instead.

## What a line is asked

One answer per line: a **shape**, a **window**, a **direction**, and a **size** in claims.
Five candidates, each fitted twice — once with the line's variance pinned to counting error,
once with a free year-to-year variance on top:

| candidate | parameters charged | what it claims | the alternative it has to beat |
|---|---|---|---|
| `flat` | 1 | the line sits off its assumption and stays there | — (this is the baseline) |
| `drift` | 2 | a sustained move across the window | flat, and a noisy flat |
| `step` | 2 + 1 per searched year | a permanent shift: before is not after | flat, and a noisy flat |
| `shock` | 2 + 2 searched years | a block of years at a different level that **reverts** | `step` — the return is the claim |
| `flat + σ` | 2 | no level change, just years that move far more than their counts justify | every shape above |

Charging a parameter per searched break position is not decoration: a break chosen because it
fits best has already been selected on the noise, and a contest that scores it as though the
position had been nominated in advance rewards that choosing.

## How they are compared

A penalised likelihood on log A/E, weighted by the variance each model itself assumes:

```
score = −2·logL + k·log n        logL over years, variance = 1/claims + any fitted σ²
```

so a model cannot buy significance by inflating the noise it is judged against, and — the part
that makes volatility a candidate rather than an excuse — **"a step at 2020" and "no step,
just a noisy line" are scored on the same ruler**. That comparison had never been possible
before: every other test on the screen divides a deviance by a dispersion figure supplied from
outside, so a shape and a noise level were never in the same contest.

The winner is reported with what it beat and by how much, on the card. A verdict whose margin
of victory is invisible is a guess with better typography.

## The hard part: what "better than noise" is measured against

A shape's evidence is its margin over the **best explanation with no shape in it** — not over
counting error alone. Getting that right took three attempts, and both wrong ones are worth
recording because they fail in opposite directions.

**First try — simulate shapeless lines at counting error only.** The shipped book's CI line,
whose planted control is σ=0.20 volatility, came out as a *drift of +33%, material*, on a
margin of 283. The margin was nonsense: it was measured against a flat line at Poisson noise,
which a σ=0.20 line demolishes no matter what shape it is given. The drift itself beat the
volatility model by **0.34 points** of penalised likelihood — a coin flip decided by the luck
of one decade, reported as a material finding.

**Second try — simulate the line's shapeless scatter, i.e. the variance the flat fit
shows.** Over-corrected completely: a shock's variance *is* most of a shapeless line's
variance, so the null ended up containing fake shocks as large as the real one. Every planted
shape died — 16 draws each of a ×1.5 three-year block, a ×1.28 two-year block, a +10%/yr drift
and a +20% step: **0 of 16 claimed, all of them silenced by a null that had already absorbed
the signal it was testing.**

**What works — borrow the published dispersion φ, which is measured *after* allowing for the
line's own shape.** A shock has already been subtracted from φ, so the null gets the noise the
line has once its shape is admitted: enough to stop weather passing for a shape, not enough
to let a shape off its own hook. Same harness, φ passed:

| line | claims at α | as a shape | as volatility | wanted |
|---|---|---|---|---|
| clean, 1000 claims/yr | 1/16 | 1 | 0 | ≈ α |
| clean, 300 claims/yr | 1/16 | 1 | 0 | ≈ α |
| clean, 120 claims/yr | 1/16 | 1 | 0 | ≈ α |
| σ=0.20 volatility | **0/16** | 0 | 0 | no shape |
| σ=0.10 volatility | **0/16** | 0 | 0 | no shape |
| σ=0.06 volatility | **0/16** | 0 | 0 | no shape |
| shock ×1.5, 3 years | 16/16 | 16 | 0 | shock |
| shock ×1.28, 2 years at 500/yr | 16/16 | 16 | 0 | shock |
| drift +10%/yr | 16/16 | 16 | 0 | drift |
| step +20% at 2020 | 16/16 | 16 | 0 | step |
| drift + shock together | 16/16 | 16 | 0 | one of them |

False shape claims on clean lines sit at ~6%, which is α doing its job. Volatile lines invent
nothing. Every planted shape is found and dated.

One bug hid inside the second attempt and is worth naming because it *looked* like a
conservative calibration: the null drew **one** year-effect path and resampled counting noise
around it 200 times. That simulates one particular decade twice, not 200 decades — when the
draw happened to be smooth, the null found no shape at all, its 95th percentile collapsed to
exactly 0.0, and any positive margin on the real line scored the finest p available. The noise
must be redrawn on every draw. There is a test for the collapse, since the symptom was
"everything is material", which is easy to nod through.

## One line, one claim

A line gets exactly one claim, in order of what actually beat its null:

1. **its shape**, if the shape's calibrated p clears α;
2. otherwise **its volatility**, if the dispersion interval credibly excludes counting error —
   material when the whole interval sits at or above a doubling of it;
3. otherwise nothing, and the card says so.

Two claims on one line are two ways of being wrong about it. Severity uses the same calibrated
p: the finest value the calibration can report is 1/(draws+1) = 0.005, which happens to match
the screen's existing material level, so MATERIAL here means *nothing in 200 shapeless draws
came close* — a more concrete standard than a χ² quantile nobody checked. Because the search
is charged inside the calibration, `tests_run` is **one** contest, not nine tests: charging
nine would pay for the same multiplicity twice.

A volatility claim bills no claims. It describes how a line moves, not a movement it made, so
putting an excess against a fitted level there would bill the reader for a shift nobody
claimed.

## What it did to the screen

The shipped book's four planted controls are a clean line, a volatile line, a drifting line
and a shocked line — four different truths, one line each:

| line | planted | screen now says | severity |
|---|---|---|---|
| Death | nothing | "flat at 1.003×, no better than a shapeless line manages" | context |
| CI | σ=0.20 volatility | "no shape beats its own noise… its years scatter φ=13.3× what its claim counts justify (6.9–39.1 over 10 years). The line is volatile, not moving." | material |
| IP | ×1.5 shock 2020–2022 | "2020–2022 ran ×1.49 the level of the years around it and came back; +2,411 claims in those years" | material |
| TPD | +0.10/yr drift | "drift of +87% across 2015–2024, +7.2% a year, +2,544 claims against where it started" | material |
| IP Termination | whole-window ×0.70 | flat at 0.885× — a level, not a shape, so the level and recovery cards own it | context |

Scoring, 19 generated books and 38 planted controls:

| | before (dispersion only) | after (shape contest) |
|---|---|---|
| controls found strictly | 25/38 (65.8%) | **33/38 (86.8%)** |
| controls found loosely | 31/38 (81.6%) | 36/38 (94.7%) |
| claims | 183 | 229 |
| precision | 13.7% | **14.4%** |
| claims on clean lines | 56 (1.33/line) | 68 (1.62/line) |
| claims with the right dates | 8/25 | **25/33** |
| volatility controls named | **0/7** | **7/7** |
| shock controls | 15/18 | 16/18 |
| drift controls | 9/11 | 9/11 |
| duplicate claims | 18 | 37 |

Shipped book: 3/4 → **4/4** strict, 21 → 24 claims, precision 14.3% → 16.7%, right dates
2/3 → 4/4, and no wrong-shape claim anywhere on it.

## What it cost, stated plainly

- **Duplicates roughly doubled, 18 → 37.** The contest states a line's shape while
  `level`, `changepoint`, `period_shift` and `trend` keep stating theirs, so one control now
  earns four claims and one credit. This is the known, planned cost: the contest is the
  verdict and the older cards are its evidence, and folding them into its card is the next
  step. Precision still rose, because the new claims earn credit; in-vocabulary precision fell
  32.9% → 27.1% purely because there are 46 more of them.
- **46 more claims to read** (9.6 → 12.1 per book), 12 of them on lines with nothing planted.
- **Drifts are still 9/11.** Two drift controls are read as steps; a drift and a step are
  close in likelihood on ten noisy points and the contest picks the one that fits better,
  which is not always the one that is true.
- **~0.5 s per line**, nearly all of it the 200-draw calibration. Cached by year count would
  be cheaper; the calibration is per-line on purpose, since the null depends on the line's own
  volume and dispersion.
- The contest can still name a shape that is not the planted one when the two are genuinely
  hard to separate, and it will say so honestly: the card prints the runner-up and the margin,
  and calls a margin under 2 points thin.

## Where you see it

Slide 5 groups the contest first, under **What shape the deviation has**: one card per line,
the winner's fitted shape drawn as flat runs across the year path (three runs for a block, so
the return is visible and not just asserted), the runner-up and its margin in the note, and
every candidate's score in the export. The contest's verdict and its margin are also in the
prompt block the model is given, so it can say "volatile, not moving" — with the numbers to
back it — instead of inheriting four shape claims and picking one at random.

## What deliberately did not change

- **The older detectors still run and still claim.** They are the evidence layer; retiring
  their claims into the contest's card is a separate change, not a side effect of this one.
- **`α/10` floors elsewhere stand.** Null-calibrated floors for the other detectors are their
  own change; here the calibration is inside the contest and does not touch them.
- **Cell claims are still off-vocabulary**, and the χ² that produces them still ignores the
  year.
- **A whole-window level is stated, not claimed.** It is the contest's baseline, and the level
  card already claims it; two claims for one fact would have been a regression dressed as a
  feature.
