"""
slide_03_actual_rate.py — Observed claim rates, by experience year and by factor.

Where the A/E pages show a ratio, this shows the experience itself: claims actually
incurred per unit of exposure, at the rate basis set in the sidebar. The recovery line
here is observed return-to-work events per disabled claim-year.

Read alongside the assumption page: a rate is only high or low relative to the one
assumed, and the two pages use the same exposure denominators.
"""

from typing import Any, Dict

from pipeline.slides._rate_common import render_rate

SECTION = "default"
ORDER = 30
LABEL = "Actual Rate"

_OPENING = (
    "Observed events divided by the exposure that was actually in force for the selected "
    "window, scaled by the sidebar rate basis. For the four incidence lines the events "
    "are claims on the numerator basis chosen in the sidebar; for IP termination they are "
    "observed return-to-work terminations."
)


def render(data_store: Dict[str, Any], tab_index: int = 0) -> None:
    """
    Render the observed-rate page.

    Parameters
    ----------
    data_store : dict
        Shared store, supplying the incidence and recovery frames.
    tab_index : int
        Unused; accepted for slide-contract symmetry.
    """
    render_rate(
        data_store, "ObservedRate", "Actual experience rate", _OPENING, tab_index=tab_index
    )
