#!/usr/bin/env python3
"""Dump the full statistical-screen StatReport for the React sample bundle as JSON.

Ground truth for the JavaScript port (react_port/test/statsparity.mjs loads these and
diffs against react_port/src/core/stats-engine.js on the same inputs).

The store is built exactly like scripts/dump_expected_react.py (loaders then
transforms into a data_store dict), and the StatContext is built the way
pipeline/slides/slide_05_statistical_screen/_trigger.py does — same cfg, scope per run,
factor = FACTOR_NONE, fingerprint = bundle fingerprint — at DEFAULT config
(confidence 0.95, full credibility threshold 1082.41, min cohort 30, scale 1000,
numerator incurred, window 20150101–20241231).

Writes react_port/parity_stats/stats__<scope>.json for every scope, plus one report
each with all findings (every field of StatFinding.to_dict) and a banner block
(tests_run, expected_by_chance, severity counts, detectors ran, family alpha).
NaN/Infinity are replaced with null so the JSON is RFC-valid.

Run:  .venv/bin/python scripts/dump_expected_stats.py
"""
from __future__ import annotations

import importlib
import json
import math
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample_react"
OUT_DIR = ROOT / "react_port" / "parity_stats"

SCOPES = ["All", "Death", "CI", "TPD", "IP", "IP Termination"]

os.environ["DASHBOARD_BUNDLE_DIR"] = str(SAMPLE)
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd


def jsonable(obj):
    """Recursively convert numpy/pandas objects to strict-JSON values; NaN/inf → None."""
    if isinstance(obj, pd.DataFrame):
        df = obj.copy()
        for c in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[c]):
                df[c] = df[c].dt.strftime("%Y-%m-%d")
        return {"__frame__": True, "columns": list(df.columns),
                "rows": jsonable(df.where(pd.notna(df), None).to_dict(orient="records"))}
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(obj, np.ndarray):
        return jsonable(obj.tolist())
    if isinstance(obj, (pd.Timestamp, date)):
        return str(obj)[:10]
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, (str, int, bool)) or obj is None:
        return obj
    return str(obj)


def main() -> None:
    from pipeline.helpers._cache import DEFAULTS, AnalysisConfig
    from pipeline.helpers._data_source import check_bundle_ready
    import pipeline.loaders as L
    import pipeline.transforms as T

    status = check_bundle_ready()
    assert status.ready, f"sample bundle not ready: {status.errors}"

    # ---- store: loaders then transforms, exactly like dump_expected_react.py ----
    store: dict = {}
    for k, v in DEFAULTS.items():
        store[k] = v
    store["study_start"] = date(2015, 1, 1)
    store["study_end"] = date(2024, 12, 31)
    store["_bundle_fingerprint"] = str(status.fingerprint or "")

    import pkgutil
    for mod in pkgutil.iter_modules(L.__path__):
        if mod.name.startswith("loader_"):
            m = importlib.import_module(f"pipeline.loaders.{mod.name}")
            res = m.load(store) if getattr(m, "load", None) else None
            if isinstance(res, dict):
                store.update(res)
    cfg = AnalysisConfig.from_store(store)
    for mod in pkgutil.iter_modules(T.__path__):
        if mod.name.startswith("transform_"):
            m = importlib.import_module(f"pipeline.transforms.{mod.name}")
            res = m.compute(store) if getattr(m, "compute", None) else None
            if isinstance(res, dict):
                store.update(res)

    # ---- engine, per scope, exactly like slide 05's _trigger.build_context ----
    from pipeline.insights.stats import StatContext, run_all
    from pipeline.insights.stats._stats import alpha_for
    from pipeline.insights.stats._materiality import family_alpha
    from pipeline.helpers._measure import FACTOR_NONE

    alpha = alpha_for(cfg.confidence_level)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    index: dict = {}
    for scope in SCOPES:
        ctx = StatContext(
            store=store,
            cfg=cfg,
            scope=scope,
            factor=FACTOR_NONE,
            fingerprint=str(status.fingerprint or ""),
        )
        report = run_all(ctx)
        payload = jsonable(report.to_dict())
        counts = report.counts()
        family_tests: dict = {}
        for f in report.findings:
            if getattr(f, "kind", "test") == "test":
                family_tests[str(f.measure)] = family_tests.get(str(f.measure), 0) + 1
        fam_alpha = {
            m: (round(family_alpha(n, alpha), 6) if n else None)
            for m, n in sorted(family_tests.items())
        }
        banner = {
            "scope": report.scope,
            "factor": report.factor,
            "confidence_level": report.confidence_level,
            "alpha": report.alpha,
            "created": report.created,
            "duration_ms": report.duration_ms,
            "key": report.key,
            "tests_run": report.tests_run,
            "expected_by_chance": report.expected_by_chance,
            "counts": counts,
            "detectors_run": list(report.detector_run),
            "detectors_ran_count": len(report.detector_run),
            "detector_errors": report.detector_errors,
            "family_alpha": fam_alpha,
            "n_findings": len(report.findings),
        }
        payload["banner"] = jsonable(banner)
        out = OUT_DIR / f"stats__{scope}.json"
        text = json.dumps(payload, default=str)
        json.loads(text)  # must re-parse as strict JSON (NaN would raise here)
        out.write_text(text)
        index[scope] = {
            "findings": len(report.findings),
            "counts": counts,
            "tests_run": report.tests_run,
            "family_alpha": fam_alpha,
            "detectors_ran": len(report.detector_run),
            "detector_errors": report.detector_errors,
            "bytes": len(text),
        }
        print(f"{scope:16s} findings={len(report.findings):3d} "
              f"material={counts['material']:2d} watch={counts['watch']:3d} "
              f"info={counts['info']:3d} tests={report.tests_run:6,} "
              f"family_alpha={ {k: v for k, v in fam_alpha.items()} } bytes={len(text):,}")
    (OUT_DIR / "_index.json").write_text(json.dumps(jsonable(index), indent=1))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
