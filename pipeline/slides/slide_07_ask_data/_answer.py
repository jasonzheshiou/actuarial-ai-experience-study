"""
_answer.py — one question answered against retrieved evidence, with citations checked.

The answer is plain prose, which is precisely why it gets the same figure check as the
structured analysts: a chat answer reads more trustworthy than a card, so an invented
number is more damaging here. Every number in the reply is compared against the lines
that were actually sent for that turn — not the whole sheet, because a number the model
was not given cannot be a legitimate citation either.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import streamlit as st

from pipeline.insights._config import load_llm_config
from pipeline.insights._ledger import unsourced_numbers
from pipeline.insights._rules import BASE_VERSION, CHAT_RULES, SYSTEM_RULES
from pipeline.insights.provider import ProviderError, get_provider, probe
from pipeline.slides.slide_07_ask_data import _retriever, _history


class Answer:
    """One turn's outcome, including the failure case."""

    def __init__(self, text: str = "", error: str = "", model: str = "",
                 total_tokens: int = 0, latency_ms: float = 0.0,
                 max_tokens_sent: int = 0, unsourced: Optional[List[str]] = None,
                 explanation: str = "", retrieved_lines: int = 0,
                 prompt_tokens: int = 0, truncated: bool = False,
                 report: str = "", unquoted: Optional[List[str]] = None):
        self.text = text
        self.error = error
        self.model = model
        self.total_tokens = total_tokens
        self.latency_ms = latency_ms
        self.max_tokens_sent = max_tokens_sent
        self.unsourced = unsourced or []
        self.explanation = explanation
        self.retrieved_lines = retrieved_lines
        self.prompt_tokens = prompt_tokens
        self.truncated = truncated
        self.report = report
        self.unquoted = unquoted or []

    @property
    def ok(self) -> bool:
        return not self.error

    def as_turn(self, question: str) -> Dict[str, Any]:
        return {
            "question": question,
            "answer": self.text,
            "error": self.error,
            "model": self.model,
            "tokens": self.total_tokens,
            "unsourced": self.unsourced,
            "retrieval": self.explanation,
            "truncated": self.truncated,
            "report": self.report,
            "unquoted": self.unquoted,
        }


def answer_question(question: str, store) -> Answer:
    """
    Answer one question about the current view.

    Retrieval is per turn, so a follow-up about a different factor level gets a
    different evidence subset than the question before it — which is what makes the
    conversation tractable instead of one ever-growing prompt.
    """
    from pipeline.slides.slide_06_llm_recommendations import _runner

    config = load_llm_config()
    if not config.enabled:
        return Answer(error="LLM layer disabled ([llm] enabled = false).")

    caps, error = probe(config)
    if error:
        return Answer(error=f"Model endpoint unreachable: {error}")

    ledger = _runner.build_facts(store)
    report = _runner.ensure_statistics(store)
    selection = _retriever.retrieve(question, ledger, report)

    recorded = recorded_history(question, store)
    prior = prior_report(question, store)

    system = f"{SYSTEM_RULES}\n{CHAT_RULES}\n(Shared rules v{BASE_VERSION}.)"
    user = _build_user_prompt(question, selection, store, recorded=recorded,
                              report=prior["text"])

    try:
        provider = get_provider(config)
        response = provider.complete(system, user)
    except ProviderError as exc:
        return Answer(error=str(exc))
    except Exception as exc:  # noqa: BLE001 - the chat must fail softly
        return Answer(error=f"{type(exc).__name__}: {exc}")

    from pipeline.insights._ledger import Ledger

    # Recorded history counts as a source, but only for what it actually is: a dated
    # observation from a previous run. Leaving it out of the sourced set would flag every
    # honest "last quarter this was 1.18" as an invented figure, which would teach the
    # model to stop mentioning history rather than to date it.
    # A stored report is a source in its own right: the figures in it were published, and
    # refusing to accept them would flag an honest quotation as invented. It is a source
    # about the past, which is what the prompt says, and the quotation check below is what
    # stops "quoted from the report" becoming a licence to paraphrase into figures.
    turn_ledger = Ledger(text=selection.text + "\n" + selection.findings + "\n" + recorded
                              + "\n" + prior["text"],
                         facts=len(selection.lines), fingerprint=ledger.fingerprint,
                         scope=ledger.scope, factor=ledger.factor)
    from pipeline.insights import _records

    unquoted = (_records.unquoted_phrases(response.text, prior["sha"])
                if prior["sha"] else [])

    return Answer(
        text=response.text,
        model=response.model,
        total_tokens=int((response.usage or {}).get("total_tokens") or 0),
        latency_ms=response.latency_ms,
        max_tokens_sent=response.max_tokens_sent,
        unsourced=unsourced_numbers(response.text, turn_ledger),
        explanation=selection.explain(),
        retrieved_lines=len(selection.lines),
        prompt_tokens=int(response.prompt_tokens or 0),
        truncated=response.truncated,
        report=prior["sha"][:12],
        unquoted=unquoted,
    )


def recorded_history(question: str, store) -> str:
    """
    Dated observations from the record that match this question, or an empty string.

    Retrieval here is keyword matching over past findings, decisions and questions
    (``pipeline.insights._records.search``) — no model, no embeddings, so the answer can
    be traced to the row it came from. Nothing from the record may be quoted as though it
    were the current view: a number from last quarter is a fact about last quarter, and
    the block says so in the same words the model is given.
    """
    from pipeline.insights import _records

    if not _records.is_enabled():
        return ""
    meta = (store or {}).get("bundle_meta") or {}
    hits = _records.search(question, limit=6, fingerprint=str(meta.get("fingerprint") or ""))
    if not hits:
        return ""
    lines = [hit.render() for hit in hits]
    return "\n".join(lines)


def _build_user_prompt(question: str, selection, store, recorded: str = "",
                       report: str = "") -> str:
    from pipeline.slides.slide_06_llm_recommendations import _runner

    history = _history.recent_turns(6)
    transcript = "\n".join(
        f"Q: {turn['question']}\nA: {turn['answer'][:600]}" for turn in history
    ) or "(this is the first question)"

    return (
        f"QUESTION\n{question}\n\n"
        f"VIEW\n{_runner.view_descriptor(store)}\n\n"
        f"CONVERSATION SO FAR (oldest first)\n{transcript}\n\n"
        f"CALCULATED FINDINGS RELEVANT TO THIS QUESTION\n{selection.findings or '(none)'}\n\n"
        f"FACT SHEET RELEVANT TO THIS QUESTION ({len(selection.lines)} lines; "
        f"these are the only figures you may quote as current)\n{selection.text}\n\n"
        + (
            "RECORDED HISTORY (observations from earlier runs and conversations, each with "
            "the date it was made). Quote these only as history, always with its date, and "
            f"never as the current figure:\n{recorded}\n\n" if recorded else ""
        )
        + (
            "PREVIOUSLY ISSUED REPORT (the exact text of a document already sent out, with "
            "its date and address). You may quote it verbatim inside \u201c \u201d and must end "
            "such a quote with the address shown for the section. Anything you write in "
            "quotation marks must be copied character for character; if you cannot find the "
            "words, do not use quotation marks. Nothing in here is a current figure unless "
            f"the date says so:\n{report}\n\n" if report else ""
        )
        + "Answer now, in short markdown, citing figure ids or line labels inline."
    )


#: How much of a stored document may be offered to the model in one turn, in characters.
#: The whole document would often fit — a report is about 24k tokens of a 262k window —
#: but a chat turn also carries the conversation, the findings and the fact sheet, and a
#: quotation only needs the sections the question is about. Sections beyond the budget are
#: dropped from the *offer*, never from the record: every one remains addressable.
REPORT_CHAR_BUDGET = 12_000


def prior_report(question: str, store) -> Dict[str, Any]:
    """
    The stored report this question is about, as quotable sections.

    Chosen by **identity, not similarity**: the document for the book and view on screen,
    most recent first, and only if this view has never had one, the most recent for the
    book at all — labelled as such, because a report for a different cut is still evidence
    of what was said. Sections are then narrowed by the question's words purely to fit the
    budget. No embeddings, and deliberately so: "the report we sent in August" is a lookup
    with a date attached, and a lookup can be explained.

    Returns ``{"text": str, "sha": str, "label": str}`` — empty when nothing is stored.
    """
    from pipeline.insights import _records
    from pipeline.helpers._measure import selected_factor, selected_measure

    if not _records.is_enabled():
        return {"text": "", "sha": "", "label": ""}

    meta = (store or {}).get("bundle_meta") or {}
    fingerprint = str(meta.get("fingerprint") or "")
    scope = str(selected_measure(store) or "")
    factor = str(selected_factor() or "")

    found = _records.reports(fingerprint=fingerprint, scope=scope, factor=factor, limit=6)
    exact_view = True
    if not found:
        found = _records.reports(fingerprint=fingerprint, limit=6)
        exact_view = False
    if not found:
        return {"text": "", "sha": "", "label": ""}

    # A question that names a date, or words from a document's own name, picks the
    # document; otherwise it is the latest for this view.
    words = {w for w in re.findall(r"[a-z0-9]{4,}", question.lower())}
    dated = [c for c in found if any(y in question for y in (c.created[:4],))]
    pick = next((c for c in dated if c is not found[0]), None)
    if pick is None:
        scored = sorted(
            ((len(words & set(re.findall(r"[a-z0-9]{4,}", f"{c.name} {c.title} {c.scope}"))), i)
             for i, c in enumerate(found)), reverse=True)
        pick = found[scored[0][1]] if scored and scored[0][0] else found[0]

    blocks = _records.report_blocks(pick.sha, containing=question, limit=8)
    body, used = [], 0
    for block in blocks:
        if used + len(block.text) > REPORT_CHAR_BUDGET:
            continue
        body.append(f"--- {block.address} | {block.heading} ---\n{block.text}")
        used += len(block.text)
    if not body:
        return {"text": "", "sha": pick.sha, "label": pick.label()}

    header = (f"{pick.label()}"
              + ("" if exact_view else " — NOTE: a different view from the one on screen"))
    return {"text": header + "\n" + "\n".join(body), "sha": pick.sha, "label": pick.label()}
