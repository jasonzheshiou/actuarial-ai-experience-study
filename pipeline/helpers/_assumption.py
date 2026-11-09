"""
_assumption.py — The actuarial assumption layer, read straight from the bundle.

The expected side of every A/E in this dashboard comes from the generator's own
Layer-B "actuarial assumptions" block in ``metadata.json`` — an age-rate table, a
gender factor and an occupation multiplier per benefit — rather than from anything this
app estimates. The assumption is therefore an input to the analysis, not an output of
it: the dashboard reports experience measured against the basis that was actually
priced, and never blends an observation back into an assumption.

The written ``benchmarks/<Benefit>.parquet`` files are *not* used for A/E. They are the
same assumption aggregated to Age x Gender x Year over the book's own mix, and scaled
so that total expected equals the simulated claim target. Both of those are lossy for
experience analysis: averaging away the occupation multiplier means Heavy Manual and
Professional are charged the same expected rate, and pinning the total to the target
guarantees an overall A/E near 1.000 whatever the data says. The shipped benchmark is
still loaded so the difference can be shown rather than asserted.

Rule replicated exactly from the generator's IncidenceModel:

* **Death** — linear interpolation over the age table, clamped at both ends, no default;
* **CI / TPD / IP** — linear interpolation inside the table range, and outside it the
  layer's default rate for that benefit;
* **Gender** — the factor applies to Female, Male is 1.0;
* **Occupation** — per-benefit multiplier, an occupation missing from the table is 1.0.

Used by:
- _bundle.py (parsed from metadata into BundleStatus.assumption)
- _exposure_basis / transforms 01, 03, 04 (per-cell expected claims)
- slide_13 (Assumption Used)
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from pipeline.helpers._logging import get_logger

logger = get_logger(__name__)

BENEFITS: Sequence[str] = ("Death", "CI", "TPD", "IP")
FEMALE = "Female"


@dataclass(frozen=True)
class BenefitAssumption:
    """
    One benefit's assumption tables.

    Attributes
    ----------
    benefit : str
        Benefit key.
    ages : numpy.ndarray
        int64 age table keys, ascending.
    rates : numpy.ndarray
        float64 expected claims per 1,000 person-years at each keyed age.
    default_rate : float or None
        Rate used outside the table range. None means the benefit clamps instead,
        which is Death's rule.
    gender_factor : float
        Multiplier for Female; Male is 1.0.
    occupation_multipliers : dict
        Occupation class to multiplier for this benefit.
    """

    benefit: str
    ages: np.ndarray
    rates: np.ndarray
    default_rate: Optional[float] = None
    gender_factor: float = 1.0
    occupation_multipliers: Dict[str, float] = field(default_factory=dict)

    @property
    def clamped(self) -> bool:
        """True when out-of-range ages clamp to the table ends rather than defaulting."""
        return self.default_rate is None

    def age_rates(self, ages: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """
        Base rate per 1,000 for each attained age.

        Parameters
        ----------
        ages : numpy.ndarray
            Attained ages, integral or fractional.

        Returns
        -------
        tuple of (numpy.ndarray, numpy.ndarray)
            Rates, and a boolean flag marking ages outside the table range for
            non-clamping benefits.
        """
        values = np.asarray(ages, dtype=float)
        if self.ages.size == 0:
            fallback = self.default_rate if self.default_rate is not None else 0.0
            return np.full(values.shape, float(fallback)), np.ones(values.shape, dtype=bool)

        interpolated = np.interp(values, self.ages, self.rates)
        if self.clamped:
            # np.interp already clamps outside the ends; flag the span for reporting.
            outside = (values < self.ages[0]) | (values > self.ages[-1])
        else:
            inside = (values >= self.ages[0]) & (values <= self.ages[-1])
            interpolated = np.where(inside, interpolated, float(self.default_rate))
            outside = ~inside
        return interpolated.astype(float), outside

    def multiplier_for(self, genders, occupations) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Gender and occupation multipliers aligned to the supplied arrays.

        Parameters
        ----------
        genders : array-like
            Gender labels per cell.
        occupations : array-like
            Occupation class labels per cell.

        Returns
        -------
        tuple of (numpy.ndarray, numpy.ndarray, numpy.ndarray)
            Gender factors, occupation factors, and a boolean flag marking
            occupations absent from the assumption table.
        """
        gen = np.asarray(genders, dtype=object)
        occ = np.asarray(occupations, dtype=object)
        gender_factor = np.where(gen == FEMALE, float(self.gender_factor), 1.0).astype(float)
        matched = np.array([str(o) in self.occupation_multipliers for o in occ], dtype=bool)
        occ_factor = np.where(
            matched,
            np.array([self.occupation_multipliers.get(str(o), 1.0) for o in occ], dtype=float),
            1.0,
        )
        return gender_factor, occ_factor, ~matched

    def rate_per_1000(self, ages, genders, occupations) -> tuple[np.ndarray, dict]:
        """
        Full expected rate per 1,000 person-years for aligned attribute arrays.

        Parameters
        ----------
        ages, genders, occupations : array-like
            Cell attributes, all the same length.

        Returns
        -------
        tuple of (numpy.ndarray, dict)
            Rates and a diagnostics dict with age_out_of_range and
            occupation_unmatched counts.
        """
        base, outside = self.age_rates(ages)
        gender_factor, occ_factor, occ_unmatched = self.multiplier_for(genders, occupations)
        rate = base * gender_factor * occ_factor
        diagnostics = {
            "age_out_of_range": int(outside.sum()),
            "occupation_unmatched": int(occ_unmatched.sum()),
        }
        return rate, diagnostics

    def to_frame(self) -> pd.DataFrame:
        """
        Expand this benefit's assumption to a tidy Age x Gender x Occupation table.

        Returns
        -------
        pandas.DataFrame
            Benefit, Age, Gender, OccupationClass, RatePer1000. Covers the table's
            own age span; one row per gender and occupation combination.
        """
        if self.ages.size == 0:
            return pd.DataFrame(columns=["Benefit", "Age", "Gender", "OccupationClass", "RatePer1000"])

        occupations = list(self.occupation_multipliers) or ["(all)"]
        rows = []
        for age, rate in zip(self.ages, self.rates):
            for gender in ("Male", "Female"):
                factor = 1.0 if gender == "Male" else float(self.gender_factor)
                for occ in occupations:
                    rows.append({
                        "Benefit": self.benefit,
                        "Age": int(age),
                        "Gender": gender,
                        "OccupationClass": occ,
                        "RatePer1000": round(float(rate) * factor * float(self.occupation_multipliers.get(occ, 1.0)), 4),
                    })
        return pd.DataFrame(rows)


@dataclass(frozen=True)
class AssumptionModel:
    """
    The Layer-B assumption set for every benefit in a bundle.

    Attributes
    ----------
    benefits : dict
        Benefit key to BenefitAssumption.
    calibrate_to_target : bool
        Recorded for provenance. This model deliberately never applies the
        generator's target calibration, so expectations here are the priced basis
        rather than a quantity pinned to the claim count.
    """

    benefits: Dict[str, BenefitAssumption]
    calibrate_to_target: bool = True

    @property
    def available(self) -> tuple:
        """Benefit keys with a non-empty age table."""
        return tuple(b for b in BENEFITS if b in self.benefits and self.benefits[b].ages.size)

    def is_usable(self) -> bool:
        """True when at least one benefit has assumption tables to price from."""
        return bool(self.available)

    @classmethod
    def from_metadata(cls, actuarial: Optional[dict]) -> "AssumptionModel":
        """
        Build the model from a metadata ``actuarial_assumptions`` block.

        Parameters
        ----------
        actuarial : dict, optional
            Parsed JSON. Missing or malformed pieces are logged and skipped rather
            than guessed at, so a benefit without a table stays absent instead of
            silently defaulting to some rate.

        Returns
        -------
        AssumptionModel
        """
        actuarial = actuarial or {}
        tables = actuarial.get("expected_incidence_age_tables") or {}
        defaults = actuarial.get("expected_incidence_default_rates") or {}
        gender = actuarial.get("gender_factors") or {}
        occupation = actuarial.get("occupation_multipliers") or {}

        built: Dict[str, BenefitAssumption] = {}
        for benefit in BENEFITS:
            table = tables.get(benefit) or {}
            try:
                pairs = sorted((int(a), float(r)) for a, r in table.items())
            except (TypeError, ValueError) as exc:
                logger.warning(f"Assumption age table for {benefit} unreadable: {exc}")
                pairs = []
            if not pairs:
                logger.warning(f"No assumption age table for {benefit}; it cannot be priced")
                continue

            default = defaults.get(benefit)
            built[benefit] = BenefitAssumption(
                benefit=benefit,
                ages=np.array([a for a, _ in pairs], dtype=np.int64),
                rates=np.array([r for _, r in pairs], dtype=np.float64),
                default_rate=None if default is None else float(default),
                gender_factor=float(gender.get(benefit, 1.0)),
                occupation_multipliers={
                    str(occ): float((per or {}).get(benefit, 1.0)) for occ, per in occupation.items()
                },
            )

        return cls(benefits=built, calibrate_to_target=bool(actuarial.get("calibrate_to_target", True)))

    def expected_claims(self, cells, benefit: str) -> tuple[np.ndarray, dict]:
        """
        Per-cell expected claim counts for one benefit's exposure grid.

        Each cell is priced at its own attained age, gender and occupation, so no
        attribute is averaged across the book's mix.

        Parameters
        ----------
        cells : PolicyYearCells
            The benefit's grid.
        benefit : str
            Benefit key.

        Returns
        -------
        tuple of (numpy.ndarray, dict)
            float64 expected claims aligned to the cells, and diagnostics. Empty
            array and a note when the benefit has no assumption.
        """
        assumption = self.benefits.get(benefit)
        n = int(getattr(cells, "n_cells", 0))
        if assumption is None or cells is None or n == 0:
            return np.zeros(max(n, 0), dtype=np.float64), {"priced": 0, "note": "no assumption for benefit"}

        ages = np.asarray(cells.age, dtype=float)
        base, age_outside = assumption.age_rates(ages)
        gender_factor, occ_factor, occ_unmatched = assumption.multiplier_for(
            cells.cell_levels("Gender"), cells.cell_levels("OccupationClass")
        )
        expected = base * gender_factor * occ_factor / 1000.0 * cells.person_years

        person_years = np.asarray(cells.person_years, dtype=float)
        diagnostics = {
            "priced": n,
            "total_expected": float(expected.sum()),
            "age_out_of_range": int(age_outside.sum()),
            "age_out_of_range_person_years": float(person_years[age_outside].sum()),
            "occupation_unmatched": int(occ_unmatched.sum()),
            "occupation_unmatched_person_years": float(person_years[occ_unmatched].sum()),
            "clamped_ages": assumption.clamped,
        }
        return expected.astype(np.float64), diagnostics

    def frame(self) -> pd.DataFrame:
        """
        All benefits' assumptions as one tidy table.

        Returns
        -------
        pandas.DataFrame
        """
        parts = [self.benefits[b].to_frame() for b in self.available]
        if not parts:
            return pd.DataFrame(columns=["Benefit", "Age", "Gender", "OccupationClass", "RatePer1000"])
        return pd.concat(parts, ignore_index=True)

    def parameters(self) -> List[dict]:
        """
        Named assumption parameters, for display and for export provenance.

        Returns
        -------
        list of dict
            One row per benefit per parameter kind.
        """
        rows: List[dict] = []
        for benefit in self.available:
            assumption = self.benefits[benefit]
            rows.append({
                "Benefit": benefit,
                "Parameter": "Age table",
                "Detail": f"{assumption.ages.size} points, ages {int(assumption.ages[0])}-{int(assumption.ages[-1])}",
            })
            rows.append({
                "Benefit": benefit,
                "Parameter": "Out-of-range ages",
                "Detail": "clamped to table ends" if assumption.clamped else f"default rate {assumption.default_rate} per 1,000",
            })
            rows.append({
                "Benefit": benefit,
                "Parameter": "Gender factor",
                "Detail": f"Female {assumption.gender_factor:g}, Male 1",
            })
            for occ, mult in assumption.occupation_multipliers.items():
                rows.append({"Benefit": benefit, "Parameter": f"Occupation: {occ}", "Detail": f"{mult:g}"})
        return rows
