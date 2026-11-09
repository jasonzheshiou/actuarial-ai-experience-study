# Step 5 — materiality: the difference between "detected" and "claimed"

Step 4 made every threshold a measurement of that line's own noise. That fixed *significance*.
It did not touch the other question a claim has to survive, which is whether the departure is
big enough that somebody would do something about it — and the corpus showed the two
questions are far apart: the screen was emitting **107 "watch" claims across 19 books and
1.9% of them pointed at anything**.

This step adds the gate that decides whether a finding becomes a claim:
[`pipeline/insights/stats/_materiality.py`](../pipeline/insights/stats/_materiality.py),
applied once in the engine after every detector has run. Nothing here changes a statistic, a
p-value or a null floor; it only decides publication.

---

## 1. The obvious gate was measured first, and failed

Before writing any thresholds, the shipped screen's 240 claims were dumped with their sizes
(`evaluation/results/claims_step4.csv`, via `python -m evaluation.score_screen --dump-claims`),
joined to whether each one hit a planted control. The intent was to read a threshold off the
separation between true and false claims. There is barely any separation.

**Magnitude does not tell truth from error.** Effect size in each claim's own units
(`|ΔA/E|` for a level, `|ratio−1|` for a shift or break, total change for a drift, Cohen's *w*
for a cell-shape test):

| detector | hits | false | smallest hit | median hit | median false | largest false |
|---|---|---|---|---|---|---|
| `changepoint` | 5 | 23 | 0.189 | 0.298 | **0.254** | **1.133** |
| `trend` | 2 | 11 | 0.324 | 0.324 | **0.612** | 2.332 |
| `shape` | 23 | 23 | 0.471 | 1.246 | **1.250** | 39.0 |
| `level` | 3 | 15 | 0.040 | 0.185 | **0.081** | 0.184 |
| `hypothesis` | 0 | 28 | — | — | 0.767 | 1.404 |

Read the fourth and sixth columns together: for `changepoint`, `trend`, `shape` and `level`
the **false claims were bigger than the true ones**. That is not a curiosity, it is what a
volatile line does — a line scattering at φ=5 throws a 60% half-on-half swing regularly enough
to be *signalled* by chance, and it is huge when it does. Size is a proxy for the noise step 4
already accounted for, not for the claim's truth. Any threshold on magnitude trades recall for
precision at roughly 1:3 and calls it a win.

**An absolute money floor is a recall cutter.** The same dump, thresholded on
`|excess claims|`:

| floor | true controls kept | false claims kept |
|---|---|---|
| 25 claims | 26/34 | 183/206 |
| 50 claims | 26/34 | 168/206 |
| 100 claims | 26/34 | 121/206 |
| 200 claims | 25/34 | 92/206 |
| 400 claims | 23/34 | 70/206 |

Every rung buys fewer false claims by spending a quarter of the recall. And it cannot be
applied uniformly at all: the seven planted **volatility** controls bill *no* excess claims — a
volatility finding says how a line moves, not that it moved — so a money floor deletes exactly
the controls step 3 had just learned to find.

**One trap worth writing down.** The first probe compared a *signed* excess with a floor. Every
downward planted control has a negative excess, so the gate demoted **12 of the 34 true
controls** and looked like it was working. `tests/test_materiality.py` pins that a
downward control survives, because that bug is invisible in a summary table.

**What does separate is the tier, not the size:**

| tier | claims | hits | precision of the tier |
|---|---|---|---|
| material | 133 | 32 | 24.1% |
| watch | 107 | 2 | **1.9%** |

A "worth a look" tier that produces five and a half looks a book and is right one time in
fifty is not a signal, it is the sound of the screen. And the reason is arithmetic: the watch
tier is α = 5% *per test*, and a five-line book runs about thirty graded tests, so a clean
book is expected to emit roughly 1.5 watch claims and a book of any volume emits several.
Nobody wrote that down as a design intent.

---

## 2. The three gates that survived

All three are applied to **claims only** (severity `material` or `watch`); an INFO finding is
already context. A withheld claim is demoted, not deleted: it keeps its statistics, its card,
and its headline, and the headline now ends with the bar it failed.

### `size` — a movement has to be worth acting on

| detector | tolerance, in the claim's own units | where it came from |
|---|---|---|
| `level` | 0.02 A/E, whole window | stated bar; the smallest planted control is 0.04 |
| `period_shift` | 0.05 ratio between halves | arena `MIN_SHIFT_AE` |
| `changepoint` | 0.05 ratio across the break | arena `MIN_SHIFT_AE` |
| `trend` | 0.06 total change | arena `MIN_TREND_TOTAL` |
| `shape` | 0.05 contest magnitude | arena `MIN_SHIFT_AE` |
| `recovery` | 0.10 A/E on the duration curve | see below |

plus a floor of **10 excess claims** so that a deviation with nothing attached to it cannot be
claimed however tidy its p is.

The arena's recovery gate is `REC_RATIO = 1.25`, and importing it unchanged was a **unit
error**: 1.25 is a multiple of a duration curve, and this detector states its verdict as an
A/E deviation. On the shipped book it withheld a −11.6% move in the termination curve, which
is a real finding on 1,832 terminations. Re-expressed in this screen's units the bar is 0.10,
the same order as the other line-level bars — and, as a check rather than a fit, the corpus's
one recovery hit moves 0.31 while its two misses move 0.00 and 0.05.

`VOLATILITY IS EXEMPT` and it is not a courtesy. Its claim is a statement about dispersion,
graded against the φ interval published in step 3; the money floor has nothing to attach to.

### `pocket` — a cell-level claim has to be a pocket somebody could re-rate

A factor-level outlier or a cell-shape finding describes a *slice* of the line. To be claimed
it must be **≥ 25 excess claims** and **≥ 5% of its line** (expected claims for a factor level;
claims-in-test over line claims for the cell-shape test — the basis is printed with the
figure, because the two are not the same denominator). Below that it is an observation about
a small pocket, not a pricing action, no matter how solid its χ².

The corpus cannot calibrate these two numbers: it plants no cell-level controls at all, so
there is no true/false split to read a threshold off. They are stated conventions, published
everywhere they act — which is the honest version of borrowing a number, and the reason they
are written as two constants rather than buried in a comparison.

If a share cannot be computed, the gate **declines to judge** and says so
(`pocket not judgeable from this finding`), rather than failing a claim for a denominator
nobody published. A gate that demotes on missing data is indistinguishable from one that
demotes on small data, and much harder to notice.

### `stream` — a "watch" must beat what its own line reaches by chance

A line gets several bites at a claim: level, period shift, break, trend, shape, and on this
book seven graded tests. α per test is not α per line. The watch tier is now judged against

```
family α = 1 − (1 − 0.05)^(1 / tests on that line)     # ≈ 0.0073 at seven tests
```

Šidák rather than Bonferroni, because the tests on one line are strongly related — a real
shock lights up the level, the break and the shape at once — and Bonferroni pays for an
independence the screen does not have. Correlation makes Šidák conservative, which is the
right side for a gate whose only job is to stop the screen narrating its own noise. The
reading is: **one spurious "worth a look" per twenty clean books.**

Two deliberate exclusions, both because the arithmetic would otherwise be performed on the
wrong distribution:

* **Cell claims are not stream-gated.** Their p is an analytic χ² under measured
  overdispersion, so it is not uniform under the null; a multiplicity correction on it is
  meaningless. They take the pocket gate. Their p needs step 4's treatment, which is step 6's
  reconditioning, and calibrating a detector that is about to be restructured measures the old
  one.
* **Shape claims are not stream-gated.** Their p comes from step 3's contest null: 200
  shapeless lines, so the smallest p it can express is 1/201 ≈ 0.005 — coarser than the
  correction being asked of it. Gating on it would mostly measure the contest's draw count.
  This was found the hard way. Correcting across the whole book (every graded test in it,
  p ≤ 0.0016) was measured on the corpus: **only 10 of the 34 planted controls would have
  survived**, and 23 of the 24 casualties were shape claims — 15 of them sitting exactly on
  the contest's 1-in-201 floor, 5 more whose contest p is 1.0 because the claim is actually
  graded on its dispersion interval. Demotions bought with a resolution artefact, not with
  weak evidence.
* **MATERIAL claims are not stream-gated at all.** Correcting the material tier across a
  line's tests needs p ≲ 1.6 × 10⁻⁴, below what a 2,000-draw null can resolve (1/2001), so a
  "family-wise material floor" would be a number no measurement could support. The book-wide
  cost of the material tier stays what it is — and the way to pay it down is to make **fewer
  claims per line** (step 6), which shrinks the family instead of pretending to a finer
  threshold.

---

## 3. What it cost

Corpus, 19 books / 38 planted controls, `corpus_step4_nullfloors.json` →
`corpus_step5_materiality.json`:

| | step 4 | step 5 |
|---|---|---|
| controls found strictly | **34/38 (89.5%)** | **34/38 (89.5%)** |
| claims | 240 | **214** |
| precision | 14.17% | **15.89%** |
| claims per book | 12.63 | **11.26** |
| duplicate claims | 30 | 28 |
| claims on untouched (clean) lines | 67 | **55** |
| in-vocabulary precision | 25.56% | **27.42%** |
| controls with right dates | 25 | 25 |

26 claims withheld, **no planted control among them**, and none of the planted shapes moved
(shock 17/18, drift 9/11, volatility 7/7, recovery 1/2 — all unchanged). Where the 26 came
from:

| gate | watch | material |
|---|---|---|
| `pocket` | 13 | 4 |
| `size` | 3 | 2 |
| `stream` | 4 | — |

Shipped book (`mixed_signals_d1v1s1r1_20260921_173756`): 25 → 22 claims, precision
16.0% → 18.2%, credits still 4/4, right dates still 4/4. Its four withholdings, verbatim
from the "Detected, not claimed" table:

```
changepoint/CI          stream: p ≤ 0.0073 (one spurious watch every 20 clean books,
                        across 7 tests on this line) — this is p = 0.0305
factor_outlier/IP · Homemaker              pocket share: ≥ 5% of the line — this is 4.7%
factor_outlier/IP Termination · Cardiovascular pocket: ≥ 25 claims — this is 16 claims
recovery/IP termination    (claimed: the −11.6% duration move now survives the 0.10 bar)
```

The `4.7%` row is the honest ugly one: a convention has a hard edge, and a claim 0.3 points
under the bar is withheld exactly as firmly as one 90 points under it. That is the price of a
stated bar, and it is why the bar is printed next to the claim rather than applied silently.

Runtime cost is nil — the gate is arithmetic on statistics that were already published.

---

## 4. What deliberately did not change

* **No statistic, p-value or floor moved.** A withheld finding keeps its numbers; the gate
  only publishes on top of them (`materiality_effect`, `materiality_excess_claims`,
  `materiality_coverage_share`, `materiality_family_tests`, `materiality_family_alpha`,
  `materiality_withheld`, `withheld_from`).
* **`tests_run`, the α conventions and the null floors** are step 4's, untouched.
* **Nothing is silenced.** Every withheld claim stays on the screen with its card and its
  reason; `report.materiality_note` counts them and names the grounds, and it is in the
  prompt header so the narrator can say "detected but immaterial" rather than wondering why a
  claim is missing.
* **The cell detectors' p is still an uncalibrated analytic χ².** Step 6 reconditions them,
  which also unlocks their stream gate.

---

## 5. Where the remaining false claims are, and who owns them

The dump says the residual FP mass is categorical, not size-based — which is why this step
deliberately stopped short of a bigger gate:

| bucket | claims | owner |
|---|---|---|
| cell claims the planted vocabulary cannot express (`cell`, `cell-shape`) | 90 | step 6: either they become evidence with a calibrated p, or the rubric gains cell-level truth to score them against. Today they can only ever be scored false, whatever their quality. |
| duplicate claims about an already-credited control | 28 | step 6: one claim per line |
| a drift read as a step (`changepoint`/`period_shift` claiming shock where drift was planted) | 25 | step 6: the contest owns the shape, the others become its evidence |
| claims on lines with nothing planted | 55 | step 4 tightened these; the rest are the honest residual of α at this volume |
| direction/window disagreements | 22 | partly the scorer's attribution rule, partly real |

The step-6 change — folding `level`/`changepoint`/`period_shift`/`trend` into the shape card
so a line makes one claim — attacks three of those five rows at once, and shrinks the stream
family that this step had to leave the material tier alone about.
