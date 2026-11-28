"""s20_movement.py — how the experience moved over the window."""

SECTION_ID = "movement"
TITLE = "Movement over the window"
REQUIRES = "stats"
ORDER = 20

_GROUPS = (("trend", "Trend"), ("changepoint", "Best single break"), ("period_shift", "First half vs second half"))


def build(ctx) -> str:
    curated = getattr(ctx, "knowledge", None) is not None
    lines = ["## Movement over the window", ""]
    wrote = False
    for detector, heading in _GROUPS:
        findings = ctx.known([f for f in ctx.stats.findings if f.detector == detector])
        if not findings:
            continue
        lines += [f"### {heading}", ""]
        for finding in findings:
            ctx.cite(SECTION_ID, finding.id)
            lines.append(f"- {finding.headline}")
            lines.append(f"  _Method: {finding.method}_")
        lines.append("")
        wrote = True
    if not wrote:
        lines.append("_Nothing movement-related from this view has been added to the "
                     "report knowledge base._" if curated
                     else "_No movement findings for this view — the run may predate "
                          "the movement detectors._")
    return "\n".join(lines).strip()
