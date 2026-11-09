"""
_audit_census.py — what was read, what was thrown away, and who produced what.

Lives in ``helpers`` rather than in the insight layer because it instruments the pipeline
itself: loaders and transforms sit below the insight layer and may not import up into it.

The audit trail needs a first link. Without it the trail starts at a number and the
question an auditor actually asks — *where did that number's population come from, and
how much of it is missing* — has no answer. This module is where the pipeline writes that
down while it happens:

* each file read, with rows and columns;
* each exclusion, **at the point it is made**, with a count and a reason;
* each frame published, with the module that published it and whether that step was
  recomputed or served from cache;
* each suppression applied by the reporting rules (a cell too thin to publish is a
  decision, not an absence).

Three rules hold here, and they are the reason this is a module rather than a log file:

1. **The census travels in the store, not in module state.** Streamlit runs each browser
   session as its own thread against one process; anything recorded in a module global
   would mix two actuaries' runs. ``data_store`` is per session and is cleared when the
   bundle changes, which is exactly the lifetime a census needs.
2. **Every note carries the configuration it was made under.** Loaders and transforms are
   cached: a note made under one study window or one ``min_cohort_size`` stays in the
   store after those change. Rather than present a stale count as current, each note is
   stamped and the trail says when a figure was measured under an earlier basis.
3. **Absence is stated, never filled in.** If a step never recorded anything — a bundle
   loaded before this existed, a step that failed — the census says it is unknown. It does
   not guess from row counts and it does not look plausible on purpose.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

KEY = "audit_census"

#: Notes older than this signature are reported as measured under a different basis.
_SIGNATURE_FIELDS = ("study_start", "study_end", "min_cohort_size", "numerator_basis",
                     "confidence_level", "scale_factor", "full_credibility_threshold")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _store(store: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The census dict inside a store, created on first use. None if there is no store."""
    if not isinstance(store, dict):
        return None
    census = store.get(KEY)
    if not isinstance(census, dict):
        census = {"reads": [], "exclusions": [], "productions": [], "flags": [],
                  "steps": [], "notes": [], "stamp": {}}
        store[KEY] = census
    return census


def signature(cfg: Any = None, *, fingerprint: str = "") -> str:
    """The analysis basis these figures belong to."""
    if cfg is None:
        return fingerprint or "unbasis'd"
    parts = [fingerprint]
    for field in _SIGNATURE_FIELDS:
        parts.append(f"{field}={getattr(cfg, field, '')}")
    return "|".join(str(p) for p in parts)


def stamp(store: Optional[Dict[str, Any]], *, fingerprint: str, sig: str) -> None:
    """Record which bundle and basis this census belongs to (idempotent per run)."""
    census = _store(store)
    if census is None:
        return
    census["stamp"] = {"fingerprint": fingerprint, "signature": _sig_for(census, sig), "at": _now()}
    if not sig:
        # Loaders run before the analysis basis is resolved. "No basis yet" must not be
        # read as "the basis changed", which would mark a perfectly good pass stale on
        # every single run.
        return
    census["current_signature"] = sig
    for section in ("reads", "exclusions", "productions", "flags"):
        for entry in census[section]:
            # Loaders run before the analysis basis is resolved, so their notes arrive
            # unmarked and simply adopt it. Anything marked under a *different* basis —
            # a frame cached from the previous study window, say — is kept and flagged:
            # the pipeline genuinely did measure it, just not under today's settings.
            if not entry.get("signature"):
                entry["signature"] = sig
            elif entry["signature"] != sig:
                entry["stale"] = True


def _sig_for(census: Dict[str, Any], sig: str) -> str:
    return sig or str(census.get("current_signature") or "")


def note_read(store: Optional[Dict[str, Any]], key: str, frame: Any = None, *,
              source: str = "", sig: str = "", **extra: Any) -> None:
    """A frame was read from disk (or assembled) and what it contained."""
    census = _store(store)
    if census is None:
        return
    entry: Dict[str, Any] = {
        "key": key,
        "source": source,
        "rows": int(len(frame)) if frame is not None and hasattr(frame, "__len__") else None,
        "columns": list(map(str, frame.columns)) if frame is not None and hasattr(frame, "columns") else [],
        "signature": _sig_for(census, sig),
        "at": _now(),
    }
    entry.update({k: v for k, v in extra.items() if v not in (None, "")})
    census["reads"] = [e for e in census["reads"] if e["key"] != key] + [entry]


def note_exclusion(store: Optional[Dict[str, Any]], *, stage: str, reason: str,
                   rows: Any, of: str = "", detail: str = "", sig: str = "") -> None:
    """
    Rows removed, counted where they were removed.

    ``reason`` is the important part: "not attached", "outside study window",
    "below min_cohort_size". A count without a reason is trivia.
    """
    census = _store(store)
    if census is None:
        return
    census["exclusions"].append({
        "stage": stage, "reason": reason, "of": of,
        "rows": int(rows) if rows is not None else None,
        "detail": detail, "signature": _sig_for(census, sig), "at": _now(),
    })


def note_produced(store: Optional[Dict[str, Any]], key: str, *, producer: str,
                  frame: Any = None, sig: str = "", cached: bool = False) -> None:
    """Which module published which key — the registry the pipeline never had."""
    census = _store(store)
    if census is None:
        return
    entry = {"key": key, "producer": producer, "cached": bool(cached),
             "rows": int(len(frame)) if frame is not None and hasattr(frame, "__len__") else None,
             "signature": _sig_for(census, sig), "at": _now()}
    census["productions"] = [e for e in census["productions"] if e["key"] != key] + [entry]


def note_flagged(store: Optional[Dict[str, Any]], *, stage: str, rule: str, count: Any,
                 of: str = "", detail: str = "", sig: str = "") -> None:
    """
    Cells suppressed by a reporting rule, rather than rows removed from the data.

    A cell withheld because it holds 12 exposure-years is still in the frame; the audit
    trail has to say it is being withheld, or a reader will conclude there was nothing there.
    """
    census = _store(store)
    if census is None:
        return
    census["flags"].append({"stage": stage, "rule": rule, "of": of,
                            "count": int(count) if count is not None else None,
                            "detail": detail, "signature": _sig_for(census, sig), "at": _now()})


def note_step(store: Optional[Dict[str, Any]], name: str, *, kind: str,
              produced: Optional[List[str]] = None, cached: bool = False,
              error: str = "", sig: str = "") -> None:
    """One pipeline step, in the order it ran, including steps served from cache."""
    census = _store(store)
    if census is None:
        return
    entry = {"name": name, "kind": kind, "cached": bool(cached),
             "produced": sorted(produced or []), "error": error,
             "signature": _sig_for(census, sig), "at": _now()}
    existing = census["steps"]
    census["steps"] = [e for e in existing if e["name"] != name] + [entry]
    census["steps"].sort(key=lambda e: e["at"])


def note(store: Optional[Dict[str, Any]], text: str, *, sig: str = "") -> None:
    """A plain word about something the counts cannot express (pricing basis, a warning)."""
    census = _store(store)
    if census is None or not text:
        return
    census["notes"].append({"text": str(text)[:400], "signature": _sig_for(census, sig), "at": _now()})


# ---------------------------------------------------------------- read side

def snapshot(store: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    The census in a form that can be stored and printed. Compact on purpose: this goes
    into the record with every run, and a run is read more often than it is written.
    """
    census = (store or {}).get(KEY)
    if not isinstance(census, dict):
        return {"known": False, "reason": "nothing was recorded about how this store was built"}
    sig = str((census.get("stamp") or {}).get("signature") or "")
    reads = [e for e in census["reads"]]
    exclusions = [e for e in census["exclusions"]]
    flags = [e for e in census["flags"]]
    productions = [e for e in census["productions"]]
    return {
        "known": True,
        "fingerprint": str((census.get("stamp") or {}).get("fingerprint") or ""),
        "signature": sig,
        "stamped": str((census.get("stamp") or {}).get("at") or ""),
        # A frame read may record its own length, or only the row count the file reported
        # (which is what a parquet footer gives). Either is an honest total; neither is
        # guessed at.
        "rows_read": sum(int(e.get("rows") or e.get("file_rows") or 0) for e in reads),
        "reads": [{"key": e["key"], "source": e.get("source", ""), "rows": e.get("rows"),
                   "file_rows": e.get("file_rows"), "stale": bool(e.get("stale"))}
                  for e in reads],
        "exclusions": [{"stage": e["stage"], "reason": e["reason"], "of": e.get("of", ""),
                        "rows": e.get("rows"), "detail": e.get("detail", ""),
                        "stale": bool(e.get("stale"))} for e in exclusions],
        "flags": [{"stage": e["stage"], "rule": e["rule"], "of": e.get("of", ""),
                   "count": e.get("count"), "detail": e.get("detail", ""),
                   "stale": bool(e.get("stale"))} for e in flags],
        "producers": {e["key"]: {"by": e["producer"], "cached": bool(e["cached"]),
                                 "rows": e.get("rows")} for e in productions},
        "steps": [{"name": e["name"], "kind": e["kind"], "cached": bool(e["cached"]),
                   "produced": e.get("produced") or [], "error": e.get("error", "")}
                  for e in census["steps"]],
        "notes": [e["text"] for e in census["notes"][-12:]],
        "any_stale": any(e.get("stale") for e in reads + exclusions + flags),
    }


def describe(source: Any) -> List[str]:
    """Plain sentences for a page or a report annex, in reading order."""
    snap = source if isinstance(source, dict) and "known" in source else snapshot(source)
    if not snap.get("known"):
        return ["Nothing was recorded about how this data was read — the audit trail "
                "starts at the statistics for this run."]
    lines = [f"Read {snap['rows_read']:,} rows across {len(snap['reads'])} frame(s) "
             f"(bundle {snap['fingerprint'][:12] or 'unknown'})."]
    for e in snap["exclusions"]:
        lines.append(f"{e['rows']:,} row(s) excluded at {e['stage']}: {e['reason']}"
                     + (f" — {e['detail']}" if e["detail"] else "")
                     + (" [measured under an earlier basis]" if e["stale"] else ""))
    for f in snap["flags"]:
        lines.append(f"{f['count']:,} cell(s) withheld at {f['stage']}: {f['rule']}"
                     + (f" — {f['detail']}" if f["detail"] else ""))
    if not snap["exclusions"] and not snap["flags"]:
        lines.append("No exclusions and no suppressions were recorded: everything read "
                     "was carried through.")
    return lines
