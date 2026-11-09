"""
app.py — Experience Investigation Dashboard.

Reads a generated life-insurance experience bundle in place and shows Actual/Expected
experience by year, re-cut by whichever factor the user picks, plus termination (lapse)
experience by year.

Pipeline contract, inherited from the sibling combined_dashboard:

- loaders attach frames and bundle metadata to a shared ``data_store`` dict;
- transforms turn those into the aggregate tables the slides read;
- slides only slice, order and format what a transform produced;
- each module re-runs only when its own declared config subset or the bundle changes,
  so switching slide, tab or benefit costs no recomputation.

Launch with ``streamlit run app.py``. The bundle is found via DASHBOARD_BUNDLE_DIR,
config.toml, or the path picked in the sidebar.
"""

import importlib
import inspect
import sys
import traceback
from datetime import date
from pathlib import Path

import plotly.io as pio
import streamlit as st

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from pipeline.helpers._benefit import ALL  # noqa: E402
from pipeline.helpers._cache import (  # noqa: E402
    DEFAULTS,
    NUMERATOR_BASES,
    NUMERATOR_HELP,
    NUMERATOR_LABELS,
    AnalysisConfig,
    run_key,
)
from pipeline.helpers._data_source import check_bundle_ready, render_data_source_ui  # noqa: E402
from pipeline.helpers._logging import get_logger  # noqa: E402
from pipeline.helpers import _audit_census  # noqa: E402
from pipeline.insights import _derived  # noqa: E402
from pipeline.helpers._measure import (  # noqa: E402
    FACTOR_NONE,
    bundle_has_recovery,
    factor_options,
    measure_label,
    measure_options,
)

logger = get_logger("app")

st.set_page_config(page_title="Experience Investigation", page_icon="📉", layout="wide")

# Chart paper follows the theme in .streamlit/config.toml, so plots do not sit as dark
# cards on a white page (or the reverse). This covers both plotly.express and bare
# graph_objects figures.
pio.defaults.template = "plotly_white"

# ---------------------------------------------------------------------------
# Bundle resolution
# ---------------------------------------------------------------------------
_bundle_status = check_bundle_ready()
# Keyed off the bundle loaded NOW, not one still sitting in the store: comparing the
# store's own fingerprint against itself would let a swapped bundle keep its predecessor's
# frames.
st.session_state["_bundle_fingerprint"] = str(
    _bundle_status.fingerprint or _bundle_status.bundle_dir or ""
)

# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
# Analysis-config keys are NOT pre-seeded: Streamlit warns when a widget supplies a
# default for a key that already exists, so the widgets own those values and readers
# fall back to DEFAULTS via AnalysisConfig.from_store.
#
# The two selection controls (measure, factor) ARE seeded, and validated against the
# lines this bundle actually offers, so the sidebar box and the pages can never disagree.
# Left to per-widget `index=` defaults, a session still holding an older value would show
# one line in the box while rendering another.
st.session_state.setdefault("data_store", {})
st.session_state.setdefault("_pipeline_errors", [])
st.session_state.setdefault("_current_slide", None)
st.session_state.setdefault("_current_tab", 0)

# The scope control was renamed from benefit_scope to measure_scope. Drop the old key so
# a lingering value can never be read as a live selection.
st.session_state.pop("benefit_scope", None)

_MEASURE_OPTIONS = measure_options(
    tuple(_bundle_status.benefits), bundle_has_recovery(_bundle_status)
) + [ALL]
_FACTOR_OPTIONS = factor_options(bundle_has_recovery(_bundle_status))
_SCALE_FACTORS = (100, 1000, 10000)

if st.session_state.get("measure_scope") not in _MEASURE_OPTIONS:
    st.session_state["measure_scope"] = ALL
if st.session_state.get("factor_scope") not in _FACTOR_OPTIONS:
    st.session_state["factor_scope"] = FACTOR_NONE
# The rate-basis select box would otherwise open on its first option (100) while every
# transform defaulted to 1,000, so the axis and the numbers disagreed on the first render.
if st.session_state.get("scale_factor") not in _SCALE_FACTORS:
    st.session_state["scale_factor"] = DEFAULTS["scale_factor"]


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------
def _discover_modules(folder: str, base_module: str) -> dict:
    """
    Import every public module in ``folder``, keyed by module stem.

    Two shapes are recognised, so a step may be a single file or a whole folder:

    * ``name.py`` — the original flat form;
    * ``name/__init__.py`` — a *package* step, for a step that needs internal
      modularity of its own. The package's ``__init__`` carries the same contract
      attributes the flat module would have carried, and its internals stay private
      to it, so deleting the folder removes exactly one step and nothing else.

    Underscore-prefixed names are private in either form and are skipped, which is
    what keeps ``slides/_rate_common.py`` and a package's ``_internal/`` out of the
    registry. Import failure is recorded per step rather than raised, so one broken
    step cannot take the dashboard down.
    """
    modules = {}
    found = []
    for path in sorted((SCRIPT_DIR / folder).glob("*.py")):
        if not path.stem.startswith("_"):
            found.append(path.stem)
    for path in sorted((SCRIPT_DIR / folder).iterdir()):
        if path.is_dir() and not path.name.startswith("_") and (path / "__init__.py").exists():
            found.append(path.name)

    for stem in sorted(found):
        try:
            modules[stem] = importlib.import_module(f"{base_module}.{stem}")
        except Exception as exc:
            st.session_state._pipeline_errors.append(f"{stem}: import failed: {exc}")
            logger.error(f"Failed to import {stem}: {exc}", exc_info=True)
    return modules


_LOADERS = _discover_modules("pipeline/loaders", "pipeline.loaders")
_TRANSFORMS = _discover_modules("pipeline/transforms", "pipeline.transforms")
_SLIDES = _discover_modules("pipeline/slides", "pipeline.slides")
#: Pipeline steps by name, so a progress line can ask the step itself what it is doing.
_ALL_STEPS = {**_LOADERS, **_TRANSFORMS}
# The filename prefix only fixes import order; ORDER is what the nav shows. A slide can
# declare ``HIDDEN = True`` to stay out of the nav while it is being improved: it is still
# imported, so a broken hidden slide still shows up as a broken import rather than as a
# silent absence.
_SLIDE_NAMES = sorted(
    (name for name in _SLIDES if not getattr(_SLIDES[name], "HIDDEN", False)),
    key=lambda name: (getattr(_SLIDES[name], "ORDER", 999), name),
)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
def run_pipeline() -> None:
    """
    Execute loaders then transforms, re-running only what changed.

    A module's identity is its name plus the bundle fingerprint plus its own declared
    ``CONFIG_DEPS`` slice of the analysis config. A new bundle clears the store, since
    frames from the old one would otherwise linger; a slider move invalidates only the
    modules that declared that field.

    The config is resolved *after* the loaders have run, because the study window falls
    back to ``bundle_meta``. Resolving it first would see an empty window on the very
    first pass and a populated one on the second, giving every transform two keys and
    forcing a pointless recompute of the whole pipeline on the next interaction.
    """
    store = st.session_state.data_store
    for key, fallback in DEFAULTS.items():
        store[key] = st.session_state.get(key, fallback)

    fingerprint = str(st.session_state.get("_bundle_fingerprint") or "")
    _audit_census.stamp(store, fingerprint=fingerprint, sig="")

    done = st.session_state.get("_pipeline_done")
    if not isinstance(done, dict):
        done = {"fingerprint": fingerprint, "keys": set()}
        st.session_state._pipeline_done = done
    if done.get("fingerprint") != fingerprint:
        done["fingerprint"] = fingerprint
        done["keys"] = set()
        store.clear()
        st.session_state._pipeline_errors = []
        for key, fallback in DEFAULTS.items():
            store[key] = st.session_state.get(key, fallback)

    # --- the derived store: same bundle, same window, same code → no recompute ---------
    # The key is the bundle's bytes, the analysis configuration, the code that does the
    # arithmetic and the libraries it ran on. Nothing is updated in there, only added, so a
    # retrieved set of frames cannot be a stale picture of different inputs: if the key
    # matches, the inputs were the same. The bundle's own fingerprint is not trusted alone
    # because it is written by the generator and does not move when a parquet file is
    # replaced under it.
    frames_id = _frames_identity_for(store, fingerprint)
    # A working is only usable as a whole. Frames without the rest of the store — the bundle
    # directory, what the bundle said about itself, and the census of which files were read
    # for them — would give a screen whose audit trail cannot name a source, so such a row is
    # treated as not stored: this pass computes, and writes the complete working.
    if frames_id and not done["keys"] and _derived.usable(frames_id):
        retrieved = _derived.load_frames(frames_id)
        if retrieved:
            # The frames are the expensive part, but a working is not only frames: which
            # benefits the bundle carries, where it lives, whether recovery data was found
            # and the census of what was read all belong to it. Restoring the frames and
            # leaving those out would give a half-built view.
            store.update(_derived.load_scalars(frames_id))
            store.update(retrieved)
            cfg_now = AnalysisConfig.from_store(store)
            done["keys"] = {run_key(name, fingerprint, ()) for name in _LOADERS}
            done["keys"] |= {
                run_key(name, fingerprint, cfg_now.view(getattr(mod, "CONFIG_DEPS", ())))
                for name, mod in _TRANSFORMS.items()
            }
            st.session_state["_derived_retrieved"] = len(retrieved)

    steps = [(name, mod, True) for name, mod in _LOADERS.items()]
    steps += [(name, mod, False) for name, mod in _TRANSFORMS.items()]
    total = max(len(steps), 1)
    # "from cache" used to be the truth; a frame read back out of SQLite is not a browser
    # cache hit, and saying which of the two happened is the point of having a store.
    whence = "from the store" if st.session_state.get("_derived_retrieved") else "from cache"

    with st.spinner("Building the experience pipeline..."):
        bar = st.progress(0.0, text="Starting...")

        for index, (name, mod, _) in enumerate(steps, start=1):
            if not name.startswith("loader_"):
                continue
            func = getattr(mod, "load", None)
            if func is None:
                continue
            key = run_key(name, fingerprint, ())
            if key in done["keys"]:
                _audit_census.note_step(store, name, kind="loader", cached=True)
                bar.progress(index / total, text=f"{_step_label(mod, name)} · {whence}")
                continue
            _run_step(name, func, key, store, done, bar, index, total, kind="loader")

        cfg = AnalysisConfig.from_store(store)
        _audit_census.stamp(store, fingerprint=fingerprint,
                            sig=_audit_census.signature(cfg, fingerprint=fingerprint))

        for index, (name, mod, is_loader) in enumerate(steps, start=1):
            if is_loader:
                continue
            func = getattr(mod, "compute", None)
            if func is None:
                continue
            view = cfg.view(getattr(mod, "CONFIG_DEPS", ()))
            key = run_key(name, fingerprint, view)
            if key in done["keys"]:
                _audit_census.note_step(store, name, kind="transform", cached=True)
                bar.progress(index / total, text=f"{_step_label(mod, name)} · {whence}")
                continue
            _run_step(name, lambda: func(store), key, store, done, bar, index, total)

        retrieved = int(st.session_state.get("_derived_retrieved") or 0)
        bar.progress(1.0, text=f"Ready · {retrieved} frames retrieved from the store"
                     if retrieved else "Ready")

    store["_pipeline_ready"] = True

    # Keep what was just worked out, once, and only a clean pass. A pass with a failed step
    # would otherwise be remembered as a complete picture of the bundle, and the next
    # refresh would show a frame set that never actually built.
    incomplete = not _derived.usable(frames_id)
    if frames_id and not st.session_state._pipeline_errors and incomplete:
        _derived.store_frames(
            frames_id, store,
            bundle_dir=str(getattr(_bundle_status, "bundle_dir", "") or ""),
            fingerprint=fingerprint, config=AnalysisConfig.from_store(store),
            scalars={k: v for k, v in store.items()
                     if not hasattr(v, "shape") and not str(k).startswith("_")
                     and k not in DEFAULTS})


def _source_for(key: str) -> tuple:
    """
    Which file a loaded frame came from, and how many rows that file claims to hold.

    The frame key and the bundle member are two spellings of one thing
    (``claims_raw__Death`` / ``claims__Death``); the counts come from the parquet footers,
    so they are the file's own number rather than the frame's length after any filtering.
    An unmapped key returns empty strings rather than a guess.
    """
    paths = getattr(_bundle_status, "paths", None) or {}
    counts = getattr(_bundle_status, "row_counts", None) or {}
    member = (key.replace("_raw__", "__").replace("_long__", "__")
              .replace("_raw", "").replace("_long", ""))
    return str(paths.get(member) or ""), counts.get(member)


def _frames_identity_for(store: dict, fingerprint: str) -> str:
    """
    Identity of the working this view needs, or ``""`` when the store is not in play.

    Empty is a normal answer: recording switched off, no bundle chosen yet, or the store
    unwritable. Every caller treats it as "compute it", because a derived store that
    cannot be opened must cost time and never correctness.
    """
    if not _derived.enabled():
        return ""
    bundle_dir = str(getattr(_bundle_status, "bundle_dir", "") or store.get("bundle_dir") or "")
    if not bundle_dir:
        return ""
    try:
        return _derived.frames_identity(bundle_dir=bundle_dir, fingerprint=fingerprint,
                                        config=AnalysisConfig.from_store(store))
    except Exception as exc:  # noqa: BLE001 - the store is an optimisation, never a dependency
        logger.warning(f"derived identity unavailable, computing anyway: {exc}")
        return ""


def _step_label(mod, name: str) -> str:
    """
    What the loading bar calls a step.

    Nobody reading a progress bar can use `transform_00_ae`; the module knows what it is
    doing, so it says so with ``STEP``. Anything without one falls back to its own
    description line rather than its file name.
    """
    step = getattr(mod, "STEP", None)
    if step:
        return str(step)
    doc = str(getattr(mod, "__doc__", "") or "").strip().splitlines()
    if doc:
        return doc[0].split(" — ", 1)[-1].rstrip(".").strip() or name
    return name


def _run_step(name: str, func, key: str, store: dict, done: dict, bar, index: int,
              total: int, kind: str = "transform") -> None:
    """
    Run one pipeline step, recording its guard key and capturing failures.

    This is also where the audit trail learns **which module produced which key, in what
    order, and whether this pass recomputed it or served it from cache** — information
    that exists nowhere else, because the caching lives here and the modules themselves
    cannot see it. Recorded here rather than in each module so nothing has to remember to
    report itself, and so a step that fails is recorded as having failed.
    """
    try:
        result = func()
        if isinstance(result, dict):
            store.update(result)
            for published, frame in result.items():
                _audit_census.note_produced(store, published, producer=name, frame=frame)
                if kind == "loader":
                    source, file_rows = _source_for(published)
                    _audit_census.note_read(store, published, frame, source=source,
                                            file_rows=file_rows)
        _audit_census.note_step(store, name, kind=kind,
                                produced=sorted(result) if isinstance(result, dict) else [])
        done["keys"].add(key)
    except Exception as exc:
        _audit_census.note_step(store, name, kind=kind, error=str(exc)[:200])
        st.session_state._pipeline_errors.append(f"{name}: {exc}")
        logger.error(f"Pipeline step {name} failed: {exc}", exc_info=True)
        traceback.print_exc()
    bar.progress(index / total, text=f"\u2713 {_step_label(_ALL_STEPS.get(name, object()), name)}")


def _render_slide_nav() -> None:
    """
    The screen picker, as a function so it can sit where the eye already is.

    It lives under Measure and Factor because those three are the two questions an
    underwriter asks in order — look at *this* line, cut *this* way, now show me the
    screen — and a picker bolted to the bottom of a long sidebar makes you scroll to
    find where you are. When there is no bundle there is nothing to scope, so the caller
    renders it alone instead, and the nav is never missing.
    """
    if not _SLIDE_NAMES:
        return
    current = st.session_state._current_slide
    selected = st.radio(
        "Go to",
        _SLIDE_NAMES,
        index=_SLIDE_NAMES.index(current) if current in _SLIDE_NAMES else 0,
        format_func=lambda name: getattr(_SLIDES[name], "LABEL", name),
    )
    if selected != current:
        st.session_state._current_slide = selected
        st.session_state._current_tab = 0
        st.rerun()


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.title("📉 Experience Investigation")

    if _bundle_status.ready:
        st.success("Generator bundle loaded")
        with st.expander("Bundle details", expanded=False):
            st.code(str(_bundle_status.bundle_dir), language=None)
            st.caption(f"**Policies**: {int(_bundle_status.n_policies or 0):,}")
            for benefit in _bundle_status.benefits:
                rows = int(_bundle_status.row_counts.get(f"claims__{benefit}") or 0)
                st.caption(f"**{benefit} claims**: {rows:,}")
            st.caption(
                f"**Study window**: {_bundle_status.study_start} → {_bundle_status.study_end}\n\n"
                f"**Fingerprint**: `{_bundle_status.fingerprint or 'unknown'}`\n\n"
                f"**Controls injected**: {_bundle_status.controls or 'none'}"
            )
    else:
        st.error("No usable generator bundle")
        for error in _bundle_status.errors[:3]:
            st.caption(f"· {error}")

    if _bundle_status.ready:
        st.divider()
        # Six lines now (four benefits, IP termination, All), too many for a segmented
        # control in a narrow sidebar, so this is a select box. No index is passed: the
        # value is seeded and validated above, so the box always shows what the pages use.
        st.selectbox(
            "Measure",
            options=_MEASURE_OPTIONS,
            format_func=measure_label,
            key="measure_scope",
            help="Applies to every slide. Death, Trauma / CI, TPD and Income Protection "
            "are claim-incidence lines; IP termination measures how fast disabled claimants "
            "return to work against the assumed recovery curves. Switching re-renders "
            "only — every line is always computed.",
        )
        # The two scope controls belong together: which line, then how it is split. Read
        # apart from each other they look like unrelated settings; in use they are one
        # question — A/E of what, cut by what.
        st.selectbox(
            "Factor",
            options=_FACTOR_OPTIONS,
            key="factor_scope",
            help=(
                "Splits the current page by this attribute on every slide. 'No factor' "
                "shows each measure whole. Diagnosis only has an expected side for IP "
                "termination, since that is the one place the assumption is keyed on it."
            ),
        )

        st.divider()
        _render_slide_nav()

        st.divider()
        st.header("Analysis configuration")
        # Every numeric widget below passes its bounds and default by NAME. Passing them
        # positionally is a silent trap: st.slider(label, min, max, value) takes the
        # third positional as the *initial value*, so an intended `step` of 0.01 became a
        # confidence level of 1%, Streamlit raised nothing, and every interval in the app
        # was computed with z = 0.0125. Defaults come from DEFAULTS so the widget cannot
        # drift from the documented default; tests/test_insight_layer.py checks the form.
        st.slider(
            "Confidence level",
            min_value=0.90,
            max_value=0.99,
            value=float(DEFAULTS["confidence_level"]),
            step=0.01,
            key="confidence_level",
            help="Interval level for the A/E confidence band (Byar's Poisson approximation). "
            "Also sets the significance level α = 1 − this, which every statistical screen "
            "test is judged against.",
        )
        st.number_input(
            "Full credibility threshold",
            min_value=1.0,
            max_value=100000.0,
            value=float(DEFAULTS["full_credibility_threshold"]),
            step=50.0,
            key="full_credibility_threshold",
            help="Claim count needed for full credibility. The classical 1082.41 is "
            "(1.96/0.05)²: full credibility to within 5% at 95%.",
        )
        st.number_input(
            "Minimum cohort exposure",
            min_value=0.0,
            max_value=100000.0,
            value=float(DEFAULTS["min_cohort_size"]),
            step=10.0,
            key="min_cohort_size",
            help="Cells below this many person-years are suppressed from charts and tables.",
        )
        st.selectbox(
            "Rate scale factor",
            options=list(_SCALE_FACTORS),
            key="scale_factor",
            help="Rate basis, e.g. 1000 is per 1,000 person-years.",
        )
        st.radio(
            "Claim numerator basis",
            options=list(NUMERATOR_BASES),
            format_func=lambda b: NUMERATOR_LABELS.get(b, b),
            key="numerator_basis",
            help=NUMERATOR_HELP,
        )
        st.subheader("Study window")
        window_min = int(str(_bundle_status.study_start)[:4])
        window_max = int(str(_bundle_status.study_end)[:4])
        # Default to the whole generated span, so the landing view is multi-year and
        # still agrees cell-for-cell with the bundle's own A/E report.
        start_defaults = {} if "study_start" in st.session_state else {"value": date(window_min, 1, 1)}
        end_defaults = {} if "study_end" in st.session_state else {"value": date(window_max, 12, 31)}
        col_from, col_to = st.columns(2)
        col_from.date_input(
            "From",
            min_value=date(window_min, 1, 1),
            max_value=date(window_max, 12, 31),
            key="study_start",
            **start_defaults,
        )
        col_to.date_input(
            "To",
            min_value=date(window_min, 1, 1),
            max_value=date(window_max, 12, 31),
            key="study_end",
            **end_defaults,
        )
        st.caption(
            f"Generated span {window_min}–{window_max}. Narrowing re-prices exposure and "
            "expected claims over the selected years only, so every figure on every page "
            "recomputes — including the overall A/E level."
        )

        st.divider()
        if st.button(
            "Refresh the dashboard",
            help="More than a browser refresh: this throws away everything built in *this "
                 "browser session* — the frames, the calculated statistics and the settings "
                 "above, which return to their defaults — then reads the bundle again from "
                 "disk. Work already done for exactly these inputs is retrieved from "
                 "`records/derived.sqlite3` rather than recomputed, so a bundle that has not "
                 "moved comes back in seconds; anything that has moved — bundle bytes, the "
                 "analysis window, the pipeline code, even the pandas or scipy version — is "
                 "a different question and is rebuilt from scratch, which takes a minute. "
                 "Measure and Factor stay as they are. Nothing is deleted here: older stored "
                 "workings stay until you remove them under Records and Purging, and the "
                 "audit trail is untouched — every run, judgement, question and stored "
                 "report survives.",
        ):
            st.session_state.data_store.clear()
            st.session_state._pipeline_errors.clear()
            st.session_state.pop("_pipeline_done", None)
            st.session_state.pop("_derived_retrieved", None)
            for key in DEFAULTS:
                st.session_state.pop(key, None)
            st.rerun()

    if not _bundle_status.ready:
        # Nothing to scope, so the picker is the only thing worth putting here.
        st.divider()
        _render_slide_nav()


# ---------------------------------------------------------------------------
# Window validation
# ---------------------------------------------------------------------------
# date_input ranges can be inverted by the user; an empty window would otherwise price
# zero exposure and render every A/E as blank rather than as an error.
_window_start = st.session_state.get("study_start")
_window_end = st.session_state.get("study_end")
if _window_start and _window_end and _window_start > _window_end:
    st.error(
        f"Study window is inverted: 'From' ({_window_start}) is after 'To' ({_window_end}). "
        "Set 'From' on or before 'To'."
    )
    st.stop()

# ---------------------------------------------------------------------------
# Data gate
# ---------------------------------------------------------------------------
if not _bundle_status.ready:
    if render_data_source_ui():
        st.rerun()
    st.stop()

run_pipeline()

# ---------------------------------------------------------------------------
# Render the active slide
# ---------------------------------------------------------------------------
# A session can be holding a slide that has since been hidden; fall back rather than
# rendering something the nav does not offer.
if st.session_state._current_slide not in _SLIDE_NAMES:
    st.session_state._current_slide = None
active_name = st.session_state._current_slide or (_SLIDE_NAMES[0] if _SLIDE_NAMES else None)
if active_name is None or active_name not in _SLIDES:
    st.error("No slides found under `pipeline/slides/`.")
    st.stop()

slide = _SLIDES[active_name]
slide_label = getattr(slide, "LABEL", active_name)
slide_tabs = getattr(slide, "TABS", None)


def _safe_render(module, store: dict, tab_index: int = 0) -> None:
    """
    Call ``render``, with or without a tab index, surfacing failures inline.

    Whether a slide takes a tab index is decided by reading its signature. It used to be
    decided by trying the call and catching ``TypeError``, which meant a ``TypeError``
    raised anywhere *inside* a slide was misread as "this slide does not take a tab
    index" and the entire slide was rendered a second time in the same run — so one bad
    widget argument surfaced as "multiple elements with the same ID" and the real error
    was lost. Introspection cannot be confused by an unrelated failure.
    """
    render_func = getattr(module, "render", None)
    if render_func is None:
        st.warning(f"`{active_name}` has no `render` function.")
        return
    try:
        takes_tab_index = "tab_index" in inspect.signature(render_func).parameters
    except (TypeError, ValueError):
        takes_tab_index = False
    try:
        if takes_tab_index:
            render_func(store, tab_index=tab_index)
        else:
            render_func(store)
    except Exception as exc:
        st.error(f"Error rendering slide: {exc}")
        with st.expander("Technical details"):
            st.code(traceback.format_exc())


st.divider()
if slide_tabs:
    tab_index = min(int(st.session_state.get("_current_tab", 0)), len(slide_tabs) - 1)
    choice = st.segmented_control(
        "View",
        options=list(range(len(slide_tabs))),
        format_func=lambda i: slide_tabs[i],
        default=tab_index,
    )
    if choice is not None and choice != tab_index:
        st.session_state._current_tab = choice
    tab_index = choice if choice is not None else tab_index
    st.header(f"{slide_label} — {slide_tabs[tab_index]}")
    st.divider()
    _safe_render(slide, st.session_state.data_store, tab_index=tab_index)
else:
    st.header(slide_label)
    st.divider()
    _safe_render(slide, st.session_state.data_store)

# ---------------------------------------------------------------------------
# Pipeline errors
# ---------------------------------------------------------------------------
if st.session_state._pipeline_errors:
    st.divider()
    with st.expander(f"{len(st.session_state._pipeline_errors)} pipeline warning(s)", expanded=False):
        for error in st.session_state._pipeline_errors:
            st.warning(error)
