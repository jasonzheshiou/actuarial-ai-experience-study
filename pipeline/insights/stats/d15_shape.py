"""
d15_shape.py — one shape per line, chosen in the open.

The rest of the screen asks this line nine separate questions and reports each answer on its
own card. This one asks a single question — *what shape does this deviation have?* — and
reports one answer per line, because a line has one deviation and the shape is the part you
can act on. "CI has been running high since 2015" is an observation. "CI ran ×1.5 from 2020
to 2022 and came back down" is an investigation with a date, a direction and a size, and the
difference is nine months of someone's underwriting file.

Five candidates compete: a level, a drift, a permanent step, a block of years that reverts,
and — new here — elevated year-to-year scatter with no change of level at all. That last one
is the reason this detector exists. The screen could already measure extra volatility and
divide other tests by it; it could not *say* it, so a genuinely volatile line arrived as
several confident shape claims about a movement that had not happened. Now volatility is a
contender that has to beat the shapes and a shape has to beat it: the fit that explains the
line for the fewest parameters wins, and the winner is reported with what it beat and by how
much, on the card, so the margin of victory is visible instead of assumed.

Two things this detector deliberately does not claim. A uniform offset across the whole window
is the contest's baseline, so it is stated, not claimed — the level card owns that, and having
both claim it would be two claims for one fact. And because break positions were searched
for, the winner's evidence is judged against simulated shapeless lines rather than a χ²: a
break the search went and found does not get to claim the significance of one that was
nominated in advance.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

from pipeline.insights.stats import _shapes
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
from pipeline.insights.stats._stats import alpha_for, material_level

DETECTOR_ID = "shape"
LABEL = "Shape of the line's deviation"
CONFIG_DEPS = ("confidence_level", "min_cohort_size")
WHAT_IT_TESTS = (
    "Whether one named shape — level, drift, step, block, or extra year-to-year scatter with "
    "no level change — explains this line better than its own average and counting error, "
    "with the shape and its window chosen by penalised likelihood and calibrated against "
    "simulated lines that have no shape in them."
)
INFERENCE = (
    "Model selection by quasi-BIC (penalised likelihood) across five candidate shapes, "
    "with significance calibrated by Monte-Carlo simulation of shapeless lines rather "
    "than a χ², because the shape's window was searched for."
)

#: Below this the shape cannot be told from noise; the contest says so rather than guessing.
MIN_YEARS = _shapes.MIN_YEARS
#: A victory this thin is a coin to be re-flipped, not a verdict: the card says so.
THIN_MARGIN = 2.0
#: Dispersion counts as a claim once its interval clears counting error, and counts as a
#: material one once the whole interval sits at least this far above it. Both read off the
#: interval the dispersion table already publishes, so no new threshold is introduced here.
PHI_FLOOR_ABOVE = 1.0
MATERIAL_DOUBLING = 2.0


def detect(ctx: StatContext) -> List[StatFinding]:
    frame = ctx.by_year()
    if frame is None or frame.empty or "Year" not in frame.columns:
        return []

    alpha = alpha_for(ctx.confidence)
    strong = material_level(alpha)
    findings: List[StatFinding] = []

    for measure, block in frame.groupby("Benefit", sort=False):
        usable = block[block.get("MeetsMinCohort", True) != False]  # noqa: E712
        if len(usable) < MIN_YEARS:
            usable = block
        dropped = int(len(block) - len(usable))
        usable = usable.sort_values("Year")
        if len(usable) < MIN_YEARS:
            continue

        contest = _shapes.contest(
            str(measure),
            list(usable["Year"]),
            list(usable["ClaimCount"].fillna(0.0)),
            list(usable["ExpectedClaims"].fillna(0.0)),
            dispersion_phi=ctx.phi_for(str(measure)),
        )
        if not contest.interpretable:
            continue
        dispersion = ctx.dispersion_for(str(measure))
        basis, best, severity = _claim_for(contest, dispersion, alpha, strong)
        findings.append(_finding(str(measure), usable, contest, best, basis, dispersion,
                                 severity, alpha, dropped, ctx))
    return findings


def _claim_for(contest, dispersion, alpha: float, strong: float):
    """
    The one thing this line is entitled to claim, and how loudly.

    A line gets a single claim, in order of what actually beat its null: its shape if a shape
    beat what noise alone can buy, otherwise its volatility if that is credibly above
    counting error, otherwise nothing. Two claims on one line would be two ways of being wrong
    about it, and the card can carry both measurements while the screen is allowed one
    assertion.

    Shape evidence is graded on a calibrated p, which is coarser than α by construction: the
    finest value available is 1/(draws+1), meaning nothing in the whole simulation came close.
    That is roughly the screen's existing material level, so MATERIAL here is a more concrete
    standard than a χ² quantile — no shapeless line in 200 draws reached this far.

    Volatility is graded on the dispersion interval instead, because that is what it was
    measured against: MATERIAL when even the pessimistic end of the interval is a doubling of
    counting error, WATCH when the interval merely excludes counting error.
    """
    best = contest.best
    if best.is_shape:
        if best.calibrated_p <= strong:
            return "shape", best, MATERIAL
        if best.calibrated_p < alpha:
            return "shape", best, WATCH
    # A contest verdict of "this line is just noisy" is deliberately not a second route to a
    # volatility claim: that contest compares shapes against a null containing the line's own
    # noise, so it can never prove the noise exists. The published interval is the claim,
    # because it is calibrated against counting error at this line's volume.
    if _volatility_credible(dispersion):
        severity = MATERIAL if dispersion.phi_lower >= MATERIAL_DOUBLING else WATCH
        return "volatility", best, severity
    return "none", best, INFO


def _volatility_credible(dispersion) -> bool:
    """Whether the line's scatter is credibly wider than its counts explain."""
    return bool(
        dispersion is not None
        and dispersion.credible
        and dispersion.phi_lower > PHI_FLOOR_ABOVE
    )


def _finding(measure: str, usable, contest, best, basis: str, dispersion, severity: str,
             alpha: float, dropped: int, ctx) -> StatFinding:
    runner_up = contest.runner_up()
    phi = float(getattr(dispersion, "phi", 1.0))
    claims_shape = basis == "shape"
    rows = _rows(usable)
    claims = float(usable["ClaimCount"].sum())
    expected = float(usable["ExpectedClaims"].sum())
    exposure = _sum(usable["PersonYears"]) if "PersonYears" in usable else None
    gap = None if runner_up is None else round(runner_up.qbic - best.qbic, 2)

    return StatFinding(
        id=f"{DETECTOR_ID}|{measure}",
        detector=DETECTOR_ID,
        subject=measure,
        measure=measure,
        severity=severity,
        # Only a contest that actually crowned a shape is a finding; a line whose years are
        # merely noisy, or merely steady, is a test that came back clean.
        found=claims_shape,
        headline=_headline(measure, best, basis, phi, dispersion, severity),
        statistics={
            "claim_basis": basis,
            "shape": ("volatility" if basis == "volatility"
                      else best.shape if claims_shape else "none"),
            "shape_label": best.label,
            "direction": best.direction,
            "window_first_year": best.first_year,
            "window_last_year": best.last_year,
            "years_used": contest.years,
            "years_dropped_by_min_cohort": dropped,
            "magnitude": round(best.magnitude, 4),
            "magnitude_pct": round(best.magnitude * 100.0, 2) if basis == "shape"
            and best.shape == "drift" else "",
            "fitted_level": round(best.level, 4),
            "baseline_level": round(best.baseline_level, 4),
            "sigma_year": round(best.sigma_year, 4),
            "dispersion_phi": round(phi, 3),
            "dispersion_phi_lower": _round(getattr(dispersion, "phi_lower", None), 3),
            "dispersion_phi_upper": _round(getattr(dispersion, "phi_upper", None), 3),
            "dispersion_years": int(getattr(dispersion, "years", 0) or 0),
            "margin_over_flat": round(best.margin, 2),
            "null_margin_95": round(contest.null_margin, 2),
            "calibrated_p": round(best.calibrated_p, 6),
            "alpha": round(alpha, 6),
            "runner_up": "" if runner_up is None else runner_up.label,
            "runner_up_margin": gap if gap is not None else "",
            "margin_drift": _margin_of(contest, "drift"),
            "margin_step": _margin_of(contest, "step"),
            "margin_shock": _margin_of(contest, "shock"),
            "margin_volatility": _margin_of(contest, "flat", volatile=True),
            "excess_claims": round(best.excess_claims, 1),
            "claims": round(claims, 1),
            "expected_claims": round(expected, 1),
            "person_years": _round(exposure, 1),
        },
        method=(
            f"Five shapes fitted to log A/E — level, drift, step, block, and a level with "
            f"free year-to-year variance — each scored by −2·logL + k·log n on a variance of "
            f"1/claims plus any fitted year-to-year variance, with one parameter charged per "
            f"searched break position. Winner: {best.label}, {best.margin:.1f} better than the "
            f"best explanation with no shape in it ({contest.shapeless_label}). That margin is "
            f"judged against {contest.null_margin:.1f} — the best a shapeless line drawn "
            f"{_shapes.NULL_DRAWS} times from this line's own level, counting error and "
            f"year-to-year scatter managed after the same search — rather than against a χ², "
            f"because the break position was searched for and the search is paid for inside "
            f"the calibration instead of by a multiplicity count (tests_run is one contest, "
            f"not nine tests). This line's dispersion from "
            f"the dispersion table is φ={phi:.2f}; the free-variance fit measures the same "
            f"scatter a second way, and the two disagreeing is worth seeing rather than "
            f"smoothing."
        ),
        evidence=[f"{_source_key(measure)}:{measure}"],
        kind=KIND_TEST,
        what_it_tests=WHAT_IT_TESTS,
        detail=EvidenceDetail(
            source=_source_key(measure),
            columns=_columns(_exposure_unit(measure)),
            rows=rows[:MAX_EVIDENCE_ROWS],
            rows_total=len(rows),
            plot={
                "kind": "series",
                "x": "year",
                "y": {"key": "ae", "label": f"{measure} A/E by year"},
                "band": {"lower": "lower_ci", "upper": "upper_ci"},
                "segments": _segments(best),
                "markers": _markers(best),
                "y_unit": "A/E",
            },
            note=_note(best, runner_up, gap, dropped, ctx),
        ),
        size=FindingSize(
            # Only a shape costs claims. A volatility finding describes how a line moves,
            # not a movement it made, so quoting an excess against a fitted level here would
            # bill the reader for a shift nobody is claiming.
            excess_claims=None if basis == "volatility" else round(best.excess_claims, 1),
            share_of_expected=(None if basis == "volatility" or expected <= 0
                               else round(abs(best.excess_claims) / expected, 4)),
            exposure=_round(exposure, 1),
            exposure_unit=_exposure_unit(measure),
        ),
        tests_run=1,
    )


def _headline(measure: str, best, basis: str, phi: float, dispersion, severity: str) -> str:
    """One sentence carrying what the evidence supports: shape, window, direction, size."""
    if basis == "volatility":
        return (
            f"{measure}: no shape beats its own noise — the best was {best.label} at "
            f"calibrated p={best.calibrated_p:.3g} — but its years scatter φ={phi:.1f}× what "
            f"its claim counts justify "
            f"({_round(dispersion.phi_lower, 1)}–{_round(dispersion.phi_upper, 1)} over "
            f"{dispersion.years} years). The line is volatile, not moving."
        )
    if severity == INFO:
        if best.describes_volatility:
            return (f"{measure}: level steady at {best.level:.3f}× with years that scatter "
                    f"σ={best.sigma_year:.3f} (φ={phi:.2f}) — ordinary movement for a line of "
                    f"this size, and no shape to report.")
        return (f"{measure}: {best.label}, which is no better than a shapeless line manages "
                f"(calibrated p={best.calibrated_p:.3g}); nothing of a shape to report.")
    if best.describes_volatility:
        return (f"{measure}: no shift in level — {best.level:.3f}× across "
                f"{best.first_year}–{best.last_year} — but the years scatter σ="
                f"{best.sigma_year:.3f}, {phi:.1f}× what its claim counts account for. The "
                f"line is volatile, not moving.")
    if best.shape == "flat":
        return (f"{measure}: sits at {best.level:.3f}× its assumption for the whole window "
                f"with no shape in it; {best.excess_claims:+,.0f} claims off the assumption.")
    if best.shape == "drift":
        span = max((best.last_year or 1) - (best.first_year or 0), 1)
        return (f"{measure}: drift of {best.magnitude * 100:+.0f}% across "
                f"{best.first_year}–{best.last_year}, "
                f"{(math.exp(math.log1p(best.magnitude) / span) - 1) * 100:+.1f}% a year, "
                f"{best.excess_claims:+,.0f} claims against where it started.")
    if best.shape == "step":
        return (f"{measure}: step at {best.first_year} from {best.baseline_level:.3f}× to "
                f"{best.level:.3f}× and no return; {best.excess_claims:+,.0f} claims since.")
    return (f"{measure}: {best.first_year}–{best.last_year} ran ×{best.magnitude:.2f} the "
            f"level of the years around it and came back; {best.excess_claims:+,.0f} claims in "
            f"those years.")


def _note(best, runner_up, gap, dropped: int, ctx) -> str:
    """The margin of victory, stated in the units the contest was scored in."""
    if runner_up is None:
        victory = "No alternative was scoreable on this few years."
    else:
        victory = (f"What it beat: {runner_up.label}, by {gap:.1f} points of penalised "
                   f"likelihood"
                   + (", a thin margin — read the window as approximate."
                      if gap is not None and gap < THIN_MARGIN else "."))
    return (
        f"Flat lines are the winning shape as it was fitted; the band is each year's own "
        f"{ctx.confidence:.0%} interval, which is why thin years carry little weight. "
        f"{victory} Years dropped as too thin to fit: {dropped}. Other cards on this line "
        f"answer different questions and may disagree: the changepoint card fixes exactly one "
        f"break because that is its question, while this contest is allowed to answer 'no "
        f"break, a noisy line'."
    )


def _margin_of(contest, shape: str, volatile: bool = False):
    for fit in contest.fits:
        if fit.shape == shape and fit.volatile == volatile:
            return round(fit.margin, 2)
    return None


def _segments(best):
    """
    The winning shape drawn as it was fitted.

    A block gets three runs — before, during, after — because the whole difference between a
    block and a step is that the level comes back, and a single line across the picture would
    hide the exact thing being claimed. A drift draws nothing: a horizontal segment would
    misrepresent it, and the year series shows the slope better than a line can.
    """
    if best.shape == "drift":
        return []
    return [{"y": segment["level"], "from_x": segment["from_year"],
             "to_x": segment["to_year"], "label": best.label}
            for segment in best.segments]


def _markers(best):
    if best.shape in ("step", "shock") and best.first_year:
        return [{"x": int(best.first_year), "label": f"{best.shape} starts"}]
    if best.shape == "drift" and best.first_year:
        return [{"x": int(best.first_year), "label": "drift start"},
                {"x": int(best.last_year), "label": "drift end"}]
    return []


def _rows(block) -> List[Dict[str, Any]]:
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
    from pipeline.helpers._measure import RECOVERY

    return "recovery_by_year" if str(measure) == RECOVERY else "ae_by_year"


def _exposure_unit(measure) -> str:
    from pipeline.helpers._measure import RECOVERY

    return "disabled claim-years" if str(measure) == RECOVERY else "policy-years"


def _sum(column):
    try:
        return float(column.sum())
    except (TypeError, ValueError):
        return None


def _round(value, digits: int):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else round(number, digits)
