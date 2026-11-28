"""
_runner.py — run the analysts against the local model, with the guards on.

Four things happen here that a naive implementation would skip.

1. **The statistics are calculated first, in-process.** The model is never asked to
   derive anything; it is handed finished findings, so a slow or absent model cannot
   change a number on the page.
2. **Every answer is checked against the evidence it was given.** Figures in the fact
   sheet *and* in the findings block are allowed; anything else is named on the card.
   Quoting a verified finding must not be flagged as invention, or the check gets ignored.
3. **Calls run together, not one after another.** On this bundle one analyst call takes
   roughly three minutes with a reasoning model at the full completion ceiling, so five
   sequential calls would make the slide unusable.
4. **Results are cached on a key that covers the model.** Bundle, analysis config, view,
   prompt version, provider, model and completion cap. Editing a prompt re-runs that one
   analyst; restarting the server with a different cap re-runs them all, which is correct
   because the answers could genuinely differ.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional, Tuple

import streamlit as st

from pipeline.helpers._cache import AnalysisConfig
from pipeline.helpers._logging import get_logger
from pipeline.helpers._measure import selected_factor, selected_measure
from pipeline.insights import _ledger, _store
from pipeline.insights._config import LLMConfig, load_llm_config
from pipeline.insights.provider import (
    ProviderError,
    extract_json,
    get_provider,
    probe,
)
from pipeline.insights.stats import StatReport, StatContext, run_all
from pipeline.insights.stats._engine import report_key
from pipeline.slides.slide_06_llm_recommendations import analysts as analyst_registry
from pipeline.slides.slide_06_llm_recommendations._schema import AnalystResult, as_recommendations

logger = get_logger(__name__)

#: Process-lifetime response cache, keyed by everything that can change an answer.
#: Not ``st.cache_data``: analysts run in worker threads, and a dict behind a lock is
#: thread-safe without the deep-copy Streamlit's cache performs on every hit.
_RESPONSE_CACHE: "OrderedDict[str, Dict]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 200


def ensure_statistics(store) -> StatReport:
    """
    The deterministic findings, calculated now if the screen has not run them.

    The recommendations slide must work stand-alone: pressing Generate without visiting
    the Statistical Screen must not produce a thinner analysis, because then the
    recommendations would silently depend on navigation order.
    """
    ctx = StatContext(
        store=store,
        cfg=AnalysisConfig.from_store(store),
        scope=selected_measure(store),
        factor=selected_factor(),
        fingerprint=str(st.session_state.get("_bundle_fingerprint") or ""),
    )
    cached = _store.get(_store.STAT_REPORT)
    key = report_key(ctx)
    if cached and cached.get("key") == key:
        return StatReport.from_dict(cached)
    report = run_all(ctx)
    _store.put(_store.STAT_REPORT, report.to_dict())
    return report


def build_facts(store) -> _ledger.Ledger:
    """The fact sheet for the current view, budgeted by configuration."""
    cfg = AnalysisConfig.from_store(store)
    return _ledger.build(
        store,
        scope=selected_measure(store),
        factor=selected_factor(),
        cfg=cfg,
        max_facts=load_llm_config().max_facts,
    )


def view_descriptor(store) -> Dict[str, str]:
    cfg = AnalysisConfig.from_store(store)
    return {
        "measure": selected_measure(store),
        "factor": selected_factor(),
        "window": f"{cfg.study_start} to {cfg.study_end}",
        "confidence": f"{cfg.confidence_level:.0%}",
    }


def cache_key(analyst: object, llm_cfg: LLMConfig, ledger: _ledger.Ledger,
              stats: StatReport, caps_desc: str) -> str:
    """Everything that could legitimately change an answer."""
    payload = json.dumps(
        {
            "analyst": getattr(analyst, "ANALYST_ID", ""),
            "prompt": f"{getattr(analyst, 'PROMPT_VERSION', '0')}",
            "ledger": hashlib.sha1(ledger.text.encode("utf-8")).hexdigest()[:16],
            "stats": stats.key,
            "llm": llm_cfg.signature(),
            "caps": caps_desc,
        },
        sort_keys=True,
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:24]


def _call(cache_key_value: str, llm_cfg: LLMConfig, system: str, user: str, *,
          use_cache: bool = True) -> Dict:
    """
    One model call, memoised for the process.

    Only strings cross the cache boundary and the whole response is stored as a plain
    dict, so a hit can never return a live connection or another provider's object.

    ``use_cache=False`` is what makes a second sampling mean something. The whole point of
    asking again is to see whether the model says the same thing twice; a repeat served from
    the cache would return the identical answer instantly and report it as agreement, so a
    count of "10 of 10" would really be one call counted ten times. The cache is still
    *filled* on a bypass, so a later genuine hit still lands.
    """
    if use_cache:
        with _CACHE_LOCK:
            hit = _RESPONSE_CACHE.get(cache_key_value)
            if hit is not None:
                _RESPONSE_CACHE.move_to_end(cache_key_value)
                return dict(hit)

    response = get_provider(llm_cfg).complete(system, user)
    payload = {
        "text": response.text,
        "model": response.model,
        "finish_reason": response.finish_reason,
        "usage": dict(response.usage or {}),
        "latency_ms": response.latency_ms,
        "max_tokens_sent": response.max_tokens_sent,
        "prompt_tokens": response.prompt_tokens,
        "provider": llm_cfg.provider,
    }
    with _CACHE_LOCK:
        _RESPONSE_CACHE[cache_key_value] = payload
        while len(_RESPONSE_CACHE) > _CACHE_MAX:
            _RESPONSE_CACHE.popitem(last=False)
    return dict(payload)


def run_analyst(analyst: object, llm_cfg: LLMConfig, ledger: _ledger.Ledger,
                stats: StatReport, view: Dict[str, str], caps_desc: str, *,
                use_cache: bool = True) -> AnalystResult:
    """One analyst, end to end. Never raises: failures come back on the result."""
    from pipeline.slides.slide_06_llm_recommendations.analysts import _base

    analyst_id = getattr(analyst, "ANALYST_ID", getattr(analyst, "__name__", "?"))
    result = AnalystResult(
        analyst=analyst_id,
        label=getattr(analyst, "LABEL", analyst_id),
        prompt_version=str(getattr(analyst, "PROMPT_VERSION", "0")),
    )

    if not llm_cfg.enabled:
        result.ok = False
        result.error = "LLM layer disabled ([llm] enabled = false)."
        return result

    findings_block = stats.for_prompt(llm_cfg.prompt_findings)
    system = _base.system_prompt(analyst)
    user, _schema = _base.user_prompt(analyst, ledger.text, findings_block, view)
    key = cache_key(analyst, llm_cfg, ledger, stats, caps_desc)

    try:
        payload = _call(key, llm_cfg, system, user, use_cache=use_cache)
    except ProviderError as exc:
        result.ok = False
        result.error = str(exc)
        return result
    except Exception as exc:  # noqa: BLE001 - a provider bug must not break the page
        logger.error(f"Analyst {analyst_id} failed: {exc}", exc_info=True)
        result.ok = False
        result.error = f"{type(exc).__name__}: {exc}"
        return result

    result.model = payload.get("model", "")
    result.latency_ms = float(payload.get("latency_ms") or 0.0)
    result.total_tokens = int((payload.get("usage") or {}).get("total_tokens") or 0)
    result.max_tokens_sent = int(payload.get("max_tokens_sent") or 0)
    result.prompt_tokens = int(payload.get("prompt_tokens") or 0)
    result.finish_reason = str(payload.get("finish_reason") or "")
    result.raw_text = payload.get("text", "")

    if result.truncated:
        # The reply stopped because the budget ran out, not because the model had
        # finished. Whatever parsed is incomplete by construction, so it is reported as
        # a failed analyst with the reason rather than quietly shown as a shorter list.
        result.ok = False
        result.error = (
            f"Cut off at the completion ceiling ({result.max_tokens_sent:,} tokens asked "
            f"for) before finishing. Narrow the view or lower `[llm] max_facts` so the "
            "prompt leaves room for the whole answer."
        )
        return result

    try:
        parsed = extract_json(payload.get("text", ""))
    except ProviderError as exc:
        result.ok = False
        result.error = f"Unparseable reply: {exc}"
        return result

    recommendations = as_recommendations(parsed, analyst_id)
    for recommendation in recommendations:
        prose = " ".join([recommendation.headline, recommendation.rationale,
                          " ".join(recommendation.actions)])
        recommendation.unsourced = _ledger.unsourced_numbers(prose, ledger,
                                                             extra_text=findings_block)
    result.recommendations = recommendations
    return result


def run_all_analysts(store, progress=None, thinking: Optional[str] = None, *,
                    use_cache: bool = True) -> Tuple[List[AnalystResult], Dict[str, str]]:
    """
    Run every discovered analyst together.

    ``thinking`` overrides the configured reasoning depth for this batch. It is part
    of every cache key, so switching back to a depth already used reuses those answers
    instead of paying for the same call twice.

    Returns
    -------
    (list of AnalystResult, diagnostics)
        Results come back in registry order regardless of completion order, and
        diagnostics carries the model self-report so the UI can state the limits used.
    """
    llm_cfg = load_llm_config({"thinking": thinking} if thinking else None)
    ledger = build_facts(store)
    stats = ensure_statistics(store)
    view = view_descriptor(store)

    caps, error = probe(llm_cfg)
    caps_desc = caps.describe() if caps else f"unavailable ({error})"

    everyone = analyst_registry.discover()
    wanted = list(llm_cfg.analyst_ids())
    by_id = {getattr(m, "ANALYST_ID", getattr(m, "__name__", "")): m for m in everyone}
    registry = [by_id[name] for name in wanted if name in by_id]
    missing = [name for name in wanted if name not in by_id]
    if missing:
        logger.warning(f"[llm] analysts not found on disk and skipped: {', '.join(missing)}")
    if not registry:
        logger.error(f"[llm] no analysts matched 'analysts = {llm_cfg.analysts}'; "
                     f"running the whole discovered set instead")
        registry = everyone
    results: List[Optional[AnalystResult]] = [None] * len(registry)
    workers = max(1, min(llm_cfg.max_workers, len(registry) or 1))

    if progress is not None:
        idle = [mid for mid in by_id if mid not in wanted]
        line = f"About to ask {len(registry)} analyst(s): " + ", ".join(wanted) + "."
        if idle:
            line += (f" {len(idle)} other analyst(s) are switched off by config "
                     f"(`analysts` under `[llm]` in config.toml): {', '.join(idle)}.")
        line += (" Calls go out "
                 + (f"{workers} at a time" if workers > 1 else "one at a time"))
        line += f" with {llm_cfg.thinking} reasoning,"
        line += (f" the prompt carries {llm_cfg.prompt_findings} findings, and each reply"
                 f" is capped at {llm_cfg.resolved_max_tokens(caps):,} completion tokens.")
        progress(line)
        if missing:
            progress("Requested analysts with no module on disk: " + ", ".join(missing))

    def _job(index_and_analyst):
        index, analyst = index_and_analyst
        return index, run_analyst(analyst, llm_cfg, ledger, stats, view, caps_desc,
                                  use_cache=use_cache)

    if registry:
        # Progress is reported from this thread only. Streamlit widgets cannot be drawn
        # from a worker, and a silent three-minute wait reads as a hang.
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_job, pair): getattr(analyst, "LABEL", "")
                       for pair, analyst in zip(enumerate(registry), registry)}
            done = 0
            for future in as_completed(futures):
                index, outcome = future.result()
                results[index] = outcome
                done += 1
                if progress is not None:
                    state = "ok" if outcome.ok else f"failed: {outcome.error[:70]}"
                    progress(f"{done}/{len(registry)} · {outcome.label} — {state}")

    diagnostics = {
        "provider": llm_cfg.provider,
        "base_url": llm_cfg.base_url,
        "capabilities": caps_desc,
        "max_tokens_configured": str(llm_cfg.max_tokens),
        "context_configured": str(llm_cfg.context_length),
        "timeout_s": str(llm_cfg.timeout_s),
        "reasoning": ("full thinking" if llm_cfg.thinking == "on" else "fast (no thinking tokens)"),
        "parallel_workers": str(workers),
        "facts_in_prompt": str(ledger.facts),
        "ledger_chars": str(len(ledger.text)),
        "findings_chars": str(len(stats.for_prompt())),
        "statistics_key": stats.key,
        "probe_error": error or "",
        "analysts": json.dumps(analyst_registry.catalogue()),
    }
    return [r for r in results if r is not None], diagnostics
