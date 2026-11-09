"""
The record (layer 6): runs, findings, conversations and decisions kept on disk.

The point of these tests is that history is *reliable* rather than merely present. Two
reviews a quarter apart will be compared against each other by a person who was not at
either one, so the things worth pinning down are: identity (which run is the previous run
of *this* view), matching (a finding is matched to the same test on the same subject, not
to a similar sentence), degradation (a record that cannot be written must not take a
screen down), and append-only behaviour (a corrected decision sits beside the old one
instead of replacing it).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from pipeline.insights import _records


class _Finding:
    """Duck-typed stand-in for StatFinding: the record never needs more than these fields."""

    def __init__(self, finding_id, detector="level", subject="IP", measure="IP",
                 severity="material", headline="IP ran above expectation.", **statistics):
        self.id = finding_id
        self.detector = detector
        self.subject = subject
        self.measure = measure
        self.severity = severity
        self.kind = "test"
        self.headline = headline
        self.method = "Poisson deviance"
        self.statistics = statistics


class _Report:
    def __init__(self, findings, tests_run=12, alpha=0.05, duration_ms=11500.0):
        self.findings = findings
        self.tests_run = tests_run
        self.alpha = alpha
        self.duration_ms = duration_ms


@pytest.fixture()
def record(tmp_path, monkeypatch):
    """A record file in a temporary directory, for the whole test."""
    config = _records.RecordsConfig(enabled=True, path=tmp_path / "history.sqlite3")
    monkeypatch.setattr(_records, "load_records_config", lambda overrides=None: config)
    monkeypatch.setattr(_records, "database_path", lambda cfg=None: config.path)
    return config.path


def _record_run(findings, *, scope="All", factor="No factor", fingerprint="bookA"):
    run_id = _records.record_run(_Report(findings), scope=scope, factor=factor,
                                 fingerprint=fingerprint, config={"confidence_level": 0.95})
    _records.record_findings(run_id, findings)
    return run_id


# --------------------------------------------------------------------- writing and reading

def test_a_run_and_its_findings_come_back_unchanged(record):
    finding = _Finding("level|IP", ae_vs_line=1.18, claims=120, expected=101.7)
    run_id = _record_run([finding])

    runs = _records.runs()
    assert [run.id for run in runs] == [run_id]
    assert runs[0].scope == "All" and runs[0].fingerprint == "bookA"
    assert runs[0].findings == 1 and runs[0].tests_run == 12

    stored = _records.findings_for(run_id)
    assert len(stored) == 1
    assert stored[0].finding_key == "level|IP"
    assert stored[0].statistics["ae_vs_line"] == pytest.approx(1.18)
    assert stored[0].headline == "IP ran above expectation."


def test_numpy_statistics_survive_the_round_trip(record):
    """
    Detectors hand over numpy scalars, and ``numpy.int64`` is not JSON-serialisable.

    Losing a finding because of its numeric type would be a silent hole in history, so the
    coercion is pinned: the value comes back equal, and as a plain Python type.
    """
    finding = _Finding("trend|TPD", ae_vs_line=np.float64(1.04), claims=np.int64(88),
                       flag=np.True_, note="x" * 400)
    run_id = _record_run([finding])

    stored = _records.findings_for(run_id)[0].statistics
    assert stored["claims"] == 88 and isinstance(stored["claims"], int)
    assert stored["ae_vs_line"] == pytest.approx(1.04)
    assert stored["flag"] is True
    assert len(stored["note"]) == 240


def test_nothing_is_recorded_when_the_layer_is_off(tmp_path, monkeypatch):
    monkeypatch.setattr(_records, "load_records_config",
                        lambda overrides=None: _records.RecordsConfig(False, tmp_path / "x.sqlite3"))
    assert _records.is_enabled() is False
    assert _records.record_run(_Report([]), scope="All", factor="x", fingerprint="b") is None
    assert _records.runs() == []
    assert _records.summary()["enabled"] is False
    assert not (tmp_path / "x.sqlite3").exists()


def test_an_unwritable_record_degrades_instead_of_raising(monkeypatch, tmp_path):
    """A read-only folder must cost history, not the screen that tried to write it."""
    blocked = tmp_path / "locked"
    blocked.mkdir()
    blocked.chmod(0o500)
    config = _records.RecordsConfig(True, blocked / "sub" / "history.sqlite3")
    monkeypatch.setattr(_records, "load_records_config", lambda overrides=None: config)
    try:
        assert _records.record_run(_Report([]), scope="All", factor="x", fingerprint="b") is None
        assert _records.runs() == []
    finally:
        blocked.chmod(0o700)


# --------------------------------------------------------------------- previous run and matching

def test_previous_run_is_the_previous_run_of_the_same_view(record):
    first = _record_run([_Finding("level|IP")])
    second = _record_run([_Finding("level|IP")])
    _record_run([_Finding("level|IP")], factor="Smoker Status")
    _record_run([_Finding("level|IP")], fingerprint="anotherBook")

    assert _records.previous_run(second).id == first
    only_run = _records.runs(factor="Smoker Status")[0]
    assert _records.previous_run(only_run.id) is None


def test_comparison_reports_what_moved_new_and_resolved(record):
    before = [_Finding("level|IP", ae_vs_line=1.18), _Finding("d50_hypothesis|CI", claims=30)]
    after = [_Finding("level|IP", ae_vs_line=1.06), _Finding("trend|TPD", ae_vs_line=1.02)]
    first = _record_run(before)
    second = _record_run(after)

    result = _records.compare_runs(second)
    assert result["prior"].id == first
    assert [item.finding_key for item in result["moved"]] == ["level|IP"]
    moved = result["moved"][0]
    assert moved.before == pytest.approx(1.18) and moved.after == pytest.approx(1.06)
    assert moved.delta == pytest.approx(-0.12)
    assert moved.pct == pytest.approx((1.06 / 1.18 - 1) * 100)
    assert [item.finding_key for item in result["new"]] == ["trend|TPD"]
    assert [item.finding_key for item in result["resolved"]] == ["d50_hypothesis|CI"]


def test_a_finding_is_only_compared_when_both_sides_have_the_number(record):
    """
    A headline that survives a rerun without a shared statistic is not comparable.

    Matching on prose would let "CI is 1.18 this year" be compared with "CI is flat";
    matching on a statistic that only one side carries would divide by nothing.
    """
    first = _record_run([_Finding("d20_changepoint|IP", some_other_number=3.0)])
    second = _record_run([_Finding("d20_changepoint|IP", ae_vs_line=1.1)])

    result = _records.compare_runs(second)
    assert result["moved"] == []
    assert result["prior"].id == first  # matched as the same test, simply not comparable


def test_comparison_prefers_the_ratio_over_a_coincidentally_shared_count(record):
    _record_run([_Finding("level|IP", claims=100, ae_vs_line=1.05)])
    second = _record_run([_Finding("level|IP", claims=140, ae_vs_line=1.06)])

    moved = _records.compare_runs(second)["moved"][0]
    assert moved.statistic == "ae_vs_line"


# --------------------------------------------------------------------- conversations and decisions

def test_a_conversation_is_recorded_with_both_sides_in_order(record):
    chat_id = _records.open_chat(fingerprint="bookA", scope="All", factor="No factor")
    _records.record_turn(chat_id, "user", "Why is IP high?")
    _records.record_turn(chat_id, "assistant", "The 2019 cohort ran above pricing.",
                         refs=["level|IP"])
    _records.record_turn(chat_id, "assistant", "  ")

    chats = _records.conversations()
    assert len(chats) == 1
    assert [turn.role for turn in chats[0]["turns"]] == ["user", "assistant"]
    assert chats[0]["turns"][1].refs == ["level|IP"]


def test_turns_written_without_a_conversation_are_dropped(record):
    """Not a failure, and not a row: a message with no conversation is an orphan."""
    _records.record_turn(None, "user", "orphan")
    _records.record_turn(0, "user", "orphan")
    assert _records.conversations() == []


def test_decisions_are_appended_and_never_replaced(record):
    run_id = _record_run([_Finding("level|IP")])
    first = _records.record_decision("Excess accepted as a definition change.", run_id)
    second = _records.record_decision("Correction: definition change only from 2020.", run_id)

    assert first and second and first != second
    stored = _records.decisions(run_id=run_id)
    assert [item.text for item in stored] == [
        "Correction: definition change only from 2020.",
        "Excess accepted as a definition change.",
    ]
    assert _records.record_decision("   ") is None


# --------------------------------------------------------------------- retrieval over the record

def test_search_finds_the_subject_it_was_asked_about(record):
    _record_run([_Finding("level|IP", subject="IP", measure="IP",
                          headline="IP ran 18% above expectation in 2019.")])
    _record_run([_Finding("level|Death", subject="Death", measure="Death",
                          headline="Death is in line with pricing.")])

    hits = _records.search("what about IP")
    assert hits and "IP" in hits[0].title
    assert _records.search("") == []
    assert _records.search("the and of") == []


def test_search_covers_decisions_and_past_questions(record):
    run_id = _record_run([_Finding("level|TPD")])
    _records.record_decision("TPD treated as a pricing change, review at renewal.", run_id)
    chat_id = _records.open_chat(fingerprint="bookA")
    _records.record_turn(chat_id, "user", "has TD changed since the last review?")

    found = " ".join(hit.kind for hit in _records.search("TPD renewal"))
    assert "decision" in found
    asked = " ".join(hit.kind for hit in _records.search("review changed since"))
    assert "asked" in asked


def test_summary_counts_what_is_actually_there(record):
    run_id = _record_run([_Finding("level|IP"), _Finding("trend|TPD")])
    _records.record_decision("note", run_id)
    counts = _records.summary()
    assert counts["runs"] == 1 and counts["findings"] == 2 and counts["decisions"] == 1


def test_the_record_file_is_a_real_sqlite_file(record):
    _record_run([_Finding("level|IP")])
    assert Path(record).exists()
    assert Path(record).read_bytes()[:16].startswith(b"SQLite format 3")
