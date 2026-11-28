"""
_render_findings.py — severity-ranked presentation of calculated findings.

Presentation only, as every slide module must be. The ordering, wording and statistics
all come from the detectors; this module decides what to show first and how much detail
to hide behind an expander.

Three things changed here, all of them answering the same complaint — "there are many
findings, I do not know what they mean, and I cannot see the numbers or the chart behind
them":

1. Every finding shows its evidence next to its headline: the formatted figures on
   the left, the chart of the rows they came from on the right, and the rows themselves
   one click down.
2. Findings are grouped into topic cards by (subject matter, measure), because CI was
   being reported five times over as five separate rows — level, trend, changepoint,
   period shift and goodness of fit are five questions about one deterioration, and
   sixty-six rows read as an alarm when about eighteen facts are in play.
3. A figure that several findings draw identically is drawn once: their comments are
   listed one after another first, and the single figure they all read comes underneath.
   The factor-outlier detector hands the same A/E-by-level bar chart to every outlier
   level it reports; repeating the picture under each copy taught reviewers to skim
   past it.

The severity/kind/topic checkboxes were removed on review: the two tabs already say what
is in scope, and the page is meant to be simple to investigate — one scroll, worst first,
one figure per picture.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from typing import Dict, List, Optional

import pandas as pd
import streamlit as st

from pipeline.insights import _knowledge
from pipeline.insights.stats._schema import (
    INFO,
    KIND_LABEL,
    MATERIAL,
    WATCH,
    StatFinding,
    StatReport,
)
from pipeline.slides._knowledge_ui import knowledge_toggle
from pipeline.slides.slide_05_statistical_screen._format import (
    cross_check_warning,
    format_statistics,
    interval_label,
    kind_line,
)
from pipeline.slides.slide_05_statistical_screen._render_evidence import render_chart, render_table

_LABELS = {MATERIAL: "Material", WATCH: "Watch", INFO: "Context"}
_RULE_COLOUR = {MATERIAL: "#c0392b", WATCH: "#e5a50a", INFO: "#b0b7bd"}

#: Which question each detector is answering, for grouping. This is presentation only —
#: the flat list is still what gets exported, ranked and cited.
_TOPICS = {
    "shape": "What shape the deviation has",
    "level": "Sitting against the assumption",
    "trend": "Movement across the window",
    "changepoint": "Movement across the window",
    "period_shift": "Movement across the window",
    "hypothesis": "Does the assumption's shape fit",
    "factor_outlier": "Where the excess sits",
    "concentration": "Where the excess sits",
    "evidence": "What this data can support",
    "coverage": "What this data can support",
    "lapse": "Terminations",
    "recovery": "Recovery experience",
}
_TOPIC_ORDER = (
    # The contest first: it is the per-line answer the other cards are evidence for, and a
    # reader who stops after this section still knows what happened, where and when.
    "What shape the deviation has",
    "Sitting against the assumption",
    "Movement across the window",
    "Recovery experience",
    "Does the assumption's shape fit",
    "Where the excess sits",
    "Terminations",
    "What this data can support",
)


def render_findings(report: StatReport, store: Optional[dict] = None,
                    scope: str = "material") -> None:
    """
    The findings, split across two tabs so the first one is short.

    ``scope="material"`` is the tab a reviewer opens first: only what the screen judged
    material. ``scope="other"`` carries everything else — the watch items, the context, and
    the tests that came back clean. Nothing is dropped by this split: the same report is
    divided, and every number in the strip is the whole run's.
    """
    in_scope = (MATERIAL,) if scope == "material" else (WATCH, INFO)
    counts = report.counts()

    if scope == "material":
        strip = st.columns(5)
        strip[0].metric("Findings", len(report.findings), help=(
            "Separate results for this view. Not the same as separate facts: one "
            "deterioration can be found by five different tests."))
        strip[1].metric("Material", counts.get(MATERIAL, 0), help=(
            f"Tested findings with p below α/10 = {report.alpha / 10:g}, or a size band "
            "this much above ordinary for descriptive ones. Read alongside Size."))
        strip[2].metric("Watch", counts.get(WATCH, 0), help=(
            f"Tested findings with p below α = {report.alpha:g}, or a mid-sized descriptive "
            "result, or a finding whose two checks disagreed."))
        strip[3].metric("Context", counts.get(INFO, 0), help=(
            "Measured, or an explicit 'no signal'. Silence here is not the same as absence — "
            "these are the tests that ran and came back clean."))
        strip[4].metric("Size of largest", _biggest(report), help=(
            "The biggest finding in claim terms. Severity says how sure the screen is; this "
            "says how much it moves."))
        st.caption(
            f"{counts['material']} material · {counts['watch']} watch · {counts['info']} context "
            f"from {len(report.detector_run)} detectors · **{report.tests_run:,} tests at α = {report.alpha:g}** "
            f"(a book that matched its assumption exactly would still produce about "
            f"{report.expected_by_chance:g} of these by chance)."
        )
    else:
        st.caption(
            f"**{sum(counts.get(level, 0) for level in in_scope)}** results the screen did not "
            f"judge material — {counts.get(WATCH, 0)} watch, {counts.get(INFO, 0)} context — "
            f"of {len(report.findings)} in the run. The "
            f"**{counts.get(MATERIAL, 0)}** material ones are on the **Calculated findings** "
            "tab. Each row below is one line and its chart — results drawn from the same "
            "figure are listed together, one after another, above the single figure they "
            "share — and opening a row gives the figures, the method and the rows."
        )

    st.divider()

    # The tabs already say what is in scope, so the old severity/kind checkbox row only
    # added clicks and a second, contradicting answer to "what is on this page". The tab
    # filter is the filter now; findings are always grouped into topic cards.
    visible = [f for f in report.sorted() if f.severity in in_scope]
    if not visible:
        st.info("Nothing here the screen judged watch or context." if scope != "material"
                else "No finding on this view reached the material threshold. "
                     "The other results are on the **Other results** tab.")
        return

    if scope == "material":
        hidden = len(report.findings) - len(visible)
        if hidden:
            st.caption(f"**{len(visible)} material**, worst and biggest first. The other "
                       f"{len(report.findings) - len(visible)} are on the **Other results** tab.")
        else:
            st.caption(f"All {len(report.findings)} findings, worst and biggest first.")

    for card in _cards(visible):
        _render_card(card, report, store)

    if scope != "material":
        _render_clean([f for f in visible if not getattr(f, "found", True)], store)


def _render_clean(quiet: List[StatFinding], store: Optional[dict]) -> None:
    """
    The tests that ran and found nothing, in one place instead of thirty cards.

    A clean result is still a fact: it is the difference between "no break was looked for"
    and "a break was looked for and isn't there", and the record keeps every one of them.
    What it is not is a finding worth a headline, so it goes in a table that fits on a
    screen — line, cut, question, years — and stays out of the ranked list.
    """
    if not quiet:
        return
    with st.expander(f"Tests that came back clean ({len(quiet)})", expanded=False):
        st.caption("These ran properly and found nothing beyond noise. They are listed so "
                   "that an empty page above is not mistaken for an untested one.")
        st.dataframe(pd.DataFrame([
            {"Line": _line_and_cut(f)[0], "Cut": _line_and_cut(f)[1],
             "Question": _INSIGHT.get(f.detector, f.detector.replace("_", " ")),
             "Period": _period(f, store),
             "Tests": max(1, int(f.tests_run or 1))}
            for f in quiet
        ]), width="stretch", hide_index=True)


# ---------------------------------------------------------------------------
# Grouping
# ---------------------------------------------------------------------------

def _cards(findings: List[StatFinding]) -> List[Dict[str, object]]:
    """
    Findings gathered by (topic, measure), worst card first.

    The grouping is deliberately on the *subject*, not the detector: four detectors
    reporting one deterioration in CI is one card with four supporting tests.
    """
    grouped: Dict[tuple, List[StatFinding]] = {}
    for finding in findings:
        grouped.setdefault((_TOPICS.get(finding.detector, "Other"), finding.measure), []).append(finding)

    cards = []
    for (topic, measure), items in grouped.items():
        rank = max(item.rank for item in items)
        cards.append({
            "topic": topic,
            "measure": measure,
            "rank": rank,
            "findings": sorted(items, key=lambda f: (-f.rank, f.detector)),
            "weight": max(_weight(f) for f in items),
        })
    order = {name: index for index, name in enumerate(_TOPIC_ORDER)}
    return sorted(cards, key=lambda c: (-c["rank"], order.get(c["topic"], 90), -c["weight"], c["measure"]))


def _weight(finding: StatFinding) -> float:
    size = finding.size
    if size is None:
        return 0.0
    for value in (size.excess_claims, size.share_of_expected, size.exposure):
        if value is not None:
            return abs(float(value))
    return 0.0


def _biggest(report: StatReport) -> str:
    sized = [f for f in report.findings if f.size and f.size.excess_claims is not None]
    if not sized:
        return "—"
    worst = max(sized, key=lambda f: abs(f.size.excess_claims or 0.0))
    return f"{worst.size.excess_claims:+,.0f}"


# ---------------------------------------------------------------------------
# Cards and findings
# ---------------------------------------------------------------------------

#: The one-line name for each question a detector asks, for the summary line. Presentation
#: wording only: the finding keeps its own detector id, method and statistics in the details.
_INSIGHT = {
    "level": "Level against assumption",
    "trend": "Drift across the window",
    "changepoint": "Best single break",
    "period_shift": "First half against second",
    "shape": "Shape of the deviation",
    "hypothesis": "Assumed shape tested",
    "concentration": "Where the excess sits",
    "factor_outlier": "Level standing out in its line",
    "evidence": "What the data can support",
    "coverage": "Pricing coverage",
    "recovery": "Termination against the assumed curve",
    "lapse": "Policy terminations",
}


def _line_and_cut(finding: StatFinding) -> tuple:
    """Which line it is, and how that line is cut — the whole fact in two words."""
    subject = str(finding.subject or "")
    measure = str(finding.measure or "") or subject.split(" \u00b7 ")[0]
    if " \u00b7 " in subject:
        cut = subject.split(" \u00b7 ", 1)[1]
    else:
        cut = str(finding.statistics.get("dimension") or "")
        level = str(finding.statistics.get("level") or "")
        cut = f"{cut} = {level}" if cut and level else (cut or "Overall")
    return (measure or subject or "All"), cut


def _study_window(store: Optional[dict]) -> str:
    store = store or {}
    start, end = store.get("study_start"), store.get("study_end")
    if not start or not end:
        meta = store.get("bundle_meta") or {}
        start, end = meta.get("study_start"), meta.get("study_end")
    if not start or not end:
        return ""
    return f"{str(start)[:4]} \u2192 {str(end)[:4]}"


def _period(finding: StatFinding, store: Optional[dict]) -> str:
    """
    The years a finding is about, taken from its own numbers.

    Each detector knows its own period differently — a break has a year, a drift has an
    end pair, a half-window test has a midpoint — so each is read from the statistic that
    holds it. Where a finding genuinely spans everything, that is said as the study window
    rather than left blank.
    """
    stats = finding.statistics
    for first, last in (("first_year", "last_year"), ("window_first_year", "window_last_year")):
        if stats.get(first) and stats.get(last):
            return f"{stats[first]} \u2192 {stats[last]}"
    if stats.get("break_year"):
        return f"break at {stats['break_year']}"
    for key in ("terminations_window", "expected_window"):
        value = stats.get(key)
        # Some detectors store a *quantity* under a window-ish name — 13,980 disabled
        # claim-years is not a period, and printing it as one is worse than saying nothing.
        if isinstance(value, str) and value.strip() and not value.strip().replace(".", "").isdigit():
            return value.strip()
    if stats.get("midpoint_year"):
        return f"either side of {stats['midpoint_year']}"
    if stats.get("years_tested"):
        return f"{stats['years_tested']} years tested"
    return _study_window(store) or "whole window"


#: Words a person uses for a shape: "shock up" is not English, "spike" is.
_SHAPE_WORDS = {"drift": "drift", "trend": "drift", "shock": "spike", "break": "step",
                "step": "step", "spike": "spike"}


def _sign(value, up: str, down: str) -> str:
    try:
        return up if float(value or 0) > 0 else down
    except (TypeError, ValueError):
        return up


def _phrase(finding: StatFinding) -> str:
    """
    What was found, in the four or five words a person would say out loud.

    Every word here comes out of the finding's own statistics — the sign of the slope,
    which side of 1.0 the A/E sits on, which half ran higher — so the short line cannot
    drift from the number it summarises.
    """
    stt = finding.statistics
    detector = finding.detector
    if detector in ("level", "factor_outlier", "recovery"):
        reference = stt.get("book_ae", 1.0)
        ae = stt.get("ae")
        side = _sign((ae - reference) if (ae is not None and reference is not None)
                     else (finding.size.excess_claims if finding.size else 0), "above", "below")
        word = {"level": "level", "factor_outlier": "level", "recovery": "termination"}[detector]
        tail = {"level": "assumption", "factor_outlier": "the book",
                "recovery": "the assumed curve"}[detector]
        return f"{word} {side} {tail}"
    if detector == "trend":
        return f"drift {_sign(stt.get('slope_per_year'), 'up', 'down')}"
    if detector == "shape":
        shape = _SHAPE_WORDS.get(str(stt.get("shape", "")).split()[0], str(stt.get("shape", "shape")))
        return f"{shape} {_sign(stt.get('magnitude', stt.get('magnitude_pct', 1)), 'up', 'down')}"
    if detector == "changepoint":
        return (f"break {_sign(float(stt.get('ae_after', 1)) - float(stt.get('ae_before', 1)), 'up', 'down')} "
                f"at {stt.get('break_year', '?')}")
    if detector == "period_shift":
        return f"second half {_sign(float(stt.get('late_ae', 1)) - float(stt.get('early_ae', 1)), 'higher', 'lower')}"
    if detector == "concentration":
        share = float(stt.get("top3_share") or 0)
        return "excess concentrated in a few levels" if share >= 0.5 else "excess spread across levels"
    if detector == "evidence":
        return ("claims above the full-credibility requirement"
                if float(stt.get("claims_over_requirement") or 0) >= 1
                else "short of the full-credibility requirement")
    if detector == "coverage":
        share = float(stt.get("share_off_table") or 0)
        return f"{share:.2%} of exposure sits off the pricing table"
    if detector == "hypothesis":
        return "assumed shape does not fit"
    return _INSIGHT.get(detector, detector.replace("_", " "))


def _years(finding: StatFinding, store: Optional[dict]) -> str:
    """The span in the same words a person writes: 2015 to 2024, not a list of keys."""
    stt = finding.statistics
    for first, last in (("first_year", "last_year"), ("window_first_year", "window_last_year")):
        if stt.get(first) and stt.get(last):
            return f"{stt[first]} to {stt[last]}"
    early, late = stt.get("early_years"), stt.get("late_years")
    if early and late:
        return f"{early} against {late}"
    if stt.get("break_year"):
        return ""                      # the break year in the phrase is the when
    for key in ("terminations_window", "expected_window"):
        value = stt.get(key)
        if isinstance(value, str) and value.strip() and not value.strip().replace(".", "").isdigit():
            return value.strip()
    return (_study_window(store) or "whole window").replace(" \u2192 ", " to ")


def _plain(finding: StatFinding, store: Optional[dict]) -> str:
    """`TPD overall drift up 2015 to 2024` — line, cut, what was found, over what span."""
    measure, cut = _line_and_cut(finding)
    cut_text = "overall" if str(cut).lower() == "overall" else str(cut)
    span = _years(finding, store)
    found = _phrase(finding)
    return f"**{measure}** {cut_text} {found} {span}".strip()


def _summary(finding: StatFinding, store: Optional[dict]) -> str:
    """The finding in one line: which line, cut how, what was found, over what years."""
    measure, cut = _line_and_cut(finding)
    parts = [f"**{measure}**", cut, _INSIGHT.get(finding.detector, finding.detector.replace("_", " ")),
             _period(finding, store)]
    if finding.size and finding.size.one_line():
        parts.append(finding.size.one_line())
    return " \u00b7 ".join(p for p in parts if p)


def _render_card(card: Dict[str, object], report: StatReport, store: Optional[dict] = None) -> None:
    findings = list(card["findings"] or [])          # type: ignore[arg-type]
    found = [f for f in findings if getattr(f, "found", True)]
    quiet = [f for f in findings if not getattr(f, "found", True)]
    with st.container(border=True):
        st.markdown(f"#### {card['topic']} — {card['measure']}")
        tests = sum(max(1, int(f.tests_run or 1)) for f in findings)
        st.caption(
            f"{len(found)} supporting result{'s' if len(found) != 1 else ''} "
            f"· {tests} test{'s' if tests != 1 else ''} run to get here"
        )
        for block in _graph_blocks(found):
            if len(block) == 1:
                _render_one(block[0], report, store)
            else:
                _render_shared(block, report, store)
        if quiet:
            asked = ", ".join(_INSIGHT.get(f.detector, f.detector.replace("_", " ")) for f in quiet)
            st.caption(f"Nothing to report on this line — {asked} came back inside noise.")


# ---------------------------------------------------------------------------
# One graph, many findings
# ---------------------------------------------------------------------------

def _graph_key(finding: StatFinding) -> Optional[str]:
    """
    Identity of the *figure* a finding draws, not of the finding.

    Several detectors hand the same picture to every finding they cut from one frame —
    the factor-outlier card repeats one A/E-by-level bar chart once per outlier level.
    Two findings with the same key would render pixel-identical charts, so they render it
    once and share the picture. The plot title is excluded because it is the finding's own
    caption; the rows are included because the picture is drawn from them.
    """
    detail = finding.detail
    if detail is None:
        return None
    if detail.plot:
        spec = {k: v for k, v in detail.plot.items() if k != "title"}
        payload: Dict[str, object] = {"plot": spec, "rows": detail.rows}
    elif detail.rows:
        payload = {"columns": detail.columns, "rows": detail.rows, "source": detail.source}
    else:
        return None
    try:
        blob = json.dumps(payload, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return None
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


def _graph_blocks(findings: List[StatFinding]) -> List[List[StatFinding]]:
    """
    Findings split into render blocks: a shared block per repeated graph, singles alone.

    Order is the card's own worst-first order, keyed on first appearance; the members of
    a shared block are the findings that drew it, in that same order.
    """
    keyed = [(f, _graph_key(f)) for f in findings]
    counts = Counter(key for _f, key in keyed if key)
    blocks: List[List[StatFinding]] = []
    claimed: set = set()
    for finding, key in keyed:
        if key is None or counts[key] < 2:
            blocks.append([finding])
        elif key not in claimed:
            claimed.add(key)
            blocks.append([f for f, k in keyed if k == key])
    return blocks


def _render_shared(findings: List[StatFinding], report: StatReport, store: Optional[dict]) -> None:
    """
    One block per repeated figure: the findings' comments first, one after another,
    then the single figure they all read — so the claims are gathered before the
    picture, not scattered underneath it.
    """
    for finding in findings:
        _render_comment(finding, report, store)
    first = findings[0]
    colour = _RULE_COLOUR.get(first.severity, "#b0b7bd")
    detail = first.detail
    st.caption(f"The {len(findings)} results above share this one figure.")
    if detail and detail.plot:
        render_chart(detail, colour, key=f"{first.id}::shared-chart")
    elif detail and detail.rows:
        render_table(detail, key=f"{first.id}::shared-table")


def _render_one(finding: StatFinding, report: StatReport, store: Optional[dict]) -> None:
    """
    One finding: a plain line and its chart. Everything else is one click down.

    The line says which line, cut how, what was found and over what span, in the words an
    actuary would use in a meeting. The chart stays because it is the fastest way to tell a
    real movement from a clever-looking one. The sentence the detector wrote, the figures,
    the method and the rows are all behind the fold — still written by the detector, still
    on the page when wanted, just not in the way of the twelve things that matter.
    """
    colour = _RULE_COLOUR.get(finding.severity, "#b0b7bd")
    _render_line(finding, store)
    if finding.detail and finding.detail.plot:
        render_chart(finding.detail, colour, key=f"{finding.id}::chart")
    elif finding.detail and finding.detail.rows:
        render_table(finding.detail, key=f"{finding.id}::table")
    _render_comment(finding, report, store)


def _render_line(finding: StatFinding, store: Optional[dict]) -> None:
    """The plain-language claim line with its severity colour beside it."""
    colour = _RULE_COLOUR.get(finding.severity, "#b0b7bd")
    st.markdown(
        f"<div style='border-left:4px solid {colour};padding-left:.7rem;margin:.6rem 0 .2rem 0;"
        f"font-size:1.02rem'>{_plain(finding, store)}</div>",
        unsafe_allow_html=True,
    )


def _render_comment(finding: StatFinding, report: StatReport, store: Optional[dict]) -> None:
    """
    Everything one finding says about a figure it may be sharing: warnings, caveats
    and the fold of its own figures, method and rows — plus the one button that turns
    a calculated finding into report content.
    """
    _render_line(finding, store)
    warning = cross_check_warning(finding)
    if warning:
        st.warning(warning, icon="\u26a0\ufe0f")
    _sensitivity_note(finding)

    with st.expander(f"Details \u2014 {_INSIGHT.get(finding.detector, finding.detector)}",
                     expanded=False):
        st.markdown(f"**What was found** \u2014 {finding.headline}")
        _detail(finding, report, store)

    # The report is written only from what a reviewer adds here — a calculated
    # finding becomes report content when a person says it matters, not before.
    # The addition is bound to the bundle's content hash, not the generator's
    # fingerprint, so replacing the data files gives the report a fresh empty
    # knowledge base instead of old verdicts about different numbers.
    data_sha, fingerprint = _knowledge.data_identity(store)
    knowledge_toggle(
        st, kind=_knowledge.STAT, ref=finding.id, data_sha=data_sha,
        fingerprint=fingerprint,
        scope=str(getattr(report, "scope", "") or ""),
        factor=str(getattr(report, "factor", "") or ""),
        subject=str(finding.subject or finding.measure or ""),
        headline=finding.headline, key=f"kb::{finding.id}",
    )
    # Backlink: when curated advice cites this finding, the two are the same
    # insight — the numbers here, the model's reading there — and the reviewer
    # should know the commentary half is already spoken for.
    advice = [e for e in _knowledge.entries(_knowledge.LLM, data_sha)
              if finding.id in e.match_ids]
    if advice:
        st.caption("🤖 A model recommendation for this same insight is already in the "
                   "report knowledge base — it will appear as labelled commentary "
                   "beside these numbers, not as a second finding.")


def _detail(finding: StatFinding, report: StatReport, store: Optional[dict]) -> None:
    """What used to be the whole card, now behind the one-line summary."""
    meta: List[str] = [_LABELS.get(finding.severity, finding.severity),
                       f"`{finding.detector}`", KIND_LABEL.get(finding.kind, finding.kind)]
    if finding.size and finding.size.one_line():
        meta.append(finding.size.one_line())
    if finding.tests_run and finding.tests_run > 1:
        meta.append(f"{finding.tests_run} tests behind this")
    st.caption(" \u00b7 ".join(meta))
    if finding.what_it_tests:
        st.caption(f"_Asking: {finding.what_it_tests}_")
    claim = kind_line(finding, report.alpha)
    if claim:
        st.caption(claim)

    st.markdown(f"**The numbers** \u00b7 {interval_label(report.confidence_level)}")
    for label, text, hint in format_statistics(finding, report.confidence_level):
        line = f"- **{label}** \u2014 {text}"
        if hint:
            line += f" *({hint})*"
        st.markdown(line)
    if not (finding.detail and (finding.detail.plot or finding.detail.rows)):
        st.caption("This finding has no per-row evidence behind it \u2014 it is a single "
                   "calculated figure. The method below names what it did use.")

    if finding.detail and finding.detail.rows:
        with st.expander(f"Evidence rows ({len(finding.detail.rows)})", expanded=False):
            render_table(finding.detail, key=f"{finding.id}::rows")

    if finding.method:
        st.markdown(f"**How it was calculated** \u2014 {finding.method}")
    if finding.evidence:
        st.markdown("**Source frames** \u2014 " + ", ".join(f"`{e}`" for e in finding.evidence))
        if store is not None:
            _source_rows(store, finding)
    duplicate = finding.statistics.get("duplicates")
    if duplicate:
        st.caption(f"Same fact as `{duplicate}` \u2014 restated on this line's own basis.")
    st.markdown("**Raw values**")
    st.json(finding.statistics)


def _sensitivity_note(finding: StatFinding) -> None:
    """
    Say out loud when a verdict leans on one year.

    This is the closest thing on the page to "is it real": if deleting a single
    experience year flips the verdict, the finding is about that year, and the reviewer
    should go and look at it before doing anything else.
    """
    flips = finding.statistics.get("sensitive_years")
    if not flips:
        return
    worst = finding.statistics.get("worst_year")
    extra = ""
    if worst is not None and worst not in flips:
        extra = f" The largest move comes from deleting {worst}."
    st.warning(
        f"Deleting {', '.join(str(year) for year in flips)} changes this verdict.{extra}",
        icon="🔍",
    )


def _source_rows(store: dict, finding: StatFinding) -> None:
    """
    Dereference the source keys into the actual rows.

    ``evidence`` used to be printed as backticked text — ``ae_by_factor:CI:State:NT`` —
    which invited the reviewer to go and check something nothing ever opened. The store
    is still right there, so show the rows and let them check.
    """
    for reference in finding.evidence:
        key, _, cell = str(reference).partition(":")
        frame = store.get(key)
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        excerpt = frame
        if cell and "Benefit" in frame.columns:
            match = frame[frame["Benefit"].astype(str) == cell]
            if not match.empty:
                excerpt = match
        st.caption(f"`{reference}` — {len(excerpt):,} rows, first {min(8, len(excerpt))}:")
        st.dataframe(excerpt.head(8), width="stretch", hide_index=True, height=180,
                     key=f"{finding.id}::{reference}")


def render_movement(comparison: Dict[str, List]) -> None:
    """
    Show what changed since the previous recorded run of this view.

    This is the reason layer 6 exists: a single run says what the experience is, two runs
    say what it has become. Only findings that are the *same test on the same subject*
    (matched by their own citation id) are compared, and only on a statistic that exists
    in both, so a number is never compared against something that merely looks alike.

    Findings that appeared or disappeared are counted rather than listed. A run either
    publishes a finding or does not, so "no longer reported" is usually a threshold
    decision a whisker away, and a wall of it would bury the movements that matter.
    """
    prior = comparison.get("prior")
    all_moved = list(comparison.get("moved") or [])
    # Two runs over the same bundle differ in nothing but the clock. Showing 74 rows of
    # "+0" would make the expander look like a finding dump and teach people to ignore it,
    # so only findings that actually moved, or changed severity, are listed.
    moved = [item for item in all_moved
             if abs(item.delta) > 1e-12 or item.severity_before != item.severity_after]
    unchanged = len(all_moved) - len(moved)
    new = list(comparison.get("new") or [])
    resolved = list(comparison.get("resolved") or [])
    if prior is None:
        return

    label = (f"What moved since run #{prior.id} ({prior.created[:10]}, "
             f"{prior.method_version})")
    with st.expander(label, expanded=False):
        if not moved and not new and not resolved:
            st.caption(f"Nothing has moved since run #{prior.id}: all "
                       f"{len(all_moved)} comparable finding(s) are unchanged, and none "
                       "appeared or disappeared.")
            return
        if unchanged:
            st.caption(f"{unchanged} comparable finding(s) are unchanged since run "
                       f"#{prior.id} and are not listed.")
        if moved:
            rows = []
            for item in sorted(moved, key=lambda c: -abs(c.delta))[:14]:
                pct = "" if item.pct is None else f"{item.pct:+.1f}%"
                rows.append({
                    "Finding": item.subject,
                    "Measure": item.measure,
                    "Statistic": item.statistic,
                    "Then": f"{item.before:.4g}",
                    "Now": f"{item.after:.4g}",
                    "Change": f"{item.delta:+.4g}" + (f" ({pct})" if pct else ""),
                    "Severity then → now": f"{item.severity_before} → {item.severity_after}",
                })
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True,
                         height=min(420, 38 + 30 * len(rows)), key="movement_since_prior")
            st.caption(f"{len(moved)} finding(s) matched to the previous run and comparable on a "
                       f"shared statistic.")
        else:
            st.caption("No finding matched between the two runs, so nothing can be compared.")
        counts = []
        if new:
            counts.append(f"**{len(new)}** reported for the first time")
        if resolved:
            counts.append(f"**{len(resolved)}** no longer reported")
        if counts:
            st.caption(" · ".join(counts) +
                       ". Appearance and disappearance follow the publication thresholds; the "
                       "underlying statistic may have barely moved.")
