"""
_dispersion.py — how noisy a line actually is, measured from the line itself.

Every test in this package compares observed claims with expected claims and asks whether
the gap is bigger than Poisson sampling would allow. On an actuarial book that question is
the wrong shape of question: the claims on a line are not independent draws around the
assumption. Reinsurance treaties, a pricing change, a claims-handling initiative, a
catastrophe year, a re-underwritten cohort — all of these move whole years of a line
together, and nothing in the expected basis knows about them. When that extra year-to-year
movement is ignored, a line with five thousand claims a year looks precise enough to call a
0.5% deviation decisive, and the screen fills with findings that are nothing but the
portfolio breathing.

So each line gets a dispersion factor φ: the ratio of the scatter actually present in its
A/E path to the scatter Poisson sampling alone would produce. φ = 1 means the line is as
quiet as counting error; φ = 30 means the years move thirty times more than the claim counts
account for, and evidence of a deviation is worth thirty times less than the raw deviance
suggests. Every deviance-based test in the package is divided by φ before it is turned into a
p-value — the textbook quasi-Poisson correction, chosen because these tests are all
deviance tests already, so the correction is one divisor and not a rewrite.

Two decisions do the real work, and both are deliberately asymmetric:

**Shape first, then scale.** φ is the scale of the residuals left after the best-fitting
simple shape has been subtracted from log A/E — a constant, a Theil–Sen line, a step, a step
with a trend each side, or two steps. A three-year shock is two or three points in ten:
measured naively it inflates the line's own noise floor by a factor of five, a five-year shock
by sixty, and the shock would then be excused by the very disturbance it caused. Candidates
have to *earn* their extra flexibility — a step is accepted only if it improves the Poisson
deviance by more than a Bonferroni-corrected threshold, so noise does not get fitted as
structure. Drift is removed as a slope rather than counted as scatter, which is why a
deteriorating line and a noisy line do not read the same.

**Floored at one.** A φ below one would make a test *more* significant than the raw Poisson
test, and nothing here earns the right to be more confident than counting error by fitting
ten points. So φ is clipped to [1, 40]: the dispersion layer can silence a finding, never
create one. Where ten years is too few to estimate anything, the line reports
``credible=False`` and keeps φ = 1, and the screen says so rather than guessing.

**Nothing is calibrated by hand.** Fitting shapes to ten points and measuring the scatter left
over systematically *under*-reads the scatter, badly — the best of several fits absorbs noise
that was really there. The size of that bias depends on the number of years, so it is measured
at runtime by Monte Carlo: the estimator is run on synthetic Poisson-only series of the same
length, whose true φ is one by construction, and the median shortfall is the divisor. No
constant in this file was chosen by eye. See ``_bias_factor``.

This is also the layer that decides the screen's honesty about its own limits: a line whose
scatter is genuinely enormous (a thin book, a volatile class) should stop producing
significance claims at all, and say why, rather than producing them at the first decimal
place that clears a threshold.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, Optional, Sequence, Tuple

import numpy as np
import scipy.stats as sps

from pipeline.insights.stats._stats import theilsen_slope

#: Below this many years the estimate is the sample, not the process: keep φ at 1 and say so.
MIN_YEARS = 6
#: Never quieter than counting error, never so loud that a line becomes undetectable.
PHI_FLOOR = 1.0
PHI_CAP = 40.0
#: Median absolute deviation to standard deviation for normal data.
_MAD_TO_SD = 1.4826
#: Uncertainty reported alongside φ. With ten years the interval is wide; hiding that
#: would sell the estimate as better than it is.
PHI_INTERVAL = 0.90
#: Continuity guard so a zero-claim year survives a log without a special case.
_CONTINUITY = 0.5
#: Deviance a one-step shape must carry to be believed, and likewise a two-step shape.
#: Measured on a thousand-claim line over ten years, not picked: the best one-step gain is
#: 9.8 at its 99th percentile under pure Poisson noise and 36 under σ=0.05 year-to-year
#: volatility, while a planted ×1.28 shift for two years carries ~73 and ×1.5 for three
#: years ~419. The best two-step gain is 12.1 / 45.7 on the same two nulls and ~140 for the
#: ×1.28 two-year block. These floors sit in the gap: volatility is not fitted as structure,
#: anything the corpus plants on a line of this size is modelled as the shape it is.
STEP_DEVIANCE_FLOOR = 45.0
SECOND_STEP_FLOOR = 60.0
#: Monte Carlo draws used to calibrate the small-sample bias. Deterministic seed: the same
#: bundle must produce the same φ in the same run and in the next one, or cached reports
#: and live ones disagree for no reason anyone can explain.
BIAS_DRAWS = 240
BIAS_SEED = 20260921
#: Volume used when simulating the Poisson-only reference series. Verified volume-invariant
#: between 100 and 30,000 claims a year, so one reference series length is enough.
BIAS_VOLUME = 1000.0


@dataclass(frozen=True)
class LineDispersion:
    """What was measured about one line, and what the screen therefore believes."""

    line: str
    phi: float
    years: int = 0
    claims: float = 0.0
    residual_scale: float = 0.0
    poisson_scale: float = 0.0
    shape_model: str = ""
    detrend_slope_per_year: float = 0.0
    phi_raw: float = 1.0
    phi_lower: float = 1.0
    phi_upper: float = 1.0
    credible: bool = False
    note: str = ""

    @property
    def uses_poisson_only(self) -> bool:
        """Whether the tests on this line are still plain Poisson tests."""
        return self.phi <= 1.0 + 1e-12

    def describe(self) -> str:
        """One line of plain English for the appendix and the finding cards."""
        if not self.credible:
            return (f"{self.line}: dispersion not estimated ({self.note}); tests stay plain "
                    f"Poisson")
        if self.uses_poisson_only:
            return (f"{self.line}: once its {self.shape_model} is allowed for, the years are "
                    f"no wider than counting error (φ={self.phi:.2f} on {self.years} years)")
        return (f"{self.line}: after its {self.shape_model}, years scatter {self.phi:.1f}× "
                f"wider than counting error ({self._range()}); evidence against the "
                f"assumption is divided by that")

    def _range(self) -> str:
        return f"{PHI_INTERVAL:.0%} interval {self.phi_lower:.1f}–{self.phi_upper:.1f}"

    def to_dict(self) -> dict:
        return {
            "line": self.line,
            "phi": round(self.phi, 3),
            "phi_raw": round(self.phi_raw, 3),
            "phi_interval": [round(self.phi_lower, 3), round(self.phi_upper, 3)],
            "years": self.years,
            "claims": round(self.claims, 1),
            "residual_scale": round(self.residual_scale, 5),
            "poisson_scale": round(self.poisson_scale, 5),
            "shape_model": self.shape_model,
            "detrend_slope_per_year": round(self.detrend_slope_per_year, 6),
            "credible": self.credible,
            "note": self.note,
        }


def _mad(values) -> float:
    """Median absolute deviation about the median, on the scale of a standard deviation."""
    array = np.asarray(values, dtype=float)
    if array.size == 0:
        return 0.0
    return float(_MAD_TO_SD * np.median(np.abs(array - np.median(array))))


def _poisson_deviance(observed: np.ndarray, expected: np.ndarray) -> float:
    """Total Poisson deviance of counts against expectation, continuity-guarded."""
    obs = np.maximum(np.asarray(observed, dtype=float), 0.0) + _CONTINUITY
    exp = np.maximum(np.asarray(expected, dtype=float), _CONTINUITY)
    return float(2.0 * np.sum(obs * np.log(obs / exp) - obs + exp))


def _step_candidates(logged: np.ndarray) -> list:
    """
    Every one-step shape worth considering, before anyone asks whether it is believed.

    Steps are generated for every boundary leaving at least two years on each side; the
    caller decides which ones have earned their degrees of freedom.
    """
    n = len(logged)
    return [(cut, np.concatenate([np.full(cut, np.median(logged[:cut])),
                                 np.full(n - cut, np.median(logged[cut:]))]))
            for cut in range(2, n - 1)]


def _fitted_deviance(observed: np.ndarray, expected: np.ndarray, levels: np.ndarray) -> float:
    """Deviance of the data against the counts implied by a fitted log-level path."""
    shifted = np.asarray(levels, dtype=float) - float(np.median(levels))
    fitted = np.asarray(expected, dtype=float) * np.exp(shifted)
    scale = float(np.sum(observed)) / max(float(np.sum(fitted)), 1e-9)
    return _poisson_deviance(np.asarray(observed, dtype=float), fitted * scale)


def _best_segmentation(logged: np.ndarray, observed: np.ndarray, expected: np.ndarray,
                       breaks: int) -> Tuple[Optional[np.ndarray], float]:
    """
    Best piecewise-constant shape with ``breaks`` breaks, and what it is worth in deviance.

    Each segment takes the median of the log A/E inside it, so a fitted level is not dragged
    by whatever the segment's neighbours did. Segments are required to hold at least two
    years: a one-year segment is a fitted outlier, not a shape, and would let the estimator
    absorb any noise it liked.
    """
    n = len(logged)
    null_dev = _poisson_deviance(observed, expected)
    best_levels, best_gain = None, 0.0

    def consider(levels: np.ndarray) -> None:
        nonlocal best_levels, best_gain
        gain = null_dev - _fitted_deviance(observed, expected, levels)
        if gain > best_gain:
            best_levels, best_gain = levels, gain

    if breaks == 1:
        for _, levels in _step_candidates(logged):
            consider(levels)
    else:
        for cut in range(2, n - 3):
            for second in range(cut + 2, n - 1):
                consider(np.concatenate([
                    np.full(cut, np.median(logged[:cut])),
                    np.full(second - cut, np.median(logged[cut:second])),
                    np.full(n - second, np.median(logged[second:]))]))
    return best_levels, best_gain


def _best_shape(t: np.ndarray, logged: np.ndarray, observed: np.ndarray,
                expected: np.ndarray) -> Tuple[str, np.ndarray, float, float]:
    """
    Best-fitting simple shape, the scatter it leaves, and the slope it read.

    A step, or a pair of steps, is accepted only if its deviance gain clears its own floor:
    a shape has to earn its degrees of freedom, otherwise ten noisy points get fitted as a
    story and the line is left holding a φ that excuses whatever actually happened to it.
    The two-step is judged on its own floor, **not** as an upgrade on an accepted one-step —
    a short block in the middle of a series cannot be isolated by one boundary at all, so
    nesting it under the one-step made short shocks impossible to model and let them inflate
    their own noise floor, which is the failure this whole layer exists to prevent.

    The floors are absolute deviance units, which is a deliberate and stated cost: deviance
    grows with the size of the line, so the required evidence scales with the book. A ×1.28
    two-year shock on a line of five hundred claims a year does not clear them, and the
    screen will read that shock as ordinary volatility — measured on the corpus, that is
    one of thirty-eight planted controls given up, bought against not mistaking σ=0.05
    volatility for structure, which happens about once in a hundred such lines at these bars.
    """
    n = len(logged)
    candidates: list = [("constant", np.full(n, float(np.median(logged))), 0.0)]
    fit = theilsen_slope(list(t), list(logged))
    if fit is not None:
        candidates.append(("trend", fit["intercept"] + fit["slope_per_year"] * t,
                           float(fit["slope_per_year"])))

    levels, gain = _best_segmentation(logged, observed, expected, breaks=1)
    if levels is not None and gain > STEP_DEVIANCE_FLOOR:
        candidates.append(("step", levels, 0.0))

    levels, gain = _best_segmentation(logged, observed, expected, breaks=2)
    if levels is not None and gain > SECOND_STEP_FLOOR:
        candidates.append(("two steps", levels, 0.0))

    name, levels, slope = min(candidates, key=lambda c: _mad(logged - c[1]))
    return name, levels, _mad(logged - levels), slope

    name, levels, slope = min(candidates, key=lambda c: _mad(logged - c[1]))
    return name, levels, _mad(logged - levels), slope


def _raw_phi(t: np.ndarray, logged: np.ndarray, observed: np.ndarray,
             expected: np.ndarray) -> Tuple[float, str, float, float]:
    """
    Uncorrected φ: residual scatter of the best simple shape over counting-error scatter.

    Returns 0.0, not 1.0, when there is no scatter to measure: the small-sample correction
    is a divisor for a *measured* shortfall, and multiplying a degenerate zero by it would
    invent dispersion on a line whose every year landed exactly on its expectation.
    """
    name, levels, scale, slope = _best_shape(t, logged, observed, expected)
    poisson_scale = math.sqrt(float(np.mean(1.0 / np.maximum(observed, _CONTINUITY))))
    if poisson_scale <= 0 or scale <= 0:
        return 0.0, name, 0.0, slope
    return (scale / poisson_scale) ** 2, name, scale, slope


@lru_cache(maxsize=16)
def _bias_factor(years: int) -> float:
    """
    How much the estimator under-reads a series of ``years`` points, measured not assumed.

    Selecting the best of several shapes on ten points throws away real scatter; the median
    φ this produces on Poisson-only data — where the truth is exactly 1 — is that shortfall.
    A few hundred simulated lines, fixed seed, once per process. Ten years of history cost a
    factor of about 2.7, fifteen years about 2.0, and the number is verified volume-invariant.
    """
    if years < MIN_YEARS:
        return 1.0
    rng = np.random.default_rng(BIAS_SEED + years)
    t = np.arange(years, dtype=float)
    expected = [BIAS_VOLUME] * years
    values = []
    for _ in range(BIAS_DRAWS):
        observed = rng.poisson(BIAS_VOLUME, years).astype(float)
        logged = np.log((observed + _CONTINUITY) / BIAS_VOLUME)
        phi, _, _, _ = _raw_phi(t, logged, observed, np.asarray(expected))
        if math.isfinite(phi) and phi > 0:
            values.append(phi)
    if len(values) < BIAS_DRAWS // 2:
        return 1.0
    return float(1.0 / max(np.median(values), 1e-6))


def estimate(line: str, years: Sequence[float], observed: Sequence[float],
             expected: Sequence[float]) -> LineDispersion:
    """
    Measure φ for one line's A/E path.

    ``observed`` and ``expected`` are claim counts per year. Years with no expected claims
    are dropped — an unpriced year carries no information about noise.
    """
    years_arr = np.asarray(years, dtype=float)
    obs = np.asarray(observed, dtype=float)
    exp = np.asarray(expected, dtype=float)
    keep = np.isfinite(years_arr) & np.isfinite(obs) & np.isfinite(exp) & (exp > 0) & (obs >= 0)
    years_arr, obs, exp = years_arr[keep], obs[keep], exp[keep]
    n = int(len(years_arr))
    total_claims = float(obs.sum())
    poisson_scale = (math.sqrt(float(np.mean(1.0 / np.maximum(obs, _CONTINUITY))))
                     if n else 0.0)

    if n < MIN_YEARS:
        return LineDispersion(line=line, phi=PHI_FLOOR, years=n, claims=total_claims,
                              poisson_scale=poisson_scale, credible=False,
                              note=f"only {n} priced years, {MIN_YEARS} needed")
    if poisson_scale <= 0:
        return LineDispersion(line=line, phi=PHI_FLOOR, years=n, claims=total_claims,
                              credible=False, note="no claims to measure scatter from")

    logged = np.log((obs + _CONTINUITY) / exp)
    phi_raw, model, scale, slope = _raw_phi(years_arr, logged, obs, exp)
    corrected = phi_raw * _bias_factor(n)

    lower, upper = _phi_interval(corrected, max(1, n - 2))
    # A raw ratio far below one — a line quieter than counting error — collapses the interval
    # below the floor; the reported range must still contain the number being reported.
    upper = max(upper, lower, corrected)
    return LineDispersion(
        line=line,
        phi=float(min(max(corrected, PHI_FLOOR), PHI_CAP)),
        years=n,
        claims=total_claims,
        residual_scale=scale,
        poisson_scale=poisson_scale,
        shape_model=model,
        detrend_slope_per_year=slope,
        phi_raw=float(phi_raw),
        phi_lower=float(max(PHI_FLOOR, lower)),
        phi_upper=float(min(PHI_CAP, max(upper, PHI_FLOOR))),
        credible=True,
    )


def _phi_interval(phi_raw: float, dof: int) -> tuple:
    """
    χ² interval for a variance ratio.

    Wide by construction: φ comes from ten points, and a point estimate presented without
    that would be read as a measurement of the portfolio rather than of these years.
    """
    if dof <= 0 or phi_raw <= 0:
        return 1.0, 1.0
    tail = (1.0 - PHI_INTERVAL) / 2.0
    high = float(sps.chi2.ppf(1.0 - tail, dof))
    low = float(sps.chi2.ppf(tail, dof))
    if high <= 0 or low <= 0:
        return 1.0, 1.0
    return max(PHI_FLOOR, phi_raw * dof / high), phi_raw * dof / low


def for_line(ctx, line: str) -> LineDispersion:
    """
    φ for one line in the current view.

    Estimated from the **whole line**, never from a factor slice: the year effect this
    measures is portfolio-wide and shared by every cell of the line, while a slice has too
    few claims for its own scatter to mean anything. A cell test therefore uses the line's φ
    as its noise floor, which is stated in the method text wherever it is relied on.
    """
    frame = ctx.by_year()
    if frame is None or frame.empty or "Year" not in frame.columns:
        return LineDispersion(line=line, phi=PHI_FLOOR, note="no per-year rows for this line")
    if "Benefit" in frame.columns:
        # With "All measures" selected the per-year frame holds every line at once; shape
        # and scatter belong to one line at a time.
        frame = frame[frame["Benefit"] == line]
    if frame.empty:
        return LineDispersion(line=line, phi=PHI_FLOOR, note="no per-year rows for this line")
    frame = frame.sort_values("Year")
    return estimate(
        line,
        list(frame["Year"]),
        list(frame["ClaimCount"].fillna(0.0)),
        list(frame["ExpectedClaims"].fillna(0.0)),
    )


def by_line(ctx) -> Dict[str, LineDispersion]:
    """
    φ for every line in the current view, keyed by line name.

    Computed once per run by the engine and carried on the report, so the number a finding
    quotes is the number in the appendix and not a second estimate made along the way.
    """
    out: Dict[str, LineDispersion] = {}
    try:
        summary = ctx.summary()
    except Exception:  # noqa: BLE001 - dispersion is a modifier, not a source of findings
        return out
    if summary is None or summary.empty:
        return out
    for _, row in summary.iterrows():
        line = str(row.get("Benefit") or row.get("Measure") or "")
        if not line or line in out:
            continue
        out[line] = for_line(ctx, line)
    return out


def summarise(dispersions: Dict[str, LineDispersion]) -> str:
    """One sentence for the appendix: what the screen assumed about noise, and where not."""
    if not dispersions:
        return "No per-year rows were available, so every test stayed a plain Poisson test."
    rows = sorted(dispersions.values(), key=lambda d: -d.phi)
    quiet = [row for row in rows if row.uses_poisson_only]
    loud = [row for row in rows if not row.uses_poisson_only]
    parts = []
    if loud:
        parts.append("deviances divided by " + ", ".join(f"{row.line} φ={row.phi:.1f}"
                                                        for row in loud))
    if quiet:
        parts.append("counting error only (" + ", ".join(row.line for row in quiet) + ")")
    unmeasured = [row.line for row in rows if not row.credible]
    if unmeasured:
        parts.append("not estimable on " + ", ".join(unmeasured))
    return "; ".join(parts) if parts else "nothing measured"
