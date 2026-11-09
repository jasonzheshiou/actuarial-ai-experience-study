"""a2_limits.py — what this data cannot support. The most valuable analyst."""

ANALYST_ID = "limits"
LABEL = "What the data will not support"
PROMPT_VERSION = "2"
CONFIG_DEPS = ("confidence_level", "full_credibility_threshold", "min_cohort_size")
MAX_ITEMS = 4

ROLE = (
    "Guard against over-reading. Your output is the list of conclusions a reviewer "
    "would be wrong to draw from this view, and what evidence would be needed instead."
)

INSTRUCTIONS = """State what must NOT be concluded from this view, and what would be
needed to conclude it.

Consider in order: credibility shortfalls (the evidence findings), suppressed or thin
cells, goodness-of-fit results that do not match the level result, extrapolated pricing
from the coverage findings, unmatched claims, the absence of a lapse assumption basis,
and the difference between a narrowed window and the bundle's full span.

Each item's headline should read as a caution naming the figure that invites the
over-reading. Actions should say what data or period would settle it."""
