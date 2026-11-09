"""
Tests for the null-calibrated floors, and for the break statistic they exposed.

Two kinds of test live here. The first kind checks the calibration against theory it must
reproduce: on thick, well-behaved data the floors have to land on the χ² quantiles, because
if they do not, the simulation is wrong and not the textbook. The second kind checks the
places theory was wrong — a break that was searched for, a line that is volatile, a line that
sits off assumption without ever moving — which is the entire reason for measuring instead of
assuming.

The break tests are here rather than beside the changepoint detector because the calibration
is what caught them: the changepoint statistic was identical to the level statistic for every
line on the screen, which is impossible for a test about breaks and only became obvious once
something simulated a line with no break in it.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest
from scipy import stats as sps

from pipeline.insights.stats import _calibration as C
from pipeline.insights.stats._dispersion import estimate
from pipeline.insights.stats._schema import INFO, MATERIAL, WATCH
from pipeline.insights.stats._stats import best_single_changepoint
from pipeline.insights.stats.d20_changepoint import _split_profile, _winner

YEARS = list(range(2015, 2025))
#: Cheap enough to run dozens of times, enough for the 5% floor to be stable. The material
#: floor is noisier here than in a real run, which is exactly why grading counts draws rather
#: than trusting a two-point tail.
DRAWS = 800

CHI_WATCH = float(sps.chi2.isf(0.05, 1))        # 3.84
CHI_MATERIAL = float(sps.chi2.isf(0.005, 1))    # 7.88


def _flat(volume: float, seed: int = 0, sigma: float = 0.0) -> list:
    rng = np.random.default_rng(seed)
    effect = np.exp(rng.normal(0.0, sigma, len(YEARS))) if sigma else np.ones(len(YEARS))
    return [float(v) for v in rng.poisson(volume * effect, size=len(YEARS))]


def _cal(test: str, observed, expected=None, phi: float = 1.0, draws: int = DRAWS,
         alpha: float = 0.05) -> C.NullCalibration:
    expected = expected or [float(sum(observed) / len(observed))] * len(observed)
    spec = C.TESTS[test]
    return C.calibrate(
        "X", test, spec["statistic"], years=YEARS, observed=observed, expected=expected,
        phi=phi, statistic_of=lambda counts: spec["of"](YEARS, counts, expected, phi),
        level=spec["level"], alpha=alpha, draws=draws,
    )


# ---------------------------------------------------------------------------
# The floors must reproduce the theory where the theory applies
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("test", ["level", "period_shift"])
def test_thick_clean_data_lands_on_the_chi_squared(test: str) -> None:
    """
    Where Poisson holds, the simulation must agree with the textbook.

    Not a nicety: if these floors drift from the χ² quantiles on a thick clean line, the
    generator is broken, and every "the null says otherwise" verdict elsewhere on the screen
    would be an artefact of the generator rather than a fact about the data.
    """
    observed = _flat(20_000.0, seed=11)
    cal = _cal(test, observed, expected=[20_000.0] * len(YEARS), phi=1.0, draws=3000)
    assert cal.calibrated
    assert cal.watch_floor == pytest.approx(CHI_WATCH, rel=0.20)
    assert cal.material_floor == pytest.approx(CHI_MATERIAL, rel=0.30)
    # The statistic itself must be null-centred: a χ²₁ has mean 1, and a divided deviance
    # that averaged anything else would mean the divisor is wrong.
    assert float(np.mean(cal._values)) == pytest.approx(1.0, abs=0.15)


def test_a_searched_break_has_to_clear_more_than_a_single_split_would() -> None:
    """
    The multiplicity of searching, measured rather than hand-waved.

    The best of several splits is routinely larger than a χ²₁ draw, so a break found by search
    has to clear what search achieves on nothing. If the floor ever came out *below* the χ²
    threshold, the search would be cheaper to forgive than a split fixed in advance, which
    would be nonsense.
    """
    floors = []
    for seed in range(4):
        observed = _flat(4_000.0, seed=seed)
        floors.append(_cal("changepoint", observed, expected=[4_000.0] * len(YEARS),
                           phi=1.0).watch_floor)
    assert min(floors) > CHI_WATCH, floors


def test_the_material_floor_and_the_material_grade_are_one_number() -> None:
    """
    The published floor cannot be a second, differently-estimated threshold.

    Reading a card that says "material above 9.6" and then grading a statistic of 9.4 as
    material because its p came out 0.0049 would be the kind of inconsistency that survives
    review forever. Both come off the same count of draws.
    """
    cal = _cal("changepoint", _flat(4_000.0, seed=5), expected=[4_000.0] * len(YEARS))
    alpha, strong = 0.05, 0.005
    for statistic in (0.2, 1.0, cal.watch_floor * 0.9, cal.watch_floor, cal.watch_floor * 1.5,
                      cal.material_floor, cal.material_floor + 5.0, cal.maximum + 1.0):
        p = cal.p_value(statistic)
        graded = cal.grade(alpha, strong, statistic)
        assert (p <= strong) == (statistic > cal.material_floor), statistic
        assert (graded == MATERIAL) == (p <= strong), statistic
        assert (graded == WATCH) == (strong < p < alpha), statistic


def test_the_draws_are_reproducible_and_bounded_below() -> None:
    """Same inputs, same floors — and a p that cannot be smaller than the draws can support."""
    observed = _flat(3_000.0, seed=7)
    first = _cal("level", observed, expected=[3_000.0] * len(YEARS), draws=400)
    second = _cal("level", observed, expected=[3_000.0] * len(YEARS), draws=400)
    assert first.watch_floor == second.watch_floor
    assert first.material_floor == second.material_floor
    # A statistic beyond every draw is not zero: the honest floor is one in (draws+1).
    assert first.p_value(first.maximum + 100.0) == pytest.approx(1.0 / 401.0)


def test_a_short_history_is_refused_rather_than_guessed() -> None:
    """
    Five years of data cannot describe a decade of noise.

    Calibrating on that would publish the sample as its own null: every statistic on the line
    would beat it by construction, and the floors would look impressively strict while
    meaning nothing.
    """
    spec = C.TESTS["level"]
    short = C.calibrate(
        "X", "level", spec["statistic"], years=[2020, 2021, 2022, 2023, 2024],
        observed=[100, 120, 90, 110, 105], expected=[105.0] * 5,
        statistic_of=lambda counts: spec["of"]([1, 2, 3, 4, 5], counts, [105.0] * 5, 1.0))
    assert not short.calibrated
    assert short.p_value() is None
    assert short.grade(0.05, 0.005) is None
    assert "5 usable years" in short.note


def test_a_volatile_line_costs_more_than_a_counting_error_allows() -> None:
    """
    The specific leak the φ correction was already part-plugging, now measured directly.

    On a line whose years scatter, the halves of the window drift apart on their own. The
    χ²₁ threshold does not know that, so the floor has to sit above it — otherwise this whole
    step of the work bought nothing.
    """
    observed = _flat(1_000.0, seed=3, sigma=0.20)
    expected = [1_000.0] * len(YEARS)
    phi = estimate("X", YEARS, observed, expected).phi
    cal = _cal("period_shift", observed, expected=expected, phi=phi)
    assert cal.calibrated and cal.sigma_year > 0.05
    assert cal.watch_floor > CHI_WATCH
    assert cal.material_floor > cal.watch_floor


def test_the_trend_floor_is_the_rank_test_s_own_scale() -> None:
    """
    Mann–Kendall is invariant to the size of the noise, so its floor must be too.

    Adding scatter to a shapeless decade reorders nothing in expectation, so the floor should
    barely move — while still sitting near, but not slavishly at, the 1.96 the normal
    approximation claims, since ten points give the rank statistic a lumpy null.
    """
    clean = _cal("trend", _flat(1_000.0, seed=4), expected=[1_000.0] * len(YEARS))
    volatile = _cal("trend", _flat(1_000.0, seed=4, sigma=0.25), expected=[1_000.0] * len(YEARS),
                    phi=6.0)
    assert abs(clean.watch_floor - volatile.watch_floor) < 0.45
    assert 1.2 < clean.watch_floor < 2.6


def test_nothing_grads_material_on_a_clean_line() -> None:
    """
    The whole point, checked against the frequency it should have.

    Forty clean lines through the two tests most prone to over-claiming: at α/10 the expected
    number of MATERIAL verdicts is well under one, and if the calibration were pretending to
    be stricter than it is, this is where it would show.
    """
    material = 0
    for seed in range(20):
        observed = _flat(2_000.0, seed=100 + seed)
        expected = [2_000.0] * len(YEARS)
        for test in ("level", "changepoint"):
            cal = _cal(test, observed, expected=expected, alpha=0.05)
            graded = cal.grade(0.05, 0.005)
            material += 1 if graded == MATERIAL else 0
    assert material <= 2, material


def test_the_null_redraws_its_noise_for_every_decade() -> None:
    """
    One path resampled around is not a null.

    If the year effect were drawn once, a smooth draw would make the null look almost
    perfectly flat and every real movement would sail past the floor; the floors would then
    be a lottery ticket on one draw.
    """
    expected = [500.0] * len(YEARS)
    spread = [
        float(np.std([C.level_statistic(path, expected, 1.0)
                      for path in C.null_paths(expected, level=1.0, sigma_sq=0.05,
                                               draws=200, seed=seed)]))
        for seed in range(4)
    ]
    assert min(spread) > 0.1, spread


def test_levels_free_and_held_are_different_questions() -> None:
    """
    The level test's null sits at parity because parity is what it tests.

    A line genuinely 30% high would produce a level statistic that its own break null — where
    the level is free — waves through instantly; the two nulls differ on purpose and a test
    graded against the wrong one is graded against a different hypothesis.
    """
    observed = [1_300.0, 1_290.0, 1_310.0, 1_320.0, 1_280.0, 1_305.0, 1_315.0, 1_295.0,
                1_300.0, 1_295.0]
    expected = [1_000.0] * len(YEARS)
    held = C.calibrate("X", "level", "x", years=YEARS, observed=observed, expected=expected,
                       statistic_of=lambda counts: C.level_statistic(counts, expected, 1.0),
                       level=C.NUL_LIKE_LEVEL, draws=300)
    # Parity is what this test asks about, so a real 40-point offset is a signal under it —
    # the whole reason its null is not allowed to be the line's own level.
    assert held.p_value(held.observed) < 0.05
    free = C.calibrate("X", "changepoint", "x", years=YEARS, observed=observed,
                       expected=expected,
                       statistic_of=lambda counts: C.changepoint_statistic(YEARS, counts,
                                                                           expected, 1.0),
                       level=C.NUL_LIKE_FIT, draws=300)
    assert free.observed < CHI_WATCH, "an offset with no break must not look like a break"


# ---------------------------------------------------------------------------
# The break statistic the floors exposed
# ---------------------------------------------------------------------------

def test_a_uniform_level_offset_is_not_a_break() -> None:
    """
    The bug, kept dead.

    A line that runs a third over its assumption and never moves produced a deviance
    "improvement" of 285 for a break, and the detector dutifully reported one — at the first
    candidate year, because every split scored identically when the deviance was taken around
    the segment totals, which are exact by construction.
    """
    observed = [1_330.0, 1_290.0, 1_350.0, 1_310.0, 1_340.0, 1_300.0, 1_360.0, 1_320.0,
                1_330.0, 1_310.0]
    best = best_single_changepoint(YEARS, observed, [1_000.0] * len(YEARS))
    assert best is not None
    assert best["deviance_improvement"] < CHI_WATCH
    assert best["p_value"] > 0.05


def test_the_break_search_names_the_year_that_moved() -> None:
    """
    And the fix still finds a real one, with the runner-up clearly behind.

    Both halves matter: a statistic that never fires is as useless as one that always does,
    and the whole value of a break date is that it is the right date.
    """
    observed = [1_000.0, 1_010.0, 990.0, 1_005.0, 995.0, 1_500.0, 1_480.0, 1_520.0, 1_495.0,
                1_510.0]
    best = best_single_changepoint(YEARS, observed, [1_000.0] * len(YEARS))
    assert best["break_year"] == 2020
    assert best["deviance_improvement"] > 100.0
    profile = _split_profile(YEARS, observed, [1_000.0] * len(YEARS))
    winner = _winner(profile)
    # The detector compares its own scan against the shared test and refuses a verdict when
    # they differ, so they have to agree to the last decimal, not approximately.
    assert winner["break_year"] == best["break_year"]
    assert abs(winner["deviance_improvement"] - best["deviance_improvement"]) < 1e-9
    rivals = [row["deviance_improvement"] for row in profile if row is not winner]
    assert max(rivals) < best["deviance_improvement"]


def test_the_two_break_implementations_agree_on_a_real_line() -> None:
    """Same check on noisy data, where the tie-break and the float order could differ."""
    observed = _flat(1_000.0, seed=9, sigma=0.08)
    observed[6:] = [v * 1.3 for v in observed[6:]]
    expected = [1_000.0] * len(YEARS)
    best = best_single_changepoint(YEARS, observed, expected, phi=1.4)
    winner = _winner(_split_profile(YEARS, observed, expected, phi=1.4))
    assert best["break_year"] == winner["break_year"]
    assert abs(best["deviance_improvement"] - winner["deviance_improvement"]) < 1e-9


# ---------------------------------------------------------------------------
# Wiring: what the screen publishes
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def shipped_screen():
    from evaluation._store import build_store, context
    from pipeline.insights.stats._engine import run_all

    store = build_store("data/mixed_signals_d1v1s1r1_20260921_173756")
    return run_all(context(store), only=["level", "changepoint", "period_shift", "trend"])


def test_every_shipped_finding_says_what_it_was_graded_by(shipped_screen) -> None:
    report = shipped_screen
    assert not report.detector_errors
    findings = [f for f in report.findings if f.detector != "recovery"]
    assert findings, "expected the four graded detectors to speak about the shipped book"
    for finding in findings:
        assert finding.statistics["graded_by"] == "null-calibrated", finding.id
        assert finding.statistics["null_draws"] >= 1000
        assert finding.statistics["null_watch_floor"] > 0.0
        assert 0.0 < finding.statistics["p_null_calibrated"] <= 1.0
    assert "nulls" in report.calibration_note
    assert "strictest material floor" in report.calibration_note
    assert len(report.calibration) >= 4 * 4


def test_the_shipped_break_claims_are_the_ones_the_data_supports(shipped_screen) -> None:
    """
    The shipped book, graded honestly, after the break fix.

    IP's planted shock is a block from 2020 to 2022, so a break at 2019→2020 is the right
    date — and IP Termination, which is only ever a level offset, no longer claims a break at
    all. Before the fix both lines claimed a break at 2017, the first year the scan tried.
    """
    by_subject = {f.subject: f for f in shipped_screen.findings if f.detector == "changepoint"}
    assert by_subject["IP"].statistics["break_year"] == 2020
    assert by_subject["IP"].severity == MATERIAL
    assert by_subject["IP Termination"].severity == INFO
    # The search is paid for inside the calibration, not by charging every candidate split.
    assert by_subject["IP"].tests_run == 1


def test_a_stored_report_keeps_its_own_thresholds(shipped_screen) -> None:
    """
    A report read off disk has to carry the standard it was judged by.

    The floors depend on the line's noise, not just on the settings, so without them a stored
    verdict could only be re-read against a threshold somebody guessed at.
    """
    report = shipped_screen
    again = type(report).from_dict(report.to_dict())
    assert again.calibration_note == report.calibration_note
    assert again.calibration == report.calibration
    text = report.render_text()
    assert "null-calibrated floors" in text.splitlines()[0] or any(
        line.startswith("null-calibrated floors") for line in text.splitlines())
