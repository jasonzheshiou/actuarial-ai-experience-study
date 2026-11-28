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
        0 = advice (and the only place advice can be generated); 1 = prompts, raw
        replies and token cost — a record of calls already made, with no controls
        of its own, so the same sampling cannot be started twice by accident.
    """
    if not _AVAILABLE:
        st.error("The LLM recommendation layer is unavailable.")
        st.code(_IMPORT_ERROR or "unknown import error")
        return

    from pipeline.slides.slide_06_llm_recommendations import _render

    st.markdown(
        "**What this tab does.** A large language model analyses the calculated "
        "findings from the statistical screen — what they mean, what must not be "
        "concluded from them, and what to do next. It writes no numbers of its own: "
        "every figure it quotes was calculated by the statistical screen."
    )
    st.divider()

    if tab_index == 1:
        # One Generate, in one place. Both tabs read the same stored sampling, so a
        # second button here was only ever a way to fire an extra sampling by accident.
        from pipeline.insights._store import RECOMMENDATIONS, get

        results, diagnostics = _render._rehydrate(get(RECOMMENDATIONS))
        if results is None:
            if _render.render_prompt_from_record(data_store):
                return  # rebuilt from the record — the honest full view, no session needed
            from pipeline.helpers._measure import selected_factor, selected_measure
            from pipeline.insights import _records

            meta = data_store.get("bundle_meta") or {}
            older = bool(_records.judgements_for_view(
                fingerprint=str(meta.get("fingerprint") or ""),
                scope=selected_measure(data_store), factor=selected_factor(),
                limit_runs=1))
            if older:
                st.info(
                    "Samplings **are** recorded for this view — but their raw replies were "
                    "made before the record started keeping replies (schema v6), so there "
                    "is nothing stored to show here. The counts and claims on the "
                    "Recommendations tab are built from them, and the next generation's "
                    "raw record will be stored and stay readable from here.", icon="📄")
            else:
                st.info(
                    "No recorded calls exist for this view yet — no prompts, no raw "
                    "replies, nothing to show. Press **Generate recommendations** on the "
                    "Recommendations tab; the prompt each analyst actually received, the "
                    "raw reply, and the token cost then appear here and stay readable "
                    "from the record afterwards.", icon="📄")
            return
        _render.render_prompt_view(results, diagnostics)
        return

    results, diagnostics, _stale = _render.render_gate(data_store)
    if results is not None:
        st.divider()
        _render.render_recommendations(results, diagnostics, store=data_store,
                                       llm_cfg=_llm_for_view())

    # The cross-sampling tally always follows the cards. It is the reason anyone runs
    # ten samplings, so it must not be the first thing to vanish when they succeed:
    # the counts come from the record, not from this session, so they survive a
    # reload, a cancellation, and a run still in flight — each recorded sampling
    # raises them.
    st.divider()
    _render.render_consensus(data_store, _llm_for_view())
