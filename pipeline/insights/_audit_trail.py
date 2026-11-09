"""
_audit_trail.py — one line from the file on disk to the paragraph in the document.

An auditor does not read a dashboard; they follow a number. *This A/E of 1.184 in the
report — where did it come from, what was thrown away on the way, who decided it mattered,
and did it survive into the document?* This module answers that in both directions:

* **forward** — pick a cohort and see what became of it: rows read, exclusions, suppressions,
  the statistics computed, what the model made of them, and what the document did with that.
* **back** — pick a figure in a stored report and walk it back through the section that
  printed it, the finding that produced it, the run that computed that, and the files that
  fed the run.

Two rules make the answer worth anything:

1. **Links are emitted, not inferred.** Every join here was written by the component that
   created it — the loader that read the file, the transform that dropped the row, the
   analyst that named its evidence, the section that printed it. Where a link was never
   written, this says *not recorded*, and does not reconstruct a plausible-looking chain
   from text similarity. Keyword matching can find a sentence; it cannot prove a lineage.
2. **The model's citations are its own account of its reasoning.** They are shown beside a
   check of whether the thing it cited exists and carries the figure. A citation that
   fails that check is shown as failing, not quietly dropped.

Like the rest of layer 6, nothing here raises. A missing file, a run from before the audit
trail existed, a report whose bytes have since been deleted: each is a stated gap.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from pipeline.insights import _records

#: Display order, top to bottom, and the plain word an actuary would use for each.
LAYERS: Tuple[Tuple[str, str], ...] = (
    ("source", "Source data"),
    ("cohort", "Cohort and settings"),
    ("screen", "Statistical screen"),
    ("judgement", "Model judgement"),
    ("questions", "Questions asked"),
    ("document", "Issued report"),
)


#: The three questions each section of the page answers, in order. A reader who learns
#: them once can read any section, in any layer, after that.
STEPS: Tuple[Tuple[str, str], ...] = (("in", "Goes in"), ("done", "Done to it"), ("out", "Comes out"))


@dataclass
class Entry:
    """
    One line of one layer, and which part of the story it belongs to.

    The page draws every layer the same way — what went in, what was done to it, what came
    out — and that is only honest if the component writing the line decides which of the
    three it is. So ``kind`` is set where the fact was known, not guessed later from the
    wording of the sentence.
    """

    kind: str = "note"          # in | done | out | note | gap
    text: str = ""              # the sentence as it reads, kept for the report and tests
    label: str = ""             # short noun, for the table cell
    value: str = ""             # the number or setting beside it
    detail: str = ""            # the qualifying clause, shown underneath

    @property
    def cell(self) -> str:
        """The short form that fits a table cell."""
        if self.label and self.value:
            return f"{self.label} — {self.value}"
        return self.label or self.value or self.text


def _say(label: str, value: Any = "", detail: str = "") -> str:
    """`label — value (detail)`, the shape every structured line reads as."""
    text = str(label)
    if value != "" and value is not None:
        text += f" — {value}"
    if detail:
        text += f" ({detail})"
    return text


@dataclass
class Link:
    """One layer of the trail: what went in, what was done, what came out."""

    layer: str
    title: str
    entries: List[Entry] = field(default_factory=list)
    artifact: str = ""
    known: bool = True
    #: True when this layer is a statement about the model's own account of its reasoning.
    attributed: bool = False
    #: One sentence: this much arrived, this much left. Shown under the heading.
    headline: str = ""

    def _push(self, kind: str, text: str, label: str = "", value: Any = "",
              detail: str = "") -> "Link":
        self.entries.append(Entry(kind, str(text), str(label), "" if value in (None, "") else str(value),
                                  str(detail)))
        return self

    def add(self, text: str, kind: str = "note") -> "Link":
        """A line that is prose rather than a fact — a caveat, a trailing count."""
        if text:
            self._push(kind, text)
        return self

    def read(self, label: str, value: Any = "", detail: str = "", text: str = "") -> "Link":
        """Something that arrived at this layer from outside it."""
        return self._push("in", text or _say(label, value, detail), label, value, detail)

    def did(self, label: str, value: Any = "", detail: str = "", text: str = "") -> "Link":
        """A rule, decision or exclusion applied here — the manipulation itself."""
        return self._push("done", text or _say(label, value, detail), label, value, detail)

    def got(self, label: str, value: Any = "", detail: str = "", text: str = "") -> "Link":
        """What this layer handed on to the next one."""
        return self._push("out", text or _say(label, value, detail), label, value, detail)

    def gap(self, text: str) -> "Link":
        """Say what is missing, in the voice of someone who looked and did not find it."""
        self.known = False
        self._push("gap", text)
        return self

    def lines(self) -> List[str]:
        return [entry.text for entry in self.entries]

    def of(self, *kinds: str) -> List[Entry]:
        wanted = set(kinds) or {"in", "done", "out"}
        return [entry for entry in self.entries if entry.kind in wanted]


@dataclass
class Usage:
    """What became of one finding: used, used-but-not-printed, or left out, with the reason."""

    finding_key: str
    detector: str
    subject: str
    severity: str
    headline: str
    cited_by: List[str] = field(default_factory=list)
    in_report_sections: List[str] = field(default_factory=list)
    status: str = "unrecorded"
    reason: str = ""

    @property
    def used(self) -> bool:
        return bool(self.in_report_sections)


# ---------------------------------------------------------------------------
# the trail
# ---------------------------------------------------------------------------

def trail(store: Optional[Dict[str, Any]] = None, *, fingerprint: str = "",
          scope: str = "", factor: str = "",
          run: Optional[Any] = None) -> List[Link]:
    """
    The line for one view, layer by layer. ``run`` is a ``RunRow`` or None for the latest.

    Live figures come from the store when it is supplied (the numbers on screen), and the
    record supplies everything older than the current session. They are never mixed inside
    one entry: a link says where its numbers came from.
    """
    fingerprint = str(fingerprint or ((store or {}).get("bundle_meta") or {}).get("fingerprint") or "")
    if run is None:
        rows = _records.runs(fingerprint=fingerprint, scope=scope, factor=factor, limit=1)
        run = rows[0] if rows else None

    return [_source_link(run), _cohort_link(run), _screen_link(run),
            _judgement_link(run), _questions_link(fingerprint, scope, factor),
            _document_link(run, fingerprint, scope, factor)]


def describe(links: Iterable[Link]) -> List[str]:
    """The whole line as plain sentences, in reading order."""
    out: List[str] = []
    for link in links:
        lines = link.lines()
        out.append(f"{link.title}: " + (link.headline or (lines[0] if lines else "nothing recorded.")))
        out.extend(f"    {entry}" for entry in lines[1:])
    return out


def _source_link(run: Optional[Any]) -> Link:
    link = Link("source", "Source data")
    inputs = dict(getattr(run, "inputs", None) or {})
    if run is None:
        return link.gap("No run is recorded for this view, so there is nothing to trace.")
    if not inputs.get("known"):
        return link.gap("This run predates the audit trail: what was read and what was "
                        "excluded was never recorded, and it is not reconstructed here.")
    reads = list(inputs.get("reads") or [])
    with_rows = [r for r in reads if read_rows(r)]
    link.artifact = str(inputs.get("fingerprint") or "")[:12]
    if not with_rows:
        return link.gap("Which files were read was not recorded for this run, so the line "
                        "cannot start at the file. What was excluded further down was "
                        "recorded, and is shown under the cohort.")

    total = sum(read_rows(r) for r in with_rows)
    producers = sorted((inputs.get("producers") or {}).items())
    link.headline = (f"{len(with_rows)} frame(s), {total:,} rows, off the disk in bundle "
                     f"{link.artifact}; the transforms turned those into the frames the "
                     f"cohort is cut from.")
    link.read("Bundle", f"`{link.artifact}`")
    for read in with_rows[:8]:
        source = str(read.get("source") or "").split("/")[-1]
        file_rows = read.get("file_rows")
        carried = read_rows(read)
        detail = f" — {source}" if source else ""
        cell_detail = ""
        if file_rows and int(file_rows) != carried:
            detail += f" ({int(file_rows):,} rows in the file, {carried:,} carried)"
            cell_detail = f"{int(file_rows):,} in the file, {carried:,} carried"
        elif source:
            detail += f" ({carried:,} rows)"
            cell_detail = f"{carried:,} rows"
        link.read(str(read.get("key")) + (f" ({source})" if source else ""), cell_detail,
                  text=f"`{read.get('key')}`{detail}")
    if len(with_rows) > 8:
        link.add(f"… and {len(with_rows) - 8} more frame(s).")
    for producer, info in producers[:6]:
        built = f"built by {info.get('by')}" + (" (from cache this pass)" if info.get("cached") else "")
        link.did(producer, f"built by {info.get('by')}",
                 text=f"`{producer}` {built}")
    if len(producers) > 6:
        link.add(f"… and {len(producers) - 6} more derived frame(s).")
    link.got("Frames carried on", f"{len(with_rows)}", f"{total:,} rows")
    return link


def _cohort_link(run: Optional[Any]) -> Link:
    link = Link("cohort", "Cohort and settings")
    if run is None:
        return link.gap("No run recorded for this view.")
    config = dict(getattr(run, "config", None) or {})
    inputs = dict(getattr(run, "inputs", None) or {})
    link.artifact = f"run #{run.id}"
    window = f"{config.get('study_start', '?')} to {config.get('study_end', '?')}"
    exclusions = list(inputs.get("exclusions") or [])
    flags = list(inputs.get("flags") or [])
    excluded_rows = sum(int(item.get("rows") or 0) for item in exclusions)
    link.headline = (f"{run.scope} / {run.factor} over {window}: {excluded_rows:,} row(s) "
                     f"excluded by {len(exclusions)} rule(s), {len(flags)} suppression rule(s) "
                     f"applied.")
    link.read("Line selected", f"{run.scope} / {run.factor}")
    link.read("Rows offered by the source", f"{_rows_read(inputs):,}")
    link.did("Study window", window)
    link.did("Confidence level", config.get("confidence_level", "?"))
    link.did("Numerator basis", config.get("numerator_basis", "?"))
    link.did("Minimum cohort", config.get("min_cohort_size", "?"))
    if excluded_rows:
        link.did("Rows excluded", f"{excluded_rows:,}",
                 f"across {len(exclusions)} rule(s)")
    for reason, rows in _by_reason(exclusions).items():
        stale = " (measured under an earlier basis)" if any(
            e.get("stale") for e in exclusions if e.get("reason") == reason) else ""
        link.did(f"excluded: {reason}", f"{rows:,} rows",
                 text=f"{rows:,} row(s) excluded: {reason}{stale}")
    for flag in flags:
        link.did(f"withheld: {flag.get('rule')}", f"{int(flag.get('count') or 0):,} cells",
                 f"in `{flag.get('of')}`",
                 text=f"{int(flag.get('count') or 0):,} cell(s) withheld: {flag.get('rule')} "
                      f"in `{flag.get('of')}` — kept in the frame, reported as suppressed"
                      + (" (measured under an earlier basis)" if flag.get("stale") else ""))
    if inputs.get("known"):
        if not exclusions:
            link.did("Exclusions", "none", "no stage recorded dropping a row")
        if not flags:
            link.did("Cells withheld", "none",
                     "every published cell cleared the minimum-cohort rule")
        link.add("Each exclusion above is counted where the rows disappeared; the surviving "
                 "row count was not recorded stage by stage, so it is not summed here.")
    else:
        link.gap("Exclusions and suppressions were not recorded for this run.")
    link.got("Handed to the screen", f"{int(run.tests_run or 0):,} tests",
             f"{run.scope} / {run.factor}")
    for note in list(inputs.get("notes") or [])[:3]:
        link.add(f"note — {note}")
    return link


def _screen_link(run: Optional[Any]) -> Link:
    link = Link("screen", "Statistical screen")
    if run is None:
        return link.gap("No run recorded for this view.")
    found = _records.findings_for(run.id)
    method = str(getattr(run, "method_version", "") or "unknown")
    detectors = sorted({str(getattr(f, "detector", "")) for f in found if getattr(f, "detector", "")})
    link.artifact = f"run #{run.id} · method {method}"
    if not found:
        return link.gap("This run recorded no findings.")
    link.headline = (f"{int(run.tests_run or 0):,} tests over {len(detectors)} detector(s) "
                     f"produced {len(found)} finding(s).")
    link.read("Cohort", f"{run.scope} / {run.factor}")
    link.read("Tests to run", f"{int(run.tests_run or 0):,}")
    link.did("Method version", f"`{method}`")
    link.did("Detectors run", f"{len(detectors)}", ", ".join(detectors[:8]))
    if run.alpha is not None:
        link.did("Significance level", f"{run.alpha}")
    link.did("Duration", f"{float(run.duration_ms or 0) / 1000:.1f} s")
    link.got("Findings", f"{len(found)}",
             _by_severity(found) + " — every one is listed below")
    for finding in found[:6]:
        link.got(str(getattr(finding, "finding_key", "")),
                 str(getattr(finding, "headline", ""))[:70],
                 text=f"`{finding.finding_key}` — {str(finding.headline)[:200]}")
    if len(found) > 6:
        link.add(f"… and {len(found) - 6} more finding(s), all of them in the table under "
                 f"'What became of each finding'.")
    return link


def _judgement_link(run: Optional[Any]) -> Link:
    link = Link("judgement", "Model judgement", attributed=True)
    if run is None:
        return link.gap("No run recorded for this view.")
    batches = _records.judgement_batches(run.id)
    if not batches:
        return link.gap("No model judgement is recorded for this run. Judgements are "
                        "recorded from the audit trail onward; nothing has been back-filled.")
    latest = batches[-1]
    judgements = _records.judgements_for(run.id)
    keys = {str(getattr(f, "finding_key", "")) for f in _records.findings_for(run.id)}
    link.artifact = f"run #{run.id} · {len(batches)} pass(es)"
    link.headline = (f"{latest['analysts']} analyst(s) were given {run.findings} finding(s) "
                     f"and returned {latest['items']} entries, {latest['ok']} of them usable.")
    link.read("Findings it was given", f"{run.findings}")
    link.read("Fact sheet", "line-id'd figures only",
              "the same sheet the pages show")
    link.did("Passes", f"{len(batches)}", f"at {latest['at']}")
    link.did("Entries returned", f"{latest['ok']}/{latest['items']} usable")

    # Anything worth looking at is counted over the whole batch and put above the list,
    # because the list is shortened and a problem that only shows on the eleventh
    # recommendation is a problem nobody sees.
    invented = [(j, [c for c in j.citations if not points_somewhere(c, keys)])
                for j in judgements]
    invented = [(j, cites) for j, cites in invented if cites]
    if invented:
        who = _who_names_nothing(invented)
        link.did("Citations that name nothing", f"{sum(len(cites) for _, cites in invented)}",
                 _who_names_nothing(invented),
                 text=f"⚠ {sum(len(cites) for _, cites in invented)} citation(s) in this batch name "
                      f"nothing recorded for this run — {who}"
                      + (f"; {len(invented) - 3} more recommendation(s) likewise"
                         if len(invented) > 3 else "")
                      + ". A citation is the model's account of its own evidence; nothing here was "
                        "edited to make it fit.")
    bare = [j for j in judgements if j.unsourced]
    if bare:
        link.did("Figures not on its fact sheet", f"{len(bare)} recommendation(s)",
                 "check those numbers against the data before quoting them",
                 text=f"{len(bare)} recommendation(s) carry a figure that is not on the fact "
                      f"sheet they were given — check those numbers against the data before "
                      f"quoting them.")
    link.got("Recommendations", f"{len(judgements)}",
             "each carrying the evidence it claims to have used")
    for judgement in judgements[:6]:
        if not judgement.ok and not judgement.rec_id:
            link.got(f"{judgement.analyst}", "no answer",
                     text=f"{judgement.analyst}: no answer — {judgement.error[:120] or 'failed'}")
            continue
        cites = ", ".join(f"`{c}`" for c in judgement.citations[:5]) or "nothing cited"
        citation_note = ("cited " + cites
                         + (f"; unsourced figures: {', '.join(judgement.unsourced[:5])}"
                            if judgement.unsourced else "; no unsourced figures"))
        # The evidence claim travels with the recommendation it belongs to, not as a line of
        # its own: apart they read as two facts, together they are the one thing worth
        # checking about this recommendation.
        link.got(f"{judgement.analyst} · P{judgement.priority} {judgement.subject}",
                 judgement.headline[:90], citation_note,
                 text=f"{judgement.analyst} · P{judgement.priority} {judgement.subject} — "
                      f"{judgement.headline[:150]} · {citation_note}")
    if len(judgements) > 6:
        link.add(f"… and {len(judgements) - 6} more recommendation(s) in this batch.")
    return link


def _who_names_nothing(invented: List[tuple]) -> str:
    """Which recommendation pointed at something that was never recorded."""
    return "; ".join(f"{j.analyst}/{j.rec_id} cited " + ", ".join(f"`{c}`" for c in cites[:3])
                     for j, cites in invented[:3])


def _questions_link(fingerprint: str, scope: str, factor: str) -> Link:
    link = Link("questions", "Questions asked")
    conversations = _records.conversations(fingerprint=fingerprint, limit=3)
    link.read("Searched", f"bundle `{fingerprint[:12] or '?'}`", f"for '{scope}'")
    if not conversations:
        link.did("Keyword search", "nothing to search", "no conversation recorded")
        return link.gap("No questions have been asked about this bundle, so nothing here "
                        "has been challenged.")
    latest = conversations[0]
    link.headline = (f"{len(conversations)} conversation(s) asked about this bundle, most "
                     f"recent {latest.get('created')}; searching for \"{scope}\" found "
                     f"{'something' if _records.search(str(scope or ''), fingerprint=fingerprint, limit=1) else 'nothing'}.")
    link.did("Keyword match", f'"{scope}"',
             "matching what people typed, not judging what they meant")
    link.got("Conversations", f"{len(conversations)}", f"most recent {latest.get('created')}")
    hits = _records.search(str(scope or ""), fingerprint=fingerprint, limit=3)
    if hits:
        link.got("Matching exchanges", f"{len(hits)}",
                 text="keyword match on \"" + str(scope) + "\": " + "; ".join(
                     f"{h.kind} — {str(h.title)[:60]}" for h in hits)
                 + " (keyword match on what was asked, not a judgement that it is about this view)")
    else:
        link.gap(f"No recorded exchange mentions \"{scope}\" by name.")
    return link


def _document_link(run: Optional[Any], fingerprint: str, scope: str, factor: str) -> Link:
    link = Link("document", "Issued report")
    reports = _records.reports(fingerprint=fingerprint, scope=scope, factor=factor, limit=1)
    link.read("Findings available", f"{getattr(run, 'findings', 0) if run else 0}",
              "whatever the screen recorded")
    if not reports:
        link.did("Sections written", "none", "no document has been built for this view")
        return link.gap("No report has been issued for this view, so nothing has been "
                        "published from these findings yet.")
    report = reports[0]
    link.artifact = f"report {report.short}"
    cited = _records.report_citations(report.sha)
    used = sorted({item for values in cited.values() for item in values})
    body = _records.report_bytes(report.sha)
    link.headline = (f"{len(report.sections or [])} section(s) drawn from this view, printing "
                     f"{len(used)} of the evidence offered, written once and never re-rendered.")
    link.add(f"`{report.name}` — {report.label()}, {len(report.sections or [])} section(s), "
             f"sha {report.short}.")
    link.read("Sections offered", f"{len(report.sections or [])}")
    if cited:
        link.did("Evidence cited by section", f"{len(used)} distinct",
                 f"across {len(cited)} section(s)")
        link.got("Stored document", f"`{report.short}`",
                 f"{len(body or b''):,} bytes on disk, unchangeable from here")
        for section, items in list(cited.items())[:6]:
            link.got(f"§{section}", f"{len(items)} citation(s)",
                     text=f"§{section} used {', '.join(f'`{i}`' for i in items[:6])}"
                          + (f" … (+{len(items) - 6} more)" if len(items) > 6 else ""))
    else:
        link.gap("This report was stored before sections recorded what they used; what it "
                 "quoted cannot be stated without guessing, so it is not stated.")
    return link


def _rows_read(inputs: Dict[str, Any]) -> int:
    return sum(read_rows(r) for r in (inputs.get("reads") or []) if read_rows(r))


def _by_reason(exclusions: List[Dict[str, Any]]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for item in exclusions:
        out[item.get("reason", "unspecified")] = (
            out.get(item.get("reason", "unspecified"), 0) + int(item.get("rows") or 0))
    return out


def _by_severity(found: List[Any]) -> str:
    counts: Dict[str, int] = {}
    for finding in found:
        severity = str(getattr(finding, "severity", "") or "unspecified")
        counts[severity] = counts.get(severity, 0) + 1
    return ", ".join(f"{count} {severity}" for severity, count in sorted(counts.items()))


def funnel(run: Optional[Any], *, fingerprint: str = "", scope: str = "",
           factor: str = "") -> List[Dict[str, str]]:
    """
    The whole line as one table: stage, what went in, what was done, what came out.

    The page opens with this so the six sections underneath are elaboration of a shape the
    reader already has, rather than six walls of prose. Every cell is a number the record
    holds; "not recorded" is written where it does not, because an empty cell invites a
    guess and a stated gap does not.
    """
    inputs = dict(getattr(run, "inputs", None) or {}) if run is not None else {}
    reads = [r for r in (inputs.get("reads") or []) if read_rows(r)]
    rows_read = sum(read_rows(r) for r in reads)
    exclusions = list(inputs.get("exclusions") or [])
    excluded = sum(int(item.get("rows") or 0) for item in exclusions)
    withheld = sum(int(flag.get("count") or 0) for flag in (inputs.get("flags") or []))
    not_recorded = "not recorded"

    stages: List[Dict[str, str]] = [{
        "Stage": "Files",
        "Goes in": (f"{len(reads)} frame(s), {rows_read:,} rows" if reads else not_recorded),
        "Done to it": (f"{len(inputs.get('producers') or {})} derived frame(s) built"
                       if inputs.get("known") else not_recorded),
        "Comes out": (f"{rows_read:,} rows in memory" if reads else not_recorded),
    }]
    stages.append({
        "Stage": "Cohort",
        "Goes in": f"{run.scope} / {run.factor}" if run else not_recorded,
        "Done to it": (f"{excluded:,} rows excluded, {withheld} cells withheld"
                       if inputs.get("known") else not_recorded),
        "Comes out": (f"{int(run.tests_run or 0):,} tests' worth of data" if run else not_recorded),
    })
    if run is not None:
        found = _records.findings_for(run.id)
        detectors = {str(getattr(f, "detector", "")) for f in found if getattr(f, "detector", "")}
        stages.append({
            "Stage": "Screen",
            "Goes in": f"{int(run.tests_run or 0):,} tests",
            "Done to it": f"{len(detectors)} detector(s), method {run.method_version}",
            "Comes out": f"{run.findings} finding(s)",
        })
        batches = _records.judgement_batches(run.id)
        judgements = _records.judgements_for(run.id)
        keys = {str(getattr(f, "finding_key", "")) for f in found}
        bad_cites = sum(1 for j in judgements for c in j.citations
                        if not points_somewhere(c, keys))
        stages.append({
            "Stage": "Model",
            "Goes in": f"{run.findings} finding(s) on a fact sheet",
            "Done to it": (f"{batches[-1]['analysts']} analyst(s), {batches[-1]['ok']}/"
                           f"{batches[-1]['items']} usable"
                           + (f", {bad_cites} citation(s) naming nothing" if bad_cites else "")
                           ) if batches else "never asked",
            "Comes out": f"{len(judgements)} recommendation(s)" if judgements else "none",
        })
    reports = _records.reports(fingerprint=fingerprint, scope=scope, factor=factor, limit=1)
    if reports:
        report = reports[0]
        cited = _records.report_citations(report.sha)
        used = {item for values in cited.values() for item in values}
        stages.append({
            "Stage": "Report",
            "Goes in": "the findings and recommendations for this view",
            "Done to it": (f"{len(cited)} section(s) cited their evidence" if cited
                           else "section citations not recorded"),
            "Comes out": f"`{report.short}` · {len(report.sections or [])} section(s), "
                         f"{len(used)} distinct citation(s)",
        })
    else:
        stages.append({"Stage": "Report", "Goes in": "findings and recommendations",
                       "Done to it": "nothing built", "Comes out": "no document yet"})
    return stages


# ---------------------------------------------------------------------------
# what became of each finding
# ---------------------------------------------------------------------------

def usage(run: Optional[Any], store: Optional[Dict[str, Any]] = None, *,
          report: Optional[Any] = None,
          section_cites: Optional[Dict[str, List[str]]] = None) -> List[Usage]:
    """
    For every finding in a run: did it reach the document, and if not, why.

    The answer is assembled from what each component emitted about itself — the analyst's
    citations and the sections' citations — never from resemblance between the prose and
    the finding. Where a report predates section citations, ``status`` is
    ``report unrecorded`` rather than a guess.
    """
    if run is None:
        return []
    found = _records.findings_for(run.id)
    if not found:
        return []
    cited_by = _records.judgement_citations(run.id)
    if report is None:
        fingerprint = str(getattr(run, "fingerprint", "") or
                          ((store or {}).get("bundle_meta") or {}).get("fingerprint") or "")
        reports = _records.reports(fingerprint=fingerprint, scope=run.scope,
                                   factor=run.factor, limit=1)
        report = reports[0] if reports else None
    if section_cites is None and report is not None:
        section_cites = _records.report_citations(report.sha)
    known_citations = {item for values in (section_cites or {}).values() for item in values}

    out: List[Usage] = []
    for finding in found:
        key = str(getattr(finding, "finding_key", ""))
        item = Usage(finding_key=key, detector=str(getattr(finding, "detector", "")),
                     subject=str(getattr(finding, "subject", "")),
                     severity=str(getattr(finding, "severity", "")),
                     headline=str(getattr(finding, "headline", "")),
                     cited_by=list(cited_by.get(key, [])))
        item.in_report_sections = sorted(
            section for section, items in (section_cites or {}).items() if key in items)
        nobody = ("no analyst cited it and no section printed it" if not item.cited_by
                  else "cited by an analyst, but no section printed it")
        if item.in_report_sections:
            item.status = "used"
            item.reason = "quoted in " + ", ".join(f"§{sec}" for sec in item.in_report_sections)
        elif section_cites is None and report is None:
            item.status = "no report"
            item.reason = "nothing has been issued for this view yet"
        elif report is None:
            # A document being written right now: the sections have reported their own usage
            # and this finding was not among them.
            item.status = "not printed"
            item.reason = f"recorded by the screen; {nobody}"
        elif not section_cites:
            item.status = "report unrecorded"
            item.reason = ("the stored report predates section citations, so its usage "
                           "cannot be stated without guessing")
        elif known_citations:
            item.status = "left out"
            item.reason = f"recorded by the screen; {nobody}"
        else:
            item.status = "report unrecorded"
            item.reason = "the stored report recorded no citations at all"
        out.append(item)
    return out


def points_somewhere(citation: str, known_findings: Optional[Iterable[str]] = None) -> bool:
    """
    Whether a citation names something that was actually recorded.

    Three things a model legitimately cites: a finding in this run, a line of the fact
    sheet it was handed (``LEVEL …``, ``YEAR …``, ``CUT …``), or another recommendation.
    Anything else is a pointer into nowhere, and saying so is the closest this gets to
    checking the model's reasoning without another model.
    """
    text = _records.clean_citation(citation)
    if not text:
        return False
    if known_findings is not None and text in set(known_findings):
        return True
    return text.split(" ", 1)[0] in line_prefixes() or "/" in text


def line_prefixes() -> Tuple[str, ...]:
    """
    The first word of every fact-sheet line id the ledger can emit.

    Read from ``_ledger`` rather than repeated here: the day someone adds a line type, a
    copy in this file would start calling perfectly good citations invented ones.
    """
    try:
        from pipeline.insights import _ledger
        return tuple(getattr(_ledger, "LINE_PREFIXES", ())) or ("LEVEL", "YEAR", "CUT")
    except Exception:  # noqa: BLE001 - a missing ledger must not break the whole trail
        return ("LEVEL", "YEAR", "CUT")


def read_rows(entry: Dict[str, Any]) -> int:
    """Rows a read carried, falling back to the count the file itself reported."""
    for key in ("rows", "file_rows"):
        try:
            count = int(entry.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if count:
            return count
    return 0


def resolve(citation: str, run: Optional[Any]) -> Tuple[str, str]:
    """
    What a citation points at: ``("finding", …)``, ``("line", …)`` or ``("unresolved", …)``.

    The model cites either a finding id or a fact-sheet line id. Both are checked against
    what the run actually contained, so a citation to something that does not exist is
    caught here instead of being taken on trust.
    """
    text = _records.clean_citation(citation)
    if run is None or not text:
        return ("unresolved", text)
    for finding in _records.findings_for(run.id):
        if str(getattr(finding, "finding_key", "")) == text:
            return ("finding", str(getattr(finding, "headline", ""))[:200])
    if text.split(" ", 1)[0] in line_prefixes():
        return ("line", "a line of the fact sheet the analysts were given; the fact sheet "
                        "itself is not kept in the record, only its line ids")
    if "/" in text:
        return ("recommendation", text)
    return ("unresolved", text)


def tie_out(phrase: str, *, sha: str = "", fingerprint: str = "", scope: str = "",
            factor: str = "") -> List[str]:
    """
    Back-tie a figure or phrase from a stored report to its origin.

    Returns the line in reading order — section, finding, run, source — as sentences. A
    phrase that appears nowhere in the stored document is reported as such rather than
    matched loosely: a tie-out that nearly works is worse than one that fails.
    """
    text = str(phrase or "").strip()
    if not text:
        return ["Nothing was asked for."]
    if not sha:
        reports = _records.reports(fingerprint=fingerprint, scope=scope, factor=factor, limit=1)
        if not reports:
            return ["No report is stored for this view, so there is nothing to tie back from."]
        sha = reports[0].sha
    all_blocks = _records.report_blocks(sha)
    if not all_blocks:
        return [f"Report {sha[:12]} has no readable sections in the record, so there is "
                "nothing to tie back from."]
    blocks = [b for b in all_blocks if text in f"{b.heading}\n{b.text}"][:2]
    if not blocks:
        return [f"`{text[:60]}` does not appear in report {sha[:12]}, so there is nothing to "
                "tie back. The document is quoted exactly; it is not searched approximately."]
    run = None
    citations = _records.report_citations(sha)
    where = ", ".join(f"§{b.heading}" for b in blocks)
    lines: List[str] = [f"Report {sha[:12]}: `{text[:60]}` appears in {where} "
                        f"({len(blocks)} section(s); address {blocks[0].cite()})."]
    cited = citations.get(_section_of(blocks[0].heading), [])
    if not cited:
        cited = [item for items in citations.values() for item in items]
        if cited:
            lines.append("The section that printed it recorded no citations of its own, so "
                         "everything the document cites is listed instead — a wider net, and "
                         "labelled as one.")
    if not cited:
        lines.append("The section records no citations, so the line stops here: the report "
                     "was stored before sections reported what they used.")
        return lines
    reports = _records.reports(fingerprint=fingerprint or None, scope=scope or None,
                               factor=factor or None, limit=5)
    for candidate in reports:
        if candidate.sha == sha:
            rows = _records.runs(fingerprint=candidate.fingerprint, scope=candidate.scope,
                                 factor=candidate.factor, limit=1)
            run = rows[0] if rows else None
            if run is not None:
                lines.append(f"Run #{run.id} ({run.scope} / {run.factor}, method "
                             f"{getattr(run, 'method_version', '?')}).")
            break
    for item in cited[:6]:
        kind, detail = resolve(item, run)
        if kind == "finding":
            lines.append(f"`{item}` — {detail}")
        elif kind == "line":
            lines.append(f"`{item}` — {detail}")
        elif kind == "recommendation":
            lines.append(f"`{item}` — a recommendation, printed by the advice section.")
        else:
            lines.append(f"`{item}` — not found among the findings recorded for this run.")
    if run is not None:
        inputs = dict(getattr(run, "inputs", None) or {})
        if inputs.get("known"):
            lines.append(f"Built from {int(inputs.get('rows_read') or 0):,} rows read into "
                         f"bundle {str(inputs.get('fingerprint'))[:12]}.")
        else:
            lines.append("The input census for this run was never recorded, so the line ends "
                         "at the run.")
    return lines


def _section_of(heading: str) -> str:
    """Map a stored block heading back to the section id that emitted it."""
    wanted = str(heading or "").strip().lower().rstrip(":")
    try:
        from pipeline.slides.slide_08_report_builder import sections as _sections
    except Exception:  # noqa: BLE001 - the mapping is a convenience, not a dependency
        return ""
    for section in _sections.discover():
        title = str(getattr(section, "TITLE", "")).strip().lower().rstrip(":")
        if title and title == wanted:
            return str(getattr(section, "SECTION_ID", ""))
    return ""
