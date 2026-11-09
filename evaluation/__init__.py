"""
evaluation — scores the statistical screen against what the generator planted.

The screen is a measurement instrument, and until something asks "did it find the control,
and how many things did it claim that were not there", every claim about its accuracy is an
opinion. The bundle answers that: the generator writes ``scenario_notes.json`` beside the
data and records which controls it injected, on which line, over which window, in which
direction. That makes this package a scorer, not a detector.

Zone discipline, borrowed from the arena protocol the repo's generator follows:

* the **screen** (``pipeline.insights``) reads the data and never reads truth;
* this package reads both, and is the only place truth is opened;
* ``tests/test_screen_scoring.py`` asserts the first bullet stays true.

Running it is a CLI job, not an import — see ``evaluation/score_screen.py``:

    python -m evaluation.score_screen --bundles data --explain

Pieces, importable for the tests and for tools built on top:

    _truth.py    load_bundle / discover      what was planted
    _claims.py   claims_from_findings        what the screen asserted
    _score.py    score / aggregate           did they agree, and by how much
    _store.py    build_store / context       the app's data_store, without streamlit
"""

from evaluation._claims import (
    PROBLEM_SEVERITIES,
    SHAPE_CELL,
    SHAPE_CELL_SHAPE,
    Claim,
    claims_from_findings,
    sort_for_matching,
)
from evaluation._score import BundleScore, Match, aggregate, score
from evaluation._truth import (
    SHAPE_DRIFT,
    SHAPE_RECOVERY,
    SHAPE_SHOCK,
    SHAPE_VOLATILITY,
    BundleTruth,
    TruthUnit,
    discover,
    load_bundle,
)

__all__ = [
    "BundleScore",
    "BundleTruth",
    "Claim",
    "Match",
    "PROBLEM_SEVERITIES",
    "SHAPE_CELL",
    "SHAPE_CELL_SHAPE",
    "SHAPE_DRIFT",
    "SHAPE_RECOVERY",
    "SHAPE_SHOCK",
    "SHAPE_VOLATILITY",
    "TruthUnit",
    "aggregate",
    "claims_from_findings",
    "discover",
    "load_bundle",
    "score",
    "sort_for_matching",
]
