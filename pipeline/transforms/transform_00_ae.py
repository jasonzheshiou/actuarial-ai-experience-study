"""
transform_00_ae.py — Actual/Expected experience, overall and re-cut by factor.

Expected claims come from the bundle's own Layer-B assumption priced per policy-year
cell, so a factor cut is a true re-aggregation of the same cells rather than an
average of ratios. Every view the slides need is computed here in one pass; slides
slice these frames and never price anything.

Only policy-level dimensions are offered as factors (``rate_dimensions``): claims-only
attributes such as diagnosis or waiting period have no exposure denominator, so
splitting Expected by them would either be circular or move the generator's Layer-A
actuals into the denominator.

Input :  claims_raw__<Benefit>, bundle_meta, benefits_available
Output: ae_summary, ae_by_year, ae_by_factor, ae_by_factor_year, ae_spine,
        credibility_scores, chi_squared_test, assumption_coverage
"""

#: What the loading bar says while this step runs. The file name means nothing to
#: anyone reading the screen, so each step says for itself what it is doing.
STEP = "Building actual over expected"

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from pipeline.helpers._audit_census import (note_exclusion, note_flagged,
                                            note as census_note)
from pipeline.helpers._bundle import current_bundle, current_frames
from pipeline.helpers._cache import AnalysisConfig
from pipeline.helpers._exposure_basis import HAS_COLUMN, cells_for, price_by
from pipeline.helpers._logging import get_logger
from pipeline.helpers._schema import label_for, rate_dimensions
from pipeline.helpers._scoring import (
    chi_squared_from_counts,
    credibility_weighted_ae,
    credibility_z,
    oe_table_with_ci,
)

logger = get_logger(__name__)

CONFIG_DEPS: Tuple[str, ...] = (
    "confidence_level",
    "full_credibility_threshold",
    "scale_factor",
    "numerator_basis",
    "min_cohort_size",
)

#: Finest priced grain; credibility and goodness-of-fit are measured here so that
#: coarser views never average a ratio over cells of different exposure.
AE_SPINE: Tuple[str, ...] = ("Age", "Gender", "OccupationClass", "Year")

_TABLE_KEYS: Tuple[str, ...] = (
    "ae_summary", "ae_by_year", "ae_by_factor", "ae_by_factor_year", "ae_spine",
    "credibility_scores", "chi_squared_test", "assumption_coverage",
)


def _scored(
    priced: pd.DataFrame,
    dims: Sequence[str],
    cfg: AnalysisConfig,
    *,
    dimension: str = "",
    level_col: str = "",
) -> pd.DataFrame:
    """
    Attach A/E ratio, Byar interval, credibility and suppression to one aggregation.

    Parameters
    ----------
    priced : pandas.DataFrame
        Output of ``price_by`` for these dimensions.
    dims : sequence of str
        Grouping dimensions, used to build ``Level`` and ``Dimension`` by default.
    cfg : AnalysisConfig
        Confidence level, credibility threshold, rate basis and cohort floor.
    dimension : str, optional
        Override for the ``Dimension`` label. Used by the factor-by-year view so the
        factor keeps its own name and Year stays a separate column.
    level_col : str, optional
        Column to take ``Level`` from instead of joining every dimension. Set to the
        factor name so a level is not smeared with its year.

    Returns
    -------
    pandas.DataFrame
        A copy of ``priced`` with scoring columns added.
    """
    out = priced.copy()
    ci = oe_table_with_ci(out["ClaimCount"], out["ExpectedClaims"], cfg.confidence_level)
    out = pd.concat([out.reset_index(drop=True), ci.reset_index(drop=True)], axis=1)
    if level_col and level_col in out.columns:
        out["Level"] = out[level_col].astype(str)
    else:
        out["Level"] = (
            out[list(dims)].astype(str).agg(" | ".join, axis=1)
            if len(dims) > 1
            else out[dims[0]].astype(str)
        )
    out["Dimension"] = dimension or " + ".join(label_for(d) for d in dims)
    out["CredibilityZ"] = credibility_z(out["ClaimCount"], cfg.full_credibility_threshold)
    out["WeightedAE"] = credibility_weighted_ae(
        out["ClaimCount"], out["ExpectedClaims"], out["CredibilityZ"]
    )
    out["MeetsMinCohort"] = out["PersonYears"] >= cfg.min_cohort_size
    exposure = out["PersonYears"].replace(0, np.nan)
    out["ObservedRate"] = out["ClaimCount"] / exposure * cfg.scale_factor
    out["AssumptionRate"] = out["ExpectedClaims"] / exposure * cfg.scale_factor
    return out


def _prepare(fingerprint: str, bundle_dir: str, benefits: Tuple[str, ...], view: Tuple,
             store: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Build the overall, per-year and per-factor A/E views for every benefit.

    Parameters
    ----------
    fingerprint : str
        Bundle fingerprint, part of the grid cache key.
    bundle_dir : str
        Absolute bundle path.
    benefits : tuple of str
        Benefits present in the bundle.
    view : tuple of (str, Any)
        ``AnalysisConfig`` subset this module declares via ``CONFIG_DEPS``.

    Returns
    -------
    dict
        One entry per key in ``_TABLE_KEYS``; each a DataFrame, empty-but-typed when
        a benefit cannot be priced.
    """
    cfg = AnalysisConfig(**dict(view))
    frames = current_frames()
    grids = cells_for(bundle_dir, fingerprint, benefits, cfg.study_start, cfg.study_end)
    status = current_bundle()
    targets = dict(status.targets or {})
    calibrated = bool(status.assumption.calibrate_to_target) if status.assumption else True

    summary_rows: List[Dict[str, Any]] = []
    coverage_rows: List[Dict[str, Any]] = []
    chi_rows: List[Dict[str, Any]] = []
    spine_parts: List[pd.DataFrame] = []
    year_parts: List[pd.DataFrame] = []
    factor_parts: List[pd.DataFrame] = []
    factor_year_parts: List[pd.DataFrame] = []
    credibility_parts: List[pd.DataFrame] = []

    for benefit in benefits:
        cells = grids.get(benefit)
        claims = frames.get(f"claims_raw__{benefit}")
        _census_grid(store, benefit, frames.get("exposure_raw"), cells, cfg)
        if cells is None or cells.n_cells == 0 or claims is None:
            logger.warning(f"{benefit}: no grid or claims; A/E skipped")
            continue

        counts, unmatched = cells.claim_counts(claims, cfg.numerator_basis)

        year = _scored(price_by(cells, counts, ("Year",)), ("Year",), cfg)
        year.insert(0, "Benefit", benefit)
        year_parts.append(year)

        for dim in rate_dimensions(benefit):
            single = _scored(price_by(cells, counts, (dim,)), (dim,), cfg)
            single.insert(0, "Benefit", benefit)
            factor_parts.append(single)

            both = _scored(
                price_by(cells, counts, (dim, "Year")),
                (dim, "Year"),
                cfg,
                dimension=label_for(dim),
                level_col=dim,
            )
            both.insert(0, "Benefit", benefit)
            factor_year_parts.append(both)

            credibility_parts.append(both[[
                "Benefit", "Dimension", "Level", "PersonYears", "ClaimCount",
                "ExpectedClaims", "AERatio", "CredibilityZ", "WeightedAE", "MeetsMinCohort",
            ]])

        spine = price_by(cells, counts, AE_SPINE)
        spine.insert(0, "Benefit", benefit)
        spine = spine.rename(columns={"ClaimCount": "Actual"})
        with np.errstate(divide="ignore", invalid="ignore"):
            spine["AE"] = np.where(
                spine["ExpectedClaims"] > 0, spine["Actual"] / spine["ExpectedClaims"], np.nan
            )
        spine_parts.append(spine)

        chi = chi_squared_from_counts(spine["Actual"], spine["ExpectedClaims"])
        chi["Benefit"] = benefit
        chi["NumeratorBasis"] = cfg.numerator_basis
        chi_rows.append(chi)

        observed = float(spine["Actual"].sum())
        expected = float(spine["ExpectedClaims"].sum())
        person_years = float(spine["PersonYears"].sum())
        overall = oe_table_with_ci([observed], [expected], cfg.confidence_level).iloc[0]
        z = float(credibility_z([observed], cfg.full_credibility_threshold)[0])
        target = float(targets.get(benefit, 0) or 0.0)
        summary_rows.append({
            "Benefit": benefit,
            "ClaimCount": int(observed),
            "ExpectedClaims": expected,
            "PersonYears": person_years,
            "AERatio": observed / expected if expected > 0 else np.nan,
            "LowerCI": overall["LowerCI"],
            "UpperCI": overall["UpperCI"],
            "CredibilityZ": z,
            "WeightedAE": float(credibility_weighted_ae([observed], [expected], [z])[0]),
            "ObservedRate": observed / person_years * cfg.scale_factor if person_years else np.nan,
            "AssumptionRate": expected / person_years * cfg.scale_factor if person_years else np.nan,
            "UnmatchedClaims": int(unmatched),
            "NumeratorBasis": cfg.numerator_basis,
            "ConfidenceLevel": cfg.confidence_level,
            # Disclosure only, never a divisor: the assumption is taken as generated, so
            # TargetOverAssumption is the constant the generator itself used to anchor
            # expected onto its claim target (~1.0 when the bundle ships
            # calibrate_to_target false, larger when it ships true).
            "ClaimTarget": target,
            "TargetOverAssumption": target / expected if expected > 0 else np.nan,
            "ExperienceVsTarget": observed / target if target > 0 else np.nan,
            "CalibratedToTarget": calibrated,
        })

        note = cells.assumption_note or {}
        coverage_rows.append({
            "Benefit": benefit,
            "PersonYears": person_years,
            "Cells": int(len(spine)),
            "AgeOutsideTablePersonYears": float(note.get("age_out_of_range_person_years", 0.0)),
            "OccupationUnmatchedPersonYears": float(note.get("occupation_unmatched_person_years", 0.0)),
            "AgesClampedRatherThanDefaulted": bool(note.get("clamped_ages", False)),
        })

    result: Dict[str, Any] = {
        "ae_summary": pd.DataFrame(summary_rows),
        "ae_by_year": _concat(year_parts, ("Benefit", "Year")),
        "ae_by_factor": _concat(factor_parts, ("Benefit", "Dimension", "Level")),
        "ae_by_factor_year": _concat(factor_year_parts, ("Benefit", "Dimension", "Level", "Year")),
        "ae_spine": _concat(spine_parts, ("Benefit",) + AE_SPINE),
        "credibility_scores": _concat(credibility_parts, ("Benefit", "Dimension", "Level")),
        "chi_squared_test": pd.DataFrame(chi_rows),
        "assumption_coverage": pd.DataFrame(coverage_rows),
    }
    logger.info(
        f"A/E: {len(summary_rows)} benefits, basis={cfg.numerator_basis}, "
        f"{len(result['ae_spine']):,} priced spine cells"
    )
    return result


def _concat(parts: List[pd.DataFrame], sort_by: Sequence[str]) -> pd.DataFrame:
    """Stack per-benefit frames and order them for display; empty when no parts."""
    if not parts:
        return pd.DataFrame()
    out = pd.concat(parts, ignore_index=True)
    keys = [c for c in sort_by if c in out.columns]
    return out.sort_values(keys, ignore_index=True) if keys else out


def compute(_data_store: Dict[str, Any], **kwargs) -> Dict[str, pd.DataFrame]:
    """
    Compute every A/E view the dashboard shows.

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
        logger.warning("Bundle or benefits unavailable; A/E returns empty frames")
        return empty

    cfg = AnalysisConfig.from_store(store, **kwargs)
    try:
        out = _prepare(
            str(meta.get("fingerprint") or ""),
            str(store.get("bundle_dir") or ""),
            benefits,
            cfg.view(CONFIG_DEPS),
            store=store,
        )
    except Exception as exc:
        logger.error(f"A/E analysis failed: {exc}", exc_info=True)
        return empty

    for key in _TABLE_KEYS:
        out.setdefault(key, pd.DataFrame())

    # A cell withheld by the reporting rules is a decision, not an absence: the row is
    # still in the frame, and a reader who cannot see the withholding will conclude there
    # was nothing there. Counted here, over the finished frames, so it matches what the
    # pages actually suppressed rather than what some earlier stage intended.
    for key, frame in out.items():
        column = getattr(frame, "columns", None)
        if column is not None and "MeetsMinCohort" in column:
            withheld = int((~frame["MeetsMinCohort"].astype(bool)).sum())
            if withheld:
                note_flagged(store, stage="transform_00_ae",
                             rule=f"person-years below min_cohort_size = {cfg.min_cohort_size:g}",
                             count=withheld, of=key,
                             detail="row kept in the frame, reported as suppressed")
    return out


def _census_grid(store: Optional[Dict[str, Any]], benefit: str, exposure, cells,
                 cfg: AnalysisConfig) -> None:
    """
    Record what the exposure grid dropped, at the point it was dropped.

    ``build_cells`` silently loses policies in two ways: a policy that is not attached
    carries no exposure at all, and an attached policy whose in-force period falls outside
    the study window contributes nothing either. Both are legitimate — and both change what
    a ratio means, so an audit trail that reports only the survivors is reporting a cohort
    nobody chose. The counts come from the same arrays the grid was built from, so they
    cannot disagree with it.
    """
    if store is None or exposure is None or not len(exposure):
        return
    column = HAS_COLUMN.get(benefit)
    attached = int(exposure[column].astype(bool).sum()) if column in getattr(exposure, "columns", ()) \
        else len(exposure)
    if column in getattr(exposure, "columns", ()):
        note_exclusion(store, stage="transform_00_ae", reason="policy not attached",
                       rows=len(exposure) - attached, of=f"exposure_raw [{benefit}]",
                       detail=f"{attached:,} of {len(exposure):,} policies attached for this benefit")
    contributing = int(len(np.unique(cells.policy_pos))) if cells is not None \
        and len(cells.policy_pos) else 0
    note_exclusion(store, stage="transform_00_ae",
                   reason=f"no exposure inside {cfg.study_start} to {cfg.study_end}",
                   rows=max(attached - contributing, 0), of=f"exposure_raw [{benefit}]",
                   detail=f"{contributing:,} attached policies contributed exposure")
    note = dict(getattr(cells, "assumption_note", {}) or {}) if cells is not None else {}
    if note:
        pieces = []
        if note.get("priced") is not None:
            pieces.append(f"{int(note['priced']):,} cells priced")
        if note.get("total_expected") is not None:
            pieces.append(f"{float(note['total_expected']):,.1f} expected claims")
        if note.get("age_out_of_range"):
            pieces.append(f"{int(note['age_out_of_range']):,} cells outside the priced age "
                          f"range ({float(note.get('age_out_of_range_person_years') or 0):,.0f} "
                          "person-years)")
        if pieces:
            census_note(store, f"{benefit} expected side — " + "; ".join(pieces))
