"""
d50_hypothesis.py — Read back the goodness-of-fit test the pipeline already ran.

``transform_00_ae`` already computes a chi-squared goodness-of-fit across the ~6,200
priced policy-year cells, which is a far more powerful statement than a comparison of
totals: it asks whether the *shape* of the experience matches the assumption, not just
its level. That power is the trap. With thousands of degrees of freedom a negligible
systematic departure always rejects, so a MATERIAL here is a statement about the test's
power, not about the materiality of the departure — and until now nothing said so. The
reading used to be inverted outright as well: a goodness-of-fit p-value of 0.98 printed
as "shape rejected at the stated level", because α was miscalculated upstream. Every α
here comes from ``alpha_for`` now, and the finding carries effect sizes so a rejection
can be weighed: the observed Cohen's w, and the smallest departure this test could have
detected at all, spelled out in plain words in the headline.

A bare "χ²=8,182 on 6,215 d.f." is unreadable and checkable by nobody; the only useful
statement is *which cells* drive it. Those cells are priced in ``ae_spine``, so the
finding carries a Pareto of per-cell ``(O−E)²/E`` contributions from that frame, sorted
with their cumulative share — which is where a shape finding is either real or not. The
statistic itself is still read back, never recomputed: the test the transform ran stays
as the transform ran it, and the recomputed contributions serve as a cross-check that
the rows shown do explain the number quoted.
"""

from __future__ import annotations

import math
from typing import List, Optional

from scipy import stats

from pipeline.insights.stats import _cellshape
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
from pipeline.insights.stats._stats import alpha_for, material_level, tight_p

DETECTOR_ID = "hypothesis"
LABEL = "Goodness of fit against the assumption"
CONFIG_DEPS = ("confidence_level",)
WHAT_IT_TESTS = (
    "Whether the *shape* of the experience — how claims spread across age, gender, "
    "occupation class and year — matches the shape the assumption priced, which is a "
    "different question from whether the overall level matched."
)
INFERENCE = (
    "The χ² goodness-of-fit the pricing transform already ran across the ~6,200 priced "
    "policy-year cells, read back with Cohen's w, the smallest departure the test could "
    "detect, and a Pareto of the per-cell (O−E)²/E contributions driving the statistic."
)

_COLUMNS = [
    {"key": "cell", "label": "Cell (Age · Gender · Occ · Year)"},
    {"key": "actual", "label": "Actual", "unit": "claims", "decimals": 1},
    {"key": "expected", "label": "Expected", "unit": "claims", "decimals": 4},
    {"key": "contribution", "label": "χ² contribution", "unit": "points", "decimals": 3},
    {"key": "share_of_chi2", "label": "Share of χ²", "unit": "share", "decimals": 4},
    {"key": "cumulative", "label": "Cumulative share", "unit": "share", "decimals": 4},
]


def _value(row, key: str, default: float) -> float:
    """
    A stored figure, with the default applied only when the figure is genuinely absent.

    ``row.get(key) or default`` is the tempting version and it is wrong here: a p-value of
    0.0 is falsy, so the temptation turns the strongest rejection available into a polite
    "consistent with the assumption". That is the one mistake a goodness-of-fit read-out
    is not allowed to make.
    """
    value = row.get(key)
    if value is None:
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    return number


def _round(value, digits: int):
    """Round for display, keeping absent and NaN as None rather than as a fake zero."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return round(number, digits)


def _finite(value) -> Optional[float]:
    """A usable number, or None for absent / NaN / infinite — the mask the test itself used."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _cell_label(row) -> str:
    """A priced cell readable in one string: ``Age 34 · F · Occ 5 · 2019``."""
    def tidy(value) -> str:
        number = _finite(value)
        if number is None or not number.is_integer():
            return str(value)
        return str(int(number))
    return (
        f"Age {tidy(row.get('Age'))} · {row.get('Gender')} · "
        f"Occ {tidy(row.get('OccupationClass'))} · {tidy(row.get('Year'))}"
    )


def _cell_detail(cells: List[dict], note: str) -> EvidenceDetail:
    """
    The Pareto behind the statistic: which cells drive χ², largest first.

    A χ² over thousands of cells is a single number summarising thousands of signed
    departures that can cancel; the contribution table cannot cancel and is the picture
    an underwriter would actually rebuild. Rows are sorted by contribution with the cell
    label as tie-break so the cut at ``MAX_EVIDENCE_ROWS`` is deterministic across runs.
    """
    total = sum(item["contribution"] for item in cells)
    ordered = sorted(cells, key=lambda item: (-item["contribution"], item["cell"]))
    rows: List[dict] = []
    cumulative = 0.0
    for item in ordered:
        cumulative += item["contribution"]
        rows.append({
            "cell": item["cell"],
            "actual": _round(item["actual"], 1),
            "expected": _round(item["expected"], 4),
            "contribution": _round(item["contribution"], 3),
            "share_of_chi2": _round(item["contribution"] / total, 4) if total > 0 else None,
            "cumulative": _round(cumulative / total, 4) if total > 0 else None,
        })
    return EvidenceDetail(
        source="ae_spine",
        columns=_COLUMNS,
        rows=rows[:MAX_EVIDENCE_ROWS],
        rows_total=len(rows),
        plot={
            "kind": "pareto",
            "x": "cell",
            "y": {"key": "contribution", "label": "Cells by χ² contribution"},
            "cumulative": "cumulative",
            "y_unit": "χ² points",
            "x_label": "cell (Age · Gender · Occ · Year)",
        },
        note=note,
    )


def _exposure_unit(ctx: StatContext, measure: str) -> str:
    """Which years the exposure counts — the recovery line is claim-years, not policy-years."""
    from pipeline.helpers._measure import RECOVERY

    return "disabled claim-years" if measure == RECOVERY else "policy-years"


def detect(ctx: StatContext) -> List[StatFinding]:
    frame = ctx.frame("chi_squared_test")
    if frame.empty or "PValue" not in frame.columns:
        return []

    alpha = alpha_for(ctx.confidence)
    strong = material_level(alpha)
    findings: List[StatFinding] = []

    for _, row in frame.iterrows():
        measure = str(row.get("Benefit"))
        if not ctx.covers(measure):
            continue
        chi2 = _value(row, "ChiSquared", 0.0)
        p_value = _value(row, "PValue", float("nan"))
        if p_value != p_value:  # no test for this line: nothing to read back
            continue
        dof = _value(row, "DegreesOfFreedom", 0.0)
        used = int(_value(row, "CellsUsed", 0.0))
        excluded = int(_value(row, "CellsExcluded", 0.0))
        share_excluded = (excluded / (used + excluded)) if (used + excluded) else 0.0

        table = _cellshape.cells_for(ctx, measure)
        if table is None:
            # No cells means no conditional statistic and no null. The read-back statistic is
            # still true of what it is, but it is a pooled χ² over years, and the reading that
            # follows from it is no longer this detector's to make — so it is reported, not
            # claimed, and says why.
            findings.append(_without_cells(ctx, measure, row, chi2, p_value, dof, used,
                                           excluded, share_excluded, alpha))
            continue

        floors = _cellshape.calibrate(table, alpha=alpha)
        # Same registry as every other calibrated test, so the appendix that lists what a
        # verdict was held to cannot leave this one out.
        if isinstance(getattr(ctx, "calibration", None), dict):
            ctx.calibration[f"{measure}|cell_shape"] = floors
        calibrated_p = floors.p_value()
        if calibrated_p is None:
            graded_p_value, graded_by = p_value, "analytic χ², no null"
        else:
            graded_p_value, graded_by = calibrated_p, "null-calibrated"
        if calibrated_p is None:
            severity = (MATERIAL if p_value < strong
                        else WATCH if p_value < alpha else INFO)
        elif calibrated_p <= strong:
            severity = MATERIAL
        elif calibrated_p < alpha:
            severity = WATCH
        else:
            severity = INFO

        points = _cellshape.contributions(table)
        total_points = float(points.sum())
        raw_points = ((table.claims - table.expected) ** 2 / table.expected)
        ordered = sorted(
            zip(table.labels, table.claims, table.expected, points),
            key=lambda item: (-item[3], item[0]),
        )
        top3_share = round(sum(item[3] for item in ordered[:3]) / total_points, 4) \
            if total_points > 0 else None

        rows: List[dict] = []
        cumulative = 0.0
        for label, actual, expected, point in ordered:
            cumulative += point
            rows.append({
                "cell": label,
                "actual": _round(actual, 1),
                "expected": _round(expected, 4),
                "contribution": _round(point, 3),
                "share_of_chi2": _round(point / total_points, 4) if total_points > 0 else None,
                "cumulative": _round(cumulative / total_points, 4) if total_points > 0 else None,
            })

        w_within = round(math.sqrt(max(floors.observed, 0.0) / table.total_claims), 4) \
            if table.total_claims > 0 else None
        w_null = round(math.sqrt(floors.watch_floor / table.total_claims), 4) \
            if table.total_claims > 0 else None
        excess = table.total_claims - table.total_expected
        cross_check = bool(abs(float(raw_points.sum()) - chi2) <= max(1.0, 0.01 * abs(chi2)))

        note = (
            f"{table.cells:,} priced cells (Age × Gender × Occupation × Year), each bar the "
            f"cell's contribution inside its own year after that year's total was taken out. "
            f"{table.thin_share:.0%} of these cells hold under {1.0:g} expected claim, which is "
            f"why the pooled χ² is what it is: an empty cell with an expected 0.8 contributes "
            f"0.8 points whether or not anything is happening. The null quoted above is drawn "
            f"from this same expectation vector, so it pays that cost too."
        )
        detail = EvidenceDetail(
            source="ae_spine",
            columns=_COLUMNS,
            rows=rows[:MAX_EVIDENCE_ROWS],
            rows_total=len(rows),
            plot={"kind": "pareto", "x": "cell",
                  "y": {"key": "contribution", "label": "Cells by within-year χ² contribution"},
                  "cumulative": "cumulative", "y_unit": "χ² points",
                  "x_label": "cell (Age · Gender · Occ · Year)"},
            note=note,
        )

        if severity == MATERIAL:
            reading = "the shape inside each year is off in a way the assumption does not explain"
        elif severity == WATCH:
            reading = "the within-year shape is off more than this line's own null reaches"
        else:
            reading = ("the within-year shape is inside what this book's own expectation "
                       "produces with nothing planted")

        findings.append(StatFinding(
            id=f"{DETECTOR_ID}|{measure}",
            detector=DETECTOR_ID,
            subject=f"{measure} goodness of fit",
            measure=measure,
            severity=severity,
            # "inside what this book's own expectation explains" is the assumption fitting.
            found=severity != INFO,
            headline=(
                f"{measure}: within-year shape χ²={floors.observed:,.0f} on "
                f"{table.degrees_of_freedom:,} d.f. — {reading}. "
                f"{_cellshape.describe_null(floors, table)}. "
                f"Pooled across years the same cells give χ²={chi2:,.0f} on {dof:,.0f} d.f. "
                f"(p={p_value:.3g}), which is the figure that rejects everything: it counts "
                f"whole-year movement and {table.thin_share:.0%} of near-empty cells."
            ),
            statistics={
                "chi2_within_year": round(floors.observed, 2),
                "df_within_year": int(table.degrees_of_freedom),
                "p_null_calibrated": calibrated_p,
                "graded_by": graded_by,
                "cells_thin_share": round(table.thin_share, 4),
                "cohens_w_within": w_within,
                "cohens_w_null": w_null,
                **published(floors),
                "chi_squared": round(chi2, 2),
                "degrees_of_freedom": int(dof),
                "p_value": tight_p(p_value),
                "cells_used": used,
                "cells_excluded": excluded,
                "share_excluded": round(share_excluded, 4),
                "numerator_basis": str(row.get("NumeratorBasis") or ""),
                "rejected": bool(severity in (MATERIAL, WATCH)),
                "total_claims_in_test": round(table.total_claims, 1),
                "top3_share_of_chi2": top3_share,
            },
            method=(
                f"Goodness of fit on the priced cells (Age × Gender × Occupation × Year), "
                f"tested inside each year: within year y every cell's expectation is rescaled "
                f"to that year's own observed total, so whole-year movement is not evidence "
                f"here — it is what the level and shape detectors claim — and what is left is "
                f"whether the spread across factors matches the spread the assumption priced. "
                f"The statistic is judged against {floors.draws:,} simulated versions of this "
                f"book's own expectation drawn as Poisson counts and put through the same "
                f"conditional statistic, not against the χ² table: with "
                f"{table.thin_share:.0%} of cells holding under one expected claim the table "
                f"means nothing here, and the simulation prices the thin cells instead. "
                f"{floors.describe()}. Cohen's w is quoted as √(χ² ÷ claims) and its null "
                f"alongside it, because w near 1 is what a clean line looks like at this "
                f"thinness. Evidence rows are the cells' own conditional contributions, largest "
                f"first, and sum to the χ² quoted above."
            ),
            evidence=["chi_squared_test", "ae_spine"],
            kind=KIND_TEST,
            detail=detail,
            size=FindingSize(
                excess_claims=round(excess, 1),
                share_of_expected=round(abs(excess) / table.total_expected, 4)
                    if table.total_expected > 0 else None,
                exposure=round(table.person_years, 1) if table.person_years else None,
                exposure_unit=_exposure_unit(ctx, measure),
            ),
            tests_run=1,
            cross_check=cross_check,
        ))

    return findings


def _without_cells(ctx, measure, row, chi2, p_value, dof, used, excluded, share_excluded,
                   alpha) -> StatFinding:
    """
    The pooled read-back, reported but not claimed, when the line's cells are unavailable.

    A pooled χ² over years is not this detector's verdict any more, and claiming it would be
    worse than useless: it is the number step 6 established rejects on a line with nothing
    planted. So the figure is published for continuity, with the reason it is not being
    graded — and the absence is visible instead of silent.
    """
    return StatFinding(
        id=f"{DETECTOR_ID}|{measure}",
        detector=DETECTOR_ID,
        subject=f"{measure} goodness of fit",
        measure=measure,
        severity=INFO,
        headline=(
            f"{measure}: the pooled goodness-of-fit χ²={chi2:,.0f} on {dof:,.0f} d.f. "
            f"(p={p_value:.3g}) is reported but not graded — this line's priced cells could "
            f"not be read from ae_spine, so the test could not be conditioned on year or "
            f"judged against its own null, and a pooled cell χ² rejects on a clean line by "
            f"construction."
        ),
        statistics={
            "chi_squared": round(chi2, 2),
            "degrees_of_freedom": int(dof),
            "p_value": tight_p(p_value),
            "cells_used": used,
            "cells_excluded": excluded,
            "share_excluded": round(share_excluded, 4),
            "numerator_basis": str(row.get("NumeratorBasis") or ""),
            "graded_by": "not graded — no cells to condition on",
            "rejected": False,
        },
        method=(
            "The transform's pooled χ², read back unchanged and left as context: without this "
            "line's cells there is no within-year statistic and no simulated null, and the "
            "pooled figure is known to reject on lines with nothing planted."
        ),
        evidence=["chi_squared_test"],
        kind=KIND_TEST,
        detail=EvidenceDetail(
            source="ae_spine",
            note="No ae_spine cells were available for this line, so the pooled statistic "
                 "could not be conditioned on year or judged against a null.",
        ),
        tests_run=1,
    )
