"""Tests for the count-on-repeat consensus: what a sampling is, and what may be pooled."""
import pytest

from pipeline.insights._records import JudgementRow
from pipeline.slides.slide_06_llm_recommendations import _consensus as cons


def row(batch, analyst, subject, headline, *, priority=1, version="1", ok=True):
    return JudgementRow(id=abs(hash((batch, analyst, headline))) % 10_000, run_id=24, batch=batch,
                        analyst=analyst, rec_id="r", priority=priority, subject=subject,
                        headline=headline, citations=[], unsourced=[], model="m",
                        prompt_version=version, ok=ok, error="", created="2026-11-09T15:00:00")


def test_a_run_of_five_analysts_is_one_sampling_not_five():
    """Five analysts agreeing is one run agreeing; counting them would inflate every share."""
    same = "TPD shows a +87% drift across the window"
    sam = cons.samplings([
        row("b1", "explanation", "TPD", same), row("b1", "limits", "TPD", same),
        row("b1", "priorities", "TPD", same), row("b2", "reading", "TPD", same),
    ])
    found = cons.claims(sam, "TPD")
    assert found[0].count == 2 and found[0].total_samplings == 2
    assert found[0].share == 1.0


def test_an_answer_repeated_in_one_batch_counts_once_even_with_different_wording():
    sam = cons.samplings([row("b1", "reading", "TPD", "TPD drifts up by 87% over 2015 to 2024"),
                          row("b1", "reading", "TPD", "the deterioration across 2015 is +87%")])
    assert cons.claims(sam, "TPD")[0].count == 1


def test_wilson_says_a_small_sample_is_not_a_majority():
    point, lower, upper = cons.wilson(3, 7)
    assert 0.42 < point < 0.44 and lower < 0.5 < upper, "3 of 7 cannot be called a minority"
    assert cons.wilson(41, 100)[1] < 0.5 < cons.wilson(41, 100)[2]
    assert cons.wilson(71, 100)[1] > 0.5, "71 of 100 is firmly over half"
    assert cons.wilson(0, 0) == (0.0, 0.0, 0.0)


def test_confidence_rule_and_share_rule_disagree_exactly_where_the_sample_is_thin():
    claims = [cons.Claim(identity="a", subject="TPD", samplings=("1", "2", "3", "4"),
                         total_samplings=7, analysts=("reading",), wordings=("x",),
                         figures=(), kind=cons.KIND_FACT),
              cons.Claim(identity="b", subject="TPD", samplings=tuple(map(str, range(71))),
                         total_samplings=100, analysts=("reading",), wordings=("y",),
                         figures=(), kind=cons.KIND_FACT)]
    loose = [c.identity for c in cons.split(claims, share=0.5)[0]]
    strict = [c.identity for c in cons.split(claims, share=0.5, require_confidence=True)[0]]
    assert set(loose) == {"a", "b"}, "4 of 7 clears a plain half"
    assert strict == ["b"], "and fails the same question asked with its uncertainty attached"


def test_a_task_below_the_line_is_listed_and_a_claim_below_it_is_hidden():
    task = cons.Claim(identity="check the mix", subject="TPD", samplings=("1",),
                      total_samplings=10, analysts=("reading",), wordings=("check the mix",),
                      figures=(), kind=cons.KIND_TASK)
    fact = cons.Claim(identity="the drift is accelerating", subject="TPD", samplings=("1",),
                      total_samplings=10, analysts=("reading",), wordings=("accelerating",),
                      figures=(), kind=cons.KIND_FACT)
    adopted, exempt, hidden = cons.split([task, fact], share=0.5)
    assert adopted == [] and exempt == [task] and hidden == [fact]
    assert cons.split([task, fact], share=0.5, tasks_exempt=False)[2] == [task, fact]


def test_incomparable_samplings_are_set_aside_and_counted_out_loud():
    """Five analysts on every finding is a different question from one pass on the material ones."""
    old = [row("old", "limits", "TPD", "TPD drifts up", version="2"),
           row("old", "questions", "TPD", "TPD drifts up", version="2")]
    new = [row("new", "reading", "TPD", "TPD drifts up", version="1")]
    keep, set_aside = cons.comparable(cons.samplings(old + new), prompt_versions=["1"],
                                      analysts=["reading"])
    assert list(keep) == ["new"] and list(set_aside) == ["old"]
    assert "as well" in set_aside["old"]


def test_a_prompt_version_bump_alone_makes_a_sampling_incomparable():
    rows = [row("b1", "reading", "TPD", "TPD drifts up", version="1"),
            row("b2", "reading", "TPD", "TPD drifts up", version="2")]
    keep, set_aside = cons.comparable(cons.samplings(rows), prompt_versions=["2"],
                                      analysts=["reading"])
    assert list(keep) == ["b2"] and "v1" in set_aside["b1"]


def test_clustering_is_keyword_matching_and_says_so_in_the_label():
    """The rule is printed and inspectable; a hidden model doing the grouping would not be."""
    assert cons.claim_identity(cons.concepts_in("a shock rather than a drift"), "TPD") == \
        "the excess is a 2020–2022 shock, not a drift"
    assert cons.claim_identity(cons.concepts_in("a +87% drift across 2015 to 2024"), "TPD") == \
        "TPD drifts up across 2015 to 2024"
    assert cons.claim_identity((), "TPD").startswith("something else about")


def test_kind_comes_from_the_wording_not_from_who_said_it():
    assert cons.kind_of(["Check the mix by Gender and Premium Type"]) == cons.KIND_TASK
    assert cons.kind_of(["the estimate is at best a guess"]) == cons.KIND_CAUTION
    assert cons.kind_of(["TPD runs at 1.30× expected"]) == cons.KIND_FACT
    # The old five-analyst records keep their authorship rule, so history is not relabelled.
    assert cons.kind_of(["anything"], ["next_steps"]) == cons.KIND_TASK
    assert cons.kind_of(["anything"], ["limits"]) == cons.KIND_CAUTION


def test_a_failed_analyst_contributes_no_sampling():
    sam = cons.samplings([row("b1", "reading", "TPD", "", ok=False)])
    assert sam == {} and cons.claims(sam, "TPD") == []


@pytest.mark.parametrize("hits,total,adopt", [(4, 7, True), (3, 7, False), (5, 10, True)])
def test_the_default_line_is_a_plain_majority_of_samplings(hits, total, adopt):
    claim = cons.Claim(identity="x", subject="TPD", samplings=tuple(map(str, range(hits))),
                       total_samplings=total, analysts=("reading",), wordings=("w",),
                       figures=(), kind=cons.KIND_FACT)
    assert (claim in cons.split([claim], share=cons.DEFAULT_SHARE)[0]) is adopt
