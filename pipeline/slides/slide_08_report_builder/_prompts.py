"""
_prompts.py — the section-prompt catalogue: what it is, where it lives, how it seeds.

A report is now assembled from *sections the reviewer prompts*: each section has a
title and a prompt, the prompt is asked against the dashboard's own calculated
evidence (the same per-question retrieval and figure checking as Ask the Data), and
the resulting text is stored beside the prompt that produced it. That machinery
lives in `_secgen` and the record layer; this module is the catalogue contract:

* built-in defaults in code — the floor under everything;
* **global defaults** in the record (scope ``''``) — editable once, apply to every
  new bundle, and loadable over an existing one;
* **per-bundle prompts** keyed to the bundle's content hash — the working set the
  Preview tab builds from, surviving restarts but starting fresh on new data.

A bundle's list seeds from the global defaults, and the global defaults from the
built-ins, so "delete everything" still leaves a floor to fall back to.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Any, Dict, List, Optional

from pipeline.insights import _records

GLOBAL_SCOPE = _records.GLOBAL_SCOPE

#: Built-in section prompts. Each doubles as the default for the global scope, so
#: this list is the honest answer to "what does a fresh report contain?" The wording
#: matters twice over: it tells the model what to write, and its *subject words* are
#: what the per-question retrieval matches against to pick which calculated facts the
#: model is shown — so every prompt names its measures and the figures it expects.
#:
#: The structure follows how experience-investigation reports are actually written:
#: an opening **executive summary** that condenses and previews the sections (headline
#: findings and the recommendation to act — the reader could stop here and know what
#: the report says), body sections that go benefit by benefit with each subsection
#: closing on its own takeaway and the relevant chart following the text, and a
#: closing **overall summary** that is deliberately not a repeat: it synthesises what
#: the analysis concluded, states what must not be concluded, and sets out next steps.
DEFAULT_SECTIONS: List[Dict[str, str]] = [
    {
        "section_id": "executive_summary",
        "title": "1. Executive summary",
        "prompt": (
            "Write the executive summary that opens an experience investigation report. "
            "It is a condensation and preview of the sections that follow — a reader of "
            "this summary alone must know what the report found and what it recommends, "
            "without reading on. Cover them in the order the sections do: (1) the overall "
            "experience — actual-versus-expected A/E by year for Death, IP income "
            "protection incidence and TPD, and IP claim termination against the assumed "
            "curves; (2) the deep dive — the reviewer's curated insights; (3) conclusions "
            "and next steps. Keep it direction-led: for each headline finding say which "
            "benefit runs above or below assumption and whether it is stable, deteriorating "
            "or broken — the report's charts carry the numbers, so quote at most one "
            "figure in this whole summary, the single one the recommendation turns on, "
            "cited by finding id. Introduce no analysis, figure or opinion beyond what "
            "the sections it previews are built from; the closing summary at the end of "
            "the report does the synthesising, not this. Short markdown, no headings."),
    },
    {
        "section_id": "overall_experience",
        "title": "2. Overall experience",
        "prompt": (
            "Write the Overall experience section of an experience investigation report: "
            "actual-versus-expected experience, in A/E by year, for the incidence of "
            "Death, IP (income protection) and TPD claims and for IP claim termination "
            "against the assumed termination curves. Each benefit's chart follows directly "
            "after its text, so the text's job is the reading, not the re-listing of "
            "numbers: say what is happening and what it means, and let the chart carry "
            "the year-by-year detail. Structure it exactly like this: (a) open with two "
            "or three sentences on the overall direction across the benefits — which run "
            "above or below assumption and which is the decision-driver; (b) then one "
            "subsection per benefit, as markdown level-3 headings: '### Death', '### IP "
            "income protection', '### TPD' — each of two to four sentences giving the "
            "direction (above or below assumption, and whether that deviation is "
            "significant or within noise), the shape (steady, drifting, or broken at a "
            "particular year), and the practical implication; quote at most one number "
            "per benefit — the overall A/E, when it is materially off assumption — cited "
            "by finding id, and describe the year pattern in words against the benefit's "
            "chart instead of restating years. In the IP subsection, close with its own "
            "one or two sentences on claim termination: whether claims are terminating "
            "faster or slower than the assumed curves; (c) close the section with a short "
            "'Overall' wrap-up paragraph pulling the benefits together in direction terms. "
            "Every number you do quote must come from the evidence and carry its finding "
            "id citation; every number you do not quote belongs to the charts."),
    },
    {
        "section_id": "deep_dive",
        "title": "3. Deep dive — curated insights",
        "prompt": (
            "Write the deep-dive section of an experience investigation report. Write "
            "ONLY from the reviewer's curated insights — the items under CURATED "
            "REVIEWER INSIGHTS in the evidence. Do not introduce calculated findings, "
            "opinions or figures that no curated insight raises. Structure: one "
            "subsection per benefit ('### Death', '### IP income protection', '### TPD', "
            "'### Across the book' for cross-cutting insights) containing the curated "
            "insights for that benefit; give each insight its own bolded lead line and a "
            "short block — what the reviewer saw and what it implies, in direction-led "
            "words. Keep quoted figures minimal, at most one per insight and only where "
            "the figure itself is the point; say the rest in words and name which "
            "benefit's chart shows it. Each chart appears once for all the insights that "
            "share it: do not re-describe a chart for each insight; if several insights "
            "come from one chart, point them all at that one chart. If no curated "
            "insights are present, say so plainly in one sentence and stop — do not "
            "invent content. Close with a short 'Overall' paragraph: what the reviewer's "
            "insights, read together, mean for the book."),
    },
    {
        "section_id": "overall_summary",
        "title": "4. Overall summary and next steps",
        "prompt": (
            "Write the closing section of an experience investigation report: the overall "
            "summary and next steps. This is NOT a repeat of the executive summary that "
            "opened the report — that previewed the findings; this section synthesises "
            "and closes, in direction terms: conclusions belong in words, not in figures "
            "quoted again. Three parts: (a) what we conclude — the combined reading of "
            "the overall experience and the deep-dive insights: where the book genuinely "
            "differs from pricing assumptions and what that does to the view of future "
            "experience, each conclusion stated as a direction and a shape and tied to "
            "its cited finding id or curated insight rather than a restated number — "
            "quote a figure only where the number itself is the conclusion; (b) what must "
            "not be concluded — the honest limits: results short of full credibility, "
            "findings classed as watch rather than material, and what the detectors did "
            "NOT find, each tied to its citation rather than a quoted interval, and each "
            "with one short clause saying what it means for what the reader does next — "
            "a limit is only useful if the reader knows what it changes; (c) next "
            "steps — three to six concrete actions, each tied to a specific finding or "
            "curated insight (quote its citation), ordered by importance, naming any data "
            "or analysis a step depends on and what to monitor to confirm or reverse the "
            "conclusion. End on the monitoring point. Short markdown; no new figures "
            "beyond the evidence."),
    },
]


def prompt_sha(title: str, prompt: str) -> str:
    """Hash deciding whether a stored draft was written from *this* prompt."""
    return hashlib.sha256(f"{title}\n{prompt}".encode("utf-8")).hexdigest()[:16]


def cfg_sha(view: Dict[str, str]) -> str:
    """
    Hash of everything *other than the prompt and the bytes* that changes a
    section's honest answer: measure, factor, confidence, threshold, basis, scale,
    window. A draft is only reused while this matches the live sidebar too.
    """
    material = "|".join(f"{key}={view.get(key, '')}" for key in sorted(view))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def _as_rows(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{"section_id": str(e["section_id"]), "title": str(e.get("title") or ""),
             "prompt": str(e.get("prompt") or ""),
             "included": bool(e.get("included", True)),
             "position": int(e.get("position", index))}
            for index, e in enumerate(entries)]


def catalog(scope_key: str) -> List[Dict[str, Any]]:
    """
    The working section list for one bundle, seeded if this bundle has none.

    Seeding order: this bundle's stored list → the global defaults → the built-ins.
    The seed is written into the bundle's scope on first sight so later edits,
    deletes and additions have stable ids to modify and delete.
    """
    rows = _records.load_section_prompts(scope_key)
    if rows:
        return rows
    seed = _records.load_section_prompts(GLOBAL_SCOPE) or _as_rows(DEFAULT_SECTIONS)
    _records.replace_section_prompts(scope_key, seed)
    return _records.load_section_prompts(scope_key) or _as_rows(DEFAULT_SECTIONS)


def global_catalog() -> List[Dict[str, Any]]:
    """The global default prompts, seeded from the built-ins if never edited."""
    rows = _records.load_section_prompts(GLOBAL_SCOPE)
    if rows:
        return rows
    return _as_rows(DEFAULT_SECTIONS)


def save(scope_key: str, section_id: str, *, title: str, prompt: str,
         included: bool = True, position: int = 0) -> None:
    _records.save_section_prompt(scope_key, section_id, title=title.strip() or "Untitled section",
                                 prompt=prompt, included=included, position=position)


def add(scope_key: str, title: str, prompt: str, *, position: Optional[int] = None) -> str:
    """Add a custom section; returns its fresh id."""
    section_id = f"custom-{uuid.uuid4().hex[:8]}"
    _records.save_section_prompt(scope_key, section_id, title=title.strip() or "New section",
                                 prompt=prompt, included=True,
                                 position=position if position is not None else 10_000)
    return section_id


def remove(scope_key: str, section_id: str) -> None:
    _records.delete_section_prompt(scope_key, section_id)
    _records.delete_section_draft(scope_key, section_id)


def toggle(scope_key: str, section_id: str, included: bool) -> None:
    _records.set_section_prompt_flag(scope_key, section_id, included=included)


def load_global_into(scope_key: str) -> int:
    """Replace the bundle's list with a copy of the global defaults; returns count."""
    seed = global_catalog()
    _records.replace_section_prompts(scope_key, seed)
    return len(seed)


def restore_builtins(scope_key: str) -> int:
    """Reset a scope to the code's built-in sections — edits and customs are gone."""
    seed = _as_rows(DEFAULT_SECTIONS)
    _records.replace_section_prompts(scope_key, seed)
    return len(seed)


def draft_state(section: Dict[str, Any], draft: Optional[Dict[str, Any]],
                *, cfg_sha_value: str) -> str:
    """
    ``none`` | ``stale`` | ``current`` — whether a section's stored text may be used.

    ``stale`` means a draft exists but was written from a different prompt or under
    different settings; the UI must say so and demand a regenerate, because quietly
    building last week's paragraph under this week's prompt is exactly the failure
    mode this whole slide is supposed to make impossible.
    """
    if not draft:
        return "none"
    if draft.get("prompt_sha") == prompt_sha(section["title"], section["prompt"]) \
            and draft.get("cfg_sha") == cfg_sha_value:
        return "current"
    return "stale"
