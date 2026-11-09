"""
slide_05_statistical_screen — calculated findings, no model involved.

Sits before the recommendations slide on purpose: everything here is arithmetic on
frames the transforms already produced, so the numbers an LLM later words have already
been computed, tested and displayed. If this slide is deleted, the recommendations
slide still works — it recalculates the same report itself — and the four data slides
never notice.

Internal layout, each removable on its own:

    _trigger.py          button, cache key, engine call
    _render_findings.py  topic cards, formatted figures, audit trail
    _render_evidence.py  draws each finding's chart and row table from its spec
    _format.py           raw statistic names -> labelled, unit-correct lines
    _render_tables.py    detector status, timings, raw export
"""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

ORDER = 50
LABEL = "Statistical Screen"
TABS = ("Calculated findings", "Other results", "Detectors and raw statistics")

try:
    from pipeline.insights.stats import StatContext, run_all  # noqa: F401
    _AVAILABLE = True
    _IMPORT_ERROR = ""
except Exception as exc:  # noqa: BLE001 - the dashboard must survive a missing layer
    _AVAILABLE = False
    _IMPORT_ERROR = str(exc)


def render(data_store: Dict[str, Any], tab_index: int = 0) -> None:
    """
    Render the statistical screen for the active view.

    Parameters
    ----------
    data_store : dict
        Shared store, read through the ``_measure`` accessors.
    tab_index : int
        0 = material findings, 1 = everything the screen did not judge material,
        2 = detector status and raw statistics.
    """
    if not _AVAILABLE:
        st.error("The statistics layer is unavailable, so this slide cannot run.")
        st.code(_IMPORT_ERROR or "unknown import error")
        return

    from pipeline.slides.slide_05_statistical_screen._trigger import render_trigger
    from pipeline.slides.slide_05_statistical_screen._render_findings import render_findings
    from pipeline.slides.slide_05_statistical_screen._render_tables import render_tables

    from pipeline.insights.stats._engine import detectors as _detector_modules

    # Counted from the registry rather than written out: this sentence used to name every
    # test by hand, which is how it went on advertising a lapse test that had been parked.
    try:
        _count = len(_detector_modules())
    except Exception:  # noqa: BLE001 - an unreadable registry should not blank the page
        _count = None
    _opening = (f"**{_count} detectors** run deterministically over the current view"
                if _count else "A set of deterministic detectors runs over the current view")
    st.markdown(
        f"{_opening}: level against assumption, trend and the best single break, level "
        "outliers against the book, the credibility budget, goodness of fit, half-window "
        "shift, excess concentration, recovery and pricing coverage. Nothing here uses a "
        "model — these are the numbers the recommendations slide is allowed to talk about."
    )
    st.caption(
        "Each result is one line — which line, cut how, what was found, over what span — "
        "with its chart underneath; open it for the figures, the assumption it was measured "
        "against, the method and the rows. Only what the screen judged **material** is on "
        "this tab; watch items, context and the tests that came back clean sit on **Other "
        "results**. Only *Tested* results carry a p-value; a *Descriptive* one is a "
        "measurement with no test behind it, and a *Caveat* says how much the data can "
        "support the others."
    )
    st.divider()

    report = render_trigger(data_store)
    if report is None:
        return

    # Layer 6: say what the record did with this run, and what moved since the last one.
    # Both stay quiet when there is nothing to say — an empty "nothing changed" box beside
    # sixty-six findings reads as a check that was performed rather than one skipped.
    from pipeline.insights import _records  # noqa: PLC0415
    from pipeline.slides.slide_05_statistical_screen._render_findings import (  # noqa: PLC0415
        render_movement,
    )
    from pipeline.slides.slide_05_statistical_screen._trigger import (  # noqa: PLC0415
        movement_since_last_run,
        record_note,
    )

    st.caption(record_note(data_store, report))
    comparison = movement_since_last_run(data_store)
    if comparison is not None:
        render_movement(comparison)
    elif not _records.is_enabled():
        st.caption("Recording is switched off, so nothing on this page will be here tomorrow.")

    st.divider()
    if tab_index == 2:
        render_tables(report)
    elif tab_index == 1:
        render_findings(report, data_store, scope="other")
    else:
        render_findings(report, data_store, scope="material")
