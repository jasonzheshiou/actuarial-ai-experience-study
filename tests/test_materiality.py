"""
test_materiality.py — the gate between "detected" and "claimed".

These tests exist because the obvious version of this layer was measured and rejected: a
magnitude floor cuts true controls along with false claims (volatile lines throw large
chance deviations, and a *signed* excess comparison demotes every downward control). What
is pinned below is the narrow gate that survived that measurement, each rule from the side
that could silently break it.
"""

from __future__ import annotations

import copy

import pytest

from pipeline.insights.stats._materiality import (
    MIN_MOVEMENT_CLAIMS,
    MIN_POCKET_CLAIMS,
    MIN_POCKET_SHARE,
    TOLERANCES,
    WATCH_LINE_BUDGET,
    apply_gates,
    assess,
    family_alpha,
    graded_p,
    summarise,
)
from pipeline.insights.stats._schema import FindingSize, StatFinding


def claim(detector="level", severity="material", *, line="IP", stats=None, excess=None):
    """One candidate claim, bare enough that each test supplies only what it is about."""
    return StatFinding(
        id=f"{detector}|{line}",
        detector=detector,
        subject=line,
        measure=line,
        severity=severity,
        headline=f"{line} moved",
        statistics=dict(stats or {}),
        method="test method",
        evidence=[],
        size=None if excess is None else FindingSize(excess_claims=excess),
    )


def verdict(finding, **kwargs):
    kwargs.setdefault("alpha", WATCH_LINE_BUDGET)
    kwargs.setdefault("family_tests", 1)
    return assess(finding, **kwargs)


# ---- size ---------------------------------------------------------------------

def test_a_downward_control_is_not_demoted_for_pointing_down():
    """
    The first version of this gate compared a signed excess with a floor and demoted 12 of
    the 34 true controls, every one of them a downward planted move. Size is a magnitude;
    direction belongs to the claim, not to its size.
    """
    down = claim(stats={"ae": 0.80}, excess=-1200.0)
    up = claim(stats={"ae": 1.20}, excess=1200.0)
    assert verdict(down).passes and verdict(up).passes
    assert verdict(down).excess_claims == 1200.0


def test_a_deviation_below_its_tolerance_is_withheld_and_names_the_bar():
    finding = claim(detector="period_shift", severity="watch",
                    stats={"ratio_late_over_early": 1.02, "graded_by": "null-calibrated",
                           "p_null_calibrated": 0.0005}, excess=900.0)
    result = verdict(finding)
    assert not result.passes
    assert "size" in result.why()
    assert result.gates[0].bar.startswith(f"≥ {TOLERANCES['period_shift']:.2f}")


def test_a_thin_but_real_level_offset_still_clears_its_own_tolerance():
    """0.04 in A/E is the smallest planted control in the corpus; it must not be gated."""
    assert verdict(claim(stats={"ae": 1.04}, excess=480.0)).passes


def test_a_claim_with_no_published_excess_is_not_demoted_for_the_missing_number():
    """Declining to judge is not the same as failing: a gate must not fire on its own gap."""
    assert verdict(claim(stats={"ae": 1.30})).passes


def test_volatility_is_held_to_its_interval_not_to_claims():
    """
    Step 3's volatility claim bills no excess — a volatility finding says how a line moves,
    not that it moved. A money floor applied to it would have deleted all seven planted
    volatility controls, which is the single biggest way this layer could have failed.
    """
    finding = claim(detector="shape", severity="material",
                    stats={"shape": "volatility", "dispersion_phi": 5.2,
                           "claim_basis": "volatility", "calibrated_p": 1.0})
    result = verdict(finding, family_tests=6)
    assert result.passes and result.gates == ()


# ---- stream -------------------------------------------------------------------

def test_family_alpha_is_shidak_and_collapses_to_alpha_for_one_test():
    assert family_alpha(1) == pytest.approx(WATCH_LINE_BUDGET)
    assert family_alpha(2) == pytest.approx(1 - (1 - WATCH_LINE_BUDGET) ** 0.5)
    assert family_alpha(9) < family_alpha(3) < WATCH_LINE_BUDGET


def test_a_watch_claim_within_the_lines_own_chance_is_withheld():
    finding = claim(detector="changepoint", severity="watch",
                    stats={"ratio_shift": 1.4, "graded_by": "null-calibrated",
                           "p_null_calibrated": 0.03}, excess=600.0)
    result = verdict(finding, family_tests=6)
    assert not result.passes
    assert any(gate.name == "stream" and not gate.passes for gate in result.gates)


def test_a_material_claim_is_not_stream_gated():
    """
    Deliberate exception, and the reason is arithmetic rather than preference: correcting the
    material tier across a line's tests asks for a p the nulls cannot resolve, so the tier
    stays as the null floors set it and the fix is fewer claims per line instead.
    """
    finding = claim(detector="changepoint", severity="material",
                    stats={"ratio_shift": 1.4, "graded_by": "null-calibrated",
                           "p_null_calibrated": 0.03}, excess=600.0)
    assert verdict(finding, family_tests=6).passes


def test_an_uncalibrated_p_is_not_multiplicity_corrected():
    """A χ² p under overdispersion is not uniform under the null; correcting it would be
    arithmetic on the wrong distribution. The cell detectors take the pocket gate instead."""
    finding = claim(detector="changepoint", severity="watch",
                    stats={"ratio_shift": 1.4, "graded_by": "χ², not calibrated (thin)",
                           "p_value": 0.03}, excess=600.0)
    assert verdict(finding, family_tests=6).passes


def test_p_lookup_prefers_the_graded_number():
    finding = claim(stats={"p_value": 0.4, "p_null_calibrated": 0.0005})
    assert graded_p(finding) == 0.0005


# ---- pocket -------------------------------------------------------------------

def test_a_pocket_below_the_bar_is_withheld():
    finding = claim(detector="factor_outlier", severity="watch",
                    stats={"expected_claims": 100.0, "cohens_w": 0.3}, excess=40.0)
    result = verdict(finding, line_expected=10000.0)
    assert not result.passes
    assert "pocket share" in result.why()


def test_a_pocket_worth_re_rating_passes():
    finding = claim(detector="factor_outlier", severity="material",
                    stats={"expected_claims": 900.0}, excess=300.0)
    assert verdict(finding, line_expected=10000.0).passes


def test_a_pocket_with_no_denominator_is_passed_with_the_reason_shown():
    finding = claim(detector="hypothesis", severity="watch", stats={}, excess=None)
    result = verdict(finding)
    assert result.passes
    assert any(gate.name == "pocket" and "not judgeable" in gate.bar
               and not gate.observed.startswith("—") for gate in result.gates)


# ---- the pass itself -----------------------------------------------------------

def test_applying_the_gate_twice_changes_nothing_more():
    findings = [
        claim(stats={"ae": 1.30}, excess=900.0),
        claim(detector="period_shift", severity="watch",
              stats={"ratio_late_over_early": 1.01, "graded_by": "null-calibrated",
                     "p_null_calibrated": 0.04}, excess=500.0),
    ]
    before = copy.deepcopy(findings)
    apply_gates(findings, alpha=WATCH_LINE_BUDGET, line_expected={"IP": 5000.0})
    assert sum(1 for f in findings if f.severity == "info") == 1
    apply_gates(findings, alpha=WATCH_LINE_BUDGET, line_expected={"IP": 5000.0})
    assert [f.severity for f in findings] == [before[0].severity, "info"]


def test_a_withheld_claim_stays_on_the_page_and_says_why():
    finding = claim(detector="period_shift", severity="watch",
                    stats={"ratio_late_over_early": 1.01, "graded_by": "null-calibrated",
                           "p_null_calibrated": 0.04}, excess=500.0)
    apply_gates([finding], alpha=WATCH_LINE_BUDGET, line_expected={"IP": 5000.0})
    assert finding.severity == "info"
    assert finding.statistics["withheld_from"] == "watch"
    assert "not claimed" in finding.headline
    assert finding.statistics["materiality_effect"] == pytest.approx(0.01, abs=1e-4)
    assert "withheld" in summarise([verdict(finding, alpha=WATCH_LINE_BUDGET)])


@pytest.fixture(scope="module")
def shipped_screen():
    from evaluation._store import build_store, context
    from pipeline.insights.stats._engine import run_all

    store = build_store("data/mixed_signals_d1v1s1r1_20260921_173756")
    return run_all(context(store))


def test_the_shipped_book_publishes_what_it_withheld(shipped_screen):
    materiality = shipped_screen.materiality
    assert materiality["weighed"] > 0
    assert shipped_screen.materiality_note.startswith(f"{materiality['weighed']} claims weighed")
    assert len(materiality["withheld"]) + len(materiality["passed"]) == materiality["weighed"]
    for entry in materiality["withheld"]:
        assert any(not gate["passes"] for gate in entry["gates"]), entry


def test_the_shipped_book_keeps_every_line_it_was_right_about(shipped_screen):
    """
    The four planted controls must still be claimed. Pinned on real data rather than on the
    synthetic claims above — this is the gate's cost side.

    Two things make this sharper than "no claim on a planted line was withheld". Step 6 moved
    ownership of a line's shape claim from the probe to the card, so `changepoint|IP` is now
    evidence inside `shape|IP` and is correctly no longer a claim of its own. And a planted line
    can carry claims that are *not* its control — CI's planted volatility is not the same
    statement as a changepoint probe reading a small step on the same line, and withholding that
    false claim is the gate working. So the assertion is on the claims the scorer actually credits.
    """
    planted_lines = {"CI", "TPD", "IP", "IP Termination"}
    cell_detectors = {"factor_outlier", "hypothesis"}
    line_of = {finding.subject: finding.measure for finding in shipped_screen.findings}
    line_claims = {line_of.get(f.subject, f.subject)
                   for f in shipped_screen.findings
                   if f.severity in ("material", "watch") and f.detector not in cell_detectors}
    for line in planted_lines:
        assert line in line_claims, f"{line} is a planted control and must be claimed"
    # What the scorer credits on this book: volatility, drift, shock, recovery offset — IP's shock
    # credited by the shape card since step 6 absorbed the break probe into it. A demotion here is
    # a gate costing a control, which is the only cost that matters.
    for carrier in ("shape|CI", "shape|TPD", "shape|IP", "recovery|diagnosis"):
        finding = next(f for f in shipped_screen.findings if f.id == carrier)
        assert finding.severity in ("material", "watch"), f"{carrier} carries a planted control"
    folded = {(fold["line"], fold["detector"]): fold["into"]
              for fold in shipped_screen.ownership["folded"]}
    assert folded.get(("IP", "changepoint")) == "shape|IP"


def test_the_report_survives_a_round_trip(shipped_screen):
    from pipeline.insights.stats._schema import StatReport

    restored = StatReport.from_dict(shipped_screen.to_dict())
    assert restored.materiality == shipped_screen.materiality
    assert restored.materiality_note == shipped_screen.materiality_note
    assert "materiality gates" in restored.render_text()
