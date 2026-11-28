"""
generate_exec_variations.py — turn the 10 executive-summary prompt variations in
docs/REPORT_EXEC_SUMMARY_VARIATIONS.md into real generated sections through the
app's own machinery (full thinking, per-question retrieval, figure check, curated
insight evidence), resumable.

Outputs:
  records/reports/variants/exec10/_raw/E<nn>.json      one per variation
  records/reports/variants/exec10/EXEC_SUMMARY_SHOWCASE.md

    INSIGHTS_LLM_TIMEOUT_S=1800 .venv/bin/python scripts/generate_exec_variations.py [--workers 3] [--force]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MD = ROOT / "docs" / "REPORT_EXEC_SUMMARY_VARIATIONS.md"
OUT = ROOT / "records" / "reports" / "variants" / "exec10"
RAW = OUT / "_raw"
HEAD = re.compile(r"^### (E(\d{1,2})) — (.+)$")


def parse_variations() -> dict:
    lines = MD.read_text(encoding="utf-8").splitlines()
    variants = {}
    index, name, in_fence, buf = None, "", False, []
    for line in lines:
        match = HEAD.match(line)
        if match:
            index, name, in_fence, buf = int(match.group(2)), match.group(3).strip(), False, []
            continue
        if index is None:
            continue
        if line.strip() == "```text":
            in_fence = True
            continue
        if line.strip() == "```" and in_fence:
            in_fence = False
            variants[index] = {"name": name,
                               "prompt": " ".join(p.strip() for p in buf).strip()}
            index = None
            continue
        if in_fence:
            buf.append(line)
    missing = [i for i in range(1, 11) if i not in variants]
    if missing:
        raise SystemExit(f"unparsed variations: {missing}")
    return variants


def good(path: pathlib.Path) -> bool:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(d.get("ok") and d.get("text", "").strip())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    variants = parse_variations()
    print(f"· parsed {len(variants)} exec variations", flush=True)

    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=1500)
    at.run()
    nav = [r for r in at.radio if r.label == "Go to"][0]
    nav.set_value("Statistical Screen").run()
    for button in at.button:
        if "calculate" in (button.label or "").lower():
            button.click().run()
            break
    if at.exception:
        raise SystemExit(f"app raised: {[str(e.value)[:200] for e in at.exception]}")
    store = dict(at.session_state.data_store)

    from pipeline.slides.slide_07_ask_data import _answer
    from pipeline.slides.slide_08_report_builder import _secgen
    from pipeline.slides.slide_06_llm_recommendations import _runner
    from pipeline.insights import _knowledge

    RAW.mkdir(parents=True, exist_ok=True)
    data_sha, _fp = _knowledge.data_identity(store)
    curated = _secgen._curated_block(data_sha)
    _runner.ensure_statistics(store)

    for attempt in range(1, 6):
        jobs = [i for i in range(1, 11)
                if args.force or not good(RAW / f"E{i:02d}.json")]
        if not jobs:
            break
        print(f"· pass {attempt}: {len(jobs)} outstanding, {args.workers} in flight "
              f"(curated {len(curated):,} chars)", flush=True)

        def run(index: int) -> str:
            item = variants[index]
            out = RAW / f"E{index:02d}.json"
            started = time.time()
            result = _answer.answer_question(item["prompt"], store, thinking="full",
                                             extra_evidence=curated)
            payload = {"index": index, "name": item["name"], "prompt": item["prompt"],
                       "seconds": round(time.time() - started), "ok": result.ok,
                       "error": result.error, "model": result.model,
                       "tokens": result.total_tokens, "retrieval": result.explanation,
                       "checked": "clean" if not result.unsourced
                                  else "flagged: " + ", ".join(result.unsourced[:6]),
                       "truncated": bool(result.truncated), "text": result.text}
            out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            return (f"· E{index:02d} “{item['name']}” — "
                    f"{'ok' if result.ok else 'ERROR ' + result.error[:70]} "
                    f"({payload['seconds']}s, {payload['tokens']:,} tokens)")

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for line in [f.result() for f in as_completed(
                    [pool.submit(run, i) for i in jobs])]:
                print(line, flush=True)

    bad = [i for i in range(1, 11) if not good(RAW / f"E{i:02d}.json")]
    if bad:
        raise SystemExit(f"still failing: {bad}")

    parts = ["# Executive summary — 10 generated variations", "",
             "All ten drafted live from "
             "[docs/REPORT_EXEC_SUMMARY_VARIATIONS.md](../../../../docs/"
             "REPORT_EXEC_SUMMARY_VARIATIONS.md) with the Report Builder's own "
             "generation machinery (full thinking, per-question retrieval, mechanical "
             f"figure check, the reviewer's {len(curated.splitlines())} curated insights "
             f"as evidence) against data `{data_sha}`, {time.strftime('%Y-%m-%d %H:%M')}.",
             "",
             "Every prompt embeds the direction glossary — incidence A/E above 1 = adverse; "
             "IP claim termination A/E below 1 = adverse (recovery slower than priced = "
             "benefits paid longer) — and asks the three beats: background (scope, period, "
             "scale) → per-benefit findings (as expected / shocked-and-recovered / adverse "
             "trend / sustained deviation) → recommendation.", ""]
    for index in range(1, 11):
        d = json.loads((RAW / f"E{index:02d}.json").read_text(encoding="utf-8"))
        parts.append(f"\n---\n\n## E{index:02d} — {d['name']}\n")
        parts.append(f"*{d['seconds']}s · {d['tokens']:,} tokens · figures "
                     f"{d['checked']} · complete: {'yes' if not d['truncated'] else 'NO'}*\n")
        parts.append(f"\n{d['text']}\n")
    (OUT / "EXEC_SUMMARY_SHOWCASE.md").write_text("\n".join(parts).strip() + "\n",
                                                  encoding="utf-8")
    print(f"· wrote {OUT / 'EXEC_SUMMARY_SHOWCASE.md'}", flush=True)
    print("done.", flush=True)


if __name__ == "__main__":
    main()
