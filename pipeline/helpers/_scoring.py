"""
_scoring.py — Credibility, A/E intervals and goodness-of-fit for experience analysis.

These are vectorised: an experience study evaluates a few thousand cells per benefit
across four benefits and several dimensions, which the previous row-wise helpers made
painful. They also fix two behaviours that produced misleading numbers: a cell with no
observed claims had its upper interval bound zeroed away, and a 0-over-0 cell reported
an A/E of exactly 0.000, which reads as perfectly credible favourable experience rather
than as an uninformative cell. Both now return NaN.

Used by:
- transform_01_incidence.py (credibility on rate tables)
- transform_03_experience.py (A/E ratios, intervals, chi-squared)
- transform_04_assumptions.py (credibility-weighted assumptions)
"""

import numpy as np
import pandas as pd
from typing import Optional

from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)


def oe_table_with_ci(
    observed,
    expected,
    confidence: float = 0.95,
) -> pd.DataFrame:
    """
    Vectorised A/E ratios with Byar's Poisson confidence interval.

    Parameters
    ----------
    observed : array-like
        Observed claim counts per cell.
    expected : array-like
        Expected claim counts per cell.
    confidence : float
        Interval level.

    Returns
    -------
    pandas.DataFrame
        AERatio, LowerCI, UpperCI, with NaN wherever expected is not positive.
    """
    from scipy import stats

    obs = pd.to_numeric(pd.Series(observed), errors="coerce").to_numpy(dtype=float)
    exp = pd.to_numeric(pd.Series(expected), errors="coerce").to_numpy(dtype=float)

    alpha = 1.0 - float(confidence)
    z = float(stats.norm.ppf(1.0 - alpha / 2.0))
    usable = np.isfinite(obs) & np.isfinite(exp) & (exp > 0)

    safe_exp = np.where(usable, exp, np.nan)
    ratio = np.where(usable, obs / safe_exp, np.nan)

    with np.errstate(divide="ignore", invalid="ignore"):
        lower_term = np.where(
            obs > 0,
            obs * (1.0 - 1.0 / (9.0 * np.maximum(obs, 1e-9)) - z / (3.0 * np.sqrt(np.maximum(obs, 1e-9)))) ** 3,
            0.0,
        )
        # The (observed + 1) form is defined at zero claims and gives the one-sided
        # upper bound, which is the informative end of a sparse cell.
        upper_term = (obs + 1.0) * (
            1.0 - 1.0 / (9.0 * (obs + 1.0)) + z / (3.0 * np.sqrt(obs + 1.0))
        ) ** 3

    return pd.DataFrame({
        "AERatio": ratio,
        "LowerCI": np.where(usable, lower_term / safe_exp, np.nan),
        "UpperCI": np.where(usable, upper_term / safe_exp, np.nan),
    })


def credibility_z(exposure, full_credibility_threshold: float = 1082.41) -> np.ndarray:
    """
    Vectorised limited-fluctuation credibility, Z = min(n / n_full, 1).

    Parameters
    ----------
    exposure : array-like
        Observed claim counts per cell. This is a claim-count formula — n_full is
        (z/k)^2 — so feeding it policy-years against a count-based threshold is a units
        error, which is what the previous call sites did.
    full_credibility_threshold : float
        Claim count needed for Z = 1.0. The default 1082.41 is (1.96/0.05)^2: full
        credibility to within 5% at 95% confidence.

    Returns
    -------
    numpy.ndarray
        Credibility factors in [0, 1].
    """
    values = pd.to_numeric(pd.Series(exposure), errors="coerce").to_numpy(dtype=float)
    threshold = float(full_credibility_threshold) if full_credibility_threshold else 1082.41
    return np.clip(values / threshold, 0.0, 1.0)


def credibility_weighted_ae(observed, expected, credibility) -> np.ndarray:
    """
    Blend an observed A/E toward benchmark parity by its credibility.

    ``Z * (observed / expected) + (1 - Z)``: a fully credible cell books at its own
    experience, an incredible one stays at the benchmark rather than chasing noise.

    Parameters
    ----------
    observed : array-like
        Observed claim counts.
    expected : array-like
        Expected claim counts from the benchmark.
    credibility : array-like
        Z factors in [0, 1].

    Returns
    -------
    numpy.ndarray
        Weighted A/E ratios; NaN where expected is not positive.
    """
    obs = pd.to_numeric(pd.Series(observed), errors="coerce").to_numpy(dtype=float)
    exp = pd.to_numeric(pd.Series(expected), errors="coerce").to_numpy(dtype=float)
    z = pd.to_numeric(pd.Series(credibility), errors="coerce").fillna(0.0).to_numpy(dtype=float)
    usable = np.isfinite(obs) & np.isfinite(exp) & (exp > 0)
    oe = np.where(usable, obs / np.where(usable, exp, np.nan), np.nan)
    return z * oe + (1.0 - z)


def chi_squared_from_counts(observed, expected) -> dict:
    """
    Chi-squared goodness of fit on claim counts.

    Takes counts directly rather than back-deriving rates from a display table, which
    is how the previous version ended up testing the book against itself.

    Parameters
    ----------
    observed : array-like
        Observed claim counts per cell.
    expected : array-like
        Expected claim counts per cell. Cells with no positive expectation are
        excluded, since they contribute nothing but would distort the statistic.

    Returns
    -------
    dict
        ChiSquared, PValue, DegreesOfFreedom, CellsUsed, CellsExcluded.
    """
    from scipy import stats

    obs = pd.to_numeric(pd.Series(observed), errors="coerce").to_numpy(dtype=float)
    exp = pd.to_numeric(pd.Series(expected), errors="coerce").to_numpy(dtype=float)
    usable = np.isfinite(obs) & np.isfinite(exp) & (exp > 0)

    n_used = int(usable.sum())
    if n_used < 2:
        return {
            "ChiSquared": np.nan, "PValue": np.nan, "DegreesOfFreedom": max(n_used - 1, 0),
            "CellsUsed": n_used, "CellsExcluded": int(len(obs) - n_used),
        }

    o, e = obs[usable], exp[usable]
    chi2 = float(((o - e) ** 2 / e).sum())
    dof = n_used - 1
    return {
        "ChiSquared": round(chi2, 2),
        # The survival function, not ``1 - cdf``: with thousands of degrees of freedom a
        # strongly rejected null gives a cdf that rounds to exactly 1.0, so subtracting
        # it yields 0.0 — an outcome that cannot occur, and one that reads as the most
        # extreme rejection possible while actually being unquantified. ``sf`` evaluates
        # the upper tail directly and returns the true 2e-58 rather than 0.
        "PValue": float(stats.chi2.sf(chi2, dof)),
        "DegreesOfFreedom": dof,
        "CellsUsed": n_used,
        "CellsExcluded": int(len(obs) - n_used),
    }


def df_to_markdown(df: pd.DataFrame, title: Optional[str] = None) -> str:
    """
    Convert a DataFrame to a markdown table.

    Parameters
    ----------
    df : pandas.DataFrame
        Input DataFrame
    title : str, optional
        Table title

    Returns
    -------
    str
        Markdown formatted table
    """
    lines = []
    if title:
        lines.append(f"### {title}")
        lines.append("")

    lines.append(df.to_markdown(index=False))
    lines.append("")
    return "\n".join(lines)
