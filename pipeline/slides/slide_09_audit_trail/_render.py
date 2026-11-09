"""
_render.py — draws the trail as input, manipulation, output, in that shape everywhere.

An auditor does not want prose about a pipeline; they want, for each stage, what came in,
what was done to it, and what went out — the same three questions in the same three places
every time. That is how the rest of the house reads (see the campaign cohort page's
"How each figure is calculated"), so the page borrows the habit rather than inventing a
vocabulary of its own.

Everything here comes from the record, because the record is the only thing that survives a
refresh, a restart, or the eleven minutes between now and the next review. The one thing
taken from the live store is which cohort you are currently looking at: the trail follows
the selection on screen, so the page cannot disagree with the sidebar.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from pipeline.helpers._measure import selected_factor, selected_measure
from pipeline.insights import _audit_trail, _records

#: How much of each entry fits a column before it moves to the line underneath.
_VALUE_WIDTH = 78


def render(store: Dict[str, Any]) -> None:
    meta = store.get("bundle_meta") or {}
    fingerprint = str(meta.get("fingerprint") or "")
    scope = selected_measure(store)
    factor = selected_factor()

    st.markdown(
        "Every stage below is drawn the same way: **what went in**, **what was done to it**, "
        "**what came out**. Each line was **written by the component it describes** — the "
        "loader that read a file, the transform that dropped a row, the rule that withheld a "
        "cell, the analyst that named its evidence, the section that printed it. Where "
        "something was never recorded, the page says so; nothing is reconstructed from "
        "similar wording."
    )
    st.caption(f"Following the current selection: **{scope} / {factor}** · bundle "
               f"`{fingerprint[:12] or 'unresolved'}`")

    if not _records.is_enabled():
        st.warning("Recording is switched off in `config.toml`, so there is no trail to "
                   "read. Nothing is being written and nothing here can be verified.")
        return

    runs = _records.runs(fingerprint=fingerprint, scope=scope, factor=factor, limit=20)
    if not runs:
        st.info(f"No run is recorded for **{scope} / {factor}** yet. Run the statistical "
                "screen once and the trail starts here.")
        return

    run = _pick_run(runs, scope, factor)
    if run is None:
        return

    st.divider()
    _draw_funnel(run, fingerprint, scope, factor)
    st.divider()

    links = _audit_trail.trail(store, fingerprint=fingerprint, scope=scope, factor=factor,
                               run=run)
    for position, link in enumerate(links, start=1):
        _draw(position, link)

    st.divider()
    _draw_usage(run, store)
    st.divider()
    _draw_tie_out(fingerprint, scope, factor)


# ---------------------------------------------------------------------------

def _pick_run(runs: List[Any], scope: str, factor: str) -> Optional[Any]:
    """Which run to trace — the latest by default, or one you name."""
    if len(runs) == 1:
        return runs[0]
    labels = {f"#{r.id} · {r.created} · {r.findings} finding(s)": r for r in runs}
    choice = st.selectbox("Trace which run of this view?", list(labels), index=0,
                          help="The newest run is the one the pages are showing. An older "
                               "one is what a report you issued earlier was built from.")
    return labels[choice]


def _draw_funnel(run, fingerprint: str, scope: str, factor: str) -> None:
    """The whole line in five rows, so the sections below are elaboration, not discovery."""
    st.subheader("The line in one table")
    st.caption("Read left to right: what reached each stage, what happened there, what it "
               "handed on. The number leaving one stage is the number arriving at the next, "
               "so a figure in the report can be followed backwards one row at a time.")
    st.dataframe(pd.DataFrame(_audit_trail.funnel(run, fingerprint=fingerprint, scope=scope,
                                                  factor=factor)),
                 hide_index=True, use_container_width=True)


def _draw(position: int, link) -> None:
    """One layer, in the same three columns every time."""
    head = f"**{position} · {link.title}**"
    if link.artifact:
        head += f" &nbsp;·&nbsp; `{link.artifact}`"
    st.markdown(head)
    if link.headline:
        st.caption(link.headline)

    gaps = link.of("gap")
    if not link.known:
        with st.expander(f"⚠️ {link.title} — {gaps[0].text if gaps else 'not recorded'}",
                         expanded=False):
            for entry in gaps:
                st.markdown(f"- {entry.text}")
            st.caption("Stated as a gap on purpose. A plausible chain that nobody wrote down "
                       "is not evidence, and this page exists for evidence.")
            _draw_steps(link)
        return

    _draw_steps(link)
    for entry in link.of("note"):
        st.caption(entry.text)


def _draw_steps(link) -> None:
    """Goes in | Done to it | Comes out, as three bordered columns."""
    columns = st.columns(len(_audit_trail.STEPS))
    for column, (kind, heading) in zip(columns, _audit_trail.STEPS):
        entries = link.of(kind)
        with column, st.container(border=True):
            st.caption(f"**{heading}**")
            if not entries:
                st.caption("nothing recorded at this step")
                continue
            for entry in entries:
                label = entry.label or entry.text
                value = entry.value
                if len(value) > _VALUE_WIDTH:
                    value = value[:_VALUE_WIDTH].rsplit(" ", 1)[0] + " …"
                if value:
                    st.markdown(f"**{label}** — {value}")
                else:
                    st.markdown(f"**{label}**")
                if entry.detail:
                    st.caption(entry.detail)


def _draw_usage(run, store: Dict[str, Any]) -> None:
    """What became of each finding: printed, cited but not printed, or left out — and why."""
    st.subheader("What became of each finding")
    rows = _audit_trail.usage(run, store)
    if not rows:
        st.info("This run recorded no findings, so there is nothing to account for.")
        return
    st.caption("Same three questions, one row per finding: the screen put it in "
               "(**in**), the model and the sections decided what to do with it "
               "(**done**), and the document is what came out.")
    table = pd.DataFrame([{
        "In — recorded by the screen": f"{r.finding_key} — {r.headline[:70]}",
        "Done — who reached for it": (", ".join(r.cited_by) or "no analyst cited it"),
        "Out — where it landed": r.status,
        "Why": r.reason,
    } for r in rows])
    st.dataframe(table, hide_index=True, use_container_width=True)

    counts: Dict[str, int] = {}
    for row in rows:
        counts[row.status] = counts.get(row.status, 0) + 1
    tally = " · ".join(f"**{count}** {status}" for status, count in sorted(counts.items()))
    used = sum(1 for r in rows if r.used)
    st.markdown(f"{len(rows)} findings in: {tally}. Out of those, **{used}** appear in the "
                f"stored report.")
    st.caption("\"Left out\" is arithmetic, not criticism: a finding can be true, recorded, "
               "and simply not part of the document someone chose to write. A recommendation "
               "is the model's own account of what it used — it is checked for existence "
               "here, not for honesty.")


def _draw_tie_out(fingerprint: str, scope: str, factor: str) -> None:
    """The other direction: a figure out of a stored document, walked back to its source."""
    with st.expander("Tie a figure in an issued report back to its source", expanded=False):
        st.caption("**In:** a figure you saw in a document. **Done:** an exact search of the "
                   "stored bytes, never a re-render. **Out:** the lines it appears in, and "
                   "what produced them.")
        reports = _records.reports(fingerprint=fingerprint, scope=scope, factor=factor, limit=5)
        if not reports:
            st.info("No report has been issued for this view yet.")
            return
        label = {f"{r.name} · {r.short} · {r.created}": r for r in reports}
        chosen = st.selectbox("Which stored report?", list(label), index=0)
        phrase = st.text_input("Figure or phrase to find in it", key="tie_out_phrase",
                               placeholder="for example: 1.184")
        if st.button("Trace it", key="tie_out_go", disabled=not phrase.strip()):
            report = label[chosen]
            body = _records.report_bytes(report.sha)
            if not body:
                st.error(f"The stored file for `{report.short}` cannot be read from disk, "
                         "so there is nothing to search. The report exists in the record; "
                         "its bytes are what is missing.")
                return
            hits = [line for line in body.splitlines() if phrase.strip() in line][:4]
            if not hits:
                st.warning(f"`{phrase}` does not appear in `{report.name}`. The stored "
                           "document is searched character for character, not approximately.")
                return
            st.markdown(f"**In** — `{phrase}` found on {len(hits)} line(s) of "
                        f"`{report.short}`:")
            for line in hits:
                st.code(line.strip()[:220], language="markdown")
            st.markdown("**Out** — what produced those lines:")
            for line in _audit_trail.tie_out(phrase, sha=report.sha):
                st.markdown(f"&nbsp;&nbsp;→ {line}", unsafe_allow_html=True)
        st.caption("The search is exact text in the stored bytes — the same file the "
                   "download button gave you, never a re-render of it.")
