"""
_truth.py — what the generator actually planted, read out of the bundle.

A bundle carries ``scenario_notes.json``: the scenario name, a free-text ``intent`` per
line, the numeric ``controls`` that were applied, and a ``measured`` block of what the
generator then observed. This module turns that into ``TruthUnit`` records — line, shape,
window, direction — and nothing else. It deliberately does not look at the claims side,
so the rubric for matching lives in ``_score.py`` where it can be argued about on its own.

Parsing is defensive in a specific way. ``intent`` is prose written by the generator's
author, so shapes are recognised from *both* the prose and the ``controls`` keys: the
prose is the only place windows appear ("shock x1.5 over 2020-2022"), while the controls
dict is the only place that cannot go stale. If they disagree the prose wins for the
window and the controls win for existence, and anything unparseable is reported rather
than guessed — a scorer that silently drops a truth unit invents a perfect recall.

A bundle may also carry ``screen_truth.json``, a structured answer key for scorers. When
present it is used verbatim and the prose parser is not consulted.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

SHAPE_SHOCK = "shock"            # a level move over a window that ends
SHAPE_DRIFT = "drift"            # a sustained movement across the window
SHAPE_VOLATILITY = "volatility"  # extra dispersion at an unchanged level
SHAPE_RECOVERY = "recovery"      # termination/recovery rate, not year-local
SHAPES = (SHAPE_SHOCK, SHAPE_DRIFT, SHAPE_VOLATILITY, SHAPE_RECOVERY)

#: Notes keys and prose spellings that name a benefit line.
_LINE_KEYS = {
    "death": "Death",
    "ci": "CI",
    "tpd": "TPD",
    "ip": "IP",
    "ip_termination": "IP Termination",
    "ip_recovery": "IP Termination",
    "termination": "IP Termination",
}

_YEAR_RANGE = re.compile(r"(20\d{2})\s*[-–]\s*(20\d{4}|\d{4})")
_NO_CONTROL = re.compile(r"no control|clean|flat around", re.I)
_RECOVERY_DIAGNOSIS = re.compile(r"([A-Z][A-Za-z]+(?: [A-Za-z]+)?)\s+recovery")
_NUMBERS = {
    SHAPE_SHOCK: re.compile(r"shock\s*(?:x\s*)?([0-9]*\.?[0-9]+)", re.I),
    SHAPE_DRIFT: re.compile(r"drift\s*([+-]?[0-9]*\.?[0-9]+)\s*/\s*yr", re.I),
    SHAPE_VOLATILITY: re.compile(r"sigma\s*([0-9]*\.?[0-9]+)", re.I),
    SHAPE_RECOVERY: re.compile(r"recovery\s*(?:\w+\s+)?x\s*([0-9]*\.?[0-9]+)", re.I),
}


@dataclass(frozen=True)
class TruthUnit:
    """One planted control, in the vocabulary the screen is being scored on."""

    line: str
    shape: str
    first_year: Optional[int] = None
    last_year: Optional[int] = None
    direction: str = ""          # "up" | "down" | "" for no stated direction
    detail: str = ""             # "sigma=0.20", "Mental Health", "x1.5"
    source: str = ""             # which part of the notes it came from

    @property
    def window(self) -> str:
        if self.first_year is None:
            return "not year-local"
        if self.first_year == self.last_year:
            return str(self.first_year)
        return f"{self.first_year}–{self.last_year}"

    def describe(self) -> str:
        bits = [f"{self.line} · {self.shape} · {self.window}"]
        if self.direction:
            bits.append(self.direction)
        if self.detail:
            bits.append(self.detail)
        return " · ".join(bits)


@dataclass(frozen=True)
class BundleTruth:
    """Every planted control in one bundle, plus the lines that were left alone."""

    bundle: str
    scenario: str = ""
    fingerprint: str = ""
    units: Tuple[TruthUnit, ...] = ()
    clean_lines: Tuple[str, ...] = ()
    source: str = "scenario_notes.json"
    unparsed: Tuple[str, ...] = field(default=(), )

    @property
    def usable(self) -> bool:
        """False when the bundle carried no readable answer key at all."""
        return bool(self.units) or bool(self.clean_lines)

    def lines_with_units(self) -> Tuple[str, ...]:
        seen: List[str] = []
        for unit in self.units:
            if unit.line not in seen:
                seen.append(unit.line)
        return tuple(seen)

    def units_for(self, line: str) -> List[TruthUnit]:
        return [unit for unit in self.units if unit.line == line]


def _line_for(key: str) -> Optional[str]:
    return _LINE_KEYS.get(str(key).strip().lower())


def _years_in(text: str) -> Tuple[Optional[int], Optional[int]]:
    match = _YEAR_RANGE.search(text or "")
    if not match:
        return None, None
    start, end = int(match.group(1)), int(match.group(2))
    if end < 100:  # "2015-24"
        end += 2000
    return start, end


def _shape_in(text: str) -> Optional[str]:
    lowered = (text or "").lower()
    if "no control" in lowered or "flat around" in lowered:
        return None
    # Order matters: "shock ... recovery factor" appears in one sentence in some notes.
    for shape, words in ((SHAPE_VOLATILITY, ("volatility", "sigma")),
                         (SHAPE_DRIFT, ("drift",)),
                         (SHAPE_SHOCK, ("shock",)),
                         (SHAPE_RECOVERY, ("recovery",))):
        if any(word in lowered for word in words):
            return shape
    return None


def _direction_for(shape: str, number: Optional[float]) -> str:
    if number is None:
        return ""
    if shape == SHAPE_SHOCK:
        return "up" if number > 1 else "down"
    if shape == SHAPE_DRIFT:
        return "up" if number > 0 else "down"
    if shape == SHAPE_RECOVERY:
        return "down" if number < 1 else "up"
    return ""


def _detail_for(shape: str, number: Optional[float], text: str) -> str:
    if shape == SHAPE_RECOVERY:
        found = _RECOVERY_DIAGNOSIS.search(text or "")
        label = found.group(1) if found else ""
        return f"{label} x{number:g}" if label and number else (label or f"x{number:g}")
    if number is None:
        return ""
    return {SHAPE_SHOCK: f"x{number:g}", SHAPE_DRIFT: f"{number:+g}/yr",
            SHAPE_VOLATILITY: f"sigma={number:g}"}.get(shape, "")


def _from_intent(intent: Dict[str, str], span: Tuple[int, int]) -> List[TruthUnit]:
    units: List[TruthUnit] = []
    for key, text in (intent or {}).items():
        line = _line_for(key)
        if line is None:
            continue
        text = str(text or "")
        shape = _shape_in(text)
        if shape is None:
            continue
        first, last = _years_in(text)
        if first is None:
            first, last = span
        number = None
        pattern = _NUMBERS.get(shape)
        if pattern:
            found = pattern.search(text)
            if found:
                number = float(found.group(1))
        units.append(TruthUnit(
            line=line,
            shape=shape,
            first_year=first,
            last_year=last,
            direction=_direction_for(shape, number),
            detail=_detail_for(shape, number, text),
            source="intent",
        ))
    return units


def _from_controls(controls: Dict[str, object], span: Tuple[int, int]) -> List[TruthUnit]:
    """
    The numeric controls, as units without windows.

    ``controls`` is keyed like ``tpd_drift_slope_per_year`` or ``ci_volatility_sigma``:
    the benefit is the prefix and the shape is the suffix, so a new control of a known
    kind is picked up without touching this file.
    """
    units: List[TruthUnit] = []
    for key, raw in (controls or {}).items():
        name = str(key).lower()
        try:
            number = float(raw)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        prefix = name.split("_")[0]
        line = _line_for(prefix) or _line_for("ip_termination" if "recovery" in name else "")
        if line is None:
            continue
        if name.endswith("drift_slope_per_year"):
            shape, number_for_direction = SHAPE_DRIFT, number
        elif name.endswith("volatility_sigma"):
            shape, number_for_direction = SHAPE_VOLATILITY, None
        elif name.endswith("shock_factor"):
            shape, number_for_direction = SHAPE_SHOCK, number
        elif name.endswith("recovery_factor"):
            shape, number_for_direction = SHAPE_RECOVERY, number
        else:
            continue
        units.append(TruthUnit(
            line=line,
            shape=shape,
            first_year=span[0],
            last_year=span[1],
            direction=_direction_for(shape, number_for_direction),
            detail=_detail_for(shape, number, str(key)),
            source="controls",
        ))
    return units


def _span_of(notes: dict, bundle: Path) -> Tuple[int, int]:
    valid = notes.get("scalars_valid_for") or {}
    start = str(valid.get("study_start") or "")[:4]
    end = str(valid.get("study_end") or "")[:4]
    if start.isdigit() and end.isdigit():
        return int(start), int(end)
    name = bundle.name
    found = re.findall(r"(20\d{2})", name)
    if len(found) >= 2:
        return int(found[0]), int(found[1])
    return 0, 0


def _clean_lines(intent: Dict[str, str], units: Sequence[TruthUnit]) -> Tuple[str, ...]:
    lines = []
    for key, text in (intent or {}).items():
        line = _line_for(key)
        if line and _NO_CONTROL.search(str(text or "")) and line not in [u.line for u in units]:
            lines.append(line)
    return tuple(lines)


def _unrecognised(intent: Dict[str, str], controls: Dict[str, object],
                  units: Sequence[TruthUnit]) -> Tuple[str, ...]:
    """
    Notes the scorer looked at and could not turn into a control.

    Reported rather than dropped: a scorer that quietly fails to parse a planted control
    reports a perfect screen, which is the one failure mode a scorer is not allowed.
    """
    prose = tuple(
        f"{key}: {text}" for key, text in intent.items()
        if _line_for(key) and _shape_in(str(text)) is None
        and not _NO_CONTROL.search(str(text))
    )
    numeric = tuple(
        f"control '{key}' not recognised" for key in controls
        if not str(key).lower().endswith(("drift_slope_per_year", "volatility_sigma",
                                         "shock_factor", "recovery_factor",
                                         "actual_target"))
    )
    return prose + numeric


def load_bundle(path) -> BundleTruth:
    """
    Read the answer key for one bundle directory.

    Returns a ``BundleTruth`` whose ``usable`` flag is False when nothing could be read,
    rather than raising: a directory of bundles may contain one the scorer cannot read,
    and that must show up as "not scored", never as a perfect score.
    """
    bundle = Path(path)
    structured = bundle / "screen_truth.json"
    if structured.exists():
        payload = json.loads(structured.read_text(encoding="utf-8"))
        units = tuple(TruthUnit(
            line=str(row["line"]),
            shape=str(row["shape"]),
            first_year=row.get("first_year"),
            last_year=row.get("last_year"),
            direction=str(row.get("direction") or ""),
            detail=str(row.get("detail") or ""),
            source="screen_truth.json",
        ) for row in payload.get("units", []))
        return BundleTruth(
            bundle=bundle.name,
            scenario=str(payload.get("scenario") or "screen_truth"),
            fingerprint=str(payload.get("fingerprint") or ""),
            units=units,
            clean_lines=tuple(payload.get("clean_lines") or ()),
            source="screen_truth.json",
        )

    notes_path = bundle / "scenario_notes.json"
    if not notes_path.exists():
        return BundleTruth(bundle=bundle.name, scenario="", fingerprint="",
                           source="no scenario_notes.json")
    notes = json.loads(notes_path.read_text(encoding="utf-8"))
    span = _span_of(notes, bundle)
    intent = notes.get("intent") or {}
    controls = notes.get("controls") or {}

    prose = _from_intent(intent, span)
    numeric = _from_controls(controls, span)
    merged: List[TruthUnit] = []
    for unit in prose:
        # A prose unit already carries a window; keep it and adopt any stated direction.
        twin = next((c for c in numeric if c.line == unit.line and c.shape == unit.shape), None)
        merged.append(unit if unit.direction or twin is None else
                      TruthUnit(**{**unit.__dict__, "direction": twin.direction}))
    for unit in numeric:
        if not any(unit.line == m.line and unit.shape == m.shape for m in merged):
            merged.append(unit)

    unparsed = _unrecognised(intent, controls, merged)
    return BundleTruth(
        bundle=bundle.name,
        scenario=str(notes.get("scenario") or ""),
        fingerprint=str(notes.get("fingerprint") or ""),
        units=tuple(merged),
        clean_lines=_clean_lines(intent, merged),
        unparsed=unparsed,
    )


def discover(root, limit: int = 64) -> List[Path]:
    """
    Bundle directories under ``root`` — one that carries an answer key to be worth scoring.

    A bundle is a directory holding ``scenario_notes.json`` or ``screen_truth.json``, or a
    parent holding one somewhere below it. ``metadata.json`` alone is not enough: a real
    export without a generator's notes cannot be scored, and scoring it would be fiction.
    """
    root = Path(root)
    if not root.exists():
        return []
    found: List[Path] = []
    for candidate in sorted({p.parent for p in root.glob("**/*")
                             if p.name in ("scenario_notes.json", "screen_truth.json")}):
        if candidate not in found:
            found.append(candidate)
    return found[:limit]
