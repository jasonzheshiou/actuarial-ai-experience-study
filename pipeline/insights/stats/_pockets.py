"""
_pockets.py — a pocket is only news if it moved differently from its own line.

The factor screen used to ask whether a level met its own pricing: deviance of actual against
expected, p against a χ², floors widened by the line's dispersion. That question is the right one
to *display* and the wrong one to *claim* on, because a level's expectation is a per-year thing and
its claims arrive in the years it happens to be written in. Plant a shock on a line — ×1.5 over
2020–2022, the corpus's most common control — and every level whose exposure leans toward those
years comes in above parity, sharply and consistently, without anything being wrong about it. The
parity test then reports a pricing anomaly in a smoking-status split that is really the line's own
shock seen through the level's year mix.

Conditioning fixes that in one move: ask what the level would have run at **had it moved exactly
with its own line in each year**, and test against that.

    Ê_level = Σ_years  E_level,y × A/E_line,y

The line's realised year-by-year experience is no longer evidence against the level, in exactly the
way conditioning the cell test on year totals stopped whole-year movement from being evidence
against a cell (step 6). What survives is the pocket's own story: a level that ran away from the
line it sits inside.

The corpus measured what that is worth. Of 66 pocket claims, the parity basis kept 50 and the
line-conditioned basis keeps 33 — and the ones it drops are the loudest lies in the old stream:

    CI · Occupation Class = SA        1.400× parity → 1.060× vs its line   MATERIAL → watch
    IP · Smoker Status = Smoker       1.224× parity → 1.046× vs its line   MATERIAL → watch
    IP · Occupation Class = Blue Collar 0.902× parity → 0.959× vs its line MATERIAL → watch
    IP Termination · Diagnosis = Other   0.654× parity → 0.690× vs its line   MATERIAL → MATERIAL

The last row is the point of doing this rather than simply raising the bar: a planted diagnosis
offset still clears everything after conditioning, because it *is* a pocket moving differently
from its line. The test loses the artefacts and keeps the anomaly, which is not a property a
threshold move can produce — a threshold that kills 17 artefacts and spares the real one does not
exist, because several artefacts were larger than the real finding.

The conditioned statistic is graded against a simulated null like every other verdict on this
screen: this line's own year-to-year noise, at this pocket's own size, run through the same
statistic. That matters more here than elsewhere, because a pocket inherits the line's noise rather
than generating its own — a level with 500 claims has no year scatter of its own to measure, and
the only honest statement of what its noise reaches is the line's noise passed through at that size.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np

from pipeline.insights.stats._calibration import NUL_LIKE_LEVEL, NullCalibration, calibrate
from pipeline.insights.stats._stats import poisson_deviance

#: The registered name of this test, for anything that asks what a verdict was measured against.
POCKET_TEST = "factor_vs_line"
POCKET_STATISTIC = "deviance of the pocket against its own line's year-by-year experience"


@dataclass(frozen=True)
class ConditionedPocket:
    """One level's expectation, re-priced by what its line actually did each year."""

    line: str
    dimension: str
    level: str
    years: tuple
    expected_year: np.ndarray       # conditioned expectation, years both frames describe
    claims_year: np.ndarray
    expected_total: float           # Σ expected_year: the denominator of the claim
    parity_total: float             # the level's own expectation over the same years
    expected_all: float             # the level's expectation across every year it has rows for

    @property
    def claims(self) -> float:
        return float(self.claims_year.sum())

    @property
    def coverage(self) -> float:
        """Share of the level's expectation that fell inside the line's describable years."""
        if self.expected_all <= 0:
            return 0.0
        return float(self.parity_total / self.expected_all)

    def ae_vs_line(self) -> Optional[float]:
        if self.expected_total <= 0:
            return None
        return self.claims / self.expected_total

    def ae_vs_parity(self) -> Optional[float]:
        if self.parity_total <= 0:
            return None
        return self.claims / self.parity_total

    def describe(self) -> str:
        return (f"{self.expected_total:,.0f} expected once {self.line}'s own A/E in each of "
                f"{len(self.years)} years is applied to this level's exposure in them")


def line_year_ae(ctx, measure: str) -> Dict[int, float]:
    """What the line actually ran at in each year — the thing a pocket is now compared with."""
    years, claims, expected = ctx.line_path(measure)
    out: Dict[int, float] = {}
    for year, claim, want in zip(years, np.asarray(claims, float), np.asarray(expected, float)):
        if want > 0 and np.isfinite(claim):
            out[int(year)] = float(claim) / float(want)
    return out


def condition(ctx, measure: str, dimension: str, level: str) -> Optional[ConditionedPocket]:
    """
    Re-price one level against its line, year by year.

    The level's own year rows come from ``by_factor_year``; the line's year A/E from ``line_path``.
    Years the two do not share are dropped from **both** sides of the test — claims and expectation
    alike — because pro-rating the missing years would invent exposure and then grade a claim about
    it. The level's expectation over the years that survive is what the conditioned denominator is
    built from, so the two denominators the card publishes describe the same claims, and
    ``coverage`` says how much of the level that left out.

    A level whose exposure leans hard into years the line cannot describe is not being judged on a
    technicality when it is refused: it is being refused because the comparison would be between a
    minority of the level and an assumption about the rest.
    """
    frame = ctx.by_factor_year()
    if frame.empty or not {"Benefit", "Dimension", "Level", "Year"} <= set(frame.columns):
        return None
    ae_line = line_year_ae(ctx, measure)
    if not ae_line:
        return None
    scoped = frame[(frame["Benefit"].astype(str) == measure)
                   & (frame["Dimension"].astype(str) == dimension)
                   & (frame["Level"].astype(str) == level)]
    if scoped.empty:
        return None

    years, expected_year, claims_year, parity_year, expected_all = [], [], [], [], 0.0
    for _, row in scoped.iterrows():
        try:
            year = int(row.get("Year"))
            want = float(row.get("ExpectedClaims"))
            got = float(row.get("ClaimCount"))
        except (TypeError, ValueError):
            continue
        if not np.isfinite(want) or want <= 0:
            continue
        expected_all += want
        if year not in ae_line:
            continue
        years.append(year)
        parity_year.append(want)
        expected_year.append(want * ae_line[year])
        claims_year.append(got if np.isfinite(got) else 0.0)
    if not years:
        return None

    order = np.argsort(np.asarray(years))
    expected_arr = np.asarray(expected_year, dtype=float)[order]
    return ConditionedPocket(
        line=measure, dimension=dimension, level=level,
        years=tuple(int(y) for y in np.asarray(years)[order]),
        expected_year=expected_arr,
        claims_year=np.asarray(claims_year, dtype=float)[order],
        expected_total=float(expected_arr.sum()),
        parity_total=float(np.asarray(parity_year, dtype=float)[order].sum()),
        expected_all=float(expected_all),
    )


def grade(ctx, measure: str, dimension: str, level: str, phi: float, alpha: float,
          draws: int = 2000,
          pocket: Optional[ConditionedPocket] = None) -> Optional[NullCalibration]:
    """
    What this pocket's own line's noise reaches, measured at this pocket's size.

    A level cannot describe its own year scatter — 500 claims across ten years says nothing about
    dispersion — so it inherits the line's, which is the same inheritance the analytic χ² already
    assumed. The difference is that this version draws it: the line's measured year noise, applied
    to the conditioned expectation, run through the same deviance, so a floor of 8.1 means "this
    pocket's size and this line's noise produce 8.1 one time in a hundred" and nothing more.
    """
    pocket = condition(ctx, measure, dimension, level) if pocket is None else pocket
    if pocket is None or pocket.expected_total <= 0 or len(pocket.years) < 3:
        return None
    if pocket.coverage < 0.5:
        # Most of the level's exposure sits outside the years the line can describe. Grading that
        # would attach a floor measured on a minority of the data to a claim about all of it.
        return None
    return calibrate(
        f"{measure} · {dimension}={level}", POCKET_TEST, POCKET_STATISTIC,
        years=pocket.years, observed=pocket.claims_year, expected=pocket.expected_year,
        phi=phi,
        statistic_of=lambda counts: poisson_deviance(float(np.sum(counts)),
                                                     pocket.expected_total) / max(1.0, float(phi)),
        level=NUL_LIKE_LEVEL, alpha=alpha, draws=draws,
        note=(f"{len(pocket.years)} years, {pocket.coverage:.0%} of the level's expectation inside "
              f"the line's window; expectation re-priced by the line's own yearly A/E"),
    )
