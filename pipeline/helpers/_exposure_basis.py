"""
_exposure_basis.py — Derived policy-year exposure for a generator bundle.

The bundle's exposure frame is one row per policy; it carries no exposure-years and
no age column. Actuarial exposure has to be derived, and every rate, A/E and
credibility figure in the dashboard takes its denominator from here.

Method (matching the generator that produced the data):

* keep only policies that actually attach the benefit (``has_<benefit>``) — including
  unattached policies inflates person-years by about 20% and flattens every A/E
  toward 0.8;
* build a policy x study-year grid;
* in-force end date is ``min(policy_expiry_date, <benefit>_lapse_date)``, so a lapsed
  benefit stops earning exposure;
* ``overlap_days`` is the clipped days inside each calendar year, and
  ``person_years = overlap_days / 365.25``;
* attained age is measured at the start of each grid cell from ``DateOfBirth``.

Used by:
- transform_00_data_prep (builds one frame per benefit)
- transforms 01/03/04 (all denominators)
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from pipeline.helpers import _memo
from pipeline.helpers._exposure import create_age_bands
from pipeline.helpers._logging import get_logger
from pipeline.helpers._schema import BENCHMARK_AGE_MAX, BENCHMARK_AGE_MIN, HAS_COLUMN, LAPSE_COLUMN

logger = get_logger(__name__)

# Policy-level attributes a claim inherits through its PolicyID join.
POLICY_DIMS: Tuple[str, ...] = (
    "Gender", "OccupationClass", "SmokerStatus", "State",
    "DistributionChannel", "PremiumType", "InsideSuper",
)

# Pseudo-dimensions resolvable per grid cell rather than per policy.
CELL_DIMS: Tuple[str, ...] = ("Year", "Age", "AgeBand")

DAYS_PER_YEAR = 365.25
_UNMATCHED = "<Unmatched>"


@dataclass
class PolicyYearCells:
    """
    One benefit's in-force policy-year grid, held as aligned numpy arrays.

    Attributes
    ----------
    benefit : str
        Benefit key this grid belongs to.
    study_years : numpy.ndarray
        int16 calendar years covered, ascending.
    year_idx : numpy.ndarray
        int8 index into study_years, one entry per cell.
    policy_pos : numpy.ndarray
        int32 index into the attached-policy arrays, one entry per cell.
    age : numpy.ndarray
        int16 attained age at the start of each cell.
    person_years : numpy.ndarray
        float64 exposure credited to each cell.
    policy_ids : numpy.ndarray
        PolicyID of each attached policy, in policy_pos order.
    dim_codes : dict
        Policy-level factorised attribute codes (int16 arrays over policies).
    dim_levels : dict
        Level labels for each factorised attribute.
    lookup : numpy.ndarray
        int32 cell position for ``policy_pos * n_years + year_idx``, or -1 when that
        policy was not in force in that year.
    lapsed : numpy.ndarray
        bool per attached policy — whether the benefit lapsed inside the window.
    policy_issue / policy_lapse / policy_effective_expiry : numpy.ndarray
        datetime64[D] per attached policy. In-force ends at the effective expiry, which
        is the earlier of the policy expiry and the benefit lapse date. Holding these
        per policy keeps lapse analysis on the grid instead of duplicating a 200k-row
        frame per benefit.
    """

    benefit: str
    study_years: np.ndarray
    year_idx: np.ndarray
    policy_pos: np.ndarray
    age: np.ndarray
    person_years: np.ndarray
    policy_ids: np.ndarray
    dim_codes: Dict[str, np.ndarray]
    dim_levels: Dict[str, np.ndarray]
    lookup: np.ndarray
    lapsed: np.ndarray
    policy_issue: np.ndarray = field(default_factory=lambda: np.array([], dtype="datetime64[D]"))
    policy_lapse: np.ndarray = field(default_factory=lambda: np.array([], dtype="datetime64[D]"))
    policy_effective_expiry: np.ndarray = field(default_factory=lambda: np.array([], dtype="datetime64[D]"))
    expected: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    assumption_note: Dict[str, Any] = field(default_factory=dict)
    _age_band_cache: Dict[str, Tuple[np.ndarray, List[str]]] = field(default_factory=dict, repr=False)

    @property
    def has_expected(self) -> bool:
        """True when each cell carries expected claims from the bundle's assumption."""
        return self.expected.size == self.n_cells and self.n_cells > 0

    @property
    def n_cells(self) -> int:
        """Number of in-force policy-year cells."""
        return int(self.person_years.size)

    @property
    def n_years(self) -> int:
        """Number of study years spanned."""
        return int(self.study_years.size)

    @property
    def total_person_years(self) -> float:
        """Total credited exposure in person-years."""
        return float(self.person_years.sum()) if self.person_years.size else 0.0

    @property
    def n_policies(self) -> int:
        """Number of policies attached to the benefit."""
        return int(self.policy_ids.size)

    @property
    def n_lapsed(self) -> int:
        """Number of attached policies whose benefit lapsed inside the window."""
        return int(self.lapsed.sum()) if self.lapsed.size else 0

    def age_band(self) -> Tuple[np.ndarray, List[str]]:
        """
        Band each cell's attained age, returning cell-level codes and ordered labels.

        Codes must live in band space, not age space: coding by distinct age and then
        relabelling to bands leaves one row per age in every groupby, so a table meant
        to have ten age rows arrives with thousands of duplicated ones while the
        aggregate totals still look correct.

        Returns
        -------
        tuple
            (int16 codes aligned to cells, list of band labels)
        """
        cached = self._age_band_cache.get("band")
        if cached is not None:
            return cached

        unique_ages = np.unique(self.age)
        band_of_age = create_age_bands(pd.Series(unique_ages)).tolist()
        # Order bands low to high, keeping "Under <start>" first and "Unknown" last.
        ordered = list(dict.fromkeys(band_of_age))
        to_code = {int(a): ordered.index(band_of_age[i]) for i, a in enumerate(unique_ages)}
        codes = np.fromiter(
            (to_code[int(a)] for a in self.age), dtype=np.int16, count=self.age.size
        )
        result = (codes, ordered)
        self._age_band_cache["band"] = result
        return result

    def cell_levels(self, name: str) -> np.ndarray:
        """
        Per-cell labels for a policy attribute, aligned to the cell arrays.

        Parameters
        ----------
        name : str
            A dimension passed to build_cells().

        Returns
        -------
        numpy.ndarray
            Object array of level labels, length n_cells. Empty if unavailable.
        """
        if name not in self.dim_codes:
            return np.empty(self.n_cells, dtype=object)
        levels = np.asarray(self.dim_levels[name], dtype=object)
        if levels.size == 0:
            return np.empty(self.n_cells, dtype=object)
        codes = np.clip(self.dim_codes[name][self.policy_pos], 0, levels.size - 1)
        return levels[codes]

    def _cell_dim(self, name: str) -> Tuple[np.ndarray, Sequence[str]]:
        """Resolve one grouping name to (cell-level codes, level labels)."""
        if name == "Year":
            codes = self.year_idx.astype(np.int16)
            return codes, [str(int(y)) for y in self.study_years]
        if name == "Age":
            unique = np.unique(self.age)
            to_code = {int(a): i for i, a in enumerate(unique)}
            codes = np.fromiter((to_code[int(a)] for a in self.age), dtype=np.int16, count=self.age.size)
            return codes, [str(int(a)) for a in unique]
        if name == "AgeBand":
            return self.age_band()
        if name in self.dim_codes:
            return self.dim_codes[name][self.policy_pos], self.dim_levels[name]
        raise KeyError(f"Unknown grouping dimension {name!r}")

    def group(self, dims: Sequence[str], counts: Optional[np.ndarray] = None) -> pd.DataFrame:
        """
        Aggregate exposure and claim counts over any combination of dimensions.

        Because policy-level attributes live on the grid, a claims frame does not need
        to carry them: rates by smoker status, state, channel, premium type and super
        are available for every benefit.

        Parameters
        ----------
        dims : sequence of str
            Names from POLICY_DIMS plus "Year", "Age", "AgeBand".
        counts : numpy.ndarray, optional
            Per-cell claim counts aligned to this grid.

        Returns
        -------
        pandas.DataFrame
            One row per non-empty combination, with PersonYears, Cells and
            ClaimCount (when counts given).
        """
        if not dims:
            totals = {
                "PersonYears": [self.total_person_years],
                "ClaimCount": [0 if counts is None else int(np.asarray(counts).sum())],
                "Cells": [self.n_cells],
            }
            if self.has_expected:
                totals["ExpectedClaims"] = [float(self.expected.sum())]
            return pd.DataFrame(totals)

        arrays: Dict[str, np.ndarray] = {}
        level_maps: Dict[str, List[str]] = {}
        for name in dims:
            codes, levels = self._cell_dim(name)
            arrays[name] = codes
            level_maps[name] = list(levels)

        frame = pd.DataFrame(arrays)
        frame["PersonYears"] = self.person_years
        frame["ClaimCount"] = np.zeros(self.n_cells, dtype=np.int64) if counts is None else counts
        frame["Cells"] = np.ones(self.n_cells, dtype=np.int64)
        agg = {
            "PersonYears": ("PersonYears", "sum"),
            "ClaimCount": ("ClaimCount", "sum"),
            "Cells": ("Cells", "sum"),
        }
        if self.has_expected:
            frame["ExpectedClaims"] = self.expected
            agg["ExpectedClaims"] = ("ExpectedClaims", "sum")

        grouped = frame.groupby(list(dims), observed=True, sort=True).agg(**agg).reset_index()

        for name, levels in level_maps.items():
            if name in ("Year", "Age"):
                grouped[name] = grouped[name].map(
                    {i: (int(self.study_years[i]) if name == "Year" else int(l))
                     for i, l in enumerate(levels)}
                )
            else:
                grouped[name] = grouped[name].map(
                    {i: lab for i, lab in enumerate(levels)}
                )
        return grouped

    def cell_positions(self, policy_ids: np.ndarray, years: np.ndarray) -> Tuple[np.ndarray, int]:
        """
        Map claims onto grid cells by PolicyID and calendar year.

        Parameters
        ----------
        policy_ids : numpy.ndarray
            PolicyID per claim.
        years : numpy.ndarray
            Claim calendar year per claim.

        Returns
        -------
        tuple of (numpy.ndarray, int)
            Cell positions (-1 where the claim falls outside the grid) and the count
            of claims that did not resolve, so callers can report rather than hide it.
        """
        if self.policy_ids.size == 0 or self.n_cells == 0:
            return np.full(len(policy_ids), -1, dtype=np.int64), int(len(policy_ids))

        pos_of_policy = pd.Series(np.arange(self.policy_ids.size, dtype=np.int64), index=self.policy_ids)
        pos = pos_of_policy.reindex(pd.Index(policy_ids)).to_numpy(dtype=np.float64)
        no_policy = np.isnan(pos)

        year_of = pd.Series(np.arange(self.study_years.size, dtype=np.int64), index=self.study_years.astype(np.int64))
        yidx = year_of.reindex(pd.Index(np.asarray(years, dtype=np.int64))).to_numpy(dtype=np.float64)
        no_year = np.isnan(yidx)

        safe_pos = np.nan_to_num(pos, nan=0.0).astype(np.int64)
        safe_yidx = np.nan_to_num(yidx, nan=-1).astype(np.int64)
        flat = safe_pos * self.n_years + safe_yidx

        cells = np.full(flat.shape, -1, dtype=np.int64)
        valid = (~no_policy) & (~no_year) & (safe_yidx >= 0) & (flat < self.lookup.size) & (flat >= 0)
        cells[valid] = self.lookup[flat[valid]].astype(np.int64)
        cells[cells < 0] = -1

        unmatched = int((cells < 0).sum())
        return cells, unmatched

    def claim_counts(self, claims: pd.DataFrame, basis: str = "incurred") -> Tuple[np.ndarray, int]:
        """
        Count claims per grid cell.

        Parameters
        ----------
        claims : pandas.DataFrame
            Canonical claims frame for this benefit.
        basis : str
            "incurred" counts every notified claim; "accepted" restricts to
            ClaimOutcome == "Accepted". Frequency A/E needs "incurred" because the
            industry benchmark is calibrated to pre-decline claim counts.

        Returns
        -------
        tuple of (numpy.ndarray, int)
            int64 counts aligned to cells, and the number of claims that matched no
            in-force cell.
        """
        counts = np.zeros(self.n_cells, dtype=np.int64)
        if claims is None or claims.empty or self.n_cells == 0:
            return counts, 0

        frame = claims
        if basis == "accepted" and "ClaimOutcome" in frame.columns:
            frame = frame[frame["ClaimOutcome"] == "Accepted"]
        if frame.empty:
            return counts, 0

        if "ClaimOnsetDate" not in frame.columns:
            logger.warning("Claims frame has no ClaimOnsetDate; cannot allocate to cells")
            return counts, int(len(frame))

        years = frame["ClaimOnsetDate"].dt.year.to_numpy(dtype=np.int64)
        cells, unmatched = self.cell_positions(frame["PolicyID"].to_numpy(), years)
        matched = cells[cells >= 0]
        if matched.size:
            np.add.at(counts, matched, 1)
        return counts, unmatched

    def summary(self, counts: Optional[np.ndarray] = None) -> pd.DataFrame:
        """
        Per-study-year exposure summary: the calendar spine every trend view uses.

        Parameters
        ----------
        counts : numpy.ndarray, optional
            Per-cell claim counts to total alongside exposure.

        Returns
        -------
        pandas.DataFrame
            Benefit, StudyYear, InForcePolicies, PersonYears, ExpectedCells.
        """
        out = self.group(["Year"], counts)
        out = out.rename(columns={"Year": "StudyYear", "Cells": "InForcePolicies"})
        out.insert(0, "Benefit", self.benefit)
        out["ClaimCount"] = out.get("ClaimCount", pd.Series(dtype="int64"))
        return out.drop(columns=["Cells"], errors="ignore")


def join_benchmark(
    grid: pd.DataFrame,
    benchmark_long: Optional[pd.DataFrame],
    age_col: str = "Age",
) -> pd.DataFrame:
    """
    Attach industry expected rates to an exposure grid.

    Ages are clipped into the benchmark's supported range before the join: dropping
    out-of-range cells instead of clipping them understates expected by roughly the
    share of exposure outside that range, and the off-range exposure is reported back
    rather than silently discarded.

    Parameters
    ----------
    grid : pandas.DataFrame
        Output of PolicyYearCells.group() containing Age, Gender, Year, PersonYears
        and ClaimCount.
    benchmark_long : pandas.DataFrame or None
        Melted benchmark for one benefit; None leaves the expected side empty.
    age_col : str
        Age column to join on.

    Returns
    -------
    pandas.DataFrame
        Grid plus BenchmarkRatePer1000, ExpectedClaims and BenchmarkAgeClipped.
    """
    out = grid.copy()
    if benchmark_long is None or benchmark_long.empty:
        out["BenchmarkRatePer1000"] = np.nan
        out["ExpectedClaims"] = np.nan
        out["BenchmarkAgeClipped"] = False
        return out

    join_keys = [c for c in ("Gender", "Year") if c in out.columns]
    right = benchmark_long[
        benchmark_long["Age"].between(BENCHMARK_AGE_MIN, BENCHMARK_AGE_MAX)
    ][join_keys + ["Age", "RatePer1000"]].rename(columns={"Age": "_bench_age"})

    out["_bench_age"] = out[age_col].clip(BENCHMARK_AGE_MIN, BENCHMARK_AGE_MAX)
    out = out.merge(right, on=join_keys + ["_bench_age"], how="left")
    out["BenchmarkRatePer1000"] = out["RatePer1000"]
    out["BenchmarkAgeClipped"] = out[age_col] != out["_bench_age"]
    out["ExpectedClaims"] = out["PersonYears"] * out["BenchmarkRatePer1000"].fillna(0.0) / 1000.0
    return out.drop(columns=["RatePer1000"])


def _year_bounds(years: np.ndarray, study_start: pd.Timestamp, study_end: pd.Timestamp) -> Tuple[np.ndarray, np.ndarray]:
    """Calendar-year windows clipped to the study period, as datetime64 arrays."""
    starts = np.array(
        [max(pd.Timestamp(int(y), 1, 1), study_start) for y in years], dtype="datetime64[ns]"
    )
    ends = np.array(
        [min(pd.Timestamp(int(y), 12, 31), study_end) for y in years], dtype="datetime64[ns]"
    )
    return starts.astype("datetime64[D]"), ends.astype("datetime64[D]")


def build_cells(
    exposure: pd.DataFrame,
    benefit: str,
    study_start: date | str | pd.Timestamp,
    study_end: date | str | pd.Timestamp,
    dims: Sequence[str] = POLICY_DIMS,
) -> PolicyYearCells:
    """
    Build a benefit's policy-year exposure grid.

    Parameters
    ----------
    exposure : pandas.DataFrame
        Canonical exposure frame (one row per policy).
    benefit : str
        Benefit key.
    study_start, study_end : date-like
        Analysis window; clipped per year so a narrowed window reduces exposure
        rather than always charging whole calendar years.
    dims : sequence of str
        Policy attributes to factorise for later grouping.

    Returns
    -------
    PolicyYearCells
        Empty-but-well-formed grid when no policy attaches the benefit.

    Raises
    ------
    KeyError
        When a required exposure column is missing.
    """
    has_col = HAS_COLUMN[benefit]
    lapse_col = LAPSE_COLUMN[benefit]
    for col in ("PolicyID", "DateOfBirth", "PolicyIssueDate", "PolicyExpiryDate", has_col):
        if col not in exposure.columns:
            raise KeyError(f"Exposure frame is missing {col!r} required for {benefit}")

    start = pd.Timestamp(study_start)
    end = pd.Timestamp(study_end)
    if end < start:
        start, end = end, start

    attached = exposure.loc[exposure[has_col].astype(bool)].copy()
    years = np.arange(start.year, end.year + 1, dtype=np.int16)

    if attached.empty or years.size == 0:
        logger.warning(f"{benefit}: no attached policies in {start.date()} to {end.date()}")
        empty = np.array([], dtype=np.int64)
        return PolicyYearCells(
            benefit=benefit,
            study_years=years,
            year_idx=np.array([], dtype=np.int8),
            policy_pos=np.array([], dtype=np.int32),
            age=np.array([], dtype=np.int16),
            person_years=np.array([], dtype=np.float64),
            policy_ids=np.array([], dtype=object),
            dim_codes={d: np.array([], dtype=np.int16) for d in dims},
            dim_levels={d: np.array([], dtype=object) for d in dims},
            lookup=np.full(max(attached.shape[0], 1) * max(years.size, 1), -1, dtype=np.int32),
            lapsed=np.array([], dtype=bool),
        )

    issue = pd.to_datetime(attached["PolicyIssueDate"], errors="coerce")
    expiry = pd.to_datetime(attached["PolicyExpiryDate"], errors="coerce")
    dob = pd.to_datetime(attached["DateOfBirth"], errors="coerce")
    lapse = (
        pd.to_datetime(attached[lapse_col], errors="coerce")
        if lapse_col in attached.columns else pd.Series(pd.NaT, index=attached.index, dtype="datetime64[ns]")
    )

    # In-force ends at whichever comes first: the policy expiry or the benefit lapse.
    # np.fmin ignores NaT, so a never-lapsed benefit falls back to its expiry date.
    expiry_d = expiry.to_numpy("datetime64[D]")
    lapse_d = lapse.to_numpy("datetime64[D]")
    eff_expiry_d = np.fmin(expiry_d, lapse_d)[:, None]
    lapsed = lapse.notna().to_numpy()

    year_starts, year_ends = _year_bounds(years, start, end)
    # Attained age is struck at the calendar year start rather than at the cell start,
    # so a policy issued mid-year is not treated as a year older than its peers.
    cal_starts = np.array([np.datetime64(f"{int(y)}-01-01") for y in years], dtype="datetime64[D]")

    issue_d = issue.to_numpy(dtype="datetime64[D]", na_value=np.datetime64("NaT"))[:, None]
    dob_d = dob.to_numpy(dtype="datetime64[D]", na_value=np.datetime64("NaT"))[:, None]

    grid_start = np.maximum(issue_d, year_starts[None, :])
    grid_end = np.minimum(eff_expiry_d, year_ends[None, :])

    days = (grid_end - grid_start).astype("timedelta64[D]").astype(np.float64) + 1.0
    in_force = np.isfinite(days) & (days > 0)
    person_years = np.where(in_force, days / DAYS_PER_YEAR, 0.0)

    rows, cols = np.nonzero(in_force)
    if rows.size == 0:
        logger.warning(f"{benefit}: grid has no in-force cells")

    ages_at_year = (cal_starts[None, :] - dob_d).astype("timedelta64[D]").astype(np.float64) // 365
    age = ages_at_year[rows, cols].astype(np.int16)

    lookup = np.full(attached.shape[0] * years.size, -1, dtype=np.int32)
    lookup[rows * years.size + cols] = np.arange(rows.size, dtype=np.int32)

    dim_codes: Dict[str, np.ndarray] = {}
    dim_levels: Dict[str, np.ndarray] = {}
    for dim in dims:
        if dim not in attached.columns:
            logger.warning(f"{benefit}: exposure missing dimension {dim!r}")
            codes, uniques = pd.factorize(pd.Series(["Unknown"] * attached.shape[0]))
        else:
            series = attached[dim].astype("string").fillna(_UNMATCHED).astype(str)
            codes, uniques = pd.factorize(series, sort=True)
        dim_codes[dim] = np.asarray(codes, dtype=np.int16)
        dim_levels[dim] = np.asarray(uniques, dtype=object)

    logger.info(
        f"{benefit}: {rows.size:,} cells over {attached.shape[0]:,} policies, "
        f"person-years {person_years[rows, cols].sum():,.0f}"
    )

    return PolicyYearCells(
        benefit=benefit,
        study_years=years,
        year_idx=cols.astype(np.int8),
        policy_pos=rows.astype(np.int32),
        age=age,
        person_years=person_years[rows, cols].astype(np.float64),
        policy_ids=attached["PolicyID"].to_numpy(dtype=object),
        dim_codes=dim_codes,
        dim_levels=dim_levels,
        lookup=lookup,
        lapsed=lapsed,
        policy_issue=issue.to_numpy("datetime64[D]"),
        policy_lapse=lapse_d,
        policy_effective_expiry=eff_expiry_d[:, 0],
    )


def price_by(
    cells: Optional[PolicyYearCells],
    counts: Optional[np.ndarray],
    dims: Sequence[str],
) -> pd.DataFrame:
    """
    Aggregate exposure, actual and expected claims at any grouping.

    Expected claims arrive per cell from the bundle's own assumption, each priced at
    its own age, gender and occupation, so nothing is averaged across the book's mix
    and no rate is ever averaged upward. The previous version merged a benchmark table
    keyed on Age x Gender, which had already collapsed the occupation multiplier into
    the book average.

    Parameters
    ----------
    cells : PolicyYearCells or None
        One benefit's grid, carrying expected claims when the bundle has an assumption.
    counts : numpy.ndarray, optional
        Per-cell claim counts aligned to the grid.
    dims : sequence of str
        Reporting dimensions, e.g. ("OccupationClass",) or ("AgeBand", "Gender").

    Returns
    -------
    pandas.DataFrame
        dims plus PersonYears, ClaimCount, Cells and, when an assumption was available,
        ExpectedClaims. Empty when there is no grid.
    """
    if cells is None or cells.n_cells == 0:
        cols = [*dims, "PersonYears", "ClaimCount", "Cells"]
        if cells is not None and cells.has_expected:
            cols.insert(3, "ExpectedClaims")
        return pd.DataFrame(columns=cols)
    return cells.group(list(dims), counts)

def cells_for(
    bundle_dir: str,
    fingerprint: str,
    benefits: Tuple[str, ...],
    study_start: str,
    study_end: str,
) -> Dict[str, PolicyYearCells]:
    """
    Memoised in-process by ``pipeline.helpers._memo`` — no Streamlit runtime needed.
    The value is shared by reference, so callers treat it as read-only, exactly as
    when ``st.cache_resource`` was doing this job.
    """
    return _memo.remember(
        "cells_for",
        lambda: _uncached_cells_for(bundle_dir, fingerprint, benefits, study_start, study_end),
        bundle_dir, fingerprint, benefits, study_start, study_end,
    )


def _uncached_cells_for(
    bundle_dir: str,
    fingerprint: str,
    benefits: Tuple[str, ...],
    study_start: str,
    study_end: str,
) -> Dict[str, PolicyYearCells]:
    """
    Build (or reuse) the priced exposure grid for every benefit in a bundle.

    Memoised by ``pipeline.helpers._memo`` so the arrays are shared by reference: the grids
    are large, are read-only from here on, and rebuilding them per transform would
    dominate the pipeline. The fingerprint is in the key so a regenerated bundle — or a
    changed assumption, which changes the fingerprint — cannot reuse a stale grid.

    Parameters
    ----------
    bundle_dir : str
        Absolute bundle path.
    fingerprint : str
        Generator assumptions fingerprint, part of the cache key.
    benefits : tuple of str
        Benefits to build.
    study_start, study_end : str
        ISO analysis window.

    Returns
    -------
    dict
        Benefit key to PolicyYearCells, each carrying per-cell expected claims priced
        from the bundle's Layer-B assumption.
    """
    from pipeline.helpers._bundle import assumption_for, current_frames  # local: avoids a cycle

    exposure = current_frames().get("exposure_raw")
    if exposure is None or exposure.empty:
        logger.warning("cells_for: no exposure frame available")
        return {}

    assumption = assumption_for(bundle_dir, fingerprint)
    grids: Dict[str, PolicyYearCells] = {}
    for benefit in benefits:
        cells = build_cells(exposure, benefit, study_start, study_end)
        expected, note = assumption.expected_claims(cells, benefit)
        cells.expected = expected
        cells.assumption_note = note
        if not note.get("priced"):
            logger.warning(f"{benefit}: no assumption age table; the expected side stays empty")
        grids[benefit] = cells
    return grids
