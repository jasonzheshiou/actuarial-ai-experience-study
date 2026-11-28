"""
_chat_ui.py — the chatbox itself.

Wrapped in ``st.fragment`` so typing a question re-runs this block only. Without it,
every message would re-run the script top to bottom — harmless for correctness, but on
this dashboard that means re-walking a 47 MB exposure bundle to ask one question.

The layout is a chat client, not a report: a transcript that scrolls with the newest
exchange at the bottom, and the typing box fixed below it. Everything meta — counts,
provenance, the record strip — is folded away above the bubbles so the conversation is
what fills the panel.

Citations are not decoration. Each answer shows what was retrieved for it, any
figure the model wrote that was not in that retrieval is named as unverified, and
any figure it asked to be plotted is drawn by the statistical screen's own
renderer, from the finding it cites — never by the model.
"""

from __future__ import annotations

from typing import Any, Dict, List

import streamlit as st

from pipeline.slides.slide_07_ask_data import _answer, _history

#: Pixels of transcript visible at once. The panel scrolls internally, so a long
#: conversation never pushes the typing box off the bottom of the slide.
_TRANSCRIPT_HEIGHT = 480


def _findings_by_id(store) -> Dict[str, Any]:
    """Current view's calculated findings keyed by id, for redrawing stored charts."""
    try:
        from pipeline.slides.slide_06_llm_recommendations import _runner

        report = _runner.ensure_statistics(store)
        return {f.id: f for f in report.findings or []}
    except Exception:  # noqa: BLE001 - a chart that cannot be drawn is not an error
        return {}


def _draw_charts(chart_ids: List[str], by_id: Dict[str, Any], key: str) -> None:
    if not chart_ids:
        return
    from pipeline.slides.slide_06_llm_recommendations._render_cards import render_figure

    for index, finding_id in enumerate(chart_ids[:2]):
        finding = by_id.get(finding_id)
        if finding is None:
            st.caption(f"_chart requested for `{finding_id}`, but this view no longer "
                       "has that finding — figures are drawn from the current screen._")
            continue
        st.caption(f"📈 **{finding.headline}**")
        render_figure(finding, key=f"chat::{key}::{index}")


@st.fragment
def render_chat(store: Dict[str, Any]) -> None:
    """Conversation history, per-turn provenance, and the input box."""
    # Reserved first, filled last. The counts cannot be rendered where they belong — above
    # the transcript — and still include the exchange that is about to happen, so the slot
    # is placed now and written after the answer has been recorded. Measured before this,
    # the strip read "0 turns" next to a full conversation.
    summary_slot = st.container()

    st.caption(
        "Every answer is retrieved per question from the fact sheet the dashboard "
        "already computed — no claim-level data is available to the model, and no number "
        "it writes goes unchecked."
    )

    # Layer 6: say up front whether this conversation will outlive the tab. The count is
    # of what the record already holds, so "recorded" is a claim with a number behind it.
    recorded = _history.record_summary(store)
    depth_row = st.columns([2.4, 5.6])
    # The same fast/full switch as the recommendations tab, same value names — but
    # applied per question here: a chat is interactive, and a reader may want a
    # seconds-fast factual pull one moment and the slow considered answer the next.
    # The depth each turn used is recorded with the turn, so provenance says how an
    # answer was thought, not just which model wrote it.
    depth = depth_row[0].selectbox(
        "Reasoning depth", ("fast", "full"),
        # Full reasoning is the default, same as the recommendations tab: the depth
        # changes what the model notices and how it words cautions, and a reviewer
        # should get the more considered answer unless they opt into the faster one.
        index=1, key="chat_reasoning_depth",
        format_func=lambda mode: "fast — no thinking tokens" if mode == "fast" else "full reasoning",
        help=("Same switch as the recommendations tab, applied per question. fast: no "
              "thinking tokens, answers in seconds. full reasoning: the model thinks "
              "before answering — markedly better on \"why\" and \"what would you not "
              "conclude\" questions, at minutes rather than seconds. The depth each "
              "answer used is shown beside it."))
    if recorded.get("enabled"):
        depth_row[1].caption(
            f"Recorded · {recorded.get('runs', 0)} earlier run(s) of this book, "
            f"{recorded.get('decisions', 0)} recorded decision(s), "
            f"{recorded.get('chats', 0)} earlier conversation(s). Anything you ask here "
            "is added to that.")
    else:
        depth_row[1].caption("Recording is switched off (`[records] enabled = false`), "
                             "so this conversation disappears with the tab.")

    by_id = _findings_by_id(store)

    # The chat panel proper: bubbles in a scrollable box, newest at the bottom,
    # typing box fixed beneath it — the shape of every chat client, this harness
    # included. Ask "plot …" and the figure lands inside the answer bubble.
    transcript = st.container(height=_TRANSCRIPT_HEIGHT)
    with transcript:
        if not _history.turns():
            st.chat_message("assistant").markdown(
                "Ask me about this view — a measure, a factor level, a year, a caveat. "
                "Say **plot** or **show me the graph** and I will pick the finding and "
                "the statistical screen draws its figure here.")
        for index, turn in enumerate(_history.turns()):
            with st.chat_message("user"):
                st.markdown(turn["question"])
            with st.chat_message("assistant"):
                if turn.get("error"):
                    st.error(turn["error"])
                else:
                    st.markdown(turn["answer"])
                    _draw_charts(turn.get("charts") or [], by_id, f"hist{index}")
                    provenance = []
                    if turn.get("retrieval"):
                        provenance.append(f"_retrieval: {turn['retrieval']}_")
                    if turn.get("model"):
                        provenance.append(f"_model: `{turn['model']}` · {turn.get('tokens', 0):,} tokens_")
                    if turn.get("reasoning"):
                        provenance.append(f"_reasoning: {turn['reasoning']}_")
                    if provenance:
                        st.caption(" · ".join(provenance))
                    if turn.get("unsourced"):
                        st.warning(
                            "Figure(s) not in the evidence sent: "
                            + ", ".join(f"`{v}`" for v in turn["unsourced"])
                        )

    question = st.chat_input("Ask about this view — or say “plot the Death A/E over time”")
    if question:
        _respond(store, question.strip(), transcript, by_id, depth)

    counts = _history.counts()
    with summary_slot:
        line = (f"**{counts['turns']}** turn(s) · {counts['flagged']} flagged · "
                f"{counts['failed']} failed · {counts['tokens']:,} tokens · "
                "flagged = an answer containing a figure absent from the evidence sent for it")
        if counts["turns"]:
            cols = st.columns([7, 2])
            cols[0].caption(line)
            cols[1].button("Clear conversation", on_click=_history.clear,
                           width="stretch")
        else:
            st.caption(line)


def _respond(store: Dict[str, Any], question: str, transcript,
             by_id: Dict[str, Any], depth: str = "full") -> None:
    """Ask, answer, record. Failures are recorded as turns, not raised."""
    with transcript:
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            with st.spinner("Thinking first…" if depth == "full" else "Retrieving and asking…"):
                result = _answer.answer_question(question, store, thinking=depth)
            if result.ok:
                st.markdown(result.text)
                _draw_charts(result.charts, by_id, "live")
                st.caption(
                    f"_retrieval: {result.explanation}_ · model `{result.model}` · "
                    f"{result.total_tokens:,} tokens · prompt {result.prompt_tokens:,} · "
                    f"asked for {result.max_tokens_sent:,} · reasoning {depth}_"
                )
                if result.truncated:
                    st.warning(
                        "The answer was cut off when it used up the completion budget, so it "
                        "may stop mid-sentence. Ask something narrower — or fewer years, or "
                        "one factor — and it will have room to finish."
                    )
                if getattr(result, "report", ""):
                    st.caption(f"_quoting from stored report `{result.report}`_")
                if getattr(result, "unquoted", []):
                    st.warning(
                        "Put in quotation marks, but **not the report's actual words**: "
                        + "; ".join(f"\u201c{q[:70]}\u201d" for q in result.unquoted[:3])
                        + ". The stored document is the authority — ask again and it will be "
                          "quoted exactly, or read the section itself."
                    )
                if result.unsourced:
                    st.warning(
                        "Figure(s) not in the evidence sent: "
                        + ", ".join(f"`{v}`" for v in result.unsourced)
                    )
            else:
                st.error(result.error)
    turn = result.as_turn(question)
    turn["reasoning"] = depth
    _history.append(turn)
    # Layer 6: the session copy is what the page reads; the record is what survives the
    # tab. Recording after rendering keeps the answer on screen even if the write fails.
    _history.persist(turn, store)
