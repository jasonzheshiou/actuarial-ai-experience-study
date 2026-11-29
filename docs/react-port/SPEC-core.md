# SPEC-core — Python actuarial pipeline → React port

> Source of truth: `pipeline/` (loaders, transforms, helpers) of `Experience_Investigation_Dashboard`.
> Read-only spec. Every claim below is copied from a named source file + line range.

## 0. Reading map

| § | Built from |
|---|---|
| A.1–A.3 | `pipeline/helpers/_bundle.py` (full) + repo grep for `mixed_signals` |
| A.4 | `pipeline/loaders/loader_00…03.py` (full) + `app.py:215-268` |
| A.5 | `pipeline/helpers/_schema.py` (full) |
| A.6–A.9 | `pipeline/transforms/transform_00_ae.py`, `transform_01_termination.py`, `transform_02_recovery.py`, `transform_03_assumption.py` (full) |
| A.10 | `pipeline/helpers/_benefit.py`, `_measure.py` (full) |
| A.11 | live run: `DASHBOARD_BUNDLE_DIR=$PWD/data/sample_react .venv/bin/python -c "from evaluation._store import build_store; …"` |
| B.1 | `pipeline/helpers/_assumption.py` (full) |
| B.2 | `pipeline/helpers/_exposure_basis.py` (full) + `_exposure.py` (full) |
| B.3–B.4 | `pipeline/transforms/transform_00_ae.py` + `pipeline/helpers/_scoring.py` |
| B.5–B.7 | `transform_01_termination.py`, `transform_02_recovery.py`, `transform_03_assumption.py` |
| C | `pipeline/helpers/_cache.py` (full) |
| D | rename maps + `scripts/export_react_sample.py` + `.venv/bin/python -c` pandas profiles of `data/sample_react/*.csv` and `metadata.json` |
| E | grep survey of `round(`/`dropna`/`sort_values`/tz use + numpy probes for the null-DOB age cast and floor-division |
| F | `pipeline/insights/stats/_engine.py` (full) + `_schema.StatContext` + per-detector `ctx.*` survey |

Line numbers are `file:line` from these reads. Generated with pandas **3.0.6**, Python in
`.venv`, study window **2015-01-01 … 2024-12-31**.

## A. Frame inventory

Store = one dict of `pd.DataFrame` (Streamlit `st.session_state`-style store). Keys use `__`
as the scope separator. Frames are **read-only by contract** (memoised by reference,
`pipeline/helpers/_bundle.py:557-559`).

### A.1 Bundle layer — `load_bundle()` / `current_frames()` (`pipeline/helpers/_bundle.py`)

`load_bundle(bundle_dir, benefits, study_start, study_end, fingerprint)` returns
(`_bundle.py:527-607`):

| Store key | Type | Produced by | Notes |
|---|---|---|---|
| `exposure_raw` | DataFrame, 1 row = 1 policy | `to_canonical(read_frame(<bundle>/exposure.parquet\|.csv), kind="exposure")` | parquet preferred, CSV twin fallback (`_frame_path`, `_bundle.py:51-57`) |
| `claims_raw__<B>` | DataFrame, 1 row = 1 claim | `to_canonical(read_frame(<bundle>/<claims_file>), kind="claims", benefit=B)` | `<B>` ∈ `Death, CI, TPD, IP`; file map `CLAIMS_FILE` = `death_claims, ci_claims, tpd_claims, ip_claims` (`_bundle.py:44`) |
| `benchmark_long__<B>` | DataFrame `Benefit, Age, Gender, Year, RatePer1000, RatePer1000Mean` | `benchmark_long(read_frame(benchmarks/<B>), B)` | melt of wide `{prefix}_{year}` cols; year cols **detected**, not assumed (`_bundle.py:480-524`) |
| `bundle_study` | dict (not a frame) `{study_start, study_end}` | declared in the docstring return contract (`_bundle.py:576`) | ⚠️ **not actually written by `_uncached_load_bundle`** — it returns only the three frame families. Consumers must read `BundleStatus.study_start/study_end`. |

`benchmark_long` detail (`_bundle.py:500-524`): `year_cols = [c for c in cols if c.startswith(prefix+"_") and c.rsplit("_",1)[-1].isdigit()]`;
`Year = int(col.rsplit("_")[-1])`; `RatePer1000Mean` comes from the bare `prefix` column when
present, else equals `RatePer1000`. Empty frame with the 6 named columns when no year cols match.

### A.2 `BundleStatus` (metadata-only, no frames) — `_bundle.py:88-151`

| Field | Type | Source | Default when metadata missing |
|---|---|---|---|
| `bundle_dir` | Path \| None | resolved dir | None |
| `ready` | bool | `"exposure" in paths and bool(benefits)` (`:308`) | False |
| `errors` | list[str] | human-readable UI strings | [] |
| `benefits` | list[str] | benefits having **both** claims frame and benchmark, in `BENEFITS` order | [] |
| `paths` | dict[str, Path] | keys `exposure`, `claims__<B>`, `benchmark__<B>` | {} |
| `row_counts` | dict[str, int\|None] | parquet footer `num_rows` only; **None for CSV** (`_parquet_rows`, `:60-70`) | {} |
| `seed` | int \| None | `metadata.seed` | None |
| `fingerprint` | str \| None | `metadata.fingerprint` — part of every cache key | None |
| `study_start` / `study_end` | `datetime.date` | `assumptions.study_start/study_end` via `_as_date` | **`date(2015,1,1)` / `date(2024,12,31)`** (`:47-48`) |
| `n_policies` | int \| None | `assumptions.n_policies` | None |
| `targets` | dict[benefit→int] | `assumptions.targets` — **targets, not achieved counts** (`:46`) | {} |
| `controls` | dict | `{drift, shocks, volatility, ip_recovery}` each `list(...)` | 4 keys, each `[]` |
| `expected_basis` | str | `assumptions.expected_basis` | `""` |
| `metadata` | dict | raw `metadata.json` | {} |
| `recovery_curves` | dict[benefit][diag→list[float]] | `actuarial_assumptions.assumed_recovery_curves`, keys str-cast, values `float()` (`:272-277`) | {} |
| `actuarial` | dict | raw `assumptions.actuarial_assumptions` (Layer B) | {} |
| `assumption` | AssumptionModel \| None | `AssumptionModel.from_metadata(layer_b)` (`:271`) | None |

Resolution order: `current_bundle()` → configured `bundle_dir()` is **never silently
substituted** (`:353-375`); only when nothing is configured does it fall back to the newest
discoverable bundle. `inspect_bundle` searches descendants to `max_depth=2`, newest complete
bundle wins by `(_bundle_mtime, name)`.

`assumption_for(bundle_dir, fingerprint)` (`:409-448`) re-derives the Layer-B model from
`metadata.json` on demand, memoised on `(bundle_dir, fingerprint)`; returns an
**empty-and-unusable** `AssumptionModel` when metadata is absent or unparseable.

`current_frames(status=None)` (`:378-406`) = `load_bundle(dir, tuple(benefits),
str(study_start), str(study_end), fingerprint)`, raising `FileNotFoundError("; ".join(errors))`
when not ready.

### A.3 `mixed_signals.yaml` — **not read by the pipeline**

Grepped repo-wide: no `pipeline/**` or `app.py` reference. It is the **generator's scenario
input file** (Layer A/B parameters: `seed, study_start, study_end, n_policies, targets,
expected_basis, drift, volatility, shocks, ip_recovery, lapse{base_rates_stepped,
base_rates_level, floors, age_mult, ...}, ...`, and the IP recovery curves with
`calibrate_to_target: false`). The runtime reads the equivalent data out of
`metadata.json → assumptions → actuarial_assumptions` instead. It is only consumed by
`scripts/export_react_sample.py:114` (embedded verbatim as `bundle.json.assumptions`) and
`scripts/generate_mixed_signals.py` (its author). **React port: do not fetch the YAML at
runtime; use `metadata.json`.**

### A.4 Loaders — `pipeline/loaders/loader_0*.py`

Each loader exposes `STEP` (progress-bar label) and `load(data_store) -> dict`; `app.py:239-250`
merges the returned dict into the store under guard key `run_key(name, fingerprint, ())`
(loaders take **no** config deps). Loaders run first in module-name order, then transforms.

| Module | `STEP` | Store keys emitted | Grain / notes |
|---|---|---|---|
| `loader_00_bundle` | "Checking the bundle" | `bundle_dir` (Path), `bundle_meta` (dict), `benefits_available` (tuple[str]), `study_period` (tuple[date, date]) | `loader_00_bundle.py:21-72`. Reads no rows. Unusable bundle ⇒ `Path()`, `()`, `(None, None)` and `bundle_meta["ready"] is False` — **downstream branches on `ready`, never catches exceptions**. |
| `loader_01_exposure` | "Reading policy exposure" | `exposure_raw` | `loader_01_exposure.py:37-40`; empty frame if missing. |
| `loader_02_claims` | "Reading the claim files" | `claims_raw__<B>` (one per benefit) | `loader_02_claims.py:37-46`. Iterates the bundle frame dict, **not** `benefits_available`. Frames stay separate per benefit on purpose: Death has no diagnosis, CI/Death have no waiting/benefit period, only IP can terminate. |
| `loader_03_benchmarks` | "Reading the benchmark tables" | `benchmark_long__<B>` (one per benefit) | `loader_03_benchmarks.py:37-46`; warns when none found ("A/E will be unavailable"). |

`bundle_meta` keys, exactly (`loader_00_bundle.py:39-56`): `ready, errors, path, name,
summary, benefits, row_counts, seed, fingerprint, study_start, study_end, n_policies,
targets, controls, expected_basis, recovery_curves` — `study_start`/`study_end` there are
**strings**, while `study_period` holds `date` objects. `BundleStatus.assumption` /
`.actuarial` are deliberately **not** copied into `bundle_meta`.

**Benefits detection rule (single source of truth):** a benefit is available iff the bundle
directory holds *both* its claims file and its benchmark file, checked in `BENEFITS` order
(`Death, CI, TPD, IP`, `pipeline/helpers/_benefit.py`). Benchmark filename tried as `<B>`,
lowercase, uppercase (`_bundle.py:293-297`). `bundle_meta["benefits"]` /
`benefits_available` is the only place to read it.

### A.5 Canonical columns after `to_canonical()` (`pipeline/helpers/_schema.py`)

Raw bundle columns are **snake_case**; the pipeline speaks **PascalCase**. `to_canonical(df, kind,
benefit)` (`_schema.py:283-338`) renames (only columns that exist), coerces dates
`pd.to_datetime(errors="coerce")`, normalises `InsideSuper`, coerces the four benefit flags to
`bool`, and **never invents a missing column** (missing ⇒ logged warning only).

`exposure_raw` — 1 row = 1 policy, grain `PolicyID` unique (rename map `_schema.py:30-54`):

| Canonical | Raw | Type after canonicalisation | Unit / domain |
|---|---|---|---|
| `PolicyID` | `policy_id` | str/int as read | key |
| `DateOfBirth` | `date_of_birth` | `datetime64[ns]` (naive, no tz) | date |
| `Gender` | `gender` | str | matches benchmark `Gender` values |
| `OccupationClass` | `occupation_class` | str | occupation multiplier key |
| `SmokerStatus` | `smoker_status` | str | rate dimension only |
| `State` / `DistributionChannel` / `PremiumType` | `state` / `distribution_channel` / `premium_type` | str | rate + lapse breakdowns only, **not** in `ML_SPINE` |
| `InsideSuper` | `inside_super` | str normalised to exactly `"Yes"`/`"No"` | anything unrecognised ⇒ `"No"` (`:324-328`) |
| `PolicyIssueDate` | `policy_issue_date` | `datetime64[ns]` | in-force window start |
| `PolicyExpiryDate` | `policy_expiry_date` | `datetime64[ns]` | in-force window end |
| `DeathSumInsured`, `CISumInsured`, `TPDSumInsured` | `*_sum_insured` | float | **$ lump sum** |
| `IPMonthlyBenefit` | `ip_monthly_benefit` | float | **$ / month** |
| `HasDeath`, `HasCI`, `HasTPD`, `HasIP` | `has_*` | `bool` via `_coerce_bool` (default **False**) | benefit attachment |
| `DeathLapseDate`, `CILapseDate`, `TPDLapseDate`, `IPLapseDate` | `*_lapse_date` | `datetime64[ns]`, may be `NaT` | per-benefit cover termination |

`claims_raw__<B>` — 1 row = 1 claim, key `ClaimID`. Shared rename (`_schema.py:57-68`):
`ClaimID, PolicyID, ClaimOnsetDate(datetime), AttainedAgeAtOnset(int), Gender,
OccupationClass, ClaimOutcome, DeclineReason, PrimaryDiagnosisCategory, SpecificDiagnosis`.
Per-benefit extras (`CLAIM_RENAME_BY_BENEFIT`, `:70-89`):

| Benefit | Extra canonical columns |
|---|---|
| Death | `SumInsured` ← `death_sum_insured` ($ lump sum) |
| CI | `SumInsured` ← `ci_sum_insured` ($ lump sum) |
| TPD | `SumInsured` ← `tpd_sum_insured`; `WaitingPeriod`, `BenefitPeriod`, `TPDDefinition` |
| IP | `MonthlyBenefit` ← `ip_monthly_benefit` ($/month); `WaitingPeriod`, `BenefitPeriod`, `IsRecovered`←`is_recovered`, `RecoveryDate`←`recovery_date` (datetime), `TerminationReason`←`termination_reason`, `ClaimDurationMonths`, `MonthsPaid` |

`ClaimOutcome` domain: `("Accepted","Declined","Withdrawn","Pending")` (`_schema.py:213`).
Only claims dates are `ClaimOnsetDate`, `RecoveryDate` (`CLAIM_DATES`) — claims get **no** bool
coercion (`:312`).

Dimension applicability (`_schema.py:111-164`): **rate** dimensions
= `Gender, OccupationClass, SmokerStatus, State, DistributionChannel, PremiumType, InsideSuper`
(all on exposure; Gender/OccupationClass also on claims). **composition-only** (never a rate —
no exposure denominator) = `PrimaryDiagnosisCategory` (CI/TPD/IP), `SpecificDiagnosis`
(CI/TPD/IP), `WaitingPeriod` (TPD/IP), `BenefitPeriod` (TPD/IP), `TPDDefinition` (TPD only).
`ML_SPINE = ("AgeBand","Gender","OccupationClass","SmokerStatus")` — deliberately coarse;
rationale comment at `:401-413` (finer grids ⇒ negative cross-validated R²).

Amount/band maps (`_schema.py:167-193`): `SUM_INSURED_COLUMN` per benefit → the four exposure
amount columns; `AMOUNT_COLUMN` = `SumInsured/SumInsured/SumInsured/MonthlyBenefit`;
`BAND_EDGES` Death/CI/TPD `(0,250k,500k,750k,1M,2M,inf)` labels `<250k…2M+`; IP
`(0,2k,4k,6k,8k,12k,inf)` labels `<2k/mth…12k+/mth`.

`BENCHMARK_PREFIX` (`_schema.py:206-211`) — the wide-column prefix used both to find benchmark
columns and to strip them:

| Benefit | Prefix |
|---|---|
| Death | `DeathMortalityRatePer1000` |
| CI | `CIIncidenceRatePer1000` |
| TPD | `TPDIncidenceRatePer1000` |
| IP | `IPIncidenceRatePer1000` |

`BENCHMARK_AGE_MIN = 18`, `BENCHMARK_AGE_MAX = 70` — grid cells outside this age range **cannot
be priced** (`_schema.py:195-197`). `benchmark_long__<B>.RatePer1000` unit = **claims per 1,000
lives per year** (divide by 1000 for a probability).

### A.6 `transform_00_ae` output frames (`STEP` = "Building actual over expected")

All eight keys are **always present**, empty-but-typed when the bundle is unusable
(`transform_00_ae.py:288-308`). `CONFIG_DEPS = ("confidence_level",
"full_credibility_threshold", "scale_factor", "numerator_basis", "min_cohort_size")`.

| Key | Row grain | Columns (in produced order) |
|---|---|---|
| `ae_summary` | 1 row per benefit | `Benefit, ClaimCount(int), ExpectedClaims(float), PersonYears(float), AERatio, LowerCI, UpperCI, CredibilityZ, WeightedAE, ObservedRate, AssumptionRate, UnmatchedClaims(int), NumeratorBasis(str), ConfidenceLevel, ClaimTarget(float), TargetOverAssumption, ExperienceVsTarget, CalibratedToTarget(bool)` |
| `ae_by_year` | benefit × study year | `Benefit, Year(int), PersonYears, ClaimCount, Cells, ExpectedClaims, AERatio, LowerCI, UpperCI, Level, Dimension, CredibilityZ, WeightedAE, MeetsMinCohort(bool), ObservedRate, AssumptionRate`; sorted `(Benefit, Year)` |
| `ae_by_factor` | benefit × one rate dimension × level | same columns as `ae_by_year` but `Year` absent, and one row per `(Benefit, Dimension, Level)`; `Level` = the level, `Dimension` = `label_for(dim)`. Because the per-dimension frames are concatenated, the produced frame carries the **union of all factor columns** (measured: 22 cols), NaN outside the row's own cut |
| `ae_by_factor_year` | benefit × factor level × year | `… Year …` both present; `Dimension` forced to the factor's own label and `Level` taken from the factor column only (`level_col=dim`) so a level is never smeared with its year |
| `ae_spine` | **finest priced grain** `AE_SPINE = ("Age","Gender","OccupationClass","Year")` | `Benefit, Age, Gender, OccupationClass, Year, PersonYears, Actual, Cells, ExpectedClaims, AE` — `ClaimCount` is renamed `Actual`; `AE = Actual/ExpectedClaims` where `ExpectedClaims > 0` else NaN |
| `credibility_scores` | benefit × factor × level | `Benefit, Dimension, Level, PersonYears, ClaimCount, ExpectedClaims, AERatio, CredibilityZ, WeightedAE, MeetsMinCohort` |
| `chi_squared_test` | 1 row per benefit | `ChiSquared, PValue, DegreesOfFreedom, CellsUsed, CellsExcluded, Benefit, NumeratorBasis` |
| `assumption_coverage` | 1 row per benefit | `Benefit, PersonYears, Cells(= spine rows), AgeOutsideTablePersonYears, OccupationUnmatchedPersonYears, AgesClampedRatherThanDefaulted(bool)` |

Rates are **not stored as rates anywhere upstream**: `ObservedRate = ClaimCount / PersonYears ×
scale_factor`, `AssumptionRate = ExpectedClaims / PersonYears × scale_factor`
(`:110-112`), with `PersonYears` of 0 replaced by NaN so the division yields NaN instead of
∞. `TargetOverAssumption` / `ExperienceVsTarget` are **disclosure only, never divisors**
(`:223-230`).

### A.7 `transform_01_termination` frames (`STEP` = "Building the termination frame")

`CONFIG_DEPS = ("min_cohort_size",)`. **No Expected column anywhere** — Layer B carries no lapse
basis, so lapse is never an A/E (`transform_01_termination.py:9-12`; the summary carries
`AssumedLapseBasisInBundle = False` explicitly).

| Key | Grain | Columns |
|---|---|---|
| `lapse_by_year` | benefit × study year | `Benefit, Year, PersonYears, Lapses(int), InForceAtYearStart(int), AnnualisedLapseRate, MeetsMinCohort` ; sorted `(Benefit, Year)` |
| `lapse_by_factor` | benefit × policy dim × level | `Benefit, Level, PersonYears, Lapses, AnnualisedLapseRate, MeetsMinCohort, Dimension` ; sorted `(Benefit, Dimension, Level)` |
| `lapse_by_factor_year` | benefit × dim × level × year | `Benefit, Level, Year, PersonYears, Lapses, AnnualisedLapseRate, MeetsMinCohort, Dimension` ; sorted `(Benefit, Dimension, Level, Year)` |
| `lapse_by_duration` | benefit × duration band | `Benefit, DurationBand, Lapses, MeanDurationYears(round 3), ShareOfLapsed` ; sorted by band order |
| `lapse_summary` | 1 row per benefit | `Benefit, PoliciesAttached, PoliciesLapsed, LapseShare, TotalPersonYears, MeanAnnualisedLapseRate, MedianDurationAtLapseYears, MeanDurationAtLapseYears, AssumedLapseBasisInBundle(False)` |

Bands: `DURATION_EDGES = (0, 1, 2, 5, 10, inf)` (left-closed, `right=False`), labels
`("<1 yr","1-2 yrs","2-5 yrs","5-10 yrs","10 yrs+")`.

### A.8 `transform_02_recovery` frames (`STEP` = "Building the IP termination line")

`CONFIG_DEPS = ("confidence_level","full_credibility_threshold","scale_factor","min_cohort_size")`.
Keys `recovery_summary, recovery_by_year, recovery_by_factor, recovery_by_factor_year` plus the
**non-frame flag** `recovery_available` (bool = `not recovery_by_year.empty`). Every frame carries
`Benefit = RECOVERY` (the pseudo-benefit label from `_measure`). Columns mirror `_scored`:
`ClaimCount, ExpectedClaims, Cells, PersonYears, AERatio, LowerCI, UpperCI, Level, Dimension,
CredibilityZ, WeightedAE, MeetsMinCohort, ObservedRate, AssumptionRate` (+ `Year` on the yearly
views; `Dimension` = "Experience year" there, `label_for(dim)` on factor cuts, "All durations" on
the summary). `recovery_by_factor_year` has both `Year` and the factor column.

### A.9 `transform_03_assumption` frames (`STEP` = "Building the assumption tables")

`CONFIG_DEPS = ()` — whole-bundle constants, **independent of the selected window**.

| Key | Grain | Columns |
|---|---|---|
| `assumption_incidence` | benefit × table age | `Benefit, Age, RatePer1000` (raw table values, unrounded) |
| `assumption_multipliers` | benefit × factor | `Benefit, Factor, Value` — factors emitted in order `Gender — Female`, `Gender — Male` (=1.0), `Outside table ages` (**NaN when the benefit clamps**, else the default rate), then `Occupation — <occ>` **sorted by occupation name** |
| `assumption_recovery` | benefit × diagnosis × month | `Benefit (=RECOVERY), Diagnosis, DurationMonth (0-based enumerate index), AssumedRate` — diagnoses sorted by name |

### A.10 Lines, labels and selectors — `_benefit.py`, `_measure.py`

| Constant | Value | Where |
|---|---|---|
| `BENEFITS` | `("Death","CI","TPD","IP")` — the **only** store-key benefit names | `_benefit.py:18` |
| `ALL` / `SCOPES` / `DEFAULT_SCOPE` | `"All"`; BENEFITS+("All",); default **"All"** (fall back to showing everything, never one arbitrary line) | `:19-23` |
| `LABELS` | Death→"Death", CI→**"Trauma / CI"**, TPD→"TPD", IP→"Income Protection", **"IP Termination"→"IP termination"**, All→"All measures" | `:25-33` |
| `COLORS` | Death `#5B6C7C`, CI `#C44E52`, TPD `#4C72B0`, IP `#55A868`, IP Termination `#DD8452`, All `#8172B2` (stable across slides) | `:44-52` |
| `RECOVERY` | **`"IP Termination"`** — pseudo-benefit key written into the `Benefit` column of every recovery frame; shown as "IP termination" | `_measure.py:33` |
| `MEASURES` | `BENEFITS + ("IP Termination",)` — five experience **lines**, not four | `:36` |
| `FACTOR_NONE` | **`"No factor"`** = "do not split" | `:46` |
| `POLICY_FACTOR_LABELS` | Gender, Occupation Class, Smoker Status, State, Distribution Channel, Premium Type, Inside Super (labels of `POLICY_DIMS`) | `:50-53` |
| `DIAGNOSIS_FACTOR` | `"Diagnosis"` — the only claims-level factor, offered **only when the bundle carries recovery curves** | `:56` |
| `SHARED_COLUMNS` | `Measure, Benefit, Level, Dimension, ClaimCount, ExpectedClaims, AERatio, LowerCI, UpperCI, PersonYears, CredibilityZ, WeightedAE, MeetsMinCohort` — the common contract of incidence + recovery frames | `:39-43` |

`factor_options(has_recovery)` = `[FACTOR_NONE, *POLICY_FACTOR_LABELS]` + `Diagnosis` if
`has_recovery`. `measure_options(benefits, has_recovery)` = benefits present in `BENEFITS` order,
then `RECOVERY` last when available — computed from flags because the sidebar is built before the
pipeline runs (`recovery_available` does not exist on the first render).
`bundle_has_recovery(status)` = `bool((status.recovery_curves or {}).get("IP"))`.
`measure_label(x)` = `LABELS.get(x, x)`. `_merge` adds a `Measure` display column by mapping
`Benefit` and concatenates incidence rows (all benefits unless scoped) with recovery rows (only
for scope `ALL` or `RECOVERY`). `order_benefit` makes `Benefit` an **ordered categorical** with
BENEFITS order first then any extra values sorted (so "IP Termination" survives instead of
becoming NaN); `overlay` keeps only columns common to every present per-benefit frame.

### A.11 Measured shapes (`data/sample_react`, run end-to-end)

Reproduce with:
`DASHBOARD_BUNDLE_DIR=$PWD/data/sample_react .venv/bin/python -c "from evaluation._store import build_store; s=build_store('data/sample_react')"`
(the scorer's `build_store` runs the **transforms only** — `exposure_raw`, `claims_raw__X`,
`benchmark_long__X`, `bundle_dir`, `benefits_available` come from the loaders and are present in
the Streamlit store, not in this scorer store).

| Frame | shape | note |
|---|---|---|
| `ae_summary` | (4, 18) | one row per benefit |
| `ae_by_year` | (40, 16) | 4 benefits × 10 study years |
| `ae_by_factor` | (112, **22**) | **union of all factor columns** — `Gender, OccupationClass, SmokerStatus, State, DistributionChannel, PremiumType, InsideSuper` all exist on every row, NaN where that row's cut used a different dimension |
| `ae_by_factor_year` | (1120, 23) | same union + `Year` |
| `ae_spine` | (**24,360**, 10) | Death 6,130 / CI 6,080 / TPD 6,115 / IP 6,035 cells (`Cells` sums to these) |
| `credibility_scores` | (1120, 10) | factor×year slice |
| `chi_squared_test` | (4, 7) | Death χ² 5861.35, dof 6129 |
| `assumption_coverage` | (4, 6) | Death `AgesClampedRatherThanDefaulted` True, others False |
| `lapse_by_year` / `lapse_by_factor` / `lapse_by_duration` / `lapse_summary` | (40,7) / (112,7) / (20,5) / (4,9) | no Expected column anywhere |
| `recovery_summary` / `recovery_by_year` / `recovery_by_factor` / `recovery_by_factor_year` | (1,14) / (10,16) / (34,23) / (339,24) | `Benefit` appended **last** on recovery frames (incidence inserts it first); factor frames carry the 7 policy dims **plus `PrimaryDiagnosisCategory`** |
| `assumption_incidence` / `assumption_multipliers` / `assumption_recovery` | (46,3) / (40,3) / (2160,4) | 46 = 13+11+11+11 table points; 2160 = 6 diagnoses × 360 months |
| `recovery_available` | bool True | |

Spot values for port validation (sample bundle, `numerator_basis="incurred"`,
confidence 0.95): Death A/E **1.070453** (CI 0.999772–1.144813), Z **0.787132** = 852/1082.41,
WeightedAE 1.055456, ObservedRate 4.941505 per 1,000, ExpectedClaims 795.924676 on
172,417.103354 person-years; CI 1.004211 (Z = 1.0, capped); TPD 1.029188; IP 1.144407.
`ae_spine` first rows carry **Age 17** (below the table minimum 18) priced at the clamped /
default end rate — the grid does not truncate ages to the benchmark range.

## B. Exact formulas & step order

### B.1 Assumption pricing — `pipeline/helpers/_assumption.py`

**The expected side of every A/E comes from `metadata.json → assumptions →
actuarial_assumptions` (Layer B), never from `benchmarks/*.parquet`.** Reason stated at
`_assumption.py:11-17`: the benchmark files are the same assumption *averaged over the book's
own mix* (so occupation is lost) *and* scaled so total expected = the simulated claim target
(so overall A/E ≈ 1.000 by construction). Benchmarks are loaded only so the difference can be
displayed.

Source keys read by `AssumptionModel.from_metadata` (`_assumption.py:219-265`):

| metadata key (under `actuarial_assumptions`) | becomes |
|---|---|
| `expected_incidence_age_tables.<Benefit>` : {age: rate} | `ages` int64 ascending, `rates` float64 (sorted by `int(age)`); unparseable/empty ⇒ benefit **omitted** (cannot be priced) — never defaulted |
| `expected_incidence_default_rates.<Benefit>` | `default_rate`; `None` ⇒ benefit **clamps** at table ends (Death's rule) |
| `gender_factors.<Benefit>` | `gender_factor` (Female only), default `1.0` |
| `occupation_multipliers.<occ>.<Benefit>` | `{str(occ): float}`, default `1.0` per missing pair |
| `calibrate_to_target` | `AssumptionModel.calibrate_to_target` — **recorded for provenance only, never applied** (`:200-205`) |

`available` = benefits (in `BENEFITS` order) with a non-empty age table; `is_usable()` = any
available.

**Age basis (`age_rates`, `:81-109`)** — linear interpolation, fractional ages allowed:

```python
interpolated = np.interp(values, self.ages, self.rates)     # np.interp clamps at both ends
if self.clamped:                                            # Death
    outside = (values < self.ages[0]) | (values > self.ages[-1])
else:                                                       # CI / TPD / IP
    inside = (values >= self.ages[0]) & (values <= self.ages[-1])
    interpolated = np.where(inside, interpolated, float(self.default_rate))
    outside = ~inside
```

Empty age table + non-None `default_rate` ⇒ constant `default_rate` everywhere (all flagged
outside); empty table + None ⇒ constant `0.0`.

**Multipliers (`multiplier_for`, `:111-137`)**: `gender_factor = np.where(gen == "Female",
gender_factor, 1.0)` — *exact string* `"Female"`; any other label (incl. `"M"`, `"male"`) is
1.0. Occupation lookup is `str(occupation)`; unmatched occupation ⇒ multiplier `1.0` and is
counted in `occupation_unmatched`.

**Per-cell expected claims (`expected_claims`, `:267-309`)** — the core pricing line:

```python
expected = base * gender_factor * occ_factor / 1000.0 * cells.person_years
```

so: `E_cell = rate_per_1000(attained_age, gender, occupation) / 1000 × person_years_cell`.
Returns `zeros(n)` + `{"priced": 0, "note": "no assumption for benefit"}` when the benefit has
no assumption, `cells is None`, or `n == 0`. Diagnostics dict keys: `priced`,
`total_expected` (float sum), `age_out_of_range` (cell count), `age_out_of_range_person_years`,
`occupation_unmatched`, `occupation_unmatched_person_years`, `clamped_ages` (bool).

Display-only expansions: `BenefitAssumption.to_frame()` → `Benefit, Age, Gender,
OccupationClass, RatePer1000` with `RatePer1000 = round(rate × gender_factor × occ_mult, 4)`
(**rounded to 4dp here only**, `:187`); `AssumptionModel.frame()` concatenates them;
`parameters()` → `Benefit, Parameter, Detail` rows (Age table / Out-of-range ages / Gender
factor `Female {g:g}, Male 1` / `Occupation: <occ>`).

**Drift / shocks / volatility / IP-recovery are *not* applied here.** Those lists live in
`metadata.assumptions.{drift,shocks,volatility,ip_recovery}` → `BundleStatus.controls`, and
`assumed_recovery_curves` → `BundleStatus.recovery_curves`
(`_bundle.py:260-277`). They are generator-side scenario inputs surfaced for provenance and
used by the recovery/assumption transforms (§B.6, §B.7), not multipliers on the expected rate.

### B.2 Exposure construction — `pipeline/helpers/_exposure_basis.py`

The bundle has **no exposure-years and no age column**; every denominator is derived here.
Method comment at `_exposure_basis.py:8-18`; `build_cells` at `:430-565`.

Step order inside `build_cells(exposure, benefit, study_start, study_end, dims=POLICY_DIMS)`:

1. **Required columns** — `PolicyID, DateOfBirth, PolicyIssueDate, PolicyExpiryDate, HAS_COLUMN[benefit]`;
   a missing one raises `KeyError`. `HAS_COLUMN = {Death:HasDeath, CI:HasCI, TPD:HasTPD, IP:HasIP}`,
   `LAPSE_COLUMN = {Death:DeathLapseDate, …, IP:IPLapseDate}` (`_schema.py:167-170`).
2. **Window** — `start = pd.Timestamp(study_start)`, `end = pd.Timestamp(study_end)`; if
   `end < start` they are **swapped** (`:470-471`). `years = arange(start.year, end.year+1)` (int16).
3. **Benefit attachment filter** — `attached = exposure[exposure[has_col].astype(bool)]`.
   Including unattached policies inflates person-years ≈20% and flattens every A/E toward 0.8
   (comment `:10-12`).
4. **In-force end** — `eff_expiry = np.fmin(PolicyExpiryDate, <benefit>LapseDate)` as
   `datetime64[D]`; `np.fmin` ignores `NaT`, so a never-lapsed policy falls back to its expiry
   (`:501-505`). `lapsed = lapse.notna()` (per policy: "the benefit lapsed inside the window").
5. **Per-year window clipped to the study period** (`_year_bounds`, `:419-427`):
   `year_start = max(Jan 1 of year, study_start)`, `year_end = min(Dec 31 of year, study_end)` —
   a narrowed window reduces exposure instead of always charging whole calendar years.
6. **Cell = policy × calendar year** (dense 2-D matrix, then sparse extract):
   ```python
   grid_start = np.maximum(issue_d,      year_starts[None, :])
   grid_end   = np.minimum(eff_expiry_d, year_ends[None, :])
   days       = (grid_end - grid_start).astype("timedelta64[D]").astype(float) + 1.0
   in_force   = np.isfinite(days) & (days > 0)
   person_years = np.where(in_force, days / 365.25, 0.0)      # DAYS_PER_YEAR = 365.25
   rows, cols = np.nonzero(in_force)                          # cell order = row-major by policy
   ```
   **Day-count convention: actual days, inclusive of both endpoints, over 365.25** (act/365.25).
   A `NaT` issue/expiry (or a NaT-propagated end) makes `days` `NaN` ⇒ that cell earns nothing.
7. **Attained age** — struck at the **calendar-year start**, not at the cell start (`:509-511, 527`):
   ```python
   cal_starts   = [np.datetime64(f"{y}-01-01") …]                        # datetime64[D]
   ages_at_year = (cal_starts[None,:] - dob_d).astype("timedelta64[D]").astype(float) // 365
   age          = ages_at_year[rows, cols].astype(np.int16)
   ```
   Floor division by **365** (not 365.25) ⇒ floor'd whole-year age as at 1 January.
8. **Cell lookup** — `lookup = full(n_attached * n_years, -1, int32)`;
   `lookup[rows*n_years + cols] = cell_position`. Claim→cell mapping uses the same flat index
   (`cell_positions`, `:270-308`); unresolved cells are `-1` and are **counted and reported**,
   never dropped silently.
9. **Dimension factorising** — per `dim` in `dims`:
   `attached[dim].astype("string").fillna("<Unmatched>").astype(str)` then
   `pd.factorize(series, sort=True)` ⇒ **levels sorted ascending**, codes int16 over *policies*.
   A dimension missing from exposure becomes all `"Unknown"` (logged).
10. Returns an **empty-but-well-formed grid** when nothing attaches the benefit (`:476-491`).

`PolicyYearCells` arrays and dtypes (`:52-105`): `study_years` int16; `year_idx` int8;
`policy_pos` int32; `age` int16; `person_years` float64; `policy_ids` object;
`dim_codes` dict[str→int16 per policy]; `dim_levels` dict[str→object]; `lookup` int32;
`lapsed` bool; `policy_issue / policy_lapse / policy_effective_expiry` `datetime64[D]` per
policy; `expected` float64 per cell (filled by `cells_for`); `assumption_note` dict.
Properties: `n_cells`, `n_years`, `total_person_years` (= `person_years.sum()`), `n_policies`,
`n_lapsed`, `has_expected` (`expected.size == n_cells and n_cells > 0`).

Grouping: `group(dims, counts)` (`:205-268`) builds a DataFrame of int codes + `PersonYears`,
`ClaimCount` (zeros when no counts) and `Cells` (=1 per cell), optional `ExpectedClaims`, then
`groupby(list(dims), observed=True, sort=True).agg(sum)` and maps codes back to labels. `Year`
and `Age` come back as **ints**, other dimensions as label strings. `dims` may be any of
`POLICY_DIMS` (`Gender, OccupationClass, SmokerStatus, State, DistributionChannel, PremiumType,
InsideSuper`) plus `CELL_DIMS = ("Year","Age","AgeBand")`. `AgeBand` codes live in **band
space** via `age_band()` (`:137-165`, memoised on the instance) — coding by distinct age then
relabeling duplicates every groupby row. Age banding (`_exposure.py:18-52`): width 5 from
`start_age=20`; `age ≥ 65` is folded into **"60-64"** (deliberate legacy; understates the tail
for Death and To-Age-65/70 periods); below 20 ⇒ `"Under 20"`; `NaN` ⇒ `"Unknown"`.
`price_by(cells, counts, dims)` (`:568-602`) = `cells.group(...)` or an empty frame with the
right columns when the grid is missing.

Claim allocation (`claim_counts`, `:310-348`): `basis="incurred"` counts **every** notified
claim; `basis="accepted"` first filters `ClaimOutcome == "Accepted"`. Cell year =
`ClaimOnsetDate.dt.year`. Frequency A/E must use `"incurred"` (the benchmark is pre-decline
calibrated). Missing `ClaimOnsetDate` ⇒ all claims reported unmatched. Aggregation uses
`np.add.at(counts, matched, 1)`.

**Second, benchmark-based expected side (`join_benchmark`, `:371-416`)** — kept for comparison,
not for the headline A/E:
```python
right = benchmark_long[benchmark_long.Age.between(18, 70)][[Gender, Year, Age, RatePer1000]]
out["_bench_age"] = out[age_col].clip(18, 70)          # CLIP, never drop
merge on [Gender, Year, _bench_age], how="left"
BenchmarkRatePer1000 = RatePer1000
BenchmarkAgeClipped  = (age != _bench_age)             # reported, not hidden
ExpectedClaims = PersonYears * BenchmarkRatePer1000.fillna(0.0) / 1000.0
```
`BENCHMARK_AGE_MIN=18`, `BENCHMARK_AGE_MAX=70`. When `benchmark_long` is None/empty:
`BenchmarkRatePer1000 = NaN`, `ExpectedClaims = NaN`, `BenchmarkAgeClipped = False`.

`summary(counts)` (`:350-368`) → the per-year spine `Benefit, StudyYear, InForcePolicies,
PersonYears, ClaimCount` (+ `ExpectedClaims` when priced); `Cells` is renamed
`InForcePolicies`.

`cells_for(bundle_dir, fingerprint, benefits, study_start, study_end)` (`:604-672`) is the
memoised entry point: builds each benefit's grid, then attaches
`cells.expected, cells.assumption_note = assumption.expected_claims(cells, benefit)` (§B.1) and
warns when `note["priced"]` is falsy. Cache key = `(bundle_dir, fingerprint, benefits,
study_start, study_end)`; grids are shared by reference and read-only afterwards.

### B.3 A/E step order — `transform_00_ae.py`

`compute(store)` (`:269-323`): bail out with 8 empty frames unless `bundle_meta["ready"]` and
`benefits_available` are truthy; build `cfg = AnalysisConfig.from_store(store, **kwargs)`; call
`_prepare(fingerprint, bundle_dir, benefits, cfg.view(CONFIG_DEPS), store)` inside a
try/except that **swallows any exception and returns empty frames** (logged). ⇒ **A bundle with
no Layer-B age table produces empty A/E frames**: `price_by` omits `ExpectedClaims` and
`_scored` raises `KeyError("ExpectedClaims")`.

Per benefit, in order (`:154-241`):

1. `counts, unmatched = cells.claim_counts(claims, cfg.numerator_basis)` — §B.2 basis semantics.
2. `ae_by_year` = `_scored(price_by(cells, counts, ("Year",)), ("Year",), cfg)` + `Benefit`.
3. For **each** `dim` in `rate_dimensions(benefit)`: `ae_by_factor` on `(dim,)`, and
   `ae_by_factor_year` on `(dim, "Year")` (with `dimension=label_for(dim)`, `level_col=dim`);
   the same factor×year frame sliced to `credibility_scores`.
4. `ae_spine` = `price_by(cells, counts, AE_SPINE)` where
   `AE_SPINE = ("Age","Gender","OccupationClass","Year")` — the **finest priced grain**;
   credibility and χ² are measured here so coarser views never average a ratio over cells of
   different exposure. `ClaimCount → Actual`; `AE = Actual/ExpectedClaims` where `> 0` else NaN,
   guarded by `np.errstate(divide="ignore", invalid="ignore")`.
5. `chi_squared_test` row from `chi_squared_from_counts(spine.Actual, spine.ExpectedClaims)`.
6. `ae_summary` row from spine totals (`observed`, `expected`, `person_years` sums) +
   `oe_table_with_ci([observed],[expected], confidence)`, `credibility_z([observed], threshold)`,
   `TargetOverAssumption = target/expected`, `ExperienceVsTarget = observed/target`.
7. `assumption_coverage` row from `cells.assumption_note`.
8. `_concat(parts, sort_by)` = `pd.concat(ignore_index=True)` then
   `sort_values(keys, ignore_index=True)` over the listed key columns.

`_scored(priced, dims, cfg)` adds, in this order (`:93-113`):
`AERatio, LowerCI, UpperCI` (concatenated from `oe_table_with_ci(ClaimCount, ExpectedClaims,
cfg.confidence_level)`), `Level` (`" | ".join` of the dim columns when >1 dim, else the single
dim as str; or `level_col`), `Dimension` (`" + ".join(label_for(d))` unless overridden),
`CredibilityZ`, `WeightedAE`, `MeetsMinCohort = PersonYears >= cfg.min_cohort_size`,
`ObservedRate`, `AssumptionRate`. **Suppression is a flag, not a deletion** — the row stays in
the frame; `compute` counts `~MeetsMinCohort` rows and records an audit note "row kept in the
frame, reported as suppressed" (`:310-322`).

### B.4 Byar CI, credibility, χ² — `pipeline/helpers/_scoring.py`

All three coerce inputs with `pd.to_numeric(..., errors="coerce")` → float64 arrays.

**A/E + Byar Poisson interval (`oe_table_with_ci`, `:26-76`)** — exact numpy:

```python
alpha = 1.0 - float(confidence)
z     = float(stats.norm.ppf(1.0 - alpha / 2.0))
usable = np.isfinite(obs) & np.isfinite(exp) & (exp > 0)
safe_exp = np.where(usable, exp, np.nan)
ratio    = np.where(usable, obs / safe_exp, np.nan)

with np.errstate(divide="ignore", invalid="ignore"):
    lower_term = np.where(
        obs > 0,
        obs * (1.0 - 1.0 / (9.0 * np.maximum(obs, 1e-9)) - z / (3.0 * np.sqrt(np.maximum(obs, 1e-9)))) ** 3,
        0.0,
    )
    upper_term = (obs + 1.0) * (
        1.0 - 1.0 / (9.0 * (obs + 1.0)) + z / (3.0 * np.sqrt(obs + 1.0))
    ) ** 3
return pd.DataFrame({"AERatio": ratio,
                     "LowerCI": np.where(usable, lower_term / safe_exp, np.nan),
                     "UpperCI": np.where(usable, upper_term / safe_exp, np.nan)})
```

That is **Byar's cube-root approximation with a normal quantile** (not the χ² exact form):
`Lower = O·(1 − 1/(9O) − z/(3√O))³ / E` for O>0 (and exactly 0 for O=0), and
`Upper = (O+1)·(1 − 1/(9(O+1)) + z/(3√(O+1)))³ / E` — the `(O+1)` form is deliberately defined
at zero claims so a 0-claim cell still gets an informative upper bound. `AERatio`, `LowerCI`
and `UpperCI` are **NaN whenever `Expected ≤ 0` or non-finite** (docstring `:6-9`: a 0/0 cell
must not read as A/E = 0.000, and a 0-claim cell must not have its upper bound zeroed away).

**Full credibility (`credibility_z`, `:79-100`)**: `Z = clip(counts / threshold, 0, 1)`, default
`threshold = 1082.41` = **(1.96/0.05)²** — full credibility to within 5% at 95%. The argument is
**claim counts, not policy-years**; feeding exposure-years against a count-based threshold is
explicitly named as the old units error (`:86-88`). A falsy `threshold` (0/None) falls back to
1082.41.

**Credibility-weighted A/E (`credibility_weighted_ae`, `:103-129`)**:
`WeightedAE = Z * (O/E) + (1 - Z)` (NaN where `E ≤ 0`; Z NaN-filled to 0) — an incredible cell
regresses to benchmark parity (A/E = 1) instead of chasing noise.

**χ² (`chi_squared_from_counts`, `:132-179`)**: keep only finite obs/exp with `exp > 0`;
`ChiSquared = round(((o-e)**2/e).sum(), 2)`, `dof = n_used - 1`,
`PValue = stats.chi2.sf(chi2, dof)` (**sf, not 1-cdf**, so a massive rejection reports 2e-58 and
not 0.0). `n_used < 2` ⇒ NaN `ChiSquared`/`PValue`, `DegreesOfFreedom = max(n_used-1, 0)`, and
`CellsUsed`/`CellsExcluded` still filled.

### B.5 Termination (lapse) logic — `transform_01_termination.py`

1. Grids from `cells_for(...)` (same cached grids as A/E ⇒ denominators cannot disagree).
2. `exposed = cells.group(["Year"])[["Year","PersonYears"]]`.
3. **Lapse events are window-filtered, not whole-of-book** (`:227-235`):
   `all_lapse = pd.DatetimeIndex(cells.policy_lapse)`;
   `in_window = notna & (lapse >= Timestamp(study_start)) & (lapse <= Timestamp(study_end))`
   (both bounds **inclusive** here). Crediting out-of-window lapses against one window year's
   exposure would report a rate several times too high (comment `:227-230`).
4. `counts = pd.Series(lapse_dates.year).value_counts()` → `Year, Lapses`.
5. `by_year`: left-merge counts onto exposed years, `Lapses.fillna(0).astype(int)`, then
   **`AnnualisedLapseRate = Lapses / PersonYears` where `PersonYears > 0` else NaN** (a *central*
   rate: lapses in year ÷ in-force person-years of that same year), and
   `MeetsMinCohort = PersonYears >= min_cohort_size`.
6. `InForceAtYearStart[y] = count(issue <= Jan-1(y)) & (eff_expiry >= Jan-1(y))` over attached
   policies (`:264-269`).
7. **Duration at lapse** = `(lapse_dates - issue_dates[lapsed]).asi8 / (86_400 × 365.25)` years
   — exact elapsed days over 365.25, not a month count. Banded by `pd.cut(..., right=False)`,
   `Lapses = size`, `MeanDurationYears = mean` rounded to **3dp**,
   `ShareOfLapsed = band size / total lapses in window`.
8. Per factor (`POLICY_DIMS`, skipped when the grid lacks it): exposure
   `cells.group([dim,"Year"])` (level × year) left-merged onto lapse event counts grouped by
   `(Level, Year)`; totals by `Level`. Rates use the same `_rate_frame` as step 5, so **a level's
   rate is that level's lapses over that level's own person-years**, never a share of the
   book-wide rate. `Dimension = label_for(dim)`.
9. `lapse_summary`: `LapseShare = lapses_in_window / policies_attached`,
   `MeanAnnualisedLapseRate = lapses_in_window / total_person_years`, `Median/MeanDurationAtLapseYears`
   via `np.nanmedian`/`np.nanmean`.
`compute` again returns 5 empty frames on any exception.

### B.6 IP recovery (termination) A/E — `transform_02_recovery.py`

Expected side is genuine here (unlike lapse). Source: `BundleStatus.recovery_curves["IP"]` =
`{diagnosis: [monthly recovery probability, ...]}` from
`assumptions.actuarial_assumptions.assumed_recovery_curves`. Constants:
`RECOVERED_LABEL = "Recovery/Return to Work"`, `MONTH_DAYS = 30` (**the generator's recovery
simulation treats a month as 30 days**), `DIAGNOSIS = "PrimaryDiagnosisCategory"`.

Monthly explosion (`_exposed_months`, `:106-180`), vectorised as claim × month matrix:

```python
durations = to_numeric(ClaimDurationMonths, errors="coerce").fillna(0).astype(int64)
onsets    = to_datetime(ClaimOnsetDate).to_numpy("datetime64[D]")
recovered = (TerminationReason == "Recovery/Return to Work")
usable    = (code >= 0) & (durations > 0) & (onsets < end64)     # unknown diagnosis ⇒ excluded
starts    = onset[:,None] + months[None,:] * 30 days             # month m starts at onset + m*30d
exposed   = (starts >= start64) & (starts < end64) & (durations[:,None] > months[None,:])
rate      = matrix[diag_code, min(col, width-1)]                 # NaN if curve shorter than col
events    = recovered & (durations - 1 == col)                   # the recovery lands in month d-1
```

* A claim with final duration `d` is exposed in months `0 … d-1`; **one recovery event in month
  `d-1`**.
* A month is exposed when it **starts on/after `study_start` and strictly before `study_end`**
  (exclusive end, matching the generator's termination analysis so a full-window result reproduces
  the bundle's own report exactly, `:121-125`).
* Curve width = `max(len(curve))`; ragged curves are padded with NaN ⇒ a claim beyond a diagnosis'
  curve length contributes NaN expected (summed away by `groupby.sum`, i.e. treated as 0).
* `ExperienceYear = year of the month start`, so the line shares the incidence year axis.
* `PersonYears = Cells / 12` — **disabled-claim years**, not policy-years.
* Claims missing `ClaimOnsetDate` raise (no `errors="coerce"` on the onset conversion) — the
  whole transform returns empty frames via `compute`'s try/except.

Policy attributes: `_claims_with_policy_attrs` maps the 7 `POLICY_DIMS` onto IP claims by
`PolicyID` (`exposure.drop_duplicates("PolicyID").set_index("PolicyID")`), then
`_attach_policy_dimensions` copies them onto the month rows by claim position — so the recovery
line offers the same 7 factors as incidence, plus `PrimaryDiagnosisCategory`.

Frame order in `_prepare`: `recovery_by_year` (dims `("ExperienceYear",)` → renamed `Year`,
`Dimension="Experience year"`), then per-dim `recovery_by_factor` and `(dim, ExperienceYear)`
`recovery_by_factor_year`; `recovery_summary` = ungrouped totals with `Level = "All durations"`.
`_scored` here is a **deliberate duplicate** of `transform_00_ae._scored` (transforms do not
import each other) with identical column semantics.

### B.7 Assumption tables — `transform_03_assumption.py`

Pure re-presentation of `status.assumption` + `status.recovery_curves`; **no config, no window
dependence** (`:9-11`: the window changes which cells are exposed, not the rates applied).
`Outside table ages` is emitted as **NaN when `default_rate is None`** (i.e. the benefit clamps)
rather than as a rate, which is how the UI shows "clamped".

## C. AnalysisConfig, DEFAULTS and CONFIG_DEPS

`pipeline/helpers/_cache.py`. Immutable frozen dataclass; the **only** typed carrier of sidebar
settings (before it, the sidebar was inert because transforms never dereferenced the kwargs).

### C.1 Fields and defaults (`:31-39`, `:104-110`)

| Field | `DEFAULTS` | dataclass default | Meaning | Coercion in `from_store` |
|---|---|---|---|---|
| `confidence_level` | **0.95** | 0.95 | two-sided level for the Byar limits | `validate_confidence_level` — float(), NaN→0.95, then **clamped to `CONFIDENCE_BOUNDS = (0.50, 0.999)`** (never raises) |
| `full_credibility_threshold` | **1082.41** | 1082.41 | claim count for Z = 1.0, = (1.96/0.05)² | `max(1.0, float(...))` |
| `scale_factor` | **1000** | 1000.0 | rate basis: `Observed/AssumptionRate = count / PersonYears × scale_factor`; `rate_unit = f"per {int(scale_factor):,}"` | `float(...)` |
| `min_cohort_size` | **30** | 30.0 | minimum **person-years** for a cell to be reported rather than suppressed | `float(...)` |
| `numerator_basis` | **"incurred"** | `"incurred"` | which claims count as events | must be in `NUMERATOR_BASES` else warn + forced `"incurred"` |
| `study_start` | **None** | `""` | ISO window start | `str(...)`; falls back to `bundle_meta["study_start"]` |
| `study_end` | **None** | `""` | ISO window end | same |

`from_store(store, **overrides)` resolution per field:
**override → store → `bundle_meta` → `DEFAULTS`**, treating `None` and `""` as absent
(`:163-167`). Any `TypeError/ValueError` in construction ⇒ log + a default config carrying only
the bundle's window.

### C.2 `NUMERATOR_BASES` semantics — every value (`:70-80`)

`NUMERATOR_BASES = ("incurred", "accepted")`;
`NUMERATOR_LABELS = {"incurred": "All notified claims", "accepted": "Accepted claims only"}`.

| Value | Filter in `PolicyYearCells.claim_counts` | Effect on A/E |
|---|---|---|
| `incurred` (default) | **no filter** — every notified claim, any `ClaimOutcome` (`Accepted`, `Declined`, `Withdrawn`, `Pending`) | The like-for-like basis: the industry benchmark / Layer-B assumption is calibrated to **pre-decline** claim counts. This is what every headline A/E uses. |
| `accepted` | `claims[claims["ClaimOutcome"] == "Accepted"]` (exact string match; skipped if the column is absent) | Measures accepted experience against an **unadjusted** benchmark, so it reads favourably by roughly the acceptance rate — "not by anything in the data" (`NUMERATOR_HELP`, `:75-80`). No re-scaling of the expected side is applied. |

The chosen value is echoed into the output as `NumeratorBasis` on `ae_summary` and
`chi_squared_test`, and `cfg.numerator_basis` is a `CONFIG_DEPS` entry of `transform_00_ae` only.

### C.3 `WINDOW_DEPS`, `view()` and `run_key`

`WINDOW_DEPS = ("study_start", "study_end")` — always added to every module's view because they
change the exposure denominator for everyone. `cfg.view(deps)` returns
`tuple(sorted((k, value) for k in set(deps) | set(WINDOW_DEPS)))` — hashable and directly usable
as a cache argument. `cfg.signature()` = `_hash(asdict(self))` (sha1 of
`json.dumps(..., sort_keys=True, default=str)`, first **16** hex chars).
`run_key(module_name, fingerprint, config_view)` =
`f"{module_name}|{fingerprint or 'no-fp'}|{_hash(dict(config_view))}"` (`:202-220`).
Loaders are keyed with an **empty** config view; transforms with their `CONFIG_DEPS` view.

### C.4 `CONFIG_DEPS` per transform

| Transform | `CONFIG_DEPS` | (+ implicit window) |
|---|---|---|
| `transform_00_ae` | `confidence_level, full_credibility_threshold, scale_factor, numerator_basis, min_cohort_size` | `study_start, study_end` |
| `transform_01_termination` | `min_cohort_size` | window |
| `transform_02_recovery` | `confidence_level, full_credibility_threshold, scale_factor, min_cohort_size` | window |
| `transform_03_assumption` | `()` — **none** | window only (cache guard) |
| `loader_00…03` | n/a (loaders keyed on `run_key(name, fingerprint, ())`) | n/a |

Movers of an unrelated slider therefore neither re-run nor re-key a module (`:15-17`).

### C.5 Recommended React analogue of this cache contract

Reproduce the *discipline*, not the SQLite. Keep it a pure function of
`(fingerprint, configView, scope, factor, METHOD_VERSION)` so a recomputation is only ever
triggered by a real input change:

```ts
const CONFIG_DEPS = {
  ae:            ["confidence_level","full_credibility_threshold","scale_factor","numerator_basis","min_cohort_size"],
  termination:   ["min_cohort_size"],
  recovery:      ["confidence_level","full_credibility_threshold","scale_factor","min_cohort_size"],
  assumption:    [],                    // whole-bundle constants
};
const WINDOW_DEPS = ["study_start","study_end"];
const key = (mod, cfg, fp) => `${mod}|${fp}|${hash(sortedView(cfg, [...CONFIG_DEPS[mod], ...WINDOW_DEPS]))}`;
```

Three rules worth importing verbatim: (1) the **exposure grid** is memoised once on
`(bundle, fingerprint, benefits, window)` and shared by every line, so denominators cannot
disagree between A/E, lapse and recovery; (2) the stats screen keys on the **whole** config plus
an explicit **`METHOD_VERSION` string you bump by hand** when a formula changes — a config-shaped
key can never notice an in-place method change, and that bug shipped once (`_engine.py:45-53`);
(3) loaders are keyed without config at all. A plain `useMemo` over that key per frame is enough;
the derived-frame store is an optimisation, never a correctness dependency ("a derived store that
cannot be opened must cost time and never correctness", `app.py:311-312`).

## D. Raw bundle fields consumed + sample data facts

### D.1 Raw fields the pipeline actually consumes

**`exposure.{parquet|csv}`** (snake_case, read in full — `read_frame` is called with no column
subset for exposure): `policy_id, date_of_birth, gender, occupation_class, smoker_status, state,
distribution_channel, premium_type, inside_super, policy_issue_date, policy_expiry_date,
death_sum_insured, ci_sum_insured, tpd_sum_insured, ip_monthly_benefit, has_death, has_ci,
has_tpd, has_ip, death_lapse_date, ci_lapse_date, tpd_lapse_date, ip_lapse_date`.

**`{death,ci,tpd,ip}_claims`** — shared: `claim_id, policy_id, claim_onset_date,
attained_age_at_onset, gender, occupation_class, claim_outcome, decline_reason,
primary_diagnosis_category, specific_diagnosis`. Per benefit: Death `death_sum_insured`;
CI `ci_sum_insured`; TPD `tpd_sum_insured, tpd_waiting_period, tpd_benefit_period,
tpd_definition`; IP `ip_monthly_benefit, ip_waiting_period, ip_benefit_period, is_recovered,
recovery_date, termination_reason, claim_duration_months, months_paid`.

**`benchmarks/<Benefit|benefit|BENEFIT>`** — `Age, Gender, <PREFIX>_<year>… , <PREFIX>` (bare
column = all-year mean → `RatePer1000Mean`).

**`metadata.json`** paths dereferenced by the pipeline:

| JSON path | consumed by |
|---|---|
| `seed`, `fingerprint` | `BundleStatus`, every cache/run key |
| `assumptions.study_start`, `study_end` | window defaults (`_as_date`, ISO first 10 chars) |
| `assumptions.n_policies` | `BundleStatus.n_policies` |
| `assumptions.targets` | `ae_summary.ClaimTarget` / `TargetOverAssumption` |
| `assumptions.expected_basis` | disclosure string |
| `assumptions.{drift,shocks,volatility,ip_recovery}` | `BundleStatus.controls` (list-cast) |
| `assumptions.actuarial_assumptions.{expected_incidence_age_tables, expected_incidence_default_rates, gender_factors, occupation_multipliers, calibrate_to_target}` | `AssumptionModel` |
| `assumptions.actuarial_assumptions.assumed_recovery_curves` | `BundleStatus.recovery_curves` → recovery A/E + `assumption_recovery` |

Not read by the pipeline: `assumptions.{lapse, base_rates}` (generator inputs), the whole
`mixed_signals.yaml`, and `scenario_notes.json` (§A.3).

### D.2 Sample-bundle facts (measured, `data/sample_react/`)

Produced by `scripts/export_react_sample.py --keep 0.16` from
`data/mixed_signals_d1v1s1r1_20260921_173756`; **CSV-only**, so `BundleStatus.row_counts`
values are all `None` (footer counts are parquet-only). Measured with the project venv
(**pandas 3.0.6**, so string columns report dtype `str`, not `object`).

`exposure.csv` — **39,622 rows × 23 cols**, 1 row per policy:

| column | dtype | nulls | notes |
|---|---|---|---|
| `policy_id` | str | 0 | e.g. `POL-081709` |
| `date_of_birth` | str (`YYYY-MM-DD`) | 0 | 1959-01-01 … 2006-12-29 |
| `gender` | str | 0 | `Female`, `Male` |
| `occupation_class` | str | 0 | Heavy Manual, Professional, White Collar, Blue Collar, Homemaker, Light Manual, Hazardous (7) |
| `smoker_status` | str | 0 | Non-Smoker, Smoker, Ex-Smoker |
| `state` | str | 0 | AU states/territories (WA, SA, VIC, QLD, NSW, ACT, TAS, NT) |
| `distribution_channel` | str | 0 | Retail Advised, Super Default, Super Voluntary, Direct |
| `premium_type` | str | 0 | `Level`, `Stepped` |
| `inside_super` | **bool** | 0 | CSV holds true/false, so `_coerce_bool` is a no-op here |
| `death_sum_insured` `ci_sum_insured` `tpd_sum_insured` | float64 | 0 | Death 0 … 5,000,000 ($) |
| `ip_monthly_benefit` | float64 | 0 | 0 … 18,750 ($/month) |
| `has_death` `has_ci` `has_tpd` `has_ip` | **bool** | 0 | attached: 33,668 / 25,823 / 29,660 / 23,726 |
| `policy_issue_date` | str | 0 | 2010-01-01 … 2024-12-31 |
| `policy_expiry_date` | str | 0 | 2011-03-04 … 2074-08-22 |
| `death_lapse_date` `ci_lapse_date` `tpd_lapse_date` `ip_lapse_date` | str, blank = never lapsed | 31,845 / 32,256 / 30,303 / 30,669 | lapse span 2015-01-31 … 2024-12-31 |

`death_claims.csv` — **852 rows × 9 cols**, 1 row per claim: `claim_id` str, `policy_id` str,
`claim_onset_date` str (2015-01-02 … 2024-12-24), `attained_age_at_onset` **int64** (19 … 65),
`gender` str, `occupation_class` str, `claim_outcome` str
(`Accepted` 808, `Pending` 23, `Declined` 21), `death_sum_insured` float64 (min 109,026.39,
median 489,875.21, max 4,529,706.19), `decline_reason` str with **831 nulls** (populated only
for declined claims). Other claims files: CI **1,916** rows × 11 cols, TPD **1,302** × 14,
IP **2,724** × 18. IP facts: `termination_reason` ∈ {`Recovery/Return to Work` 2,213,
`Reached Maximum Benefit` 511}; `is_recovered` True 2,213 / False 511; `recovery_date` null on
the 511 non-recovered; `claim_duration_months` min 1, median 6, max 360; `months_paid` ≤ 360;
outcomes Accepted 2,436 / Declined 146 / Withdrawn 90 / Pending 52; 6 diagnosis categories
(Mental Health 938, Musculoskeletal 675, Cancer 323, Other 281, Injury/Accident 279,
Cardiovascular 228).

`benchmarks/Death.csv` — 106 rows (53 ages 18–70 × 2 genders) × 13 cols: `Age, Gender,
DeathMortalityRatePer1000_2015 … _2024, DeathMortalityRatePer1000` (bare = all-year mean).

`metadata.json` facts: `seed` 42, `fingerprint` `eb4122913c2c5339-reactsample`,
`assumptions.study_start` **2015-01-01**, `study_end` **2024-12-31**, `expected_basis`
`investigation`, `calibrate_to_target` **false**. Gender factors (Female multiplier):
Death 0.77, CI 0.9, TPD 0.85, IP 0.95. Default out-of-range rates: **Death none (clamped)**,
CI 8.995955398929281, TPD 2.206701480150921, IP 12.52058347787849 per 1,000. Age tables:
Death ages 18→80 (13 points), CI/TPD/IP 18→70 (11 points). Occupation multipliers per benefit
(Death): Professional 0.6, White Collar 1.0, Light Manual 1.3, Blue Collar 1.6, Heavy Manual 2.2,
Hazardous 3.5, Homemaker 0.9. Controls: one TPD drift (`slope_per_year` 0.1 over the whole
window), one IP shock (`ip_2020_2022`, factor 1.5), one CI volatility (`sigma` 0.2), one IP
recovery factor (Mental Health 0.7). `assumed_recovery_curves` = `{IP: {6 diagnoses × 360
monthly probabilities}}` (e.g. Injury/Accident starts 0.22 decaying to a 0.008 floor).

⚠️ **Sample metadata trap:** `export_react_sample.py` rewrites the **top-level**
`meta["n_policies"]` (39,622) and `meta["targets"]`, but the pipeline reads
`assumptions.n_policies` (**250,000**) and `assumptions.targets` (**un-scaled**: Death 5,000,
CI 12,000, TPD 8,000, IP 17,250). So `BundleStatus.n_policies`, `targets`, `ClaimTarget` and
`TargetOverAssumption` on the sample describe the **full** book while the frames hold a 16%
sample. React port: mirror this rather than "fixing" it, or scale both places consistently.

## E. Numeric gotchas

### E.1 Rounding — the pricing path never rounds

Verified by grep: the only `round()` in the whole read path is **display-only**:
`_assumption.py:187` `RatePer1000 = round(rate*gender*occ, 4)` (assumption display frame
only), `transform_01_termination.py:72` `MeanDurationYears.round(3)`,
`_scoring.py:169` `ChiSquared = round(chi2, 2)`, `_engine.py` `alpha=round(alpha, 6)` /
`alpha_used = round(alpha, 6)`. **Expected claims, `PersonYears`, `AERatio`, CI limits,
credibility and rates are full IEEE-754 double.** Consequences for the port:
* never compute an A/E from rounded display values, and never re-round then re-divide;
* `_schema.py` `RatePer1000Mean` is unrounded; `benchmark_long` rates are as-written in the CSV;
* `react_port/sample/bundle.json` (via `export_react_sample.compact`) **is** pre-rounded to 4dp
  for floats, with dates as int `YYYYMMDD` and enums as dictionary codes — full-precision formulas
  apply to the CSV/parquet frames, not to that JSON.
* UI formatting helpers: `_schema._num` uses `%.4g` below 1000 and `,.0f` at/above it, NaN →
  `"nan"`, bool → `"true"/"false"`; `_audit_census._fmt` uses `,.0f` / `,.1f` / `,.3f`.

### E.2 Date conventions

| Rule | Value | Source |
|---|---|---|
| Person-years | actual days **inclusive** (`+1.0`) ÷ **365.25** | `_exposure_basis.py:499` |
| Attained age | whole years at **1 Jan of the study year**, `(days) // 365` (not 365.25) | `:509-511, 527` |
| Calendar cell | `[max(Jan-1, study_start), min(Dec-31, study_end)]` | `_year_bounds` |
| Lapse window filter | `>= study_start` **and** `<= study_end`, both inclusive | `transform_01:234` |
| Recovery month exposure | month start `>= study_start` and **`< study_end`** (exclusive) | `transform_02:148` |
| Recovery month length | **30 days**, not a calendar month | `MONTH_DAYS = 30` |
| Duration at lapse | `asi8 / (86_400 × 365.25)` years (exact elapsed days) | `transform_01:242` |
| metadata dates | `date.fromisoformat(str(v)[:10])`, else the 2015/2024 defaults + a warning | `_bundle._as_date` |
| Time zones | **none anywhere.** `pd.to_datetime(errors="coerce")` on `YYYY-MM-DD` gives naive midnight; nothing is tz-localised or converted. Audit stamps use local `datetime.now()` | whole pipeline |

**React port: parse dates as calendar Y/M/D integers (or naive local dates), never `new Date()`
with a UTC parse** — a UTC shift moves the inclusive end-day, hence the whole final-year exposure.

### E.3 Null / drop rules

* `_coerce_bool` → unknown/blank ⇒ **False**; `InsideSuper` unrecognised ⇒ `"No"`.
* Grid dimension null ⇒ `"<Unmatched>"`; a dimension **column absent** ⇒ every cell gets
  `"Unknown"` (two different sentinels — do not collapse them).
* `NaT` issue/expiry ⇒ cell not in force (no exposure). `NaT` **DateOfBirth** still earns
  exposure but its age array comes out `NaN` and `astype(int16)` yields **0** (measured: timedelta
  `-9.22e18` days → `//365` → `-2.53e16` → int16 `0`, with a RuntimeWarning) — so a null-DOB policy
  is priced at the **bottom of the age table**. Reproduce with an explicit "unknown age" choice.
* Claims with no `ClaimOnsetDate` ⇒ not counted, reported as `UnmatchedClaims`; claims whose
  `(PolicyID, year)` has no in-force cell ⇒ `cell_positions` returns `-1`, counted as unmatched.
* Merges are `left` then `Lapses.fillna(0).astype(int)` / `ClaimCount` zeros; benchmark join
  `BenchmarkRatePer1000.fillna(0.0)` ⇒ a benchmark-missing cell contributes **0 expected**, which
  then fails the `exp > 0` test and yields NaN A/E rather than ∞.
* `PersonYears == 0` is replaced by NaN before the rate division (`transform_00_ae:110`).
* Recovery: `ClaimDurationMonths` non-numeric → 0 → claim excluded; unknown diagnosis → code −1 →
  excluded; a ragged curve past its length gives NaN expected (summed as 0 by groupby).
* `ip_claims.recovery_date` is null for exactly the non-recovered claims (511 of 2,724 in the
  sample); recovery is decided by `TerminationReason`, **not** by `IsRecovered`/`RecoveryDate`.

### E.4 Float accumulation & evaluation order

* Cell order is `np.nonzero(in_force)` over a `[policy × year]` matrix ⇒ **row-major by attached
  policy**, and every `sum()` (`total_person_years`, `ExpectedClaims`, spine totals) accumulates in
  that order. Reproducing figures bit-for-bit requires the same order and the same multiplication
  order: `base * gender_factor * occ_factor / 1000.0 * person_years`.
* Counts use `np.add.at` on int64 — exact.
* `groupby(...).sum()` over float64 is order-dependent; expect ~1e-12 differences if the React
  grid enumerates cells in a different order. Compare with a tolerance, or adopt the identical
  ordering.
* `np.interp` (assumption rates) clamps outside the knot range; the CI/TPD/IP default-rate branch
  is applied **after** interpolation with `np.where`, so an inside age never sees the default.

### E.5 Sort orders and tie-breaks

* Output frames: `pd.concat` then `sort_values(keys, ignore_index=True)` with default (non-stable
  quicksort) — **ties keep encounter order only by luck**; the key columns are always
  `(Benefit, Dimension, Level[, Year])` or `(Benefit, Year)`.
* Encounter order before sorting: `BENEFITS` order → within a benefit: by_year, then one entry per
  factor in `rate_dimensions(benefit)` order (Gender, OccupationClass, SmokerStatus, State,
  DistributionChannel, PremiumType, InsideSuper), then spine/χ²/coverage.
* `pd.factorize(..., sort=True)` ⇒ level ordering is **byte-wise ascending** over the string labels
  (fill `"<Unmatched>"` first). `groupby(sort=True)` mirrors that.
* Explicit orders: duration bands by `DURATION_LABELS` index; `order_benefit` = `BENEFITS` then
  any extras sorted (so "IP Termination" lands after IP, never NaN-dropped); recovery diagnoses
  `sorted()`; occupations `sorted()`; `benchmark_long` keeps CSV row order with a `Year` appended.
* Because `Level` is a **string** in the sorted keys, `"<1 yr"` sorts before `"1-2 yrs"`
  lexicographically, and `"60-64"` before `"Under 20"` — do not expect numeric band order.

### E.6 `scale_factor` denominator differs between lines

`ObservedRate = ClaimCount / PersonYears × scale_factor` is applied identically in both
`_scored`s, but **`PersonYears` means different things**: policy-years on the four incidence
lines vs **disabled claim-years (`Cells / 12`)** on `IP Termination`. Measured on the sample:
incidence ObservedRate ≈ 4.94–25.75 per 1,000 while the recovery line reads **1265.82 / 1492.08**
per 1,000 — same unit string `"per 1,000"` (`cfg.rate_unit`), different population. Never chart
the two rate columns on one axis; compare the **A/E ratio**, which is denominator-free.

## F. Frames consumed by the statistical screen

`pipeline/insights/stats/_engine.py` + `_schema.StatContext` (`_schema.py:512-650`). Detectors
never touch the store: they get frames through `StatContext` accessors, so a renamed store key
breaks one accessor instead of twelve detectors.

`StatContext` fields: `store` (the whole data_store dict), `cfg` (`AnalysisConfig`), `scope`
(line key: `Death|CI|TPD|IP|IP Termination|All`), `factor` (`"No factor"` or a
`POLICY_FACTOR_LABELS`/`Diagnosis` label), `fingerprint`, plus engine-filled `dispersion`
(`line -> LineDispersion`) and lazily-filled `calibration`. Convenience properties:
`ctx.confidence = cfg.confidence_level`, `ctx.min_cohort = cfg.min_cohort_size`,
`ctx.is_split = factor != FACTOR_NONE`, `ctx.is_all_measures = scope == "All"`,
`phi_for(line)`, `null_floors(line, test, years, observed, expected, alpha)`,
`line_path(line)`.

| Accessor | Underlying store keys | Exact columns the screen requires |
|---|---|---|
| `ctx.summary()` → `summary_for(store, scope)` | `ae_summary` + `recovery_summary`, merged and given a `Measure` column | `Measure, Benefit, ClaimCount, ExpectedClaims, AERatio, LowerCI, UpperCI, PersonYears, CredibilityZ, WeightedAE, MeetsMinCohort` |
| `ctx.by_year()` → `by_year_for` | `ae_by_year` + `recovery_by_year` | `Benefit, Year(int), ClaimCount, ExpectedClaims, PersonYears, AERatio, LowerCI, UpperCI, Level, Dimension, CredibilityZ, MeetsMinCohort` |
| `ctx.by_factor()` → `by_factor_for` then `frame["Dimension"] == factor` when split | `ae_by_factor` + `recovery_by_factor` | `Benefit, Dimension, Level, ClaimCount, ExpectedClaims, AERatio, PersonYears, CredibilityZ` |
| `ctx.by_factor_year()` → `by_factor_year_for` (same `Dimension` filter) | `ae_by_factor_year` + `recovery_by_factor_year` | as `by_factor` plus `Year` |
| `ctx.line_path(line)` | via `by_year()` | filters `Benefit == line`, **sorts by `Year`**, returns `(years[int], claims[float], expected[float])` with `ClaimCount`/`ExpectedClaims` **NaN-filled to 0.0** |
| `ctx.frame(key)` | `chi_squared_test` (d50_hypothesis), `assumption_coverage` (dA0_coverage), `recovery_summary` / `recovery_by_year` / `recovery_by_factor` (d80_recovery), `lapse_summary` / `lapse_by_year` / `lapse_by_duration` (d90_lapse) | as produced in §A.6–A.8; non-DataFrames are replaced by empty frames |

Detector → input map (discovery = glob `d*.py` in the folder, `detect(ctx)` per file; `d90_lapse`
is **skipped unless `show_lapse()`**): `level` = `by_year`+`summary`+`line_path`; `trend` =
`by_year`; `shape` = `by_year`; `changepoint` = `by_year`; `factor_outlier` = `by_factor`+`summary`;
`evidence` = `by_factor`+`summary`; `hypothesis` = `chi_squared_test`; `period_shift` = `by_year`;
`concentration` = `by_factor`; `recovery` = the three recovery frames; `lapse` = the three lapse
frames; `coverage` = `assumption_coverage`+`summary`. Detectors also read `MeetsMinCohort`
(`/min_cohort`) and divide deviances by the shared over-dispersion `phi_for(line)`.

Engine contract worth porting: `run_all` **never raises** (per-detector `try`, failures land in
`detector_errors`); dispersion is measured **once** (`by_line(ctx)`) and shared; ownership folding
then materiality gating run after all detectors; `report_key` =
`run_key("stat_screen", fingerprint, cfg.view(all DEFAULTS keys) + ((scope, factor),
("method_version", METHOD_VERSION)))` with `METHOD_VERSION =
"2026-11-pockets-conditioned-on-line"`.

## G. Coverage gaps / not covered

**Covered beyond the listed reading order (needed to answer B/C/F):** `pipeline/helpers/_scoring.py`
(Byar / credibility / χ² live there, not in the transforms), `pipeline/insights/stats/_schema.py`
`StatContext`, the loader/transform runner in `app.py:215-268`, `scripts/export_react_sample.py`
(where `data/sample_react` and `bundle.json` come from), and a live end-to-end run of the pipeline
on the sample bundle for §A.11.

**Not covered — read them before porting those surfaces:**

| Area | File(s) | Why it matters |
|---|---|---|
| Statistical detector internals | `pipeline/insights/stats/_stats.py` (`alpha_for`), `_dispersion.py` (φ estimate), `_calibration.py` (null floors), `_materiality.py` (`MIN_POCKET_CLAIMS`, `MIN_POCKET_SHARE`, `MIN_MOVEMENT_CLAIMS`, `TOLERANCES`, `WATCH_LINE_BUDGET`), `_ownership.py`, `_cellshape.py`, `_pockets.py`, `_shapes.py`, each `d*.py` | §F lists their **inputs** only. Every p-value, φ, gate and fold is unported. |
| Memo/cache plumbing | `_memo.py`, `insights/_derived.py` (SQLite derived store), `_audit_census.py` | cache invalidation + the audit-trail strings, not the numbers |
| Config resolution | `pipeline/helpers/_config.py` (`bundle_dir`, `search_roots`, `looks_like_bundle`, `show_lapse`), `config.toml` | only `DASHBOARD_BUNDLE_DIR` was exercised |
| UI layer | `app.py` sidebar widgets, `pipeline/slides/**`, `pipeline/charts.py`, `_i18n.py` | display only, but `rate_unit`, labels and formatting live there |
| Other helpers referenced but unread | `_cells.py`, `_claims.py`, `_counting.py`, `_experience.py`, `_outliers.py`, `_data_source.py`, `_date_inputs.py`, `_insight_frames.py` | may consume/reshape the same frames |
| Parquet read path | `read_frame(parquet)`, `_parquet_rows` | the sample is **CSV-only**, so `row_counts` were never exercised and parquet type fidelity is untested |
| React envelope | `react_port/sample/bundle.json` consumer code | §D notes its 4dp rounding and int-date encoding; the loader side is a separate port task |

**Ambiguity resolved:** "calibration" appears twice in this codebase with different meanings —
`AssumptionModel.calibrate_to_target` (Layer-B flag, **recorded but never applied to a rate**) and
the stats screen's **null-floor calibration** (`ctx.calibration`, out of scope here). §B.1 is about
the former.

**Known source defects worth not reproducing blindly:** `load_bundle`'s docstring promises a
`bundle_study` key it never writes (§A.1); `_schema.py:41-45` claims the band edges are "kept
identical" to `_exposure.create_age_bands` when they are two different grids (5-year bands from 20
with a 65+ fold vs. the 0–19/20s/30s/… labels) — the exposure grid uses **`create_age_bands`**, the
band edges apply to **amounts**.
