"""
The lapse switch.

Termination (lapse) is computed and kept, but not presented while the bundle carries no
assumed lapse basis. These tests pin the two directions of that decision: with the flag
off, no surface mentions lapse; with it on, every surface gets it back and the detector
still works. A hidden thing that is never exercised is a deleted thing with extra steps,
so the flag being tested in both positions is the point of the file.
"""

import importlib
import sys

import pytest

sys.path.insert(0, ".")

from pipeline.helpers import _config


@pytest.fixture
def flag(monkeypatch):
    """Set [features] show_lapse without touching anyone's config.toml."""
    def set_to(value):
        monkeypatch.setattr(_config, "read_config_toml",
                            lambda: {"features": {"show_lapse": bool(value)}})
        return _config.show_lapse()
    return set_to


def test_lapse_detector_follows_the_flag(flag):
    from pipeline.insights.stats import _engine

    assert flag(False) is False
    ids = [getattr(m, "DETECTOR_ID", "") for m in _engine.detectors()]
    assert "lapse" not in ids
    assert len(ids) >= 10, "hiding one detector must not empty the screen"

    assert flag(True) is True
    ids = [getattr(m, "DETECTOR_ID", "") for m in _engine.detectors()]
    assert "lapse" in ids


def test_the_lapse_detector_is_parked_not_removed():
    """Renaming or deleting the file would be the same as deleting it. It must import."""
    module = importlib.import_module("pipeline.insights.stats.d90_lapse")
    assert module.DETECTOR_ID == "lapse"
    assert callable(getattr(module, "detect", None)), "a parked detector must still be runnable"


def test_the_termination_screen_hides_itself_and_comes_back(flag):
    module = importlib.import_module("pipeline.slides.slide_02_termination")

    flag(False)
    hidden = importlib.reload(module)
    try:
        assert hidden.HIDDEN is True
        assert callable(hidden.render)
    finally:
        flag(True)
        shown = importlib.reload(module)
        assert shown.HIDDEN is False


@pytest.fixture(scope="module")
def store() -> dict:
    """A store like the app builds: every transform applied once, including lapse."""
    pytest.importorskip("pandas")
    from pipeline.helpers._bundle import current_bundle
    status = current_bundle()
    if not status.ready:
        pytest.skip("no generated bundle configured")
    built = {
        "bundle_meta": {
            "ready": True,
            "fingerprint": str(status.fingerprint),
            "study_start": str(status.study_start),
            "study_end": str(status.study_end),
        },
        "bundle_dir": status.bundle_dir,
        "benefits_available": tuple(status.benefits),
    }
    from pipeline.transforms import (
        transform_00_ae, transform_01_termination, transform_02_recovery,
        transform_03_assumption,
    )
    for transform in (transform_00_ae, transform_01_termination,
                      transform_02_recovery, transform_03_assumption):
        built.update(transform.compute(built))
    return built


def test_the_fact_sheet_stops_offering_lapse_to_the_analysts(flag, store):
    """
    The analysts are handed a fact sheet of line-id'd facts. With lapse out of scope the
    sheet must not carry a LAPSE line: a line about the missing lapse basis invites
    commentary on the very thing the dashboard has decided not to show. Checked on a real
    fact sheet, not on a copy of the gate — a test that re-implements the rule proves
    nothing about it.
    """
    from pipeline.helpers._cache import AnalysisConfig
    from pipeline.insights import _ledger

    cfg = AnalysisConfig.from_store(store)
    for value, expected in ((False, False), (True, True)):
        flag(value)
        sheet = _ledger.build(store, "All", "No factor", cfg).text
        assert ("LAPSE" in sheet) is expected, f"show_lapse={value}"


def test_no_lapse_findings_reach_the_screen(flag, store):
    """Off means nowhere: not the screen, so not the fact sheet, so not the report."""
    from pipeline.insights.stats import run_all
    from pipeline.slides.slide_05_statistical_screen._trigger import build_context

    flag(False)
    report = run_all(build_context(store))
    assert "lapse" not in {f.detector for f in report.findings}
    assert "lapse" not in set(report.detector_run)
    assert len(report.detector_run) >= 10


def test_lapse_counts_are_still_computed_when_nobody_looks():
    """
    Hiding the presentation must not stop the numbers being derived: the transforms still
    produce the lapse frames, because that is what makes the screen improvable later and
    what tests/test_oracle_parity.py checks against the exposure file.
    """
    import inspect

    import pipeline.transforms.transform_01_termination as t

    source = inspect.getsource(t)
    assert "HIDDEN" not in source and "show_lapse" not in source
