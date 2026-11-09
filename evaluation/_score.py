"""
_score.py — matching claims to planted controls, and the numbers that come out.

Three rules carry the whole rubric, and all three are arguments the arena protocol makes
for the same reason:

**Strict, loose, or false.** A claim is *strict* when line, shape and window all agree (a
stated direction must agree too). It is *loose* when the line and window agree but the
shape does not. Loose counts towards recall and against precision at the same time, because
a reviewer told "IP stepped up in 2017-2024" about a 2020-2022 shock has been pointed at
the right line with the wrong story — which is worse than silence, not better.

**One control, one credit.** The first claim to match a control strictly gets the credit;
later ones are duplicates. The screen currently finds one planted control four times over
with four different detectors, and reporting that as four findings would reward exactly
the noise this exercise is trying to measure.

**Off-vocabulary claims cannot match.** A cell-level or goodness-of-fit claim cannot be
evidence for a planted year-level shape, so it never scores as a hit. It is still a claim
the screen made, and it still costs precision.

Nothing here changes what the screen prints; if these rules are wrong, the fix is here and
it is visible.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from evaluation._claims import (
    OFF_VOCABULARY,
    Claim,
    claims_from_findings,
    sort_for_matching,
)
from evaluation._truth import SHAPE_RECOVERY, BundleTruth, TruthUnit

#: How many years of slack a claimed window gets before it is called too wide.
WINDOW_SLACK = 1


@dataclass
class Match:
    claim: Claim
    unit: TruthUnit
    strict: bool
    tight: bool = False
    reason: str = ""

    def describe(self) -> str:
        verdict = "strict" if self.strict else "loose"
        if self.tight:
            verdict += ", right dates"
        return f"{self.claim.describe()} → {self.unit.describe()} [{verdict}]"


@dataclass
class BundleScore:
    """One bundle, scored."""

    bundle: str
    scenario: str = ""
    fingerprint: str = ""
    truth: Optional[BundleTruth] = None
    claims: Tuple[Claim, ...] = ()
    non_claims: Tuple[Claim, ...] = ()
    matches: Tuple[Match, ...] = ()
    misses: Tuple[Tuple[TruthUnit, str], ...] = ()
    unmatched: Tuple[Tuple[Claim, str], ...] = ()

    # ---- counts -------------------------------------------------------------
    @property
    def clean_line_count(self) -> int:
        return len(self.truth.clean_lines) if self.truth else 0

    @property
    def by_shape(self) -> Dict[str, Dict[str, int]]:
        """
        Per planted shape: how many, how many named correctly, how many named wrongly.

        Aggregate recall hides which capability is missing. Volatility found as shock and
        drift found as shock are both misses, and they need different fixes.
        """
        out: Dict[str, Dict[str, int]] = {}
        if not self.truth:
            return out
        for unit in self.truth.units:
            row = out.setdefault(unit.shape, {"planted": 0, "strict": 0, "loose": 0})
            row["planted"] += 1
            hits = [match for match in self.matches if match.unit is unit]
            if any(match.strict for match in hits):
                row["strict"] += 1
            elif hits:
                row["loose"] += 1
        return out

    @property
    def units(self) -> int:
        return len(self.truth.units) if self.truth else 0

    @property
    def strict_units(self) -> int:
        return len({m.unit for m in self.matches if m.strict})

    @property
    def loose_units(self) -> int:
        return len({m.unit for m in self.matches})

    @property
    def claim_count(self) -> int:
        return len(self.claims)

    @property
    def strict_claims(self) -> int:
        seen, count = set(), 0
        for match in self.matches:
            if match.strict and id(match.unit) not in seen:
                seen.add(id(match.unit))
                count += 1
        return count

    @property
    def duplicates(self) -> int:
        return len([m for m in self.matches if m.strict]) - self.strict_claims

    @property
    def false_claims(self) -> int:
        return self.claim_count - self.strict_claims

    @property
    def shape_claims(self) -> int:
        """Claims in the planted vocabulary — the ones this rubric can fairly credit."""
        return len([c for c in self.claims if c.shape not in OFF_VOCABULARY])

    @property
    def shape_precision(self) -> float:
        in_vocab = self.shape_claims
        return self.strict_claims / in_vocab if in_vocab else 0.0

    @property
    def off_vocabulary(self) -> int:
        return len([c for c in self.claims if c.shape in OFF_VOCABULARY])

    @property
    def clean_line_claims(self) -> int:
        lines = set(self.truth.lines_with_units()) if self.truth else set()
        return len([c for c in self.claims if c.line not in lines])

    @property
    def strict_recall(self) -> float:
        return self.strict_units / self.units if self.units else 0.0

    @property
    def loose_recall(self) -> float:
        return self.loose_units / self.units if self.units else 0.0

    @property
    def precision(self) -> float:
        return self.strict_claims / self.claim_count if self.claim_count else 0.0

    @property
    def fp_per_claim(self) -> float:
        return self.false_claims / self.claim_count if self.claim_count else 0.0

    @property
    def fp_per_run(self) -> float:
        return self.false_claims

    @property
    def right_dates(self) -> int:
        """Controls credited by a claim whose window was about the size of the planted one."""
        return len({id(m.unit) for m in self.matches if m.strict and m.tight})

    @property
    def usable(self) -> bool:
        return bool(self.truth and self.truth.usable)

    def to_dict(self) -> dict:
        return {
            "bundle": self.bundle,
            "scenario": self.scenario,
            "fingerprint": self.fingerprint,
            "truth_source": self.truth.source if self.truth else "",
            "scored": self.unusable_reason() == "",
            "not_scored_reason": self.unusable_reason(),
            "truth_units": self.units,
            "strict_recall": round(self.strict_recall, 4),
            "loose_recall": round(self.loose_recall, 4),
            "claims": self.claim_count,
            "strict_claims": self.strict_claims,
            "duplicates": self.duplicates,
            "false_claims": self.false_claims,
            "off_vocabulary_claims": self.off_vocabulary,
            "clean_line_claims": self.clean_line_claims,
            "precision": round(self.precision, 4),
            "fp_per_claim": round(self.fp_per_claim, 4),
            "shape_claims": self.shape_claims,
            "shape_precision": round(self.shape_precision, 4),
            "controls_with_right_dates": self.right_dates,
            "clean_lines": self.clean_line_count,
            "by_shape": self.by_shape,
            "non_claim_findings": len(self.non_claims),
            "truth_unparsed": list(self.truth.unparsed) if self.truth else [],
            "hits": [m.describe() for m in self.matches],
            "misses": [f"{unit.describe()} — {why}" for unit, why in self.misses],
            "false": [f"{claim.describe()} — {why}" for claim, why in self.unmatched],
        }

    def unusable_reason(self) -> str:
        if self.truth is None:
            return "no bundle read"
        if not self.truth.usable:
            return f"no answer key ({self.truth.source})"
        return ""


def _overlap(first: Claim, unit: TruthUnit) -> bool:
    """
    Do the claimed years and the planted years touch?

    A control that is not dated (a recovery-rate change) overlaps everything, and so does
    an undated claim: neither can be accused of missing a window it never named.
    """
    if unit.first_year is None or first.first_year is None:
        return True
    claim_end = first.last_year if first.last_year is not None else first.first_year
    unit_end = unit.last_year if unit.last_year is not None else unit.first_year
    return first.first_year <= unit_end and claim_end >= unit.first_year


def _inside(first: Claim, unit: TruthUnit) -> bool:
    """
    Is the claimed window about the size of the planted one, not just touching it?

    This is the difference between "the break is in 2020-2022" and "something changed from
    2017 onwards" — both overlap the truth, only one of them is useful.
    """
    if unit.first_year is None or first.first_year is None:
        return True
    claim_end = first.last_year if first.last_year is not None else first.first_year
    unit_end = unit.last_year if unit.last_year is not None else unit.first_year
    return (first.first_year >= unit.first_year - WINDOW_SLACK
            and claim_end <= unit_end + WINDOW_SLACK)


def _shape_agrees(claim: Claim, unit: TruthUnit) -> bool:
    if claim.shape == unit.shape:
        return True
    # A cell claim naming the very thing the control changed — the diagnosis whose
    # recovery rate was multiplied — has found the control by the cell route, so the
    # off-vocabulary veto below must not apply to it.
    if unit.shape == SHAPE_RECOVERY and unit.detail:
        named = unit.detail.split(" ")[0]
        if named and named in claim.label:
            return True
    return False


def _direction_agrees(claim: Claim, unit: TruthUnit) -> bool:
    return not (claim.direction and unit.direction and claim.direction != unit.direction)


def _why_miss(claim: Claim, units: Sequence[TruthUnit]) -> str:
    on_line = [unit for unit in units if unit.line == claim.line]
    if not on_line:
        return "no control planted on this line"
    for unit in on_line:
        if claim.shape in OFF_VOCABULARY:
            return (f"{claim.shape} claim cannot match a planted shape "
                    f"(nearest: {unit.shape} {unit.window})")
        if not _overlap(claim, unit):
            return f"window mismatch (claimed {claim.window}, planted {unit.window})"
        if not _shape_agrees(claim, unit):
            return f"shape mismatch (claimed {claim.shape}, planted {unit.shape})"
        if not _direction_agrees(claim, unit):
            return f"direction mismatch (claimed {claim.direction}, planted {unit.direction})"
    return "shape and window agree, but the control was already credited to another claim"


def score(truth: BundleTruth, claims: Sequence[Claim],
          non_claims: Sequence[Claim] = ()) -> BundleScore:
    """Match claims against planted controls and count the result."""
    ordered = sort_for_matching(claims)
    matches: List[Match] = []

    for claim in ordered:
        candidates = [unit for unit in truth.units if unit.line == claim.line]
        strict = [unit for unit in candidates
                  if _shape_agrees(claim, unit) and _overlap(claim, unit)
                  and _direction_agrees(claim, unit)]
        if strict:
            unit = strict[0]
            match = Match(claim, unit, True, _inside(claim, unit))
        else:
            loose = [unit for unit in candidates if _overlap(claim, unit)]
            if not loose:
                continue
            match = Match(claim, loose[0], False, False,
                          _why_miss(claim, truth.units))
        matches.append(match)

    hit_units = {id(m.unit) for m in matches if m.strict}
    loose_units = {id(m.unit) for m in matches}
    misses = []
    for unit in truth.units:
        if id(unit) in hit_units:
            continue
        if id(unit) in loose_units:
            best = next(m for m in matches if m.unit is unit)
            misses.append((unit, f"only a loose claim: {best.claim.detector} said "
                                 f"{best.claim.shape} over {best.claim.window}, planted "
                                 f"{unit.shape} over {unit.window}"))
        else:
            near = [c for c in ordered if c.line == unit.line]
            misses.append((unit, "nothing claimed this line" if not near
                           else _why_miss(near[0], truth.units)))

    unmatched = []
    seen_units: set = set()
    for match in matches:
        if match.strict and id(match.unit) in seen_units:
            unmatched.append((match.claim, f"duplicate of the claim already credited to "
                                           f"{match.unit.describe()}"))
        elif not match.strict:
            unmatched.append((match.claim, match.reason))
        if match.strict:
            seen_units.add(id(match.unit))
    for claim in ordered:
        if not any(m.claim is claim for m in matches):
            unmatched.append((claim, _why_miss(claim, truth.units)))

    return BundleScore(
        bundle=truth.bundle, scenario=truth.scenario, fingerprint=truth.fingerprint,
        truth=truth, claims=tuple(ordered), non_claims=tuple(non_claims),
        matches=tuple(matches), misses=tuple(misses), unmatched=tuple(unmatched),
    )


def aggregate(scores: Sequence[BundleScore]) -> dict:
    """Micro averages over the bundles that could be scored."""
    usable = [s for s in scores if s.usable]
    units = sum(s.units for s in usable)
    claims = sum(s.claim_count for s in usable)
    return {
        "bundles": len(scores),
        "scored": len(usable),
        "truth_units": units,
        "strict_hits": sum(s.strict_units for s in usable),
        "loose_hits": sum(s.loose_units for s in usable),
        "strict_recall": round(sum(s.strict_units for s in usable) / units, 4) if units else 0.0,
        "loose_recall": round(sum(s.loose_units for s in usable) / units, 4) if units else 0.0,
        "claims": claims,
        "claims_per_bundle": round(claims / len(usable), 2) if usable else 0.0,
        "precision": round(sum(s.strict_claims for s in usable) / claims, 4) if claims else 0.0,
        "fp_per_claim": round(sum(s.false_claims for s in usable) / claims, 4) if claims else 0.0,
        "fp_per_bundle": round(sum(s.false_claims for s in usable) / len(usable), 2) if usable else 0.0,
        "shape_claims": sum(s.shape_claims for s in usable),
        "shape_precision": (
            round(sum(s.strict_claims for s in usable)
                  / sum(s.shape_claims for s in usable), 4)
            if sum(s.shape_claims for s in usable) else 0.0
        ),
        "duplicates": sum(s.duplicates for s in usable),
        "off_vocabulary_claims": sum(s.off_vocabulary for s in usable),
        "clean_line_claims": sum(s.clean_line_claims for s in usable),
        "clean_lines": sum(s.clean_line_count for s in usable),
        "clean_line_claims_per_line": (
            round(sum(s.clean_line_claims for s in usable)
                  / sum(s.clean_line_count for s in usable), 2)
            if sum(s.clean_line_count for s in usable) else 0.0
        ),
        "by_shape": _by_shape(usable),
        "right_dates": sum(s.right_dates for s in usable),
    }


def _by_shape(scores: Sequence[BundleScore]) -> Dict[str, Dict[str, int]]:
    total: Dict[str, Dict[str, int]] = {}
    for score in scores:
        for shape, row in score.by_shape.items():
            merged = total.setdefault(shape, {"planted": 0, "strict": 0, "loose": 0})
            for key, value in row.items():
                merged[key] += value
    return dict(sorted(total.items()))
