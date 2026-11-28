"""
_render_evidence.py — drawing the numbers behind a finding.

One generic drawer, driven by the small declarative ``plot`` spec a detector emits
(``kind``/``x``/``y``/``band``/``markers``/``segments``/``parts``). Detectors never build
a figure: eleven separate chart builders would drift into eleven visual styles within a
month, and the point of this screen is that every finding is drawn the same way so a
shape means the same thing twice in a row.

Nothing here computes. The rows are handed over by the detector, which means the picture
and the headline cannot disagree — if they ever do, it is a data bug in one place and the
test suite catches it, rather than a chart that quietly re-derived something.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from pipeline.insights.stats._schema import EvidenceDetail

_HEIGHT = 300
_MARGIN = dict(l=48, r=24, t=44, b=36)


def render_chart(detail: EvidenceDetail, colour: str = "#1f77b4", key: str = "") -> None:
    """
    Draw one finding's evidence.

    Never raises. A finding whose plot cannot be drawn still shows its table — the
    failure is stated in a caption rather than swallowed, because a blank space where a
    chart should be is indistinguishable from "there was nothing to show".

    ``key`` matters in practice: two findings on one page can produce structurally
    identical figures, and Streamlit refuses duplicate auto-generated plotly ids by
    raising, which takes the whole slide down with it.
    """
    if not detail or not detail.plot:
        return
    try:
        figure = _build(detail, colour)
    except Exception as exc:  # noqa: BLE001 - a bad spec must not take the slide down
        st.caption(f"⚠︎ This finding's chart could not be drawn ({type(exc).__name__}: {exc}). "
                   "The table below has the same numbers.")
        return
    if figure is None:
        return
    st.plotly_chart(
        figure,
        width="stretch",
        key=key or None,
        config={"displayModeBar": False, "scrollZoom": False},
    )


def render_table(detail: EvidenceDetail, key: str = "") -> None:
    """The rows themselves, with the detector's own labels and units."""
    if not detail or not detail.rows:
        if detail and detail.note:
            st.caption(detail.note)
        return
    frame = pd.DataFrame(detail.rows)
    labels = {c["key"]: c["label"] for c in detail.columns if c.get("key") in frame.columns}
    frame = frame.rename(columns=labels)
    st.dataframe(frame, width="stretch", hide_index=True, key=key or None,
                 height=min(420, 40 + 28 * (len(frame) + 1)))
    bits: List[str] = []
    if detail.source:
        bits.append(f"Source: `{detail.source}`")
    if detail.truncated:
        bits.append(f"showing {len(detail.rows)} of {detail.rows_total} rows")
    if detail.note:
        bits.append(detail.note)
    if bits:
        st.caption(" · ".join(bits))


def _build(detail: EvidenceDetail, colour: str) -> Optional[go.Figure]:
    spec = detail.plot
    kind = str(spec.get("kind") or "")
    rows = detail.rows
    if not rows or kind not in ("series", "step", "bars", "pareto", "interval", "composition", "scatter"):
        return None

    x_key = str(spec.get("x") or "")
    xs = [row.get(x_key) for row in rows]
    figure = go.Figure()

    if kind == "composition":
        _draw_composition(figure, spec, rows)
    elif kind == "interval":
        _draw_interval(figure, spec, rows, colour)
    elif kind == "pareto":
        _draw_bars(figure, spec, rows, colour)
        _draw_cumulative(figure, spec, rows)
    elif kind == "bars":
        _draw_bars(figure, spec, rows, colour)
    else:  # series, step, scatter
        _draw_line(figure, spec, rows, colour, markers_as_points=(kind == "scatter"))

    if kind in ("series", "step") and spec.get("y2"):
        _draw_fit(figure, spec, rows)
    if kind in ("series", "step") and spec.get("band"):
        _draw_band(figure, spec, rows)
    if kind in ("series", "step"):
        _draw_segments(figure, spec, rows)

    for marker in spec.get("markers") or []:
        figure.add_vline(
            x=marker.get("x"), line_dash="dash", line_color="#6b7480",
            annotation_text=str(marker.get("label") or ""), annotation_position="top right",
        )
    reference = spec.get("reference_y")
    if reference is not None:
        figure.add_hline(
            y=float(reference), line_dash="dot", line_color="#6b7480",
            annotation_text=str(spec.get("reference_label") or f"{reference:g}"),
            annotation_position="bottom right",
        )

    xaxis = dict(title=str(spec.get("x_label") or ""),
                 tickangle=-30 if kind == "bars" else 0)
    if kind == "pareto":
        # Pareto categories are full factor-level names — "Distribution Channel=Super
        # Default", "Age 23 · Male · Occ Hazardous · 2018" — and there can be dozens.
        # Flat, they print on top of each other; tilted, size-limited and truncated,
        # with the full name always in the hover, the axis stays readable without
        # hiding which level a bar is. Past ~80 categories the axis takes its labels
        # back one at a time on hover — honest absence beats an illegible squeeze.
        labels = list(dict.fromkeys(str(v) for v in xs))
        if len(labels) <= 80:
            keep = 16 if len(labels) <= 24 else 12
            xaxis.update(tickmode="array", tickvals=labels,
                         ticktext=[label if len(label) <= keep else label[:keep - 1] + "…"
                                   for label in labels],
                         tickfont=dict(size=9))
        xaxis.update(tickangle=-45, automargin=True)

    figure.update_layout(
        height=_HEIGHT,
        margin=_MARGIN,
        template="plotly_white",
        title=_title(spec, kind),
        title_font_size=14,
        showlegend=_needs_legend(spec, kind),
        legend=dict(orientation="h", y=1.14, x=0, font=dict(size=10)),
        font=dict(size=11),
        yaxis=dict(title=str(spec.get("y_unit") or ""), gridcolor="#eceef0"),
        xaxis=xaxis,
        hovermode="x unified" if kind in ("series", "step") else "closest",
    )
    if spec.get("cumulative"):
        figure.update_layout(
            yaxis2=dict(title="cumulative share", overlaying="y", side="right",
                        range=[0, 1.05], showgrid=False),
        )
    return figure


def _title(spec: Dict[str, Any], kind: str) -> str:
    if spec.get("title"):
        return str(spec["title"])
    primary = spec.get("y") or {}
    label = primary.get("label") if isinstance(primary, dict) else str(primary)
    return label or ""


def _needs_legend(spec: Dict[str, Any], kind: str) -> bool:
    return bool(spec.get("y2") or spec.get("cumulative") or spec.get("parts") or kind == "composition")


def _draw_line(figure: go.Figure, spec: Dict[str, Any], rows: List[dict], colour: str,
               markers_as_points: bool = False) -> None:
    primary = spec.get("y") or {}
    key = primary.get("key")
    ys = [row.get(key) for row in rows]
    figure.add_trace(go.Scatter(
        x=_figure_x(spec, rows), y=ys, mode="markers+lines" if markers_as_points else "lines+markers",
        name=str(primary.get("label") or "observed"),
        line=dict(color=colour, width=2), marker=dict(size=7, color=colour),
    ))


def _draw_fit(figure: go.Figure, spec: Dict[str, Any], rows: List[dict]) -> None:
    second = spec.get("y2") or {}
    key = second.get("key")
    figure.add_trace(go.Scatter(
        x=_figure_x(spec, rows), y=[row.get(key) for row in rows], mode="lines",
        name=str(second.get("label") or "fitted"),
        line=dict(color="#6b7480", width=2, dash="dash"),
    ))


def _draw_band(figure: go.Figure, spec: Dict[str, Any], rows: List[dict]) -> None:
    band = spec.get("band") or {}
    lower = [row.get(band.get("lower")) for row in rows]
    upper = [row.get(band.get("upper")) for row in rows]
    if all(value is None for value in upper) or all(value is None for value in lower):
        return
    xs = _figure_x(spec, rows)
    figure.add_trace(go.Scatter(
        x=xs, y=upper, mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip",
    ))
    figure.add_trace(go.Scatter(
        x=xs, y=lower, mode="lines", line=dict(width=0), fill="tonexty",
        fillcolor="rgba(31,119,180,0.13)", name="confidence interval", hoverinfo="skip",
    ))


def _draw_segments(figure: go.Figure, spec: Dict[str, Any], rows: List[dict]) -> None:
    for segment in spec.get("segments") or []:
        figure.add_trace(go.Scatter(
            x=[segment.get("from_x"), segment.get("to_x")],
            y=[segment.get("y"), segment.get("y")],
            mode="lines",
            line=dict(color="#c0392b", width=3),
            name=str(segment.get("label") or "fitted level"),
            hovertemplate="%{y:.3f}<extra>%{fullData.name}</extra>",
        ))


def _draw_bars(figure: go.Figure, spec: Dict[str, Any], rows: List[dict], colour: str) -> None:
    primary = spec.get("y") or {}
    figure.add_trace(go.Bar(
        x=_figure_x(spec, rows), y=[row.get(primary.get("key")) for row in rows],
        name=str(primary.get("label") or "value"),
        marker=dict(color=colour, line=dict(width=0)),
    ))


def _draw_cumulative(figure: go.Figure, spec: Dict[str, Any], rows: List[dict]) -> None:
    key = spec.get("cumulative")
    figure.add_trace(go.Scatter(
        x=_figure_x(spec, rows), y=[row.get(key) for row in rows], mode="lines+markers",
        name="cumulative share", yaxis="y2", line=dict(color="#6b7480", width=2),
        marker=dict(size=6),
    ))


def _draw_interval(figure: go.Figure, spec: Dict[str, Any], rows: List[dict], colour: str) -> None:
    primary = spec.get("y") or {}
    band = spec.get("band") or {}
    xs = _figure_x(spec, rows)
    ys = [row.get(primary.get("key")) for row in rows]
    low = [row.get(band.get("lower")) for row in rows]
    high = [row.get(band.get("upper")) for row in rows]
    figure.add_trace(go.Scatter(
        x=xs, y=ys, mode="markers", name=str(primary.get("label") or "A/E"),
        marker=dict(size=13, color=colour, symbol="line-ns-open"),
    ))
    if not all(value is None for value in high):
        figure.add_trace(go.Scatter(
            x=xs, y=high, mode="markers", showlegend=False,
            error_y=dict(type="data", array=[
                (h - l) if (h is not None and l is not None) else None
                for h, l in zip(high, low)
            ], arrayminus=None, color=colour, width=2, thickness=2),
            marker=dict(size=13, color=colour),
            hoverinfo="y",
        ))


def _draw_composition(figure: go.Figure, spec: Dict[str, Any], rows: List[dict]) -> None:
    x_key = spec.get("x")
    parts = spec.get("parts") or [
        {"key": column, "label": column.replace("_", " ").capitalize()}
        for column in (rows[0].keys() if rows else [])
        if column != x_key and isinstance(rows[0].get(column), (int, float))
    ]
    palette = ["#1f77b4", "#e5a50a", "#c0392b", "#2ca02c", "#7f7f7f"]
    for index, part in enumerate(parts):
        figure.add_trace(go.Bar(
            x=[row.get(x_key) for row in rows],
            y=[row.get(part.get("key")) for row in rows],
            name=str(part.get("label") or part.get("key")),
            marker=dict(color=palette[index % len(palette)]),
        ))
    figure.update_layout(barmode="stack")


def _figure_x(spec: Dict[str, Any], rows: List[dict]) -> List[Any]:
    """The x values, in row order. Row order is the detector's, deliberately: a Pareto is
    sorted by the detector, a series by year, and the drawer must not second-guess either."""
    key = spec.get("x")
    return [row.get(key) for row in rows]
