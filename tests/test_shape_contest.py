"""
test_shape_contest.py — a shape must earn it against noise, and noise must not earn it against a shape.

The contest picks one shape per line out of five candidates, with break positions searched
for. That is exactly the setup where a test can be confidently wrong: searching a hundred
possible break years for the best one guarantees a good-looking one on pure noise, so the
evidence has to be judged against what the same search achieves on data with nothing in it.
Three properties carry the whole design, and two of them were learned by the calibration being
wrong in opposite directions:

* nothing planted must stay nothing planted — a clean line may claim a shape at about α, no
  more;
* a genuinely volatile line must not be allowed to buy a shape with its own noise, because a
  ten-year sample of real volatility always contains a convincing fake slope;
* and the opposite trap: a real shock must not be swallowed by a null that treats the shock's
  variance as weather. A null built from the scatter of a shapeless fit contains a shock's
  worth of fake movement, and then no real shock can beat it — which is how a first attempt
  at this calibration silenced every planted shock in the corpus.

So the null borrows the published dispersion, which is measured after allowing for the line's
shape, and both directions are tested against Monte Carlo draws rather than one lucky series.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from pipeline.insights.stats._dispersion import estimate
from pipeline.insights.stats._shapes import contest

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "data" / "mixed_signals_d1v1s1r1_20260921_173756"

YEARS = list(range(2015, 2025))
EXPECTED = [1000.0] * 10
ALPHA = 0.05


def _run(line_years, observed, expected, **kwargs):
    """Contest with the null calibrated on the same dispersion the screen will publish."""
    phi = estimate("X", line_years, observed, expected).phi
    return contest("X", line_years, observed, expected, dispersion_phi=phi, **kwargs)


def _planted(volume: float, multiplier=None, sigma: float = 0.0, seed: int = 500):
    rng = np.random.default_rng(seed)
    lam = np.full(len(YEARS), float(volume))
    if multiplier is not None:
        lam = lam * multiplier
    if sigma:
        lam = lam * np.exp(rng.normal(0.0, sigma, len(YEARS)))
    return rng.poisson(np.maximum(lam, 0.5)).astype(float), [float(volume)] * len(YEARS)


def _claim_rate(draws, expected, **kwargs):
    """How often a family of shapeless-looking lines produces a claim at α."""
    claimed = 0
    for observed in draws:
        best = _run(YEARS, observed, expected, **kwargs).best
        if best.calibrated_p < ALPHA:
            claimed += 1
    return claimed, len(draws)


# ---------------------------------------------------------------------------
# Nothing planted must stay nothing planted
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("volume", [1000.0, 300.0, 120.0])
def test_a_clean_line_claims_a_shape_at_about_alpha(volume):
    """
    The false-positive rate is the calibration, so it is measured, not assumed.

    Thin lines are the hard case: at 120 claims a year the Gaussian approximation on log A/E
    is doing real work, and a calibration tuned on thick lines would quietly leak here.
    """
    draws = [np.random.default_rng(500 + i).poisson(volume, len(YEARS)).astype(float)
             for i in range(10)]
    claimed, total = _claim_rate(draws, [volume] * len(YEARS))
    assert claimed <= 2, f"{claimed}/{total} clean lines at {volume:g} claims/yr claimed a shape"


def test_a_clean_line_reports_its_null_instead_of_inventing_a_shape():
    observed, expected = _planted(1000.0)
    result = _run(YEARS, observed, expected)
    assert result.best.shape == "flat"
    assert not result.best.is_shape
    assert result.best.margin == pytest.approx(0.0)
    assert result.best.calibrated_p == 1.0


# ---------------------------------------------------------------------------
# Volatility may not buy a shape
# ---------------------------------------------------------------------------

def test_real_volatility_does_not_buy_a_shape():
    """
    The failure this calibration exists for.

    A ten-year draw of σ=0.2 volatility reliably contains a slope that looks like +30% and a
    pair of years that look like a step. Graded against counting error, or against any null
    too quiet to contain that, each one is "material" — which is how the shipped book's CI
    line first arrived on the screen as a drift, on a control whose true shape was noise.
    """
    for sigma in (0.20, 0.10, 0.06):
        draws = [_planted(1000.0, sigma=sigma, seed=500 + i)[0] for i in range(10)]
        claimed, total = _claim_rate(draws, EXPECTED)
        assert claimed == 0, f"σ={sigma}: {claimed}/{total} volatile lines claimed a shape"


def test_volatility_is_describable_at_all():
    """
    The capability this whole step was about: the screen can now say "volatile, not moving".

    Deterministic and noiseless on purpose — a line that alternates above and below its
    assumption with counts thick enough that counting error is nothing. A step cannot fit an
    alternation and a drift cannot either, so if volatility is not the winner here the shape
    vocabulary is still missing a shape.
    """
    thick = [100000.0] * 10
    observed = [100000.0 * (1.25 if year % 2 else 0.80) for year in YEARS]
    result = contest("X", YEARS, observed, thick, dispersion_phi=6.0)
    assert result.best.describes_volatility, result.best.label
    assert result.best.shape == "flat"
    assert 0.15 <= result.best.sigma_year <= 0.35


def test_the_null_gets_harder_when_the_line_gets_noisier():
    """
    Same line, two assumed dispersions: the louder line must be held to a higher bar.

    Without this, φ would only ever be able to make the screen quieter about *counting*, while
    the shape contest kept grading every line as if it were thick and well-behaved.
    """
    observed, expected = _planted(1000.0, sigma=0.20)
    quiet = contest("X", YEARS, observed, expected, dispersion_phi=1.0)
    loud = contest("X", YEARS, observed, expected, dispersion_phi=13.0)
    assert loud.null_margin > quiet.null_margin


def test_the_null_redraws_its_noise_rather_than_reusing_one_path():
    """
    A regression guard for a calibration that looked fine and was not.

    Drawing one year-effect path and resampling counting noise around it simulates one
    particular decade two hundred times: when that decade happens to be smooth, the null finds
    no shape at all, its 95th percentile collapses to zero, and every shape on the real line
    looks impossible. The symptom is a screen that calls everything material.
    """
    observed, expected = _planted(1000.0, sigma=0.20)
    from pipeline.insights.stats import _shapes

    margins = _shapes._null_margins(np.arange(10.0), np.log(observed / expected[0]),
                                    observed, np.asarray(expected), noise_sigma_sq=0.04)
    assert np.quantile(margins, 0.95) > 0.0, "null margins collapsed to zero"


# ---------------------------------------------------------------------------
# Real shapes, found and dated
# ---------------------------------------------------------------------------

def test_a_three_year_block_is_called_a_block_and_dated():
    multiplier = np.ones(10)
    multiplier[5:8] = 1.5
    observed, expected = _planted(1000.0, multiplier=multiplier)
    result = _run(YEARS, observed, expected)
    assert result.best.shape == "shock"
    assert (result.best.first_year, result.best.last_year) == (2020, 2022)
    assert result.best.direction == "up"
    assert result.best.calibrated_p < ALPHA
    assert 1.3 <= result.best.magnitude <= 1.7


def test_a_two_year_block_on_a_thin_line_is_still_a_block():
    """
    The control per-line dispersion alone could not save.

    At 500 claims a year a ×1.28 block for two years is indistinguishable from σ≈0.06 weather
    once a dispersion has been fitted around it, so dividing by that dispersion hid it. The
    contest asks a different question — does a block explain the line better than noise, with
    the noise held at the level left *after* the block — and on that question the block wins.
    """
    multiplier = np.ones(10)
    multiplier[5:7] = 1.28
    observed, expected = _planted(500.0, multiplier=multiplier)
    result = _run(YEARS, observed, expected)
    assert result.best.shape == "shock"
    assert result.best.calibrated_p < ALPHA


def test_a_drift_is_called_a_drift():
    observed, expected = _planted(1000.0, multiplier=np.array([1.10 ** i for i in range(10)]))
    result = _run(YEARS, observed, expected)
    assert result.best.shape == "drift"
    assert result.best.direction == "up"
    assert result.best.calibrated_p < ALPHA
    assert 1.25 <= result.best.magnitude <= 1.95


def test_a_step_is_called_a_step_and_not_a_block():
    multiplier = np.ones(10)
    multiplier[5:] = 1.2
    observed, expected = _planted(1000.0, multiplier=multiplier)
    result = _run(YEARS, observed, expected)
    assert result.best.shape == "step"
    assert result.best.first_year in (2019, 2020, 2021)
    assert result.best.calibrated_p < ALPHA


def test_a_shock_survives_a_dispersion_fitted_around_it():
    """
    The opposite trap to the volatility test above, and the reason the null borrows φ.

    A shapeless fit reads a shock as enormous weather. If that figure were used to build the
    null, the null would contain fake shocks as large as the real one and nothing would ever
    be claimed again; the dispersion used is the one measured after the shape, which stays at
    counting error and lets the shock through.
    """
    multiplier = np.ones(10)
    multiplier[5:8] = 1.5
    observed, expected = _planted(1000.0, multiplier=multiplier)
    assert estimate("X", YEARS, observed, expected).phi < 2.0
    assert _run(YEARS, observed, expected).best.calibrated_p < ALPHA


def test_excess_claims_are_measured_against_the_years_around_the_block():
    """
    Exact arithmetic, no noise: a ×1.5 block over three 1000-claim years costs 1500 claims.

    Not the difference against the assumption (2000) and not the difference against the window
    average (900): the referent is the line's own quiet level, which is the only one an
    underwriter can act on.
    """
    observed = np.array([1000.0] * 10)
    observed[5:8] = 1500.0
    result = _run(YEARS, observed, list(EXPECTED), calibrate=False)
    assert result.best.shape == "shock"
    # Half a claim of slack: log((A+0.5)/E) keeps a zero year finite, and that continuity
    # guard moves a fitted level by a fraction of a claim on a 1000-claim line.
    assert result.best.excess_claims == pytest.approx(1500.0, rel=0.005)
    assert result.best.baseline_level == pytest.approx(1.0, abs=0.01)


def test_too_few_years_is_said_rather_than_guessed():
    short_years = [2021, 2022, 2023, 2024]
    result = contest("X", short_years, [900.0, 1100.0, 950.0, 1050.0], [1000.0] * 4)
    assert not result.interpretable
    assert "4 usable years" in result.note


def test_the_path_travels_with_the_fit():
    """Three runs for a block: the claim that distinguishes it from a step is the return."""
    multiplier = np.ones(10)
    multiplier[5:8] = 1.5
    observed, expected = _planted(1000.0, multiplier=multiplier)
    best = _run(YEARS, observed, expected, calibrate=False).best
    assert len(best.segments) == 3
    assert best.segments[1]["from_year"] == 2020 and best.segments[1]["to_year"] == 2022
    assert best.segments[0]["level"] < best.segments[1]["level"] > best.segments[2]["level"]


# ---------------------------------------------------------------------------
# The detector on the shipped book: four lines, four different truths
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def shipped_shape_findings():
    if not BUNDLE.exists():
        pytest.skip(f"shipped bundle missing: {BUNDLE}")
    from evaluation._store import build_store, context
    from pipeline.insights.stats._engine import run_all

    report = run_all(context(build_store(BUNDLE)))
    assert report.detector_errors == {}
    return {f.measure: f for f in report.findings if f.detector == "shape"}


def test_the_shipped_book_s_four_lines_are_read_as_their_real_shapes(shipped_shape_findings):
    found = shipped_shape_findings
    assert {f.statistics["shape"] for f in found.values()} == {
        "none", "volatility", "shock", "drift"}

    volatile = found["CI"]
    assert volatile.severity == "material"
    assert volatile.statistics["claim_basis"] == "volatility"
    assert volatile.statistics["dispersion_phi"] > 5.0

    shock = found["IP"]
    assert shock.severity == "material"
    assert shock.statistics["shape"] == "shock"
    assert (shock.statistics["window_first_year"], shock.statistics["window_last_year"]) == (2020, 2022)
    assert shock.statistics["direction"] == "up"

    drift = found["TPD"]
    assert drift.severity == "material"
    assert drift.statistics["shape"] == "drift"
    assert drift.statistics["direction"] == "up"

    assert found["Death"].severity == "info"
    assert found["Death"].statistics["claim_basis"] == "none"


def test_a_volatility_claim_bills_no_claims_to_a_movement_that_did_not_happen(
        shipped_shape_findings):
    """Size is a shape's ledger; a volatile line made no movement to bill."""
    volatile = shipped_shape_findings["CI"]
    assert volatile.size is not None
    assert volatile.size.excess_claims is None
    assert volatile.size.exposure is not None


def test_the_contest_counts_as_one_test_and_shows_what_it_beat(shipped_shape_findings):
    """
    The search is paid for in the calibration, not in a multiplicity count.

    Nine candidates were fitted, so charging nine tests would apply the α correction twice;
    charging one and calibrating against the whole search is the honest pairing, and the card
    has to show the runner-up or the verdict is unfalsifiable.
    """
    for finding in shipped_shape_findings.values():
        assert finding.tests_run == 1
        assert finding.statistics["margin_over_flat"] >= 0.0
        assert finding.statistics["null_margin_95"] >= 0.0
        assert finding.statistics["runner_up"], finding.headline
        assert "k·log n" in finding.method, finding.headline
        assert "shapeless" in finding.method, finding.headline
        assert finding.statistics["dispersion_phi"] > 0.0
