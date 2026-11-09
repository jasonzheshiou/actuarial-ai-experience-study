"""
test_ownership.py — one claim per line, and the exception that keeps the screen honest.

Four probes can claim the same event on one line, and the scorer credits a control once, so
three of them are counted as false claims. They fold into the shape card — except when a probe
reads a *different shape family* from the card, because the contest is wrong sometimes and the
contradicting probe is then the only correct claim on the line. Both halves are pinned here,
plus the fold's bookkeeping: nothing is deleted, and the card shows what was folded into it.
"""

from __future__ import annotations

import copy

import pytest

from pipeline.insights.stats._ownership import (
    ASPECT_FAMILY,
    CARD_FAMILY,
    apply_ownership,
    summarise,
)
from pipeline.insights.stats._schema import FindingSize, StatFinding


def finding(detector, line="CI", severity="material", *, shape=None, stats=None, excess=900.0):
    statistics = dict(stats or {})
    if shape is not None:
        statistics["shape"] = shape
    return StatFinding(
        id=f"{detector}|{line}", detector=detector, subject=line, measure=line,
        severity=severity, headline=f"{line} moved", statistics=statistics,
        method="test method", evidence=[], size=FindingSize(excess_claims=excess),
    )


def test_a_probe_reading_the_card_s_shape_folds_into_it():
    card = finding("shape", shape="drift", stats={"magnitude": 0.4})
    trend = finding("trend", stats={"slope_per_year": 0.03, "tau": 0.4})
    folds, disagreements = apply_ownership([card, trend])
    assert trend.severity == "info"
    assert trend.statistics["folded_into"] == "shape|CI"
    assert trend.statistics["withheld_from"] == "material"
    assert not disagreements
    assert len(folds) == 1


def test_a_probe_reading_a_different_shape_is_kept_and_says_so():
    """The expensive exception: the contest fitted a shock, trend found the drift, and the
    corpus shows the drift was the planted truth. Burying it would trade a false claim for a
    missed control, so both stay and both announce the contradiction."""
    card = finding("shape", shape="shock", stats={"window_first_year": 2021})
    trend = finding("trend", severity="material", stats={"total_change": 0.32})
    folds, disagreements = apply_ownership([card, trend])
    assert trend.severity == "material", "a contradicting reading is still claimed"
    assert "shape_disagreement" in trend.statistics
    assert "drift" in trend.statistics["shape_disagreement"]
    assert disagreements and "CI" in disagreements[0]
    assert not folds


def test_step_and_shock_are_one_family_because_the_contest_decides_between_them():
    card = finding("shape", shape="shock")
    changepoint = finding("changepoint", stats={"break_year": 2020})
    folds, _ = apply_ownership([card, changepoint])
    assert changepoint.severity == "info"
    assert folds[0].shape == "shock"
    assert ASPECT_FAMILY["changepoint"] == CARD_FAMILY["shock"] == "step"


def test_a_line_without_a_card_keeps_its_aspect_claim():
    """No shape claim means nothing owns the line — usually a uniform offset, which is the
    level card's own claim and the one thing the contest deliberately does not name."""
    level = finding("level", stats={"ae": 1.2})
    folds, disagreements = apply_ownership([level])
    assert level.severity == "material" and not folds and not disagreements


def test_a_card_reading_flat_does_not_own_the_line():
    """A contest verdict of flat is 'no shape', not a claim — the aspect probes stand."""
    card = finding("shape", severity="info", shape="flat")
    trend = finding("trend", stats={"total_change": 0.3})
    apply_ownership([card, trend])
    assert trend.severity == "material"


def test_the_card_shows_what_was_folded_into_it():
    card = finding("shape", shape="shock")
    changepoint = finding("changepoint", stats={"break_year": 2020, "ae_before": 0.996,
                                                "ae_after": 1.257})
    period = finding("period_shift", stats={"early_ae": 0.996, "late_ae": 1.257,
                                            "ratio_late_over_early": 1.26})
    apply_ownership([card, changepoint, period])
    assert card.statistics["folded_claims"] == 2
    evidence = card.statistics["folded_evidence"]
    assert "break 2020" in evidence, f"the year printed with a thousands separator: {evidence}"
    assert "period shift" in evidence


def test_folding_changes_nothing_more_the_second_time():
    card = finding("shape", shape="drift")
    trend = finding("trend", stats={"total_change": 0.3})
    findings = [card, trend]
    apply_ownership(findings)
    before = copy.deepcopy(findings)
    again_folds, _ = apply_ownership(findings)
    assert again_folds == []
    assert [f.severity for f in findings] == [x.severity for x in before]


def test_a_watch_probe_folds_too_and_keeps_every_figure():
    card = finding("shape", shape="drift")
    trend = finding("trend", severity="watch", stats={"total_change": 0.3})
    apply_ownership([card, trend])
    assert trend.severity == "info"
    assert trend.statistics["total_change"] == 0.3
    assert "not claimed separately" in trend.headline


def test_summarise_names_both_the_folds_and_the_contradictions():
    from pipeline.insights.stats._ownership import Fold

    fold = Fold(line="CI", detector="trend", into="shape|CI", shape="drift", reason="both read drift")
    assert "1 aspect claims folded" in summarise([fold], [])
    assert "2 lines where a probe reads a different shape" in summarise([], ["CI: a", "IP: b"])
    assert summarise([], []) == "every line's claims were already one claim"


@pytest.fixture(scope="module")
def shipped_screen():
    from evaluation._store import build_store, context
    from pipeline.insights.stats._engine import run_all

    store = build_store("data/mixed_signals_d1v1s1r1_20260921_173756")
    return run_all(context(store))


def test_the_shipped_book_makes_one_claim_per_line_per_family(shipped_screen):
    """
    No line may carry two claims that read the same shape family.

    This is the property the scorer's duplicate penalty was measuring; asserted on the screen
    itself rather than inferred from a score. Two probes reading one family where the card reads
    another are covered: the searched break owns the step claim and the midpoint split becomes
    its evidence.
    """
    seen = {}
    for item in shipped_screen.findings:
        if item.severity not in ("material", "watch"):
            continue
        # Out of scope on purpose: these claim a *slice*, not the line's shape. A factor claim
        # is about one level inside a dimension and a recovery claim about one diagnosis, and a
        # line can legitimately have several of each — the pocket gate bounds those, not this
        # rule. The cell test claims nothing at all now.
        if str(item.detector) in ("factor_outlier", "hypothesis", "recovery"):
            continue
        family = CARD_FAMILY.get(str(item.statistics.get("shape") or ""), "") \
            or ASPECT_FAMILY.get(str(item.detector), "")
        key = (item.measure, family)
        assert key not in seen, f"{key} claimed twice: {seen.get(key)} and {item.detector}"
        seen[key] = item.detector


def test_the_shipped_book_folded_the_ip_break_into_its_shock(shipped_screen):
    folded = {(f["line"], f["detector"]): f["into"] for f in shipped_screen.ownership["folded"]}
    assert folded.get(("IP", "changepoint")) == "shape|IP"
    card = next(f for f in shipped_screen.findings if f.id == "shape|IP")
    assert "break 2020" in card.statistics["folded_evidence"]
    assert any("TPD" in line for line in shipped_screen.ownership["disagreements"]), \
        "TPD's break probe reads a step where the card reads drift; that must stay visible"
