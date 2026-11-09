"""
_render.py — section picker, preview and download.

The document is built on demand, in full, every time: a report is the one artefact that
must never come from a cache keyed on something other than its own contents. The
preview is the same string that is downloaded, so what a reviewer sees is what the file
contains — no second rendering path to drift.
"""

from __future__ import annotations

import base64
import io
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import streamlit as st

from pipeline.insights import _store
from pipeline.slides.slide_08_report_builder import _build, sections as section_registry

_LAST = "insights__report_last"


def render_report(store: Dict[str, Any]) -> None:
    """Picker, build control, preview and downloads."""
    catalogue = section_registry.catalogue()
    by_id = {item["id"]: item for item in catalogue}
    default = [item["id"] for item in catalogue]

    advice_available = bool(_store.get(_store.RECOMMENDATIONS, {}).get("results"))

    picked = st.multiselect(
        "Sections to include",
        options=[item["id"] for item in catalogue],
        default=default,
        format_func=lambda section_id: f"{by_id[section_id]['order']:>3} · "
                                       f"{by_id[section_id]['title']}",
        help="Sections are discovered modules; each one can be removed from the folder "
             "without affecting the others.",
    )
    include_advice = st.checkbox(
        "Include the model-generated commentary section",
        value=False,
        disabled=not advice_available,
        help=("Available once recommendations have been generated on that slide. "
              "It is labelled as machine-generated inside the document."),
    )

    actions = st.columns([1.2, 3])
    pressed = actions[0].button("Build report", type="primary", width="stretch")
    stored = _store.get(_LAST)

    if pressed or stored is None:
        with st.spinner("Calculating statistics, drawing the charts and assembling the report…"):
            ctx = _build.current_context(store, include_advice=include_advice)
            markdown = _build.build(ctx, picked)
        _store.put(_LAST, {"markdown": markdown, "sections": list(picked),
                           "advice": include_advice, "generated": ctx.generated,
                           "view": dict(ctx.view), "chars": len(markdown),
                           "figures": [{"title": figure.title, "relative": figure.relative,
                                        "path": str(figure.path)}
                                       for figure in getattr(ctx, "figures", [])]})
        # Only a press is an audit event. The slide builds itself once so there is
        # something to look at, and logging that would fill the record with reports
        # nobody asked for.
        document = store_document(markdown, ctx, picked) if pressed else None
        if document is not None:
            _store.put(_LAST, {**(_store.get(_LAST) or {}),
                               "report_sha": document.sha,
                               "report_name": document.name})
        stored = _store.get(_LAST)

    if stored:
        actions[1].caption(
            f"{stored['chars']:,} characters · {len(stored['sections'])} sections · "
            f"generated {stored['generated']} for {stored['view'].get('measure')} / "
            f"{stored['view'].get('factor')}"
            + (" · includes model commentary" if stored.get("advice") else "")
        )

    markdown = (stored or {}).get("markdown", "")
    if not markdown:
        st.info("Nothing to preview yet.")
        return

    figures = list(stored.get("figures") or [])

    st.divider()
    st.subheader("Preview")
    st.markdown(_without_image_links(markdown))
    if figures:
        st.caption("The charts below are the files the document points at. In the download "
                   "they travel inside `figures/`.")
        for figure in figures:
            image = _svg_data_uri(figure["path"])
            if image:
                st.image(image, caption=figure["title"], width="stretch")
            else:
                st.caption(f"_{figure['title']} could not be shown here — the file is gone._")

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
        "code{background:#edf2f7;padding:.1rem .3rem}</style></head><body>"
        f"{body}</body></html>"
    )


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
    _records.record_decision(
        f"Report built: {len(picked)} section(s), {len(ctx.stats.findings)} findings "
        f"({counts.get('material', 0)} material) for {ctx.view.get('measure')} / "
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
