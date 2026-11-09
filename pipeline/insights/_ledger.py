"""
_ledger.py — The compact fact sheet a model is allowed to read.

This is the single most important boundary in the LLM layer. The model is never sent
the store, never sent the exposure grid (24,878 priced cells in this bundle), and never
sent a claim. It is sent a few hundred lines of aggregates, and every digit it may
repeat has to appear in that text — which is what ``numbers_in`` and
``test_no_unsourced_numbers`` enforce.

The shape mirrors how an actuary would hand a colleague a working note: the whole-book
level first, then the year path, then the cut the user is actually looking at, then the
recovery line and the caveats. Order matters for a small model: the headline numbers
appear before the detail so they survive any truncation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Set

import pandas as pd

from pipeline.helpers._benefit import ALL
from pipeline.helpers._cache import AnalysisConfig
from pipeline.helpers._config import show_lapse
from pipeline.helpers._measure import FACTOR_NONE

#: Rows of a factor cut included per measure. Enough to name the movers, small enough
#: that a wide factor (State, Channel) cannot crowd out the rest of the sheet.
TOP_LEVELS_PER_MEASURE = 6
#: Years shown per measure before the path is summarised rather than listed.
MAX_YEARS_LISTED = 12

_NUM_RE = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")


@dataclass(frozen=True)
class Ledger:
    """The rendered sheet plus the numbers it contains, for citation checking."""

    text: str
    facts: int
    fingerprint: str
    scope: str
    factor: str

    def numbers(self) -> Set[str]:
        return numbers_in(self.text)


#: The first word of every line id this module can emit. The audit trail checks a model's
#: citations against this list, so it lives here beside the lines themselves: a copy kept
#: elsewhere drifts the day a line is added, and drift shows up as an honest citation being
#: called an invented one.
LINE_PREFIXES = frozenset({
    "BUNDLE", "VIEW", "MEASURE_LEVEL", "YEAR_PATH", "FACTOR_CUT", "GOODNESS_OF_FIT",
    "LEVEL", "YEAR", "CUT", "FIT", "RECOVERY", "LAPSE",
})


def build(store: Dict[str, Any], scope: str, factor: str, cfg: AnalysisConfig,
          max_facts: int = 240) -> Ledger:
    """
    Render the fact sheet for the current view.

    Parameters
    ----------
    store : dict
        The pipeline ``data_store``; read-only.
    scope : str
        Active measure selection (a benefit, ``IP Termination`` or ``All``).
    factor : str
        Active factor, or ``No factor``.
    cfg : AnalysisConfig
        The analysis settings, so the sheet states its own basis.
    max_facts : int
        Hard cap on data lines. Truncation is stated in the sheet, never silent.

    Returns
    -------
    Ledger
    """
    from pipeline.helpers._measure import by_factor_for, by_year_for, summary_for

    lines: List[str] = []
    meta = store.get("bundle_meta") or {}
    fingerprint = str(meta.get("fingerprint") or "")

    lines.append(f"BUNDLE fingerprint={fingerprint}")
    lines.append(
        f"WINDOW from={cfg.study_start} to={cfg.study_end} "
        f"confidence={cfg.confidence_level} numerator_basis={cfg.numerator_basis} "
        f"rate_scale={int(cfg.scale_factor)} min_cohort={cfg.min_cohort_size} "
        f"full_credibility_claims={cfg.full_credibility_threshold}"
    )
    lines.append(f"VIEW measure={scope} factor={factor}")

    counted = 0

    summary = summary_for(store, scope)
    if not summary.empty:
        lines.append("MEASURE_LEVEL measure|claims|expected|ae|ci_low|ci_high|person_years|credibility_z")
        for _, row in summary.iterrows():
            lines.append(
                f"LEVEL {row.get('Benefit')}|{_f(row.get('ClaimCount'))}|{_f(row.get('ExpectedClaims'))}"
                f"|{_f(row.get('AERatio'))}|{_f(row.get('LowerCI'))}|{_f(row.get('UpperCI'))}"
                f"|{_f(row.get('PersonYears'))}|{_f(row.get('CredibilityZ'), 3)}"
            )
            counted += 1

    by_year = by_year_for(store, scope)
    if not by_year.empty:
        lines.append("YEAR_PATH measure|year|claims|expected|ae|ci_low|ci_high")
        for measure, block in by_year.groupby("Benefit", sort=False):
            block = block.sort_values("Year")
            for _, row in block.head(MAX_YEARS_LISTED).iterrows():
                lines.append(
                    f"YEAR {measure}|{int(row.get('Year'))}|{_f(row.get('ClaimCount'))}"
                    f"|{_f(row.get('ExpectedClaims'))}|{_f(row.get('AERatio'))}"
                    f"|{_f(row.get('LowerCI'))}|{_f(row.get('UpperCI'))}"
                )
                counted += 1

    if factor != FACTOR_NONE:
        by_factor = by_factor_for(store, scope)
        if not by_factor.empty:
            cut = by_factor[by_factor["Dimension"] == factor]
            if not cut.empty:
                lines.append(f"FACTOR_CUT factor={factor} level|claims|expected|ae|ci_low|ci_high|person_years|z")
                ordered = cut.assign(_dev=(cut["AERatio"] - 1.0).abs()).sort_values("_dev", ascending=False)
                for _, row in ordered.head(TOP_LEVELS_PER_MEASURE * 5).iterrows():
                    lines.append(
                        f"CUT {row.get('Benefit')}|{row.get('Level')}|{_f(row.get('ClaimCount'))}"
                        f"|{_f(row.get('ExpectedClaims'))}|{_f(row.get('AERatio'))}"
                        f"|{_f(row.get('LowerCI'))}|{_f(row.get('UpperCI'))}"
                        f"|{_f(row.get('PersonYears'))}|{_f(row.get('CredibilityZ'), 3)}"
                    )
                    counted += 1

    chi = store.get("chi_squared_test")
    if scope != ALL and isinstance(chi, pd.DataFrame) and not chi.empty:
        # The fact sheet is the model's whole world; a Death test in an IP-only sheet
        # invites an answer about a measure the reader never selected.
        chi = chi[chi["Benefit"] == scope]
    if isinstance(chi, pd.DataFrame) and not chi.empty:
        lines.append("GOODNESS_OF_FIT measure|chi_squared|dof|p_value|cells_used")
        for _, row in chi.iterrows():
            lines.append(
                f"FIT {row.get('Benefit')}|{_f(row.get('ChiSquared'), 1)}|{int(row.get('DegreesOfFreedom') or 0)}"
                f"|{_f(row.get('PValue'), 6)}|{int(row.get('CellsUsed') or 0)}"
            )
            counted += 1

    recovery = store.get("recovery_summary")
    if scope in (ALL, "IP Termination") and isinstance(recovery, pd.DataFrame) and not recovery.empty:
        row = recovery.iloc[0]
        lines.append(
            f"RECOVERY overall|claims={_f(row.get('ClaimCount'))}|expected={_f(row.get('ExpectedClaims'))}"
            f"|ae={_f(row.get('AERatio'))}|ci={_f(row.get('LowerCI'))}-{_f(row.get('UpperCI'))}"
            f"|exposure_disabled_claim_years={_f(row.get('PersonYears'), 2)}"
        )
        counted += 1

    lapse = store.get("lapse_summary")
    if scope != ALL and isinstance(lapse, pd.DataFrame) and not lapse.empty:
        lapse = lapse[lapse["Benefit"] == scope]
    if isinstance(lapse, pd.DataFrame) and not lapse.empty and show_lapse():
        # Only when lapse is in scope: a line about the lapse basis invites the analysts
        # to speculate about a thing the dashboard has decided not to show yet.
        lines.append("LAPSE note=no assumed lapse basis in bundle so no A/E exists for termination")
        for _, row in lapse.iterrows():
            lines.append(
                f"LAPSE {row.get('Benefit')}|attached={_f(row.get('PoliciesAttached'), 0)}"
                f"|lapsed={_f(row.get('PoliciesLapsed'), 0)}|share={_f(row.get('LapseShare'), 4)}"
                f"|mean_rate={_f(row.get('MeanAnnualisedLapseRate'), 4)}"
            )
            counted += 1

    truncated = False
    if counted > max_facts:
        keep = lines[: max_facts + 6]
        keep.append(f"TRUNCATED shown={len(keep) - 6} of data_line_total={counted}")
        lines = keep
        truncated = True

    text = "\n".join(lines)
    if truncated:
        text += "\nNOTE the fact sheet was truncated to the configured budget; do not extrapolate beyond shown rows."
    return Ledger(text=text, facts=counted, fingerprint=fingerprint, scope=scope, factor=factor)


def numbers_in(text: str) -> Set[str]:
    """
    Every numeric literal in a sheet, normalised.

    Used by the parity test and by the recommendation renderer to reject a model that
    invented a figure. Normalising to a plain decimal string is enough: the model is
    asked to quote at the precision given, so a paraphrase like "about 1.15" still
    contains a substring of the real value.
    """
    out: Set[str] = set()
    for match in _NUM_RE.findall(text):
        bare = match.replace(",", "")
        out.add(bare)
        try:
            number = float(bare)
        except ValueError:
            continue
        out.add(f"{number:.4g}")
        out.add(f"{number * 100:.1f}".rstrip("0").rstrip("."))
    return out


def unsourced_numbers(prose: str, ledger: Ledger, extra_text: str = "") -> List[str]:
    """
    Numbers appearing in model prose that do not appear in the evidence it was given.

    ``extra_text`` extends the allowed set with the calculated-findings block, which
    carries figures the fact sheet does not — a changepoint A/E, a Gini, a χ². Without
    it, a model quoting a verified finding would be flagged for inventing it, and a
    check that cries wolf gets ignored, which is worse than no check.

    Percentages are compared against the sheet's ratios times 100, and small integers
    are ignored, since those are count words ("two factor levels") rather than
    measurements.
    """
    allowed = ledger.numbers() | numbers_in(extra_text)
    suspects: List[str] = []
    for match in _NUM_RE.findall(prose):
        # Thousands separators are stripped rather than matched, and the sign is ignored:
        # a model writing "the drop was -0.0238" or "2015-2024" is quoting magnitudes it
        # was given, and flagging the hyphen in a date range as an invented figure trains
        # people to ignore the warning.
        value = match.replace(",", "")
        if value in allowed:
            continue
        try:
            number = float(value)
        except ValueError:
            continue
        if abs(number) < 10 and "." not in value:
            continue
        if f"{number:.4g}" in allowed or f"{number / 100:.4g}" in allowed:
            continue
        suspects.append(value)
    return sorted(set(suspects))


def _f(value: Any, digits: int = 4) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "na"
    if number != number:
        return "na"
    return f"{number:.{digits}f}".rstrip("0").rstrip(".") if digits < 6 else f"{number:.{digits}f}"
