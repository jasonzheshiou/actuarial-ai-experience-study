"""
_materiality.py — whether a departure worth detecting is worth saying.

Step 4 answered "could this be nothing?". This answers the different question of whether,
assuming it is something, anyone should act on it. The two come apart constantly on this
screen: an A/E of 1.004 off 250,000 claims is unambiguous statistically and is not a
pricing decision, while a 20-point step in a 400-claim pocket is a decision even though a
per-cell test might call it shaky.

WHAT THE CORPUS SAID BEFORE ANY OF THIS WAS WRITTEN
--------------------------------------------------
The obvious implementation — "a claim must move at least X claims / deviate at least Y" —
was measured first and mostly failed, on 19 books and 38 planted controls
(`evaluation/results/claims_step4.csv`, 240 claims):

* magnitude does not separate right from wrong. For ``changepoint`` the false claims were
  the *larger* ones: planted controls sat at |ΔA/E| 0.19–0.30 while the 23 false ones had a
  median of 0.25 and a maximum of 1.13. Same for ``trend`` (hits 0.32, false median 0.61)
  and ``shape`` (hits median 1.25, false median 1.25). Volatile lines throw huge chance
  deviations, so raw size is a measure of the noise step 4 already accounted for, not of
  the claim's truth.
* an absolute money floor is a recall cutter: at 50 claims it shed 38 false claims and 8 of
  the 34 true ones; at 200 claims, 114 false and 9 true.
* a floor compared against *signed* excess demotes every downward control — measured, not
  hypothetical, it killed 12 of 34 hits on the first pass. Size is a magnitude; direction
  belongs to the claim, not to its size.
* the size that does separate is by tier, not by magnitude: MATERIAL claims were 133 claims
  at 24% precision, WATCH claims 107 claims at **1.9%**. The screen was emitting about five
  "worth a look" claims a book, and they meant nothing.

So this layer is deliberately narrow. It gates the places where size genuinely means
something — a deviation too small to act on, a pocket too small to re-rate, a "watch" whose
evidence is no better than what a clean book produces somewhere — and it declines to gate
the places where the corpus says a gate would only cost controls.

Three rules, each published beside the verdict it withholds:

``size``      a movement must clear a tolerance in its own units and be worth claims.
              Volatility is exempt: it asserts how a line moves, not that it moved, and
              step 3 already grades it against its dispersion interval.
``pocket``    a cell-level claim must be actionable as a pocket — a re-ratable share of its
              line. A cell carrying 0.4% of the line's claims is an observation, not a
              pricing action, however solid its χ².
``stream``    a WATCH claim must beat what the line's own tests reach by chance. Each line
              gets several bites at a claim; α=5% per test is not α=5% per line, and a
              tier whose entire purpose is "worth a look" cannot be defined by a floor that
              a clean line clears several times per book.

What is deliberately NOT gated here, with the reason, because a silent exception is the
same as a bug:

* MATERIAL claims are not stream-gated. Correcting the material tier across a book would
  demand p below 1 in 6,000, which no 2,000-draw null can resolve — the honest fix is to
  reduce the number of claims made per line (step 6), not to pretend to a threshold the
  machinery cannot measure.
* Claims whose p came from an analytic χ² under overdispersion (the cell detectors) are not
  stream-gated: that p is not uniform under the null, so a multiplicity correction on it
  would be arithmetic performed on the wrong distribution. They take the pocket gate.
* Interval-graded claims (volatility) are not stream-gated; their standard is the φ
  interval, which step 3 published. Shape claims are not stream-gated either: the contest's
  null has 200 draws, so its smallest expressible p is coarser than the correction.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

#: Excess claims a movement must be worth. The corpus cannot calibrate this (no planted
#: control was this small) so it is a floor against trivia rather than a pricing threshold:
#: below ten claims there is nothing for anyone to do, whatever the p says.
MIN_MOVEMENT_CLAIMS = 10.0

#: Smallest deviation, in each claim's own units, that a pricing decision would notice.
#: Borrowed from the arena method (`MIN_SHIFT_AE` 0.05, `MIN_TREND_TOTAL` 0.06), which
#: measured them on its own corpus, and re-expressed wherever this screen states the claim in
#: different units. Re-measured here and found not to bind: no planted control in these 19
#: books sits below any of them, and 5 false claims do, which is the whole of what this gate
#: removes — small by design, because the corpus measured that a wider size gate buys false
#: precision with real controls.
TOLERANCES: Dict[str, float] = {
    "level": 0.02,           # A/E, whole window
    "period_shift": 0.05,    # ratio between the halves
    "changepoint": 0.05,     # ratio across the break
    "trend": 0.06,           # total change across the window
    "shape": 0.05,           # the contest's own magnitude
    # The arena's recovery gate is 1.25, but that is a multiple of a duration curve, and
    # this detector states its verdict as an A/E deviation — importing the constant unchanged
    # would compare a ratio to a difference. In this screen's units a quarter is meaningless;
    # 0.10 is the same order as the other line-level bars, and the corpus agrees: its one
    # recovery hit moves 0.31 and its two misses 0.00 and 0.05.
    "recovery": 0.10,
}

#: Cell-level claims: a pocket must be worth re-rating. Corpus-silent (no cell-level control
#: is planted anywhere), so this is a stated convention, published everywhere it acts.
MIN_POCKET_CLAIMS = 25.0
MIN_POCKET_SHARE = 0.05

#: Detectors whose finding describes a pocket of the line rather than the line itself.
POCKET_DETECTORS = ("factor_outlier", "hypothesis")

#: Claims graded against an interval rather than a p (step 3's volatility finding).
_INTERVAL_BASIS = "volatility"

#: Target for spurious WATCH claims: one every ``1 / WATCH_LINE_BUDGET`` clean lines, spread
#: across whatever tests that line ran. Per line rather than per book because a line is the
#: unit the reader examines and the unit whose nulls were drawn together.
WATCH_LINE_BUDGET = 0.05


@dataclass(frozen=True)
class Gate:
    """One rule's verdict, with the bar and the observation, so neither can go missing."""

    name: str
    bar: str
    observed: str
    passes: bool

    def to_dict(self) -> Dict[str, Any]:
        return {"gate": self.name, "bar": self.bar, "observed": self.observed,
                "passes": self.passes}


@dataclass(frozen=True)
class Materiality:
    """Everything this layer knows about one candidate claim."""

    line: str
    detector: str
    gates: Tuple[Gate, ...] = ()
    effect: float = 0.0
    excess_claims: Optional[float] = None
    coverage: Optional[float] = None
    family_tests: int = 0
    family_alpha: Optional[float] = None
    graded_by: str = ""

    @property
    def passes(self) -> bool:
        return all(gate.passes for gate in self.gates)

    @property
    def failures(self) -> Tuple[Gate, ...]:
        return tuple(gate for gate in self.gates if not gate.passes)

    def why(self) -> str:
        """One clause naming every bar the claim failed."""
        return "; ".join(f"{gate.name} {gate.bar}, this is {gate.observed}"
                         for gate in self.failures)

    def statistics(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "materiality_effect": round(self.effect, 4),
            "materiality_passes": 1 if self.passes else 0,
        }
        if self.excess_claims is not None:
            out["materiality_excess_claims"] = round(self.excess_claims, 1)
        if self.coverage is not None:
            out["materiality_coverage_share"] = round(self.coverage, 4)
        if self.family_tests:
            out["materiality_family_tests"] = self.family_tests
        if self.family_alpha is not None:
            out["materiality_family_alpha"] = round(self.family_alpha, 6)
        if not self.passes:
            out["materiality_withheld"] = self.why()
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {
            "line": self.line,
            "detector": self.detector,
            "passes": self.passes,
            "effect": round(self.effect, 4),
            "excess_claims": self.excess_claims,
            "coverage": self.coverage,
            "family_tests": self.family_tests,
            "family_alpha": self.family_alpha,
            "graded_by": self.graded_by,
            "gates": [gate.to_dict() for gate in self.gates],
        }


def _number(value) -> Optional[float]:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(out) else out


def graded_p(finding) -> Optional[float]:
    """The p the verdict was actually graded on, in the order the cards use."""
    stats = finding.statistics or {}
    for key in ("p_null_calibrated", "calibrated_p", "p_value", "mann_kendall_p", "p_vs_parity"):
        value = _number(stats.get(key))
        if value is not None:
            return value
    return None


def graded_on_interval(finding) -> bool:
    """Step 3's volatility claim: its standard is a dispersion interval, not a p."""
    return str((finding.statistics or {}).get("claim_basis") or "") == _INTERVAL_BASIS


def is_pocket(finding) -> bool:
    return str(finding.detector) in POCKET_DETECTORS


def effect_of(finding) -> float:
    """
    The claim's size in its own units, and the name of those units.

    Kept next to the tolerances it is compared with on purpose: a tolerance and a magnitude
    taken from different places are how a gate ends up comparing a ratio to a count.
    """
    stats = finding.statistics or {}
    detector = str(finding.detector)
    if detector == "level":
        ae = _number(stats.get("ae"))
        return abs(ae - 1.0) if ae is not None else 0.0
    if detector == "period_shift":
        ratio = _number(stats.get("ratio_late_over_early"))
        return abs(ratio - 1.0) if ratio is not None else 0.0
    if detector == "changepoint":
        ratio = _number(stats.get("ratio_shift"))
        return abs(ratio - 1.0) if ratio is not None else 0.0
    if detector == "trend":
        return abs(_number(stats.get("total_change")) or 0.0)
    if detector == "shape":
        if str(stats.get("shape")) == _INTERVAL_BASIS:
            phi = _number(stats.get("dispersion_phi"))
            return abs(phi - 1.0) if phi is not None else 0.0
        return abs(_number(stats.get("magnitude")) or 0.0)
    if detector == "recovery":
        ae = _number(stats.get("weighted_ae"))
        if ae is None:
            ae = _number(stats.get("ae"))
        return abs(ae - 1.0) if ae is not None else 0.0
    if detector == "factor_outlier":
        # The claim's own units now: how far the pocket ran from its line, which is the
        # statement the card makes. Parity-vs-book deviation stays as context, not as size.
        ae_line = _number(stats.get("ae_vs_line"))
        if ae_line is not None:
            return abs(ae_line - 1.0)
        return abs(_number(stats.get("deviation_from_book")) or 0.0)
    if detector == "hypothesis":
        return abs(_number(stats.get("cohens_w")) or 0.0)
    return 0.0


def pocket_share(finding, line_expected: Optional[float],
                 line_claims: Optional[float]) -> Tuple[Optional[float], str]:
    """
    How much of the line a cell-level claim speaks for, and what that was measured against.

    The two cell detectors describe pockets differently — a factor level is a slice of
    expected claims, the cell-shape test covers whichever cells survived the thin-cell
    screen — so the basis travels with the figure. When neither can be computed the gate
    stays silent rather than failing a claim for a denominator nobody published: a gate that
    demotes on missing data is indistinguishable from a gate that demotes on small data, and
    it is far harder to notice.
    """
    stats = finding.statistics or {}
    if str(finding.detector) == "hypothesis":
        inside = _number(stats.get("total_claims_in_test"))
        if inside is not None and line_claims:
            return inside / line_claims, "claims tested / claims in the line"
        return None, ""
    cell_expected = _number(stats.get("expected_claims"))
    if cell_expected is not None and line_expected:
        return abs(cell_expected) / line_expected, "cell expected / line expected"
    return None, ""


def family_alpha(tests_on_line: int, alpha: float = WATCH_LINE_BUDGET) -> float:
    """
    The per-test α that keeps a clean line α-quiet across its own tests.

    Šidák rather than Bonferroni: the tests on one line are strongly related — a real shock
    makes the level, the break and the shape all light up — and Bonferroni pays for
    independence the screen does not have, over-correcting in exactly the cases where a
    claim is true. Correlation makes the Šidák figure conservative, which is the safe side
    for a gate whose only job is to stop the screen narrating its own noise.
    """
    if tests_on_line <= 1:
        return alpha
    return 1.0 - (1.0 - alpha) ** (1.0 / tests_on_line)


def assess(finding, *, alpha: float, family_tests: int, line_expected: Optional[float] = None,
           line_claims: Optional[float] = None) -> Materiality:
    """
    Judge one candidate claim. Called only on claims: an INFO finding is already context.

    ``family_tests`` is how many separate chances that line had to produce a claim in this
    run, and ``line_expected`` is the line's own expected claims across the window — the
    denominator that turns a pocket's excess into a share of the thing it sits inside.
    """
    stats = finding.statistics or {}
    detector = str(finding.detector)
    effect = effect_of(finding)
    size = getattr(finding, "size", None)
    excess = _number(getattr(size, "excess_claims", None)) if size is not None else None
    if excess is not None:
        excess = abs(excess)
    share, share_basis = pocket_share(finding, line_expected, line_claims)
    coverage = share

    gates: List[Gate] = []
    pocket = is_pocket(finding)
    if pocket:
        known = [gate for gate in (
            None if excess is None else
            Gate("pocket", f"≥ {MIN_POCKET_CLAIMS:.0f} claims", f"{excess:.0f} claims",
                 excess >= MIN_POCKET_CLAIMS),
            None if share is None else
            Gate("pocket share", f"≥ {MIN_POCKET_SHARE:.0%} of the line ({share_basis})",
                 f"{share:.1%}", share >= MIN_POCKET_SHARE),
        ) if gate is not None]
        # Nothing measurable, nothing to say: an unjudgeable pocket is passed through with
        # the reason recorded, so the report can show which claims were never weighed.
        gates.extend(known or [Gate("pocket", "not judgeable from this finding",
                                    "no claim count and no line denominator published",
                                    True)])
    elif not graded_on_interval(finding):
        tolerance = TOLERANCES.get(detector)
        if tolerance is not None:
            gates.append(Gate(
                name="size",
                bar=f"≥ {tolerance:.2f} in its own units and ≥ {MIN_MOVEMENT_CLAIMS:.0f} claims",
                observed=f"{effect:.3f}, {excess if excess is not None else 0:.0f} claims",
                passes=effect >= tolerance and (excess is None or excess >= MIN_MOVEMENT_CLAIMS),
            ))

    p = graded_p(finding)
    # Only null-calibrated tests take the multiplicity gate, and the remaining exclusion is
    # arithmetic, not preference: the shape contest's p is drawn from 200
    # shapeless lines, whose smallest expressible p — 1 in 201 — is coarser than the
    # correction being asked of it. Correcting across the whole book instead — every graded
    # test in it, p ≤ 0.0016 — was measured: only 10 of 34 planted controls would survive, and
    # 23 of the 24 casualties were shape claims (15 sitting exactly on the contest's 1-in-201
    # floor, 5 whose contest p is 1.0 because the claim is graded on its dispersion interval).
    # Demotions bought with a resolution artefact rather than with weak evidence.
    calibrated = str(stats.get("graded_by") or "").startswith("null-calibrated")
    # A pocket's family is not its line's test count. The screen interrogated
    # ``levels_screened`` levels to find this one — thirty-odd chances at a 1.15× by
    # construction — and that, not the handful of line-level tests, is how many chances it
    # really had. Pockets only take this gate now that their p is a permutation p from their
    # own conditioned null; while it was an analytic χ² the correction would have been
    # arithmetic on the wrong distribution, which is why step 5 left them out.
    family_tests_for = family_tests
    if pocket and str(stats.get("graded_by") or "").startswith("null-calibrated"):
        family_tests_for = int(stats.get("levels_screened") or family_tests or 0)
    family = family_alpha(family_tests_for, alpha) if family_tests_for else None
    if (str(finding.severity) == "watch" and p is not None
            and family is not None and (calibrated and (not pocket or family_tests_for))):
        gates.append(Gate(
            name="stream",
            bar=f"p ≤ {family:.4f} (one spurious watch every {1.0 / WATCH_LINE_BUDGET:.0f} "
                f"clean {'lines' if not pocket else 'levels'}, across {family_tests_for} "
                f"tests on this {'line' if not pocket else 'level'})",
            observed=f"p = {p:.4f}",
            passes=p <= family,
        ))

    return Materiality(
        line=str(finding.measure), detector=detector, gates=tuple(gates), effect=effect,
        excess_claims=excess, coverage=coverage, family_tests=family_tests_for,
        family_alpha=family, graded_by=str(stats.get("graded_by") or ""),
    )


def apply_gates(findings: List, *, alpha: float,
                line_expected: Optional[Dict[str, float]] = None,
                line_claims: Optional[Dict[str, float]] = None) -> List[Materiality]:
    """
    Withhold immaterial claims by demoting them to context, in place.

    Demote, not delete: the finding stays on the screen with its statistics and says why it
    is not being claimed. A suppressed finding that leaves no trace is how a screen quietly
    loses the ability to answer "what did you not tell me?".
    """
    line_expected = line_expected or {}
    family: Dict[str, int] = {}
    for finding in findings:
        if graded_p(finding) is not None and not is_pocket(finding):
            family[str(finding.measure)] = family.get(str(finding.measure), 0) + 1

    verdicts: List[Materiality] = []
    for finding in findings:
        if str(finding.severity) not in ("material", "watch"):
            continue
        verdict = assess(
            finding, alpha=alpha, family_tests=family.get(str(finding.measure), 1),
            line_expected=line_expected.get(str(finding.measure)),
            line_claims=(line_claims or {}).get(str(finding.measure)))
        verdicts.append(verdict)
        if verdict.passes:
            finding.statistics.update(verdict.statistics())
            continue
        finding.statistics["withheld_from"] = str(finding.severity)
        finding.statistics.update(verdict.statistics())
        finding.severity = "info"
        finding.headline = f"{finding.headline} — not claimed: {verdict.why()}."
    return verdicts


def summarise(verdicts: List[Materiality]) -> str:
    """One line for the report header: what the gates withheld, and on what grounds."""
    if not verdicts:
        return "no claims to weigh"
    withheld = [v for v in verdicts if not v.passes]
    if not withheld:
        return (f"{len(verdicts)} claims weighed against size, pocket and watch-family "
                "standards; none withheld")
    reasons: Dict[str, int] = {}
    for verdict in withheld:
        for gate in verdict.failures:
            reasons[gate.name] = reasons.get(gate.name, 0) + 1
    detail = ", ".join(f"{count} by {name}" for name, count in sorted(reasons.items()))
    return (f"{len(verdicts)} claims weighed, {len(withheld)} withheld as immaterial "
            f"({detail})")
