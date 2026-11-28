"""
test_ask_plots.py — the chat's plot directive and the split from prose.

The chat model does not draw and cannot be trusted to: it names calculated findings
it was actually shown, and the dashboard draws those findings' own figures. So the
contract worth testing is small and load-bearing — recognising a plot request,
extracting the ``CHART:`` line without damaging the prose around it, and keeping
`CHART: none` from conjuring a figure out of nothing.
"""

from __future__ import annotations

import pytest

from pipeline.slides.slide_07_ask_data import _answer


@pytest.mark.parametrize("question", [
    "plot the Death A/E over time",
    "Can you Plot me a graph of IP by year?",
    "show me the chart for TPD",
    "visualise the termination curve",
])
def test_plot_requests_are_recognised(question):
    assert _answer.plot_requested(question)


@pytest.mark.parametrize("question", [
    "What is the Death incidence over time?",
    "which factor level carries the most excess?",
    "what would you not conclude from this view?",
])
def test_plain_questions_are_not_plot_requests(question):
    assert not _answer.plot_requested(question)


def test_chart_line_is_lifted_out_without_wounding_the_prose():
    text = ("Death ran hot in 2020–2022 (A/E 1.34, level|Death).\n\n"
            "CHART: level|Death, shape|Death\n")
    prose, ids = _answer.split_chart_line(text)
    assert ids == ["level|Death", "shape|Death"]
    assert "CHART" not in prose
    assert prose.startswith("Death ran hot")


def test_chart_none_requests_nothing():
    prose, ids = _answer.split_chart_line("Nothing fits this question.\nCHART: none")
    assert ids == []
    assert "CHART" not in prose


def test_no_chart_line_is_not_an_error():
    prose, ids = _answer.split_chart_line("a plain markdown answer")
    assert ids == [] and prose == "a plain markdown answer"


def test_a_turn_carries_its_chart_ids():
    answer = _answer.Answer(text="ok", charts=["level|Death"])
    assert answer.as_turn("plot it")["charts"] == ["level|Death"]
