"""
check_retrieval.py — does a second session really retrieve instead of recomputing?

Drives the real app twice in a temporary derived store. First pass: nothing is stored, so
everything is computed and written. Second pass: the frames come back out of SQLite, the
calculated screen comes back too, and neither press was needed. Then the Records and
Purging screen is used to remove what was stored, and the purge log is checked for the line
that says it happened.

Run with the dashboard stopped, because it opens the same files:

    .venv/bin/python scripts/check_retrieval.py
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
APP = str(REPO / "app.py")

from streamlit.testing.v1 import AppTest  # noqa: E402

from pipeline.insights import _derived, _records  # noqa: E402

PASSED, FAILED = [], []


def goto(at, label: str) -> None:
    """
    Navigate. The radio must be looked up again every time: a node held over from a previous
    run belongs to a tree that no longer exists, and AppTest then tries to read widget state
    for widgets that are gone.
    """
    [r for r in at.radio if r.label == "Go to"][0].set_value(label).run()


def press(at, needle: str) -> bool:
    for button in at.button:
        if needle.lower() in (button.label or "").lower():
            button.click().run()
            return True
    return False


def check(label: str, ok: bool, detail: str = "") -> None:
    (PASSED if ok else FAILED).append(label)
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}" + (f" — {detail}" if detail else ""), flush=True)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="retrieval_"))
    derived_cfg = _derived.DerivedConfig(enabled=True, path=tmp / "derived.sqlite3")
    record_cfg = _records.RecordsConfig(enabled=True, path=tmp / "history.sqlite3")
    _derived.load_derived_config = lambda overrides=None: derived_cfg
    _records.load_records_config = lambda overrides=None: record_cfg
    _derived._BUNDLE_MEMO.clear()
    _derived._CODE_MEMO.clear()

    print("pass 1 — nothing stored yet", flush=True)
    started = time.perf_counter()
    first = AppTest.from_file(APP, default_timeout=900).run()
    first_seconds = time.perf_counter() - started
    check("first pass built the pipeline", not first.exception,
          "; ".join(str(e.value)[:120] for e in first.exception) if first.exception else "")
    check("first pass computed rather than retrieved",
          not first.session_state.get("_derived_retrieved"),
          f"retrieved={first.session_state.get('_derived_retrieved')}")
    entries = _derived.entries(kind="frames")
    check("one working was written to the store", len(entries) == 1,
          f"{len(entries)} identities, {entries[0].frames if entries else 0} frames")
    goto(first, "Statistical Screen")
    press(first, "Calculate")
    check("statistics calculated on request", bool(first.success),
          first.success[0].value[:120] if first.success else "no success line")
    check("calculating wrote the screen to the store",
          len(_derived.entries(kind="result")) == 1)
    goto(first, "Records and Purging")
    check("the Records and Purging screen renders", not first.exception,
          "; ".join(str(e.value)[:120] for e in first.exception) if first.exception else "")
    heads = [h.value for h in first.subheader]
    check("it names both stores", "Derived workings" in heads and "The audit trail" in heads,
          ", ".join(heads))

    print("pass 2 — a fresh session over the same inputs", flush=True)
    started = time.perf_counter()
    second = AppTest.from_file(APP, default_timeout=900).run()
    second_seconds = time.perf_counter() - started
    check("second pass built the pipeline", not second.exception,
          "; ".join(str(e.value)[:120] for e in second.exception) if second.exception else "")
    retrieved = int(second.session_state.get("_derived_retrieved") or 0)
    check("second pass retrieved frames instead of computing them", retrieved > 0,
          f"{retrieved} frames retrieved")
    check("every stored frame came back", retrieved == (entries[0].frames if entries else 0),
          f"{retrieved} of {entries[0].frames if entries else 0}")
    print(f"       {first_seconds:.1f} s cold, {second_seconds:.1f} s retrieved", flush=True)

    goto(second, "Statistical Screen")
    said_retrieved = any("retrieved from the store" in s.value for s in second.success)
    check("the screen says where the result came from, without being pressed", said_retrieved,
          second.success[0].value[:160] if second.success else "no success line")

    goto(second, "Records and Purging")
    picker = [s for s in second.multiselect if "Remove these workings" in (s.label or "")]
    check("the purge screen offers the stored working", bool(picker),
          f"{len(second.multiselect)} pickers")
    if picker:
        before = _derived.entries(kind="frames")
        print("       stored workings:",
              ", ".join(f"{e.identity} ({e.window}, {e.created})" for e in before), flush=True)
        wanted = before[0].identity
        picker[0].set_value([wanted]).run()
        confirm = [t for t in second.text_input if "REMOVE" in (t.label or "")]
        button = [b for b in second.button if (b.label or "").lower().startswith("remove")]
        check("removal needs a typed confirmation before it is armed",
              bool(confirm) and bool(button) and any(b.disabled for b in button),
              f"typed box: {bool(confirm)}, buttons disabled: "
              f"{sum(1 for b in button if b.disabled)}/{len(button)}")
        if confirm and button:
            confirm[0].set_value("REMOVE").run()
            armed = [b for b in second.button if (b.label or "").lower().startswith("remove")]
            if armed and not armed[0].disabled:
                armed[0].click().run()
                check("the purge ran and left a line in the purge log",
                      not _derived.entries(kind="frames") and len(_records.purge_log()) >= 1,
                      f"{len(_derived.entries(kind='frames'))} workings left, "
                      f"{len(_records.purge_log())} purge record(s)")
            else:
                check("the purge button armed once the word was typed", False, "still disabled")

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed", flush=True)
    for label in FAILED:
        print(f"  failed: {label}", flush=True)
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
