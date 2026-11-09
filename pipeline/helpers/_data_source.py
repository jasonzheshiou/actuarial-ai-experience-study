"""
_data_source.py — Generator bundle detection and the bundle-path picker UI.

The dashboard reads a life-insurance experience generator bundle in place: it never
copies files, converts formats, or generates data itself. This module resolves which
bundle to use, validates it, and renders the setup screen when it is missing.

Used by:
- app.py (readiness gate and setup screen)
- loaders (via _bundle.current_bundle)
"""

from pathlib import Path
from typing import Optional

import streamlit as st

from pipeline.helpers._benefit import LABELS
from pipeline.helpers._bundle import BundleStatus, discover_bundles, inspect_bundle, repo_relative
from pipeline.helpers._config import (
    BUNDLE_ENV_VAR,
    STATE_PATH,
    bundle_dir,
    save_state,
)
from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

_INPUT_KEY = "bundle_path_input"
_PICK_KEY = "bundle_pick"


def check_bundle_ready(override: Optional[str] = None) -> BundleStatus:
    """
    Inspect the bundle the dashboard should use.

    Parameters
    ----------
    override : str, optional
        A path typed into the picker, taking priority over configuration.

    Returns
    -------
    BundleStatus
        Ready flag, human-readable errors, available benefits and provenance.
    """
    if override and override.strip():
        return inspect_bundle(override)
    configured = bundle_dir()
    if configured is not None:
        return inspect_bundle(configured)

    cached = st.session_state.get("bundle_status")
    if isinstance(cached, BundleStatus) and cached.ready:
        return cached

    found = discover_bundles()
    status = inspect_bundle(found[0]) if found else BundleStatus(
        errors=["No bundle configured, and none discovered in the usual output locations."]
    )
    st.session_state["bundle_status"] = status
    return status


def _render_validation(status: BundleStatus) -> None:
    """Show per-member file checks, row counts and run provenance."""
    if not status.ready:
        for err in status.errors:
            st.error(err)
        return

    with st.expander("📋 Bundle contents", expanded=False):
        st.caption(f"Path: `{status.bundle_dir}`")

        for name, path in sorted(status.paths.items()):
            rows = status.row_counts.get(name)
            suffix = f" — {rows:,} rows" if rows else ""
            st.caption(f"✅ `{repo_relative(Path(path))}`{suffix}")

        for benefit in status.benefits:
            st.caption(f"✅ `{benefit}` — {LABELS.get(benefit, benefit)}")

        st.divider()
        st.caption(
            f"**Study period** {status.study_start} → {status.study_end}\n\n"
            f"**Policies** {status.n_policies or 'unknown'} · "
            f"**seed** {status.seed if status.seed is not None else 'unknown'} · "
            f"**fingerprint** `{status.fingerprint or 'unknown'}`\n\n"
            f"**Expected basis** {status.expected_basis or 'unknown'}"
        )

        controls = {k: v for k, v in (status.controls or {}).items() if v}
        if controls:
            st.caption("**Applied controls:** " + ", ".join(
                f"{name} ({len(items)})" for name, items in controls.items()
            ))
        else:
            st.caption(
                "⚠️ **No drift, shocks or volatility applied.** Overall A/E will sit "
                "near 1.0 by construction — read the pattern across cells, not the total."
            )

        if status.errors:
            for err in status.errors:
                st.warning(err)


def render_data_source_ui(auto_generate: bool = False) -> bool:
    """
    Render the bundle setup screen.

    Parameters
    ----------
    auto_generate : bool
        Accepted for call-site compatibility and ignored. The dashboard no longer
        generates data; the generator project owns that step.

    Returns
    -------
    bool
        True when a usable bundle was selected, so the caller can rerun.
    """
    st.header("📂 Generator Bundle")
    st.info(
        "This dashboard reads a **life-insurance experience generator bundle in place** "
        "— it does not copy, convert or generate data.\n\n"
        f"A bundle directory contains `exposure.parquet`, "
        f"`{{death,ci,tpd,ip}}_claims.parquet`, `benchmarks/` and `metadata.json`.\n\n"
        f"Configure it permanently with `{BUNDLE_ENV_VAR}` or `[data] bundle_dir` in "
        f"`{STATE_PATH.name}`'s companion `config.toml`."
    )

    candidates = discover_bundles()
    changed = False

    if candidates:
        labels = {str(p): f"{repo_relative(p)}  ·  {p.name}" for p in candidates}
        current = str(bundle_dir() or candidates[0])
        choice = st.selectbox(
            "Recent bundles",
            options=list(labels),
            format_func=lambda p: labels.get(p, p),
            index=list(labels).index(current) if current in labels else 0,
            key=_PICK_KEY,
        )
        if choice and choice != str(bundle_dir() or ""):
            save_state(bundle_dir=choice)
            st.session_state[_INPUT_KEY] = choice
            st.rerun()

    typed = st.text_input(
        "Or enter a bundle directory",
        value=st.session_state.get(_INPUT_KEY, str(bundle_dir() or "")),
        key=_INPUT_KEY + "_widget",
        placeholder="/path/to/bundle or /path/to/output/base",
    )
    if typed:
        status = inspect_bundle(typed)
        if status.ready:
            if status.bundle_dir and str(status.bundle_dir) != str(bundle_dir() or ""):
                save_state(bundle_dir=str(status.bundle_dir))
                changed = True
            st.success(f"✅ {status.summary}")
            _render_validation(status)
        else:
            st.error("❌ That directory is not a usable bundle.")
            for err in status.errors:
                st.caption(f"· {err}")

    status = check_bundle_ready(typed)
    if status.ready:
        _render_validation(status)
        if st.button("🔄 Use this bundle", type="primary"):
            st.rerun()
        return changed or True

    if not typed and not candidates:
        st.warning("Nothing discovered yet. Enter the path to a generated bundle above.")
    return False
