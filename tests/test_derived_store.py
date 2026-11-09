"""
test_derived_store.py — the store of worked results, and the removals that stay visible.

The derived store exists because a browser session was too short a memory: computed frames
and calculated screens vanished on refresh and were paid for again. It is keyed on the
inputs rather than updated in place, which makes "stale" impossible — but only if the key
really covers the inputs, and only if retrieval gives back the same objects. Those two
claims are what most of this file tests, with a temporary store so nothing real is touched.

The second half matters just as much: nothing here deletes automatically, and a manual
purge writes its own line into the record before it removes anything. A demo that destroys
evidence without saying so is not a demo, it is a broken archive.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from pipeline.insights import _derived, _records


@pytest.fixture()
def stores(tmp_path, monkeypatch):
    """Point both stores at a temporary folder so the real record is never involved."""
    derived_cfg = _derived.DerivedConfig(enabled=True, path=tmp_path / "derived.sqlite3")
    record_cfg = _records.RecordsConfig(enabled=True, path=tmp_path / "history.sqlite3")
    monkeypatch.setattr(_derived, "load_derived_config", lambda overrides=None: derived_cfg)
    monkeypatch.setattr(_records, "load_records_config", lambda overrides=None: record_cfg)
    _derived._BUNDLE_MEMO.clear()
    _derived._CODE_MEMO.clear()
    _derived._PURGED.clear()
    yield tmp_path
    _derived._BUNDLE_MEMO.clear()
    _derived._CODE_MEMO.clear()


@pytest.fixture()
def bundle(tmp_path):
    folder = tmp_path / "bundle"
    folder.mkdir()
    (folder / "metadata.json").write_text('{"fingerprint": "abc"}', encoding="utf-8")
    (folder / "exposure.parquet").write_bytes(b"first bytes")
    return folder


def _config(window=("2015-01-01", "2024-12-31")):
    from pipeline.helpers._cache import AnalysisConfig

    return AnalysisConfig(study_start=window[0], study_end=window[1])


def _identity(folder, window=("2015-01-01", "2024-12-31")):
    return _derived.frames_identity(bundle_dir=folder, fingerprint="abc", config=_config(window))


# ---------------------------------------------------------------------------
# the key has to be the inputs

def test_the_same_inputs_give_the_same_identity(bundle):
    assert _identity(bundle) == _identity(bundle)


def test_replacing_a_file_in_place_changes_the_identity(bundle):
    """
    The bundle's own fingerprint is written by the generator and does not move when a
    parquet file is swapped underneath it — which is exactly the case a store keyed on it
    would answer with yesterday's answer. The bytes are hashed instead for this reason.
    """
    before = _identity(bundle)
    (bundle / "exposure.parquet").write_bytes(b"completely different claims")
    assert _identity(bundle) != before


def test_the_window_is_part_of_the_identity(bundle):
    assert _identity(bundle) != _identity(bundle, ("2020-01-01", "2024-12-31"))


def test_a_method_change_invalidates(bundle, monkeypatch):
    """A different method version is a different answer to the same data, so it is a different key."""
    before = _identity(bundle)
    monkeypatch.setattr(_derived, "_method_version", lambda: "2026-12-something-else")
    _derived._CODE_MEMO.clear()      # the code hash is memoised for the process
    assert _identity(bundle) != before


def test_an_unwritable_store_answers_compute_it(tmp_path, monkeypatch):
    """A store that cannot be opened must cost time and never correctness."""
    blocked = tmp_path / "locked" / "derived.sqlite3"
    monkeypatch.setattr(_derived, "load_derived_config",
                        lambda overrides=None: _derived.DerivedConfig(enabled=True, path=blocked))
    blocked.parent.mkdir()
    blocked.parent.chmod(0o500)
    try:
        assert _derived.connect() is None
        assert _derived.load_frames("anything") == {}
        assert _derived.store_frames("anything", {"a": pd.DataFrame({"x": [1]})}) == 0
    finally:
        blocked.parent.chmod(0o700)


# ---------------------------------------------------------------------------
# retrieval gives back the same thing

def test_frames_come_back_as_they_went(stores, bundle):
    frames = {
        "ae_by_year": pd.DataFrame({"Year": [2015, 2016], "MeetsMinCohort": [True, False],
                                    "AE": [1.02, 0.98], "Claims": [12, 9]}),
        "bundle_study": pd.DataFrame({"study_start": ["2015-01-01"], "study_end": ["2024-12-31"]}),
    }
    identity = _identity(bundle)
    assert _derived.store_frames(identity, frames, bundle_dir=bundle, fingerprint="abc",
                                 config=_config()) == 2
    back = _derived.load_frames(identity)
    assert set(back) == set(frames)
    for name, frame in frames.items():
        assert list(back[name].columns) == list(frame.columns), name
        assert (back[name] != frame).sum().sum() == 0, name


def test_a_bool_stays_a_bool(stores, bundle):
    """
    SQLite has no boolean, so a frame stored as a plain table comes back with `True/False`
    as `1/0`. The manifest is what fixes it, and the whole design of the store rests on a
    retrieved frame being indistinguishable from a computed one.
    """
    frame = pd.DataFrame({"MeetsMinCohort": [True, False], "x": [1, 2]})
    identity = _identity(bundle)
    _derived.store_frames(identity, {"ae": frame}, bundle_dir=bundle, fingerprint="abc",
                          config=_config())
    back = _derived.load_frames(identity)["ae"]
    assert str(back["MeetsMinCohort"].dtype) == "bool"


def test_a_stored_identity_can_be_listed(stores, bundle):
    frame = pd.DataFrame({"x": [1, 2, 3]})
    identity = _identity(bundle)
    _derived.store_frames(identity, {"ae": frame}, bundle_dir=bundle, fingerprint="abc",
                          config=_config())
    entries = _derived.entries()
    assert [e.identity for e in entries] == [identity]
    assert entries[0].window == "2015 to 2024"
    assert _derived.has_frames(identity)


def test_a_result_round_trips_whole(stores, bundle):
    payload = {"key": "abc123", "findings": [{"id": "level|CI", "headline": "CI ran at 1.12×"}],
               "created": "2026-11-09T00:00:00"}
    result_id = _derived.result_identity(_identity(bundle), scope="All", factor="No factor")
    assert _derived.store_result(result_id, payload, run_id=7, ms=11_600.0)
    back = _derived.load_result(result_id)
    assert back == payload
    info = _derived.result_info(result_id)
    assert info["run_id"] == 7 and info["findings"] == 1


# ---------------------------------------------------------------------------
# removal is deliberate and leaves a record

def test_a_purge_records_what_it_removed(stores, bundle):
    frame = pd.DataFrame({"x": [1, 2]})
    identity = _identity(bundle)
    _derived.store_frames(identity, {"ae": frame}, bundle_dir=bundle, fingerprint="abc",
                          config=_config())

    result = _derived.purge([identity])

    assert result["removed"] == [identity]
    assert _derived.load_frames(identity) == {}
    assert _derived.entries() == []
    log = _records.purge_log()
    assert len(log) == 1
    assert log[0].kind == "frames" and log[0].ref == identity
    assert log[0].detail["frames"] == 1


def test_purging_a_run_takes_its_evidence_and_says_so(stores):
    _records.connect().close()      # create the schema in the temporary record
    conn = sqlite3.connect(_records.database_path())
    conn.execute("INSERT INTO runs (id, fingerprint, scope, factor, method_version, created)"
                 " VALUES (9, 'abc', 'All', 'No factor', 'mv', '2026-11-09T00:00:00')")
    conn.execute("INSERT INTO findings (run_id, finding_key, detector, subject, measure, severity,"
                 " kind, headline, method, statistics, created) VALUES"
                 " (9, 'level|CI', 'level', 'CI', 'CI', 'material', 'test', 'h', 'm', '{}',"
                 " '2026-11-09T00:00:00')")
    report_file = _records.reports_dir() / "run_9.md"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text("# Run nine\n\nCI ran at 1.12x.\n", encoding="utf-8")
    conn.execute("INSERT INTO reports (sha, name, path, title, fingerprint, scope, factor, run_id,"
                 " method, sections, blocks, cited, chars, created) VALUES"
                 " ('sha9', 'run_9', ?, 'Run nine', 'abc', 'All', 'No factor', 9, 'm', '[]', 0,"
                 " '{}', 24, '2026-11-09T00:00:00')", (str(report_file),))
    conn.commit()
    conn.close()

    gone = _records.purge_runs([9])

    assert gone["runs"] == [9] and gone["findings"] == 1 and gone["reports"] == 1
    assert gone["files"] == 1
    assert not report_file.exists(), "the stored report file should have gone with its run"
    conn = sqlite3.connect(_records.database_path())
    try:
        assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM findings").fetchone()[0] == 0
        log = conn.execute("SELECT kind, ref, detail FROM purges").fetchall()
    finally:
        conn.close()
    assert [row[0] for row in log] == ["run"], "the purge should be recorded in the trail"
    assert '"findings": 1' in log[0][2]


def test_nothing_is_deleted_by_ordinary_use(stores, bundle):
    """Storing the same identity twice does not lose the first copy, and reading keeps it."""
    identity = _identity(bundle)
    frame = pd.DataFrame({"x": [1, 2]})
    _derived.store_frames(identity, {"ae": frame}, bundle_dir=bundle, fingerprint="abc",
                          config=_config())
    _derived.load_frames(identity)
    _derived.store_frames(identity, {"ae": frame}, bundle_dir=bundle, fingerprint="abc",
                          config=_config())
    assert _derived.has_frames(identity)
    assert len(_records.purge_log()) == 0


def test_the_working_comes_back_with_more_than_frames(stores, bundle):
    """
    A stored working is not only frames. Which benefits a bundle carries, where the bundle
    lives, whether recovery data was found and what the bundle said about itself all travel
    with it — and a tuple that comes back a list is a different value to the code downstream,
    which is why the encoding marks tuples rather than flattening them.
    """
    scalars = {"bundle_dir": bundle, "benefits_available": ("Death", "CI"),
               "recovery_available": True, "bundle_meta": {"ready": True, "fingerprint": "abc"},
               "audit_census": {"reads": [], "exclusions": []}}
    identity = _identity(bundle)
    _derived.store_frames(identity, {"ae": pd.DataFrame({"x": [1]})}, bundle_dir=bundle,
                          fingerprint="abc", config=_config(), scalars=scalars)
    back = _derived.load_scalars(identity)
    assert back["benefits_available"] == ("Death", "CI")
    assert isinstance(back["bundle_dir"], Path) and back["bundle_dir"] == bundle
    assert back["bundle_meta"] == {"ready": True, "fingerprint": "abc"}
    assert back["recovery_available"] is True


def test_removing_a_working_takes_the_screens_built_on_it(stores, bundle):
    """A stored screen whose frames have gone cannot be tied to anything, so it goes too."""
    identity = _identity(bundle)
    _derived.store_frames(identity, {"ae": pd.DataFrame({"x": [1]})}, bundle_dir=bundle,
                          fingerprint="abc", config=_config(),
                          scalars={"bundle_dir": bundle})
    screen = _derived.result_identity(identity, scope="All", factor="No factor")
    _derived.store_result(screen, {"findings": []}, source=identity, scope="All", factor="No factor")

    _derived.purge([identity])

    assert _derived.load_result(screen) is None or _derived.load_result(screen) == {}
    assert _derived.load_scalars(identity) == {}
    assert {row.kind for row in _records.purge_log()} == {"frames", "result"}


def test_a_purge_is_not_immediately_undone(stores, bundle):
    """
    The session still holds the frames in memory after a purge, so the next screen refresh
    would cheerfully write them back. It is refused instead, for the life of the process:
    a removal that undoes itself on the next click is not a removal.
    """
    identity = _identity(bundle)
    frame = pd.DataFrame({"x": [1, 2]})
    _derived.store_frames(identity, {"ae": frame}, bundle_dir=bundle, fingerprint="abc",
                          config=_config())
    _derived.purge([identity])
    assert _derived.load_frames(identity) == {}
    assert _derived.store_frames(identity, {"ae": frame}, bundle_dir=bundle, fingerprint="abc",
                                 config=_config()) == 0
    assert not _derived.has_frames(identity)


def test_a_working_without_its_audit_trail_is_not_used(stores, bundle):
    """
    Frames alone are not a working. Retrieved frames that carry no record of which files
    produced them would leave the audit trail unable to name a source — the one failure this
    dashboard is not allowed — so such a row is treated as not stored and the pass computes
    instead, and writes the complete working afterwards.
    """
    identity = _identity(bundle)
    frame = {"ae": pd.DataFrame({"x": [1]})}
    _derived.store_frames(identity, frame, bundle_dir=bundle, fingerprint="abc", config=_config())
    assert not _derived.usable(identity), "frames with no scalars are not a working"
    _derived.store_frames(identity, frame, bundle_dir=bundle, fingerprint="abc",
                          config=_config(), scalars={"audit_census": {"reads": []}})
    assert not _derived.usable(identity), "a census that recorded no read is not evidence"
    _derived.store_frames(identity, frame, bundle_dir=bundle, fingerprint="abc", config=_config(),
                          scalars={"audit_census": {"reads": [{"file": "claims.parquet", "rows": 3}]}})
    assert _derived.usable(identity)
