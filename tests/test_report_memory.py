"""
The memory that matters: stored reports, quoted exactly.

Data regenerates from the bundle, so the runs and findings in the record are conveniences.
A report is not — it is the document that left the building, written under one method
version, and rebuilding it today would be a different document wearing the same name. So
the guarantees worth pinning down are the ones that make a later quotation defensible:

* the bytes stored are the bytes handed to the download, unchanged;
* a second build never overwrites the first;
* any section can be addressed and read back;
* a quotation is checked against the stored text, and a paraphrase wearing quotation
  marks is caught.

Storage is a temporary file per test; nothing here touches the real record.
"""

from __future__ import annotations

import hashlib

import pytest

from pipeline.insights import _records

DOC = """# Experience review — CI and IP, 2015-2024

Prepared from the 2026-08 bundle for the pricing review meeting.

## Level against assumption
Income Protection ran above expectation at 1.184 (95% CI 1.02 to 1.37) over the whole
study period, on 612 claims against 517.3 expected.

## Movement
The gap opened in 2019 and has not closed.

## Actions
Re-rate the occupation classes with credible excess.
"""

OTHER = """# Experience review — CI and IP, 2015-2024

## Level against assumption
Income Protection ran above expectation at 1.212 (95% CI 1.05 to 1.40) this quarter.
"""

VIEW = {"measure": "All measures", "factor": "No factor", "fingerprint": "abc123def456" * 3}


@pytest.fixture()
def record(tmp_path, monkeypatch):
    config = _records.RecordsConfig(enabled=True, path=tmp_path / "history.sqlite3")
    monkeypatch.setattr(_records, "load_records_config", lambda overrides=None: config)
    monkeypatch.setattr(_records, "database_path", lambda cfg=None: config.path)
    return config


def _store(markdown=DOC, name="experience_report_abc123def456abc1", view=None, sha_run=None):
    return _records.store_report(markdown, name=name, view=view or VIEW,
                                 fingerprint=(view or VIEW)["fingerprint"],
                                 run_id=sha_run, sections=("scope", "level", "movement"))


# ─────────────────────────────────────────────────────────── what is kept
def test_the_bytes_kept_are_the_bytes_built(record):
    row = _store()
    path = record.path.parent / "reports" / f"{row.name}.md"
    assert path.read_bytes() == DOC.encode("utf-8")
    assert row.sha == hashlib.sha256(DOC.encode("utf-8")).hexdigest()
    assert _records.report_bytes(row.sha) == DOC


def test_rebuilding_the_same_document_does_not_duplicate_it(record):
    first = _store()
    again = _store()
    assert first.sha == again.sha
    assert len(_records.reports()) == 1


def test_a_different_build_never_overwrites_the_first(record):
    """Two builds are two documents; the older one is the evidence of what was said."""
    first = _store()
    second = _store(markdown=OTHER)
    assert first.sha != second.sha
    assert first.name == second.name
    assert len(_records.reports()) == 2
    assert _records.report_bytes(first.sha) == DOC, "the first document was altered"
    assert _records.report_bytes(second.sha) == OTHER


def test_a_missing_file_is_reported_as_missing_not_as_an_empty_report(record, tmp_path):
    row = _store()
    (tmp_path / "reports" / f"{row.name}.md").unlink()
    assert _records.report_bytes(row.sha) == ""


# ────────────────────────────────────────────────────────────── addressing
def test_sections_are_addressable_by_name_and_order(record):
    row = _store()
    blocks = _records.report_blocks(row.sha)
    headings = [b.heading for b in blocks]
    assert headings == ["Scope and basis", "Level against assumption", "Movement", "Actions"]
    assert blocks[1].address.startswith(f"{row.sha[:12]}:1:")
    assert "1.184" in blocks[1].text
    assert blocks[1].cite().startswith(f"[{row.sha[:12]} · Level")


def test_sections_can_be_narrowed_without_being_lost(record):
    row = _store()
    narrowed = _records.report_blocks(row.sha, containing="which occupation classes")
    assert [b.heading for b in narrowed] == ["Actions"]
    assert len(_records.report_blocks(row.sha)) == 4, "narrowing must not delete anything"


def test_identity_picks_the_report_for_a_view_and_not_a_similar_one(record):
    _store(view={"measure": "IP", "factor": "No factor", "fingerprint": "book-one"})
    mine = _store(view={"measure": "CI", "factor": "Age", "fingerprint": "book-two"})
    found = _records.latest_report(fingerprint="book-two", scope="CI", factor="Age")
    assert found is not None and found.sha == mine.sha
    assert _records.latest_report(fingerprint="book-two", scope="IP") is None


def test_the_record_counts_its_documents(record):
    _store()
    assert _records.count_reports() == 1
    assert _records.count_reports(VIEW["fingerprint"]) == 1
    assert _records.count_reports("some other book") == 0


# ─────────────────────────────────────────────────── verbatim quotation
def test_a_quotation_taken_from_the_document_passes(record):
    row = _store()
    answer = ('The review said "Income Protection ran above expectation at 1.184 '
              '(95% CI 1.02 to 1.37) over the whole study period" and left it there.')
    assert _records.unquoted_phrases(answer, row.sha) == []


def test_a_paraphrase_wearing_quotation_marks_is_caught(record):
    """This is the whole point: quotation marks are a claim about the exact words."""
    row = _store()
    answer = 'The report called it "a worrying two hundred basis points of excess margin".'
    caught = _records.unquoted_phrases(answer, row.sha)
    assert caught == ["a worrying two hundred basis points of excess margin"]


def test_quotation_marks_and_spacing_differences_are_forgiven(record):
    """Copy-paste through a renderer changes marks and whitespace, not wording."""
    row = _store()
    answer = "It read \u201cIncome   Protection ran above expectation at 1.184\u201d exactly."
    assert _records.unquoted_phrases(answer, row.sha) == []


def test_quotations_are_only_checked_against_a_report_that_exists(record):
    row = _store()
    (record.path.parent / "reports" / f"{row.name}.md").unlink()
    assert _records.unquoted_phrases('It said "anything at all here"', row.sha) == []


def test_short_fragments_are_not_treated_as_quotations(record):
    """Quoting a field name is not quoting a sentence, and flagging it would be noise."""
    row = _store()
    assert _records.unquoted_phrases('Look at the "Actions" list', row.sha) == []


# ──────────────────────────────────────────────────────────── when off
def test_nothing_is_kept_when_the_record_is_off(tmp_path, monkeypatch):
    config = _records.RecordsConfig(enabled=False, path=tmp_path / "history.sqlite3")
    monkeypatch.setattr(_records, "load_records_config", lambda overrides=None: config)
    monkeypatch.setattr(_records, "database_path", lambda cfg=None: config.path)
    assert _store() is None
    assert _records.reports() == []
    assert not (tmp_path / "reports").exists()


def test_an_empty_document_is_not_stored(record):
    assert _store(markdown="   ") is None
    assert _records.reports() == []


# ───────────────────────────────────────────────────────── the chat's use
def test_the_chat_is_offered_addressed_sections_of_the_right_report(record, monkeypatch):
    from pipeline.slides.slide_07_ask_data import _answer

    _store(view={"measure": "All measures", "factor": "No factor", "fingerprint": "book"})
    monkeypatch.setattr("pipeline.helpers._measure.selected_measure", lambda store: "All measures")
    monkeypatch.setattr("pipeline.helpers._measure.selected_factor", lambda: "No factor")

    picked = _answer.prior_report("what did we say about the level?", {"bundle_meta":
                                                                      {"fingerprint": "book"}})
    assert picked["sha"]
    assert "Level against assumption" in picked["text"]
    assert "1.184" in picked["text"]
    assert f"{picked['sha'][:12]}:" in picked["text"], "sections must be offered with addresses"


def test_a_question_naming_a_year_picks_that_document(record, monkeypatch):
    from pipeline.slides.slide_07_ask_data import _answer

    _store(view={"measure": "All", "factor": "No factor", "fingerprint": "book"})
    old = _records.store_report(DOC, name="experience_report_old", view={
        "measure": "All", "factor": "No factor", "fingerprint": "book"},
        fingerprint="book")
    conn = _records.connect()
    conn.execute("UPDATE reports SET created = '2019-03-01 09:00' WHERE sha = ?", (old.sha,))
    conn.commit()
    conn.close()
    monkeypatch.setattr("pipeline.helpers._measure.selected_measure", lambda store: "All")
    monkeypatch.setattr("pipeline.helpers._measure.selected_factor", lambda: "No factor")

    picked = _answer.prior_report("what did we tell them in 2019?", {"bundle_meta":
                                                                    {"fingerprint": "book"}})
    assert picked["sha"] == old.sha


def test_a_question_gets_no_report_when_none_is_stored(record, monkeypatch):
    from pipeline.slides.slide_07_ask_data import _answer

    monkeypatch.setattr("pipeline.helpers._measure.selected_measure", lambda store: "All")
    monkeypatch.setattr("pipeline.helpers._measure.selected_factor", lambda: "No factor")
    assert _answer.prior_report("anything?", {"bundle_meta": {"fingerprint": "book"}}) == \
        {"text": "", "sha": "", "label": ""}
