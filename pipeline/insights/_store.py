"""
_store.py — Session artifacts shared by the insight slides.

Slides may not import each other, so anything one slide produces and another consumes
has to live outside the slide layer. These helpers keep that handoff in one place with
namespaced keys, and store plain dictionaries rather than live objects so the
artifacts survive a rerun and can be dumped straight into a report.
"""

from __future__ import annotations

from typing import Any, Dict

STAT_REPORT = "insight_stat_report"
RECOMMENDATIONS = "insight_recommendations"
CHAT_HISTORY = "insight_chat_history"
LEDGER_CACHE = "insight_ledger"
# Two artifacts are session handles onto the *record* (layer 6) rather than copies
# of it: a run number and a conversation number. The history itself lives on disk in
# ``pipeline/insights/_records.py``; these only say which rows of it belong to this
# session, so a rerun can point at the same entries instead of writing duplicates.
RECORD_RUN = "insight_record_run"
RECORD_CHAT = "insight_record_chat"

_PREFIX = "insights__"


def _key(name: str) -> str:
    return f"{_PREFIX}{name}"


def get(name: str, default: Any = None) -> Any:
    """Read one artifact, or ``default`` when nothing has been produced yet."""
    import streamlit as st

    return st.session_state.get(_key(name), default)


def put(name: str, value: Any) -> None:
    """Write one artifact."""
    import streamlit as st

    st.session_state[_key(name)] = value


def clear_all() -> int:
    """
    Drop every insight artifact.

    Returns
    -------
    int
        How many were removed, so the UI can report what a reset actually did.
    """
    import streamlit as st

    doomed = [k for k in list(st.session_state.keys()) if k.startswith(_PREFIX)]
    for key in doomed:
        del st.session_state[key]
    return len(doomed)


def known_keys() -> Dict[str, str]:
    """Namespaced keys this module owns, for the diagnostics table."""
    return {
        "stat_report": _key(STAT_REPORT),
        "recommendations": _key(RECOMMENDATIONS),
        "chat_history": _key(CHAT_HISTORY),
        "ledger": _key(LEDGER_CACHE),
        "record_run": _key(RECORD_RUN),
        "record_chat": _key(RECORD_CHAT),
    }
