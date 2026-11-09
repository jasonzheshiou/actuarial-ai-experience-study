"""a3_next_steps.py — the concrete next actions an investigation would actually take."""

ANALYST_ID = "next_steps"
LABEL = "Recommended next steps"
PROMPT_VERSION = "2"
CONFIG_DEPS = ("confidence_level",)
MAX_ITEMS = 5

ROLE = (
    "Produce the working list an investigation would take next, in execution order, "
    "each step specific enough that a colleague could start from it without asking."
)

INSTRUCTIONS = """Give the next actions, in the order they should be done.

Every action must be a specific analytical step on this data or a specific data request,
tied to a finding: which factor level to re-cut, which period to isolate, which
assumption table to compare against, which exposure to re-price, which claim detail to
request. Do not give generic advice such as "monitor the experience" or "review
assumptions" — say what to look at, at what granularity, and what result would change
the decision.

Prefer three strong steps to five vague ones."""
