"""
dA0_coverage.py — How much of the Expected side is priced from a table that ran out?

Every A/E on this dashboard is priced from the bundle's Layer-B tables. Where a cell's
attained age fell outside the incidence table, or its occupation had no multiplier,
the pricing either clamps to the table edge or defaults — and an A/E computed partly
from clamped rates is a different quantity from one computed entirely on-table. This
detector quantifies that coverage before anyone reads a ratio as a finding, because a
0.9× that is 30% clamped is not evidence about mortality.

A caveat, not a test: it says nothing about the experience and everything about how much
the other findings are worth. Two honesty fixes here. The off-table share is person-years
weighted, so it describes how much *exposure* was extrapolated, not how much *Expected*
was — a thin slice of exposure at a high age can move Expected far more than its share of
person-years suggests, and this frame cannot tell you which, so the finding now says so
instead of implying otherwise. And the unmatched-claims branch used to be unable to report
INFO: any single stray claim was at least a watch, which trains a reader to ignore the
row entirely.
"""

from __future__ import annotations

from typing import List

import pandas as pd

from pipeline.insights.stats._schema import (
    INFO,
    KIND_CAVEAT,
    MATERIAL,
    WATCH,
    EvidenceDetail,
    FindingSize,
    StatContext,
    StatFinding,
)

DETECTOR_ID = "coverage"
LABEL = "Pricing coverage of the assumption tables"
CONFIG_DEPS = ()
WHAT_IT_TESTS = (
    "How much of the Expected side was priced from the assumption tables as opposed to "
    "extrapolated from them — which sets how much weight every other finding here can carry."
)
INFERENCE = (
    "Exposure-weighted share of the Expected side priced on the assumption tables versus "
    "clamped at their edges or defaulted off them, plus the unmatched-claims share — a "
    "caveat on evidence quality, not a test of the experience."
)

WATCH_SHARE = 0.05
MATERIAL_SHARE = 0.15

#: Below this share of claims, unmatched claims are a rounding artefact of the cell
#: grid, not a warning. Without a floor every non-zero count is at least a WATCH and the
#: row stops meaning anything.
IMMATERIAL_UNMATCHED_SHARE = 0.005


def _number(value, default: float = 0.0) -> float:
    """
    A recorded figure, or ``default`` when the frame does not carry one for this line.

    Recovery lines have no claim-to-cell matching step, so their ``UnmatchedClaims`` is
    genuinely absent rather than zero. Reporting "nan of 13,980 claims" would be worse
    than silence: a reader would take it as a finding about the portfolio rather than
    about the frame, and a NaN in a finding also makes two runs compare as unequal.
    """
    if value is None or pd.isna(value):
        return default
    return float(value)


def _round(value, digits: int):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else round(number, digits)


def detect(ctx: StatContext) -> List[StatFinding]:
    frame = ctx.frame("assumption_coverage")
    if frame.empty:
        return []

    findings: List[StatFinding] = []
    for _, row in frame.iterrows():
        measure = str(row.get("Benefit"))
        if not ctx.covers(measure):
            continue
        person_years = _number(row.get("PersonYears"))
        outside_age = _number(row.get("AgeOutsideTablePersonYears"))
        unmatched_occupation = _number(row.get("OccupationUnmatchedPersonYears"))
        clamped = bool(row.get("AgesClampedRatherThanDefaulted"))
        off_table = outside_age + unmatched_occupation
        on_table = max(0.0, person_years - off_table)
        share = (off_table / person_years) if person_years > 0 else 0.0

        if share >= MATERIAL_SHARE:
            severity = MATERIAL
            reading = "a large part of Expected is extrapolated, not tabulated"
        elif share >= WATCH_SHARE:
            severity = WATCH
            reading = "partly extrapolated"
        else:
            severity = INFO
            reading = "priced on-table"

        handling = ("clamped to the table edge" if clamped else "defaulted outside the table")

        findings.append(StatFinding(
            id=f"{DETECTOR_ID}|{measure}",
            detector=DETECTOR_ID,
            subject=f"{measure} pricing coverage",
            measure=measure,
            severity=severity,
            headline=(
                f"{measure}: {share:.2%} of {person_years:,.0f} person-years could not be priced "
                f"directly from the tables ({outside_age:,.0f} person-years outside the age table, "
                f"{unmatched_occupation:,.0f} with no occupation multiplier), handled by "
                f"{handling} — so Expected is {reading}."
            ),
            statistics={
                "person_years": round(person_years, 1),
                "person_years_on_table": round(on_table, 1),
                "person_years_outside_age_table": round(outside_age, 1),
                "person_years_occupation_unmatched": round(unmatched_occupation, 1),
                "person_years_off_table": round(off_table, 1),
                "share_off_table": round(share, 6),
                "ages_clamped": bool(clamped),
            },
            method=(
                "Coverage recorded during pricing by transform_00_ae: person-years whose "
                "attained age or occupation fell outside the bundle's Layer-B tables. The "
                "share is exposure-weighted, not Expected-weighted — this frame cannot say "
                "how much of the Expected claim count the clamping moved, and the two are "
                "not the same number."
            ),
            evidence=["assumption_coverage"],
            kind=KIND_CAVEAT,
            detail=EvidenceDetail(
                source="assumption_coverage",
                columns=[
                    {"key": "basis", "label": "Priced from", "unit": ""},
                    {"key": "person_years", "label": "Person-years", "unit": "policy-years"},
                    {"key": "share", "label": "Share of exposure", "unit": "percent"},
                ],
                rows=[
                    {"basis": "On the tables", "person_years": _round(on_table, 1),
                     "share": _round(on_table / person_years, 4) if person_years else None},
                    {"basis": "Outside the age table (clamped)", "person_years": _round(outside_age, 1),
                     "share": _round(outside_age / person_years, 4) if person_years else None},
                    {"basis": "No occupation multiplier", "person_years": _round(unmatched_occupation, 1),
                     "share": _round(unmatched_occupation / person_years, 4) if person_years else None},
                ],
                rows_total=3,
                plot={
                    "kind": "bars", "x": "basis", "x_label": "How the exposure was priced",
                    "y": {"key": "person_years", "label": "Person-years"},
                    "y_unit": "person-years",
                },
                note=(
                    f"This is about the pricing tables, not the experience. An A/E with a "
                    f"large clamped share is weaker evidence about the underlying mortality "
                    f"than the same ratio priced entirely on-table."
                ),
            ),
            size=FindingSize(exposure=round(person_years, 1)),
            tests_run=0,
        ))

    summary = ctx.summary()
    if not summary.empty and "UnmatchedClaims" in summary.columns:
        for _, row in summary.iterrows():
            unmatched = _number(row.get("UnmatchedClaims"), float("nan"))
            if pd.isna(unmatched) or unmatched <= 0:
                # Absent (recovery lines have no cell-matching step) or genuinely zero.
                continue
            measure = str(row.get("Benefit"))
            claims = _number(row.get("ClaimCount"))
            share = (unmatched / claims) if claims > 0 else 0.0
            if share >= MATERIAL_SHARE:
                severity = MATERIAL
            elif share >= WATCH_SHARE:
                severity = WATCH
            elif share >= IMMATERIAL_UNMATCHED_SHARE:
                severity = INFO
            else:
                severity = INFO
            findings.append(StatFinding(
                id=f"{DETECTOR_ID}|claims|{measure}",
                detector=DETECTOR_ID,
                subject=f"{measure} unmatched claims",
                measure=measure,
                severity=severity,
                headline=(
                    f"{measure}: {unmatched:,.0f} of {claims:,.0f} claims fell outside a priced "
                    f"cell ({share:.2%}) and are counted in actual but not in expected"
                    + (", a share immaterial to the priced Expected."
                       if share < IMMATERIAL_UNMATCHED_SHARE else
                       ", which inflates A/E by roughly that share.")
                ),
                statistics={
                    "unmatched_claims": round(unmatched, 1),
                    "claims": round(claims, 1),
                    "share_unmatched": round(share, 6),
                    "immaterial_below": IMMATERIAL_UNMATCHED_SHARE,
                },
                method=(
                    f"Unmatched claim count recorded by transform_00_ae during cell "
                    f"assignment. Below {IMMATERIAL_UNMATCHED_SHARE:.1%} of claims this is "
                    f"reported as context: a handful of unmatched claims is a property of the "
                    f"cell grid, and marking every non-zero count as a warning makes the row "
                    f"something readers skip."
                ),
                evidence=["ae_summary"],
                kind=KIND_CAVEAT,
                detail=EvidenceDetail(
                    source="ae_summary",
                    columns=[
                        {"key": "basis", "label": "Claims", "unit": ""},
                        {"key": "claims", "label": "Claims", "unit": "claims"},
                        {"key": "share", "label": "Share", "unit": "percent"},
                    ],
                    rows=[
                        {"basis": "Matched to a priced cell",
                         "claims": _round(claims - unmatched, 1),
                         "share": _round((claims - unmatched) / claims, 4) if claims else None},
                        {"basis": "Outside every priced cell",
                         "claims": _round(unmatched, 1),
                         "share": _round(share, 4) if claims else None},
                    ],
                    rows_total=2,
                    note="Unmatched claims sit in Actual and not in Expected, so they push A/E "
                         "up by construction rather than measuring experience.",
                ),
                size=FindingSize(excess_claims=round(unmatched, 1),
                                 share_of_expected=round(share, 4)),
                tests_run=0,
            ))

    return findings
