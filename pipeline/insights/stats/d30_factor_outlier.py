"""
d30_factor_outlier.py — Which levels are off, and are they off *given the book*?

Two comparisons, because they answer different questions. Against 1.00 asks whether a
level met its own pricing; against the measure's own overall A/E asks whether the
level is unusual within this book. A level can pass the first and fail the second, and
that is usually the interesting one — it means the deviation is shared across the book
rather than specific to the level.

Findings are capped per measure and ranked by deviation weighted by credibility, so a
thin level producing a spectacular ratio cannot head the list. The cap is a display
decision, not a statistical one, and used to be invisible: three levels survived and the
screening ran over however many the cut contained, with the ranking score and every
other level discarded. A reader then could not tell an outlier from a whole cut that is
odd, and could not see how many levels were interrogated to produce the headline. The
detail now carries every screened level, ranked by the same score that picked the
three, and ``tests_run`` reports that full count rather than three — a cut screened
across forty levels throws up a 1.25× by chance alone, and reporting "3 tests" about it
is a false statement about multiplicity.

There is a second honesty problem. With no factor selected, ``by_factor`` pools every
dimension — Gender, State, Channel and the rest — into one block per measure, so "the
rest of the book" here is not a comparable population, it is the other strata whatever
they happen to be. That is said on the finding rather than left for the reader to
discover.
"""

from __future__ import annotations

from typing import Any, Dict, List

from pipeline.insights.stats import _pockets
from pipeline.insights.stats._calibration import published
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
    tight_p,
    alpha_for,
    interval_agrees_with_test,
    material_level,
    one_sample_test,
    two_rate_test,
)

DETECTOR_ID = "factor_outlier"
LABEL = "Factor levels against the book"
CONFIG_DEPS = ("confidence_level", "min_cohort_size", "full_credibility_threshold")
WHAT_IT_TESTS = (
    "Whether each factor level's A/E differs from 1.00, and whether it differs from the "
    "rest of its own line — so a level can be off its pricing, unusual within this book, "
    "both, or neither."
)
INFERENCE = (
    "Dispersion-corrected one-sample Poisson deviance tests of each level against 1.00 "
    "plus two-rate Poisson tests of each level against the measure's own overall A/E, "
    "with results ranked by deviation weighted by credibility."
)

MAX_PER_MEASURE = 3

_COLUMNS = [
    {"key": "level", "label": "Level"},
    {"key": "ae", "label": "A/E", "unit": "ratio", "decimals": 3},
    {"key": "lower_ci", "label": "Lower", "unit": "ratio", "decimals": 3},
    {"key": "upper_ci", "label": "Upper", "unit": "ratio", "decimals": 3},
    {"key": "claims", "label": "Actual", "unit": "claims", "decimals": 0},
    {"key": "expected_claims", "label": "Expected", "unit": "claims", "decimals": 0},
    {"key": "person_years", "label": "Exposure", "unit": "policy-years", "decimals": 0},
    {"key": "credibility_z", "label": "Credibility", "unit": "ratio", "decimals": 3},
    {"key": "deviation_from_book", "label": "Off book A/E", "unit": "ratio", "decimals": 3},
    {"key": "rank", "label": "Rank", "unit": "count", "decimals": 0},
    {"key": "reported", "label": "Reported", "unit": "count", "decimals": 0},
]


def _round(value, digits: int):
    """Round for display, keeping absent and NaN as None rather than as a fake zero."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return round(number, digits)


def _tight(value):
    """
    A p-value that survives being overwhelming.

    Six decimal places would print a 1-in-10³⁷ rejection as 0.0, which reads as missing rather
    than as the strongest evidence on the card — and a 0.0 in the ledger is a figure a model can
    quote back as "p = 0", which is not a claim any test supports. Below 1e-6 the exponent is the
    figure. Same convention as the goodness-of-fit read-out, one definition in ``_stats``.
    """
    from pipeline.insights.stats._stats import tight_p

    return tight_p(value)


def _level_label(dimension: str, level: str) -> str:
    return f"{dimension} = {level}" if dimension and dimension != "None" else level


def _exposure_unit(ctx: StatContext, measure: str) -> str:
    """Which years the exposure counts — the recovery line is claim-years, not policy-years."""
    from pipeline.helpers._measure import RECOVERY

    return "disabled claim-years" if measure == RECOVERY else "policy-years"


def _scored_levels(block) -> List[dict]:
    """
    Every usable level of one measure, before any test has been run on it.

    This is the full screened population, not just the reported three: the same rows
    drive the ranking, the detail table and the ``tests_run`` count, so all three agree
    by construction. Rows with no expected claims are dropped — there is no A/E and no
    deviance to test against, and inventing one would pad the multiplicity count with
    non-tests.
    """
    scored: List[dict] = []
    for _, row in block.iterrows():
        claims = float(row.get("ClaimCount") or 0.0)
        expected = float(row.get("ExpectedClaims") or 0.0)
        if expected <= 0:
            continue
        scored.append({
            "dimension": str(row.get("Dimension") or ""),
            "level": str(row.get("Level")),
            "claims": claims,
            "expected": expected,
            "person_years": float(row.get("PersonYears") or 0.0),
            "credibility_z": float(row.get("CredibilityZ") or 0.0),
            "lower_ci": row.get("LowerCI"),
            "upper_ci": row.get("UpperCI"),
            "ae": claims / expected,
        })
    return scored


def _attach_tests(levels: List[dict], book_claims: float, book_expected: float,
                  book_ae: float, alpha: float, phi: float = 1.0) -> None:
    """Run both hypotheses per level and compute the ranking score, in place."""
    for item in levels:
        # A cell has too few claims of its own to measure its own noise, so it inherits the
        # line's dispersion as its floor: the year effects that make the line scatter are
        # book-wide, and a cell is not entitled to assume they miss it.
        chi2, p_value = one_sample_test(item["claims"], item["expected"], phi)
        rest_claims = max(0.0, book_claims - item["claims"])
        rest_expected = max(0.0, book_expected - item["expected"])
        versus_book = two_rate_test(item["claims"], item["expected"], rest_claims,
                                    rest_expected, phi)
        wide = dispersion_widened_interval(item["ae"], item["lower_ci"], item["upper_ci"], phi)
        item["lower_ci_q"], item["upper_ci_q"] = wide
        item["phi"] = float(phi)

        item["deviance"] = chi2
        item["p_vs_parity"] = p_value
        item["versus_book"] = versus_book
        item["deviation"] = item["ae"] - book_ae
        # Ranking weight, not a test statistic: how far off the book, discounted when the
        # level is thin enough that its own A/E could be noise either way.
        item["score"] = abs(item["deviation"]) * max(item["credibility_z"], 0.05)
        # The interval is the frame's own, not recomputed here: same null (A/E = 1) and
        # same level as the deviance test, so the two must tell the same story.
        item["agrees"] = interval_agrees_with_test(
            item["lower_ci_q"], item["upper_ci_q"], p_value, alpha
        )


def _detail_row(item: dict) -> Dict[str, Any]:
    """One screened level as JSON-safe rows — see ``_round``: never NaN, never a fake 0."""
    return {
        "level": _level_label(item["dimension"], item["level"]),
        "ae": _round(item["ae"], 4),
        "lower_ci": _round(item.get("lower_ci_q", item["lower_ci"]), 4),
        "upper_ci": _round(item.get("upper_ci_q", item["upper_ci"]), 4),
        "claims": _round(item["claims"], 1),
        "expected_claims": _round(item["expected"], 1),
        "person_years": _round(item["person_years"], 1),
        "credibility_z": _round(item["credibility_z"], 4),
        "deviation_from_book": _round(item["deviation"], 4),
        "rank": int(item["rank"]),
        "reported": 1 if item["reported"] else 0,
    }


def _detail(rows: List[dict], columns: List[dict], book_ae: float, measure: str,
            note: str) -> EvidenceDetail:
    """
    Every screened level of this cut, worst first, with the reported ones marked.

    The picture is deliberately the whole screening and not just the survivors: three
    bars out of forty look alarming in a way forty bars mostly hugging the book line do
    not, and that difference is the whole question the finding is asking.
    """
    return EvidenceDetail(
        source="ae_by_factor",
        columns=columns,
        rows=rows[:MAX_EVIDENCE_ROWS],
        rows_total=len(rows),
        plot={
            "kind": "bars",
            "x": "level",
            "y": {"key": "ae", "label": f"{measure} A/E by level, furthest from book first"},
            "reference_y": _round(book_ae, 4) if book_ae else 1.0,
            "reference_label": "book A/E",
            "y_unit": "A/E",
            "x_label": "level (within its dimension)",
        },
        note=note,
    )


def _columns(exposure_unit: str) -> List[dict]:
    """The shared column spec with this line's exposure unit substituted."""
    columns = [dict(column) for column in _COLUMNS]
    for column in columns:
        if column["key"] == "person_years":
            column["unit"] = exposure_unit
    return columns


def _note(pooled: bool, tested: int) -> str:
    """What the picture can and cannot be used for, stated on the picture."""
    return (
        f"All {tested} levels screened for this line, furthest from the book A/E first; "
        f"the first {MAX_PER_MEASURE} are reported as findings. Credibility below about "
        "0.10 marks a thin level whose A/E could sit anywhere. "
        + (
            "No factor was selected, so these rows pool several different dimensions "
            "(gender, state, channel …) into one ranking: 'the rest of the book' is not "
            "one comparable population here, and a level flagged against it may simply "
            "be different in kind rather than off its pricing."
            if pooled else
            "Every row is a level of the selected factor, so 'the rest of the book' is "
            "this cut without that level."
        )
    )


def detect(ctx: StatContext) -> List[StatFinding]:
    frame = ctx.by_factor()
    if frame.empty or "Level" not in frame.columns:
        return []

    summary = ctx.summary()
    totals = {
        str(row.get("Benefit")): (float(row.get("ClaimCount") or 0.0), float(row.get("ExpectedClaims") or 0.0))
        for _, row in summary.iterrows()
    } if not summary.empty else {}

    alpha = alpha_for(ctx.confidence)
    strong = material_level(alpha)
    # With no factor selected, by_factor pools every dimension into one block per
    # measure. "The rest of the book" is then the other, incomparable strata.
    pooled = not ctx.is_split
    usable = frame[frame.get("MeetsMinCohort", True) != False]  # noqa: E712
    if usable.empty:
        usable = frame

    findings: List[StatFinding] = []
    for measure, block in usable.groupby("Benefit", sort=False):
        measure = str(measure)
        book_claims, book_expected = totals.get(measure, (0.0, 0.0))
        book_ae = (book_claims / book_expected) if book_expected > 0 else 1.0

        levels = _scored_levels(block)
        if not levels:
            continue
        _attach_tests(levels, book_claims, book_expected, book_ae, alpha,
                      ctx.phi_for(str(measure)))

        # Worst first by the ranking score; the dimension and level break ties so a
        # rerun on the same store lands on the same three findings in the same order.
        levels.sort(key=lambda item: (-item["score"], item["dimension"], item["level"]))
        for position, item in enumerate(levels, start=1):
            item["rank"] = position
            item["reported"] = position <= MAX_PER_MEASURE

        exposure_unit = _exposure_unit(ctx, measure)
        rows = [_detail_row(item) for item in levels]
        detail = _detail(
            rows=rows,
            columns=_columns(exposure_unit),
            book_ae=book_ae,
            measure=measure,
            note=_note(pooled, len(levels)),
        )

        for item in levels[:MAX_PER_MEASURE]:
            # The claim's basis moves from parity to "differently from its own line" here, and
            # only for the reported levels: screening the whole population is how an extreme
            # gets found, but grading 28 levels against simulated nulls to publish three would
            # be paying for rows nobody reads. The unscreened majority stay as evidence.
            pocket = _pockets.condition(ctx, measure, item["dimension"], item["level"])
            item["pocket"] = pocket
            item["pocket_calibration"] = _pockets.grade(
                ctx, measure, item["dimension"], item["level"],
                ctx.phi_for(measure), alpha, pocket=pocket)

        for item in levels[:MAX_PER_MEASURE]:
            findings.append(_finding(
                measure=measure, item=item, levels=levels, book_ae=book_ae,
                book_claims=book_claims, book_expected=book_expected, alpha=alpha,
                strong=strong, pooled=pooled, detail=detail, exposure_unit=exposure_unit,
            ))

    return findings


def _finding(ctx=None, measure: str = "", item: dict = None, levels: List[dict] = None,
             book_ae: float = 0.0, book_claims: float = 0.0, book_expected: float = 0.0,
             alpha: float = 0.05, strong: float = 0.005, pooled: bool = False,
             detail: EvidenceDetail = None, exposure_unit: str = "policy-years") -> StatFinding:
    versus_book = item["versus_book"]
    p_value = item["p_vs_parity"]
    deviation = item["deviation"]
    agrees = item["agrees"]
    where = _level_label(item["dimension"], item["level"])

    pocket = item.get("pocket")
    cal = item.get("pocket_calibration")
    p_line = cal.p_value() if cal is not None else None
    decisive = p_value < alpha
    strong_parity = p_value < strong
    book_ok = versus_book.adequate and versus_book.p_value < alpha
    book_strong = versus_book.adequate and versus_book.p_value < strong

    if p_line is None:
        # No conditioned test — the level's exposure sits mostly outside the years the line can
        # describe, or its rows are missing. Fall back to the old pair of hypotheses and say
        # plainly that the claim is graded on the weaker footing.
        graded_by = "analytic χ² against parity — no line-conditioned test was possible"
        # MATERIAL needs both hypotheses to reject hard, not just the convenient one: a
        # level off its own pricing is a pricing question, a level off the rest of the book
        # is a mix question, and an experience review wants both before it calls one material.
        severity = (MATERIAL if strong_parity and book_strong
                    else WATCH if decisive or book_ok else INFO)
    else:
        graded_by = "null-calibrated, conditioned on its own line"
        # The claim is now one thing, not two: this level ran away from the line it sits inside.
        # Parity and book comparisons stay published as context, because a level can ride a
        # line-level move and look enormous against parity while being ordinary within the line.
        severity = (MATERIAL if p_line <= strong
                    else WATCH if p_line < alpha else INFO)
    # A flagged level whose interval and parity test contradict each other is a possible
    # miscalculation rather than a finding, and must not be sold as either.
    if agrees is False and severity == MATERIAL:
        severity = WATCH

    if pocket is not None and cal is not None:
        excess_line = pocket.claims - pocket.expected_total
        headline = (
            f"{measure} at {where} ran {pocket.claims:,.0f} claims against "
            f"{pocket.expected_total:,.0f} expected had it moved exactly with its own line — "
            f"{pocket.ae_vs_line():.3f}× , {excess_line:+,.0f} claims, p={_tight(p_line)}."
            f" Against its own pricing it reads {item['ae']:.3f}× (p={_tight(p_value)}), which is"
            f" the line's movement as much as this level's. This line's own year noise reaches"
            f" {cal.watch_floor:.1f} five times in a hundred and {cal.material_floor:.1f} once in"
            f" a thousand; the pocket's deviance is {cal.observed:.1f}"
            + (f", over {len(pocket.years)} years covering {pocket.coverage:.0%} of its exposure"
               if pocket.coverage < 0.999 else "")
            + (f". It ranked {item['rank']} of {len(levels)} levels screened on this line."
               if len(levels) > MAX_PER_MEASURE else ".")
        )
    else:
        headline = (
            f"{measure} at {where} is running {item['ae']:.3f}× expected on "
            f"{item['claims']:,.0f} claims ({item['person_years']:,.0f} {exposure_unit}), "
            f"against a book A/E of {book_ae:.3f} — {deviation:+.3f} off, p={p_value:.4f}"
            + (f", and {versus_book.p_value:.4f} against the rest of the book."
               if versus_book.adequate else ".")
            + (
                f" It ranked {item['rank']} of {len(levels)} levels screened on this line."
                if len(levels) > MAX_PER_MEASURE else ""
            )
        )

    statistics: Dict[str, Any] = {
        "dimension": item["dimension"],
        "level": item["level"],
        "ae": round(item["ae"], 4),
        "book_ae": round(book_ae, 4),
        "deviation_from_book": round(deviation, 4),
        "claims": round(item["claims"], 1),
        "expected_claims": round(item["expected"], 1),
        "person_years": round(item["person_years"], 1),
        "credibility_z": round(item["credibility_z"], 4),
        "dispersion_phi": round(item.get("phi", 1.0), 3),
        "lower_ci": _round(item.get("lower_ci_q", item["lower_ci"]), 4),
        "upper_ci": _round(item.get("upper_ci_q", item["upper_ci"]), 4),
        "deviance_vs_parity": round(item["deviance"], 2),
        "p_vs_parity": _tight(p_value),
        "ratio_vs_rest_of_book": (round(versus_book.ratio, 4) if versus_book.adequate else None),
        "p_vs_rest_of_book": (_tight(versus_book.p_value) if versus_book.adequate else None),
        "versus_book_chi_squared": (round(versus_book.chi_squared, 2) if versus_book.adequate else None),
        "book_claims": round(book_claims, 1),
        "book_expected": round(book_expected, 1),
        "levels_screened": len(levels),
        "rank_of_this_level": int(item["rank"]),
        "score": round(item["score"], 4),
        "pooled_dimensions": pooled,
        "interval_and_test_agree": agrees,
        "alpha": round(alpha, 6),
    }
    if pocket is not None and cal is not None:
        statistics.update({
            "expected_vs_line": round(pocket.expected_total, 1),
            "ae_vs_line": round(pocket.ae_vs_line(), 4) if pocket.ae_vs_line() else None,
            "excess_vs_line": round(pocket.claims - pocket.expected_total, 1),
            "claims_tested": round(pocket.claims, 1),
            "coverage_vs_line": round(pocket.coverage, 4),
            "years_tested": len(pocket.years),
            "deviance_vs_line": round(cal.observed, 2),
            "p_null_calibrated": p_line,
            "graded_by": graded_by,
            **published(cal),
        })
    elif p_line is None:
        statistics["graded_by"] = graded_by

    return StatFinding(
        id=f"{DETECTOR_ID}|{measure}|{item['dimension']}|{item['level']}",
        detector=DETECTOR_ID,
        subject=f"{measure} · {where}",
        measure=measure,
        severity=severity,
        headline=headline,
        statistics=statistics,
        method=(
            f"Graded on whether the level moved differently from its own line: its "
            f"expectation is re-priced year by year by what the line actually ran at in each "
            f"of them (Σ_y E_level,y × A/E_line,y), the deviance of actual against that is "
            f"divided by the line's dispersion, and the result is judged against "
            f"{cal.draws if cal is not None else 0:,} simulated versions of the same "
            f"expectation carrying this line's own measured year-to-year noise — not against "
            f"the χ² table. Parity and rest-of-book tests are published beside it as context: "
            f"on a line with a shock in it, a level whose exposure leans into those years "
            f"arrives above parity for a reason that is not this level's. Per-level Poisson "
            f"deviance against A/E = 1, plus a two-rate test against the "
            f"same measure excluding that level, both divided by the line's measured "
            f"dispersion φ={item.get('phi', 1.0):.2f} — a cell's own years are too thin to "
            f"measure noise, so it inherits the line's. Levels ranked by "
            f"|A/E − book A/E| × credibility, top {MAX_PER_MEASURE} per measure reported. "
            f"{len(levels)} levels were screened to reach this one and all "
            f"{len(levels)} are counted as tests and carried as evidence, because "
            f"screening {len(levels)} levels is how an extreme gets found. The interval "
            f"shown is the frame's own per-level Byar interval: same null and same level "
            f"as the deviance test, widened to the line's dispersion, so a disagreement "
            f"between them is a defect, not a result."
        ),
        evidence=[f"ae_by_factor:{measure}"],
        kind=KIND_TEST,
        detail=detail,
        size=FindingSize(
            # The claim's own size: how many claims this level ran clear of its line, not how
            # many it ran clear of parity — the latter double-counts the line's own movement,
            # which another card already claims.
            excess_claims=round((pocket.claims - pocket.expected_total)
                                if (pocket is not None and pocket.expected_total > 0)
                                else item["claims"] - item["expected"], 1),
            share_of_expected=round(abs(item["claims"] - item["expected"]) / item["expected"], 4)
                if item["expected"] > 0 else None,
            exposure=round(item["person_years"], 1) if item["person_years"] else None,
            exposure_unit=exposure_unit,
        ),
        tests_run=len(levels),
        cross_check=agrees,
    )
