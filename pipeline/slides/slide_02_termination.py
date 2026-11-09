"""
slide_02_termination.py — Benefit termination (lapse) by experience year.

A benefit terminates when the policyholder stops paying premiums for it. This slide
counts those events by the calendar year of the study in which they happened and sets
them against the in-force person-years of the same year, per benefit.

There is no A/E here, and that is a property of the data rather than a missing chart:
the bundle's Layer-B assumption carries incidence rates and recovery curves but no
lapse basis, so there is nothing to divide by.
"""

from typing import Any, Dict

import pandas as pd
import streamlit as st

from pipeline.helpers._benefit import ALL
from pipeline.helpers._config import show_lapse
from pipeline.helpers._measure import (
    FACTOR_NONE,
    RECOVERY,
    measure_label,
    selected_measure,
)
from pipeline.helpers.charts import by_benefit, scope_caption

SECTION = "default"
ORDER = 20
LABEL = "Policy Terminations (Lapse)"

#: Hidden, not retired. The screen is sound — the counts are tested against the exposure
#: file — but it shows lapse with no benchmark under it, while every other screen here
#: answers "against what?". app.py skips modules that declare HIDDEN, and the module is
#: still imported and still renders when asked, so it cannot rot unnoticed. Set
#: [features] show_lapse = true in config.toml to bring it back.
HIDDEN = not show_lapse()

_DURATION_TABLE = ["DurationBand", "Lapses", "ShareOfLapsed", "MeanDurationYears"]


def _slice(frame: pd.DataFrame, scope: str) -> pd.DataFrame:
    """
    Restrict a per-benefit lapse frame to the selected line.

    Lapse is a policy-level event and is only measured for the four benefit lines, so a
    scope of IP termination or any unknown key yields an empty frame rather than all rows.

    Parameters
    ----------
    frame : pandas.DataFrame
        A frame carrying a Benefit column.
    scope : str
        Active line.

    Returns
    -------
    pandas.DataFrame
    """
    if frame is None or frame.empty:
        return pd.DataFrame()
    if scope == ALL:
        return frame
    return frame[frame["Benefit"].astype(str) == scope]


def _render_factor(data_store: Dict[str, Any], scope: str, factor: str) -> None:
    """
    Show lapse experience split by the sidebar factor.

    Parameters
    ----------
    data_store : dict
        Shared store, supplying ``lapse_by_factor`` and ``lapse_by_factor_year``.
    scope : str
        Active measure.
    factor : str
        Factor label chosen in the sidebar.
    """
    levels = data_store.get("lapse_by_factor")
    if levels is None or levels.empty:
        st.info("No factor splits are available for lapse in this bundle.")
        return

    rows = levels[(levels["Dimension"] == factor) & (levels["Benefit"].astype(str) == scope)] \
        if scope != ALL else levels[levels["Dimension"] == factor]
    rows = rows[rows["MeetsMinCohort"].astype(bool)] if "MeetsMinCohort" in rows else rows
    if rows.empty:
        st.info(
            f"Lapse is a policy-level event, so **{factor}** has no rows here. Pick one of "
            "the policy attributes in the sidebar, or set the factor back to No factor."
        )
        return

    st.subheader(f"Lapse rate by {factor.lower()}")
    st.plotly_chart(
        by_benefit(
            rows, "Level", "AnnualisedLapseRate", kind="bar",
            facet=scope == ALL, color=None if scope == ALL else "Benefit",
            title=f"Annualised lapse rate by {factor.lower()}",
            y_title="Lapses per in-force person-year", height=380,
        ),
    )
    st.dataframe(
        rows[["Benefit", "Level", "Lapses", "PersonYears", "AnnualisedLapseRate"]],
        width="stretch", hide_index=True,
    )
    st.caption(
        "Each level's rate uses that level's own in-force person-years from the same "
        "priced grid as the overall view, so this is a rate per level rather than a share "
        "of the book-wide rate."
    )

    trend = data_store.get("lapse_by_factor_year")
    if trend is None or trend.empty:
        return
    lines = trend[(trend["Dimension"] == factor) & (trend["Benefit"].astype(str) == scope)] \
        if scope != ALL else trend[trend["Dimension"] == factor]
    lines = lines[lines["MeetsMinCohort"].astype(bool)] if "MeetsMinCohort" in lines else lines
    if lines.empty:
        return
    st.plotly_chart(
        by_benefit(
            lines, "Year", "AnnualisedLapseRate", kind="line",
            facet=scope == ALL, color="Level",
            title=f"Lapse rate by year, split by {factor.lower()}",
            y_title="Lapses per in-force person-year", height=420,
        ),
    )


def render(data_store: Dict[str, Any], tab_index: int = 0) -> None:
    """
    Render the termination slide.

    Parameters
    ----------
    data_store : dict
        Shared store, supplying ``lapse_summary``, ``lapse_by_year`` and
        ``lapse_by_duration``.
    tab_index : int
        Unused; accepted for slide-contract symmetry.
    """
    scope = selected_measure(data_store)
    caption = scope_caption(data_store, scope)
    if caption:
        st.caption(caption)

    if scope == RECOVERY:
        st.info(
            "**IP termination is not a lapse measure.** This slide counts policies that "
            "stopped paying premiums; recovery counts disabled claimants returning to "
            "work, which is scored as an A/E on the *Experience vs Assumption* slide "
            "instead. Choose a benefit, or All measures, to see lapse.",
        )
        return

    summary = data_store.get("lapse_summary")
    by_year = data_store.get("lapse_by_year")
    if summary is None or summary.empty or by_year is None or by_year.empty:
        st.info("No termination data for this bundle.")
        return

    st.warning(
        "**This is observed experience, not an A/E.** The bundle carries no assumed "
        "lapse basis, so lapse rates can be compared across years and benefits but "
        "cannot be scored against an expectation.",
    )

    scoped_summary = _slice(summary, scope)
    if not scoped_summary.empty:
        columns = st.columns(min(len(scoped_summary), 4))
        for column, (_, row) in zip(columns, scoped_summary.iterrows(), strict=True):
            column.metric(
                measure_label(str(row["Benefit"])),
                f"{float(row['MeanAnnualisedLapseRate']) * 100:.2f}%/yr",
                delta=f"{int(row['PoliciesLapsed']):,} lapses of {int(row['PoliciesAttached']):,}",
                help=(
                    f"{int(row['PoliciesLapsed']):,} lapses inside the selected window over "
                    f"{float(row['TotalPersonYears']):,.0f} in-force person-years in the same "
                    f"window ({float(row['LapseShare']) * 100:.1f}% of the "
                    f"{int(row['PoliciesAttached']):,} policies carrying this benefit ever "
                    f"lapsed within it). Median duration at lapse "
                    f"{float(row['MedianDurationAtLapseYears']):.1f} years."
                ),
            )

    factor = st.session_state.get("factor_scope", FACTOR_NONE)
    if factor != FACTOR_NONE:
        _render_factor(data_store, scope, factor)
        return

    eligible = by_year[by_year["MeetsMinCohort"].astype(bool)] if "MeetsMinCohort" in by_year else by_year
    scoped = _slice(eligible, scope)
    if scoped.empty:
        st.info("Every year is below the minimum cohort exposure. Lower it in the sidebar.")
        return

    st.plotly_chart(
        by_benefit(
            scoped, "Year", "AnnualisedLapseRate", kind="line",
            facet=scope == ALL, color=None if scope == ALL else "Benefit",
            title="Annualised lapse rate by experience year",
            y_title="Lapses per in-force person-year", height=400,
        ),
        width="stretch",
    )
    st.caption(
        "The rate is lapses in the year divided by in-force person-years in that year, so "
        "it is a central rate rather than a start-of-year decrement."
    )

    st.plotly_chart(
        by_benefit(
            scoped, "Year", "Lapses", kind="bar",
            facet=scope == ALL, color=None if scope == ALL else "Benefit",
            title="Lapse counts by experience year", y_title="Lapses", height=360,
        ),
        width="stretch",
    )

    first, last = int(scoped["Year"].min()), int(scoped["Year"].max())
    st.info(
        f"**Expect the first and last year to look wrong ({first} and {last}).** The "
        "generator's lapse loop starts its clock at the later of issue and study start "
        "plus a 30-day cooling-off period, and applies a full-year rate to whatever part "
        "of the final year remains. That depresses the first experience year and inflates "
        "the last one. Treat both as model artefacts until checked against the generator, "
        "not as termination experience.",
    )

    duration = data_store.get("lapse_by_duration")
    if duration is not None and not duration.empty:
        st.subheader("Duration at lapse")
        scoped_dur = _slice(duration, scope)
        if scoped_dur is not None and not scoped_dur.empty:
            st.plotly_chart(
                by_benefit(
                    scoped_dur, "DurationBand", "Lapses", kind="bar",
                    facet=scope == ALL, color=None if scope == ALL else "Benefit",
                    title="Lapses by policy duration at termination",
                    y_title="Lapses", height=340,
                ),
                width="stretch",
            )
            st.dataframe(
                scoped_dur[[c for c in _DURATION_TABLE if c in scoped_dur.columns]],
                width="stretch", hide_index=True,
            )
        else:
            st.info("No lapses fall in the selected benefit's duration bands.")

    with st.expander("Yearly table", expanded=False):
        st.dataframe(
            scoped[["Benefit", "Year", "Lapses", "PersonYears", "InForceAtYearStart",
                    "AnnualisedLapseRate"]],
            width="stretch", hide_index=True,
        )
