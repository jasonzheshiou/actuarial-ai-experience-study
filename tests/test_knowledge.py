"""
test_knowledge.py — the curated knowledge base, and the report that is written from it.

Three claims get tested here. First the store's own: items are added and removed
freely, and duplicates are ignored — the button flip must not duplicate a curation.

Second, and the point of the feature: the Report Builder writes **only** what the
reviewer added. Calculated findings the reviewer never shortlisted must not leak into
the document, advice included; and the one failure mode — a knowledge base that
cannot be opened — must degrade to the old full-run behaviour rather than silently
produce an empty report, because a missing file is not a decision to say nothing.

Third, and what binds the whole thing to reality: curation is keyed to the bundle's
**content hash**, not the generator's fingerprint. New data means a fresh, empty
knowledge base; the old data's curation waits untouched for its return. A verdict
curated against one book's numbers is not a statement about another's, so an in-place
data swap must never inherit yesterday's shortlist.
"""

from __future__ import annotations

import sqlite3

import pytest

from pipeline.insights import _knowledge
from pipeline.insights._knowledge import KnowledgeConfig, Selection, STAT, LLM
from pipeline.insights.stats._schema import StatFinding, StatReport
from pipeline.slides.slide_08_report_builder._build import ReportContext


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """Point the knowledge base at a temporary file so the real one is never touched."""
    cfg = KnowledgeConfig(enabled=True, path=tmp_path / "knowledge.sqlite3")
    monkeypatch.setattr(_knowledge, "load_knowledge_config", lambda overrides=None: cfg)
    return cfg


def _finding(fid: str, detector: str = "level", **kw) -> StatFinding:
    return StatFinding(id=fid, detector=detector, subject=kw.pop("subject", "CI"),
                       measure=kw.pop("measure", "CI"), severity=kw.pop("severity", "material"),
                       headline=kw.pop("headline", f"headline for {fid}"),
                       method=kw.pop("method", f"method for {fid}"), **kw)


def _ctx(findings, knowledge, **kw) -> ReportContext:
    from types import SimpleNamespace
    return ReportContext(store={}, stats=StatReport(findings=list(findings)),
                          ledger=SimpleNamespace(facts=0),
                          view={"measure": "All measures", "factor": "No factor"},
                          knowledge=knowledge, **kw)


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------

def test_add_has_remove_roundtrip(store):
    assert _knowledge.add(STAT, "level|CI", data_sha="d1", subject="CI",
                          headline="CI runs above assumption") is True
    assert _knowledge.has(STAT, "level|CI", "d1") is True
    # A second add changes nothing and says so — the button flip must not duplicate.
    assert _knowledge.add(STAT, "level|CI", data_sha="d1") is False
    assert len(_knowledge.entries(kind=STAT, data_sha="d1")) == 1
    assert _knowledge.remove(STAT, "level|CI", data_sha="d1") is True
    assert _knowledge.has(STAT, "level|CI", "d1") is False
    assert _knowledge.remove(STAT, "level|CI", data_sha="d1") is False


def test_curation_is_bound_to_the_data_snapshot(store):
    """The same insight, curated against two different datasets, is two entries.

    This is the data-change guarantee in miniature: swap the bytes (new data_sha) and
    the knowledge base the new data reads is empty, while the old snapshot's curation
    waits untouched for the old data's return.
    """
    _knowledge.add(STAT, "level|CI", data_sha="data-v1", subject="CI", headline="one")
    assert _knowledge.selection("data-v1").stat == frozenset({"level|CI"})
    # Data changed: a fresh knowledge base, associated with the new bytes.
    assert _knowledge.selection("data-v2") == Selection(frozenset(), frozenset(), ())
    _knowledge.add(STAT, "level|TPD", data_sha="data-v2", subject="TPD", headline="two")
    assert _knowledge.selection("data-v2").stat == frozenset({"level|TPD"})
    # And back to the original data: its curation is exactly where it was left.
    assert _knowledge.selection("data-v1").stat == frozenset({"level|CI"})
    # Removing against one snapshot never touches the other.
    _knowledge.remove(STAT, "level|CI", data_sha="data-v1")
    assert _knowledge.selection("data-v2").stat == frozenset({"level|TPD"})
    assert _knowledge.selection("data-v1").stat == frozenset()


def test_selection_splits_kinds_and_survives_removal_by_id(store):
    _knowledge.add(STAT, "level|CI", data_sha="d1", subject="CI", headline="ci")
    _knowledge.add(LLM, "reading|r-001", data_sha="d1", subject="CI", headline="advice")
    sel = _knowledge.selection("d1")
    assert sel is not None and bool(sel)
    assert sel.stat == frozenset({"level|CI"})
    assert sel.llm == frozenset({"reading|r-001"})
    assert len(sel.entries) == 2
    assert _knowledge.remove_by_id(sel.entries[0].id) is True
    assert _knowledge.selection("d1").stat == frozenset()
    assert _knowledge.selection("d1").llm == frozenset({"reading|r-001"})


def test_disabled_store_reads_as_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(_knowledge, "load_knowledge_config",
                        lambda overrides=None: KnowledgeConfig(False, tmp_path / "k.sqlite3"))
    assert _knowledge.selection("d") is None
    assert _knowledge.add(STAT, "x", data_sha="d") is False


def test_legacy_fingerprint_scoped_entries_are_kept_but_not_read(tmp_path, monkeypatch):
    """The fingerprint-keyed first build is renamed and kept, never silently trusted."""
    path = tmp_path / "knowledge.sqlite3"
    monkeypatch.setattr(_knowledge, "load_knowledge_config",
                        lambda overrides=None: KnowledgeConfig(True, path))
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE knowledge (
            id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT NOT NULL,
            fingerprint TEXT NOT NULL DEFAULT '', scope TEXT NOT NULL DEFAULT '',
            factor TEXT NOT NULL DEFAULT '', subject TEXT NOT NULL DEFAULT '',
            headline TEXT NOT NULL DEFAULT '', created TEXT NOT NULL,
            UNIQUE (kind, ref, fingerprint))
    """)
    conn.execute("INSERT INTO knowledge (kind, ref, fingerprint, created)"
                 " VALUES ('stat', 'level|CI', 'fp-old', 'x')")
    conn.commit()
    conn.close()

    cfg = KnowledgeConfig(enabled=True, path=path)
    conn = _knowledge.connect(cfg)
    assert conn is not None
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert "knowledge_fingerprint_scoped" in names and "knowledge" in names
    assert _knowledge.has(STAT, "level|CI", "") is False          # not trusted as current
    rows = sqlite3.connect(path).execute(
        "SELECT ref FROM knowledge_fingerprint_scoped").fetchall()  # but not destroyed
    assert rows == [("level|CI",)]


def test_data_identity_tracks_the_bytes(tmp_path):
    """The identity is the content hash when there are bytes, fingerprint as fallback."""
    (tmp_path / "claims.parquet").write_bytes(b"one")
    sha_a, _ = _knowledge.data_identity({"bundle_dir": str(tmp_path),
                                         "bundle_meta": {"fingerprint": "fp"}})
    assert sha_a and not sha_a.startswith("fp:")
    # Same bytes → same identity, however many times the page reruns.
    assert _knowledge.data_identity({"bundle_dir": str(tmp_path)})[0] == sha_a
    # Change a byte in place and the identity moves — which is the whole guarantee.
    (tmp_path / "claims.parquet").write_bytes(b"two")
    sha_b = _knowledge.data_identity({"bundle_dir": str(tmp_path)})[0]
    assert sha_b != sha_a
    # No bundle at all: the degraded fingerprint key, clearly marked as such.
    assert _knowledge.data_identity({"bundle_meta": {"fingerprint": "fp"}}) == ("fp:fp", "fp")


def test_advice_records_which_finding_it_matches(store):
    """The same-insight link outlives the session: advice remembers its findings."""
    _knowledge.add(STAT, "level|IP", data_sha="d1", subject="IP", headline="numbers")
    _knowledge.add(LLM, "reading|r-001", data_sha="d1", subject="IP",
                   headline="model words", matches="level|IP, shape|IP")
    entries = {e.ref: e for e in _knowledge.entries(data_sha="d1")}
    assert entries["reading|r-001"].match_ids == ("level|IP", "shape|IP")
    assert entries["level|IP"].match_ids == ()
    # Which curated advice is the same insight as this finding?
    assert [e.ref for e in entries.values() if "level|IP" in e.match_ids] == ["reading|r-001"]


def test_matches_column_added_to_an_older_schema(tmp_path, monkeypatch):
    """Adding the same-insight column must not touch a knowledge base already in use."""
    path = tmp_path / "knowledge.sqlite3"
    monkeypatch.setattr(_knowledge, "load_knowledge_config",
                        lambda overrides=None: KnowledgeConfig(True, path))
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE knowledge (
            id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT NOT NULL,
            data_sha TEXT NOT NULL DEFAULT '', fingerprint TEXT NOT NULL DEFAULT '',
            scope TEXT NOT NULL DEFAULT '', factor TEXT NOT NULL DEFAULT '',
            subject TEXT NOT NULL DEFAULT '', headline TEXT NOT NULL DEFAULT '',
            created TEXT NOT NULL, UNIQUE (kind, ref, data_sha))
    """)
    conn.execute("INSERT INTO knowledge (kind, ref, data_sha, created)"
                 " VALUES ('stat', 'level|CI', 'd1', 'x')")
    conn.commit()
    conn.close()

    cfg = KnowledgeConfig(enabled=True, path=path)
    conn = _knowledge.connect(cfg)
    assert conn is not None
    conn.close()
    assert _knowledge.has(STAT, "level|CI", "d1")          # surviving entry untouched
    assert _knowledge.add(LLM, "reading|r-1", data_sha="d1", matches="level|CI")
    assert [e.match_ids for e in _knowledge.entries(data_sha="d1")
            if e.kind == LLM] == [("level|CI",)]


# ---------------------------------------------------------------------------
# The gate: only curated items reach the document
# ---------------------------------------------------------------------------

def test_known_filters_to_curated_and_all_when_unavailable():
    findings = [_finding("level|CI"), _finding("level|TPD"),
                _finding("trend|CI", detector="trend")]
    curated = Selection(stat=frozenset({"level|CI"}), llm=frozenset(), entries=())
    assert [f.id for f in _ctx(findings, curated).known(findings)] == ["level|CI"]
    assert [f.id for f in _ctx(findings, None).known(findings)] == ["level|CI", "level|TPD", "trend|CI"]


def test_movement_section_writes_only_curated_findings():
    from pipeline.slides.slide_08_report_builder.sections import s20_movement

    findings = [_finding("trend|CI", detector="trend", headline="curated drift"),
                _finding("trend|TPD", detector="trend", headline="not curated")]
    curated = Selection(stat=frozenset({"trend|CI"}), llm=frozenset(), entries=())
    text = s20_movement.build(_ctx(findings, curated))
    assert "curated drift" in text
    assert "not curated" not in text
    assert text.count("Trend") == 1

    # Nothing curated: the reader is told why the section is empty, and it is the
    # knowledge base that is named, not the arithmetic.
    empty = s20_movement.build(_ctx(findings, Selection(frozenset(), frozenset(), ())))
    assert "knowledge base" in empty and "curated drift" not in empty
    # Unreadable store: every finding is written again (the degradation, not an
    # empty report), and the empty-run wording is the old one.
    uncued = s20_movement.build(_ctx(findings, None))
    assert "curated drift" in uncued and "not curated" in uncued
    assert "may predate" in s20_movement.build(_ctx([], None))


def test_level_section_gates_findings_fit_and_coverage(monkeypatch):
    from pipeline.slides.slide_08_report_builder.sections import s10_level

    monkeypatch.setattr("pipeline.helpers._measure.summary_for", lambda store, measure: None)
    findings = [_finding("level|CI", headline="ci level in"),
                _finding("hypothesis|CI", detector="hypothesis", headline="fit in"),
                _finding("coverage|CI", detector="coverage", headline="coverage out")]
    curated = Selection(stat=frozenset({"level|CI", "hypothesis|CI"}), llm=frozenset(), entries=())
    text = s10_level.build(_ctx(findings, curated))
    assert "ci level in" in text and "fit in" in text and "coverage out" not in text


def test_citations_follow_the_gate():
    """The audit trail must credit only what was actually written."""
    from pipeline.slides.slide_08_report_builder.sections import s20_movement

    findings = [_finding("trend|CI", detector="trend"), _finding("trend|TPD", detector="trend")]
    ctx = _ctx(findings, Selection(stat=frozenset({"trend|CI"}), llm=frozenset(), entries=()))
    s20_movement.build(ctx)
    assert ctx.citations["movement"] == ["trend|CI"]


def test_footer_discloses_the_curation_and_the_data_snapshot():
    from pipeline.slides.slide_08_report_builder._build import footer

    findings = [_finding("level|CI")]
    curated = Selection(stat=frozenset({"level|CI"}), llm=frozenset({"reading|r-1"}), entries=())
    text = footer(_ctx(findings, curated, data_sha="abcdef0123456789"))
    assert "Report knowledge base" in text and "1 calculated finding" in text
    assert "Data snapshot" in text and "abcdef0123456789" in text
    assert "Report knowledge base" not in footer(_ctx(findings, None))


def test_appendix_lists_only_curated_findings():
    from pipeline.slides.slide_08_report_builder.sections import s90_appendix

    findings = [_finding("level|CI", headline="kept"), _finding("trend|CI", detector="trend",
                                                                headline="dropped")]
    curated = Selection(stat=frozenset({"level|CI"}), llm=frozenset(), entries=())
    text = s90_appendix.build(_ctx(findings, curated))
    assert "kept" in text and "dropped" not in text
    assert "`level|CI`" in text and "`trend|CI`" not in text


# ---------------------------------------------------------------------------
# A consensus claim is a curable insight too
# ---------------------------------------------------------------------------

def _claim_entry(data_sha="d1", ref="consensus|TPD|the drift is a step", **kw):
    """A claim as the Advice view stores it: an ``llm`` entry whose ref says consensus."""
    kw.setdefault("subject", "TPD")
    kw.setdefault("headline", "the drift is a step between 2020 and 2021, not a slide")
    kw.setdefault("matches", "shape|TPD, changepoint|TPD")
    assert _knowledge.add(LLM, ref, data_sha=data_sha, **kw) is True
    return ref


def test_a_curated_claim_is_written_into_the_advice_section(store):
    """A claim the reviewer added from the consensus view reaches the document."""
    from pipeline.slides.slide_08_report_builder.sections import s40_advice

    _claim_entry()
    text = s40_advice.build(_ctx([_finding("shape|TPD")], _knowledge.selection("d1")))
    assert "What repeated samplings agreed on" in text
    assert "the drift is a step between 2020 and 2021" in text
    # It is still model commentary: the machine-generated warning sits above it.
    assert "Machine-generated" in text


def test_a_claim_alone_makes_the_advice_section_available(store):
    """With no generated recommendations curated, an added claim still earns its section."""
    from pipeline.slides.slide_08_report_builder import _build
    from pipeline.slides.slide_08_report_builder.sections import s40_advice

    curated = _knowledge.selection("d1")          # nothing added yet
    ctx = _ctx([_finding("shape|TPD")], curated)
    assert ctx.curated_claims() == []
    assert s40_advice.build(ctx) == ""

    _claim_entry()
    ctx = _ctx([_finding("shape|TPD")], _knowledge.selection("d1"))
    assert len(ctx.curated_claims()) == 1
    # The gate that used to skip the section when no recommendation was curated
    # now lets a claim through: a curated claim is advice.
    text = _build.build(ctx, ["advice"])
    assert "What repeated samplings agreed on" in text


def test_a_claim_records_which_findings_it_restates(store):
    """``matches`` is the same-insight answer, kept for both directions of the question."""
    ref = _claim_entry()
    entry = _knowledge.entries(kind=LLM, data_sha="d1")[0]
    assert entry.ref == ref
    assert entry.match_ids == ("shape|TPD", "changepoint|TPD")
    # A single-sampling recommendation citing the same finding overlaps by matches:
    # that is what the slide reads to say "this is already in the report".
    assert _knowledge.add(LLM, "reading|r-1", data_sha="d1", matches="shape|TPD") is True
    overlap = [e for e in _knowledge.entries(kind=LLM, data_sha="d1")
               if set(e.match_ids) & {"shape|TPD"}]
    assert len(overlap) == 2
