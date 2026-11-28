"""
test_insight_layer.py — the guarantees the LLM slides rest on.

Four groups, in the order that matters:

1. **The statistics are deterministic.** Same store, same config, byte-identical
   findings. A finding that could not be reproduced could not be signed off.
2. **No number reaches a model unsourced, and none comes back invented.** The ledger is
   the only window, and ``unsourced_numbers`` is what makes that checkable rather than
   aspirational.
3. **Modularity is real.** Slides discover as packages, nothing outside the insight layer
   imports it, and an offline stub provider keeps the suite network-free.
4. **Limits come from the server.** The completion cap and window are read, not assumed.

The live endpoint is exercised only with ``INSIGHTS_RUN_LIVE=1`` so CI never depends on a
box at 192.168.1.59.
"""

from __future__ import annotations

import importlib
import os
import re
from pathlib import Path

import pandas as pd
import pytest

from pipeline.helpers._bundle import current_bundle
from pipeline.helpers._cache import AnalysisConfig
from pipeline.insights import _ledger
from pipeline.insights._config import Capabilities, LLMConfig, load_llm_config
from pipeline.insights.provider import StubProvider, extract_json, get_provider
from pipeline.insights.provider._protocol import MalformedOutput
from pipeline.insights.stats import StatContext, StatReport, run_all

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(
    not current_bundle().ready, reason="no generated bundle configured"
)


@pytest.fixture(scope="module")
def store() -> dict:
    """A store like the app builds, with every transform applied once."""
    status = current_bundle()
    built = {
        "bundle_meta": {
            "ready": True,
            "fingerprint": str(status.fingerprint),
            "study_start": str(status.study_start),
            "study_end": str(status.study_end),
        },
        "bundle_dir": status.bundle_dir,
        "benefits_available": tuple(status.benefits),
    }
    from pipeline.transforms import (
        transform_00_ae, transform_01_termination, transform_02_recovery,
        transform_03_assumption,
    )
    for transform in (transform_00_ae, transform_01_termination,
                      transform_02_recovery, transform_03_assumption):
        built.update(transform.compute(built))
    return built


@pytest.fixture(scope="module")
def config() -> AnalysisConfig:
    status = current_bundle()
    return AnalysisConfig(study_start=str(status.study_start), study_end=str(status.study_end))


def _ctx(store, config, scope="All", factor="No factor") -> StatContext:
    return StatContext(store=store, cfg=config, scope=scope, factor=factor,
                       fingerprint=str(current_bundle().fingerprint))


# --------------------------------------------------------------------- 1. determinism

def test_statistics_are_reproducible(store, config):
    """Two runs over the same view must be identical, not merely similar."""
    first = run_all(_ctx(store, config))
    second = run_all(_ctx(store, config))
    assert [f.id for f in first.sorted()] == [f.id for f in second.sorted()]
    assert _same(first, second), "statistics drifted between two identical runs"
    assert first.key == second.key


def _same(first: StatReport, second: StatReport) -> bool:
    """
    Field-by-field comparison where NaN equals NaN.

    ``nan != nan`` in IEEE, so a plain dict compare would report drift where a missing
    figure was simply missing twice — which is exactly the confusion this test exists to
    rule out, so the comparison has to say what it means.
    """
    def equal(a, b) -> bool:
        if isinstance(a, float) and isinstance(b, float):
            if a != a and b != b:  # both NaN
                return True
            return a == b
        return bool(a == b)

    for left, right in zip(first.sorted(), second.sorted()):
        if left.id != right.id or left.headline != right.headline:
            return False
        if set(left.statistics) != set(right.statistics):
            return False
        if not all(equal(left.statistics[k], right.statistics[k]) for k in left.statistics):
            return False
    return True


def test_every_detector_returns_a_method(store, config):
    """A number without a stated method is not evidence."""
    report = run_all(_ctx(store, config))
    assert report.detector_errors == {}, f"detector failures: {report.detector_errors}"
    assert len(report.detector_run) >= 10
    for finding in report.findings:
        assert finding.method, f"{finding.id} has no method"
        assert finding.severity in ("info", "watch", "material")
        assert finding.headline


def test_severity_is_ordered_and_ids_unique(store, config):
    report = run_all(_ctx(store, config))
    ranks = [f.rank for f in report.sorted()]
    assert ranks == sorted(ranks, reverse=True)
    ids = [f.id for f in report.findings]
    assert len(ids) == len(set(ids)), "finding ids must be unique to be citable"


def test_scope_selection_suppresses_other_measures(store, config):
    """A view showing one benefit must not report another benefit's whole-bundle tests."""
    scoped = run_all(_ctx(store, config, scope="IP", factor="No factor"))
    subjects = " ".join(f.measure for f in scoped.findings)
    assert "Death" not in subjects, "goodness-of-fit leaked a measure outside the view"


# ------------------------------------------------------------------------ 2. sourcing

def test_ledger_only_contains_aggregates(store, config):
    """The sheet is the model's whole world; no policy-level column may leak into it."""
    ledger = _ledger.build(store, scope="All", factor="No factor", cfg=config)
    assert ledger.facts > 0
    for forbidden in ("policy_id", "date_of_birth", "claim_id", "Cause of"):
        assert forbidden.lower() not in ledger.text.lower()


def test_unsourced_numbers_detects_invention(store, config):
    ledger = _ledger.build(store, scope="All", factor="No factor", cfg=config)
    real = next(iter(sorted(ledger.numbers(), key=len, reverse=True)))
    assert _ledger.unsourced_numbers(f"The A/E was {real} as shown.", ledger) == []
    assert "9.87" in _ledger.unsourced_numbers("The A/E was 9.87 across the window.", ledger)


def test_figure_check_tolerates_ranges_and_thousands_separators(store, config):
    """
    Quoting a date range or a comma-grouped count is not invention.

    Worth pinning: the first version of the matcher read "2015-2024" as the signed number
    -2024 and "17,243" as 17 and 243, so a correct answer came back flagged. A check that
    cries wolf gets switched off by the reader, which is worse than having no check.
    """
    ledger = _ledger.build(store, scope="All", factor="No factor", cfg=config)
    prose = "IP ran at 1.1495 over 2015-2024, with 17,243 actual claims against 15,000 expected."
    assert _ledger.unsourced_numbers(prose, ledger) == []
    # A figure the model had to work out is still caught, sign or no sign.
    assert _ledger.unsourced_numbers("The gap widened by 0.0238 per year.", ledger)


def test_findings_block_omits_prose_but_keeps_figures(store, config):
    """The prompt block is numbers only; the method text stays on the screen."""
    report = run_all(_ctx(store, config))
    prompt = report.for_prompt()
    assert "method=" not in prompt
    assert len(prompt) < len(report.render_text())
    for finding in report.findings[:5]:
        assert finding.id in prompt


# ------------------------------------------------------------------- 2b. statistics

def test_chisquared_reports_extreme_rejections_honestly():
    """
    A rejection the double-precision tail can express must not arrive as 0.0.

    This is the IP result on this bundle — χ²≈8,182 on 6,215 d.f., p of about 2e-58.
    ``1 - cdf`` returns exactly 0.0 for it, and a caller applying ``p or 1.0`` then reads
    the strongest rejection available as a clean bill of health. A rejection so extreme
    that p falls below 1e-300 would legitimately underflow to zero; that is not this case
    and not the one that bit the dashboard.
    """
    from scipy import stats

    from pipeline.helpers._scoring import chi_squared_from_counts

    cells = 6216
    expected = [500.0] * cells
    observed = [525.7] * cells  # puts χ² near 8,200 on 6,215 d.f., as IP does
    result = chi_squared_from_counts(observed, expected)
    dof = result["DegreesOfFreedom"]
    assert result["ChiSquared"] > dof
    assert result["PValue"] > 0.0, "p underflowed to zero"
    assert result["PValue"] < 1e-20, f"not reported as an extreme rejection: {result['PValue']}"
    assert result["PValue"] == pytest.approx(stats.chi2.sf(result["ChiSquared"], dof), rel=1e-9)
    assert 1.0 - stats.chi2.cdf(result["ChiSquared"], dof) == 0.0, (
        "the discarded formula is no longer underflowing here; revisit the rationale, not the fix"
    )

    matching = chi_squared_from_counts([500.0] * cells, [500.0] * cells)
    assert matching["PValue"] == pytest.approx(1.0, abs=1e-6)


def test_hypothesis_detector_does_not_read_zero_p_as_consent(store, config):
    """0.0 is falsy in Python; a p-value of zero must not fall back to a default of 1."""
    from pipeline.insights.stats import d50_hypothesis

    value = d50_hypothesis._value(pd.DataFrame([{"PValue": 0.0}]).iloc[0], "PValue", 1.0)
    assert value == 0.0
    absent = d50_hypothesis._value(pd.DataFrame([{"PValue": None}]).iloc[0], "PValue", 1.0)
    assert absent == 1.0


def test_small_integers_are_not_treated_as_measurements(store, config):
    ledger = _ledger.build(store, scope="All", factor="No factor", cfg=config)
    assert _ledger.unsourced_numbers("Two things stand out here.", ledger) == []


# ----------------------------------------------------------------------- 3. modularity

def test_new_slides_are_discovered_as_packages():
    """The folder-per-slide form must carry the same contract as a flat module."""
    for name, order in (("slide_05_statistical_screen", 50),
                        ("slide_06_llm_recommendations", 60),
                        ("slide_07_ask_data", 70),
                        ("slide_08_report_builder", 80)):
        module = importlib.import_module(f"pipeline.slides.{name}")
        assert module.ORDER == order
        assert isinstance(module.LABEL, str) and module.LABEL
        assert callable(module.render)


_IMPORT_RE = re.compile(r"^\s*(from|import)\s+pipeline\.insights", re.MULTILINE)

def test_pipeline_never_imports_the_insight_layer():
    """
    The dependency runs one way only.

    If a transform or a data slide ever imported the insight layer, deleting it would no
    longer be a local change — which is the entire property this layout is built on.
    """
    offenders = []
    for path in sorted((ROOT / "pipeline" / "helpers").rglob("*.py")):
        if path.name.startswith("_") and path.parent.name == "insights":
            continue
        if "insights" in path.parts:
            continue
        if _IMPORT_RE.search(path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(ROOT)))
    for folder in ("transforms", "loaders"):
        for path in sorted((ROOT / "pipeline" / folder).rglob("*.py")):
            if _IMPORT_RE.search(path.read_text(encoding="utf-8")):
                offenders.append(str(path.relative_to(ROOT)))
    for path in sorted((ROOT / "pipeline" / "slides").glob("slide_0[1-4]*.py")):
        if _IMPORT_RE.search(path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(ROOT)))
    assert not offenders, f"backflow imports: {offenders}"


def test_analysts_and_sections_are_discoverable():
    from pipeline.slides.slide_06_llm_recommendations import analysts
    from pipeline.slides.slide_08_report_builder import sections

    assert len(analysts.catalogue()) >= 5
    assert len(sections.catalogue()) >= 5
    for item in analysts.catalogue():
        assert item["version"], f"analyst {item['id']} needs a PROMPT_VERSION for cache keying"


def test_stub_provider_round_trips_json_without_network():
    provider = StubProvider(load_llm_config())
    parsed = provider.complete_json("sys", 'Reply with {"recommendations": [{"id": "x"}]}')
    assert parsed == {"recommendations": [{"id": "x"}]}


def test_extract_json_handles_fences_and_prose():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here you go: {"a": [1, 2]} hope that helps') == {"a": [1, 2]}
    with pytest.raises(MalformedOutput):
        extract_json("no json here at all")


def test_report_build_is_self_contained(store, config):
    """A report must not depend on the recommendations slide having been visited."""
    from pipeline.slides.slide_08_report_builder import _build

    context = _build.current_context(store, include_advice=False)
    markdown = _build.build(context, [])
    assert "Experience investigation" in markdown
    assert "methods and provenance" in markdown.lower()
    # A good actuarial report opens by saying what it is for and what it is not:
    # purpose, audience, in-scope, data basis — stated by the chassis, not the model.
    assert "## Purpose and basis" in markdown
    assert "not a valuation" in markdown and "aggregate fact sheet" in markdown
    # Data and Methodology are chassis sections: A/E calculation, the statistical
    # models, how the model was fed, and how a human signed its words.
    assert "## Data" in markdown and "## Methodology" in markdown
    assert "cell by cell" in markdown and "Theil–Sen" in markdown
    prompted = _build.build_prompted(
        context, [{"id": "executive_summary", "title": "1. Executive summary",
                   "body": "Lead.", "provenance": ""},
                  {"id": "overall_experience", "title": "2. Overall experience",
                   "body": "Body.", "provenance": ""}], [])
    assert (prompted.index("## 1. Executive summary") < prompted.index("## Data")
            < prompted.index("## Methodology") < prompted.index("## 2. Overall experience"))
    # The contract changed once a reviewer could file model consensus claims in the
    # knowledge base: those claims belong with the advice half and enter even an
    # advice-less build — the house rule is not "never any model prose" but "model
    # prose never appears without the in-document Machine-generated warning".
    if "Machine-generated" in markdown:
        assert "not independently verified" in markdown
        assert "curated by the reviewer" in markdown


# -------------------------------------------------------------------------- 4. limits

def test_limits_are_clamped_to_the_server_cap():
    caps = Capabilities(model="test", context_length=262144, max_tokens_cap=65536)
    cfg = LLMConfig(max_tokens="cap", context_length="auto")
    assert cfg.resolved_max_tokens(caps) == 65536
    assert cfg.resolved_context(caps) == 262144

    over = LLMConfig(max_tokens=999999)
    assert over.resolved_max_tokens(caps) == 65536, "over-cap requests are rejected by policy"

    tiny_prompt = LLMConfig(max_tokens="cap", context_length=1000)
    assert tiny_prompt.completion_allowance(prompt_chars=24_000, caps=caps) >= 256


def test_llm_config_precedence_and_defaults():
    os.environ["INSIGHTS_LLM_BASE_URL"] = "http://example.test:1"
    try:
        cfg = load_llm_config()
        assert cfg.base_url == "http://example.test:1"
    finally:
        del os.environ["INSIGHTS_LLM_BASE_URL"]
    assert load_llm_config().base_url  # falls back to config.toml or default


@pytest.mark.skipif(not os.environ.get("INSIGHTS_RUN_LIVE"),
                    reason="set INSIGHTS_RUN_LIVE=1 to exercise the real endpoint")
def test_live_endpoint_answers_in_json(store, config):
    """One real call, one real recommendation, end to end."""
    from pipeline.insights.provider import probe

    cfg = load_llm_config()
    caps, error = probe(cfg)
    assert error is None, f"endpoint unreachable: {error}"

    provider = get_provider(cfg)
    reply = provider.complete_json(
        "Reply with only JSON.",
        'Give {"n": 6*7}.',
    )
    assert reply.get("n") == 42
    assert caps is not None and caps.max_tokens_cap > 0


# ---------------------------------------------------------------------------
# 5. Calibration and self-consistency
#
# This group exists because of a specific failure: ``st.slider("Confidence level",
# 0.90, 0.99, 0.01)`` passed 0.01 as the *initial value* rather than the step, so the app
# ran at a 1% confidence level. z became 0.0125, every Byar interval collapsed onto its
# own point estimate, α came out as 0.99, and findings were labelled "adverse at the 1%
# level" beside a p-value of 0.94. Nothing raised. Each test below is one of the ways that
# class of mistake can be made impossible rather than merely noticed.
# ---------------------------------------------------------------------------

def test_sidebar_numeric_widgets_are_fully_named_and_in_range():
    """
    Every numeric sidebar widget passes its bounds by name and starts inside them.

    ``st.slider(label, a, b, c)`` binds a=min, b=max, c=value — so an intended step
    silently becomes the default. Streamlit then coerces an out-of-range value instead of
    refusing it. The only fix that holds is to forbid positional bounds and to assert the
    default lies within the stated bounds.
    """
    import ast

    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    checked = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr in ("slider", "number_input")):
            continue
        if not (isinstance(func.value, ast.Name) and func.value.id == "st"):
            continue
        assert len(node.args) <= 1, (
            f"{func.attr} at line {node.lineno} passes positional bounds; use min_value=, "
            "max_value=, value=, step= so the third argument cannot become the default"
        )
        keywords = {keyword.arg: keyword.value for keyword in node.keywords}
        needed = {"min_value", "max_value", "value", "key"}
        missing = needed - set(keywords)
        assert not missing, f"{func.attr} at line {node.lineno} is missing {sorted(missing)}"
        try:
            low = float(ast.literal_eval(keywords["min_value"]))
            high = float(ast.literal_eval(keywords["max_value"]))
            default = float(ast.literal_eval(keywords["value"]))
        except (ValueError, TypeError, SyntaxError):
            # Defaults sourced from DEFAULTS are checked by the guard test below.
            checked += 1
            continue
        assert low <= default <= high, (
            f"{func.attr} at line {node.lineno} defaults to {default}, outside [{low}, {high}]"
        )
        checked += 1
    assert checked >= 3, "expected three numeric widgets in the sidebar; did the panel change?"


def test_confidence_level_is_guarded_at_the_boundary():
    """A confidence level is a probability above 0.5, and is clamped if it is not."""
    from pipeline.helpers._cache import validate_confidence_level

    assert validate_confidence_level(0.95) == 0.95
    assert validate_confidence_level(0.01) == 0.50      # the shipped misconfiguration
    assert validate_confidence_level("0.99") == 0.99
    assert validate_confidence_level(None) == 0.95      # falls back, never crashes
    assert validate_confidence_level(float("nan")) == 0.95

    config = AnalysisConfig.from_store({"confidence_level": 0.01})
    assert config.confidence_level == 0.50


def test_alpha_is_derived_once_and_matches_the_interval_level():
    from pipeline.insights.stats._stats import alpha_for, material_level

    assert alpha_for(0.95) == pytest.approx(0.05)
    assert alpha_for(0.01) == pytest.approx(0.50)       # guarded, not inverted
    assert material_level(0.05) == pytest.approx(0.005)


def test_degenerate_interval_is_detected(store):
    """
    The interval must widen as evidence gets thinner, and the two checks must agree.

    At 0.01 "confidence" the interval on 5,005 claims came out ±0.025%, which excluded
    parity for any nonzero deviation. Either bound on its own is a plausibility check;
    together they mean a collapsed interval cannot pass unnoticed.
    """
    from pipeline.helpers._scoring import oe_table_with_ci
    from pipeline.insights.stats._stats import interval_agrees_with_test, one_sample_test

    broken = oe_table_with_ci([5005.0], [5000.0], 0.01).iloc[0]
    honest = oe_table_with_ci([5005.0], [5000.0], 0.95).iloc[0]
    broken_width = float(broken["UpperCI"]) - float(broken["LowerCI"])
    honest_width = float(honest["UpperCI"]) - float(honest["LowerCI"])
    assert honest_width > 20 * broken_width, "interval did not respond to the level it was asked for"

    _, p_value = one_sample_test(5005.0, 5000.0)
    assert p_value > 0.05, "fixture drift: this case is meant to be a clear non-rejection"
    assert interval_agrees_with_test(honest["LowerCI"], honest["UpperCI"], p_value, 0.05) is True
    assert interval_agrees_with_test(broken["LowerCI"], broken["UpperCI"], p_value, 0.05) is False


def test_report_key_covers_every_setting_that_moves_a_finding(store):
    """
    Changing any analysis setting must invalidate a stored report.

    The key used to carry only the bundle, the study window and the view, so a moved
    significance slider left the previous findings passing the freshness check and being
    shown under a success banner, with the frames repriced underneath them.
    """
    from pipeline.insights.stats._engine import report_key

    base = _ctx(store, config=AnalysisConfig.from_store(store))
    fields = {
        "confidence_level": 0.99,
        "full_credibility_threshold": 2000.0,
        "min_cohort_size": 60.0,
        "scale_factor": 100.0,
        "numerator_basis": "accepted",
    }
    for field, value in fields.items():
        moved = AnalysisConfig.from_store({**{k: getattr(base.cfg, k) for k in fields}, field: value})
        candidate = _ctx(store, moved, scope=base.scope, factor=base.factor)
        assert report_key(candidate) != report_key(base), f"{field} does not invalidate the report key"


def test_finding_round_trip_carries_evidence_size_and_kind(store, config):
    """A stored finding must survive the session artifact whole, or the export lies."""
    from pipeline.insights.stats._schema import (
        KIND_DESCRIPTIVE, EvidenceDetail, FindingSize, StatFinding,
    )

    finding = StatFinding(
        id="round|trip", detector="round", subject="s", measure="Death", severity="watch",
        headline="x", statistics={"a": 1.0}, kind=KIND_DESCRIPTIVE, what_it_tests="why?",
        tests_run=7, cross_check=False,
        detail=EvidenceDetail(source="ae_by_year", columns=[{"key": "year", "label": "Year"}],
                              rows=[{"year": 2015}], rows_total=3, plot={"kind": "series", "x": "year"}),
        size=FindingSize(excess_claims=12.0, exposure=99.0, exposure_unit="disabled claim-years"),
    )
    report = StatReport(findings=[finding], alpha=0.05, confidence_level=0.95, tests_run=7)
    restored = StatReport.from_dict(__import__("json").loads(report.to_json()))
    assert restored.findings[0].detail.rows == [{"year": 2015}]
    assert restored.findings[0].detail.rows_total == 3
    assert restored.findings[0].detail.truncated is True
    assert restored.findings[0].size.exposure_unit == "disabled claim-years"
    assert restored.findings[0].kind == KIND_DESCRIPTIVE
    assert restored.findings[0].cross_check is False
    assert restored.findings[0].what_it_tests == "why?"
    assert restored.alpha == 0.05


def test_export_contains_no_bare_nan_tokens(store, config):
    """NaN is not valid JSON; one of them breaks the download button for the whole file."""
    report = run_all(_ctx(store, config))
    assert "NaN" not in report.to_json()


def test_every_finding_explains_what_it_asked(store, config):
    """No finding may arrive without a plain-English statement of its own question."""
    report = run_all(_ctx(store, config))
    assert report.findings, "no findings at all; the rest of this test proves nothing"
    silent = [f.id for f in report.findings if not f.what_it_tests]
    assert not silent, f"findings with no WHAT_IT_TESTS: {silent}"
    unknown = [f.id for f in report.findings if f.kind not in ("test", "descriptive", "caveat")]
    assert not unknown, f"findings with an unrecognised kind: {unknown}"


def test_evidence_pointers_name_real_frames(store, config):
    """
    An ``evidence`` entry must name a frame that exists, and that the detector read.

    The field used to be decorative — pointers to frames nothing opened, printed as text
    the reviewer was told to go and check.
    """
    report = run_all(_ctx(store, config))
    missing = {
        f"{f.id}: {ref}" for f in report.findings for ref in f.evidence
        if str(ref).partition(":")[0] not in store
    }
    assert not missing, f"evidence pointers to non-existent frames: {sorted(missing)}"


def test_evidence_payloads_are_bounded_and_plot_ready(store, config):
    """Rows are capped, truncation is declared, and every plot spec names real columns."""
    from pipeline.insights.stats._schema import MAX_EVIDENCE_ROWS, PLOT_KINDS

    report = run_all(_ctx(store, config))
    plotted = 0
    for finding in report.findings:
        detail = finding.detail
        if detail is None:
            continue
        assert len(detail.rows) <= MAX_EVIDENCE_ROWS, f"{finding.id} dumps {len(detail.rows)} rows"
        assert detail.rows_total >= len(detail.rows), f"{finding.id} misreports its row count"
        if detail.rows:
            keys = set(detail.rows[0])
            assert all(column["key"] in keys for column in detail.columns), \
                f"{finding.id} declares columns that are not in its rows"
        if detail.plot:
            plotted += 1
            assert detail.plot.get("kind") in PLOT_KINDS, f"{finding.id} has an unknown plot kind"
            for role in ("x",):
                column = detail.plot.get(role)
                if column and detail.rows:
                    assert column in keys, f"{finding.id} plots on a column it did not emit"
    assert plotted, "no finding carries a chart; the evidence layer is not wired up"


def test_a_stated_alpha_accompanies_every_p_value(store, config):
    """A p-value without its α is a number with no verdict attached."""
    report = run_all(_ctx(store, config))
    unanchored = [
        f.id for f in report.findings
        if any(key.endswith("p_value") or key.startswith("p_vs") for key in f.statistics)
        and f.statistics.get("alpha") is None and f.statistics.get("alpha_used") is None
    ]
    assert not unanchored, f"p-values shown without α: {unanchored}"


def test_material_findings_clear_the_threshold_they_claim(store, config):
    """
    Severity must follow the numbers printed beside it.

    The headline is allowed to be prose; it is not allowed to contradict its own
    statistics. A tested finding may only be MATERIAL below α/10, and anything labelled
    MATERIAL while its own p-value sits above α is a calibration bug, not a finding.

    "Its own p-value" used to mean the analytic one. It now means the p the verdict was
    actually graded by — the null-calibrated one where a detector publishes it — because that
    is the standard the screen holds itself to, and it can be stricter than a χ² (a searched
    break) or slightly kinder (a rank test on ten points). Checking the analytic figure
    instead would fail findings that cleared a harder measured bar for being measured, which
    is the opposite of what this test is for.
    """
    report = run_all(_ctx(store, config))
    alpha = report.alpha
    offenders = []
    for finding in report.findings:
        if finding.kind != "test":
            continue
        p_value = next(
            (finding.statistics[key] for key in
             ("p_null_calibrated", "calibrated_p", "p_value", "mann_kendall_p", "p_vs_parity")
             if isinstance(finding.statistics.get(key), (int, float))),
            None,
        )
        if str(finding.statistics.get("claim_basis")) == "volatility":
            # A volatility claim is not graded by a p at all: it says the line's years
            # scatter more than counting error allows, and the standard for that is the
            # dispersion interval, so that is what gets checked here. Its contest p belongs
            # to the question "does this line have a shape", which it answered no.
            lower = finding.statistics.get("dispersion_phi_lower")
            if finding.severity == "material" and not float(lower or 1.0) >= 2.0:
                offenders.append(
                    f"{finding.id}: material volatility at φ lower bound {lower}")
            continue
        if p_value is None:
            continue
        if finding.severity == "material" and not p_value < alpha / 10.0:
            offenders.append(
                f"{finding.id}: material at graded p={p_value} (α/10={alpha / 10:g})")
        if finding.severity in ("material", "watch") and finding.cross_check is False:
            offenders.append(f"{finding.id}: claims {finding.severity} while its checks disagree")
    assert not offenders, "severity does not follow the statistics: " + "; ".join(offenders)


@pytest.mark.parametrize("kind", ["series", "step", "bars", "pareto", "interval", "composition", "scatter"])
def test_the_evidence_drawer_draws_every_declared_plot_kind(kind):
    """
    One drawer, every declared spec, no exceptions.

    The detectors emit a small declarative plot spec instead of figures so eleven charts
    cannot drift into eleven styles. That only pays off if the drawer actually implements
    the whole vocabulary, including the optional keys — a spec the drawer silently ignores
    would show a finding with no picture and no explanation.
    """
    from pipeline.slides.slide_05_statistical_screen._render_evidence import _build
    from pipeline.insights.stats._schema import EvidenceDetail

    rows = [
        {"x": 2015 + index, "y": 0.95 + 0.02 * index, "low": 0.9 + 0.02 * index,
         "high": 1.0 + 0.02 * index, "fit": 1.0, "cum": 0.2 * (index + 1),
         "a": 10 + index, "b": 3, "c": 1}
        for index in range(5)
    ]
    columns = [{"key": key, "label": key.upper()} for key in rows[0]]
    spec = {
        "kind": kind, "x": "x", "y": {"key": "y", "label": "A/E"},
        "y2": {"key": "fit", "label": "fitted"}, "band": {"lower": "low", "upper": "high"},
        "reference_y": 1.0, "markers": [{"x": 2017, "label": "break"}],
        "segments": [{"y": 1.02, "from_x": 2015, "to_x": 2017, "label": "before"}],
        "cumulative": "cum", "parts": [{"key": "a", "label": "on table"},
                                       {"key": "b", "label": "clamped"}],
        "y_unit": "A/E",
    }
    figure = _build(EvidenceDetail(columns=columns, rows=rows, plot=spec), "#c0392b")
    assert figure is not None, f"{kind} drew nothing"
    assert figure.data, f"{kind} produced an empty figure"


def test_the_evidence_drawer_refuses_invented_plot_kinds():
    """A kind outside the declared vocabulary draws nothing rather than something wrong."""
    from pipeline.slides.slide_05_statistical_screen._render_evidence import _build
    from pipeline.insights.stats._schema import PLOT_KINDS, EvidenceDetail

    assert "histogram" not in PLOT_KINDS
    assert _build(EvidenceDetail(rows=[{"x": 1}], plot={"kind": "histogram", "x": "x"}), "#000") is None
    assert _build(EvidenceDetail(rows=[], plot={"kind": "series", "x": "x"}), "#000") is None


def test_pareto_axes_stay_readable_with_long_level_names():
    """
    Factor-level names like ``"Distribution Channel=Super Default"`` cannot be printed
    flat across a 10-inch chart: the live concentration chart printed all 28 on top of
    each other. Tilted, truncated to fit, and never with more ticks than the axis can
    show — the full name lives in the hover.
    """
    from pipeline.slides.slide_05_statistical_screen._render_evidence import _build
    from pipeline.insights.stats._schema import EvidenceDetail

    def drawn(labels):
        rows = [{"level": label, "excess": 100 - i, "share": 0.05 * (i + 1)}
                for i, label in enumerate(labels)]
        figure = _build(EvidenceDetail(rows=rows, plot={
            "kind": "pareto", "x": "level", "x_label": "Factor level",
            "y": {"key": "excess", "label": "Excess claims"},
            "cumulative": "share", "y_unit": "excess claims"}), "#c0392b")
        return figure, figure.to_plotly_json()["layout"]["xaxis"]

    long_labels = [f"Distribution Channel=Super Default {i}" for i in range(28)]
    _, axis = drawn(long_labels)
    assert axis["tickangle"] == -45
    assert axis["tickmode"] == "array"
    assert all(len(str(text)) <= 16 for text in axis["ticktext"])
    assert any(str(text).endswith("…") for text in axis["ticktext"])
    # Every bar still has its tick — truncation, not omission.
    assert len(axis["tickvals"]) == 28

    # A crowded axis takes the labels back rather than squeezing them: past 80
    # categories the hover carries the names, and the ticks are left to plotly.
    _, axis = drawn([f"Age {i} · Male · Occ Hazardous · 2018" for i in range(90)])
    assert axis.get("tickmode") != "array"
    assert axis["tickangle"] == -45
