"""s90_appendix.py — methods, detectors and provenance. What makes the report auditable.

The appendix used to list one method string per detector and a cache key. That left the
reader of a printed report without the three things needed to weigh a finding: the level
it was judged at, how many tests were run to get there, and whether the claim was tested
at all or merely measured. All three are carried on the report and the findings now, so
they cost nothing to state and the report stops implying that every result is a
significance test.
"""

SECTION_ID = "appendix"
TITLE = "Methods and provenance"
REQUIRES = "stats"
ORDER = 90

_KIND_TEXT = {
    "test": "tested",
    "descriptive": "measured, not tested",
    "caveat": "a statement about the evidence",
}


def build(ctx) -> str:
    stats = ctx.stats
    curated = getattr(ctx, "knowledge", None) is not None
    lines = ["## Appendix — methods and provenance", "", "### Methods used", ""]

    seen: dict = {}
    for finding in ctx.known(stats.sorted()):
        seen.setdefault(finding.detector, finding.method)
    for detector, method in sorted(seen.items()):
        lines.append(f"- **{detector}** — {method or 'no method recorded'}")

    lines += [
        "",
        "### How these results should be read",
        "",
        f"- Significance level **α = {stats.alpha:g}** "
        f"({stats.confidence_level:.0%} confidence). MATERIAL means p below α/10 = {stats.alpha / 10:g}.",
        f"- **{stats.tests_run:,} tests** were run for this view. A book matching its "
        f"assumption exactly would still produce about {stats.expected_by_chance:g} of these "
        "by chance alone.",
        "- Not every result is a hypothesis test. Findings marked *measured, not tested* "
        "have no p-value; those marked *a statement about the evidence* describe how much "
        "the other findings can be relied on.",
        "",
        "### Findings, with the kind of claim each is making",
        "",
    ]
    if curated:
        lines += ["_Only the findings added to the report knowledge base are listed. "
                  "The screen calculated the full run behind this view; the counts are "
                  "in the provenance footer._", ""]
    lines += [
        "| Finding | Kind | Severity | Size | Headline |",
        "|---|---|---|---|---|",
    ]
    for finding in ctx.known(stats.sorted()):
        size = finding.size.one_line() if finding.size else "—"
        headline = finding.headline.replace("|", "/")
        lines.append(
            f"| `{finding.id}` | {_KIND_TEXT.get(finding.kind, finding.kind)} "
            f"| {finding.severity} | {size} | {headline} |"
        )

    lines += [
        "",
        "### Detectors run",
        "",
        f"{', '.join(stats.detector_run) or 'none'}",
        "",
        f"Cache key `{stats.key}` · calculated {stats.created} · {stats.duration_ms:.0f} ms",
    ]
    if stats.detector_ms:
        timings = ", ".join(f"{name} {ms:g} ms" for name, ms in sorted(stats.detector_ms.items()))
        lines += ["", f"Per-detector time: {timings}"]

    errors = stats.detector_errors
    if errors:
        lines += ["", "### Detector failures", ""]
        for detector, message in errors.items():
            lines.append(f"- `{detector}` — {message}")

    from pipeline.slides.slide_08_report_builder._build import footer
    lines += ["", footer(ctx)]
    return "\n".join(lines)
