"""
d20_changepoint.py — Did the experience *turn* somewhere, or drift all the way through?

A trend says the end differs from the start; this says where the line broke, which is
the question that actually gets asked in an investigation ("was it 2020?"). The break
is chosen by maximising the Poisson log-likelihood improvement over one constant A/E
for the whole series and tested on 1 d.f., so a break reported at p<0.05 is not merely
the most flattering split of a noisy series.

"Chosen by the data" is the part a reviewer has to be able to check, so it is stated
here rather than left in a function nobody opens. Every candidate split is scored, and
the finding carries how far the winner beat the runner-up: a break whose second-best
split is nearly as good was found because we looked for one, and the number of
candidate splits is therefore the number of tests this finding ran. The yearly path is
carried with the two fitted levels drawn on it, so the step is something to look at and
not a sentence to take on trust.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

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
    best_single_changepoint,
    leave_one_out,
    material_level,
    poisson_deviance,
)

DETECTOR_ID = "changepoint"
LABEL = "Single break point in the year path"
CONFIG_DEPS = ("confidence_level", "min_cohort_size")
WHAT_IT_TESTS = (
    "Whether the line's A/E path steps from one level to another at one identifiable "
    "year, or whether the biggest step to be found is no bigger than noise."
)
INFERENCE = (
    "Poisson likelihood-ratio scan of every candidate split year — the deviance fall "
    "over one constant level, dispersion-corrected and tested on 1 d.f., graded against "
    "a simulated floor because the split was searched for, not nominated."
)

#: Years required either side of a candidate split — mirrors ``_stats``'s default, and
#: the reason a series shorter than four years yields no finding at all.
MIN_YEARS_EITHER_SIDE = 2

#: Below this many usable years the min-cohort filter is abandoned rather than reported.
MIN_USABLE_YEARS = 4

_COLUMNS = [
    {"key": "year", "label": "Year", "unit": "year"},
    {"key": "ae", "label": "A/E", "unit": "ratio", "decimals": 3},
    {"key": "claims", "label": "Actual", "unit": "claims", "decimals": 0},
    {"key": "expected_claims", "label": "Expected", "unit": "claims", "decimals": 0},
]


def detect(ctx: StatContext) -> List[StatFinding]:
    frame = ctx.by_year()
    if frame.empty or "Year" not in frame.columns:
        return []

    alpha = alpha_for(ctx.confidence)
    strong = material_level(alpha)
    level_pct = f"{ctx.confidence:.0%}"
    findings: List[StatFinding] = []

    for measure, block in frame.groupby("Benefit", sort=True):
        measure = str(measure)
        phi = ctx.phi_for(measure)
        filtered = block[block.get("MeetsMinCohort", True) != False]  # noqa: E712
        dropped = int(len(block) - len(filtered))
        fallback = len(filtered) < MIN_USABLE_YEARS
        usable = (block if fallback else filtered).sort_values("Year")

        years = [int(v) for v in usable["Year"].tolist()]
        ratios = [float(v) for v in usable["AERatio"].tolist()]
        claims = [float(v) for v in usable["ClaimCount"].fillna(0.0).tolist()]
        expected = [float(v) for v in usable["ExpectedClaims"].fillna(0.0).tolist()]

        best = best_single_changepoint(
            years, claims, expected, min_years=MIN_YEARS_EITHER_SIDE, phi=phi
        )
        if not best:
            continue

        # The same split search, scored in full. ``best_single_changepoint`` keeps only the
        # winner, which leaves the one comparison that matters for a searched-for break
        # unanswerable: was the winner actually better, or just luckier than its rivals?
        profile = _split_profile(years, claims, expected, phi=phi)
        winner = _winner(profile)
        # Two routes to the same winner. If this local loop and the shared test ever
        # disagree, the finding is not entitled to a verdict either way.
        agrees = bool(
            winner
            and int(winner["break_year"]) == int(best["break_year"])
            and abs(winner["deviance_improvement"] - float(best["deviance_improvement"])) < 1e-9
        )
        runner_up = _runner_up(profile)
        best_improvement = float(best["deviance_improvement"])
        rivals = len(profile) - 1
        within_half = sum(
            1 for row in profile
            if row is not winner and row["deviance_improvement"] >= 0.5 * best_improvement
        )

        significance = float(best["p_value"])
        # A searched break cannot be graded by a χ²₁ tail. The winner is the largest of many
        # correlated candidates, and on a line with nothing in it the largest of many is
        # routinely several times the 1-d.f. threshold — which is how this detector came to
        # name a break in 2017 for a series that stepped in 2020. The line's own null says how
        # far the best of many splits travels for no reason; that is the floor now.
        floors = ctx.null_floors(measure, "changepoint", years=years, observed=claims,
                                 expected=expected, alpha=alpha)
        calibrated_p = floors.p_value()
        if calibrated_p is None:
            calibrated_p, graded_by = significance, f"χ²₁, not calibrated ({floors.note})"
        else:
            graded_by = "null-calibrated"
        significant = calibrated_p < alpha
        if not agrees:
            severity = INFO
        elif calibrated_p <= strong:
            severity = MATERIAL
        elif significant:
            severity = WATCH
        else:
            severity = INFO

        sensitivity = _leave_one_year_out(years, claims, expected, alpha, int(best["break_year"]),
                                          phi, floors=floors)
        fragile = [int(y) for y in sensitivity.get("sensitive_years", [])]
        shift = best["ratio_shift"]
        # The floors are in the same units as the statistic that was graded, and the statistic
        # that was graded is the deviance gain *after* dispersion. Printing 134.04 deviance
        # beside a floor of 8.14 looks like a landslide and means nothing of the kind: on this
        # line the 134 becomes 10.1 once its own year-to-year scatter is allowed for, which is
        # why the two numbers have to be quoted together or not at all.
        graded_statistic = best_improvement / max(1.0, phi)

        if significant and agrees:
            headline = (
                f"{measure}: the best single break falls between {best['last_year_before']} and "
                f"{best['break_year']}, A/E moving {best['ae_before']:.3f} → {best['ae_after']:.3f} "
                f"({shift:+.2f}× step), worth {graded_statistic:.2f} deviance where "
                f"{floors.short()} (graded p={calibrated_p:.4f}, counting-error "
                f"p={significance:.4f}). "
                f"Of {len(profile)} candidate splits the runner-up"
                + (
                    f" at {runner_up['break_year']} improves the fit by "
                    f"{runner_up['deviance_improvement']:.2f} against the winner's "
                    f"{best_improvement:.2f}"
                    if runner_up else " is not comparable"
                )
                + (f"; it does not survive dropping {', '.join(str(y) for y in fragile)}"
                   if fragile else "")
                + "."
            )
        elif significant and not agrees:
            headline = (
                f"{measure}: the break search gives two different answers for the same year "
                f"path, so no break is claimed."
            )
        else:
            headline = (
                f"{measure}: no break stands out beyond what noise explains — the best of "
                f"{len(profile)} candidate splits (at {best['break_year']}) is worth "
                f"{graded_statistic:.2f} deviance after its dispersion, where "
                f"{floors.short()} (graded p={calibrated_p:.4f} against α={alpha:g}); "
                f"{within_half} other split(s) come "
                f"within half of it, so the "
                f"{best['ae_before']:.3f} → {best['ae_after']:.3f} step between "
                f"{best['last_year_before']} and {best['break_year']} is not evidence the "
                f"experience turned."
            )

        excess_after = float(best["claims_after"]) - float(best["expected_after"])
        exposure_after = float(
            usable.loc[usable["Year"] >= int(best["break_year"]), "PersonYears"].sum()
        ) if "PersonYears" in usable.columns else 0.0

        findings.append(StatFinding(
            id=f"{DETECTOR_ID}|{measure}",
            detector=DETECTOR_ID,
            subject=measure,
            measure=measure,
            severity=severity,
            found=bool(significant),
            headline=headline,
            statistics={
                "break_year": int(best["break_year"]),
                "last_year_before": int(best["last_year_before"]),
                "ae_before": _round(best["ae_before"], 4),
                "ae_after": _round(best["ae_after"], 4),
                "ratio_shift": _round(shift, 4),
                "overall_ae": _round(best["overall_ae"], 4),
                "claims_before": _round(best["claims_before"], 1),
                "expected_before": _round(best["expected_before"], 1),
                "claims_after": _round(best["claims_after"], 1),
                "expected_after": _round(best["expected_after"], 1),
                "excess_claims_before": _round(
                    float(best["claims_before"]) - float(best["expected_before"]), 1),
                "excess_claims_after": _round(excess_after, 1),
                "deviance_improvement": _round(best_improvement, 2),
                # Every figure the headline quotes has to be on the card, and the figure the
                # headline now quotes is the graded one: raw deviance beside a dispersion-
                # adjusted floor is two numbers that cannot be compared.
                "deviance_graded": _round(graded_statistic, 2),
                "dispersion_phi": round(phi, 3),
                "p_value": _round(significance, 6),
                # The χ² figure stays on the card because it is still the number the search
                # produced; the calibrated one is the number the verdict used, and a reader
                # who notices they differ is looking at exactly the multiplicity the χ² ignores.
                "p_null_calibrated": _round(calibrated_p, 6),
                "graded_by": graded_by,
                **_floors_on_card(floors),
                "alpha": round(alpha, 6),
                "significant": bool(significant),
                "n_candidate_splits": int(len(profile)),
                "improvement_of_best": _round(best_improvement, 2),
                "second_best_year": (int(runner_up["break_year"]) if runner_up else None),
                "second_best_improvement": (
                    _round(runner_up["deviance_improvement"], 2) if runner_up else None),
                "splits_within_half_of_best": int(within_half),
                "rival_splits": int(rivals),
                "years_in_window": int(len(block)),
                "years_dropped_by_min_cohort": dropped,
                "min_cohort_fallback_used": bool(fallback),
                "sensitive_years": fragile,
                "worst_year": sensitivity.get("worst_year"),
                "worst_year_p": sensitivity.get("worst_p"),
                "break_year_moves": bool(sensitivity.get("break_year_moves_when_dropping")),
                "break_year_if_year_dropped": sensitivity.get("break_year_moves_when_dropping", {}),
            },
            method=(
                f"Exhaustive single-split Poisson likelihood-ratio on the year grid "
                f"(one constant A/E per side versus one for the whole series), 1 d.f., "
                f"deviance gain divided by the line's measured dispersion φ={phi:.2f}, "
                f"splits requiring at least {MIN_YEARS_EITHER_SIDE} usable years either side. "
                f"{len(profile)} candidate splits were scored, so this finding counted as "
                f"{len(profile)} tests, not one; {within_half} of the {rivals} rivals came "
                f"within half the winner's deviance gain, and that ratio is how to read "
                f"whether the break was found or manufactured. Judged at α={alpha:g} "
                f"(MATERIAL below α/{10.0:g}); years below the {ctx.min_cohort:,.0f} "
                f"{_exposure_unit(measure)} cohort floor are excluded while at least "
                f"{MIN_USABLE_YEARS} remain. Sensitivity = the same split search re-run with "
                f"each year deleted in turn, reporting both a flipped verdict and any break "
                f"year that moves. Size is stated for the period after the break, since that "
                f"is the period a pricing decision inherits."
            ),
            evidence=[_source_frame(measure)],
            kind=KIND_TEST,
            detail=_step_detail(measure, years, ratios, claims, expected, best, severity, agrees,
                                 _note(measure, len(block), dropped, fallback, significant and agrees,
                                       len(profile))),
            size=FindingSize(
                excess_claims=_round(excess_after, 1),
                share_of_expected=(
                    _round(abs(excess_after) / float(best["expected_after"]), 4)
                    if float(best["expected_after"]) > 0 else None),
                exposure=round(exposure_after, 1) if exposure_after else None,
                exposure_unit=_exposure_unit(measure),
            ),
            # One test, not one per candidate split: the search is paid for inside the calibrated
            # null, which is a measured charge rather than an assumed one.
            tests_run=1,
            cross_check=agrees,
        ))

    return findings


def _split_profile(years: Sequence[int], claims: Sequence[float], expected: Sequence[float],
                   min_years: int = MIN_YEARS_EITHER_SIDE,
                   phi: float = 1.0) -> List[Dict[str, Any]]:
    """
    Score every candidate split, not just the winner.

    This mirrors :func:`pipeline.insights.stats._stats.best_single_changepoint` line for
    line — same zero-exposure filter, same deviance, same split range — and keeps all of
    the candidates instead of the single best. It lives here, beside the question it
    answers, rather than as a second return shape on the shared test.
    """
    rows = [
        (int(year), float(claim), float(exposure))
        for year, claim, exposure in zip(years, claims, expected)
        if float(exposure) > 0.0
    ]
    n = len(rows)
    if n < 2 * min_years:
        return []

    null_level = (sum(row[1] for row in rows) / sum(row[2] for row in rows)
                  if sum(row[2] for row in rows) > 0 else 0.0)
    null_dev = sum(poisson_deviance(row[1], row[2] * null_level) for row in rows)

    profile: List[Dict[str, Any]] = []
    for split in range(min_years, n - min_years + 1):
        pre_obs = sum(row[1] for row in rows[:split])
        pre_exp = sum(row[2] for row in rows[:split])
        post_obs = sum(row[1] for row in rows[split:])
        post_exp = sum(row[2] for row in rows[split:])
        if pre_exp <= 0 or post_exp <= 0:
            continue
        # Each side's level is its own A/E, and the deviance is summed over the years on that
        # side. Around the segment *totals* the fit is exact and the deviance is zero, which
        # makes every split tie and leaves the "break" whichever year the scan reached first.
        alt_dev = sum(
            poisson_deviance(row[1], row[2] * (pre_obs / pre_exp if index < split else post_obs / post_exp))
            for index, row in enumerate(rows)
        )
        improvement = max(0.0, null_dev - alt_dev)
        profile.append({
            "split_index": int(split),
            "break_year": int(rows[split][0]),
            "last_year_before": int(rows[split - 1][0]),
            "ae_before": pre_obs / pre_exp,
            "ae_after": post_obs / post_exp,
            "deviance_improvement": float(improvement),
            "p_value": _chi2_one_df(improvement / max(1.0, phi)),
        })
    return profile


def _winner(profile: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The best split, earliest year on a tie — the same tie-break the shared test uses."""
    best: Optional[Dict[str, Any]] = None
    for row in profile:
        if best is None or row["deviance_improvement"] > best["deviance_improvement"]:
            best = row
    return best


def _runner_up(profile: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The best split that is not the winner: how much better was the winner, really."""
    winner = _winner(profile)
    if winner is None:
        return None
    rivals = [row for row in profile if row is not winner]
    return _winner(rivals) if rivals else None


def _chi2_one_df(statistic: float) -> float:
    """
    Survival function of χ² on 1 d.f., which is ``erfc(sqrt(x/2))`` exactly.

    Only used to describe rival splits, so it does not need to reproduce the shared
    test's p-values to more than a rounding step — and it keeps this detector free of a
    second statistics dependency.
    """
    if statistic <= 0:
        return 1.0
    return float(min(1.0, max(0.0, math.erfc(math.sqrt(statistic / 2.0)))))


def _leave_one_year_out(years: Sequence[int], claims: Sequence[float],
                        expected: Sequence[float], alpha: float, break_year: int,
                        phi: float = 1.0, floors=None) -> dict:
    """
    Delete one year, re-search for a break, and look at what moved.

    A changepoint has two answers, not one: the verdict and the year. The shared
    leave-one-out helper judges the verdict — it is the same rule every other detector
    uses, so the sensitivity column means one thing across the screen — and the extra
    pass below records the other half, which is the half a reviewer notices first: the
    break sliding from 2019 to 2017 because one year came off the front of the series.
    """
    def p_of(rest_claims, rest_expected) -> float:
        # The shared helper hands back only the remaining claims and expected, so the
        # split search is indexed by position. The deviance depends on the order of the
        # years, not on their labels, so the p-values stay comparable.
        profile = _split_profile(range(1, len(rest_claims) + 1), rest_claims, rest_expected,
                                 phi=phi)
        best = _winner(profile)
        if not best:
            return 1.0
        if floors is not None and floors.calibrated:
            # Sensitivity has to be judged by the standard the verdict was judged by, or the
            # "fragile" column is answering a different question from the headline. The floors
            # come from the full-length search — marginally the stricter null of the two, so
            # this errs toward admitting fragility rather than hiding it.
            calibrated = floors.p_value(float(best["deviance_improvement"]) / max(1.0, phi))
            if calibrated is not None:
                return calibrated
        return float(best["p_value"])

    out = dict(leave_one_out(years, claims, expected, alpha, p_of))
    moves: Dict[str, int] = {}
    for index, year in enumerate(years):
        rest = [i for i in range(len(years)) if i != index]
        profile = _split_profile(
            [years[i] for i in rest], [claims[i] for i in rest], [expected[i] for i in rest])
        best = _winner(profile)
        if best and int(best["break_year"]) != break_year:
            moves[str(int(year))] = int(best["break_year"])
    out["break_year_moves_when_dropping"] = moves
    return out


def _step_detail(measure: str, years: Sequence[int], ratios: Sequence[float],
                 claims: Sequence[float], expected: Sequence[float], best: dict,
                 severity: str, agrees: bool, note: str) -> EvidenceDetail:
    """
    The yearly path with the two fitted levels drawn on it.

    The step is the finding, so the picture is the step: the observed A/E each year, a
    horizontal level for each side of the break, and a marker at the year the search
    chose. When the break is not significant the levels and the marker are left off on
    purpose — drawing them would be the visual equivalent of the sentence the headline
    just said did not hold.
    """
    rows = []
    for index, year in enumerate(years):
        rows.append({
            "year": int(year),
            "ae": _round(ratios[index], 4) if index < len(ratios) else None,
            "claims": _round(claims[index], 1),
            "expected_claims": _round(expected[index], 1),
        })
    rows.sort(key=lambda row: int(row["year"]))
    shown = rows[:MAX_EVIDENCE_ROWS]

    plot: Dict[str, Any] = {
        "kind": "step",
        "x": "year",
        "y": {"key": "ae", "label": f"{measure} A/E by year"},
        "reference_y": 1.0,
        "y_unit": "A/E",
    }
    if severity != INFO and agrees:
        first = int(shown[0]["year"]) if shown else int(best["last_year_before"])
        last = int(shown[-1]["year"]) if shown else int(best["break_year"])
        candidates = [
            {
                "y": _round(best["ae_before"], 4),
                "from_x": first,
                "to_x": min(last, int(best["last_year_before"])),
                "label": f"fitted {best['ae_before']:.3f} before",
            },
            {
                "y": _round(best["ae_after"], 4),
                "from_x": max(first, int(best["break_year"])),
                "to_x": last,
                "label": f"fitted {best['ae_after']:.3f} after",
            },
        ]
        plot["segments"] = [s for s in candidates if s["y"] is not None and s["from_x"] <= s["to_x"]]
        plot["markers"] = [{"x": int(best["break_year"]), "label": "break"}]
    return EvidenceDetail(
        source=_source_frame(measure),
        columns=_COLUMNS,
        rows=shown,
        rows_total=len(rows),
        plot=plot,
        note=note,
    )


def _note(measure: str, block_len: int, dropped: int, fallback: bool, claimed: bool,
          n_splits: int) -> str:
    """What was used and what was concluded from it, in one line under the picture."""
    bits: List[str] = []
    if fallback and dropped:
        bits.append(
            f"{dropped} of {block_len} years fell below the {_exposure_unit(measure)} cohort "
            f"floor, too many to discard, so all {block_len} were searched."
        )
    elif dropped:
        bits.append(f"{dropped} year(s) below the {_exposure_unit(measure)} cohort floor were excluded.")
    if claimed:
        bits.append(
            f"The horizontal lines are the two fitted levels; the break was chosen from "
            f"{n_splits} candidate splits, so read it against the runner-up split, not on its own."
        )
    else:
        bits.append(
            f"No break is claimed: the best of {n_splits} candidate splits is not distinguishable "
            f"from noise, so no levels are drawn on these {measure} years."
        )
    return " ".join(bits)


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
