"""
_trigger.py — the calculation trigger, its cache key, and staleness handling.

The screen is trigger-driven because that is what "calculate on demand" means in
Streamlit: a button, a key that identifies exactly which view was calculated, and an
explicit stale state when the view has moved underneath the stored result. Auto-run is
off by default — the engine only takes tens of milliseconds, but a user who has
deliberately pressed a button should not have their result silently replaced by a
recalculation on the next slider drag.
"""

from __future__ import annotations

from typing import Optional

import streamlit as st

from pipeline.helpers._cache import AnalysisConfig
from pipeline.helpers._logging import get_logger
from pipeline.helpers._measure import selected_factor, selected_measure
from pipeline.insights import _store
from pipeline.insights.stats import StatContext, StatReport, run_all
from pipeline.insights.stats._engine import report_key

logger = get_logger("slides.stats.trigger")


def build_context(store) -> StatContext:
    """
    The active view, expressed the way the engine wants it.

    Read from session state rather than passed in, because the sidebar widgets own
    these values and the slide contract only hands over the store.
    """
    cfg = AnalysisConfig.from_store(store)
    return StatContext(
        store=store,
        cfg=cfg,
        scope=selected_measure(store),
        factor=selected_factor(),
        fingerprint=str(st.session_state.get("_bundle_fingerprint") or ""),
    )


def identities(ctx) -> tuple:
    """
    ``(frames identity, result identity)`` for this view, or ``("", "")`` when not in play.

    The result identity is the working it was run against plus the measure and factor on the
    sidebar, because a screen run on the Gender cut answers a different question from the
    same tests on the whole book.
    """
    from pipeline.insights import _derived

    if not _derived.enabled():
        return "", ""
    store = getattr(ctx, "store", None) or {}
    bundle_dir = str(store.get("bundle_dir") or "")
    if not bundle_dir:
        return "", ""
    fingerprint = str(getattr(ctx, "fingerprint", "") or "") or str(
        (store.get("bundle_meta") or {}).get("fingerprint") or "")
    if not fingerprint:
        return "", ""
    try:
        frames_id = _derived.frames_identity(
            bundle_dir=bundle_dir, fingerprint=fingerprint, config=getattr(ctx, "cfg", None))
    except Exception as exc:  # noqa: BLE001 - the store is an optimisation, never a dependency
        logger.warning(f"derived identity unavailable, recomputing: {exc}")
        return "", ""
    return frames_id, _derived.result_identity(
        frames_id, scope=str(getattr(ctx, "scope", "")), factor=str(getattr(ctx, "factor", "")))


def retrieve(ctx) -> tuple:
    """
    A screen already worked out for exactly this view, if the derived store has one.

    Returns ``(report, info)``; ``info`` says when it was calculated and which recorded run
    it became, because a number that arrived without being recomputed has to say so.
    """
    from pipeline.insights import _derived

    _, result_id = identities(ctx)
    if not result_id:
        return None, {}
    payload = _derived.load_result(result_id)
    if not payload:
        return None, {}
    try:
        report = StatReport.from_dict(payload)
    except (TypeError, ValueError, KeyError) as exc:
        logger.warning(f"stored screen unreadable, recomputing: {exc}")
        return None, {}
    return report, _derived.result_info(result_id)


def compute(store) -> StatReport:
    """Run every detector now, keep the result for the next time, and write it into the record."""
    ctx = build_context(store)
    frames_id, result_id = identities(ctx)
    report = run_all(ctx)
    run_id = record_run(ctx, report, store=store)
    _store.put(_store.STAT_REPORT, report.to_dict())
    _store.put(_store.RECORD_RUN, run_id)
    if result_id:
        from pipeline.insights import _derived

        _derived.store_result(result_id, report.to_dict(), source=frames_id,
                              scope=str(getattr(ctx, "scope", "")),
                              factor=str(getattr(ctx, "factor", "")),
                              run_id=run_id, ms=getattr(report, "duration_ms", None))
    return report


def record_run(ctx, report, store=None) -> Optional[int]:
    """
    Write this run and its findings into the record, returning the run id.

    Layer 6 is what lets a later review say "last time this was 1.18" instead of
    starting from nothing, so recording happens here rather than in a job nobody runs.
    It is best-effort on purpose: a locked or unwritable record must not cost the user
    the findings they just paid eleven seconds for, so a failure returns ``None`` and
    the slide says so instead of claiming a record it does not have.
    """
    from pipeline.insights import _records

    cfg = getattr(ctx, "cfg", None)
    view = {}
    for name in ("confidence_level", "full_credibility_threshold", "scale_factor",
                 "min_cohort_size", "numerator_basis", "study_start", "study_end"):
        value = getattr(cfg, name, None)
        if value is not None:
            view[name] = value

    from pipeline.helpers import _audit_census

    run_id = _records.record_run(
        report,
        census=_audit_census.snapshot(store),
        scope=str(getattr(ctx, "scope", "")),
        factor=str(getattr(ctx, "factor", "")),
        # A run recorded without a fingerprint can never be matched back to a view,
        # so fall back to the bundle's own rather than storing a blank identity.
        fingerprint=(str(getattr(ctx, "fingerprint", "") or "").strip()
                     or str(((store or {}).get("bundle_meta") or {}).get("fingerprint") or "")),
        config=view,
    )
    if run_id:
        _records.record_findings(run_id, getattr(report, "findings", []) or [])
    return run_id


def recorded_run_id(store) -> Optional[int]:
    """
    The run id this page's findings belong to, from the record if not from the session.

    Normally the artifact written by :func:`compute` is enough. If it has gone — an
    artifact reset, a different tab on the same session — the record itself still knows
    which run was the last one for this view, and re-deriving it beats telling the user
    nothing was recorded when it plainly was.
    """
    run_id = _store.get(_store.RECORD_RUN)
    if run_id:
        return int(run_id)
    from pipeline.insights import _records

    if not _records.is_enabled():
        return None
    ctx = build_context(store)
    latest = _records.runs(fingerprint=ctx.fingerprint, scope=ctx.scope, factor=ctx.factor,
                           limit=1)
    return int(latest[0].id) if latest else None


def record_note(store, report) -> str:
    """
    One line saying what the record did with this run, for the status area.

    Deliberately a string rather than a widget call: the slide owns the layout, and a
    recording that silently did nothing is the failure mode most likely to be missed.
    """
    from pipeline.insights import _records

    if not _records.is_enabled():
        return "Nothing is being recorded — set `[records] enabled = true` to keep history."
    run_id = recorded_run_id(store)
    if not run_id:
        return ("**Not recorded** — the record could not be written, so this run will not "
                "be here tomorrow.")
    previous = _records.previous_run(int(run_id))
    where = _records.database_path().name
    if previous is None:
        return f"Recorded as run **#{run_id}** — the first recorded run of this view (`{where}`)."
    return (f"Recorded as run **#{run_id}** · previous run of this view "
            f"#{previous.id} on {previous.created[:10]} (`{where}`).")


def movement_since_last_run(store):
    """
    What changed between this run and the previous recorded run of the same view.

    Returns ``None`` when there is nothing to compare (no previous run, or a record that
    could not be read), so the caller can stay silent rather than show an empty box.
    """
    from pipeline.insights import _records

    run_id = recorded_run_id(store)
    if not run_id or not _records.is_enabled():
        return None
    comparison = _records.compare_runs(int(run_id))
    if comparison.get("prior") is None:
        return None
    return comparison


def cached() -> Optional[StatReport]:
    """The last calculated report, whatever view it belongs to."""
    payload = _store.get(_store.STAT_REPORT)
    if not payload:
        return None
    try:
        return StatReport.from_dict(payload)
    except (TypeError, ValueError, KeyError):
        return None


def render_trigger(store) -> Optional[StatReport]:
    """
    Draw the controls and return the report to display, or ``None`` for "nothing yet".

    Returns
    -------
    StatReport or None
        The report to render. Stale reports are still returned — hiding them would
        make the slide look empty when what happened is that the view moved.
    """
    ctx = build_context(store)
    key = report_key(ctx)
    report = cached()
    fresh = report is not None and report.key == key
    stale = report is not None and report.key != key

    if report is None:
        # Same bundle, same window, same code: the screen was already worked out. Retrieving
        # it is not a shortcut around the arithmetic, it is the same arithmetic from last time,
        # and the caption below says which time.
        report, info = retrieve(ctx)
        if report is not None and report.key != key:
            report = None      # the store answered for a different question than this one
        elif report is not None:
            fresh = True
            st.session_state["_derived_stats"] = info

    col_run, col_auto, col_status = st.columns([1.1, 1.4, 3.5])
    pressed = col_run.button("Calculate statistics", type="primary", width="stretch")
    auto = col_auto.checkbox("Recalculate when view changes", value=False,
                             help="Off by default so a manual result is not replaced mid-investigation.")

    if pressed or (auto and not fresh):
        with st.spinner("Running the statistical screen..."):
            report = compute(store)
        fresh, stale = True, False

    if report is None:
        col_status.info(
            "Nothing calculated yet. Press **Calculate statistics** to run the deterministic "
            "tests against this view.",
            icon="ℹ️",
        )
        return None

    counts = report.counts()
    from pipeline.insights.stats._stats import alpha_for

    current_alpha = round(alpha_for(ctx.confidence), 6)
    if stale:
        moved = []
        if report.confidence_level != round(1.0 - current_alpha, 6):
            moved.append(f"significance (calculated at α={report.alpha:g}, now α={current_alpha:g})")
        if report.scope != ctx.scope or report.factor != ctx.factor:
            moved.append("the selected view")
        col_status.warning(
            "Findings are **stale** — " + ("; ".join(moved) or "the analysis settings moved")
            + ". Press the button to recalculate; nothing below has been recomputed.",
            icon="⚠️",
        )
    else:
        info = st.session_state.get("_derived_stats") or {}
        whence = (f" — retrieved from the store, calculated {info.get('created')} "
                  f"in {info.get('ms', 0):.0f} ms"
                  + (f", recorded as run #{info['run_id']}" if info.get("run_id") else "")
                  ) if info else ""
        col_status.success(
            f"{len(report.findings)} findings "
            f"(■ {counts['material']} · ▲ {counts['watch']} · ⓘ {counts['info']}) "
            f"from {len(report.detector_run)} detectors · {report.tests_run:,} tests at "
            f"α={report.alpha:g} · {report.duration_ms:.0f} ms at {report.created} · key `{key[:10]}`"
            f"{whence}",
            icon="✅",
        )

    if report.detector_errors:
        st.warning(
            "Detector(s) failed and reported no findings: "
            + "; ".join(f"`{k}` — {v}" for k, v in report.detector_errors.items())
        )
    return report
