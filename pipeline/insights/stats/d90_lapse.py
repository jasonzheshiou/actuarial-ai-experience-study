"""
d90_lapse.py — Termination pattern, stated without pretending there is a benchmark.

The bundle carries no assumed lapse basis, so there is no A/E to test against here and
this detector says so rather than inventing one. What can still be established
without an assumption is whether lapse is *moving*, where it concentrates by duration,
and whether the pattern is stable enough to price from — which is what an investigator
actually needs before proposing a lapse basis.

Two things this file used to get wrong, both caught by reading the output rather than the
code. The duration block only filtered by benefit when a single measure was selected, so
on the default All-measures view it pooled every benefit and printed "N bands cover
400% of lapses" — four benefits' shares summed together — while attributing the pooled
peak to whichever benefit sorted first. And the year trend was fitted on every year
regardless of size, so a year with two policies in force was trended like a year with
twenty thousand.
"""

from __future__ import annotations

from typing import List

from pipeline.insights.stats._schema import (
    INFO,
    KIND_DESCRIPTIVE,
    KIND_TEST,
    WATCH,
    EvidenceDetail,
    FindingSize,
    MAX_EVIDENCE_ROWS,
    StatContext,
    StatFinding,
)
from pipeline.insights.stats._stats import alpha_for, leave_one_out, mann_kendall, theilsen_slope

DETECTOR_ID = "lapse"
LABEL = "Policy termination pattern (lapse; no assumed basis in bundle)"
CONFIG_DEPS = ("confidence_level", "min_cohort_size")
WHAT_IT_TESTS = (
    "How much of the book lapses, whether the lapse rate is moving across the window, and "
    "which policy durations the lapses fall in — with no assumed lapse basis to compare "
    "against, so nothing here can be called a deviation."
)
INFERENCE = (
    "No benchmark exists to test against, so none is invented: lapse share by duration "
    "plus Theil–Sen/Mann–Kendall drift of the yearly lapse rate with a "
    "leave-one-year-out check."
)

#: Mirrors ``transform_01_termination.DURATION_LABELS``. Repeated rather than imported so
#: the insight layer does not depend on a transform module, and alphabetical order is
#: useless here — "10 yrs+" sorts before "2-5 yrs".
_BAND_ORDER = ("<1 yr", "1-2 yrs", "2-5 yrs", "5-10 yrs", "10 yrs+")

#: A lapse drift smaller than this, with no statistical signal, is not worth a row. It is
#: an absolute drift in the lapse rate, not a percentage: 0.01 is one point of annual
#: lapse. It gates existence only; it never grades severity.
_MIN_MEANINGFUL_DRIFT = 0.01


def _rank(band: str) -> int:
    try:
        return _BAND_ORDER.index(band)
    except ValueError:
        return len(_BAND_ORDER)


def _round(value, digits: int):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else round(number, digits)


def _duration_rows(ctx: StatContext, measure: str) -> "tuple[List[dict], int]":
    """Duration distribution for one benefit, in band order."""
    frame = ctx.frame("lapse_by_duration")
    if frame.empty or "DurationBand" not in frame.columns:
        return [], 0
    if "Benefit" in frame.columns:
        frame = frame[frame["Benefit"].astype(str) == measure]
    if frame.empty:
        return [], 0
    ordered = sorted(frame.to_dict("records"), key=lambda row: (_rank(str(row.get("DurationBand"))),))
    rows = [{
        "band": str(row.get("DurationBand")),
        "share_of_lapsed": _round(row.get("ShareOfLapsed"), 4),
        "lapses": _round(row.get("Lapses"), 0),
        "mean_duration_years": _round(row.get("MeanDurationYears"), 2),
    } for row in ordered]
    return rows, len(rows)


def detect(ctx: StatContext) -> List[StatFinding]:
    findings: List[StatFinding] = []
    alpha = alpha_for(ctx.confidence)

    summary = ctx.frame("lapse_summary")
    if not summary.empty:
        for _, row in summary.iterrows():
            measure = str(row.get("Benefit"))
            if not ctx.covers(measure):
                # The lapse frames are whole-bundle by benefit; a view showing only IP
                # must not report Death's termination pattern.
                continue
            if bool(row.get("AssumedLapseBasisInBundle")):
                continue
            rows, rows_total = _duration_rows(ctx, measure)
            attached = float(row.get("PoliciesAttached") or 0.0)
            lapsed = float(row.get("PoliciesLapsed") or 0.0)
            findings.append(StatFinding(
                id=f"{DETECTOR_ID}|nobasis|{measure}",
                detector=DETECTOR_ID,
                subject=f"{measure} lapse",
                measure=measure,
                severity=INFO,
                headline=(
                    f"{measure}: {lapsed:,.0f} of {attached:,.0f} attached policies lapsed "
                    f"({float(row.get('LapseShare') or 0):.1%}) at a mean annualised rate of "
                    f"{float(row.get('MeanAnnualisedLapseRate') or 0):.1%}; the bundle carries "
                    f"no assumed lapse basis, so there is nothing to be off by."
                ),
                statistics={
                    "policies_attached": round(attached, 0),
                    "policies_lapsed": round(lapsed, 0),
                    "lapse_share": round(float(row.get("LapseShare") or 0.0), 4),
                    "mean_annualised_lapse_rate": round(float(row.get("MeanAnnualisedLapseRate") or 0.0), 4),
                    "median_duration_at_lapse_years": round(float(row.get("MedianDurationAtLapseYears") or 0.0), 2),
                    "mean_duration_at_lapse_years": round(float(row.get("MeanDurationAtLapseYears") or 0.0), 2),
                    "person_years": _round(row.get("TotalPersonYears"), 1),
                    "assumed_basis_available": False,
                },
                method=(
                    "Counts and central annualised rates from transform_01_termination. No "
                    "benchmark exists in the bundle, so this is a description of what happened, "
                    "not a test of it against an assumption."
                ),
                evidence=["lapse_summary", "lapse_by_duration"],
                kind=KIND_DESCRIPTIVE,
                detail=EvidenceDetail(
                    source="lapse_by_duration",
                    columns=[
                        {"key": "band", "label": "Duration band", "unit": "years"},
                        {"key": "share_of_lapsed", "label": "Share of lapses", "unit": "percent"},
                        {"key": "lapses", "label": "Lapses", "unit": "count"},
                        {"key": "mean_duration_years", "label": "Mean years to lapse", "unit": "years"},
                    ],
                    rows=rows[:MAX_EVIDENCE_ROWS],
                    rows_total=rows_total,
                    note="Two different denominators in the headline: lapse share is lapses ÷ "
                         "attached policies, the annualised rate is lapses ÷ person-years.",
                ),
                size=FindingSize(
                    exposure=_round(row.get("TotalPersonYears"), 1),
                    share_of_expected=None,
                ),
                tests_run=0,
            ))

    by_year = ctx.frame("lapse_by_year")
    if not by_year.empty and "AnnualisedLapseRate" in by_year.columns:
        for measure, block in by_year.groupby("Benefit", sort=True):
            if not ctx.covers(str(measure)):
                continue
            block = block.sort_values("Year")
            thin = int((block.get("MeetsMinCohort") == False).sum())  # noqa: E712
            usable = block[block.get("MeetsMinCohort", True) != False]  # noqa: E712
            if len(usable) >= 4:
                block = usable
            years = [float(v) for v in block["Year"]]
            rates = [float(v) for v in block["AnnualisedLapseRate"]]
            slope = theilsen_slope(years, rates)
            kendall = mann_kendall(rates)
            if not slope or not kendall:
                continue
            drift = slope["total_change"]
            significant = kendall["p_value"] < alpha
            if not significant and abs(drift) < _MIN_MEANINGFUL_DRIFT:
                continue

            def _p(rest_rates: List[float]) -> float:
                scored = mann_kendall(rest_rates)
                return float(scored["p_value"]) if scored else 1.0

            sensitivity = leave_one_out(
                years, rates, [1.0] * len(rates), alpha,
                lambda c, e: _p(list(c)),
            )
            rows = [{
                "year": int(row["Year"]),
                "rate": _round(row.get("AnnualisedLapseRate"), 5),
                "lapses": _round(row.get("Lapses"), 0),
                "person_years": _round(row.get("PersonYears"), 1),
                "in_force_at_year_start": _round(row.get("InForceAtYearStart"), 0),
            } for _, row in block.iterrows()]

            findings.append(StatFinding(
                id=f"{DETECTOR_ID}|trend|{measure}",
                detector=DETECTOR_ID,
                subject=f"{measure} lapse trend",
                measure=str(measure),
                severity=WATCH if significant else INFO,
                headline=(
                    f"{measure} lapse rate moved {drift:+.4f} (absolute) across "
                    f"{int(slope['years'])} years, from {rates[0]:.3f} to {rates[-1]:.3f} "
                    f"(Mann–Kendall p={kendall['p_value']:.4g} against α={alpha:g})"
                    + ("; the pattern is not stationary enough to price from a single rate."
                       if significant else "; broadly stationary.")
                ),
                statistics={
                    "slope_per_year": round(slope["slope_per_year"], 6),
                    "slope_lower": round(slope["slope_lower"], 6),
                    "slope_upper": round(slope["slope_upper"], 6),
                    "total_change": round(drift, 5),
                    "first_rate": round(rates[0], 5),
                    "last_rate": round(rates[-1], 5),
                    "mann_kendall_p": round(kendall["p_value"], 6),
                    "mann_kendall_tau": round(kendall["tau"], 4),
                    "alpha": round(alpha, 6),
                    "years_observed": int(slope["years"]),
                    "years_dropped_by_min_cohort": thin,
                    "sensitive_years": sensitivity.get("sensitive_years", []),
                    "worst_year": sensitivity.get("worst_year"),
                    "worst_year_p": sensitivity.get("worst_p"),
                },
                method=(
                    f"Theil–Sen slope and tie-corrected Mann–Kendall on AnnualisedLapseRate "
                    f"by experience year, at α={alpha:g}; years below the minimum cohort are "
                    f"excluded when at least four remain. Sensitivity = Mann–Kendall with each "
                    f"year deleted in turn."
                ),
                evidence=["lapse_by_year"],
                kind=KIND_TEST,
                detail=EvidenceDetail(
                    source="lapse_by_year",
                    columns=[
                        {"key": "year", "label": "Year", "unit": "year"},
                        {"key": "rate", "label": "Annualised lapse rate", "unit": "rate"},
                        {"key": "lapses", "label": "Lapses", "unit": "count"},
                        {"key": "person_years", "label": "Person-years", "unit": "policy-years"},
                        {"key": "in_force_at_year_start", "label": "In force at start", "unit": "count"},
                    ],
                    rows=rows[:MAX_EVIDENCE_ROWS],
                    rows_total=len(rows),
                    plot={
                        "kind": "series", "x": "year",
                        "y": {"key": "rate", "label": "Annualised lapse rate"},
                        "y_unit": "lapse rate",
                    },
                    note="A lapse rate has no assumption to be tested against in this bundle; "
                         "this is a statement about movement, not about being off.",
                ),
                size=FindingSize(exposure=_round(block.get("PersonYears", []).sum(), 1)),
                tests_run=1,
            ))

    # One duration finding per benefit, always. Pooling benefits here summed each
    # benefit's own shares — each of which already totals 100% — and printed the result as
    # a coverage figure, which is how the screen ended up claiming 400% of lapses.
    for measure in _lapse_measures(ctx):
        rows, rows_total = _duration_rows(ctx, measure)
        usable = [row for row in rows if row.get("share_of_lapsed") is not None]
        if not usable:
            continue
        peak = max(usable, key=lambda row: row["share_of_lapsed"])
        total_lapses = sum(row.get("lapses") or 0.0 for row in usable)
        findings.append(StatFinding(
            id=f"{DETECTOR_ID}|duration|{measure}",
            detector=DETECTOR_ID,
            subject=f"{measure} lapse by duration",
            measure=measure,
            severity=INFO,
            headline=(
                f"{measure} lapse concentrates in duration band {peak['band']} "
                f"({peak['share_of_lapsed']:.1%} of its lapses, mean "
                f"{peak['mean_duration_years']:.1f} years to lapse) across "
                f"{len(usable)} bands and {total_lapses:,.0f} lapses."
            ),
            statistics={
                "peak_band": peak["band"],
                "peak_share": peak["share_of_lapsed"],
                "peak_lapses": peak["lapses"],
                "bands": len(usable),
                "lapses_total": round(total_lapses, 0),
            },
            method=(
                "Share of lapses by duration band, within one benefit. Shares are within "
                "benefit and sum to 100% for that benefit; they are not comparable across "
                "benefits without weighting for the size of each book."
            ),
            evidence=["lapse_by_duration"],
            kind=KIND_DESCRIPTIVE,
            detail=EvidenceDetail(
                source="lapse_by_duration",
                columns=[
                    {"key": "band", "label": "Duration band", "unit": "years"},
                    {"key": "share_of_lapsed", "label": "Share of lapses", "unit": "percent"},
                    {"key": "lapses", "label": "Lapses", "unit": "count"},
                    {"key": "mean_duration_years", "label": "Mean years to lapse", "unit": "years"},
                ],
                rows=rows[:MAX_EVIDENCE_ROWS],
                rows_total=rows_total,
                plot={
                    "kind": "bars", "x": "band", "x_label": "Duration band",
                    "y": {"key": "share_of_lapsed", "label": "Share of lapses"},
                    "y_unit": "share of lapses",
                },
            ),
            size=FindingSize(exposure=round(total_lapses, 0), exposure_unit="lapses"),
            tests_run=0,
        ))

    return findings


def _lapse_measures(ctx: StatContext) -> List[str]:
    """Benefits present in the duration frame, honouring the selected line."""
    frame = ctx.frame("lapse_by_duration")
    if frame.empty or "Benefit" not in frame.columns:
        return []
    measures = sorted({str(value) for value in frame["Benefit"]})
    return [measure for measure in measures if ctx.covers(measure)]
