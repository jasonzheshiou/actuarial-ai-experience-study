"""
_base.py — the shared prompt scaffolding every analyst stands on.

The rules are in one place because a rule stated twice drifts, and the two that matter
most are stated once here and never relaxed:

* the model may only repeat figures from the fact sheet, quoted at the precision given;
* it must answer in JSON matching the example, with no prose around it.

The rest is the framing that makes a small local model behave like an actuary rather
than a copywriter: name the quantity, prefer "consistent with" to "proves", separate
observation from recommendation, and say when the evidence will not carry a conclusion.
"""

from __future__ import annotations

from typing import Tuple

from pipeline.insights._rules import BASE_VERSION, SYSTEM_RULES

#: Wording version for the shared rules; part of every analyst's cache key.
# The rules themselves live in ``pipeline.insights._rules`` so the chat slide and the
# analysts cannot drift apart.

#: Analysts additionally require machine-readable output; the chat slide instead
#: appends its own prose rules from ``pipeline.insights._rules``.
ANALYST_RULES = SYSTEM_RULES + """
8. Reply with ONLY the JSON object requested. No prose before or after, no code fences.
"""

#: The skeleton every analyst's reply is validated against.
JSON_CONTRACT = """{
  "recommendations": [
    {
      "id": "<short-kebab-id unique within your analyst>",
      "priority": 1,
      "subject": "<measure or level this is about>",
      "headline": "<one sentence naming the quantity and the figure>",
      "rationale": "<why it matters, citing figures you quoted>",
      "actions": ["<one concrete next step>", "<another if needed>"],
      "confidence": "high|medium|low",
      "citations": ["<fact-sheet line id or finding id>"]
    }
  ]
}"""


def system_prompt(analyst: object) -> str:
    """The common rules plus the analyst's own role sentence."""
    role = getattr(analyst, "ROLE", "").strip()
    version = getattr(analyst, "PROMPT_VERSION", "0")
    text = ANALYST_RULES
    if role:
        text += f"\nYOUR TASK ROLE: {role}\n"
    return text + f"\n(Shared rules v{BASE_VERSION}; analyst prompt v{version}.)"


def user_prompt(analyst: object, ledger_text: str, findings_text: str,
                view: dict) -> Tuple[str, str]:
    """
    Assemble the user turn.

    Order is deliberate: the task first so a small model does not lose it, then the
    evidence, then the required shape last where it is most likely to be obeyed.
    """
    instruction = getattr(analyst, "INSTRUCTIONS", "").strip()
    max_items = int(getattr(analyst, "MAX_ITEMS", 5))
    schema = getattr(analyst, "SCHEMA", JSON_CONTRACT)

    user = (
        f"TASK\n{instruction}\n\n"
        f"Respond with at most {max_items} entries. Set priority 1 for the single most "
        f"important item, then ascending.\n\n"
        f"VIEW\nmeasure={view.get('measure')} factor={view.get('factor')} "
        f"window={view.get('window')} confidence={view.get('confidence')}\n\n"
        f"CALCULATED FINDINGS (deterministic, already verified)\n{findings_text or '(none)'}\n\n"
        f"FACT SHEET (the only figures you may quote)\n{ledger_text}\n\n"
        f"ANSWER WITH EXACTLY THIS JSON SHAPE\n{schema}\n"
    )
    return user, schema
