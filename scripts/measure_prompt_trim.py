"""
measure_prompt_trim.py — does a smaller statistics block make a run cheaper, and cheaper-meaningfully?

Two separate levers on the cost of one run, measured rather than assumed:

* **the findings block.** Every detector output goes into the prompt, including 47 `info`
  findings — the negative results and the per-factor detail. They are 74% of the block, so
  the model is charged about 22k prompt tokens mostly for "nothing found here". The engine
  already knows which findings are material, so narrowing the block to what is material is
  a prompt change, not a statistics change: no number is edited, fewer are shown.
* **the analyst count.** Across the seven recorded runs `priorities` never said anything
  another analyst did not say, so its 28 seconds buy nothing.

What matters is whether the trimmed run still produces the same *claims*. The check is the
one the whole feature uses: do the same keyword concepts come back. A trim that halves the
time and loses the mix-shift instruction is not a win, it is a different product.

Nothing is written to ``records/history.sqlite3``.

    .venv/bin/python scripts/measure_prompt_trim.py
"""

from __future__ import annotations

import pathlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))

import warnings  # noqa: E402
warnings.filterwarnings("ignore")

import mockups_claim_frequency as mock  # noqa: E402
from measure_llm_run import build_store  # noqa: E402
from pipeline.insights.stats._schema import StatReport, _num  # noqa: E402
from pipeline.insights._config import load_llm_config  # noqa: E402
from pipeline.slides.slide_06_llm_recommendations import _runner, analysts as registry  # noqa: E402


def line_of(f) -> str:
    stats = ", ".join(f"{k}={_num(v)}" for k, v in f.statistics.items())
    return (f"- id={f.id} kind={f.kind} severity={f.severity} subject={f.subject} "
            f"headline={f.headline}" + (f" | {stats}" if stats else ""))


def variants(stats) -> dict:
    """Candidate findings blocks, built from the same findings the screen shows."""
    by_sev: dict = {}
    for f in stats.findings:
        by_sev.setdefault(f.severity, []).append(f)
    material_subjects = {f.subject for f in by_sev.get("material", [])}
    all_lines = "\n".join(line_of(f) for f in stats.findings)

    def join(findings):
        notes = [n for n in (stats.dispersion_note, stats.ownership_note,
                             stats.materiality_note, stats.calibration_note) if n]
        return "\n".join(notes + [line_of(f) for f in findings])

    out = {
        "full (as shipped)": all_lines,
        "material only": join(by_sev.get("material", [])),
        "material + watch": join(by_sev.get("material", []) + by_sev.get("watch", [])),
        "material + watch + info on those subjects": join(
            [f for f in stats.findings
             if f.severity in ("material", "watch") or f.subject in material_subjects]),
    }
    return out


def claims_from(result) -> set:
    """The claim identities in one analyst's answer, same clustering as everywhere else."""
    out = set()
    for rec in result.recommendations:
        out.add(mock.claim_identity(mock.concepts_in(rec.headline), rec.subject))
    return out


def timed(analyst, cfg, ledger, stats, view, caps_desc, label):
    with _runner._CACHE_LOCK:
        _runner._RESPONSE_CACHE.clear()
    started = time.perf_counter()
    result = _runner.run_analyst(analyst, cfg, ledger, stats, view, caps_desc)
    wall = time.perf_counter() - started
    print(f"    {label:<40} {wall:>6.1f}s  {result.prompt_tokens:>7,} prompt tok  "
          f"{result.total_tokens:>7,} total  {len(result.recommendations)} items  "
          f"{result.finish_reason or '—'}")
    return wall, result


def main() -> None:
    print("· building the store...", flush=True)
    store, fingerprint = build_store()
    st.session_state["data_store"] = store
    st.session_state["_bundle_fingerprint"] = fingerprint
    st.session_state.setdefault("factor_scope", None)
    st.session_state.setdefault("measure_scope", None)

    cfg = load_llm_config()
    ledger = _runner.build_facts(store)
    stats = _runner.ensure_statistics(store)
    view = _runner.view_descriptor(store)
    caps, _ = _runner.probe(cfg)
    caps_desc = caps.describe() if caps else "unknown"
    members = {getattr(a, "ANALYST_ID", ""): a for a in registry.discover()}
    keep = [members.get(name) for name in ("limits", "next_steps")]
    keep = [k for k in keep if k is not None]

    sizes = variants(stats)
    print(f"\nfindings block, {len(stats.findings)} findings")
    full = len(sizes["full (as shipped)"])
    for label, text in sizes.items():
        print(f"  {label:<42} {len(text):>7,} chars  {100 * len(text) / full:>3.0f}%  "
              f"≈{len(text) / 2.5:>6,.0f} tok")

    for name, text in sizes.items():
        if name not in ("material only", "material + watch + info on those subjects"):
            continue
        StatReport.for_prompt = lambda self, _t=text: _t  # noqa: E731
        print(f"\n  {name}", flush=True)
        results = []
        for analyst in keep:
            wall, res = timed(analyst, cfg, ledger, stats, view, caps_desc,
                              getattr(analyst, "ANALYST_ID", "?"))
            results.append((getattr(analyst, "ANALYST_ID", "?"), claims_from(res), res))
        print("    claims returned:")
        for who, claims, res in results:
            for c in sorted(claims):
                print(f"      {who:<11} {c[:86]}")
            if res.error:
                print(f"      {who:<11} ERROR {res.error[:80]}")

    StatReport.for_prompt = StatReport.__dict__["for_prompt"]  # undo
    print("\nrestoring the shipped block and timing it once more as the control", flush=True)
    for analyst in keep:
        timed(analyst, cfg, ledger, stats, view, caps_desc, getattr(analyst, "ANALYST_ID", "?"))


if __name__ == "__main__":
    main()
