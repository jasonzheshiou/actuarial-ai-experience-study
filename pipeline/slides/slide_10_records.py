"""
slide_10_records.py — what has been kept, and taking it away on purpose.

Nothing in this dashboard deletes anything by itself. That is a decision, not an oversight:
a demo whose results vanish when someone changes their mind about a file is a demo nobody
can trust two days later. So removal lives here, on one screen, where it has to be asked
for twice.

Two stores, two different weights:

* **The derived store** (`records/derived.sqlite3`) holds work already done — the frames the
  loaders and transforms produced and the statistical screens calculated, each keyed to the
  exact inputs that produced it. Deleting it costs time and nothing else: the next pass
  recomputes and writes it again.
* **The record** (`records/history.sqlite3`) holds the audit trail — runs, findings, the
  judgements a model gave and what it cited, the decisions written down, and the stored
  reports themselves. Deleting one of these deletes evidence, so it says what will go
  before it goes, and writes a line into the purge log as it goes.

The purge log is the reason this screen can be honest: after a removal, the record still
says what used to be there — which run, which view, how many findings, which report titles.
"We never had it" and "we had it and removed it on 9 November" are different statements.
"""

from __future__ import annotations

import streamlit as st

ORDER = 100
LABEL = "Records and Purging"


def render(data_store) -> None:
    """Both stores, their sizes, and the controls that remove from them."""
    from pipeline.insights import _derived, _records

    st.markdown(
        "Two things are kept. The **derived store** holds work already done — the frames and "
        "the calculated screens, each keyed to the bundle, window, code and libraries that "
        "produced it, so a matching view is retrieved instead of recomputed. The **record** "
        "holds the audit trail: every run, its findings, what a model said about them and "
        "cited, the decisions written down, and the stored reports. Nothing removes anything "
        "automatically; old entries are old, not wrong."
    )
    st.divider()
    _derived_section(_derived)
    st.divider()
    _history_section(_records)
    st.divider()
    _purge_log(_records)


# ---------------------------------------------------------------------------
# the derived store


def _derived_section(_derived) -> None:
    totals = _derived.totals()
    st.subheader("Derived workings")
    if not totals.get("enabled"):
        st.info("The derived store is switched off in `config.toml`, so nothing is being kept.")
        return
    st.caption(
        f"**{totals.get('identities', 0)}** stored identities · {totals.get('frames', 0)} frames · "
        f"{totals.get('results', 0)} calculated screens · "
        f"{_bytes(totals.get('file_bytes', 0))} on disk · `{totals.get('path')}`"
    )
    entries = _derived.entries()
    if not entries:
        st.write("Nothing has been stored yet. The first full pass writes it here.")
        return

    options = [entry.identity for entry in entries]
    labels = {
        entry.identity: f"{entry.kind:<7} · {entry.label:<44} · {_bytes(entry.bytes):>9}"
                        f" · {entry.frames} frames · {entry.hits} retriev{'e' if entry.hits == 1 else 'ves'}"
                        f" · stored {entry.created}"
        for entry in entries
    }
    picked = st.multiselect(
        "Remove these workings", options, format_func=lambda i: labels.get(i, i),
        key="purge_derived_pick",
        help="Deleting derived results costs time only: a later pass recomputes them and "
             "writes them again. A purge holds for the rest of this session — work already "
             "open in memory is not written back until the dashboard restarts — and every "
             "removal is written to the purge log first.",
    )
    if picked:
        _confirm_and_run(
            key="purge_derived",
            label="Remove the selected workings",
            summary=(f"{len(picked)} stored working"
                     f"{'s' if len(picked) != 1 else ''}, "
                     f"{_bytes(sum(e.bytes for e in entries if e.identity in picked))} of frames"),
            action=lambda: _derived.purge(picked),
        )


# ---------------------------------------------------------------------------
# the record


def _history_section(_records) -> None:
    totals = _records.history_totals()
    st.subheader("The audit trail")
    if not totals.get("enabled"):
        st.info("Recording is switched off in `config.toml`, so there is no audit trail to remove.")
        return
    st.caption(
        f"Runs **{totals.get('runs', 0)}** · findings **{totals.get('findings', 0)}** · "
        f"judgements **{totals.get('judgements', 0)}** · decisions **{totals.get('decisions', 0)}** · "
        f"conversations **{totals.get('chats', 0)}** · reports **{totals.get('reports', 0)}** · "
        f"{_bytes(totals.get('file_bytes', 0))} on disk · `{totals.get('path')}`"
    )
    st.warning(
        "Removing a run removes its findings, the judgements made against it, the decisions "
        "written on it, and its stored report — **file included**. A report that has been "
        "removed can no longer be tied back to the numbers it quoted. This is the one place "
        "in the dashboard that destroys evidence, and it writes a line into the purge log "
        "before it does.",
        icon="⚠️",
    )

    runs = list(reversed(_records.runs()))
    if runs:
        options = [run.id for run in runs]
        labels = {
            run.id: f"run #{run.id:<4} · {run.created} · {run.scope}/{run.factor:<12}"
                    f" · {run.findings} findings · {run.tests_run} tests · {run.method_version}"
            for run in runs
        }
        picked = st.multiselect("Remove these runs and everything hanging off them",
                               options, format_func=lambda i: labels.get(i, i),
                               key="purge_runs_pick")
        if picked:
            counts = _run_counts(_records, picked)
            _confirm_and_run(
                key="purge_runs",
                label="Remove the selected runs",
                summary=(f"run{'' if len(picked) == 1 else 's'} {', '.join(str(p) for p in picked)} — "
                         f"{counts['findings']} findings, {counts['judgements']} judgements, "
                         f"{counts['decisions']} decisions, {counts['reports']} stored reports "
                         f"and their files"),
                action=lambda: _records.purge_runs(picked),
            )
    else:
        st.write("No recorded runs.")

    conversations = _records.conversations(limit=50)
    if conversations:
        options = [c["id"] for c in conversations]
        labels = {
            c["id"]: f"conversation #{c['id']:<3} · {c.get('created', '')} · "
                     f"{c.get('scope', '')}/{c.get('factor', '')} · {c.get('turns', '?')} turns"
            for c in conversations
        }
        picked = st.multiselect("Remove these Ask-the-Data conversations", options,
                               format_func=lambda i: labels.get(i, i), key="purge_chats_pick")
        if picked:
            _confirm_and_run(
                key="purge_chats",
                label="Remove the selected conversations",
                summary=f"{len(picked)} conversation{'' if len(picked) == 1 else 's'} and their messages",
                action=lambda: _records.purge_conversations(picked),
            )


def _run_counts(_records, run_ids) -> dict:
    """What will actually go, so the confirmation can name it rather than guess."""
    out = {"findings": 0, "judgements": 0, "decisions": 0, "reports": 0}
    conn = _records.connect()
    if conn is None or not run_ids:
        return out
    try:
        for run_id in run_ids:
            for key in ("findings", "judgements", "decisions", "reports"):
                out[key] += conn.execute(
                    f"SELECT COUNT(*) FROM {key} WHERE run_id = ?", (int(run_id),)).fetchone()[0]
        return out
    except Exception:  # noqa: BLE001 - a failed count must not delete more than intended
        return out
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# the log that makes a removal honest


def _purge_log(_records) -> None:
    st.subheader("Purge log")
    log = _records.purge_log(limit=25)
    if not log:
        st.write("Nothing has been removed. Everything this dashboard has ever recorded is still here.")
        return
    st.caption("Every removal is written here before it happens, with what it contained.")
    for row in log:
        detail = row.detail or {}
        what = {
            "frames": f"{detail.get('frames', 0)} frames of {detail.get('scope') or detail.get('bundle_dir', '')}",
            "result": f"a calculated screen for {detail.get('scope')}/{detail.get('factor')}",
            "run": (f"run #{row.ref}: {detail.get('findings', 0)} findings, "
                    f"{detail.get('judgements', 0)} judgements, "
                    f"{detail.get('decisions', 0)} decisions, "
                    f"{len(detail.get('reports') or [])} stored report(s)"),
            "conversation": f"conversation #{row.ref}: {detail.get('messages', 0)} messages",
        }.get(row.kind, str(detail))
        st.markdown(f"- **{row.created}** — removed **{row.kind}** `{row.ref}` · {what}")


# ---------------------------------------------------------------------------
# the asking-twice control


def _confirm_and_run(*, key: str, label: str, summary: str, action) -> None:
    """A destructive action behind a typed word. The typing is not theatre: it is the difference
    between a mis-click and a decision, and a purge page is exactly where a mis-click hurts."""
    st.warning(f"About to remove: **{summary}**.", icon="🗑️")
    typed = st.text_input("Type REMOVE to confirm", key=f"{key}_confirm",
                          help="The record of the removal stays behind; only the content goes.")
    if st.button(label, key=key, type="primary",
                 disabled=typed.strip().upper() != "REMOVE"):
        result = action() or {}
        st.session_state[f"{key}_done"] = result
        st.rerun()
    previous = st.session_state.get(f"{key}_done")
    if previous:
        st.success(_result_line(previous), icon="✅")


def _result_line(result: dict) -> str:
    if result.get("error"):
        return f"Not removed: {result['error']}"
    if result.get("reported"):
        return result["reported"]
    if result.get("runs"):
        return (f"Removed run{'' if len(result['runs']) == 1 else 's'} {', '.join('#' + str(r) for r in result['runs'])}"
                f" — {result.get('findings', 0)} findings, {result.get('judgements', 0)} judgements, "
                f"{result.get('decisions', 0)} decisions, {result.get('reports', 0)} report(s), "
                f"{result.get('files', 0)} file(s). The purge log records what went.")
    if result.get("chats"):
        return f"Removed {len(result['chats'])} conversation(s) and {result.get('messages', 0)} messages."
    return "Removed."


def _bytes(value) -> str:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return "—"
    for unit, divisor in (("GB", 1e9), ("MB", 1e6), ("kB", 1e3)):
        if number >= divisor:
            return f"{number / divisor:.1f} {unit}"
    return f"{number:.0f} B"
