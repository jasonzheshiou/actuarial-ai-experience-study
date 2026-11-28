"""
d80_recovery.py — Is the book returning to work on the assumed schedule?

The recovery line is priced one level below incidence — disabled-claim months against
the assumed recovery curve for that claim's diagnosis — so its exposure is claim-years,
not policy-years, and its ratio must never be read alongside the incidence lines'
magnitudes. A/E is comparable; rate levels are not. This detector keeps that straight
and looks for the three things that matter: the overall level, the drift over years,
and the diagnosis the assumption is actually keyed on.

Every finding here repeats the exposure unit in its evidence note, because on this screen
"19,588.9 person-years" and "19,588.9 disabled claim-years" look alike and mean
completely different things: the first is comparable with the CI and TPD lines, the
second is not comparable with anything except itself.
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
    ci_excludes_parity,
    interval_agrees_with_test,
    leave_one_out,
    mann_kendall,
    material_level,
    one_sample_test,
    theilsen_slope,
)

DETECTOR_ID = "recovery"
LABEL = "IP termination against the assumed curves"
CONFIG_DEPS = ("confidence_level", "min_cohort_size")
WHAT_IT_TESTS = (
    "Whether IP terminations are running at the rate the bundle's assumed recovery curves "
    "predict — in total, over the years, and for each diagnosis the curves are keyed on."
)
INFERENCE = (
    "The level and trend machinery re-applied to claim-year exposure: dispersion-"
    "corrected Poisson deviance on the overall recovery A/E, Theil–Sen/Mann–Kendall "
    "drift over the years, and one-sample tests per diagnosis."
)

#: A total drift of this much in recovery A/E across the window is worth calling material
#: rather than merely significant. Same bar as the trend detector draws for the incidence
#: lines (``d10_trend.MATERIAL_DRIFT``), kept as its own named constant here so the two
#: screens can be compared by eye without one importing the other's tuning.
MATERIAL_DRIFT = 0.30

#: The recovery line's exposure is disabled claim-years (claim-months ÷ 12), never
#: policy-years. Stated on every size, note and column label that touches it.
EXPOSURE_UNIT = "disabled claim-years"

#: Below this many years there is no trend to fit, only wobble.
MIN_YEARS = 4

#: Restated in every note so a reviewer cannot read the exposure as policy-years.
_UNIT_NOTE = (
    f"Exposure on this line is {EXPOSURE_UNIT} — disabled claim-months ÷ 12, not "
    "policy-years — so it must never be compared with the incidence lines' exposure or "
    "with the rates built on it. Only the A/E is comparable across lines."
)


def detect(ctx: StatContext) -> List[StatFinding]:
    findings: List[StatFinding] = []

    # The recovery line is a separate experience line: on a benefits-only selection its
    # findings would be about something the page is not showing.
    if not ctx.covers("IP Termination"):
        return findings

    alpha = alpha_for(ctx.confidence)
    strong = material_level(alpha)
    level_pct = f"{ctx.confidence:.0%}"

    findings.extend(_overall(ctx, alpha, strong, level_pct))
    findings.extend(_path(ctx, alpha))
    findings.extend(_diagnosis(ctx, alpha, strong, level_pct))
    return findings


# ------------------------------------------------------------------ the whole line

def _overall(ctx: StatContext, alpha: float, strong: float, level_pct: str) -> List[StatFinding]:
    """The whole-window level, on the recovery basis."""
    summary = ctx.frame("recovery_summary")
    if summary.empty:
        return []

    row = summary.iloc[0]
    claims = float(row.get("ClaimCount") or 0.0)
    expected = float(row.get("ExpectedClaims") or 0.0)
    ae = float(row.get("AERatio") or 0.0)
    lower = float(row.get("LowerCI") or 0.0)
    upper = float(row.get("UpperCI") or 0.0)
    exposure = float(row.get("PersonYears") or 0.0)
    line = str(row.get("Benefit") or "IP Termination")

    phi = ctx.phi_for(line)
    chi2, p_value = one_sample_test(claims, expected, phi)
    lower_q, upper_q = dispersion_widened_interval(ae, lower, upper, phi)
    excludes = ci_excludes_parity(lower_q, upper_q)
    agrees = interval_agrees_with_test(lower_q, upper_q, p_value, alpha)
    direction = "slower than assumed" if ae > 1 else "faster than assumed" if ae < 1 else "on assumption"

    if agrees is None:
        severity = INFO
        verdict = "not measurable at this confidence"
    elif not agrees:
        # The interval and the test contradict each other, and which one is wrong is not
        # knowable from here — so the finding is a defect to investigate, not a result.
        severity = WATCH
        verdict = f"the {level_pct} interval and the significance test disagree, so no verdict is offered"
    elif p_value < strong:
        severity = MATERIAL
        verdict = f"materially {direction}"
    elif p_value < alpha:
        severity = WATCH
        verdict = f"{direction} at the {level_pct} level"
    else:
        severity = INFO
        verdict = "consistent with the assumed curves"

    rows = [{
        "line": line,
        "ae": _round(ae, 4),
        "lower_ci": _round(lower_q, 4),
        "upper_ci": _round(upper_q, 4),
        "terminations": _round(claims, 1),
        "expected_terminations": _round(expected, 1),
        "disabled_claim_years": _round(exposure, 2),
        "credibility_z": _round(row.get("CredibilityZ"), 4),
        "weighted_ae": _round(row.get("WeightedAE"), 4),
    }]

    return [StatFinding(
        id=f"{DETECTOR_ID}|overall",
        detector=DETECTOR_ID,
        subject="IP termination",
        measure="IP Termination",
        severity=severity,
        headline=(
            f"IP termination is running at {ae:.3f}× the assumed recovery curves "
            f"({claims:,.0f} terminations against {expected:,.0f} expected over "
            f"{exposure:,.1f} {EXPOSURE_UNIT}), which is {verdict}; "
            f"{level_pct} interval {lower_q:.3f}–{upper_q:.3f}, p={p_value:.4g}. The book is "
            f"{claims - expected:+,.0f} terminations off the assumed curves."
        ),
        statistics={
            "ae": round(ae, 4),
            "lower_ci": round(lower_q, 4),
            "upper_ci": round(upper_q, 4),
            "dispersion_phi": round(phi, 3),
            "terminations": round(claims, 1),
            "expected_terminations": round(expected, 1),
            "disabled_claim_years": round(exposure, 2),
            "observed_rate": _round(row.get("ObservedRate"), 4),
            "assumption_rate": _round(row.get("AssumptionRate"), 4),
            "deviance": round(chi2, 2),
            "p_value": round(p_value, 6),
            "exposure_unit": EXPOSURE_UNIT,
            "alpha": round(alpha, 6),
            "credibility_z": _round(row.get("CredibilityZ"), 4),
            "weighted_ae": _round(row.get("WeightedAE"), 4),
            "excess_claims": round(claims - expected, 1),
            "interval_excludes_parity": bool(excludes) if excludes is not None else None,
            "interval_and_test_agree": agrees,
            "duplicates": "level|IP Termination",
        },
        method=(
            "Poisson deviance test of A/E = 1 on monthly disabled-claim cells priced "
            "against the bundle's assumed recovery curves; exposure is claim-years. This "
            "is the recovery-basis restatement of the whole-window level finding "
            "(duplicates level|IP Termination), asked of the recovery frames rather than the "
            f"incidence ones. {level_pct} Byar interval; no significance verdict is offered "
            "unless the interval and the test agree."
        ),
        evidence=["recovery_summary"],
        kind=KIND_TEST,
        detail=EvidenceDetail(
            source="recovery_summary",
            columns=[
                {"key": "line", "label": "Line", "unit": "", "decimals": 0},
                {"key": "ae", "label": "A/E", "unit": "ratio", "decimals": 3},
                {"key": "lower_ci", "label": "Lower", "unit": "ratio", "decimals": 3},
                {"key": "upper_ci", "label": "Upper", "unit": "ratio", "decimals": 3},
                {"key": "terminations", "label": "Actual terminations", "unit": "claims", "decimals": 0},
                {"key": "expected_terminations", "label": "Expected terminations", "unit": "claims", "decimals": 0},
                {"key": "disabled_claim_years", "label": "Exposure", "unit": EXPOSURE_UNIT, "decimals": 1},
                {"key": "credibility_z", "label": "Credibility Z", "unit": "ratio", "decimals": 3},
                {"key": "weighted_ae", "label": "Credibility-weighted A/E", "unit": "ratio", "decimals": 3},
            ],
            rows=rows[:MAX_EVIDENCE_ROWS],
            rows_total=len(rows),
            plot={
                "kind": "interval",
                "x": "line",
                "y": {"key": "ae", "label": "IP termination A/E with its interval"},
                "band": {"lower": "lower_ci", "upper": "upper_ci"},
                "reference_y": 1.0,
                "y_unit": "A/E",
            },
            note=(
                "The dot is the whole-window A/E, the whisker its "
                f"{level_pct} interval, the dotted line parity at 1.000. "
                + _UNIT_NOTE + " This finding restates what the level finding says about "
                "the same line, computed on the recovery basis."
            ),
        ),
        size=FindingSize(
            excess_claims=round(claims - expected, 1),
            share_of_expected=round(abs(claims - expected) / expected, 4) if expected > 0 else None,
            exposure=round(exposure, 2) if exposure else None,
            exposure_unit=EXPOSURE_UNIT,
        ),
        tests_run=1,
        cross_check=agrees,
    )]


# ------------------------------------------------------------------ the path

def _path(ctx: StatContext, alpha: float) -> List[StatFinding]:
    """Whether the recovery A/E is drifting across the window."""
    by_year = ctx.frame("recovery_by_year")
    if len(by_year) < MIN_YEARS or "Year" not in by_year.columns or "AERatio" not in by_year.columns:
        return []

    usable = by_year[by_year.get("MeetsMinCohort", True) != False]  # noqa: E712
    if len(usable) < MIN_YEARS:
        usable = by_year
    years_dropped = int(len(by_year) - len(usable))
    usable = usable.sort_values("Year")

    years = [float(v) for v in usable["Year"].tolist()]
    ratios = [float(v) for v in usable["AERatio"].tolist()]
    counts = [float(v) for v in usable["ClaimCount"].tolist()]
    expected = [float(v) for v in usable["ExpectedClaims"].tolist()]

    slope = theilsen_slope(years, ratios)
    kendall = mann_kendall(ratios)
    if not slope or not kendall:
        return []

    drift = slope["total_change"]
    significant = kendall["p_value"] < alpha
    sensitivity = leave_one_out(years, ratios, counts, alpha, _rank_p)
    rows = _path_rows(usable)

    return [StatFinding(
        id=f"{DETECTOR_ID}|path",
        detector=DETECTOR_ID,
        subject="IP termination path",
        measure="IP Termination",
        severity=(MATERIAL if significant and abs(drift) >= MATERIAL_DRIFT else
                  WATCH if significant else INFO),
        headline=(
            f"Recovery A/E moved {drift:+.3f} over {int(slope['years'])} years "
            f"({slope['slope_per_year']:+.4f}/yr, 95% trend interval "
            f"{slope['slope_lower']:+.4f} to {slope['slope_upper']:+.4f}/yr, "
            f"τ={kendall['tau']:+.2f}, p={kendall['p_value']:.4f})"
            + (" — the recovery assumption is ageing." if significant and drift > 0
               else "." if significant else "; no significant drift.")
        ),
        statistics={
            "slope_per_year": round(slope["slope_per_year"], 5),
            "slope_lower": _round(slope["slope_lower"], 5),
            "slope_upper": _round(slope["slope_upper"], 5),
            "total_change": round(drift, 4),
            "mann_kendall_tau": round(kendall["tau"], 4),
            "mann_kendall_p": round(kendall["p_value"], 6),
            "years_observed": int(slope["years"]),
            "alpha": round(alpha, 6),
            "significant": bool(significant),
            "years_used": int(len(years)),
            "years_dropped_by_min_cohort": years_dropped,
            "terminations_window": round(sum(counts), 1),
            "expected_window": round(sum(expected), 1),
            "disabled_claim_years": _round(usable["PersonYears"].sum() if "PersonYears" in usable else None, 2),
            "sensitive_years": sensitivity.get("sensitive_years", []),
            "worst_year": sensitivity.get("worst_year"),
            "worst_year_p": _round(sensitivity.get("worst_p"), 6) if sensitivity.get("worst_p") is not None else None,
        },
        method=(
            f"Theil–Sen slope of recovery AERatio on Year with its distribution-free "
            f"interval, corroborated by tie-corrected Mann–Kendall at α={alpha:g}; MATERIAL "
            f"only when the drift also reaches ±{MATERIAL_DRIFT:g} in A/E over the window. "
            f"Years below the minimum cohort are excluded when enough remain "
            f"({years_dropped} excluded). Sensitivity = the same Mann–Kendall test with "
            f"each year deleted in turn."
        ),
        evidence=["recovery_by_year"],
        kind=KIND_TEST,
        detail=EvidenceDetail(
            source="recovery_by_year",
            columns=[
                {"key": "year", "label": "Year", "unit": "years", "decimals": 0},
                {"key": "ae", "label": "A/E", "unit": "ratio", "decimals": 3},
                {"key": "lower_ci", "label": "Lower", "unit": "ratio", "decimals": 3},
                {"key": "upper_ci", "label": "Upper", "unit": "ratio", "decimals": 3},
                {"key": "terminations", "label": "Actual terminations", "unit": "claims", "decimals": 0},
                {"key": "expected_terminations", "label": "Expected terminations", "unit": "claims", "decimals": 0},
                {"key": "disabled_claim_years", "label": "Exposure", "unit": EXPOSURE_UNIT, "decimals": 1},
            ],
            rows=rows[:MAX_EVIDENCE_ROWS],
            rows_total=len(rows),
            plot={
                "kind": "series",
                "x": "year",
                "y": {"key": "ae", "label": "Recovery A/E by year"},
                "band": {"lower": "lower_ci", "upper": "upper_ci"},
                "reference_y": 1.0,
                "y_unit": "A/E",
            },
            note=(
                "The shaded band is each year's own Byar interval, not the trend interval; "
                "wide bands mean a thin year, not a wild one. Years dropped as too thin to "
                f"test: {years_dropped}. " + _UNIT_NOTE
            ),
        ),
        size=FindingSize(
            exposure=_round(usable["PersonYears"].sum() if "PersonYears" in usable else None, 2),
            exposure_unit=EXPOSURE_UNIT,
        ),
        tests_run=1,
    )]


def _rank_p(series, _counts) -> float:
    """
    Mann–Kendall p for a leave-one-out sample.

    ``leave_one_out`` is written for counts but says the callable may be a rank test, so
    the A/E series rides in the observed slot and the claim counts ride along unused.
    """
    result = mann_kendall(series)
    return float(result["p_value"]) if result else 1.0


def _path_rows(block) -> List[Dict[str, Any]]:
    """Per-year recovery rows, sorted by year, so truncation is reproducible."""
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
            "terminations": _round(row.get("ClaimCount"), 1),
            "expected_terminations": _round(row.get("ExpectedClaims"), 1),
            "disabled_claim_years": _round(row.get("PersonYears"), 2),
        })
    return rows


# ------------------------------------------------------------------ per diagnosis

def _diagnosis(ctx: StatContext, alpha: float, strong: float, level_pct: str) -> List[StatFinding]:
    from pipeline.helpers._measure import RECOVERY

    # Diagnosis cells are thin; the recovery line's own scatter is their noise floor.
    phi = ctx.phi_for(RECOVERY)
    """Every diagnosis the assumed curves are keyed on, not just the worst one."""
    by_factor = ctx.frame("recovery_by_factor")
    if by_factor.empty or "Dimension" not in by_factor.columns:
        return []

    diagnosis = by_factor[by_factor["Dimension"] == "Diagnosis"]
    if diagnosis.empty:
        diagnosis = by_factor
    usable = diagnosis[diagnosis.get("MeetsMinCohort", True) != False]  # noqa: E712
    if usable.empty:
        usable = diagnosis

    screened: List[Dict[str, Any]] = []
    for _, row in usable.iterrows():
        claims = float(row.get("ClaimCount") or 0.0)
        expected = float(row.get("ExpectedClaims") or 0.0)
        if expected <= 0:
            continue
        chi2, p_value = one_sample_test(claims, expected, phi)
        ae = claims / expected
        z = float(row.get("CredibilityZ") or 0.0)
        screened.append({
            "level": str(row.get("Level")),
            "ae": ae,
            "lower_ci": _round(row.get("LowerCI"), 4),
            "upper_ci": _round(row.get("UpperCI"), 4),
            "claims": claims,
            "expected": expected,
            "deviance": chi2,
            "p_value": p_value,
            "z": z,
            "weighted_ae": _round(row.get("WeightedAE"), 4),
            "exposure": float(row.get("PersonYears") or 0.0),
            # Ranking keeps |off by| × credibility, so a thin diagnosis cannot head the
            # list on a ratio alone — but every one of them stays in the table below.
            "score": abs(ae - 1.0) * max(z, 0.05),
        })

    if not screened:
        return []

    worst = max(screened, key=lambda item: item["score"])
    screened_count = len(screened)
    # Every diagnosis was an equal chance to find something, so the screen as a whole had
    # this many bites at the cherry; the adjusted p is what the worst had to beat.
    bonferroni = min(1.0, worst["p_value"] * screened_count)

    ordered = sorted(screened, key=lambda item: (-abs(item["ae"] - 1.0), item["level"]))
    rows = [{
        "diagnosis": item["level"],
        "ae": _round(item["ae"], 4),
        "lower_ci": item["lower_ci"],
        "upper_ci": item["upper_ci"],
        "terminations": _round(item["claims"], 1),
        "expected_terminations": _round(item["expected"], 1),
        "disabled_claim_years": _round(item["exposure"], 2),
        "deviance": _round(item["deviance"], 2),
        "credibility_z": _round(item["z"], 4),
    } for item in ordered]

    return [StatFinding(
        id=f"{DETECTOR_ID}|diagnosis",
        detector=DETECTOR_ID,
        subject=f"IP termination · Diagnosis = {worst['level']}",
        measure="IP Termination",
        severity=(MATERIAL if worst["p_value"] < strong else
                  WATCH if worst["p_value"] < alpha else INFO),
        headline=(
            f"The recovery assumption is keyed on diagnosis, and the widest gap is "
            f"'{worst['level']}' at {worst['ae']:.3f}× on {worst['claims']:,.0f} terminations "
            f"vs {worst['expected']:,.0f} expected over {worst['exposure']:,.1f} {EXPOSURE_UNIT} "
            f"(p={worst['p_value']:.4g}), the worst of {screened_count} diagnoses screened."
        ),
        statistics={
            "diagnosis": worst["level"],
            "ae": round(worst["ae"], 4),
            "terminations": round(worst["claims"], 1),
            "expected_terminations": round(worst["expected"], 1),
            "p_value": round(worst["p_value"], 6),
            "diagnoses_observed": int(len(usable)),
            "alpha": round(alpha, 6),
            "deviance": round(worst["deviance"], 2),
            "disabled_claim_years": _round(worst["exposure"], 2),
            "credibility_z": _round(worst["z"], 4),
            "weighted_ae": worst["weighted_ae"],
            "excess_claims": round(worst["claims"] - worst["expected"], 1),
            "levels_screened": screened_count,
            "p_value_bonferroni": _round(bonferroni, 6),
        },
        method=(
            "Per-diagnosis Poisson deviance on the recovery cells, ranked by "
            "|A/E − 1| × credibility; Diagnosis has an expected side only for recovery, "
            "because that is where the assumption is keyed on it. "
            f"{screened_count} diagnoses were tested at α={alpha:g}, so this is "
            f"{screened_count} chances to find a worst one: the Bonferroni-adjusted p is "
            f"shown beside the raw one and every diagnosis screened is in the table, with "
            "its exposure, so a gap on four terminations is not mistaken for one on four "
            "hundred."
        ),
        evidence=["recovery_by_factor"],
        kind=KIND_TEST,
        detail=EvidenceDetail(
            source="recovery_by_factor",
            columns=[
                {"key": "diagnosis", "label": "Diagnosis", "unit": "", "decimals": 0},
                {"key": "ae", "label": "A/E", "unit": "ratio", "decimals": 3},
                {"key": "lower_ci", "label": "Lower", "unit": "ratio", "decimals": 3},
                {"key": "upper_ci", "label": "Upper", "unit": "ratio", "decimals": 3},
                {"key": "terminations", "label": "Actual terminations", "unit": "claims", "decimals": 0},
                {"key": "expected_terminations", "label": "Expected terminations", "unit": "claims", "decimals": 0},
                {"key": "disabled_claim_years", "label": "Exposure", "unit": EXPOSURE_UNIT, "decimals": 1},
                {"key": "deviance", "label": "Deviance vs 1.00", "unit": "count", "decimals": 2},
                {"key": "credibility_z", "label": "Credibility Z", "unit": "ratio", "decimals": 3},
            ],
            rows=rows[:MAX_EVIDENCE_ROWS],
            rows_total=len(rows),
            plot={
                "kind": "bars",
                "x": "diagnosis",
                "y": {"key": "ae", "label": "Recovery A/E by diagnosis"},
                "reference_y": 1.0,
                "y_unit": "A/E",
            },
            note=(
                "Every diagnosis the assumed curves are keyed on, ordered by how far it is "
                "off 1.000; the dotted line is parity. Read the A/E against the exposure "
                "column — a tall or short bar on a handful of terminations is a thin "
                f"diagnosis, not a wrong assumption. " + _UNIT_NOTE
            ),
        ),
        size=FindingSize(
            excess_claims=round(worst["claims"] - worst["expected"], 1),
            share_of_expected=(
                round(abs(worst["claims"] - worst["expected"]) / worst["expected"], 4)
                if worst["expected"] > 0 else None
            ),
            exposure=_round(worst["exposure"], 2),
            exposure_unit=EXPOSURE_UNIT,
        ),
        tests_run=screened_count,
    )]


def _round(value, digits: int):
    """Round for display, keeping absent and NaN as None rather than as a fake zero."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return round(number, digits)
