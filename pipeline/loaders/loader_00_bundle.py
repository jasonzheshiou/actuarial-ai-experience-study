"""
loader_00_bundle.py — Resolve and describe the generator bundle.

Input :  configured bundle directory (DASHBOARD_BUNDLE_DIR, config.toml, or newest discovered)
Output: bundle_dir, bundle_meta, benefits_available, study_period
"""

#: What the loading bar says while this step runs. The file name means nothing to
#: anyone reading the screen, so each step says for itself what it is doing.
STEP = "Checking the bundle"

from pathlib import Path
from typing import Dict, Optional

from pipeline.helpers._bundle import current_bundle
from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)


def load(_data_store: Optional[Dict] = None) -> dict:
    """
    Inspect the current bundle without loading any rows.

    Parameters
    ----------
    _data_store : dict, optional
        Accepted for pipeline-contract symmetry; resolution comes from config.

    Returns
    -------
    dict
        bundle_dir, bundle_meta, benefits_available and study_period. Values are
        empty-but-correct types when the bundle is unusable so downstream code can
        branch on ``bundle_meta["ready"]`` rather than catching exceptions.
    """
    status = current_bundle()

    meta = {
        "ready": status.ready,
        "errors": list(status.errors),
        "path": str(status.bundle_dir) if status.bundle_dir else "",
        "name": status.bundle_dir.name if status.bundle_dir else "",
        "summary": status.summary,
        "benefits": list(status.benefits),
        "row_counts": dict(status.row_counts),
        "seed": status.seed,
        "fingerprint": status.fingerprint,
        "study_start": str(status.study_start),
        "study_end": str(status.study_end),
        "n_policies": status.n_policies,
        "targets": dict(status.targets),
        "controls": dict(status.controls),
        "expected_basis": status.expected_basis,
        "recovery_curves": status.recovery_curves,
    }

    if not status.ready:
        logger.warning(f"Bundle unusable: {status.errors}")
        return {
            "bundle_dir": Path(),
            "bundle_meta": meta,
            "benefits_available": (),
            "study_period": (None, None),
        }

    return {
        "bundle_dir": status.bundle_dir,
        "bundle_meta": meta,
        "benefits_available": tuple(status.benefits),
        "study_period": (status.study_start, status.study_end),
    }
