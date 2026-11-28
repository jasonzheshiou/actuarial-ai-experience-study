"""
test_jobs.py — the background generation job: state, recording, and no double-start.

The point of ``_jobs`` is that a sampling loop survives anything the page does, so
what gets tested here is the machinery without a page at all: a stub runner stands
in for the model, and the assertions are about the job dict the page would read —
progress lines in order, every sampling recorded with its own batch, one running
job at a time, and failures landing in the dict as an error, never as a lost thread.
"""

from __future__ import annotations

import time

import pytest

from pipeline.slides.slide_06_llm_recommendations import _jobs


class _FakeResult:
    def __init__(self, ok=True):
        self.ok = ok

    def to_dict(self):
        return {"analyst": "reading", "ok": self.ok}


@pytest.fixture()
def stubbed(monkeypatch):
    """Stub out the model call and the record write; watch what the job does."""
    recorded = []

    def fake_run_all(store, progress=None, thinking=None, *, use_cache=True):
        if progress:
            progress("fake analyst line")
        time.sleep(0.02)
        return [_FakeResult()], {"provider": "stub"}

    def fake_record(results, *, llm_cfg=None, repeat_sample=False, batch=None,
                    store=None, diag=None):
        recorded.append(batch)

    from pipeline.slides.slide_06_llm_recommendations import _render
    monkeypatch.setattr(_jobs._runner, "run_all_analysts", fake_run_all)
    monkeypatch.setattr(_render, "_record_judgement", fake_record)
    _jobs._JOBS.clear()
    yield recorded
    _jobs._JOBS.clear()


def _wait(job, limit=5.0):
    deadline = time.time() + limit
    while job["status"] == "running" and time.time() < deadline:
        time.sleep(0.02)
    return job


def test_a_job_records_every_sampling_with_its_own_batch(stubbed):
    job = _jobs.start({}, 3, "fast", signature="sig", key="k1")
    _wait(job)
    assert job["status"] == "done"
    assert job["done"] == 3
    assert job["stored"] is False          # collecting results is the page's job
    assert [r["analyst"] for r in job["results"]] == ["reading"]
    assert stubbed == ["#1", "#2", "#3"] or [b.split("#")[-1] for b in stubbed] == ["1", "2", "3"]
    text = "\n".join(job["lines"])
    for i in (1, 2, 3):
        assert f"sampling {i} of 3 running…" in text
        assert f"sampling {i} of 3 recorded" in text


def test_a_second_press_joins_the_running_job_instead_of_doubling_calls(stubbed):
    job = _jobs.start({}, 2, "fast", signature="sig", key="k2")
    again = _jobs.start({}, 9, "full", signature="other", key="k2")
    assert again is job                     # the running job is returned untouched
    _wait(job)


def test_a_failing_runner_reports_in_the_dict_not_the_void(stubbed, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("endpoint on fire")

    monkeypatch.setattr(_jobs._runner, "run_all_analysts", boom)
    job = _jobs.start({}, 1, "fast", signature="sig", key="k3")
    _wait(job)
    assert job["status"] == "error"
    assert "endpoint on fire" in "\n".join(job["lines"])


def test_start_replaces_the_previous_finished_job(stubbed):
    first = _jobs.start({}, 1, "fast", signature="sig", key="k4")
    _wait(first)
    second = _jobs.start({}, 1, "fast", signature="sig", key="k4")
    assert second is not first
    _wait(second)
    assert _jobs.get("k4") is second
