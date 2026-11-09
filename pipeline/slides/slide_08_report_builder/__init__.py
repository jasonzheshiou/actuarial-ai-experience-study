"""
slide_08_report_builder — a shareable investigation note, assembled from sections.

Sections are discovered modules under ``sections/``, each declaring what it needs and
returning markdown. The deterministic sections can be printed without the model at all;
the commentary section is opt-in and is labelled machine-generated inside the document,
with the bundle fingerprint, detector list and method appendix attached so the numbers
can be re-derived by whoever receives it.

    _build.py     context assembly (always recomputed) and document assembly
    _render.py    picker, preview, Markdown/HTML download
    sections/     one file per section, each removable on its own
"""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

ORDER = 80
LABEL = "Report Builder"

try:
    from pipeline.slides.slide_08_report_builder import _build  # noqa: F401
    _AVAILABLE = True
    _IMPORT_ERROR = ""
except Exception as exc:  # noqa: BLE001
    _AVAILABLE = False
    _IMPORT_ERROR = str(exc)


def render(data_store: Dict[str, Any], tab_index: int = 0) -> None:  # noqa: ARG001
    """
    Render the report builder.

    Parameters
    ----------
    data_store : dict
        Shared store; the statistics used by the report are recalculated from it rather
        than reused, so a report cannot be built from a stale view.
    tab_index : int
        Unused; accepted for slide-contract symmetry.
    """
    if not _AVAILABLE:
        st.error("The report builder is unavailable.")
        st.code(_IMPORT_ERROR or "unknown import error")
        return

    from pipeline.slides.slide_08_report_builder._render import render_report

    st.markdown(
        "One document, assembled from independently removable sections. The statistics "
        "are recomputed as part of every build, so what downloads is exactly what this "
        "view says right now — including the method appendix and bundle fingerprint a "
        "reviewer needs to check it."
    )
    st.divider()
    render_report(data_store)
