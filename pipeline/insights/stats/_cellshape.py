"""
_cellshape.py — whether the *shape* of the experience matches the assumption, tested inside years.

The cell-level goodness-of-fit this screen used to read back was wrong in two ways, and the
shipped book showed both without any prompt. It pools ~6,200 priced cells
(Age × Gender × Occupation × Year) and asks one question of the whole pile:

**1. It pooled years into the statistic.** A whole-year movement — the thing the level and shape
detectors already claim — inflates a pooled cell χ², because the expectation is not free to
follow the year it is in. Conditioning on year means: within each year, let the expectation
scale to that year's own total, and then ask whether the *spread across factors* matches. The
year-level movement is no longer evidence, because it is somebody else's claim.

**2. The cells are mostly empty.** Of Death's 6,229 cells — the line that was generated
untouched, with nothing planted anywhere on it — **76% have less than one expected claim**. For
a cell holding 0 claims against an expected 0.8, Pearson's contribution is (0−0.8)²/0.8 ≈ 0.8
*by construction*, and six thousand of those add up to a statistic of about six thousand
whether or not anything is happening. That is the whole of the "shape rejected at 6,000 points,
Cohen's w = 1.10" that this screen used to print about a clean line:

    Death (nothing planted)   observed 5,984   null median 6,218   → 16.5th percentile
    IP (shock planted 2020–22) observed 6,184  null median 6,200   → 45th percentile

Both sit *inside* their own null. The χ² asymptotics that turn 6,000 into "p ≈ 0" do not hold
with this many thin cells, and the fix is not to bin the cells until they behave — it is to stop
reading a table. The null here is drawn from the book's own expectation, so every thin-cell
artefact, every rounding and every structural zero is present in the null exactly as it is
present in the observation, and the comparison is honest. This is step 4's argument applied to
the cell test: when the reference distribution is a fiction, measure one.

So the statistic is

    χ²_within = Σ_years  Σ_cells_in_year (O − E·f_year)² / (E·f_year),
    f_year    = (Σ O in year) / (Σ E in year),
    df        = Σ_years (cells in year − 1)

graded against a simulated null of Poisson draws around the same expectation, reported as a
permutation p with its floors published beside it. The Pareto of cell contributions the card
shows is computed on the same conditional residuals, so the rows displayed explain the number
quoted — which is the detector's own stated cross-check and was not true of the raw
contributions next to a conditional statistic.

Why the year conditioning is also what makes this test *usable*: the level tests fight
year-to-year overdispersion (step 2's φ, step 4's per-year noise). Conditioning on year totals
removes year-level noise from this statistic by construction — it cannot survive the rescaling —
leaving only the within-year question the cell test was meant to ask.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Optional

import numpy as np

from pipeline.insights.stats._calibration import NullCalibration, floors_from

#: Draws for the cell null. Every other null on the screen pays per year (10 of them); this one
#: pays per cell (6,000 of them), so the draw count is the runtime. A thousand is enough here
#: for a reason as well as a cost: the statistic's null is smooth and wide — median ≈ 6,200 with
#: a spread of a few hundred — so both floors and a permutation p to 1/1001 are well resolved,
#: and no cell claim is decided at a finer resolution than that.
CELL_NULL_DRAWS = 1000
CELL_NULL_SEED = 20261028

#: Below this many expected claims a cell is contributing structure rather than information.
#: Diagnostic only — nothing is binned or dropped on the strength of it.
THIN_CELL_EXPECTED = 1.0


@dataclass(frozen=True)
class CellTable:
    """One line's priced cells, ordered so that each year is a contiguous block."""

    line: str
    claims: np.ndarray
    expected: np.ndarray
    group: np.ndarray                 # year index per cell, contiguous
    bounds: np.ndarray                # first row index of each year block
    years: tuple                      # calendar years, in order
    labels: tuple                     # display label per cell
    person_years: float

    @property
    def cells(self) -> int:
        return int(self.expected.size)

    @property
    def total_claims(self) -> float:
        return float(self.claims.sum())

    @property
    def total_expected(self) -> float:
        return float(self.expected.sum())

    @property
    def year_expected(self) -> np.ndarray:
        return np.add.reduceat(self.expected, self.bounds)

    @property
    def degrees_of_freedom(self) -> int:
        counts = np.diff(np.append(self.bounds, self.expected.size))
        usable = (counts > 1) & (self.year_expected > 0)
        return int((counts[usable] - 1).sum())

    @property
    def thin_share(self) -> float:
        if self.expected.size == 0:
            return 0.0
        return float((self.expected < THIN_CELL_EXPECTED).mean())


def cells_for(ctx, measure: str) -> Optional[CellTable]:
    """
    The line's priced cells from ``ae_spine``, ordered by year.

    Same usable mask as the transform's own test — finite actual and expected, expected
    positive — so the rows shown and the statistic quoted describe the same cells. Contiguity
    by year is what lets the conditional statistic be computed with ``reduceat`` instead of a
    loop per draw, which is the difference between a tenth of a second and ten.
    """
    frame = ctx.frame("ae_spine")
    if frame.empty or not {"Benefit", "Actual", "ExpectedClaims", "Year"} <= set(frame.columns):
        return None
    scoped = frame[frame["Benefit"].astype(str) == measure]
    if scoped.empty:
        return None

    def usable(value) -> Optional[float]:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    claims, expected, years, labels = [], [], [], []
    person_years = 0.0
    for _, row in scoped.iterrows():
        actual = usable(row.get("Actual"))
        want = usable(row.get("ExpectedClaims"))
        if actual is None or want is None or want <= 0.0:
            continue
        claims.append(actual)
        expected.append(want)
        try:
            years.append(int(row.get("Year")))
        except (TypeError, ValueError):
            continue
        labels.append(f"Age {row.get('Age')} · {row.get('Gender')} · "
                      f"Occ {row.get('OccupationClass')} · {int(row.get('Year'))}")
        person_years += usable(row.get("PersonYears")) or 0.0
    if not labels:
        return None

    claims_arr = np.asarray(claims, dtype=float)
    expected_arr = np.asarray(expected, dtype=float)
    years_arr = np.asarray(years)
    labels_arr = np.asarray(labels, dtype=object)
    order = np.lexsort((labels_arr.astype(str), years_arr))
    claims_arr, expected_arr, years_arr = claims_arr[order], expected_arr[order], years_arr[order]
    labels_arr = labels_arr[order]
    unique_years, group = np.unique(years_arr, return_inverse=True)
    bounds = np.flatnonzero(np.r_[True, group[1:] != group[:-1]])
    return CellTable(
        line=measure, claims=claims_arr, expected=expected_arr, group=group, bounds=bounds,
        years=tuple(int(y) for y in unique_years), labels=tuple(str(x) for x in labels_arr),
        person_years=person_years,
    )


def conditional_chi2(counts: np.ndarray, table: CellTable) -> np.ndarray:
    """
    Within-year χ² for one observation or a whole block of simulated ones.

    ``counts`` is (cells,) or (draws, cells); the answer is one number per row. Each year's
    expectation is rescaled to that year's own observed total, so a year that ran hot
    contributes nothing merely for having run hot.
    """
    rows = np.atleast_2d(counts)
    scalar = np.ndim(counts) == 1
    year_total = np.add.reduceat(rows, table.bounds, axis=1)
    expected_year = table.year_expected
    with np.errstate(divide="ignore", invalid="ignore"):
        factor = np.where(expected_year > 0, year_total / expected_year, 0.0)
    scaled = table.expected[None, :] * factor[:, table.group]
    terms = np.zeros_like(scaled)
    np.divide((rows - scaled) ** 2, scaled, out=terms, where=scaled > 0)
    totals = terms.sum(axis=1)
    return float(totals[0]) if scalar else totals


def contributions(table: CellTable) -> np.ndarray:
    """Each cell's own conditional contribution, summing back to the quoted statistic."""
    year_total = np.add.reduceat(table.claims, table.bounds)
    expected_year = table.year_expected
    with np.errstate(divide="ignore", invalid="ignore"):
        factor = np.where(expected_year > 0, year_total / expected_year, 0.0)
    scaled = table.expected * factor[table.group]
    out = np.zeros_like(scaled)
    np.divide((table.claims - scaled) ** 2, scaled, out=out, where=scaled > 0)
    return out


def calibrate(table: CellTable, *, alpha: float, draws: int = CELL_NULL_DRAWS,
              seed: int = CELL_NULL_SEED, statistic: str = "within-year shape χ²",
              note: str = "") -> NullCalibration:
    """
    The line's own cell null: same expectation, Poisson counts, nothing planted, same statistic.

    The null is not the χ² distribution. It is drawn from this book's expectation vector, so
    six thousand thin cells and every structural zero cost the null exactly what they cost the
    observation, and a statistic of 5,984 can be seen for what it is: the middle of the null,
    not the end of it.
    """
    observed = float(conditional_chi2(table.claims, table))
    rng = np.random.default_rng(seed)
    values = np.empty(draws, dtype=float)
    chunk = max(1, min(draws, 256))
    made = 0
    while made < draws:
        size = min(chunk, draws - made)
        paths = rng.poisson(table.expected[None, :], size=(size, int(table.expected.size)))
        values[made:made + size] = conditional_chi2(paths, table)
        made += size
    watch, material, maximum = floors_from(values, alpha, 10.0)
    return NullCalibration(
        line=table.line, test="cell_shape", statistic=statistic, watch_floor=watch,
        material_floor=material, maximum=maximum, observed=observed, draws=int(draws),
        years=len(table.years), phi=1.0, sigma_year=0.0, calibrated=True,
        note=note or f"{table.cells:,} cells across {len(table.years)} years, "
                     f"{table.degrees_of_freedom:,} d.f. after conditioning on year",
        _values=values,
    )


def describe_null(cal: NullCalibration, table: CellTable) -> str:
    """The null in one sentence for the card, in the units a reader can check."""
    return (
        f"{cal.observed:,.0f} on {table.degrees_of_freedom:,} d.f. inside {len(table.years)} years; "
        f"the same expectation with nothing planted reaches {cal.watch_floor:,.0f} five times in "
        f"a hundred and {cal.material_floor:,.0f} once in a thousand (max of {cal.draws:,}: "
        f"{cal.maximum:,.0f})"
    )


def summarise(calibrations: Dict[str, NullCalibration]) -> str:
    """One line for the report: how many lines had their cell test judged against its own null."""
    done = [c for c in calibrations.values() if getattr(c, "test", "") == "cell_shape"]
    if not done:
        return "no cell-level shape test was judged against a simulated null"
    worst = max(done, key=lambda c: c.material_floor)
    return (f"{len(done)} lines' within-year shape χ² judged against "
            f"{worst.draws:,}-draw nulls built from their own expectation; strictest material "
            f"floor: {worst.line}, which must clear {worst.material_floor:,.0f}")
