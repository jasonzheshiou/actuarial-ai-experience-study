"""
slide_09_audit_trail — one line from the file on disk to the paragraph in the document.

An auditor does not read a dashboard, they follow a number. This page answers that in both
directions: pick a cohort and see everything that became of it, or take a figure out of a
stored report and walk it back to the rows that produced it.

It shows only what each component said about itself while it worked — the loader that read
a file, the transform that dropped a row, the rule that withheld a cell, the analyst that
named its evidence, the section that printed it. Where something was never recorded, this
page says *not recorded*. It will not reconstruct a chain from similar wording and present
it as evidence: a trail assembled by guessing is worse than a gap, because it gets believed.

    _render.py   the page

Deleting this folder costs the page only. Nothing else imports it, and the record it reads
is written whether or not anyone is looking at it.
"""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

ORDER = 90
LABEL = "Audit Trail"

try:
    from pipeline.slides.slide_09_audit_trail import _render  # noqa: F401
    _AVAILABLE = True
    _IMPORT_ERROR = ""
except Exception as exc:  # noqa: BLE001
    _AVAILABLE = False
    _IMPORT_ERROR = str(exc)


def render(data_store: Dict[str, Any], tab_index: int = 0) -> None:  # noqa: ARG001
    """Draw the trail for the current selection."""
    if not _AVAILABLE:
        st.error("The audit trail is unavailable.")
        st.code(_IMPORT_ERROR or "unknown import error")
        return

    _render.render(data_store)
