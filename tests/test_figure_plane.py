"""
The figure plane: charts published as files with ids, so a document can cite them.

These are drawn by hand rather than exported from plotly, which puts the correctness on us.
What is worth pinning: the drawings are well-formed and free of holes (a ``NaN`` coordinate
would silently drop a year), the ids follow the content (a different chart cannot keep the
old name), the empty cases say so instead of drawing something decorative, and the numbers
in a chart are the ones the frames hold — a chart is a picture of a table, not a second
opinion about it.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

from pipeline.insights import _figures, _records


@pytest.fixture()
def figure_home(tmp_path, monkeypatch):
    """Figures are published beside the record, so the record is redirected first."""
    config = _records.RecordsConfig(enabled=True, path=tmp_path / "history.sqlite3")
    monkeypatch.setattr(_records, "load_records_config", lambda overrides=None: config)
    monkeypatch.setattr(_records, "database_path", lambda cfg=None: config.path)
    return tmp_path / "figures"


class _Finding:
    def __init__(self, subject="IP", headline="IP ran above the pricing.", **statistics):
        self.id = "level|IP"
        self.subject = subject
        self.headline = headline
        self.statistics = statistics


def _years() -> pd.DataFrame:
    return pd.DataFrame([
        {"Benefit": "IP", "Year": 2019, "ClaimCount": 120, "ExpectedClaims": 100.0, "AERatio": 1.20},
        {"Benefit": "IP", "Year": 2020, "ClaimCount": 90, "ExpectedClaims": 100.0, "AERatio": 0.90},
        {"Benefit": "IP", "Year": 2021, "ClaimCount": 105, "ExpectedClaims": 100.0, "AERatio": 1.05},
        {"Benefit": "TPD", "Year": 2019, "ClaimCount": 30, "ExpectedClaims": 25.0, "AERatio": 1.20},
    ])


def _cut() -> pd.DataFrame:
    return pd.DataFrame([
        {"Benefit": "IP", "Dimension": "Smoker Status", "Level": "Smoker",
         "ClaimCount": 70, "ExpectedClaims": 50.0, "AERatio": 1.40},
        {"Benefit": "IP", "Dimension": "Smoker Status", "Level": "Non-smoker",
         "ClaimCount": 50, "ExpectedClaims": 60.0, "AERatio": 0.83},
    ])


# --------------------------------------------------------------------- the drawing primitives

def test_line_charts_are_well_formed_and_carry_every_year():
    svg = _figures.line_chart("A/E by year — IP", "3 years", ["2019", "2020", "2021"],
                              [("Actual / expected", [1.20, 0.90, 1.05])])
    assert svg and "<svg" in svg
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert svg.count("<polyline") == 1
    assert svg.count("<circle") == 3
    assert "NaN" not in svg and "nan" not in svg.replace("finance", "")
    for year in ("2019", "2020", "2021"):
        assert year in svg


def test_a_missing_year_is_a_gap_not_a_straight_line():
    """
    Joining across a year with no expected claims would invent a flat year.

    Two points on either side of the gap must be drawn as two separate polylines, which is
    the only honest way to show "nothing was priced here".
    """
    svg = _figures.line_chart("gap", "", ["2019", "2020", "2021"],
                              [("A/E", [1.2, None, 1.05])])
    assert svg.count("<polyline") == 0
    assert svg.count("<circle") == 2


def test_a_chart_with_nothing_to_plot_returns_nothing():
    assert _figures.line_chart("empty", "", [], [("A/E", [])]) is None
    assert _figures.line_chart("all missing", "", ["2019"], [("A/E", [None])]) is None
    assert _figures.bar_chart("empty", "", [], []) is None


def test_bar_charts_mark_the_flagged_level_without_renaming_the_others():
    svg = _figures.bar_chart("A/E by level", "", ["Smoker", "Non-smoker"], [1.4, 0.83],
                             highlight=0, reference=1.0)
    assert svg.count("<rect") >= 3  # two bars plus the reference or background
    assert "#a33b3b" in svg           # the highlight colour
    assert "Smoker" in svg and "Non-smoker" in svg


def test_text_in_a_chart_is_escaped():
    svg = _figures.bar_chart('A/E <"IP" & TPD>', "expectations < claims", ["A&B", "C<D"], [1.1, 0.9])
    assert "<&" not in svg and "&amp;" in svg and "&lt;" in svg
    ET.fromstring(svg)


# --------------------------------------------------------------------- publishing

def test_a_published_figure_is_a_file_with_a_content_id(figure_home):
    svg = _figures.line_chart("t", "", ["2019"], [("A/E", [1.2])])
    figure = _figures.publish("ae-by-year", "A/E by year", svg, {"benefit": "IP"})
    assert figure is not None
    assert figure.path.exists() and figure.path.parent == figure_home
    assert figure.id.startswith("ae-by-year:")
    assert figure.relative.startswith("figures/") and figure.relative.endswith(".svg")
    assert figure.markdown().startswith("![A/E by year](figures/")


def test_the_same_chart_republished_is_the_same_figure(figure_home):
    svg = _figures.line_chart("t", "", ["2019"], [("A/E", [1.2])])
    first = _figures.publish("ae-by-year", "A/E by year", svg)
    again = _figures.publish("ae-by-year", "A/E by year", svg)
    changed = _figures.publish("ae-by-year", "A/E by year",
                               _figures.line_chart("t", "", ["2019"], [("A/E", [1.9])]))
    assert first.id == again.id and first.path == again.path
    assert changed.id != first.id


def test_junk_is_never_published_as_a_figure(figure_home):
    assert _figures.publish("ae-by-year", "nothing", "") is None
    assert _figures.publish("ae-by-year", "prose", "not a chart at all") is None
    assert not figure_home.exists() or list(figure_home.glob("*.svg")) == []


# --------------------------------------------------------------------- figures from frames

def test_one_path_chart_per_experience_line(figure_home):
    store = {"ae_by_year": _years(), "ae_by_factor": _cut()}
    figures = _figures.publish_view(store)
    titles = sorted(f.title for f in figures)
    assert titles == ["A/E by year — IP", "A/E by year — TPD"]
    assert all(f.path.exists() for f in figures)
    assert "1.2" in figures[0].path.read_text()


def test_the_factor_cut_is_only_drawn_when_a_factor_is_selected(figure_home):
    store = {"ae_by_year": _years(), "ae_by_factor": _cut()}
    # Two experience lines, so two path charts and no bar chart at all.
    assert [f.kind for f in _figures.publish_view(store, factor="No factor")] \
        == ["ae-by-year", "ae-by-year"]
    with_factor = _figures.publish_view(store, factor="Smoker Status")
    assert [f.kind for f in with_factor] == ["ae-by-year", "ae-by-year", "ae-by-factor"]
    assert "Smoker" in with_factor[-1].path.read_text()


def test_a_scope_narrows_the_charts_without_inventing_one(figure_home):
    store = {"ae_by_year": _years(), "ae_by_factor": pd.DataFrame()}
    assert [f.title for f in _figures.publish_view(store, scope="TPD")] == ["A/E by year — TPD"]
    # A line this bundle does not contain gets no chart, not somebody else's chart.
    assert _figures.publish_view(store, scope="NoSuchLine") == []


def test_no_frames_means_no_figures(figure_home):
    assert _figures.publish_view({}) == []
    assert _figures.publish_view({"ae_by_year": pd.DataFrame()}) == []


def test_a_finding_is_only_drawn_when_it_has_two_numbers(figure_home):
    assert _figures.finding_figure(_Finding()) is None
    assert _figures.finding_figure(_Finding(claims=120)) is None

    figure = _figures.finding_figure(_Finding(observed=120, expected=100))
    assert figure is not None and figure.kind == "finding"
    assert "1.2" in figure.path.read_text()


def test_a_finding_with_cells_is_drawn_as_a_bar_for_each_cell(figure_home):
    figure = _figures.finding_figure(_Finding(cells=[
        {"level": "Class 5", "observed": 60, "expected": 40},
        {"level": "Class 2", "observed": 30, "expected": 45},
    ]))
    assert figure is not None
    text = figure.path.read_text()
    assert "Class 5" in text and "Class 2" in text


def test_published_figures_can_be_listed(figure_home):
    _figures.publish("ae-by-year", "A/E by year — IP",
                     _figures.line_chart("t", "", ["2019"], [("A/E", [1.2])]))
    listed = _figures.list_published()
    assert listed and listed[0]["relative"].startswith("figures/")


def test_scale_maps_a_value_across_the_plot_height():
    # The exporter's one line of real maths, and it had been collapsing every
    # series onto the axis: the mapping must actually scale.
    assert _figures._scale(0.0, 1.0, 0.0, 100.0) == 0.0
    assert _figures._scale(0.0, 1.0, 1.0, 100.0) == 100.0
    assert _figures._scale(2.0, 4.0, 3.0, 100.0) == 50.0
    assert _figures._scale(1.0, 1.0, 1.0, 100.0) == 0.0     # degenerate axis


def test_line_chart_points_actually_move(figure_home):
    svg = _figures.line_chart("t", "s", ["2020", "2021", "2022"],
                              [("A/E", [1.02, 1.42, 0.94])], reference=None)
    cys = [float(v) for v in re.findall(r'<circle[^>]*cy="([\d.]+)"', svg)]
    assert len(cys) == 3
    assert max(cys) - min(cys) > 60, "series collapsed onto one line — the axis scale is wrong"
    # higher A/E must sit higher on the page (smaller y)
    assert cys[1] < cys[0] and cys[2] > cys[0]


def test_y_axis_ticks_are_spaced_not_stacked(figure_home):
    svg = _figures.line_chart("t", "s", ["2020", "2021"], [("A/E", [1.0, 1.1])])
    axis_ys = [float(v) for v in re.findall(r'<text x="\d+" y="([\d.]+)" text-anchor="end"', svg)]
    assert len(axis_ys) >= 4
    assert max(axis_ys) - min(axis_ys) > 100, "ticks stacked — the axis scale is wrong"
