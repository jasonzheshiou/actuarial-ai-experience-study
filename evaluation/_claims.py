"""
_claims.py — turns what the screen printed into what it *asserted*.

The screen is a diagnostic surface: it states nulls, caveats and descriptions as well as
findings. Scoring it means deciding, in one place and out loud, which of those count as
claims about the experience — because that decision, not the detectors, sets the precision
number. Each rule below is one line of that argument:

===========================  =============================================  ============
detector                     becomes                                        why
===========================  =============================================  ============
``level``                    ``shock`` over the whole study window          a whole-window level move is the coarsest possible shape claim; on this generator a whole-window claim overlaps every window truth, so it is scored as a hit with a bad window, and the window penalty is reported separately
``period_shift``             ``shock`` over the half that moved             a half-window is a step claim about that half, not about the line as a whole
``changepoint``              ``shock`` over the side that moved             same reason; the break year is the detector's own statement of where the window starts
``trend``                    ``drift`` over the years it fitted             Theil–Sen is a sustained-move claim, which is what drift means
``shape``                    the shape the contest picked, over its own window   the only detector that states a shape as its answer rather than as a by-product; ``flat`` is excluded because a uniform offset is what the contest measures *against*, and the level card already claims it
``recovery``                 ``recovery`` (not year-local)                  the recovery control is a rate change, not a dated event
``recovery`` trend finding   ``drift`` on that line                         same line, different question, and the generator can plant either
``factor_outlier``           ``cell`` — off-vocabulary                      a level being off from its book is not one of the four planted shapes; it is how mix and cell-level effects arrive, and scoring it as a shape hit would flatter the screen
``hypothesis``               ``cell-shape`` — off-vocabulary                a rejected goodness-of-fit says the cell basis is wrong, which no control in this generator does
``lapse``, ``coverage``,
``evidence``,
``concentration``            not a claim                                    lapse movement is outside this generator's vocabulary, coverage and credibility are statements about the evidence, and concentration describes the spread of an excess rather than asserting one
===========================  =============================================  ============

Only findings graded ``material`` or ``watch`` count as claims: an ``info`` finding is
the screen stating a null, and counting a null as a false claim would score honesty as a
mistake. Pass ``include_info`` to see what that gate is doing.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from evaluation._truth import SHAPE_DRIFT, SHAPE_RECOVERY, SHAPE_SHOCK, SHAPE_VOLATILITY

SHAPE_CELL = "cell"
SHAPE_CELL_SHAPE = "cell-shape"
OFF_VOCABULARY = (SHAPE_CELL, SHAPE_CELL_SHAPE)

#: Severities that assert something is wrong. ``info`` is the screen reporting a null.
PROBLEM_SEVERITIES = ("material", "watch")

_SEVERITY_RANK = {"material": 0, "watch": 1, "info": 2}
_RANGE = re.compile(r"(20\d{2})\s*[-–]\s*(20\d{2})")


@dataclass(frozen=True)
class Claim:
    """One assertion the screen made, in the scoring vocabulary."""

    line: str
    shape: str
    first_year: Optional[int] = None
    last_year: Optional[int] = None
    direction: str = ""
    severity: str = "info"
    kind: str = "test"
    detector: str = ""
    finding_id: str = ""
    label: str = ""
    #: The claim's size in whatever unit that detector states size in — |A/E−1| for a level,
    #: |ratio−1| for a shift, total drift for a trend, Cohen's w for a shape-of-table test.
    #: Purely for measurement: picking a materiality gate off a fixed constant is exactly the
    #: kind of assumption the last two steps removed, so the gate gets chosen from the
    #: distribution of what claims actually look like when they are right and when they are not.
    effect: float = 0.0
    excess_claims: Optional[float] = None
    #: The p the verdict was actually graded on, same fallback order the cards use, so a
    #: threshold study can ask "what would this gate have cost?" instead of guessing.
    p_value: Optional[float] = None

    @property
    def rank(self) -> int:
        return _SEVERITY_RANK.get(self.severity, 3)

    @property
    def window(self) -> str:
        if self.first_year is None:
            return "not year-local"
        if self.first_year == self.last_year:
            return str(self.first_year)
        return f"{self.first_year}–{self.last_year}"

    def describe(self) -> str:
        return f"{self.line} · {self.shape} · {self.window} · {self.severity} ({self.detector})"


def _sign(value: float, neutral: float = 1.0) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if number != number or number == neutral:
        return ""
    return "up" if number > neutral else "down"


def _range_of(value) -> Tuple[Optional[int], Optional[int]]:
    """``"2015-2019"`` or ``("2015","2019")`` or two ints, whichever a detector emitted."""
    if isinstance(value, (tuple, list)) and len(value) == 2:
        try:
            return int(str(value[0])[:4]), int(str(value[1])[:4])
        except (TypeError, ValueError):
            return None, None
    found = _RANGE.search(str(value or ""))
    if found:
        return int(found.group(1)), int(found.group(2))
    text = str(value or "")
    return (int(text[:4]), None) if text[:4].isdigit() else (None, None)


def _further_from_parity(a: float, b: float) -> int:
    """Which of two A/E values is the louder claim: 0 for the first, 1 for the second."""
    def deviation(value) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        return 0.0 if number <= 0 or number != number else abs(math.log(number))

    return 1 if deviation(b) > deviation(a) else 0


def claims_from_findings(findings: Sequence, span: Tuple[int, int],
                         include_info: bool = False) -> Tuple[List[Claim], List[Claim]]:
    """
    Split a report's findings into (claims, non-claims).

    Both lists are returned on purpose: the second one is what the screen printed that is
    not an assertion, and a scorer that drops it silently can hide a detector that has
    started doing nothing but describing.
    """
    claims: List[Claim] = []
    others: List[Claim] = []
    low, high = span
    for finding in findings:
        stats = finding.statistics or {}
        claim = _claim_for(finding, stats, span)
        if claim is None:
            continue
        if claim.severity in PROBLEM_SEVERITIES or include_info:
            claims.append(claim)
        else:
            others.append(claim)
    return claims, others


def _effect_of(finding, stats: dict) -> float:
    """How big the claim is, in the units that claim uses. See ``Claim.effect``."""
    detector = str(finding.detector)
    def num(key: str, neutral: float = 0.0) -> float:
        try:
            return float(stats.get(key))
        except (TypeError, ValueError):
            return neutral
    if detector == "level":
        return abs(num("ae", 1.0) - 1.0)
    if detector == "period_shift":
        return abs(num("ratio_late_over_early", 1.0) - 1.0)
    if detector == "changepoint":
        return abs(num("ratio_shift", 1.0) - 1.0)
    if detector == "trend":
        return abs(num("total_change"))
    if detector == "shape":
        if str(stats.get("shape")) == SHAPE_VOLATILITY:
            return abs(num("dispersion_phi", 1.0) - 1.0)
        return abs(num("magnitude"))
    if detector == "recovery":
        # The recovery card states its verdict as a duration A/E, weighted across the
        # diagnosis cells it screened; that is the size of what it is asserting.
        return abs(num("weighted_ae", num("ae", 1.0)) - 1.0)
    if detector == "factor_outlier":
        versus = stats.get("ratio_vs_rest_of_book")
        if versus is not None:
            return abs(num("ratio_vs_rest_of_book", 1.0) - 1.0)
        return abs(num("deviation_from_book"))
    if detector == "hypothesis":
        return num("cohens_w")
    return 0.0


def _excess_of(finding) -> Optional[float]:
    size = getattr(finding, "size", None)
    value = getattr(size, "excess_claims", None) if size is not None else None
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


_P_FIELDS = ("p_null_calibrated", "calibrated_p", "p_value", "mann_kendall_p", "p_vs_parity")


def _p_of(stats: dict) -> Optional[float]:
    for key in _P_FIELDS:
        try:
            value = stats.get(key)
            if value is not None:
                return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _base(finding, shape: str, first: Optional[int] = None, last: Optional[int] = None,
          direction: str = "", label: str = "") -> Claim:
    return Claim(
        line=str(finding.measure),
        shape=shape,
        first_year=first,
        last_year=last,
        direction=direction,
        severity=str(finding.severity),
        kind=str(finding.kind),
        detector=str(finding.detector),
        finding_id=str(finding.id),
        label=label or str(finding.subject),
        effect=_effect_of(finding, finding.statistics or {}),
        excess_claims=_excess_of(finding),
        p_value=_p_of(finding.statistics or {}),
    )


def _claim_for(finding, stats: dict, span: Tuple[int, int]) -> Optional[Claim]:
    detector = str(finding.detector)
    if detector == "level":
        ae = stats.get("ae", 1.0)
        return _base(finding, SHAPE_SHOCK, span[0], span[1], _sign(ae),
                     f"whole-window A/E {ae}")
    if detector == "period_shift":
        early = (stats.get("early_ae"), stats.get("late_ae"))
        if _further_from_parity(*early) == 0:
            first, last = _range_of(stats.get("early_years"))
        else:
            first, last = _range_of(stats.get("late_years"))
        if first is None:
            first, last = span
        ratio = stats.get("ratio_late_over_early", 1.0)
        return _base(finding, SHAPE_SHOCK, first, last, _sign(ratio),
                     f"halves {early[0]} → {early[1]}")
    if detector == "changepoint":
        if stats.get("break_year") is None:
            return None
        before = (stats.get("ae_before"), stats.get("ae_after"))
        if _further_from_parity(*before) == 0:
            first, last = span[0], stats.get("last_year_before") or span[0]
        else:
            first, last = stats.get("break_year"), span[1]
        ratio = stats.get("ratio_shift", 1.0)
        return _base(finding, SHAPE_SHOCK, first, last, _sign(ratio),
                     f"break {stats.get('break_year')}: {before[0]} → {before[1]}")
    if detector == "shape":
        shape = str(stats.get("shape") or "")
        first, last = stats.get("window_first_year"), stats.get("window_last_year")
        direction = str(stats.get("direction") or "")
        if shape == SHAPE_VOLATILITY:
            return _base(finding, SHAPE_VOLATILITY, first, last, "",
                         f"σ/yr {stats.get('sigma_year')}, φ {stats.get('dispersion_phi')}")
        if shape == "drift":
            return _base(finding, SHAPE_DRIFT, first, last, direction,
                         stats.get("shape_label"))
        if shape in ("step", "shock"):
            return _base(finding, SHAPE_SHOCK, first, last, direction,
                         stats.get("shape_label"))
        # A flat winner is the contest stating its baseline, not claiming a shape.
        return None
    if detector == "trend":
        first = stats.get("first_year") or span[0]
        last = stats.get("last_year") or span[1]
        return _base(finding, SHAPE_DRIFT, first, last,
                     _sign(stats.get("total_change", 0.0), neutral=0.0),
                     f"slope {stats.get('slope_per_year')}")
    if detector == "recovery":
        if "trend" in str(finding.id):
            return _base(finding, SHAPE_DRIFT, span[0], span[1],
                         _sign(stats.get("total_change", 0.0), neutral=0.0),
                         f"recovery trend {stats.get('slope_per_year')}")
        if "nobasis" in str(finding.id) or "duration" in str(finding.id):
            return None
        return _base(finding, SHAPE_RECOVERY, None, None,
                     _sign(stats.get("ae", 1.0)), f"recovery A/E {stats.get('ae')}")
    if detector == "factor_outlier":
        diagnosis = str(stats.get("level") or "")
        return _base(finding, SHAPE_CELL, span[0], span[1],
                     _sign(stats.get("ae", 1.0)),
                     f"{stats.get('dimension')}={diagnosis}")
    if detector == "hypothesis":
        return _base(finding, SHAPE_CELL_SHAPE, span[0], span[1], "",
                     f"χ²/d.f. {stats.get('chi2_per_dof')}")
    return None


def sort_for_matching(claims: Sequence[Claim]) -> List[Claim]:
    """
    Severity first, then in-vocabulary shapes, then the tightest window.

    Matching greedily in this order means a line's MATERIAL shape claim gets first call on
    the planted control it describes, instead of a cheap whole-window level claim from a
    different detector claiming it and leaving the real one to look like a false alarm.
    """
    def width(claim: Claim) -> int:
        if claim.first_year is None:
            return 0
        return int(claim.last_year or claim.first_year) - int(claim.first_year)

    return sorted(
        claims,
        key=lambda claim: (claim.rank, claim.shape in OFF_VOCABULARY, width(claim),
                           claim.detector, claim.finding_id),
    )
