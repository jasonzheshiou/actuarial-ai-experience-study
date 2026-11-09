"""
_shapes.py — one contest per line: what shape does this deviation actually have?

The screen answers nine separate questions about a line — is its level off, did it break,
has it drifted, has the second half moved, is a cell out of line — and each question has
its own test and its own threshold. That is a good diagnostic and a bad ontology. A line does
not have nine deviations; it has one, with a shape, and the shape is the actionable part.
"IP has been running high" is a statement. "IP ran ×1.5 from 2020 to 2022 and came back" is
an investigation: a treaty, a claims initiative, a re-underwrite, a date to start looking.

So this module runs one contest per line and reports the winner with its window, its
direction and how much it beat the runners-up. Five shapes:

``flat``
    nothing but a level — the line sits off its assumption and stays there.
``drift``
    a sustained move across the window, which is what a deterioration looks like.
``step``
    a permanent shift at one year: before is not after.
``shock``
    a block of years at a different level that then reverts — a spike, a catastrophe year,
    a two-year treaty year. This is the shape the corpus plants most and the one a step test
    systematically gets wrong: a step fitted to a block calls the whole rest of the series
    the changed side.
``volatility``
    no level change at all, just years that move far more than their claim counts justify.
    Until now the screen could *measure* this — it is φ — but had no way to *say* it, so
    extra volatility arrived as three misleading shape claims instead of one honest one.

Every shape is fitted twice: once with the line's variance pinned to counting error, once
with a free year-to-year variance added. That is what makes volatility a candidate rather
than an excuse — "a step at 2020" and "no step, just a noisy line" are compared on the same
scale, which is the comparison the rest of the screen has never been able to make.

The scale is a penalised likelihood on log A/E, weighted by the variance it assumes:

    −2·log L  +  k·log n        (quasi-BIC)

with the extra variance itself costing a parameter, so a shape cannot buy its way to
significance by inflating the noise it is judged against, and a volatile line cannot be
explained by a shape unless the shape is worth more than the noise it saves. Searched
locations are charged a parameter each, and the winner's evidence is calibrated by
simulation: the null of "this line has no shape" is run through the same contest many times,
and the observed margin is compared against what the *search* achieved on data with nothing
in it. That is the only honest bar for a shape that was looked for.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

#: Years needed before a contest is worth running: four parameters is already a story.
MIN_YEARS = 6
#: Shortest block a shock can be, and the minimum quiet tail either side of it.
MIN_BLOCK = 2
MIN_TAIL = 1
#: Never charge the location of a searched break as free.
LOCATION_COST = 1.0
#: Draws used to calibrate what the search achieves on data with no shape in it.
NULL_DRAWS = 200
NULL_SEED = 20261020
#: A volatile fit whose extra variance is under this is really a flat-variance fit.
_MIN_SIGMA_SQ = 1e-6


@dataclass(frozen=True)
class ShapeFit:
    """One candidate explanation, scored."""

    shape: str
    volatile: bool
    label: str = ""
    first_year: Optional[int] = None
    last_year: Optional[int] = None
    direction: str = ""
    magnitude: float = 0.0
    magnitude_label: str = ""
    n_params: float = 0.0
    loglik: float = 0.0
    qbic: float = 0.0
    #: qbic of the plain flat fit at counting error, minus this fit's: what it bought.
    #: What the shape bought over the best shapeless explanation of the same line.
    margin: float = 0.0
    #: Probability that a shapeless line, searched the same way, would beat this margin.
    calibrated_p: float = 1.0
    sigma_year: float = 0.0
    excess_claims: float = 0.0
    #: The line's level over its own window, and the level the size figures are measured
    #: against. Both in ratio units, both from the same fit: a headline that says "×1.5 its
    #: own baseline" needs the baseline it means, and it cannot be inferred later.
    level: float = 1.0
    baseline_level: float = 1.0
    #: The fitted path as year ranges, so the shape can be drawn as it was fitted.
    segments: Tuple[Dict[str, float], ...] = ()

    @property
    def is_shape(self) -> bool:
        return self.shape != "flat"

    @property
    def describes_volatility(self) -> bool:
        return self.volatile and not self.is_shape

@dataclass(frozen=True)
class ShapeContest:
    """Everything the contest knows about one line."""

    line: str
    years: int
    fits: Tuple[ShapeFit, ...]
    best: ShapeFit
    #: qBIC of the best explanation with no shape in it — the thing a shape must beat.
    baseline_qbic: float
    noise_floor: float
    #: The largest margin a shapeless line achieved in the same search.
    null_margin: float = 0.0
    interpretable: bool = True
    note: str = ""

    @property
    def winner_is_shape(self) -> bool:
        return self.best.is_shape or self.best.describes_volatility

    def ranked(self) -> Tuple[ShapeFit, ...]:
        return tuple(sorted(self.fits, key=lambda f: f.qbic))

    def runner_up(self) -> Optional[ShapeFit]:
        ordered = [f for f in self.ranked() if f is not self.best]
        return ordered[0] if ordered else None

    @property
    def shapeless_label(self) -> str:
        """Which no-shape explanation a shape had to beat, in its own words."""
        plain = [f for f in self.fits if f.shape == "flat"]
        winner = min(plain, key=lambda f: f.qbic) if plain else None
        return winner.label if winner else "flat at counting error"

    def describe(self) -> str:
        best = self.best
        if not self.interpretable:
            return f"{self.line}: too few years to compare shapes ({self.note})"
        if best.shape == "flat" and not best.volatile:
            return f"{self.line}: nothing beyond counting error and its own level"
        return f"{self.line}: {best.label}"


def _logratio(observed: np.ndarray, expected: np.ndarray) -> np.ndarray:
    return np.log((observed + 0.5) / expected)


def _counting_variance(observed: np.ndarray) -> np.ndarray:
    """Delta-method variance of log A/E under Poisson counts: 1/A."""
    return 1.0 / np.maximum(observed, 0.5)


def _wls_levels(t: np.ndarray, r: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Weighted least squares for a straight line through the log ratios."""
    wsum = float(weights.sum())
    if wsum <= 0:
        return np.full(len(r), float(np.average(r, weights=weights)) if wsum else float(np.mean(r)))
    mean_t = float(np.average(t, weights=weights))
    mean_r = float(np.average(r, weights=weights))
    denominator = float(np.average((t - mean_t) ** 2, weights=weights))
    if denominator <= 0:
        return np.full(len(r), mean_r)
    slope = float(np.average((t - mean_t) * (r - mean_r), weights=weights) / denominator)
    return mean_r + slope * (t - mean_t)


def _segment_levels(mask: np.ndarray, r: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """One weighted mean per segment of a boolean membership vector."""
    out = np.zeros(len(r))
    for value in (True, False):
        take = mask == value
        if not np.any(take):
            continue
        out[take] = float(np.average(r[take], weights=weights[take]))
    return out


def _sigma_sq(residuals: np.ndarray, counting_var: np.ndarray) -> float:
    """
    Year-to-year variance on top of counting error, by moments.

    Method of moments rather than profile likelihood: the difference is nil at ten years and
    this version is legible — total scatter, minus the scatter the counts already explain.
    """
    return max(0.0, float(np.mean(residuals ** 2)) - float(np.mean(counting_var)))


def _loglik(r: np.ndarray, fit: np.ndarray, variance: np.ndarray) -> float:
    contributions = (r - fit) ** 2 / variance + np.log(2.0 * np.pi * variance)
    return float(-0.5 * np.sum(contributions))


def _fit_one(shape: str, t: np.ndarray, r: np.ndarray, observed: np.ndarray,
             *, volatile: bool, location: Optional[tuple] = None,
             ) -> Tuple[np.ndarray, float, float, float]:
    """
    Fit one shape with variance pinned or free; return (fit, sigma², loglik, params).

    Two passes when the variance is free: fit at counting error, read the excess variance the
    residuals show, refit under that variance. Two passes is enough at ten years and it keeps
    the estimate reproducible instead of dependent on a convergence tolerance.
    """
    counting = _counting_variance(observed)
    sigma_sq = 0.0
    fit = _flat_fit(t, r, 1.0 / counting, shape, location)
    if volatile:
        for _ in range(2):
            fit = _flat_fit(t, r, 1.0 / (counting + sigma_sq), shape, location)
            sigma_sq = _sigma_sq(r - fit, counting)

    variance = counting + sigma_sq
    params = {"flat": 1.0, "drift": 2.0, "step": 2.0, "shock": 2.0}[shape]
    if shape in ("step", "shock"):
        params += LOCATION_COST * len(location or ())
    if volatile:
        params += 1.0
    return fit, sigma_sq, _loglik(r, fit, variance), params


def _flat_fit(t: np.ndarray, r: np.ndarray, weights: np.ndarray, shape: str,
              location: Optional[tuple]) -> np.ndarray:
    if shape == "flat":
        return np.full(len(r), float(np.average(r, weights=weights)))
    if shape == "drift":
        return _wls_levels(t, r, weights)
    if shape == "step":
        cut = int(location[0])
        return _segment_levels(np.arange(len(r)) >= cut, r, weights)
    if shape == "shock":
        start, end = int(location[0]), int(location[1])
        inside = (np.arange(len(r)) >= start) & (np.arange(len(r)) <= end)
        return _segment_levels(inside, r, weights)
    raise ValueError(f"unknown shape {shape!r}")


def _best_location(shape: str, t: np.ndarray, r: np.ndarray,
                   weights: np.ndarray) -> Optional[tuple]:
    """Location maximising weighted fit for a step or a block, searched exhaustively."""
    n = len(r)
    # The null to beat is the same data fitted with no location at all; charging the search
    # for its location is what stops a break looking as if it were specified in advance.
    best, best_fit = None, float(np.sum((r - np.average(r, weights=weights)) ** 2 * weights))
    if shape == "step":
        for cut in range(MIN_TAIL, n - MIN_TAIL + 1):
            fit = _segment_levels(np.arange(n) >= cut, r, weights)
            score = float(np.sum((r - fit) ** 2 * weights))
            if score < best_fit - 1e-12:
                best_fit, best = score, (cut,)
    else:
        for start in range(0, n - MIN_BLOCK - MIN_TAIL + 1):
            for end in range(start + MIN_BLOCK - 1, n - MIN_TAIL):
                inside = (np.arange(n) >= start) & (np.arange(n) <= end)
                fit = _segment_levels(inside, r, weights)
                score = float(np.sum((r - fit) ** 2 * weights))
                if score < best_fit - 1e-12:
                    best_fit, best = score, (start, end)
    return best


def contest(line: str, years: Sequence[float], observed: Sequence[float],
            expected: Sequence[float], calibrate: bool = True,
            dispersion_phi: float = 1.0) -> ShapeContest:
    """
    Run the contest for one line's year path.

    Returns every scored candidate, so a card can show not just the winner but what it beat
    and by how much — the difference between "a step at 2020" and "a step at 2020, which beat
    'noisy line' by 2 points of BIC" is the difference between a verdict and a guess.
    """
    t_all = np.asarray(years, dtype=float)
    obs = np.asarray(observed, dtype=float)
    exp = np.asarray(expected, dtype=float)
    keep = (np.isfinite(t_all) & np.isfinite(obs) & np.isfinite(exp) & (exp > 0) & (obs > 0))
    t_all, obs, exp = t_all[keep], obs[keep], exp[keep]
    n = int(len(t_all))
    if n < MIN_YEARS:
        flat = ShapeFit(shape="flat", volatile=False, label="not enough years",
                        n_params=0.0)
        return ShapeContest(line=line, years=n, fits=(), best=flat, baseline_qbic=0.0,
                            noise_floor=0.0, interpretable=False,
                            note=f"{n} usable years, {MIN_YEARS} needed")

    r = _logratio(obs, exp)
    t = np.arange(n, dtype=float)      # even spacing; the year labels are for reporting only
    weights = 1.0 / _counting_variance(obs)

    fits: List[ShapeFit] = [_evaluate("flat", False, None, t, r, obs, exp, t_all)]
    for shape in ("drift", "step", "shock"):
        # One location per shape, chosen at counting error and then carried into both the
        # pinned-variance and free-variance versions of the fit: the position is a property
        # of where the line moved, not of which noise model is being tried.
        location = None if shape == "drift" else _best_location(shape, t, r, weights)
        for volatile in (False, True):
            fits.append(_evaluate(shape, volatile, location, t, r, obs, exp, t_all))
    fits.append(_evaluate("flat", True, None, t, r, obs, exp, t_all))

    # Evidence is measured against the best explanation *without* a shape, which for a
    # volatile line is the free-variance fit, not the counting-error one. Scored against
    # counting error alone, a line that is merely noisy lets any shape claim a vast margin
    # — the shipped book's CI line did exactly that, a chance slope beating the volatility
    # model by a third of a point while reporting a margin of 283.
    baseline_qbic = min(f.qbic for f in fits if f.shape == "flat")
    fits = [_with_margin(candidate, baseline_qbic) for candidate in fits]

    # The null's noise comes from the published dispersion, which is measured after allowing
    # for the line's own shape — and that is the whole reason to borrow it rather than fit
    # something here. The scatter of a shapeless fit treats a genuine shock as weather, so a
    # null built from it contains a shock's worth of fake movement and no real shock can beat
    # it; a Poisson null contains none, and every volatile line invents one. Dispersion
    # measured after the shape is the only figure that is neither: too generous to let noise
    # pass for a shape, too honest to let a shape off its own hook.
    null_sigma_sq = max(dispersion_phi - 1.0, 0.0) * float(np.mean(1.0 / np.maximum(obs, 0.5)))
    margins = (_null_margins(t, r, obs, exp, null_sigma_sq) if calibrate else np.zeros(0))
    fits = [_with_p(candidate, margins) for candidate in fits]
    ranked = sorted(fits, key=lambda f: f.qbic)

    return ShapeContest(
        line=line,
        years=n,
        fits=tuple(fits),
        best=ranked[0],
        baseline_qbic=baseline_qbic,
        noise_floor=float(np.mean(1.0 / weights)),
        null_margin=float(np.quantile(margins, 0.95)) if margins.size else 0.0,
    )


def _score(shape: str, volatile: bool, location: Optional[tuple], t: np.ndarray,
           r: np.ndarray, observed: np.ndarray) -> ShapeFit:
    """Fit and penalise one candidate. This is the part the null simulation repeats."""
    fit, sigma_sq, loglik, params = _fit_one(shape, t, r, observed, volatile=volatile,
                                             location=location)
    return ShapeFit(
        shape=shape,
        volatile=volatile,
        n_params=params,
        loglik=loglik,
        qbic=-2.0 * loglik + params * math.log(len(r)),
        sigma_year=math.sqrt(sigma_sq),
    )


def _evaluate(shape: str, volatile: bool, location: Optional[tuple], t: np.ndarray,
              r: np.ndarray, observed: np.ndarray, expected: np.ndarray,
              labels: np.ndarray) -> ShapeFit:
    """The same fit, dressed for reporting: window, direction, magnitude, size."""
    fit, sigma_sq, loglik, params = _fit_one(shape, t, r, observed, volatile=volatile,
                                             location=location)
    mask, first, last, baseline_log = _window(shape, location, fit, labels)
    return ShapeFit(
        shape=shape,
        volatile=volatile,
        label=_label(shape, first, last, fit, sigma_sq, location),
        first_year=first,
        last_year=last,
        direction=_direction(shape, fit, location),
        magnitude=_magnitude(shape, fit, sigma_sq, location),
        n_params=params,
        loglik=loglik,
        qbic=-2.0 * loglik + params * math.log(len(r)),
        sigma_year=math.sqrt(sigma_sq),
        excess_claims=_excess_claims(observed, expected, baseline_log, mask),
        level=math.exp(float(np.median(fit))),
        baseline_level=math.exp(baseline_log),
        segments=_path(shape, location, fit, labels),
    )


def _window(shape: str, location: Optional[tuple], fit: np.ndarray,
            labels: np.ndarray) -> Tuple[np.ndarray, Optional[int], Optional[int], float]:
    """
    The years a shape speaks about, and the level it is being measured against.

    Every size figure on this screen means "claims above what the quiet baseline predicted",
    so each shape has to name which of its own levels was quiet: the assumption for a flat
    line, the start of the window for a drift, the near side for a step, the outside years for
    a shock. A number without that referent is a decimal place, not a quantity.
    """
    n = len(fit)
    if shape == "flat":
        return np.ones(n, dtype=bool), int(labels[0]), int(labels[-1]), 0.0
    if shape == "drift":
        return np.ones(n, dtype=bool), int(labels[0]), int(labels[-1]), float(fit[0])
    if shape == "step":
        cut = int(location[0])
        return (np.arange(n) >= cut), int(labels[cut]), int(labels[-1]), \
            float(np.median(fit[:cut]))
    start, end = int(location[0]), int(location[1])
    inside = (np.arange(n) >= start) & (np.arange(n) <= end)
    return inside, int(labels[start]), int(labels[end]), float(np.median(fit[~inside]))


def _path(shape: str, location: Optional[tuple], fit: np.ndarray,
          labels: np.ndarray) -> Tuple[Dict[str, float], ...]:
    """
    The fitted shape as flat runs of years, for the card to draw.

    Reported in year labels rather than indices so the renderer cannot silently redraw it
    against a different window than the one it was fitted on.
    """
    n = len(fit)
    if shape == "shock":
        start, end = int(location[0]), int(location[1])
        runs = [(0, start - 1), (start, end), (end + 1, n - 1)]
    elif shape == "step":
        cut = int(location[0])
        runs = [(0, cut - 1), (cut, n - 1)]
    else:
        runs = [(0, n - 1)]
    return tuple(
        {"from_year": int(labels[lo]), "to_year": int(labels[hi]),
         "level": round(math.exp(float(np.median(fit[lo:hi + 1]))), 4)}
        for lo, hi in runs if 0 <= lo <= hi < n
    )


def _excess_claims(observed: np.ndarray, expected: np.ndarray, baseline_log: float,
                   mask: np.ndarray) -> float:
    predicted = np.asarray(expected, dtype=float)[mask] * math.exp(baseline_log)
    return float(np.asarray(observed, dtype=float)[mask].sum() - predicted.sum())


def _label(shape: str, first: Optional[int], last: Optional[int], fit: np.ndarray,
           sigma_sq: float, location: Optional[tuple]) -> str:
    noise = f" +σ={math.sqrt(max(sigma_sq, 0.0)):.3f}/yr" if sigma_sq > _MIN_SIGMA_SQ else ""
    if shape == "flat":
        level = math.exp(float(np.median(fit)))
        return f"flat at {level:.3f}× assumption{noise}"
    if shape == "drift":
        slope = math.exp(float(fit[-1] - fit[0])) if len(fit) > 1 else 1.0
        total = (slope - 1.0) * 100.0
        return f"drift {total:+.0f}% over {first}–{last}{noise}"
    if shape == "step":
        before = math.exp(float(np.median(fit[:int(location[0])])))
        after = math.exp(float(np.median(fit[int(location[0]):])))
        return f"step at {first}: {before:.3f}× → {after:.3f}×{noise}"
    inside = fit[int(location[0]):int(location[1]) + 1]
    outside = np.concatenate([fit[:int(location[0])], fit[int(location[1]) + 1:]])
    ratio = math.exp(float(np.median(inside) - np.median(outside)))
    return f"shock {first}–{last} ×{ratio:.2f}{noise}"


def _direction(shape: str, fit: np.ndarray, location: Optional[tuple]) -> str:
    if shape == "flat":
        level = float(np.median(fit))
        return "up" if level > 0 else "down" if level < 0 else ""
    if shape == "drift":
        slope = float(fit[-1] - fit[0]) if len(fit) > 1 else 0.0
        return "up" if slope > 0 else "down" if slope < 0 else ""
    if shape == "step":
        cut = int(location[0])
        delta = float(np.median(fit[cut:]) - np.median(fit[:cut]))
    else:
        inside = fit[int(location[0]):int(location[1]) + 1]
        outside = np.concatenate([fit[:int(location[0])], fit[int(location[1]) + 1:]])
        delta = float(np.median(inside) - np.median(outside))
    return "up" if delta > 0 else "down" if delta < 0 else ""


def _magnitude(shape: str, fit: np.ndarray, sigma_sq: float, location: Optional[tuple]) -> float:
    if shape == "flat":
        return math.exp(float(np.median(fit)))
    if shape == "drift":
        # In reporting units — a fraction of where it started, not a log difference — so the
        # figure on the card is the figure in the statistics and nobody has to convert it.
        return math.exp(float(fit[-1] - fit[0])) - 1.0 if len(fit) > 1 else 0.0
    if shape == "step":
        cut = int(location[0])
        return math.exp(float(np.median(fit[cut:]) - np.median(fit[:cut])))
    if shape == "shock":
        inside = fit[int(location[0]):int(location[1]) + 1]
        outside = np.concatenate([fit[:int(location[0])], fit[int(location[1]) + 1:]])
        return math.exp(float(np.median(inside) - np.median(outside)))
    return math.exp(sigma_sq) - 1.0


def _with_margin(candidate: ShapeFit, baseline_qbic: float) -> ShapeFit:
    return replace(candidate, margin=baseline_qbic - candidate.qbic)


def _with_p(candidate: ShapeFit, null_margins: np.ndarray) -> ShapeFit:
    """
    A permutation p for a shape the search went looking for.

    The ordinary χ² comparison is optimistic here by construction: the break position was
    chosen because it fit best, and a test that pretends the position was nominated
    beforehand rewards that choosing. So the margin is compared with what the same search
    achieved on lines simulated to have no shape at all — one more than the count of nulls
    that beat it, over one more than the number of draws, which is the standard permutation
    correction and can never report zero.
    """
    if null_margins.size == 0:
        return candidate
    beaten = int(np.sum(null_margins >= candidate.margin))
    return replace(candidate, calibrated_p=(beaten + 1) / (null_margins.size + 1))


def _null_margins(t: np.ndarray, r: np.ndarray, observed: np.ndarray, expected: np.ndarray,
                  noise_sigma_sq: float = 0.0) -> np.ndarray:
    """
    What the search achieves on a line with no shape in it.

    Simulate from the line's own best shapeless explanation — its level, its counting error
    and, if the contest found one, its year-to-year scatter — and run each draw through the
    same contest, keeping the best margin over every shape and every position. The maximum is the statistic because that is exactly what the real contest does
    to the real line. Comparing against that rather than a χ² is what stops a break the search
    went looking for being scored as though it had been nominated beforehand, and it is the
    same calibration for every shape, so volatility and a shock are held to one standard.
    """
    rng = np.random.default_rng(NULL_SEED + len(r))
    level = float(np.median(r))
    quiet_expected = np.maximum(expected * math.exp(level), 1e-9)
    margins: List[float] = []
    for _ in range(NULL_DRAWS):
        # A fresh year effect on every draw. Drawing one and resampling counting noise around
        # it, which is the tempting shortcut, simulates one particular year path two hundred
        # times: if that path happens to be smooth the null can find no shape at all, its
        # 95th percentile collapses to zero, and every shape on the real line looks
        # impossibly strong. The noise has to be redrawn each time or the calibration is
        # measuring the luck of one draw.
        year_effect = (np.exp(rng.normal(0.0, math.sqrt(noise_sigma_sq), size=len(r)))
                       if noise_sigma_sq > 0 else 1.0)
        draws = rng.poisson(np.maximum(quiet_expected * year_effect, 1e-9)).astype(float)
        draws = np.maximum(draws, 0.5)          # a zero-claim year is data, not a gap
        margins.append(_search_margin(t, _logratio(draws, expected), draws))
    return np.asarray(margins) if margins else np.zeros(0)


def _search_margin(t: np.ndarray, r: np.ndarray, observed: np.ndarray) -> float:
    """The best margin any candidate reaches on one shapeless simulated line."""
    scores = [_score("flat", False, None, t, r, observed)]
    for shape in ("drift", "step", "shock"):
        location = None
        if shape != "drift":
            location = _best_location(shape, t, r, 1.0 / _counting_variance(observed))
        scores.append(_score(shape, False, location, t, r, observed))
        scores.append(_score(shape, True, location, t, r, observed))
    scores.append(_score("flat", True, None, t, r, observed))
    baseline = min(f.qbic for f in scores if f.shape == "flat")
    return baseline - min(f.qbic for f in scores)


def for_line(ctx, line: str, calibrate: bool = True) -> Optional[ShapeContest]:
    """Run the contest for one line as the current view sees it."""
    frame = ctx.by_year()
    if frame is None or frame.empty or "Year" not in frame.columns:
        return None
    if "Benefit" in frame.columns:
        frame = frame[frame["Benefit"] == line]
    if frame.empty:
        return None
    frame = frame.sort_values("Year")
    return contest(
        line,
        list(frame["Year"]),
        list(frame["ClaimCount"].fillna(0.0)),
        list(frame["ExpectedClaims"].fillna(0.0)),
        calibrate=calibrate,
    )


def by_line(ctx, calibrate: bool = True) -> Dict[str, ShapeContest]:
    """Contests for every line in the current view."""
    out: Dict[str, ShapeContest] = {}
    try:
        summary = ctx.summary()
    except Exception:  # noqa: BLE001 - a missing frame must not break the screen
        return out
    if summary is None or summary.empty:
        return out
    for _, row in summary.iterrows():
        line = str(row.get("Benefit") or row.get("Measure") or "")
        if not line or line in out:
            continue
        result = for_line(ctx, line, calibrate=calibrate)
        if result is not None:
            out[line] = result
    return out
