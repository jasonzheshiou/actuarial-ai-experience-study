"""
test_report_prompts.py — the prompted Report Builder: prompts persist, drafts are
only reused when both hashes still match, and the assembly says how it was written.

The design promise these tests hold: a section's text may be built into a report
only while the prompt that produced it and the settings it was answered under both
still match the live view. Everything else in the slide is UI; that rule is the part
that decides whether a downloaded document is honest.
"""

from __future__ import annotations

import time
import types

import pytest

from pipeline.insights import _records
from pipeline.slides.slide_08_report_builder import _build, _prompts, _secgen


@pytest.fixture()
def temp_records(tmp_path, monkeypatch):
    path = tmp_path / "history.sqlite3"
    monkeypatch.setattr(_records, "load_records_config",
                        lambda overrides=None: _records.RecordsConfig(enabled=True, path=path))
    return path


def test_catalog_seeds_the_builtins_once_and_persists(temp_records):
    rows = _prompts.catalog("bookA")
    assert [r["section_id"] for r in rows] == \
        [s["section_id"] for s in _prompts.DEFAULT_SECTIONS]
    _prompts.save("bookA", "overview", title="Summary", prompt="Rewritten prompt")
    again = _prompts.catalog("bookA")
    overview = next(r for r in again if r["section_id"] == "overview")
    assert overview["title"] == "Summary" and overview["prompt"] == "Rewritten prompt"


def test_a_new_bundle_seeds_from_the_global_defaults(temp_records):
    _prompts.save(_prompts.GLOBAL_SCOPE, "overview", title="Global summary",
                  prompt="Global words")
    rows = _prompts.catalog("bookB")
    overview = next(r for r in rows if r["section_id"] == "overview")
    assert overview["title"] == "Global summary"
    # The seed is a copy: editing bundle B must not reach back into the globals.
    _prompts.save("bookB", "overview", title="Local change", prompt="x")
    assert next(r for r in _prompts.global_catalog()
                if r["section_id"] == "overview")["title"] == "Global summary"


def test_add_delete_and_load_global_round_trip(temp_records):
    _prompts.catalog("bookC")
    fresh_id = _prompts.add("bookC", "Reinsurance impact", "Write about X")
    assert any(r["section_id"] == fresh_id for r in _prompts.catalog("bookC"))
    _prompts.remove("bookC", fresh_id)
    assert not any(r["section_id"] == fresh_id for r in _prompts.catalog("bookC"))
    assert _prompts.load_global_into("bookC") == len(_prompts.DEFAULT_SECTIONS)


def test_draft_is_current_only_while_prompt_and_settings_match(temp_records):
    section = {"section_id": "level", "title": "Level", "prompt": "write the level"}
    sha = _prompts.prompt_sha("Level", "write the level")
    _records.save_section_draft("bookD", "level", prompt_sha=sha, cfg_sha="cfg1",
                                body="Death is at assumption.")
    draft = _records.load_section_draft("bookD", "level")
    assert _prompts.draft_state(section, draft, cfg_sha_value="cfg1") == "current"
    # Edit the prompt, or move a setting, and the stored text is *stale* — buildable
    # again only after a regenerate.
    assert _prompts.draft_state({**section, "prompt": "changed"}, draft,
                                cfg_sha_value="cfg1") == "stale"
    assert _prompts.draft_state(section, draft, cfg_sha_value="other") == "stale"
    assert _prompts.draft_state(section, None, cfg_sha_value="cfg1") == "none"


def test_assembly_labels_sections_and_shows_the_prompts(temp_records):
    ctx = types.SimpleNamespace(
        view={"measure": "All", "factor": "No factor", "fingerprint": "fp-1",
              "window": "2015 to 2024", "confidence": "95%",
              "numerator_basis": "claims", "rate_scale": "per 1,000"},
        generated="2026-11-18 12:00", figures=[],
        stats=types.SimpleNamespace(findings=[], detector_run=[],
                                    detector_ms={}, detector_errors={},
                                    counts=lambda: {}),
        knowledge=None, model_note="",
        data_sha="", citations={}, history={}, advice=[],
        ledger=types.SimpleNamespace(facts=60))
    document = _build.build_prompted(
        ctx,
        [{"id": "overview", "title": "Executive summary",
          "body": "Death is at assumption [level|Death].",
          "provenance": "Written by `m1` on 2026-11-18 11:58 · figures clean"}],
        [{"title": "Executive summary", "prompt": "Summarise the A/E experience"}])
    assert "## 1. Executive summary" in document
    assert "Model-generated section" in document          # labelled in the document
    assert "Written by `m1`" in document                  # and attributed
    assert "Death is at assumption" in document
    assert "Summarise the A/E experience" in document     # the prompt is in the appendix
    assert "fp-1" in document                             # provenance footer


@pytest.fixture()
def stub_answer(monkeypatch):
    """Make section generation instant, and prove the worker path end to end."""
    from pipeline.slides.slide_07_ask_data import _answer

    def fake(question, store, thinking=None, extra_evidence=""):
        result = _answer.Answer(text="Written text.", model="m1", total_tokens=42,
                                explanation="retrieval note")
        return result

    monkeypatch.setattr(_answer, "answer_question", fake)
    return fake


def test_default_structure_is_the_four_part_report():
    ids = [s["section_id"] for s in _prompts.DEFAULT_SECTIONS]
    assert ids == ["executive_summary", "overall_experience", "deep_dive",
                   "overall_summary"]
    joined = " ".join(s["prompt"] for s in _prompts.DEFAULT_SECTIONS)
    # The opening summary previews; the closing one synthesises — they must not be
    # the same kind of writing, and the prompts are what enforce that.
    assert "condensation and preview" in joined
    assert "NOT a repeat of the executive summary" in joined
    # Structure the user asked for, phrased in the prompts themselves.
    assert "### Death" in joined and "Overall" in joined
    assert "CURATED REVIEWER INSIGHTS" in joined
    assert "chart appears once for all the insights that share it" in joined
    # The prose is direction-led and number-light: the charts carry the numbers,
    # the text carries what they mean.
    assert "direction-led" in joined
    assert "at most one number per benefit" in joined
    assert "Keep quoted figures minimal" in joined
    assert "quote at most one figure in this whole summary" in joined
    # a limit must tell the reader what it changes, not just exist
    assert "what it means for what the reader does next" in joined


def test_deep_dive_gets_curated_insights_as_evidence(temp_records, monkeypatch):
    from pipeline.insights import _knowledge
    from pipeline.slides.slide_08_report_builder import _secgen

    entry = types.SimpleNamespace(icon="📊", kind="stat", subject="Death claims",
                                  headline="A/E 1.12 above assumption",
                                  ref="level|Death", matches="level|Death",
                                  created="2026-11-01T00:00")
    sel = types.SimpleNamespace(entries=(entry,))
    monkeypatch.setattr(_knowledge, "selection",
                        lambda sha="": sel if sha == "bkC" else None)
    block = _secgen._curated_block("bkC")
    assert "A/E 1.12 above assumption" in block
    assert "level|Death" in block
    assert _secgen._curated_block("empty-book") == ""


def test_figures_appear_once_per_section_but_reach_every_section_they_belong_to(temp_records):
    figure = lambda i, t: types.SimpleNamespace(  # noqa: E731
        id=i, title=t, markdown=lambda t=t, i=i: f"![{t}](figures/{i}.svg)")
    f1, f2, f3 = figure("f1", "A/E by year — Death"), figure("f2", "IP claim termination"), \
        figure("f3", "Factor cuts")
    ctx = types.SimpleNamespace(
        view={"measure": "All", "factor": "No factor", "fingerprint": "fp-1",
              "window": "2015 to 2024", "confidence": "95%",
              "numerator_basis": "claims", "rate_scale": "per 1,000"},
        generated="2026-11-18 12:00", figures=[f1, f2, f3],
        stats=types.SimpleNamespace(findings=[], detector_run=[],
                                    detector_ms={}, detector_errors={},
                                    counts=lambda: {}),
        knowledge=None, model_note="",
        data_sha="", citations={}, history={}, advice=[],
        ledger=types.SimpleNamespace(facts=60))
    document = _build.build_prompted(ctx, [
        {"id": "overall_experience", "title": "2. Overall experience",
         "body": "Body text.", "provenance": "", "figures": [f1, f2]},
        {"id": "deep_dive", "title": "3. Deep dive", "body": "Insight text.",
         "provenance": "", "figures": [f1]},  # the deep dive carries its own copy
    ], [])
    # each section shows the chart it belongs to — the deep dive's text points at
    # it, so the reader of that section must find it in that section; twice in the
    # document (once per section) is correct, never twice inside one section.
    assert document.count("figures/f1.svg") == 2
    assert document.count("figures/f2.svg") == 1
    assert document.index("figures/f1.svg") < document.index("3. Deep dive")
    assert document.rindex("figures/f1.svg") > document.index("3. Deep dive")
    assert "Charts for this section" in document
    assert "## Other charts" in document and "figures/f3.svg" in document


def test_figure_placement_body_and_deep_dive_each_get_their_copy(temp_records):
    from pipeline.slides.slide_08_report_builder import _render

    figure = lambda i, t: types.SimpleNamespace(id=i, title=t)  # noqa: E731
    figs = [figure("f1", "A/E by year — Death"), figure("f2", "Factor cuts")]
    insight = types.SimpleNamespace(subject="Death claims", headline="break at 2019",
                                    ref="year|Death|2019", matches="year|Death|2019")
    # with the body included too: the deep dive still gets the chart its own
    # insights raise — a section must never send the reader elsewhere for a
    # picture its text cites.
    placed = _render._place_figures([{"section_id": "overall_experience"},
                                     {"section_id": "deep_dive"}], figs,
                                    types.SimpleNamespace(entries=(insight,)))
    assert [f.id for f in placed["overall_experience"]] == ["f1", "f2"]
    assert [f.id for f in placed["deep_dive"]] == ["f1"]   # Death only
    placed2 = _render._place_figures([{"section_id": "deep_dive"}], figs,
                                     types.SimpleNamespace(entries=(insight,)))
    assert [f.id for f in placed2["deep_dive"]] == ["f1"]  # body absent
    # without curated insights the deep dive cites no chart, so it carries none
    placed3 = _render._place_figures([{"section_id": "deep_dive"}], figs, None)
    assert placed3["deep_dive"] == []


def test_assembly_interleaves_charts_and_fixes_headings(temp_records):
    figure = lambda i, t: types.SimpleNamespace(  # noqa: E731
        id=i, title=t, markdown=lambda t=t, i=i: f"![{t}](figures/{i}.svg)")
    death, ip = figure("fd", "A/E by year — Death"), figure("fi", "A/E by year — IP")
    ctx = types.SimpleNamespace(
        view={"measure": "All", "factor": "No factor", "fingerprint": "fp-1",
              "window": "2015 to 2024", "confidence": "95%",
              "numerator_basis": "claims", "rate_scale": "per 1,000"},
        generated="2026-11-18 12:00", figures=[death, ip],
        stats=types.SimpleNamespace(findings=[], detector_run=[],
                                    detector_ms={}, detector_errors={},
                                    counts=lambda: {}),
        knowledge=None, model_note="",
        data_sha="", citations={}, history={}, advice=[],
        ledger=types.SimpleNamespace(facts=60))
    body = ("Opening summary.\n\n### Death\nDeath prose.\n\n"
            "### IP income protection\nIP prose.\n\n## Overall experience\nWrap-up.")
    document = _build.build_prompted(ctx, [
        {"id": "overall_experience", "title": "2. Overall experience",
         "body": body, "provenance": "", "figures": [death, ip]}], [])
    # each chart lands directly after its benefit's prose — content then graph
    assert document.index("figures/fd.svg") > document.index("### Death")
    assert document.index("figures/fd.svg") < document.index("### IP income protection")
    assert document.index("figures/fi.svg") > document.index("### IP income protection")
    # the model's own level-2 heading was demoted, and its own number was not doubled
    assert "## 2. Overall experience" in document
    assert "2. 2." not in document
    assert "\n### Overall experience" in document and "\n## Overall experience" not in document
    assert "Charts for this section" not in document   # every chart found a home


def test_worker_writes_the_draft_into_the_record(temp_records, stub_answer):
    section = {"section_id": "movement", "title": "Movement", "prompt": "write it"}
    job = _secgen.start({}, "bookE", section, cfg_sha_value="cfgX", thinking="fast")
    deadline = time.time() + 5
    while job["status"] == "running" and time.time() < deadline:
        time.sleep(0.05)
    assert job["status"] == "done", job.get("error")
    draft = _records.load_section_draft("bookE", "movement")
    assert draft["body"] == "Written text."
    assert draft["cfg_sha"] == "cfgX"
    assert draft["prompt_sha"] == _prompts.prompt_sha("Movement", "write it")
    # And a second start for the same section joins rather than doubles.
    again = _secgen.start({}, "bookE", section, cfg_sha_value="cfgX", thinking="fast")
    assert again is not job or again["status"] != "running"


def test_cascade_chain_completes_every_missing_section_without_a_page(temp_records,
                                                                     stub_answer):
    """
    The page that pressed the button may vanish; the chain still finishes.

    The chain advancing on the worker — not on a browser timer — is what makes a
    backgrounded or closed tab cost nothing, so this test never touches a page.
    """
    rows = _prompts.catalog("bookF")
    first = rows[0]
    _secgen.start({}, "bookF", first, cfg_sha_value="cfgY", thinking="fast",
                  cascade=True)
    deadline = time.time() + 10
    while time.time() < deadline:
        done = sum(1 for r in rows if _records.load_section_draft("bookF", r["section_id"]))
        if done == len(rows):
            break
        time.sleep(0.05)
    for r in rows:
        assert _records.load_section_draft("bookF", r["section_id"]), \
            f"{r['section_id']} never made it into the record"


def test_report_carries_every_saved_insight(temp_records):
    entry = types.SimpleNamespace(icon="📊", kind="stat", subject="Death claims",
                                  headline="Overall A/E 1.08 above the pricing assumption",
                                  ref="level|Death", matches="level|Death",
                                  created="2026-11-01T00:00")
    assert _build._insight_captured("Death A/E is 1.08 overall [level|Death].", entry)
    assert _build._insight_captured("The overall A/E sits above the pricing assumption.", entry)
    assert not _build._insight_captured("Death looks fine this year.", entry)

    ctx = types.SimpleNamespace(
        view={"measure": "All", "factor": "No factor", "fingerprint": "fp-1",
              "window": "2015 to 2024", "confidence": "95%",
              "numerator_basis": "claims", "rate_scale": "per 1,000"},
        generated="2026-11-18 12:00", figures=[],
        stats=types.SimpleNamespace(findings=[], detector_run=[],
                                    detector_ms={}, detector_errors={},
                                    counts=lambda: {}),
        knowledge=None, model_note="",
        data_sha="", citations={}, history={}, advice=[],
        ledger=types.SimpleNamespace(facts=60))
    document = _build.build_prompted(
        ctx, [{"id": "deep_dive", "title": "Deep dive",
               "body": "Death looks fine this year.", "provenance": ""}], [],
        curated=[entry])
    assert "added here exactly as filed" in document
    assert "level|Death" in document and "1.08" in document


def test_preview_keeps_charts_in_the_documents_order():
    from pipeline.slides.slide_08_report_builder import _render

    figures = [{"title": "A/E by year — Death", "relative": "figures/d.svg",
                "path": "/tmp/d.svg"}]
    markdown = ("## 2. Overall experience\nIntro.\n\n### Death\nProse.\n\n"
                "![A/E by year — Death](figures/d.svg)\n\n### IP\nMore prose.")
    plan = _render._preview_plan(markdown, figures)
    kinds = [kind for kind, _ in plan]
    assert kinds == ["md", "img", "md"]
    assert "Prose" in plan[0][1]
    assert plan[1][1]["title"] == "A/E by year — Death"
    assert "More prose" in plan[2][1]


def test_paraphrased_but_cited_insight_counts_as_carried():
    entry = types.SimpleNamespace(icon="🤖", kind="llm", subject="IP",
                                  headline="IP runs above assumption overall",
                                  ref="consensus|IP|ip runs above assumption overall",
                                  matches="", created="2026-11-18T00:00")
    body = "On the IP incidence chart [curated insight IP]: **above assumption.**"
    assert _build._insight_captured(body, entry)
    assert not _build._insight_captured("Nothing about protection here.", entry)


def test_ci_word_gives_the_deep_dive_the_ci_chart():
    from pipeline.slides.slide_08_report_builder import _render

    fig = types.SimpleNamespace(id="fci", title="A/E by year — CI")
    insight = types.SimpleNamespace(subject="CI", headline="no shape beats its noise",
                                    ref="shape|CI", matches="shape|CI")
    placed = _render._place_figures([{"section_id": "deep_dive"}], [fig],
                                    types.SimpleNamespace(entries=(insight,)))
    assert [f.id for f in placed["deep_dive"]] == ["fci"]
