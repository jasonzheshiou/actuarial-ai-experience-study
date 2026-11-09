"""
loader_02_claims.py — Load one claims frame per benefit.

Input :  <bundle>/{death,ci,tpd,ip}_claims.parquet
Output: claims_raw__Death, claims_raw__CI, claims_raw__TPD, claims_raw__IP
"""

#: What the loading bar says while this step runs. The file name means nothing to
#: anyone reading the screen, so each step says for itself what it is doing.
STEP = "Reading the claim files"

from typing import Dict, Optional

from pipeline.helpers._bundle import current_frames
from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)


def load(_data_store: Optional[Dict] = None) -> dict:
    """
    Read the claims frames for every benefit present in the bundle.

    Parameters
    ----------
    _data_store : dict, optional
        Unused; the bundle is resolved from configuration.

    Returns
    -------
    dict
        One ``claims_raw__<Benefit>`` entry per available benefit. Column sets
        genuinely differ between benefits (Death has no diagnosis, CI and Death have
        no waiting or benefit period, only IP can terminate), so each benefit keeps
        its own frame rather than a merged one full of nulls.
    """
    frames = current_frames()
    out: Dict[str, object] = {}
    for key, df in frames.items():
        if not key.startswith("claims_raw__"):
            continue
        out[key] = df
        logger.info(f"Loaded {len(df):,} {key.removeprefix('claims_raw__')} claims")
    if not out:
        logger.warning("No claims frames found in bundle")
    return out
