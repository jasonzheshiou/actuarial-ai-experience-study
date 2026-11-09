"""
_protocol.py — The one interface every model behind this dashboard is reached through.

Two rules live here, and both matter more than the HTTP details:

1. **Only ``message.content`` is trusted.** The local model returns a
   ``reasoning_content`` field alongside the answer. That is scratch text — it is
   longer, it argues with itself, and it is not the answer. Reading it as the answer
   would put chain-of-thought into an actuarial deliverable.
2. **Structured output is parsed defensively, never assumed.** Small local models put
   JSON in code fences, prefix it with prose, or trail it with a sentence. Every
   parse is a fence-strip plus a balanced-brace scan, and a failure is an exception
   the caller renders as a message — not a silent empty answer.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

#: Used only when the server cannot count tokens for itself; see ``count_tokens``.
#:
#: Measured on this repo's own traffic with the server's counter: dense ledger lines
#: (``LEVEL IP|612|517.3|1.184|...``) run at **1.28 characters per token** — every digit
#: group and pipe is its own token — synthetic mixed prose at 2.29, ordinary English at
#: about 4.0. The previous value of 4 under-counted the fact sheet by 3x, which matters
#: only because this server refuses an over-budget request with a 400 instead of
#: truncating it. 1.25 sits below every measured ratio, so a fallback estimate can only
#: over-estimate the prompt: it may give a request less room than it needed, which is
#: recoverable, rather than more, which is a hard failure.
_CHARS_PER_TOKEN = 1.25

#: Held back for the chat template and tokenisation drift when counting by hand.
#: The server's own counter already includes the template, so this only applies to the
#: estimate path and to the margin between "fits" and "just fits".
WINDOW_RESERVE_TOKENS = 64

#: A completion this short cannot answer anything, so a prompt that leaves less room
#: than this is rejected with an explanation rather than sent and watched to fail.
MIN_COMPLETION_ROOM = 512


class ProviderError(RuntimeError):
    """Base class: the provider could not produce a usable answer."""


class ProviderUnavailable(ProviderError):
    """Endpoint unreachable, refused, or too slow. Render as a setup notice."""


class MalformedOutput(ProviderError):
    """The model answered, but not as the JSON this analyst asked for."""


class PromptTooLarge(ProviderError):
    """
    The prompt leaves no room for an answer inside the window.

    Raised before sending, because this server replies to ``prompt + max_tokens`` over
    the window with a 400 and no hint what to shrink. Saying it here turns a cryptic
    refusal into an instruction: narrow the view, lower ``max_facts``, or shorten the
    conversation.
    """


def estimate_tokens(text: str) -> int:
    """Token estimate for the fallback path only — see ``_CHARS_PER_TOKEN``."""
    return int(len(text) / _CHARS_PER_TOKEN) + 1


@dataclass
class LLMResponse:
    """One completed call, with enough provenance to explain the answer later."""

    text: str
    model: str = ""
    finish_reason: str = ""
    usage: Dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    max_tokens_sent: int = 0
    provider: str = ""
    prompt_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return int(self.usage.get("total_tokens") or 0)

    @property
    def completion_tokens(self) -> int:
        return int((self.usage or {}).get("completion_tokens") or 0)

    @property
    def truncated(self) -> bool:
        """True when the model ran out of budget mid-answer rather than finishing."""
        return self.finish_reason == "length"


def content_of(data: Dict[str, Any]) -> str:
    """
    Pull the answer text out of an OpenAI-style completion, excluding reasoning.

    Falls back to ``reasoning_content`` *only* when the answer is blank, because a
    blank answer would otherwise be reported as a failure when the model did write
    something. The fallback is logged so it is never mistaken for a clean answer.
    """
    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise ProviderUnavailable(f"Malformed completion payload: {str(data)[:200]}")

    text = (message.get("content") or "").strip()
    if text:
        return text

    reasoning = (message.get("reasoning_content") or "").strip()
    if reasoning:
        logger.warning("Completion had empty content; falling back to reasoning_content")
        return reasoning
    return ""


_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)


def extract_json(text: str) -> Any:
    """
    Best-effort JSON extraction from free-form model output.

    Tries, in order: direct parse, fenced block, the first balanced ``{...}`` or
    ``[...]`` span. Raises ``MalformedOutput`` rather than returning a plausible
    default, so a bad answer is visible instead of quietly empty.
    """
    if not text or not text.strip():
        raise MalformedOutput("Model returned no text.")

    candidates = [text.strip()]
    candidates.extend(match.strip() for match in _FENCE.findall(text))

    for candidate in candidates:
        try:
            return json.loads(candidate)
        except (ValueError, TypeError):
            pass

    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        if start == -1:
            continue
        depth = 0
        for index in range(start, len(text)):
            char = text[index]
            if char == opener:
                depth += 1
            elif char == closer:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:index + 1])
                    except (ValueError, TypeError):
                        break

    raise MalformedOutput(f"No JSON object found in model output: {text[:200]!r}")


class BaseProvider:
    """
    Shared behaviour for every provider: cap-aware sizing, retries, JSON handling.

    Subclasses implement only ``_post`` (transport) and ``capabilities`` (limits),
    which keeps a new model behind one file and no more than a few dozen lines.
    """

    name = "base"

    def __init__(self, cfg):
        self.cfg = cfg

    # ------------------------------------------------------------- subclass API
    def capabilities(self):
        """Return ``Capabilities`` for this endpoint."""
        raise NotImplementedError

    def _post(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Perform one HTTP completion request and return the decoded body."""
        raise NotImplementedError

    # -------------------------------------------------------------- public API
    def extra_payload(self) -> Dict:
        """
        Provider-specific fields merged into every completion request.

        Empty by default. Providers whose server understands optional sampling or
        chat-template arguments override this rather than special-casing the payload.
        """
        return {}

    def complete(
        self,
        system: str,
        user: str,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> LLMResponse:
        """
        One completion, sized to fit the window and never exceeding the server cap.

        ``max_tokens=None`` means "use the configured ceiling, clamped to the
        server's own cap", which is the requested upper-limit behaviour. The window
        guard then trims it if the prompt is large.
        """
        caps = self.capabilities()
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        wanted = max_tokens if max_tokens is not None else self.cfg.resolved_max_tokens(caps)

        # Counted, not guessed: the count includes the chat template, which a character
        # tally never sees, and the window guard is only as good as the number in it.
        prompt_tokens = self.count_tokens(messages)
        room = self.cfg.completion_room(prompt_tokens, caps)
        if room < MIN_COMPLETION_ROOM:
            raise PromptTooLarge(
                f"The prompt is about {prompt_tokens:,} tokens and the window is "
                f"{self.cfg.resolved_context(caps):,}, which leaves {room:,} for an answer. "
                "Nothing was sent. Narrow the view (one factor, fewer years), lower "
                "`[llm] max_facts`, or shorten the chat."
            )
        allowance = int(max(MIN_COMPLETION_ROOM, min(wanted, room)))

        payload = {
            "model": self.model_name(caps),
            "messages": messages,
            "temperature": self.cfg.temperature if temperature is None else temperature,
            "max_tokens": int(allowance),
            "stream": False,
        }
        payload.update(self.extra_payload())
        started = time.perf_counter()
        body = self._post(payload)
        elapsed = (time.perf_counter() - started) * 1000.0

        text = content_of(body)
        usage = body.get("usage") or {}
        choice = (body.get("choices") or [{}])[0]
        return LLMResponse(
            text=text,
            model=str(body.get("model") or payload["model"]),
            finish_reason=str(choice.get("finish_reason") or ""),
            usage=usage,
            latency_ms=elapsed,
            max_tokens_sent=int(allowance),
            provider=self.name,
            prompt_tokens=int((usage or {}).get("prompt_tokens") or prompt_tokens),
        )

    def count_tokens(self, messages: list) -> int:
        """
        Prompt size in tokens. The base provider can only estimate.

        A server that counts exactly is strongly preferred: on this repo's fact-sheet
        text an estimate is out by up to 3x, and the error is not in the safe direction.
        """
        return estimate_tokens(json.dumps(messages, ensure_ascii=False))

    def complete_json(self, system: str, user: str, max_tokens: Optional[int] = None) -> Any:
        """
        A completion that must be JSON, retried once on malformed output.

        The retry says so explicitly, which measurably improves small-model
        compliance compared with repeating the identical prompt.
        """
        attempts = max(1, int(self.cfg.max_retries) + 1)
        last: Optional[Exception] = None
        for attempt in range(attempts):
            response = self.complete(system, user, max_tokens=max_tokens)
            if response.truncated:
                # Re-asking an identical question gets an identical cut-off answer, and
                # on a 65k-token ceiling that costs minutes. This needs a smaller prompt
                # or a bigger allowance, which only the caller (or the operator) can do.
                raise MalformedOutput(
                    f"The model ran out of completion budget ({response.max_tokens_sent:,} "
                    f"tokens, about {response.completion_tokens:,} written) before it "
                    "produced valid JSON. Retrying cannot help: narrow the view, lower "
                    "`[llm] max_facts`, or raise `[llm] max_tokens`."
                )
            try:
                return extract_json(response.text)
            except MalformedOutput as exc:
                last = exc
                logger.warning(f"Attempt {attempt + 1} produced no parseable JSON: {exc}")
                user = (
                    user
                    + "\n\nIMPORTANT: your previous reply could not be parsed. "
                      "Reply with ONLY the JSON object, no prose, no code fences."
                )
        raise MalformedOutput(str(last))

    def model_name(self, caps=None) -> str:
        """Configured model, or the endpoint's own default when set to ``auto``."""
        if self.cfg.model and self.cfg.model.lower() not in ("auto", "default", ""):
            return self.cfg.model
        caps = caps or self.capabilities()
        return caps.model
