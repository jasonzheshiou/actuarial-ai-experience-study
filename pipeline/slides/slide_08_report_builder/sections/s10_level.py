"""s10_level.py — where each line sits against assumption, with its interval."""

SECTION_ID = "level"
TITLE = "Level against assumption"
REQUIRES = "stats"
ORDER = 10


def build(ctx) -> str:
    from pipeline.helpers._measure import summary_for

    summary = summary_for(ctx.store, ctx.view.get("measure"))
    lines = ["## Level against assumption", ""]

    for finding in ctx.stats.findings:
        if finding.detector != "level":
            continue
        ctx.cite(SECTION_ID, finding.id)
        marker = {"material": "**", "watch": "*", "info": ""}.get(finding.severity, "")
        lines.append(f"- {marker}{finding.headline}{marker}")
    if len(lines) == 2:
        lines.append("_No level findings calculated for this view._")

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

    fit = [f for f in ctx.stats.findings if f.detector == "hypothesis"]
    if fit:
        lines += ["", "### Goodness of fit", ""]
        for finding in fit:
            ctx.cite(SECTION_ID, finding.id)
            lines.append(f"- {finding.headline}")

    coverage = [f for f in ctx.stats.findings if f.detector == "coverage"]
    if coverage:
        lines += ["", "### Pricing coverage of the assumption tables", ""]
        for finding in coverage:
            ctx.cite(SECTION_ID, finding.id)
            lines.append(f"- {finding.headline}")
    return "\n".join(lines)
