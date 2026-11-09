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
from pipeline.insights._store import RECOMMENDATIONS, get, put
from pipeline.insights.provider import probe
from pipeline.slides.slide_06_llm_recommendations import _runner
from pipeline.slides.slide_06_llm_recommendations._schema import AnalystResult

_PRIORITY_LABEL = {1: "1 · act now", 2: "2 · near term", 3: "3 · monitor"}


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

    actions = st.columns([1.1, 1.35, 1.35, 3.2])
    pressed = actions[0].button("Generate recommendations", type="primary", width="stretch")
    thinking = actions[1].selectbox(
        "Reasoning depth",
        options=("fast", "full"),
        index=0 if llm_cfg.thinking != "on" else 1,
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
            with st.status(f"Asking the model {samples} time(s)…", expanded=True) as status:
                started = time.perf_counter()
                fresh, diag, ok = [], {}, 0
                for index in range(samples):
                    # Every sampling of a multi-sampling press is a fresh call. Serving one
                    # of them from the cache would inflate the count that the whole advice tab
                    # is built on, and the record would say "10 of 10" about one call.
                    fresh, diag = _runner.run_all_analysts(
                        store, progress=st.write, thinking=thinking,
                        use_cache=(samples == 1))
                    ok = sum(1 for r in fresh if r.ok)
                    _record_judgement(fresh, llm_cfg=llm_cfg,
                                      batch=f"{time.strftime('%Y-%m-%dT%H:%M:%S')}#{index + 1}")
                    st.write(f"sampling {index + 1} of {samples} — {ok}/{len(fresh)} answered "
                             f"in {time.perf_counter() - started:,.0f} s so far")
                elapsed = time.perf_counter() - started
                put(RECOMMENDATIONS, {
                    "signature": signature,
                    "results": [r.to_dict() for r in fresh],
                    "diagnostics": diag,
                })
                results, diagnostics, stale = fresh, diag, False
                status.update(label=f"{samples} sampling(s), {ok}/{len(fresh)} answered, "
                                    f"in {elapsed:,.0f} s",
                              state="error" if ok == 0 else "complete")

    if results is None:
        actions[2].info(
            "No recommendations generated yet. Press **Generate recommendations** — the "
            "deterministic statistics are calculated first, then each analyst is asked a "
            "separate question about them.",
            icon="💡",
        )
        return None, diagnostics, False

    if stale:
        actions[2].warning(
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

    controls = st.columns([1.5, 1.7, 1.8, 2.6])
    subject = controls[0].selectbox(
        "Subject", subjects, index=subjects.index(scope) if scope in subjects else 0,
        help="Advice is counted per subject: a TPD point and a CI point are answers about "
             "different things.")
    share = controls[1].slider(
        "Show advice from", 20, 80, int(cons.DEFAULT_SHARE * 100), 5,
        help="The share of samplings a point needs before it is listed as advice. Half is "
             "the default because half is what a reader reads as a majority. It is a "
             "presentation choice; nothing is deleted by falling below it.") / 100
    strict = controls[2].checkbox(
        "Require 95% confidence", value=False,
        help="Ask the stricter question: not 'did half the samplings say it' but 'is the "
             "underlying rate above half'. At a handful of samplings this refuses most "
             "points — 4 of 7 has a true rate anywhere plausible between 25% and 84% — which "
             "is the honest state of a small sample, not a malfunction.")
    data = cons.for_view(fingerprint=fingerprint, scope=scope, factor=factor, subject=subject,
                         prompt_versions=versions, analysts=wanted, share=share,
                         require_confidence=strict)
    total = data["samplings"]
    adopted, exempt, hidden = data["adopted"], data["exempt"], data["hidden"]
    controls[3].markdown(
        f"**{total}** comparable sampling(s) for this view · threshold "
        f"**{'true rate above' if strict else 'at least'} {int(share * 100)}%**"
        + (f" · {len(data['incomparable'])} set aside as a different question"
           if data["incomparable"] else ""))
    if data["incomparable"]:
        st.caption("Set aside because they were asked differently: "
                   + "; ".join(sorted(set(data["incomparable"].values())))
                   + ". Pooling them would blend two questions into one share.")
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
            _claim_block(claim, share, strict, shown=True)
        if exempt:
            st.markdown(
                "**Below the threshold and listed anyway, because these are instructions.** A "
                "check that came back in a third of the samplings is a weak statement about "
                "the data and a perfectly reasonable thing still to do.")
            for claim in exempt:
                _claim_block(claim, share, strict, shown=False)
        if hidden:
            st.caption(f"{len(hidden)} point(s) raised by fewer than {int(share * 100)}% of "
                       f"the samplings are not shown here — Everything recorded tab.")
    with tab_all:
        if not data["all"]:
            st.caption("No advice recorded for this subject yet.")
        for claim in data["all"]:
            _claim_block(claim, share, strict, shown=claim in adopted or claim in exempt,
                         list_all=True)


def _claim_block(claim, share: float, strict: bool, *, shown: bool,
                 list_all: bool = False) -> None:
    """One claim, its count as a bar, and the model's own sentence underneath it."""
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
            f"padding-left:.7rem'><b>{claim.identity}</b>"
            f"<div style='color:#6b7889;font-size:.86rem'>{claim.kind} · "
            f"{', '.join(claim.analysts)} · {len(claim.wordings)} wording(s)"
            + (f" · 95% range {int(lower * 100)}–{int(upper * 100)}%" if list_all else "")
            + "</div></div>",
            unsafe_allow_html=True)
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
    with cols[1]:
        st.markdown(bar + count, unsafe_allow_html=True)
    if strict and not claim.firm and claim.share >= share:
        cols[2].markdown("⚠")


def render_recommendations(results: List[AnalystResult], diagnostics: Dict[str, str],
                           *, store=None, llm_cfg=None) -> None:
    """The count across samplings first, then the latest sampling in full."""
    if store is not None and llm_cfg is not None:
        render_consensus(store, llm_cfg)
        st.divider()

    failed = [r for r in results if not r.ok]
    if failed:
        st.warning(
            "Analyst(s) returned nothing: " + "; ".join(f"`{r.analyst}` — {r.error}" for r in failed),
            icon="⚠️",
        )

    with st.expander("The latest sampling in full", expanded=False):
        """Every recommendation from the most recent asking, with its citations.

        The counts above are the finding; this is the evidence they were counted from,
        shown at full length so a single number in a tally can always be read back
        into the sentence it came from.
        """
        for result in results:
            if not result.ok or not result.recommendations:
                continue
            st.subheader(result.label)
            ordered = sorted(result.recommendations, key=lambda r: (r.priority, r.subject))
            for recommendation in ordered:
                badge = _PRIORITY_LABEL.get(recommendation.priority, f"{recommendation.priority}")
                st.markdown(
                    f"<div style='border-left:4px solid #2b6cb0;padding-left:.7rem;margin:.4rem 0'>"
                    f"**{badge} · {recommendation.subject}** — {recommendation.headline}</div>",
                    unsafe_allow_html=True,
                )
                if recommendation.actions:
                    for action in recommendation.actions:
                        st.markdown(f"&nbsp;&nbsp;&nbsp;• {action}")
                if recommendation.rationale:
                    st.caption(f"_{recommendation.rationale}_")

                foot = []
                if recommendation.citations:
                    foot.append("**Cites:** " + ", ".join(f"`{c}`" for c in recommendation.citations))
                foot.append(f"confidence: {recommendation.confidence}")
                st.caption(" · ".join(foot))

                if not recommendation.clean:
                    st.error(
                        "⚠️ Figure(s) not present in the fact sheet given to the model: "
                        + ", ".join(f"`{value}`" for value in recommendation.unsourced)
                        + ". Treat this item as unverified — do not copy it into a report.",
                    )
            st.divider()

    if all(not r.recommendations for r in results):
        st.info("No analysts produced usable recommendations for this view.")


def render_prompt_view(results: List[AnalystResult], diagnostics: Dict[str, str]) -> None:
    """Model configuration in force, plus each call's raw reply and cost."""
    st.subheader("Model in force")
    st.table([{"Setting": key.replace("_", " ").title(), "Value": value}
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
                      repeat_sample: bool = False, batch: Optional[str] = None) -> None:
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
        store = st.session_state.get("data_store") or {}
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
                repeat_sample=repeat_sample or already)
    except Exception:  # noqa: BLE001 - the page still stands without the record
        pass
