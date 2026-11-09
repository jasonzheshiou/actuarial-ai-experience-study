"""
local_openai.py — OpenAI-compatible provider for the LAN model (default deployment).

Stdlib ``urllib`` only: the layer must not add a dependency, and the surface actually
used is two endpoints. Works against any server exposing
``GET /v1/models`` and ``POST /v1/chat/completions``.

Limits are read from the server rather than assumed. The default endpoint reports::

    {"id": "Qwen3.8-Flash-Next", "max_model_len": 262144, "context_length": 262144,
     "max_tokens_cap": 65536, "max_tokens_default": 8192}

so the layer runs at the true ceiling (65,536 completion tokens inside a 262,144
window) instead of a hard-coded guess that would go stale on the next server
restart. If the endpoint is down, callers get ``ProviderUnavailable`` and the slide
shows a setup notice rather than an exception page.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

from pipeline.helpers._logging import get_logger
from pipeline.insights._config import Capabilities
from pipeline.insights.provider._protocol import (
    BaseProvider,
    ProviderUnavailable,
    estimate_tokens,
)

logger = get_logger(__name__)

#: Endpoint self-description is re-read after this many seconds, not on every call.
_CAPS_TTL_S = 300.0
#: Fallbacks used only when a server does not publish limits at all.
_FALLBACK_CAPS = Capabilities(
    model="local", context_length=8192, max_tokens_cap=4096, source="fallback"
)

#: Prompt-token counts by message-set hash. Content-addressed, so it never goes stale.
_COUNT_CACHE: Dict[str, int] = {}
_COUNT_CACHE_MAX = 256

_caps_cache: Dict[str, Tuple[Capabilities, float]] = {}


class LocalOpenAIProvider(BaseProvider):
    """Chat completions against an OpenAI-compatible server on the local network."""

    name = "local_openai"

    # ------------------------------------------------------- request policy knobs
    def extra_payload(self) -> Dict:
        """
        Reasoning-token control for chat templates that emit a thinking block.

        Worth sending explicitly rather than inheriting the server default: measured on
        this bundle with the full fact-sheet prompt, thinking off is ~1k completion
        tokens in ~30 s and thinking on is ~9k in ~185 s for a materially similar
        answer. Servers without the argument ignore an unknown key.
        """
        return {"chat_template_kwargs": {"enable_thinking": self.cfg.thinking == "on"}}

    # ---------------------------------------------------------------- transport
    def _url(self, path: str) -> str:
        return f"{self.cfg.base_url}{path}"

    def _request(self, method: str, path: str, payload: Optional[Dict] = None, timeout: Optional[float] = None) -> Dict:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(self._url(path), data=body, method=method)
        request.add_header("Content-Type", "application/json")
        key = self.cfg.api_key()
        if key:
            request.add_header("Authorization", f"Bearer {key}")

        limit = timeout or self.cfg.timeout_s

        try:
            with urllib.request.urlopen(request, timeout=limit) as reply:
                return json.loads(reply.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:400]
            except Exception:  # noqa: BLE001 - the status line matters more than the body
                pass
            # 4xx is usually a policy rejection the caller can explain to a user;
            # 5xx is the server's problem. Both are surfaced as unavailable because
            # no retry with the same payload helps.
            raise ProviderUnavailable(f"{self.cfg.base_url}{path} → HTTP {exc.code}: {detail}") from exc
        except TimeoutError as exc:
            # A timeout is not an outage, and saying "is the server running?" sends
            # someone to restart a healthy box. A request allowed 65k completion
            # tokens can legitimately run for minutes.
            raise ProviderUnavailable(
                f"{self.cfg.base_url}{path} did not answer within {limit:,.0f}s. The server "
                "is responding to other calls, so this is generation time, not an outage: "
                "raise `[llm] timeout_s`, or set `max_tokens` to a number below the cap."
            ) from exc
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, TimeoutError):
                raise ProviderUnavailable(
                    f"{self.cfg.base_url}{path} did not answer within {limit:,.0f}s."
                ) from exc
            raise ProviderUnavailable(
                f"Cannot reach {self.cfg.base_url}: {exc}. Is the model server running?"
            ) from exc
        except json.JSONDecodeError as exc:
            raise ProviderUnavailable(f"{self.cfg.base_url}{path} returned non-JSON") from exc

    # -------------------------------------------------------------- capabilities
    def capabilities(self) -> Capabilities:
        """
        Model id, window and completion cap, straight from ``/v1/models``.

        Cached per base_url with a TTL: the call is cheap but the dashboard re-runs
        the script on every widget interaction, and the caps only change when the
        server is restarted.
        """
        now = time.time()
        hit = _caps_cache.get(self.cfg.base_url)
        if hit and (now - hit[1]) < _CAPS_TTL_S:
            return hit[0]

        try:
            data = self._request("GET", "/v1/models", timeout=min(15.0, self.cfg.timeout_s))
        except ProviderUnavailable:
            # Unreachable here means unreachable everywhere; let complete() report it
            # once, with the request-specific detail, instead of twice.
            raise

        entries = data.get("data") or []
        if not entries:
            logger.warning(f"{self.cfg.base_url}/v1/models listed no models; using fallback caps")
            caps = _FALLBACK_CAPS
        else:
            wanted = self.cfg.model
            entry = entries[0]
            if wanted and wanted.lower() not in ("auto", "default", ""):
                entry = next((e for e in entries if e.get("id") == wanted), entries[0])
            caps = Capabilities(
                model=str(entry.get("id") or "local"),
                context_length=int(entry.get("context_length") or entry.get("max_model_len")
                                   or _FALLBACK_CAPS.context_length),
                max_tokens_cap=int(entry.get("max_tokens_cap") or entry.get("max_tokens_default")
                                   or _FALLBACK_CAPS.max_tokens_cap),
                max_tokens_default=int(entry.get("max_tokens_default") or 0),
                source="server",
            )
        _caps_cache[self.cfg.base_url] = (caps, now)
        logger.info(f"LLM capabilities for {self.cfg.base_url}: {caps.describe()}")
        return caps

    # ------------------------------------------------------------------ complete
    def _post(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/chat/completions", payload)

    # ------------------------------------------------------------- token counting
    @property
    def _counting_disabled(self) -> bool:
        return getattr(self, "_counting_disabled_flag", False)

    def count_tokens(self, messages: list) -> int:
        """
        Exact prompt size, from the server's own counter.

        Worth the round trip: on this repo's fact-sheet text the character estimate is
        out by up to 3x (1.28 characters per token on dense numeric lines, not 4), and
        the size of the prompt is what decides how much completion can be asked for.
        Counting takes ~60 ms for a 43k-character prompt, against calls that take tens
        of seconds. Results are cached by content hash, so an identical prompt — a
        rerun, a Streamlit re-run of the same page — costs nothing.

        If the server has no counter, or it errors once, this instance stops asking and
        estimates instead. A counting failure must never stop a model call that would
        otherwise have worked.
        """
        if self._counting_disabled:
            return estimate_tokens(json.dumps(messages, ensure_ascii=False))

        key = hashlib.sha1(json.dumps(messages, ensure_ascii=False).encode("utf-8")).hexdigest()
        hit = _COUNT_CACHE.get(key)
        if hit is not None:
            return hit

        try:
            data = self._request("POST", "/v1/messages/count_tokens",
                                 {"model": self.model_name(), "messages": messages},
                                 timeout=min(20.0, self.cfg.timeout_s))
            value = int(data.get("input_tokens") or 0)
            if value <= 0:
                raise ValueError(f"counter returned {data!r:.120}")
        except (ProviderUnavailable, ValueError, TypeError) as exc:
            self._counting_disabled_flag = True
            logger.warning(f"{self.cfg.base_url} has no usable token counter ({exc}); "
                           "falling back to the character estimate for this process")
            return estimate_tokens(json.dumps(messages, ensure_ascii=False))

        _COUNT_CACHE[key] = value
        while len(_COUNT_CACHE) > _COUNT_CACHE_MAX:
            _COUNT_CACHE.popitem(last=False)
        return value


def probe(cfg) -> Tuple[Optional[Capabilities], Optional[str]]:
    """
    Cheap readiness check for a settings panel: can we reach the model, and what is it?

    Returns
    -------
    (Capabilities | None, error | None)
        Exactly one element is set, so callers can render either a green line or a
        one-sentence diagnosis.
    """
    try:
        return LocalOpenAIProvider(cfg).capabilities(), None
    except ProviderUnavailable as exc:
        return None, str(exc)
