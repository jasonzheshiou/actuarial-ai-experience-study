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

    # One line on what the tab is doing, then the models one click away. The whole
    # inventory of tests used to be printed up front as two paragraphs of prose ahead of
    # any result; the reviewer's ask was to say what the page does and keep the detail
    # behind a fold, so the registry itself now writes the list when it is opened.
    _WHAT = {
        0: "**What this tab does.** Statistical models run over the current view to "
           "identify the insights worth investigating; this tab keeps only the findings "
           "the screen judged **material** — worst and biggest first, each with its "
           "chart. Everything else is on **Other results**.",
        1: "**What this tab does.** Statistical models run over the current view to "
           "identify the insights worth investigating; this tab is the rest of the "
           "picture — watch items, context, and the tests that ran and came back clean "
           "— so an empty page can be told apart from an untested one. The headline "
           "results are on **Calculated findings**.",
        2: "**What this tab does.** The machinery page: which detectors ran, how long "
           "each took, any that failed, and the raw stored report.",
    }
    st.markdown(_WHAT.get(tab_index, _WHAT[0])
                + " No AI is involved — every number is calculated deterministically "
                "from the bundle.")

    try:
        _modules = sorted(_detector_modules(),
                          key=lambda m: str(getattr(m, "DETECTOR_ID", "")))
    except Exception:  # noqa: BLE001 - an unreadable registry should not blank the page
        _modules = []
    with st.expander(f"The {len(_modules)} statistical models behind this screen",
                     expanded=False):
        st.caption("The inference each one actually runs, and what it is for. All run "
                   "deterministically over the current view when statistics are "
                   "calculated.")
        for _module in _modules:
            _label = str(getattr(_module, "LABEL", "")
                         or getattr(_module, "DETECTOR_ID", "?"))
            _ask = str(getattr(_module, "WHAT_IT_TESTS", "") or "")
            _how = str(getattr(_module, "INFERENCE", "") or "")
            if _how and _ask:
                st.markdown(f"- **{_label}** — {_how}\n  \n  *What it's for:* {_ask}")
            elif _how:
                st.markdown(f"- **{_label}** — {_how}")
            elif _ask:
                st.markdown(f"- **{_label}** — *What it's for:* {_ask}")
            else:
                st.markdown(f"- **{_label}**")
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
