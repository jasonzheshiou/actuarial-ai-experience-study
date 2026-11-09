"""
transform_02_recovery.py — IP termination/recovery experience as an A/E line.

Incidence A/E counts new claims; this measures the continuation side. Each IP claim is
open for a run of monthly cells, and in every cell there is an assumed probability of
recovering (returning to work) taken from the bundle's Layer-B `assumed_recovery_curves`
for that claim's diagnosis. Summing those probabilities over the cells a claim actually
occupied gives expected recoveries; observed recoveries are the claims that terminated by
recovery. Their ratio is the recovery A/E, so a value below 1.0 means claimants are
recovering more slowly than assumed.

Exposure convention matches the generator's own termination analysis: a claim with final
duration d is exposed in duration months 0..d-1, a recovery is one event in month d-1,
and only months whose start falls before the study end are counted — a claim capped at the
maximum benefit period still carries the full duration, so without that restriction
exposure would be counted past the end of observation.

Unlike lapse, this line has a genuine expected side, which is why it is reported as A/E
and shown alongside the four benefit lines. Expected claim-months are grouped by the
calendar year in which each month falls, so the line shares the year axis of the
incidence views.
"""

#: What the loading bar says while this step runs. The file name means nothing to
#: anyone reading the screen, so each step says for itself what it is doing.
STEP = "Building the IP termination line"

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

from pipeline.helpers._bundle import current_bundle, current_frames
from pipeline.helpers._cache import AnalysisConfig
from pipeline.helpers._exposure_basis import POLICY_DIMS
from pipeline.helpers._logging import get_logger
from pipeline.helpers._measure import RECOVERY
from pipeline.helpers._schema import label_for
from pipeline.helpers._scoring import (
    credibility_weighted_ae,
    credibility_z,
    oe_table_with_ci,
)

logger = get_logger(__name__)

CONFIG_DEPS: Tuple[str, ...] = (
    "confidence_level", "full_credibility_threshold", "scale_factor", "min_cohort_size",
)

_TABLE_KEYS: Tuple[str, ...] = (
    "recovery_summary", "recovery_by_year", "recovery_by_factor", "recovery_by_factor_year",
)

#: Termination reason the generator uses for a return to work.
RECOVERED_LABEL = "Recovery/Return to Work"
#: A month is 30 days in the generator's recovery simulation.
MONTH_DAYS = 30
#: Diagnosis is the dimension the assumed curves are actually keyed on.
DIAGNOSIS = "PrimaryDiagnosisCategory"


def _scored(grouped: pd.DataFrame, dims: Sequence[str], cfg: AnalysisConfig) -> pd.DataFrame:
    """
    Attach A/E ratio, Byar interval and credibility to one recovery aggregation.

    Mirrors ``transform_00_ae._scored`` so both kinds of line carry identical columns.
    Transforms do not import one another, so the scoring step is deliberately repeated
    rather than shared through a private module.

    Parameters
    ----------
    grouped : pandas.DataFrame
        Aggregated rows carrying ClaimCount and ExpectedClaims.
    dims : sequence of str
        Grouping columns, used for ``Level`` and ``Dimension``.
    cfg : AnalysisConfig
        Confidence level, credibility threshold, rate basis and cohort floor.

    Returns
    -------
    pandas.DataFrame
    """
    out = grouped.copy()
    ci = oe_table_with_ci(out["ClaimCount"], out["ExpectedClaims"], cfg.confidence_level)
    out = pd.concat([out.reset_index(drop=True), ci.reset_index(drop=True)], axis=1)
    names = list(dims)
    if not names:
        out["Level"] = "All durations"
    elif len(names) == 1:
        out["Level"] = out[names[0]].astype(str)
    else:
        out["Level"] = out[names].astype(str).agg(" | ".join, axis=1)
    out["Dimension"] = " + ".join(label_for(d) for d in names)
    out["CredibilityZ"] = credibility_z(out["ClaimCount"], cfg.full_credibility_threshold)
    out["WeightedAE"] = credibility_weighted_ae(
        out["ClaimCount"], out["ExpectedClaims"], out["CredibilityZ"]
    )
    out["MeetsMinCohort"] = out["PersonYears"] >= cfg.min_cohort_size
    exposure = out["PersonYears"].replace(0, np.nan)
    out["ObservedRate"] = out["ClaimCount"] / exposure * cfg.scale_factor
    out["AssumptionRate"] = out["ExpectedClaims"] / exposure * cfg.scale_factor
    return out


def _exposed_months(
    claims: pd.DataFrame,
    curves: Dict[str, List[float]],
    window_start: pd.Timestamp,
    window_end: pd.Timestamp,
) -> pd.DataFrame:
    """
    Explode IP claims into the exposed monthly cells inside one analysis window.

    Parameters
    ----------
    claims : pandas.DataFrame
        Canonical IP claims frame.
    curves : dict of str to list of float
        Assumed monthly recovery probability per diagnosis category.
    window_start, window_end : pandas.Timestamp
        Selected study window. A month is exposed when it starts on or after the opening
        bound and strictly before the closing one — the same strict end convention the
        generator's own termination analysis uses, which is what lets the whole-window
        result match the bundle's report exactly.

    Returns
    -------
    pandas.DataFrame
        One row per exposed claim-month, with ExperienceYear, the policy-level
        dimensions, ``ClaimCount`` (0 or 1 recovery) and ``ExpectedClaims` (the assumed
        recovery probability for that cell). Empty when no claim is exposed.
    """
    durations = pd.to_numeric(claims["ClaimDurationMonths"], errors="coerce").fillna(0).to_numpy()
    durations = durations.astype(np.int64)
    onsets = pd.to_datetime(claims["ClaimOnsetDate"]).to_numpy("datetime64[D]")
    diagnoses = claims[DIAGNOSIS].astype(str).to_numpy()
    recovered = (claims["TerminationReason"].astype(str) == RECOVERED_LABEL).to_numpy()

    known = {name: i for i, name in enumerate(curves)}
    width = max(len(curve) for curve in curves.values())
    matrix = np.full((len(curves), width), np.nan)
    for name, index in known.items():
        curve = curves[name]
        matrix[index, : len(curve)] = curve
    codes = np.array([known.get(d, -1) for d in diagnoses], dtype=np.int64)

    start64 = np.datetime64(window_start.date())
    end64 = np.datetime64(window_end.date())
    usable = (codes >= 0) & (durations > 0) & (onsets < end64)
    if not usable.any():
        return pd.DataFrame()

    idx = np.flatnonzero(usable)
    months = np.arange(width, dtype=np.int64)
    starts = onsets[idx][:, None] + (months[None, :] * MONTH_DAYS).astype("timedelta64[D]")
    exposed = (starts >= start64) & (starts < end64) & (durations[idx][:, None] > months[None, :])

    rows, cols = np.nonzero(exposed)
    claim_of_row = idx[rows]
    rate = np.where(
        codes[claim_of_row] >= 0,
        matrix[codes[claim_of_row], np.minimum(cols, width - 1)],
        np.nan,
    )
    events = recovered[claim_of_row] & (durations[claim_of_row] - 1 == cols)

    out = pd.DataFrame(
        {
            "ExperienceYear": pd.DatetimeIndex(starts[rows, cols]).year.astype(np.int32),
            "ClaimCount": events.astype(np.int64),
            "ExpectedClaims": np.asarray(rate, dtype=np.float64),
            DIAGNOSIS: diagnoses[claim_of_row],
            "_claim": claim_of_row,
        }
    )
    for column in ("Gender", "OccupationClass"):
        if column in claims.columns:
            out[column] = claims[column].astype(str).to_numpy()[claim_of_row]
    return out


def _claims_with_policy_attrs(
    claims: pd.DataFrame, exposure: pd.DataFrame | None
) -> pd.DataFrame:
    """
    Bring the policy-level attributes a claims frame does not carry onto each claim.

    IP claims arrive with Gender and OccupationClass only. Smoker status, state, channel,
    premium basis and super status live on the exposure frame, so without this join the
    recovery line would silently offer three factors where the incidence lines offer
    seven.

    Parameters
    ----------
    claims : pandas.DataFrame
        Canonical IP claims frame.
    exposure : pandas.DataFrame or None
        Canonical exposure frame; absent or empty leaves ``claims`` unchanged.

    Returns
    -------
    pandas.DataFrame
        A copy of ``claims`` with any missing policy dimension mapped in by PolicyID.
    """
    out = claims.copy()
    if exposure is None or exposure.empty or "PolicyID" not in out.columns:
        return out
    lookup = exposure.drop_duplicates("PolicyID").set_index("PolicyID")
    for column in POLICY_DIMS:
        if column in out.columns or column not in lookup.columns:
            continue
        out[column] = out["PolicyID"].map(lookup[column])
    return out


def _attach_policy_dimensions(months: pd.DataFrame, claims: pd.DataFrame) -> pd.DataFrame:
    """
    Bring policy-level attributes onto exposed months through the claim's PolicyID.

    Parameters
    ----------
    months : pandas.DataFrame
        Output of ``_exposed_months``, ordered by claim position.
    claims : pandas.DataFrame
        Canonical IP claims frame, aligned to ``months`` by position.

    Returns
    -------
    pandas.DataFrame
        ``months`` with any missing policy dimensions joined on.
    """
    if "_claim" not in months.columns:
        return months
    order = months["_claim"].to_numpy()
    for column in POLICY_DIMS:
        if column in months.columns or column not in claims.columns:
            continue
        months[column] = claims[column].astype(str).to_numpy()[order]
    return months.drop(columns=["_claim"])


def _aggregate(
    months: pd.DataFrame, dims: Sequence[str], cfg: AnalysisConfig
) -> pd.DataFrame:
    """
    Sum exposed months into one scored A/E view.

    Parameters
    ----------
    months : pandas.DataFrame
        Exposed claim-month cells.
    dims : sequence of str
        Grouping columns.
    cfg : AnalysisConfig
        Scoring configuration.

    Returns
    -------
    pandas.DataFrame
        Scored rows with ``PersonYears`` expressed as disabled-claim years.
    """
    grouped = (
        months.groupby(list(dims), observed=True, sort=True)
        .agg(
            ClaimCount=("ClaimCount", "sum"),
            ExpectedClaims=("ExpectedClaims", "sum"),
            Cells=("ClaimCount", "size"),
        )
        .reset_index()
    )
    grouped["PersonYears"] = grouped["Cells"] / 12.0
    return _scored(grouped, dims, cfg)


def _prepare(fingerprint: str, benefits: Tuple[str, ...], view: Tuple) -> Dict[str, Any]:
    """
    Build the recovery A/E summary, yearly path and factor cuts.

    Parameters
    ----------
    fingerprint : str
        Bundle fingerprint, logged for traceability.
    benefits : tuple of str
        Benefits in the bundle; the recovery line needs IP to be present.
    view : tuple of (str, Any)
        ``AnalysisConfig`` subset declared by ``CONFIG_DEPS``.

    Returns
    -------
    dict
        One entry per key in ``_TABLE_KEYS``, each carrying a Benefit column of
        ``RECOVERY`` so the frames merge with the incidence views.
    """
    cfg = AnalysisConfig(**dict(view))
    empty = {key: pd.DataFrame() for key in _TABLE_KEYS}
    if "IP" not in benefits:
        return empty

    status = current_bundle()
    curves = (status.recovery_curves or {}).get("IP") or {}
    if not curves:
        logger.warning("Bundle carries no assumed recovery curves; the recovery line stays empty")
        return empty

    claims = current_frames().get("claims_raw__IP")
    if claims is None or claims.empty:
        return empty
    claims = _claims_with_policy_attrs(claims, current_frames().get("exposure_raw"))

    # Driven by the selected analysis window, not the bundle's own span, so narrowing
    # the window shrinks recovery exposure like every other line. The end bound stays
    # exclusive to match the generator's termination analysis exactly at full span.
    months = _exposed_months(
        claims, curves, pd.Timestamp(cfg.study_start), pd.Timestamp(cfg.study_end)
    )
    if months.empty:
        return empty
    months = _attach_policy_dimensions(months, claims)

    dims: List[str] = [d for d in (*POLICY_DIMS, DIAGNOSIS) if d in months.columns]

    by_year = _aggregate(months, ("ExperienceYear",), cfg).rename(
        columns={"ExperienceYear": "Year"}
    )
    by_year["Year"] = by_year["Year"].astype(int)
    by_year["Dimension"] = "Experience year"
    by_year["Level"] = by_year["Year"].astype(str)

    factor_parts: List[pd.DataFrame] = []
    factor_year_parts: List[pd.DataFrame] = []
    for dim in dims:
        factor_parts.append(_aggregate(months, (dim,), cfg))
        both = _aggregate(months, (dim, "ExperienceYear"), cfg).rename(
            columns={"ExperienceYear": "Year"}
        )
        both["Year"] = both["Year"].astype(int)
        # Match the incidence frames' contract: Dimension names the factor alone and
        # Level is the factor level, so the two frame sets merge and filter alike.
        both["Dimension"] = label_for(dim)
        both["Level"] = both[dim].astype(str)
        factor_year_parts.append(both)

    totals = pd.DataFrame(
        {
            "ClaimCount": [int(months["ClaimCount"].sum())],
            "ExpectedClaims": [float(months["ExpectedClaims"].sum())],
            "PersonYears": [float(len(months)) / 12.0],
        }
    )
    summary = _scored(totals, (), cfg)
    summary["Dimension"] = "All durations"

    frames: Dict[str, pd.DataFrame] = {
        "recovery_summary": summary,
        "recovery_by_year": by_year,
        "recovery_by_factor": (
            pd.concat(factor_parts, ignore_index=True) if factor_parts else pd.DataFrame()
        ),
        "recovery_by_factor_year": (
            pd.concat(factor_year_parts, ignore_index=True)
            if factor_year_parts
            else pd.DataFrame()
        ),
    }
    for frame in frames.values():
        frame["Benefit"] = RECOVERY

    logger.info(
        f"Recovery A/E (bundle {fingerprint}): {int(summary['ClaimCount'].iloc[0]):,} recoveries "
        f"against {float(summary['ExpectedClaims'].iloc[0]):,.0f} expected "
        f"over {float(summary['PersonYears'].iloc[0]):,.0f} disabled-claim years"
    )
    return frames


def compute(_data_store: Dict[str, Any], **kwargs) -> Dict[str, pd.DataFrame]:
    """
    Compute the IP termination A/E line.

    Parameters
    ----------
    _data_store : dict
        Shared store; supplies ``bundle_meta`` and ``benefits_available``.
    **kwargs
        Sidebar configuration, folded into ``AnalysisConfig``.

    Returns
    -------
    dict of str to pandas.DataFrame
        Keys from ``_TABLE_KEYS`` plus the ``recovery_available`` flag the measure
        selector reads, so a bundle without recovery assumptions hides the line instead
        of showing it at zero.
    """
    store = _data_store or {}
    meta = store.get("bundle_meta") or {}
    benefits = tuple(store.get("benefits_available") or ())
    empty = {**{key: pd.DataFrame() for key in _TABLE_KEYS}, "recovery_available": False}

    if not meta.get("ready") or not benefits:
        return empty

    cfg = AnalysisConfig.from_store(store, **kwargs)
    try:
        out = _prepare(str(meta.get("fingerprint") or ""), benefits, cfg.view(CONFIG_DEPS))
    except Exception as exc:
        logger.error(f"Recovery analysis failed: {exc}", exc_info=True)
        return empty

    for key in _TABLE_KEYS:
        out.setdefault(key, pd.DataFrame())
    out["recovery_available"] = not out["recovery_by_year"].empty
    return out
