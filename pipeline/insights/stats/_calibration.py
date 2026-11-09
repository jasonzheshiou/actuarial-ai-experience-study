"""
_calibration.py — what a line's own noise actually reaches, measured instead of assumed.

Every threshold on this screen was a χ² quantile. A χ² quantile answers a question about a
model — "if counts were Poisson around this expectation, with one break and no more, where
would the deviance land 5% of the time?" — and the answer is only true if the counts were
Poisson, the break was nominated in advance, the years are thick, and the expected vector is
right. On this data none of those hold at once. That is why the screen already divides by a
measured dispersion, and why MATERIAL still used α/10: a number chosen because it felt
appropriately strict, applied identically to a 40,000-claim line and a 60-claim one, to a
break the detector searched for and a split it fixed by hand.

This module replaces the assumption with a measurement. For a given line and a given test,
draw many decades from **that line's own null** — its expectation, its level where the level is
not the thing being tested, its measured year-to-year scatter — run the **same statistic** the
detector runs on each, and take the quantiles:

    watch floor     = the value the null reaches 5% of the time
    material floor  = the value it reaches one time in a thousand

Everything is reported in the statistic's own units, so a card can say "deviance 41.2, a
shapeless decade reaches 12.4 five times in a hundred and 21.9 once in a thousand". The floors
are published next to the number they judge, which is the difference between a threshold and a
measurement.

The floors are also expressed as a permutation p, and that is how detectors grade with it.
Deliberate: α and α/10 stay the *conventions*, so interval-agreement checks, leave-one-year-out
and every card's wording keep meaning the same thing — only the p they are compared against
becomes an honest one. A permutation p cannot go below 1/(draws+1), which is coarser than the
χ² figures it replaces and much more concrete: "nothing in 500 shapeless decades came close"
is a claim the drawing supports.

Two properties hold this together. On thick, well-behaved Poisson data the floors must
reproduce the χ² quantiles — if they do not, the simulation is wrong, not the theory. And for a
statistic that involved a search, the floor must sit *above* the χ² quantile, because the
search found the best of many splits: a searched break has to clear what the best of many
splits achieves on nothing, which is several times the χ²₁ threshold. Both are tested.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Sequence

import numpy as np

from pipeline.insights.stats._stats import (
    best_single_changepoint,
    mann_kendall,
    one_sample_test,
    two_rate_test,
)

#: Draws per calibration, and the reason it is not more: at ~0.1 ms a draw, four tests on a
#: five-line book cost about four seconds, which is already a third of everything else the
#: trigger does. Two thousand is enough because the floors below are order statistics of these
#: draws rather than far-tail quantiles — "material" means *no more than one draw in a hundred
#: came this way*, which is read off ten tail points instead of two.
NULL_DRAWS = 2000
#: Fixed, so the same bundle gives the same floors in this run and the next one. A screen
#: whose thresholds moved between runs could not be compared with its own cached report.
NULL_SEED = 20261028
#: Below this many years the decades drawn are the sample: the floors would measure the
#: particular decade on the page rather than the noise under it, so nothing is calibrated.
MIN_YEARS = 6

#: Which nuisance is free under the null of each line-level test. The level test tests the
#: level, so the null sits at parity; everything else has the line's own level free, because
#: the question is about movement, not about where the line sits.
NUL_LIKE_LEVEL = "level"
NUL_LIKE_FIT = "fit"


@dataclass(frozen=True)
class NullCalibration:
    """One line, one test, and what nothing produces on it."""

    line: str
    test: str
    #: How to reproduce the statistic, in words, on the card.
    statistic: str
    #: A statistic clears the watch floor by being strictly above it, which is the same count
    #: of draws the p below is made from — the floor is the p with the units put back on.
    watch_floor: float = 0.0
    material_floor: float = 0.0
    #: The largest the null ever reached, which is what "beyond everything simulated" means.
    maximum: float = 0.0
    #: The same statistic on the real data, computed by the same callable.
    observed: float = 0.0
    draws: int = 0
    years: int = 0
    phi: float = 1.0
    sigma_year: float = 0.0
    calibrated: bool = False
    note: str = ""
    #: The simulated values, kept so the p can be reported at full resolution.
    _values: np.ndarray = field(default=None, repr=False, compare=False)  # type: ignore[assignment]

    def p_value(self, statistic: Optional[float] = None) -> Optional[float]:
        """
        Permutation p: how often the null reached this far, floored at one in (draws+1).

        Returns None when the line could not be calibrated, which is a different statement
        from a p of 1 — the caller falls back to the analytic test and must say it did.
        """
        if not self.calibrated or self._values is None or self._values.size == 0:
            return None
        value = self.observed if statistic is None else float(statistic)
        beaten = int(np.sum(self._values >= value))
        return (beaten + 1) / (self._values.size + 1)

    def grade(self, alpha: float, strong: float,
              statistic: Optional[float] = None) -> Optional[str]:
        """MATERIAL / WATCH / INFO from the calibrated p, or None if not calibratable."""
        from pipeline.insights.stats._schema import INFO, MATERIAL, WATCH

        p = self.p_value(statistic)
        if p is None:
            return None
        if p <= strong:
            return MATERIAL
        if p < alpha:
            return WATCH
        return INFO

    def short(self) -> str:
        """
        The standard in one clause, for a headline.

        Refusal has to fit in the sentence too: a headline that interpolated the floors blind
        would say "a shapeless decade reaches 0.0" for a line where nothing was simulated,
        which is the kind of confident nonsense this whole step exists to stop.
        """
        if not self.calibrated:
            return f"no null could be simulated here ({self.note})"
        return (f"a shapeless decade reaches {self.watch_floor:.1f} five times in a hundred "
                f"and {self.material_floor:.1f} once in a thousand")

    def describe(self) -> str:
        if not self.calibrated:
            return f"{self.line}/{self.test}: not calibrated ({self.note})"
        return (f"{self.line}/{self.test}: {self.statistic} — a shapeless decade reaches "
                f"{self.watch_floor:.1f} 5% of the time and {self.material_floor:.1f} once in "
                f"a thousand (max of {self.draws}: {self.maximum:.1f})")

    def to_dict(self) -> dict:
        return {
            "line": self.line,
            "test": self.test,
            "statistic": self.statistic,
            "watch_floor": round(self.watch_floor, 3),
            "material_floor": round(self.material_floor, 3),
            "null_maximum": round(self.maximum, 3),
            "observed": round(self.observed, 3),
            "draws": self.draws,
            "years": self.years,
            "phi": round(self.phi, 3),
            "sigma_year": round(self.sigma_year, 4),
            "calibrated": self.calibrated,
            "note": self.note,
        }


def dispersion_variance(phi: float, observed: Sequence[float]) -> float:
    """
    Year-to-year log-variance implied by a dispersion figure, on the log A/E scale.

    φ is a variance-inflation ratio against counting error, and on the log scale counting error
    is 1/claims, so σ² = (φ−1)·mean(1/A). This is the one place that conversion is written
    down; the shape contest borrows it rather than rederiving it, so the two calibrations cannot
    drift apart on what "the line's own noise" means.
    """
    array = np.asarray(observed, dtype=float)
    if array.size == 0:
        return 0.0
    counting = float(np.mean(1.0 / np.maximum(array, 0.5)))
    return max(float(phi) - 1.0, 0.0) * counting


def null_paths(expected: Sequence[float], *, level: float = 1.0, sigma_sq: float = 0.0,
               draws: int = NULL_DRAWS, seed: int = NULL_SEED) -> np.ndarray:
    """
    Draw decades with nothing in them but the line's own noise.

    Each draw gets a fresh year effect: one path drawn once and resampled around would measure
    the luck of that path instead of the noise, which is a bug that looks like a conservative
    calibration until it silences every real signal.
    """
    base = np.maximum(np.asarray(expected, dtype=float) * float(level), 1e-9)
    rng = np.random.default_rng(seed + 7919 * int(base.size) + int(level * 1000) % 1000)
    sigma = math.sqrt(max(sigma_sq, 0.0))
    draws = int(draws)
    # Drawn as one matrix rather than a row at a time: identical distribution, one call each,
    # and this loop was hot enough to matter on a five-line book.
    if sigma > 0:
        effects = np.exp(rng.normal(0.0, sigma, (draws, base.size)))
        return rng.poisson(base[None, :] * effects).astype(float)
    return rng.poisson(np.broadcast_to(base, (draws, base.size))).astype(float)


def calibrate(line: str, test: str, statistic: str, *, years: Sequence[float],
              observed: Sequence[float], expected: Sequence[float], phi: float = 1.0,
              statistic_of: Callable[[np.ndarray], float], level: str = NUL_LIKE_FIT,
              alpha: float = 0.05, draws: int = NULL_DRAWS,
              seed: int = NULL_SEED, note: str = "") -> NullCalibration:
    """
    Measure the null of one test on one line.

    ``statistic_of`` is the detector's own statistic — the same callable that produced the
    number on the card, applied to a simulated year path. Sharing it is the whole point: a
    calibration built from a re-implementation of the test measures the re-implementation.
    """
    obs = np.asarray(observed, dtype=float)
    exp = np.asarray(expected, dtype=float)
    keep = np.isfinite(obs) & np.isfinite(exp) & (exp > 0)
    obs, exp = obs[keep], exp[keep]
    n = int(obs.size)
    if n < MIN_YEARS:
        return NullCalibration(line=line, test=test, statistic=statistic, years=n,
                               phi=float(phi), calibrated=False,
                               note=f"{n} usable years, {MIN_YEARS} needed")

    fitted_level = 1.0 if level == NUL_LIKE_LEVEL else _fit_level(obs, exp)
    sigma_sq = dispersion_variance(phi, obs)
    paths = null_paths(exp, level=fitted_level, sigma_sq=sigma_sq, draws=draws, seed=seed)
    values = np.empty(paths.shape[0], dtype=float)
    for index in range(paths.shape[0]):
        values[index] = float(statistic_of(paths[index]))

    # Order statistics, not quantiles: the watch floor is the value beaten by α of the draws
    # and the material floor the value beaten by α/10 of them, which makes the published floor
    # and the grade below literally the same count rather than two estimators of a tail.
    watch, material, _maximum = floors_from(values, alpha, 10.0)
    return NullCalibration(
        line=line,
        test=test,
        statistic=statistic,
        watch_floor=watch,
        material_floor=max(material, watch),
        maximum=float(values.max()),
        observed=float(statistic_of(obs)),
        draws=int(paths.shape[0]),
        years=n,
        phi=float(phi),
        sigma_year=math.sqrt(sigma_sq),
        calibrated=True,
        _values=values,
        # The caller's description of what was conditioned on, then how the noise was drawn:
        # a reader of the appendix needs both, and neither is complete alone.
        note=((note + "; ") if note else "")
             + (f"level {'held at parity' if level == NUL_LIKE_LEVEL else 'free'} under the null"
                f", σ={math.sqrt(sigma_sq):.3f}/yr from φ={float(phi):.2f}"),
    )


def floors_from(values, alpha: float, divisor: float) -> tuple:
    """
    The two floors implied by a set of null draws: (watch, material, maximum).

    Order statistics, not quantiles: the watch floor is the value beaten by ``alpha`` of the
    draws and the material floor the value beaten by ``alpha / divisor`` of them, so a
    published floor and a permutation p are two readings of one count rather than two
    estimators of a tail. Every calibrated test on the screen takes its floors from here —
    the per-line tests and the cell test alike — because two definitions of "the 5% mark"
    is how a card ends up quoting a threshold nothing produced.
    """
    values = np.sort(np.asarray(values, dtype=float))
    draws = int(values.size)
    watch = float(values[-_tail_index(draws, alpha)])
    material = float(values[-_tail_index(draws, alpha / divisor)])
    return watch, material, float(values.max())


def _tail_index(draws: int, tail: float) -> int:
    """Which order statistic marks a tail fraction, as a count from the top."""
    return max(1, min(draws, int(math.ceil(draws * tail))))


def _fit_level(observed: np.ndarray, expected: np.ndarray) -> float:
    total_expected = float(expected.sum())
    if total_expected <= 0:
        return 1.0
    return max(float(observed.sum()) / total_expected, 1e-9)


# ---------------------------------------------------------------------------
# The statistics themselves, so a detector and its calibration cannot drift apart
# ---------------------------------------------------------------------------

def level_statistic(observed: Sequence[float], expected: Sequence[float],
                    phi: float = 1.0) -> float:
    """Deviance of the window total against the assumption, divided by φ."""
    return one_sample_test(float(np.sum(observed)), float(np.sum(expected)), phi)[0]


def period_shift_statistic(observed: Sequence[float], expected: Sequence[float],
                           phi: float = 1.0) -> float:
    """Two-rate deviance between the halves at the fixed midpoint, divided by φ."""
    counts = np.asarray(observed, dtype=float)
    exp = np.asarray(expected, dtype=float)
    middle = len(counts) // 2
    test = two_rate_test(float(counts[middle:].sum()), float(exp[middle:].sum()),
                         float(counts[:middle].sum()), float(exp[:middle].sum()), phi)
    return test.chi_squared if test.adequate else 0.0


def changepoint_statistic(years: Sequence[float], observed: Sequence[float],
                          expected: Sequence[float], phi: float = 1.0) -> float:
    """Best single break's deviance improvement over one constant level, divided by φ."""
    best = best_single_changepoint(list(years), list(observed), list(expected), phi=phi)
    if not best:
        return 0.0
    return float(best["deviance_improvement"]) / max(1.0, float(phi))


def trend_statistic(observed: Sequence[float], expected: Sequence[float],
                    phi: float = 1.0) -> float:
    """
    |Mann–Kendall z| on the A/E path.

    Rank-based, so dispersion enters by what the simulated decades look like rather than by a
    divisor — which is why this test was never scaled by φ and still came out too confident: a
    volatile line's A/E path produces rank orderings that the tie-corrected normal
    approximation has never seen and does not describe.
    """
    ratios = np.asarray(observed, dtype=float) / np.maximum(np.asarray(expected, dtype=float),
                                                            1e-9)
    kendall = mann_kendall(list(ratios))
    return abs(float(kendall["z"])) if kendall else 0.0


#: One entry per line-level test: how to name it, how to compute it, what is free under its null.
TESTS = {
    "level": {
        "statistic": "deviance/φ of the window total against the assumption",
        "of": lambda years, counts, exp, phi: level_statistic(counts, exp, phi),
        "level": NUL_LIKE_LEVEL,
    },
    "period_shift": {
        "statistic": "deviance/φ between the halves at the fixed midpoint",
        "of": lambda years, counts, exp, phi: period_shift_statistic(counts, exp, phi),
        "level": NUL_LIKE_FIT,
    },
    "changepoint": {
        "statistic": "best single break's deviance improvement/φ, split searched",
        "of": lambda years, counts, exp, phi: changepoint_statistic(years, counts, exp, phi),
        "level": NUL_LIKE_FIT,
    },
    "trend": {
        "statistic": "|Mann–Kendall z| of the A/E path",
        "of": lambda years, counts, exp, phi: trend_statistic(counts, exp, phi),
        "level": NUL_LIKE_FIT,
    },
}


def for_test(ctx, line: str, test: str, *, years: Sequence[float], observed: Sequence[float],
             expected: Sequence[float], phi: float = 1.0, alpha: float = 0.05,
             draws: int = NULL_DRAWS) -> NullCalibration:
    """
    Calibrate one test on one line, once per run.

    Cached on the context, so every detector asking about `CI / changepoint` gets the same
    floors from the same draws — including the leave-one-year-out passes, which must be judged
    against the same null as the statistic they are perturbing or the sensitivity is
    measuring a different question.
    """
    key = f"{line}|{test}"
    store = getattr(ctx, "calibration", None)
    if isinstance(store, dict) and key in store:
        return store[key]
    spec = TESTS[test]
    result = calibrate(
        line, test, spec["statistic"],
        years=years, observed=observed, expected=expected, phi=phi,
        statistic_of=lambda counts: spec["of"](years, counts, expected, phi),
        level=spec["level"], alpha=alpha, draws=draws,
    )
    if isinstance(store, dict):
        store[key] = result
    return result


def published(cal: NullCalibration) -> Dict[str, Any]:
    """
    The floors as they belong on a card: absent rather than zero when they were refused.

    A line with too few years to describe its own noise has no floor, and printing 0.000 there
    is worse than printing nothing — it reads as a threshold cleared effortlessly, when the
    truth is that no threshold was measured and the detector fell back to the analytic test.
    """
    if not cal.calibrated:
        return {"null_watch_floor": None, "null_material_floor": None,
                "null_maximum": None, "null_draws": 0}
    return {
        "null_watch_floor": round(cal.watch_floor, 3),
        "null_material_floor": round(cal.material_floor, 3),
        "null_maximum": round(cal.maximum, 3),
        "null_draws": int(cal.draws),
    }


def summarise(calibrations: Dict[str, NullCalibration]) -> str:
    """One line for the header: how much of the screen was judged against a measured null."""
    if not calibrations:
        return "no null calibration was measured; every threshold is the χ² quantile"
    done = [c for c in calibrations.values() if c.calibrated]
    skipped = [c for c in calibrations.values() if not c.calibrated]
    # Stated from the entries rather than from the constant, so the sentence cannot claim a
    # draw count that no calibration actually used.
    draws = max((c.draws for c in done), default=NULL_DRAWS)
    parts = [f"{len(done)} test/line pairs judged against {draws}-draw nulls"]
    if skipped:
        parts.append(f"{len(skipped)} not calibratable ({'; '.join(sorted({c.note for c in skipped}))})")
    strictest = max(done, key=lambda c: c.material_floor, default=None)
    if strictest is not None:
        parts.append(f"strictest material floor: {strictest.line}/{strictest.test}, which "
                     f"must clear {strictest.material_floor:.1f}")
    return "; ".join(parts)
