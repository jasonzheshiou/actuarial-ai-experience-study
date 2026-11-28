"""
_render_cards.py — the advice in the Statistical Screen's own format.

The review asked for *exactly* the structure of **Statistical Screen — Calculated
findings**, and that means the same four things, in the same order:

1. The insight line reads like the screen's own: line, cut, what was found, over what
   span — ``**CI** overall drift up 2015 to 2024``. When the recommendation cites a
   calculated finding, the line *is* the screen's own line, produced by the screen's
   own wording function, so it cannot drift from the figure it matches. When the
   model wrote something the screen never tested, the line is built from the model's
   own claim in the same shape, and carries the **new** badge instead.
2. The graph comes immediately after the insight — never buried under paragraphs.
3. Recommendations that read the same figure list every insight first, then draw the
   one shared picture underneath them all, with the model's wording, actions and
   evidence per recommendation below the picture.
4. An insight that matches a calculated finding says so on the line
   (📊 same as Statistical Screen); one that rests only on fact-sheet figures, or on
   nothing verifiable, says that instead — the same honest badges as before, just
   where they can be seen while scanning the lines.

The charts are not drawn here. Each recommendation cites finding ids; a citation that
resolves to a finding of the current statistical report lends that finding's own
evidence figure to the card, drawn by the same renderer the statistical screen uses.
So the picture under an insight is the verified picture, never a replot of what the
model paraphrased.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Optional

import streamlit as st

from pipeline.insights import _knowledge
from pipeline.insights.stats._schema import StatFinding, StatReport
from pipeline.slides._knowledge_ui import knowledge_toggle
from pipeline.slides.slide_06_llm_recommendations._schema import Recommendation

#: Priority reads as the statistical screen's severities read — same colours, same
#: visual weight, so the two slides can be scrolled in one pass without re-learning
#: what a red rule means.
_PRIORITY_COLOUR = {1: "#c0392b", 2: "#e5a50a", 3: "#b0b7bd"}
_PRIORITY_LABEL = {1: "1 · act now", 2: "2 · near term", 3: "3 · monitor"}


def _normalise_citation(text: str) -> str:
    """``"LEVEL Death"``, ``"level | CI"`` and ``"level|CI"`` all collapse to ``level|ci``."""
    parts = [part for part in re.split(r"[|\s]+", str(text or "").strip()) if part]
    return "|".join(part.lower() for part in parts)


def _resolve(citation: str, by_id: Dict[str, StatFinding]) -> Optional[StatFinding]:
    """
    One citation string to the finding it names, if it names one.

    Models emit ``level|CI``, ``level | CI``, ``LEVEL|CI`` and — writing from the
    evidence sheet's labels — ``LEVEL Death`` for the same finding, and there is no
    reason to punish the page for that; but a citation that matches nothing is
    reported as unmatched rather than guessed at — attaching the wrong evidence is
    worse than attaching none.
    """
    text = str(citation or "").strip()
    if not text:
        return None
    if text in by_id:
        return by_id[text]
    tidy = "|".join(part.strip() for part in text.split("|"))
    if tidy in by_id:
        return by_id[tidy]
    by_normal: Dict[str, StatFinding] = {}
    for key, finding in by_id.items():
        by_normal.setdefault(_normalise_citation(key), finding)
    return by_normal.get(_normalise_citation(text))


def _graph_key(finding: StatFinding) -> Optional[str]:
    """
    Identity of the *figure* a finding draws — same rule as the statistical screen.

    Imported lazily so this module loads even if the statistical slide is ever
    removed; the hash itself (plot spec minus title, plus the rows it is drawn from)
    must stay the single definition, or the two slides would disagree about which
    pictures are the same picture.
    """
    try:
        from pipeline.slides.slide_05_statistical_screen._render_findings import (
            _graph_key as _screen_key,
        )
    except Exception:  # noqa: BLE001 - no screen, no shared-figure logic
        return None
    return _screen_key(finding)


def _blocks(items: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """
    Recommendations split into render blocks: shared figure first-insight-first.

    Order is the priority order already applied to the flat list; a block's members
    are every recommendation that reads that figure, in that same order.
    """
    keyed = [(item, item["graph_key"]) for item in items]
    counts = Counter(key for _item, key in keyed if key)
    blocks: List[List[Dict[str, Any]]] = []
    claimed: set = set()
    for item, key in keyed:
        if key is None or counts[key] < 2:
            blocks.append([item])
        elif key not in claimed:
            claimed.add(key)
            blocks.append([i for i, k in keyed if k == key])
    return blocks


def _assemble(results: List[Any], report: StatReport,
              subject: Optional[str] = None, store: Optional[dict] = None
              ) -> List[Dict[str, Any]]:
    """
    Every recommendation of the latest sampling, with its evidence resolved.

    Resolving happens once, here: the citations decide the sort order's tie-break,
    the graph grouping, the insight line and the badges, and all four must read the
    same resolution or a card could be grouped under a figure it does not cite.

    ``subject`` narrows to one line (Death, TPD, IP …) when the picker is not on
    All; None keeps every recommendation, which is the default.
    """
    by_id = {finding.id: finding for finding in report.findings}
    # The advice was generated from *this* data's numbers, so its report button is
    # bound to the same content hash the statistical screen binds to.
    data_sha, fingerprint = _knowledge.data_identity(store)
    if not data_sha:
        data_sha = f"fp:{getattr(report, 'fingerprint', '') or ''}"
    items: List[Dict[str, Any]] = []
    for result in results:
        if not result.ok:
            continue
        for rec in result.recommendations:
            if subject is not None and str(rec.subject) != subject:
                continue
            cited: List[StatFinding] = []
            unmatched: List[str] = []
            for citation in rec.citations:
                finding = _resolve(citation, by_id)
                if finding is not None:
                    if finding not in cited:
                        cited.append(finding)
                else:
                    unmatched.append(str(citation))
            # The figure that *shows the claim the card makes*: whichever cited
            # finding's subject the model's own words name — so a claim about a
            # named cut gets that cut's picture, not the overall one the model
            # happened to cite first. Falls back to citation order when the
            # statement names no cut.
            chart = pick_figure_finding(cited, f"{rec.subject} {rec.headline}")
            items.append({
                "rec": rec,
                "analyst": result.label or result.analyst,
                "findings": cited,
                "unmatched": unmatched,
                "graph_finding": chart,
                "graph_key": _graph_key(chart) if chart is not None else None,
                # Carried so each card's report button can bind to the right data
                # snapshot without the renderer reaching back for the report.
                "data_sha": data_sha,
                "fingerprint": fingerprint,
                "scope": str(getattr(report, "scope", "") or ""),
                "factor": str(getattr(report, "factor", "") or ""),
            })
    return sorted(items, key=lambda item: (item["rec"].priority, item["rec"].subject,
                                           item["rec"].id))


def render_cards(results: List[Any], report: StatReport,
                 subject: Optional[str] = None, store: Optional[dict] = None) -> None:
    """The advice as insight-first cards, in the statistical screen's structure."""
    items = _assemble(results, report, subject, store)
    if not items:
        st.info("No analysts produced usable recommendations for this view."
                if subject is None else
                f"No recommendation in the latest sampling is about **{subject}**.")
        return
    for block in _blocks(items):
        for item in block:
            item["key_id"] = f"{item['analyst']}-{item['rec'].id}"
        if len(block) == 1:
            _render_single(block[0], store)
        else:
            _render_shared(block, store)


# ---------------------------------------------------------------------------
# The insight line
# ---------------------------------------------------------------------------

def _key_finding(item: Dict[str, Any]) -> Optional[StatFinding]:
    """The finding whose claim this recommendation is restating, when there is one."""
    return item["findings"][0] if item["findings"] else None


def _plain_line(item: Dict[str, Any], store: Optional[dict]) -> str:
    """
    The insight in the statistical screen's own words: ``**CI** overall drift up …``.

    When the recommendation cites a calculated finding, the line is produced by the
    screen's own plain-line function — every word comes out of the finding's
    statistics, which is exactly what keeps it honest, and what guarantees the two
    slides say the same fact the same way. When nothing resolves, the line is shaped
    from the model's own claim in the same order (line, cut, what, when); it carries
    the new badge, so a borrowed shape never borrows unearned authority.
    """
    finding = _key_finding(item)
    if finding is not None:
        try:
            from pipeline.slides.slide_05_statistical_screen._render_findings import _plain
            return _plain(finding, store)
        except Exception:  # noqa: BLE001 - the screen is optional; the card is not
            pass
    rec: Recommendation = item["rec"]
    subject = str(rec.subject or "All")
    measure, _, cut = subject.partition(" \u00b7 ")
    measure = measure or "All"
    cut = cut or "overall"
    # The screen's own sentence-shape: first clause of the claim, with the leading
    # restatement of the benefit name removed so the line does not say CI twice.
    clause = re.split(r"[;.]", rec.headline, 1)[0].strip()
    if clause.lower().startswith(measure.lower()):
        clause = clause[len(measure):].strip() or clause
    span = ""
    try:
        from pipeline.slides.slide_05_statistical_screen._render_findings import _study_window
        span = (_study_window(store) or "").replace(" \u2192 ", " to ")
    except Exception:  # noqa: BLE001 - no window known, say none rather than guess one
        pass
    return f"**{measure}** {cut} {clause}{(' ' + span) if span else ''}".strip()


def _render_insight(item: Dict[str, Any], store: Optional[dict]) -> None:
    """The plain claim line with its severity-colour rule, priority and match badge."""
    rec: Recommendation = item["rec"]
    colour = _PRIORITY_COLOUR.get(rec.priority, "#b0b7bd")
    badges = [_PRIORITY_LABEL.get(rec.priority, str(rec.priority))]
    if item["findings"]:
        badges.append("\U0001f4ca same as Statistical Screen")
    st.markdown(
        f"<div style='border-left:4px solid {colour};padding-left:.7rem;"
        f"margin:.6rem 0 .2rem 0;font-size:1.02rem'>{_plain_line(item, store)}"
        f"<span style='color:#5b6770;font-size:.84em'>&nbsp;&nbsp;· "
        f"{' · '.join(badges)}</span></div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# The model's words, under the insight and its figure
# ---------------------------------------------------------------------------

def _evidence_note(item: Dict[str, Any]) -> str:
    """
    Whether statistics identified this before, or it is new.

    Three honest states, not two: *identified* citations are calculated findings;
    fact-sheet ids (``LEDGER`` lines such as ``FIT Death``) are verified *figures*
    but no finding tested them; and nothing-resolving means the model wrote this
    without pointing at anything the screen computed.
    """
    rec: Recommendation = item["rec"]
    if item["findings"]:
        ids = ", ".join(f"`{f.id}`" for f in item["findings"][:4])
        more = f" (+{len(item['findings']) - 4} more)" if len(item["findings"]) > 4 else ""
        return (f"📊 **Statistical evidence** — identified on the Statistical Screen "
                f"by: {ids}{more}.")
    if item["unmatched"]:
        return ("🧾 **Fact-sheet figures only** — the numbers are real and verified, "
                "but no calculated finding tested this claim; it is the model's own "
                f"reading (cites: {', '.join(f'`{c}`' for c in item['unmatched'][:4])}).")
    if rec.citations:
        return ("🆕 **New** — the model cited "
                + ", ".join(f"`{c}`" for c in rec.citations[:4])
                + ", which this view's statistics do not contain.")
    return ("🆕 **New** — nothing cited: the model's own reading beyond what the "
            "statistical screen established.")


def _render_body(item: Dict[str, Any]) -> None:
    """Everything the model adds around the claim: wording, actions, evidence, fold."""
    rec: Recommendation = item["rec"]
    st.caption(f"The model's own wording — _{rec.headline}_")
    for action in rec.actions:
        st.markdown(f"&nbsp;&nbsp;&nbsp;• {action}")
    if rec.rationale:
        st.caption(f"_{rec.rationale}_")
    st.caption(_evidence_note(item))
    if not rec.clean:
        st.error("⚠️ Figure(s) not present in the fact sheet given to the model: "
                 + ", ".join(f"`{value}`" for value in rec.unsourced)
                 + ". Treat this item as unverified — do not copy it into a report.")
    _render_details(item)

    # Same-insight cross-talk with the knowledge base: the advice *is* the same
    # statistical insight as any finding its citations resolved to, so say who is
    # already curated before the reviewer decides, and say what each half writes
    # once both are in. Adding advice never duplicates a finding — the finding
    # appears in its numbers section, the advice in the commentary section.
    matched = ", ".join(f.id for f in item["findings"])
    known = _knowledge.has(_knowledge.LLM, f"{item['analyst']}|{rec.id}",
                           str(item.get("data_sha") or ""))
    if item["findings"] and item.get("data_sha") is not None:
        selection = _knowledge.selection(item["data_sha"])
        overlap = [f.id for f in item["findings"]
                   if selection is not None and f.id in selection.stat]
        if overlap and not known:
            st.caption("📚 The same insight is already in the report knowledge base as "
                       "calculated "
                       + ("finding" if len(overlap) == 1 else "findings")
                       + " " + ", ".join(f"`{f}`" for f in overlap[:3])
                       + " — adding this advice writes the model's reading beside it, "
                         "not a second copy of the finding.")
        elif overlap:
            st.caption("Both are curated for this data: "
                       + ", ".join(f"`{f}`" for f in overlap[:3])
                       + " contribute the numbers in their section; this advice "
                         "contributes the model's commentary, labelled as such.")

    # The same report button the statistical screen puts on its cards: only advice
    # a reviewer has added is written into the report, model output is never
    # report content by default.
    knowledge_toggle(
        st, kind=_knowledge.LLM, ref=f"{item['analyst']}|{rec.id}",
        data_sha=str(item.get("data_sha") or ""),
        fingerprint=str(item.get("fingerprint") or ""),
        scope=str(item.get("scope") or ""), factor=str(item.get("factor") or ""),
        subject=str(rec.subject or ""), headline=rec.headline,
        matches=matched,
        key=f"kb::{item.get('key_id') or rec.id}",
    )


def _render_details(item: Dict[str, Any]) -> None:
    rec: Recommendation = item["rec"]
    with st.expander("Details — model's own wording and citations", expanded=False):
        st.caption(f"**Analyst** `{item['analyst']}` · **id** `{rec.id}` · "
                   f"**confidence** {rec.confidence}")
        if rec.citations:
            st.caption("**Cites** " + ", ".join(f"`{c}`" for c in rec.citations))
        else:
            st.caption("**Cites** nothing.")


def render_figure(finding: Optional[StatFinding], key: str) -> None:
    """
    Draw one finding's figure exactly as the statistical screen draws it.

    Exactly the same format means exactly the same inputs: the finding's own
    evidence detail *and* the finding's own severity colour, taken from the
    screen's own rule map, so a figure drawn off-screen (on an advice card or a
    consensus claim) is the figure from the screen, not a recoloured retype of
    it. Shared by the cards and the consensus view so the two can never drift.
    """
    if finding is None or not finding.detail:
        return
    try:
        from pipeline.slides.slide_05_statistical_screen._render_evidence import (
            render_chart, render_table,
        )
        from pipeline.slides.slide_05_statistical_screen._render_findings import _RULE_COLOUR
    except Exception:  # noqa: BLE001 - advice still stands without the screen's charts
        return
    colour = _RULE_COLOUR.get(finding.severity, "#b0b7bd")
    if finding.detail.plot:
        render_chart(finding.detail, colour, key=f"{key}::chart")
    elif finding.detail.rows:
        render_table(finding.detail, key=f"{key}::table")


def _subject_terms(finding: StatFinding) -> List[str]:
    """
    The subject's distinguishing phrases, small to large.

    ``"IP Termination · Diagnosis = Mental Health"`` contributes the line name, the
    whole cut, and the bare value ``"mental health"`` — the value alone is what a
    claim actually says when it talks about that slice of the book.
    """
    terms: List[str] = []
    for part in str(finding.subject or "").split(" · "):
        part = part.strip().casefold()
        if not part:
            continue
        terms.append(part)
        if "=" in part:
            value = part.split("=", 1)[1].strip()
            if value:
                terms.append(value)
    return terms


def pick_figure_finding(cited: List[StatFinding], statement: str = "") -> Optional[StatFinding]:
    """
    The cited finding whose figure actually shows what is being said.

    Order-of-citation is the wrong authority for a picture: a claim about Mental
    Health that cites the overall level finding first would then show the overall
    chart — a true picture of the wrong statement. Instead every cited finding
    that has a figure is scored by how much of its own subject the statement
    itself names (a cut like ``Diagnosis = Mental Health`` matches the words
    "Mental Health" in the claim), and the best-matching figure wins; citation
    order still breaks ties. When the statement names no cut, the lead citation's
    figure stands, as before.
    """
    text = str(statement or "").casefold()

    def _charted(f: StatFinding) -> bool:
        return bool(f.detail and (f.detail.plot or f.detail.rows))

    def score(f: StatFinding) -> int:
        return sum(len(term) for term in _subject_terms(f) if term in text)

    best, best_score = None, -1
    for finding in cited:
        if not _charted(finding):
            continue
        s = score(finding)
        if s > best_score:
            best, best_score = finding, s
    return best


def resolve_citations(citations, report: StatReport) -> List[StatFinding]:
    """
    Citation strings to the calculated findings they name, in citation order.

    Shared with the consensus view so a claim and a card resolve the same citations
    the same way — one resolution rule, not two that can drift apart.
    """
    by_id = {finding.id: finding for finding in report.findings}
    cited: List[StatFinding] = []
    for citation in citations or ():
        finding = _resolve(str(citation), by_id)
        if finding is not None and finding not in cited:
            cited.append(finding)
    return cited


def claim_figure_finding(citations, report: StatReport,
                         statement: str = "") -> Optional[StatFinding]:
    """
    The finding whose figure shows a claim, resolved from its citations.

    Same rule as the cards — citations resolve against the current view's
    findings, and the figure is the cited finding whose subject the claim's own
    words name (see ``pick_figure_finding``). None when nothing the claim cites
    resolves to a calculated finding — a claim about uncalculated things has no
    honest picture, and gets none.
    """
    return pick_figure_finding(resolve_citations(citations, report), statement)


def _render_figure(item: Dict[str, Any]) -> None:
    """
    The cited finding's own figure, in the screen's format — the card's wrapper.

    The card's border keeps the priority colour: that is the recommendation's
    urgency, a different fact from the finding's severity, which belongs to the
    figure itself.
    """
    render_figure(item["graph_finding"], f"rec::{item['key_id']}")


def _render_single(item: Dict[str, Any], store: Optional[dict]) -> None:
    """Insight first, its figure immediately after, the model's words under both."""
    rec: Recommendation = item["rec"]
    with st.container(border=True):
        st.markdown(f"#### {rec.subject}")
        _render_insight(item, store)
        _render_figure(item)
        _render_body(item)


def _render_shared(items: List[Dict[str, Any]], store: Optional[dict]) -> None:
    """
    One block per shared figure: every insight line first, then the one picture
    they all read, then each recommendation's wording, actions and evidence.
    """
    subjects = list(dict.fromkeys(str(item["rec"].subject) for item in items))
    with st.container(border=True):
        st.markdown(f"#### {subjects[0]}" if len(subjects) == 1
                    else f"#### {' · '.join(subjects)}")
        for item in items:
            _render_insight(item, store)
        first = items[0]
        if first["graph_finding"] is not None:
            st.caption(f"The {len(items)} recommendations above share this one figure.")
            _render_figure(first)
        for item in items:
            _render_body(item)
