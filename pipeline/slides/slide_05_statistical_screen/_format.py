"""
_format.py — turning a detector's raw statistics into lines a person can read.

The screen used to hand the user ``st.json(finding.statistics)``, which is a dict of
internal key names, mixed units and unlabelled probabilities: ``p_vs_parity``, ``ae``,
``share_off_table``, ``top3_share``, ``person_years`` all in one undifferentiated block.
Nobody outside this codebase reads that, and the complaint was exactly that: "I do not
know what they mean."

Presentation only. Every value here is produced by a detector; this module decides the
words, the rounding and the order.

Order matters as much as the labels. The two numbers that decide a finding — its
significance and its size — go first, so the answer is at the top instead of buried in a
dictionary that happens to iterate that way.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from pipeline.insights.stats._schema import KIND_CAVEAT, KIND_DESCRIPTIVE, KIND_TEST, StatFinding

#: Shown first, in this order. Everything else follows alphabetically so the list is
#: stable and the same field never moves between findings.
_PRIORITY = (
    # The verdict's number and the thresholds it was judged against, side by side: a
    # calibrated p separated from its floors invites the reader to compare it with the
    # wrong yardstick.
    "p_null_calibrated", "calibrated_p", "null_watch_floor", "null_material_floor",
    "null_maximum", "graded_by",
    # The within-year cell statistic and the thinness that made the pooled figure meaningless.
    "chi2_within_year", "df_within_year", "cells_thin_share",
    # A claim that contradicts its own line's shape card has to say so above the fold.
    "shape_disagreement", "folded_into", "folded_evidence",
    # A pocket's claim is now against its line; the parity figures beside it are context.
    "ae_vs_line", "deviance_vs_line", "expected_vs_line", "excess_vs_line",
    "p_value", "mann_kendall_p", "p_vs_parity", "p_vs_rest_of_book",
    "ae", "lower_ci", "upper_ci", "book_ae",
    "claims", "expected_claims", "excess_claims", "person_years", "credibility_z",
)

#: Label and unit text per known key. Unknown keys are prettified rather than hidden —
#: a detector may add a figure before this file knows about it, and dropping it would be
#: a worse failure than showing a slightly plain label.
_LABELS: Dict[str, Tuple[str, str]] = {
    "ae": ("A/E ratio", "actual ÷ expected"),
    "lower_ci": ("Interval lower", ""),
    "upper_ci": ("Interval upper", ""),
    "interval_excludes_parity": ("Interval excludes 1.00", ""),
    "interval_and_test_agree": ("Interval and test agree", ""),
    "claims": ("Actual claims", ""),
    "expected_claims": ("Expected claims", "priced from the bundle's tables"),
    "excess_claims": ("Off assumption", "actual − expected, in claims"),
    "person_years": ("Exposure", "policy-years unless stated otherwise"),
    "credibility_z": ("Credibility Z", "1.00 = full credibility"),
    "deviance": ("Deviance", "Poisson deviance statistic"),
    "chi_squared": ("χ²", ""),
    "chi2_per_dof": ("χ² per degree of freedom", "1.00 means no departure at all"),
    "cohens_w": ("Effect size (Cohen's w)", "size of the departure, independent of cell count"),
    "detectable_w": ("Smallest detectable effect", "anything smaller than this could not be seen"),
    "degrees_of_freedom": ("Degrees of freedom", ""),
    "cells_used": ("Cells in the test", ""),
    "cells_excluded": ("Cells excluded", ""),
    "share_excluded": ("Share of cells excluded", ""),
    "numerator_basis": ("Claim basis", ""),
    "rejected": ("Shape rejected", ""),
    "p_value": ("p-value", "probability of a departure this big if the assumption were right"),
    # The verdict's real threshold: how often this same line, with nothing happening in it,
    # reached this far. Listed before p_value because it is the number the severity used.
    "p_null_calibrated": ("p vs this line's own noise",
                          "share of simulated shapeless decades that reached this far"),
    "calibrated_p": ("p vs this line's own noise",
                     "share of simulated shapeless decades that found a shape this good"),
    "graded_by": ("Verdict judged against", ""),
    "null_watch_floor": ("A shapeless line reaches (5% of decades)", ""),
    "null_material_floor": ("A shapeless line reaches (0.5% of decades)", ""),
    "null_maximum": ("Best of the shapeless decades", ""),
    "null_draws": ("Shapeless decades simulated", ""),
    "materiality_effect": ("Claim size", "", "in this claim's own units — A/E deviation, ratio, total drift"),
    "materiality_excess_claims": ("Worth", " claims", "the excess this claim is asserting"),
    "materiality_coverage_share": ("Share of its line", "", "how much of the line this claim speaks for"),
    "materiality_family_tests": ("Tests on this line", "", "how many bites the line had at a claim"),
    "materiality_family_alpha": ("Per-test α after the line's own multiplicity", "", "Šidák across the line's tests"),
    "materiality_withheld": ("Withheld as immaterial", "", "the bar this departed departure failed"),
    "materiality_passes": ("Cleared the materiality bars", "", "1 = claimed, 0 = reported as context"),
    "expected_vs_line": ("Expected if it moved with its line", "re-priced by the line's own yearly A/E"),
    "ae_vs_line": ("A/E vs its own line", ""),
    "excess_vs_line": ("Excess vs its own line", "claims"),
    "claims_tested": ("Claims tested", "within the line's window"),
    "coverage_vs_line": ("Coverage of the level", "share of its expectation inside the line's years"),
    "years_tested": ("Years tested", ""),
    "deviance_vs_line": ("Deviance vs its own line", "the test statistic; the two floors beside it say what this line's noise reaches"),
    "p_vs_parity": ("p vs its own pricing", "context only: includes the line's own movement"),
    "folded_into": "Folded into",
    "folded_evidence": "Evidence folded in",
    "folded_claims": "Evidence folded in",
    "shape_disagreement": "Contradicts its own shape card",
    "withheld_from": ("Claimed as", "", "the tier it was before the materiality gate withheld it"),
    "dispersion_phi": ("Dispersion φ", "what this line's deviances were divided by"),
    "alpha": ("Significance level α", "the line p must fall under"),
    "alpha_used": ("Significance level α", "the line p must fall under"),
    "slope_per_year": ("Trend per year", "change in A/E per year"),
    "total_change": ("Total change over window", ""),
    "slope_lower": ("Trend interval lower", ""),
    "slope_upper": ("Trend interval upper", ""),
    "mann_kendall_tau": ("Mann–Kendall τ", "−1 to +1; how consistently it moves one way"),
    "mann_kendall_p": ("Mann–Kendall p-value", ""),
    "first_year_ae": ("First year A/E", ""),
    "last_year_ae": ("Last year A/E", ""),
    "years_observed": ("Years observed", ""),
    "years_dropped_by_min_cohort": ("Years dropped as too thin", ""),
    "sensitive_years": ("Verdict flips without these years", "delete this year and the answer changes"),
    "worst_year": ("Year the verdict leans on", ""),
    "worst_year_p": ("p-value without that year", ""),
    "break_year": ("Break year", ""),
    "ae_before": ("A/E before the break", ""),
    "ae_after": ("A/E after the break", ""),
    "ratio_shift": ("Shift at the break", ""),
    "early_ae": ("First half A/E", ""),
    "late_ae": ("Second half A/E", ""),
    "early_years": ("First half", ""),
    "late_years": ("Second half", ""),
    "ratio_late_over_early": ("Second half ÷ first half", ""),
    "dimension": ("Factor", ""),
    "level": ("Level", ""),
    "book_ae": ("Whole line A/E", ""),
    "deviation_from_book": ("Off the line by", ""),
    "p_vs_parity": ("p vs assumption", ""),
    "ratio_vs_rest_of_book": ("vs rest of the line", ""),
    "p_vs_rest_of_book": ("p vs rest of the line", ""),
    "levels_screened": ("Levels screened to find this", "testing many levels finds extremes by chance"),
    "tests_run_note": ("", ""),
    "gini_of_excess": ("Concentration (Gini)", "0 = spread evenly, 1 = all in one place"),
    "top3_share": ("Top 3 levels' share", ""),
    "total_excess_claims": ("Total excess claims", ""),
    "largest_level": ("Largest single level", ""),
    "lapse_share": ("Policies lapsed", ""),
    "mean_annualised_lapse_rate": ("Mean annual lapse rate", ""),
    "policies_attached": ("Policies attached", ""),
    "policies_lapsed": ("Policies lapsed", ""),
    "median_duration_at_lapse_years": ("Median years to lapse", ""),
    "full_credibility_claims": ("Claims needed for full credibility", ""),
    "claims_over_requirement": ("Claims vs that requirement", ""),
    "interval_half_width": ("Interval half-width", ""),
    "relative_precision": ("Precision of the A/E", ""),
    "share_off_table": ("Exposure priced off-table", "priced by clamping, not from the tables"),
    "share_unmatched": ("Claims unmatched", ""),
    "terminations": ("Terminations", ""),
    "expected_terminations": ("Expected terminations", ""),
    "disabled_claim_years": ("Disabled claim-years", "NOT comparable with policy-years"),
    "observed_rate": ("Observed rate", ""),
    "assumption_rate": ("Assumed rate", ""),
    "exposure_unit": ("Exposure unit", ""),
    "significant": ("Significant", ""),
    "duplicates": ("Also reported by", ""),
}

#: Keys whose value is a fraction that reads better as a percentage.
_PERCENT_HINTS = ("share", "precision", "lapse_share", "lapse_rate", "share_of")

#: Keys whose value is a probability: shown with an explicit comparison to α.
_P_KEYS = ("p_value", "mann_kendall_p", "p_vs_parity", "p_vs_rest_of_book", "worst_year_p")


def format_statistics(finding: StatFinding, confidence: float = 0.95) -> List[Tuple[str, str, str]]:
    """
    The finding's numbers as ``[(label, value, explanation)]``, decision-relevant first.

    ``explanation`` is empty for the obvious ones. It is filled for the figures an
    actuarial reader would check and a non-actuary would otherwise guess at.
    """
    stats = dict(finding.statistics or {})
    alpha = float(stats.get("alpha") or stats.get("alpha_used") or (1.0 - confidence))

    ordered = [k for k in _PRIORITY if k in stats] + sorted(k for k in stats if k not in _PRIORITY)
    out: List[Tuple[str, str, str]] = []
    for key in ordered:
        entry = _LABELS.get(key, (_prettify(key), ""))
        # Entries have grown a third element in places — a longer note beside the short hint —
        # and two are bare labels. Unpacking as a pair raised on any card carrying one of them,
        # which took down the whole slide rather than that one row.
        if isinstance(entry, str):
            label, hint = entry, ""
        else:
            label, hint = entry[0], " ".join(str(part) for part in entry[1:] if part)
        if not label:
            continue
        out.append((label, _text(key, stats[key], alpha, confidence), hint))
    return out


def interval_label(confidence: float) -> str:
    """'95% interval' etc, so no card ever hard-codes a level the user can change."""
    return f"{confidence:.0%} interval"


def cross_check_warning(finding: StatFinding) -> str:
    """Plain words for a finding that could not corroborate itself."""
    if finding.cross_check is False:
        return (
            "The confidence interval and the significance test disagree, so this finding "
            "does not claim the experience is off its assumption. Treat it as a defect "
            "to investigate, not as a result."
        )
    if finding.cross_check is None and finding.kind == "test":
        return "No independent check was available for this figure."
    return ""


def kind_line(finding: StatFinding, alpha: float) -> str:
    """
    One line naming what kind of claim this is, because severity does not say it.

    Severity answers "how strongly does the screen flag this". It does not say whether
    anything was tested at all, and on this screen three different things get flagged: a
    hypothesis test, a measurement with no test behind it, and a warning about the other
    findings.
    """
    if finding.kind == KIND_DESCRIPTIVE:
        return "Descriptive — measured, not tested. Nothing here is significant or not."
    if finding.kind == KIND_CAVEAT:
        return "Caveat about the evidence — it weakens other findings rather than describing experience."
    if finding.kind == KIND_TEST:
        return f"Tested against α = {alpha:g} — p-value below α means the data rejects the assumption."
    return ""


def _text(key: str, value: Any, alpha: float, confidence: float) -> str:
    if value is None:
        return "not available"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value) if value else "none"
    if isinstance(value, dict):
        return ", ".join(f"{k}={v}" for k, v in value.items()) if value else "none"

    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number != number:
        return "not available"

    if key in _P_KEYS:
        # A p-value without its α is a number with no verdict attached, so the comparison
        # travels with it: the whole point of the figure is which side of α it lands on.
        shown = f"{number:.2e}" if number < 1e-4 else f"{number:.4f}"
        verdict = "under α" if number < alpha else "above α"
        return f"{shown}  ({verdict} = {alpha:g})"
    if key == "interval_excludes_parity" or key.endswith("_ci"):
        return f"{number:.3f}"
    if any(hint in key for hint in _PERCENT_HINTS):
        return f"{number:.1%}"
    if key.startswith("ae") or key.endswith("_ae") or key in {"ratio_shift", "deviation_from_book"}:
        return f"{number:.3f}"
    if key in {"credibility_z", "gini_of_excess", "chi2_per_dof", "cohens_w", "detectable_w"}:
        return f"{number:.3f}"
    if abs(number) >= 1000:
        return f"{number:,.0f}"
    if number == int(number):
        return f"{int(number):,}"
    return f"{number:.4g}"


def _prettify(key: str) -> str:
    return key.replace("_", " ").strip().capitalize()
