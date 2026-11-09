"""
_history.py — conversation state, kept out of the store and out of the modules.

Turns are plain dicts in a namespaced session key rather than objects: they have to
survive a rerun, be shown in a table, and be exported into a report, and a dict does
all three without a serialisation step. Only the last few turns are replayed into a
prompt — the window is bounded so a long conversation cannot quietly grow the request
past the point where retrieval still mattered.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

from pipeline.insights._store import CHAT_HISTORY, RECORD_CHAT, get, put

#: Turns replayed into the next prompt, newest wins once the budget is spent.
REPLAY_TURNS = 6


def turns() -> List[Dict[str, Any]]:
    return list(get(CHAT_HISTORY, []) or [])


def append(turn: Dict[str, Any]) -> None:
    """Record one completed exchange."""
    turn.setdefault("at", datetime.now().strftime("%H:%M:%S"))
    history = turns()
    history.append(turn)
    put(CHAT_HISTORY, history)


def recent_turns(limit: int = REPLAY_TURNS) -> List[Dict[str, Any]]:
    """The last ``limit`` exchanges, oldest first, ready to splice into a prompt."""
    history = turns()
    return [t for t in history if not t.get("error")][-limit:]


def record_chat_id(store: Dict[str, Any]) -> int:
    """
    The conversation id in the record that this session's turns are being written to.

    Opened on the first question rather than at page load: opening a conversation the
    user never asks a question in leaves empty rows behind, and after a few hundred
    visits the history is mostly empty rows. Returns ``0`` when recording is off.
    """
    existing = get(RECORD_CHAT)
    if existing:
        return int(existing)
    from pipeline.insights import _records

    if not _records.is_enabled():
        return 0
    from pipeline.helpers._measure import selected_factor, selected_measure

    meta = (store or {}).get("bundle_meta") or {}
    chat_id = _records.open_chat(
        fingerprint=str(meta.get("fingerprint") or ""),
        scope=str(selected_measure(store)),
        factor=str(selected_factor()),
    )
    put(RECORD_CHAT, int(chat_id or 0))
    return int(chat_id or 0)


def persist(turn: Dict[str, Any], store: Dict[str, Any]) -> None:
    """
    Copy one exchange into the record, so the conversation outlives the browser tab.

    Both sides are written: a saved answer with no question is not an audit trail, it is
    a quote. A failed exchange is recorded too, because "we asked and it did not answer"
    is a fact about the review. What is *not* recorded is the retrieved evidence blob —
    the figures can be rebuilt from the bundle, and storing them again would let an old
    answer's numbers masquerade as current ones.
    """
    from pipeline.insights import _records

    if not _records.is_enabled():
        return
    chat_id = record_chat_id(store)
    if not chat_id:
        return
    _records.record_turn(chat_id, "user", str(turn.get("question") or ""))
    if turn.get("error"):
        _records.record_turn(chat_id, "assistant", f"(no answer) {turn['error']}",
                             refs=[f"error:{str(turn.get('error'))[:60]}"])
        return
    refs = [f"unsourced:{value}" for value in (turn.get("unsourced") or [])]
    if turn.get("retrieval"):
        refs.append(f"retrieval:{str(turn['retrieval'])[:120]}")
    if turn.get("report"):
        refs.append(f"report:{turn['report']}")
    _records.record_turn(chat_id, "assistant", str(turn.get("answer") or ""), refs=refs)


def record_summary(store: Dict[str, Any]) -> Dict[str, Any]:
    """What the record holds, for the honest line under the chat header."""
    from pipeline.insights import _records

    meta = (store or {}).get("bundle_meta") or {}
    counts = _records.summary(str(meta.get("fingerprint") or ""))
    counts["chat_id"] = int(get(RECORD_CHAT) or 0)
    return counts


def clear() -> int:
    """Drop the conversation, keeping any other insight artifacts intact."""
    put(CHAT_HISTORY, [])
    return 0


def counts() -> Dict[str, int]:
    history = turns()
    return {
        "turns": len(history),
        "failed": sum(1 for t in history if t.get("error")),
        "flagged": sum(1 for t in history if t.get("unsourced")),
        "tokens": sum(int(t.get("tokens") or 0) for t in history),
    }
