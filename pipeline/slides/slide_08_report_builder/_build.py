"""
_build.py — assemble a report from whichever sections are selected.

Two guarantees, both cheap and both necessary for a document that leaves the dashboard.
First: the statistics are computed as part of the build rather than reused from the
screen, so a report can never be built against a stale view. Second: model commentary is
labelled as model-generated in the document itself, with a provenance footer naming the
model and the bundle fingerprint — a report should not read as if a human verified
sentences a human never wrote.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from pipeline.helpers._cache import AnalysisConfig
from pipeline.helpers._measure import selected_factor, selected_measure
from pipeline.insights import _knowledge, _ledger
from pipeline.insights._config import load_llm_config
from pipeline.insights.stats import StatReport, StatContext, run_all


@dataclass
class ReportContext:
    """Everything a section may render, already resolved for one view."""

    store: Dict[str, Any]
    stats: StatReport
    ledger: _ledger.Ledger
    view: Dict[str, str]
    advice: List[Any] = field(default_factory=list)
    model_note: str = ""
    generated: str = ""
    #: Charts published by the figure plane for this view (layer 2's output, kept as
    #: files so this document can point at them instead of describing them).
    figures: List[Any] = field(default_factory=list)
    #: What the record holds about this view: the run it was written against, the
    #: comparison with the run before, recorded decisions and past questions.
    history: Dict[str, Any] = field(default_factory=dict)
    record_enabled: bool = True
    #: The reviewer's curation — what was added to the report knowledge base for this
    #: bundle on the Statistical Screen and the LLM Recommendations slide. The
    #: findings and advice sections are written *only* from this selection: a
    #: calculated finding becomes report content when a person adds it, not before.
    #: ``None`` means the knowledge base could not be opened, and the sections then
    #: fall back to the full run rather than silently writing nothing.
    knowledge: Optional[_knowledge.Selection] = None
    #: The content hash of the bundle the curation was bound to — the report and its
    #: knowledge base describe the same bytes, and that bytes-level identity is what
    #: the document discloses alongside the generator's fingerprint.
    data_sha: str = ""
    #: Which findings and recommendations each section actually rendered, filled in as the
    #: document is written — see :meth:`cite`. A section reports its own usage at the
    #: moment it uses something; nothing here infers usage afterwards by matching text,
    #: because a trail assembled by guessing is a trail you cannot put your name to.
    citations: Dict[str, List[str]] = field(default_factory=dict)

    def cite(self, section: str, *ids: str) -> None:
        """Record that ``section`` used the thing identified by each id, once."""
        for identifier in ids:
            if not identifier:
                continue
            used = self.citations.setdefault(section, [])
            if identifier not in used:
                used.append(identifier)

    def curated_claims(self) -> list:
        """
        Consensus claims the reviewer added from the Advice view, if any.

        They enter the knowledge base as ``llm`` entries whose ref starts
        ``consensus|``: a claim is the model's advice as repeated samplings agreed
        on it, so it belongs with the advice half of the knowledge base — and its
        ``matches`` record which calculated findings it restates, so "is this the
        same insight?" answers itself against both halves, in both directions.
        """
        if self.knowledge is None:
            return []
        return [entry for entry in self.knowledge.entries
                if entry.kind == _knowledge.LLM and str(entry.ref).startswith("consensus|")]

    def known(self, findings) -> list:
        """
        The findings this report may write — the curated ones, in the order given.

        This is the whole gate: the report is written from what the reviewer added
        to the knowledge base, and a finding that was only ever calculated is not
        report content. The one exception is a knowledge base that cannot be
        opened at all: degrading to the full run is honest, silently producing an
        empty report is not.
        """
        if self.knowledge is None:
            return list(findings)
        return [f for f in findings if f.id in self.knowledge.stat]


def current_context(store, include_advice: bool = False, *,
                    include_figures: bool = True, include_history: bool = True) -> ReportContext:
    """
    Build the context for the live view.

    Recomputes rather than reading cached artifacts: a report that quietly used
    yesterday's findings would be worse than no report.
    """
    cfg = AnalysisConfig.from_store(store)
    scope, factor = selected_measure(store), selected_factor()
    fingerprint = str((store.get("bundle_meta") or {}).get("fingerprint") or "")

    stats = run_all(StatContext(store=store, cfg=cfg, scope=scope, factor=factor,
                                fingerprint=fingerprint))
    ledger = _ledger.build(store, scope=scope, factor=factor, cfg=cfg,
                           max_facts=load_llm_config().max_facts)

    # The reviewer's curation for the current bytes: the report writes only these.
    # Keyed on the bundle's content hash, not the generator fingerprint, so a data
    # change always yields a fresh knowledge base associated with the new data.
    data_sha, _fp = _knowledge.data_identity(store)
    knowledge = _knowledge.selection(data_sha)

    advice: List[Any] = []
    model_note = ""
    if include_advice:
        from pipeline.insights._store import RECOMMENDATIONS, get
        from pipeline.slides.slide_06_llm_recommendations._render import _rehydrate

        results, diagnostics = _rehydrate(get(RECOMMENDATIONS))
        for result in results or []:
            if result.ok:
                for recommendation in result.recommendations:
                    ref = f"{result.label or result.analyst}|{recommendation.id}"
                    if knowledge is not None and ref not in knowledge.llm:
                        continue        # advice enters a report only once a reviewer adds it
                    advice.append((result, recommendation))
        model_note = diagnostics.get("capabilities", "")

    figures: List[Any] = []
    if include_figures:
        from pipeline.insights import _figures

        figures = _figures.publish_view(store, scope=scope, factor=factor)

    history: Dict[str, Any] = {}
    record_enabled = True
    if include_history:
        from pipeline.insights import _records

        record_enabled = _records.is_enabled()
        if record_enabled:
            latest = _records.runs(fingerprint=fingerprint, scope=scope, factor=factor, limit=1)
            if latest:
                run = latest[0]
                history = {"run": run}
                history.update(_records.compare_runs(run.id))
                history["decisions"] = _records.decisions(run_id=run.id, limit=25)
                history["decisions_recent"] = _records.decisions(limit=25)
                history["conversations"] = _records.conversations(limit=3, fingerprint=fingerprint)
            else:
                history = {"run": None}

    return ReportContext(
        store=store,
        stats=stats,
        ledger=ledger,
        figures=figures,
        history=history,
        record_enabled=record_enabled,
        knowledge=knowledge,
        data_sha=data_sha,
        view={"measure": scope, "factor": factor,
              "window": f"{cfg.study_start} to {cfg.study_end}",
              "confidence": f"{cfg.confidence_level:.0%}",
              "numerator_basis": cfg.numerator_basis,
              "rate_scale": f"per {int(cfg.scale_factor):,}",
              "fingerprint": fingerprint},
        advice=advice,
        model_note=model_note,
        generated=datetime.now().strftime("%Y-%m-%d %H:%M"),
    )


def build(ctx: ReportContext, chosen: List[str]) -> str:
    """
    Render the selected sections into one markdown document.

    Parameters
    ----------
    ctx : ReportContext
    chosen : list of str
        Section ids to include, in any order — output order is each section's ``ORDER``.

    Returns
    -------
    str
        Markdown. Sections returning an empty string are omitted silently, which lets a
        section decline to write anything when its data is not present.
    """
    from pipeline.slides.slide_08_report_builder import sections as registry

    blocks: List[str] = []
    for module in registry.discover():
        section_id = getattr(module, "SECTION_ID", module.__name__.split(".")[-1])
        if chosen and section_id not in chosen:
            continue
        requires = getattr(module, "REQUIRES", "stats")
        if requires == "advice" and not ctx.advice and not ctx.curated_claims():
            continue
        try:
            body = (getattr(module, "build")(ctx) or "").strip()
        except Exception as exc:  # noqa: BLE001 - a failed section is noted, not fatal
            body = f"_{section_id} could not be rendered: {exc}_"
        if body:
            blocks.append(body)

    return "\n\n".join(blocks).strip() + "\n"


def footer(ctx: ReportContext) -> str:
    """Provenance block: what generated this, over what data, with what caveats."""
    counts = ctx.stats.counts()
    lines = [
        "---",
        "",
        f"- **Bundle fingerprint**: `{ctx.view.get('fingerprint') or 'unknown'}`",
        f"- **View**: {ctx.view.get('measure')} · {ctx.view.get('factor')} · "
        f"{ctx.view.get('window')} · {ctx.view.get('confidence')}",
        f"- **Statistics**: {len(ctx.stats.findings)} findings "
        f"({counts.get('material', 0)} material, {counts.get('watch', 0)} watch) "
        f"across {len(ctx.stats.detector_run)} deterministic detectors",
    ]
    if ctx.knowledge is not None:
        lines.append(
            f"- **Report knowledge base**: this document is written only from the "
            f"insights added to the knowledge base — {len(ctx.knowledge.stat)} "
            f"calculated finding(s) and {len(ctx.knowledge.llm)} model "
            f"recommendation(s), curated by the reviewer from the "
            f"{len(ctx.stats.findings)} findings this view calculated."
        )
        if getattr(ctx, "data_sha", ""):
            lines.append(
                f"- **Data snapshot**: the curation above belongs to these exact bytes "
                f"(content `{ctx.data_sha}`) — change the data and the knowledge base "
                f"starts fresh against the new one."
            )
    lines += [
        f"- **Fact sheet**: {ctx.ledger.facts} aggregate lines; no policy- or claim-level data",
        f"- **Model**: {ctx.model_note or 'not used'}",
        "- Deterministic findings were calculated by the dashboard's own statistical "
        "screen and reproduce under rerun. Model commentary, where present, is "
        "machine-generated and was not independently verified.",
        f"- Generated {ctx.generated}",
    ]
    return "\n".join(lines)


def _insight_captured(body: str, entry) -> bool:
    """
    Did the deep dive actually carry this saved insight?

    A pragmatic reading, not string identity: the insight is captured if the body
    names its finding ref (models quote citations), or quotes its distinctive
    numbers, or shares most of its content words. Anything the check is unsure
    about counts as missing — the safe direction is one repeated line in the
    document, never a silently dropped insight.
    """
    lowered = body.lower()
    if entry.ref and entry.ref.lower() in lowered:
        return True
    subject = getattr(entry, "subject", "") or ""
    if subject and f"[curated insight {subject.lower()}" in lowered:
        # The deep dive cites the insight it writes from in the house style
        # "[curated insight Death]" — a section that cites an insight has carried
        # it, even when it honestly paraphrases the headline in fewer numbers.
        return True
    headline = entry.headline or ""
    if headline and headline.lower() in lowered:
        return True
    numbers = re.findall(r"\d+(?:\.\d+)?", headline)
    if numbers and all(n in body for n in numbers):
        return True
    words = [w for w in re.findall(r"[a-z]{4,}", headline.lower())
             if w not in ("overall", "above", "below", "that", "with", "from",
                          "this", "into", "upon", "against", "runs", "assumption",
                          "materially", "curves")]
    if words and sum(1 for w in words if w in lowered) / len(words) >= 0.8:
        return True
    return False


def build_prompted(ctx: ReportContext, entries: List[Dict[str, Any]],
                   prompts_used: List[Dict[str, str]],
                   extra_markdown: str = "",
                   curated: Sequence[Any] = ()) -> str:
    """
    Assemble a document from model-written sections inside a deterministic frame.

    ``entries`` is the included sections in order, each with ``title`` (frame
    heading), ``body`` (the generated markdown) and ``provenance`` (one italic line
    naming the model, the retrieval it was answered from, and its figure check —
    readers must be able to tell *how* each paragraph came to be in the document
    itself, not by remembering the app). An entry may also carry ``figures``: the
    charts that belong directly under that section's text — a chart used by one
    section never appears again later, so several insights sharing one chart get
    the one chart. The frame is fixed: scope header, leftover charts, methods
    appendix — deterministic scaffolding around the prompted prose.
    ``prompts_used`` lists each section's exact prompt in the appendix, so the
    document testifies to the instructions that produced it.
    """
    from pipeline.slides.slide_08_report_builder import sections as registry

    def _chassis(module_name: str) -> str:
        try:
            for module in registry.discover():
                if getattr(module, "SECTION_ID", "") == module_name:
                    return (module.build(ctx) or "").strip()
        except Exception:  # noqa: BLE001 - a missing chassis block never sinks a report
            return ""
        return ""

    def _figure_block(figures, heading: str, note: str) -> str:
        lines = [heading, "", f"_{note}_"]
        for figure in figures:
            lines += ["", figure.markdown(), ""]
        return "\n".join(lines).strip()

    def _interleave(body: str, figures):
        """
        Put each chart directly after the ``###`` subsection it belongs to.

        The benefit named in a subsection heading and named in a figure title are
        the join — Death gets the Death chart, IP income protection gets the IP
        charts — which is what "content, then its graph" means in a report, and
        what makes several insights of one chart point at a single picture.
        Figures nothing matched follow the body as a block instead of vanishing.
        """
        if not figures or "### " not in body:
            return body, list(figures)
        pieces = re.split(r"(?m)^(### .+)$", body)
        out, pending = [pieces[0]], list(figures)
        for i in range(1, len(pieces), 2):
            head, text = pieces[i], pieces[i + 1] if i + 1 < len(pieces) else ""
            words = re.findall(r"[a-z0-9]+", head[4:].lower())
            mine = [f for f in pending if any(
                re.search(rf"\b{re.escape(w)}\b", (f.title or "").lower()) for w in words)]
            for f in mine:
                pending.remove(f)
            block = f"{head}{text}".rstrip()
            if mine:
                block += "\n\n" + "\n\n".join(f.markdown() for f in mine)
            out.append(block)
        return "\n\n".join(out).strip() + "\n", pending

    blocks = [_chassis("scope")]
    used_figures = set()
    anchored = False
    for index, entry in enumerate(entries, start=1):
        body = (entry.get("body") or "").strip()
        if curated and entry.get("id") == "deep_dive":
            # The report must carry every saved insight — the model weaves them
            # into prose, and anything it missed is still filed here verbatim.
            missed = [e for e in curated if not _insight_captured(body, e)]
            if missed:
                body += ("\n\n**Recorded insights, added here exactly as filed** (the "
                         "model-written text above did not carry them):\n\n"
                         + "\n".join(
                             f"- {getattr(e, 'icon', '•')} **{e.subject or e.ref}** — "
                             f"{e.headline}  \n  _{getattr(e, 'kind', 'insight')} · "
                             f"ref `{e.ref}` · recorded {str(getattr(e, 'created', ''))[:10]}_"
                             for e in missed))
        # A section's own prose must not out-rank the document's section headings:
        # anything the model wrote at level-2 drops to level-3 inside the block.
        body = re.sub(r"(?m)^## (?!#)", "### ", body)
        prov = (entry.get("provenance") or "").strip()
        # Charts repeat *between* sections — each section carries its own copy of
        # the charts its text raises — but never twice inside one section.
        mine = list(entry.get("figures") or [])
        used_figures.update(getattr(f, "id", None) for f in mine)
        # Titles may carry their own number ("1. Executive summary"); don't double it.
        title = entry.get("title") or entry.get("id")
        numbered = re.match(r"^\d+\.\s", title or "")
        heading = title if numbered else f"{index}. {title}"
        body, leftovers = _interleave(body, mine)
        text = (f"## {heading}\n\n"
                f"> ⚠ Model-generated section — written from the prompt in the "
                f"appendix; figures were machine-checked against the fact sheet, "
                f"not independently verified.\n\n{body}")
        if leftovers:
            text += "\n\n" + _figure_block(
                leftovers, "### Charts for this section",
                "Drawn from the same scored frames the screens show; each chart "
                "appears once in each section it belongs to, directly after the "
                "text it belongs to.")
        blocks.append(text + (f"\n\n_{prov}_" if prov else ""))
        if entry.get("id") == "executive_summary":
            # The reader has just been told what the report found; before the
            # analysis sections argue it, the report says what data it rests on
            # and how both the numbers and the model prose were produced.
            blocks.extend(b for b in (_chassis("data"), _chassis("method")) if b)
            anchored = True
    if not anchored:
        blocks = ([blocks[0]]
                  + [b for b in (_chassis("data"), _chassis("method")) if b]
                  + blocks[1:])
    if extra_markdown.strip():
        blocks.append(extra_markdown.strip())
    if used_figures:
        # Sections carry their own charts; the appendix keeps only what nothing used,
        # in the same house style as the chassis it replaces.
        remaining = [f for f in (getattr(ctx, "figures", None) or [])
                     if getattr(f, "id", None) not in used_figures]
        if remaining:
            blocks.append(_figure_block(
                remaining, "## Other charts for this view",
                "Published for this view but not referenced by the sections above."))
    else:
        charts = _chassis("charts")
        if charts:
            blocks.append(charts)
    appendix = _chassis("appendix")
    if appendix:
        blocks.append(appendix)
    if prompts_used:
        lines = ["## Appendix — section prompts used", "",
                 "Each model-written section above was produced by asking the model the "
                 "prompt below against the fact sheet the statistical screen computed.",
                 ""]
        for entry in prompts_used:
            lines.append(f"**{entry['title']}**")
            lines += ["", f"> {entry['prompt']}", ""]
        blocks.append("\n".join(lines).strip())
    blocks.append(footer(ctx))
    return "\n\n".join(block for block in blocks if block).strip() + "\n"
