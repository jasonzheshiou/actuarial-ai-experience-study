"""
_stub.py — Offline provider used by tests and as the no-endpoint fallback.

It does not invent an answer. For a structured request it echoes back the first JSON
example embedded in the prompt — the same schema the analyst instructed the model to
produce — so the whole path (prompt assembly → transport → fence-strip → schema
validation → rendering) is exercised without a network, while the *content* stays
obviously synthetic. A provider that returned fluent prose would make a green test
suite meaningless.
"""

from __future__ import annotations

import json
from typing import Any, Dict

from pipeline.insights._config import Capabilities
from pipeline.insights.provider._protocol import BaseProvider

_MARKER = "<<STUB ECHO>>"


def _first_json_span(text: str) -> str:
    """The first balanced ``{...}`` in the prompt, i.e. the schema example."""
    start = text.find("{")
    if start == -1:
        return '{"stub": true}'
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return '{"stub": true}'


class StubProvider(BaseProvider):
    """Deterministic, network-free. Output is the prompt's own schema example."""

    name = "stub"

    def capabilities(self) -> Capabilities:
        return Capabilities(
            model="stub-echo",
            context_length=1_000_000,
            max_tokens_cap=8192,
            source="stub",
        )

    def _post(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        user = payload["messages"][-1]["content"]
        text = user if _MARKER in user else _first_json_span(user)
        try:
            json.loads(text)
        except (ValueError, TypeError):
            text = '{"stub": true}'
        return {
            "model": "stub-echo",
            "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }

    @staticmethod
    def marker() -> str:
        """Token a test can embed to force a literal reply."""
        return _MARKER
