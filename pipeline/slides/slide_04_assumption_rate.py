"""
slide_04_assumption_rate.py — Assumed claim rates, by experience year and by factor.

The mirror of the actual-rate page: expected events per unit of exposure, priced from the
bundle's own Layer-B assumption over the selected window. Below it sit the rate tables
that produced it, so a deviation on the A/E pages can be traced to the specific age,
gender, occupation or diagnosis assumption behind it.

The applied tables are whole-bundle constants. The window changes which cells are
exposed and therefore the averaged rate shown above them, not the rates themselves.
"""

from typing import Any, Dict

import plotly.express as px
import streamlit as st

from pipeline.helpers.charts import by_benefit
from pipeline.slides._rate_common import render_rate

SECTION = "default"
ORDER = 40
LABEL = "Assumption Rate"

_OPENING = (
    "Expected events divided by the same exposure used on the actual-rate page, so the "
    "two are directly comparable. Expected is priced per cell from the bundle's "
    "`actuarial_assumptions`: an incidence rate at the cell's attained age, times the "
    "gender factor, times the occupation multiplier, times in-force exposure — or, for "
    "IP termination, the assumed monthly recovery probability for the claim's diagnosis."
)


def _applied_assumptions(data_store: Dict[str, Any]) -> None:
    """Show the Layer-B tables behind the expected side, as stored in the bundle."""
    st.divider()
    st.subheader("The assumption being applied")
    st.caption(
        "Straight from this bundle's metadata. These are the inputs, not a fitted "
        "summary: nothing here is re-derived from observed claims."
    )

    summary = data_store.get("ae_summary")
    if summary is not None and not summary.empty and "CalibratedToTarget" in summary:
        if bool(summary["CalibratedToTarget"].iloc[0]):
            st.caption(
                "This bundle ships `calibrate_to_target: true`, so the expected totals are "
                "anchored onto the claim targets by a per-benefit scalar applied *after* "
                "pricing. The tables below are pre-scaling and therefore sit below the "
                "rates actually used — see `TargetOverAssumption` on the A/E page."
            )
        else:
            st.caption(
                "This bundle ships `calibrate_to_target: false`, so the scalar that anchors "
                "expected onto the claim targets has already been folded into the tables "
                "below. They are the rates as applied, but they will not equal the "
                "generator's published base table by a per-benefit constant."
            )

    incidence = data_store.get("assumption_incidence")
    if incidence is not None and not incidence.empty:
        st.markdown("**Incidence rate per 1,000 person-years, by attained age**")
        st.plotly_chart(
            by_benefit(
                incidence, "Age", "RatePer1000", kind="line", facet=True, color=None,
                title="Applied incidence table", y_title="expected claims per 1,000 person-years",
                height=420,
            ),
        )
        with st.expander("Age table as numbers", expanded=False):
            pivot = incidence.pivot_table(index="Age", columns="Benefit", values="RatePer1000")
            st.dataframe(
                pivot, width="stretch",
                column_config={
                    str(col): st.column_config.NumberColumn(format="%.4f") for col in pivot.columns
                },
            )

    multipliers = data_store.get("assumption_multipliers")
    if multipliers is not None and not multipliers.empty:
        st.markdown("**Multipliers and out-of-range rule**")
        st.caption(
            "The gender factor applies to female lives; male is the 1.0 base. Occupation "
            "multipliers apply on top of the age rate. `NaN` under *Outside table ages* "
            "means the rate is clamped to the table ends rather than defaulted — that is "
            "Death's rule, because Death is interpolated between ages."
        )
        st.dataframe(multipliers, width="stretch", hide_index=True)

    recovery = data_store.get("assumption_recovery")
    if recovery is not None and not recovery.empty:
        st.markdown("**Assumed recovery probability by duration month**")
        fig = px.line(
            recovery, x="DurationMonth", y="AssumedRate", color="Diagnosis",
            title="Assumed monthly recovery curves", height=380,
            log_y=True,
        )
        fig.update_layout(
            yaxis_title="assumed recovery probability (log scale)",
            xaxis_title="claim duration month",
            margin=dict(l=10, r=10, t=50, b=40),
        )
        st.plotly_chart(fig)
        st.caption(
            "Curves are monotonically non-increasing: most returns to work happen early, "
            "and from month 60 the rate is flat. The recovery A/E compares what the book "
            "actually did against these."
        )


def render(data_store: Dict[str, Any], tab_index: int = 0) -> None:
    """
    Render the expected-rate page and the assumption tables behind it.

    Parameters
    ----------
    data_store : dict
        Shared store, supplying the incidence, recovery and assumption frames.
    tab_index : int
        Unused; accepted for slide-contract symmetry.
    """
    render_rate(
        data_store, "AssumptionRate", "Assumption rate", _OPENING, tab_index=tab_index
    )
    _applied_assumptions(data_store)
