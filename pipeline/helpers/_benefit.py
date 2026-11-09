"""
_benefit.py — Benefit-type constants and data_store frame accessors.

The dashboard analyses four benefit lines produced by the life-insurance experience
generator. A generator bundle names benefits with the exact strings in BENEFITS;
"Trauma / CI" is a display label only — the data key is always "CI".

Used by:
- loaders (which benefits to read)
- transforms (per-benefit frame lookup, long-frame slicing)
- slides (current scope resolution)
"""

from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

BENEFITS: Tuple[str, ...] = ("Death", "CI", "TPD", "IP")
ALL = "All"
SCOPES: Tuple[str, ...] = BENEFITS + (ALL,)
# Falling back to ALL rather than to a specific benefit: a scope that cannot be
# resolved should show everything, not silently present one line as if it were chosen.
DEFAULT_SCOPE = ALL

LABELS: Dict[str, str] = {
    "Death": "Death",
    "CI": "Trauma / CI",
    "TPD": "TPD",
    "IP": "Income Protection",
    # Not a benefit, but it is selected and plotted as one of the experience lines.
    "IP Termination": "IP termination",
    ALL: "All measures",
}

ICONS: Dict[str, str] = {
    "Death": "⚰️",
    "CI": "🩹",
    "TPD": "🦽",
    "IP": "💼",
    ALL: "📚",
}

# Stable colour per benefit so charts match across slides and between scopes.
COLORS: Dict[str, str] = {
    "Death": "#5B6C7C",
    "CI": "#C44E52",
    "TPD": "#4C72B0",
    "IP": "#55A868",
    # Not a benefit, but it is plotted as one of the experience lines (see _measure).
    "IP Termination": "#DD8452",
    ALL: "#8172B2",
}
COLOR_DISCRETE_MAP: Dict[str, str] = dict(COLORS)


def label(benefit: str) -> str:
    """Return the UI label for a benefit key (or the scope sentinel)."""
    return LABELS.get(benefit, benefit)


def selected_benefit(store: Optional[Dict[str, Any]] = None) -> str:
    """
    Resolve the active benefit scope.

    Reads the sidebar control from session state, falling back to DEFAULT_SCOPE.
    Importing Streamlit lazily keeps this module usable in headless tests.

    Parameters
    ----------
    store : dict, optional
        If supplied, a scope naming an unavailable benefit falls back to DEFAULT_SCOPE.

    Returns
    -------
    str
        One of BENEFITS or ALL.
    """
    import streamlit as st

    scope = st.session_state.get("benefit_scope", None) or DEFAULT_SCOPE
    if store is not None and scope != ALL:
        available = list(store.get("benefits_available") or ())
        if available and scope not in available:
            # Fall back to something that exists rather than to a hardcoded benefit
            # that a partial bundle may not contain.
            return next((b for b in BENEFITS if b in available), available[0])
    return scope


def scope_benefits(scope: str, store: Dict[str, Any]) -> List[str]:
    """
    Expand a scope into the concrete benefits to render, in BENEFITS order.

    Parameters
    ----------
    scope : str
        A benefit key or ALL.
    store : dict
        data_store, used for benefits_available.

    Returns
    -------
    list of str
    """
    available = list(store.get("benefits_available") or BENEFITS)
    ordered = [b for b in BENEFITS if b in available]
    return ordered if scope == ALL else [scope]


def is_all(scope: str) -> bool:
    """True when the scope is the comparison sentinel."""
    return scope == ALL


def frame_key(prefix: str, benefit: str) -> str:
    """Build the per-benefit suffixed data_store key, e.g. claims__IP."""
    return f"{prefix}__{benefit}"


def get_frame(store: Dict[str, Any], prefix: str, benefit: str) -> Optional[pd.DataFrame]:
    """
    Fetch a per-benefit frame, or None when absent.

    None means "this benefit or dimension does not exist", which slides render as a
    hidden block rather than a zero-filled chart.

    Parameters
    ----------
    store : dict
        data_store.
    prefix : str
        Frame family, e.g. "claims".
    benefit : str
        Benefit key.

    Returns
    -------
    pandas.DataFrame or None
    """
    df = store.get(frame_key(prefix, benefit))
    return df if isinstance(df, pd.DataFrame) and not df.empty else None


def frames(store: Dict[str, Any], prefix: str, scope: str) -> List[Tuple[str, pd.DataFrame]]:
    """
    Collect (benefit, frame) pairs for a scope, skipping missing frames.

    Parameters
    ----------
    store : dict
        data_store.
    prefix : str
        Frame family.
    scope : str
        Benefit key or ALL.

    Returns
    -------
    list of tuple(str, pandas.DataFrame)
    """
    out = []
    for benefit in scope_benefits(scope, store):
        df = get_frame(store, prefix, benefit)
        if df is not None:
            out.append((benefit, df))
    return out


def slice_benefit(df: Optional[pd.DataFrame], benefit: str, col: str = "Benefit") -> Optional[pd.DataFrame]:
    """
    Filter a long (Benefit-columned) frame down to one benefit.

    ALL returns the frame unchanged; a frame lacking the column is passed through
    so benefit-agnostic results still render.

    Parameters
    ----------
    df : pandas.DataFrame or None
    benefit : str
    col : str

    Returns
    -------
    pandas.DataFrame or None
    """
    if df is None or df.empty or benefit == ALL or col not in df.columns:
        return df
    out = df[df[col].astype(str) == benefit]
    return out if not out.empty else None


def overlay(store: Dict[str, Any], prefix: str, scope: str) -> Optional[pd.DataFrame]:
    """
    Concatenate per-benefit frames that share a schema into one long frame.

    Only columns common to every present frame are kept, so a benefit-specific
    column cannot fill the other rows with NaN. A Benefit column is added when
    the source frames do not already carry one.

    Parameters
    ----------
    store : dict
        data_store.
    prefix : str
        Frame family.
    scope : str
        Benefit key or ALL.

    Returns
    -------
    pandas.DataFrame or None
        None when no frames are available.
    """
    pairs = frames(store, prefix, scope)
    if not pairs:
        return None
    if len(pairs) == 1:
        benefit, df = pairs[0]
        out = df.copy()
        if "Benefit" not in out.columns:
            out.insert(0, "Benefit", benefit)
        return out

    common = set(pairs[0][1].columns)
    for _, df in pairs[1:]:
        common &= set(df.columns)
    parts = []
    for benefit, df in pairs:
        chunk = df.loc[:, [c for c in df.columns if c in common]].copy()
        if "Benefit" not in chunk.columns:
            chunk.insert(0, "Benefit", benefit)
        parts.append(chunk)
    out = pd.concat(parts, ignore_index=True)
    out["Benefit"] = pd.Categorical(out["Benefit"], categories=list(BENEFITS), ordered=True)
    return out


def order_benefit(df: pd.DataFrame, col: str = "Benefit") -> pd.DataFrame:
    """
    Impose BENEFITS category order on a Benefit column for stable charts.

    Parameters
    ----------
    df : pandas.DataFrame
    col : str

    Returns
    -------
    pandas.DataFrame
        A copy with an ordered categorical Benefit column.
    """
    df = df.copy()
    if col in df.columns:
        seen = set(df[col].dropna().astype(str))
        # BENEFITS order first, then any other value present (such as the IP termination
        # line). Listing only BENEFITS would make unseen keys NaN under an ordered
        # categorical and drop them from the chart without warning.
        present = [b for b in BENEFITS if b in seen] + sorted(seen - set(BENEFITS))
        df[col] = pd.Categorical(df[col].astype(str), categories=present, ordered=True)
    return df
