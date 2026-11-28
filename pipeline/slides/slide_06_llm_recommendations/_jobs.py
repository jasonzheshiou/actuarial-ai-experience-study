"""
_jobs.py — generation that survives the page that started it.

A Streamlit script run dies the moment anything reruns the page — a click, a slide
switch, a phone backgrounding the tab — and until now the sampling loop ran inside
that script run, so an interrupted press silently lost every unfinished sampling
while the finished ones stood there looking like the whole order. This module moves
the loop into a daemon thread that touches nothing Streamlit owns: no session
state, no widgets, no script context. It appends to a plain dict and writes records
through the same functions the page would have used. The page just *looks* at the
dict whenever it renders, so leaving and returning shows exactly where the run got
to — nothing to cancel, because nothing was running on the page in the first place.

One job per session key, the latest one kept; a finished job waits in the dict until
the page comes back to collect its results and toast about them, then it is marked
seen so the notification is once, not every refresh.
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any, Dict, Optional

from pipeline.insights._config import load_llm_config
from pipeline.slides.slide_06_llm_recommendations import _runner

_LOCK = threading.Lock()
_JOBS: Dict[str, dict] = {}


def key_for_session() -> str:
    """A stable id for this browser session, created once and kept in session state."""
    import streamlit as st

    key = st.session_state.get("_llm_job_key")
    if not key:
        key = uuid.uuid4().hex[:10]
        st.session_state["_llm_job_key"] = key
    return key


def get(key: str) -> Optional[dict]:
    return _JOBS.get(key)


def start(store: dict, samples: int, thinking: str, *, signature: str,
          key: str) -> dict:
    """
    Launch one generation in the background; a running job is never doubled.

    ``store`` must be the plain data-store dict (never session state): the worker
    thread may outlive the script run that started it, and anything tied to that
    run would die with it — which is the whole disease this module cures.
    """
    with _LOCK:
        current = _JOBS.get(key)
        if current is not None and current["status"] == "running":
            return current
        # Forget any older finished job, and any dead session's leftovers.
        for stale_key in [k for k, j in _JOBS.items()
                          if j["status"] != "running" or k != key][-8:]:
            _JOBS.pop(stale_key, None)
        job = {"total": int(samples), "done": 0, "answered": "", "lines": [],
               "started": time.perf_counter(), "finished": None, "status": "running",
               "thinking": thinking, "results": None, "diagnostics": None,
               "signature": signature, "stored": False, "seen": False}
        _JOBS[key] = job
    threading.Thread(target=_run, args=(store, job), daemon=True,
                     name=f"llm-generate-{key}").start()
    return job


def _log(job: dict, line: str) -> None:
    with _LOCK:
        job["lines"].append(line)


def _run(store: dict, job: dict) -> None:
    """The sampling loop, off the script thread. Touches no Streamlit object."""
    from pipeline.insights._store import RECOMMENDATIONS  # noqa: F401 - kept for clarity of intent
    from pipeline.slides.slide_06_llm_recommendations import _render

    samples, thinking = job["total"], job["thinking"]
    llm_cfg = load_llm_config({"thinking": thinking} if thinking else None)
    try:
        for index in range(samples):
            _log(job, f"sampling {index + 1} of {samples} running…")
            fresh, diag = _runner.run_all_analysts(
                store, progress=lambda line: _log(job, line), thinking=thinking,
                use_cache=(samples == 1))
            ok = sum(1 for r in fresh if r.ok)
            _render._record_judgement(
                fresh, llm_cfg=llm_cfg, store=store, diag=diag,
                batch=f"{time.strftime('%Y-%m-%dT%H:%M:%S')}#{index + 1}")
            job["answered"] = f"{ok}/{len(fresh)}"
            job["results"] = [r.to_dict() for r in fresh]
            job["diagnostics"] = diag
            job["done"] += 1
            _log(job, f"sampling {index + 1} of {samples} recorded — {ok}/{len(fresh)} "
                      f"answered in {time.perf_counter() - job['started']:,.0f} s so far")
        job["status"] = "done"
    except Exception as exc:  # noqa: BLE001 - the page reads the failure from the dict
        job["status"] = "error"
        _log(job, f"background run failed: {exc}")
    finally:
        job["finished"] = time.perf_counter()
