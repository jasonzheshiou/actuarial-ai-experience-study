"""s60_history.py — what the record says about this view.

This section is the point of keeping a record at all: the same test on the same subject at
two dates, side by side, plus what was decided and asked in between. It is written from the
record, never from the current store, so it cannot accidentally report today's figure twice
and call it a trend.

Where there is no history the section says so plainly. "No comparison available" is more
useful to a reviewer than a silent gap, because the absence is a fact about the review
process, not about the experience.
"""

SECTION_ID = "history"
TITLE = "Recorded history and audit trail"
REQUIRES = "stats"
ORDER = 60

def build(ctx) -> str:
    lines = ["## Recorded history", ""]

    if not getattr(ctx, "record_enabled", True):
        lines.append("_Recording is switched off (`[records] enabled = false`), so nothing "
                     "from earlier reviews is available to compare against. This document "
                     "describes one view at one moment._")
        return "\n".join(lines)

    history = getattr(ctx, "history", None) or {}
    run = history.get("run")
    if run is None:
        lines.append(
            "_No recorded run of this view exists yet, so there is nothing to compare this "
            "against. The record is written when the statistical screen is calculated; once "
            "one run is in it, later reports show what moved between runs._")
        return "\n".join(lines)

    prior = history.get("prior")
    lines += [
        f"- **Written against recorded run #{run.id}** ({run.created}), method "
        f"`{run.method_version}`, {run.findings} findings from {run.tests_run:,} tests.",
    ]
    if prior is None:
        lines += ["", "_This is the first recorded run of this view. Everything below is "
                     "therefore a starting point, not a change._"]
    else:
        comparable = list(history.get("moved") or [])
        # A rerun over the same bundle is identical by construction; a table of zeros is
        # noise that trains the reader to skip the section. Only real movements are listed,
        # and the count of what did not move is stated so the emptiness is explained.
        moved = [item for item in comparable
                 if abs(item.delta) > 1e-12 or item.severity_before != item.severity_after]
        unchanged = len(comparable) - len(moved)
        new = list(history.get("new") or [])
        resolved = list(history.get("resolved") or [])
        lines += ["", f"### Since run #{prior.id} ({prior.created[:10]})", ""]
        if moved:
            lines += ["| Finding | Measure | Statistic | Then | Now | Change |",
                      "|---|---|---|---:|---:|---:|"]
            for item in sorted(moved, key=lambda c: -abs(c.delta))[:15]:
                pct = "" if item.pct is None else f" ({item.pct:+.1f}%)"
                lines.append(
                    f"| {item.subject} | {item.measure} | `{item.statistic}` "
                    f"| {item.before:.4g} | {item.after:.4g} "
                    f"| {item.delta:+.4g}{pct} |")
            if len(moved) > 15:
                lines.append(f"| … | | | | | _{len(moved) - 15} more_ |")
            lines += ["", f"_{len(moved)} finding(s) moved, matched to the previous run on "
                          f"their own citation id and comparable on a statistic present in "
                          f"both._"]
        else:
            lines += [f"_{len(comparable)} finding(s) were recorded in both runs and are "
                      f"unchanged on every comparable statistic; nothing moved between "
                      f"#{prior.id} and #{run.id}._"
                      if comparable else
                      "_No finding was recorded in both runs, so nothing can be compared "
                      "directly._"]
        if unchanged:
            lines += ["", f"_{unchanged} finding(s) were comparable and did not move._"]
        extras = []
        if new:
            extras.append(f"**{len(new)}** reported for the first time")
        if resolved:
            extras.append(f"**{len(resolved)}** no longer reported")
        if extras:
            lines += ["", " · ".join(extras) +
                      ". Appearance and disappearance follow publication thresholds, not "
                      "necessarily a change worth acting on."]

    decisions = list(history.get("decisions") or []) or list(history.get("decisions_recent") or [])
    if decisions:
        lines += ["", "### Decisions recorded", ""]
        for decision in decisions[:12]:
            stamp = decision.created[:16].replace("T", " ")
            lines.append(f"- **{stamp}** — {decision.text}")
        if decisions:
            lines += ["", "_Decisions are append-only: a later entry corrects an earlier one, "
                          "it does not replace it._"]

    conversations = list(history.get("conversations") or [])
    asked = [turn for chat in conversations for turn in chat["turns"] if turn.role == "user"]
    if asked:
        lines += ["", "### Questions asked in earlier sessions", ""]
        for turn in asked[:10]:
            lines.append(f"- {turn.text}")
        lines += ["", "_Answers were model-generated at the time; they are kept to show what "
                      "was asked, not as current findings._"]

    return "\n".join(lines)
