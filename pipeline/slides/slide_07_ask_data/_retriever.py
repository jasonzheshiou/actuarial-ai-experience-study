"""
_retriever.py — deterministic retrieval over the fact sheet, no embeddings.

The whole corpus here is a few hundred typed lines about one bundle, already scored by
the statistics layer. An embedding index would add infrastructure, a model dependency
and a fresh failure mode in exchange for recall that keyword selection already provides
on a corpus this small and this well-labelled — the lines are literally prefixed
``LEVEL``, ``YEAR``, ``CUT``, ``FIT``, ``RECOVERY``, ``LAPSE``.

So retrieval is: detect which measures, which years and which kinds of line the question
is about, keep those, always keep the three header lines so the model knows what it is
looking at, and attach the statistical findings that match. What the model sees is
listable and explainable, which matters when someone asks "why did it say that".
"""

from __future__ import annotations

import re
from dataclasses import field
from typing import Dict, List, Set

from pipeline.insights._ledger import Ledger
from pipeline.insights.stats import StatReport

MAX_LINES = 90

_STOP = {
    "the", "a", "an", "is", "are", "was", "were", "do", "does", "did", "of", "in", "on",
    "for", "to", "and", "or", "what", "which", "why", "how", "many", "much", "tell", "me",
    "please", "about", "with", "than", "that", "this", "it", "be", "have", "has", "any",
    "you", "would", "could", "should", "from", "by", "at", "as", "if", "there", "been",
}

#: Question vocabulary → fact-sheet line prefixes.
_CATEGORY_KEYWORDS: Dict[str, Set[str]] = {
    "LEVEL": {"level", "overall", "total", "whole", "book", "entire", "aggregate", "a/e",
              "ratio", "assumption", "expected", "actual", "money", "claims"},
    "YEAR": {"year", "years", "trend", "drift", "path", "over", "time", "each", "by",
             "when", "started", "ended", "increasing", "decreasing", "worsening", "improving"},
    "CUT": {"factor", "cut", "level", "split", "gender", "occupation", "smoker", "state",
            "channel", "premium", "super", "diagnosis", "segment", "which", "worst", "best"},
    "FIT": {"fit", "significance", "significant", "chi", "test", "p-value", "hypothesis",
            "shape", "goodness"},
    "RECOVERY": {"recovery", "return", "work", "terminat", "disabled", "claimant", "cip",
                 "ip"},
    "LAPSE": {"lapse", "lapses", "termination", "persistency", "duration", "surrender"},
}

#: Words that name an experience line, mapped to the value used in the sheet.
_MEASURE_WORDS = {
    "death": "Death", "mortality": "Death",
    "ci": "CI", "trauma": "CI", "critical": "CI",
    "tpd": "TPD", "disablement": "TPD",
    "ip": "IP", "income": "IP", "protection": "IP",
    "recovery": "IP Termination",
}

_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")


class Retrieval:
    """What was selected, and why — shown to the user, not hidden in a prompt."""

    def __init__(self, text: str, lines: List[str], reasons: List[str],
                 measures: List[str], years: List[int], findings: str, dropped: int):
        self.text = text
        self.lines = lines
        self.reasons = reasons
        self.measures = measures
        self.years = years
        self.findings = findings
        self.dropped = dropped

    def explain(self) -> str:
        bits = list(self.reasons)
        if self.dropped:
            bits.append(f"{self.dropped} unrelated fact lines were omitted from this turn")
        return " · ".join(bits) if bits else "no filtering applied"


def retrieve(question: str, ledger: Ledger, report: StatReport,
             max_lines: int = MAX_LINES) -> Retrieval:
    """
    Select the part of the evidence a question actually concerns.

    Returns
    -------
    Retrieval
        Includes the reasoning, so the UI can show what was fed to the model.
    """
    lowered = question.lower()
    tokens = {t for t in re.findall(r"[a-z0-9\-/]+", lowered) if t not in _STOP and len(t) > 1}

    measures = sorted({canonical for word, canonical in _MEASURE_WORDS.items() if word in lowered})
    years = sorted({int(y) for y in _YEAR_RE.findall(lowered)})

    wanted: Set[str] = set()
    reasons: List[str] = []
    for category, vocabulary in _CATEGORY_KEYWORDS.items():
        if tokens & vocabulary:
            wanted.add(category)
    if wanted:
        reasons.append("line types: " + ", ".join(sorted(wanted)))
    if measures:
        reasons.append("measures: " + ", ".join(measures))
    if years:
        reasons.append("years: " + ", ".join(str(y) for y in years))

    lines = ledger.text.splitlines()
    header = [line for line in lines if line.split(" ", 1)[0] in ("BUNDLE", "WINDOW", "VIEW", "NOTE")]
    body = [line for line in lines if line not in header]

    def score(line: str) -> float:
        prefix = line.split(" ", 1)[0]
        value = 0.0
        if not wanted or prefix in wanted:
            value += 2.0
        else:
            value -= 1.5
        if measures:
            value += 3.0 if any(f" {measure} " in f" {line} " or line.split(" ")[1:2] == [measure]
                                or f"|{measure}" in line or f" {measure}|" in line
                                for measure in measures) else -1.0
        if years:
            value += 3.0 if any(str(year) in line for year in years) else -0.5
        value += float(sum(1 for token in tokens if token in line.lower()))
        return value

    ranked = sorted(((score(line), index, line) for index, line in enumerate(body)),
                    key=lambda item: (-item[0], item[1]))
    kept = [item for item in ranked if item[0] > 0.5][:max_lines]
    kept.sort(key=lambda item: item[1])

    selected = [item[2] for item in kept] or body[:max_lines]
    dropped = max(0, len(body) - len(selected))

    findings = _match_findings(tokens | {m.lower() for m in measures}, report)
    if findings:
        reasons.append(f"{findings.count(chr(10)) + 1} matching calculated findings attached")

    text = "\n".join(header + selected)
    return Retrieval(text=text, lines=selected, reasons=reasons, measures=measures,
                     years=years, findings=findings, dropped=dropped)


def _match_findings(tokens: Set[str], report: StatReport, limit: int = 12) -> str:
    """Statistical findings whose subject or headline overlaps the question."""
    if not report.findings or not tokens:
        return ""
    scored = []
    for finding in report.sorted():
        haystack = f"{finding.subject} {finding.headline} {finding.detector}".lower()
        overlap = sum(1 for token in tokens if token in haystack)
        if overlap:
            scored.append((overlap + finding.rank, finding))
    scored.sort(key=lambda item: -item[0])
    return "\n".join(
        f"- id={f.id} severity={f.severity} {f.subject}: {f.headline}"
        for _, f in scored[:limit]
    )
