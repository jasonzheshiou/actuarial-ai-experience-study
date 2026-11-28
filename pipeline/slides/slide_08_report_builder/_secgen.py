"""
_secgen.py — section generation that survives the page that started it.

Same disease as the recommendations slide, same cure: a Streamlit script run dies
on any rerun, so a section's minutes of model thinking cannot live inside one. Each
Generate press launches a daemon thread that touches no Streamlit object; the worker
asks the *chat's own* answer machinery (per-question retrieval of the calculated
facts, figure checking, truncation detection) and writes the result straight into
the record as the section's draft. The page only ever *reads* — job state from a
plain dict, text from the record — so leaving the tab, reloading, or even a service
restart after a draft lands costs nothing.

One running section per bundle at a time: the local endpoint answers one request at
a time anyway, so queueing two would double the wait and teach nothing.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional

from pipeline.insights import _records
from pipeline.slides.slide_08_report_builder import _prompts

_LOCK = threading.Lock()
_JOBS: Dict[str, Dict[str, Any]] = {}


def running(scope_key: str) -> Optional[Dict[str, Any]]:
    """The running job for this bundle, if any — checked before starting another."""
    with _LOCK:
        for job in _JOBS.values():
            if job["scope"] == scope_key and job["status"] == "running":
                return job
    return None


def job_for(scope_key: str, section_id: str) -> Optional[Dict[str, Any]]:
    key = f"{scope_key}|{section_id}"
    return _JOBS.get(key)


def start(store: dict, scope_key: str, section: Dict[str, Any], *,
          cfg_sha_value: str, thinking: str, cascade: bool = False) -> Dict[str, Any]:
    """
    Launch generation of one section's text. Returns the job (a running job for the
    same section is joined, never doubled). With ``cascade`` the worker queues the
    next missing section itself when it finishes — the chain lives on the worker,
    because a page parked in a background tab gets its timers throttled and a
    page-side queue would stall the moment nobody is watching it.
    """
    key = f"{scope_key}|{section['section_id']}"
    with _LOCK:
        current = _JOBS.get(key)
        if current is not None and current["status"] == "running":
            return current
        for stale in [k for k, j in _JOBS.items()
                      if j["status"] != "running" and k != key][-8:]:
            _JOBS.pop(stale, None)
        job = {"scope": scope_key, "section_id": section["section_id"],
               "title": section["title"], "prompt": section["prompt"],
               "prompt_sha": _prompts.prompt_sha(section["title"], section["prompt"]),
               "cfg_sha": cfg_sha_value, "thinking": thinking, "cascade": cascade,
               "status": "running", "started": time.perf_counter(),
               "finished": None, "error": "", "note": "", "seen": False}
        _JOBS[key] = job
    threading.Thread(target=_run, args=(store, job), daemon=True,
                     name=f"section-gen-{job['section_id']}").start()
    return job


def _curated_block(scope_key: str) -> str:
    """
    The reviewer's curated insights for this book, as a labelled evidence block.

    The deep-dive prompt writes ONLY from these, so they must reach the model as
    evidence it may quote — through ``extra_evidence``, which also puts their
    figures in the number-check ledger. An empty knowledge base is an honest empty
    block: the section then says nothing is curated, rather than inventing insight.
    """
    from pipeline.insights import _knowledge

    sel = _knowledge.selection(scope_key)
    if not sel or not sel.entries:
        return ""
    lines = []
    for entry in sel.entries:
        cites = f" — calculated figures it cites: {entry.matches}" if entry.matches else ""
        lines.append(f"- {entry.icon} {entry.kind} insight on {entry.subject or entry.ref}: "
                     f"{entry.headline}{cites}. Recorded {entry.created[:10]}.")
    return "\n".join(lines)


def _run(store: dict, job: Dict[str, Any]) -> None:
    """Generate one section off the script thread; the draft write is the *point*."""
    from pipeline.slides.slide_07_ask_data import _answer

    try:
        result = _answer.answer_question(job["prompt"], store, thinking=job["thinking"],
                                         extra_evidence=_curated_block(job["scope"]))
        if not result.ok:
            job["status"] = "error"
            job["error"] = result.error or "the model did not answer"
        else:
            _records.save_section_draft(
                job["scope"], job["section_id"],
                prompt_sha=job["prompt_sha"], cfg_sha=job["cfg_sha"],
                body=result.text,
                diag={"model": result.model, "tokens": result.total_tokens,
                      "retrieval": result.explanation,
                      "checked": "clean" if not result.unsourced else
                                 "flagged: " + ", ".join(result.unsourced[:6]),
                      "truncated": "yes" if result.truncated else "no",
                      "thinking": job["thinking"]})
            job["status"] = "done"
            job["note"] = f"{result.total_tokens:,} tokens"
    except Exception as exc:  # noqa: BLE001 - the page reads the failure from the dict
        job["status"] = "error"
        job["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        job["finished"] = time.perf_counter()

    if job.get("cascade") and job["status"] == "done":
        # The chain continues from the worker: same scope, same settings, one-at-a-
        # time by construction (this runs before any new page press could race it).
        nxt = _next_missing(job)
        if nxt is not None:
            start(store, job["scope"], nxt, cfg_sha_value=job["cfg_sha"],
                  thinking=job["thinking"], cascade=True)


def _next_missing(job: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """First included section whose draft is missing or stale under this job's settings."""
    for section in _prompts.catalog(job["scope"]):
        if not section["included"]:
            continue
        draft = _records.load_section_draft(job["scope"], section["section_id"])
        if _prompts.draft_state(section, draft, cfg_sha_value=job["cfg_sha"]) != "current":
            return section
    return None


def elapsed(job: Dict[str, Any]) -> float:
    end = job["finished"] if job["finished"] is not None else time.perf_counter()
    return end - job["started"]
