"""
_schema.py — Generator bundle schema, canonical column mapping, and per-benefit
dimension applicability.

The generator emits snake_case columns and a different column set per benefit. This
module is the single place that knows about it: it renames to the canonical
PascalCase names the rest of the pipeline expects, coerces the generator's
``date32`` columns to real datetimes, and declares which dimensions can carry a
rate versus a claim-mix composition.

Used by:
- loaders (canonicalising every frame as it is read)
- transforms (dimension applicability, band specs, amount columns)
- _canonical_cols.py (kept as a compatibility shim)
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Rename maps
# ---------------------------------------------------------------------------

EXPOSURE_RENAME: Dict[str, str] = {
    "policy_id": "PolicyID",
    "date_of_birth": "DateOfBirth",
    "gender": "Gender",
    "occupation_class": "OccupationClass",
    "smoker_status": "SmokerStatus",
    "state": "State",
    "distribution_channel": "DistributionChannel",
    "premium_type": "PremiumType",
    "inside_super": "InsideSuper",
    "policy_issue_date": "PolicyIssueDate",
    "policy_expiry_date": "PolicyExpiryDate",
    "death_sum_insured": "DeathSumInsured",
    "ci_sum_insured": "CISumInsured",
    "tpd_sum_insured": "TPDSumInsured",
    "ip_monthly_benefit": "IPMonthlyBenefit",
    "has_death": "HasDeath",
    "has_ci": "HasCI",
    "has_tpd": "HasTPD",
    "has_ip": "HasIP",
    "death_lapse_date": "DeathLapseDate",
    "ci_lapse_date": "CILapseDate",
    "tpd_lapse_date": "TPDLapseDate",
    "ip_lapse_date": "IPLapseDate",
}

# Columns shared by every claims file (Death, CI, TPD and IP all carry these).
SHARED_CLAIM_RENAME: Dict[str, str] = {
    "claim_id": "ClaimID",
    "policy_id": "PolicyID",
    "claim_onset_date": "ClaimOnsetDate",
    "attained_age_at_onset": "AttainedAgeAtOnset",
    "gender": "Gender",
    "occupation_class": "OccupationClass",
    "claim_outcome": "ClaimOutcome",
    "decline_reason": "DeclineReason",
    "primary_diagnosis_category": "PrimaryDiagnosisCategory",
    "specific_diagnosis": "SpecificDiagnosis",
}

CLAIM_RENAME_BY_BENEFIT: Dict[str, Dict[str, str]] = {
    "Death": {"death_sum_insured": "SumInsured"},
    "CI": {"ci_sum_insured": "SumInsured"},
    "TPD": {
        "tpd_sum_insured": "SumInsured",
        "tpd_waiting_period": "WaitingPeriod",
        "tpd_benefit_period": "BenefitPeriod",
        "tpd_definition": "TPDDefinition",
    },
    "IP": {
        "ip_monthly_benefit": "MonthlyBenefit",
        "ip_waiting_period": "WaitingPeriod",
        "ip_benefit_period": "BenefitPeriod",
        "is_recovered": "IsRecovered",
        "recovery_date": "RecoveryDate",
        "termination_reason": "TerminationReason",
        "claim_duration_months": "ClaimDurationMonths",
        "months_paid": "MonthsPaid",
    },
}

# ---------------------------------------------------------------------------
# Date and boolean columns needing coercion
# ---------------------------------------------------------------------------

EXPOSURE_DATES: Tuple[str, ...] = (
    "DateOfBirth", "PolicyIssueDate", "PolicyExpiryDate",
    "DeathLapseDate", "CILapseDate", "TPDLapseDate", "IPLapseDate",
)
CLAIM_DATES: Tuple[str, ...] = ("ClaimOnsetDate", "RecoveryDate")
EXPOSURE_BOOLS: Tuple[str, ...] = ("HasDeath", "HasCI", "HasTPD", "HasIP")

# Yes/No strings match the generator's own lapse multiplier keys.
SUPER_TRUE = ("Yes", "True", "TRUE", "true", "1")
SUPER_FALSE = ("No", "False", "FALSE", "false", "0")

# ---------------------------------------------------------------------------
# Dimension applicability
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Dimension:
    """
    A grouping dimension and where it can be sourced from.

    Attributes
    ----------
    canonical : str
        Canonical column name.
    label : str
        Human-readable label for charts and selectors.
    on_exposure : bool
        Present on the policy-level exposure frame.
    on_claims : bool
        Present on claims frames.
    benefit_specific : tuple of str
        Benefits for which the column exists at all; empty means all benefits.
    """

    canonical: str
    label: str
    on_exposure: bool = False
    on_claims: bool = False
    benefit_specific: Tuple[str, ...] = ()


# Policy-level attributes. Claims inherit these through a PolicyID join, which is
# what makes rates by these dimensions possible at all.
POLICY_DIMENSIONS: Tuple[Dimension, ...] = (
    Dimension("Gender", "Gender", on_exposure=True, on_claims=True),
    Dimension("OccupationClass", "Occupation Class", on_exposure=True, on_claims=True),
    Dimension("SmokerStatus", "Smoker Status", on_exposure=True),
    Dimension("State", "State", on_exposure=True),
    Dimension("DistributionChannel", "Distribution Channel", on_exposure=True),
    Dimension("PremiumType", "Premium Type", on_exposure=True),
    Dimension("InsideSuper", "Inside Super", on_exposure=True),
)

# Claim-level attributes with no policy counterpart, so they carry a claim
# *composition* but never a rate: there is no exposure denominator for them.
CLAIM_ONLY_DIMENSIONS: Tuple[Dimension, ...] = (
    Dimension("PrimaryDiagnosisCategory", "Diagnosis", on_claims=True,
              benefit_specific=("CI", "TPD", "IP")),
    Dimension("SpecificDiagnosis", "Specific Diagnosis", on_claims=True,
              benefit_specific=("CI", "TPD", "IP")),
    Dimension("WaitingPeriod", "Waiting Period", on_claims=True,
              benefit_specific=("TPD", "IP")),
    Dimension("BenefitPeriod", "Benefit Period", on_claims=True,
              benefit_specific=("TPD", "IP")),
    Dimension("TPDDefinition", "TPD Definition", on_claims=True,
              benefit_specific=("TPD",)),
)

ALL_DIMENSIONS: Tuple[Dimension, ...] = POLICY_DIMENSIONS + CLAIM_ONLY_DIMENSIONS

# The exposure column holding benefit-attachment flags and lapse dates per benefit.
HAS_COLUMN: Dict[str, str] = {"Death": "HasDeath", "CI": "HasCI", "TPD": "HasTPD", "IP": "HasIP"}
LAPSE_COLUMN: Dict[str, str] = {
    "Death": "DeathLapseDate", "CI": "CILapseDate", "TPD": "TPDLapseDate", "IP": "IPLapseDate",
}
SUM_INSURED_COLUMN: Dict[str, str] = {
    "Death": "DeathSumInsured", "CI": "CISumInsured", "TPD": "TPDSumInsured", "IP": "IPMonthlyBenefit",
}
# Canonical amount column on a benefit's claims frame, and how to label it.
AMOUNT_COLUMN: Dict[str, str] = {
    "Death": "SumInsured", "CI": "SumInsured", "TPD": "SumInsured", "IP": "MonthlyBenefit",
}
AMOUNT_LABEL: Dict[str, str] = {
    "Death": "Sum Insured", "CI": "Sum Insured", "TPD": "Sum Insured", "IP": "Monthly Benefit",
}
# IP is priced as a monthly benefit, so the lump-sum edges are meaningless for it.
BAND_EDGES: Dict[str, Sequence[float]] = {
    "Death": (0, 250_000, 500_000, 750_000, 1_000_000, 2_000_000, float("inf")),
    "CI": (0, 250_000, 500_000, 750_000, 1_000_000, 2_000_000, float("inf")),
    "TPD": (0, 250_000, 500_000, 750_000, 1_000_000, 2_000_000, float("inf")),
    "IP": (0, 2_000, 4_000, 6_000, 8_000, 12_000, float("inf")),
}
BAND_LABELS: Dict[str, Sequence[str]] = {
    "Death": ("<250k", "250k-500k", "500k-750k", "750k-1M", "1M-2M", "2M+"),
    "CI": ("<250k", "250k-500k", "500k-750k", "750k-1M", "1M-2M", "2M+"),
    "TPD": ("<250k", "250k-500k", "500k-750k", "750k-1M", "1M-2M", "2M+"),
    "IP": ("<2k/mth", "2k-4k/mth", "4k-6k/mth", "6k-8k/mth", "8k-12k/mth", "12k+/mth"),
}

# Benchmark tables span a fixed age range; grid cells outside it cannot be priced.
BENCHMARK_AGE_MIN = 18
BENCHMARK_AGE_MAX = 70

# Required canonical columns per frame kind, used for validation logging only.
REQUIRED_EXPOSURE: Tuple[str, ...] = (
    "PolicyID", "DateOfBirth", "Gender", "OccupationClass",
    "PolicyIssueDate", "PolicyExpiryDate", "HasDeath", "HasCI", "HasTPD", "HasIP",
)
REQUIRED_CLAIMS: Tuple[str, ...] = ("ClaimID", "PolicyID", "ClaimOnsetDate", "ClaimOutcome")

BENCHMARK_PREFIX: Dict[str, str] = {
    "Death": "DeathMortalityRatePer1000",
    "CI": "CIIncidenceRatePer1000",
    "TPD": "TPDIncidenceRatePer1000",
    "IP": "IPIncidenceRatePer1000",
}

CLAIM_OUTCOMES: Tuple[str, ...] = ("Accepted", "Declined", "Withdrawn", "Pending")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def benefit_dimensions(benefit: str, kind: str = "any") -> List[Dimension]:
    """
    Dimensions that exist for a given benefit.

    Parameters
    ----------
    benefit : str
        Benefit key.
    kind : str
        "rate" for policy-level dimensions that can carry a per-exposure rate,
        "composition" for claims-only dimensions, "any" for both.

    Returns
    -------
    list of Dimension
    """
    pool = {
        "rate": POLICY_DIMENSIONS,
        "composition": CLAIM_ONLY_DIMENSIONS,
        "any": ALL_DIMENSIONS,
    }.get(kind, ALL_DIMENSIONS)
    return [d for d in pool if not d.benefit_specific or benefit in d.benefit_specific]


def rate_dimensions(benefit: str) -> List[str]:
    """Canonical names of dimensions usable as rate groupings for a benefit."""
    return [d.canonical for d in benefit_dimensions(benefit, "rate")]


def composition_dimensions(benefit: str) -> List[str]:
    """Canonical names of claims-only dimensions (claim mix, never a rate)."""
    return [d.canonical for d in benefit_dimensions(benefit, "composition")]


def label_for(canonical: str) -> str:
    """
    Human-readable label for a canonical column name.

    Parameters
    ----------
    canonical : str

    Returns
    -------
    str
        The declared label, else the name with capitals split apart.
    """
    for dim in ALL_DIMENSIONS:
        if dim.canonical == canonical:
            return dim.label
    return canonical.replace("Band", " Band").replace("Count", " Count")


def _coerce_bool(series: pd.Series) -> pd.Series:
    """Broadly convert bool/int/string columns to boolean, defaulting to False."""
    if series.dtype == bool:
        return series
    text = series.astype(str).str.strip().str.lower()
    mapping = {t.lower(): True for t in SUPER_TRUE} | {f.lower(): False for f in SUPER_FALSE}
    return text.map(mapping).fillna(False).astype(bool)


def to_canonical(df: pd.DataFrame, kind: str = "exposure", benefit: Optional[str] = None) -> pd.DataFrame:
    """
    Normalise a raw bundle frame into the pipeline's canonical contract.

    Renames snake_case to PascalCase, coerces every date column exactly once (the
    generator stores ``date32``, which pandas loads as objects holding
    ``datetime.date``, so any ``.dt`` access fails untouched), and normalises
    boolean flags. Columns are validated but never invented: a missing optional
    column stays missing so applicability can be computed rather than assumed.

    Parameters
    ----------
    df : pandas.DataFrame
        Raw frame as read from the bundle.
    kind : str
        "exposure" or "claims".
    benefit : str, optional
        Benefit key; required for claims so the benefit-specific rename applies.

    Returns
    -------
    pandas.DataFrame
        Canonicalised copy.
    """
    out = df.copy()

    if kind == "claims":
        rename = dict(SHARED_CLAIM_RENAME)
        rename.update(CLAIM_RENAME_BY_BENEFIT.get(benefit or "", {}))
        dates, bools, required = CLAIM_DATES, (), REQUIRED_CLAIMS
    else:
        rename = dict(EXPOSURE_RENAME)
        dates, bools = EXPOSURE_DATES, EXPOSURE_BOOLS
        required = REQUIRED_EXPOSURE

    out = out.rename(columns={c: rename[c] for c in out.columns if c in rename})

    for col in dates:
        if col in out.columns:
            out[col] = pd.to_datetime(out[col], errors="coerce")

    if "InsideSuper" in out.columns:
        text = out["InsideSuper"].astype(str).str.strip()
        out["InsideSuper"] = text.where(text.isin(SUPER_TRUE + SUPER_FALSE), "No").map(
            {**{t: "Yes" for t in SUPER_TRUE}, **{f: "No" for f in SUPER_FALSE}}
        ).fillna("No")

    for col in bools:
        if col in out.columns:
            out[col] = _coerce_bool(out[col])

    missing = [c for c in required if c not in out.columns]
    if missing:
        logger.warning(f"{kind} frame{' for ' + benefit if benefit else ''} missing columns: {missing}")

    return out


def available_columns(*frames: Optional[pd.DataFrame]) -> List[str]:
    """
    Columns present in every supplied frame, in first-frame order.

    Parameters
    ----------
    *frames : pandas.DataFrame or None
        Frames to intersect; None entries are ignored.

    Returns
    -------
    list of str
    """
    real = [f for f in frames if isinstance(f, pd.DataFrame) and not f.empty]
    if not real:
        return []
    common = set(real[0].columns)
    for frame in real[1:]:
        common &= set(frame.columns)
    return [c for c in real[0].columns if c in common]


def usable_dimensions(
    benefit: str,
    claims: Optional[pd.DataFrame],
    exposure: Optional[pd.DataFrame],
    kind: str = "rate",
) -> List[str]:
    """
    Dimensions actually present in the loaded frames, filtered by applicability.

    Parameters
    ----------
    benefit : str
        Benefit key.
    claims : pandas.DataFrame or None
        Canonical claims frame for the benefit.
    exposure : pandas.DataFrame or None
        Canonical exposure frame.
    kind : str
        "rate" or "composition".

    Returns
    -------
    list of str
        Canonical column names safe to group by.
    """
    declared = {d.canonical for d in benefit_dimensions(benefit, kind)}
    have: set = set(claims.columns) if claims is not None else set()
    if kind == "rate" and exposure is not None:
        # Policy-level attributes reach claims through the PolicyID join, so
        # presence on exposure alone is enough.
        have |= set(exposure.columns)
    return [
        d.canonical
        for d in benefit_dimensions(benefit, kind)
        if d.canonical in declared and d.canonical in have
    ]


# Modelling spine: policy-level attributes only, since every cell needs an exposure
# denominator. Deliberately coarse — with roughly 5,000 to 15,000 claims per benefit,
# adding the remaining available dimensions (State, PremiumType, InsideSuper,
# DistributionChannel) takes the grid past 30,000 cells averaging a quarter of a claim
# each, at which point fitted rates are dominated by Poisson noise and cross-validated
# R² goes negative. Those dimensions are still reported as rate and lapse breakdowns,
# where a single margin is plenty. Claims-only fields (diagnosis, waiting/benefit
# period, TPD definition) can never enter a spine: there is no exposure for them, and
# because modelled feature lists are filtered by column presence, an absent column
# yields a silently different model rather than an error.
ML_SPINE: Tuple[str, ...] = (
    "AgeBand", "Gender", "OccupationClass", "SmokerStatus",
)


def ml_features_for(benefit: str, available_columns: Sequence[str]) -> List[str]:
    """
    Modelling features for a benefit, restricted to what the frame actually holds.

    Parameters
    ----------
    benefit : str
        Benefit key.
    available_columns : sequence of str
        Columns present in the cell frame.

    Returns
    -------
    list of str
        Feature names in a stable order, also usable as groupBy dimensions.
    """
    have = set(available_columns)
    return [c for c in ML_SPINE if c in have]
