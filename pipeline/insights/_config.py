"""
_config.py — Configuration for the LLM layer, resolved the same way the bundle path is.

Precedence matches ``pipeline.helpers._config``: environment variable, then the
``[llm]`` table of the repo-root ``config.toml``, then these defaults. The local
endpoint is the default because that is the deployment asked for; nothing here ever
sends data off the machine unless ``base_url`` is pointed at a remote host.

Two fields deserve explanation, because they are the "upper limit" requirement:

``max_tokens``
    Defaults to the sentinel ``"cap"``, meaning *whatever the server reports as its
    own ceiling*. That value is live, not guessed: the endpoint publishes
    ``max_tokens_cap`` at ``/v1/models`` and rejects anything above it with an
    explicit error. A hard-coded number would silently rot the moment the server is
    restarted with a different ``--max-tokens-cap``.

``context_length``
    Defaults to ``"auto"``, again read from the server (``context_length`` /
    ``max_model_len``). It is used only to keep ``prompt + max_tokens`` inside the
    window, so a huge prompt shrinks the completion allowance instead of failing.

API keys are never read from ``config.toml`` — only from the environment.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional

from pipeline.helpers._config import read_config_toml
from pipeline.helpers._logging import get_logger

# ``_protocol`` is imported inside the two methods that need it, not here: the provider
# package imports this module for ``Capabilities``, so a module-level import here is a
# cycle. The constants themselves live in ``_protocol`` because they describe a request,
# not a preference.

logger = get_logger(__name__)

#: Sentinel meaning "ask the server what its limit is and use that".
CAP = "cap"
AUTO = "auto"

#: The local model the dashboard is pointed at by default.
DEFAULT_BASE_URL = "http://192.168.1.59:8080"

DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "provider": "local_openai",
    "base_url": DEFAULT_BASE_URL,
    "model": "auto",
    "api_key_env": "INSIGHTS_LLM_API_KEY",
    # Generous on purpose. The prompt is a whole fact sheet and the model is a reasoning
    # one: measured on this bundle, one analyst call is ~18k prompt tokens and ~9k
    # completion tokens, of which ~8k are reasoning, at roughly 185 s. A short timeout
    # would make the configured completion ceiling meaningless, since the request is
    # killed long before the model stops.
    "timeout_s": 600,
    "temperature": 0.0,
    "max_tokens": CAP,
    "context_length": AUTO,
    # Analysts are independent calls, so they may be issued together. Measured on this
    # bundle the local server processes one request at a time, so more in flight only
    # queues; raise this for a batching server (vLLM-style) where it is a real speedup.
    "max_workers": 1,
    # Reasoning-token switch. Measured on this bundle with the full fact-sheet prompt:
    # reasoning off is ~30 s and ~1k completion tokens per analyst, reasoning on is
    # ~185 s and ~9k, for materially similar conclusions. Off is the default because a
    # button press should come back in seconds, not a quarter of an hour.
    "thinking": "off",
    # Ledger budget per prompt. Aggregate facts are short; this bounds a request
    # well inside the window without truncating a whole factor cut.
    "max_facts": 240,
    "max_retries": 1,
    # Which analysts a run actually calls, comma separated. The five framing analysts stay
    # on disk and runnable — nothing is deleted by leaving them out — but measurement across
    # seven recorded runs found `priorities` contributing no claim the other four had not
    # made, and `questions` contributing three restatements, so the default is the single
    # `reading` pass: one call, the material findings and the watch-outs, next steps included.
    # Set to "explanation,limits,next_steps,priorities,questions" for the old five-call pass.
    "analysts": "reading",
    # Which findings the model is shown. "material+watch" sends what the statistics layer
    # judged material plus the watch list: 23% of the block by characters and 26.3 s per call
    # against 41.0 s for everything. This changes what comes back, not any number — it is a
    # prompt change, so it takes the prompt version with it and new runs are not comparable
    # with runs recorded under a different scope. "all" restores every finding, including the
    # negative results and per-factor detail that make up 74% of the block.
    "prompt_findings": "material+watch",
    # Tool use stays off: the answer path must not be able to query anything the
    # transforms did not already produce.
    "allow_tools": False,
}

_ENV_MAP = {
    "enabled": "INSIGHTS_LLM_ENABLED",
    "provider": "INSIGHTS_LLM_PROVIDER",
    "base_url": "INSIGHTS_LLM_BASE_URL",
    "model": "INSIGHTS_LLM_MODEL",
    "max_tokens": "INSIGHTS_LLM_MAX_TOKENS",
    "context_length": "INSIGHTS_LLM_CONTEXT",
    "timeout_s": "INSIGHTS_LLM_TIMEOUT_S",
    "max_workers": "INSIGHTS_LLM_WORKERS",
    "thinking": "INSIGHTS_LLM_THINKING",
    "analysts": "INSIGHTS_LLM_ANALYSTS",
    "prompt_findings": "INSIGHTS_LLM_PROMPT_FINDINGS",
}

#: What a prompt may be shown, widest first. Narrowing the block is a prompt decision and
#: changes what the model says, so the label is stored with the call and compared on read.
FINDINGS_SCOPES = ("all", "material+watch", "material")


@dataclass(frozen=True)
class LLMConfig:
    """Immutable LLM settings. See module docstring for ``max_tokens``/``context_length``."""

    enabled: bool = True
    provider: str = "local_openai"
    base_url: str = DEFAULT_BASE_URL
    model: str = "auto"
    api_key_env: str = "INSIGHTS_LLM_API_KEY"
    timeout_s: float = 600.0
    temperature: float = 0.0
    max_tokens: Any = CAP
    context_length: Any = AUTO
    max_facts: int = 240
    max_retries: int = 1
    max_workers: int = 1
    thinking: str = "off"
    analysts: str = "reading"
    prompt_findings: str = "material+watch"
    allow_tools: bool = False

    # ----------------------------------------------------------------- derived
    def analyst_ids(self) -> tuple:
        """The analyst ids this configuration runs, in the order written."""
        return tuple(x.strip() for x in self.analysts.split(",") if x.strip())

    def api_key(self) -> str:
        """Bearer token from the environment, or empty for a keyless local server."""
        return os.environ.get(self.api_key_env, "").strip()

    def resolved_max_tokens(self, caps: Optional["Capabilities"] = None) -> int:
        """
        Completion ceiling to actually send, clamped to what the server allows.

        ``"cap"`` resolves to the server's reported ``max_tokens_cap``; a number
        resolves to that number but is still clamped down, because the server
        rejects an over-cap request outright rather than truncating it.
        """
        cap = caps.max_tokens_cap if caps else None
        if isinstance(self.max_tokens, str):
            value = cap or 8192
        else:
            try:
                value = int(self.max_tokens)
            except (TypeError, ValueError):
                value = cap or 8192
        if cap:
            value = min(value, cap)
        return max(1, value)

    def resolved_context(self, caps: Optional["Capabilities"] = None) -> int:
        """Window size used only for the prompt-plus-completion guard."""
        if isinstance(self.context_length, str):
            return int(caps.context_length) if caps else 8192
        try:
            return int(self.context_length)
        except (TypeError, ValueError):
            return int(caps.context_length) if caps else 8192

    def completion_room(self, prompt_tokens: int, caps: Optional["Capabilities"] = None) -> int:
        """
        Tokens of the window still free for an answer, once the prompt is counted.

        Deliberately *not* clamped to the completion cap and deliberately allowed to come
        back small or negative: "how much room is there" and "what should I ask for" are
        different questions, and conflating them is what hides the case where a prompt
        has eaten the window. The caller decides whether to shrink the ask or refuse.
        """
        from pipeline.insights.provider._protocol import WINDOW_RESERVE_TOKENS

        window = self.resolved_context(caps)
        return window - int(prompt_tokens) - WINDOW_RESERVE_TOKENS

    def completion_allowance(self, prompt_chars: int, caps: Optional["Capabilities"] = None) -> int:
        """
        Legacy character-based helper: ``max_tokens`` to send for a prompt this size.

        Prefer ``completion_room`` with a counted prompt. The estimate uses
        ``_CHARS_PER_TOKEN`` (1.25, measured on this repo's own fact-sheet text), which
        over-estimates tokens on purpose: this server answers an over-budget request
        with a 400 rather than truncating, so under-estimating is the dangerous error.
        """
        from pipeline.insights.provider._protocol import estimate_tokens

        ceiling = self.resolved_max_tokens(caps)
        room = self.completion_room(estimate_tokens("x" * int(prompt_chars)), caps)
        return max(256, min(ceiling, room))

    def signature(self) -> str:
        """Stable hash for cache keys: a model or budget change must not reuse answers."""
        payload = json.dumps(asdict(self), sort_keys=True, default=str)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Capabilities:
    """What the server says about itself, cached briefly rather than trusted forever."""

    model: str
    context_length: int
    max_tokens_cap: int
    max_tokens_default: int = 0
    source: str = "server"

    def describe(self) -> str:
        return (
            f"`{self.model}` · context {self.context_length:,} · "
            f"completion cap {self.max_tokens_cap:,}"
            + (" (from server)" if self.source == "server" else " (configured)")
        )


def load_llm_config(overrides: Optional[Dict[str, Any]] = None) -> LLMConfig:
    """
    Resolve the effective configuration.

    Returns
    -------
    LLMConfig
        Never raises: an unusable ``[llm]`` table falls back to the defaults with a
        logged warning, because a broken LLM stanza must not stop the dashboard.
    """
    raw: Dict[str, Any] = dict(DEFAULTS)
    table = read_config_toml().get("llm") or {}
    if not isinstance(table, dict):
        logger.warning("[llm] in config.toml is not a table; ignoring it")
        table = {}
    raw.update({k: v for k, v in table.items() if v is not None})

    for field, env in _ENV_MAP.items():
        value = os.environ.get(env)
        if value:
            raw[field] = value

    raw.update({k: v for k, v in (overrides or {}).items() if v is not None})

    try:
        return LLMConfig(
            enabled=_as_bool(raw["enabled"]),
            provider=str(raw["provider"]).strip().lower(),
            base_url=str(raw["base_url"]).strip().rstrip("/"),
            model=str(raw["model"]).strip(),
            api_key_env=str(raw["api_key_env"]).strip() or "INSIGHTS_LLM_API_KEY",
            timeout_s=float(raw["timeout_s"]),
            temperature=float(raw["temperature"]),
            max_tokens=_as_limit(raw["max_tokens"]),
            context_length=_as_limit(raw["context_length"]),
            max_facts=int(raw["max_facts"]),
            max_retries=int(raw["max_retries"]),
            max_workers=max(1, int(raw["max_workers"])),
            thinking=_as_thinking(raw["thinking"]),
            analysts=str(raw["analysts"]).strip() or "reading",
            prompt_findings=_as_scope(raw["prompt_findings"]),
            allow_tools=_as_bool(raw["allow_tools"]),
        )
    except (TypeError, ValueError) as exc:
        logger.error(f"Unusable [llm] config, falling back to defaults: {exc}", exc_info=True)
        return LLMConfig()


def _as_scope(value: Any) -> str:
    """One of ``FINDINGS_SCOPES``; anything unrecognised is the widest, because a typo in a
    config must not silently shrink what the model is allowed to see."""
    text = str(value).strip().lower().replace(" ", "").replace("material+watch", "material+watch")
    if text in ("all", "everything", "every", "full"):
        return "all"
    if text in ("material+watch", "material_watch", "material"):
        return "material+watch" if "watch" in text else "material"
    return "all"


def _as_thinking(value: Any) -> str:
    """
    ``"on"`` or ``"off"``, the two states the server understands.

    Written as a string rather than a bool because config.toml readers write both
    ``true`` and ``"off"`` and the distinction the server cares about is whether the
    chat template emits a thinking block at all.
    """
    if isinstance(value, bool):
        return "on" if value else "off"
    text = str(value).strip().lower()
    if text in ("on", "true", "1", "yes", "thinking", "full"):
        return "on"
    return "off"


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _as_limit(value: Any) -> Any:
    """Accept a plain integer or one of the sentinels; anything else means 'ask the server'."""
    if isinstance(value, str):
        text = value.strip().lower()
        if text in (CAP, AUTO, "max", "auto", "server"):
            return AUTO if text in ("auto", "server") else CAP
    try:
        return int(value)
    except (TypeError, ValueError):
        return AUTO
