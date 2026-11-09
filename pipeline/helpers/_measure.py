"""
_measure.py — Experience lines: the four benefit lines plus IP termination.

A/E in this dashboard is measured on *lines*, not only on benefits. Four lines are
benefit incidence (Death, CI, TPD, IP) and a fifth is IP termination/recovery: how
quickly disabled claimants return to work, scored against the assumed recovery curves
that Layer B already carries per diagnosis. Recovery earns its place as a line because
it has a real expected side — unlike lapse, which has no assumed basis in the bundle.

This module deliberately does not extend ``BENEFITS``. Bundle reading, the exposure grid
and the claims frames are all keyed on the four benefit names, so the recovery line is
layered on top here and merged only when frames reach a slide.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from pipeline.helpers._benefit import ALL, BENEFITS, label

#: Key for the line that counts how fast disabled claimants stop drawing benefit.
#: It is called IP **Termination** in the dashboard because that is what the actuary
#: underwrites — the termination of an IP claim — while the constant keeps the name
#: ``RECOVERY`` because the assumption it is scored against is genuinely a recovery
#: curve, and the bundle's own column is ``RecoveryDate``. Line name and mechanism
#: vocabulary are allowed to differ; they are not the same noun.
#:
#: Renaming this value renames the line everywhere: the A/E frames carry it as ``Benefit``,
#: so finding subjects, fact-sheet lines, report prose and the record all follow it.
#: Runs recorded under the old name keep it — history is append-only, not rewritten.
RECOVERY = "IP Termination"

#: Selectable lines, in the order the sidebar shows them (ALL appended by the caller).
MEASURES: Tuple[str, ...] = BENEFITS + (RECOVERY,)

#: Columns shared by the incidence and recovery frames, in display order.
SHARED_COLUMNS: Tuple[str, ...] = (
    "Measure", "Benefit", "Level", "Dimension", "ClaimCount", "ExpectedClaims",
    "AERatio", "LowerCI", "UpperCI", "PersonYears", "CredibilityZ", "WeightedAE",
    "MeetsMinCohort",
)

#: Sidebar value meaning "do not split"; charts then show each line whole.
FACTOR_NONE = "No factor"

#: Factor labels in sidebar order. Every one is policy-level, so all four incidence
#: lines and the recovery line can all be cut by it.
POLICY_FACTOR_LABELS: Tuple[str, ...] = (
    "Gender", "Occupation Class", "Smoker Status", "State",
    "Distribution Channel", "Premium Type", "Inside Super",
)

#: The one claims-level factor, and only where the assumption is keyed on it.
DIAGNOSIS_FACTOR = "Diagnosis"


def factor_options(has_recovery: bool) -> List[str]:
    """
    Sidebar factor choices.

    Parameters
    ----------
    has_recovery : bool
        True when the bundle carries IP termination assumptions, which is the only case in
        which Diagnosis has an expected side and so may be offered.

    Returns
    -------
    list of str
    """
    options = [FACTOR_NONE, *POLICY_FACTOR_LABELS]
    if has_recovery:
        options.append(DIAGNOSIS_FACTOR)
    return options


def selected_factor() -> str:
    """
    Read the sidebar factor choice, defaulting to no split.

    Returns
    -------
    str
        ``FACTOR_NONE`` or one of the factor labels the transforms write into their
        ``Dimension`` columns.
    """
    import streamlit as st

    value = st.session_state.get("factor_scope", None)
    return value if isinstance(value, str) and value else FACTOR_NONE


def factor_is_split(factor: str) -> bool:
    """True when a factor split was actually requested."""
    return factor != FACTOR_NONE


def measure_label(measure: str) -> str:
    """Return the UI label for a line key or the ALL sentinel."""
    return label(measure)


def is_recovery(scope: str) -> bool:
    """True when the scope names the recovery line alone."""
    return scope == RECOVERY


def measure_options(benefits: tuple, has_recovery: bool) -> List[str]:
    """
    Lines selectable for this bundle, benefits first and recovery last.

    Takes the flags directly rather than reading the data store because the sidebar is
    built before the pipeline runs, so ``recovery_available`` does not exist yet on the
    first render.

    Parameters
    ----------
    benefits : tuple of str
        Benefits present in the bundle.
    has_recovery : bool
        True when the bundle carries assumed recovery curves for IP.

    Returns
    -------
    list of str
    """
    measures = [b for b in BENEFITS if b in benefits]
    if has_recovery:
        measures.append(RECOVERY)
    return measures


def bundle_has_recovery(status: Any) -> bool:
    """True when a bundle's Layer B carries IP assumed recovery curves."""
    return bool((getattr(status, "recovery_curves", None) or {}).get("IP"))


def selected_measure(store: Optional[Dict[str, Any]] = None) -> str:
    """
    Resolve the active line from the sidebar control.

    Parameters
    ----------
    store : dict, optional
        Accepted for call-site symmetry; validation is against the fixed line list.

    Returns
    -------
    str
        A member of ``MEASURES`` or ``ALL``. Defaults to ALL so the landing view shows
        every line at once.
    """
    import streamlit as st

    scope = st.session_state.get("measure_scope", None)
    return scope if scope in (*MEASURES, ALL) else ALL


def _tag(frame: Optional[pd.DataFrame], name_by: str = "Benefit") -> pd.DataFrame:
    """Copy a transform frame and add the ``Measure`` display column."""
    if frame is None or frame.empty:
        return pd.DataFrame()
    out = frame.copy()
    out["Measure"] = out[name_by].astype(str).map(measure_label)
    return out


def _merge(store: Dict[str, Any], incidence_key: str, recovery_key: str, scope: str) -> pd.DataFrame:
    """
    Select incidence rows and/or recovery rows into one frame for the active scope.

    Parameters
    ----------
    store : dict
        data_store.
    incidence_key : str
        Key of the benefit-incidence frame, e.g. ``ae_by_year``.
    recovery_key : str
        Key of the recovery frame, e.g. ``recovery_by_year``.
    scope : str
        Active line: a benefit, ``RECOVERY`` or ``ALL``.

    Returns
    -------
    pandas.DataFrame
        Empty-but-typed when the scope has no rows.
    """
    parts: List[pd.DataFrame] = []
    if scope != RECOVERY:
        incidence = _tag(store.get(incidence_key))
        if scope != ALL and not incidence.empty:
            incidence = incidence[incidence["Benefit"].astype(str) == scope]
        if not incidence.empty:
            parts.append(incidence)
    if scope in (ALL, RECOVERY):
        recovery = _tag(store.get(recovery_key))
        if not recovery.empty:
            parts.append(recovery)
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True)


def summary_for(store: Dict[str, Any], scope: str) -> pd.DataFrame:
    """
    One row per line for the active scope, carrying A/E and its interval.

    Parameters
    ----------
    store : dict
        data_store.
    scope : str
        Active line or ALL.

    Returns
    -------
    pandas.DataFrame
    """
    return _merge(store, "ae_summary", "recovery_summary", scope)


def by_year_for(store: Dict[str, Any], scope: str) -> pd.DataFrame:
    """Per-year A/E rows for the active scope."""
    return _merge(store, "ae_by_year", "recovery_by_year", scope)


def by_factor_for(store: Dict[str, Any], scope: str) -> pd.DataFrame:
    """Per-factor-level A/E rows for the active scope."""
    return _merge(store, "ae_by_factor", "recovery_by_factor", scope)


def by_factor_year_for(store: Dict[str, Any], scope: str) -> pd.DataFrame:
    """Per-factor-level A/E rows by year for the active scope."""
    return _merge(store, "ae_by_factor_year", "recovery_by_factor_year", scope)
