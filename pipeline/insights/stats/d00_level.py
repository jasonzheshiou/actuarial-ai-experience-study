"""
d00_level.py — Where does each line actually sit against its assumption?

The most basic question on the dashboard, stated as a test rather than as a number:
is the whole-window A/E distinguishable from 1.000, and by how many claims is the
book off its assumption. Both the ratio and the absolute excess matter — an A/E of
1.02 on a huge book is a bigger money finding than 1.30 on a thin one, and only the
claim count says so.

Two routes reach this verdict — the Byar interval and the deviance test — and at level
1 − α they must agree, because they are the same hypothesis stated twice. When they do
not, something is miscalculated, so the finding says so and declines to claim
significance rather than picking whichever one was adverse. That disagreement used to
be silently resolved in favour of the interval, which is how a p-value of 0.94 was
printed as "adverse at the 1% level".
"""

from __future__ import annotations

from typing import List

from pipeline.insights.stats._schema import (
    INFO,
    KIND_TEST,
    MATERIAL,
    WATCH,
    EvidenceDetail,
    FindingSize,
    MAX_EVIDENCE_ROWS,
    StatContext,
    StatFinding,
)
from pipeline.insights.stats._stats import (
    alpha_for,
    ci_excludes_parity,
    dispersion_widened_interval,
    interval_agrees_with_test,
    leave_one_out,
    material_level,
    one_sample_test,
)

DETECTOR_ID = "level"
LABEL = "Whole-window level against assumption"
CONFIG_DEPS = ("confidence_level",)
WHAT_IT_TESTS = (
    "Whether each line's A/E over the whole window is distinguishable from 1.000, and how "
    "many claims the book is off its assumption by."
)
INFERENCE = (
    "Poisson deviance test of A/E = 1, corrected for the line's measured overdispersion, "
    "cross-checked against the Byar counting-error interval — the two must agree or the "
    "verdict is withheld."
)

_COLUMNS = [
    {"key": "year", "label": "Year", "unit": "year"},
    {"key": "ae", "label": "A/E", "unit": "ratio", "decimals": 3},
    {"key": "lower_ci", "label": "Lower", "unit": "ratio", "decimals": 3},
    {"key": "upper_ci", "label": "Upper", "unit": "ratio", "decimals": 3},
    {"key": "claims", "label": "Actual", "unit": "claims", "decimals": 0},
    {"key": "expected_claims", "label": "Expected", "unit": "claims", "decimals": 0},
]


def _year_detail(ctx: StatContext, measure: str, phi: float = 1.0) -> EvidenceDetail:
    """
    The per-year path behind a whole-window number.

    A window average of 1.001 means something completely different if it is ten steady
    years or nine years at 0.98 and one at 1.30, and the summary row cannot tell you
    which. The rows already exist in ``ae_by_year``; carrying them makes the finding
    checkable without anyone leaving the screen.
    """
    frame = ctx.by_year()
    if frame.empty or "Year" not in frame.columns:
        return EvidenceDetail(source="ae_by_year", note="No per-year rows available for this view.")
    if "Benefit" in frame.columns:
        scoped = frame[frame["Benefit"].astype(str) == measure]
    else:
        scoped = frame
    if scoped.empty:
        return EvidenceDetail(source="ae_by_year", note="No per-year rows for this line.")

    rows = []
    for _, row in scoped.sort_values("Year").iterrows():
        wide = dispersion_widened_interval(row.get("AERatio"), row.get("LowerCI"),
                                           row.get("UpperCI"), phi)
        rows.append({
            "year": int(row["Year"]),
            "ae": _round(row.get("AERatio"), 4),
            "lower_ci": _round(wide[0], 4),
            "upper_ci": _round(wide[1], 4),
            "claims": _round(row.get("ClaimCount"), 1),
            "expected_claims": _round(row.get("ExpectedClaims"), 1),
        })
    return EvidenceDetail(
        source="ae_by_year",
        columns=_COLUMNS,
        rows=rows[:MAX_EVIDENCE_ROWS],
        rows_total=len(rows),
        plot={
            "kind": "series",
            "x": "year",
            "y": {"key": "ae", "label": "A/E by year"},
            "band": {"lower": "lower_ci", "upper": "upper_ci"},
            "reference_y": 1.0,
            "y_unit": "A/E",
        },
        note=("Whole-window A/E is the average of these years; read the two together. "
              "Bands are widened to the line's measured dispersion, not just counting error."
              if phi > 1.0 else
              "Whole-window A/E is the average of these years; read the two together."),
    )


def _round(value, digits: int):
    """Round for display, keeping absent and NaN as None rather than as a fake zero."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return round(number, digits)


def detect(ctx: StatContext) -> List[StatFinding]:
    frame = ctx.summary()
    if frame.empty or "AERatio" not in frame.columns:
        return []

    alpha = alpha_for(ctx.confidence)
    strong = material_level(alpha)
    level_pct = f"{ctx.confidence:.0%}"
    findings: List[StatFinding] = []

    for _, row in frame.iterrows():
        measure = str(row.get("Benefit") or row.get("Measure") or "?")
        claims = float(row.get("ClaimCount") or 0.0)
        expected = float(row.get("ExpectedClaims") or 0.0)
        ratio = float(row.get("AERatio") or 0.0)
        lower = float(row.get("LowerCI") or 0.0)
        upper = float(row.get("UpperCI") or 0.0)
        exposure = float(row.get("PersonYears") or 0.0)

        phi = ctx.phi_for(measure)
        chi2, p_value = one_sample_test(claims, expected, phi)
        # What a line this noisy, this thin, reaches for the level alone when nothing is
        # happening in it. The analytic p-value answers "under Poisson around this
        # assumption"; this answers the question the reader actually has.
        line_years, line_claims, line_expected = ctx.line_path(measure)
        floors = ctx.null_floors(measure, "level", years=line_years, observed=line_claims,
                                 expected=line_expected, alpha=alpha)
        calibrated_p = floors.p_value(chi2)
        if calibrated_p is None:
            calibrated_p = p_value
            graded_by = f"χ², not calibrated ({floors.note})"
        else:
            graded_by = "null-calibrated"
        # The interval has to be priced at the same noise level as the test beside it, or the
        # two disagree by construction and the cross-check below reports a contradiction that
        # is really just an uncorrected interval.
        lower_q, upper_q = dispersion_widened_interval(ratio, lower, upper, phi)
        excludes = ci_excludes_parity(lower_q, upper_q)
        agrees = interval_agrees_with_test(lower_q, upper_q, p_value, alpha)
        direction = "adverse" if ratio > 1.0 else "favourable" if ratio < 1.0 else "at assumption"

        if agrees is None:
            severity = INFO
            verdict = "not measurable at this confidence"
        elif not agrees:
            # The interval and the test contradict each other. Which one is wrong is not
            # knowable from here, so the honest output is a warning, not a verdict.
            severity = WATCH
            verdict = (
                f"the {level_pct} interval and the significance test disagree, so no "
                f"verdict is offered"
            )
        elif calibrated_p <= strong:
            severity = MATERIAL
            verdict = f"materially {direction}"
        elif calibrated_p < alpha:
            severity = WATCH
            verdict = f"{direction} at the {level_pct} level"
        else:
            severity = INFO
            verdict = "consistent with assumption"
        if severity == INFO and p_value < alpha and calibrated_p >= alpha:
            # The interval and the analytic test still say signal, and saying only
            # "consistent with assumption" would hide that the two standards parted.
            verdict += (
                f" — the counting-error test called that a signal (p={p_value:.4g}), but a "
                f"line like this with nothing in it reaches this far more often than "
                f"1 time in {1.0 / alpha:g}"
            )

        sensitivity = _sensitivity(ctx, measure, alpha, phi, floors)

        findings.append(StatFinding(
            id=f"{DETECTOR_ID}|{measure}",
            detector=DETECTOR_ID,
            subject=measure,
            measure=measure,
            severity=severity,
            headline=(
                f"{measure} ran at {ratio:.3f}× expected over the window, which is "
                f"{verdict}; the book is {claims - expected:+,.0f} claims off its assumption "
                f"on {claims:,.0f} actual against {expected:,.0f} expected "
                f"(calibrated p={calibrated_p:.4g}, counting-error p={p_value:.4g})."
            ),
            statistics={
                "ae": round(ratio, 4),
                "lower_ci": round(lower_q, 4),
                "upper_ci": round(upper_q, 4),
                "dispersion_phi": round(phi, 3),
                "claims": round(claims, 1),
                "expected_claims": round(expected, 1),
                "excess_claims": round(claims - expected, 1),
                "person_years": round(exposure, 1),
                "credibility_z": round(float(row.get("CredibilityZ") or 0.0), 4),
                "deviance": round(chi2, 2),
                "p_value": round(p_value, 6),
                "p_null_calibrated": round(calibrated_p, 6),
                "graded_by": graded_by,
                **_floors_on_card(floors),
                "alpha": round(alpha, 6),
                "counting_error_interval": [round(lower, 4), round(upper, 4)],
                "interval_excludes_parity": bool(excludes) if excludes is not None else None,
                "interval_and_test_agree": agrees,
                "sensitive_years": sensitivity.get("sensitive_years", []),
                "worst_year": sensitivity.get("worst_year"),
                "worst_year_p": sensitivity.get("worst_p"),
            },
            method=(
                f"Poisson deviance test of A/E = 1 on {claims:,.0f} claims vs "
                f"{expected:,.0f} expected, divided by the line's measured dispersion "
                f"φ={phi:.2f} ({ctx.dispersion_for(measure).shape_model} allowed for), at "
                f"α={alpha:g} (MATERIAL below α/{10.0:g}); {level_pct} interval widened to "
                f"the same dispersion; verdict withheld unless interval and test agree. "
                f"Sensitivity = the same test with each year deleted in turn."
            ),
            evidence=["ae_summary", "ae_by_year"],
            kind=KIND_TEST,
            detail=_year_detail(ctx, measure, phi),
            size=FindingSize(
                excess_claims=round(claims - expected, 1),
                share_of_expected=round(abs(claims - expected) / expected, 4) if expected > 0 else None,
                exposure=round(exposure, 1) if exposure else None,
                exposure_unit=_exposure_unit(ctx, measure),
            ),
            tests_run=1,
            cross_check=agrees,
        ))

    return findings


def _exposure_unit(ctx: StatContext, measure: str) -> str:
    """
    Which years these person-years are.

    The recovery line counts disabled claim-years, not policy-years, and the two are not
    comparable — the same phrase means different things on different rows, so it is
    labelled rather than assumed.
    """
    from pipeline.helpers._measure import RECOVERY

    return "disabled claim-years" if measure == RECOVERY else "policy-years"


def _sensitivity(ctx: StatContext, measure: str, alpha: float, phi: float = 1.0,
                 floors=None) -> dict:
    """Leave-one-year-out on the same aggregate test."""
    frame = ctx.by_year()
    if frame.empty or "Year" not in frame.columns:
        return {}
    scoped = frame[frame["Benefit"].astype(str) == measure] if "Benefit" in frame.columns else frame
    if scoped.empty:
        return {}

    def p_of(claims, expected) -> float:
        chi2, analytic = one_sample_test(sum(claims), sum(expected), phi)
        if floors is not None and floors.calibrated:
            calibrated = floors.p_value(chi2)
            if calibrated is not None:
                return calibrated
        return analytic

    return leave_one_out(
        list(scoped["Year"]),
        list(scoped.get("ClaimCount", []).fillna(0.0)),
        list(scoped.get("ExpectedClaims", []).fillna(0.0)),
        alpha,
        p_of,
    )


def _floors_on_card(floors) -> dict:
    """The null's floors as published figures, or blanks when they were refused."""
    from pipeline.insights.stats._calibration import published

    return published(floors)
