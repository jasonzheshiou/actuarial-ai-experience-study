"""s30_cut.py — the factor the reader selected: outliers, concentration, credibility."""

from pipeline.helpers._measure import FACTOR_NONE

SECTION_ID = "cut"
TITLE = "Factor cut and evidence strength"
REQUIRES = "stats"
ORDER = 30


def build(ctx) -> str:
    factor = ctx.view.get("factor")
    lines = ["## Factor cut and evidence strength", ""]
    if factor == FACTOR_NONE:
        lines.append("_No factor selected, so the cut-level sections are not applicable; "
                     "concentration figures below are computed across all available cuts._")
    else:
        lines.append(f"**Factor**: {factor}")
        lines.append("")

    for detector, heading in (("factor_outlier", "Levels furthest from the book"),
                              ("concentration", "Concentration of excess claims"),
                              ("evidence", "Credibility and evidence budget")):
        findings = [f for f in ctx.stats.findings if f.detector == detector]
        if not findings:
            continue
        lines += [f"### {heading}", ""]
        for finding in findings:
            ctx.cite(SECTION_ID, finding.id)
            lines.append(f"- {finding.headline}")
            lines.append(f"  _Method: {finding.method}_")
        lines.append("")
    return "\n".join(lines).strip()
