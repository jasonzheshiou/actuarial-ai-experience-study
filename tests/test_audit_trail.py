"""
The audit trail: one line from the file on disk to the paragraph in the document.

The point of these tests is not that the trail prints something — anything prints
something. The properties worth pinning down are the ones that decide whether it can be
quoted to a regulator:

* the counts of what was read, excluded and withheld are taken **where they happen**, and
  a note made under a superseded basis is marked as such instead of quietly reused;
* every link is one a component emitted about itself. Nothing is inferred from similar
  wording, so a finding that no section named is reported as not used even when its
  headline and its figures appear all over the prose;
* what was never recorded stays a gap. A run from before the trail existed must not grow a
  history, and a stored report that predates section citations must not be read as using
  nothing;
* the model's citations are recorded as its own account, appended, and checked for whether
  the thing it named exists.

Storage is a temporary file per test; nothing here touches the real record.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import pytest

from pipeline.helpers import _audit_census
from pipeline.insights import _audit_trail, _records

FP = "eb4122913c2c5339" * 2
VIEW = {"measure": "IP", "factor": "No factor", "fingerprint": FP}

REPORT = """# Experience review — IP

Prepared for the pricing committee.

## Level against assumption
Income Protection ran at 1.184x expected on 612 actual against 517.3 expected.

## Recommendations
### Priorities
Re-rate IP; the excess is credible on every test applied.
"""


# ──────────────────────────────────────────────────────────── scaffolding

@pytest.fixture()
def record(tmp_path, monkeypatch):
    config = _records.RecordsConfig(enabled=True, path=tmp_path / "history.sqlite3")
    monkeypatch.setattr(_records, "load_records_config", lambda overrides=None: config)
    monkeypatch.setattr(_records, "database_path", lambda cfg=None: config.path)
    return config


@dataclass
class _Finding:
    id: str
    detector: str = "level"
    subject: str = "IP"
    measure: str = "IP"
    severity: str = "material"
    kind: str = "test"
    headline: str = "IP ran at 1.184x expected."
    method: str = "v1"
    statistics: Dict[str, Any] = field(default_factory=lambda: {"ae_ratio": 1.184})


@dataclass
class _Report:
    findings: List[_Finding] = field(default_factory=lambda: [_Finding("level|IP")])
    n_findings: int = 1
    tests_run: int = 14
    alpha: float = 0.05
    duration_ms: float = 1200.0


@dataclass
class _Rec:
    id: str = "a0_priorities/1"
    priority: int = 1
    subject: str = "IP"
    headline: str = "Re-rate IP."
    citations: List[str] = field(default_factory=lambda: ["level|IP"])
    unsourced: List[str] = field(default_factory=list)


@dataclass
class _Result:
    analyst: str = "a0_priorities"
    recommendations: List[_Rec] = field(default_factory=lambda: [_Rec()])
    ok: bool = True
    error: str = ""
    model: str = "test-model"
    prompt_version: str = "p1"


def _census_store(*, exclusions: bool = True, flags: bool = True) -> Dict[str, Any]:
    """A store as the pipeline would have left it: reads, exclusions, producers."""
    store: Dict[str, Any] = {}
    _audit_census.stamp(store, fingerprint=FP, sig="basis-1")
    _audit_census.note_read(store, "exposure_raw", None, source="/bundles/x/exposure.parquet",
                            file_rows=250_000)
    _audit_census.note_read(store, "claims_raw__IP", None, source="/bundles/x/ip_claims.parquet",
                            file_rows=17_243)
    _audit_census.note_produced(store, "ae_summary", producer="transform_00_ae")
    if exclusions:
        _audit_census.note_exclusion(store, stage="transform_00_ae", reason="policy not attached",
                                     rows=312, of="exposure_raw")
        _audit_census.note_exclusion(store, stage="transform_00_ae",
                                     reason="no exposure inside 2015-01-01 to 2024-12-31",
                                     rows=1_754, of="exposure_raw")
    if flags:
        _audit_census.note_flagged(store, stage="transform_00_ae",
                                   rule="person-years below min_cohort_size = 30",
                                   count=9, of="ae_by_factor")
    return store


def _run(record, *, census: Optional[Dict[str, Any]] = "default", findings=None) -> int:
    payload = _audit_census.snapshot(_census_store()) if census == "default" else census
    return _records.record_run(
        _Report(findings=findings or [_Finding("level|IP")]),
        scope=VIEW["measure"], factor=VIEW["factor"], fingerprint=FP,
        config={"study_start": "2015-01-01", "study_end": "2024-12-31",
                "confidence_level": 0.95, "min_cohort_size": 30,
                "numerator_basis": "incurred"},
        census=payload)


def _store_report(**kwargs) -> Any:
    return _records.store_report(REPORT, name="experience_report_eb412291.md", view=VIEW,
                                 fingerprint=FP, sections=("scope", "level", "advice"), **kwargs)


# ────────────────────────────────────────────────────── the census itself

def test_a_read_records_the_file_it_came_from(record):
    store = _census_store(exclusions=False, flags=False)
    reads = {entry["key"]: entry for entry in _audit_census.snapshot(store)["reads"]}
    assert reads["exposure_raw"]["source"] == "/bundles/x/exposure.parquet"
    assert reads["exposure_raw"]["file_rows"] == 250_000


def test_exclusions_are_counted_where_they_happen(record):
    snapshot = _audit_census.snapshot(_census_store())
    reasons = {e["reason"]: e["rows"] for e in snapshot["exclusions"]}
    assert reasons["policy not attached"] == 312
    assert any("2015-01-01 to 2024-12-31" in reason for reason in reasons)


def test_a_suppressed_cell_is_recorded_as_withheld_not_absent(record):
    flags = _audit_census.snapshot(_census_store())["flags"]
    assert flags[0]["count"] == 9
    assert "min_cohort_size" in flags[0]["rule"]
    assert any("withheld" in line for line in _audit_census.describe(_census_store()))


def test_a_note_made_before_the_basis_exists_adopts_it_without_going_stale(record):
    store: Dict[str, Any] = {}
    _audit_census.note_read(store, "exposure_raw", None, source="exposure.parquet")
    _audit_census.stamp(store, fingerprint=FP, sig="basis-1")
    assert _audit_census.snapshot(store)["any_stale"] is False


def test_a_run_recorded_under_a_changed_basis_is_marked_not_quietly_reused(record):
    store = _census_store()
    _audit_census.stamp(store, fingerprint=FP, sig="basis-2")  # window moved; frames cached
    snapshot = _audit_census.snapshot(store)
    assert snapshot["any_stale"] is True
    assert any("earlier basis" in line for line in _audit_census.describe(snapshot))


def test_saying_there_is_no_basis_is_not_the_same_as_the_basis_changing(record):
    store = _census_store()
    _audit_census.stamp(store, fingerprint=FP, sig="")  # loaders run before config resolves
    assert _audit_census.snapshot(store)["any_stale"] is False


def test_a_store_nobody_described_says_so(record):
    snapshot = _audit_census.snapshot({})
    assert snapshot["known"] is False
    assert "nothing was recorded" in snapshot["reason"]


# ──────────────────────────────────────────────────────── the record layer

def test_a_run_keeps_what_was_read_for_it(record):
    run_id = _run(record)
    row = _records.runs(fingerprint=FP, limit=1)[0]
    assert row.id == run_id
    assert row.inputs["known"] is True
    assert row.inputs["rows_read"] == 0 or row.inputs["reads"]


def test_a_run_recorded_without_a_census_keeps_it_empty(record):
    _run(record, census=None)
    assert _records.runs(fingerprint=FP, limit=1)[0].inputs == {}


def test_judgements_are_appended_not_overwritten(record):
    run_id = _run(record)
    _records.record_judgement(run_id, [_Result(analyst="a0_priorities")], batch="10:15")
    _records.record_judgement(run_id, [_Result(analyst="a0_priorities",
                                               recommendations=[_Rec(headline="Hold rates.")])],
                              batch="11:40")
    latest = _records.judgements_for(run_id)
    assert [j.headline for j in latest] == ["Hold rates."]
    assert [b["batch"] for b in _records.judgement_batches(run_id)] == ["10:15", "11:40"]
    assert len(_records.judgements_for(run_id, latest_only=False)) == 2


def test_a_silent_analyst_is_recorded_as_silent(record):
    run_id = _run(record)
    _records.record_judgement(run_id, [_Result(analyst="a3_fit", recommendations=[],
                                               ok=False, error="endpoint timed out")])
    rows = _records.judgements_for(run_id)
    assert len(rows) == 1
    assert rows[0].ok is False
    assert "timed out" in rows[0].error


def test_the_cited_by_map_is_keyed_on_the_finding(record):
    run_id = _run(record)
    _records.record_judgement(run_id, [_Result(recommendations=[
        _Rec(id="a0_priorities/1", citations=["level|IP", "YEAR IP|2019"])])])
    citations = _records.judgement_citations(run_id)
    assert citations["level|IP"] == ["a0_priorities/a0_priorities/1"]
    assert "YEAR IP|2019" in citations


def test_a_stored_report_keeps_what_its_sections_used(record):
    row = _store_report(cited={"level": ["level|IP"], "advice": ["a0_priorities/1"]})
    assert _records.report_citations(row.sha) == {"level": ["level|IP"],
                                                  "advice": ["a0_priorities/1"]}


def test_a_report_stored_before_citations_reads_as_unrecorded_not_empty(record):
    row = _store_report()
    assert _records.report_citations(row.sha) == {}


# ───────────────────────────────────────────────────────────── the line

def test_the_line_runs_from_the_file_to_the_document(record):
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    _records.record_judgement(run_id, [_Result()])
    _store_report(run_id=run_id, cited={"level": ["level|IP"], "advice": ["a0_priorities/1"]})

    run = _records.runs(fingerprint=FP, limit=1)[0]
    links = {link.layer: link for link in _audit_trail.trail(
        fingerprint=FP, scope=VIEW["measure"], factor=VIEW["factor"], run=run)}
    assert [layer for layer, _ in _audit_trail.LAYERS] == list(links)

    # Nobody has asked a question in this test, so that link is honestly a gap.
    assert all(link.known for layer, link in links.items() if layer != "questions"), \
        {k: v.lines() for k, v in links.items()}
    assert links["questions"].known is False
    source = "\n".join(links["source"].lines())
    assert "exposure.parquet" in source and "250,000" in source
    assert "transform_00_ae" in source
    cohort = "\n".join(links["cohort"].lines())
    assert "312 row(s) excluded" in cohort
    assert "9 cell(s) withheld" in cohort
    assert "min_cohort_size" in cohort
    assert "1.184" in "\n".join(links["screen"].lines())
    assert "level|IP" in "\n".join(links["judgement"].lines())
    assert "§level used" in "\n".join(links["document"].lines())


def test_a_run_from_before_the_trail_states_the_gap_instead_of_inventing_one(record):
    run_id = _run(record, census=None)
    _records.record_findings(run_id, [_Finding("level|IP")])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    links = {link.layer: link for link in _audit_trail.trail(
        fingerprint=FP, scope=VIEW["measure"], factor=VIEW["factor"], run=run)}
    assert links["source"].known is False
    assert "predates" in links["source"].lines()[0]
    assert links["cohort"].known is False
    assert links["judgement"].known is False
    assert "nothing has been back-filled" in links["judgement"].lines()[0]


def test_a_finding_nobody_named_is_not_reported_as_used(record):
    """The prose is full of 1.184 and the finding's words; that still does not count."""
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP"),
                                       _Finding("hypothesis|IP", detector="hypothesis",
                                                severity="info")])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    _store_report(run_id=run_id, cited={"level": ["level|IP"]})

    outcomes = {u.finding_key: u for u in _audit_trail.usage(run)}
    assert outcomes["level|IP"].used is True
    assert outcomes["level|IP"].in_report_sections == ["level"]
    left_out = outcomes["hypothesis|IP"]
    assert left_out.used is False
    assert left_out.status == "left out"
    assert "no analyst cited it" in left_out.reason


def test_usage_reports_a_missing_report_as_a_missing_report(record):
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    outcomes = _audit_trail.usage(run)
    assert outcomes and outcomes[0].status == "no report"


def test_usage_refuses_to_read_a_silent_report_as_a_unused(record):
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    _store_report(run_id=run_id)  # stored before sections reported anything
    outcome = _audit_trail.usage(run)[0]
    assert outcome.status == "report unrecorded"
    assert "without guessing" in outcome.reason


def test_a_document_being_written_can_be_accounted_against_itself(record):
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP"),
                                       _Finding("d20_year|IP", detector="year", severity="watch")])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    outcomes = {u.finding_key: u for u in _audit_trail.usage(
        run, section_cites={"level": ["level|IP"]})}
    assert outcomes["level|IP"].status == "used"
    assert outcomes["d20_year|IP"].status == "not printed"


# ────────────────────────────────────────────────── citations and tie-outs

def test_a_citation_resolves_to_the_finding_it_names(record):
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    kind, detail = _audit_trail.resolve("level|IP", run)
    assert kind == "finding" and "1.184" in detail


def test_a_fact_sheet_line_is_recognised_as_one(record):
    run_id = _run(record)
    run = _records.runs(fingerprint=FP, limit=1)[0]
    assert _audit_trail.resolve("YEAR IP|2019|44", run)[0] == "line"
    assert _audit_trail.resolve("a0_priorities/1", run)[0] == "recommendation"
    assert _audit_trail.resolve("made_up|thing", run)[0] == "unresolved"


def test_a_tie_out_walks_a_figure_back_to_its_finding(record):
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    row = _store_report(run_id=run_id, cited={"level": ["level|IP"]})
    lines = _audit_trail.tie_out("1.184", sha=row.sha)
    joined = "\n".join(lines)
    assert "Level against assumption" in joined
    assert "Run #1" in joined
    assert "`level|IP`" in joined
    assert f"{267_243:,}" in joined  # exposure 250,000 + IP claims 17,243


def test_a_tie_out_does_not_approximate(record):
    run_id = _run(record)
    row = _store_report(run_id=run_id, cited={"level": ["level|IP"]})
    lines = _audit_trail.tie_out("1.814", sha=row.sha)   # digits transposed
    assert len(lines) == 1
    assert "does not appear" in lines[0]


def test_a_tie_out_says_when_the_end_of_the_line_was_never_recorded(record):
    run_id = _run(record, census=None)
    row = _store_report(run_id=run_id, cited={"level": ["level|IP"]})
    joined = "\n".join(_audit_trail.tie_out("1.184", sha=row.sha))
    assert "never recorded" in joined


def test_a_citation_written_with_decoration_still_points_somewhere(record):
    """Models write ``id=level|IP`` when asked for ``level|IP``. That is not a broken link."""
    assert _records.clean_citation("id=level|IP") == "level|IP"
    assert _records.clean_citation("ID = `shape|IP`") == "shape|IP"
    assert _records.clean_citation("“trend|CI”") == "trend|CI"

    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    _records.record_judgement(run_id, [_Result(recommendations=[
        _Rec(citations=["id=level|IP", "`changepoint|IP`"])])])
    citations = _records.judgement_citations(run_id)
    assert "level|IP" in citations and "changepoint|IP" in citations
    run = _records.runs(fingerprint=FP, limit=1)[0]
    assert _audit_trail.resolve("id=level|IP", run)[0] == "finding"


def test_a_citation_to_a_finding_that_is_not_in_the_run_stays_unresolved(record):
    """Cleaning the spelling must not turn a wrong pointer into a right one."""
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    kind, detail = _audit_trail.resolve("id=level|CI", run)
    assert kind == "unresolved" and detail == "level|CI"


def test_a_citation_to_nothing_is_flagged_on_the_page(record):
    """The nearest this gets to checking the model: does the thing it named exist."""
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    # Eleven recommendations so the bad one sits past the six the page actually lists:
    # a flag nobody can see is not a flag.
    recs = ([_Rec(id=f"ok-{n}", citations=["level|IP", "YEAR IP|2019|44"]) for n in range(10)]
            + [_Rec(id="bad", citations=["level|nothing"])])
    _records.record_judgement(run_id, [_Result(recommendations=recs)])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    link = [l for l in _audit_trail.trail(fingerprint=FP, scope=VIEW["measure"],
                                          factor=VIEW["factor"], run=run)
            if l.layer == "judgement"][0]
    flagged = [line for line in link.lines() if "name nothing recorded" in line]
    assert flagged, link.lines()[:3]
    assert "level|nothing" in flagged[0]
    assert "ok-9" not in flagged[0]          # valid citations are not named
    assert "YEAR IP|2019|44" not in flagged[0]
    assert _audit_trail.points_somewhere("level|IP", {"level|IP"}) is True
    assert _audit_trail.points_somewhere("LAPSE note", set()) is True   # a real line type
    assert _audit_trail.points_somewhere("YEAR IP|2019|44", set()) is True
    assert _audit_trail.points_somewhere("a0_priorities/1", set()) is True
    assert _audit_trail.points_somewhere("level|CI", {"level|IP"}) is False

# ────────────────────────── the page's three questions, in every layer


def test_every_layer_answers_the_same_three_questions(record):
    """
    The page draws each layer as input, manipulation, output, and that only means anything
    if the layers actually fill all three parts. A layer that answers only one of the
    questions is a layer the reader still has to work out for themselves.
    """
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    _records.record_judgement(run_id, [_Result()])
    _store_report(run_id=run_id, cited={"level": ["level|IP"]})
    run = _records.runs(fingerprint=FP, limit=1)[0]
    links = _audit_trail.trail(fingerprint=FP, scope=VIEW["measure"], factor=VIEW["factor"],
                               run=run)

    allowed = {"in", "done", "out", "note", "gap"}
    for link in links:
        kinds = {entry.kind for entry in link.entries}
        assert kinds <= allowed, (link.layer, kinds)

    by_layer = {link.layer: link for link in links}
    for layer in ("source", "cohort", "screen", "judgement", "document"):
        link = by_layer[layer]
        assert link.of("in") and link.of("done") and link.of("out"), \
            f"{layer} is missing a part: {[(e.kind, e.cell) for e in link.entries]}"


def test_the_funnel_hands_one_stages_number_to_the_next(record):
    """The whole point of the table: follow a number backwards one row at a time."""
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    rows = {row["Stage"]: row for row in _audit_trail.funnel(
        run, fingerprint=FP, scope=VIEW["measure"], factor=VIEW["factor"])}

    assert set(rows["Cohort"]) == {"Stage", "Goes in", "Done to it", "Comes out"}
    assert "14 tests" in rows["Cohort"]["Comes out"]
    assert rows["Screen"]["Goes in"] == "14 tests"
    assert "1 finding" in rows["Screen"]["Comes out"]
    assert "1 finding" in rows["Model"]["Goes in"]


def test_the_funnel_says_not_recorded_rather_than_rounding_a_gap_to_zero(record):
    """A blank cell invites a guess; a stated gap does not."""
    run_id = _run(record, census=None)
    run = _records.runs(fingerprint=FP, limit=1)[0]
    rows = _audit_trail.funnel(run, fingerprint=FP, scope=VIEW["measure"],
                               factor=VIEW["factor"])
    files = rows[0]
    assert files["Goes in"] == "not recorded"
    assert files["Done to it"] == "not recorded"


def test_a_warning_carries_its_sentence_not_just_its_count(record):
    """'1 citation names nothing' without the name is a warning nobody can act on."""
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    _records.record_judgement(run_id, [_Result(recommendations=[
        _Rec(id="a0_priorities/9", citations=["dispersion"])]),
    ])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    links = {link.layer: link for link in _audit_trail.trail(
        fingerprint=FP, scope=VIEW["measure"], factor=VIEW["factor"], run=run)}
    warnings = [e for e in links["judgement"].of("done") if "nothing" in e.label]
    assert warnings, links["judgement"].lines()
    assert "dispersion" in warnings[0].detail


def test_the_report_gets_one_sentence_per_layer_not_the_whole_table(record):
    """`describe` feeds the issued report: it must read as prose, not as a dump."""
    run_id = _run(record)
    _records.record_findings(run_id, [_Finding("level|IP")])
    run = _records.runs(fingerprint=FP, limit=1)[0]
    sentences = _audit_trail.describe(_audit_trail.trail(
        fingerprint=FP, scope=VIEW["measure"], factor=VIEW["factor"], run=run))
    screen = [s for s in sentences if s.startswith("Statistical screen:")]
    assert screen and "produced 1 finding" in screen[0]
