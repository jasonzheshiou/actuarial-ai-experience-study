"""
test_cellshape.py — the within-year cell test, its power, and the artefact it replaced.

The screen used to read back a pooled goodness-of-fit χ² across ~6,200 priced cells and print
"MATERIAL: shape rejected" for every line, including a line generated with nothing planted. The
cause is measured here rather than argued: most cells hold under one expected claim, and an empty
cell against an expected 0.8 contributes 0.8 points whether or not anything is happening. The
replacement conditions on year and is graded against a simulated null, and these tests pin both
what that fixes and — just as important — what it still cannot see.
"""

from __future__ import annotations

import numpy as np
import pytest

from pipeline.insights.stats import _cellshape
from pipeline.insights.stats._cellshape import CellTable, calibrate, conditional_chi2, contributions


def table(claims, expected, years, line="X"):
    claims = np.asarray(claims, dtype=float)
    expected = np.asarray(expected, dtype=float)
    years = np.asarray(years)
    order = np.argsort(years, kind="stable")
    claims, expected, years = claims[order], expected[order], years[order]
    _, group = np.unique(years, return_inverse=True)
    bounds = np.flatnonzero(np.r_[True, group[1:] != group[:-1]])
    return CellTable(line=line, claims=claims, expected=expected, group=group, bounds=bounds,
                     years=tuple(sorted({int(y) for y in years.tolist()})),
                     labels=tuple(f"cell {i}" for i in range(claims.size)), person_years=100.0)


@pytest.fixture(scope="module")
def thin_clean_book():
    """3,000 cells over 5 years, expectation mostly under one claim, nothing planted."""
    rng = np.random.default_rng(7)
    years = np.repeat([2015, 2016, 2017, 2018, 2019], 600)
    expected = rng.uniform(0.05, 1.5, years.size)
    return table(rng.poisson(expected), expected, years)


def test_a_clean_thin_cell_book_is_not_a_shape_finding(thin_clean_book):
    cal = calibrate(thin_clean_book, alpha=0.05)
    assert cal.p_value() > 0.05, "a book with nothing planted must not be a shape claim"
    assert cal.grade(0.05, 0.005) == "info"
    assert thin_clean_book.thin_share > 0.4, "the fixture must actually be thin, or it proves nothing"


def test_the_pooled_statistic_is_the_artefact(thin_clean_book):
    """
    The old read-back, on the same cells: enormous, and meaningless.

    Pooled Pearson χ² sits near the cell count no matter what is happening, so a big number is a
    statement about thinness. Pinned so nobody reintroduces it as a verdict.
    """
    pooled = float((((thin_clean_book.claims - thin_clean_book.expected) ** 2)
                    / thin_clean_book.expected).sum())
    cal = calibrate(thin_clean_book, alpha=0.05)
    assert pooled > 0.8 * thin_clean_book.cells, "the pooled figure tracks cell count, not signal"
    assert cal.observed < cal.watch_floor


def test_a_whole_year_move_is_invisible_once_years_are_conditioned(thin_clean_book):
    """
    The point of conditioning: a line running hot is somebody else's claim.

    Every cell scaled up 15% across the book is a pure level move — 10% extra claims — and the
    within-year statistic should not care, because each year's expectation absorbs its own
    total. Before conditioning this was one of the largest rejections on the book.
    """
    rng = np.random.default_rng(11)
    years = np.repeat([2015, 2016, 2017, 2018, 2019], 600)
    raised = rng.poisson(thin_clean_book.expected * 1.15)
    cal = calibrate(table(raised, thin_clean_book.expected, years), alpha=0.05)
    assert cal.p_value() > 0.2, f"a level move leaked into the shape statistic: p={cal.p_value()}"


def test_a_large_within_year_mix_shift_is_still_detected(thin_clean_book):
    """
    A power check, not a formality: a fifth of the cells running 3× for three years is a real
    mix shift and the test must see it, or the fix would have fixed the false claims by
    switching the detector off.
    """
    rng = np.random.default_rng(13)
    years = np.repeat([2015, 2016, 2017, 2018, 2019], 600)
    claims = thin_clean_book.claims.copy()
    expected = thin_clean_book.expected
    hit = (np.arange(claims.size) % 600 < 120) & np.isin(years, [2017, 2018, 2019])
    claims[hit] = rng.poisson(expected[hit] * 3.0)
    cal = calibrate(table(claims, expected, years), alpha=0.05)
    assert cal.grade(0.05, 0.005) == "material"


def test_a_moderate_mix_shift_is_below_its_reach(thin_clean_book):
    """
    Recorded so nobody refits it: with this many thin cells the null spread is ~170 χ² points,
    and a fifth of the cells running 1.6× for two years adds far less than that. The screen's
    claim is therefore "nothing" on a book that genuinely moved a little, and it says so rather
    than claiming a shape it cannot localise.
    """
    rng = np.random.default_rng(17)
    years = np.repeat([2015, 2016, 2017, 2018, 2019], 600)
    claims = thin_clean_book.claims.copy()
    hit = (np.arange(claims.size) % 600 < 120) & np.isin(years, [2018, 2019])
    claims[hit] = rng.poisson(thin_clean_book.expected[hit] * 1.6)
    cal = calibrate(table(claims, thin_clean_book.expected, years), alpha=0.05)
    assert cal.grade(0.05, 0.005) == "info"


def test_cell_contributions_explain_the_quoted_statistic(thin_clean_book):
    """The card shows a Pareto of cells; it must sum to the number the headline quotes."""
    points = contributions(thin_clean_book)
    assert points.sum() == pytest.approx(conditional_chi2(thin_clean_book.claims, thin_clean_book))


def test_the_conditional_statistic_is_vectorised_over_draws(thin_clean_book):
    """The block path and the single-observation path must be the same statistic."""
    rng = np.random.default_rng(3)
    paths = rng.poisson(thin_clean_book.expected[None, :], size=(4, thin_clean_book.cells))
    block = conditional_chi2(paths, thin_clean_book)
    assert block.shape == (4,)
    assert conditional_chi2(paths[2], thin_clean_book) == pytest.approx(block[2])


@pytest.fixture(scope="module")
def shipped_screen():
    from evaluation._store import build_store, context
    from pipeline.insights.stats._engine import run_all

    store = build_store("data/mixed_signals_d1v1s1r1_20260921_173756")
    return run_all(context(store), only=["hypothesis"])


def test_every_shipped_line_is_context_now(shipped_screen):
    """
    The shipped book, all four lines: the pooled test called every one MATERIAL.

    Death in particular was generated untouched and used to print Cohen's w ≈ 1.09 as a
    rejection — which is now known to be what a clean line looks like at this thinness.
    """
    assert shipped_screen.detector_errors == {}
    for finding in shipped_screen.findings:
        assert finding.severity == "info", finding.headline
        stats = finding.statistics
        assert stats["graded_by"] == "null-calibrated"
        assert stats["p_null_calibrated"] > 0.05
        assert stats["cells_thin_share"] > 0.3
        assert finding.cross_check, "the raw pooled read-back must still reconcile"


def test_the_cell_null_is_registered_with_the_other_nulls(shipped_screen):
    keys = [key for key in shipped_screen.calibration if key.endswith("|cell_shape")]
    assert len(keys) == len(shipped_screen.findings)
    entry = shipped_screen.calibration[keys[0]]
    assert entry["test"] == "cell_shape"
    assert entry["material_floor"] > entry["watch_floor"] > entry["observed"]
