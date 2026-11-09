"""
test_token_budget.py — how much of the window a request may have, and who says so.

This exists because of two measurements on the real server:

* the completion cap and window are **policy the server enforces by refusal** — ask for
  more than 65,536 completion tokens and it answers 400, it does not truncate;
* a character estimate is wrong on this repo's own fact-sheet text by about 3x
  (dense numeric ledger lines measure **1.28 characters per token**, not 4), and the
  naive direction of that error asks for more room than the window holds.

So the rules under test are: count rather than guess, ask for as much as is allowed and
no more, refuse before sending when there is no room, and never let a cut-off answer be
presented as a complete one.

No network: every provider here has its transport replaced.
"""

from __future__ import annotations

import json

import pytest

from pipeline.insights._config import Capabilities, LLMConfig
from pipeline.insights.provider._protocol import (
    MIN_COMPLETION_ROOM,
    PromptTooLarge,
    WINDOW_RESERVE_TOKENS,
    estimate_tokens,
)
from pipeline.insights.provider.local_openai import LocalOpenAIProvider

#: One ledger line as ``_ledger`` actually emits it, measured at 1.28 chars/token.
LEDGER_LINE = "LEVEL IP|612|517.3|1.184|1.02|1.37|41208|0.87"

CAPS = Capabilities(model="test-model", context_length=100_000, max_tokens_cap=8_000)


class FakeServer(LocalOpenAIProvider):
    """A provider whose transport is a list of scripted replies."""

    def __init__(self, cfg, replies=None):
        super().__init__(cfg)
        self.replies = list(replies or [])
        self.calls = []
        self._caps = Capabilities(model="test-model", context_length=262_144,
                                  max_tokens_cap=65_536)

    def capabilities(self):
        return self._caps

    def _request(self, method, path, payload=None, timeout=None):
        self.calls.append((method, path, payload))
        for i, reply in enumerate(self.replies):
            if reply is None:
                continue
            match = reply.get("__path__")
            if match is None or match == path:
                self.replies[i] = None
                if reply.get("__raise__"):
                    raise reply["__raise__"]
                return reply
        raise AssertionError(f"unexpected call: {path}")


# ─────────────────────────────────────────────────────────── the estimate
def test_the_fallback_estimate_over_estimates_dense_lines():
    """
    A hand count must never be *smaller* than the real token count.

    Under-estimating is the dangerous direction on a server that refuses rather than
    truncates, so the fallback constant sits below every measured characters-per-token
    ratio (1.28 on ledger lines, ~4.0 on prose).
    """
    text = LEDGER_LINE * 200
    measured_ratio = 1.28          # counted against the real server, this session
    assert estimate_tokens(text) >= int(len(text) / measured_ratio), (
        "the fallback estimate is below the measured token count; a request sized from "
        "it would ask for room the window does not have"
    )


def test_the_estimate_is_not_absurdly_conservative_for_prose():
    """Over-estimating prose is safe but must not waste a third of the window."""
    prose = "The loss ratio has drifted upward since the second quarter. " * 40
    assert estimate_tokens(prose) < len(prose)       # still under one token per char


# ──────────────────────────────────────────────────────────────── the room
def test_room_is_the_window_less_the_prompt_less_a_margin():
    cfg = LLMConfig()
    assert cfg.completion_room(1_000, CAPS) == 100_000 - 1_000 - WINDOW_RESERVE_TOKENS


def test_room_may_come_back_small_or_negative():
    """
    Deliberate: "how much room" and "what should I ask for" are different questions.

    Clamping here would hide the case where a prompt has eaten the window, which is
    exactly the case a user needs told about.
    """
    cfg = LLMConfig()
    assert cfg.completion_room(99_950, CAPS) <= 0
    assert cfg.completion_room(99_600, CAPS) < MIN_COMPLETION_ROOM


def test_allowance_never_asks_for_more_than_the_cap():
    cfg = LLMConfig(max_tokens="cap")
    assert cfg.resolved_max_tokens(CAPS) == 8_000
    assert LLMConfig(max_tokens=999_999).resolved_max_tokens(CAPS) == 8_000


def test_the_legacy_character_helper_still_shrinks_for_big_prompts():
    cfg = LLMConfig(max_tokens="cap", context_length=1_000)
    assert cfg.completion_allowance(prompt_chars=24_000, caps=CAPS) >= 256


# ───────────────────────────────────────────── counting with the server's help
def test_counting_uses_the_servers_own_counter():
    server = FakeServer(LLMConfig(), replies=[{"__path__": "/v1/messages/count_tokens",
                                               "input_tokens": 4_200}])
    messages = [{"role": "user", "content": "counting probe one"}]
    assert server.count_tokens(messages) == 4_200


def test_an_identical_prompt_is_counted_once():
    server = FakeServer(LLMConfig(), replies=[{"__path__": "/v1/messages/count_tokens",
                                               "input_tokens": 900}])
    messages = [{"role": "user", "content": "counting probe two"}]
    server.count_tokens(messages)
    server.count_tokens(messages)
    assert len([c for c in server.calls if c[1] == "/v1/messages/count_tokens"]) == 1


def test_a_server_without_a_counter_falls_back_and_stops_asking():
    from pipeline.insights.provider._protocol import ProviderUnavailable

    server = FakeServer(LLMConfig(), replies=[{"__path__": "/v1/messages/count_tokens",
                                               "__raise__": ProviderUnavailable("404")}])
    messages = [{"role": "user", "content": "counting probe three"}]
    guess = server.count_tokens(messages)
    assert guess == estimate_tokens(json.dumps(messages, ensure_ascii=False))
    server.count_tokens(messages)
    assert len([c for c in server.calls if c[1] == "/v1/messages/count_tokens"]) == 1, (
        "a server that has no counter should be asked once, not once per request"
    )


# ───────────────────────────────────────────────── the request budget itself
def test_a_request_asks_for_the_whole_cap_when_the_window_allows_it():
    """The configured default is "as much as the server allows", so it must ask for it."""
    server = FakeServer(
        LLMConfig(max_tokens="cap", context_length="auto"),
        replies=[{"__path__": "/v1/messages/count_tokens", "input_tokens": 5_000},
                 {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                  "usage": {"prompt_tokens": 5_000, "completion_tokens": 3,
                            "total_tokens": 5_003},
                  "model": "test-model"}],
    )
    response = server.complete("system prompt one", "question one")
    assert response.max_tokens_sent == 65_536
    sent = [c for c in server.calls if c[1] == "/v1/chat/completions"][0][2]
    assert sent["max_tokens"] == 65_536
    assert response.prompt_tokens == 5_000
    assert not response.truncated


def test_the_completion_shrinks_to_fit_a_large_prompt():
    """250,000 of a 262,144 window leaves ~12k, so 65,536 must not be asked for."""
    server = FakeServer(
        LLMConfig(max_tokens="cap", context_length="auto"),
        replies=[{"__path__": "/v1/messages/count_tokens", "input_tokens": 250_000},
                 {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                  "usage": {"prompt_tokens": 250_000}, "model": "test-model"}],
    )
    response = server.complete("system prompt two", "question two")
    assert 10_000 < response.max_tokens_sent < 12_144
    assert response.max_tokens_sent + 250_000 <= 262_144


def test_a_prompt_that_has_eaten_the_window_is_refused_before_sending():
    server = FakeServer(
        LLMConfig(max_tokens="cap", context_length="auto"),
        replies=[{"__path__": "/v1/messages/count_tokens", "input_tokens": 262_140}],
    )
    with pytest.raises(PromptTooLarge) as exc:
        server.complete("system prompt three", "question three")
    message = str(exc.value)
    assert "262,144" in message and "max_facts" in message
    assert not [c for c in server.calls if c[1] == "/v1/chat/completions"], (
        "a doomed request must be refused, not sent and watched to fail"
    )


# ────────────────────────────────────────────────────────── truncation
CUT_REPLY = {"choices": [{"message": {"content": '{"recommendations": [{"hea'},
                       "finish_reason": "length"}],
         "usage": {"completion_tokens": 8_000}, "model": "test-model"}


def test_a_cut_off_answer_is_marked_as_truncated():
    server = FakeServer(LLMConfig(), replies=[
        {"__path__": "/v1/messages/count_tokens", "input_tokens": 100}, CUT_REPLY])
    assert server.complete("system prompt four", "question four").truncated


def test_a_cut_off_json_is_not_retried():
    """Retrying an identical request gets an identical cut. Say what to change instead."""
    server = FakeServer(LLMConfig(max_retries=2), replies=[
        {"__path__": "/v1/messages/count_tokens", "input_tokens": 100}, CUT_REPLY])
    from pipeline.insights.provider._protocol import MalformedOutput

    with pytest.raises(MalformedOutput, match="completion budget"):
        server.complete_json("system prompt five", "question five")
    assert len([c for c in server.calls if c[1] == "/v1/chat/completions"]) == 1


def test_a_truncated_analyst_is_reported_failed_not_short():
    """A partial list of recommendations looks like a modest opinion, not a failure."""
    from pipeline.slides.slide_06_llm_recommendations._schema import AnalystResult

    cut = AnalystResult(analyst="level", finish_reason="length", max_tokens_sent=65_536)
    whole = AnalystResult(analyst="level", finish_reason="stop")
    assert cut.truncated and not whole.truncated
    assert cut.to_dict()["finish_reason"] == "length"
    assert cut.to_dict()["max_tokens_sent"] == 65_536


def test_a_cut_chat_answer_reaches_the_page_flagged():
    from pipeline.slides.slide_07_ask_data._answer import Answer

    turn = Answer(text="A/E held at", truncated=True, prompt_tokens=12_345).as_turn("why?")
    assert turn["truncated"] is True
