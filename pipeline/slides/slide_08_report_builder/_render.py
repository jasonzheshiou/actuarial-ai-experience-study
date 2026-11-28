"""
_render.py — two tabs: build-and-preview, and the section prompts.

The document is assembled from model-written sections, each generated from the
reviewer's own prompt against the dashboard's calculated evidence, inside a fixed
deterministic frame (scope header, charts, methods appendix). Section text is only
ever reused when it was written from the *current* prompt under the *current*
settings — the hashes decide, not a cache expiry. The preview is the same string
that is downloaded, so what a reviewer sees is what the file contains.
"""

from __future__ import annotations

import base64
import io
import json
import re
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import streamlit as st

from pipeline.insights import _knowledge, _records, _store
from pipeline.slides.slide_08_report_builder import _build, _prompts, _secgen

_LAST = "insights__report_last"


def render_report(store: Dict[str, Any]) -> None:
    """Two tabs: the build-and-preview page, and the section prompts that drive it."""
    data_sha, _fp = _knowledge.data_identity(store)
    scope = data_sha or "unscoped"
    tab_build, tab_prompts = st.tabs(["Preview & build", "Section prompts"])
    with tab_build:
        _build_tab(store, scope, data_sha)
    with tab_prompts:
        _prompts_tab(store, scope, data_sha)


def _view_sha(store: Dict[str, Any]) -> str:
    """
    Hash of the live analysis settings. A section's stored text may only be built
    when it was generated under *this* view too — a changepoint paragraph written at
    confidence 0.95 must not ride into a report being built at 0.99.
    """
    from pipeline.helpers._cache import AnalysisConfig
    from pipeline.helpers._measure import selected_factor, selected_measure

    cfg = AnalysisConfig.from_store(store)
    return _prompts.cfg_sha({
        "measure": selected_measure(store), "factor": selected_factor(),
        "window": f"{cfg.study_start} to {cfg.study_end}",
        "confidence": f"{cfg.confidence_level:.0%}",
        "numerator_basis": cfg.numerator_basis,
        "rate_scale": f"per {int(cfg.scale_factor):,}"})


def _build_tab(store: Dict[str, Any], scope: str, data_sha: str) -> None:
    knowledge = _knowledge.selection(data_sha)
    _knowledge_panel(knowledge, data_sha)
    depth = st.selectbox(
        "Reasoning depth for section generation", ("fast", "full"), index=1,
        key="report_gen_depth",
        format_func=lambda mode: "fast — no thinking tokens" if mode == "fast" else "full reasoning",
        help="How the model writes each section, same as Ask the Data: full reasoning "
             "is markedly better on judgement sections and takes minutes; fast answers "
             "in seconds. Applies to sections generated while it is set.")
    try:
        sha_view = _view_sha(store)
    except Exception as exc:  # noqa: BLE001 - no bundle loaded yet is not a crash
        st.info(f"Load a generator bundle first — the report writes about it. ({exc})")
        return
    _sections_panel(store, scope, depth, sha_view, data_sha)


def _sections_panel(store: Dict[str, Any], scope: str, depth: str,
                    sha_view: str, data_sha: str) -> None:
    """
    Choose *whether* the panel ticks before choosing what it shows.

    A run_every fragment refreshes forever once rendered, which is how a report
    builder left open all afternoon ends up "always calculating in the background".
    Nothing needs a timer unless a worker is writing a section or a finished job is
    still unannounced — so the ticking variant is only mounted then, and a toast
    hands the page back to the quiet one.
    """
    busy = _secgen.running(scope) is not None or any(
        (job := _secgen.job_for(scope, s["section_id"])) is not None
        and job["status"] != "running" and not job.get("seen")
        for s in _prompts.catalog(scope))
    (_sections_panel_live if busy else _sections_panel_quiet)(
        store, scope, depth, sha_view, data_sha)


@st.fragment(run_every=5)
def _sections_panel_live(store: Dict[str, Any], scope: str, depth: str,
                         sha_view: str, data_sha: str) -> None:
    _sections_body(store, scope, depth, sha_view, data_sha)


@st.fragment
def _sections_panel_quiet(store: Dict[str, Any], scope: str, depth: str,
                          sha_view: str, data_sha: str) -> None:
    _sections_body(store, scope, depth, sha_view, data_sha)


def _sections_body(store: Dict[str, Any], scope: str, depth: str,
                   sha_view: str, data_sha: str) -> None:
    """The section list: include, generate, check the text — then build."""
    # Pick up finished jobs once each: the worker wrote the draft into the record
    # already; this pass just says so, and the rerun reads the text back from there.
    announced = False
    for job in (_secgen.job_for(scope, s["section_id"])
                for s in _prompts.catalog(scope)):
        if job is not None and job["status"] != "running" and not job.get("seen"):
            job["seen"] = True
            announced = True
            if job["status"] == "done":
                st.toast(f"Section “{job['title']}” written — {job['note']}", icon="✅")
            else:
                st.toast(f"Section “{job['title']}” failed: {job['error'][:140]}",
                         icon="⚠️")
    if announced:
        # Nothing left to watch if that was the last job — reload so the page picks
        # the quiet variant and stops ticking.
        st.rerun()

    _render_sections(store, scope, depth, sha_view)
    _build_and_preview(store, scope, sha_view, data_sha)


def _render_sections(store, scope: str, depth: str, sha_view: str) -> None:
    sections = _prompts.catalog(scope)
    st.markdown("**Sections in this report** — tick the ones to include; press "
                "**Generate** to have the model write one from its prompt (the prompt "
                "tab edits what each says). Generation is safe to leave: finishing "
                "sections land in the record even if you navigate away.")
    running = _secgen.running(scope)
    if running is not None:
        st.info(f"✍️ Writing “{running['title']}”… {time.strftime('%M:%S', time.gmtime(_secgen.elapsed(running)))} so far. "
                "This page refreshes on its own; leaving it changes nothing.")
    for section in sections:
        sid = section["section_id"]
        draft = _records.load_section_draft(scope, sid)
        state = _prompts.draft_state(section, draft, cfg_sha_value=sha_view)
        job = _secgen.job_for(scope, sid)
        row = st.columns([0.55, 5.5, 1.4])
        included = row[0].checkbox("include", value=bool(section["included"]),
                                   key=f"inc::{sid}", label_visibility="collapsed",
                                   help="Include this section in the built document.")
        if included != bool(section["included"]):
            _prompts.toggle(scope, sid, included)
        with row[1]:
            st.markdown(f"**{section['title']}**")
            if job is not None and job["status"] == "running":
                st.caption("generating… the text lands here when it finishes")
            elif state == "current":
                diag = _draft_diag(draft)
                st.caption(f"✅ written {draft['created']} · `{diag.get('model', '?')}` · "
                           f"{diag.get('tokens', '?')} tokens · figures {diag.get('checked', '?')}")
            elif state == "stale":
                st.caption("⚠️ a draft exists, but the prompt or the analysis settings "
                           "changed since it was written — regenerate before building")
            else:
                st.caption("· not generated yet")
            if draft and state != "none":
                with st.expander("Section text", expanded=False):
                    st.markdown(draft["body"])
        with row[2]:
            if job is not None and job["status"] == "running":
                st.button("Generating…", key=f"gen::{sid}", disabled=True,
                          width="stretch")
            else:
                if st.button("Redo" if state == "current" else "Generate",
                             key=f"gen::{sid}", width="stretch",
                             disabled=running is not None and running["section_id"] != sid,
                             help="Ask the model to write this section from its prompt, "
                                  "against the facts the statistical screen calculated "
                                  "for it. One section at a time — the endpoint answers "
                                  "serially."):
                    _secgen.start(store, scope, section, cfg_sha_value=sha_view,
                                  thinking=depth)
    if any(_prompts.draft_state(s, _records.load_section_draft(scope, s["section_id"]),
                                cfg_sha_value=sha_view) != "current"
           for s in sections if s["included"]):
        if st.button("Generate the missing ones (one at a time)",
                     key="gen_missing",
                     help="Starts the first missing section now, and the worker starts "
                          "the next when each finishes — the chain runs on the server, "
                          "so it keeps going even if this tab is backgrounded or closed. "
                          "Sections already written from the current prompt are left "
                          "alone."):
            nxt = next(s for s in sections if s["included"] and _prompts.draft_state(
                s, _records.load_section_draft(scope, s["section_id"]),
                cfg_sha_value=sha_view) != "current")
            _secgen.start(store, scope, nxt, cfg_sha_value=sha_view,
                          thinking=depth, cascade=True)

    with st.expander("Add a section", expanded=False):
        new_title = st.text_input("New section title", key="new_sec_title",
                                  placeholder="e.g. Reinsurance impact")
        new_prompt = st.text_area("What the model should write", key="new_sec_prompt",
                                  height=120,
                                  placeholder="Describe the section — the words decide "
                                              "which calculated facts the model sees.")
        if st.button("Add section", disabled=not (new_title.strip() and new_prompt.strip())):
            _prompts.add(scope, new_title, new_prompt)
            st.toast(f"Section “{new_title.strip()}” added to this bundle")
            st.rerun()


def _draft_diag(draft: Dict[str, Any]) -> Dict[str, str]:
    try:
        return json.loads(draft.get("diag") or "{}")
    except (TypeError, ValueError):
        return {}


#: Words that tie a curated insight to a published chart. Matched as whole words,
#: so "principle" cannot drag in the IP figure.
_FIGURE_WORDS = ("death", "ip", "ci", "tpd", "life", "termination", "recovery")


def _place_figures(included, figures, knowledge):
    """
    Which charts sit under which section's text — deterministic, once per section.

    A section's text must never make the reader hunt for a picture elsewhere in
    the document: the deep dive says "the Death A/E by year chart shows it", so
    the Death chart sits inside the deep dive too. Each chart therefore appears
    in every section whose content raises its benefit — the body carries the
    book's charts after its prose, and the deep dive gets one chart per benefit
    its own curated insights raise — and each appears only once within a section.
    The bookend sections (executive summary, closing summary) stay text-only.
    """
    ids = [s["section_id"] for s in included]
    placed = {i: [] for i in ids}
    if "overall_experience" in ids:
        placed["overall_experience"] = list(figures)
    if "deep_dive" in ids and knowledge and knowledge.entries:
        want = set()
        for entry in knowledge.entries:
            blob = " ".join((entry.subject, entry.headline, entry.ref,
                             entry.matches)).lower()
            want.update(w for w in _FIGURE_WORDS if re.search(rf"\b{w}\b", blob))
        placed["deep_dive"] = [
            f for f in figures
            if any(re.search(rf"\b{w}\b", (f.title or "").lower()) for w in want)]
    return placed


def _build_and_preview(store, scope: str, sha_view: str, data_sha: str) -> None:
    st.divider()
    sections = _prompts.catalog(scope)
    included = [s for s in sections if s["included"]]
    drafts = {s["section_id"]: _records.load_section_draft(scope, s["section_id"])
              for s in included}
    bad = [s["title"] for s in included
           if _prompts.draft_state(s, drafts[s["section_id"]],
                                   cfg_sha_value=sha_view) != "current"]

    actions = st.columns([1.2, 3])
    pressed = actions[0].button("Build report", type="primary", width="stretch",
                                disabled=not included)
    stored = _store.get(_LAST)
    if pressed:
        if not included:
            actions[1].warning("Tick at least one section to include first.")
        elif bad:
            actions[1].error(
                "Not built — these included sections have no current text: "
                + ", ".join(f"“{t}”" for t in bad)
                + ". Press **Generate** (or *Generate the missing ones*) and build "
                  "again once each shows ✅. Building with gaps would publish a "
                  "document that silently leaves questions unanswered.")
        else:
            with st.spinner("Re-running the deterministic screen and assembling…"):
                ctx = _build.current_context(store, include_advice=False)
                knowledge_now = _knowledge.selection(data_sha)
                placed = _place_figures(included,
                                        list(getattr(ctx, "figures", None) or []),
                                        knowledge_now)
                entries = []
                for s in included:
                    draft = drafts[s["section_id"]]
                    diag = _draft_diag(draft)
                    prov = (f"Written by `{diag.get('model', 'model')}` on {draft['created']} "
                            f"from the section prompt; evidence: {diag.get('retrieval', 'n/a')}; "
                            f"figures {diag.get('checked', 'unchecked')}; answer complete: "
                            f"{diag.get('truncated', '?') == 'no'}")
                    entries.append({"id": s["section_id"], "title": s["title"],
                                    "body": draft["body"], "provenance": prov,
                                    "figures": placed.get(s["section_id"], [])})
                markdown = _build.build_prompted(
                    ctx, entries,
                    [{"title": s["title"], "prompt": s["prompt"]} for s in included],
                    curated=knowledge_now.entries if knowledge_now else ())
            _store.put(_LAST, {"markdown": markdown,
                               "sections": [s["section_id"] for s in included],
                               "generated": ctx.generated, "view": dict(ctx.view),
                               "chars": len(markdown),
                               "figures": [{"title": figure.title, "relative": figure.relative,
                                            "path": str(figure.path)}
                                           for figure in getattr(ctx, "figures", [])]})
            document = store_document(markdown, ctx, [s["section_id"] for s in included])
            note_build(ctx, [s["section_id"] for s in included])
            if document is not None:
                _store.put(_LAST, {**(_store.get(_LAST) or {}),
                                   "report_sha": document.sha,
                                   "report_name": document.name})
            st.rerun()
        stored = _store.get(_LAST)

    if stored:
        actions[1].caption(
            f"{stored['chars']:,} characters · {len(stored['sections'])} sections · "
            f"generated {stored['generated']} for {stored['view'].get('measure')} / "
            f"{stored['view'].get('factor')}")

    markdown = (stored or {}).get("markdown", "")
    if not markdown:
        st.info("Nothing built yet — generate the sections you ticked, then press "
                "Build report.")
        return

    figures = list(stored.get("figures") or [])

    st.divider()
    st.subheader("Preview")
    plan = _preview_plan(markdown, figures)
    used = {item["relative"] for kind, item in plan if kind == "img"}
    for kind, item in plan:
        if kind == "md":
            st.markdown(item)
        else:
            image = _svg_data_uri(item["path"])
            if image:
                # Native proportion, not a full-width blow-up: a chart stretched
                # to the whole text column towers over the paragraph it belongs
                # to. ~60% keeps the picture roughly the visual weight of its
                # own text, at the SVG's intended size on a normal window.
                box, _rest = st.columns([5, 3])
                box.image(image, caption=item["title"], width="stretch")
            else:
                st.caption(f"_{item['title']} — the file is gone from disk._")
    leftovers = [f for f in figures if f.get("relative") not in used]
    if leftovers:
        st.caption("_Charts published for this view that no section carried:_")
        for figure in leftovers:
            image = _svg_data_uri(figure["path"])
            if image:
                box, _rest = st.columns([5, 3])
                box.image(image, caption=figure["title"], width="stretch")

    st.divider()
    if stored.get("report_sha"):
        st.caption(
            f"Kept on file as `{stored.get('report_name')}.md` · "
            f"`{str(stored.get('report_sha'))[:12]}` — the exact bytes of this document, "
            "so a later question can quote what was actually sent rather than reconstruct "
            "it. Ask about it on the Ask the Data page."
        )
    downloads = st.columns(3)
    name = report_name(stored.get("view") or {})
    downloads[0].download_button("Download Markdown", data=markdown,
                                  file_name=f"{name}.md", mime="text/markdown")
    html = to_html(markdown)
    if html:
        downloads[1].download_button("Download HTML", data=html,
                                     file_name=f"{name}.html", mime="text/html")
    else:
        downloads[1].caption("HTML export needs the optional `markdown` package; "
                             "Markdown is the source of truth either way.")
    if figures:
        bundle = to_zip(markdown, figures)
        if bundle:
            downloads[2].download_button(
                f"Markdown + {len(figures)} chart(s)", data=bundle,
                file_name=f"{name}-with-charts.zip", mime="application/zip",
                help="The document plus the SVG files it references. A lone .md points at "
                     "pictures that did not travel with it.")
    else:
        downloads[2].caption("No charts to bundle for this view.")


def _prompts_tab(store: Dict[str, Any], scope: str, data_sha: str) -> None:
    st.caption(
        f"Each section's prompt is the instruction the model is given, and its words "
        f"also decide *which calculated facts the model is shown* — the same "
        f"per-question retrieval Ask the Data uses. Prompts for this bundle "
        f"(data `{data_sha[:12] or '—'}`) live in the record and survive restarts; "
        "the global defaults below are what a new bundle starts life with.")
    row = st.columns([1.6, 1.6, 6])
    if row[0].button("Load global defaults over this bundle", width="stretch",
                     help="Replace this bundle's whole section list with a copy of the "
                          "global defaults. Edits and custom sections here are lost."):
        n = _prompts.load_global_into(scope)
        st.toast(f"Global defaults loaded — {n} sections")
        st.rerun()
    if row[1].button("Restore built-in defaults", width="stretch",
                     help="Reset this bundle's sections to the six the dashboard ships "
                          "with — this bundle's edits, deletions and customs are gone."):
        n = _prompts.restore_builtins(scope)
        st.toast(f"Built-in sections restored — {n}")
        st.rerun()
    _prompt_editor(scope, prefix="bundle")

    st.divider()
    with st.expander("Global default prompts — shared by new bundles", expanded=False):
        st.caption("Edit once, and every *new* bundle's fresh section list starts from "
                   "these. Existing bundles keep their own copies until you press "
                   "Load global defaults.")
        if st.button("Restore global defaults to built-ins", key="restore_global",
                     help="Discard edits to the global list and reseed it from the "
                          "built-in sections."):
            _prompts.restore_builtins(_prompts.GLOBAL_SCOPE)
            st.toast("Global defaults restored to the built-ins")
            st.rerun()
        _prompt_editor(_prompts.GLOBAL_SCOPE, prefix="global")


def _prompt_editor(scope_key: str, prefix: str) -> None:
    """Editable list of section prompts for one scope: modify, delete, add."""
    rows = (_prompts.global_catalog() if scope_key == _prompts.GLOBAL_SCOPE
            else _prompts.catalog(scope_key))
    for row_entry in rows:
        sid = row_entry["section_id"]
        stamp = str(row_entry.get("updated") or "")
        with st.container(border=True):
            title = st.text_input("Title", value=row_entry["title"],
                                  key=f"{prefix}::t::{sid}::{stamp}")
            prompt = st.text_area("Prompt — what the model should write for this section",
                                  value=row_entry["prompt"],
                                  key=f"{prefix}::p::{sid}::{stamp}", height=120)
            save_row = st.columns([1.3, 1.3, 6])
            if save_row[0].button("Save", key=f"{prefix}::save::{sid}",
                                  help="Store this title and prompt. A section whose "
                                       "prompt changed is marked stale until regenerated."):
                _prompts.save(scope_key, sid, title=title, prompt=prompt,
                              included=bool(row_entry["included"]),
                              position=int(row_entry["position"]))
                st.toast(f"“{title.strip() or 'Section'}” saved", icon="💾")
                st.rerun()
            if save_row[1].button("Delete", key=f"{prefix}::del::{sid}",
                                  help="Remove this section (and its stored text). "
                                       "Built-ins come back via Restore defaults."):
                _prompts.remove(scope_key, sid)
                st.toast(f"“{row_entry['title']}” removed")
                st.rerun()
            if row_entry.get("included") is False:
                save_row[2].caption("_not ticked into the report_")
    st.markdown("**Add a section**")
    add_title = st.text_input("Title", key=f"{prefix}::add_t",
                              placeholder="A section the report should have")
    add_prompt = st.text_area("Prompt", key=f"{prefix}::add_p", height=120,
                              placeholder="What the model should write, and which "
                                          "measures or figures it concerns")
    if st.button("Add section", key=f"{prefix}::add",
                 disabled=not (add_title.strip() and add_prompt.strip())):
        _prompts.add(scope_key, add_title, add_prompt)
        st.toast(f"Section “{add_title.strip()}” added")
        st.rerun()


def _knowledge_panel(knowledge, data_sha: str = "") -> None:
    """
    Say, before anything is built, what the document will actually be written from.

    The knowledge base is the gate — sections write only what the reviewer added on
    the Statistical Screen and the LLM Recommendations slide — so the builder states
    the selection up front and lets it be corrected from here, rather than letting
    an empty surprise surface as an empty report. The selection is bound to the
    bundle's content hash, and that snapshot is named so a reviewer can see which
    data the curation belongs to.
    """
    snapshot = f" (data `{data_sha[:12]}`)" if data_sha and not data_sha.startswith("fp:") else ""
    if knowledge is None:
        st.warning("📚 The report knowledge base could not be opened, so this build "
                   "falls back to writing the full calculated run. Check "
                   "`records/knowledge.sqlite3` and the `[knowledge]` stanza of "
                   "config.toml.")
        return
    total = len(knowledge.stat) + len(knowledge.llm)
    if total == 0:
        st.warning("📚 **The report knowledge base is empty for this data.** The curated "
                   "advice has nothing to say, because advice enters a report only once a "
                   "reviewer adds it — use **📚 Add to report** on the Statistical Screen "
                   "or the LLM Recommendations slide. Prompted sections are separate: they "
                   "write from the calculated fact sheet for their prompt."
                   + (f"\n\n_Current data: `{data_sha}`._" if snapshot else ""))
        return
    st.info(f"📚 **Report knowledge base**{snapshot} — "
            f"{len(knowledge.stat)} calculated finding(s) and "
            f"{len(knowledge.llm)} model recommendation(s) curated by the reviewer. "
            "Prompted sections write from the calculated fact sheet; this curation is "
            "what the record shows the reviewer chose to stand behind.")
    with st.expander("Knowledge base contents", expanded=False):
        for entry in knowledge.entries:
            row = st.columns([8, 1.4])
            row[0].markdown(f"{entry.icon} **{entry.subject or entry.ref}** — "
                             f"{entry.headline}")
            link = ""
            if entry.kind == _knowledge.LLM and entry.match_ids:
                ids = ", ".join(f"`{m}`" for m in entry.match_ids[:3])
                both = any(m in knowledge.stat for m in entry.match_ids)
                link = (f" · same insight as 📊 {ids}"
                        + (" (also curated)" if both
                           else " — the finding itself is not curated"))
            row[0].caption(f"`{entry.ref}` · added {entry.created}{link}")
            if row[1].button("Remove", key=f"kbm::{entry.id}",
                             help="Take this out of the report knowledge base; the "
                                  "report will no longer write it."):
                _knowledge.remove_by_id(entry.id)
                st.rerun()


def to_html(markdown_text: str) -> str:
    """Optional HTML rendering; empty string when the converter is unavailable."""
    try:
        import markdown as markdown_module
    except ImportError:
        return ""
    body = markdown_module.markdown(markdown_text, extensions=["tables"])
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<title>Experience investigation report</title><style>"
        "body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;"
        "max-width:52rem;margin:2.5rem auto;padding:0 1.25rem;line-height:1.5;color:#1a202c}"
        "table{border-collapse:collapse;width:100%}th,td{border:1px solid #cbd5e0;"
        "padding:.4rem .6rem;text-align:left}th{background:#edf2f7}"
        "blockquote{border-left:4px solid #e5a50a;margin:1rem 0;padding-left:.8rem;color:#4a5568}"
        "img{max-width:640px;width:100%;height:auto;display:block;margin:.6rem 0}"
        "code{background:#edf2f7;padding:.1rem .3rem}</style></head><body>"
        f"{body}</body></html>"
    )


_IMAGE_LINE = re.compile(r"^!\[([^\]]*)\]\((figures/[^)]+)\)\s*$")


def _preview_plan(markdown: str, figures: List[Dict[str, str]]) -> List[tuple]:
    """
    The document as ordered render actions: ("md", text) / ("img", figure).

    The old preview deleted image lines and dumped every chart in a heap at the
    bottom — the document's own "content, then its graph" order was thrown away
    the moment it reached the screen. This keeps the order: the markdown between
    two image lines renders together, and an image line whose file exists becomes
    the picture itself, in place.
    """
    by_src = {f.get("relative"): f for f in figures or []}
    plan: List[tuple] = []
    buffer: List[str] = []
    for line in markdown.splitlines():
        match = _IMAGE_LINE.match(line.strip())
        if match and match.group(2) in by_src:
            if buffer:
                plan.append(("md", "\n".join(buffer)))
                buffer = []
            plan.append(("img", by_src[match.group(2)]))
            continue
        buffer.append(line)
    if buffer:
        plan.append(("md", "\n".join(buffer)))
    return plan


def _without_image_links(markdown_text: str) -> str:
    """
    Strip image lines for the on-screen preview.

    The charts are drawn underneath the text instead, at full width, so the raw link lines
    would just be noise. The downloaded document keeps them: that is what makes it a
    document rather than a screenshot of one.
    """
    return "\n".join(line for line in markdown_text.splitlines()
                      if not line.startswith("!["))


def to_zip(markdown_text: str, figures: List[Dict[str, str]]) -> bytes:
    """
    Bundle the document with the charts it references, in memory.

    The archive is small (a few SVGs), built on demand, and never cached: a report and its
    pictures must be the same age when they leave the dashboard, and a zip assembled from a
    stale figure list is exactly how a report ends up showing last month's chart.
    """
    buffer = io.BytesIO()
    try:
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("report.md", markdown_text)
            for figure in figures:
                source = Path(figure["path"])
                if source.exists():
                    archive.writestr(figure["relative"], source.read_bytes())
        return buffer.getvalue()
    except OSError as exc:
        st.error(f"Could not bundle the charts: {exc}")
        return b""


def note_build(ctx, picked: List[str]) -> None:
    """
    Enter the build in the record: a report leaving the dashboard is an audit event.

    Stored as a decision rather than a run, because a report build does not compute
    anything new — it publishes what was computed. Sections and counts are included so the
    entry answers "what exactly did they send, and when".
    """
    from pipeline.insights import _records

    if not _records.is_enabled():
        return
    run = (getattr(ctx, "history", None) or {}).get("run")
    counts = ctx.stats.counts() if hasattr(ctx.stats, "counts") else {}
    knowledge = getattr(ctx, "knowledge", None)
    curated = ("" if knowledge is None else
               f", written from {len(knowledge.stat)} curated finding(s) and "
               f"{len(knowledge.llm)} curated recommendation(s)")
    _records.record_decision(
        f"Report built: {len(picked)} section(s), {len(ctx.stats.findings)} findings "
        f"({counts.get('material', 0)} material){curated} for {ctx.view.get('measure')} / "
        f"{ctx.view.get('factor')}",
        run_id=int(run.id) if run is not None else None,
        actor="report builder",
    )


def _svg_data_uri(path: str) -> str:
    """
    An SVG file as a data URI, for on-screen preview.

    ``st.image`` with raw SVG bytes goes through Pillow, which cannot identify SVG at all
    and raises — caught quietly and looking like a missing file. A data URI goes straight to
    the browser instead, which is the only thing that actually knows how to draw SVG.
    """
    try:
        return "data:image/svg+xml;base64," + base64.b64encode(Path(path).read_bytes()).decode()
    except OSError:
        return ""


def report_name(view: Dict[str, Any]) -> str:
    """The document's name, from the bundle it describes — the same one the download uses."""
    return f"experience_report_{(view or {}).get('fingerprint', 'bundle')[:16]}"


def store_document(markdown: str, ctx, picked: List[str]):
    """
    Keep the built document itself, byte for byte, in the record.

    A run says what the numbers were; a report is what was *said* about them, and the two
    are not recoverable from each other — a report rebuilt after a method change is a
    different document wearing the same name. So the bytes are stored under the name the
    download button gives them, and a collision with a genuinely different document is
    resolved by suffixing, never by overwriting. Nothing is summarised on the way in: a
    summary is a paraphrase, and the point of keeping this is to be able to quote it.
    """
    from pipeline.insights import _records

    if not _records.is_enabled():
        return None
    view = dict(getattr(ctx, "view", None) or {})
    run = (getattr(ctx, "history", None) or {}).get("run")
    return _records.store_report(
        markdown,
        name=report_name(view),
        view=view,
        fingerprint=str(view.get("fingerprint") or ""),
        run_id=int(run.id) if run is not None else None,
        sections=picked,
        # Emitted by the sections as they wrote, so "was this used" needs no guesswork.
        cited=dict(getattr(ctx, "citations", None) or {}),
    )
