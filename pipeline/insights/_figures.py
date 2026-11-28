"""
_figures.py — the figure plane: charts that exist as objects, not as pixels on a screen.

Until now the A/E charts only existed while a slide was rendering them: plotly figures
built, drawn, thrown away. That is why the report writer could not "pull those graphs" —
there was nothing to pull. This module makes a chart a thing: it is written to disk, it
has an id, and anything downstream (the report, a record, a second reader) can point at
it.

Charts are drawn as SVG here rather than exported from plotly on purpose. The screen
keeps its interactive plotly figures; a document needs a static file with no JavaScript,
no browser and no kaleido binary in the way, so the report's charts are drawn directly
from the same frames the screen reads. Same numbers, same suppression rules, different
medium — and because the writer is deterministic, a figure id is reproducible and a
test can assert on the text of the picture.

Nothing here raises: a chart that cannot be drawn returns ``None`` and says why in the
log, so a report degrades to text rather than failing.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pipeline.helpers._logging import get_logger
from pipeline.insights import _records

logger = get_logger("insights.figures")

WIDTH = 760
HEIGHT = 360
MARGIN = {"top": 34, "right": 24, "bottom": 46, "left": 62}
#: A/E values outside this band make the y-axis stretch until the interesting years
#: flatten out, so the axis is clamped and the outlying point is labelled instead.
AXIS_PAD = 0.12
_SLUG = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Figure:
    """A chart that exists on disk and can be cited."""

    id: str
    kind: str
    title: str
    path: Path
    relative: str
    meta: Dict[str, Any]

    def markdown(self) -> str:
        """The line a markdown document uses to show this figure."""
        return f"![{self.title}]({self.relative})"

    def link(self) -> str:
        """A plain reference, for places where embedding is wrong."""
        return f"[{self.title}]({self.relative})"


def figures_dir() -> Path:
    """Where published figures live, beside the record file."""
    return _records.database_path().parent / "figures"


def _slug(text: str, limit: int = 40) -> str:
    clean = _SLUG.sub("-", str(text).lower()).strip("-")
    return (clean[:limit].rstrip("-")) or "figure"


def publish(kind: str, title: str, svg: str, meta: Optional[Dict[str, Any]] = None) -> Optional[Figure]:
    """
    Write one SVG and return its :class:`Figure`, or ``None`` if it could not be written.

    The id is a hash of the drawing itself, so the same chart republished is the same
    file: a report built twice names the same pictures, and a changed picture cannot
    quietly keep an old name.
    """
    if not svg or "<svg" not in svg:
        return None
    digest = hashlib.sha1(svg.encode("utf-8")).hexdigest()[:12]
    name = f"{_slug(kind)}-{_slug(title)}-{digest}.svg"
    try:
        folder = figures_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        if not path.exists():
            path.write_text(svg, encoding="utf-8")
        return Figure(id=f"{kind}:{digest}", kind=kind, title=title, path=path,
                      relative=f"figures/{name}", meta=dict(meta or {}))
    except OSError as exc:
        logger.warning(f"could not publish figure {title!r}: {exc}")
        return None


def list_published(limit: int = 50) -> List[Dict[str, str]]:
    """What is in the figure folder right now, newest first."""
    folder = figures_dir()
    try:
        files = sorted(folder.glob("*.svg"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []
    return [{"name": path.name, "relative": f"figures/{path.name}",
             "title": path.name.rsplit("-", 1)[0].replace("-", " ")}
            for path in files[: int(limit)]]


# ---------------------------------------------------------------------------
# the drawing primitives
# ---------------------------------------------------------------------------

def _escape(text: Any) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _frame(title: str, subtitle: str) -> Tuple[List[str], int, int]:
    plot_w = WIDTH - MARGIN["left"] - MARGIN["right"]
    plot_h = HEIGHT - MARGIN["top"] - MARGIN["bottom"]
    body = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="ui-sans-serif, Helvetica, Arial, sans-serif">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#ffffff"/>',
        f'<text x="{MARGIN["left"]}" y="22" font-size="15" font-weight="700" fill="#1b2430">'
        f'{_escape(title)}</text>',
    ]
    if subtitle:
        body.append(f'<text x="{MARGIN["left"]}" y="31" font-size="10.5" fill="#6b7889">'
                    f'{_escape(subtitle)}</text>')
    return body, plot_w, plot_h


def _finish(body: List[str], footer: str) -> str:
    if footer:
        body.append(f'<text x="{MARGIN["left"]}" y="{HEIGHT - 8}" font-size="10" fill="#8fa0b4">'
                    f'{_escape(footer)}</text>')
    body.append("</svg>")
    return "\n".join(body)


def _scale(minimum: float, maximum: float, value: float, height: float) -> float:
    """
    Position ``value`` inside ``[minimum, maximum]`` as a pixel offset within
    ``height`` — 0.0 sits on the axis, ``height`` at the top of the plot.

    A degenerate axis (span zero) puts everything on the axis rather than
    dividing by zero: a line is more honest than a crash in a report figure.
    """
    span = maximum - minimum
    if span <= 0:
        return 0.0
    return (value - minimum) / span * height


def _axis(body: List[str], plot_x: int, plot_y: int, plot_w: int, plot_h: int,
          low: float, high: float, ticks: Sequence[float], unit: str = "") -> None:
    body.append(f'<line x1="{plot_x}" y1="{plot_y + plot_h}" x2="{plot_x + plot_w}" '
                f'y2="{plot_y + plot_h}" stroke="#9aa7b6" stroke-width="1.2"/>')
    body.append(f'<line x1="{plot_x}" y1="{plot_y}" x2="{plot_x}" y2="{plot_y + plot_h}" '
                f'stroke="#9aa7b6" stroke-width="1.2"/>')
    for value in ticks:
        if not (low <= value <= high):
            continue
        y = plot_y + plot_h - _scale(low, high, value, plot_h)
        body.append(f'<line x1="{plot_x}" y1="{y:.1f}" x2="{plot_x + plot_w}" y2="{y:.1f}" '
                    f'stroke="#e7ebf0" stroke-width="1"/>')
        body.append(f'<text x="{plot_x - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="10.5" '
                    f'fill="#6b7889">{value:,.4g}{unit}</text>')


def line_chart(title: str, subtitle: str, x_labels: Sequence[str],
               series: Sequence[Tuple[str, Sequence[Optional[float]]]], *,
               colours: Sequence[str] = ("#b8761f", "#2f6f8f", "#7a4fa3"),
               reference: Optional[float] = 1.0, footer: str = "") -> Optional[str]:
    """
    A multi-series line chart over categorical x positions.

    Gaps are allowed: a year with no expected claims is a missing point, and joining
    across it would invent a straight line through a year that had no data.
    """
    values = [value for _, points in series for value in points
              if isinstance(value, (int, float)) and value == value]
    if not values or not list(x_labels):
        return None
    body, plot_w, plot_h = _frame(title, subtitle)
    plot_x, plot_y = MARGIN["left"], MARGIN["top"] + 6

    low, high = min(values), max(values)
    if reference is not None:
        low, high = min(low, reference), max(high, reference)
    pad = max(abs(high - low) * AXIS_PAD, abs(high) * 0.02 or 1.0)
    low, high = low - pad, high + pad

    step = plot_w / max(len(list(x_labels)), 1)
    ticks = [low + (high - low) * i / 4 for i in range(5)]
    _axis(body, plot_x, plot_y, plot_w, plot_h, low, high, ticks)

    for index, label in enumerate(x_labels):
        x = plot_x + step * (index + 0.5)
        if len(x_labels) <= 14 or index % max(1, len(x_labels) // 12) == 0:
            body.append(f'<text x="{x:.1f}" y="{plot_y + plot_h + 16}" text-anchor="middle" '
                        f'font-size="10" fill="#6b7889">{_escape(label)}</text>')

    for position, (name, points) in enumerate(series):
        colour = colours[position % len(colours)]
        segments: List[str] = []
        current: List[str] = []
        for index, value in enumerate(points):
            if not isinstance(value, (int, float)) or value != value:
                if len(current) > 1:
                    segments.append(" ".join(current))
                current = []
                continue
            x = plot_x + step * (index + 0.5)
            y = plot_y + plot_h - _scale(low, high, float(value), plot_h)
            current.append(f"{x:.1f},{y:.1f}")
            body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="{colour}"/>')
        if len(current) > 1:
            segments.append(" ".join(current))
        for segment in segments:
            body.append(f'<polyline points="{segment}" fill="none" stroke="{colour}" stroke-width="2"/>')
        legend_x = plot_x + 6 + position * 150
        body.append(f'<rect x="{legend_x}" y="{plot_y - 10}" width="10" height="10" fill="{colour}"/>')
        body.append(f'<text x="{legend_x + 15}" y="{plot_y - 1}" font-size="10.5" fill="#39434f">'
                    f'{_escape(name)}</text>')

    if reference is not None and low <= reference <= high:
        y = plot_y + plot_h - _scale(low, high, reference, plot_h)
        body.append(f'<line x1="{plot_x}" y1="{y:.1f}" x2="{plot_x + plot_w}" y2="{y:.1f}" '
                    f'stroke="#a33b3b" stroke-width="1.2" stroke-dasharray="6 4"/>')
        body.append(f'<text x="{plot_x + plot_w}" y="{y - 5:.1f}" text-anchor="end" font-size="10" '
                    f'fill="#a33b3b">expected = 1.000</text>')
    return _finish(body, footer)


def bar_chart(title: str, subtitle: str, labels: Sequence[str], values: Sequence[Optional[float]],
              *, highlight: Optional[int] = None, reference: Optional[float] = None,
              colour: str = "#b8761f", unit: str = "", footer: str = "") -> Optional[str]:
    """A bar chart with one bar optionally marked out, for a factor cut."""
    clean = [(label, value) for label, value in zip(labels, values)
             if isinstance(value, (int, float)) and value == value]
    if not clean:
        return None
    body, plot_w, plot_h = _frame(title, subtitle)
    plot_x, plot_y = MARGIN["left"], MARGIN["top"] + 6

    values_only = [value for _, value in clean]
    low, high = min(0.0, min(values_only)), max(values_only)
    if reference is not None:
        low, high = min(low, reference), max(high, reference)
    high += max(abs(high) * 0.08, 0.01)
    step = plot_w / len(clean)
    bar_w = max(6.0, step * 0.62)
    ticks = [low + (high - low) * i / 4 for i in range(5)]
    _axis(body, plot_x, plot_y, plot_w, plot_h, low, high, ticks, unit=unit)

    for index, (label, value) in enumerate(clean):
        x = plot_x + step * index + (step - bar_w) / 2
        base = plot_y + plot_h - _scale(low, high, 0.0, plot_h)
        top = plot_y + plot_h - _scale(low, high, float(value), plot_h)
        shade = "#a33b3b" if index == highlight else colour
        body.append(f'<rect x="{x:.1f}" y="{min(top, base):.1f}" width="{bar_w:.1f}" '
                    f'height="{abs(base - top):.1f}" fill="{shade}" opacity="0.9"/>')
        label_x = plot_x + step * index + step / 2
        if len(clean) <= 14 or index % max(1, len(clean) // 12) == 0:
            body.append(f'<text x="{label_x:.1f}" y="{plot_y + plot_h + 16}" text-anchor="middle" '
                        f'font-size="9.5" fill="#6b7889">{_escape(label)}</text>')
    if reference is not None:
        y = plot_y + plot_h - _scale(low, high, reference, plot_h)
        body.append(f'<line x1="{plot_x}" y1="{y:.1f}" x2="{plot_x + plot_w}" y2="{y:.1f}" '
                    f'stroke="#a33b3b" stroke-width="1.2" stroke-dasharray="6 4"/>')
    return _finish(body, footer)


# ---------------------------------------------------------------------------
# figures from the pipeline's own frames
# ---------------------------------------------------------------------------

def _benefits(store: Dict[str, Any], measures: Optional[Sequence[str]]) -> List[str]:
    frame = store.get("ae_by_year")
    if frame is None or not len(frame):
        return []
    available = [str(value) for value in frame["Benefit"].dropna().unique()]
    if measures:
        # A line that is not in this bundle gets no chart rather than somebody else's:
        # a chart of the wrong experience line under the right heading is worse than none.
        return [measure for measure in measures if measure in available]
    return available


def ae_by_year_figures(store: Dict[str, Any], measures: Optional[Sequence[str]] = None) -> List[Figure]:
    """
    One A/E path chart per experience line, from ``ae_by_year``.

    Plots actual and expected claims as a ratio, which is what every screen and every
    finding talks about; drawing raw counts instead would show exposure, not experience.
    """
    frame = store.get("ae_by_year")
    figures: List[Figure] = []
    if frame is None or not len(frame) or "AERatio" not in frame.columns:
        return figures
    for benefit in _benefits(store, measures):
        rows = frame[frame["Benefit"] == benefit].sort_values("Year")
        if not len(rows):
            continue
        labels = [str(int(year)) for year in rows["Year"]]
        ratio = [float(value) if value == value else None for value in rows["AERatio"]]
        svg = line_chart(
            f"A/E by year — {benefit}",
            f"{len(labels)} years · claims ÷ expected claims · 1.000 is exactly the pricing",
            labels, [("Actual / expected", ratio)], reference=1.0,
            footer=(f"published by the figure plane · {rows['ClaimCount'].sum():,.0f} claims against "
                    f"{rows['ExpectedClaims'].sum():,.1f} expected"),
        )
        figure = publish("ae-by-year", f"A/E by year — {benefit}", svg,
                         meta={"benefit": benefit, "years": len(labels)})
        if figure:
            figures.append(figure)
    return figures


def ae_by_factor_figures(store: Dict[str, Any], factor: Optional[str] = None,
                         measures: Optional[Sequence[str]] = None,
                         top: int = 12) -> List[Figure]:
    """One bar chart per experience line for the current factor cut, biggest levels first."""
    frame = store.get("ae_by_factor")
    figures: List[Figure] = []
    if frame is None or not len(frame) or "AERatio" not in frame.columns:
        return figures
    for benefit in _benefits(store, measures):
        rows = frame[frame["Benefit"] == benefit]
        if factor and "Dimension" in rows.columns:
            picked = rows[rows["Dimension"].astype(str) == str(factor)]
            if len(picked):
                rows = picked
        if not len(rows):
            continue
        rows = rows.sort_values("ExpectedClaims", ascending=False).head(int(top))
        labels = [str(value) for value in rows["Level"]]
        values = [float(value) if value == value else None for value in rows["AERatio"]]
        dimension = str(rows["Dimension"].iloc[0]) if "Dimension" in rows.columns else "level"
        svg = bar_chart(
            f"A/E by {dimension} — {benefit}",
            f"top {len(labels)} levels by expected claims · dashed line is the pricing",
            labels, values, reference=1.0,
            footer="published by the figure plane · bars are A/E, not claim counts",
        )
        figure = publish("ae-by-factor", f"A/E by {dimension} — {benefit}", svg,
                         meta={"benefit": benefit, "dimension": dimension})
        if figure:
            figures.append(figure)
    return figures


def finding_figure(finding: Any) -> Optional[Figure]:
    """
    One chart for one finding, when its numbers can carry one.

    Only the observations' own numbers are used — observed against expected for the
    cells it names. If the finding has no such pair there is no chart, and the report
    says so instead of drawing something decorative.
    """
    statistics = getattr(finding, "statistics", None) or {}
    rows = statistics.get("cells") if isinstance(statistics, dict) else None
    if not isinstance(rows, list) or not rows:
        observed = statistics.get("observed") or statistics.get("claims")
        expected = statistics.get("expected") or statistics.get("expected_claims")
        if not _num(observed) or not _num(expected):
            return None
        labels, values = ["observed ÷ expected"], [float(observed) / float(expected)]
        headline = getattr(finding, "headline", "")
        svg = bar_chart(getattr(finding, "subject", "finding"), headline[:110], labels, values,
                        reference=1.0, footer=f"finding {getattr(finding, 'id', '')}")
        return publish("finding", f"{getattr(finding, 'subject', 'finding')} (finding)", svg,
                       meta={"finding": getattr(finding, "id", "")})
    labels, values = [], []
    for row in rows[:12]:
        if not isinstance(row, dict):
            continue
        observed, expected = _num(row.get("observed")), _num(row.get("expected"))
        if observed is None or expected in (None, 0):
            continue
        labels.append(str(row.get("level") or row.get("label") or len(labels) + 1))
        values.append(float(observed) / float(expected))
    if not labels:
        return None
    svg = bar_chart(getattr(finding, "subject", "finding"), getattr(finding, "headline", "")[:110],
                    labels, values, reference=1.0,
                    footer=f"finding {getattr(finding, 'id', '')}")
    return publish("finding", f"{getattr(finding, 'subject', 'finding')} (finding)", svg,
                   meta={"finding": getattr(finding, "id", "")})


def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def publish_view(store: Dict[str, Any], *, scope: Optional[str] = None,
                 factor: Optional[str] = None) -> List[Figure]:
    """
    Publish the figures a report needs for the current view.

    ``scope`` narrows to the measures being written up; ``factor`` picks which cut gets a
    bar chart. Called by the report builder and by slide 05, so both quote identical ids.
    """
    from pipeline.helpers._measure import FACTOR_NONE

    measures = None if not scope or str(scope).lower() == "all" else [str(scope)]
    figures = ae_by_year_figures(store, measures)
    unsplit = str(factor or "").strip().lower()
    if unsplit and unsplit not in ("none", "all") and str(factor) != FACTOR_NONE:
        figures += ae_by_factor_figures(store, factor=str(factor), measures=measures)
    return figures
