"""
_render_tables.py — detector status, timings and the raw export.

The second tab exists for two reasons. A reviewer needs to see which detectors ran and
how long each took before trusting a null result — "no finding" from a detector that
threw an exception is not the same statement as "no finding". And the JSON export is the
artefact an investigation file would keep: it is the calculated evidence, with its view
key and bundle fingerprint attached, independent of any model.

The header used to claim the cache key "covers bundle, analysis config and view". It did
not — it covered the bundle, the study window and the view, so moving the significance
slider left a stale report presented as current. Now that the key genuinely covers every
setting, the caption says which ones, and the timings are shown per detector, because a
detector that returned nothing in 0.2 ms and one that returned nothing in 40 ms did very
different things.
"""

from __future__ import annotations

import math

import pandas as pd
import streamlit as st

from pipeline.insights.stats._schema import KIND_LABEL, StatReport


def render_tables(report: StatReport) -> None:
    """Detector health, per-detector counts, raw statistics and download."""
    st.subheader("Detectors run")

    per_detector: dict = {}
    for finding in report.findings:
        bucket = per_detector.setdefault(
            finding.detector,
            {"total": 0, "material": 0, "watch": 0, "kinds": set(), "tests": 0, "topics": set()},
        )
        bucket["total"] += 1
        bucket["tests"] += max(1, int(finding.tests_run or 1))
        bucket["kinds"].add(KIND_LABEL.get(finding.kind, finding.kind))
        if finding.severity == "material":
            bucket["material"] += 1
        elif finding.severity == "watch":
            bucket["watch"] += 1

    rows = []
    ids = sorted(set(list(per_detector) + list(report.detector_run) + list(report.detector_errors)))
    for detector_id in ids:
        counts = per_detector.get(detector_id, {"total": 0, "material": 0, "watch": 0,
                                                "kinds": set(), "tests": 0})
        rows.append({
            "Detector": detector_id,
            "Status": "failed" if detector_id in report.detector_errors else "ok",
            "Time (ms)": report.detector_ms.get(detector_id, 0.0),
            "Findings": counts["total"],
            "Tests run": counts["tests"],
            "Material": counts["material"],
            "Watch": counts["watch"],
            "Kind of claim": ", ".join(sorted(counts["kinds"])) or "—",
            "Error": report.detector_errors.get(detector_id, ""),
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    meta = st.columns(5)
    meta[0].metric("Total time (ms)", f"{report.duration_ms:.0f}")
    meta[1].metric("Detectors ok", len(report.detector_run))
    meta[2].metric("Detectors failed", len(report.detector_errors))
    meta[3].metric("Findings", len(report.findings))
    meta[4].metric("Tests run", f"{report.tests_run:,}")

    st.caption(
        f"Calculated at {report.created} for measure `{report.scope}` / factor "
        f"`{report.factor}`, bundle `{report.fingerprint}`, at α = {report.alpha:g} "
        f"({report.confidence_level:.0%} confidence). Cache key `{report.key}`."
    )
    st.caption(
        "A book that matched its assumption exactly would still produce roughly "
        f"{report.expected_by_chance:g} findings at this α, because {report.tests_run:,} "
        "tests were run. Compare a count of findings with that number before calling it "
        "a signal."
    )

    _dispersion_section(report)
    _null_section(report)
    _materiality_section(report)
    _ownership_section(report)

    st.divider()
    st.subheader("Raw statistics as calculated")
    if report.findings:
        flat = []
        for finding in report.sorted():
            row = {
                "detector": finding.detector,
                "kind": finding.kind,
                "severity": finding.severity,
                "subject": finding.subject,
                "size": finding.size.one_line() if finding.size else "",
                "headline": finding.headline,
            }
            row.update({f"stat_{k}": v for k, v in finding.statistics.items()})
            flat.append(row)
        frame = pd.DataFrame(flat)
        st.dataframe(frame, width="stretch", hide_index=True, height=420)
        st.caption(
            "`stat_p_value` mixes different tests — a Poisson deviance p, a Mann–Kendall p "
            "and a half-window p are not the same quantity even when they share a column "
            "name. Read it with the `detector` column, or open the finding on the first tab "
            "for the named version."
        )

        st.download_button(
            "Download findings as JSON",
            data=report.to_json(),
            file_name=f"statistical_screen_{report.fingerprint or 'bundle'}_{report.key[:10]}.json",
            mime="application/json",
        )
        st.caption(
            "The export carries each finding's own evidence rows, so the file is "
            "reviewable without the dashboard. The figures a model is allowed to quote are "
            "the headline and the named statistics only — evidence rows are shown to people, "
            "not quoted by models, which is what keeps the invention check strict."
        )
    else:
        st.info("Nothing calculated yet.")


def _dispersion_section(report: StatReport) -> None:
    """
    What the screen measured about each line's own noise, and so what it divided by.

    Every p-value on the first tab has been divided by a figure that does not appear in the
    finding it produced, so the whole table of them is shown here: the shape each line was
    allowed to explain itself with, the scatter left after it, and how far that exceeds what
    counting error can account for. Without this, a dispersion-corrected p-value is an
    unfalsifiable assertion — the verdict is on the page and the standard it was held to is
    not.
    """
    dispersion = report.dispersion or {}
    if not dispersion:
        return

    st.divider()
    st.subheader("How noisy each line actually is")

    rows = []
    for name in sorted(dispersion, key=lambda line: -float(dispersion[line].get("phi") or 1.0)):
        measure = dispersion[name]
        phi = float(measure.get("phi") or 1.0)
        low, high = (measure.get("phi_interval") or [1.0, 1.0])[:2]
        credible = bool(measure.get("credible"))
        rows.append({
            "Line": name,
            "Shape allowed for": measure.get("shape_model") or "—",
            "Years": int(measure.get("years") or 0),
            "Claims": f"{float(measure.get('claims') or 0.0):,.0f}",
            "φ (dispersion)": f"{phi:.2f}",
            "90% interval": f"{float(low):.1f}–{float(high):.1f}" if credible else "—",
            "Intervals widened ×": f"{math.sqrt(max(1.0, phi)):.2f}",
            "What the screen did": ("deviances divided by φ" if phi > 1.0 + 1e-12
                                    else "plain Poisson test")
                                   + ("" if credible else f" ({measure.get('note')})"),
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.caption(report.dispersion_note or "")
    st.caption(
        "φ is the scatter a line's own A/E path carries beyond counting error, measured from "
        "the line itself: the residuals left after the best of a constant, a trend, a step or "
        "two steps has been taken out of log A/E, with steps required to earn their deviance "
        "so that ordinary volatility is not fitted as structure. Every deviance test on a line "
        "is divided by its φ before becoming a p-value, and its intervals widened by √φ, so a "
        "year of bad luck on a volatile line is not read as a discovery. φ is floored at 1: "
        "this can silence a finding, never create one. Where a line has too few priced years "
        "to measure, it is said so rather than guessed."
    )


def _null_section(report: StatReport) -> None:
    """
    The thresholds, shown as measurements instead of as assumptions.

    Every verdict on the first tab came from comparing a statistic with a floor, and until
    this table existed the floor was a χ² quantile nobody could inspect: correct only if the
    line were Poisson, the break nominated in advance, the years thick. Each row below is a
    thousand-and-more shapeless decades of that exact line — its expectation, its level where
    the level is not the thing under test, its measured scatter — put through the same
    statistic, so the number a verdict was held to is on the page with it.
    """
    calibration = report.calibration or {}
    if not calibration:
        return

    st.divider()
    st.subheader("What nothing reaches, line by line")

    rows = []
    for key in sorted(calibration):
        entry = calibration[key]
        observed = float(entry.get("observed") or 0.0)
        watch = float(entry.get("watch_floor") or 0.0)
        material = float(entry.get("material_floor") or 0.0)
        if not entry.get("calibrated"):
            rows.append({
                "Line": entry.get("line"), "Test": entry.get("test"),
                "Statistic": entry.get("statistic"), "On this line": "—",
                "Null 5%": "—", "Null 0.5%": "—", "Verdict earned": "not calibrated",
            })
            continue
        earned = ("material" if observed > material
                  else "watch" if observed > watch else "nothing")
        rows.append({
            "Line": entry.get("line"),
            "Test": entry.get("test"),
            "Statistic": entry.get("statistic"),
            "On this line": f"{observed:.2f}",
            f"Reached by {int(entry.get('draws') or 0):,} nulls — 5%": f"{watch:.2f}",
            "— 0.5%": f"{material:.2f}",
            "Verdict earned": earned,
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.caption(report.calibration_note or "")
    st.caption(
        "Read a row as: draw that column's statistic on a thousand versions of this line with "
        "nothing happening in them, and the 5% column is the largest one turn in twenty "
        "produced. A statistic must clear those numbers to be called a finding, which is why a "
        "break found by searching — the largest of many candidates — has a higher bar than a "
        "split fixed in advance, and a thin line has a higher bar than a thick one. Where the "
        "line has too few years to describe its own noise the floor is refused and the "
        "detector falls back to the analytic test, saying so on the card."
    )


def _materiality_section(report: StatReport) -> None:
    """
    What was detected and then not claimed, with the bar it failed.

    A significance verdict answers "could this be nothing?". This table answers the other
    question — "granted it is something, is it worth saying?" — and the corpus measured how
    far apart those two questions are: 107 "watch" claims across nineteen books, 1.9% of
    them pointing at anything. So the screen now says out loud which departures it found and
    declined to claim, and on what grounds, in the same units as the finding itself.
    """
    materiality = report.materiality or {}
    if not materiality.get("weighed"):
        return

    st.divider()
    st.subheader("Detected, not claimed")

    withheld = materiality.get("withheld") or []
    if withheld:
        rows = []
        for entry in withheld:
            failed = [gate for gate in entry.get("gates", []) if not gate.get("passes")]
            rows.append({
                "Line": entry.get("line"),
                "Detector": entry.get("detector"),
                "Size": f"{float(entry.get('effect') or 0.0):.3f}",
                "In claims": ("—" if entry.get("excess_claims") is None
                              else f"{float(entry['excess_claims']):,.0f}"),
                "Of its line": ("—" if entry.get("coverage") is None
                                else f"{float(entry['coverage']):.1%}"),
                "Bar it missed": "; ".join(
                    f"{gate['bar']} — this is {gate['observed']}" for gate in failed),
            })
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.caption("Nothing was withheld: every claim cleared the size and pocket bars.")
    st.caption(report.materiality_note or "")
    tolerances = materiality.get("tolerances") or {}
    if tolerances:
        st.caption(
            "The bars, stated in each claim's own units: a movement must be at least "
            + ", ".join(f"{name} {value:g}" for name, value in sorted(tolerances.items()))
            + f", and worth at least {materiality.get('min_movement_claims', 0):g} claims. "
            "A cell-level claim must be a pocket someone could re-rate: "
            f"at least {materiality.get('min_pocket_claims', 0):g} claims and "
            f"{float(materiality.get('min_pocket_share', 0)):.0%} of its line. A 'watch' must "
            "beat what its own line's tests reach by chance. Volatility is exempt from all "
            "three: it describes how a line moves rather than that it moved, and is held to "
            "its dispersion interval instead."
        )


def _ownership_section(report: StatReport) -> None:
    """
    Which probes were folded into one claim, and where the screen still contradicts itself.

    Four detectors can light up on one event and a reader does not want four claims; they want
    one claim and the measurements behind it. The folded rows are the measurements, and the
    disagreement rows are the lines where two probes read different shapes and the screen
    refused to pick one — the honest version of a tie.
    """
    ownership = report.ownership or {}
    folded = ownership.get("folded") or []
    disagreements = ownership.get("disagreements") or []
    if not folded and not disagreements:
        return

    st.divider()
    st.subheader("One claim per line")
    st.caption(report.ownership_note or "")
    if folded:
        st.dataframe(pd.DataFrame([{
            "Line": entry.get("line"),
            "Probe": entry.get("detector"),
            "Shape": entry.get("shape"),
            "Became evidence for": entry.get("into"),
            "Why": entry.get("reason"),
        } for entry in folded]), width="stretch", hide_index=True)
        st.caption(
            "Folded means demoted, not deleted: each of these keeps its statistics and its "
            "evidence card, and the claim that absorbed them lists them. The shape contest owns "
            "a line's shape because it is the only probe that fits shapes against each other; "
            "a searched break owns a step over a split fixed at the midpoint."
        )
    if disagreements:
        st.warning("Two readings, neither dropped:")
        for line in disagreements:
            st.caption(f"• {line}")
        st.caption(
            "Where a probe reads a different shape family from the card, both stay claimed: the "
            "contest is wrong sometimes, and the contradicting probe is then the only claim that "
            "matches what was planted. A contradiction the reader can see beats a tidy screen."
        )
