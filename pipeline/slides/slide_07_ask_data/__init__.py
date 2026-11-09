"""
slide_07_ask_data — questions about the current view, answered from computed evidence.

Retrieval is deterministic and per turn, the model sees only aggregates, and every
figure in a reply is checked against what was sent for that question. Deleting this
folder costs the chat only; the statistics and recommendation slides are unaffected.

    _retriever.py  keyword/type retrieval over the fact sheet
    _answer.py     prompt assembly and figure checking
    _history.py    conversation state
    _chat_ui.py    the widget
"""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

ORDER = 70
LABEL = "Ask the Data"

try:
    from pipeline.slides.slide_07_ask_data import _answer  # noqa: F401
    _AVAILABLE = True
    _IMPORT_ERROR = ""
except Exception as exc:  # noqa: BLE001
    _AVAILABLE = False
    _IMPORT_ERROR = str(exc)


def render(data_store: Dict[str, Any], tab_index: int = 0) -> None:  # noqa: ARG001
    """
    Render the conversation.

    Parameters
    ----------
    data_store : dict
        Shared store, read-only, via the same fact sheet the analysts receive.
    tab_index : int
        Unused; accepted for slide-contract symmetry.
    """
    if not _AVAILABLE:
        st.error("The question-answering layer is unavailable.")
        st.code(_IMPORT_ERROR or "unknown import error")
        return

    from pipeline.slides.slide_07_ask_data._chat_ui import render_chat

    st.markdown(
        "Questions are answered about the **current measure and factor selection**, using "
        "the same fact sheet and calculated findings as the recommendations slide. Ask "
        "for a cut that is not on screen and the honest answer is that it was not computed "
        "for this view — change the sidebar and ask again."
    )
    st.divider()
    render_chat(data_store)
