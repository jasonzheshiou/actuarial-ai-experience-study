"""
test_pockets.py — a pocket must be judged against its own line, not against parity.

The corpus measured why: of 66 pocket claims the parity test kept 50 and the line-conditioned test
keeps 33, and the casualties are the loudest fabrications in the old stream — a level reading 1.40×
its own pricing that is 1.06× once its line's shock and the level's own year mix are taken out —
while a planted diagnosis offset at 0.65× still clears everything. These tests build the confound
directly rather than trusting a book to happen to produce it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from pipeline.insights.stats import _pockets

ALPHA = 0.05


class FakeContext:
    """The two frames a pocket needs: its own yearly rows, and its line's yearly experience."""

    def __init__(self, line_path, rows):
        self._line = line_path
        self._rows = pd.DataFrame(rows)

    def line_path(self, line):
        return self._line

    def by_factor_year(self):
        return self._rows


def context_for(*, level_claims, level_expected, level_years=None, line_years=None,
                line_claims=None, line_expected=None, level="Hazardous",
                dimension="Occupation Class", line="CI"):
    level_years = list(level_years if level_years is not None else range(2015, 2025))
    line_years = list(line_years if line_years is not None else level_years)
    expected = list(line_expected if line_expected is not None else [1000.0] * len(line_years))
    claims = list(line_claims if line_claims is not None else expected)
    rows = [{"Benefit": line, "Dimension": dimension, "Level": level, "Year": year,
             "ExpectedClaims": want, "ClaimCount": got}
            for year, got, want in zip(level_years, level_claims, level_expected)]
    return FakeContext(
        (np.asarray(line_years, float), np.asarray(claims, float), np.asarray(expected, float)),
        rows)


SHOCK = (2020, 2021, 2022)


def test_a_level_that_only_rode_its_line_is_not_a_pocket():
    """
    The confound, built by hand. A shock puts the line at 1.5× in 2020-2022, and this level's
    exposure leans into those years, so it came in at 1.28× its own pricing without anything
    being wrong about it: the line moved and the level simply came along.
    """
    years = list(range(2015, 2025))
    ctx = context_for(
        level_expected=[300.0 if y in SHOCK else 100.0 for y in years],
        level_claims=[450.0 if y in SHOCK else 100.0 for y in years],
        line_expected=[1000.0] * len(years),
        line_claims=[1500.0 if y in SHOCK else 1000.0 for y in years],
    )
    pocket = _pockets.condition(ctx, "CI", "Occupation Class", "Hazardous")
    assert pocket.ae_vs_parity() > 1.25, "the parity reading must look like an anomaly here"
    assert abs(pocket.ae_vs_line() - 1.0) < 0.02, \
        f"conditioning did not remove the line's own move: {pocket.ae_vs_line()}"
    cal = _pockets.grade(ctx, "CI", "Occupation Class", "Hazardous", phi=1.0, alpha=ALPHA)
    assert cal.p_value() > ALPHA, f"the confound survived: p={cal.p_value()}"
    assert cal.grade(ALPHA, ALPHA / 10) == "info"


def test_a_level_that_moved_apart_from_its_line_is_still_a_pocket():
    """Power, not form: strip the line's movement out and a genuine pocket must remain."""
    years = list(range(2015, 2025))
    ctx = context_for(
        level_expected=[100.0] * len(years), level_claims=[140.0] * len(years),
        line_expected=[1000.0] * len(years),
        line_claims=[1500.0 if y in SHOCK else 1000.0 for y in years],
    )
    pocket = _pockets.condition(ctx, "CI", "Occupation Class", "Hazardous")
    assert pocket.ae_vs_line() > 1.15
    cal = _pockets.grade(ctx, "CI", "Occupation Class", "Hazardous", phi=1.0, alpha=ALPHA)
    assert cal.observed > cal.material_floor
    assert cal.grade(ALPHA, ALPHA / 10) == "material"


def test_the_pocket_null_reproduces_the_table_on_clean_poisson_data():
    """
    The check step 4 uses, applied here: on counts that really are Poisson around the expectation,
    a simulated floor must land on the χ²₁ quantile it is meant to replace. If it does not, the
    drawing is wrong, not the theory.
    """
    rng = np.random.default_rng(21)
    floors = []
    for _ in range(6):
        claims = [float(x) for x in rng.poisson(200.0, 10)]
        ctx = context_for(level_claims=claims, level_expected=[200.0] * 10)
        floors.append(_pockets.grade(ctx, "CI", "Occupation Class", "Hazardous",
                                     phi=1.0, alpha=ALPHA).watch_floor)
    assert 2.8 < float(np.mean(floors)) < 5.0, f"χ²₁[0.95] is 3.84; drew {floors}"


def test_a_level_mostly_outside_the_line_s_window_is_refused_not_guessed():
    """Grading a claim about a whole level on a minority of its exposure would be invention."""
    years = list(range(2015, 2025))
    ctx = context_for(
        level_expected=[10.0 if y < 2020 else 100.0 for y in years],
        level_claims=[10.0 if y < 2020 else 100.0 for y in years],
        line_years=years[:5], line_expected=[1000.0] * 5, line_claims=[1000.0] * 5,
    )
    pocket = _pockets.condition(ctx, "CI", "Occupation Class", "Hazardous")
    assert pocket.coverage < 0.5, pocket.coverage
    assert _pockets.grade(ctx, "CI", "Occupation Class", "Hazardous", phi=1.0,
                          alpha=ALPHA) is None


def test_a_level_with_no_year_rows_gets_no_conditioned_test():
    ctx = context_for(level_claims=[100.0] * 10, level_expected=[100.0] * 10)
    assert _pockets.condition(ctx, "CI", "Occupation Class", "Not A Level") is None
    assert _pockets.grade(ctx, "CI", "Occupation Class", "Not A Level", phi=1.0, alpha=ALPHA) is None


def test_conditioning_keeps_every_year_the_level_is_written_in():
    ctx = context_for(level_claims=[110.0] * 10, level_expected=[100.0] * 10)
    pocket = _pockets.condition(ctx, "CI", "Occupation Class", "Hazardous")
    assert len(pocket.years) == 10 and pocket.coverage == pytest.approx(1.0)
    assert pocket.expected_total == pytest.approx(1000.0)
    assert pocket.parity_total == pytest.approx(1000.0)


def test_dropping_a_year_drops_it_from_both_sides():
    """The conditioned test may not count claims in years it cannot price."""
    years = list(range(2015, 2025))
    ctx = context_for(
        level_expected=[100.0] * len(years), level_claims=[100.0] * len(years),
        line_years=years[:6], line_expected=[1000.0] * 6, line_claims=[1200.0] * 6,
    )
    pocket = _pockets.condition(ctx, "CI", "Occupation Class", "Hazardous")
    assert len(pocket.years) == 6
    assert pocket.claims == pytest.approx(600.0)
    assert pocket.expected_total == pytest.approx(720.0), "priced at the line's own 1.2×"


@pytest.fixture(scope="module")
def shipped_screen():
    from evaluation._store import build_store, context
    from pipeline.insights.stats._engine import run_all

    store = build_store("data/mixed_signals_d1v1s1r1_20260921_173756")
    return run_all(context(store))


def test_the_planted_pocket_survives_and_says_what_it_was_measured_against(shipped_screen):
    """
    Mental Health is planted at ×0.70 in the recovery line and must still be MATERIAL after
    conditioning — the reason this change is a fix rather than a silencer.
    """
    finding = next(f for f in shipped_screen.findings
                   if f.detector == "factor_outlier" and "Mental Health" in f.subject)
    assert finding.severity == "material"
    stats = finding.statistics
    assert stats["graded_by"] == "null-calibrated, conditioned on its own line"
    assert stats["ae_vs_line"] < 0.9 and stats["p_null_calibrated"] < 0.005
    assert stats["null_watch_floor"] and stats["null_material_floor"] > stats["null_watch_floor"]
    assert stats["p_vs_parity"] < 1e-6, "parity context is published beside it, not hidden"


def test_no_pocket_claim_prints_a_p_of_exactly_zero(shipped_screen):
    """Rounding a 1-in-10³⁷ rejection to 0.0 hands the model a figure no test supports."""
    for finding in shipped_screen.findings:
        if finding.detector not in ("factor_outlier", "hypothesis"):
            continue
        for key in ("p_vs_parity", "p_vs_rest_of_book", "p_value"):
            if finding.statistics.get(key) is not None:
                assert finding.statistics[key] != 0.0, f"{finding.id} printed p=0.0"


def test_the_untouched_line_makes_no_pocket_claims(shipped_screen):
    """Death was generated with nothing planted and used to yield two pocket claims."""
    claims = [f for f in shipped_screen.findings
              if f.detector == "factor_outlier" and f.measure == "Death"
              and f.severity in ("material", "watch")]
    assert not claims, [f.headline[:80] for f in claims]


def test_screening_twenty_eight_levels_is_charged_to_the_pocket(shipped_screen):
    """
    Multiplicity, honestly counted: a pocket is found by interrogating every level of the line, so
    the family a watch must clear is the 28 levels screened, not the handful of line-level tests.

    On this book that is what silences Death — a clean line whose marginal pockets read p≈0.02,
    which is precisely what screening 28 levels reaches by chance.
    """
    withheld = [v for v in shipped_screen.materiality["withheld"]
                if v["detector"] == "factor_outlier"]
    assert withheld, "Death's marginal pockets should be withheld by the multiplicity gate"
    stream = [g for v in withheld for g in v["gates"] if g["gate"] == "stream"]
    assert stream, [v["line"] for v in withheld]
    for gate, verdict in [(g, v) for v in withheld for g in v["gates"] if g["gate"] == "stream"]:
        assert "levels" in gate["bar"], gate["bar"]
        assert verdict["family_tests"] >= 20, verdict
    assert any(v["line"] == "Death" for v in withheld), "the untouched line must be the one silenced"
