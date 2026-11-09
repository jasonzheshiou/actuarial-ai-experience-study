"""
_cache.py — Analysis configuration and the transform caching contract.

Two problems are solved together here:

1. **The sidebar used to be inert.** Values were written into the store and forwarded
   as ``**kwargs``, but no transform ever dereferenced them, so the scoring
   functions' own defaults always won. ``AnalysisConfig`` is now the single typed
   carrier, and transforms read it.
2. **Caching hashed the whole store.** ``@st.cache_data`` decorated functions took the
   entire ``data_store`` as their positional argument, so Streamlit value-hashed every
   DataFrame on each call. Here, cached functions take only a fingerprint, a bundle
   path and a small immutable config view.

Each transform declares ``CONFIG_DEPS``: the config fields that actually change its
output. The run guard and the cache key are both derived from that view, so moving an
unrelated slider neither re-runs nor re-keys a module.
"""

import hashlib
from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional, Sequence, Tuple

from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

# Fields that change the exposure grid itself, so every module depends on them.
WINDOW_DEPS: Tuple[str, ...] = ("study_start", "study_end")

DEFAULTS: Dict[str, Any] = {
    "confidence_level": 0.95,
    "full_credibility_threshold": 1082.41,
    "scale_factor": 1000,
    "min_cohort_size": 30,
    "numerator_basis": "incurred",
    "study_start": None,
    "study_end": None,
}

#: A confidence level outside this band is a mistake, not a preference. At 0.01 the
#: two-sided z is 0.0125, which collapses every Byar interval onto its own point estimate
#: and makes every A/E look significant — which is exactly what a mis-keyed widget did.
CONFIDENCE_BOUNDS: Tuple[float, float] = (0.50, 0.999)


def validate_confidence_level(value: Any) -> float:
    """
    A usable confidence level, clamped into :data:`CONFIDENCE_BOUNDS`.

    Clamped rather than raised because this sits on the request path: a bad stored value
    should produce a dull, correct screen and a logged warning, not ninety dead
    detectors. Every α in the statistical screen is derived from this value, so the
    guard belongs here rather than at each call site.
    """
    low, high = CONFIDENCE_BOUNDS
    try:
        level = float(value)
    except (TypeError, ValueError):
        logger.warning(f"Unusable confidence level {value!r}; using {DEFAULTS['confidence_level']}")
        return float(DEFAULTS["confidence_level"])
    if level != level:  # NaN
        level = float(DEFAULTS["confidence_level"])
    clamped = min(max(level, low), high)
    if clamped != level:
        logger.warning(f"Confidence level {level} clamped to {clamped}")
    return clamped


NUMERATOR_BASES: Tuple[str, ...] = ("incurred", "accepted")
NUMERATOR_LABELS: Dict[str, str] = {
    "incurred": "All notified claims",
    "accepted": "Accepted claims only",
}
NUMERATOR_HELP = (
    "The industry benchmark is calibrated to pre-decline claim counts, so 'All notified "
    "claims' is the like-for-like basis for A/E. Choosing 'Accepted claims only' measures "
    "accepted experience against an unadjusted benchmark, which reads as favourable "
    "experience by roughly the acceptance rate rather than by anything in the data."
)


@dataclass(frozen=True)
class AnalysisConfig:
    """
    Immutable analysis settings shared by every transform.

    Attributes
    ----------
    confidence_level : float
        Interval level for A/E confidence limits (Byar's approximation).
    full_credibility_threshold : float
        Exposure needed for full credibility (Z = 1.0).
    scale_factor : float
        Rate basis, e.g. 1000 for rates per 1,000 person-years.
    min_cohort_size : float
        Minimum exposure years for a cell to be reported rather than suppressed.
    numerator_basis : str
        "incurred" or "accepted" — which claims count as events.
    study_start, study_end : str
        ISO analysis window; defaults to the bundle's own study period.
    """

    confidence_level: float = 0.95
    full_credibility_threshold: float = 1082.41
    scale_factor: float = 1000.0
    min_cohort_size: float = 30.0
    numerator_basis: str = "incurred"
    study_start: str = ""
    study_end: str = ""

    @property
    def rate_unit(self) -> str:
        """Axis/unit text for a rate, honouring the configured basis."""
        return f"per {int(self.scale_factor):,}"

    def signature(self) -> str:
        """Short stable hash over every field, for cache and run guarding."""
        return _hash(asdict(self))

    def view(self, deps: Sequence[str]) -> Tuple[Tuple[str, Any], ...]:
        """
        Immutable subset of config for one module.

        Parameters
        ----------
        deps : sequence of str
            Field names the module declares. The window fields are always included
            because they change the exposure denominator for everyone.

        Returns
        -------
        tuple of (str, Any)
            Sorted pairs, hashable and usable directly as a cache argument.
        """
        values = asdict(self)
        names = set(deps) | set(WINDOW_DEPS)
        return tuple((k, values[k]) for k in sorted(names) if k in values)

    @classmethod
    def from_store(cls, store: Optional[Dict[str, Any]] = None, **overrides) -> "AnalysisConfig":
        """
        Build a config, resolving each field as override -> store -> bundle -> default.

        Window values absent everywhere fall back to the bundle's own study period, so
        an untouched dashboard analyses exactly the window that was generated.

        Parameters
        ----------
        store : dict, optional
            The session data store.
        **overrides
            Explicit field values taking priority.

        Returns
        -------
        AnalysisConfig
        """
        store = store or {}
        meta = store.get("bundle_meta") or {}

        raw: Dict[str, Any] = {}
        for key, default in DEFAULTS.items():
            value = overrides.get(key, store.get(key))
            if value in (None, ""):
                value = meta.get(key, default)
            raw[key] = value if value not in (None, "") else default

        if str(raw["numerator_basis"]) not in NUMERATOR_BASES:
            logger.warning(f"Unknown numerator_basis {raw['numerator_basis']!r}; using incurred")
            raw["numerator_basis"] = "incurred"

        try:
            return cls(
                confidence_level=validate_confidence_level(raw["confidence_level"]),
                full_credibility_threshold=max(1.0, float(raw["full_credibility_threshold"])),
                scale_factor=float(raw["scale_factor"]),
                min_cohort_size=float(raw["min_cohort_size"]),
                numerator_basis=str(raw["numerator_basis"]),
                study_start=str(raw["study_start"]),
                study_end=str(raw["study_end"]),
            )
        except (TypeError, ValueError) as e:
            logger.error(f"Unusable analysis config, falling back to defaults: {e}", exc_info=True)
            return cls(
                study_start=str(meta.get("study_start", "")),
                study_end=str(meta.get("study_end", "")),
            )


def _hash(values: Dict[str, Any]) -> str:
    """Stable short hash over a JSON-ish dict."""
    try:
        import json

        payload = json.dumps(values, sort_keys=True, default=str)
    except (TypeError, ValueError):
        payload = repr(sorted(values.items(), key=lambda kv: str(kv[0])))
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def run_key(module_name: str, fingerprint: Optional[str], config_view: Tuple[Tuple[str, Any], ...]) -> str:
    """
    Identity of one module run for the pipeline guard.

    Parameters
    ----------
    module_name : str
        Transform module stem.
    fingerprint : str or None
        Bundle assumptions fingerprint.
    config_view : tuple
        The module's config subset.

    Returns
    -------
    str
        Key stored in the session's completed-module set.
    """
    return f"{module_name}|{fingerprint or 'no-fp'}|{_hash(dict(config_view))}"
