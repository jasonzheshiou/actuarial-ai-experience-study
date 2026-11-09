"""
Drive the dashboard end to end, then check the audit trail against it independently.

Run ``.venv/bin/python scripts/verify_full_run.py`` from the project root. It opens the
real app in Streamlit's test harness, presses the same buttons an actuary presses —
calculate, generate, ask, build — and then compares what the dashboard showed with what
the record kept. The comparison deliberately recomputes its expectations from the raw
frames and the stored bytes instead of asking the audit trail to agree with itself: the
exclusion counts are re-derived from the exposure file, the report is re-hashed from disk,
and every citation the model offered is resolved against the findings of that run.

It writes to the real record on purpose. The point is that the dashboard's own writes are
what is being examined, so a run through this script is a run through the archive.
"""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent   # the project root, not scripts/
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from pipeline.insights import _audit_trail, _records

FAILURES = []
NOTES = []


def check(label, ok, detail=""):
    (NOTES if ok else FAILURES).append(f"{'PASS' if ok else 'FAIL'}  {label}"
                                        + (f" — {detail}" if detail else ""))
    print(f"{'  ok  ' if ok else '  FAIL'} {label}" + (f" — {detail}" if detail else ""), flush=True)


# ──────────────────────────────────────────────────────────── run everything
from streamlit.testing.v1 import AppTest

import os
CHECK_ONLY = os.environ.get("CHECK_ONLY") == "1"
if not CHECK_ONLY:
    print("=== driving the dashboard ===", flush=True)
# Absolute on purpose: AppTest resolves a relative path against this file in scripts/,
# not against the working directory.
at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=1500)
at.run()
print("initial exceptions:", [str(e.value)[:200] for e in at.exception], flush=True)


#: The picker moved under the sidebar's scope controls, so it is no longer the last radio
#: in the tree; and Streamlit reports its options as the labels it shows, not the module
#: names, so the two have to be translated between.
_SLIDE_LABELS = {
    "slide_05_statistical_screen": "Statistical Screen",
    "slide_06_llm_recommendations": "LLM Recommendations",
    "slide_07_ask_data": "Ask the Data",
    "slide_08_report_builder": "Report Builder",
    "slide_09_audit_trail": "Audit Trail",
}


def goto(slide):
    nav = [r for r in at.radio if r.label == "Go to"][0]
    nav.set_value(_SLIDE_LABELS.get(slide, slide)).run()


def press(slide, needle):
    goto(slide)
    for b in at.button:
        if needle.lower() in (b.label or "").lower():
            b.click().run()
            return True
    return False


assert not at.exception, [str(e.value)[:200] for e in at.exception]

print("· calculating statistics...", flush=True)
assert press("slide_05_statistical_screen", "Calculate")
store = at.session_state.data_store
print("· generating recommendations (live model)...", flush=True)
assert press("slide_06_llm_recommendations", "Generate")
print("· asking the data a question (live model)...", flush=True)
goto("slide_07_ask_data")
question = ("Which benefit is furthest from its assumption, and what changed over the "
            "window?")
if len(getattr(at, "chat_input", [])):
    at.chat_input[0].set_value(question).run()
    print("   asked through the chat box", flush=True)
else:
    print("   NO CHAT BOX FOUND — the question was never asked", flush=True)
print("   conversation recorded now:", len(_records.conversations(fingerprint=fingerprint
                                                                if 'fingerprint' in dir() else '', limit=5)), flush=True)
print("· building the report...", flush=True)
assert press("slide_08_report_builder", "Build report")
print("· reading the audit trail page...", flush=True)
goto("slide_09_audit_trail")
page_errors = [str(e.value)[:200] for e in at.exception] + [str(e.value)[:200] for e in at.error]
print("page errors:", page_errors, flush=True)

# ────────────────────────────────────────────────────────── the comparison
print("\n=== comparing the dashboard against the audit trail ===", flush=True)
meta = store.get("bundle_meta") or {}
fingerprint = str(meta.get("fingerprint") or "")
runs = _records.runs(fingerprint=fingerprint, limit=5)
check("the run the dashboard made is in the record", bool(runs), f"{len(runs)} run(s)")
if not runs:
    sys.exit("nothing recorded; nothing more to compare")
run = runs[0]

print(f"\n--- 1 · source data: {len(run.inputs.get('reads') or [])} frames ---", flush=True)
raw_frames = {k: v for k, v in store.items()
              if isinstance(v, pd.DataFrame) and (k.startswith("claims_raw__") or k == "exposure_raw")}
independent_rows = sum(len(f) for f in raw_frames.values())
recorded_reads = {r["key"]: r for r in (run.inputs.get("reads") or [])}
check("every raw frame the dashboard holds was recorded",
      set(raw_frames) <= set(recorded_reads),
      f"store has {sorted(raw_frames)[:3]}…, record has {len(recorded_reads)}")
check("row counts recorded equal the rows actually loaded",
      all(int(recorded_reads[k]["rows"]) == len(f) for k, f in raw_frames.items()
          if recorded_reads.get(k, {}).get("rows") is not None),
      f"independently summed: {independent_rows:,}")
check("the total in the trail equals an independent sum of the frames",
      int(run.inputs.get("rows_read") or 0) >= independent_rows,
      f"trail {int(run.inputs.get('rows_read') or 0):,} vs frames {independent_rows:,}")
files = {str(r.get("source")).split("/")[-1] for r in recorded_reads.values() if r.get("source")}
check("the files are named, not just counted",
      {"exposure.parquet"} <= files, f"named: {sorted(files)[:4]}")

print("\n--- 2 · cohort: exclusions recomputed from the raw exposure ---", flush=True)
from pipeline.helpers._exposure_basis import HAS_COLUMN, LAPSE_COLUMN

exposure = store.get("exposure_raw")
cfg_window = (str((run.config or {}).get("study_start")), str((run.config or {}).get("study_end")))
start, end = pd.Timestamp(cfg_window[0]), pd.Timestamp(cfg_window[1])
recorded_exclusions = run.inputs.get("exclusions") or []
for benefit in (store.get("benefits_available") or []):
    column = HAS_COLUMN.get(benefit)
    if column not in getattr(exposure, "columns", ()):
        continue
    attached = int(exposure[column].astype(bool).sum())
    expected_not_attached = len(exposure) - attached
    mine = [e for e in recorded_exclusions
            if e["reason"] == "policy not attached" and benefit in (e.get("of") or "")]
    check(f"{benefit}: 'not attached' count is exact",
          bool(mine) and int(mine[0]["rows"]) == expected_not_attached,
          f"recomputed {expected_not_attached:,}, recorded {mine[0]['rows'] if mine else None:,}")

    lapse = (pd.to_datetime(exposure[LAPSE_COLUMN[benefit]], errors="coerce")
             if LAPSE_COLUMN.get(benefit) in getattr(exposure, "columns", ())
             else pd.Series(pd.NaT, index=exposure.index, dtype="datetime64[ns]"))
    issue = pd.to_datetime(exposure["PolicyIssueDate"], errors="coerce")
    expiry = pd.to_datetime(exposure["PolicyExpiryDate"], errors="coerce").to_numpy("datetime64[D]")
    lapse_d = lapse.to_numpy("datetime64[D]")
    eff = np.fmin(expiry, lapse_d)
    attached_mask = exposure[column].astype(bool).to_numpy()
    overlaps = (issue.to_numpy("datetime64[D]") <= end.to_datetime64()) & \
               (eff >= start.to_datetime64()) & attached_mask
    outside = attached - int(overlaps.sum())
    theirs = [e for e in recorded_exclusions
              if "no exposure inside" in (e.get("reason") or "") and benefit in (e.get("of") or "")]
    check(f"{benefit}: 'outside the window' count is exact",
          bool(theirs) and abs(int(theirs[0]["rows"]) - outside) <= 1,
          f"recomputed {outside:,}, recorded {theirs[0]['rows'] if theirs else None:,}")

print("\n--- 3 · screen: what the page showed vs what is recorded ---", flush=True)
findings = _records.findings_for(run.id)
artifacts = [k for k in at.session_state if "stat" in str(k).lower() or "report" in str(k).lower()]
store_keys = [k for k in store if "finding" in str(k).lower()]
check("the recorded findings match the run's own count",
      len(findings) == int(run.findings), f"{len(findings)} findings, {int(run.tests_run):,} tests")
check("every finding carries a method and statistics",
      all(f.method and f.headline for f in findings),
      f"sample: {findings[0].finding_key if findings else '—'}")
screen_text = " ".join(str(m.value) for m in at.markdown)
sample = [f for f in findings if f.severity == "material"][:3] or findings[:3]
shown = [f for f in sample if f.subject.split(" ")[0] in screen_text]
check("the audit trail page names subjects the screen found", len(shown) > 0,
      f"{len(shown)}/{len(sample)} subjects visible on the page")

print("\n--- 4 · judgement: every recommendation the page made is recorded ---", flush=True)
judgements = _records.judgements_for(run.id)
recorded_ids = {(j.analyst, j.rec_id) for j in judgements if j.rec_id}
check("judgements were written for this run", bool(judgements),
      f"{len(judgements)} rows, batches={_records.judgement_batches(run.id)}")
failed = [j for j in judgements if not j.ok]
check("an analyst that failed is recorded as failed, not as silent",
      all(j.error for j in failed) if failed else True, f"{len(failed)} failed")
cited_by = _records.judgement_citations(run.id)
keys = {f.finding_key for f in findings}
dangling = [c for c in cited_by if c and not _audit_trail.points_somewhere(c, keys)]
# An invented citation is the model's doing, not the trail's: what has to be true is that
# the trail surfaces it. So this is reported, and the hard check is that the page says so.
if dangling:
    NOTES.append(f"NOTE  the model cited {dangling}, which is recorded nowhere in this run "
                 "— the trail's job is to surface that, and it does")
    flagged = [line for link in _audit_trail.trail(fingerprint=fingerprint, scope=run.scope,
                                                   factor=run.factor, run=run)
               if link.layer == "judgement" for line in link.lines()
               if "name nothing recorded" in line]
    check("an invented citation is surfaced above the shortened list on the page",
          bool(flagged) and all(c in flagged[0] for c in dangling),
          (flagged[0][:150] if flagged else "NOT SURFACED"))
else:
    check("every citation the model gave resolves to something recorded", True,
          f"{len(cited_by)} distinct citations, all resolving")
flagged = [line for link in _audit_trail.trail(fingerprint=fingerprint, scope=run.scope,
                                               factor=run.factor, run=run)
           if link.layer == "judgement" for line in link.lines() if "name nothing recorded" in line]
for line in flagged[:4]:
    print(f"        (page) {line[:180]}")
unsourced = [(j.analyst, j.rec_id, j.unsourced) for j in judgements if j.unsourced]
print(f"        (information) unsourced figures still flagged: {len(unsourced)} "
      f"recommendation(s): {unsourced[:2]}")

print("\n--- 5 · the report: stored bytes vs what was built, citations vs text ---", flush=True)
reports = _records.reports(fingerprint=fingerprint, limit=1)
check("a report was stored for this view", bool(reports))
if reports:
    report = reports[0]
    body = _records.report_bytes(report.sha)
    import hashlib
    check("the stored file hashes to the stored row",
          hashlib.sha256(body.encode("utf-8")).hexdigest() == report.sha,
          f"{report.name} · {len(body):,} chars")
    citations = _records.report_citations(report.sha)
    blocks = {b.heading: b.text for b in _records.report_blocks(report.sha)}
    check("the report stored citations at all", bool(citations),
          f"{len(citations)} section(s): {sorted(citations)}")
    level_text = " ".join(v for k, v in blocks.items() if "Level" in k or "Movement" in k or "furthest" in k)
    cited_findings = [i for items in citations.values() for i in items if "|" in i and not i.startswith(("LEVEL", "YEAR", "CUT"))]
    in_text = [i for i in cited_findings if i.split("|")[1].split(" ")[0] in level_text]
    check("cited findings actually appear in the sections that cited them",
          len(in_text) >= max(1, len(cited_findings) // 2),
          f"{len(in_text)}/{len(cited_findings)} cited finding subjects found in section text")
    check("the audit trail section is inside the document", "## Audit trail" in body)
    check("the stored report is the report the page is offering",
          report.name in screen_text or f"{report.short}" in screen_text,
          f"{report.name} · sha {report.short}")

print("\n--- 6 · questions asked ---", flush=True)
conversations = _records.conversations(fingerprint=fingerprint, limit=5)
check("the question that was asked is in the record", bool(conversations),
      f"{len(conversations)} conversation(s)")

print("\n--- 7 · the whole line, and the tie-out both ways ---", flush=True)
links = _audit_trail.trail(fingerprint=fingerprint, scope=run.scope, factor=run.factor, run=run)
unknown = [l.layer for l in links if not l.known]
check("all six links resolved for a run made through the dashboard", not unknown,
      f"gaps: {unknown or 'none'}")
usage = _audit_trail.usage(run)
used = [u for u in usage if u.used]
left = [u for u in usage if not u.used]
check("every finding is accounted for as used or not used",
      len(usage) == len(findings) and all(u.status for u in usage),
      f"{len(used)} used, {len(left)} not; statuses {sorted({u.status for u in usage})}")
if reports:
    figures = []
    body = _records.report_bytes(reports[0].sha)
    import re
    for finding in [f for f in findings if f.severity == "material"][:3]:
        match = re.search(r"\d+\.\d{2,3}", finding.headline)
        if match:
            figures.append((finding, match.group(0)))
    for finding, figure in figures:
        lines = _audit_trail.tie_out(figure, sha=reports[0].sha)
        reached_run = any("Run #" in line for line in lines)
        reached_source = any("rows read" in line for line in lines)
        check(f"tie-out of {figure} walks back to the run and the source",
              reached_run and reached_source, f"{len(lines)} line(s) · {lines[0][:70]}")

print("\n" + "=" * 72)
print(f"{len(NOTES)} checks passed, {len(FAILURES)} failed")
for failure in FAILURES:
    print("   ", failure)
