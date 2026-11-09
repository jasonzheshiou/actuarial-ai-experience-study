# Measuring the statistical screen

The screen computes findings deterministically, and determinism is not accuracy. Before
this document existed, nothing in the repo could answer "did it find the planted
deviation, and how many things did it claim that were not there" — so every statement
about its quality was a reading impression. The `evaluation/` package answers it, and the
answer is measured against what the generator itself recorded.

```bash
python -m evaluation.score_screen                       # every scorable bundle under data/
python -m evaluation.score_screen --explain            # control-by-control verdict
python -m evaluation.score_screen --bundles ../corpus --out evaluation/results/run.json
```

## What is being measured

A bundle carries `scenario_notes.json`, written by `scripts/generate_mixed_signals.py`
beside the data: which controls were injected, on which line, over which window, in which
direction, plus the realised A/E figures the generator measured after the fact. That is an
answer key, and it makes two questions answerable in the ordinary sense of the words:

- **accuracy** — of the controls that were planted, how many did the screen name with the
  right line, the right shape and overlapping years;
- **precision** — of the things the screen asserted, how many were planted.

The zone rule that keeps that honest: **the screen never reads the answer key.** Only
`evaluation/` opens it. A test asserts it by scanning every file under `pipeline/` for the
strings `scenario_notes` and `screen_truth`, because a detector that could see the key
would score perfectly and nothing in the running app would ever show it.

## The rubric, because it is the whole result

Numbers from a scorer nobody can inspect are decorations. Three rules decide everything,
and all three are inherited from the arena protocol the generator follows.

**What counts as a claim.** Only findings graded `material` or `watch` from `level`,
`changepoint`, `period_shift`, `trend`, `recovery`, `factor_outlier` and `hypothesis`. An
`info` finding is the screen *stating a null* and counting it as a false claim would score
honesty as a mistake. `lapse`, `coverage`, `evidence` and `concentration` are not claims
about the experience — one is outside this generator's vocabulary, two are statements about
the evidence, and one describes the spread of an excess rather than asserting it. Pass
`--include-info` to see what that gate is doing.

**Strict, loose, or false.** Strict means line + shape + overlapping window (and direction,
if both state one). Loose means line and window agree but the shape does not. A loose match
counts towards recall *and* against precision: being told "IP stepped up from 2017" about a
2020–2022 shock points at the right line with the wrong story, which is worse than silence.

**One control, one credit.** The first claim to match a control strictly takes it; the rest
are duplicates, reported separately. The screen currently finds one control four times with
four detectors, and counting that as four findings would reward the exact noise being
measured. Cell-level and goodness-of-fit claims are *off-vocabulary*: they cannot evidence a
planted year-level shape, so they never score as hits — but they are still claims, and they
still cost precision. A cell claim that names the very thing a control changed (the
diagnosis whose recovery rate was multiplied) is allowed through, because that is the
control found by the cell route.

A fourth measurement is not a rule but is the one that bites: **right dates**. A claim whose
window is about the size of the planted one is credited with correct dates; a claim whose
window merely overlaps is not. That is the difference between "it broke in 2020–2022" and
"something changed from 2017 onwards".

## Baseline: 19 generated books, default view

```bash
python -m evaluation.score_screen --bundles corpus --explain
```

```
                                          truth strict  loose claims  prec FP/claim  dupe clean-line
19 books, 3 with nothing planted at all      38    26     34     227   11%     89%     19        70

By planted shape        planted  found  wrong shape  missed
shock                        18     16             1       1
drift                        11      9             2       0
recovery                      2      1             0       1
volatility                    7      0             5       2
```

> **These are the step-1 numbers, kept as the baseline everything diffs against.** The corpus
> currently scores **34/38 strict from 83 claims at 41.0% precision**, after six layers
> landed: per-line dispersion ([STATS_DISPERSION.md](STATS_DISPERSION.md)) — 25/38, 183 claims
> — the per-line shape contest ([STATS_SHAPES.md](STATS_SHAPES.md)), which is what made
> volatility nameable — and null-calibrated floors
> ([STATS_NULL_FLOORS.md](STATS_NULL_FLOORS.md)), which replaced the assumed α/10 with what
> each line's own noise actually reaches, and in doing so exposed that the single-break test
> had never been measuring a break, and materiality gates
> ([STATS_MATERIALITY.md](STATS_MATERIALITY.md)), which decide whether a detected departure is
> worth claiming at all — 26 claims withheld, no controls among them. Each write-up states
> what it cost as well as what it bought.

> **Read this section as the first measurement, not the current one.** It is the diagnosis the
> six layers were built against, kept as taken. Measured today with the same scorer and the same
> corpus: **34 of 38 controls from 83 claims, 41.0% precision**; the shipped book **4 of 4 from 11
> claims, 36.4%**, and no claim at all on its untouched line.

**It finds what it has words for.** Sixteen of eighteen shocks and nine of eleven drifts,
named with the right line, shape and window. That part works, and on the common shapes it
was not luck.

**It has no word for volatility.** Zero of seven, across seven independent plants: five were
announced as some other shape — usually a step, because extra dispersion moves whichever
half-window comparison happens to catch it — and two passed with no claim at all. No
threshold fixes that. A detector cannot report a shape the vocabulary does not contain,
which is the gap the arena's shape contest was built to close.

**Precision is the actual problem.** 227 assertions for 38 planted controls: about 12 claims
a book where roughly two are planted. Of them, 142 are cell-level or goodness-of-fit claims
(legitimate questions, not evidence of a planted shape), 19 are repeats of a control already
credited, and 70 land on lines where nothing was planted — 1.7 claims per clean line. Three
books were generated with *no controls at all* and produced 22 problem claims between them.
Counting only claims in the planted vocabulary, precision is still under a third.

**The dates are usually wrong.** Only 8 of the 26 correct strict hits named a window about
the size of the planted one. Half-window and whole-window claims overlap the truth, so they
count as found, but "IP has been high since 2017" sends an investigator to the wrong years.

### The shipped bundle, for comparison

```
                                          truth  strict loose  claims  prec  fp/claim dupes clean
at first measurement   mixed_signals_…173756   4     3/4   4/4      25    12%      88%      4      2
after the six layers   mixed_signals_…173756   4     4/4   4/4      11    36%      64%      3      0
```

| planted | found? | by |
|---|---|---|
| TPD · drift · 2015–2024 | ✓ | `trend` (Mann–Kendall τ=+1.00) |
| IP · shock · 2020–2022 | ✓ | `period_shift` — window wider than planted |
| IP Termination · recovery · Mental Health ×0.70 | ✓ | `recovery` |
| CI · volatility · 2015–2024 | ✗ | only a loose claim: `period_shift` said *shock* over 2015–2019 |

The CI line is the instructive one. Nothing in the screen can name extra dispersion at an
unchanged level, so a σ=0.20 volatility control arrives as four separate assertions — a
half-window step (MATERIAL), a break in 2017, a rejected goodness-of-fit, an adverse level
— all of them real arithmetic and none of them the thing that happened.

## Generating more books

`scripts/generate_corpus.py` draws control sets — shape family, line, window, magnitude —
runs the generator, and writes both answer keys per book, including `screen_truth.json` so
scoring never depends on prose parsing. Books carry one to four controls and always leave at
least one line untouched, plus `--clean` books with nothing planted, which is where false
claims have nowhere to hide. About 30 seconds a book; `--plan` prints the whole draw before
anything is generated.

```bash
EXPERIENCE_GEN_REPO=/path/to/generator uv run --no-project --python 3.12 \
    --with numpy --with pandas --with pydantic --with pyyaml --with matplotlib \
    --with pyarrow python scripts/generate_corpus.py --count 20 --out corpus --plan
```

## The harness gets measured too

The first corpus baseline was fiction, and it would have stayed fiction if nobody had
noticed one odd number. The transforms find their book through the app's config chain —
environment, then `config.toml`, then the saved sidebar pick — because inside the app that
is the only thing telling them which bundle to read. Headless, the chain still answered, and
it answered with the book the app was configured for: every corpus book was analysed
against the shipped book's claims, read as a 0.6× catastrophe on every line, and scored at
2.5% precision. The fingerprint and bundle directory in the output were correct throughout.

What caught it was comparing the dashboard's A/E path against `scenario_notes.json`, which
the generator writes from its own measurement, and against raw parquet row counts. Both are
now asserted in `tests/test_screen_scoring.py`: the store's claim counts must equal the
bundle's own files, and the whole-window A/E must agree with the generator's number. A
scorer is software, and software that prints the right labels over the wrong data is the
dangerous kind.

## What the numbers will not do

- **Nineteen books is a sample, not a large one.** Thirty-eight controls is enough to see
  that volatility is never named and that claim volume is the dominant problem; it is not
  enough to rank two threshold settings against each other. The arena's own head-to-head —
  70.3% against 71.2% on 37 units, McNemar p = 0.375 — is the warning: at this size,
  differences people would argue about are noise. Per-shape rates rest on seven plants for
  volatility and two for recovery; the corpus is 30 seconds a book, so grow it before
  believing a small difference.
- **The rubric is arguable, in the open.** Change what counts as a claim or how strict a
  match is and the number moves. That is the point of keeping it in `_score.py` with the
  argument written next to each rule, and pinning it in `tests/test_screen_scoring.py`.
- **It scores this generator's vocabulary.** Shock, drift, volatility, recovery. A real
  book's mix shift, exposure error or relabelled diagnosis is unsayable here, so off-
  vocabulary claims will always look worse than they are on live data.
- **It is not the app.** Same transforms, same detectors, default view; but a reviewer who
  selects a factor cut or one benefit is looking at a different question, and
  `--scope` / `--factor` exist for scoring those views deliberately rather than by accident.

## Files

| file | role |
|---|---|
| `evaluation/_truth.py` | `scenario_notes.json` → planted controls; `screen_truth.json` override |
| `evaluation/_claims.py` | findings → assertions, with the claim rubric written out |
| `evaluation/_score.py` | matching, strict/loose/duplicate/false, aggregates |
| `evaluation/_store.py` | the app's `data_store`, built without streamlit |
| `evaluation/score_screen.py` | the CLI above |
| `scripts/generate_corpus.py` | draws control sets, runs the generator, writes both answer keys |
| `tests/test_screen_scoring.py` | rubric tests, the zone rule, the store guard, the baseline pinned |
| `evaluation/results/corpus_baseline.json` | the 19-book run above, in full, for diffing against |
| `evaluation/results/corpus_step2_dispersion.json` | the same corpus re-scored after per-line dispersion |
| `evaluation/results/corpus_step3_shape.json` | and again after the per-line shape contest |
| `evaluation/results/corpus_step4_nullfloors.json` | and again after the null-calibrated floors |
| `evaluation/results/corpus_step5_materiality.json` | and again after the materiality gates |
| `evaluation/results/corpus_step6_oneclaim.json` | and again after one-claim-per-line and the rebuilt cell test |
| `evaluation/results/claims_step6.csv` | the same claim dump at that point — the before/after for the fold |
| `evaluation/results/corpus_step7_pockets.json` | and again after pockets were conditioned on their own line |
| `evaluation/results/claims_step7.csv` | the claim dump at that point — 66 factor pockets in, 3 out |
| `evaluation/results/claims_step5.csv` | every claim with its size, p and whether it hit — the input to any threshold study |
| `evaluation/results/baseline_default_view.json` | the shipped bundle, scored alone |
