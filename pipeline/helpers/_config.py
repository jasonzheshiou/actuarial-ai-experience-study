"""
_config.py — Runtime configuration: where to find a generator bundle.

The dashboard reads a life-insurance experience generator bundle in place; it never
copies files and never imports the generator. The bundle directory resolves in this
order:

1. ``DASHBOARD_BUNDLE_DIR`` environment variable
2. ``[data] bundle_dir`` in ``config.toml`` at the repo root
3. the user's saved pick in ``.dashboard_state.json`` (set from the sidebar)
4. unset — the app shows the data-source setup screen

Used by:
- _bundle.py (bundle discovery and loading)
- _data_source.py (path picker UI and readiness gate)
"""

import json
import os
import tomllib
from pathlib import Path
from typing import Dict, List, Optional

from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

SCRIPT_DIR = Path(__file__).parent.parent.parent
CONFIG_PATH = SCRIPT_DIR / "config.toml"
STATE_PATH = SCRIPT_DIR / ".dashboard_state.json"
BUNDLE_ENV_VAR = "DASHBOARD_BUNDLE_DIR"

# Markers that make a directory recognisable as a generator bundle.
BUNDLE_MARKERS = ("metadata.json", "exposure.parquet", "exposure.csv")


def repo_root() -> Path:
    """Absolute path to the dashboard repository root."""
    return SCRIPT_DIR


def resolve_path(raw: str | os.PathLike[str]) -> Path:
    """
    Expand a user-supplied path into an absolute, resolved Path.

    Handles ``~``, environment variables, and a trailing ``/`` on a file path.

    Parameters
    ----------
    raw : str or Path
        Input path in any of the forms a user might type.

    Returns
    -------
    pathlib.Path
    """
    text = str(raw).strip().strip("'\"")
    if not text:
        return Path()
    expanded = os.path.expandvars(os.path.expanduser(text))
    path = Path(expanded)
    try:
        return path.resolve(strict=False)
    except OSError:
        return path


def read_config_toml() -> Dict:
    """
    Parse the repo-root config.toml.

    Returns
    -------
    dict
        Parsed config, or empty dict when the file is absent or unreadable.
    """
    if not CONFIG_PATH.exists():
        return {}
    try:
        with open(CONFIG_PATH, "rb") as fh:
            return tomllib.load(fh)
    except Exception as e:
        logger.error(f"Failed to read {CONFIG_PATH}: {e}", exc_info=True)
        return {}


def show_lapse() -> bool:
    """
    Whether termination (lapse) is presented anywhere in the dashboard.

    Off by default, and off is the honest setting while the bundle carries no assumed
    lapse basis: the lapse screen has no A/E to show, the lapse detector can only report
    movement without a benchmark to judge it against, and neither belongs beside views
    that do. Nothing is deleted by turning it off — set ``show_lapse = true`` under
    ``[features]`` in config.toml and the screen, the detector and the fact-sheet line
    return exactly as they were.

    Returns
    -------
    bool
    """
    section = read_config_toml().get("features") or {}
    return bool(section.get("show_lapse", False))


def _read_state() -> Dict:
    """Read the small persisted UI-state file, or {} when unavailable."""
    if not STATE_PATH.exists():
        return {}
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.error(f"Failed to read {STATE_PATH}: {e}", exc_info=True)
        return {}


def save_state(**updates) -> Dict:
    """
    Merge values into the persisted UI-state file.

    Parameters
    ----------
    **updates
        Key/value pairs to persist (currently ``bundle_dir``).

    Returns
    -------
    dict
        The state after merging.
    """
    state = _read_state()
    state.update(updates)
    try:
        with open(STATE_PATH, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2, sort_keys=True)
    except Exception as e:
        logger.error(f"Failed to write {STATE_PATH}: {e}", exc_info=True)
    return state


def bundle_dir() -> Optional[Path]:
    """
    Resolve the configured bundle directory.

    Returns
    -------
    pathlib.Path or None
        An existing directory containing bundle markers, else None. Note the path is
        returned whether or not it exists so callers can report why it was rejected.
    """
    raw: Optional[str] = os.environ.get(BUNDLE_ENV_VAR)
    source = f"env {BUNDLE_ENV_VAR}"

    if not raw:
        raw = str(read_config_toml().get("data", {}).get("bundle_dir", "")).strip()
        source = str(CONFIG_PATH)

    if not raw or raw.lower() in ("none", "auto"):
        raw = str(_read_state().get("bundle_dir", "")).strip()
        source = str(STATE_PATH)

    if not raw:
        logger.info("No bundle directory configured")
        return None

    path = resolve_path(raw)
    if not path.is_dir():
        logger.warning(f"Configured bundle dir from {source} is not a directory: {path}")
        return None
    return path


def looks_like_bundle(path: Path) -> bool:
    """
    Cheap check for a generator bundle directory.

    Parameters
    ----------
    path : pathlib.Path

    Returns
    -------
    bool
    """
    if not path.is_dir():
        return False
    return any((path / marker).exists() for marker in BUNDLE_MARKERS)


def search_roots() -> List[Path]:
    """
    Directories worth scanning when looking for bundles.

    Covers the dashboard's own data area and the sibling generator project's
    conventional output locations.

    Returns
    -------
    list of pathlib.Path
        Existing directories only.
    """
    candidates = [
        SCRIPT_DIR / "data",
        SCRIPT_DIR.parent / "Life_insurance_data_generator_new" / "data",
        SCRIPT_DIR.parent / "Life_insurance_data_generator_new" / "artifacts",
        Path.home() / "Downloads",
    ]
    roots = [c for c in candidates if c.is_dir()]
    extra = str(read_config_toml().get("data", {}).get("search_roots", "")).strip()
    if extra:
        roots.extend(resolve_path(p) for p in extra.split(os.pathsep) if p.strip())
    return [r for r in roots if r.is_dir()]
