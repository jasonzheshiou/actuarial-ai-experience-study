"""
_bundle.py — Locate, inspect and read a life-insurance experience generator bundle.

A bundle is the directory a generator run produces::

    <bundle>/
        exposure.parquet            one row per policy
        death_claims.parquet  ci_claims.parquet  tpd_claims.parquet  ip_claims.parquet
        benchmarks/{Death,CI,TPD,IP}.parquet
        metadata.json               {seed, fingerprint, assumptions{...}}

The dashboard reads bundles in place: nothing is copied, converted, or written back,
and the generator package is never imported.

Used by:
- loaders (read + canonicalise each frame)
- _data_source.py (readiness gate and bundle picker)
"""

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from pipeline.helpers import _memo
from pipeline.helpers._assumption import AssumptionModel
from pipeline.helpers._benefit import BENEFITS
from pipeline.helpers._config import (
    bundle_dir,
    looks_like_bundle,
    repo_root,
    resolve_path,
    search_roots,
)
from pipeline.helpers._logging import get_logger
from pipeline.helpers._schema import BENCHMARK_PREFIX, to_canonical

logger = get_logger(__name__)

EXPOSURE_FILE = "exposure"
CLAIMS_FILE = {"Death": "death_claims", "CI": "ci_claims", "TPD": "tpd_claims", "IP": "ip_claims"}

# metadata.json carries targets, not achieved counts, so counts come from parquet footers.
_STUDY_DEFAULT_START = date(2015, 1, 1)
_STUDY_DEFAULT_END = date(2024, 12, 31)


def _frame_path(bundle: Path, stem: str) -> Optional[Path]:
    """Return the parquet form of a bundle member, falling back to its CSV twin."""
    for suffix in (".parquet", ".csv"):
        candidate = bundle / f"{stem}{suffix}"
        if candidate.exists():
            return candidate
    return None


def _parquet_rows(path: Path) -> Optional[int]:
    """Row count from a parquet footer without loading the frame; None for CSV."""
    if path.suffix != ".parquet":
        return None
    try:
        import pyarrow.parquet as pq

        return pq.ParquetFile(path).metadata.num_rows
    except Exception as e:
        logger.warning(f"Could not read parquet footer for {path}: {e}")
        return None


def _as_date(value, fallback: date) -> date:
    """Best-effort conversion of a metadata date to a datetime.date."""
    if value in (None, ""):
        return fallback
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        logger.warning(f"Unparseable study-period date {value!r}; using {fallback}")
        return fallback


@dataclass
class BundleStatus:
    """
    Result of inspecting a candidate bundle directory.

    Attributes
    ----------
    bundle_dir : pathlib.Path or None
        Resolved directory, or None when nothing usable was found.
    ready : bool
        True when exposure plus at least one benefit's claims and benchmark exist.
    errors : list of str
        Human-readable problems for the UI.
    benefits : list of str
        Benefits with both a claims frame and a benchmark present.
    paths : dict
        Member name to resolved path.
    row_counts : dict
        Member name to row count, from parquet footers (None when unavailable).
    seed : int or None
    fingerprint : str or None
    study_start, study_end : datetime.date
    n_policies : int or None
    targets : dict
        Claim targets per benefit from metadata (not achieved counts).
    controls : dict
        Applied drift/shocks/volatility/ip_recovery lists.
    expected_basis : str
        How the generator derived expected rates.
    metadata : dict
        Raw metadata.json contents.
    """

    bundle_dir: Optional[Path] = None
    ready: bool = False
    errors: List[str] = field(default_factory=list)
    benefits: List[str] = field(default_factory=list)
    paths: Dict[str, Path] = field(default_factory=dict)
    row_counts: Dict[str, Optional[int]] = field(default_factory=dict)
    seed: Optional[int] = None
    fingerprint: Optional[str] = None
    study_start: date = _STUDY_DEFAULT_START
    study_end: date = _STUDY_DEFAULT_END
    n_policies: Optional[int] = None
    targets: Dict[str, int] = field(default_factory=dict)
    controls: Dict[str, object] = field(default_factory=dict)
    expected_basis: str = ""
    metadata: Dict = field(default_factory=dict)
    recovery_curves: Dict[str, Dict[str, List[float]]] = field(default_factory=dict)
    actuarial: Dict = field(default_factory=dict)
    assumption: Optional[AssumptionModel] = None

    @property
    def summary(self) -> str:
        """One-line description for the sidebar."""
        if self.bundle_dir is None:
            return "No bundle configured"
        name = self.bundle_dir.name
        if not self.ready:
            return f"{name} — not usable"
        return (
            f"{name} — {len(self.benefits)} benefit(s), "
            f"{self.study_start} to {self.study_end}"
        )


def inspect_bundle(raw_path, max_depth: int = 2) -> BundleStatus:
    """
    Inspect a directory (or its near descendants) as a bundle, without loading data.

    A generator run writes into a timestamped subdirectory of the ``--out`` base, so
    a user will often point the dashboard at the parent. Descendants up to
    ``max_depth`` levels are searched and the newest complete bundle wins.

    Parameters
    ----------
    raw_path : str or pathlib.Path
        Candidate directory.
    max_depth : int
        How many levels below the given directory to search.

    Returns
    -------
    BundleStatus
    """
    status = BundleStatus()

    if raw_path in (None, ""):
        status.errors.append("No bundle directory configured.")
        return status

    root = resolve_path(raw_path)
    if not root.exists():
        status.errors.append(f"Path does not exist: {root}")
        return status
    if not root.is_dir():
        status.errors.append(f"Not a directory: {root}")
        return status

    candidates: List[Path] = [root] if looks_like_bundle(root) else []
    if not candidates and max_depth > 0:
        candidates = _descendant_bundles(root, max_depth)

    best = max(candidates or [root], key=lambda p: (_bundle_mtime(p), p.name))
    status = _inspect_one(best)
    if not status.ready and len(candidates) > 1:
        status.errors.append(f"Checked {len(candidates)} candidate directories under {root}.")
    return status


def _descendant_bundles(root: Path, depth: int) -> List[Path]:
    """
    List bundle directories nested up to ``depth`` levels below root.

    Parameters
    ----------
    root : pathlib.Path
        Directory to search.
    depth : int
        Levels to descend.

    Returns
    -------
    list of pathlib.Path
    """
    if depth <= 0:
        return []
    found: List[Path] = []
    try:
        children = sorted(root.iterdir())
    except OSError as e:
        logger.warning(f"Could not list {root}: {e}")
        return found
    for child in children:
        if not child.is_dir():
            continue
        if looks_like_bundle(child):
            found.append(child)
        else:
            found.extend(_descendant_bundles(child, depth - 1))
    return found


def _bundle_mtime(path: Path) -> float:
    """Modification time of a bundle's metadata.json, or of the directory itself."""
    meta = path / "metadata.json"
    try:
        return meta.stat().st_mtime if meta.exists() else path.stat().st_mtime
    except OSError:
        return 0.0


def _inspect_one(bundle: Path) -> BundleStatus:
    """Build a BundleStatus for one concrete bundle directory."""
    status = BundleStatus(bundle_dir=bundle)

    meta_path = bundle / "metadata.json"
    if meta_path.exists():
        try:
            status.metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as e:
            status.errors.append(f"metadata.json unreadable: {e}")
    else:
        status.errors.append("metadata.json not found — provenance and study period unknown.")

    meta = status.metadata or {}
    assumptions = meta.get("assumptions", {}) if isinstance(meta, dict) else {}
    status.seed = meta.get("seed")
    status.fingerprint = meta.get("fingerprint")
    status.n_policies = assumptions.get("n_policies")
    status.expected_basis = str(assumptions.get("expected_basis", ""))
    status.targets = dict(assumptions.get("targets", {}) or {})
    status.controls = {
        key: list(assumptions.get(key) or [])
        for key in ("drift", "shocks", "volatility", "ip_recovery")
    }
    status.study_start = _as_date(assumptions.get("study_start"), _STUDY_DEFAULT_START)
    status.study_end = _as_date(assumptions.get("study_end"), _STUDY_DEFAULT_END)

    # Layer B is the actuarial assumption set: the expected side of every A/E, plus
    # the assumed recovery curves IP termination is measured against.
    layer_b = assumptions.get("actuarial_assumptions") or {}
    status.actuarial = layer_b
    status.assumption = AssumptionModel.from_metadata(layer_b)
    status.recovery_curves = {
        str(benefit): {
            str(diag): [float(v) for v in curve] for diag, curve in (curves or {}).items()
        }
        for benefit, curves in (layer_b.get("assumed_recovery_curves") or {}).items()
    }

    exposure = _frame_path(bundle, EXPOSURE_FILE)
    if exposure is None:
        status.errors.append("exposure.parquet (or .csv) not found.")
    else:
        status.paths["exposure"] = exposure
        status.row_counts["exposure"] = _parquet_rows(exposure)

    bench_dir = bundle / "benchmarks"
    for benefit in BENEFITS:
        claims = _frame_path(bundle, CLAIMS_FILE[benefit])
        if claims is None:
            status.errors.append(f"{CLAIMS_FILE[benefit]}.parquet not found — {benefit} unavailable.")
            continue
        benchmark = None
        for name in (benefit, benefit.lower(), benefit.upper()):
            candidate = _frame_path(bench_dir, name)
            if candidate is not None:
                benchmark = candidate
                break
        if benchmark is None:
            status.errors.append(
                f"benchmarks/{benefit}.parquet not found — {benefit} A/E unavailable."
            )
            continue
        status.benefits.append(benefit)
        status.paths[f"claims__{benefit}"] = claims
        status.paths[f"benchmark__{benefit}"] = benchmark
        status.row_counts[f"claims__{benefit}"] = _parquet_rows(claims)

    status.ready = "exposure" in status.paths and bool(status.benefits)
    if not status.ready and not status.errors:
        status.errors.append("Bundle has no complete benefit (claims + benchmark).")
    return status


def discover_bundles(roots: Optional[List[Path]] = None, limit: int = 12) -> List[Path]:
    """
    Find ready bundles under the conventional output locations.

    Parameters
    ----------
    roots : list of pathlib.Path, optional
        Directories to scan; defaults to _config.search_roots().
    limit : int
        Maximum results, newest first.

    Returns
    -------
    list of pathlib.Path
        Bundle directories, most recently written first.
    """
    found: List[Path] = []
    for root in roots if roots is not None else search_roots():
        try:
            for path in sorted(root.rglob("metadata.json")):
                parent = path.parent
                if (parent / "exposure.parquet").exists() or (parent / "exposure.csv").exists():
                    found.append(parent)
        except (OSError, RecursionError) as e:
            logger.warning(f"Search failed under {root}: {e}")
        if len(found) > 400:
            break

    unique = {p.resolve(): p for p in found}
    ordered = sorted(unique, key=lambda p: (_bundle_mtime(p), p.name), reverse=True)
    return [unique[p] for p in ordered[:limit]]


def default_bundle_dir() -> Optional[Path]:
    """First ready bundle found in the search roots, or None."""
    found = discover_bundles()
    return found[0] if found else None


def current_bundle() -> BundleStatus:
    """
    Resolve the bundle the dashboard should use right now.

    An explicitly configured path is never silently substituted: if it is unusable
    the returned status says why. Only when nothing is configured does this fall
    back to the newest discoverable bundle.

    Returns
    -------
    BundleStatus
    """
    configured = bundle_dir()
    if configured is not None:
        return inspect_bundle(configured)

    found = discover_bundles()
    if not found:
        return BundleStatus(errors=[
            "No generator bundle is configured and none could be discovered. "
            "Point DASHBOARD_BUNDLE_DIR or config.toml [data] bundle_dir at a bundle directory."
        ])
    return inspect_bundle(found[0])


def current_frames(status: Optional[BundleStatus] = None) -> Dict[str, pd.DataFrame]:
    """
    Load the canonical frames for the current bundle.

    Parameters
    ----------
    status : BundleStatus, optional
        Reuse an already-inspected status instead of resolving again.

    Returns
    -------
    dict
        Keys from load_bundle().

    Raises
    ------
    FileNotFoundError
        When no ready bundle can be resolved.
    """
    status = status or current_bundle()
    if not status.ready or status.bundle_dir is None:
        raise FileNotFoundError("; ".join(status.errors) or "No ready generator bundle.")
    return load_bundle(
        str(status.bundle_dir),
        tuple(status.benefits),
        str(status.study_start),
        str(status.study_end),
        status.fingerprint,
    )


def assumption_for(bundle_dir: str, fingerprint: str) -> AssumptionModel:
    """
    Memoised in-process by ``pipeline.helpers._memo`` — no Streamlit runtime needed.
    The value is shared by reference, so callers treat it as read-only, exactly as
    when ``st.cache_resource`` was doing this job.
    """
    return _memo.remember(
        "assumption_for",
        lambda: _uncached_assumption_for(bundle_dir, fingerprint),
        bundle_dir, fingerprint,
    )


def _uncached_assumption_for(bundle_dir: str, fingerprint: str) -> AssumptionModel:
    """
    Load the Layer-B assumption set for a bundle, cached by bundle identity.

    Parameters
    ----------
    bundle_dir : str
        Absolute bundle path.
    fingerprint : str
        Generator assumptions fingerprint, part of the cache key so a regenerated
        bundle cannot reuse the previous assumption tables.

    Returns
    -------
    AssumptionModel
        Empty-and-unusable when metadata is missing or has no age tables.
    """
    meta_path = Path(bundle_dir) / "metadata.json"
    if not meta_path.exists():
        logger.warning(f"Cannot load assumptions: no metadata.json in {bundle_dir}")
        return AssumptionModel.from_metadata(None)
    try:
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.error(f"Cannot parse metadata.json in {bundle_dir}: {e}", exc_info=True)
        return AssumptionModel.from_metadata(None)
    return AssumptionModel.from_metadata((metadata.get("assumptions") or {}).get("actuarial_assumptions"))


def read_frame(path: Path, columns: Optional[List[str]] = None) -> pd.DataFrame:
    """
    Read one bundle member, parquet preferred with a CSV fallback.

    Parameters
    ----------
    path : pathlib.Path
        Bundle member path (``.parquet`` or ``.csv``).
    columns : list of str, optional
        Column subset to read, where the format supports it.

    Returns
    -------
    pandas.DataFrame
    """
    if path.suffix == ".parquet":
        if columns is not None:
            try:
                return pd.read_parquet(path, columns=columns)
            except (KeyError, ValueError):
                pass  # optional column subsets vary by benefit; fall back to a full read
        return pd.read_parquet(path)

    df = pd.read_csv(path)
    if columns is not None:
        df = df[[c for c in columns if c in df.columns]]
    return df


def benchmark_long(df: pd.DataFrame, benefit: str) -> pd.DataFrame:
    """
    Melt a wide benchmark table to long form.

    The generator writes one column per study year (``{prefix}_{year}``) plus an
    all-year mean column, and the year set depends on the run's study window, so the
    year columns are detected rather than assumed.

    Parameters
    ----------
    df : pandas.DataFrame
        Raw benchmark frame with Age, Gender and ``{prefix}_{year}`` columns.
    benefit : str
        Benefit key, used to find the rate prefix.

    Returns
    -------
    pandas.DataFrame
        Columns Benefit, Age, Gender, Year, RatePer1000, RatePer1000Mean.
    """
    prefix = BENCHMARK_PREFIX.get(benefit, "")
    year_cols = [c for c in df.columns if c.startswith(prefix + "_") and c.rsplit("_", 1)[-1].isdigit()]
    if not year_cols:
        logger.warning(f"No yearly benchmark columns matched prefix {prefix!r}")
        return pd.DataFrame(columns=["Benefit", "Age", "Gender", "Year", "RatePer1000", "RatePer1000Mean"])

    mean_col = prefix if prefix in df.columns else None
    id_vars = [c for c in ("Age", "Gender") if c in df.columns]

    out = df.melt(
        id_vars=id_vars,
        value_vars=year_cols,
        var_name="_col",
        value_name="RatePer1000",
    )
    out["Year"] = out["_col"].str.rsplit("_", n=1).str[-1].astype(int)
    out = out.drop(columns=["_col"])
    if mean_col is not None:
        means = df[id_vars + [mean_col]].rename(columns={mean_col: "RatePer1000Mean"})
        out = out.merge(means, on=id_vars, how="left")
    else:
        out["RatePer1000Mean"] = out["RatePer1000"]
    out.insert(0, "Benefit", benefit)
    cols = [c for c in ("Benefit", "Age", "Gender", "Year", "RatePer1000", "RatePer1000Mean") if c in out.columns]
    return out[cols]


def load_bundle(
    bundle_dir: str,
    benefits: Tuple[str, ...],
    study_start: str,
    study_end: str,
    fingerprint: Optional[str] = None,
) -> Dict[str, pd.DataFrame]:
    """
    Memoised in-process by ``pipeline.helpers._memo`` — no Streamlit runtime needed.
    The value is shared by reference, so callers treat it as read-only, exactly as
    when ``st.cache_resource`` was doing this job.
    """
    return _memo.remember(
        "load_bundle",
        lambda: _uncached_load_bundle(bundle_dir, benefits, study_start, study_end, fingerprint),
        bundle_dir, benefits, study_start, study_end, fingerprint,
    )


def _uncached_load_bundle(
    bundle_dir: str,
    benefits: Tuple[str, ...],
    study_start: str,
    study_end: str,
    fingerprint: Optional[str] = None,
) -> Dict[str, pd.DataFrame]:
    """
    Read and canonicalise every frame in a bundle.

    Memoised by ``pipeline.helpers._memo`` so the frames are returned by reference —
    a 250k-row exposure table is never re-pickled on each rerun. The fingerprint is
    part of the key so a regenerated bundle cannot be silently mistaken for the old
    one. Callers must treat the returned frames as read-only.

    Parameters
    ----------
    bundle_dir : str
        Absolute path to the bundle directory.
    benefits : tuple of str
        Benefits to load.
    study_start, study_end : str
        ISO dates recorded in metadata, returned unchanged for downstream keys.
    fingerprint : str, optional
        Generator assumptions fingerprint.

    Returns
    -------
    dict
        ``exposure_raw``, ``claims_raw__<B>``, ``benchmark_long__<B>`` and
        ``bundle_study`` (a dict of the study window).
    """
    bundle = Path(bundle_dir)
    out: Dict[str, pd.DataFrame] = {}

    exposure_path = _frame_path(bundle, EXPOSURE_FILE)
    if exposure_path is None:
        raise FileNotFoundError(f"No exposure frame found in {bundle}")
    out["exposure_raw"] = to_canonical(read_frame(exposure_path), kind="exposure")

    for benefit in benefits:
        claims_path = _frame_path(bundle, CLAIMS_FILE[benefit])
        if claims_path is None:
            logger.warning(f"Claims for {benefit} vanished; skipping")
            continue
        out[f"claims_raw__{benefit}"] = to_canonical(read_frame(claims_path), kind="claims", benefit=benefit)

        bench_path = None
        for name in (benefit, benefit.lower(), benefit.upper()):
            bench_path = _frame_path(bundle / "benchmarks", name)
            if bench_path is not None:
                break
        if bench_path is None:
            logger.warning(f"Benchmark for {benefit} not found; A/E will be unavailable")
            continue
        out[f"benchmark_long__{benefit}"] = benchmark_long(read_frame(bench_path), benefit)

    logger.info(
        f"Loaded bundle {bundle.name} fingerprint={fingerprint} "
        f"benefits={list(benefits)} exposure={len(out['exposure_raw']):,}"
    )
    return out


def repo_relative(path: Optional[Path]) -> str:
    """Display a path relative to the repo when possible, else absolutely."""
    if path is None:
        return ""
    try:
        return str(path.resolve().relative_to(repo_root()))
    except ValueError:
        return str(path)
