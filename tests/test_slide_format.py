"""
test_slide_format.py — the card formatter is the last place a statistic can die silently.

Every row of every finding on the screen is produced by ``format_statistics``, driven by a label
table. When an entry in that table is in the wrong shape the whole slide raises, not one row — and
that had already happened twice without anyone noticing, because step 5 added three-element entries
and step 6 bare labels, and nothing in the test suite ever formatted a real report. A display
contract needs a test that runs the display contract.
"""

from __future__ import annotations

import pytest

from pipeline.slides.slide_05_statistical_screen._format import _LABELS, format_statistics


@pytest.fixture(scope="module")
def shipped_screen():
    from evaluation._store import build_store, context
    from pipeline.insights.stats._engine import run_all

    return run_all(context(build_store("data/mixed_signals_d1v1s1r1_20260921_173756")))


def test_every_label_entry_is_a_label_or_a_short_pair():
    for key, entry in _LABELS.items():
        assert isinstance(entry, (str, tuple)), f"{key}: {type(entry)}"
        if isinstance(entry, tuple):
            assert 2 <= len(entry) <= 3, f"{key}: {entry}"
            assert all(isinstance(part, str) for part in entry), f"{key}: {entry}"


def test_every_finding_on_the_shipped_book_formats(shipped_screen):
    """The regression: with a 3-part label this raised on 24 of 27 cards."""
    assert shipped_screen.findings
    for finding in shipped_screen.findings:
        rows = format_statistics(finding)
        assert rows, f"{finding.id} rendered nothing"
        for label, value, hint in rows:
            assert isinstance(label, str) and label, f"{finding.id}:{label!r}"
            assert isinstance(value, str), f"{finding.id}:{label}"
            assert isinstance(hint, str), f"{finding.id}:{label}"


def test_a_folded_aspect_still_formats(shipped_screen):
    """Step 6's folded cards carry string-valued statistics; they must not break the table."""
    folded = [f for f in shipped_screen.findings if "folded_into" in (f.statistics or {})]
    assert folded, "expected folded aspect findings on this book"
    for finding in folded:
        labels = [label for label, _value, _hint in format_statistics(finding)]
        assert any("evidence" in label.lower() or "folded" in label.lower() for label in labels), labels


def test_the_pocket_card_shows_the_line_it_was_conditioned_on(shipped_screen):
    """The new basis has to be readable on the card, not only in the method text."""
    finding = next(f for f in shipped_screen.findings
                   if f.detector == "factor_outlier" and "Mental Health" in f.subject)
    rendered = {label: value for label, value, _hint in format_statistics(finding)}
    assert "A/E vs its own line" in rendered
    assert "Expected if it moved with its line" in rendered
    assert rendered["A/E vs its own line"].startswith("0.")
    assert any("p" in label.lower() for label in rendered)


# ───────────────────────── the one-line summary on each finding card

from pipeline.slides.slide_05_statistical_screen._render_findings import (  # noqa: E402
    _INSIGHT, _line_and_cut, _period, _plain, _summary,
)
from pipeline.insights.stats._schema import StatFinding  # noqa: E402

_WINDOW = {"study_start": "2015-01-01", "study_end": "2024-12-31"}


def _finding(**over):
    base = dict(id="level|IP", detector="level", subject="IP", measure="IP",
                severity="material", headline="IP ran at 1.149x expected.")
    base.update(over)
    return StatFinding(**base)


def test_the_summary_names_the_line_the_cut_the_insight_and_the_years():
    line = _summary(_finding(), _WINDOW)
    assert "**IP**" in line
    assert "Overall" in line
    assert "Level against assumption" in line
    assert "2015 → 2024" in line


def test_a_factor_finding_shows_the_cut_it_was_cut_by():
    measure, cut = _line_and_cut(_finding(subject="TPD · Occupation Class = 5", measure="TPD"))
    assert (measure, cut) == ("TPD", "Occupation Class = 5")


def test_a_changepoint_reports_where_the_break_is():
    assert _period(_finding(statistics={"break_year": 2021}), _WINDOW) == "break at 2021"


def test_a_period_is_years_and_never_a_quantity():
    """
    A recovery finding stores 13,980 disabled claim-years under a window-shaped name.
    Printing that as a period reads as a broken year, so a bare number is refused and the
    study window is used instead.
    """
    assert _period(_finding(statistics={"terminations_window": 13980.0}), _WINDOW) == "2015 → 2024"
    assert _period(_finding(statistics={"expected_window": "2016-2020"}), _WINDOW) == "2016-2020"


def test_every_detector_has_a_plain_name():
    """A detector that arrives without an entry would print its id where a person expects words."""
    from pipeline.insights.stats._engine import detectors

    missing = [getattr(m, "DETECTOR_ID", "?") for m in detectors()
               if getattr(m, "DETECTOR_ID", "") not in _INSIGHT]
    assert not missing, f"no plain insight name for: {missing}"


def test_a_run_that_found_nothing_is_marked_clean(shipped_screen):
    """
    A test that came back inside noise is a clean run, not a finding about the line.
    The screen groups those separately, so the detector has to say which is which —
    reading headlines for the word "no" would be guessing.
    """
    clean = [f for f in shipped_screen.findings if not f.found]
    assert clean, "nothing on the shipped book came back clean — the flag is untested"
    allowed = {"trend", "shape", "changepoint", "hypothesis"}
    stray = {f.detector for f in clean} - allowed
    assert not stray, f"unexpected clean results from {stray}"


def test_a_headline_that_says_nothing_was_found_is_marked_so(shipped_screen):
    for finding in shipped_screen.findings:
        says_no = ("no break stands out" in finding.headline
                   or "no shape beats its own noise" in finding.headline)
        if says_no:
            assert not finding.found, f"{finding.id} says nothing was found but claims to have"


def test_the_plain_line_says_it_the_way_a_person_would():
    line = _plain(_finding(measure="TPD", subject="TPD", detector="trend",
                           statistics={"slope_per_year": 0.065}), _WINDOW)
    assert line == "**TPD** overall drift up 2015 to 2024"


def test_a_break_states_its_year_once():
    line = _plain(_finding(measure="TPD", subject="TPD", detector="changepoint",
                           statistics={"break_year": 2021, "ae_before": 0.9, "ae_after": 1.1}),
                  _WINDOW)
    assert line == "**TPD** overall break up at 2021"
    assert "2021" in line and line.count("2021") == 1


def test_direction_comes_from_the_number_not_the_writer():
    up = _plain(_finding(detector="level", statistics={"ae": 1.15}), _WINDOW)
    down = _plain(_finding(detector="level", statistics={"ae": 0.85}), _WINDOW)
    assert "level above assumption" in up and "level below assumption" in down


def test_a_factor_cut_names_the_level_it_found():
    line = _plain(_finding(subject="TPD · Gender = Female", measure="TPD", detector="trend",
                           statistics={"slope_per_year": -0.02}), _WINDOW)
    assert line == "**TPD** Gender = Female drift down 2015 to 2024"
