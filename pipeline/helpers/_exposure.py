"""
_exposure.py — Age banding shared by transforms and the exposure grid.

The actuarial exposure arithmetic that used to live here (calculate_actuarial_exposure,
calculate_incidence_rates, calculate_claim_termination_rates) is gone: it assumed a
loaded ``ExposureYears`` column and a policy-level ``TerminationReason``, neither of
which exists in the generator bundle. Exposure is now derived per benefit in
_exposure_basis.py, rates are built in transform_01, and termination in transform_02.

Used by:
- _exposure_basis.py (band labels for the policy-year grid)
- transform_00_data_prep.py (band labels on claims)
"""

import pandas as pd


def create_age_bands(ages: pd.Series, band_width: int = 5, start_age: int = 20) -> pd.Series:
    """
    Create age band labels from a series of ages.

    Ages 65 and above are folded into the "60-64" band. That is a deliberate legacy of
    a TPD-to-age-65 book and it understates the tail for Death and for To-Age-65/70
    benefit periods, so keep it in mind when reading an oldest-band A/E; widening it is
    a one-argument change but shifts every historical comparison.

    Parameters
    ----------
    ages : pandas.Series
        Age values.
    band_width : int
        Width of each band in years.
    start_age : int
        First band's lower age; younger ages fall into "Under <start_age>".

    Returns
    -------
    pandas.Series
        Band labels, for example "20-24" or "Under 20".
    """
    def _band(age):
        if pd.isna(age):
            return "Unknown"
        age = int(age)
        if age >= 65:
            return "60-64"
        if age < start_age:
            return f"Under {start_age}"
        band_start = start_age + ((age - start_age) // band_width) * band_width
        return f"{band_start}-{band_start + band_width - 1}"

    return ages.apply(_band)
