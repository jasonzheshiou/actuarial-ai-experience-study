"""a1_explain.py — what the evidence does and does not say about the main deviation."""

ANALYST_ID = "explanation"
LABEL = "Explanation of the dominant deviation"
PROMPT_VERSION = "2"
CONFIG_DEPS = ("confidence_level",)
MAX_ITEMS = 3

ROLE = (
    "Explain the dominant deviation in this view by reference to the shape of the "
    "evidence: whether it is a level shift or a drift, whether it is concentrated in a "
    "few factor levels or spread across all of them, and whether the goodness-of-fit "
    "test implicates the shape of the assumption or only its level."
)

INSTRUCTIONS = """Explain the most important deviation, distinguishing between these
distinct possibilities and saying which one the evidence supports:

- a level that is simply off 1.000 across the whole window;
- a break at a particular year (use the changepoint and period-shift findings);
- a monotone drift (use the trend finding);
- concentration in a few factor levels rather than a whole-book movement (use the
  concentration and factor_outlier findings);
- a goodness-of-fit rejection with an overall level near 1.000, which means the shape
  of the assumption is wrong even though the total is close.

Where two explanations fit equally well, say so rather than choosing. Do not name a
cause outside the data."""
