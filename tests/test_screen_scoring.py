"""
test_screen_scoring.py — the scorer is a measuring instrument, so it gets measured.

A scorer nobody tests is worse than no scorer: it produces a confident number that may be
an artefact of its own matching rules. These tests pin the rubric in ``evaluation`` —
strict against loose, one credit per control, the window that is merely wide — and then
hold two boundaries: the screen must never read the answer key, and scoring the shipped
bundle must reproduce the known result, so a detector regression shows up as a falling
number rather than a silent change of story.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from evaluation import (
    BundleTruth,
    Claim,
    SHAPE_DRIFT,
    SHAPE_RECOVERY,
    SHAPE_SHOCK,
    SHAPE_VOLATILITY,
    TruthUnit,
    claims_from_findings,
    load_bundle,
    score,
)
from evaluation._score import aggregate
from evaluation._store import build_store, context, years
from evaluation._truth import discover
from evaluation.score_screen import score_one

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "data" / "mixed_signals_d1v1s1r1_20260921_173756"


# ---------------------------------------------------------------------------
# The answer key
# ---------------------------------------------------------------------------

def test_the_shipped_bundles_answer_key_is_read_in_full():
    truth = load_bundle(BUNDLE)
    assert truth.usable
    assert {unit.shape for unit in truth.units} == {
        SHAPE_VOLATILITY, SHAPE_DRIFT, SHAPE_SHOCK, SHAPE_RECOVERY
    }
    assert truth.clean_lines == ("Death",), "Death was generated untouched and must read clean"
    shock = next(unit for unit in truth.units if unit.shape == SHAPE_SHOCK)
    assert (shock.line, shock.first_year, shock.last_year, shock.direction) == (
        "IP", 2020, 2022, "up"), "the window lives in the prose, so prose parsing is load-bearing"


def test_a_bundle_without_an_answer_key_is_not_scored_as_perfect(tmp_path):
    truth = load_bundle(tmp_path)
    assert not truth.usable
    result = score(truth, [])
    assert result.units == 0 and result.precision == 0.0
    assert "no answer key" in result.unusable_reason()
    assert aggregate([result])["scored"] == 0, "an unreadable bundle must not inflate the average"


def test_control_types_are_recognised_from_the_controls_dict_too(tmp_path):
    """
    Prose can be reworded; the ``controls`` keys are the contract that cannot go stale.

    A bundle whose prose the parser does not follow must still be scored, with the study
    span standing in for a window, because an unscored control would read as a missed
    detection instead of a scorer gap.
    """
    import json

    (tmp_path / "scenario_notes.json").write_text(json.dumps({
        "scenario": "s",
        "intent": {"CI": "some wording the scorer has never seen"},
        "controls": {"ci_volatility_sigma": 0.2, "tpd_drift_slope_per_year": 0.1},
        "scalars_valid_for": {"study_start": "2016-01-01", "study_end": "2025-12-31"},
    }), encoding="utf-8")
    truth = load_bundle(tmp_path)
    assert {(unit.line, unit.shape, unit.first_year) for unit in truth.units} == {
        ("CI", SHAPE_VOLATILITY, 2016), ("TPD", SHAPE_DRIFT, 2016)
    }
    assert truth.unparsed == ("CI: some wording the scorer has never seen",), \
        "the prose it could not read must still be reported"


# ---------------------------------------------------------------------------
# The matching rubric
# ---------------------------------------------------------------------------

def test_a_loose_match_is_recall_and_a_false_claim_at_once():
    truth = BundleTruth(bundle="t", units=(
        TruthUnit("CI", SHAPE_VOLATILITY, 2015, 2024),))
    claim = Claim(line="CI", shape=SHAPE_SHOCK, first_year=2015, last_year=2019,
                  severity="material", detector="period_shift", finding_id="a")
    result = score(truth, [claim])
    assert result.loose_units == 1 and result.strict_units == 0
    assert result.precision == 0.0, "pointing at the right line with the wrong story is not a hit"
    reason = result.misses[0][1]
    assert "loose" in reason and "shock" in reason and "volatility" in reason, \
        "the reason must say what was claimed against what was planted"


def test_one_control_is_credited_once_however_many_detectors_find_it():
    truth = BundleTruth(bundle="t", units=(
        TruthUnit("IP", SHAPE_SHOCK, 2020, 2022, "up"),))
    claims = [
        Claim("IP", SHAPE_SHOCK, 2020, 2022, "up", "material", detector="period_shift",
              finding_id="a"),
        Claim("IP", SHAPE_SHOCK, 2015, 2024, "up", "material", detector="level", finding_id="b"),
    ]
    result = score(truth, claims)
    assert result.strict_units == 1 and result.strict_claims == 1
    assert result.duplicates == 1, "the second claim is volume, not a second discovery"
    assert "duplicate" in result.unmatched[0][1]


def test_a_window_merely_touching_the_control_is_flagged():
    truth = BundleTruth(bundle="t", units=(
        TruthUnit("IP", SHAPE_SHOCK, 2020, 2022, "up"),))
    wide = Claim("IP", SHAPE_SHOCK, 2015, 2024, "up", "material", detector="level",
                 finding_id="a")
    result = score(truth, [wide])
    assert result.strict_units == 1, "it did find the line and the shape"
    assert result.right_dates == 0, "...but it did not find when"


def test_a_cell_claim_naming_the_thing_the_control_changed_is_credited():
    truth = BundleTruth(bundle="t", units=(
        TruthUnit("IP Termination", SHAPE_RECOVERY, 2015, 2024, "down", "Mental Health x0.7"),))
    claim = Claim("IP Termination", "cell", 2015, 2024, "down", "material",
                  detector="factor_outlier", finding_id="a", label="Diagnosis=Mental Health")
    assert score(truth, [claim]).strict_units == 1


def test_a_cell_claim_about_anything_else_cannot_substitute_for_a_shape():
    truth = BundleTruth(bundle="t", units=(
        TruthUnit("IP", SHAPE_SHOCK, 2020, 2022, "up"),))
    claim = Claim("IP", "cell", 2015, 2024, "up", "watch", detector="factor_outlier",
                  finding_id="a", label="State=NT")
    result = score(truth, [claim])
    assert result.strict_units == 0 and "cannot match a planted shape" in result.unmatched[0][1]


def test_a_claim_on_an_untouched_line_explains_itself_as_such():
    truth = BundleTruth(bundle="t", units=(), clean_lines=("Death",))
    claim = Claim("Death", "cell", 2015, 2024, "", "watch", detector="factor_outlier",
                  finding_id="a", label="Smoker Status=Smoker")
    result = score(truth, [claim])
    assert result.clean_line_claims == 1
    assert "no control planted on this line" in result.unmatched[0][1]


# ---------------------------------------------------------------------------
# Boundaries
# ---------------------------------------------------------------------------

def test_the_store_reads_the_bundle_it_was_asked_about():
    """
    The transforms locate their book through the app's config chain, not through the store.

    That is correct inside the app, where the sidebar is what tells the transforms which
    bundle to read, and quietly wrong headless: the scorer can analyse the bundle
    ``config.toml`` happens to point at while reporting the fingerprint of the one it was
    asked about. It did exactly that once, and the first corpus baseline was fiction. Claim
    counts must come from the bundle's own files, and the whole-window A/E must agree with
    what the generator measured.
    """
    import json

    import pandas as pd

    store = build_store(BUNDLE)
    rows = store["ae_by_year"]
    names = {"ci": "CI", "ip": "IP", "tpd": "TPD", "death": "Death"}
    raw = {names.get(path.name.split("_")[0], path.name.split("_")[0].upper()):
           len(pd.read_parquet(path)) for path in BUNDLE.glob("*_claims.parquet")}
    assert raw, "no claim parquet found; the guard would pass vacuously"
    for line, count in raw.items():
        counted = int(rows.loc[rows["Benefit"] == line, "ClaimCount"].sum())
        assert counted == count, f"{line}: store holds {counted} claims, bundle holds {count}"

    notes = json.loads((BUNDLE / "scenario_notes.json").read_text())
    measured = (notes.get("measured") or {}).get("incidence") or {}
    for line, stats in measured.items():
        sub = rows[rows["Benefit"] == line]
        if sub.empty or "overall_ae" not in stats:
            continue
        ours = float(sub["ClaimCount"].sum() / sub["ExpectedClaims"].sum())
        assert abs(ours - stats["overall_ae"]) < 0.02, \
            f"{line}: dashboard A/E {ours:.3f} against the generator's {stats['overall_ae']:.3f}"


def test_the_screen_never_reads_the_answer_key():
    """
    The detectors must not open what the scorer holds.

    The moment a detector can see ``scenario_notes.json`` the score stops meaning
    anything, and nothing in the runtime behaviour would ever reveal it.
    """
    forbidden = ("scenario_notes", "screen_truth")
    offenders = []
    for path in sorted((ROOT / "pipeline").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        offenders += [f"{path.relative_to(ROOT)}: {token}" for token in forbidden
                      if token in text]
    assert not offenders, "truth is scorer-side only: " + "; ".join(offenders)


def test_evaluation_never_touches_the_streamlit_runtime():
    """The scorer runs headless over a corpus; a widget import would make it a GUI tool."""
    offenders = []
    for path in sorted((ROOT / "evaluation").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "import streamlit" in text or "st.session_state" in text:
            offenders.append(str(path.relative_to(ROOT)))
    assert not offenders, "the scorer must stay runnable outside the app: " + ", ".join(offenders)


@pytest.fixture(scope="module")
def shipped_score():
    if not BUNDLE.exists():
        pytest.skip("generated bundle not present")
    return score_one(BUNDLE, "All", "No factor", include_info=False)


def test_scoring_the_shipped_bundle_reproduces_the_known_result(shipped_score):
    """
    The headline numbers, pinned.

    If a detector starts calling CI's volatility something else, or loses the IP shock, this
    moves — and it moves to a number that has to be explained, not quietly to a different story.
    It has moved deliberately four times: per-line dispersion cut the claim volume; the shape
    contest took the fourth control, which had been found as the wrong shape for as long as the
    scorer existed; step 6 retired the pooled goodness-of-fit rejections, two of them on the
    untouched line; and step 7 conditioned factor pockets on their own line, which took the
    claims left on that clean line to none.
    """
    assert shipped_score.usable
    assert shipped_score.units == 4
    assert shipped_score.strict_units == 4, "IP shock, TPD drift, the recovery control, " \
                                            "and CI's volatility now that volatility is sayable"
    assert shipped_score.loose_units == 4
    assert shipped_score.clean_line_claims == 0, \
        "Death was generated untouched and the screen finds nothing on it now"
    assert shipped_score.claim_count >= 11, "volume is the problem being measured; if this " \
                                            "falls below the step-7 floor, the rubric changed"


def test_claims_exclude_stated_nulls(shipped_score):
    """An info finding is the screen reporting a null; counting it as a claim scores honesty
    as a mistake."""
    store = build_store(BUNDLE)
    from pipeline.insights.stats import run_all
    report = run_all(context(store))
    strict, _ = claims_from_findings(report.findings, years(store), include_info=False)
    everything, _ = claims_from_findings(report.findings, years(store), include_info=True)
    assert len(strict) == shipped_score.claim_count
    assert len(everything) > len(strict)


def test_discover_only_offers_bundles_that_can_be_scored(tmp_path):
    (tmp_path / "not-a-bundle").mkdir()
    assert discover(tmp_path) == []
    (tmp_path / "book").mkdir()
    (tmp_path / "book" / "scenario_notes.json").write_text("{}", encoding="utf-8")
    assert [p.name for p in discover(tmp_path)] == ["book"]
