"""
charts.py — Chart rendering helpers for the experience dashboard.

Used by:
- slide modules for rendering charts
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from typing import List, Optional

from pipeline.helpers._benefit import BENEFITS, COLOR_DISCRETE_MAP, LABELS, order_benefit


def by_benefit(
    df: pd.DataFrame,
    x: str,
    y: str,
    kind: str = "bar",
    title: str = "",
    *,
    facet: bool = True,
    log_y: bool = False,
    reference: Optional[float] = None,
    y_title: Optional[str] = None,
    color: Optional[str] = "Benefit",
    height: int = 380,
    extras: Optional[dict] = None,
) -> go.Figure:
    """
    Draw one metric split by benefit, keeping the comparison legible.

    Rates are faceted into small multiples by default: Death incidence is a few per
    1,000 person-years while IP is well over a hundred, so a shared linear axis makes
    one series invisible. Ratios such as A/E already share a 0-2 scale and pass
    facet=False to overlay them. Colours are fixed per benefit so the same line means
    the same thing on every slide.

    Parameters
    ----------
    df : pandas.DataFrame
        Long frame carrying a Benefit column.
    x : str
        Category or time column.
    y : str
        Value column.
    kind : str
        "bar", "line" or "scatter".
    title : str
        Chart title.
    facet : bool
        One panel per benefit. Use for anything on a non-comparable scale.
    log_y : bool
        Logarithmic value axis, for overlaying rates of very different magnitude.
    reference : float, optional
        Horizontal reference line, e.g. 1.0 for A/E parity.
    y_title : str, optional
        Value axis label.
    color : str, optional
        Grouping column; defaults to Benefit.
    height : int
        Figure height.
    extras : dict, optional
        Extra keyword arguments passed to the plotly expression.

    Returns
    -------
    plotly.graph_objects.Figure
        An empty figure when there is nothing to draw.
    """
    if df is None or df.empty or x not in df.columns or y not in df.columns:
        return go.Figure()

    data = order_benefit(df)
    kwargs = dict(x=x, y=y, title=title, height=height)
    if extras:
        kwargs.update(extras)

    if facet and "Benefit" in data.columns and data["Benefit"].nunique() > 1:
        kwargs["facet_col"] = "Benefit"
        kwargs["facet_col_wrap"] = 2
        kwargs.setdefault("category_orders", {}).setdefault("Benefit", list(BENEFITS))
    elif color and color in data.columns:
        kwargs["color"] = color
        kwargs["color_discrete_map"] = COLOR_DISCRETE_MAP
        kwargs["category_orders"] = {color: [b for b in BENEFITS if b in set(data[color].dropna())]}

    maker = {"line": px.line, "scatter": px.scatter}.get(kind, px.bar)
    fig = maker(data, **kwargs)

    if kind == "bar" and facet is False:
        fig.update_layout(barmode="group")
    if log_y:
        fig.update_yaxes(type="log")
    if reference is not None:
        fig.add_hline(
            y=reference, line_dash="dash", line_color="gray",
            annotation_text=f"parity ({reference})", annotation_position="top right",
        )
    fig.update_layout(
        yaxis_title=y_title or y.replace("_", " "),
        xaxis_title=x.replace("_", " "),
        margin=dict(l=10, r=10, t=50, b=60),
    )
    if kind == "bar" and len(data) > 6:
        fig.update_xaxes(tickangle=-45)
    return fig


def benefit_metrics(store: dict, rows: List[dict]) -> None:
    """
    Render a compact metric grid, one row per benefit.

    Parameters
    ----------
    store : dict
        Unused; kept so call sites read like the other chart helpers.
    rows : list of dict
        Each entry needs "label" and "value", optionally "delta" and "help".
    """
    import streamlit as st

    if not rows:
        return
    columns = st.columns(min(len(rows), 4))
    for index, row in enumerate(rows):
        columns[index % 4].metric(
            row["label"], row["value"],
            delta=row.get("delta"), help=row.get("help"),
        )


def scope_caption(store: dict, scope: str) -> str:
    """
    Provenance caption naming the scope, bundle and window.

    Showing the applied generator controls matters here: a bundle built without drift,
    shocks or volatility has its overall A/E at 1.0 by construction, and a reader who
    does not know that will mistake an artefact for favourable experience.

    Parameters
    ----------
    store : dict
        data_store, supplying bundle_meta.
    scope : str
        Active benefit scope.

    Returns
    -------
    str
        Markdown caption, or an empty string without bundle metadata.
    """
    meta = (store or {}).get("bundle_meta") or {}
    if not meta:
        return ""
    controls = {k: v for k, v in (meta.get("controls") or {}).items() if v}
    text = (
        f"Scope: **{LABELS.get(scope, scope)}** · bundle `{meta.get('fingerprint') or '?'}` · "
        f"{meta.get('study_start')} → {meta.get('study_end')} · "
        f"expected basis: {meta.get('expected_basis') or 'unknown'}"
    )
    if controls:
        text += " · controls: " + ", ".join(f"{k} ({len(v)})" for k, v in controls.items())
    else:
        text += (
            " · ⚠️ **no drift, shocks or volatility applied** — overall A/E sits near 1.0 "
            "by construction, so read the spread across cells rather than the total"
        )
    return text


def plot_dual_axis_bar(
    df: pd.DataFrame,
    category_col: str,
    value_col: str,
    title: str,
    color: str = "#0061A0",
    y_max: Optional[float] = None,
) -> go.Figure:
    """
    Create a bar chart with dual axis (value and percentage).

    Parameters
    ----------
    df : pd.DataFrame
        Input data
    category_col : str
        Column name for x-axis categories
    value_col : str
        Column name for values to sum
    title : str
        Chart title
    color : str
        Bar color (default "#0061A0")
    y_max : float, optional
        Maximum y-axis value

    Returns
    -------
    go.Figure
        Plotly figure object
    """
    if df.empty or category_col not in df.columns or value_col not in df.columns:
        return go.Figure()

    df = df.copy()
    summ = df.groupby(category_col, observed=False).agg(
        Count=(category_col, "count"),
        Total=(value_col, "sum"),
    ).reset_index()
    summ["Share %"] = (summ["Count"] / summ["Count"].sum()) * 100

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=summ[category_col],
        y=summ["Share %"],
        name="Share %",
        marker_color=color,
        text=[f"{v:.1f}%" for v in summ["Share %"]],
        textposition="auto",
    ))
    fig.add_trace(go.Bar(
        x=summ[category_col],
        y=summ["Total"],
        name="Total",
        marker_color="#69B052",
        text=[f"{v:,.0f}" for v in summ["Total"]],
        textposition="auto",
        yaxis="y2",
    ))

    layout_args = dict(
        title=title,
        barmode="group",
        yaxis_title="Share (%)",
        height=350,
        margin=dict(l=10, r=10, t=40, b=100),
    )
    layout_args["legend"] = dict(orientation="h", yanchor="top", y=-0.4, xanchor="center", x=0.5)
    if y_max:
        layout_args["yaxis_range"] = [0, y_max]

    fig.update_layout(**layout_args)
    return fig


def plot_incidence_rate_heatmap(
    df: pd.DataFrame,
    x_col: str,
    y_col: str,
    value_col: str,
    title: str,
    colorscale: str = "RdYlBu_r",
) -> go.Figure:
    """
    Create a heatmap for incidence rates.

    Parameters
    ----------
    df : pd.DataFrame
        Input data with aggregated rates
    x_col : str
        Column for x-axis (e.g., AgeBand)
    y_col : str
        Column for y-axis (e.g., OccupationClass)
    value_col : str
        Column for cell values (incidence rate)
    title : str
        Chart title
    colorscale : str
        Plotly colorscale name

    Returns
    -------
    go.Figure
        Plotly heatmap figure
    """
    if df.empty:
        return go.Figure()

    pivot = df.pivot_table(index=y_col, columns=x_col, values=value_col, aggfunc="sum")

    fig = go.Figure(data=go.Heatmap(
        z=pivot.values,
        x=pivot.columns,
        y=pivot.index,
        colorscale=colorscale,
        text=np.round(pivot.values, 2),
        texttemplate="%{text:.1f}",
        colorbar=dict(title="Rate per 1,000"),
    ))
    fig.update_layout(
        title=title,
        height=400,
        xaxis_title=x_col,
        yaxis_title=y_col,
    )
    return fig


def plot_monthly_trend(
    df: pd.DataFrame,
    date_col: str,
    value_col: str,
    title: str,
    color: str = "#0061A0",
    aggregation: str = "sum",
) -> go.Figure:
    """
    Create a monthly trend line chart.

    Parameters
    ----------
    df : pd.DataFrame
        Input data with dates
    date_col : str
        Date column name
    value_col : str
        Value column to aggregate
    title : str
        Chart title
    color : str
        Line color
    aggregation : str
        Aggregation method ('sum' or 'count')

    Returns
    -------
    go.Figure
        Plotly line chart
    """
    if df.empty or date_col not in df.columns:
        return go.Figure()

    df = df.copy()
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    df = df.dropna(subset=[date_col])
    df = df.sort_values(date_col)

    df_monthly = df.set_index(date_col).resample("MS")[value_col].agg(aggregation).reset_index()
    df_monthly["Period"] = df_monthly[date_col].dt.strftime("%b %Y")

    fig = px.line(
        df_monthly,
        x="Period",
        y=value_col,
        title=title,
        markers=True,
    )
    fig.update_traces(line_color=color, marker_size=4)
    fig.update_layout(
        height=350,
        xaxis_title="Period",
        yaxis_title=value_col.replace("_", " ").title(),
        xaxis_tickangle=-45,
    )
    return fig


def plot_grouped_bar(
    df: pd.DataFrame,
    x_col: str,
    y_col: str,
    color_col: str,
    title: str,
    barmode: str = "group",
) -> go.Figure:
    """
    Create a grouped/stacked bar chart.

    Parameters
    ----------
    df : pd.DataFrame
        Input data
    x_col : str
        X-axis column
    y_col : str
        Y-axis value column
    color_col : str
        Column for color grouping
    title : str
        Chart title
    barmode : str
        'group' or 'stack'

    Returns
    -------
    go.Figure
        Plotly bar chart
    """
    if df.empty:
        return go.Figure()

    fig = px.bar(
        df,
        x=x_col,
        y=y_col,
        color=color_col,
        title=title,
        barmode=barmode,
    )
    fig.update_layout(
        height=400,
        xaxis_title=x_col,
        yaxis_title=y_col.replace("_", " ").title(),
        xaxis_tickangle=-45,
    )
    return fig


def plot_scatter_with_trend(
    df: pd.DataFrame,
    x_col: str,
    y_col: str,
    color_col: Optional[str] = None,
    title: str = "",
    trendline: str = "ols",
) -> go.Figure:
    """
    Create a scatter plot with optional trendline.

    Parameters
    ----------
    df : pd.DataFrame
        Input data
    x_col : str
        X-axis column
    y_col : str
        Y-axis column
    color_col : str, optional
        Column for color grouping
    title : str
        Chart title
    trendline : str
        Trendline type (default 'ols')

    Returns
    -------
    go.Figure
        Plotly scatter chart
    """
    if df.empty:
        return go.Figure()

    kwargs = dict(x=x_col, y=y_col, title=title, trendline=trendline)
    if color_col and color_col in df.columns:
        kwargs["color"] = color_col

    fig = px.scatter(df, **kwargs)
    fig.update_layout(height=400)
    return fig
