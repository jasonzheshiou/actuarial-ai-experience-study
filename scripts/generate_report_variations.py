"""
generate_report_variations.py — run the 40 section-prompt variations through the
real generation machinery and assemble the report variations for review.

Reads docs/REPORT_PROMPT_VARIATIONS.md (4 sections x 10 variants), asks the same
``_answer.answer_question`` the Report Builder uses (full thinking, per-question
retrieval, figure checking, curated-insight evidence) once per variant, then
assembles the ten complete reports through the real ``_build.build_prompted``
frame, plus one showcase file holding the twenty generated section texts per
variation strategy in reading order.

Outputs (resumable — existing outputs are skipped unless --force):
  records/reports/variants/_raw/<section>__v<NN>.json   one per generated section
  records/reports/variants/report_variation_<NN>.md     the ten full reports
  records/reports/variants/VARIATIONS_SHOWCASE.md       all variants, review order

    .venv/bin/python scripts/generate_report_variations.py [--workers 5] [--force]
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

MD = ROOT / "docs" / "REPORT_PROMPT_VARIATIONS.md"
OUT = ROOT / "records" / "reports" / "variants"
RAW = OUT / "_raw"

#: (section heading in the MD, section_id, report title) in report order.
SECTIONS = [
    ("1. Executive summary", "executive_summary", "1. Executive summary"),
    ("2. Overall experience", "overall_experience", "2. Overall experience"),
    ("3. Deep dive — curated insights", "deep_dive", "3. Deep dive — curated insights"),
    ("4. Overall summary and next steps", "overall_summary",
     "4. Overall summary and next steps"),
]
TITLES = {sid: title for _h, sid, title in SECTIONS}
ORDER = [sid for _h, sid, _t in SECTIONS]


def parse_variations() -> dict:
    """{section_id: {index: {"name":…, "prompt":…}}} from the review markdown."""
    lines = (MD).read_text(encoding="utf-8").splitlines()
    headings = {h: sid for h, sid, _t in SECTIONS}
    variants = {sid: {} for _h, sid, _t in SECTIONS}
    current = None
    index, name, in_fence, prompt_lines = 0, "", False, []
    v_head = re.compile(r"^### V\d\.(\d+) — (.+)$")
    for line in lines:
        if line.startswith("## ") and line[3:].strip() in headings:
            current = headings[line[3:].strip()]
            continue
        if current is None:
            continue
        match = v_head.match(line)
        if match:
            index = int(match.group(1))
            name = re.split(r"\s*⚠", match.group(2).strip())[0].strip()
            in_fence, prompt_lines = False, []
            continue
        if line.strip() == "```text":
            in_fence = True
            continue
        if line.strip() == "```" and in_fence:
            in_fence = False
            variants[current][index] = {"name": name,
                                        "prompt": " ".join(
                                            p.strip() for p in prompt_lines).strip()}
            continue
        if in_fence:
            prompt_lines.append(line)
    missing = [f"{sid} #{i}" for sid in ORDER for i in range(1, 11)
               if i not in variants[sid]]
    if missing:
        raise SystemExit(f"unparsed variants: {missing}")
    return variants


def build_store():
    """Drive the real app once to a calculated store — same bootstrap as measure_llm_run."""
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
    return dict(at.session_state.data_store)


def missing(variants: dict) -> list:
    """(sid, index) pairs still without a good non-empty draft."""
    out = []
    for sid in ORDER:
        for index in range(1, 11):
            path = RAW / f"{sid}__v{index:02d}.json"
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            if not (data.get("ok") and data.get("text", "").strip()):
                out.append((sid, index))
    return out


def generate_all(store: dict, variants: dict, workers: int, force: bool) -> None:
    from pipeline.slides.slide_07_ask_data import _answer
    from pipeline.slides.slide_08_report_builder import _secgen
    from pipeline.slides.slide_06_llm_recommendations import _runner
    from pipeline.insights import _knowledge

    RAW.mkdir(parents=True, exist_ok=True)
    data_sha, _fp = _knowledge.data_identity(store)
    curated = _secgen._curated_block(data_sha)
    _runner.ensure_statistics(store)   # warm before threads so no race on first sight

    jobs = []
    for sid in ORDER:
        for index in range(1, 11):
            out = RAW / f"{sid}__v{index:02d}.json"
            if out.exists() and not force:
                try:
                    done = json.loads(out.read_text(encoding="utf-8"))
                except (ValueError, OSError):
                    done = {}
                if done.get("ok") and done.get("text", "").strip():
                    continue        # resumable: only a *good* draft is kept
            jobs.append((sid, index, out))
    print(f"· {len(jobs)} sections to generate, {workers} in flight, "
          f"data_sha {data_sha}, curated evidence {len(curated):,} chars", flush=True)

    def run(sid: str, index: int, out: pathlib.Path) -> str:
        item = variants[sid][index]
        started = time.time()
        result = _answer.answer_question(item["prompt"], store, thinking="full",
                                         extra_evidence=curated)
        payload = {"section": sid, "index": index, "name": item["name"],
                   "prompt": item["prompt"], "seconds": round(time.time() - started),
                   "ok": result.ok, "error": result.error, "model": result.model,
                   "tokens": result.total_tokens, "retrieval": result.explanation,
                   "checked": "clean" if not result.unsourced
                              else "flagged: " + ", ".join(result.unsourced[:6]),
                   "truncated": bool(result.truncated), "text": result.text}
        out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        status = "ok" if result.ok else f"ERROR {result.error[:60]}"
        return f"· {sid} v{index:02d} “{item['name']}” — {status} " \
               f"({payload['seconds']}s, {payload['tokens']:,} tokens)"

    if jobs:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(run, *job) for job in jobs]
            for done in as_completed(futures):
                print(done.result(), flush=True)


def assemble(store: dict, variants: dict) -> None:
    from pipeline.slides.slide_08_report_builder import _build, _render
    from pipeline.insights import _knowledge

    OUT.mkdir(parents=True, exist_ok=True)
    print("· building report context (statistics recomputed)…", flush=True)
    ctx = _build.current_context(store, include_advice=False)
    knowledge = _knowledge.selection(ctx.data_sha)
    included = [{"section_id": sid} for sid in ORDER]
    placed = _render._place_figures(included, list(getattr(ctx, "figures", None) or []),
                                    knowledge)

    def load(sid: str, index: int) -> dict:
        return json.loads((RAW / f"{sid}__v{index:02d}.json").read_text(encoding="utf-8"))

    showcase = ["# Report Builder — generated variations showcase", "",
                "All forty sections generated from "
                "[docs/REPORT_PROMPT_VARIATIONS.md](../../docs/REPORT_PROMPT_VARIATIONS.md) "
                "with the app's own generation machinery (full thinking, per-question "
                f"retrieval, figure check) against bundle `{ctx.view.get('fingerprint')}`, "
                f"data `{ctx.data_sha}`, generated {ctx.generated}. "
                f"Ten complete reports with the full deterministic frame are in "
                f"`report_variation_01…10.md` beside this file.", ""]

    for index in range(1, 11):
        raws = {sid: load(sid, index) for sid in ORDER}
        names = " · ".join(f"{raws[sid]['name']}" for sid in ORDER)
        entries, prompts_used = [], []
        for sid in ORDER:
            raw = raws[sid]
            prov = (f"Written by `{raw['model']}` via variation V{ORDER.index(sid) + 1}."
                    f"{index:02d} “{raw['name']}”; evidence: {raw['retrieval']}; "
                    f"figures {raw['checked']}; answer complete: "
                    f"{'yes' if not raw['truncated'] else 'NO — truncated'} "
                    f"· {raw['tokens']:,} tokens")
            entries.append({"id": sid, "title": TITLES[sid], "body": raw["text"],
                            "provenance": prov, "figures": placed.get(sid, [])})
            prompts_used.append({"title": TITLES[sid], "prompt": raw["prompt"]})
        document = _build.build_prompted(ctx, entries, prompts_used,
                                         curated=knowledge.entries if knowledge else ())
        head = (f"# Report variation {index:02d} — {names}\n\n"
                f"_One complete report built from variant {index} of each section; the "
                f"exact prompts that produced every passage are in the appendix._\n\n")
        (OUT / f"report_variation_{index:02d}.md").write_text(head + document,
                                                              encoding="utf-8")
        showcase.append(f"\n---\n\n# Variation {index:02d} — {names}\n")
        for sid in ORDER:
            raw = raws[sid]
            showcase.append(f"\n## {TITLES[sid]} — V{ORDER.index(sid) + 1}.{index:02d} "
                            f"“{raw['name']}”\n\n{raw['text']}\n")
            if raws[sid] and placed.get(sid):
                showcase.append("\n_Charts that sit with this section in the built "
                                "report:_\n\n"
                                + "\n\n".join(f.markdown() for f in placed[sid]) + "\n")
        print(f"· variation {index:02d} assembled — {names}", flush=True)

    (OUT / "VARIATIONS_SHOWCASE.md").write_text("\n".join(showcase).strip() + "\n",
                                                encoding="utf-8")
    sizes = {p.name: len(p.read_text(encoding="utf-8")) for p in sorted(OUT.glob("*.md"))}
    for name, size in sizes.items():
        print(f"  {name}: {size:,} chars", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--assemble-only", action="store_true",
                        help="skip generation, rebuild the reports from stored raw JSON")
    args = parser.parse_args()

    variants = parse_variations()
    print(f"· parsed {sum(len(v) for v in variants.values())} variants from {MD.name}",
          flush=True)
    store = build_store()
    if not args.assemble_only:
        for attempt in range(1, 6):
            gaps = missing(variants)
            if not gaps:
                break
            print(f"· pass {attempt}: {len(gaps)} sections outstanding, "
                  f"{args.workers} in flight", flush=True)
            generate_all(store, variants, args.workers,
                         args.force if attempt == 1 else False)
        gaps = missing(variants)
        if gaps:
            raise SystemExit(f"still failing after retries: {gaps}")
    assemble(store, variants)
    print("done.", flush=True)


if __name__ == "__main__":
    main()
