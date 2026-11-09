"""
slide_01_ae_by_year.py — shown as "Experience vs Assumption": the A/E view, overall by
experience year and re-cut by factor.

The module keeps its old file name because that name is the navigation key; the label is
what the sidebar shows, and it names both cuts rather than only the first one.

Tab 1 answers "is this line running above or below assumption, and in which year?".
Tab 2 answers "which factor explains it?" by re-aggregating the same priced cells.

Five lines are available: the four benefit incidence lines plus IP termination, which is
scored against the assumed recovery curves the bundle carries per diagnosis. When the
scope is All measures the recovery line appears alongside the four incidence lines.

The factor and the study window both come from the sidebar, so they apply to every page
and nothing here owns a selection widget of its own.

Every number shown here is pre-computed by the transforms; this module only slices,
orders and formats.
"""

from typing import Any, Dict, List

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from pipeline.helpers._benefit import ALL
from pipeline.helpers._measure import (
    RECOVERY,
    by_factor_for,
    by_factor_year_for,
    by_year_for,
    factor_is_split,
    measure_label,
    selected_measure,
    summary_for,
)
from pipeline.helpers.charts import by_benefit, scope_caption

SECTION = "default"
ORDER = 10
LABEL = "Experience vs Assumption"
TABS = ("By year (overall)", "Re-cut by factor")

#: Factors that Layer B carries no rate for, so a spread across them is a difference in
#: experience rather than a place where the assumption was wrong.
_MIX_ONLY = {
    "Smoker Status", "State", "Distribution Channel", "Premium Type", "Inside Super",
}

_YEAR_TABLE = ["Year", "ClaimCount", "ExpectedClaims", "AERatio", "LowerCI", "UpperCI", "PersonYears"]
_LEVEL_TABLE = ["Dimension", "Level", "ClaimCount", "ExpectedClaims", "AERatio", "LowerCI",
                "UpperCI", "PersonYears", "CredibilityZ", "MeetsMinCohort"]


def _band_figure(frame: pd.DataFrame, title: str) -> go.Figure:
    """
    Draw A/E over years with the Byar interval as a shaded band.

    Parameters
    ----------
    frame : pandas.DataFrame
        One line's yearly rows, sorted here.
    title : str
        Chart title.

    Returns
    -------
    plotly.graph_objects.Figure
    """
    data = frame.sort_values("Year")
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=data["Year"], y=data["UpperCI"], mode="none", showlegend=False,
        hoverinfo="skip", line=dict(width=0),
    ))
    fig.add_trace(go.Scatter(
        x=data["Year"], y=data["LowerCI"], mode="none", showlegend=False,
        fill="tonexty", fillcolor="rgba(221,132,82,0.18)", line=dict(width=0),
        hovertemplate="%{x}: %{y:.3f}<extra>lower CI</extra>",
    ))
    fig.add_trace(go.Scatter(
        x=data["Year"], y=data["AERatio"], mode="lines+markers", name="A/E",
        hovertemplate=(
            "%{x}<br>A/E %{y:.3f}<br>observed %{customdata[0]:,} / expected %{customdata[1]:,.0f}"
            "<extra></extra>"
        ),
        customdata=data[["ClaimCount", "ExpectedClaims"]].to_numpy(),
    ))
    fig.add_hline(y=1.0, line_dash="dot", line_color="grey", annotation_text="parity (1.0)")
    fig.update_layout(
        title=title, xaxis_title="Experience year", yaxis_title="A/E ratio",
        height=380, margin=dict(l=10, r=10, t=50, b=40), hovermode="closest",
    )
    return fig


def _split_figure(trend: pd.DataFrame, title: str) -> go.Figure:
    """
    Draw A/E over years with one line per factor level.

    Parameters
    ----------
    trend : pandas.DataFrame
        Rows from a factor-by-year frame, already filtered to one factor.
    title : str
        Chart title.

    Returns
    -------
    plotly.graph_objects.Figure
    """
    facet = "Benefit" if trend["Benefit"].nunique() > 1 else None
    fig = px.line(
        trend, x="Year", y="AERatio", color="Level", facet_col=facet,
        title=title, height=440,
    )
    fig.add_hline(y=1.0, line_dash="dot", line_color="grey", annotation_text="parity (1.0)")
    fig.update_layout(
        yaxis_title="A/E ratio", xaxis_title="Experience year",
        margin=dict(l=10, r=10, t=50, b=40),
    )
    return fig


def _viewable(frame: pd.DataFrame) -> pd.DataFrame:
    """Drop cohort-suppressed rows, returning an empty frame when nothing survives."""
    if frame is None or frame.empty or "MeetsMinCohort" not in frame.columns:
        return pd.DataFrame() if frame is None else frame
    return frame[frame["MeetsMinCohort"].astype(bool)]


def _show_table(frame: pd.DataFrame, columns: List[str], caption: str) -> None:
    """Render the numeric backing table for whichever columns the frame actually has."""
    cols = [c for c in columns if c in frame.columns]
    if not cols:
        return
    st.caption(caption)
    st.dataframe(frame[cols], width="stretch", hide_index=True)


def _mix_warning(factor: str) -> None:
    """Explain when a factor cut can only reflect experience, never the assumption."""
    if factor in _MIX_ONLY:
        st.warning(
            f"**{factor} is an exposure-mix cut, not an assumption cut.** Layer B prices "
            "incidence by age, gender and occupation only, and its recovery curves by "
            f"diagnosis only, so every level of {factor.lower()} is priced at the same "
            "rate and the spread shown here comes entirely from the observed side. Read "
            "it as a difference in experience, not as a place where the assumption was wrong.",
        )


def _metric_strip(store: Dict[str, Any], scope: str) -> None:
    """Show one A/E metric per selected line, unaffected by the factor choice."""
    summary = summary_for(store, scope)
    if summary.empty:
        return
    columns = st.columns(len(summary))
    for column, (_, row) in zip(columns, summary.iterrows(), strict=True):
        column.metric(
            str(row.get("Measure") or row.get("Benefit")),
            f"{float(row['AERatio']):.3f}",
            delta=f"CI {float(row['LowerCI']):.3f}-{float(row['UpperCI']):.3f}",
            help=(
                f"{int(row['ClaimCount']):,} observed vs {float(row['ExpectedClaims']):,.0f} "
                f"expected over {float(row['PersonYears']):,.0f} exposure years, for the "
                "study window in the sidebar. Byar Poisson interval at the configured "
                "confidence level."
            ),
        )
    st.caption(
        "A/E above 1.0 means more events than the bundle's own Layer-B assumption "
        "predicted for this window. Expected is priced per cell — incidence per "
        "policy-year, recovery per disabled claim-month — so no line is anchored to its "
        "claim target."
    )
    if scope in (ALL, RECOVERY):
        st.caption(
            "**IP termination** is not another benefit: it counts return-to-work events "
            "against the assumed monthly recovery curves, so its exposure is "
            "disabled-claim years and its rates are not comparable in magnitude with the "
            "incidence lines — its A/E is."
        )


def _overall_tab(store: Dict[str, Any], scope: str, factor: str) -> None:
    """Show totals per line, then the yearly path split by the sidebar factor if set."""
    _metric_strip(store, scope)

    by_year = by_year_for(store, scope)
    if by_year.empty:
        st.info("No A/E by year available for this bundle.")
        return

    if factor_is_split(factor):
        trend = _viewable(by_factor_year_for(store, scope))
        trend = trend[trend["Dimension"] == factor] if not trend.empty else trend
        if trend.empty:
            st.info(
                f"No rows for the factor **{factor}** in this selection. Diagnosis exists "
                "only for IP termination; the other factors cover every line."
            )
            return
        st.plotly_chart(_split_figure(trend, f"A/E by year, split by {factor.lower()}"))
        levels = _viewable(by_factor_for(store, scope))
        levels = levels[levels["Dimension"] == factor] if not levels.empty else levels
        if not levels.empty:
            st.subheader(f"Whole window by {factor.lower()}")
            _show_table(
                levels.sort_values("AERatio"), _LEVEL_TABLE,
                "Whole-window A/E per level, worst first. Intervals are Byar at the "
                "configured confidence level.",
            )
            _mix_warning(factor)
        return

    scoped = _viewable(by_year)
    if scoped.empty:
        st.info("All year cells fall below the minimum cohort exposure. Lower it in the sidebar.")
        return

    suppressed = len(by_year) - len(scoped)
    if suppressed > 0:
        st.caption(f"{suppressed} year cell(s) suppressed for thin exposure.")

    if scope != ALL and scoped["Benefit"].nunique() == 1:
        name = str(scoped["Benefit"].iloc[0])
        st.plotly_chart(_band_figure(scoped, f"{measure_label(name)}: A/E by experience year"))
    else:
        st.plotly_chart(
            by_benefit(
                scoped, "Year", "AERatio", kind="line", facet=True, color=None,
                reference=1.0, title="A/E by experience year, by measure", height=420,
            ),
        )

    st.subheader("Observed and expected counts by year")
    for benefit in scoped["Benefit"].unique():
        part = scoped[scoped["Benefit"] == benefit]
        with st.expander(f"{measure_label(str(benefit))} — yearly detail", expanded=scope != ALL):
            _show_table(part, _YEAR_TABLE, "Expected is the bundle's Layer-B assumption priced per cell.")


def _factor_tab(store: Dict[str, Any], scope: str, factor: str) -> None:
    """Show the sidebar factor's levels and their paths over the selected window."""
    if not factor_is_split(factor):
        st.info(
            "**Choose a factor in the sidebar** to re-cut this view. The whole-window "
            "totals on the other tab already reflect whatever factor is selected here."
        )
        return

    by_factor = _viewable(by_factor_for(store, scope))
    if by_factor.empty:
        st.info("No factor cuts available for this bundle.")
        return
    rows = by_factor[by_factor["Dimension"] == factor]
    if rows.empty:
        st.info(
            f"No rows for **{factor}** in this selection. Diagnosis exists only for IP "
            "termination; every other factor covers all four incidence lines too."
        )
        return

    single = scope != ALL
    st.plotly_chart(
        by_benefit(
            rows, "Level", "AERatio", kind="bar",
            facet=not single, color=None if not single else "Benefit",
            reference=1.0, title=f"A/E by {factor.lower()}",
            y_title="A/E ratio", height=400,
        ),
    )
    _show_table(
        rows.sort_values("AERatio"), _LEVEL_TABLE,
        "CredibilityZ is the classical credibility weight for the level; thin exposure is "
        "suppressed at the sidebar threshold.",
    )
    _mix_warning(factor)

    trend = _viewable(by_factor_year_for(store, scope))
    trend = trend[trend["Dimension"] == factor] if not trend.empty else trend
    if not trend.empty:
        st.subheader(f"{factor} over time")
        st.plotly_chart(_split_figure(trend, f"A/E by year, split by {factor.lower()}"))
        st.caption(
            "Each line is one level of the factor. A level that moves with the others is "
            "following the book; one that diverges is where the difference sits."
        )


def render(data_store: Dict[str, Any], tab_index: int = 0) -> None:
    """
    Render the A/E slide.

    Parameters
    ----------
    data_store : dict
        Shared store, supplying the incidence and recovery frames.
    tab_index : int
        Active tab: 0 overall by year, 1 re-cut by factor.
    """
    scope = selected_measure(data_store)
    factor = st.session_state.get("factor_scope", "No factor")
    caption = scope_caption(data_store, scope)
    if caption:
        st.caption(caption)

    if tab_index == 1:
        _factor_tab(data_store, scope, factor)
    else:
        _overall_tab(data_store, scope, factor)

    with st.expander("How to read this", expanded=False):
        st.markdown(
            """**What the expected side is.** Each incidence cell is priced from the
bundle's own `actuarial_assumptions` (Layer B): an expected rate per 1,000 at the cell's
attained age, times the gender factor, times the occupation multiplier, times the
person-years in force. Each disabled claim-month is priced against the assumed recovery
curve for that claim's diagnosis. Nothing here divides by observed counts, so a line
whose actuals were generated to hit a target is not automatically A/E of 1.0.

**What the band means.** Byar's Poisson interval on the observed count, at the
confidence level in the sidebar. A point estimate outside 1.0 whose interval still
crosses 1.0 is not evidence of anything.

**Narrowing the window** re-prices exposure and expected claims over the selected years
only, so the overall A/E moves with it. The boundary years are counted for the part of
the year inside the window, which is why a narrowed figure will not equal the bundle's
own report summed over the same years.
"""
        )
