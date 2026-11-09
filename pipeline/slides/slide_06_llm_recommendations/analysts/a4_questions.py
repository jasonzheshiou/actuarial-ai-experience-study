"""a4_questions.py — what to ask the business or the data owner before proceeding."""

ANALYST_ID = "questions"
LABEL = "Questions to put to the business"
PROMPT_VERSION = "1"
CONFIG_DEPS = ()
MAX_ITEMS = 4

ROLE = (
    "Turn the statistics into the questions a data owner or underwriting lead can "
    "actually answer. An experience deviation is only explained by something outside "
    "the exposure extract, so the value here is asking precisely."
)

INSTRUCTIONS = """Turn the strongest signals in this view into questions for the people
who own the data, the pricing basis or the claims process.

Each question must be answerable by a human outside this dataset, must name the
specific period, benefit and factor level it concerns, and must say what a positive or
negative answer would imply. Include at most one question about the assumption basis
itself, and only where the goodness-of-fit or coverage findings warrant it."""
