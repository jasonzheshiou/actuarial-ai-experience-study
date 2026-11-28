"""
_render.py — the recommendations panel, and the transparency tab behind it.

Two tabs, deliberately paired. Tab one is advice; tab two is the exact prompt sent, the
exact text returned, the completion cap in force, and the token cost of every call.
Anyone who disputes a recommendation should be able to see the question that produced
it, which is also the fastest way to improve a prompt that is underperforming.

A recommendation whose figures cannot be found in the fact sheet is shown with a
warning naming the invented numbers rather than being suppressed: hiding it would lose
real signal, and trusting it silently would be worse than neither.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

import streamlit as st

from pipeline.insights._config import load_llm_config
from pipeline.insights import _knowledge
from pipeline.insights._store import RECOMMENDATIONS, get, put
from pipeline.insights.provider import probe
from pipeline.slides._knowledge_ui import knowledge_toggle
from pipeline.slides.slide_06_llm_recommendations import _jobs, _render_cards, _runner
from pipeline.slides.slide_06_llm_recommendations._schema import AnalystResult

#: The default of every Subject picker on this slide: see everything, drill into one
#: line — Death, TPD, IP, CI, IP Termination — only when wanted.
ALL_SUBJECTS = "All subjects"


def panel_signature(store) -> str:
    """Identity of "the advice for the current view"."""
    stats = _runner.ensure_statistics(store)
    ledger = _runner.build_facts(store)
    return f"{stats.key}:{len(ledger.text)}:{ledger.facts}"


def _cost_line(store, llm_cfg, samples: int, thinking: str) -> str:
    """
    What this press will cost, measured from recorded calls rather than from a typed guess.

    The number is the median of recent calls made under the *same* reasoning depth and the
    same findings scope, because both change the price and an estimate that ignores them is
    wrong by an order of magnitude. With no history to learn from the honest answer is that
    there is no number, and the page says so instead of inventing a friendly one.
    """
    from pipeline.insights import _records

    ledger_chars = len(_runner.build_facts(store).text)
    block = _runner.ensure_statistics(store).for_prompt(llm_cfg.prompt_findings)
    detail = (f"Prompt per call: fact sheet {ledger_chars:,} + findings {len(block):,} "
              f"characters, scope `{llm_cfg.prompt_findings}`, "
              f"{len(llm_cfg.analyst_ids())} analyst(s) in series.")
    measured = _records.recent_call_latency(
        thinking="off" if thinking == "fast" else "on",
        findings_scope=llm_cfg.prompt_findings)
    if not measured.get("n"):
        return (f"**No recorded calls at these settings yet** — the first run is the "
                f"measurement. {detail}")
    per_run = measured["median_ms"] / 1000.0 * max(1, len(llm_cfg.analyst_ids()))
    total = per_run * samples
    line = (f"**≈ {_hm(total)}** for {samples} sampling(s) — {_hm(per_run)} each, measured "
            f"from {measured['n']} recorded call(s), last at {measured['last_created']}. "
            f"The local server answers one request at a time, so this is a queue, not a "
            f"parallel batch.")
    if total > 3600:
        line += "\n\n:orange[Over an hour of model time. Worth checking the count is what "
        line += "you want before pressing.]"
    return line + "\n\n" + detail


def _hm(seconds: float) -> str:
    """Seconds as '2 min 5 s' — a run count is chosen by eye, not by arithmetic."""
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return f"{seconds} s"
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min {rest:02d} s" if rest else f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


def _job_lines(job: dict) -> list:
    with _jobs._LOCK:
        return list(job["lines"])


def _job_panel(job: dict) -> None:
    """
    Tick only while there is something to tick for.

    A run_every fragment refreshes forever once mounted; the old always-live panel
    kept the page polling seconds after a generation had been collected (and
    forever after it had failed) — the "something is always calculating" symptom.
    """
    if (job["status"] == "running"
            or (job["status"] == "done" and (not job["stored"] or not job["seen"]))):
        _job_panel_live(job)
    else:
        _job_panel_static(job)


@st.fragment(run_every=4)
def _job_panel_live(job: dict) -> None:
    """
    Live view of the background generation: refreshes itself every few seconds, so
    "is it still running?" is answered without touching anything. Leaving the page
    costs nothing — the worker is independent; returning re-renders this fragment
    from the job's own state, and the collection happens on the first look after it
    ends: results move into the session once, a toast says so once, and the page
    reloads so the cards below are drawn from the new sampling.
    """
    elapsed = (job["finished"] or time.perf_counter()) - job["started"]
    lines = _job_lines(job)
    if job["status"] == "running":
        with st.status(f"Generating in the background — {job['done']} of {job['total']} "
                       f"sampling(s) recorded · {elapsed:,.0f} s so far", expanded=True):
            for line in lines:
                st.write(line)
            st.write("Safe to leave this page — generation continues on the server and "
                     "every finished sampling is recorded the moment it lands.")
        return

    if job["status"] not in ("running", "done") and not job["seen"]:
        job["seen"] = True
        st.rerun()  # hand the failed state to the quiet panel instead of re-ticking here

    done_ok = job["status"] == "done"
    with st.status(f"Generation {'complete' if done_ok else 'failed'} in {elapsed:,.0f} s",
                   state="complete" if done_ok else "error",
                   expanded=not done_ok):
        for line in lines:
            st.write(line)

    if job["results"] is not None and not job["stored"]:
        put(RECOMMENDATIONS, {"signature": job["signature"], "results": job["results"],
                              "diagnostics": job["diagnostics"]})
        job["stored"] = True
    if job["stored"] and not job["seen"]:
        job["seen"] = True
        st.toast(f"Recommendations ready — {job['answered']} answered per sampling, "
                 f"{job['total']} sampling(s), {elapsed:,.0f} s.",
                 icon="✅" if done_ok else "⚠️")
        st.rerun()  # the cards below the gate are drawn from the freshly stored results
    elif job["stored"]:
        st.caption(f"{'✅' if done_ok else '⚠️'} Last generation: {job['total']} sampling(s), "
                   f"{job['answered']} answered each, {elapsed:,.0f} s.")


def _job_panel_static(job: dict) -> None:
    """Quiet record of the last finished generation — no timer, no polling."""
    elapsed = (job["finished"] or time.perf_counter()) - job["started"]
    done_ok = job["status"] == "done"
    with st.status(f"Generation {'complete' if done_ok else 'failed'} in {elapsed:,.0f} s",
                   state="complete" if done_ok else "error", expanded=False):
        for line in _job_lines(job):
            st.write(line)
    if done_ok:
        st.caption(f"✅ Last generation: {job['total']} sampling(s), "
                   f"{job['answered']} answered each, {elapsed:,.0f} s.")
    else:
        st.caption("⚠️ The last generation did not finish cleanly — the box above holds "
                   "the detail. Press Generate to try again.")


def render_gate(store) -> Tuple[Optional[List[AnalystResult]], Dict[str, str], bool]:
    """
    Status line plus the Generate control.

    Returns ``(results, diagnostics, stale)``. ``results`` is ``None`` when nothing has
    been generated yet, which the caller renders as an empty-state instruction.
    """
    llm_cfg = load_llm_config()
    caps, error = probe(llm_cfg)

    if not llm_cfg.enabled:
        st.warning(
            "The LLM layer is switched off (`[llm] enabled = false` in config.toml). "
            "The Statistical Screen still gives you every number behind these recommendations.",
            icon="🔌",
        )
    elif error:
        st.error(f"Model endpoint `{llm_cfg.base_url}` is not answering: {error}", icon="🔌")
    else:
        st.success(
            f"Model `{caps.model}` at `{llm_cfg.base_url}` — {caps.describe()}. "
            f"Requests are sent at the **full reported ceiling**: "
            f"max_tokens={llm_cfg.resolved_max_tokens(caps):,} inside a "
            f"{llm_cfg.resolved_context(caps):,} token window, "
            f"shrinking only if a prompt grows large enough to threaten it.",
            icon="🧠",
        )

    signature = panel_signature(store)
    stored = get(RECOMMENDATIONS)
    results, diagnostics = _rehydrate(stored)
    stale = bool(results) and stored.get("signature") != signature

    # A background generation is not a lock on the page — but it is a lock on the
    # endpoint: a second press while one runs only doubles calls for the same data,
    # so the button says what is happening instead of starting an unintended second.
    job = _jobs.get(_jobs.key_for_session())
    running = bool(job and job["status"] == "running")

    actions = st.columns([1.1, 1.35, 1.35, 3.2])
    pressed = actions[0].button(
        "Generate recommendations" if not running else f"Generating… {job['done']}/{job['total']}",
        type="primary", width="stretch", disabled=running,
        help=("Generation runs on the server, not on this page: switch slides, refresh, "
              "close the tab — every finished sampling is still recorded, and this button "
              "frees up when the run ends."))
    thinking = actions[1].selectbox(
        "Reasoning depth",
        options=("fast", "full"),
        # Full reasoning is the default: the depth changes judgement and wording, and
        # a reviewer should get the more considered answer unless they opt into the
        # cheaper one. fast stays listed and one click away.
        index=1,
        format_func=lambda mode: "fast — no thinking tokens" if mode == "fast" else "full reasoning",
        help=(
            "Measured on this bundle against the local server: a fast call is about 24 s "
            "and 1k completion tokens, a full-reasoning call about 185 s and 9k, for "
            "materially similar conclusions. Either way every figure quoted comes from "
            "the statistical screen, so this changes judgement and wording, not numbers."
        ),
    )
    samples = actions[2].slider(
        "Samplings", 1, 25, 1,
        help=(
            "How many times to ask the same question. One answer is an anecdote: the "
            "advice tab counts how many samplings made each point, and a point made once "
            "in ten is a different claim from a point made ten in ten. Each sampling is a "
            "real call — a cached repeat would report agreement it did not earn."
        ),
    )
    actions[3].markdown(_cost_line(store, llm_cfg, samples, thinking))

    if pressed:
        if error:
            st.error("Cannot generate while the model endpoint is unreachable.", icon="⛔")
        else:
            # The loop itself lives in _jobs off this thread: a page rerun can no
            # longer cancel it, because it was never on the page.
            job = _jobs.start(store, samples, thinking, signature=signature,
                              key=_jobs.key_for_session())

    if job is not None:
        _job_panel(job)

    if results is None:
        # Full width, not crammed into the Samplings column: this line is the whole
        # instruction for a first-time reader, and a third-width info box wrapped it
        # into six unreadable lines beside the slider. With a run in flight the panel
        # above already says what is happening — this line would contradict it.
        if not (job and job["status"] == "running"):
            st.info(
                "Nothing generated yet. Press **Generate recommendations** — the statistics "
                "already calculated for this view are reused as they stand, and are only "
                "calculated now if this view has never had them. Each analyst is then asked "
                "its own question about them.",
                icon="💡",
            )
        return None, diagnostics, False

    if stale:
        st.warning(
            "These were generated for a different measure/factor/window. Regenerate to "
            "match the current view.",
            icon="⚠️",
        )
    return results, diagnostics, stale


def render_consensus(store, llm_cfg) -> None:
    """
    What repeated samplings agree on, above a line the reader can move.

    Two tabs, and the second one is what makes the first honest. The advice tab shows only
    what cleared the threshold, which is the right default — ten points of which six are
    noise teach nothing. The Everything tab lists every point recorded with the reason each
    was shown or hidden, so a reader can disagree with the threshold without leaving the page
    and "nothing else was raised" can never be mistaken for "the rest was hidden". Hiding is
    a presentation choice and nothing more: the audit trail keeps every wording regardless.
    """
    from pipeline.helpers._measure import selected_factor, selected_measure
    from pipeline.slides.slide_06_llm_recommendations import _consensus as cons
    from pipeline.slides.slide_06_llm_recommendations.analysts import catalogue

    meta = store.get("bundle_meta") or {}
    fingerprint = str(meta.get("fingerprint") or "")
    scope, factor = selected_measure(store), selected_factor()
    wanted = list(llm_cfg.analyst_ids())
    versions = sorted({c["version"] for c in catalogue() if c["id"] in wanted})
    subjects = cons.subjects_for_view(fingerprint=fingerprint, scope=scope, factor=factor)
    if not subjects:
        st.caption("Nothing recorded to count yet. Each sampling you run adds to this.")
        return
    # The claims' citations point at calculated findings of the current view; the
    # figures those findings draw are what each claim's picture must be. Reused
    # as they stand, never recomputed if this view already has them.
    try:
        report = _runner.ensure_statistics(store)
    except Exception:  # noqa: BLE001 - counts stand without the pictures
        report = None
    # Curation from the consensus view binds to the same content hash as everything
    # else: the claim is an insight about *these bytes*, and follows them.
    data_sha, fingerprint = _knowledge.data_identity(store)

    controls = st.columns([1.8, 1.9, 3.2])
    picked = controls[0].selectbox(
        "Subject", [ALL_SUBJECTS] + subjects,
        help="Advice is counted per subject: a TPD point and a CI point are answers about "
             "different things. All subjects lists them together, each labelled with its "
             "own line.")
    share = controls[1].slider(
        "Show advice from", 5, 100, int(cons.DEFAULT_SHARE * 100), 5,
        help="The share of samplings a point needs before it is listed as advice. Half is "
             "the default because half is what a reader reads as a majority. It is a "
             "presentation choice; nothing is deleted by falling below it. The 95% range "
             "printed beside every count says how much that small sample can actually "
             "support — no second threshold needed.") / 100
    show_all = picked == ALL_SUBJECTS
    data = cons.for_view(fingerprint=fingerprint, scope=scope, factor=factor,
                         subject=None if show_all else picked,
                         prompt_versions=versions, analysts=wanted, share=share)
    total = data["samplings"]
    adopted, exempt, hidden = data["adopted"], data["exempt"], data["hidden"]
    controls[2].markdown(
        f"**{total}** comparable sampling(s) for this view · a point is listed when "
        f"**at least {int(share * 100)}%** of the samplings made it"
        + (f" · {len(data['incomparable'])} set aside as a different question"
           if data["incomparable"] else ""))
    if data["incomparable"]:
        st.caption("Set aside because they were asked differently: "
                   + "; ".join(sorted(set(data["incomparable"].values())))
                   + ". Pooling them would blend two questions into one share.")
    if data["all"]:
        # A slider that changes nothing looks broken even when it is perfectly
        # wired. So the caption speaks in the record's own numbers, live at the
        # current setting: what is listed, where the nearest point that a move
        # WOULD change sits, and in which direction to move to reach it.
        v = int(share * 100)
        pts = sorted((round(c.share * 100) for c in data["all"]), reverse=True)
        listed = [s for s in pts if s >= v]
        hid = [s for s in pts if s < v]
        msg = f"🎚️ At {v}% this view lists **{len(listed)} of {len(pts)}** recorded points"
        if listed:
            msg += f" — shares {min(listed)}% to {max(listed)}%"
            nxt_up = min(listed)
            if nxt_up + 5 <= 100:
                msg += f"; raising to {nxt_up + 5}% would move the {nxt_up}% point(s) to Everything recorded"
        if hid:
            nearest = hid[0]
            reach = nearest // 5 * 5
            if reach >= 5:
                msg += f". The nearest hidden point sits at {nearest}% — lower the slider to {reach}% to list it"
            else:
                msg += f". The nearest hidden point sits at {nearest}%, below this slider's reach"
        st.caption(msg)
    if total == 0:
        st.info("Nothing comparable recorded under this prompt yet. The samplings you run "
                "will be the count.", icon="ℹ️")
        return

    tab_advice, tab_all = st.tabs(["Advice", f"Everything recorded ({len(data['all'])})"])
    with tab_advice:
        if not adopted and not exempt:
            st.warning(
                f"No point reached {int(share * 100)}% of {total} samplings. That is not an "
                f"empty result: the model disagreed with itself, which is the strongest "
                f"signal here that this view needs a person rather than a sentence. Highest "
                f"support was {max((c.count for c in data['all']), default=0)} of {total}.",
                icon="⚠️")
        for claim in adopted:
            _claim_block(claim, share, shown=True, show_subject=show_all,
                         report=report, key_ns="advice",
                         data_sha=data_sha, fingerprint=fingerprint)
        if exempt:
            st.markdown(
                "**Below the threshold and listed anyway, because these are instructions.** A "
                "check that came back in a third of the samplings is a weak statement about "
                "the data and a perfectly reasonable thing still to do.")
            for claim in exempt:
                _claim_block(claim, share, shown=False, show_subject=show_all,
                             report=report, key_ns="advice-exempt",
                             data_sha=data_sha, fingerprint=fingerprint)
        if hidden:
            st.caption(f"{len(hidden)} point(s) raised by fewer than {int(share * 100)}% of "
                       f"the samplings are not shown here — Everything recorded tab.")
    with tab_all:
        if not data["all"]:
            st.caption("No advice recorded for this subject yet.")
        for claim in data["all"]:
            _claim_block(claim, share, shown=claim in adopted or claim in exempt,
                         show_subject=show_all, list_all=True,
                         report=report, key_ns="all",
                         data_sha=data_sha, fingerprint=fingerprint)


def _claim_block(claim, share: float, *, shown: bool, show_subject: bool = False,
                 list_all: bool = False, report=None, key_ns: str = "",
                 data_sha: str = "", fingerprint: str = "") -> None:
    """
    One claim, its count as a bar, and the model's own sentence underneath it.

    The 95% range is printed on every count, not behind a checkbox: it was the
    stricter alternative to the share threshold, and a reader who can see that 4 of 7
    might be anywhere between 25% and 84% does not need a second control to ask the
    same question. A ⚠ marks a claim whose observed share clears the threshold but
    whose range straddles it — listed, but not yet solid.

    A claim that cites calculated findings gets its figure drawn between the claim
    and the model's wording — insight first, then the picture, in exactly the
    Statistical Screen's format (same evidence, same severity colour). A claim
    that cites nothing calculated gets no picture: an honest absence beats a
    decorative one.
    """
    _point, lower, upper = claim.interval
    width = max(2, int(round(120 * claim.share)))
    colour = "#2f6f8f" if shown else "#b9c4d0"
    bar = (f"<div style='background:#e9eef3;border-radius:3px;height:15px;width:120px'>"
           f"<div style='background:{colour};width:{width}px;height:15px;border-radius:3px'>"
           f"</div></div>")
    count = (f"<div style='text-align:right;font-size:1.05rem;font-weight:600'>"
             f"{claim.count} / {claim.total_samplings}"
             f"<span style='color:#6b7889;font-weight:400'> · "
             f"{int(round(claim.share * 100))}%</span></div>")
    cols = st.columns([7.2, 1.6, 0.4])
    with cols[0]:
        st.markdown(
            f"<div style='border-left:4px solid {'#2f6f8f' if shown else '#d8dfe7'};"
            f"padding-left:.7rem'><b>"
            + (f"{claim.subject} · " if show_subject else "")
            + f"{claim.identity}</b>"
            f"<div style='color:#6b7889;font-size:.86rem'>{claim.kind} · "
            f"{', '.join(claim.analysts)} · {len(claim.wordings)} wording(s)"
            f" · 95% range {int(lower * 100)}–{int(upper * 100)}%"
            "</div></div>",
            unsafe_allow_html=True)
        cited = (_render_cards.resolve_citations(claim.citations, report)
                 if report is not None else [])
        if cited:
            finding = _render_cards.pick_figure_finding(
                cited, statement=f"{claim.subject} · {claim.identity}. {claim.wording}")
            if finding is not None:
                _render_cards.render_figure(
                    finding, f"cons::{key_ns}::{claim.subject}::{claim.identity}")
        st.caption(f"“{claim.wording}”")
        if claim.figures:
            st.caption("figures quoted: " + ", ".join(f"`{f}`" for f in claim.figures[:4]))
        if claim.unsourced:
            st.error("Figures here that were not in the block given to the model: "
                     + ", ".join(f"`{v}`" for v in claim.unsourced)
                     + ". Treat as unverified.", icon="⚠️")
        if list_all and not shown:
            st.caption(f"hidden: {claim.count} of {claim.total_samplings} is under "
                       f"{int(share * 100)}%")

        # The same report button the statistical screen puts on its cards, on the
        # claim itself: what a reviewer adds from the consensus view is report
        # content; what was merely counted is not. The claim's resolved citations
        # go into ``matches``, so "is this the same insight as something already
        # added?" has one answer everywhere it is asked.
        claim_ref = f"consensus|{claim.subject}|{claim.identity}"
        matches = ", ".join(f.id for f in cited)
        selection = _knowledge.selection(data_sha) if data_sha else None
        known = _knowledge.has(_knowledge.LLM, claim_ref, data_sha)
        if selection is not None and cited:
            overlap_stat = [f.id for f in cited if f.id in selection.stat]
            if overlap_stat and not known:
                st.caption("📚 The same insight is already in the report knowledge base as "
                           "calculated "
                           + ("finding" if len(overlap_stat) == 1 else "findings")
                           + " " + ", ".join(f"`{f}`" for f in overlap_stat[:3])
                           + " — adding this claim writes what the samplings agree on "
                             "beside it, not a second copy of the finding.")
            elif overlap_stat:
                st.caption("Both are curated for this data: "
                           + ", ".join(f"`{f}`" for f in overlap_stat[:3])
                           + " contribute the numbers in their section; this claim "
                             "contributes what the repeated samplings agree, labelled "
                             "as model commentary.")
            overlap_rec = [e.ref for e in selection.entries
                           if e.kind == _knowledge.LLM
                           and not str(e.ref).startswith("consensus|")
                           and set(e.match_ids) & {f.id for f in cited}]
            if overlap_rec and not known:
                st.caption("🤖 The same insight is already in the report as curated model "
                           "advice — adding this claim also adds what repeated samplings "
                           "independently agreed on.")
        knowledge_toggle(
            st, kind=_knowledge.LLM, ref=claim_ref,
            data_sha=data_sha, fingerprint=fingerprint,
            subject=str(claim.subject or ""), headline=str(claim.identity or ""),
            matches=matches,
            key=f"kbcons::{key_ns}::{claim.subject}::{claim.identity}")
    with cols[1]:
        st.markdown(bar + count, unsafe_allow_html=True)
    if shown and claim.share >= share and claim.interval[1] < share:
        cols[2].markdown("⚠")


def render_recommendations(results: List[AnalystResult], diagnostics: Dict[str, str],
                           *, store=None, llm_cfg=None) -> None:
    """
    The advice as insight cards, in the Statistical Screen's format.

    The subject-grouped claim list and the raw "latest sampling in full" dump are
    gone by review: the page now reads like *Calculated findings* — the insight
    first, the figure it cites underneath, and recommendations that cite the same
    figure sharing one picture below their combined text. Every card also says
    whether statistical evidence identified it before or the model added it new.
    """
    failed = [r for r in results if not r.ok]
    if failed:
        st.warning(
            "Analyst(s) returned nothing: " + "; ".join(f"`{r.analyst}` — {r.error}" for r in failed),
            icon="⚠️",
        )

    if store is not None:
        report = _runner.ensure_statistics(store)
        subjects = sorted({rec.subject for result in results if result.ok
                           for rec in result.recommendations if rec.subject})
        picked = ALL_SUBJECTS
        if len(subjects) > 1:
            picked = st.selectbox(
                "Subject", [ALL_SUBJECTS] + subjects,
                help="Keep All subjects to see every recommendation, or focus the cards "
                     "below on one line — Death, TPD, IP, CI, IP Termination.")
        _render_cards.render_cards(
            results, report, subject=None if picked == ALL_SUBJECTS else picked,
            store=store)
        return

    if all(not r.recommendations for r in results):
        st.info("No analysts produced usable recommendations for this view.")


def render_prompt_view(results: List[AnalystResult], diagnostics: Dict[str, str]) -> None:
    """Model configuration in force, plus each call's raw reply and cost."""
    st.subheader("Model in force")
    # Values arrive as whatever the runner recorded; one stray int in an all-string
    # column makes pyarrow refuse the whole table and Streamlit paints a red
    # exception where the config table should be. Strings in, table renders.
    st.table([{"Setting": key.replace("_", " ").title(), "Value": str(value)}
              for key, value in diagnostics.items() if key != "analysts"])

    st.caption(
        "Context and completion limits are read from the endpoint at "
        "`/v1/models` rather than hard-coded, so a server restarted with a different "
        "`--max-tokens-cap` is picked up without a code change."
    )

    st.subheader("Per-analyst outcome")
    rows = [{
        "Analyst": r.analyst,
        "Label": r.label,
        "Ok": "yes" if r.ok else "no",
        "Items": len(r.recommendations),
        "Model": r.model,
        "asked for": f"{r.max_tokens_sent:,}",
        "prompt tokens": f"{r.prompt_tokens:,}",
        "tokens": f"{r.total_tokens:,}",
        "ms": f"{r.latency_ms:,.0f}",
        "prompt v": r.prompt_version,
        "error": r.error[:80],
    } for r in results]
    st.dataframe(rows, width="stretch", hide_index=True)

    for result in results:
        with st.expander(f"raw reply · {result.analyst}", expanded=False):
            st.caption(
                f"model `{result.model}` · {result.total_tokens:,} tokens · prompt "
                f"{result.prompt_tokens:,} · asked for {result.max_tokens_sent:,} "
                f"completion tokens · {result.latency_ms:,.0f} ms"
            )
            if result.truncated:
                st.warning(
                    "This reply was cut off when it ran out of completion budget, so it "
                    "is incomplete. Nothing was retried — a second identical request "
                    "would be cut in the same place."
                )
            st.code(result.raw_text or "(empty)", language="json" if result.ok else "text")


def render_prompt_from_record(store) -> bool:
    """
    Rebuild the transparency view from the record, when this session never made the calls.

    True when a batch was found and drawn. Each stored call row carries its raw reply and
    its measurements — the same shape the live view draws — so the honesty of the tab no
    longer depends on a browser tab that may have closed, reloaded, or outlived a restart.
    """
    from pipeline.helpers._measure import selected_factor, selected_measure
    from pipeline.insights import _records
    from pipeline.slides.slide_06_llm_recommendations.analysts import catalogue

    meta = store.get("bundle_meta") or {}
    batch = _records.last_llm_batch(fingerprint=str(meta.get("fingerprint") or ""),
                                    scope=selected_measure(store),
                                    factor=selected_factor())
    calls = batch.get("calls") or []
    if not calls:
        return False
    labels = {c["id"]: c.get("label", "") for c in catalogue()}
    results = [AnalystResult(
        analyst=r["analyst"], label=labels.get(r["analyst"], ""), ok=bool(r["ok"]),
        error=r["error"],
        # The per-analyst table counts recommendations; the count was stored with
        # the call, so the count shows even though the structured advice lives in
        # the judgements table, not here.
        recommendations=[None] * int(r["items"] or 0),
        model=r["model"], latency_ms=float(r["latency_ms"] or 0.0),
        total_tokens=int(r["total_tokens"] or 0),
        max_tokens_sent=int(r["max_tokens_sent"] or 0),
        prompt_tokens=int(r["prompt_tokens"] or 0),
        finish_reason=r["finish_reason"], prompt_version=r["prompt_version"],
        raw_text=r["raw_text"]) for r in calls]
    st.info(
        f"Rebuilt from the record — batch **{batch['batch']}**, the most recent calls "
        f"recorded for this view. This browser session did not make them; the raw replies "
        f"and measurements below are exactly what was stored when they were made.",
        icon="📄")
    render_prompt_view(results, batch.get("diag") or {})
    return True


def _rehydrate(stored) -> Tuple[Optional[List[AnalystResult]], Dict[str, str]]:
    """Turn a stored artifact back into typed results."""
    if not stored:
        return None, {}
    from pipeline.slides.slide_06_llm_recommendations._schema import Recommendation

    results = []
    for payload in stored.get("results", []):
        results.append(AnalystResult(
            analyst=payload.get("analyst", ""),
            label=payload.get("label", ""),
            ok=bool(payload.get("ok", True)),
            error=payload.get("error", ""),
            model=payload.get("model", ""),
            latency_ms=float(payload.get("latency_ms") or 0.0),
            total_tokens=int(payload.get("total_tokens") or 0),
            max_tokens_sent=int(payload.get("max_tokens_sent") or 0),
            prompt_tokens=int(payload.get("prompt_tokens") or 0),
            finish_reason=str(payload.get("finish_reason") or ""),
            prompt_version=payload.get("prompt_version", ""),
            raw_text=payload.get("raw_text", ""),
            recommendations=[Recommendation.from_dict(r) for r in payload.get("recommendations", [])],
        ))
    return results, dict(stored.get("diagnostics") or {})


def _record_judgement(results: List[Any], *, llm_cfg: Any = None,
                      repeat_sample: bool = False, batch: Optional[str] = None,
                      store: Optional[dict] = None,
                      diag: Optional[dict] = None) -> None:
    """
    Write what the analysts concluded, what they said they were looking at, and what it cost.

    The run id is taken from the record rather than from another slide's session artifact:
    slides do not import each other, and the record is the one place that already knows
    which run was last for this view.

    The cost goes in beside the conclusions under the same batch stamp, because a latency
    that cannot be joined to the answer it belongs to is not evidence about that answer. One
    batch per press of the button, so a re-run is a second sample of the same run and stays
    visible as one.
    """
    try:
        from pipeline.insights import _records

        if not _records.is_enabled():
            return
        # The background worker passes its store in; a page-thread call falls back
        # to the session, which is only trustworthy inside a script run.
        store = store if store is not None else (st.session_state.get("data_store") or {})
        meta = store.get("bundle_meta") or {}
        from pipeline.helpers._measure import selected_factor, selected_measure

        rows = _records.runs(fingerprint=str(meta.get("fingerprint") or ""),
                             scope=selected_measure(store), factor=selected_factor(), limit=1)
        run_id = rows[0].id if rows else None
        # Asking twice about one run is a second sample of the same bundle, not a second
        # inspection of it. That is not a judgement call to make later from timestamps: if
        # the run already has a batch, this one is a repeat and is stored saying so.
        already = bool(_records.judgement_batches(run_id)) if run_id else False
        stamp = _records.record_judgement(run_id, results, batch=batch)
        if stamp and llm_cfg is not None:
            _records.record_llm_calls(
                run_id, results, batch=stamp, thinking=str(getattr(llm_cfg, "thinking", "")),
                findings_scope=str(getattr(llm_cfg, "prompt_findings", "")),
                repeat_sample=repeat_sample or already, diag=diag)
    except Exception:  # noqa: BLE001 - the page still stands without the record
        pass
