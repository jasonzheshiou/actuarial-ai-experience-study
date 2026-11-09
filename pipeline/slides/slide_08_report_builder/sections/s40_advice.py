"""s40_advice.py — model commentary, labelled as such wherever it appears."""

SECTION_ID = "advice"
TITLE = "Model-generated commentary"
REQUIRES = "advice"
ORDER = 40

_PRIORITY = {1: "Act now", 2: "Near term", 3: "Monitor"}


def build(ctx) -> str:
    if not ctx.advice:
        return ""

    flagged = [r for _, r in ctx.advice if not r.clean]
    lines = [
        "## Model-generated commentary",
        "",
        "> ⚠️ **Machine-generated.** Everything in this section was produced by a language "
        "model from the aggregate fact sheet and the deterministic findings above. It was "
        "not independently verified. Figures are reproduced from the evidence given to the "
        "model; anything unverified is flagged in the dashboard.",
        "",
        f"_Model: {ctx.model_note or 'not recorded'}_",
        "",
    ]

    grouped: dict = {}
    for result, recommendation in ctx.advice:
        grouped.setdefault(result.label or result.analyst, []).append(recommendation)

    for label, recommendations in grouped.items():
        lines += [f"### {label}", ""]
        for recommendation in sorted(recommendations, key=lambda r: (r.priority, r.subject)):
            ctx.cite(SECTION_ID, recommendation.id)
            for cited in recommendation.citations:
                ctx.cite(SECTION_ID, cited)
            tag = _PRIORITY.get(recommendation.priority, str(recommendation.priority))
            warning = " ⚠️ *(contains unverified figures)*" if not recommendation.clean else ""
            lines.append(f"- **{tag} · {recommendation.subject}** — {recommendation.headline}{warning}")
            for action in recommendation.actions:
                lines.append(f"  - {action}")
            if recommendation.citations:
                lines.append(f"  - _Cites: {', '.join(recommendation.citations)}_")
        lines.append("")

    if flagged:
        lines += [
            "### Figures the model wrote that were not in its evidence",
            "",
            "These items should not be relied upon without checking the numbers against "
            "the sections above.",
            "",
        ]
        for recommendation in flagged:
            lines.append(f"- {recommendation.subject}: {', '.join(recommendation.unsourced)}")
    return "\n".join(lines).strip()
