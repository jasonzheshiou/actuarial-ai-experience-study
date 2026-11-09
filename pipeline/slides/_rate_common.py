"""
_rate_common.py — shared presentation for the two rate pages.

Not a slide: the discovery walker skips underscore-prefixed files. The actual-rate and
assumption-rate pages plot the same frames on the same axes and differ only in which
column they read, so the rendering lives here once.

Rates arrive pre-computed from the transforms as events per unit of exposure scaled by
the sidebar rate basis. Nothing is divided in this module.

Two things the axis has to carry, which is why this does not reuse ``charts.by_benefit``
for the split views:

* exposure is not one unit. Incidence lines are per policy person-years; the recovery
  line is per disabled claim-year. Each panel therefore names its own denominator,
  because a shared axis title cannot be truthful for both.
* a factor split must stay legible. ``by_benefit`` facets *or* colours, never both, so
  faceting by measure while colouring by level silently collapses the levels into one
  unlabelled line per panel. The figures below are built directly to avoid that.
"""

from typing import Any, Dict, Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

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
from pipeline.helpers.charts import scope_caption

#: Exposure denominator per line, used in panel titles and axis labels.
INCIDENCE_UNIT = "policy person-years"
RECOVERY_UNIT = "disabled claim-years"

_OWN_UNIT = {RECOVERY: RECOVERY_UNIT}

_TABLE_COLUMNS = ("Year", "ClaimCount", "ExpectedClaims", "PersonYears")


def unit_for(benefit: str) -> str:
    """Return the exposure unit label for one line."""
    return _OWN_UNIT.get(benefit, INCIDENCE_UNIT)


def basis(store: Dict[str, Any]) -> int:
    """The configured rate basis, e.g. 1000 for per-1,000."""
    return int(store.get("scale_factor") or 1000)


def _panel(benefit: str, scale: int) -> str:
    """Panel title naming the line and its denominator, so facets stay comparable."""
    return f"{measure_label(benefit)}\nper {scale:,} {unit_for(benefit)}"


def _kind(column: str) -> str:
    """Human name for what is being counted, from the rate column."""
    if column == "ObservedRate":
        return "Observed"
    return "Expected"


def _y_title(store: Dict[str, Any], column: str, single: Optional[str]) -> str:
    """
    Build a y-axis title that states the unit rather than implying a shared one.

    Parameters
    ----------
    store : dict
        data_store, for the rate basis.
    column : str
        Rate column plotted.
    single : str or None
        The one line plotted, or None when several share the axis.

    Returns
    -------
    str
    """
    scale = basis(store)
    counted = "Recoveries" if single == RECOVERY else "Claims"
    if single is not None:
        return f"{counted} per {scale:,} {unit_for(single)}"
    return f"{counted} per {scale:,} — unit shown on each panel"


def _strip_facet_prefix(fig: go.Figure) -> go.Figure:
    """Drop plotly's ``Panel=`` prefix from facet titles."""
    for annotation in fig.layout.annotations:
        text = getattr(annotation, "text", "") or ""
        if text.startswith("Panel="):
            annotation.text = text[len("Panel="):]
    return fig


def _format(value: float) -> str:
    """Render a rate with precision that suits its magnitude."""
    if pd.isna(value):
        return "n/a"
    return f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.1f}"


def _viewable(frame: pd.DataFrame) -> pd.DataFrame:
    """Drop rows below the cohort floor, returning an empty frame when none survive."""
    if frame is None or frame.empty:
        return pd.DataFrame()
    if "MeetsMinCohort" not in frame.columns:
        return frame
    return frame[frame["MeetsMinCohort"].astype(bool)]


def _style(fig: go.Figure, title: str, y_title: str, height: int) -> go.Figure:
    """Apply the shared rate-chart furniture: zero-anchored axis and tidy ticks."""
    fig.update_layout(
        title=title,
        yaxis_title=y_title,
        xaxis_title="Experience year",
        height=height,
        margin=dict(l=10, r=10, t=58, b=40),
    )
    fig.update_yaxes(rangemode="tozero", tickformat=",.1f", gridcolor="rgba(128,128,128,0.22)")
    fig.update_xaxes(dtick=1)
    return fig


def _trend_figure(
    store: Dict[str, Any], frame: pd.DataFrame, column: str, color: Optional[str], title: str
) -> go.Figure:
    """
    Plot a rate over years, faceted by line and optionally coloured by factor level.

    Parameters
    ----------
    store : dict
        data_store, for the rate basis.
    frame : pandas.DataFrame
        Rows to plot; must carry Benefit, Year and the rate column.
    column : str
        Rate column.
    color : str or None
        ``"Level"`` to split by factor, or None for one line per panel.
    title : str
        Chart title.

    Returns
    -------
    plotly.graph_objects.Figure
    """
    scale = basis(store)
    data = frame.copy()
    data["Panel"] = data["Benefit"].astype(str).map(lambda b: _panel(b, scale))
    multi = data["Benefit"].nunique() > 1
    height = 460 if multi else 380
    fig = px.line(
        data,
        x="Year",
        y=column,
        color=color,
        facet_col="Panel" if multi else None,
        facet_col_wrap=2 if multi else None,
        markers=True,
        height=height,
    )
    if not multi and color is None:
        fig.update_traces(name=measure_label(str(data["Benefit"].iloc[0])))
    if multi and color is None:
        # One trace per panel with no colour grouping: the legend would be empty rows.
        fig.update_layout(showlegend=False)
    single = None if multi else str(data["Benefit"].iloc[0])
    return _strip_facet_prefix(_style(fig, title, _y_title(store, column, single), height))


def _level_figure(
    store: Dict[str, Any], frame: pd.DataFrame, column: str, factor: str
) -> go.Figure:
    """
    Bar the rate across one factor's levels, one colour per line.

    Parameters
    ----------
    store : dict
        data_store, for the rate basis.
    frame : pandas.DataFrame
        ``by_factor`` rows filtered to the chosen factor.
    column : str
        Rate column.
    factor : str
        Factor label, for the axis title.

    Returns
    -------
    plotly.graph_objects.Figure
    """
    scale = basis(store)
    data = frame.copy()
    data["Panel"] = data["Benefit"].astype(str).map(lambda b: _panel(b, scale))
    multi = data["Benefit"].nunique() > 1
    fig = px.bar(
        data,
        x="Level",
        y=column,
        color="Benefit" if multi else None,
        facet_col="Panel" if multi else None,
        facet_col_wrap=2 if multi else None,
        barmode="group",
        height=430 if multi else 360,
    )
    fig.update_layout(
        xaxis_title=factor,
        yaxis_title=_y_title(store, column, None if multi else str(data["Benefit"].iloc[0])),
        legend_title_text="Line" if multi else "",
    )
    fig.update_yaxes(rangemode="tozero", tickformat=",.1f")
    return _strip_facet_prefix(fig)


def _strip(store: Dict[str, Any], scope: str, column: str) -> pd.DataFrame:
    """Render the per-line headline metrics and return the frame for reuse."""
    summary = summary_for(store, scope)
    if summary.empty or column not in summary.columns:
        return pd.DataFrame()
    scale = basis(store)
    columns = st.columns(len(summary))
    for col, (_, row) in zip(columns, summary.iterrows(), strict=True):
        benefit = str(row.get("Benefit") or "")
        col.metric(
            str(row.get("Measure") or measure_label(benefit)),
            _format(float(row[column])),
            help=(
                f"{int(row['ClaimCount']):,} observed vs {float(row['ExpectedClaims']):,.0f} "
                f"expected over {float(row['PersonYears']):,.0f} {unit_for(benefit)} in the "
                f"selected window, expressed per {scale:,} of that exposure."
            ),
        )
    return summary


def render_rate(
    data_store: Dict[str, Any], column: str, heading: str, opening: str, tab_index: int = 0
) -> None:
    """
    Render one rate page: headline rates, the yearly path, and the factor re-cut.

    Parameters
    ----------
    data_store : dict
        Shared store, supplying the incidence and recovery frames.
    column : str
        Rate column to plot: ``ObservedRate`` or ``AssumptionRate``.
    heading : str
        Page heading.
    opening : str
        Markdown explaining what the plotted column is.
    tab_index : int
        Unused; accepted for slide-contract symmetry.
    """
    scope = selected_measure(data_store)
    factor = st.session_state.get("factor_scope", "No factor")

    st.markdown(f"### {heading}")
    st.caption(opening)
    caption = scope_caption(data_store, scope)
    if caption:
        st.caption(caption)

    summary = _strip(data_store, scope, column)
    if summary.empty:
        st.info("No rate data available for this bundle.")
        return

    scale = basis(data_store)
    st.caption(
        f"Rates are per {scale:,} of each line's own exposure unit — "
        f"{INCIDENCE_UNIT} for the four incidence lines, {RECOVERY_UNIT} for IP termination "
        f"— and cover the study window in the sidebar. Change the basis there to rescale; "
        "the panels stay comparable to themselves over time, not across panels."
    )

    by_year = _viewable(by_year_for(data_store, scope))
    if by_year.empty:
        st.info("Every cell is below the minimum cohort exposure. Lower it in the sidebar.")
        return

    if factor_is_split(factor):
        _factor_view(data_store, scope, factor, column, by_year, heading)
    else:
        st.plotly_chart(
            _trend_figure(
                data_store, by_year, column, None, f"{heading} by experience year"
            ),
        )
        _counts_tables(data_store, by_year, column)


def _factor_view(
    data_store: Dict[str, Any],
    scope: str,
    factor: str,
    column: str,
    by_year: pd.DataFrame,
    heading: str,
) -> None:
    """
    Re-cut the rate page by the sidebar factor: levels, then each level over time.

    Parameters
    ----------
    data_store : dict
        Shared store.
    scope : str
        Active line.
    factor : str
        Selected factor label.
    column : str
        Rate column.
    by_year : pandas.DataFrame
        Unsplit yearly rows, shown underneath for reference.
    heading : str
        Page heading, for chart titles.
    """
    levels = _viewable(by_factor_for(data_store, scope))
    levels = levels[levels["Dimension"] == factor] if not levels.empty else levels
    trend = _viewable(by_factor_year_for(data_store, scope))
    trend = trend[trend["Dimension"] == factor] if not trend.empty else trend

    if levels.empty:
        st.warning(
            f"No rows for the factor **{factor}** in this selection. Diagnosis exists only "
            "for IP termination, since no other line is assumed to differ by diagnosis. Set "
            "the factor back to *No factor* to see the unsplit rates."
        )
        st.plotly_chart(
            _trend_figure(data_store, by_year, column, None, f"{heading} by experience year")
        )
        return

    st.subheader(f"Recut by {factor}")
    st.plotly_chart(_level_figure(data_store, levels, column, factor))

    st.plotly_chart(
        _trend_figure(
            data_store,
            trend,
            column,
            "Level",
            f"{heading} by year, one line per {factor.lower()}",
        ),
    )
    st.caption(
        f"Facets are separate lines ({'each with its own exposure unit' if trend['Benefit'].nunique() > 1 else 'one line'}); "
        f"colour is the {factor.lower()} level within that facet."
    )

    show = levels.sort_values(column, ascending=False)
    st.dataframe(
        show[["Benefit", "Level", "ClaimCount", "ExpectedClaims", "PersonYears", column]],
        width="stretch",
        hide_index=True,
        column_config={
            "Benefit": st.column_config.TextColumn("Line"),
            "ClaimCount": st.column_config.NumberColumn("Observed", format="%.0f"),
            "ExpectedClaims": st.column_config.NumberColumn("Expected", format="%.1f"),
            "PersonYears": st.column_config.NumberColumn("Exposure", format="%.0f"),
            column: st.column_config.NumberColumn("Rate", format="%.2f"),
        },
    )


def _counts_tables(data_store: Dict[str, Any], by_year: pd.DataFrame, column: str) -> None:
    """Show the counts and exposure behind each line's rate, per year."""
    st.subheader("Counts and exposure by year")
    for benefit in by_year["Benefit"].unique():
        part = by_year[by_year["Benefit"] == benefit]
        cols = [c for c in (*_TABLE_COLUMNS, column) if c in part.columns]
        with st.expander(
            f"{measure_label(str(benefit))} — {int(part['Year'].min())} to {int(part['Year'].max())}",
            expanded=False,
        ):
            st.caption(
                f"Exposure is {unit_for(str(benefit))}; the rate column is per "
                f"{basis(data_store):,} of it."
            )
            st.dataframe(part[cols], width="stretch", hide_index=True)
