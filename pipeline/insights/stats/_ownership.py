"""
_ownership.py — one claim per line, and what happens to the rest of what was measured.

Four detectors can each produce a claim about the same line: level, period shift, changepoint
and trend. They are not four stories; they are four probes of one event, and when something is
happening on a line all four tend to light up. The scorer, which credits one control once, has
been counting the other three as false claims — 28 duplicates in the corpus after step 5 — and
worse, the probes that cannot distinguish *shapes* (`changepoint` finds a break, `period_shift`
finds a difference between halves) were asserting "shock" and "step" as answers they have no
equipment to give, which is where 25 of the corpus's wrong-shape claims came from.

The shape contest (step 3) is the only detector that fits shapes against each other and
calibrates the margin, so it owns the line's claim whenever it makes one. The others do not
disappear — they become the card's evidence, published inside the claim that subsumed them,
which is what a reader actually wants: not four claims, but one claim and the measurements that
led to it.

Measured on the corpus, folding the aspects into the card cost nothing: 34 of 38 controls were
credited before it and 34 after, while the claim stream fell from 214 to 157 and precision rose
from 15.9% to 21.7%. (A first pass over the claim dump suggested five controls would be lost.
They were not: the scorer credits one control once, so when a folded claim had been the one
carrying the credit, the credit simply moved to the claim that survived — a marking artefact
mistaken for a cost, which is why the rule was measured by re-running the scorer rather than by
reading its output.)

The rule has one deliberate exception, and it exists because the contest is wrong sometimes:

    A claim that reads a **different shape family** from the card is **kept**.

The corpus contains a line whose truth is a drift where the contest fitted a shock in 2021–2024,
while `trend` named the drift across the whole window and was the only claim that matched.
Folding on ownership alone would have buried the right answer under the wrong one. Folding only
on agreement keeps the contradicting claims instead — some of which are false — and hides none of
the truth. A disagreement between two probes is information the reader needs, not noise the
screen averages away, so both stay and both say the line disagrees with itself.

The rule is therefore **one claim per line per shape family**, owned by the probe best equipped
to have found it: the card for the family it named, otherwise the strongest probe among those
that did — a searched break outranks a split fixed at the midpoint. Different families on one
line are allowed to stand together, because that is the screen admitting it cannot decide.

Folding is a change of status, never a deletion: the folded finding keeps its statistics, its
detail and its card, drops to context, and names the claim it is now evidence for.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

#: Detectors that probe one aspect of a line and should not own its claim when the contest does.
ASPECT_DETECTORS = ("level", "period_shift", "changepoint", "trend")

#: The shape each aspect probe is asserting when it claims. Coarse on purpose: these are the
#: families a reader distinguishes, and finer distinctions (step vs shock) are the contest's to
#: make, not something two single-aspect probes can settle between them.
ASPECT_FAMILY = {"level": "offset", "period_shift": "step", "changepoint": "step",
                 "trend": "drift"}

#: The contest's shapes, translated into the same families. A shock and a step are the same
#: family here: both say "the level changed at a time", and which of them it was is exactly the
#: distinction the contest exists to adjudicate.
CARD_FAMILY = {"step": "step", "shock": "step", "drift": "drift", "volatility": "scatter",
               "flat": "offset"}

#: Which probe owns a family when the contest does not claim it. A searched break is better
#: evidence of a step than a split fixed at the midpoint, so ``period_shift`` yields to
#: ``changepoint``; the other families have one probe each and the order is a formality.
FAMILY_OWNER = {"changepoint": 0, "level": 0, "trend": 0, "period_shift": 1}


@dataclass(frozen=True)
class Fold:
    """One aspect claim folded into the line's shape card."""

    line: str
    detector: str
    into: str
    shape: str
    reason: str

    def to_dict(self) -> Dict[str, str]:
        return {"line": self.line, "detector": self.detector, "into": self.into,
                "shape": self.shape, "reason": self.reason}


def card_shape(finding) -> Optional[str]:
    """The shape a shape-card finding claims, or None if it is not a shape claim."""
    if str(getattr(finding, "detector", "")) != "shape":
        return None
    if str(finding.severity) not in ("material", "watch"):
        return None
    shape = str((finding.statistics or {}).get("shape") or "")
    return shape if shape and shape != "flat" else None


def _family_of(finding) -> str:
    shape = card_shape(finding)
    if shape is not None:
        return CARD_FAMILY.get(shape, shape)
    return ASPECT_FAMILY.get(str(getattr(finding, "detector", "")), "")


def _states(finding) -> str:
    """A short clause naming what the aspect probe measured, for the card's evidence list."""
    stats = finding.statistics or {}
    detector = str(finding.detector)
    if detector == "level":
        return f"level: whole-window A/E {_fmt(stats.get('ae'))}"
    if detector == "period_shift":
        return (f"period shift: halves {_fmt(stats.get('early_ae'))} → {_fmt(stats.get('late_ae'))}, "
                f"ratio {_fmt(stats.get('ratio_late_over_early'))}")
    if detector == "changepoint":
        return (f"changepoint: best break {_fmt(stats.get('break_year'))}, "
                f"A/E {_fmt(stats.get('ae_before'))} → {_fmt(stats.get('ae_after'))}")
    if detector == "trend":
        return (f"trend: {_fmt(stats.get('slope_per_year'))}/yr over the window, "
                f"τ {_fmt(stats.get('tau'))}")
    return f"{detector}"


def _fmt(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if number != number:
        return "—"
    # A year is an identifier, not a quantity: "break 2,020" is a nonsense reading of 2020.
    if float(number).is_integer() and 1000 <= number <= 2200:
        return str(int(number))
    if abs(number) >= 1000:
        return f"{number:,.0f}"
    return f"{number:.3g}"


def apply_ownership(findings: List) -> Tuple[List[Fold], List[str]]:
    """
    Leave at most one claim per line per shape family, owned by the best-equipped probe.

    The card owns its line's claim for the family it named. For every other family some aspect
    probe has claimed, one probe owns that family — the contest disclaims it, and a searched
    break is better evidence of a step than a midpoint split — and the rest fold into it as
    evidence. Families stay separate: a line may legitimately be claimed as a drift *and* as a
    step, because that is the screen telling the reader it cannot decide.
    """
    cards: Dict[str, Tuple[str, str]] = {}
    for finding in findings:
        shape = card_shape(finding)
        if shape is not None:
            cards[str(finding.measure)] = (shape, str(finding.id))

    claims: List = []
    for finding in findings:
        if str(finding.detector) in ASPECT_DETECTORS and str(finding.severity) in ("material", "watch"):
            claims.append(finding)

    groups: Dict[Tuple[str, str], List] = {}
    for finding in claims:
        groups.setdefault((str(finding.measure), _family_of(finding)), []).append(finding)

    folds: List[Fold] = []
    disagreements: set = set()
    for (line, family), members in groups.items():
        card = cards.get(line)
        card_shape_name = card[0] if card else None
        if card_shape_name is not None and CARD_FAMILY.get(card_shape_name, card_shape_name) == family:
            owner_id, owner_label, shape, rest = card[1], "shape finding", card_shape_name, members
        else:
            members = sorted(members, key=lambda f: (FAMILY_OWNER.get(str(f.detector), 9),
                                                     str(f.detector), str(f.id)))
            owner_id, owner_label, shape, rest = str(members[0].id), str(members[0].detector), family, members[1:]
        for finding in rest:
            finding.statistics["folded_into"] = owner_id
            finding.statistics["withheld_from"] = str(finding.severity)
            finding.severity = "info"
            finding.headline = (f"{finding.headline} — not claimed separately: it is evidence for "
                                f"this line's {owner_label}.")
            folds.append(Fold(line=line, detector=str(finding.detector), into=owner_id,
                              shape=shape, reason=f"both read {family} on this line"))
        if card_shape_name is not None and CARD_FAMILY.get(card_shape_name, card_shape_name) != family:
            disagreements.add(f"{line}: {family} claimed by "
                              f"{', '.join(sorted(str(f.detector) for f in members))} while the "
                              f"shape card reads {card_shape_name}")

    for finding in claims:
        card_shape_name = cards.get(str(finding.measure), (None,))[0]
        if (card_shape_name is not None
                and CARD_FAMILY.get(card_shape_name, card_shape_name) != _family_of(finding)):
            finding.statistics["shape_disagreement"] = (
                f"{finding.detector} reads {_family_of(finding)}; this line's shape card reads "
                f"{card_shape_name} — both are claimed because the screen cannot tell which "
                f"reading is right")

    if folds:
        by_owner: Dict[str, List[str]] = {}
        for finding in findings:
            target = (finding.statistics or {}).get("folded_into")
            if target:
                by_owner.setdefault(str(target), []).append(_states(finding))
        for finding in findings:
            evidence = by_owner.get(str(finding.id))
            if evidence:
                finding.statistics["folded_evidence"] = "; ".join(evidence)
                finding.statistics["folded_claims"] = len(evidence)
    return folds, sorted(disagreements)


def summarise(folds: List[Fold], disagreements: List[str]) -> str:
    if not folds and not disagreements:
        return "every line's claims were already one claim"
    parts = []
    if folds:
        parts.append(f"{len(folds)} aspect claims folded into their line's shape finding")
    if disagreements:
        parts.append(f"{len(disagreements)} lines where a probe reads a different shape from "
                     f"the card, both still claimed")
    return "; ".join(parts)
