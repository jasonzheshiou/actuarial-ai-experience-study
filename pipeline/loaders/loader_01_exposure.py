"""
loader_01_exposure.py — Load the policy-level exposure frame.

Input :  <bundle>/exposure.parquet
Output: exposure_raw (one row per policy, canonical column names)
"""

#: What the loading bar says while this step runs. The file name means nothing to
#: anyone reading the screen, so each step says for itself what it is doing.
STEP = "Reading policy exposure"

from typing import Dict, Optional

import pandas as pd

from pipeline.helpers._bundle import current_frames
from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)


def load(_data_store: Optional[Dict] = None) -> dict:
    """
    Read the bundle's exposure frame.

    Parameters
    ----------
    _data_store : dict, optional
        Unused; the bundle is resolved from configuration.

    Returns
    -------
    dict
        {"exposure_raw": DataFrame}. Frames come from a cached loader shared by all
        bundle loaders, so this does no extra I/O after the first call.
    """
    frames = current_frames()
    exposure: pd.DataFrame = frames.get("exposure_raw", pd.DataFrame())
    logger.info(f"Loaded {len(exposure):,} policy records")
    return {"exposure_raw": exposure}
