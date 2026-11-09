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

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from pipeline.helpers._cache import AnalysisConfig
from pipeline.helpers._measure import selected_factor, selected_measure
from pipeline.insights import _ledger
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

    advice: List[Any] = []
    model_note = ""
    if include_advice:
        from pipeline.insights._store import RECOMMENDATIONS, get
        from pipeline.slides.slide_06_llm_recommendations._render import _rehydrate

        results, diagnostics = _rehydrate(get(RECOMMENDATIONS))
        for result in results or []:
            if result.ok:
                for recommendation in result.recommendations:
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
        if requires == "advice" and not ctx.advice:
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
    return "\n".join([
        "---",
        "",
        f"- **Bundle fingerprint**: `{ctx.view.get('fingerprint') or 'unknown'}`",
        f"- **View**: {ctx.view.get('measure')} · {ctx.view.get('factor')} · "
        f"{ctx.view.get('window')} · {ctx.view.get('confidence')}",
        f"- **Statistics**: {len(ctx.stats.findings)} findings "
        f"({counts.get('material', 0)} material, {counts.get('watch', 0)} watch) "
        f"across {len(ctx.stats.detector_run)} deterministic detectors",
        f"- **Fact sheet**: {ctx.ledger.facts} aggregate lines; no policy- or claim-level data",
        f"- **Model**: {ctx.model_note or 'not used'}",
        "- Deterministic findings were calculated by the dashboard's own statistical "
        "screen and reproduce under rerun. Model commentary, where present, is "
        "machine-generated and was not independently verified.",
        f"- Generated {ctx.generated}",
    ])
