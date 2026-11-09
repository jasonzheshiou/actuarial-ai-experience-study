"""
transform_03_assumption.py — The assumption tables the expected side is built from.

The A/E and rate pages show the *result* of pricing. This exposes the inputs: the
Layer-B incidence table per benefit, the gender and occupation multipliers applied on
top of it, the out-of-range rule, and the assumed recovery curves per diagnosis.
Everything here is read straight from the bundle's own metadata, so what is displayed is
literally what the pricing used.

These are whole-bundle constants: they do not vary with the selected study window,
because the window changes which cells are exposed, not the rates applied to them.

Input :  bundle_meta, benefits_available
Output: assumption_incidence, assumption_multipliers, assumption_recovery
"""

#: What the loading bar says while this step runs. The file name means nothing to
#: anyone reading the screen, so each step says for itself what it is doing.
STEP = "Building the assumption tables"

from typing import Any, Dict, Tuple

import pandas as pd

from pipeline.helpers._bundle import current_bundle
from pipeline.helpers._logging import get_logger
from pipeline.helpers._measure import RECOVERY

logger = get_logger(__name__)

#: Nothing here is config-dependent; the window still guards the cache via WINDOW_DEPS.
CONFIG_DEPS: Tuple[str, ...] = ()

_TABLE_KEYS: Tuple[str, ...] = (
    "assumption_incidence", "assumption_multipliers", "assumption_recovery",
)


def _prepare(benefits: Tuple[str, ...]) -> Dict[str, pd.DataFrame]:
    """
    Tidy the bundle's Layer-B assumption into displayable frames.

    Parameters
    ----------
    benefits : tuple of str
        Benefits present in the bundle.

    Returns
    -------
    dict
        One entry per key in ``_TABLE_KEYS``, empty-but-typed when unavailable.
    """
    status = current_bundle()
    model = status.assumption
    empty = {key: pd.DataFrame() for key in _TABLE_KEYS}
    if model is None:
        logger.warning("Bundle carries no Layer-B assumption; nothing to show")
        return empty

    incidence, multipliers = [], []
    for benefit in benefits:
        assumption = model.benefits.get(benefit)
        if assumption is None:
            continue
        table = pd.DataFrame(
            {
                "Benefit": benefit,
                "Age": assumption.ages,
                "RatePer1000": assumption.rates,
            }
        )
        incidence.append(table)

        rows = [{"Benefit": benefit, "Factor": "Gender — Female", "Value": float(assumption.gender_factor)}]
        rows.append(
            {
                "Benefit": benefit,
                "Factor": "Gender — Male",
                "Value": 1.0,
            }
        )
        if assumption.default_rate is None:
            rows.append(
                {"Benefit": benefit, "Factor": "Outside table ages", "Value": float("nan")}
            )
        else:
            rows.append(
                {"Benefit": benefit, "Factor": "Outside table ages", "Value": float(assumption.default_rate)}
            )
        for occupation, value in sorted(assumption.occupation_multipliers.items()):
            rows.append(
                {"Benefit": benefit, "Factor": f"Occupation — {occupation}", "Value": float(value)}
            )
        multipliers.extend(rows)

    curves = (status.recovery_curves or {}).get("IP") or {}
    recovery_rows = [
        {
            "Benefit": RECOVERY,
            "Diagnosis": diagnosis,
            "DurationMonth": month,
            "AssumedRate": float(rate),
        }
        for diagnosis, curve in sorted(curves.items())
        for month, rate in enumerate(curve)
    ]

    return {
        "assumption_incidence": pd.concat(incidence, ignore_index=True) if incidence else pd.DataFrame(),
        "assumption_multipliers": pd.DataFrame(multipliers),
        "assumption_recovery": pd.DataFrame(recovery_rows),
    }


def compute(_data_store: Dict[str, Any], **kwargs) -> Dict[str, pd.DataFrame]:
    """
    Expose the applied Layer-B assumption tables.

    Parameters
    ----------
    _data_store : dict
        Shared store; supplies ``bundle_meta`` and ``benefits_available``.
    **kwargs
        Accepted for pipeline-contract symmetry; nothing here is config-dependent.

    Returns
    -------
    dict of str to pandas.DataFrame
        Keys from ``_TABLE_KEYS``; always present, empty when there is no assumption.
    """
    store = _data_store or {}
    meta = store.get("bundle_meta") or {}
    benefits = tuple(store.get("benefits_available") or ())
    empty = {key: pd.DataFrame() for key in _TABLE_KEYS}

    if not meta.get("ready") or not benefits:
        return empty

    try:
        out = _prepare(benefits)
    except Exception as exc:
        logger.error(f"Assumption tables failed: {exc}", exc_info=True)
        return empty

    for key in _TABLE_KEYS:
        out.setdefault(key, pd.DataFrame())
    return out
