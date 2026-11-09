"""
test_oracle_parity.py — the dashboard must reproduce the generator's own A/E.

``artifacts/ae_<benefit>_by_year.csv`` and ``artifacts/ae_ip_termination_by_month.csv``
inside a generated bundle are computed independently of this dashboard, from the
generator's own policy-year grid. They are therefore an oracle: if this dashboard's
Expected side drifts from them, the drift is a bug in the dashboard's pricing path, not
a definitional difference.

The bundle is read in place from the path in config.toml. Nothing is copied into the
repo, so these tests skip when no bundle is present.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from pipeline.helpers._bundle import current_bundle
from pipeline.transforms import transform_00_ae, transform_01_termination

pytestmark = pytest.mark.skipif(
    not current_bundle().ready, reason="no generated bundle configured"
)

AE_TOL = 1e-3
EXPECTED_TOL = 1e-6


@pytest.fixture(scope="module")
def status():
    """The resolved bundle, or a skip if it is not usable."""
    return current_bundle()


@pytest.fixture(scope="module")
def store(status) -> dict:
    """A store shaped like the one ``app.py`` builds, for the transforms to read."""
    return {
        "bundle_meta": {
            "ready": True,
            "fingerprint": str(status.fingerprint),
            "study_start": str(status.study_start),
            "study_end": str(status.study_end),
        },
        "bundle_dir": status.bundle_dir,
        "benefits_available": tuple(status.benefits),
    }


@pytest.fixture(scope="module")
def ae(store) -> dict:
    return transform_00_ae.compute(store)


@pytest.fixture(scope="module")
def lapse(store) -> dict:
    return transform_01_termination.compute(store)


def _oracle(status, benefit: str) -> pd.DataFrame:
    path = Path(status.bundle_dir) / "artifacts" / f"ae_{benefit.lower()}_by_year.csv"
    assert path.exists(), f"missing generator oracle {path}"
    return pd.read_csv(path).set_index("Year")


def test_no_claims_fall_outside_a_priced_cell(status, ae):
    summary = ae["ae_summary"].set_index("Benefit")
    for benefit in status.benefits:
        assert int(summary.loc[benefit, "UnmatchedClaims"]) == 0, (
            f"{benefit}: claims did not map onto an in-force cell, so A/E is understated"
        )


@pytest.mark.parametrize("benefit", ["Death", "CI", "TPD", "IP"])
def test_expected_and_actual_match_the_generator_oracle(status, ae, benefit):
    if benefit not in status.benefits:
        pytest.skip(f"{benefit} not in bundle")
    oracle = _oracle(status, benefit)
    mine = ae["ae_by_year"][ae["ae_by_year"].Benefit == benefit].set_index("Year")

    assert float(mine.ExpectedClaims.sum()) == pytest.approx(
        float(oracle.Expected.sum()), rel=EXPECTED_TOL
    ), f"{benefit}: total expected diverged from the generator"
    assert int(mine.ClaimCount.sum()) == int(oracle.Actual.sum()), f"{benefit}: claim counts differ"

    merged = mine.join(oracle, rsuffix="_oracle")
    delta = (merged.ExpectedClaims - merged.Expected).abs().max()
    assert delta < 1e-8, f"{benefit}: per-year expected diverged by {delta}"
    ratio_delta = (merged.AERatio - merged.Actual / merged.Expected).abs().max()
    assert ratio_delta < AE_TOL, f"{benefit}: per-year A/E diverged by {ratio_delta}"


@pytest.mark.parametrize("benefit", ["Death", "CI", "TPD", "IP"])
def test_factor_cuts_are_additive_in_exposure_and_expected(status, ae, benefit):
    if benefit not in status.benefits:
        pytest.skip(f"{benefit} not in bundle")
    overall = ae["ae_by_year"][ae["ae_by_year"].Benefit == benefit]
    for dimension in ae["ae_by_factor"].Dimension.unique():
        part = ae["ae_by_factor"][
            (ae["ae_by_factor"].Benefit == benefit) & (ae["ae_by_factor"].Dimension == dimension)
        ]
        if part.empty:
            continue
        assert float(part.ExpectedClaims.sum()) == pytest.approx(
            float(overall.ExpectedClaims.sum()), rel=1e-9
        ), f"{benefit}/{dimension}: factor levels do not sum to the total"
        assert int(part.ClaimCount.sum()) == int(overall.ClaimCount.sum()), (
            f"{benefit}/{dimension}: factor levels lose or invent claims"
        )


def test_factor_year_view_shares_the_factor_label(ae):
    """Guards the label contract the factor picker filters on.

    ``ae_by_factor_year`` is grouped by (factor, Year); its ``Dimension`` must name the
    factor alone, so a slide selecting that factor finds its trend rows.
    """
    single = set(ae["ae_by_factor"].Dimension.unique())
    trend = set(ae["ae_by_factor_year"].Dimension.unique())
    assert trend == single, f"trend dimensions {trend ^ single} do not match factor dimensions"


def test_only_supported_factors_are_offered(ae):
    """Claims-only attributes must never carry an incidence A/E.

    Diagnosis is the single exception, and only on the recovery line: Layer B keys its
    assumed recovery curves on diagnosis, so that one has a real denominator. Its
    absence from the incidence frames is the point — splitting expected incidence by
    diagnosis would mean importing generated actuals into the denominator.
    """
    forbidden = {
        "Primary Diagnosis Category", "Specific Diagnosis", "Waiting Period",
        "Benefit Period", "TPD Definition", "Claim Outcome", "Termination Reason",
    }
    offered = set(ae["ae_by_factor"].Dimension.unique())
    assert not (offered & forbidden), f"claims-only dimensions leaked in: {offered & forbidden}"
    assert "Diagnosis" not in offered, "incidence A/E must not be cut by diagnosis"


def test_recovery_matches_the_generated_termination_basis(status):
    """The recovery line must reproduce the generator's own termination A/E.

    ``scenario_notes.json`` records what the generator measured, and
    ``artifacts/ae_ip_termination_by_month.csv`` is the same figure per duration month.
    """
    import json

    from pipeline.transforms import transform_02_recovery

    notes_path = Path(status.bundle_dir) / "scenario_notes.json"
    if not notes_path.exists():
        pytest.skip("bundle carries no scenario_notes.json")
    checks = json.loads(notes_path.read_text())["measured"]["checks"]

    store = {
        "bundle_meta": {
            "ready": True,
            "fingerprint": str(status.fingerprint),
            "study_start": str(status.study_start),
            "study_end": str(status.study_end),
        },
        "benefits_available": tuple(status.benefits),
    }
    out = transform_02_recovery.compute(store)
    assert out["recovery_available"], "IP termination should be available for this bundle"

    summary = out["recovery_summary"]
    assert float(summary["AERatio"].iloc[0]) == pytest.approx(
        checks["termination_overall_ae"], abs=1e-3
    )

    by_month = pd.read_csv(Path(status.bundle_dir) / "artifacts" / "ae_ip_termination_by_month.csv")
    assert float(summary["ExpectedClaims"].iloc[0]) == pytest.approx(
        float(by_month["ExpectedRecoveries"].sum()), rel=1e-6
    ), "expected recoveries diverge from the generator's by-month basis"
    assert int(summary["ClaimCount"].iloc[0]) == int(by_month["Recovered"].sum())

    diagnosis = out["recovery_by_factor"]
    diagnosis = diagnosis[diagnosis.Dimension == "Diagnosis"].set_index("Level")
    for name, recorded in checks["termination_ae_by_diagnosis"].items():
        assert float(diagnosis.loc[name, "AERatio"]) == pytest.approx(recorded, abs=1e-3), name


def test_recovery_factors_are_additive(status):
    """Every recovery factor cut must sum back to the whole line."""
    from pipeline.helpers import _measure as M
    from pipeline.transforms import transform_02_recovery

    store = {
        "bundle_meta": {
            "ready": True,
            "fingerprint": str(status.fingerprint),
            "study_start": str(status.study_start),
            "study_end": str(status.study_end),
        },
        "benefits_available": tuple(status.benefits),
    }
    store.update(transform_02_recovery.compute(store))
    if not store.get("recovery_available"):
        pytest.skip("no recovery basis in bundle")

    total = float(store["recovery_summary"]["ExpectedClaims"].iloc[0])
    claims = int(store["recovery_summary"]["ClaimCount"].iloc[0])
    cut = M.by_factor_for(store, M.RECOVERY)
    for dim, group in cut.groupby("Dimension", observed=True):
        assert float(group["ExpectedClaims"].sum()) == pytest.approx(total, rel=1e-9), dim
        assert int(group["ClaimCount"].sum()) == claims, dim
        # Every incidence line offers seven policy-level factors; recovery must too.
        assert dim in {
            "Gender", "Occupation Class", "Smoker Status", "State",
            "Distribution Channel", "Premium Type", "Inside Super", "Diagnosis",
        }, f"unexpected recovery factor {dim}"
    assert cut["Dimension"].nunique() == 8, "recovery lost a factor: the policy join is incomplete"


def test_lapse_counts_match_the_exposure_frame(status, lapse):
    prefixes = {"Death": "death", "CI": "ci", "TPD": "tpd", "IP": "ip"}
    exposure = pd.read_csv(
        Path(status.bundle_dir) / "exposure.csv",
        usecols=[f"{p}_lapse_date" for p in prefixes.values()],
    )
    by_year = lapse["lapse_by_year"]
    for benefit, prefix in prefixes.items():
        if benefit not in status.benefits:
            continue
        dates = pd.to_datetime(exposure[f"{prefix}_lapse_date"], errors="coerce").dropna()
        raw = dates.dt.year.value_counts()
        mine = by_year[by_year.Benefit == benefit].set_index("Year").Lapses
        for year in sorted(set(raw.index) | set(mine.index.astype(int))):
            assert int(mine.get(year, 0)) == int(raw.get(year, 0)), (
                f"{benefit} {year}: lapse count disagrees with exposure.csv"
            )


def _store_for(status, study_start: str, study_end: str) -> dict:
    """A store pinned to one analysis window."""
    return {
        "bundle_meta": {
            "ready": True,
            "fingerprint": str(status.fingerprint),
            "study_start": study_start,
            "study_end": study_end,
        },
        "bundle_dir": status.bundle_dir,
        "benefits_available": tuple(status.benefits),
    }


def test_narrowing_the_window_reprices_every_line(status):
    """Expected, actual and A/E must all move with the selected window."""
    from pipeline.transforms import transform_01_termination, transform_02_recovery

    full = transform_00_ae.compute(_store_for(status, "2015-01-01", "2024-12-31"))
    part = transform_00_ae.compute(_store_for(status, "2018-01-01", "2020-12-31"))

    assert set(part["ae_by_year"].Year.unique()) == {2018, 2019, 2020}
    for benefit in status.benefits:
        full_exp = float(full["ae_summary"].set_index("Benefit").loc[benefit, "ExpectedClaims"])
        part_exp = float(part["ae_summary"].set_index("Benefit").loc[benefit, "ExpectedClaims"])
        assert 0 < part_exp < full_exp, f"{benefit}: window did not shrink the expected side"
        rows = part["ae_by_year"][part["ae_by_year"].Benefit == benefit]
        assert float(rows.ExpectedClaims.sum()) == pytest.approx(part_exp, rel=1e-9), benefit
        assert int(rows.ClaimCount.sum()) == int(
            part["ae_summary"].set_index("Benefit").loc[benefit, "ClaimCount"]
        ), benefit

    # A trend line must actually move when the window moves, or the control is inert.
    full_tpd = float(full["ae_summary"].set_index("Benefit").loc["TPD", "AERatio"])
    part_tpd = float(part["ae_summary"].set_index("Benefit").loc["TPD", "AERatio"])
    assert abs(full_tpd - part_tpd) > 0.01, "TPD overall A/E ignored the window"

    rc_full = transform_02_recovery.compute(_store_for(status, "2015-01-01", "2024-12-31"))
    rc_part = transform_02_recovery.compute(_store_for(status, "2018-01-01", "2020-12-31"))
    assert float(rc_part["recovery_summary"].ExpectedClaims.iloc[0]) < float(
        rc_full["recovery_summary"].ExpectedClaims.iloc[0]
    )
    assert set(rc_part["recovery_by_year"].Year.unique()) == {2018, 2019, 2020}

    lz_part = transform_01_termination.compute(_store_for(status, "2018-01-01", "2020-12-31"))
    assert set(lz_part["lapse_by_year"].Year.unique()) == {2018, 2019, 2020}


def test_lapse_rate_stays_a_central_rate_under_a_narrow_window(status):
    """Lapses must be counted only inside the window, like the exposure they divide.

    A single-year selection that ignored the window while the exposure respected it
    reported ~0.42 lapses per in-force year against a true ~0.04.
    """
    from pipeline.transforms import transform_01_termination

    for window in (("2015-01-01", "2024-12-31"), ("2021-01-01", "2021-12-31")):
        out = transform_01_termination.compute(_store_for(status, *window))
        summary = out["lapse_summary"].set_index("Benefit")
        assert (summary["MeanAnnualisedLapseRate"] < 0.15).all(), (
            f"{window}: annualised lapse rate is not a central rate"
        )
        # Summary, per-year and per-factor views must all agree on the lapse total.
        total = int(summary["PoliciesLapsed"].sum())
        assert int(out["lapse_by_year"].Lapses.sum()) == total
        gender = out["lapse_by_factor"]
        gender = gender[gender.Dimension == "Gender"]
        assert int(gender.Lapses.sum()) == total
        assert gender.Level.nunique() == 2


def test_lapse_offers_the_policy_factors(status):
    """The termination page must be cuttable by the same policy attributes as the A/E pages."""
    from pipeline.transforms import transform_01_termination

    out = transform_01_termination.compute(_store_for(status, "2015-01-01", "2024-12-31"))
    assert set(out["lapse_by_factor"].Dimension.unique()) == {
        "Gender", "Occupation Class", "Smoker Status", "State",
        "Distribution Channel", "Premium Type", "Inside Super",
    }
    assert not out["lapse_by_factor_year"].empty


def test_rate_pages_agree_with_the_ae_ratio(status):
    """Observed rate over assumption rate must reproduce the A/E, at any window.

    The two rate pages plot the same numerators and denominators as the A/E page on a
    different axis, so if they ever disagree the shared exposure has drifted.
    """
    for window in (("2015-01-01", "2024-12-31"), ("2021-01-01", "2021-12-31")):
        store = _store_for(status, *window)
        ae = transform_00_ae.compute(store)
        summary = ae["ae_summary"].set_index("Benefit")
        for benefit in status.benefits:
            ratio = float(summary.loc[benefit, "AERatio"])
            implied = float(summary.loc[benefit, "ObservedRate"]) / float(
                summary.loc[benefit, "AssumptionRate"]
            )
            assert implied == pytest.approx(ratio, rel=1e-9), f"{benefit} at {window}"


def test_rate_pages_are_window_aware(status):
    """A rate must move when the window moves, or the control is inert."""
    store_full = _store_for(status, "2015-01-01", "2024-12-31")
    store_part = _store_for(status, "2021-01-01", "2021-12-31")
    full = transform_00_ae.compute(store_full)["ae_summary"].set_index("Benefit")
    part = transform_00_ae.compute(store_part)["ae_summary"].set_index("Benefit")
    for benefit in status.benefits:
        assert float(full.loc[benefit, "ObservedRate"]) != pytest.approx(
            float(part.loc[benefit, "ObservedRate"]), rel=1e-3
        ), f"{benefit}: observed rate ignored the window"


def test_assumption_tables_are_the_bundles_own_layer_b(status):
    """The assumption page must show the tables the pricing used, not a re-derivation."""
    import json

    meta = json.loads((Path(status.bundle_dir) / "metadata.json").read_text())
    layer_b = meta["assumptions"]["actuarial_assumptions"]

    from pipeline.transforms import transform_03_assumption

    out = transform_03_assumption.compute(_store_for(status, "2015-01-01", "2024-12-31"))
    assert not out["assumption_incidence"].empty
    assert not out["assumption_multipliers"].empty
    assert not out["assumption_recovery"].empty

    source = layer_b["expected_incidence_age_tables"]["Death"]
    shown = out["assumption_incidence"]
    shown = shown[shown.Benefit == "Death"].set_index("Age").RatePer1000
    for age, rate in source.items():
        assert float(shown.loc[int(age)]) == pytest.approx(float(rate), rel=1e-9), age

    gender = out["assumption_multipliers"]
    death_female = gender[
        (gender.Benefit == "Death") & (gender.Factor == "Gender — Female")
    ].Value.iloc[0]
    assert float(death_female) == pytest.approx(
        float(layer_b["gender_factors"]["Death"]), rel=1e-12
    )

    curves = layer_b["assumed_recovery_curves"]["IP"]
    recovery = out["assumption_recovery"]
    for diagnosis, curve in curves.items():
        shown_curve = recovery[recovery.Diagnosis == diagnosis].sort_values("DurationMonth")
        assert len(shown_curve) == len(curve), diagnosis
        assert shown_curve.AssumedRate.to_numpy() == pytest.approx(curve, rel=1e-9), diagnosis


def test_rate_pages_recut_by_factor_without_collapsing_levels(status):
    """A factor split must yield one named trace per level, and honest axis units.

    Routing the split through ``charts.by_benefit`` faceted *or* coloured, never both, so
    a multi-measure split drew every level as one unlabelled zigzag per panel.
    """
    from pipeline.helpers import _measure as M
    from pipeline.slides import _rate_common as R
    from pipeline.transforms import transform_02_recovery

    store = _store_for(status, "2015-01-01", "2024-12-31")
    store.update(transform_00_ae.compute(store))
    store.update(transform_02_recovery.compute(store))
    store["scale_factor"] = 1000

    trend = M.by_factor_year_for(store, "All")
    trend = trend[trend.Dimension == "Gender"]
    fig = R._trend_figure(store, trend, "ObservedRate", "Level", "t")
    names = {str(trace.name) for trace in fig.data}
    assert names == {"Female", "Male"}, f"levels collapsed into {names}"
    assert len(fig.data) == trend.Level.nunique() * trend.Benefit.nunique()

    panels = [a.text for a in fig.layout.annotations if a.text]
    assert panels, "expected one facet title per measure"
    assert not any(p.startswith("Panel=") for p in panels), "facet prefix not stripped"
    assert any("disabled claim-years" in p for p in panels), "recovery unit missing"
    assert any("policy person-years" in p for p in panels), "incidence unit missing"

    single = R._trend_figure(store, M.by_year_for(store, "IP Termination"), "ObservedRate", None, "t")
    assert single.layout.yaxis.title.text == "Recoveries per 1,000 disabled claim-years"
    incidence = R._trend_figure(store, M.by_year_for(store, "Death"), "AssumptionRate", None, "t")
    assert incidence.layout.yaxis.title.text == "Claims per 1,000 policy person-years"

    unsplit = R._trend_figure(store, M.by_year_for(store, "All"), "ObservedRate", None, "t")
    assert unsplit.layout.showlegend is False, "empty legend left on an uncoloured facet chart"
    assert unsplit.layout.yaxis.rangemode == "tozero"

    bars = R._level_figure(store, M.by_factor_for(store, "All").query("Dimension=='Gender'"),
                           "ObservedRate", "Gender")
    assert {str(t.name) for t in bars.data} >= {"Death", "IP"}


def test_scenario_signatures_reproduce(status):
    """The five injected patterns must be visible, or the tool cannot find them."""
    notes_path = Path(status.bundle_dir) / "scenario_notes.json"
    if not notes_path.exists():
        pytest.skip("bundle carries no scenario_notes.json")
    checks = json.loads(notes_path.read_text())["measured"]["checks"]
    store = {
        "bundle_meta": {
            "ready": True,
            "fingerprint": str(status.fingerprint),
            "study_start": str(status.study_start),
            "study_end": str(status.study_end),
        },
        "bundle_dir": status.bundle_dir,
        "benefits_available": tuple(status.benefits),
    }
    ae = transform_00_ae.compute(store)

    def overall(benefit: str) -> float:
        return float(ae["ae_summary"].set_index("Benefit").loc[benefit, "AERatio"])

    def by_year(benefit: str) -> pd.Series:
        return (
            ae["ae_by_year"][ae["ae_by_year"].Benefit == benefit]
            .set_index("Year")
            .sort_index()
            .AERatio
        )

    assert overall("Death") == pytest.approx(checks["death_overall_ae"], abs=AE_TOL)

    tpd = by_year("TPD")
    assert tpd.is_monotonic_increasing, "TPD A/E should rise year on year"
    assert float(tpd.iloc[0]) == pytest.approx(checks["tpd_first_year_ae"], abs=AE_TOL)
    assert float(tpd.iloc[-1]) == pytest.approx(checks["tpd_last_year_ae"], abs=AE_TOL)

    ip = by_year("IP")
    window = ip.loc[2020:2022]
    shoulder = ip.drop(index=range(2020, 2023))
    assert float(window.mean()) == pytest.approx(checks["ip_shock_window_mean_ae"], abs=AE_TOL)
    assert float(shoulder.mean()) == pytest.approx(checks["ip_shoulder_mean_ae"], abs=AE_TOL)
    assert float(ip.mean()) > 1.05, "IP should run over 1.0 overall: actuals were raised past the basis"

    ci = by_year("CI")
    # Compare the ratio of sums, not the mean of ratios: with unequal exposure per year
    # these differ, and the scenario's recorded figure is the ratio of sums.
    assert overall("CI") == pytest.approx(checks["ci_overall_ae"], abs=AE_TOL)
    assert float((ci - ci.mean()).abs().max()) > 0.1, "CI should visibly scatter year to year"
