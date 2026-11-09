"""
measure_llm_run.py — time one LLM run, so the slide can promise a finish time.

The dashboard can calculate statistics and say how long that took (``runs.duration_ms``), but
nothing in the archive records how long a model call took or how many tokens it cost:
``AnalystResult`` carries ``latency_ms``, ``prompt_tokens`` and ``total_tokens`` and the
judgements table drops all three on the way to disk. So the slide cannot yet estimate a
finish time, and a number typed into a settings file is a guess that goes stale the first
time the server is busier.

This script measures the real thing. It drives the app once to build the store (pressing
Calculate, which touches no model), then calls each analyst directly through the same
``run_analyst`` the slide uses:

* **sequentially**, which is the deployed setting — ``max_workers`` defaults to 1, so the
  five analysts queue despite the runner being threaded;
* **five at once**, after clearing the in-process response cache, to show what raising
  ``INSIGHTS_LLM_WORKERS`` actually buys against this server.

It writes **nothing** to ``records/history.sqlite3``: a timing probe is not evidence about
the book, and the judgements table should not grow a row just because a script was curious.

    .venv/bin/python scripts/measure_llm_run.py
    .venv/bin/python scripts/measure_llm_run.py --thinking on     # the slow setting
"""

from __future__ import annotations

import argparse
import pathlib
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from pipeline.insights._config import load_llm_config  # noqa: E402
from pipeline.slides.slide_06_llm_recommendations import analysts as registry  # noqa: E402
from pipeline.slides.slide_06_llm_recommendations import _runner  # noqa: E402

SLIDES = {"slide_05_statistical_screen": "Statistical Screen"}


def build_store():
    """Drive the real app far enough to have a calculated store, then take it out."""
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=1500)
    at.run()
    nav = [r for r in at.radio if r.label == "Go to"][0]
    nav.set_value(SLIDES["slide_05_statistical_screen"]).run()
    for button in at.button:
        if "calculate" in (button.label or "").lower():
            button.click().run()
            break
    if at.exception:
        raise SystemExit(f"app raised: {[str(e.value)[:200] for e in at.exception]}")
    store = dict(at.session_state.data_store)
    fingerprint = str(at.session_state.get("_bundle_fingerprint") or "")
    return store, fingerprint


def timed(analyst, cfg, ledger, stats, view, caps_desc):
    started = time.perf_counter()
    result = _runner.run_analyst(analyst, cfg, ledger, stats, view, caps_desc)
    return time.perf_counter() - started, result


def report(title, pairs):
    print(f"\n{title}")
    print(f"  {'analyst':<14} {'ok':>3} {'wall':>7} {'latency':>8} {'prompt':>7} "
          f"{'total':>7} {'items':>5}  finish")
    for wall, r in pairs:
        print(f"  {r.analyst:<14} {'y' if r.ok else 'n':>3} {wall:>6.1f}s "
              f"{r.latency_ms / 1000:>7.1f}s {r.prompt_tokens:>7,} {r.total_tokens:>7,} "
              f"{len(r.recommendations):>5}  {r.finish_reason or '—'}"
              + (f"  error: {r.error[:60]}" if r.error else ""))
    walls = [w for w, _ in pairs]
    lats = [r.latency_ms / 1000 for _, r in pairs if r.latency_ms]
    tokens = sum(r.total_tokens for _, r in pairs)
    print(f"  total {sum(walls):.1f}s | median call {statistics.median(lats):.1f}s "
          f"| slowest {max(walls):.1f}s | {tokens:,} tokens")
    return sum(walls), statistics.median(lats), tokens


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--thinking", default=None, choices=[None, "on", "off"],
                        help="override the configured reasoning depth for this probe")
    args = parser.parse_args()

    print("· building the store (no model calls yet)...", flush=True)
    store, fingerprint = build_store()
    st.session_state["data_store"] = store
    st.session_state["_bundle_fingerprint"] = fingerprint
    st.session_state.setdefault("factor_scope", None)
    st.session_state.setdefault("measure_scope", None)

    cfg = load_llm_config({"thinking": args.thinking} if args.thinking else None)
    ledger = _runner.build_facts(store)
    stats = _runner.ensure_statistics(store)
    view = _runner.view_descriptor(store)
    caps, error = _runner.probe(cfg)
    caps_desc = caps.describe() if caps else f"unavailable ({error})"
    everyone = {getattr(a, "ANALYST_ID", ""): a for a in registry.discover()}
    wanted = cfg.analyst_ids()
    members = [everyone[w] for w in wanted if w in everyone]
    missing = [w for w in wanted if w not in everyone]

    print(f"· model {cfg.model if hasattr(cfg, 'model') else ''} | {caps_desc}")
    print(f"· fact sheet {len(ledger.text):,} characters | findings block "
          f"{len(stats.for_prompt(cfg.prompt_findings)):,} characters, scope "
          f"{cfg.prompt_findings!r} | analysts {', '.join(wanted) or '(none)'}"
          + (f" | missing on disk: {', '.join(missing)}" if missing else "")
          + f" | thinking {cfg.thinking} | timeout {cfg.timeout_s:.0f}s")

    print("\n· sequentially, as deployed (max_workers = 1)...", flush=True)
    serial = [timed(a, cfg, ledger, stats, view, caps_desc) for a in members]
    s_total, s_median, s_tokens = report("sequential", serial)

    with _runner._CACHE_LOCK:
        _runner._RESPONSE_CACHE.clear()
    print("\n· five at once (clearing the cache so these are real calls)...", flush=True)
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, len(members))) as pool:
        pairs = list(pool.map(lambda a: timed(a, cfg, ledger, stats, view, caps_desc), members))
    wall_all = time.perf_counter() - started
    p_total, p_median, p_tokens = report("five in parallel", pairs)
    print(f"  wall clock for the whole batch {wall_all:.1f}s")

    print("\nwhat this means for a run-count selector")
    print(f"  one run ≈ {s_total / 60:.1f} min sequentially, {wall_all / 60:.1f} min with "
          f"{len(members)} in flight")
    for n in (3, 5, 10, 25, 100):
        print(f"  {n:>3} runs: ~{s_total * n / 60:.0f} min sequential · "
              f"~{wall_all * n / 60:.0f} min parallel")
    print("  tokens measured this probe: "
          f"{s_tokens + p_tokens:,} for two runs of {len(members)} analysts")


if __name__ == "__main__":
    main()
