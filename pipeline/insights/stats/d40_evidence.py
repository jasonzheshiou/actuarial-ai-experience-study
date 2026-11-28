"""
d40_evidence.py — How much of this is a finding and how much is noise?

The most expensive failure in an experience investigation is acting on a factor cut
that the data cannot support, so this detector's whole job is to say, unprompted, how
much credibility is actually in the cell. It reports the precision of the headline
number, how much of the exposure carries full credibility, and how much was
suppressed for thinness — the three facts that decide whether a conclusion is available.

Severity is deliberately pessimistic: an "insufficient evidence" finding is marked
material, because silently reporting a 0.8× A/E off three claims is how a pricing
review goes wrong.

Note what kind of finding this is. Nothing here tests the experience; it tests the
*test*. That is why the kind is ``caveat``: a thin-cell warning belongs underneath the
findings it weakens, not beside them as an equal claim, and a precision figure quoted
without that framing is how a degenerate confidence interval got read as ±0.0%
precision on 5,005 claims.
"""

from __future__ import annotations

import math
from typing import List

from pipeline.insights.stats._schema import (
    INFO,
    KIND_CAVEAT,
    MATERIAL,
    WATCH,
    EvidenceDetail,
    FindingSize,
    MAX_EVIDENCE_ROWS,
    StatContext,
    StatFinding,
)
from pipeline.insights.stats._stats import interval_agrees_with_test, one_sample_test

DETECTOR_ID = "evidence"
LABEL = "Credibility and evidence budget"
CONFIG_DEPS = ("confidence_level", "min_cohort_size", "full_credibility_threshold")
WHAT_IT_TESTS = (
    "Whether this view has enough claims behind each number to carry the conclusion being "
    "drawn from it — nothing about the experience itself."
)
INFERENCE = (
    "No test of the experience, a test of the evidence: classical limited-fluctuation "
    "credibility (claims ÷ full-credibility requirement) with the Byar interval "
    "half-width quoted as the relative precision."
)

THIN_Z = 0.5

#: A Poisson interval on ``claims`` claims cannot honestly be tighter than about
#: 1.96/√claims at 95%. Allowing half of that floor means a genuine thin sample still
#: reads as a finding while a miscalculated interval is called out instead of quoted.
PRECISION_FLOOR_FACTOR = 0.5


def _round(value, digits: int):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else round(number, digits)


def _precision_floor(claims: float, phi: float = 1.0) -> float:
    """
    Narrowest interval the evidence can honestly support, given the line's own scatter.

    Counting error shrinks as 1/√claims, and that is the floor quoted when a line's years
    behave. Where they do not — where the line scatters φ times wider than its claim counts
    account for — the standard error is √φ larger, and a claim of ±0.3% precision on a
    volatile line is a decimal place, not a measurement.
    """
    if claims <= 0:
        return 1.0
    return PRECISION_FLOOR_FACTOR * (1.96 / math.sqrt(claims)) * math.sqrt(max(1.0, phi))


def detect(ctx: StatContext) -> List[StatFinding]:
    findings: List[StatFinding] = []
    summary = ctx.summary()

    if not summary.empty:
        for _, row in summary.iterrows():
            measure = str(row.get("Benefit"))
            claims = float(row.get("ClaimCount") or 0.0)
            expected = float(row.get("ExpectedClaims") or 0.0)
            ae = float(row.get("AERatio") or 0.0)
            lower = float(row.get("LowerCI") or 0.0)
            upper = float(row.get("UpperCI") or 0.0)
            exposure = float(row.get("PersonYears") or 0.0)
            z = float(row.get("CredibilityZ") or 0.0)
            threshold = float(ctx.cfg.full_credibility_threshold)

            phi = ctx.phi_for(measure)
            half_width = (upper - lower) / 2.0
            precision = (half_width / ae) if ae > 0 else 0.0
            ratio_to_full = (claims / threshold) if threshold > 0 else 0.0
            floor = _precision_floor(claims, phi)
            interval_suspect = claims > 0 and precision < floor
            _, p_value = one_sample_test(claims, expected, phi)

            if interval_suspect:
                severity, verdict = MATERIAL, (
                    f"the quoted interval is tighter than {floor:.1%}, which is narrower than "
                    f"the claims behind it can support — check the confidence setting before "
                    f"trusting any precision figure on this line"
                )
            elif ratio_to_full >= 1.0 and precision <= 0.05:
                severity, verdict = INFO, "well above full credibility"
            elif ratio_to_full >= 0.3:
                severity, verdict = WATCH, "partially credible — direction is usable, magnitude is not"
            else:
                severity, verdict = MATERIAL, "too thin to carry a conclusion on its own"

            precision_text = (
                f"an interval no tighter than ±{floor:.1%} is defensible"
                if interval_suspect
                else f"the {ctx.confidence:.0%} interval pins A/E to ±{precision:.1%}"
            )

            findings.append(StatFinding(
                id=f"{DETECTOR_ID}|{measure}",
                detector=DETECTOR_ID,
                subject=f"{measure} evidence",
                measure=measure,
                severity=severity,
                headline=(
                    f"{measure}: {claims:,.0f} claims is {ratio_to_full:.2f}× the "
                    f"{threshold:,.0f}-claim full-credibility requirement (Z={z:.2f}); "
                    f"{precision_text}, so this is {verdict}."
                ),
                statistics={
                    "claims": round(claims, 1),
                    "expected_claims": round(expected, 1),
                    "full_credibility_claims": round(threshold, 2),
                    "claims_over_requirement": round(ratio_to_full, 4),
                    "credibility_z": round(z, 4),
                    "ae": round(ae, 4),
                    "interval_half_width": round(half_width, 4),
                    "relative_precision": round(precision, 4),
                    "precision_floor": round(floor, 4),
                    "dispersion_phi": round(phi, 3),
                    "interval_too_tight": bool(interval_suspect),
                    "person_years": round(exposure, 1),
                    "p_value": round(p_value, 6),
                    "alpha": round(1.0 - float(ctx.confidence), 6),
                },
                method=(
                    f"Classical limited-fluctuation credibility Z = claims ÷ "
                    f"{threshold:,.2f}, with Byar interval half-width as a relative precision. "
                    f"A precision below {_precision_floor(claims):.1%} on {claims:,.0f} claims "
                    f"cannot be supported by that many claims (Poisson floor 1.96÷√claims, "
                    f"halved for tolerance) and is reported as a defect, not as evidence."
                ),
                evidence=["ae_summary"],
                kind=KIND_CAVEAT,
                detail=EvidenceDetail(
                    source="ae_summary",
                    columns=[
                        {"key": "claims", "label": "Actual claims", "unit": "claims"},
                        {"key": "expected_claims", "label": "Expected claims", "unit": "claims"},
                        {"key": "required_claims", "label": "Needed for full credibility", "unit": "claims"},
                        {"key": "credibility_z", "label": "Credibility Z", "unit": "ratio"},
                        {"key": "relative_precision", "label": "Interval precision", "unit": "percent"},
                    ],
                    rows=[{
                        "claims": round(claims, 1),
                        "expected_claims": round(expected, 1),
                        "required_claims": round(threshold, 1),
                        "credibility_z": round(z, 4),
                        "relative_precision": round(precision, 4),
                    }],
                    rows_total=1,
                    plot={
                        "kind": "interval", "x": "claims",
                        "y": {"key": "credibility_z", "label": "Credibility Z"},
                        "reference_y": 1.0, "reference_label": "full credibility",
                        "y_unit": "credibility Z",
                    },
                    note=f"Z below {THIN_Z} is thin: the direction of a movement may be "
                         "usable, the size of it is not.",
                ),
                size=FindingSize(exposure=round(exposure, 1) if exposure else None),
                tests_run=0,
                cross_check=None if interval_suspect else interval_agrees_with_test(
                    lower, upper, p_value, 1.0 - float(ctx.confidence)
                ),
            ))

    cut = ctx.by_factor()
    if not cut.empty and "ExpectedClaims" in cut.columns:
        total_expected = float(cut["ExpectedClaims"].fillna(0).sum())
        thin = cut[cut["CredibilityZ"].fillna(0) < THIN_Z]
        thin_expected = float(thin["ExpectedClaims"].fillna(0).sum())
        suppressed = cut[cut.get("MeetsMinCohort", True) == False]  # noqa: E712
        share = (thin_expected / total_expected) if total_expected > 0 else 0.0

        severity = MATERIAL if share >= 0.5 else WATCH if share >= 0.2 else INFO
        weakest = cut.sort_values(["CredibilityZ", "Level"], na_position="first").head(MAX_EVIDENCE_ROWS)
        rows = [{
            # The cut pools every benefit when no factor is selected, so a level name on
            # its own is ambiguous: "State=NT" is a different cell for CI than for IP.
            "level": f"{row.get('Benefit')} · {row.get('Dimension')}={row.get('Level')}",
            "credibility_z": _round(row.get("CredibilityZ"), 3),
            "expected_claims": _round(row.get("ExpectedClaims"), 1),
            "claims": _round(row.get("ClaimCount"), 1),
            "person_years": _round(row.get("PersonYears"), 1),
            "reported": bool(row.get("MeetsMinCohort", True)),
        } for _, row in weakest.iterrows()]

        findings.append(StatFinding(
            id=f"{DETECTOR_ID}|cut",
            detector=DETECTOR_ID,
            subject=f"Factor cut · {ctx.factor}",
            measure="All",
            severity=severity,
            headline=(
                f"Across the {len(cut)} reported cells of this cut, {share:.0%} of expected "
                f"claims sit in cells below Z={THIN_Z} and {len(suppressed)} cells were "
                f"suppressed for thinness"
                + ("; conclusions from the tails of this cut are not supportable."
                   if share >= 0.5 else ".")
            ),
            statistics={
                "cells": int(len(cut)),
                "thin_cells": int(len(thin)),
                "suppressed_cells": int(len(suppressed)),
                "expected_claims_in_cut": round(total_expected, 1),
                "expected_claims_below_z": round(thin_expected, 1),
                "expected_claims_in_suppressed": round(
                    float(suppressed["ExpectedClaims"].fillna(0).sum()), 1
                ),
                "share_below_z": round(share, 4),
                "thin_z_threshold": THIN_Z,
                "thinnest_levels": [
                    f"{row.get('Benefit')} · {row.get('Dimension')}={row.get('Level')}"
                    for _, row in thin.sort_values("CredibilityZ").head(5).iterrows()
                ],
            },
            method=(
                f"Share of expected claims in cells with credibility Z < {THIN_Z}, plus a "
                "count of cells failing the minimum-cohort suppression rule. Graded on how "
                "much of the cut is unusable, not on a hypothesis test — no p-value applies."
            ),
            evidence=["ae_by_factor"],
            kind=KIND_CAVEAT,
            detail=EvidenceDetail(
                source="ae_by_factor",
                columns=[
                    {"key": "level", "label": "Cell", "unit": ""},
                    {"key": "credibility_z", "label": "Credibility Z", "unit": "ratio"},
                    {"key": "expected_claims", "label": "Expected claims", "unit": "claims"},
                    {"key": "claims", "label": "Actual claims", "unit": "claims"},
                    {"key": "person_years", "label": "Person-years", "unit": "policy-years"},
                    {"key": "reported", "label": "Reported (not suppressed)", "unit": ""},
                ],
                rows=rows,
                rows_total=int(len(cut)),
                plot={
                    "kind": "bars", "x": "level", "x_label": "Cell, weakest first",
                    "y": {"key": "credibility_z", "label": "Credibility Z"},
                    "reference_y": 1.0, "reference_label": "full credibility",
                    "y_unit": "credibility Z",
                },
                note=(
                    f"Cells left of the dot line at Z=1.0 are below full credibility; those "
                    f"under {THIN_Z} cannot carry a magnitude. This finding says nothing about "
                    f"the experience — it says how much of it is measurable."
                ),
            ),
            size=FindingSize(
                exposure=_round(float(cut["PersonYears"].fillna(0).sum()), 1),
                share_of_expected=round(share, 4),
            ),
            tests_run=0,
        ))

    return findings
