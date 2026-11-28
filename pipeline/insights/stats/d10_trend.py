"""
d10_trend.py — Is the path over the window actually moving, or just wobbling?

A year-on-year line that finishes higher than it started is not evidence of a trend:
on a thin book that happens more often than not. Two independent statistics are
reported so the conclusion does not rest on one assumption — Theil–Sen for the size
and sign of the drift, Mann–Kendall for whether the ordering of years carries signal
at all. Ordinary least squares on A/E ratios is deliberately not used; a single fat
year flips its sign.

Both statistics are read off the yearly path, so the finding carries that path: the
points, the interval round each one, and the fitted line the slope came from. Until
now the path was computed, reduced to a first year, a last year and two sums, and
thrown away, which left "deteriorating by +0.587 in A/E" as an adjective with a
decimal point on. The finding also carries a leave-one-year-out check, because a trend
that disappears when one year is deleted is a story about that year, not about the
window — and a reviewer is entitled to know which they are looking at without
redoing the arithmetic.
"""

from __future__ import annotations

from typing import Any, List, Optional, Sequence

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
    leave_one_out,
    mann_kendall,
    material_level,
    theilsen_slope,
)

DETECTOR_ID = "trend"
LABEL = "Path over the study window"
CONFIG_DEPS = ("confidence_level", "min_cohort_size")
WHAT_IT_TESTS = (
    "Whether the line's A/E path over the window is really drifting up or down rather "
    "than wobbling year to year, and how many claims that drift is worth."
)
INFERENCE = (
    "Theil–Sen robust slope for the size and direction of the drift, Mann–Kendall rank "
    "test for whether the year ordering carries signal, and a leave-one-year-out check "
    "that no single year carries the trend."
)

#: A total drift of this much in A/E over the whole window counts as worth reporting.
MATERIAL_DRIFT = 0.30
WATCH_DRIFT = 0.12

#: Below this many usable years the min-cohort filter is abandoned rather than reported.
MIN_USABLE_YEARS = 4

_COLUMNS = [
    {"key": "year", "label": "Year", "unit": "year"},
    {"key": "ae", "label": "A/E", "unit": "ratio", "decimals": 3},
    {"key": "lower_ci", "label": "Lower", "unit": "ratio", "decimals": 3},
    {"key": "upper_ci", "label": "Upper", "unit": "ratio", "decimals": 3},
    {"key": "fitted", "label": "Theil–Sen fit", "unit": "ratio", "decimals": 3},
    {"key": "claims", "label": "Actual", "unit": "claims", "decimals": 0},
    {"key": "expected_claims", "label": "Expected", "unit": "claims", "decimals": 0},
]


def detect(ctx: StatContext) -> List[StatFinding]:
    frame = ctx.by_year()
    if frame.empty or "Year" not in frame.columns or "AERatio" not in frame.columns:
        return []

    alpha = alpha_for(ctx.confidence)
    strong = material_level(alpha)
    level_pct = f"{ctx.confidence:.0%}"
    findings: List[StatFinding] = []

    for measure, block in frame.groupby("Benefit", sort=True):
        measure = str(measure)

        # ``MeetsMinCohort`` is an exposure floor (``PersonYears >= min_cohort_size``), so
        # dropping the thin years is usually right and occasionally leaves nothing worth
        # fitting. Which of the two happened used to be invisible in the output.
        filtered = block[block.get("MeetsMinCohort", True) != False]  # noqa: E712
        dropped = int(len(block) - len(filtered))
        fallback = len(filtered) < MIN_USABLE_YEARS
        usable = (block if fallback else filtered).sort_values("Year")

        years = [int(v) for v in usable["Year"].tolist()]
        ratios = [float(v) for v in usable["AERatio"].tolist()]
        claims = [float(v) for v in usable["ClaimCount"].fillna(0.0).tolist()]
        expected = [float(v) for v in usable["ExpectedClaims"].fillna(0.0).tolist()]
        lower_cis = list(usable["LowerCI"]) if "LowerCI" in usable.columns else [None] * len(years)
        upper_cis = list(usable["UpperCI"]) if "UpperCI" in usable.columns else [None] * len(years)
        exposure = float(usable["PersonYears"].sum()) if "PersonYears" in usable.columns else 0.0

        slope = theilsen_slope(years, ratios)
        kendall = mann_kendall(ratios)
        if not slope or not kendall:
            continue

        drift = slope["total_change"]
        p_value = float(kendall["p_value"])
        # The rank test's own floor. Being distribution-free protects the *shape* of the
        # statistic, not its scale: the tie-corrected normal approximation underneath the
        # p-value describes i.i.d. noise, and a volatile line's A/E path is i.i.d. noise in a
        # way that produces rank patterns the approximation has never seen. So the null here
        # is a decade of this line's own noise, ranked exactly the same way.
        floors = ctx.null_floors(measure, "trend", years=years, observed=claims,
                                 expected=expected, alpha=alpha)
        calibrated_p = floors.p_value(abs(float(kendall["z"])))
        if calibrated_p is None:
            calibrated_p = p_value
            graded_by = f"normal approximation, not calibrated ({floors.note})"
        else:
            graded_by = "null-calibrated"
        significant = calibrated_p < alpha

        # Two routes to a direction — the robust slope and the rank test. When they point
        # opposite ways there is no direction to report, and saying so beats printing the
        # one that happened to be the more flattering.
        routes_agree: Optional[bool] = None
        if slope["slope_per_year"] != 0.0 and kendall["s"] != 0:
            routes_agree = bool((slope["slope_per_year"] > 0.0) == (kendall["s"] > 0.0))

        if routes_agree is False:
            severity = INFO
        elif significant and calibrated_p <= strong and abs(drift) >= MATERIAL_DRIFT:
            severity = MATERIAL
        elif significant and abs(drift) >= WATCH_DRIFT:
            severity = WATCH
        else:
            severity = INFO

        sensitivity = _leave_one_year_out(years, ratios, expected, alpha, floors)
        fragile = [int(y) for y in sensitivity.get("sensitive_years", [])]

        if abs(drift) > 1e-9:
            direction = "deteriorating" if drift > 0 else "improving"
            phrase = (
                f"{direction} by about {drift:+.3f} in A/E across "
                f"{int(slope['years'])} years ({slope['slope_per_year']:+.4f} per year)"
            )
        else:
            phrase = f"flat, with no measurable drift across {int(slope['years'])} years"

        if routes_agree is False:
            tail = (
                "the robust slope and Mann–Kendall point in opposite directions, so no "
                "direction is claimed"
            )
        else:
            graded_phrase = (
                f"calibrated p={calibrated_p:.4f} (counting-error p={p_value:.4f}), "
                f"{floors.short()}"
                if floors.calibrated else
                f"p={p_value:.4f} on the normal approximation, {floors.note}"
            )
            tail = (
                f"Mann–Kendall τ={kendall['tau']:+.2f}, {graded_phrase} "
                f"({'signal' if significant else 'no signal'} at {level_pct})"
            )
            if fragile and severity != INFO:
                tail += f"; the signal goes away if {', '.join(str(y) for y in fragile)} is dropped"

        window_claims = sum(claims)
        window_expected = sum(expected)
        excess = window_claims - window_expected

        findings.append(StatFinding(
            id=f"{DETECTOR_ID}|{measure}",
            detector=DETECTOR_ID,
            subject=measure,
            measure=measure,
            severity=severity,
            # "no signal at 95%" is a clean run, not a finding about the line.
            found=bool(significant),
            headline=f"{measure} is {phrase}; {tail}.",
            statistics={
                "slope_per_year": round(slope["slope_per_year"], 5),
                "intercept": round(slope["intercept"], 4),
                "total_change": round(drift, 4),
                "slope_lower": round(slope["slope_lower"], 5),
                "slope_upper": round(slope["slope_upper"], 5),
                "mann_kendall_tau": round(kendall["tau"], 4),
                "mann_kendall_s": int(kendall["s"]),
                "mann_kendall_z": round(kendall["z"], 4),
                "mann_kendall_n": int(kendall["n"]),
                "mann_kendall_p": round(p_value, 6),
                "p_null_calibrated": round(calibrated_p, 6),
                "graded_by": graded_by,
                **_floors_on_card(floors),
                "alpha": round(alpha, 6),
                "first_year_ae": _round(ratios[0], 4) if ratios else None,
                "last_year_ae": _round(ratios[-1], 4) if ratios else None,
                "first_year": int(years[0]) if years else None,
                "last_year": int(years[-1]) if years else None,
                "years_observed": int(slope["years"]),
                "years_in_window": int(len(block)),
                "years_dropped_by_min_cohort": dropped,
                "min_cohort_fallback_used": bool(fallback),
                "claims_window": round(window_claims, 1),
                "expected_window": round(window_expected, 1),
                "excess_claims": round(excess, 1),
                "significant": bool(significant),
                "sensitive_years": fragile,
                "worst_year": sensitivity.get("worst_year"),
                "worst_year_p": sensitivity.get("worst_p"),
            },
            method=(
                f"Theil–Sen robust slope of AERatio on Year with its distribution-free "
                f"interval, corroborated by tie-corrected Mann–Kendall on the same yearly "
                f"ratios; years below the {ctx.min_cohort:,.0f} "
                f"{_exposure_unit(measure)} cohort floor are excluded while at least "
                f"{MIN_USABLE_YEARS} years remain, and used again if fewer would. "
                f"Judged at α={alpha:g} (MATERIAL below α/{10.0:g} and a total drift of at "
                f"least {MATERIAL_DRIFT:g}). Sensitivity = Mann–Kendall re-run with each "
                f"year deleted in turn; a sensitive year is one whose removal flips the "
                f"verdict."
            ),
            evidence=[_source_frame(measure)],
            kind=KIND_TEST,
            detail=_path_detail(
                measure, years, ratios, lower_cis, upper_cis, claims, expected, slope,
                _note(measure, block_len=int(len(block)), dropped=dropped, fallback=fallback),
            ),
            size=FindingSize(
                excess_claims=round(excess, 1),
                share_of_expected=round(abs(excess) / window_expected, 4) if window_expected > 0 else None,
                exposure=round(exposure, 1) if exposure else None,
                exposure_unit=_exposure_unit(measure),
            ),
            tests_run=1,
            cross_check=routes_agree,
        ))

    return findings


def _path_detail(measure: str, years: Sequence[int], ratios: Sequence[float],
                 lower_cis: Sequence[Any], upper_cis: Sequence[Any], claims: Sequence[float],
                 expected: Sequence[float], slope: dict, note: str) -> EvidenceDetail:
    """
    The yearly path the slope was read off, with the fitted line laid over it.

    The points and the line are the whole argument: a Mann–Kendall p-value says the
    ordering of these years is unlikely under noise, and nothing else on the screen shows
    what that ordering looked like. ``fitted`` is the Theil–Sen line the detector already
    had — ``slope`` and ``intercept`` — so the picture cannot disagree with the headline.
    """
    rows = []
    for index, year in enumerate(years):
        fitted = None
        if slope:
            fitted = _round(slope["intercept"] + slope["slope_per_year"] * float(year), 4)
        rows.append({
            "year": int(year),
            "ae": _round(ratios[index], 4),
            "lower_ci": _round(lower_cis[index], 4),
            "upper_ci": _round(upper_cis[index], 4),
            "fitted": fitted,
            "claims": _round(claims[index], 1),
            "expected_claims": _round(expected[index], 1),
        })
    rows.sort(key=lambda row: int(row["year"]))
    return EvidenceDetail(
        source=_source_frame(measure),
        columns=_COLUMNS,
        rows=rows[:MAX_EVIDENCE_ROWS],
        rows_total=len(rows),
        plot={
            "kind": "series",
            "x": "year",
            "y": {"key": "ae", "label": f"{measure} A/E by year"},
            "y2": {"key": "fitted", "label": "Theil–Sen fit"},
            "band": {"lower": "lower_ci", "upper": "upper_ci"},
            "reference_y": 1.0,
            "y_unit": "A/E",
        },
        note=note,
    )


def _note(measure: str, block_len: int, dropped: int, fallback: bool) -> str:
    """
    Say what was used, because the filter is otherwise invisible.

    Every number on the card was computed from these rows and no others; if the cohort
    floor quietly put the thin years back, the reader has to be able to see that the
    "robust" path includes a year with three claims in it.
    """
    unit = _exposure_unit(measure)
    if not dropped:
        return f"Each point is one year of {measure}; the dashed line is the fitted Theil–Sen path."
    if fallback:
        return (
            f"{dropped} of {block_len} years fell below the {unit} cohort floor, which would have "
            f"left too few years to fit, so all {block_len} were used — read the thin years as "
            f"part of the path. The dashed line is the fitted Theil–Sen path."
        )
    return (
        f"{dropped} year(s) below the {unit} cohort floor were excluded from the fit; the dashed "
        f"line is the fitted Theil–Sen path through what remained."
    )


def _leave_one_year_out(years: Sequence[int], ratios: Sequence[float],
                        expected: Sequence[float], alpha: float, floors=None) -> dict:
    """
    Mann–Kendall re-run once per deleted year.

    Mann–Kendall is a test on the ratios alone — the expected side plays no part in it —
    so the expected column is carried only so the shared helper sees aligned rows.
    """
    def p_of(claims, _expected) -> float:
        kendall = mann_kendall(claims) or {}
        if floors is not None and floors.calibrated and "z" in kendall:
            calibrated = floors.p_value(abs(float(kendall["z"])))
            if calibrated is not None:
                return calibrated
        return float(kendall.get("p_value", 1.0))

    return leave_one_out(years, ratios, expected, alpha, p_of)


def _source_frame(measure: str) -> str:
    """Which store frame these rows came from, so ``evidence`` points at a real frame."""
    from pipeline.helpers._measure import RECOVERY

    return "recovery_by_year" if measure == RECOVERY else "ae_by_year"


def _exposure_unit(measure: str) -> str:
    """The recovery line counts disabled claim-years, not policy-years; see ``d00_level``."""
    from pipeline.helpers._measure import RECOVERY

    return "disabled claim-years" if measure == RECOVERY else "policy-years"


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
