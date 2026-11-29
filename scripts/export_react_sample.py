#!/usr/bin/env python3
"""Export a compact, reproducible sample of the experience bundle for the React port.

Two outputs:
1. A *sample bundle directory* (CSV-only) that the Streamlit pipeline can read in
   place, so expected frames can be dumped from the same Python code.
2. A compact columnar JSON (enum-dicts + integer dates + rounded floats) for
   embedding into the single-file React build.

Run with the dashboard venv:
    .venv/bin/python scripts/export_react_sample.py [--keep 0.16]
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "data" / "mixed_signals_d1v1s1r1_20260921_173756"
SAMPLE_DIR = ROOT / "data" / "sample_react"
OUT_JSON = ROOT / "react_port" / "sample" / "bundle.json"

DATE_COLS = [
    "date_of_birth", "policy_issue_date", "policy_expiry_date",
    "death_lapse_date", "ci_lapse_date", "tpd_lapse_date", "ip_lapse_date",
    "claim_onset_date", "recovery_date",
]
CLAIM_FILES = {
    "Death": "death_claims", "CI": "ci_claims", "TPD": "tpd_claims", "IP": "ip_claims",
}
BENEFITS = ["Death", "CI", "TPD", "IP"]


def to_int_date(s: pd.Series) -> np.ndarray:
    """YYYY-MM-DD (or NaT) → int YYYYMMDD / 0."""
    dt = pd.to_datetime(s, errors="coerce")
    return dt.fillna(pd.Timestamp.min).astype("int64").lt(0).mul(0).add(
        dt.dt.strftime("%Y%m%d").fillna("0").astype("int64")
    ).to_numpy() if False else np.where(
        dt.isna(), 0, dt.dt.year * 10000 + dt.dt.month * 100 + dt.dt.day
    ).astype("int64")


def compact(df: pd.DataFrame) -> dict:
    """Columnar encode: enum columns → index into sorted categories; dates → int; floats rounded."""
    out: dict = {"_cols": list(df.columns)}
    for col in df.columns:
        s = df[col]
        if col in DATE_COLS:
            out[col] = to_int_date(s).tolist()
        elif pd.api.types.is_numeric_dtype(s):
            filled = s.fillna(0.0)
            mx = float(np.abs(filled.to_numpy()).max() if len(filled) else 0.0)
            if mx <= 1 and set(pd.unique(s.dropna())) <= {0.0, 1.0}:
                out[col] = filled.astype(int).tolist()
            elif mx == float(int(mx)) and mx < 1e15:
                out[col] = filled.astype("int64").tolist()
            else:
                out[col] = [round(float(v), 4) for v in filled]
        else:
            vals = s.fillna("")
            cats = sorted(pd.unique(vals))
            idx = pd.Categorical(vals, categories=cats)
            out[col] = {"d": cats, "i": idx.codes.tolist()}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=float, default=0.16, help="fraction of policies to keep")
    args = ap.parse_args()

    rng = np.random.default_rng(7)
    exp = pd.read_csv(BUNDLE / "exposure.csv")
    keep_mask = rng.random(len(exp)) < args.keep
    exp_keep = exp[keep_mask].reset_index(drop=True)
    keep_ids = set(exp_keep["policy_id"])

    claims_keep = {}
    for benefit, stem in CLAIM_FILES.items():
        df = pd.read_csv(BUNDLE / f"{stem}.csv")
        claims_keep[benefit] = df[df["policy_id"].isin(keep_ids)].reset_index(drop=True)

    # ---- 1. sample bundle dir (CSV-only), readable by the Streamlit pipeline ----
    if SAMPLE_DIR.exists():
        shutil.rmtree(SAMPLE_DIR)
    (SAMPLE_DIR / "benchmarks").mkdir(parents=True)
    exp_keep.to_csv(SAMPLE_DIR / "exposure.csv", index=False)
    for benefit, stem in CLAIM_FILES.items():
        claims_keep[benefit].to_csv(SAMPLE_DIR / f"{stem}.csv", index=False)
        shutil.copy(BUNDLE / "benchmarks" / f"{benefit}.csv", SAMPLE_DIR / "benchmarks" / f"{benefit}.csv")
    meta = json.loads((BUNDLE / "metadata.json").read_text())
    scale = len(exp_keep) / len(exp)
    meta["n_policies"] = int(len(exp_keep))
    meta["targets"] = {k: round(v * scale) for k, v in meta.get("targets", {}).items()}
    meta["fingerprint"] = meta.get("fingerprint", "sample") + "-reactsample"
    (SAMPLE_DIR / "metadata.json").write_text(json.dumps(meta, indent=2))
    shutil.copy(BUNDLE / "mixed_signals.yaml", SAMPLE_DIR / "mixed_signals.yaml")
    if (BUNDLE / "scenario_notes.json").exists():
        shutil.copy(BUNDLE / "scenario_notes.json", SAMPLE_DIR / "scenario_notes.json")

    # ---- 2. compact JSON for the React build ----
    bench = {}
    for benefit in BENEFITS:
        b = pd.read_csv(BUNDLE / "benchmarks" / f"{benefit}.csv")
        bench[benefit] = {c: b[c].tolist() for c in b.columns}

    yaml_doc = yaml.safe_load((BUNDLE / "mixed_signals.yaml").read_text())
    meta_full = json.loads((BUNDLE / "metadata.json").read_text())

    payload = {
        "meta": {
            "seed": meta.get("seed"),
            "fingerprint": meta.get("fingerprint"),
            "study_start": meta.get("assumptions", {}).get("study_start", "2015-01-01"),
            "study_end": meta.get("assumptions", {}).get("study_end", "2024-12-31"),
            "n_policies": len(exp_keep),
            "targets": meta_full.get("assumptions", {}).get("targets", {}),
            "expected_basis": meta.get("expected_basis", "investigation"),
            "controls": {k: meta.get("assumptions", {}).get(k, [])
                         for k in ("drift", "volatility", "shocks", "ip_recovery")},
            "source_fingerprint": meta_full.get("fingerprint"),
            "sample_scale": round(scale, 4),
        },
        "assumptions": yaml_doc,
        "actuarial": meta_full.get("assumptions", {}).get("actuarial_assumptions", {}),
        "benchmarks": bench,
        "exposure": compact(exp_keep),
        "claims": {b: compact(claims_keep[b]) for b in BENEFITS},
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, separators=(",", ":")))
    size_mb = OUT_JSON.stat().st_size / 1024 / 1024
    print(f"policies kept: {len(exp_keep):,} of {len(exp):,}  ({args.keep:.0%})")
    for benefit in BENEFITS:
        print(f"  {benefit:6s} claims kept: {len(claims_keep[benefit]):,}")
    print(f"wrote {OUT_JSON} ({size_mb:.2f} MB raw)")


if __name__ == "__main__":
    main()
