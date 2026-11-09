"""
test_dispersion.py — the noise floor decides what the screen is allowed to believe.

φ divides every deviance before it becomes a p-value, so an estimator that is wrong does not
produce a wrong number on the page: it produces a *right-looking* number that was held to the
wrong standard. Getting it to read 1.0 on a clean book and 30 on a volatile one is easy; the
two properties that actually need pinning are the ones a naive estimator fails:

* a shock may not inflate the noise floor that then excuses it — a three-year ×1.5 shift
  raises the raw scatter of log A/E fivefold, and an estimator that reads that as φ has just
  agreed to be blind on exactly the lines it was built to catch;
* drift is a slope, not noise, and must be subtracted rather than counted.

Both are tested against Monte Carlo draws rather than one lucky series, because a single
sample of ten years proves nothing about an estimator of ten-year samples. The bias
calibration is checked to move the right way with history length, and the shipped bundle —
whose four planted controls are a clean line, a volatile line, a drifting line and a shocked
line — is checked to separate them, which is the whole point of the layer.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from pipeline.insights.stats._dispersion import PHI_CAP, _bias_factor, estimate
from pipeline.insights.stats._stats import (
    best_single_changepoint,
    dispersion_widened_interval,
    one_sample_test,
    two_rate_test,
)

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "data" / "mixed_signals_d1v1s1r1_20260921_173756"

YEARS = list(range(2015, 2025))
EXPECTED = [1000.0] * 10


def _median_phi(draws) -> float:
    values = sorted(estimate("X", YEARS, obs, EXPECTED).phi for obs in draws)
    return values[len(values) // 2]


def _shocks(rng, width: int, factor: float, draws: int = 60):
    out = []
    for _ in range(draws):
        counts = rng.poisson(1000, len(YEARS)).astype(float)
        start = int(rng.integers(0, len(YEARS) - width + 1))
        counts[start:start + width] *= factor
        out.append(counts)
    return out


# ---------------------------------------------------------------------------
# What φ must read on synthetic series whose true dispersion is known
# ---------------------------------------------------------------------------

def test_counting_error_alone_reads_as_no_dispersion():
    rng = np.random.default_rng(11)
    draws = [rng.poisson(1000, len(YEARS)) for _ in range(80)]
    assert _median_phi(draws) <= 1.3


def test_a_shock_does_not_inflate_its_own_noise_floor():
    """The property a naive MAD estimate fails: it reads 5–17 and excuses the shock."""
    rng = np.random.default_rng(23)
    for width, factor in ((2, 2.0), (3, 1.5), (5, 1.5), (3, 0.6)):
        median = _median_phi(_shocks(rng, width, factor))
        assert median < 2.5, f"{width}-year ×{factor} shock read φ={median}, should be ~1"


def test_real_volatility_is_read_as_dispersion():
    rng = np.random.default_rng(31)
    draws = [rng.poisson(1000 * np.exp(rng.normal(0, 0.20, len(YEARS)))) for _ in range(60)]
    assert _median_phi(draws) > 5.0


def test_drift_is_subtracted_not_counted_as_noise():
    """A deteriorating line is a slope. Calling its trend noise would hide the trend."""
    rng = np.random.default_rng(41)
    for slope in (0.05, -0.04):
        draws = [rng.poisson([1000 * (1 + slope * i) for i in range(len(YEARS))])
                 for _ in range(60)]
        assert _median_phi(draws) < 2.0, f"drift of {slope}/yr read as dispersion"


def test_volatility_estimates_land_in_the_right_order_of_magnitude():
    """σ=0.10 on a thousand-claim line is φ≈11; the estimate need not be exact, only sane."""
    rng = np.random.default_rng(53)
    drawn = {sigma: _median_phi(
        [rng.poisson(1000 * np.exp(rng.normal(0, sigma, len(YEARS)))) for _ in range(60)])
        for sigma in (0.05, 0.10, 0.20)}
    assert drawn[0.05] < drawn[0.10] < drawn[0.20], drawn
    assert 1.0 < drawn[0.05] < 6.0, drawn
    assert drawn[0.20] > 10.0, drawn


# ---------------------------------------------------------------------------
# The guard rails, which are the part a later edit is most likely to loosen
# ---------------------------------------------------------------------------

def test_a_quiet_line_is_floored_at_poisson():
    """φ < 1 would make a test *more* significant than counting error justifies."""
    result = estimate("X", YEARS, [1000.0] * 10, EXPECTED)
    assert result.phi == pytest.approx(1.0)
    assert result.uses_poisson_only
    assert result.credible


def test_an_absurd_line_is_capped():
    wild = [1000.0, 10.0, 40000.0, 12.0, 30000.0, 9.0, 25000.0, 11.0, 35000.0, 8.0]
    assert estimate("X", YEARS, wild, EXPECTED).phi <= PHI_CAP


def test_too_few_years_is_reported_as_unmeasured_not_guessed():
    result = estimate("X", [2015, 2016, 2017, 2018], [980, 1020, 1500, 600], [1000.0] * 4)
    assert not result.credible
    assert result.phi == pytest.approx(1.0)
    assert "4 priced years" in result.note
    assert "Poisson" in result.describe()


def test_years_without_expected_claims_are_dropped():
    """An unpriced year carries no information about noise and must not count as one."""
    obs = [1000.0] * 7 + [0.0, 0.0, 0.0]
    exp = EXPECTED[:7] + [0.0, 0.0, 0.0]
    result = estimate("X", YEARS, obs, exp)
    assert result.years == 7
    assert result.credible           # seven priced years is enough to say something
    assert result.phi == pytest.approx(1.0)   # and those seven are flat
    assert result.claims == pytest.approx(7000.0)


def test_small_sample_bias_correction_shrinks_as_history_grows():
    """Ten points of history over-read less badly than six; the calibration must know that."""
    assert _bias_factor(6) > _bias_factor(10) > _bias_factor(14) > 1.0


def test_interval_contains_the_number_it_reports():
    result = estimate("X", YEARS, [1000.0] * 10, EXPECTED)
    assert result.phi_lower <= result.phi <= result.phi_upper


# ---------------------------------------------------------------------------
# How the tests consume φ
# ---------------------------------------------------------------------------

def test_dispersion_only_ever_makes_a_test_quieter():
    raw_chi2, raw_p = one_sample_test(1200.0, 1000.0)
    scaled_chi2, scaled_p = one_sample_test(1200.0, 1000.0, 16.0)
    assert scaled_chi2 == pytest.approx(raw_chi2 / 16.0)
    assert scaled_p > raw_p
    assert one_sample_test(1200.0, 1000.0, 0.4) == pytest.approx((raw_chi2, raw_p))


def test_period_comparison_is_dispersion_aware_too():
    plain = two_rate_test(1300.0, 1000.0, 1000.0, 1000.0)
    corrected = two_rate_test(1300.0, 1000.0, 1000.0, 1000.0, 9.0)
    assert corrected.p_value > plain.p_value
    assert corrected.ratio == pytest.approx(plain.ratio)  # size is untouched, only evidence


def test_a_break_position_survives_dispersion_unchanged():
    """Dispersion changes how loudly a break is reported, never which year is blamed."""
    years = list(range(2015, 2025))
    claims = [1000.0] * 5 + [1600.0] * 5
    expected = [1000.0] * 10
    quiet = best_single_changepoint(years, claims, expected)
    noisy = best_single_changepoint(years, claims, expected, phi=25.0)
    assert quiet["break_year"] == noisy["break_year"]
    assert noisy["p_value"] > quiet["p_value"]


def test_widened_interval_widens_on_the_log_scale_and_never_lies():
    low, high = dispersion_widened_interval(1.2, 1.1, 1.3, 4.0)
    assert low < 1.1 and high > 1.3
    # √φ = 2 on the log half-widths: 1.2 × (1.1/1.2)² and 1.2 × (1.3/1.2)².
    assert low == pytest.approx(1.2 * (1.1 / 1.2) ** 2)
    assert high == pytest.approx(1.2 * (1.3 / 1.2) ** 2)
    assert dispersion_widened_interval(1.2, 1.1, 1.3, 1.0) == (1.1, 1.3)
    assert dispersion_widened_interval(1.2, None, 1.3, 9.0) == (None, 1.3)
    assert dispersion_widened_interval(1.2, 1.1, 1.3, 0.5) == (1.1, 1.3)


# ---------------------------------------------------------------------------
# Against the shipped bundle, whose planted controls are the test set
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def shipped_store():
    if not BUNDLE.exists():
        pytest.skip(f"shipped bundle missing: {BUNDLE}")
    from evaluation._store import build_store

    return build_store(BUNDLE)


@pytest.fixture(scope="module")
def shipped_dispersion(shipped_store):
    from evaluation._store import context
    from pipeline.insights.stats._dispersion import by_line

    return by_line(context(shipped_store))


def test_the_shipped_book_separates_its_own_four_cases(shipped_dispersion):
    """
    Death is clean, CI is volatile, TPD drifts, IP is shocked — and the estimator knows.

    The naive scatter reads CI≈34, TPD≈28 and IP≈60: the last two are contamination, a
    drift and a shock being counted as noise. Reading them as ~1 while still reading CI as
    wildly dispersed is the entire deliverable of this step.
    """
    assert shipped_dispersion["Death"].phi == pytest.approx(1.0, abs=0.05)
    assert shipped_dispersion["CI"].phi > 5.0
    assert shipped_dispersion["TPD"].phi < 2.5
    assert shipped_dispersion["IP"].phi < 2.5
    assert all(row.credible for row in shipped_dispersion.values())


@pytest.fixture(scope="module")
def shipped_report(shipped_store):
    from evaluation._store import context
    from pipeline.insights.stats._engine import run_all

    return run_all(context(shipped_store))


def test_the_engine_hands_every_detector_the_same_answer(shipped_report):
    report = shipped_report
    assert report.detector_errors == {}
    assert report.dispersion, "the report must publish what it divided by"
    assert report.dispersion_note
    assert set(report.dispersion) >= {"Death", "CI", "TPD", "IP"}
    level = [f for f in report.findings if f.detector == "level"]
    assert level and all("dispersion_phi" in f.statistics for f in level)
    for finding in level:
        quoted = finding.statistics["dispersion_phi"]
        published = report.dispersion[finding.subject]["phi"]
        assert quoted == pytest.approx(published), "a finding must quote the published φ"
        assert math.isfinite(quoted)


def test_a_corrected_pvalue_is_never_unexplained(shipped_report):
    """
    Divisor published wherever the corrected number goes.

    A p-value divided by a figure nobody can see is an assertion, not a measurement, so the
    appendix table, the model's prompt block and the JSON export all have to carry it.
    """
    import json

    from pipeline.insights.stats._schema import StatReport

    first_line = shipped_report.render_text(include_method=False).splitlines()[0]
    assert first_line.startswith("dispersion")
    assert "CI φ=" in first_line
    payload = json.loads(shipped_report.to_json())
    assert payload["dispersion"]["CI"]["phi"] > 1.0
    assert payload["dispersion"]["CI"]["phi_interval"][1] >= payload["dispersion"]["CI"]["phi"]
    restored = StatReport.from_dict(payload)
    assert restored.dispersion == payload["dispersion"]
    assert restored.dispersion_note == shipped_report.dispersion_note
    method = next(f.method for f in shipped_report.findings if f.detector == "level")
    assert "dispersion φ=" in method
