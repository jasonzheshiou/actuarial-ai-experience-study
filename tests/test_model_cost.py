"""Tests for the model-cost record and the findings scope a prompt is given."""
import pytest

from pipeline.insights import _records
from pipeline.insights._config import load_llm_config


class _Rec:
    def __init__(self, rec_id="r1", priority=1, subject="TPD", headline="drift"):
        self.id, self.priority, self.subject, self.headline = rec_id, priority, subject, headline
        self.citations, self.unsourced, self.actions = ["trend|TPD"], [], ["check the mix"]
        self.rationale, self.confidence = "because", "high"


class _Result:
    def __init__(self, analyst="reading", ok=True, latency_ms=26_300.0, items=1,
                 prompt_tokens=16_569, total_tokens=18_020, error=""):
        self.analyst, self.ok, self.error = analyst, ok, error
        self.model, self.prompt_version = "Qwen3.8-Flash-Next", "1"
        self.latency_ms = latency_ms
        self.prompt_tokens, self.total_tokens = prompt_tokens, total_tokens
        self.max_tokens_sent, self.finish_reason = 65_536, "stop"
        self.recommendations = [_Rec()] * items


@pytest.fixture
def temp_records(tmp_path, monkeypatch):
    path = tmp_path / "history.sqlite3"
    monkeypatch.setattr(_records, "load_records_config",
                        lambda overrides=None: _records.RecordsConfig(enabled=True, path=path))
    return path


def test_schema_version_7_has_the_report_prompt_tables(temp_records):
    conn = _records.connect()
    try:
        names = {r["name"] for r in conn.execute("PRAGMA table_info(llm_calls)")}
        tables = {r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        version = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()["value"]
    finally:
        conn.close()
    assert version == str(_records.SCHEMA_VERSION) == "7"
    assert {"section_prompts", "section_drafts"} <= tables
    assert {"latency_ms", "prompt_tokens", "total_tokens", "findings_scope",
            "thinking", "repeat_sample", "raw_text", "diag"} <= names


def test_raw_replies_survive_the_session_that_ran_them(temp_records):
    """The prompt tab must rebuild from the record, not from a browser that may be gone."""
    import types
    run_id = _records.record_run(
        types.SimpleNamespace(findings=[], tests_run=12, alpha=0.05, duration_ms=1000.0),
        scope="All", factor="No factor", fingerprint="bookA")
    result = _Result(analyst="reading")
    result.raw_text = '{"recommendations": [{"headline": "drift"}]}'
    batch = _records.record_judgement(run_id, [result])
    _records.record_llm_calls(run_id, [result], batch=batch, thinking="full",
                              findings_scope="material+watch",
                              diag={"provider": "local_openai", "timeout_s": "600"})
    got = _records.last_llm_batch(fingerprint="bookA", scope="All", factor="No factor")
    assert got["batch"] == batch
    assert got["calls"][0]["raw_text"].startswith('{"recommendations"')
    assert got["diag"] == {"provider": "local_openai", "timeout_s": "600"}
    # Another view must not see this batch: the same transparency, not shared evidence.
    assert _records.last_llm_batch(fingerprint="other", scope="All",
                                   factor="No factor") == {}
    assert _records.last_llm_batch(fingerprint="bookA", scope="IP",
                                   factor="No factor") == {}


def test_calls_are_recorded_under_the_judgement_batch(temp_records):
    """A latency that cannot be joined to the answer it belongs to is not evidence."""
    results = [_Result(analyst="reading", latency_ms=26_300.0, items=3),
               _Result(analyst="limits", latency_ms=41_000.0, items=0, ok=False,
                       error="unparseable")]
    batch = _records.record_judgement(7, results)
    assert _records.record_llm_calls(7, results, batch=batch, thinking="off",
                                     findings_scope="material+watch") == batch
    calls = _records.llm_calls_for(7)
    assert [(c["analyst"], c["items"], int(c["ok"])) for c in calls] == [("reading", 3, 1),
                                                                         ("limits", 0, 0)]
    assert calls[0]["batch"] == batch and calls[0]["findings_scope"] == "material+watch"
    assert calls[0]["repeat_sample"] == 0


def test_an_estimate_needs_measured_calls_not_a_default(temp_records):
    assert _records.recent_call_latency() == {"n": 0}, "no history must not invent a number"
    _records.record_llm_calls(7, [_Result(latency_ms=20_000.0)], thinking="off",
                              findings_scope="material+watch")
    _records.record_llm_calls(7, [_Result(latency_ms=30_000.0)], thinking="off",
                              findings_scope="material+watch")
    _records.record_llm_calls(7, [_Result(latency_ms=180_000.0)], thinking="on",
                              findings_scope="material+watch")
    fast = _records.recent_call_latency(thinking="off", findings_scope="material+watch")
    assert fast["n"] == 2 and fast["median_ms"] == 30_000 and fast["slow_ms"] == 30_000
    assert fast["median_tokens"] > 0 and fast["last_created"]
    # A reasoning call must not make a fast run look slower than it will be.
    assert _records.recent_call_latency(thinking="on")["n"] == 1


def test_repeat_samples_are_marked_not_silently_pooled(temp_records):
    """Ten samples of one bundle are ten measurements of one question, not ten inspections."""
    results = [_Result()]
    batch = _records.record_judgement(9, results)
    _records.record_llm_calls(9, results, batch=batch, repeat_sample=True)
    assert _records.llm_calls_for(9)[0]["repeat_sample"] == 1


def test_disabled_records_cost_nothing_and_raise_nothing(temp_records, monkeypatch):
    monkeypatch.setattr(_records, "connect", lambda cfg=None: None)
    assert _records.record_llm_calls(1, [_Result()]) is None
    assert _records.recent_call_latency() == {"n": 0}
    assert _records.llm_calls_for(1) == []


def test_prompt_scope_narrows_the_block_without_touching_the_numbers():
    from pipeline.insights.stats._schema import StatFinding, StatReport

    def finding(key, severity, value):
        return StatFinding(id=key, detector=key, subject="TPD", measure="TPD", severity=severity,
                           headline=f"{key} headline", method="the prose", statistics={"ae": value})

    report = StatReport(key="k", scope="All", factor="", fingerprint="f", alpha=0.05,
                        dispersion_note="dispersion stays", materiality_note="gates stay",
                        findings=[finding("a", "material", 1.3), finding("b", "watch", 1.1),
                                  finding("c", "info", 0.9)])
    full, narrow, tightest = (report.for_prompt("all"), report.for_prompt("material+watch"),
                              report.for_prompt("material"))
    assert "id=a" in narrow and "id=b" in narrow and "id=c" not in narrow
    assert "id=a" in tightest and "id=b" not in tightest
    assert len(narrow) < len(full) and len(tightest) < len(narrow)
    # The notes that make a bare figure readable survive every scope, and no scope ever
    # rewrites a number: the material line is byte-identical across all three blocks.
    line = [ln for ln in full.splitlines() if ln.startswith("- id=a")][0]
    assert line in narrow and line in tightest
    assert "dispersion stays" in tightest and "gates stay" in tightest
    assert "the prose" not in full, "method text is for the human on the screen, not the model"
    assert report.for_prompt("material+watch") == report.for_prompt("material+watch")


def test_unknown_scope_widens_rather_than_silently_shrinking():
    from pipeline.insights.stats._schema import StatFinding, StatReport

    report = StatReport(key="k", scope="All", factor="", fingerprint="f", alpha=0.05,
                        findings=[StatFinding(id="a", detector="a", subject="TPD", measure="TPD",
                                              severity="info", headline="h", statistics={})])
    assert "id=a" not in report.for_prompt("material"), "info is out of a material block"
    assert "id=a" in report.for_prompt("nonsense-scope"), "a typo must not hide findings"


def test_configuration_defaults_to_one_pass_over_material_findings():
    cfg = load_llm_config({"analysts": None, "prompt_findings": None})
    assert cfg.analyst_ids() == ("reading",)
    assert cfg.prompt_findings == "material+watch"
    assert cfg.analyst_ids() != load_llm_config(
        {"analysts": "explanation, limits"}).analyst_ids()
    # The signature carries the settings, so changing either invalidates cached answers.
    assert (load_llm_config({"prompt_findings": "all"}).signature()
            != load_llm_config({"prompt_findings": "material"}).signature())


def test_the_reading_analyst_is_discovered_and_parses():
    from pipeline.slides.slide_06_llm_recommendations import analysts

    ids = [c["id"] for c in analysts.catalogue()]
    assert "reading" in ids, "the default configuration names an analyst that must exist"
    assert {"explanation", "limits", "next_steps", "priorities", "questions"} <= set(ids), \
        "retired analysts stay on disk; leaving them out of config is not deleting them"
