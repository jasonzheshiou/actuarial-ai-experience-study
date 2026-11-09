"""
provider — transport registry.

Adding a model means dropping a file here with a ``name`` and a ``_post``; nothing in
any slide changes. Selection is by ``[llm].provider`` (or ``INSIGHTS_LLM_PROVIDER``),
and an unknown name is reported with the list of valid ones instead of silently
falling back, because a silent fallback to a different model in an actuarial review
is worse than an error.
"""

from __future__ import annotations

from typing import Dict, Type

from pipeline.insights.provider._protocol import (  # noqa: F401
    BaseProvider,
    LLMResponse,
    MalformedOutput,
    PromptTooLarge,
    ProviderError,
    ProviderUnavailable,
    estimate_tokens,
    MIN_COMPLETION_ROOM,
    extract_json,
)
from pipeline.insights.provider._stub import StubProvider
from pipeline.insights.provider.local_openai import LocalOpenAIProvider, probe

_PROVIDERS: Dict[str, Type[BaseProvider]] = {
    LocalOpenAIProvider.name: LocalOpenAIProvider,
    StubProvider.name: StubProvider,
}


def known_providers() -> list:
    """Selectable names for the settings UI."""
    return sorted(_PROVIDERS)


def get_provider(cfg) -> BaseProvider:
    """
    Instantiate the configured provider.

    Raises
    ------
    ValueError
        Unknown provider name. The caller shows this verbatim; guessing would hide a
        typo behind a model nobody chose.
    """
    key = (cfg.provider or "").strip().lower()
    if key not in _PROVIDERS:
        raise ValueError(
            f"Unknown LLM provider {cfg.provider!r}. Known: {', '.join(known_providers())}"
        )
    return _PROVIDERS[key](cfg)


__all__ = [
    "BaseProvider", "LLMResponse", "ProviderError", "ProviderUnavailable",
    "MalformedOutput", "PromptTooLarge", "MIN_COMPLETION_ROOM", "estimate_tokens", "extract_json", "get_provider",
    "known_providers", "probe", "LocalOpenAIProvider", "StubProvider",
]
