"""
slide_06_llm_recommendations — model-written advice over calculated findings.

Order matters and is enforced by ``ORDER``: the statistical screen precedes this slide
because everything the model says is built from findings computed there. The model is
given aggregates and verified findings, never raw exposure, and any figure it writes
that is not in its own prompt is flagged on the card.

Internal layout, each removable alone:

    _runner.py          fact sheet, cache keys, provider calls, citation checking
    _schema.py          Recommendation / AnalystResult records
    _render.py          advice cards and the transparency tab
    analysts/           one file per question asked of the data (a0…a4)

Delete the folder and the dashboard loses this slide only; the statistical screen keeps
every number the advice was based on.
"""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

ORDER = 60
LABEL = "LLM Recommendations"
TABS = ("Recommendations", "Prompt and raw response")

try:
    from pipeline.slides.slide_06_llm_recommendations import _runner  # noqa: F401
    _AVAILABLE = True
    _IMPORT_ERROR = ""
except Exception as exc:  # noqa: BLE001 - missing optional layer must not break discovery
    _AVAILABLE = False
    _IMPORT_ERROR = str(exc)


def _llm_for_view():
    """The configuration in force, so the advice tab counts comparable samplings only."""
    from pipeline.insights._config import load_llm_config

    return load_llm_config()


def render(data_store: Dict[str, Any], tab_index: int = 0) -> None:
    """
    Render the recommendations panel.

    Parameters
    ----------
    data_store : dict
        Shared store; read-only, and read through the statistics layer rather than
        directly, so the model never sees an unverified figure.
    tab_index : int
        0 = advice, 1 = prompts, raw replies and token cost.
    """
    if not _AVAILABLE:
        st.error("The LLM recommendation layer is unavailable.")
        st.code(_IMPORT_ERROR or "unknown import error")
        return

    from pipeline.slides.slide_06_llm_recommendations import _render

    st.markdown(
        "The model is asked **one question** about the **calculated findings**: what they "
        "mean, what must not be concluded from them, and what to do next. Every figure it "
        "can quote was computed by the statistical screen; a number that was not in its "
        "prompt is named on the card. Ask more than once and the panel counts how often "
        "the answer repeats — one reply is an anecdote, and how often the model agrees "
        "with itself is part of the evidence."
    )
    st.divider()

    results, diagnostics, _stale = _render.render_gate(data_store)
    if results is None:
        # The counts come from the record, not from this session, so a page opened cold still
        # shows what previous samplings agreed on. Withholding that until someone presses a
        # button would hide evidence that is already stored.
        if tab_index == 0:
            _render.render_consensus(data_store, _llm_for_view())
        return

    st.divider()
    if tab_index == 1:
        _render.render_prompt_view(results, diagnostics)
    else:
        _render.render_recommendations(results, diagnostics, store=data_store,
                                               llm_cfg=_llm_for_view())
