"""
_chat_ui.py — the chatbox itself.

Wrapped in ``st.fragment`` so typing a question re-runs this block only. Without it,
every message would re-run the script top to bottom — harmless for correctness, but on
this dashboard that means re-walking a 47 MB exposure bundle to ask one question.

Citations are not decoration. Each answer shows what was retrieved for it, and any
figure the model wrote that was not in that retrieval is named as unverified.
"""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from pipeline.slides.slide_07_ask_data import _answer, _history

_SUGGESTIONS = (
    "Which measure is furthest off assumption, and by how many claims?",
    "Is the IP deviation a break at a year or a drift across the window?",
    "Which factor levels carry the most excess claims?",
    "What would you not conclude from this view?",
    "Is IP termination faster or slower than the assumed curves?",
)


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
    st.divider()

    # Layer 6: say up front whether this conversation will outlive the tab. The count is
    # of what the record already holds, so "recorded" is a claim with a number behind it.
    recorded = _history.record_summary(store)
    if not recorded.get("enabled"):
        st.caption("Recording is switched off (`[records] enabled = false`), so this "
                   "conversation disappears with the tab.")
    else:
        st.caption(
            f"Recorded · {recorded.get('runs', 0)} earlier run(s) of this book, "
            f"{recorded.get('decisions', 0)} recorded decision(s), "
            f"{recorded.get('chats', 0)} earlier conversation(s). "
            "Anything you ask here is added to that, and a later review can be asked what "
            "was asked before."
        )

    for turn in _history.turns():
        with st.chat_message("user"):
            st.markdown(turn["question"])
        with st.chat_message("assistant"):
            if turn.get("error"):
                st.error(turn["error"])
            else:
                st.markdown(turn["answer"])
                provenance = []
                if turn.get("retrieval"):
                    provenance.append(f"_retrieval: {turn['retrieval']}_")
                if turn.get("model"):
                    provenance.append(f"_model: `{turn['model']}` · {turn.get('tokens', 0):,} tokens_")
                if provenance:
                    st.caption(" · ".join(provenance))
                if turn.get("unsourced"):
                    st.warning(
                        "Figure(s) not in the evidence sent: "
                        + ", ".join(f"`{v}`" for v in turn["unsourced"])
                    )

    if not _history.turns():
        st.markdown("**Try one of these**")
        for suggestion in _SUGGESTIONS:
            if st.button(suggestion, key=f"ask_suggest_{suggestion[:24]}", width="stretch"):
                _respond(store, suggestion)

    question = st.chat_input("Ask about this view — a measure, a factor level, a year, a caveat")
    if question:
        _respond(store, question.strip())

    counts = _history.counts()
    with summary_slot:
        bar = st.columns([1, 1, 1, 1, 2])
        bar[0].metric("Turns", counts["turns"])
        bar[1].metric("Flagged", counts["flagged"],
                      help="Answers containing a figure absent from the evidence sent for them.")
        bar[2].metric("Failed", counts["failed"])
        bar[3].metric("Tokens", counts["tokens"])
        if counts["turns"]:
            bar[4].button("Clear conversation", on_click=_history.clear)


def _respond(store: Dict[str, Any], question: str) -> None:
    """Ask, answer, record. Failures are recorded as turns, not raised."""
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Retrieving and asking…"):
            result = _answer.answer_question(question, store)
        if result.ok:
            st.markdown(result.text)
            st.caption(
                f"_retrieval: {result.explanation}_ · model `{result.model}` · "
                f"{result.total_tokens:,} tokens · prompt {result.prompt_tokens:,} · "
                f"asked for {result.max_tokens_sent:,}"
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
    _history.append(turn)
    # Layer 6: the session copy is what the page reads; the record is what survives the
    # tab. Recording after rendering keeps the answer on screen even if the write fails.
    _history.persist(turn, store)
