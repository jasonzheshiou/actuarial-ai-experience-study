"""s04_method.py — the methodology section: the models, the feeding, and the review.

Four things a reader must be able to check without reading a line of code: how A/E is
calculated, which statistical model judged each claim, how the language model was fed
(and checked), and how a human came to stand behind anything the model said. Every
statement here mirrors what the pipeline actually runs — the exact per-detector method
strings sit in the methods appendix beside it — and, like the data section, it is
written by the chassis, not by the model it describes.
"""

SECTION_ID = "method"
TITLE = "Methodology"
REQUIRES = "stats"
ORDER = 4


def _threshold(ctx) -> str:
    try:
        from pipeline.helpers._cache import AnalysisConfig
        return f"{AnalysisConfig.from_store(ctx.store).full_credibility_threshold:,.0f}"
    except Exception:  # noqa: BLE001 - a missing config says so rather than faking a number
        return "the configured"


def build(ctx) -> str:
    stats = ctx.stats
    knowledge = getattr(ctx, "knowledge", None)
    if knowledge is not None:
        stat_count = sum(1 for e in knowledge.entries if e.kind != "llm")
        llm_count = sum(1 for e in knowledge.entries if e.kind == "llm")
        review = (f"- **What entered this report from the model** — nothing by itself. A "
                  f"model output or calculated finding is report content only once the "
                  f"reviewer has added it to the report knowledge base; this build "
                  f"carries {stat_count} calculated finding(s) and {llm_count} model "
                  f"recommendation(s) the reviewer endorsed, each bound to this bundle's "
                  f"data hash and dated. Consensus entries are the model's own wording "
                  f"that repeated independent samplings agreed on, which the reviewer "
                  f"then signed. The deep dive writes only from this selection.")
    else:
        review = ("- **What entered this report from the model** — nothing by itself; the "
                  "knowledge base could not be opened for this build, so the sections "
                  "fell back to the full calculated run, and that fallback is exactly "
                  "what this line discloses.")
    return "\n".join([
        "## Methodology",
        "",
        "### How the A/E is calculated",
        "",
        "- Expected claims are priced **cell by cell** — age × gender × occupation × year "
        "— as exposure × the rate this bundle's own assumption tables assign to the "
        "cell, summed up to each reported line. A/E is the line's actual claim count "
        "divided by that expected count over the same cells: **1.000 means experience "
        "exactly at the priced assumption**, and expected is never scaled to hit "
        "targets.",
        "- Incidence lines count claims per policy person-year; the IP termination line "
        "counts terminations per disabled claim-year. The ratios are comparable across "
        "the two; the underlying rates are not.",
        "",
        "### The statistical model behind each claim",
        "",
        f"- **Level** — a Poisson deviance test of A/E = 1 on the line's claims, divided "
        f"by the line's own measured overdispersion (raw claim counts scatter more than "
        f"Poisson alone, and pretending otherwise would manufacture significance), with "
        f"a Byar interval widened to the same dispersion. A verdict is issued only when "
        f"test and interval agree; **MATERIAL** means p below α/10 with α = "
        f"{stats.alpha:g} ({stats.confidence_level:.0%} confidence).",
        "- **Shape** — five candidate shapes (constant, linear drift, a step at one year, "
        "a block, and a level carrying free year-to-year noise) scored by penalised "
        "likelihood, and the winner judged against hundreds of shapeless lines simulated "
        "from that line's own data — so searching for a break year is paid for inside "
        "the calibration rather than hidden from it.",
        "- **Break and trend** — a break search is an exhaustive single-split "
        "likelihood-ratio test across the year grid, dispersion-adjusted, with its rival "
        "splits and a leave-one-year-out sensitivity disclosed beside it; the robust "
        "trend figure is a Theil–Sen slope corroborated by Mann–Kendall.",
        "- **Termination recovery** — per-diagnosis Poisson deviance of observed "
        "recovery against the assumed recovery curves, with Bonferroni-adjusted p-values "
        "shown because every diagnosis screened is a chance to find a worst one.",
        f"- **Multiplicity and credibility** — every search is counted in full: "
        f"**{stats.tests_run:,} tests** were run for this view, of which about "
        f"{stats.expected_by_chance:g} would appear by chance even if every assumption "
        f"were exactly right. A line is fully credible from about "
        f"{_threshold(ctx)} claims; below that a result is measured and described, not "
        f"claimed.",
        "",
        "### How the language model was fed",
        "",
        f"- The model never sees the raw data. Its entire numeric world is the fact "
        f"sheet — {ctx.ledger.facts} aggregate calculated lines — and for each section "
        f"only the lines matching that section's question and citations are attached; "
        f"the lines that were dropped are recorded in the section's provenance footer.",
        "- The model calculates nothing and quotes nothing from memory: every number it "
        "writes is checked mechanically against the evidence it was given before the "
        "draft is kept, and each section's footer records the model, the token count, "
        "what was retrieved, and whether any figure failed that check. The exact prompt "
        "behind every model-written section is printed in this document's appendix.",
        review,
    ])
