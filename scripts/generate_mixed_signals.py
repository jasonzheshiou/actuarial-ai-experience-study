"""Generate the 'mixed_signals' experience scenario using the upstream generator.

The scenario injects, into the simulated ACTUALS only, a distinct A/E signature
per benefit line so that a downstream investigation tool has to detect five
different kinds of deviation from one dataset.

Run from anywhere (the generator repo must be importable):

    uv run --no-project --python 3.12 \
        --with numpy --with pandas --with pydantic --with pyyaml \
        --with matplotlib --with pyarrow \
        python scripts/generate_mixed_signals.py --out data
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

GEN_REPO = Path(
    __import__("os").environ.get(
        "EXPERIENCE_GEN_REPO",
        "/home/jason/Python_Working/Github_Project/Life_insurance_data_generator_new",
    )
)
sys.path.insert(0, str(GEN_REPO / "src"))

import numpy as np  # noqa: E402

from experience.application.naming import make_output_dir  # noqa: E402
from experience.application.orchestrator import run_pipeline  # noqa: E402
from experience.assumptions.controls import (  # noqa: E402
    DriftSegment,
    RecoverySegment,
    ShockSegment,
    VolatilitySegment,
)
from experience.assumptions.io import save_assumptions  # noqa: E402
from experience.assumptions.model import Assumptions  # noqa: E402
from experience.domain.enums import BenefitType, DiagnosisCategory  # noqa: E402
from experience.io.storage import save_store  # noqa: E402
from experience.rates.actuarial import ActuarialAssumptions  # noqa: E402
from experience.simulation.exposure import generate_exposure  # noqa: E402
from experience.simulation.rates import base_cell_expectations  # noqa: E402

PRESET_NAME = "mixed_signals"
STUDY_START = date(2015, 1, 1)
STUDY_END = date(2024, 12, 31)
N_POLICIES = 250_000
SEED = 42

#: Default expected claim targets. The expected basis is anchored on these.
EXPECTED_TARGETS = {
    BenefitType.DEATH: 5_000,
    BenefitType.CI: 12_000,
    BenefitType.TPD: 8_000,
    BenefitType.IP: 15_000,
}
#: IP actual claim count is raised so the 2020-2022 shock does not have to borrow
#: mass from the shoulder years (see the note written alongside the bundle).
IP_ACTUAL_TARGET = 17_250
IP_SHOCK_FACTOR = 1.5
TPD_DRIFT_SLOPE = 0.10
CI_SIGMA = 0.20
MENTAL_HEALTH_RECOVERY = 0.7


def calibration_scalars(assumptions: Assumptions) -> dict[BenefitType, float]:
    """k_b = target_b / sum(raw Layer B cell expectations) for the given exposure.

    Depends on the exposure, so it must be computed at the run's own population
    size and seed, not reused from another configuration.
    """
    rng = np.random.default_rng(assumptions.seed)
    exposure = generate_exposure(assumptions, rng)
    model = assumptions.actuarial_assumptions.incidence_model
    scalars: dict[BenefitType, float] = {}
    for benefit in BenefitType:
        lam, _, _ = base_cell_expectations(benefit, exposure, assumptions, model)
        raw = float(lam.sum())
        if raw <= 0:
            raise SystemExit(f"degenerate raw expectation for {benefit.value}")
        scalars[benefit] = EXPECTED_TARGETS[benefit] / raw
    return scalars


def reparameterised_assumptions(
    base: Assumptions, scalars: dict[BenefitType, float]
) -> Assumptions:
    """Fold the calibration scalar into Layer B and switch calibration off.

    ``expected_counts`` normally returns ``lambda * target/sum(lambda)``. Scaling
    the rate tables by that same factor and setting ``calibrate_to_target`` to
    False yields the identical expected basis while freeing ``targets`` to move
    the actual claim count alone. Both the age tables and the out-of-range
    default rates must be scaled, or the fallback ages break the identity.
    """
    act = base.actuarial_assumptions
    scaled = ActuarialAssumptions(
        expected_incidence_age_tables={
            b: {int(a): r * scalars[b] for a, r in table.items()}
            for b, table in act.expected_incidence_age_tables.items()
        },
        expected_incidence_default_rates={
            b: r * scalars[b] for b, r in act.expected_incidence_default_rates.items()
        },
        gender_factors=act.gender_factors,
        occupation_multipliers=act.occupation_multipliers,
        assumed_recovery_curves=act.assumed_recovery_curves,
        calibrate_to_target=False,
    )
    targets = dict(base.targets)
    targets[BenefitType.IP] = IP_ACTUAL_TARGET

    return base.model_copy(
        update={
            "targets": targets,
            "actuarial_assumptions": scaled,
            "drift": [
                DriftSegment(
                    start_date=STUDY_START,
                    end_date=STUDY_END,
                    benefit=BenefitType.TPD,
                    slope_per_year=TPD_DRIFT_SLOPE,
                )
            ],
            "volatility": [
                VolatilitySegment(
                    start_date=STUDY_START,
                    end_date=STUDY_END,
                    benefit=BenefitType.CI,
                    sigma=CI_SIGMA,
                )
            ],
            "shocks": [
                ShockSegment(
                    name="ip_2020_2022",
                    start_date=date(2020, 1, 1),
                    end_date=date(2022, 12, 31),
                    factors={BenefitType.IP: IP_SHOCK_FACTOR},
                )
            ],
            "ip_recovery": [
                RecoverySegment(
                    start_date=STUDY_START,
                    end_date=STUDY_END,
                    factors={DiagnosisCategory.MENTAL_HEALTH: MENTAL_HEALTH_RECOVERY},
                )
            ],
        }
    )


def verify(result, assumptions: Assumptions) -> dict[str, object]:
    """Measure the realised signatures against the intended design."""
    checks: dict[str, object] = {}
    incidence: dict[str, dict[str, float]] = {}
    for benefit in BenefitType:
        table = result.ae[benefit]
        by_year = table.groupby("Year")[["Actual", "Expected"]].sum()
        by_year["AE"] = by_year["Actual"] / by_year["Expected"]
        incidence[benefit.value] = {
            "overall_ae": round(float(table["Actual"].sum() / table["Expected"].sum()), 4),
            "claims": int(len(result.store.claims(benefit))),
            "expected_total": round(float(table["Expected"].sum()), 1),
        }
        print(f"\n{benefit.value} A/E by year  ({incidence[benefit.value]})")
        print(by_year["AE"].round(3).to_string())

    ip_years = result.ae[BenefitType.IP].groupby("Year")[["Actual", "Expected"]].sum()
    ip_years["AE"] = ip_years["Actual"] / ip_years["Expected"]
    window = ip_years.loc[2020:2022, "AE"]
    shoulder = ip_years.drop(index=range(2020, 2023))["AE"]
    checks["ip_shock_window_mean_ae"] = round(float(window.mean()), 4)
    checks["ip_shoulder_mean_ae"] = round(float(shoulder.mean()), 4)
    checks["ip_shoulder_max_abs_dev"] = round(float((shoulder - 1.0).abs().max()), 4)

    tpd = result.ae[BenefitType.TPD].groupby("Year")[["Actual", "Expected"]].sum()
    tpd["AE"] = tpd["Actual"] / tpd["Expected"]
    checks["tpd_first_year_ae"] = round(float(tpd["AE"].iloc[0]), 4)
    checks["tpd_last_year_ae"] = round(float(tpd["AE"].iloc[-1]), 4)
    checks["tpd_monotonic_increasing"] = bool(tpd["AE"].is_monotonic_increasing)

    ci = result.ae[BenefitType.CI].groupby("Year")[["Actual", "Expected"]].sum()
    ci["AE"] = ci["Actual"] / ci["Expected"]
    checks["ci_year_ae_stdev"] = round(float(ci["AE"].std()), 4)
    checks["ci_overall_ae"] = incidence["CI"]["overall_ae"]

    death = result.ae[BenefitType.DEATH].groupby("Year")[["Actual", "Expected"]].sum()
    death["AE"] = death["Actual"] / death["Expected"]
    checks["death_overall_ae"] = incidence["Death"]["overall_ae"]
    checks["death_year_ae_stdev"] = round(float(death["AE"].std()), 4)

    term = result.termination_ae[BenefitType.IP]
    overall_term = float(term["Recovered"].sum() / (term["Exposed"] * term["AssumedRate"]).sum())
    by_diag = term.groupby("Diagnosis").apply(
        lambda g: g["Recovered"].sum() / (g["Exposed"] * g["AssumedRate"]).sum(),
        include_groups=False,
    )
    checks["termination_overall_ae"] = round(overall_term, 4)
    checks["termination_ae_by_diagnosis"] = {k: round(float(v), 4) for k, v in by_diag.items()}

    print("\n--- realised signature check ---")
    print(json.dumps(checks, indent=2))
    return {"incidence": incidence, "checks": checks}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="data", help="base output directory")
    args = parser.parse_args()

    base = Assumptions(
        seed=SEED,
        study_start=STUDY_START,
        study_end=STUDY_END,
        n_policies=N_POLICIES,
        targets=EXPECTED_TARGETS,
    )
    print("computing Layer B calibration scalars at full population...")
    scalars = calibration_scalars(base)
    print("  k_b:", {b.value: round(k, 4) for b, k in scalars.items()})

    assumptions = reparameterised_assumptions(base, scalars)
    assumptions.check_consistency()

    out_dir = make_output_dir(Path(args.out), assumptions, PRESET_NAME)
    print(f"running pipeline -> {out_dir}")
    result = run_pipeline(assumptions, report_dir=out_dir / "artifacts")
    save_store(result.store, out_dir)
    save_assumptions(assumptions, out_dir / f"{PRESET_NAME}.yaml")

    measured = verify(result, assumptions)
    notes = {
        "scenario": PRESET_NAME,
        "intent": {
            "Death": "no control -> by-year A/E flat around 1.0",
            "CI": "volatility sigma 0.20 across 2015-2024 -> by-year A/E scatters, mean ~1",
            "TPD": "drift +0.10/yr across 2015-2024 -> by-year A/E rises monotonically",
            "IP": "shock x1.5 over 2020-2022; shoulders stay at 1.0 because the actual "
                  "claim count was raised to 17250 rather than redistributing 15000",
            "IP_termination": "Mental Health recovery rate x0.70 of the assumed curve",
        },
        "expected_basis_note": (
            "actuarial_assumptions in the saved YAML are the generator defaults multiplied "
            "by a per-benefit scalar k_b, with calibrate_to_target set to false. That is a "
            "re-parameterisation, not a change of assumption: per-cell Expected reproduces "
            "the default calibrated basis (totals 5000/12000/8000/15000). Turning calibration "
            "off is what lets targets[IP]=17250 lift actuals above that basis without pulling "
            "the expected denominator up with it."
        ),
        "layer_b_scalars": {b.value: round(k, 6) for b, k in scalars.items()},
        "scalars_valid_for": {
            "n_policies": N_POLICIES,
            "seed": SEED,
            "study_start": STUDY_START.isoformat(),
            "study_end": STUDY_END.isoformat(),
        },
        "controls": {
            "tpd_drift_slope_per_year": TPD_DRIFT_SLOPE,
            "ci_volatility_sigma": CI_SIGMA,
            "ip_shock_factor": IP_SHOCK_FACTOR,
            "ip_actual_target": IP_ACTUAL_TARGET,
            "mental_health_recovery_factor": MENTAL_HEALTH_RECOVERY,
        },
        "fingerprint": assumptions.fingerprint(),
        "measured": measured,
    }
    (out_dir / "scenario_notes.json").write_text(json.dumps(notes, indent=2), encoding="utf-8")
    print(f"\nBundle written to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
