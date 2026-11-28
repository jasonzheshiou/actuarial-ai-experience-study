"""
d60_period_shift.py — Early half of the window against the later half.

A coarse but robust companion to the changepoint detector: it fixes the split at the
midpoint instead of letting the data choose it, which makes it immune to the
"found a break because I looked for one" objection. If both halves disagree by more
than sampling explains, the window average on the headline pages is hiding something,
and the remedy is to narrow the study window rather than to quote the pooled figure.

The finding carries the year path with each half's fitted level drawn across it, the
interval each half sits inside, the years dropped as too thin, and the leave-one-year-out
check. All of that exists because "the halves differ" is the kind of claim a reviewer
either gets to inspect or does not believe, and a p-value on its own is neither.
"""

from __future__ import annotations

from typing import Any, Dict, List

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
    dispersion_widened_interval,
    alpha_for,
    leave_one_out,
    material_level,
    two_rate_test,
)

DETECTOR_ID = "period_shift"
LABEL = "First half of window against second half"
CONFIG_DEPS = ("confidence_level", "min_cohort_size")
WHAT_IT_TESTS = (
    "Whether the first half of the window ran at a different level from the second half, "
    "with the split fixed at the middle year instead of chosen by the data."
)
INFERENCE = (
    "Two-rate Poisson deviance test of the first half against the second half at a "
    "midpoint fixed before the data was looked at — immune to split-shopping — with "
    "each half's interval and a leave-one-year-out check."
)

#: Below this many usable years there is no honest way to halve the window: the two
#: halves would be one or two years each, and a single year can be any level at all.
MIN_YEARS = 4


def detect(ctx: StatContext) -> List[StatFinding]:
    from pipeline.helpers._scoring import oe_table_with_ci

    frame = ctx.by_year()
    if frame.empty or "Year" not in frame.columns:
        return []

    alpha = alpha_for(ctx.confidence)
    strong = material_level(alpha)
    level_pct = f"{ctx.confidence:.0%}"
    findings: List[StatFinding] = []

    for measure, block in frame.groupby("Benefit", sort=False):
        phi = ctx.phi_for(str(measure))
        # Same floor the trend detector uses: thin years are dropped when enough remain,
        # and the drop is reported rather than being a quiet edit to the denominator.
        usable = block[block.get("MeetsMinCohort", True) != False]  # noqa: E712
        if len(usable) < MIN_YEARS:
            usable = block
        years_dropped = int(len(block) - len(usable))
        usable = usable.sort_values("Year")

        years = list(usable["Year"])
        if len(years) < MIN_YEARS:
            continue
        middle = len(years) // 2
        early = usable.iloc[:middle]
        late = usable.iloc[middle:]

        early_claims = float(early["ClaimCount"].sum())
        early_expected = float(early["ExpectedClaims"].sum())
        late_claims = float(late["ClaimCount"].sum())
        late_expected = float(late["ExpectedClaims"].sum())

        test = two_rate_test(late_claims, late_expected, early_claims, early_expected, phi)
        if not test.adequate:
            continue

        early_ae = early_claims / early_expected
        late_ae = late_claims / late_expected
        early_ci = oe_table_with_ci([early_claims], [early_expected], ctx.confidence).iloc[0]
        late_ci = oe_table_with_ci([late_claims], [late_expected], ctx.confidence).iloc[0]
        # Halves priced at the line's own scatter, same as the test beside them.
        early_wide = dispersion_widened_interval(early_ae, early_ci["LowerCI"],
                                                 early_ci["UpperCI"], phi)
        late_wide = dispersion_widened_interval(late_ae, late_ci["LowerCI"],
                                                late_ci["UpperCI"], phi)

        # Claims the shift is worth: what the later half would have cost had it run at
        # the earlier half's level. This is the size the ratio is hiding.
        expected_at_early_rate = early_ae * late_expected
        excess_claims = late_claims - expected_at_early_rate

        # The boundary is a year, not an index: everything at or before it is the early
        # half, so deleting a year cannot slide the split out from under the test.
        midpoint_year = int(years[middle - 1])
        # This split was fixed by the detector rather than hunted for, so its χ² is a fairer
        # comparison than the changepoint's was — but "fair for a Poisson line" is a different
        # claim from fair for *this* line, and on a volatile one the halves drift apart on
        # their own more often than the χ² admits.
        floors = ctx.null_floors(str(measure), "period_shift", years=years,
                                 observed=[float(v) for v in usable["ClaimCount"].fillna(0.0)],
                                 expected=[float(v) for v in usable["ExpectedClaims"].fillna(0.0)],
                                 alpha=alpha)
        calibrated_p = floors.p_value(test.chi_squared)
        if calibrated_p is None:
            calibrated_p = test.p_value
            graded_by = f"χ², not calibrated ({floors.note})"
        else:
            graded_by = "null-calibrated"
        sensitivity = _sensitivity(early, late, test.p_value, alpha, phi, floors)

        if calibrated_p <= strong:
            severity = MATERIAL
        elif calibrated_p < alpha:
            severity = WATCH
        else:
            severity = INFO

        exposure_unit = _exposure_unit(measure)
        rows = _year_rows(usable)

        findings.append(StatFinding(
            id=f"{DETECTOR_ID}|{measure}",
            detector=DETECTOR_ID,
            subject=measure,
            measure=str(measure),
            severity=severity,
            headline=(
                f"{measure}: {int(years[0])}–{int(years[middle - 1])} ran at {early_ae:.3f}× and "
                f"{int(years[middle])}–{int(years[-1])} at {late_ae:.3f}×, a factor of "
                f"{test.ratio:.3f} between halves (calibrated p={calibrated_p:.4f}, "
                f"counting-error p={test.p_value:.4f})"
                + ("; the window average is summarising two different regimes."
                   if calibrated_p < alpha else "; halves are consistent.")
                + f" The later half is {excess_claims:+,.0f} claims off the earlier half's level."
            ),
            statistics={
                "early_years": f"{int(years[0])}-{int(years[middle - 1])}",
                "late_years": f"{int(years[middle])}-{int(years[-1])}",
                "early_ae": round(early_ae, 4),
                "late_ae": round(late_ae, 4),
                "ratio_late_over_early": round(test.ratio, 4),
                "chi_squared": round(test.chi_squared, 2),
                "p_value": round(test.p_value, 6),
                "p_null_calibrated": round(calibrated_p, 6),
                "graded_by": graded_by,
                **_floors_on_card(floors),
                "alpha": round(alpha, 6),
                "early_claims": round(early_claims, 1),
                "late_claims": round(late_claims, 1),
                "early_expected": round(early_expected, 1),
                "late_expected": round(late_expected, 1),
                "dispersion_phi": round(phi, 3),
                "early_lower_ci": _round(early_wide[0], 4),
                "early_upper_ci": _round(early_wide[1], 4),
                "late_lower_ci": _round(late_wide[0], 4),
                "late_upper_ci": _round(late_wide[1], 4),
                "early_person_years": _round(early["PersonYears"].sum() if "PersonYears" in early else None, 1),
                "late_person_years": _round(late["PersonYears"].sum() if "PersonYears" in late else None, 1),
                "excess_claims_vs_early": round(excess_claims, 1),
                "expected_at_early_rate": round(expected_at_early_rate, 1),
                "midpoint_year": midpoint_year,
                "years_used": int(len(years)),
                "years_dropped_by_min_cohort": years_dropped,
                "sensitive_years": sensitivity.get("sensitive_years", []),
                "worst_year": sensitivity.get("worst_year"),
                "worst_year_p": sensitivity.get("worst_p"),
            },
            method=(
                f"Split fixed at the midpoint of the year span (not data-selected), then a "
                f"two-rate Poisson deviance test of the later half against the earlier, "
                f"divided by the line's measured dispersion φ={phi:.2f}, judged at "
                f"α={alpha:g} (MATERIAL below α/{10.0:g}) against the line's own null: "
                f"{floors.describe()}. The split is not searched, so unlike a break search "
                f"there is no multiplicity for the calibration to absorb — what it buys here "
                f"is the line's actual scatter rather than an assumed one. Each half's own "
                f"{level_pct} Byar "
                f"interval alongside. Years below the minimum cohort are excluded when "
                f"enough remain; the count excluded is stated. Sensitivity = the same test "
                f"with one year deleted at a time, the split held at {midpoint_year}."
            ),
            evidence=[f"{_source_key(measure)}:{measure}"],
            kind=KIND_TEST,
            detail=EvidenceDetail(
                source=_source_key(measure),
                columns=_columns(exposure_unit),
                rows=rows[:MAX_EVIDENCE_ROWS],
                rows_total=len(rows),
                plot={
                    "kind": "series",
                    "x": "year",
                    "y": {"key": "ae", "label": f"{measure} A/E by year"},
                    "band": {"lower": "lower_ci", "upper": "upper_ci"},
                    "segments": [
                        {
                            "y": round(early_ae, 4),
                            "from_x": int(years[0]),
                            "to_x": int(years[middle - 1]),
                            "label": f"first half fitted {early_ae:.3f}",
                        },
                        {
                            "y": round(late_ae, 4),
                            "from_x": int(years[middle]),
                            "to_x": int(years[-1]),
                            "label": f"second half fitted {late_ae:.3f}",
                        },
                    ],
                    "markers": [{"x": midpoint_year, "label": "fixed midpoint"}],
                    "y_unit": "A/E",
                },
                note=(
                    f"Each horizontal line is one half's fitted A/E across its own years; the "
                    f"dashed marker at {midpoint_year} is the fixed split, and every year at or "
                    f"before it belongs to the first half. "
                    f"Years dropped as too thin to test: {years_dropped}. "
                    "This is a different question from the changepoint finding, which searches "
                    "every possible break: a fixed midpoint and a searched break are both honest "
                    "answers about the same series and may legitimately disagree — one asks "
                    "whether the window as a whole hides two regimes, the other where the data "
                    "would most like to cut."
                ),
            ),
            size=FindingSize(
                excess_claims=round(excess_claims, 1),
                share_of_expected=(
                    round(abs(excess_claims) / expected_at_early_rate, 4)
                    if expected_at_early_rate > 0 else None
                ),
                exposure=_round(
                    (early["PersonYears"].sum() + late["PersonYears"].sum())
                    if "PersonYears" in usable else None, 1
                ),
                exposure_unit=exposure_unit,
            ),
            tests_run=1,
        ))

    return findings


def _sensitivity(early, late, baseline_p: float, alpha: float, phi: float = 1.0,
                 floors=None) -> Dict[str, Any]:
    """
    Leave-one-year-out on the same two-rate test, split pinned to the midpoint year.

    ``leave_one_out`` deletes one row from whichever series it is handed, so each half is
    walked with the other half's totals held fixed. The union of the two passes is exactly
    "delete one year and re-test", because deleting a year can only change the totals of
    the half it belongs to.
    """
    early_claims = float(early["ClaimCount"].sum())
    early_expected = float(early["ExpectedClaims"].sum())
    late_claims = float(late["ClaimCount"].sum())
    late_expected = float(late["ExpectedClaims"].sum())

    def grade(result) -> float:
        if floors is not None and floors.calibrated:
            calibrated = floors.p_value(result.chi_squared)
            if calibrated is not None:
                return calibrated
        return result.p_value

    def early_p(claims, expected) -> float:
        return grade(two_rate_test(late_claims, late_expected, sum(claims), sum(expected),
                                   phi))

    def late_p(claims, expected) -> float:
        return grade(two_rate_test(sum(claims), sum(expected), early_claims, early_expected,
                                   phi))

    passes = [
        leave_one_out(list(early["Year"]), list(early["ClaimCount"]),
                      list(early["ExpectedClaims"]), alpha, early_p),
        leave_one_out(list(late["Year"]), list(late["ClaimCount"]),
                      list(late["ExpectedClaims"]), alpha, late_p),
    ]

    sensitive: List[int] = []
    years_tested = 0
    best = None
    for part in passes:
        if not part:
            continue
        sensitive.extend(int(year) for year in (part.get("sensitive_years") or []))
        years_tested += int(part.get("years_tested") or 0)
        if part.get("worst_year") is None or part.get("worst_p") is None:
            continue
        shift = abs(float(part["worst_p"]) - float(baseline_p))
        candidate = (shift, -int(part["worst_year"]), float(part["worst_p"]), int(part["worst_year"]))
        if best is None or candidate > best:
            best = candidate

    return {
        "sensitive_years": sorted(sensitive),
        "years_tested": years_tested,
        "worst_year": best[3] if best else None,
        "worst_p": _round(best[2], 6) if best else None,
    }


def _year_rows(block) -> List[Dict[str, Any]]:
    """Per-year rows behind the halves — sorted by year, so truncation is reproducible."""
    rows: List[Dict[str, Any]] = []
    for _, row in block.sort_values("Year").iterrows():
        year = _round(row.get("Year"), 0)
        if year is None:
            continue
        rows.append({
            "year": int(year),
            "ae": _round(row.get("AERatio"), 4),
            "lower_ci": _round(row.get("LowerCI"), 4),
            "upper_ci": _round(row.get("UpperCI"), 4),
            "claims": _round(row.get("ClaimCount"), 1),
            "expected_claims": _round(row.get("ExpectedClaims"), 1),
            "person_years": _round(row.get("PersonYears"), 1),
        })
    return rows


def _columns(exposure_unit: str) -> List[Dict[str, Any]]:
    return [
        {"key": "year", "label": "Year", "unit": "years", "decimals": 0},
        {"key": "ae", "label": "A/E", "unit": "ratio", "decimals": 3},
        {"key": "lower_ci", "label": "Lower", "unit": "ratio", "decimals": 3},
        {"key": "upper_ci", "label": "Upper", "unit": "ratio", "decimals": 3},
        {"key": "claims", "label": "Actual", "unit": "claims", "decimals": 0},
        {"key": "expected_claims", "label": "Expected", "unit": "claims", "decimals": 0},
        {"key": "person_years", "label": "Exposure", "unit": exposure_unit, "decimals": 1},
    ]


def _source_key(measure) -> str:
    """Which store key this line's year rows came from — the merged view hides it."""
    from pipeline.helpers._measure import RECOVERY

    return "recovery_by_year" if str(measure) == RECOVERY else "ae_by_year"


def _exposure_unit(measure) -> str:
    """
    Which years these person-years are.

    The recovery line counts disabled claim-years, not policy-years, and the two are not
    comparable — the same phrase means different things on different rows, so it is
    labelled rather than assumed.
    """
    from pipeline.helpers._measure import RECOVERY

    return "disabled claim-years" if str(measure) == RECOVERY else "policy-years"


def _round(value, digits: int):
    """Round for display, keeping absent and NaN as None rather than as a fake zero."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return round(number, digits)


def _floors_on_card(floors) -> dict:
    """The null's floors as published figures, or blanks when they were refused."""
    from pipeline.insights.stats._calibration import published

    return published(floors)
