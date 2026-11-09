"""
_store.py — builds the same data_store the app builds, without streamlit.

The scorer has to look at the screen exactly as a reviewer sees it: the same frames the
transforms produce, the same view settings. Duplicating that setup inline in every tool
is how a scorer quietly scores a slightly different app, so it lives here once.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


def _read_json(bundle: Path, name: str) -> dict:
    path = bundle / name
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def study_span(bundle: Path) -> Tuple[str, str]:
    """Study window from ``metadata.json``, falling back to the generator's notes."""
    metadata = _read_json(bundle, "metadata.json")
    start, end = metadata.get("study_start"), metadata.get("study_end")
    if start and end:
        return str(start), str(end)
    valid = _read_json(bundle, "scenario_notes.json").get("scalars_valid_for") or {}
    return str(valid.get("study_start") or ""), str(valid.get("study_end") or "")


def bundle_fingerprint(bundle: Path) -> str:
    for name in ("metadata.json", "scenario_notes.json"):
        value = _read_json(bundle, name).get("fingerprint")
        if value:
            return str(value)
    return ""


def _benefits_in(bundle: Path) -> Tuple[str, ...]:
    """Benefit lines present, in the order the transforms expect them."""
    order = ("Death", "CI", "TPD", "IP")
    present = [name for name in order
               if (bundle / f"{name.lower()}_claims.parquet").exists()
               or (bundle / f"{name.lower()}_claims.csv").exists()]
    return tuple(present or order)


def build_store(bundle, benefits: Optional[Tuple[str, ...]] = None) -> Dict[str, Any]:
    """
    Apply every transform to a bundle directory and return the shared store.

    ``benefits`` defaults to what the bundle actually holds; passing a narrower tuple is
    how a scorer asks about a one-line view without needing the app's sidebar.

    The transforms resolve the bundle through the app's own chain — environment variable,
    then ``config.toml``, then the saved sidebar pick — because inside the app that is the
    one thing telling them which book to read. Headless, that chain still answers, and it
    answers with whatever book the app happens to be configured for: the scorer would then
    analyse the wrong claims while reporting the fingerprint of the bundle it was asked
    about. So the environment is pinned for the duration of the build, and
    ``tests/test_screen_scoring.py`` checks the store's claim counts against the raw files.
    """
    import os

    from pipeline.transforms import (
        transform_00_ae, transform_01_termination, transform_02_recovery,
        transform_03_assumption,
    )

    bundle = Path(bundle).resolve()
    previous = os.environ.get("DASHBOARD_BUNDLE_DIR")
    os.environ["DASHBOARD_BUNDLE_DIR"] = str(bundle)
    start, end = study_span(bundle)
    store: Dict[str, Any] = {
        "bundle_meta": {
            "ready": True,
            "fingerprint": bundle_fingerprint(bundle),
            "study_start": start,
            "study_end": end,
        },
        "bundle_dir": str(bundle),
        "benefits_available": tuple(benefits or _benefits_in(bundle)),
    }
    try:
        for transform in (transform_00_ae, transform_01_termination,
                          transform_02_recovery, transform_03_assumption):
            store.update(transform.compute(store))
    finally:
        if previous is None:
            os.environ.pop("DASHBOARD_BUNDLE_DIR", None)
        else:
            os.environ["DASHBOARD_BUNDLE_DIR"] = previous
    return store


def context(store, scope: str = "All", factor: str = "No factor"):
    """A ``StatContext`` at a chosen view, built without touching session state."""
    from pipeline.helpers._cache import AnalysisConfig
    from pipeline.insights.stats import StatContext

    meta = store.get("bundle_meta") or {}
    cfg = AnalysisConfig(study_start=str(meta.get("study_start") or ""),
                         study_end=str(meta.get("study_end") or ""))
    return StatContext(store=store, cfg=cfg, scope=scope, factor=factor,
                       fingerprint=str(meta.get("fingerprint") or ""))


def years(store) -> Tuple[int, int]:
    """Study span as integers, from whatever the store knows."""
    meta = store.get("bundle_meta") or {}

    def _year(value, fallback: int) -> int:
        text = str(value or "")
        return int(text[:4]) if text[:4].isdigit() else fallback

    return _year(meta.get("study_start"), 0), _year(meta.get("study_end"), 0)
