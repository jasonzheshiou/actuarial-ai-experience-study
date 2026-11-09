"""
stats — deterministic insight *calculation*, no model involved.

Everything in this package is plain arithmetic on frames the transforms already
produced. It exists as its own package for two reasons:

* the Statistical Screen slide is a *trigger and renderer*, not the maths — keeping
  the maths here means the recommendations slide and the report can both consume the
  same findings without importing a slide (slides never import each other);
* a deterministic finding is the only kind a reviewer can sign off. The LLM's job is
  to order and word these, not to discover them.

Each detector is one file, discovered by glob, run inside its own try/except: a broken
detector costs one entry in ``detector_errors``, never a broken slide.
"""

from __future__ import annotations

from pipeline.insights.stats._engine import detectors, run_all  # noqa: F401
from pipeline.insights.stats._schema import (  # noqa: F401
    MATERIAL,
    WATCH,
    INFO,
    StatContext,
    StatFinding,
    StatReport,
)

__all__ = [
    "run_all", "detectors", "StatContext", "StatFinding", "StatReport",
    "INFO", "WATCH", "MATERIAL",
]
