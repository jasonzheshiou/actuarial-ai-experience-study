"""
_schema.py — the structured result an analyst must return.

A recommendation is stored as fields, not as a paragraph, because the report slide has
to select a subset of them and the UI has to show which evidence each one rests on.
``unsourced`` is filled in *after* the model replies: it lists any figure the model
wrote that does not appear in the fact sheet it was given, which turns hallucination
from an invisible risk into a visible warning on the card.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List


@dataclass
class Recommendation:
    """One piece of advice, with its evidence attached and its inventions flagged."""

    id: str
    analyst: str
    priority: int = 3
    subject: str = ""
    headline: str = ""
    rationale: str = ""
    actions: List[str] = field(default_factory=list)
    confidence: str = "medium"
    citations: List[str] = field(default_factory=list)
    unsourced: List[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        """True when nothing in this recommendation was unsourced."""
        return not self.unsourced

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "Recommendation":
        actions = payload.get("actions") or []
        if isinstance(actions, str):
            actions = [actions]
        citations = payload.get("citations") or payload.get("evidence") or []
        if isinstance(citations, str):
            citations = [citations]
        return cls(
            id=str(payload.get("id") or f"{payload.get('analyst', 'analyst')}?"),
            analyst=str(payload.get("analyst") or ""),
            priority=_as_int(payload.get("priority"), 3),
            subject=str(payload.get("subject") or ""),
            headline=str(payload.get("headline") or ""),
            rationale=str(payload.get("rationale") or ""),
            actions=[str(a) for a in actions],
            confidence=str(payload.get("confidence") or "medium"),
            citations=[str(c) for c in citations],
            unsourced=[str(u) for u in (payload.get("unsourced") or [])],
        )


@dataclass
class AnalystResult:
    """One analyst's complete outcome, including the failure cases."""

    analyst: str
    label: str = ""
    ok: bool = True
    error: str = ""
    recommendations: List[Recommendation] = field(default_factory=list)
    model: str = ""
    latency_ms: float = 0.0
    total_tokens: int = 0
    max_tokens_sent: int = 0
    prompt_tokens: int = 0
    finish_reason: str = ""
    prompt_version: str = ""
    raw_text: str = ""

    @property
    def truncated(self) -> bool:
        """The model used the whole completion budget without finishing."""
        return self.finish_reason == "length"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "analyst": self.analyst,
            "label": self.label,
            "ok": self.ok,
            "error": self.error,
            "model": self.model,
            "latency_ms": round(self.latency_ms, 0),
            "total_tokens": self.total_tokens,
            "max_tokens_sent": self.max_tokens_sent,
            "prompt_tokens": self.prompt_tokens,
            "finish_reason": self.finish_reason,
            "prompt_version": self.prompt_version,
            "raw_text": self.raw_text[:20000],
            "recommendations": [r.to_dict() for r in self.recommendations],
        }


def as_recommendations(payload: Any, analyst: str) -> List[Recommendation]:
    """
    Accept either ``{"recommendations": [...]}`` or a bare list.

    Small models alternate between these two shapes from one run to the next; being
    strict about it produces an error message where the answer was perfectly usable.
    """
    if isinstance(payload, dict):
        items = payload.get("recommendations") or payload.get("items") or []
    elif isinstance(payload, list):
        items = payload
    else:
        return []

    out: List[Recommendation] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        item.setdefault("analyst", analyst)
        item.setdefault("id", f"{analyst}|{index}")
        out.append(Recommendation.from_dict(item))
    return out


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
