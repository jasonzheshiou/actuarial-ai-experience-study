"""
d70_concentration.py — Where is the money actually sitting?

Level A/E tells you the book is off; it does not tell you where to point remediation.
This expresses the excess (actual minus expected claims, floored at zero so
favourable cells do not cancel adverse ones) as a concentration across the levels of
the current cut, and names the levels carrying it. An investigation that starts with
the largest absolute excess rather than the most extreme ratio is usually shorter.

This is a measurement, not a hypothesis test. There is no p-value behind a Gini, and the
60% / 40% bands are descriptions of size, not evidence thresholds — which matters because
the screen shows all findings in one severity column and a reader reasonably assumes a
severity always means something was tested. The kind is set to ``descriptive`` to say
otherwise, and the cumulative curve behind the Gini is now shown, because a Gini alone is
not a number anyone can eyeball while the Pareto it came from is.
"""

from __future__ import annotations

from typing import List

from pipeline.insights.stats._schema import (
    INFO,
    KIND_DESCRIPTIVE,
    MATERIAL,
    WATCH,
    EvidenceDetail,
    FindingSize,
    MAX_EVIDENCE_ROWS,
    StatContext,
    StatFinding,
)
from pipeline.insights.stats._stats import gini, top_share

DETECTOR_ID = "concentration"
LABEL = "Concentration of excess claims"
CONFIG_DEPS = ("min_cohort_size",)
WHAT_IT_TESTS = (
    "Whether the excess claims sit in a handful of factor levels or are spread across the "
    "whole cut — which decides whether to investigate a segment or the pricing basis."
)
INFERENCE = (
    "Gini coefficient and top-level share of the non-negative excess (actual minus "
    "expected claims, floored at zero), shown with the cumulative Pareto curve — a "
    "measurement of size, deliberately with no p-value."
)

TOP_N = 3

#: Size bands, not significance thresholds. A top-N share of 60% means three levels carry
#: most of the excess; nothing about that has a probability attached to it.
CONCENTRATED_SHARE = 0.6
MODERATE_SHARE = 0.4
MIN_LEVELS_TO_JUDGE = 4


def _round(value, digits: int):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else round(number, digits)


def detect(ctx: StatContext) -> List[StatFinding]:
    frame = ctx.by_factor()
    if frame.empty or "ClaimCount" not in frame.columns:
        return []

    usable = frame[frame.get("MeetsMinCohort", True) != False]  # noqa: E712
    if usable.empty:
        usable = frame

    findings: List[StatFinding] = []
    for measure, block in usable.groupby("Benefit", sort=True):
        block = block.copy()
        block["Deviation"] = block["ClaimCount"].fillna(0) - block["ExpectedClaims"].fillna(0)
        block["Excess"] = block["Deviation"].clip(lower=0)
        excess = [float(v) for v in block["Excess"].tolist()]
        total_excess = sum(excess)
        if total_excess <= 0:
            continue

        share_top = top_share(excess, TOP_N)
        spread = gini(excess)
        ordered = block.sort_values(
            ["Excess", "Level"], ascending=[False, True], na_position="last"
        )
        leaders = ordered.head(TOP_N)

        named = "; ".join(
            f"{row.get('Dimension')}={row.get('Level')} (+{float(row['Excess']):,.0f})"
            for _, row in leaders.iterrows()
        )
        favourable_total = float(block["Deviation"].clip(upper=0).sum())

        if share_top >= CONCENTRATED_SHARE and len(block) >= MIN_LEVELS_TO_JUDGE:
            severity = MATERIAL
            reading = "the excess is concentrated in a few levels, so a targeted look is warranted"
        elif share_top >= MODERATE_SHARE:
            severity = WATCH
            reading = "moderately concentrated"
        else:
            severity = INFO
            reading = "broadly spread across levels, which points at the basis not the mix"

        rows: List[dict] = []
        running = 0.0
        for _, row in ordered.iterrows():
            value = float(row["Excess"])
            running += value
            rows.append({
                "level": f"{row.get('Dimension')}={row.get('Level')}",
                "excess_claims": _round(value, 1),
                "deviation_claims": _round(row["Deviation"], 1),
                "cumulative_share": _round(running / total_excess, 4),
                "claims": _round(row.get("ClaimCount"), 1),
                "expected_claims": _round(row.get("ExpectedClaims"), 1),
                "person_years": _round(row.get("PersonYears"), 1),
                "credibility_z": _round(row.get("CredibilityZ"), 3),
            })

        findings.append(StatFinding(
            id=f"{DETECTOR_ID}|{measure}",
            detector=DETECTOR_ID,
            subject=f"{measure} excess concentration",
            measure=str(measure),
            severity=severity,
            headline=(
                f"{measure}: {total_excess:,.0f} excess claims over assumption are spread across "
                f"{len(block)} levels with Gini {spread:.2f}; the top {TOP_N} hold "
                f"{share_top:.0%} — {named} — and {reading}."
            ),
            statistics={
                "total_excess_claims": round(total_excess, 1),
                "levels": int(len(block)),
                "gini_of_excess": round(spread, 4),
                f"top{TOP_N}_share": round(share_top, 4),
                "largest_level": str(leaders.iloc[0].get("Level")),
                "largest_level_dimension": str(leaders.iloc[0].get("Dimension")),
                "largest_level_excess": round(float(leaders.iloc[0]["Excess"]), 1),
                "adverse_levels": int((block["Excess"] > 0).sum()),
                "top_levels": [
                    {
                        "dimension": str(row.get("Dimension")),
                        "level": str(row.get("Level")),
                        "excess": round(float(row["Excess"]), 1),
                    }
                    for _, row in leaders.iterrows()
                ],
                "claims_total": round(float(block["ClaimCount"].fillna(0).sum()), 1),
                "expected_claims_total": round(float(block["ExpectedClaims"].fillna(0).sum()), 1),
                "favourable_deviation_claims": round(favourable_total, 1),
                "pooled_dimensions": ctx.is_split is False,
            },
            method=(
                f"Excess = max(0, actual − expected) per level of the current cut; Gini and "
                f"top-{TOP_N} share computed on that excess. Favourable cells are floored at "
                f"zero so they cannot mask adverse concentration — their total is reported "
                f"separately as favourable_deviation_claims. Bands: top-{TOP_N} share ≥ "
                f"{CONCENTRATED_SHARE:.0%} across at least {MIN_LEVELS_TO_JUDGE} levels is a "
                f"large concentration, ≥ {MODERATE_SHARE:.0%} moderate. These are size bands, "
                f"not tests: nothing here has a p-value."
            ),
            evidence=["ae_by_factor"],
            kind=KIND_DESCRIPTIVE,
            detail=EvidenceDetail(
                source="ae_by_factor",
                columns=[
                    {"key": "level", "label": "Level", "unit": ""},
                    {"key": "excess_claims", "label": "Excess claims", "unit": "claims", "decimals": 0},
                    {"key": "deviation_claims", "label": "Actual − expected", "unit": "claims", "decimals": 0},
                    {"key": "cumulative_share", "label": "Cumulative share", "unit": "percent"},
                    {"key": "claims", "label": "Actual", "unit": "claims", "decimals": 0},
                    {"key": "expected_claims", "label": "Expected", "unit": "claims", "decimals": 0},
                    {"key": "person_years", "label": "Person-years", "unit": "policy-years"},
                    {"key": "credibility_z", "label": "Credibility Z", "unit": "ratio"},
                ],
                rows=rows[:MAX_EVIDENCE_ROWS],
                rows_total=len(rows),
                plot={
                    "kind": "pareto", "x": "level", "x_label": "Factor level",
                    "y": {"key": "excess_claims", "label": "Excess claims"},
                    "cumulative": "cumulative_share",
                    "y_unit": "excess claims",
                },
                note=(
                    "Bars are each level's excess over expectation; the line is the running "
                    "share of the total, so a steep line that flattens early is concentration "
                    "and a shallow line is a basis problem."
                    + (" The current cut pools several unrelated dimensions, so 'levels' here "
                       "mix factors that are not comparable." if not ctx.is_split else "")
                ),
            ),
            size=FindingSize(
                excess_claims=round(total_excess, 1),
                share_of_expected=round(total_excess / float(block["ExpectedClaims"].fillna(0).sum()), 4)
                if float(block["ExpectedClaims"].fillna(0).sum()) > 0 else None,
                exposure=_round(block["PersonYears"].fillna(0).sum(), 1),
            ),
            tests_run=0,
        ))

    return findings
