"""Generate a corpus of scenarios for scoring the statistical screen.

One bundle proves the scorer works. A corpus is what makes a *number* meaningful: the
arena's own head-to-head (70.3% against 71.2%, McNemar p = 0.375 on 37 units) is the
warning that at small n the differences worth arguing about are indistinguishable from
noise. This script builds the books the shipped one lacks — different control families,
lines, windows, magnitudes, volumes, and deliberately clean books with nothing planted at
all, which is where false claims show up instead of hiding behind real ones.

Each book writes **two** answer keys:

* ``scenario_notes.json`` — the same shape the shipped generator writes, so the legacy
  prose parser and the oracle tests still work;
* ``screen_truth.json`` — the structured key ``evaluation/`` prefers, so scoring does not
  depend on reading prose about a control this script just placed by number.

Run under uv, the same way ``generate_mixed_signals.py`` is run (the upstream generator
repo must be importable):

    EXPERIENCE_GEN_REPO=/path/to/generator uv run --no-project --python 3.12 \\
        --with numpy --with pandas --with pydantic --with pyyaml --with matplotlib \\
        --with pyarrow python scripts/generate_corpus.py --count 20 --out data

    --plan           print what would be generated and stop
    --count N        number of books (default 20)
    --seed S         base seed for the plan, so a corpus is reproducible
    --clean N        force N books with no controls at all (default 3)
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_mixed_signals as base  # noqa: E402  (sets the generator's sys.path on import)

from experience.application.naming import make_output_dir  # noqa: E402
from experience.application.orchestrator import run_pipeline  # noqa: E402
from experience.assumptions.controls import (  # noqa: E402
    DriftSegment, RecoverySegment, ShockSegment, VolatilitySegment,
)
from experience.assumptions.io import save_assumptions  # noqa: E402
from experience.assumptions.model import Assumptions  # noqa: E402
from experience.domain.enums import BenefitType, DiagnosisCategory  # noqa: E402
from experience.io.storage import save_store  # noqa: E402
from experience.rates.actuarial import ActuarialAssumptions  # noqa: E402

PRESET_NAME = "corpus"
STUDY_START = date(2015, 1, 1)
STUDY_END = date(2024, 12, 31)
YEARS = list(range(2015, 2025))

LINES = ("Death", "CI", "TPD", "IP")
BENEFIT_BY_LINE = {
    "Death": BenefitType.DEATH, "CI": BenefitType.CI,
    "TPD": BenefitType.TPD, "IP": BenefitType.IP,
}
LINE_BY_BENEFIT = {value: name for name, value in BENEFIT_BY_LINE.items()}
DIAGNOSES = tuple(DiagnosisCategory)

#: Magnitudes chosen to be findable but not absurd: below these a control is not
#: something an investigator would act on, above them the test becomes trivial.
SHOCK_FACTORS = (0.62, 0.72, 1.28, 1.45, 1.8)
DRIFT_SLOPES = (-0.14, -0.10, -0.06, 0.06, 0.10, 0.14)
VOLATILITY_SIGMAS = (0.09, 0.14, 0.20, 0.26)
RECOVERY_FACTORS = (0.5, 0.7, 1.5, 2.0)


@dataclass(frozen=True)
class Control:
    """One planted deviation, in the vocabulary the scorer scores."""

    kind: str                      # shock | drift | volatility | recovery
    line: str                      # Death | CI | TPD | IP  (recovery is always IP)
    first_year: int
    last_year: int
    value: float
    diagnosis: str = ""

    @property
    def measured_on(self) -> str:
        return "IP Termination" if self.kind == "recovery" else self.line

    def window(self) -> Tuple[int, int]:
        return self.first_year, self.last_year

    def truth(self) -> dict:
        direction = ""
        if self.kind == "shock":
            direction = "up" if self.value > 1 else "down"
        elif self.kind == "drift":
            direction = "up" if self.value > 0 else "down"
        elif self.kind == "recovery":
            direction = "down" if self.value < 1 else "up"
        detail = (f"{self.diagnosis} x{self.value:g}" if self.kind == "recovery"
                  else {
                      "shock": f"x{self.value:g}",
                      "drift": f"{self.value:+g}/yr",
                      "volatility": f"sigma={self.value:g}",
                  }.get(self.kind, ""))
        return {"line": self.measured_on, "shape": self.kind,
                "first_year": self.first_year, "last_year": self.last_year,
                "direction": direction, "detail": detail}

    def intent(self) -> str:
        span = f"{self.first_year}-{self.last_year}"
        return {
            "shock": f"shock x{self.value:g} over {span}",
            "drift": f"drift {self.value:+.2f}/yr across {span}",
            "volatility": f"volatility sigma {self.value:g} across {span}",
            "recovery": f"{self.diagnosis} recovery rate x{self.value:g} of the assumed curve",
        }[self.kind]


@dataclass
class BookSpec:
    """A whole scenario: which controls, at what size, with which seed."""

    seed: int
    controls: Tuple[Control, ...]
    n_policies: int

    @property
    def clean_lines(self) -> Tuple[str, ...]:
        planted = {control.measured_on for control in self.controls}
        return tuple(line for line in LINES if line not in planted)

    def describe(self) -> str:
        if not self.controls:
            return f"seed {self.seed}: clean book, no controls, {self.n_policies:,} policies"
        parts = ", ".join(f"{c.line if c.kind != 'recovery' else 'IP term'} {c.kind}"
                          for c in self.controls)
        return f"seed {self.seed}: {parts} ({self.n_policies:,} policies)"


def random_controls(rng: random.Random, n_controls: int,
                    allow_stack: bool) -> Tuple[Control, ...]:
    """
    Draw a control set.

    One control per line unless ``allow_stack`` allows exactly one line to carry two,
    because stacked controls on a single line is the case the arena documents as a genuine
    capability gap and it is worth having in the corpus rather than never meeting it.
    """
    kinds = ("shock", "drift", "volatility", "recovery")
    lines = list(LINES)
    rng.shuffle(lines)
    controls: List[Control] = []
    used_lines: List[str] = []
    for index in range(n_controls):
        kind = kinds[index % len(kinds)] if index < len(kinds) else rng.choice(kinds)
        if kind == "recovery":
            line = "IP"
        else:
            free = [line for line in lines if line not in used_lines]
            if not free:
                break
            line = free[0]
        if kind == "shock":
            length = rng.choice((2, 3, 4))
            start = rng.choice(YEARS[:len(YEARS) - length + 1])
            controls.append(Control("shock", line, start, start + length - 1,
                                    rng.choice(SHOCK_FACTORS)))
        elif kind == "drift":
            whole = rng.random() < 0.6
            start = YEARS[0] if whole else rng.choice(YEARS[:6])
            end = YEARS[-1] if whole else min(YEARS[-1], start + rng.choice((4, 6, 8)))
            # Drift is linear in the generator: a −0.14/yr slope over eight years takes the
            # rate multiplier below zero and the run refuses to start. Keep the multiplier
            # comfortably positive, or the plan silently loses the books that need it most.
            ceiling = 0.85 / max(1, end - start)
            choices = [slope for slope in DRIFT_SLOPES if abs(slope) <= ceiling]
            controls.append(Control("drift", line, start, end,
                                    rng.choice(choices) if choices else 0.0))
        elif kind == "volatility":
            whole = rng.random() < 0.7
            start = YEARS[0] if whole else rng.choice(YEARS[:6])
            end = YEARS[-1] if whole else min(YEARS[-1], start + rng.choice((4, 6, 8)))
            controls.append(Control("volatility", line, start, end,
                                    rng.choice(VOLATILITY_SIGMAS)))
        else:
            controls.append(Control("recovery", "IP", YEARS[0], YEARS[-1],
                                    rng.choice(RECOVERY_FACTORS),
                                    str(rng.choice(DIAGNOSES))))
        if line not in used_lines:
            used_lines.append(line)
    if allow_stack and controls:
        line = rng.choice([c.line for c in controls if c.kind != "recovery"] or [None])
        if line:
            start = rng.choice(YEARS[:5])
            controls.append(Control("shock", line, start, start + 2,
                                    rng.choice(SHOCK_FACTORS)))
    return tuple(controls)


def plan(count: int, seed: int, clean: int, policies: Sequence[int]) -> List[BookSpec]:
    """The corpus, as data — printed verbatim by ``--plan`` before anything is generated."""
    rng = random.Random(seed)
    specs: List[BookSpec] = []
    for index in range(clean):
        specs.append(BookSpec(seed=rng.randrange(1000, 999_999), controls=(),
                              n_policies=rng.choice(policies)))
    while len(specs) < count:
        index = len(specs) - clean
        n_controls = rng.choice((1, 1, 2, 2, 3, 3, 4))
        controls = random_controls(rng, n_controls, allow_stack=(index % 6 == 5))
        specs.append(BookSpec(seed=rng.randrange(1000, 999_999), controls=controls,
                              n_policies=rng.choice(policies)))
    return specs


def target_lift(controls: Sequence[Control]) -> Dict[BenefitType, float]:
    """
    Lift each shocked line's claim target by its window-average factor.

    The shipped book raised IP's target to 17,250 = 15,000 × (1 + 0.5 × 3/10), which is
    what keeps a bounded shock's shoulders at 1.0 instead of having the book's rebalancing
    pull them below. Same rule here, per shock: a control that borrows mass from its own
    line is a different problem than the one being scored.
    """
    lift: Dict[BenefitType, float] = {}
    span = len(YEARS)
    for control in controls:
        if control.kind != "shock":
            continue
        benefit = BENEFIT_BY_LINE[control.line]
        width = control.last_year - control.first_year + 1
        factor = 1.0 + (control.value - 1.0) * width / span
        lift[benefit] = lift.get(benefit, 1.0) * factor
    return lift


def build_assumptions(spec: BookSpec, scalars: Dict[BenefitType, float]) -> Assumptions:
    """Assumptions with the corpus controls installed and Layer B re-parameterised."""
    base_assumptions = Assumptions(
        seed=spec.seed, study_start=STUDY_START, study_end=STUDY_END,
        n_policies=spec.n_policies, targets=dict(base.EXPECTED_TARGETS),
    )
    act = base_assumptions.actuarial_assumptions
    scaled = ActuarialAssumptions(
        expected_incidence_age_tables={
            benefit: {age: rate * scalars[benefit] for age, rate in table.items()}
            for benefit, table in act.expected_incidence_age_tables.items()
        },
        expected_incidence_default_rates={
            benefit: rate * scalars[benefit] for benefit, rate in
            act.expected_incidence_default_rates.items()
        },
        gender_factors=act.gender_factors,
        occupation_multipliers=act.occupation_multipliers,
        assumed_recovery_curves=act.assumed_recovery_curves,
        calibrate_to_target=False,
    )
    targets = dict(base_assumptions.targets)
    for benefit, factor in target_lift(spec.controls).items():
        targets[benefit] = int(round(base.EXPECTED_TARGETS[benefit] * factor))

    drift, volatility, shocks, recovery = [], [], [], []
    for control in spec.controls:
        start = date(control.first_year, 1, 1)
        end = date(control.last_year, 12, 31)
        if control.kind == "shock":
            shocks.append(ShockSegment(name=f"{control.line.lower()}_{control.first_year}",
                                       start_date=start, end_date=end,
                                       factors={BENEFIT_BY_LINE[control.line]: control.value}))
        elif control.kind == "drift":
            drift.append(DriftSegment(start_date=start, end_date=end,
                                      benefit=BENEFIT_BY_LINE[control.line],
                                      slope_per_year=control.value))
        elif control.kind == "volatility":
            volatility.append(VolatilitySegment(start_date=start, end_date=end,
                                                benefit=BENEFIT_BY_LINE[control.line],
                                                sigma=control.value))
        else:
            recovery.append(RecoverySegment(start_date=start, end_date=end,
                                            factors={DiagnosisCategory(control.diagnosis):
                                                     control.value}))
    return base_assumptions.model_copy(update={
        "targets": targets, "actuarial_assumptions": scaled,
        "drift": drift, "volatility": volatility, "shocks": shocks, "ip_recovery": recovery,
    })


def measure(result) -> dict:
    """What actually came out, per line — the scorer never reads this, the generator does."""
    incidence: Dict[str, dict] = {}
    for benefit in BenefitType:
        table = result.ae[benefit].groupby("Year")[["Actual", "Expected"]].sum()
        ratio = table["Actual"] / table["Expected"]
        incidence[LINE_BY_BENEFIT.get(benefit, benefit.value)] = {
            "claims": int(table["Actual"].sum()),
            "expected_total": round(float(table["Expected"].sum()), 1),
            "overall_ae": round(float(table["Actual"].sum() / table["Expected"].sum()), 4),
            "year_ae": {int(year): round(float(value), 4) for year, value in ratio.items()},
            "year_ae_stdev": round(float(ratio.std()), 4),
        }
    termination: Dict[str, object] = {}
    for benefit, table in result.termination_ae.items():
        expected = (table["Exposed"] * table["AssumedRate"]).sum()
        if expected <= 0:
            continue
        line = LINE_BY_BENEFIT.get(benefit, benefit.value)
        overall = float(table["Recovered"].sum() / expected)
        by_diagnosis = table.groupby("Diagnosis").apply(
            lambda group: group["Recovered"].sum()
            / (group["Exposed"] * group["AssumedRate"]).sum(), include_groups=False)
        termination[f"{line} Recovery" if not line.endswith("Recovery") else line] = {
            "overall_ae": round(overall, 4),
            "ae_by_diagnosis": {str(k): round(float(v), 4) for k, v in by_diagnosis.items()},
        }
    return {"incidence": incidence, "termination": termination}


def write_keys(out_dir: Path, spec: BookSpec, assumptions: Assumptions,
               scalars: Dict[BenefitType, float], measured: dict) -> None:
    planted = [control.truth() for control in spec.controls]
    (out_dir / "screen_truth.json").write_text(json.dumps({
        "scenario": PRESET_NAME,
        "fingerprint": str(assumptions.fingerprint()),
        "seed": spec.seed,
        "n_policies": spec.n_policies,
        "study_start": STUDY_START.isoformat(),
        "study_end": STUDY_END.isoformat(),
        "units": planted,
        "clean_lines": list(spec.clean_lines),
    }, indent=2), encoding="utf-8")

    intent: Dict[str, str] = {}
    for line in LINES:
        on_line = [c for c in spec.controls if c.line == line]
        intent[line] = (" ; ".join(c.intent() for c in on_line) if on_line
                        else "no control -> by-year A/E flat around 1.0")
    intent["IP_termination"] = next(
        (c.intent() for c in spec.controls if c.kind == "recovery"),
        "no recovery control -> pooled recovery A/E around 1.0")
    controls: Dict[str, float] = {}
    for control in spec.controls:
        prefix = "ip" if control.kind == "recovery" else control.line.lower()
        controls[f"{prefix}_{control.kind}_" + (
            "diagnosis" if control.kind == "recovery" else
            {"shock": "factor", "drift": "slope_per_year",
             "volatility": "sigma"}[control.kind])] = (
            control.value if control.kind != "recovery" else control.value)
    (out_dir / "scenario_notes.json").write_text(json.dumps({
        "scenario": PRESET_NAME,
        "intent": intent,
        "expected_basis_note": (
            "Layer B scaled by the per-benefit calibration scalar with calibration off, so "
            "Expected reproduces the default basis while targets move actuals alone."),
        "layer_b_scalars": {b.value: round(k, 6) for b, k in scalars.items()},
        "scalars_valid_for": {"n_policies": spec.n_policies, "seed": spec.seed,
                              "study_start": STUDY_START.isoformat(),
                              "study_end": STUDY_END.isoformat()},
        "controls": controls,
        "planted": planted,
        "clean_lines": list(spec.clean_lines),
        "fingerprint": str(assumptions.fingerprint()),
        "measured": measured,
    }, indent=2), encoding="utf-8")


def generate(spec: BookSpec, out_root: Path, scalars_cache: Dict[int, dict]) -> Path:
    """One book end to end: pipeline, store, artifacts and both answer keys."""
    key = (spec.seed, spec.n_policies)
    if key not in scalars_cache:
        probe = Assumptions(seed=spec.seed, study_start=STUDY_START, study_end=STUDY_END,
                            n_policies=spec.n_policies, targets=dict(base.EXPECTED_TARGETS))
        scalars_cache[key] = base.calibration_scalars(probe)
    scalars = scalars_cache[key]

    assumptions = build_assumptions(spec, scalars)
    assumptions.check_consistency()
    out_dir = make_output_dir(out_root, assumptions, PRESET_NAME)
    result = run_pipeline(assumptions, report_dir=out_dir / "artifacts")
    save_store(result.store, out_dir)
    save_assumptions(assumptions, out_dir / f"{PRESET_NAME}_{spec.seed}.yaml")
    write_keys(out_dir, spec, assumptions, scalars, measure(result))
    return out_dir


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="data")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=20261015)
    parser.add_argument("--clean", type=int, default=3, help="books with no controls")
    parser.add_argument("--n-policies", default="150000,250000",
                        help="comma list drawn from per book")
    parser.add_argument("--plan", action="store_true", help="print the plan and stop")
    parser.add_argument("--start-at", type=int, default=0,
                        help="begin at this index of the plan; --count counts from here")
    args = parser.parse_args()

    policies = tuple(int(v) for v in args.n_policies.split(","))
    specs = plan(args.count, args.seed, args.clean, policies)
    print(f"corpus of {len(specs)} books (seed {args.seed}, {args.clean} clean):")
    for index, spec in enumerate(specs):
        print(f"  [{index:>2}] {spec.describe()}")
    if args.plan:
        return 0

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    cache: Dict[Tuple[int, int], dict] = {}
    # ``--count`` is how many to build, starting where ``--start-at`` says: an index that
    # silently also meant "stop here" has regenerated eight books somebody already had.
    window = list(enumerate(specs))[args.start_at:args.start_at + args.count]
    for index, spec in window:
        try:
            written = generate(spec, out_root, cache)
        except Exception as exc:  # noqa: BLE001 - one bad draw must not lose the corpus
            import traceback
            traceback.print_exc()
            print(f"  [{index:>2}] FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        print(f"  [{index:>2}] -> {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
