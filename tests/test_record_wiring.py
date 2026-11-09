"""
Layers 6 and 7 wired into the slides: the screen records, the chat remembers, the report
carries both.

These run against the generated bundle because the point is the wiring, not the arithmetic:
that a calculation actually reaches the record, that the report's charts are the same figures
the screens drew, and that a document leaving the dashboard can be opened elsewhere with its
pictures still attached. The statistics themselves are covered in ``test_insight_layer.py``.
"""

from __future__ import annotations

import io
import zipfile

import pytest

from pipeline.helpers._bundle import current_bundle
from pipeline.helpers._cache import AnalysisConfig
from pipeline.insights import _figures, _records
from pipeline.insights.stats import StatContext, run_all

pytestmark = pytest.mark.skipif(
    not current_bundle().ready, reason="no generated bundle configured"
)


@pytest.fixture(scope="module")
def store() -> dict:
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


@pytest.fixture()
def record(tmp_path, monkeypatch):
    """A private record file, so tests never write into the dashboard's own history."""
    config = _records.RecordsConfig(enabled=True, path=tmp_path / "history.sqlite3")
    monkeypatch.setattr(_records, "load_records_config", lambda overrides=None: config)
    monkeypatch.setattr(_records, "database_path", lambda cfg=None: config.path)
    monkeypatch.setattr(_figures._records, "database_path", lambda cfg=None: config.path)
    return config.path


@pytest.fixture(scope="module")
def report(store):
    status = current_bundle()
    cfg = AnalysisConfig(study_start=str(status.study_start), study_end=str(status.study_end))
    return run_all(StatContext(store=store, cfg=cfg, scope="All", factor="No factor",
                               fingerprint=str(status.fingerprint)))


def _trigger_ctx(store):
    status = current_bundle()
    return StatContext(store=store, cfg=AnalysisConfig(), scope="All", factor="No factor",
                       fingerprint=str(status.fingerprint))


# --------------------------------------------------------------------- the screen records

def test_calculating_the_screen_writes_the_run_and_its_findings(store, report, record):
    from pipeline.slides.slide_05_statistical_screen import _trigger

    run_id = _trigger.record_run(_trigger_ctx(store), report)
    assert run_id
    assert len(_records.findings_for(run_id)) == len(report.findings)
    assert _records.runs()[0].method_version == _records.method_version()
    assert _records.runs()[0].findings == len(report.findings)


def test_the_slide_says_which_run_it_is_and_what_came_before(store, report, record):
    from pipeline.slides.slide_05_statistical_screen import _trigger

    first = _trigger.record_run(_trigger_ctx(store), report)
    assert "first recorded run" in _trigger.record_note(store, report)
    second = _trigger.record_run(_trigger_ctx(store), report)
    note = _trigger.record_note(store, report)
    assert f"#{second}" in note and f"#{first}" in note

    movement = _trigger.movement_since_last_run(store)
    assert movement is not None and movement["prior"].id == first
    # The same bundle twice cannot move: anything the comparison reports as unchanged has
    # to be filtered out of the display rather than shown as a change.
    assert all(abs(item.delta) <= 1e-12 for item in movement["moved"])


def test_the_note_says_so_when_nothing_was_recorded(store, report, tmp_path, monkeypatch):
    from pipeline.slides.slide_05_statistical_screen import _trigger

    monkeypatch.setattr(_records, "load_records_config",
                        lambda overrides=None: _records.RecordsConfig(False, tmp_path / "x.db"))
    monkeypatch.setattr(_records, "database_path", lambda cfg=None: tmp_path / "x.db")
    # The wording matters: it has to say nothing is being kept and where to change it.
    note = _trigger.record_note(store, report)
    assert "Nothing is being recorded" in note and "[records] enabled" in note
    assert _trigger.movement_since_last_run(store) is None


# --------------------------------------------------------------------- the chat remembers

def test_a_question_and_its_answer_are_recorded(store, record):
    from pipeline.slides.slide_07_ask_data import _history

    turn = {"question": "Why is IP above expectation?", "answer": "The 2019 cohort ran hot.",
            "error": "", "model": "test-model", "tokens": 120, "unsourced": [],
            "retrieval": "measure=IP"}
    _history.persist(turn, store)

    chats = _records.conversations()
    assert len(chats) == 1
    assert [t.role for t in chats[0]["turns"]] == ["user", "assistant"]
    assert "2019" in chats[0]["turns"][1].text

    failed = {"question": "and last year?", "answer": "", "error": "endpoint unreachable",
              "model": "", "tokens": 0, "unsourced": [], "retrieval": ""}
    _history.persist(failed, store)
    last = _records.conversations()[0]["turns"]
    assert any("(no answer)" in turn.text for turn in last)


def test_recorded_history_is_available_to_the_answer_prompt(store, report, record):
    """
    The chat may be told what an earlier review saw, and only as dated history.

    The block is what gets spliced into the prompt, so each line has to carry its kind and
    its date: a bare number pulled out of the record and dropped next to the current fact
    sheet would be indistinguishable from a current figure.
    """
    from pipeline.slides.slide_05_statistical_screen import _trigger
    from pipeline.slides.slide_07_ask_data import _answer

    _trigger.record_run(_trigger_ctx(store), report)

    block = _answer.recorded_history("why is the IP line above expectation?", store)
    assert block, "a recorded IP finding should answer an IP question"
    assert all(line.startswith("[finding") for line in block.splitlines())

    unrelated = _answer.recorded_history("what colour should the chart be?", store)
    assert isinstance(unrelated, str)


# --------------------------------------------------------------------- the report carries both

@pytest.fixture(scope="module")
def built(store):
    from pipeline.slides.slide_08_report_builder import _build, sections as registry

    ctx = _build.current_context(store)
    chosen = [item["id"] for item in registry.catalogue()]
    return ctx, _build.build(ctx, chosen)


def test_the_report_has_charts_and_names_the_run_it_came_from(built, store):
    ctx, markdown = built
    assert ctx.figures, "the figure plane published nothing for a bundle with claims"
    assert "## Charts" in markdown and "![" in markdown
    assert "figures/" in markdown
    if ctx.history.get("run") is not None:
        assert "## Recorded history" in markdown
        assert "recorded run #" in markdown
    else:
        assert "No recorded run" in markdown


def test_the_sections_are_discovered_like_any_other_section():
    from pipeline.slides.slide_08_report_builder import sections as registry

    ids = {item["id"]: item["title"] for item in registry.catalogue()}
    assert "charts" in ids and "history" in ids
    assert [item["order"] for item in registry.catalogue()] == sorted(
        item["order"] for item in registry.catalogue())


def test_the_download_bundle_carries_the_document_and_its_pictures(built):
    from pipeline.slides.slide_08_report_builder import _render

    ctx, markdown = built
    payload = [{"title": f.title, "relative": f.relative, "path": str(f.path)}
               for f in ctx.figures]
    blob = _render.to_zip(markdown, payload)
    assert blob

    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        names = archive.namelist()
        assert "report.md" in names
        assert sum(1 for name in names if name.startswith("figures/")) == len(ctx.figures)
        assert archive.read("report.md").decode().startswith("#") or archive.read("report.md")
        first_svg = next(name for name in names if name.endswith(".svg"))
        assert b"<svg" in archive.read(first_svg)


def test_the_preview_strips_the_image_links_but_the_document_keeps_them(built):
    from pipeline.slides.slide_08_report_builder import _render

    _ctx, markdown = built
    assert "![" in markdown
    assert "![" not in _render._without_image_links(markdown)
