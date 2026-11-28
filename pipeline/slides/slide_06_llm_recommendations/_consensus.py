"""
_consensus.py — what repeated samplings agree on, and what falls below the line.

One answer from a model is an anecdote. Asked ten times about the same bundle it disagrees
with itself, and the interesting part is the shape of that disagreement: a point raised in
every sampling is a reading of the data, a point raised twice may be a mood. This module
turns the recorded judgements into counts and nothing else — no statistic is recomputed here,
no severity is reassigned, and the deterministic findings stay exactly as the engine left them.

Three decisions are load-bearing and stated here because they change the numbers:

**The unit is the sampling, not the run.** One press of *Generate* is one batch in the record,
and asking twice about the same statistics run writes a second batch. Counting distinct runs
would call ten samplings of one bundle a sample of one; counting judgements would call five
analysts agreeing five observations. So a claim is credited **once per batch**, however many
analysts inside that batch made it, and the denominator is the number of comparable batches.

**Comparability is enforced, not assumed.** Runs recorded under the old five-analyst pass, or
under a different findings scope, are answers to a different question. Pooling them would
silently blend two questions into one share, so batches that do not match the current prompt
are set aside and counted out loud in ``incomparable``.

**Clustering is keyword matching, and says so.** ``CONCEPTS`` and ``IDENTITY_NAMES`` below are
the whole rule: no model, no embedding, nothing that could quietly change the count between two
viewings of the same page. The cost is real — a sentence like "a shock rather than a drift" is
filed under the shock, because the assertion wins over the rejection, and keywords cannot read
that reliably. Every claim therefore carries the model's own sentence alongside it, so a
mislabel is visible on the face of the page rather than buried in a tally.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from pipeline.insights import _records
from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

#: The default line a point has to clear to be shown as advice. Half the samplings, because
#: half is what a reader reads into a majority — and worth stating, since a third and two
#: thirds give genuinely different lists at small n.
DEFAULT_SHARE = 0.50

#: Keyword concepts, checked in order, first match wins when collapsing to one point.
CONCEPTS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("mix-shift", ("mix shift", "premium type", "gender")),
    ("changepoint", ("changepoint", "step between", "stepped", "regime", "break")),
    ("shock", ("shock",)),
    ("drift", ("drift", "deteriorat", "trend upward")),
    ("mental-health", ("mental health",)),
    ("recovery", ("recovery", "recover")),
    ("termination", ("terminat",)),
    ("level", ("a/e of", "ran at", "level", "assumption")),
    ("dispersion", ("dispersion", "precision", "confidence interval")),
    ("basis", ("basis", "lapse", "no basis")),
)

#: What a cluster of concepts *means*, in plain words. The order is the rule.
IDENTITY_NAMES: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("mix-shift",), "check the step for a mix shift by Gender and Premium Type"),
    (("shock", "level"), "the level is set by a 2020–2022 shock, not a drift"),
    (("shock",), "the excess is a 2020–2022 shock, not a drift"),
    (("changepoint", "drift"), "the drift is a step between 2020 and 2021, not a slide"),
    (("changepoint",), "investigate the step between 2020 and 2021"),
    (("drift",), "{subject} drifts up across 2015 to 2024"),
    (("level",), "{subject} runs above assumption overall"),
    (("mental-health",), "Mental Health lives behave differently from the assumption"),
    (("recovery",), "the recovery assumption is off"),
    (("termination",), "the termination assumption is off"),
    (("dispersion",), "the estimate is too imprecise to price from"),
    (("basis",), "a lapse finding rests on nothing"),
)

#: The three things a point can be, which decide whether a frequency rule may silence it.
KIND_TASK, KIND_CAUTION, KIND_FACT = "a thing to do", "a caution", "a statement of fact"


def concepts_in(text: str) -> Tuple[str, ...]:
    """Concept keywords a headline asserts. Deliberately crude: keyword presence only."""
    low = (text or "").lower()
    return tuple(name for name, needles in CONCEPTS if any(needle in low for needle in needles))


def claim_identity(concepts: Sequence[str], subject: str) -> str:
    """Collapse a concept set to the one point being made, first match wins."""
    for needed, name in IDENTITY_NAMES:
        if all(concept in concepts for concept in needed):
            return name.format(subject=subject)
    return f"something else about {subject}"


#: Verbs that make a headline an instruction rather than a claim about the data.
TASK_VERBS = ("check", "verify", "review", "investigate", "analyse", "analyze", "re-run",
              "confirm", "compare", "monitor", "examine", "look into", "test whether",
              "should be", "must be", "reprice", "hold flat")

#: Language marking a claim as a warning about the evidence rather than a reading of it.
CAUTION_WORDS = ("imprecise", "cannot", "can not", "not support", "insufficient", "too thin",
                 "caveat", "no basis", "not enough", "unreliable", "not justified",
                 "not be concluded", "over-read", "over-reading", "uncertain", "at best")


def kind_of(wordings: Iterable[str] = (), analysts: Iterable[str] = ()) -> str:
    """
    Whether a point is a task, a caution or a statement of fact — judged from the sentence.

    This matters because the threshold may silence a statement and should not silence an
    instruction: a check that came back in three samplings out of ten is a weak claim about
    the data and a perfectly reasonable thing still to do, and dropping it on a vote is the
    worse error. With five analysts, who raised a point was a fair proxy — ``next_steps``
    wrote tasks, ``limits`` wrote cautions. With one analyst reading everything that proxy
    says nothing, so the wording is read instead. It is still keyword matching and still
    coarse: a caution phrased as an instruction files as an instruction. The sentence is
    printed under every label, so a misfiling is visible rather than buried.
    """
    who = set(analysts or ())
    if who & {"next_steps"}:
        return KIND_TASK
    if who & {"limits"}:
        return KIND_CAUTION
    text = " ".join((w or "").lower() for w in (wordings or ()))
    if any(verb in text for verb in TASK_VERBS):
        return KIND_TASK
    if any(marker in text for marker in CAUTION_WORDS):
        return KIND_CAUTION
    return KIND_FACT


def wilson(hits: int, total: int, confidence: float = 0.95) -> Tuple[float, float, float]:
    """
    Wilson score interval for a proportion: (point, lower, upper).

    Used because small samples are honest only with their width attached. 3 of 7 is 43% and
    could plausibly be anywhere from 15% to 75%, so calling it a minority is a claim the data
    does not support; 41 of 100 is also 41% and is settled. Same share, different standing,
    and only the interval says which is which.
    """
    if total <= 0:
        return 0.0, 0.0, 0.0
    z = {0.90: 1.6449, 0.95: 1.9600, 0.99: 2.5758}.get(round(confidence, 2), 1.9600)
    p = hits / total
    denom = 1.0 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return p, max(0.0, centre - margin), min(1.0, centre + margin)


def _figures_in(text: str) -> List[str]:
    """Figures the sentence actually puts forward: years and small bare counts are dropped."""
    out: List[str] = []
    for token in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text or ""):
        if re.fullmatch(r"(19|20)\d\d", token):
            continue
        if "." not in token and "," not in token and len(token) <= 3:
            continue
        if token not in out:
            out.append(token)
    return out


@dataclass(frozen=True)
class Claim:
    """One point, and how many samplings made it."""

    identity: str
    subject: str
    samplings: Tuple[str, ...]
    total_samplings: int
    analysts: Tuple[str, ...]
    wordings: Tuple[str, ...]
    figures: Tuple[str, ...]
    kind: str
    priorities: Tuple[int, ...] = ()
    citations: Tuple[str, ...] = ()
    unsourced: Tuple[str, ...] = ()

    @property
    def count(self) -> int:
        return len(self.samplings)

    @property
    def share(self) -> float:
        return self.count / self.total_samplings if self.total_samplings else 0.0

    @property
    def interval(self) -> Tuple[float, float, float]:
        return wilson(self.count, self.total_samplings)

    @property
    def firm(self) -> bool:
        """True when the interval itself sits above half — a majority, not a coin toss."""
        return self.interval[1] >= DEFAULT_SHARE

    @property
    def wording(self) -> str:
        """The model's own sentence, so the label can be checked against what was said."""
        return self.wordings[0] if self.wordings else self.identity

    @property
    def adopted(self) -> bool:
        return self.share >= DEFAULT_SHARE


def samplings(rows: Sequence[_records.JudgementRow]) -> Dict[str, List[_records.JudgementRow]]:
    """Group judgement rows into samplings — one batch is one asking of the question."""
    out: Dict[str, List[_records.JudgementRow]] = {}
    for row in rows or []:
        if not row.ok:
            continue
        out.setdefault(row.batch, []).append(row)
    return out


def comparable(sam: Dict[str, List[_records.JudgementRow]], *, prompt_versions: Sequence[str] = (),
               analysts: Sequence[str] = ()) -> Tuple[Dict, Dict[str, str]]:
    """
    Split samplings into those answering *this* question and those answering another.

    A batch made by five analysts with every finding in front of it is not a sample of the
    same question as one pass reading the material findings only. Blending them would produce
    a share that belongs to no question that was ever asked, so mismatched batches are set
    aside and reported, never folded in quietly.
    """
    keep: Dict[str, List[_records.JudgementRow]] = {}
    set_aside: Dict[str, str] = {}
    want, want_versions = set(analysts), set(prompt_versions)
    for batch, rows in sam.items():
        who = {r.analyst for r in rows}
        versions = {r.prompt_version for r in rows}
        if want and not who <= want:
            set_aside[batch] = f"asked of {', '.join(sorted(who - want))} as well"
        elif want_versions and versions and versions != want_versions:
            set_aside[batch] = ("prompt v" + "/".join(sorted(versions)) + " against v"
                                + "/".join(sorted(want_versions)))
        else:
            keep[batch] = rows
    if set_aside:
        logger.info(f"consensus: {len(set_aside)} sampling(s) set aside as incomparable")
    return keep, set_aside


def claims(sam: Dict[str, List[_records.JudgementRow]], subject: Optional[str],
           total_samplings: Optional[int] = None) -> List[Claim]:
    """
    Cluster advice across samplings, crediting each sampling once.

    ``subject=None`` clusters across every subject at once: the bucket key grows the
    subject so Death's drift and TPD's drift stay two points, each Claim still
    carrying the subject it belongs to so the page can label it.

    Returns most-supported first, and every claim carries the sentences behind it, because a
    count without its evidence is the thing this whole slide exists to avoid.
    """
    total = total_samplings if total_samplings is not None else len(sam)
    bucket: Dict[Tuple[str, str], Dict[str, object]] = {}
    for batch, rows in sam.items():
        for row in rows:
            if subject is not None and row.subject != subject:
                continue
            owner = subject or (row.subject or "—")
            identity = claim_identity(concepts_in(row.headline), owner)
            key = (owner, identity)
            entry = bucket.setdefault(key, {"samplings": set(), "analysts": set(),
                                            "wordings": [], "figures": [], "priorities": [],
                                            "citations": [], "unsourced": []})
            entry["samplings"].add(batch)
            entry["analysts"].add(row.analyst)
            if row.headline and row.headline not in entry["wordings"]:
                entry["wordings"].append(row.headline)
            for figure in _figures_in(row.headline)[:3]:
                if figure not in entry["figures"]:
                    entry["figures"].append(figure)
            entry["priorities"].append(row.priority)
            entry["citations"].extend(row.citations)
            entry["unsourced"].extend(row.unsourced)
    out = [Claim(identity=identity, subject=owner, samplings=tuple(sorted(e["samplings"])),
                 total_samplings=total, analysts=tuple(sorted(e["analysts"])),
                 wordings=tuple(e["wordings"]), figures=tuple(e["figures"]),
                 kind=kind_of(e["wordings"], e["analysts"]),
                 priorities=tuple(sorted(set(e["priorities"]))),
                 citations=tuple(dict.fromkeys(e["citations"])),
                 unsourced=tuple(dict.fromkeys(e["unsourced"])))
           for (owner, identity), e in bucket.items()]
    return sorted(out, key=lambda c: (-c.count, c.subject, c.identity))


def split(found: Sequence[Claim], *, share: float = DEFAULT_SHARE,
          require_confidence: bool = False,
          tasks_exempt: bool = True) -> Tuple[List[Claim], List[Claim], List[Claim]]:
    """
    Divide claims into advice, exempt tasks and hidden, and keep the three apart.

    ``require_confidence`` asks the stricter question — not "did half the samplings say it"
    but "is the underlying rate above half at 95% confidence". At ten samplings the two
    disagree constantly and that is the honest state of affairs, not an inconvenience: a
    strict rule on a small sample hides almost everything, so the plain share is the default
    and the interval is offered beside it rather than replacing it.

    Tasks return ``(adopted, exempt, hidden)`` because a below-threshold instruction is still
    shown, labelled; the frequency of an instruction is not a reason to drop it.
    """
    adopted: List[Claim] = []
    exempt: List[Claim] = []
    hidden: List[Claim] = []
    for claim in found:
        clears = claim.interval[1] >= share if require_confidence else claim.share >= share
        if clears:
            adopted.append(claim)
        elif tasks_exempt and claim.kind == KIND_TASK:
            exempt.append(claim)
        else:
            hidden.append(claim)
    return adopted, exempt, hidden


def subjects_for_view(*, fingerprint: str, scope: str, factor: str) -> List[str]:
    """
    Every subject this view has recorded advice about, busiest first.

    Ordered by how much was said about each, because the picker is where a reader lands and
    landing on a subject with one line about it makes the panel look emptier than it is.
    """
    rows = _records.judgements_for_view(fingerprint=fingerprint, scope=scope, factor=factor)
    counts: Dict[str, int] = {}
    for row in rows:
        if row.subject:
            counts[row.subject] = counts.get(row.subject, 0) + 1
    return sorted(counts, key=lambda s: (-counts[s], s))


def for_view(*, fingerprint: str, scope: str, factor: str, subject: Optional[str],
             prompt_versions: Sequence[str] = (), analysts: Sequence[str] = (),
             share: float = DEFAULT_SHARE, require_confidence: bool = False,
             tasks_exempt: bool = True) -> Dict[str, object]:
    """Everything the advice tab needs for one subject — or every subject at once —
    in one call. ``subject=None`` counts across all of them, each claim labelled with
    the subject it belongs to."""
    rows = _records.judgements_for_view(fingerprint=fingerprint, scope=scope, factor=factor)
    grouped = samplings(rows)
    keep, set_aside = comparable(grouped, prompt_versions=prompt_versions, analysts=analysts)
    found = claims(keep, subject)
    adopted, exempt, hidden = split(found, share=share, require_confidence=require_confidence,
                                    tasks_exempt=tasks_exempt)
    subjects = sorted({r.subject for r in rows if r.subject})
    return {
        "subject": subject,
        "samplings": len(keep),
        "incomparable": set_aside,
        "adopted": adopted,
        "exempt": exempt,
        "hidden": hidden,
        "all": found,
        "subjects": subjects,
        "share": share,
        "require_confidence": require_confidence,
    }
