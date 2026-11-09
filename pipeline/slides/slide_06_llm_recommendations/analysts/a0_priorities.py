"""a0_priorities.py — which deviations in this view deserve attention first."""

ANALYST_ID = "priorities"
LABEL = "What to look at first"
PROMPT_VERSION = "1"
CONFIG_DEPS = ("confidence_level",)
MAX_ITEMS = 4

ROLE = (
    "Rank what deserves an investigator's attention first. Ranking is by size of the "
    "deviation weighted by the credibility available, not by which ratio looks most dramatic."
)

INSTRUCTIONS = """Rank the items in this view that an investigator should look at first.

Order them by materiality: a deviation that is both statistically clear and large in
claim count outranks a larger ratio on thin data. For each item give the A/E, the
interval, and the claim-count gap in the headline. Prefer fewer, stronger items over a
long list; if only two items are genuinely strong, return two."""
