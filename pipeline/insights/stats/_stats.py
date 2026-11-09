"""
_stats.py — Statistical toolbox for the detectors.

Five tests cover almost everything an experience investigation needs, and each is
here rather than inline for two reasons: an actuarial reviewer will want to check the
formula once, not nine times, and a shared implementation is what makes the LLM layer
honest — every number it quotes traces to one of these.

Conventions used throughout:

* Rates are expressed as an A/E ratio, i.e. ``observed / expected`` with the expected
  claim count as the Poisson offset. Testing "is this cell off 1.0" is therefore a
  one-sample Poisson question, and comparing two cells is a two-rate question.
* Deviance, not chi-square of ratios. ``2[O ln(O/E) - O + E]`` keeps the correct
  variance structure for counts and degrades gracefully at zero.
* Dispersion before significance. The deviance tests take a ``phi``: the line's measured
  year-to-year scatter over counting error, from ``_dispersion``. Claim counts on a real
  book are not independent draws around the assumption — a treaty, a claims initiative, a
  re-underwritten cohort or a catastrophe moves whole years together, and nothing in the
  expected basis knows that happened — so raw deviance overstates the evidence, and the
  quasi-Poisson divisor is how this package says so. It is floored at 1, so it can only
  ever make the screen quieter, never louder.
* Robust where a small local sample would otherwise mislead: trends use Theil–Sen and
  Mann–Kendall rather than OLS on ratios, which a single fat year can flip. Rank tests are
  left undivided: dispersion inflates variance, not the ordering of the years, so scaling
  a Mann–Kendall statistic would be arithmetic without a referent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

import numpy as np
from scipy import stats as sps


@dataclass(frozen=True)
class TwoRateResult:
    """Outcome of comparing two Poisson rates (two windows, two levels, two periods)."""

    ratio: float          # (rate_a / rate_b)
    chi_squared: float
    p_value: float
    adequate: bool


#: A finding is promoted to MATERIAL when it clears α divided by this. One constant for
#: every detector: "material" has to mean the same thing in the ninth detector as in the
#: first, or the severity column is decoration.
MATERIAL_ALPHA_DIVISOR = 10.0


def alpha_for(confidence: float) -> float:
    """
    Significance level implied by a confidence level, through the shared guard.

    Detectors used to write ``1.0 - ctx.confidence`` inline. That is correct arithmetic
    and it failed anyway, because nothing checked that the confidence level was a
    confidence level: a widget bug fed 0.01 in, α came out as 0.99, and every p-value
    under 0.99 read as significant. Routing every α through here makes that impossible
    to repeat without the guard logging it.
    """
    from pipeline.helpers._cache import validate_confidence_level

    return 1.0 - validate_confidence_level(confidence)


def material_level(alpha: float) -> float:
    """The stricter threshold a MATERIAL finding must clear."""
    return alpha / MATERIAL_ALPHA_DIVISOR


def interval_agrees_with_test(lower: float, upper: float, p_value: float, alpha: float):
    """
    Whether the interval and the p-value tell the same story.

    A confidence interval at level 1 − α excludes the null exactly when the two-sided
    test rejects at α. If they disagree, one of them was computed wrongly, and the wrong
    one is not knowable from here — so this returns ``False`` and the caller must not
    claim significance on the strength of either. Returns ``None`` when the interval is
    unusable, which is a different statement from disagreement.
    """
    try:
        low, high = float(lower), float(upper)
    except (TypeError, ValueError):
        return None
    if low != low or high != high or low <= 0.0 or high < low:
        return None
    excludes = not (low <= 1.0 <= high)
    rejects = p_value < alpha
    return bool(excludes == rejects)


def leave_one_out(years: Sequence, claims: Sequence, expected: Sequence, alpha: float, p_of) -> dict:
    """
    Does the verdict survive deleting one year? Recomputes the same test, once per year.

    This is the only honest answer to "is this real or is it one bad year". A finding that
    disappears when a single year is removed is a finding about that year, and a reviewer
    deserves to be told that without having to redo the arithmetic.

    Parameters
    ----------
    years, claims, expected : sequences
        Aligned per-year rows, same order, no filtering applied.
    alpha : float
        Level the verdict is judged at.
    p_of : callable
        ``p_of(claims, expected) -> p_value`` for the statistic being tested, so this
        works for a Poisson test, a deviance test or a rank test alike.

    Returns
    -------
    dict
        ``baseline_p``, ``sensitive_years`` (years whose removal flips the verdict),
        ``worst_p`` and ``worst_year`` (the deletion that moves the p-value furthest),
        and ``years_tested``. Empty dict when there is nothing to leave out.
    """
    n = min(len(years), len(claims), len(expected))
    if n < 4:
        return {}
    c = [float(x) for x in claims[:n]]
    e = [float(x) for x in expected[:n]]
    baseline = float(p_of(c, e))
    sensitive = []
    worst_p, worst_year, worst_shift = baseline, None, 0.0
    for i in range(n):
        rest_c = c[:i] + c[i + 1:]
        rest_e = e[:i] + e[i + 1:]
        try:
            p_i = float(p_of(rest_c, rest_e))
        except (ValueError, ZeroDivisionError, FloatingPointError):
            continue
        if (p_i < alpha) != (baseline < alpha):
            sensitive.append(int(years[i]))
        shift = abs(p_i - baseline)
        if shift > worst_shift:
            worst_shift, worst_p, worst_year = shift, p_i, int(years[i])
    return {
        "baseline_p": round(baseline, 6),
        "sensitive_years": sensitive,
        "worst_p": round(worst_p, 6),
        "worst_year": worst_year,
        "years_tested": n,
    }


def poisson_deviance(observed: float, expected: float) -> float:
    """
    Poisson deviance contribution of one cell: ``2[O ln(O/E) - O + E]``.

    Zero observed counts contribute ``2E``, the correct limit, and a zero-expected
    cell contributes nothing rather than NaN.
    """
    observed = float(observed)
    expected = float(expected)
    if expected <= 0 or observed < 0:
        return 0.0
    if observed == 0:
        return 2.0 * expected
    return float(2.0 * (observed * math.log(observed / expected) - observed + expected))


def tight_p(p_value) -> Optional[float]:
    """
    A p-value that still says something when it is overwhelming.

    Rounding to six decimals turns 1e-37 into 0.0. Zero is the worst possible figure to put in a
    ledger a model quotes from: it reads as "no evidence at all" to a reader skimming the column,
    and as the exact statement "p = 0" to a model, which no test here can support. Below 1e-6 the
    exponent is the figure — it is what the card prints and therefore the only version a quote is
    allowed to use.
    """
    if p_value is None:
        return None
    try:
        number = float(p_value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    if number < 0.0:
        return 0.0
    return round(number, 6) if number >= 1e-6 else float(f"{number:.3e}")


def one_sample_test(observed: float, expected: float, phi: float = 1.0) -> Tuple[float, float]:
    """
    Deviance test of ``H0: A/E = 1`` for a single cell. Returns (chi2, p).

    ``phi`` is the line's measured dispersion: a quasi-Poisson correction dividing the
    deviance by the factor by which the line's years actually scatter compared with
    counting error. The returned statistic is the corrected one, because that is the one
    the p-value came from — printing the raw deviance next to a corrected p-value would
    be a number that cannot be reproduced from the two beside it.
    """
    chi2 = poisson_deviance(observed, expected) / max(1.0, float(phi))
    return chi2, _survival_chi2(chi2, 1)


def two_rate_test(obs_a: float, exp_a: float, obs_b: float, exp_b: float,
                  phi: float = 1.0) -> TwoRateResult:
    """
    Compare two A/E ratios as a two-rate Poisson test.

    ``ratio`` is ``(O_a/E_a) / (O_b/E_b)``. Degenerate inputs (no expected exposure on
    either side) come back ``adequate=False`` so callers suppress the finding instead
    of reporting a divide-by-zero artefact as a discovery. ``phi`` divides the deviance
    the same way as :func:`one_sample_test`; both windows sit on one line, so they share
    the line's dispersion.
    """
    if exp_a <= 0 or exp_b <= 0 or (obs_a + obs_b) <= 0:
        return TwoRateResult(ratio=float("nan"), chi_squared=0.0, p_value=1.0, adequate=False)

    pooled_expected = exp_a + exp_b
    pooled_rate = (obs_a + obs_b) / pooled_expected
    fitted_a = pooled_rate * exp_a
    fitted_b = pooled_rate * exp_b
    chi2 = (poisson_deviance(obs_a, fitted_a) + poisson_deviance(obs_b, fitted_b)) \
        / max(1.0, float(phi))
    ratio = (obs_a / exp_a) / (obs_b / exp_b)
    return TwoRateResult(
        ratio=float(ratio), chi_squared=float(chi2), p_value=_survival_chi2(chi2, 1), adequate=True
    )


def _level_path_deviance(observed: np.ndarray, expected: np.ndarray,
                         levels: np.ndarray) -> float:
    """
    Residual deviance of the data around a fitted level per year.

    This is the thing that has to be summed year by year. Aggregating a segment to its two
    totals and asking for the deviance around those totals returns exactly zero — the fit is
    the total — which is how the break test below once compared two models that could not be
    told apart, and reported any year at all as the break.
    """
    total = 0.0
    for o, e, level in zip(observed, expected, levels):
        fitted = float(e) * float(level)
        total += poisson_deviance(o, fitted) if fitted > 0 else 0.0
    return float(total)


def best_single_changepoint(years: Sequence[int], observed: Sequence[float],
                            expected: Sequence[float], min_years: int = 2,
                            phi: float = 1.0) -> Optional[dict]:
    """
    Best single break point in a year series, by Poisson likelihood ratio.

    For each candidate split the model fits one A/E before and another after; the statistic is
    the fall in residual deviance against the single-level fit, tested on 1 degree of freedom.
    Both models' deviances are summed over years, because a two-level model has two parameters
    and ten years of data, not two data points: the segments' totals match by construction,
    their years do not, and it is the years that say whether a break is anywhere in particular.

    ``phi`` divides the improvement before it is turned into a p-value, so a break has to be
    larger than the line's ordinary year-to-year movement, not merely larger than counting
    error. The break *position* is unaffected: scaling by a constant cannot reorder the
    candidates, so dispersion changes how loudly the screen reports a break, never which year
    it blames. Note that even a correctly computed break was searched for, so the χ²₁ p-value
    below is optimistic; the calibrated floor in ``_calibration`` is what grades it now.

    Returns None when the series is too short to split.
    """
    n = len(years)
    if n < 2 * min_years:
        return None

    observed = np.asarray(observed, dtype=float)
    expected = np.asarray(expected, dtype=float)
    keep = expected > 0
    if int(keep.sum()) < 2 * min_years:
        return None
    years = list(np.asarray(years)[keep])
    observed, expected = observed[keep], expected[keep]
    n = len(years)

    overall = observed.sum() / expected.sum()
    null_dev = _level_path_deviance(observed, expected, np.full(n, overall))

    best = None
    for split in range(min_years, n - min_years + 1):
        pre_obs, pre_exp = observed[:split].sum(), expected[:split].sum()
        post_obs, post_exp = observed[split:].sum(), expected[split:].sum()
        if pre_exp <= 0 or post_exp <= 0:
            continue
        levels = np.concatenate([
            np.full(split, pre_obs / pre_exp),
            np.full(n - split, post_obs / post_exp),
        ])
        alt_dev = _level_path_deviance(observed, expected, levels)
        improvement = max(0.0, null_dev - alt_dev)
        if best is None or improvement > best["deviance_improvement"]:
            best = {
                "split_index": split,
                "break_year": int(years[split]) if split < n else int(years[-1]),
                "last_year_before": int(years[split - 1]),
                "ae_before": float(pre_obs / pre_exp),
                "ae_after": float(post_obs / post_exp),
                "claims_before": float(pre_obs),
                "expected_before": float(pre_exp),
                "claims_after": float(post_obs),
                "expected_after": float(post_exp),
                "deviance_single_level": float(null_dev),
                "deviance_two_levels": float(alt_dev),
                "deviance_improvement": float(improvement),
                "p_value": _survival_chi2(improvement / max(1.0, float(phi)), 1),
            }
    if best is None:
        return None
    best["overall_ae"] = float(overall)
    best["ratio_shift"] = float(best["ae_after"] / best["ae_before"]) if best["ae_before"] else float("nan")
    return best


def theilsen_slope(years: Sequence[float], values: Sequence[float]) -> Optional[dict]:
    """
    Robust slope per year with a distribution-free interval.

    Used instead of least squares because an A/E path over eight to twelve years is
    one fat year away from a reversed OLS gradient.
    """
    x = np.asarray(years, dtype=float)
    y = np.asarray(values, dtype=float)
    mask = np.isfinite(x) & np.isfinite(y)
    if int(mask.sum()) < 3:
        return None
    x, y = x[mask], y[mask]
    try:
        slope, intercept, lower, upper = sps.theilslopes(y, x)
    except Exception:  # noqa: BLE001 - degenerate samples occasionally raise
        return None
    span = float(x.max() - x.min())
    return {
        "slope_per_year": float(slope),
        "intercept": float(intercept),
        "slope_lower": float(lower),
        "slope_upper": float(upper),
        "total_change": float(slope * span),
        "years": int(len(x)),
    }


def mann_kendall(values: Sequence[float]) -> Optional[dict]:
    """
    Mann–Kendall trend test with the tie-corrected normal approximation.

    Non-parametric, so the statistic does not assume the A/E path is linear or the
    residuals normal — both of which a claim series routinely violates.
    """
    y = np.asarray([v for v in values if np.isfinite(v)], dtype=float)
    n = len(y)
    if n < 4:
        return None

    s = 0
    for i in range(n - 1):
        diffs = y[i + 1:] - y[i]
        s += int(np.sum(np.sign(diffs)))

    _, counts = np.unique(y, return_counts=True)
    tie_term = float(np.sum(counts ** 3 - counts))
    var_s = (n * (n - 1) * (2 * n + 5) - tie_term / 2.0) / 18.0
    if var_s <= 0:
        return None

    z = (s - 1) / math.sqrt(var_s) if s > 0 else ((s + 1) / math.sqrt(var_s) if s < 0 else 0.0)
    p = 2.0 * float(sps.norm.sf(abs(z)))
    tau = s / (0.5 * n * (n - 1))
    return {"s": int(s), "tau": float(tau), "z": float(z), "p_value": float(min(1.0, p)), "n": int(n)}


def gini(values: Sequence[float]) -> float:
    """
    Gini coefficient of a non-negative vector — how concentrated the excess is.

    0 is spread evenly across levels, approaching 1 is one level carrying everything.
    """
    array = np.asarray([max(0.0, float(v)) for v in values], dtype=float)
    array = array[np.isfinite(array)]
    n = len(array)
    if n < 2 or float(array.sum()) <= 0:
        return 0.0
    ordered = np.sort(array)
    ranks = np.arange(1, n + 1)
    return float((2.0 * float(np.sum(ranks * ordered)) / (n * float(array.sum()))) - (n + 1.0) / n)


def top_share(values: Sequence[float], count: int) -> float:
    """Share of the total held by the largest ``count`` values."""
    array = np.sort(np.asarray([max(0.0, float(v)) for v in values], dtype=float))[::-1]
    total = float(array.sum())
    if total <= 0 or array.size == 0:
        return 0.0
    return float(array[: max(1, count)].sum() / total)


def dispersion_widened_interval(ratio: float, lower: float, upper: float,
                                phi: float = 1.0) -> Tuple[float, float]:
    """
    Widen a counting-error interval to the scale the tests are judged at.

    A Byar interval says how precisely the *counting* pins the ratio. If the line's years
    move φ times as much as counting alone allows, that interval is a false promise of
    precision, and it contradicts the dispersion-corrected test sitting beside it — which
    is exactly the disagreement :func:`interval_agrees_with_test` exists to catch. So the
    interval is stretched about the point estimate on the log scale, where A/E intervals
    live: the log half-widths are multiplied by √φ, the factor by which the standard error
    grows.

    Returns the input untouched when φ ≤ 1 or any piece is unusable, so a caller never
    trades a real interval for a NaN.
    """
    try:
        point, low, high = float(ratio), float(lower), float(upper)
    except (TypeError, ValueError):
        return lower, upper
    if not (math.isfinite(point) and math.isfinite(low) and math.isfinite(high)):
        return lower, upper
    if point <= 0 or low <= 0 or high <= 0 or low > point or high < point:
        return lower, upper
    stretch = math.sqrt(max(1.0, float(phi)))
    if stretch <= 1.0:
        return low, high
    centre = math.log(point)
    return math.exp(centre + stretch * (math.log(low) - centre)), \
        math.exp(centre + stretch * (math.log(high) - centre))


def ci_excludes_parity(lower: float, upper: float, parity: float = 1.0) -> Optional[bool]:
    """
    ``True``/``False`` when the interval rules parity in or out, ``None`` when the
    interval is unusable so the caller reports "not measurable" instead of "no signal".
    """
    try:
        lower, upper = float(lower), float(upper)
    except (TypeError, ValueError):
        return None
    if not (np.isfinite(lower) and np.isfinite(upper)):
        return None
    return bool(upper < parity or lower > parity)


def _survival_chi2(chi2: float, dof: int) -> float:
    if chi2 <= 0 or dof <= 0:
        return 1.0
    return float(min(1.0, max(0.0, sps.chi2.sf(chi2, dof))))
