"""
_schema.py — Result types shared by every detector and every consumer.

``StatFinding`` is deliberately structured rather than prose. A prose blob from the
statistics layer would defeat the point: the LLM slide needs to rank, group and cite
individual findings, and a report needs to select a subset. The ``method`` field is
mandatory for the same reason the transforms cite their pricing basis — a number
without a stated method is not evidence.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from pipeline.helpers._cache import AnalysisConfig

INFO = "info"
WATCH = "watch"
MATERIAL = "material"

#: Sort order for ranking and for the "worst first" default view.
SEVERITY_ORDER = {INFO: 0, WATCH: 1, MATERIAL: 2}
SEVERITY_ICON = {INFO: "ⓘ", WATCH: "▲", MATERIAL: "■"}

#: What each prompt scope may be shown. ``None`` means the whole block. Kept here rather than
#: in the configuration module so a severity rename cannot leave a scope silently empty: an
#: unknown scope falls back to everything, never to nothing.
_SCOPE_SEVERITIES: Dict[str, Optional[Iterable[str]]] = {
    "all": None,
    "material+watch": (MATERIAL, WATCH),
    "material": (MATERIAL,),
}

#: What kind of claim a finding is making. Severity alone was being read as "this was
#: tested and it came out significant", which is true of some findings and false of
#: others: a Gini is a description, a coverage share is a warning about the *other*
#: findings, and only a `test` has a p-value to argue with.
KIND_TEST = "test"
KIND_DESCRIPTIVE = "descriptive"
KIND_CAVEAT = "caveat"
KINDS: Tuple[str, ...] = (KIND_TEST, KIND_DESCRIPTIVE, KIND_CAVEAT)
KIND_LABEL = {
    KIND_TEST: "Tested",
    KIND_DESCRIPTIVE: "Descriptive",
    KIND_CAVEAT: "Caveat",
}
KIND_HELP = {
    KIND_TEST: "Carries a p-value judged against α; severity is a statement about evidence.",
    KIND_DESCRIPTIVE: "No test behind it — a quantity measured, not a hypothesis challenged. "
                      "Severity here grades size, never significance.",
    KIND_CAVEAT: "Weakens the findings it points at rather than describing the experience. "
                 "A caveat sitting beside a finding it undermines is the worst kind of noise.",
}

#: Declarative plot kinds the renderer knows how to draw. A detector says what its
#: evidence *is*; it never builds a figure, so the eleven charts on this screen stay
#: visually identical to each other and to slides 01-04.
PLOT_KINDS: Tuple[str, ...] = ("series", "step", "bars", "pareto", "interval", "composition", "scatter")

#: Rows carried inside a finding. Bounded because the finding is stored in the session
#: artifact, written into a downloadable JSON, and read by a human: a 6,215-row cell
#: table belongs in a download, not in a card. The renderer is told when rows were cut.
MAX_EVIDENCE_ROWS = 40


@dataclass
class EvidenceDetail:
    """
    The rows and the picture behind one finding, shipped inside the finding.

    This exists because ``evidence`` was a pointer — ``ae_by_factor:CI:State:NT`` — that
    nothing in the codebase ever resolved, so the screen invited the reviewer to "go and
    check" something they could not open. Carrying the rows makes the finding
    self-contained: it survives the JSON export, it still describes the same numbers
    after the view moves, and it is what an investigation file would keep.

    Deliberately excluded from ``StatReport.for_prompt()``. The digits a model may quote
    stay exactly the headline plus the named summary statistics; a value visible only in
    an evidence table is for the human. Every number published is a number the invention
    checker can no longer catch, so the two sets are kept apart on purpose.
    """

    source: str = ""                              # store key the rows came from
    columns: List[Dict[str, str]] = field(default_factory=list)   # {key,label,unit,decimals}
    rows: List[Dict[str, Any]] = field(default_factory=list)
    plot: Dict[str, Any] = field(default_factory=dict)            # {kind,x,y,band,markers,...}
    note: str = ""
    rows_total: int = 0                           # before truncation, so the cut is visible

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Optional[Dict[str, Any]]) -> Optional["EvidenceDetail"]:
        if not payload:
            return None
        return cls(
            source=str(payload.get("source") or ""),
            columns=list(payload.get("columns") or []),
            rows=list(payload.get("rows") or []),
            plot=dict(payload.get("plot") or {}),
            note=str(payload.get("note") or ""),
            rows_total=int(payload.get("rows_total") or 0),
        )

    @property
    def truncated(self) -> bool:
        return self.rows_total > len(self.rows)


@dataclass
class FindingSize:
    """
    How much a finding matters in units someone can act on.

    Severity answers "is this distinguishable from noise". It does not answer "should I
    care", and on this screen the two came apart constantly: an A/E 0.99 off four claims
    can be tested and cleared while a 1.03 off 900 claims is the actual finding. The
    renderer sorts and labels by this, never by severity alone.
    """

    excess_claims: Optional[float] = None      # signed actual - expected where meaningful
    share_of_expected: Optional[float] = None  # |excess| / expected
    exposure: Optional[float] = None           # person-years, or claim-years for recovery
    exposure_unit: str = "policy-years"        # the recovery line is NOT policy-years
    money: Optional[float] = None              # sum insured / benefit-weighted, if derivable
    money_basis: str = ""                      # how the money figure was built, or ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Optional[Dict[str, Any]]) -> Optional["FindingSize"]:
        if not payload:
            return None
        return cls(
            excess_claims=_maybe_float(payload.get("excess_claims")),
            share_of_expected=_maybe_float(payload.get("share_of_expected")),
            exposure=_maybe_float(payload.get("exposure")),
            exposure_unit=str(payload.get("exposure_unit") or "policy-years"),
            money=_maybe_float(payload.get("money")),
            money_basis=str(payload.get("money_basis") or ""),
        )

    def one_line(self) -> str:
        bits: List[str] = []
        if self.excess_claims is not None:
            bits.append(f"{self.excess_claims:+,.0f} claims")
        if self.share_of_expected is not None:
            bits.append(f"{self.share_of_expected:.1%} of expected")
        if self.exposure is not None:
            bits.append(f"{self.exposure:,.0f} {self.exposure_unit}")
        if self.money is not None:
            bits.append(f"{self.money:,.0f} {self.money_basis}".strip())
        return " · ".join(bits)


def _maybe_float(value: Any) -> Optional[float]:
    """A float, or None for absent/NaN — the difference matters when sorting."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number


@dataclass
class StatFinding:
    """
    One calculated observation.

    Attributes
    ----------
    id : str
        Stable identity, ``detector|subject``, used as the citation key downstream.
    detector : str
        Detector id that produced it.
    subject : str
        What the finding is about, e.g. ``"IP"`` or ``"TPD · Occupation Class = 5"``.
    measure : str
        Experience line the finding belongs to, or ``"All"``.
    severity : str
        One of ``info`` / ``watch`` / ``material``.
    headline : str
        One sentence, states the number rather than adjectives about it.
    statistics : dict
        The named numbers behind the headline. Values stay raw and typed; formatting
        happens in the renderer, not here.
    method : str
        Exact statistic and threshold used. Shown to the user next to the number.
    evidence : list of str
        ``store_key`` or ``store_key:cell`` references. Must name only frames the
        detector actually read — a pointer to a frame nobody opened is worse than no
        pointer, because it claims a check that did not happen.
    kind : str
        One of ``test`` / ``descriptive`` / ``caveat``. Decides how severity is displayed.
    what_it_tests : str
        Plain sentence naming the question asked, copied in by the engine from the
        detector's ``WHAT_IT_TESTS`` so a stored finding explains itself without code.
    detail : EvidenceDetail, optional
        The rows and the picture behind the headline.
    size : FindingSize, optional
        Materiality in claims/exposure/money.
    tests_run : int
        Hypothesis tests behind this finding (candidate changepoints, levels screened,
        per-cell χ² groups). Summed for the multiplicity statement, because 300 tests
        at α = 0.05 will produce ~15 findings by chance and silence about that is a lie.
    found : bool
        False when the test ran properly and came back inside noise. The result is still
        recorded and still counted — a test that found nothing is evidence that someone
        looked — but a screen of sixty cards reading "nothing here" teaches a reader
        nothing, so the screen groups those separately.
    cross_check : bool, optional
        When a finding rests on two routes to the same verdict (an interval and a test),
        whether they agreed. ``False`` means one is miscalculated, and the finding must
        not claim significance either way.
    """

    id: str
    detector: str
    subject: str
    measure: str
    severity: str
    headline: str
    statistics: Dict[str, Any] = field(default_factory=dict)
    method: str = ""
    evidence: List[str] = field(default_factory=list)
    kind: str = KIND_TEST
    what_it_tests: str = ""
    detail: Optional[EvidenceDetail] = None
    size: Optional[FindingSize] = None
    tests_run: int = 1
    found: bool = True
    cross_check: Optional[bool] = None

    @property
    def rank(self) -> int:
        return SEVERITY_ORDER.get(self.severity, 0)

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["detail"] = self.detail.to_dict() if self.detail else None
        payload["size"] = self.size.to_dict() if self.size else None
        return payload

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "StatFinding":
        keep = {k: payload.get(k) for k in (
            "id", "detector", "subject", "measure", "severity", "headline",
            "statistics", "method", "evidence", "kind", "what_it_tests",
            "tests_run", "cross_check") if payload.get(k) is not None}
        finding = cls(**keep)
        finding.detail = EvidenceDetail.from_dict(payload.get("detail"))
        finding.size = FindingSize.from_dict(payload.get("size"))
        return finding

    def numbers(self) -> List[float]:
        """Every numeric value this finding asserts, for the ledger-parity test."""
        out: List[float] = []

        def walk(value: Any) -> None:
            if isinstance(value, bool):
                return
            if isinstance(value, (int, float)):
                out.append(float(value))
            elif isinstance(value, dict):
                for item in value.values():
                    walk(item)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    walk(item)

        walk(self.statistics)
        return out

    def one_line(self) -> str:
        return f"[{self.severity.upper()}] {self.subject}: {self.headline}"



@dataclass
class StatReport:
    """The whole result of one trigger, keyed so a rerun can be shown to be unchanged."""

    key: str = ""
    fingerprint: str = ""
    scope: str = "All measures"
    factor: str = "No factor"
    created: str = ""
    duration_ms: float = 0.0
    findings: List[StatFinding] = field(default_factory=list)
    detector_errors: Dict[str, str] = field(default_factory=dict)
    detector_run: List[str] = field(default_factory=list)
    #: Per-detector wall-clock, so "no finding" can be told apart from "this detector was
    #: never really given a chance" and a slow test is visible instead of inferred.
    detector_ms: Dict[str, float] = field(default_factory=dict)
    #: The level every α in this report was derived from, carried so a stored finding can
    #: be read correctly a week later instead of being guessed at from the settings panel.
    alpha: float = 0.05
    confidence_level: float = 0.95
    tests_run: int = 0
    #: What each line's own year-to-year noise turned out to be, and so what every deviance
    #: on that line was divided by. A corrected p-value without this is unfalsifiable: the
    #: reader can see the verdict but not the standard it was held to.
    dispersion: Dict[str, Any] = field(default_factory=dict)
    dispersion_note: str = ""
    #: The nulls the verdicts were graded against, keyed ``"line|test"``, each holding the
    #: floors a shapeless version of that line reached. A threshold nobody can look up is a
    #: matter of faith, so the draws get stored with the verdict they permitted.
    calibration: Dict[str, Any] = field(default_factory=dict)
    calibration_note: str = ""

    #: Every claim the materiality layer weighed, with the bar and the observation for each
    #: gate — including the claims it let through. A withheld claim that leaves no trace is
    #: how a screen becomes unable to answer "what did you not tell me?".
    materiality: Dict[str, Any] = field(default_factory=dict)
    materiality_note: str = ""

    #: Which aspect claims were folded into their line's shape card, and which lines the screen
    #: still reads two contradictory ways — the second is reported, never smoothed over.
    ownership: Dict[str, Any] = field(default_factory=dict)
    ownership_note: str = ""

    def counts(self) -> Dict[str, int]:
        out = {INFO: 0, WATCH: 0, MATERIAL: 0}
        for finding in self.findings:
            out[finding.severity] = out.get(finding.severity, 0) + 1
        return out

    def kind_counts(self) -> Dict[str, int]:
        out = {kind: 0 for kind in KINDS}
        for finding in self.findings:
            out[finding.kind] = out.get(finding.kind, 0) + 1
        return out

    def by_kind(self, kind: str) -> List["StatFinding"]:
        return [f for f in self.findings if f.kind == kind]

    def sorted(self) -> List[StatFinding]:
        """
        Worst first, then biggest, then stable.

        The old order was severity then detector id then subject, which made a tie a
        dictionary entry: a p=1e-58 finding and a p=0.049 finding sat side by side and the
        most basic question on the page sorted eighth because "level" is late in the
        alphabet. Size breaks the tie; detector id keeps it deterministic for the tests.
        """
        def weight(finding: StatFinding) -> float:
            size = finding.size
            if size is None:
                return 0.0
            for value in (size.excess_claims, size.share_of_expected, size.exposure):
                if value is not None:
                    return abs(float(value))
            return 0.0

        return sorted(
            self.findings,
            key=lambda f: (-f.rank, -weight(f), f.detector, f.subject),
        )

    def subjects(self) -> List[str]:
        return sorted({f.subject for f in self.findings})

    def by_detector(self) -> Dict[str, List["StatFinding"]]:
        grouped: Dict[str, List["StatFinding"]] = {}
        for finding in self.findings:
            grouped.setdefault(finding.detector, []).append(finding)
        return grouped

    def worst(self, limit: int = 8) -> List["StatFinding"]:
        return self.sorted()[:limit]

    @property
    def expected_by_chance(self) -> float:
        """
        Findings a null book would produce at this α, given how many tests ran.

        A property rather than a method: it is a derived figure, and every place that
        prints it is inside an f-string where a forgotten pair of parentheses renders as
        ``<bound method ...>`` instead of a number.
        """
        return round(self.tests_run * self.alpha, 1) if self.tests_run else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "fingerprint": self.fingerprint,
            "scope": self.scope,
            "factor": self.factor,
            "created": self.created,
            "duration_ms": self.duration_ms,
            "alpha": self.alpha,
            "confidence_level": self.confidence_level,
            "tests_run": self.tests_run,
            "dispersion": self.dispersion,
            "dispersion_note": self.dispersion_note,
            "calibration": self.calibration,
            "calibration_note": self.calibration_note,
            "materiality": self.materiality,
            "materiality_note": self.materiality_note,
            "ownership": self.ownership,
            "ownership_note": self.ownership_note,
            "detector_errors": self.detector_errors,
            "detector_run": self.detector_run,
            "detector_ms": self.detector_ms,
            "findings": [f.to_dict() for f in self.findings],
        }

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "StatReport":
        return cls(
            key=str(payload.get("key", "")),
            fingerprint=str(payload.get("fingerprint", "")),
            scope=str(payload.get("scope", "All measures")),
            factor=str(payload.get("factor", "No factor")),
            created=str(payload.get("created", "")),
            duration_ms=float(payload.get("duration_ms") or 0.0),
            alpha=float(payload.get("alpha") or 0.05),
            confidence_level=float(payload.get("confidence_level") or 0.95),
            tests_run=int(payload.get("tests_run") or 0),
            # Stored already reduced to plain values (``LineDispersion.to_dict``), so it
            # comes back in the same shape it went out — a report read off disk must carry
            # the same divisors as the live run that wrote it.
            dispersion=dict(payload.get("dispersion") or {}),
            dispersion_note=str(payload.get("dispersion_note") or ""),
            calibration=dict(payload.get("calibration") or {}),
            calibration_note=str(payload.get("calibration_note") or ""),
            materiality=dict(payload.get("materiality") or {}),
            materiality_note=str(payload.get("materiality_note") or ""),
            ownership=dict(payload.get("ownership") or {}),
            ownership_note=str(payload.get("ownership_note") or ""),
            detector_errors=dict(payload.get("detector_errors") or {}),
            detector_run=list(payload.get("detector_run") or []),
            detector_ms={str(k): float(v) for k, v in (payload.get("detector_ms") or {}).items()},
            findings=[StatFinding.from_dict(f) for f in payload.get("findings") or []],
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, default=str)

    def render_text(self, limit: Optional[int] = None, include_method: bool = True,
                    severities: Optional[Iterable[str]] = None) -> str:
        """
        Compact plain-text block for a model prompt or a report body.

        Numbers only, one finding per line: this is the exact text whose digits the
        model is allowed to repeat.

        ``include_method=False`` drops the prose explanation of each statistic, which is
        roughly half the block. It is what prompts should use: the method text is for the
        human reading the screen, and every figure a model may quote stays in the line.

        ``severities`` narrows the block to the named severities — see ``for_prompt``. The
        note lines above the findings survive any narrowing, because a bare
        ``calibrated_p`` or ``dispersion_phi`` in a short block is no more readable than in
        a long one. Nothing is recomputed here: the same findings, fewer of them shown.

        ``detail`` (the evidence rows and plot spec) is never included. Only the headline
        and the named summary statistics are quotable; see ``EvidenceDetail``.
        """
        lines: List[str] = []
        if self.dispersion_note:
            # The model needs to know what it is looking at: without this line a finding's
            # dispersion_phi is a bare number, and the honest reading of a non-significant
            # result — "the line moves this much in an ordinary year" — is unavailable.
            lines.append(f"dispersion, what each deviance was divided by: {self.dispersion_note}")
        if self.ownership_note:
            lines.append(f"one claim per line: {self.ownership_note}")
        if self.materiality_note:
            lines.append(f"materiality gates: {self.materiality_note}")
        if self.calibration_note:
            # Without this the calibrated_p figures below are naked, and a model asked to
            # summarise the screen has no way to say "one draw in a thousand came this way".
            lines.append(f"null-calibrated floors: {self.calibration_note}")
        allowed = set(severities) if severities is not None else None
        for finding in (self.sorted() if limit is None else self.worst(limit)):
            if allowed is not None and finding.severity not in allowed:
                continue
            stats = ", ".join(f"{k}={_num(v)}" for k, v in finding.statistics.items())
            lines.append(
                f"- id={finding.id} kind={finding.kind} severity={finding.severity} "
                f"subject={finding.subject} headline={finding.headline}"
                + (f" | {stats}" if stats else "")
                + (f" | method={finding.method}" if include_method and finding.method else "")
            )
        return "\n".join(lines)

    def for_prompt(self, scope: str = "all") -> str:
        """
        Findings block for a model prompt: every figure, none of the prose.

        ``scope`` is a *presentation* choice, not a statistical one — no finding is
        recomputed or regraded, only some lines are withheld. It is recorded with the call
        and folded into the prompt cache key, because the block is also the list of figures
        the model is allowed to quote: narrowing it makes the unsourced-figure check
        stricter, since a figure from a line that was never shown cannot have been read.
        Measured on this bundle, ``material+watch`` is 23% of the block by characters and
        cuts a call from 41.0 s to 26.3 s — which is why the scope has to be visible rather
        than inferred, and why a run under one scope is not comparable with a run under
        another.
        """
        return self.render_text(include_method=False, severities=_SCOPE_SEVERITIES.get(scope))


@dataclass(frozen=True)
class StatContext:
    """
    Read-only inputs a detector may use.

    Detectors get frames through the accessors below rather than touching the store
    directly, so a renamed store key breaks one accessor instead of nine detectors.
    """

    store: Dict[str, Any]
    cfg: AnalysisConfig
    scope: str
    factor: str
    fingerprint: str = ""
    #: ``line -> LineDispersion`` for the current view, filled by the engine before the
    #: detectors run. Empty means "not computed yet", which the accessors below treat as a
    #: request to measure it now, so a context built by a test or a script behaves the same
    #: as one built by a triggered run.
    dispersion: Dict[str, Any] = field(default_factory=dict)

    #: ``"line|test" -> NullCalibration``, filled lazily by whichever detector asks about a
    #: test first. Mutable on purpose: the whole point is that a detector's calibration and a
    #: later leave-one-year-out pass read the *same* draws, so the null cannot shift between
    #: the statistic and the check on it. The engine copies it into the report at the end.
    calibration: Dict[str, Any] = field(default_factory=dict)

    def null_floors(self, line: str, test: str, *, years, observed, expected, alpha: float):
        """
        What nothing reaches on this line, for one named test.

        The detector hands over the rows it actually tested on and the α it is grading at, so
        the null is built from the same data the finding describes rather than from a second
        cut of the frame that happens to differ.
        """
        from pipeline.insights.stats._calibration import for_test

        return for_test(self, line, test, years=years, observed=observed, expected=expected,
                        phi=self.phi_for(line), alpha=alpha)

    def dispersion_for(self, line: str):
        """Measured dispersion for one line, estimating it on the spot if nobody has yet."""
        from pipeline.insights.stats._dispersion import for_line

        known = self.dispersion.get(line)
        return known if known is not None else for_line(self, line)

    def phi_for(self, line: str) -> float:
        """
        The divisor every deviance on this line must be put through.

        One call site, one answer: the number a detector divides by is the number in the
        appendix, not a second estimate made on the way to it.
        """
        return float(self.dispersion_for(line).phi)

    def line_path(self, line: str):
        """
        One line's yearly path as ``(years, claims, expected)``, oldest first.

        Detectors that work from a window total still owe their null a year-by-year path, and
        it must be the path of the rows their statistic actually covered — so this hands over
        the rows rather than a re-cut of the frame that might quietly differ. Callers that
        filter (a cohort floor, say) filter these arrays themselves and pass on what survives.
        """
        frame = self.by_year()
        if frame.empty or "Benefit" not in frame.columns:
            return [], [], []
        block = frame[frame["Benefit"].astype(str) == str(line)].sort_values("Year")
        if block.empty:
            return [], [], []
        return ([int(v) for v in block["Year"].tolist()],
                [float(v) for v in block["ClaimCount"].fillna(0.0).tolist()],
                [float(v) for v in block["ExpectedClaims"].fillna(0.0).tolist()])

    def frame(self, key: str):
        import pandas as pd

        value = self.store.get(key)
        return value if isinstance(value, pd.DataFrame) else pd.DataFrame()

    def summary(self):
        from pipeline.helpers._measure import summary_for

        return summary_for(self.store, self.scope)

    def by_year(self):
        from pipeline.helpers._measure import by_year_for

        return by_year_for(self.store, self.scope)

    def by_factor(self):
        from pipeline.helpers._measure import by_factor_for

        frame = by_factor_for(self.store, self.scope)
        return frame if not self.is_split else frame[frame["Dimension"] == self.factor]

    def by_factor_year(self):
        from pipeline.helpers._measure import by_factor_year_for

        frame = by_factor_year_for(self.store, self.scope)
        return frame if not self.is_split else frame[frame["Dimension"] == self.factor]

    @property
    def is_split(self) -> bool:
        from pipeline.helpers._measure import FACTOR_NONE

        return self.factor != FACTOR_NONE

    @property
    def is_all_measures(self) -> bool:
        from pipeline.helpers._benefit import ALL

        return self.scope == ALL

    def covers(self, measure: str) -> bool:
        """
        Whether a whole-bundle finding belongs to the measure actually selected.

        Some frames are whole-bundle by nature — the goodness-of-fit test and the
        pricing coverage are computed per benefit regardless of what the sidebar is
        showing. Quoting a CI finding while the user is looking at IP alone reads as a
        bug even though the number is right, so whole-bundle detectors must ask.
        """
        if self.is_all_measures:
            return True
        from pipeline.helpers._measure import RECOVERY

        name = str(measure)
        if name in (RECOVERY, "IP Termination"):
            return self.scope == RECOVERY
        return name == self.scope

    @property
    def confidence(self) -> float:
        return float(self.cfg.confidence_level)

    @property
    def min_cohort(self) -> float:
        return float(self.cfg.min_cohort_size)


def _num(value: Any) -> str:
    """Deterministic compact number formatting — same input, same bytes, every run."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if value != value:  # NaN
            return "nan"
        if abs(value) >= 1000:
            return f"{value:,.0f}"
        return f"{value:.4g}"
    return str(value)


def fmt(value: Any) -> str:
    """Public formatting helper for renderers."""
    return _num(value)


def top_findings(findings: Sequence[StatFinding], limit: int) -> List[StatFinding]:
    """Highest severity first, then detector order — the default cut for a panel."""
    return sorted(findings, key=lambda f: (-f.rank, f.detector, f.subject))[:limit]


def now_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
