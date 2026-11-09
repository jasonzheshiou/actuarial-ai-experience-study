"""
_memo.py — remembering a result inside the process, without needing a browser open.

Three things used to be kept by ``st.cache_resource``: the assumption model, the raw bundle
frames and the priced exposure basis. It worked, but it meant the modelling could not be
run from a script, a pytest process or a scheduled job without a Streamlit runtime, and it
filled the log with "ScriptRunContext was not found" warnings every time one of them did.
This is the same idea in twenty lines: a bounded dictionary keyed by a hash of the
arguments, with the same rule the Streamlit cache had — **what comes back is shared, so
callers must treat it as read-only**.

This is a process memo, not the durable store. Persistent results, the ones that survive a
restart and can be listed and purged, live in ``pipeline.insights._derived``; the two have
different jobs. A memo answers "don't read the same file twice in one process". A store
answers "someone already worked this out yesterday".
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from typing import Any, Callable, Dict, Hashable, Tuple

from pipeline.helpers._logging import get_logger

logger = get_logger("helpers.memo")

#: Kept results before the oldest goes. Four bundles' frames is generous for a demo and
#: stops a long-lived process filling the machine one bundle at a time.
MAX_ENTRIES = 4

_LOCK = threading.RLock()
_RESULTS: "OrderedDict[str, Any]" = OrderedDict()
_HITS = {"hit": 0, "miss": 0}


def _key(name: str, args: Tuple[Hashable, ...]) -> str:
    """
    ``producer::hash`` — readable prefix so one producer's entries can be dropped together,
    hashed argument tail so two calls with different paths never collide.
    """
    try:
        payload = json.dumps([str(a) for a in args], sort_keys=True)
    except (TypeError, ValueError):
        payload = repr(args)
    return f"{name}::{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]}"


def remember(name: str, producer: Callable[[], Any], *args: Hashable) -> Any:
    """
    The value of ``producer()``, once per ``name`` and ``args`` for the life of the process.

    A failure is not remembered: a bundle that failed to read because a file was mid-copy
    must not be cached as a permanent failure. The producer's own exception propagates,
    as it would with no memo at all.
    """
    key = _key(name, args)
    with _LOCK:
        if key in _RESULTS:
            _RESULTS.move_to_end(key)
            _HITS["hit"] += 1
            return _RESULTS[key]
        _HITS["miss"] += 1
    value = producer()
    with _LOCK:
        _RESULTS[key] = value
        _RESULTS.move_to_end(key)
        while len(_RESULTS) > MAX_ENTRIES:
            evicted, _ = _RESULTS.popitem(last=False)
            logger.debug(f"memo evicted an older entry ({evicted})")
    return value


def stats() -> Dict[str, int]:
    """Hits and misses, for a caption that has to say whether anything was reused."""
    with _LOCK:
        return dict(_HITS)


def clear(name: str = "") -> int:
    """Forget remembered values — all of them, or just one producer's. Returns how many went."""
    with _LOCK:
        if not name:
            count = len(_RESULTS)
            _RESULTS.clear()
            return count
        doomed = [k for k in _RESULTS if k.startswith(f"{name}::")]
        for key in doomed:
            _RESULTS.pop(key, None)
        return len(doomed)


def size() -> int:
    with _LOCK:
        return len(_RESULTS)
