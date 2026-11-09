"""
s65_provenance.py — the line this document was built along, printed inside it.

An audit trail that only exists on a screen is a feature of the screen. The reviewer who
signs this document, or the regulator who asks in three years where 1.184 came from, needs
the line in the paper. So the same six links the Audit Trail page draws are written here:
what was read, what was thrown away, who decided it mattered, and what this document did
with it.

Two limits are stated in the text rather than hidden in a footnote. Anything the pipeline
never recorded stays a gap — this section will not reconstruct a chain from similar
wording. And this document's own fingerprint is deliberately absent: a file cannot contain
the hash of itself, and a stale one would be worse than none.
"""

SECTION_ID = "provenance"
TITLE = "Audit trail"
REQUIRES = "stats"
ORDER = 65


def build(ctx) -> str:
    from pipeline.insights import _audit_trail

    lines = ["## Audit trail", ""]

    if not getattr(ctx, "record_enabled", True):
        lines.append("_Recording is switched off (`[records] enabled = false`), so what was "
                     "read and excluded was never written down. Without that, this section "
                     "has nothing to trace and says so rather than describing the numbers "
                     "back to you._")
        return "\n".join(lines)

    history = getattr(ctx, "history", None) or {}
    run = history.get("run")
    view = getattr(ctx, "view", None) or {}
    if run is None:
        lines.append("_This document was written without a recorded run behind it, so there "
                     "is no trail to print. The record is written when the statistical "
                     "screen is calculated._")
        return "\n".join(lines)

    cited_live = dict(getattr(ctx, "citations", None) or {})
    links = _audit_trail.trail(getattr(ctx, "store", None), fingerprint=str(view.get("fingerprint") or ""),
                               scope=str(view.get("measure") or ""),
                               factor=str(view.get("factor") or ""), run=run)

    for link in links:
        if link.layer == "document":
            continue  # this section *is* the document; its own entry would be circular
        lead = link.headline or (link.lines()[0] if link.lines() else "nothing recorded.")
        lines.append(f"**{link.title}.** {lead}")
        # The same three questions the page asks, written as three lines here because a
        # printed report has no columns to put them in.
        for kind, heading in _audit_trail.STEPS:
            cells = [entry.cell for entry in link.of(kind)]
            if cells:
                lines.append(f"  - **{heading}** — " + "; ".join(cells[:6])
                             + ("; and more" if len(cells) > 6 else ""))
        for entry in link.of("note"):
            lines.append(f"  - {entry.text}")
        if not link.known:
            lines.append("  - _Stated as a gap: this was never recorded, and is not "
                         "reconstructed here._")
        lines.append("")

    used = sorted({item for values in cited_live.values() for item in values})
    lines += [f"**What this document used.** {len(used)} distinct finding(s) or "
              f"recommendation(s), named by the sections that printed them:", ""]
    if cited_live:
        for section, items in sorted(cited_live.items()):
            shown = ", ".join(f"`{i}`" for i in items[:12])
            more = f" _(and {len(items) - 12} more)_" if len(items) > 12 else ""
            lines.append(f"- §{section}: {shown}{more}")
    else:
        lines.append("- _No section reported what it used, so nothing is claimed here._")
    lines.append("")

    accounting = [u for u in _audit_trail.usage(run, getattr(ctx, "store", None),
                                                 section_cites=cited_live) if not u.used]
    if accounting:
        lines += [f"**Left out of this document.** {len(accounting)} recorded finding(s) "
                  f"appear here as excluded, with the reason. A finding left out is not a "
                  f"finding found false:", ""]
        for item in accounting[:14]:
            lines.append(f"- `{item.finding_key}` ({item.severity}) — {item.reason}")
        if len(accounting) > 14:
            lines.append(f"- _and {len(accounting) - 14} more._")
        lines.append("")

    lines += [
        "> **How to read this section.** Each link was written by the component it describes, "
        "at the time it happened: the loader that read the file, the transform that dropped "
        "the row, the rule that withheld a cell, the analyst that named its evidence, the "
        "section that printed it. Where a link says nothing was recorded, that is the truth "
        "about the record, not about the experience. The model's citations are its own "
        "account of what it used, checked here only for whether the thing it named exists.",
        ">",
        "> This document's own fingerprint is not printed inside it — a file cannot contain "
        "the hash of itself. It is on the record against the file name, and quoting the "
        "file name is enough to retrieve exactly these bytes.",
    ]
    return "\n".join(lines)
