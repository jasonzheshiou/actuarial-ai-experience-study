"""
loader_03_benchmarks.py — Load per-benefit industry benchmark tables.

Input :  <bundle>/benchmarks/{Death,CI,TPD,IP}.parquet
Output: benchmark_long__Death, benchmark_long__CI, benchmark_long__TPD, benchmark_long__IP
"""

#: What the loading bar says while this step runs. The file name means nothing to
#: anyone reading the screen, so each step says for itself what it is doing.
STEP = "Reading the benchmark tables"

from typing import Dict, Optional

from pipeline.helpers._bundle import current_frames
from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)


def load(_data_store: Optional[Dict] = None) -> dict:
    """
    Read industry expected rates, melted to long form.

    Parameters
    ----------
    _data_store : dict, optional
        Unused; the bundle is resolved from configuration.

    Returns
    -------
    dict
        One ``benchmark_long__<Benefit>`` entry per available benefit, with columns
        Benefit, Age, Gender, Year, RatePer1000 and RatePer1000Mean. These are the
        expected side of every A/E ratio; the previous single TPD CSV made the join
        unmatchable, which is what left A/E self-referential.
    """
    frames = current_frames()
    out: Dict[str, object] = {}
    for key, df in frames.items():
        if not key.startswith("benchmark_long__"):
            continue
        out[key] = df
        logger.info(f"Loaded {len(df):,} {key.removeprefix('benchmark_long__')} benchmark rows")
    if not out:
        logger.warning("No benchmark frames found in bundle — A/E will be unavailable")
    return out
