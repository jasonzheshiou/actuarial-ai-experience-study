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
from typing import Any, Dict, List, Optional, Tuple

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
                 report: str = "", unquoted: Optional[List[str]] = None,
                 charts: Optional[List[str]] = None):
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
        # Finding ids the answer asked to be plotted. The model names them; the
        # dashboard draws them, from its own calculated evidence — a chat answer
        # gets exactly the figure the statistical screen would draw for the same
        # finding, never a model-fabricated chart.
        self.charts = charts or []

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
            "charts": self.charts,
        }


#: Words that mean "draw it for me". Chart ids are only ever offered for a plot
#: request, so ordinary answers stay plain text and the strip below never lies.
_PLOT_INTENT = re.compile(
    r"\b(plot|graph|chart|visuali[sz]e|draw|show(?:\s+me)?\s+(?:me\s+)?(?:a\s+|the\s+)?"
    r"(?:graph|chart|plot|visual))\b", re.I)


def plot_requested(question: str) -> bool:
    return bool(_PLOT_INTENT.search(question))


_CHART_LINE = re.compile(r"(?im)^\s*CHART\s*[:：]\s*(.+?)\s*$")


def split_chart_line(text: str) -> Tuple[str, List[str]]:
    """Pull the ``CHART: id1, id2`` directive out of an answer; return both parts."""
    match = _CHART_LINE.search(text)
    if not match:
        return text, []
    raw = match.group(1)
    ids: List[str] = []
    for piece in re.split(r"[,;]\s*|\s+", raw):
        piece = piece.strip().strip(".").strip("`*")
        if piece and piece.lower() not in ("none", "n/a"):
            ids.append(piece)
    stripped = (text[:match.start()] + text[match.end():]).strip()
    return stripped, ids


def _chartable(findings) -> List[Any]:
    """Findings the screen can actually draw: a plot payload or a table payload."""
    return [f for f in findings or []
            if f.detail and (f.detail.plot or f.detail.rows)]


def answer_question(question: str, store, thinking: Optional[str] = None,
                    extra_evidence: str = "") -> Answer:
    """
    Answer one question about the current view.

    Retrieval is per turn, so a follow-up about a different factor level gets a
    different evidence subset than the question before it — which is what makes the
    conversation tractable instead of one ever-growing prompt.

    ``thinking`` overrides the configured reasoning depth for this turn only, with the
    same fast/full values the recommendations tab uses; a chat turn is interactive, so
    the page decides per question rather than forcing the whole session onto one depth.

    ``extra_evidence`` is an additional labelled block the *caller* vouches for — today
    the reviewer's curated insights for this book. It joins the prompt as its own
    section and joins the number-check ledger, so figures quoted from an insight are
    neither invented nor silently allowed: they are sourced to the reviewer.
    """
    from pipeline.slides.slide_06_llm_recommendations import _runner

    config = load_llm_config({"thinking": thinking} if thinking else None)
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
    want_plot = plot_requested(question)
    user = _build_user_prompt(question, selection, store, recorded=recorded,
                              report=prior["text"], want_plot=want_plot,
                              extra_evidence=extra_evidence)

    try:
        provider = get_provider(config)
        response = provider.complete(system, user)
    except ProviderError as exc:
        return Answer(error=str(exc))
    except Exception as exc:  # noqa: BLE001 - the chat must fail softly
        return Answer(error=f"{type(exc).__name__}: {exc}")

    # The figure directive is plumbing, not prose: strip it before anyone reads
    # the answer or checks its figures, so a chart id never trips the number check.
    text, chart_ids = split_chart_line(response.text)
    charts: List[str] = []
    if want_plot:
        from pipeline.slides.slide_06_llm_recommendations._render_cards import (
            pick_figure_finding, resolve_citations,
        )

        drawable = _chartable(report.findings)
        try:
            charts = [f.id for f in resolve_citations(chart_ids, report) if f in drawable]
        except Exception:  # noqa: BLE001 - a mis-named id falls through to the picker
            charts = []
        charts = charts[:2]
        if not charts:
            # The model asked for no figure, or named one that cannot be drawn.
            # A plot request deserves a plot, and the subject-aware picker is the
            # same deterministic one the consensus view uses — model phrasing
            # cannot conjure a chart the calculated findings do not support.
            picked = pick_figure_finding(drawable, question)
            if picked is not None:
                charts = [picked.id]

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
                              + "\n" + prior["text"] + "\n" + extra_evidence,
                         facts=len(selection.lines), fingerprint=ledger.fingerprint,
                         scope=ledger.scope, factor=ledger.factor)
    from pipeline.insights import _records

    unquoted = (_records.unquoted_phrases(response.text, prior["sha"])
                if prior["sha"] else [])

    return Answer(
        text=text,
        model=response.model,
        total_tokens=int((response.usage or {}).get("total_tokens") or 0),
        latency_ms=response.latency_ms,
        max_tokens_sent=response.max_tokens_sent,
        unsourced=unsourced_numbers(text, turn_ledger),
        explanation=selection.explain(),
        retrieved_lines=len(selection.lines),
        prompt_tokens=int(response.prompt_tokens or 0),
        truncated=response.truncated,
        report=prior["sha"][:12],
        unquoted=unquoted,
        charts=charts,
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
                       report: str = "", want_plot: bool = False,
                       extra_evidence: str = "") -> str:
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
        + (
            "CURATED REVIEWER INSIGHTS FOR THIS BOOK (each was written by the reviewer "
            "after reviewing a figure, with the date it was recorded; treat each as the "
            "reviewer's own recorded observation — quote its figures only as given "
            f"here, never invent new ones):\n{extra_evidence}\n\n" if extra_evidence else ""
        )
        + "Answer now, in short markdown, citing figure ids or line labels inline."
        + (
            "\n\nPLOT REQUESTED IN THIS QUESTION. You do not draw anything and must not "
            "describe a drawing as if you made one: the dashboard draws figures from its "
            "own calculations. After your prose, end with one final line exactly of the "
            "form `CHART: <id>` — naming up to two ids from CALCULATED FINDINGS RELEVANT "
            "TO THIS QUESTION that best show what was asked to be plotted, comma "
            "separated; if no listed finding shows it, write exactly `CHART: none`."
            if want_plot else ""
        )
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
