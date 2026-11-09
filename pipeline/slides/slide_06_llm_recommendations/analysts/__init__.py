"""
analysts — the individual model prompts, one file per question asked of the data.

Each analyst is a leaf: it declares its id, prompt version and instructions, and knows
nothing about the others. ``_runner.py`` discovers them by glob and runs them inside
their own try/except, so deleting a file removes that kind of advice and touching one
cannot corrupt another's prompt.

``PROMPT_VERSION`` is not decoration. It is part of the cache key, so editing wording
invalidates exactly that analyst's cached answers and leaves the rest alone — the same
invalidation discipline ``CONFIG_DEPS`` gives the transforms.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import List

from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

HERE = Path(__file__).parent


def discover() -> List:
    """Every public analyst module, in filename order."""
    found = []
    for path in sorted(HERE.glob("a*.py")):
        if path.stem.startswith("_"):
            continue
        try:
            found.append(importlib.import_module(
                f"pipeline.slides.slide_06_llm_recommendations.analysts.{path.stem}"
            ))
        except Exception as exc:  # noqa: BLE001 - one bad prompt must not stop the rest
            logger.error(f"Analyst {path.stem} failed to import: {exc}", exc_info=True)
    return found


def catalogue() -> List[dict]:
    """``[{id, label, version}]`` for the status panel and the settings read-out."""
    return [
        {
            "id": getattr(module, "ANALYST_ID", module.__name__.split(".")[-1]),
            "label": getattr(module, "LABEL", ""),
            "version": getattr(module, "PROMPT_VERSION", "0"),
        }
        for module in discover()
    ]
