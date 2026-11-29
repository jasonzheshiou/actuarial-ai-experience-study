#!/usr/bin/env python3
"""Dump every loader/transform frame for the React sample bundle as JSON.

Used as ground truth for the JavaScript port: react_port/test/parity.mjs loads these
and diffs against the JS pipeline on the same inputs.

Run:  .venv/bin/python scripts/dump_expected_react.py
"""
from __future__ import annotations

import importlib
import json
import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample_react"
OUT_DIR = ROOT / "react_port" / "parity"

os.environ["DASHBOARD_BUNDLE_DIR"] = str(SAMPLE)
import sys
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd


def jsonable(obj):
    if isinstance(obj, pd.DataFrame):
        df = obj.copy()
        for c in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[c]):
                df[c] = df[c].dt.strftime("%Y-%m-%d")
            elif pd.api.types.is_float_dtype(df[c]):
                df[c] = df[c].astype(float)
        return {"__frame__": True, "columns": list(df.columns),
                "rows": df.where(pd.notna(df), None).to_dict(orient="records")}
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, (pd.Timestamp, date)):
        return str(obj)[:10]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def main() -> None:
    from pipeline.helpers._cache import DEFAULTS
    from pipeline.helpers._data_source import check_bundle_ready
    import pipeline.loaders as L
    import pipeline.transforms as T

    status = check_bundle_ready()
    assert status.ready, f"sample bundle not ready: {status.errors}"

    store = {}
    for k, v in DEFAULTS.items():
        store[k] = v
    store["study_start"] = date(2015, 1, 1)
    store["study_end"] = date(2024, 12, 31)
    store["_bundle_fingerprint"] = str(status.fingerprint or "")

    done: dict[str, list[str]] = {}
    import pkgutil
    for mod in pkgutil.iter_modules(L.__path__):
        if mod.name.startswith("loader_"):
            m = importlib.import_module(f"pipeline.loaders.{mod.name}")
            res = m.load(store) if getattr(m, "load", None) else None
            if isinstance(res, dict):
                store.update(res)
    from pipeline.helpers._cache import AnalysisConfig
    cfg = AnalysisConfig.from_store(store)
    for mod in pkgutil.iter_modules(T.__path__):
        if mod.name.startswith("transform_"):
            m = importlib.import_module(f"pipeline.transforms.{mod.name}")
            res = m.compute(store) if getattr(m, "compute", None) else None
            if isinstance(res, dict):
                store.update(res)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    index = {}
    for key, val in store.items():
        if key.startswith("_"):
            continue
        if hasattr(val, "shape") and not isinstance(val, pd.DataFrame):
            continue
        if isinstance(val, pd.DataFrame):
            name = f"frame__{key.replace('__', '_')}"
            (OUT_DIR / f"{name}.json").write_text(json.dumps(jsonable(val)))
            index[key] = {"kind": "frame", "rows": int(len(val)), "columns": list(val.columns)}
        else:
            index[key] = {"kind": "scalar", "value": jsonable(val)}
    (OUT_DIR / "_index.json").write_text(json.dumps(jsonable(index), indent=1))
    print(json.dumps({k: v for k, v in index.items()}, indent=1)[:4000])
    print("frames:", sum(1 for v in index.values() if v["kind"] == "frame"))


if __name__ == "__main__":
    main()
