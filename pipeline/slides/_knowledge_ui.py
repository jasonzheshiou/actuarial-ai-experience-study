"""
_knowledge_ui.py — the one button that moves an insight into the report knowledge base.

Both the Statistical Screen and the LLM Recommendations slide offer it on every card,
and the Report Builder is written only from what ends up in here, so the same widget
must decide the same way on both pages: added means added, and a second press takes it
back out. Following ``_rate_common.py``, this is the only place slides share a widget.

The label is the state — no separate list to keep in sync — and a press writes straight
through to ``_knowledge`` and reruns, so the flip is immediate and survives a refresh.
"""

from __future__ import annotations

from typing import Optional

import streamlit as st

from pipeline.insights import _knowledge


def knowledge_toggle(container, *, kind: str, ref: str, data_sha: str = "",
                     fingerprint: str = "", scope: str = "", factor: str = "",
                     subject: str = "", headline: str = "", matches: str = "",
                     key: Optional[str] = None) -> None:
    """
    Render the add/remove button in ``container`` for one insight.

    ``kind`` is ``_knowledge.STAT`` or ``_knowledge.LLM``; ``ref`` is the finding id
    or the ``analyst|rec-id`` pair that identifies the insight within this data
    snapshot; ``data_sha`` is the bundle's content hash — the curation is bound to
    the bytes it was made against, so new data starts from a fresh empty knowledge
    base and old data finds its curation exactly where it left it. ``matches``
    records, for advice, the finding ids its citations resolved to — the recorded
    identity of "this advice is the same insight as that calculated finding".
    The text fields are stored alongside so the Report Builder can show what was
    curated without recomputing anything.
    """
    known = _knowledge.has(kind, ref, data_sha)
    if known:
        label = "✅ In the report — click to remove"
        help_text = ("This insight is in the report knowledge base for this data; the "
                     "Report Builder writes it. Click again to take it back out.")
    else:
        label = "📚 Add to report"
        help_text = ("Add this insight to the report knowledge base. The Report Builder "
                     "writes only what has been added here — nothing that was merely "
                     "calculated counts until you add it. The addition belongs to this "
                     "data snapshot: change the data and the knowledge base starts "
                     "fresh, associated with the new bytes.")
    if container.button(label, key=key, help=help_text):
        if known:
            _knowledge.remove(kind, ref, data_sha=data_sha)
        else:
            _knowledge.add(kind, ref, data_sha=data_sha, fingerprint=fingerprint,
                           scope=scope, factor=factor, subject=subject,
                           headline=headline, matches=matches)
        st.rerun()
