"""
sections — report sections, one file each, discovered by glob.

A section declares ``REQUIRES`` so the builder knows whether it needs the deterministic
statistics or the model's advice, and returns markdown or an empty string. That is the
whole contract, which is what makes a section removable: delete ``s40_advice.py`` and
reports simply contain no model commentary, with nothing else to repair.

Ordering is by ``ORDER``, not filename, so a section can be inserted between two others
without renaming anything.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import List

from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

HERE = Path(__file__).parent


def discover() -> List:
    """Every public section module, ordered by its own ``ORDER``."""
    found = []
    for path in sorted(HERE.glob("s*.py")):
        if path.stem.startswith("_"):
            continue
        try:
            found.append(importlib.import_module(
                f"pipeline.slides.slide_08_report_builder.sections.{path.stem}"
            ))
        except Exception as exc:  # noqa: BLE001 - one broken section must not lose the report
            logger.error(f"Report section {path.stem} failed to import: {exc}", exc_info=True)
    return sorted(found, key=lambda m: (getattr(m, "ORDER", 999), getattr(m, "SECTION_ID", "")))


def catalogue() -> List[dict]:
    """``[{id, title, requires, order}]`` for the section picker."""
    return [
        {
            "id": getattr(m, "SECTION_ID", m.__name__.split(".")[-1]),
            "title": getattr(m, "TITLE", ""),
            "requires": getattr(m, "REQUIRES", "stats"),
            "order": getattr(m, "ORDER", 999),
        }
        for m in discover()
    ]
