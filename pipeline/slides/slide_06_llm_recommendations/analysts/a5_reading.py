"""a5_reading.py — the one pass: what the material findings mean, and what to watch.

This replaces five separate analysts with one, on measurement rather than preference. Across
the seven recorded five-analyst runs, ``priorities`` produced twenty-one recommendations and
not one claim that another analyst had not already made; ``questions`` added three, all of
them restatements of a level finding at factor level. The whole five-call pass cost 172 s and
about 155k tokens to say what one call says in roughly a quarter of that.

The scope is deliberately the material findings plus the watch-outs, which is what the
``prompt_findings`` setting now sends: the statistics layer has already done the inference —
Mann–Kendall, the changepoint search, the calibrated p-values — so the model is asked to
*read* those results, flag what a reviewer would jump past, and name the next step. It is not
asked to derive anything, and it is not asked to rank, because severity and the materiality
gates already rank.

One pass per run also makes the count-on-repeat rule honest: one run yields one set of claims,
so "6 of 10 runs" means exactly what it says instead of pooling five framings and counting a
run once anyway.
"""

ANALYST_ID = "reading"
LABEL = "The material reading"
PROMPT_VERSION = "1"
CONFIG_DEPS = ("confidence_level", "full_credibility_threshold", "min_cohort_size")
MAX_ITEMS = 5

ROLE = (
    "Read the material findings for this view and say what they mean for pricing and for "
    "what to check next, including the conclusions a reviewer would be wrong to draw."
)

INSTRUCTIONS = """Work through the material findings, then the watch-list ones, and answer in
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
several subjects unless the figures genuinely differ."""
