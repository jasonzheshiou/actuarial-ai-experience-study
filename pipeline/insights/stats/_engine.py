"""
_engine.py — detector discovery and the triggered run.

Discovery mirrors ``app.py``'s slide discovery: glob ``d*.py`` in this folder, skip
underscore-prefixed files, import, and call ``detect(ctx)``. Two consequences the
rest of the design leans on:

* deleting a detector file removes exactly one detector and changes nothing else;
* adding one is a single new file with no registry edit anywhere.

Every detector runs inside its own ``try``, so one bad frame yields one line in
``detector_errors``. The whole report is keyed by bundle fingerprint plus the
detector's own config slice, so re-clicking the trigger after moving an unrelated
slider is a cache hit rather than a recomputation.
"""

from __future__ import annotations

import importlib
import time
from dataclasses import replace
from pathlib import Path
from typing import Callable, Dict, List

from pipeline.helpers._cache import DEFAULTS, AnalysisConfig, run_key
from pipeline.helpers._logging import get_logger
from pipeline.insights.stats._calibration import summarise as summarise_calibration
from pipeline.insights.stats._dispersion import by_line, summarise
from pipeline.insights.stats._ownership import ASPECT_DETECTORS, apply_ownership
from pipeline.insights.stats._ownership import summarise as summarise_ownership
from pipeline.insights.stats._materiality import (
    MIN_POCKET_CLAIMS, MIN_POCKET_SHARE, MIN_MOVEMENT_CLAIMS, TOLERANCES, WATCH_LINE_BUDGET,
    apply_gates,
)
from pipeline.insights.stats._materiality import summarise as summarise_materiality
from pipeline.insights.stats._schema import (
    KINDS, KIND_TEST, StatContext, StatFinding, StatReport, now_stamp,
)
from pipeline.insights.stats._stats import alpha_for

logger = get_logger(__name__)

HERE = Path(__file__).parent

#: Bumped whenever the statistical method changes in a way that moves findings.
#:
#: The cache key covers bundle, config and view — all the *inputs* — but a report also
#: depends on the method that turned them into findings, and nothing in the key notices when
#: that changes in place. Adding per-line dispersion moved every p-value on the screen while
#: leaving every input identical, so every stored report stayed "fresh" and would have been
#: presented under a green banner at the wrong standard. One token, bumped deliberately, is
#: cheaper than reasoning afterwards about which cached reports predate the change.
METHOD_VERSION = "2026-11-pockets-conditioned-on-line"


def show_lapse() -> bool:
    """Whether lapse is in scope for this run. See ``_config.show_lapse``."""
    from pipeline.helpers._config import show_lapse as _flag
    try:
        return _flag()
    except Exception:  # noqa: BLE001 - an unreadable config must not empty the screen
        return False


def detectors() -> List:
    """
    Every public detector module, in filename order.

    Names must start with ``d`` so that ``_schema``/``_stats``/``_engine`` stay private
    and so an experimental detector can be parked by renaming it to ``_wip_foo.py``.
    """
    found = []
    for path in sorted(HERE.glob("d*.py")):
        if path.stem.startswith("_"):
            continue
        if path.stem.startswith("d90_lapse") and not show_lapse():
            # Lapse is presented nowhere else, so a lapse finding here would be the only
            # place an underwriter saw a lapse figure, with no benchmark attached to it.
            # Skipped, not deleted: the detector still runs the moment the flag is on.
            continue
        try:
            found.append(importlib.import_module(f"pipeline.insights.stats.{path.stem}"))
        except Exception as exc:  # noqa: BLE001 - a broken detector must not stop the rest
            logger.error(f"Detector {path.stem} failed to import: {exc}", exc_info=True)
            found.append(_Broken(path.stem, str(exc)))
    return found


def report_key(ctx: StatContext, deps=None) -> str:
    """
    Cache identity for one triggered run: bundle + **all** analysis config + view + method.

    The default used to be ``deps=()``, and ``AnalysisConfig.view(())`` only carries the
    study window — so the key ignored ``confidence_level``, ``min_cohort_size``,
    ``full_credibility_threshold``, ``scale_factor`` and ``numerator_basis`` even though
    every one of them moves these findings. Moving a slider then left the old report
    passing the freshness check and being presented under a green banner, with the
    transform frames repriced underneath it. The per-detector ``CONFIG_DEPS`` are a
    narrower optimisation for later; correctness comes first, so the whole config is in
    the key, plus the method version above — the one thing a config-shaped key can never
    infer for itself.
    """
    cfg = ctx.cfg if isinstance(ctx.cfg, AnalysisConfig) else AnalysisConfig()
    names = tuple(DEFAULTS.keys()) if deps is None else tuple(deps)
    return run_key("stat_screen", ctx.fingerprint or None,
                   cfg.view(names)
                   + ((ctx.scope, ctx.factor), ("method_version", METHOD_VERSION)))


def run_all(ctx: StatContext, only: List[str] | None = None) -> StatReport:
    """
    Run every detector and collect their findings.

    Parameters
    ----------
    ctx : StatContext
        Read-only inputs: store, analysis config, active measure and factor.
    only : list of str, optional
        Detector ids to restrict the run to (used by tests and by a partial refresh).

    Returns
    -------
    StatReport
        Never raises. Detector failures are recorded against their id.
    """
    started = time.perf_counter()
    findings: List[StatFinding] = []
    errors: Dict[str, str] = {}
    ran: List[str] = []
    timings: Dict[str, float] = {}

    alpha = alpha_for(getattr(ctx.cfg, "confidence_level", 0.95))
    confidence = 1.0 - alpha

    # Measured once, before anyone asks: nine detectors asking "how noisy is this line?"
    # must be handed one answer, and the appendix has to be able to vouch for it.
    dispersions = by_line(ctx)
    active = replace(ctx, dispersion=dispersions, calibration={}) if dispersions else replace(ctx, calibration={})

    for module in detectors():
        detector_id = getattr(module, "DETECTOR_ID", getattr(module, "__name__", "?").split(".")[-1])
        if only and detector_id not in only:
            continue
        func: Callable | None = getattr(module, "detect", None)
        if func is None:
            errors[detector_id] = "no detect() function"
            continue
        began = time.perf_counter()
        try:
            produced = func(active) or []
            _annotate(produced, module, alpha)
            findings.extend(produced)
            ran.append(detector_id)
        except Exception as exc:  # noqa: BLE001 - isolation is the whole point here
            errors[detector_id] = f"{type(exc).__name__}: {exc}"
            logger.error(f"Detector {detector_id} failed: {exc}", exc_info=True)
        timings[detector_id] = round((time.perf_counter() - began) * 1000.0, 2)

    # One claim per line, decided before anything weighs the claims: four probes of one event
    # are four duplicates to a scorer that credits a control once, and three of them are probes
    # with no equipment for naming a shape. Folds first, then the claim that survives gets
    # weighed on its size.
    folds, disagreements = apply_ownership(findings)

    # Detection is every detector's job; *claiming* is this one's. Each detector decides
    # whether a departure is distinguishable from nothing; none of them is placed to say
    # whether the answer is worth a pricing decision, and the corpus measured what happens
    # when the two questions collapse into one: 107 "watch" claims a corpus at 1.9%
    # precision. One gate, applied once, with its bar published on every finding it touches.
    line_expected: Dict[str, float] = {}
    line_claims: Dict[str, float] = {}
    for line in {str(f.measure) for f in findings if f.measure}:
        try:
            _, claims, expected = ctx.line_path(line)
        except Exception:  # noqa: BLE001 - a line the context cannot describe is not gateable
            continue
        line_expected[line] = float(sum(expected)) if len(expected) else 0.0
        line_claims[line] = float(sum(claims)) if len(claims) else 0.0
    verdicts = apply_gates(findings, alpha=alpha, line_expected=line_expected,
                           line_claims=line_claims)

    return StatReport(
        key=report_key(ctx),
        fingerprint=ctx.fingerprint,
        scope=ctx.scope,
        factor=ctx.factor,
        created=now_stamp(),
        duration_ms=(time.perf_counter() - started) * 1000.0,
        findings=findings,
        detector_errors=errors,
        detector_run=ran,
        detector_ms=timings,
        alpha=round(alpha, 6),
        confidence_level=round(confidence, 6),
        tests_run=sum(max(1, int(f.tests_run or 1)) for f in findings),
        dispersion={name: measure.to_dict() for name, measure in dispersions.items()},
        dispersion_note=summarise(dispersions),
        # Whatever the detectors asked for got measured once and shared; this is the audit
        # trail of which nulls were consulted for which verdicts.
        calibration={key: value.to_dict() for key, value in sorted(active.calibration.items())},
        calibration_note=summarise_calibration(active.calibration),
        materiality={
            "watch_line_budget": WATCH_LINE_BUDGET,
            "tolerances": dict(sorted(TOLERANCES.items())),
            "min_movement_claims": MIN_MOVEMENT_CLAIMS,
            "min_pocket_claims": MIN_POCKET_CLAIMS,
            "min_pocket_share": MIN_POCKET_SHARE,
            "weighed": len(verdicts),
            "withheld": [v.to_dict() for v in verdicts if not v.passes],
            "passed": [f"{v.line}/{v.detector}" for v in verdicts if v.passes],
        },
        materiality_note=summarise_materiality(verdicts),
        ownership={
            "folded": [fold.to_dict() for fold in folds],
            "disagreements": disagreements,
            "aspect_detectors": list(ASPECT_DETECTORS),
        },
        ownership_note=summarise_ownership(folds, disagreements),
    )


def _annotate(findings: List[StatFinding], module, alpha: float) -> None:
    """
    Copy the detector's self-description onto the findings it produced.

    A finding has to explain itself once it has left the process that made it — in a
    downloaded JSON, in a report, in a rerun. So the plain-English question the detector
    asks, the α it was judged at and the kind of claim it is making travel with it
    instead of being looked up from the module that may have changed since.
    """
    what = str(getattr(module, "WHAT_IT_TESTS", "") or "")
    for finding in findings:
        if not finding.what_it_tests and what:
            finding.what_it_tests = what
        if finding.kind not in KINDS:
            finding.kind = KIND_TEST
        finding.statistics.setdefault("alpha_used", round(alpha, 6))


class _Broken:
    """Stand-in for a detector module that would not import, so the failure is visible."""

    def __init__(self, name: str, message: str):
        self.DETECTOR_ID = name
        self._message = message

    def detect(self, ctx) -> List[StatFinding]:  # noqa: ARG002
        raise RuntimeError(self._message)


def detect_keys() -> Dict[str, tuple]:
    """``detector_id -> CONFIG_DEPS``, for the cache-key computation and the settings panel."""
    out: Dict[str, tuple] = {}
    for module in detectors():
        out[getattr(module, "DETECTOR_ID", module.__name__.split(".")[-1])] = tuple(
            getattr(module, "CONFIG_DEPS", ())
        )
    return out
