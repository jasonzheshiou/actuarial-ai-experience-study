"""s10_level.py — where each line sits against assumption, with its interval.

Only what the reviewer added to the report knowledge base is written here; the
summary table underneath is the underlying arithmetic, not an insight, and is kept
either way so the curated claims can be checked against their source figures.
"""

SECTION_ID = "level"
TITLE = "Level against assumption"
REQUIRES = "stats"
ORDER = 10


def build(ctx) -> str:
    from pipeline.helpers._measure import summary_for

    summary = summary_for(ctx.store, ctx.view.get("measure"))
    curated = getattr(ctx, "knowledge", None) is not None
    lines = ["## Level against assumption", ""]

    for finding in ctx.known(ctx.stats.findings):
        if finding.detector != "level":
            continue
        ctx.cite(SECTION_ID, finding.id)
        marker = {"material": "**", "watch": "*", "info": ""}.get(finding.severity, "")
        lines.append(f"- {marker}{finding.headline}{marker}")
    if len(lines) == 2:
        lines.append("_Nothing from this view's level findings has been added to the "
                     "report knowledge base._" if curated
                     else "_No level findings calculated for this view._")

    if summary is not None and not summary.empty:
        lines += ["", "| Measure | Claims | Expected | A/E | 95% CI | Person-years | Z |",
                  "|---|---:|---:|---:|:--:|---:|---:|"]
        for _, row in summary.iterrows():
            lines.append(
                f"| {row.get('Benefit')} | {float(row.get('ClaimCount') or 0):,.0f} "
                f"| {float(row.get('ExpectedClaims') or 0):,.1f} "
                f"| {float(row.get('AERatio') or 0):.3f} "
                f"| {float(row.get('LowerCI') or 0):.3f}–{float(row.get('UpperCI') or 0):.3f} "
                f"| {float(row.get('PersonYears') or 0):,.0f} "
                f"| {float(row.get('CredibilityZ') or 0):.2f} |"
            )

    fit = [f for f in ctx.known(ctx.stats.findings) if f.detector == "hypothesis"]
    if fit:
        lines += ["", "### Goodness of fit", ""]
        for finding in fit:
            ctx.cite(SECTION_ID, finding.id)
            lines.append(f"- {finding.headline}")

    coverage = [f for f in ctx.known(ctx.stats.findings) if f.detector == "coverage"]
    if coverage:
        lines += ["", "### Pricing coverage of the assumption tables", ""]
        for finding in coverage:
            ctx.cite(SECTION_ID, finding.id)
            lines.append(f"- {finding.headline}")
    return "\n".join(lines)
