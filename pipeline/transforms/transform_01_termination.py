"""
transform_01_termination.py — Benefit termination (lapse) by experience year.

Counts benefit-level lapses by the calendar year in which the benefit ceased paying
premiums, against the in-force person-years of that same year from the pricing grid,
giving a central annualised lapse rate. Duration at lapse is banded so early versus
late termination can be compared.

There is deliberately no Expected column. The bundle's Layer-B assumption carries
incidence tables, gender/occupation factors and recovery curves, but no lapse basis,
so termination experience can be measured and compared across years and benefits but
cannot be expressed as an A/E ratio here.

Input :  bundle_meta, benefits_available
Output: lapse_by_year, lapse_by_factor, lapse_by_factor_year, lapse_by_duration,
        lapse_summary
"""

#: What the loading bar says while this step runs. The file name means nothing to
#: anyone reading the screen, so each step says for itself what it is doing.
STEP = "Building the termination frame"

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from pipeline.helpers._cache import AnalysisConfig
from pipeline.helpers._exposure_basis import POLICY_DIMS, cells_for
from pipeline.helpers._logging import get_logger
from pipeline.helpers._schema import label_for

logger = get_logger(__name__)

CONFIG_DEPS: Tuple[str, ...] = ("min_cohort_size",)

_TABLE_KEYS: Tuple[str, ...] = (
    "lapse_by_year", "lapse_by_factor", "lapse_by_factor_year",
    "lapse_by_duration", "lapse_summary",
)

#: Policy duration at lapse, in years, for the banded view.
DURATION_EDGES: Tuple[float, ...] = (0.0, 1.0, 2.0, 5.0, 10.0, float("inf"))
DURATION_LABELS: Tuple[str, ...] = ("<1 yr", "1-2 yrs", "2-5 yrs", "5-10 yrs", "10 yrs+")


def _banded(durations: np.ndarray) -> pd.DataFrame:
    """
    Summarise lapse counts per policy-duration band.

    Parameters
    ----------
    durations : numpy.ndarray
        Years from issue to lapse, one entry per lapsed policy.

    Returns
    -------
    pandas.DataFrame
        DurationBand, Lapses, ShareOfLapsed, MeanDurationYears; empty when nothing lapsed.
    """
    if durations.size == 0:
        return pd.DataFrame(
            columns=["DurationBand", "Lapses", "ShareOfLapsed", "MeanDurationYears"]
        )
    codes = pd.cut(durations, bins=list(DURATION_EDGES), labels=list(DURATION_LABELS), right=False)
    frame = pd.DataFrame({"DurationBand": codes.astype(str), "Duration": durations})
    out = (
        frame.groupby("DurationBand", as_index=False)
        .agg(Lapses=("Duration", "size"), MeanDurationYears=("Duration", "mean"))
    )
    out["ShareOfLapsed"] = out["Lapses"] / float(durations.size)
    out["MeanDurationYears"] = out["MeanDurationYears"].round(3)
    order = {label: i for i, label in enumerate(DURATION_LABELS)}
    return out.sort_values("DurationBand", key=lambda s: s.map(order), ignore_index=True)


def _policy_levels(cells, dim: str) -> Optional[np.ndarray]:
    """
    Decode one policy-level factor into per-attached-policy labels.

    Parameters
    ----------
    cells : PolicyYearCells
        The benefit's grid.
    dim : str
        A name in ``POLICY_DIMS``.

    Returns
    -------
    numpy.ndarray or None
        Object array aligned to the attached policies, or None when the grid does not
        carry the attribute.
    """
    codes = cells.dim_codes.get(dim)
    levels = cells.dim_levels.get(dim)
    if codes is None or levels is None:
        return None
    return np.asarray(levels, dtype=object)[np.asarray(codes)]


def _rate_frame(joined: pd.DataFrame, cfg: AnalysisConfig) -> pd.DataFrame:
    """
    Complete a lapse aggregation with its central rate and cohort flag.

    Parameters
    ----------
    joined : pandas.DataFrame
        Rows carrying Lapses and PersonYears.
    cfg : AnalysisConfig
        Supplies the cohort floor.

    Returns
    -------
    pandas.DataFrame
    """
    out = joined.copy()
    out["Lapses"] = out["Lapses"].fillna(0).astype(int)
    with np.errstate(divide="ignore", invalid="ignore"):
        out["AnnualisedLapseRate"] = np.where(
            out["PersonYears"] > 0, out["Lapses"] / out["PersonYears"].to_numpy(dtype=float), np.nan
        )
    out["MeetsMinCohort"] = out["PersonYears"] >= cfg.min_cohort_size
    return out


def _factor_rows(
    cells,
    dim: str,
    levels: np.ndarray,
    lapsed_mask: np.ndarray,
    lapse_years: np.ndarray,
    cfg: AnalysisConfig,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Lapse counts and in-force exposure cut by one policy-level factor.

    Exposure comes from the same priced grid the overall view uses, so a level's rate is
    lapses in that level over that level's own in-force person-years rather than a share
    of the book-wide rate.

    Parameters
    ----------
    cells : PolicyYearCells
        The benefit's grid.
    dim : str
        Factor being cut.
    levels : numpy.ndarray
        Per-attached-policy labels for ``dim``.
    lapsed_mask : numpy.ndarray
        Boolean over attached policies.
    lapse_years : numpy.ndarray
        Calendar year of lapse, aligned to the True entries of ``lapsed_mask``.
    cfg : AnalysisConfig
        Cohort floor.

    Returns
    -------
    tuple of pandas.DataFrame
        (by level, by level and year), each with a Benefit-free long shape ready for
        stacking across benefits.
    """
    exposed = cells.group([dim, "Year"])[[dim, "Year", "PersonYears"]].rename(
        columns={dim: "Level", "Year": "Year"}
    )
    exposed["Level"] = exposed["Level"].astype(str)

    events = pd.DataFrame({"Level": np.asarray(levels, dtype=object)[lapsed_mask].astype(str),
                           "Year": pd.Series(lapse_years).astype(int)})
    counts = (
        events.groupby(["Level", "Year"], observed=True).size().rename("Lapses").reset_index()
        if len(events)
        else pd.DataFrame(columns=["Level", "Year", "Lapses"])
    )

    by_level_year = _rate_frame(
        exposed.merge(counts, on=["Level", "Year"], how="left"), cfg
    )
    by_level_year["Dimension"] = label_for(dim)

    totals = exposed.groupby("Level", observed=True, as_index=False)["PersonYears"].sum()
    total_counts = (
        events.groupby("Level", observed=True).size().rename("Lapses").reset_index()
        if len(events)
        else pd.DataFrame(columns=["Level", "Lapses"])
    )
    by_level = _rate_frame(totals.merge(total_counts, on="Level", how="left"), cfg)
    by_level["Dimension"] = label_for(dim)
    return by_level, by_level_year


def _prepare(fingerprint: str, bundle_dir: str, benefits: Tuple[str, ...], view: Tuple) -> Dict[str, Any]:
    """
    Build the lapse-by-year, lapse-by-duration and per-benefit lapse summaries.

    Parameters
    ----------
    fingerprint : str
        Bundle fingerprint, part of the grid cache key.
    bundle_dir : str
        Absolute bundle path.
    benefits : tuple of str
        Benefits present in the bundle.
    view : tuple of (str, Any)
        ``AnalysisConfig`` subset declared by ``CONFIG_DEPS``.

    Returns
    -------
    dict
        One entry per key in ``_TABLE_KEYS``.
    """
    cfg = AnalysisConfig(**dict(view))
    grids = cells_for(bundle_dir, fingerprint, benefits, cfg.study_start, cfg.study_end)

    year_rows: List[Dict[str, Any]] = []
    factor_rows: List[pd.DataFrame] = []
    factor_year_rows: List[pd.DataFrame] = []
    duration_rows: List[Dict[str, Any]] = []
    summary_rows: List[Dict[str, Any]] = []

    for benefit in benefits:
        cells = grids.get(benefit)
        if cells is None or cells.n_cells == 0:
            logger.warning(f"{benefit}: no grid; lapse skipped")
            continue

        exposed = cells.group(["Year"])[["Year", "PersonYears"]]
        # Only lapses falling inside the analysis window count. The grid's exposure is
        # already window-bounded, so crediting a policy that lapsed outside the window
        # would divide every lapse the book ever had by a single year of exposure and
        # report a rate several times too high.
        all_lapse = pd.DatetimeIndex(np.asarray(cells.policy_lapse))
        start_ts = pd.Timestamp(cfg.study_start)
        end_ts = pd.Timestamp(cfg.study_end)
        in_window = all_lapse.notna() & (all_lapse >= start_ts) & (all_lapse <= end_ts)
        lapsed_mask = np.asarray(in_window, dtype=bool)
        lapse_dates = all_lapse[lapsed_mask]
        counts = (
            pd.Series(lapse_dates.year).value_counts().rename_axis("Year").rename("Lapses")
            if lapse_dates.size
            else pd.Series(dtype=np.int64, name="Lapses").rename_axis("Year")
        )

        # Lapse counts and exposure per policy-level factor, so the termination page
        # can be split the same way the A/E pages are.
        for dim in POLICY_DIMS:
            levels = _policy_levels(cells, dim)
            if levels is None:
                continue
            by_level, by_level_year = _factor_rows(
                cells, dim, levels, lapsed_mask, lapse_dates.year, cfg
            )
            by_level.insert(0, "Benefit", benefit)
            by_level_year.insert(0, "Benefit", benefit)
            factor_rows.append(by_level)
            factor_year_rows.append(by_level_year)

        by_year = exposed[["Year", "PersonYears"]].merge(
            counts.reset_index(), on="Year", how="left"
        )
        by_year["Lapses"] = by_year["Lapses"].fillna(0).astype(int)
        by_year.insert(0, "Benefit", benefit)

        # In force at the start of each year, for context on the central rate.
        issue = pd.DatetimeIndex(np.asarray(cells.policy_issue))
        eff_expiry = pd.DatetimeIndex(np.asarray(cells.policy_effective_expiry))
        starts = [pd.Timestamp(int(y), 1, 1) for y in by_year["Year"].astype(int)]
        by_year["InForceAtYearStart"] = [
            int(((issue <= s) & (eff_expiry >= s)).sum()) for s in starts
        ]
        with np.errstate(divide="ignore", invalid="ignore"):
            by_year["AnnualisedLapseRate"] = np.where(
                by_year["PersonYears"] > 0,
                by_year["Lapses"] / by_year["PersonYears"].to_numpy(dtype=float),
                np.nan,
            )
        by_year["MeetsMinCohort"] = by_year["PersonYears"] >= cfg.min_cohort_size
        year_rows.append(by_year)

        durations = np.nan
        if lapse_dates.size:
            durations = (
                (lapse_dates - pd.DatetimeIndex(np.asarray(cells.policy_issue)[lapsed_mask]))
                .asi8 / (86_400 * 365.25)
            ).astype(float)
        banded = _banded(durations) if durations is not None and len(durations) else pd.DataFrame()
        if not banded.empty:
            banded.insert(0, "Benefit", benefit)
            duration_rows.append(banded)

        total_exposure = float(by_year["PersonYears"].sum())
        summary_rows.append({
            "Benefit": benefit,
            "PoliciesAttached": int(len(cells.policy_ids)),
            "PoliciesLapsed": int(lapsed_mask.sum()),
            "LapseShare": (
                float(lapsed_mask.sum()) / float(len(cells.policy_ids))
                if len(cells.policy_ids)
                else np.nan
            ),
            "TotalPersonYears": total_exposure,
            # Both sides are windowed: lapses inside the window over in-force
            # person-years inside the window, so the rate is a central rate for the
            # selected period rather than a whole-of-book figure.
            "MeanAnnualisedLapseRate": (
                float(lapsed_mask.sum()) / total_exposure if total_exposure > 0 else np.nan
            ),
            "MedianDurationAtLapseYears": (
                float(np.nanmedian(durations)) if durations is not None and len(durations) else np.nan
            ),
            "MeanDurationAtLapseYears": (
                float(np.nanmean(durations)) if durations is not None and len(durations) else np.nan
            ),
            # Explicit, so a reader cannot mistake this for an A/E view.
            "AssumedLapseBasisInBundle": False,
        })

    return {
        "lapse_by_year": _concat(year_rows, ("Benefit", "Year")),
        "lapse_by_factor": _concat(factor_rows, ("Benefit", "Dimension", "Level")),
        "lapse_by_factor_year": _concat(
            factor_year_rows, ("Benefit", "Dimension", "Level", "Year")
        ),
        "lapse_by_duration": _concat(duration_rows, ("Benefit", "DurationBand")),
        "lapse_summary": pd.DataFrame(summary_rows),
    }


def _concat(parts: List[pd.DataFrame], sort_by: Sequence[str]) -> pd.DataFrame:
    """Stack per-benefit frames and order them for display; empty when no parts."""
    if not parts:
        return pd.DataFrame()
    out = pd.concat(parts, ignore_index=True)
    keys = [c for c in sort_by if c in out.columns]
    return out.sort_values(keys, ignore_index=True) if keys else out


def compute(_data_store: Dict[str, Any], **kwargs) -> Dict[str, pd.DataFrame]:
    """
    Compute termination (lapse) experience for every benefit in the bundle.

    Parameters
    ----------
    _data_store : dict
        Shared store; supplies ``bundle_meta``, ``bundle_dir`` and ``benefits_available``.
    **kwargs
        Sidebar configuration, folded into ``AnalysisConfig``.

    Returns
    -------
    dict of str to pandas.DataFrame
        Keys from ``_TABLE_KEYS``; always present, empty when the bundle is unusable.
    """
    store = _data_store or {}
    meta = store.get("bundle_meta") or {}
    benefits = tuple(store.get("benefits_available") or ())
    empty = {key: pd.DataFrame() for key in _TABLE_KEYS}

    if not meta.get("ready") or not benefits:
        logger.warning("Bundle or benefits unavailable; lapse returns empty frames")
        return empty

    cfg = AnalysisConfig.from_store(store, **kwargs)
    try:
        out = _prepare(
            str(meta.get("fingerprint") or ""),
            str(store.get("bundle_dir") or ""),
            benefits,
            cfg.view(CONFIG_DEPS),
        )
    except Exception as exc:
        logger.error(f"Lapse analysis failed: {exc}", exc_info=True)
        return empty

    for key in _TABLE_KEYS:
        out.setdefault(key, pd.DataFrame())
    return out
