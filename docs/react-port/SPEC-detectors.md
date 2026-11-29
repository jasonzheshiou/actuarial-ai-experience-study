# SPEC-detectors — statistical screen detectors → JavaScript

Companion to [SPEC-core.md](./SPEC-core.md). **Read SPEC-core §A (frames), §B.4 (Byar CI,
credibility, χ²) and §F (which frames/columns each detector consumes) first.** This document
does **not** repeat them; where it says "see SPEC-core §F" that table is authoritative for
frame names and required columns.

Scope: `pipeline/insights/stats/**` (engine, helpers, all `d*.py` detectors) plus the rendering
contract in `pipeline/slides/slide_05_statistical_screen/**`, the material-findings pack rule
used by slide 06, and `pipeline/helpers/_measure.py` scope/factor plumbing.

---

## 0. Reading map

| Want | Go to |
|---|---|
| What the engine does, in what order, and what a finding looks like | §A |
| One detector's maths, thresholds and edge cases | §B.1–§B.12 |
| Shared tests (`one_sample_test`, Mann–Kendall, Theil–Sen, Gini, deviance) | §B.0 |
| Multiplicity / BH / null floors / α | §C |
| "Is it worth acting on" gating and severity | §D |
| Dispersion φ, ownership folds, cell shape, pockets, shape classifiers | §E |
| What the user actually sees per finding type | §F |
| scipy → JS mapping and pandas behaviours to imitate | §G |

Source files this spec was written against (all read in full):

```
pipeline/insights/stats/{__init__,_engine,_schema,_stats,_dispersion,_calibration,
                          _materiality,_ownership,_cellshape,_pockets,_shapes}.py
pipeline/insights/stats/{d00_level,d10_trend,d15_shape,d20_changepoint,d30_factor_outlier,
                         d40_evidence,d50_hypothesis,d60_period_shift,d70_concentration,
                         d80_recovery,d90_lapse,dA0_coverage}.py
pipeline/slides/slide_05_statistical_screen/{__init__,_trigger,_format,_render_findings,
                                             _render_evidence,_render_tables}.py
pipeline/helpers/{_measure,_benefit,_cache,_scoring}.py
pipeline/slides/slide_06_llm_recommendations/_runner.py   (findings-pack scope rule)
```

Note on file naming: there is **no** `pipeline/slides/slide_05_screen.py` and **no**
`pipeline/insights/llm/recommendations.py` in this repo. The screen is the package
`pipeline/slides/slide_05_statistical_screen/` and the LLM findings pack is assembled in
`pipeline/slides/slide_06_llm_recommendations/` from `StatReport.for_prompt(scope)` — see §F.6.

---

## A. Engine contract

### A.1 Discovery and run order

`_engine.py`. Detector discovery is a **filesystem glob**, not a registry:

1. `sorted(Path(dir).glob("d*.py"))` — filenames only, byte-wise ascending.
2. Skip any stem starting with `_`.
3. Skip a stem starting with `d90_lapse` while `show_lapse()` is `False`.
   `show_lapse()` = `pipeline.helpers._config.show_lapse()`, and **any exception → `False`**
   (`_engine.py:56-62`). An unreadable config must not empty the screen.
4. Import failure ⇒ a `_Broken` placeholder is kept: `DETECTOR_ID = stem`, and its `detect()`
   raises `RuntimeError(import_error_message)` so the failure shows up in `detector_errors`
   instead of silently vanishing.

Sorted run order (and therefore the order findings are appended):

`d00_level, d10_trend, d15_shape, d20_changepoint, d30_factor_outlier, d40_evidence,
d50_hypothesis, d60_period_shift, d70_concentration, d80_recovery, [d90_lapse], dA0_coverage`
— `dA0` sorts **last** because `A` (0x41) > `9` (0x39).

`detector_id = module.DETECTOR_ID` else the module name's last dotted segment.
`only=[ids]` restricts the loop (tests / partial refresh); a module with no `detect`
records `errors[id] = "no detect() function"` and is **not** added to `detector_run`.

`run_all(ctx, only=None)` order of operations — **never raises**:

```python
alpha      = alpha_for(ctx.cfg.confidence_level)     # guarded, see §B.0
confidence = 1.0 - alpha
dispersions = by_line(ctx)                          # measured ONCE for the whole run
active = replace(ctx, dispersion=dispersions, calibration={}) if dispersions else replace(ctx, calibration={})
for module in detectors():
    ... produced = func(active) or []
    _annotate(produced, module, alpha)              # stamp what_it_tests / kind / alpha_used
    findings += produced; ran.append(id)
    errors[id] = f"{type(exc).__name__}: {exc}"     # on exception; run continues
    timings[id] = round((perf_counter()-began)*1000.0, 2)   # ms, per detector

folds, disagreements = apply_ownership(findings)    # fold duplicates FIRST
# per-line totals for the materiality gate, from ctx.line_path():
for line in {str(f.measure) for f in findings if f.measure}:
    _, claims, expected = ctx.line_path(line)       # exception → line skipped, not gateable
    line_expected[line] = float(sum(expected)) if len(expected) else 0.0
    line_claims[line]   = float(sum(claims))   if len(claims)   else 0.0
verdicts = apply_gates(findings, alpha=alpha, line_expected=..., line_claims=...)
```

Key consequences to reproduce: **dispersion is measured once and shared**; **ownership folding
happens before materiality weighing** (four probes of one event would otherwise each earn a
claim); `calibration` starts **empty** on the run and is filled lazily by detectors via
`ctx.null_floors(...)` (§C.3), then copied into the report sorted by key.

`_annotate` (`_engine.py:222-237`) — apply per finding, in this order:

* `finding.what_it_tests ||= module.WHAT_IT_TESTS` (only if the finding left it empty);
* `finding.kind` ∉ `("test","descriptive","caveat")` ⇒ forced to `"test"`;
* `finding.statistics.setdefault("alpha_used", round(alpha, 6))` — a detector that already set
  `alpha_used` keeps its own value.

`detect_keys()` returns `detector_id -> tuple(module.CONFIG_DEPS)`; it exists for the settings
panel. `report_key` does **not** use it (see §A.4).

### A.2 `StatContext` — inputs, units, and scope/factor plumbing

`@dataclass(frozen=True)` (`_schema.py:511-649`):

| Field | Type | Notes |
|---|---|---|
| `store` | dict | the whole `data_store`; only read through `frame()`/accessors |
| `cfg` | `AnalysisConfig` | see SPEC-core §C.1 |
| `scope` | str | line key: `"All"` \| `"Death"` \| `"CI"` \| `"TPD"` \| `"IP"` \| `"IP Termination"` |
| `factor` | str | `"No factor"` (`FACTOR_NONE`) or a `POLICY_FACTOR_LABELS` entry / `"Diagnosis"` |
| `fingerprint` | str = `""` | bundle fingerprint |
| `dispersion` | dict `line -> LineDispersion` = `{}` | filled by the engine; empty ⇒ measure on demand |
| `calibration` | dict `"line|test" -> NullCalibration` = `{}` | mutable on purpose, shared with the leave-one-out pass |

Derived properties: `confidence = float(cfg.confidence_level)`, `min_cohort =
float(cfg.min_cohort_size)` (**person-years**), `is_split = factor != "No factor"`,
`is_all_measures = scope == "All"`.

Accessors (`_measure.py:161-236`), all of which return a **new concatenated frame**:

* `_merge(store, incidence_key, recovery_key, scope)`:
  * if `scope != "IP Termination"`: take the incidence frame, add `Measure`
    (= `Benefit.astype(str).map(LABELS)`), and if `scope != "All"` filter
    `Benefit.astype(str) == scope`;
  * if `scope in ("All", "IP Termination")`: append the recovery frame (also `Measure`-tagged);
  * `pd.concat(parts, ignore_index=True)`; empty parts ⇒ empty DataFrame.
* `summary()` = `_merge(ae_summary, recovery_summary)`; `by_year()` = `_merge(ae_by_year,
  recovery_by_year)`; `by_factor()` = `_merge(ae_by_factor, recovery_by_factor)`;
  `by_factor_year()` = `_merge(ae_by_factor_year, recovery_by_factor_year)`.
* `by_factor()` / `by_factor_year()` additionally apply `frame[frame["Dimension"] == factor]`
  when `is_split`. **Exact string equality on `Dimension`**, no normalisation.
* `line_path(line)` → `(years[int], claims[float], expected[float])`: filters `by_year()` on
  `Benefit.astype(str) == str(line)`, **sorts by `Year` ascending**, and **fills `ClaimCount`
  and `ExpectedClaims` NaN → `0.0`**. Returns `([], [], [])` when the frame is empty, has no
  `Benefit`, or the line has no rows.
* `frame(key)` = `store[key]` if it is a DataFrame else an empty DataFrame. Keys used:
  `chi_squared_test`, `assumption_coverage`, `recovery_summary|recovery_by_year|recovery_by_factor`,
  `lapse_summary|lapse_by_year|lapse_by_duration`.
* `phi_for(line)` = `float(dispersion_for(line).phi)`, where `dispersion_for` falls back to
  `_dispersion.for_line(ctx, line)` when the engine's dict has no entry.
* `null_floors(line, test, *, years, observed, expected, alpha)` → `_calibration.for_test(ctx,
  line, test, years=…, observed=…, expected=…, phi=phi_for(line), alpha=alpha)`.
* `covers(measure)` — **whole-bundle detectors must call it** (`_schema.py:625-641`):
  `True` when `scope == "All"`; else a measure of `"IP Termination"` is covered only when
  `scope == "IP Termination"`; else `str(measure) == scope`.

Column/unit contract per detector input is **SPEC-core §F**; do not re-derive it. Units worth
restating because detectors divide by them: `PersonYears` is policy-years on the four incidence
lines but **disabled claim-years on `IP Termination`** (SPEC-core §E.6), so `FindingSize
.exposure_unit` is set to `"policy-years"` normally and `"claim-years"` on the recovery line.
`ClaimCount` / `ExpectedClaims` are raw claim counts (not rates); `AERatio`, `LowerCI`,
`UpperCI` are dimensionless A/E ratios; `Year` is an int.

### A.3 Test count, α and the banner math

* `alpha = 1.0 - validate_confidence_level(cfg.confidence_level)` — clamped to
  **`CONFIDENCE_BOUNDS = (0.50, 0.999)`**, NaN/unparseable → `0.95` (SPEC-core §C.1). The
  engine stores `alpha = round(alpha, 6)` and `confidence_level = round(confidence, 6)`.
* **`report.tests_run = sum(max(1, int(f.tests_run or 1)) for f in findings)`** — every
  finding contributes at least 1, `None`/`0` become 1. It counts *hypothesis tests attempted*,
  including tests that came back inside noise (`found=False`), because "a test that found
  nothing is evidence that someone looked".
* `StatReport.expected_by_chance` = `round(tests_run * alpha, 1)` (0.0 when `tests_run` is 0).
  This is the figure in the banner: N tests at α ⇒ the count a null book would produce.
* Per-detector `CONFIG_DEPS` are declared but not used for keying (§A.4).
* The severity split inside findings uses `material_level(alpha) = alpha / 10.0` (§B.0).

### A.4 Run key and caching

```python
report_key(ctx, deps=None) = run_key("stat_screen", ctx.fingerprint or None,
    cfg.view(tuple(DEFAULTS.keys()) if deps is None else tuple(deps))
    + ((ctx.scope, ctx.factor), ("method_version", METHOD_VERSION)))
```

`METHOD_VERSION = "2026-11-pockets-conditioned-on-line"` (`_engine.py:53`) — bump by hand
whenever a method change moves findings. The key deliberately carries **all** `DEFAULTS` keys
(the historical bug: `deps=()` carried only the study window, so moving `confidence_level` left
a stale report looking fresh). `run_key(module, fp, view)` and `cfg.view()` are in SPEC-core §C.3.
JS analogue: `stat_screen|${fingerprint||'no-fp'}|sha1([...sortedConfigView, [scope, factor],
["method_version", METHOD_VERSION]])` — see SPEC-core §C.5.

### A.5 Result schema (finding + report)

`StatFinding` (`_schema.py:172-282`) — exact field list, JSON keys identical:

| Field | Type | Default | Meaning |
|---|---|---|---|
| `id` | str | required | `"detector|subject"`, the downstream citation key |
| `detector` | str | required | detector id |
| `subject` | str | required | e.g. `"IP"` or `"TPD · Occupation Class = 5"` |
| `measure` | str | required | line key or `"All"` |
| `severity` | str | required | `"info"` \| `"watch"` \| `"material"` |
| `headline` | str | required | one sentence that states the number |
| `statistics` | dict | `{}` | named raw numbers; values typed, **not** pre-formatted |
| `method` | str | `""` | exact statistic + threshold used, shown to the user |
| `evidence` | list[str] | `[]` | `store_key` or `store_key:cell` refs, only frames read |
| `kind` | str | `"test"` | `"test"` \| `"descriptive"` \| `"caveat"` |
| `what_it_tests` | str | `""` | filled from the detector module by `_annotate` |
| `detail` | `EvidenceDetail` \| null | null | rows + plot spec (**never** in prompt text) |
| `size` | `FindingSize` \| null | null | materiality |
| `tests_run` | int | `1` | hypothesis tests behind this finding |
| `found` | bool | `True` | `False` = ran properly, inside noise |
| `cross_check` | bool \| null | null | interval and test agreed (§B.0 `interval_agrees_with_test`) |

`rank = SEVERITY_ORDER[severity]` with `{info:0, watch:1, material:2}`;
`SEVERITY_ICON = {info:"ⓘ", watch:"▲", material:"■"}`.
`one_line() = f"[{severity.upper()}] {subject}: {headline}"`.
`numbers()` = depth-first walk of `statistics` collecting every int/float (booleans skipped) —
used by the ledger-parity check.

`EvidenceDetail`: `source` str, `columns` list of `{key,label,unit,decimals}`, `rows` list of
dicts, `plot` dict (`{kind,x,y,band,markers,…}`, `kind` ∈ `PLOT_KINDS = ("series","step",
"bars","pareto","interval","composition","scatter")`), `note` str, `rows_total` int;
`truncated = rows_total > len(rows)`. `MAX_EVIDENCE_ROWS = 40` is the truncation cap detectors
must honour.

`FindingSize`: `excess_claims` (signed actual − expected), `share_of_expected`
(= |excess|/expected), `exposure`, `exposure_unit` (default `"policy-years"`), `money`,
`money_basis`. `one_line()` joins the non-null parts with `" · "` as
`f"{excess_claims:+,.0f} claims"`, `f"{share_of_expected:.1%} of expected"`,
`f"{exposure:,.0f} {exposure_unit}"`, `f"{money:,.0f} {money_basis}".strip()`.
`_maybe_float` maps `None`/unparseable/**NaN** → `None` — that distinction matters for sorting.

`StatReport` fields: `key, fingerprint, scope, factor, created, duration_ms, findings[],
detector_errors{}, detector_run[], detector_ms{}, alpha, confidence_level, tests_run,
dispersion{}, dispersion_note, calibration{}, calibration_note, materiality{},
materiality_note, ownership{}, ownership_note`. Defaults: `scope="All measures"`,
`factor="No factor"`, `alpha=0.05`, `confidence_level=0.95`. `created = now_stamp()` = local time
`"%Y-%m-%d %H:%M:%S"`. `duration_ms` is **not** rounded (only `detector_ms` is).

The three summary dicts have fixed shapes:

```python
dispersion[line]   = LineDispersion.to_dict()            # §E.1
calibration["line|test"] = NullCalibration.to_dict()     # §C.3, keys sorted at build time
materiality = {"watch_line_budget": 0.05, "tolerances": {sorted TOLERANCES},
               "min_movement_claims": 10.0, "min_pocket_claims": 25.0, "min_pocket_share": 0.05,
               "weighed": len(verdicts), "withheld": [Materiality.to_dict()…fails],
               "passed": ["line/detector", …]}
ownership   = {"folded": [Fold.to_dict()…], "disagreements": [str…],
               "aspect_detectors": ["level","period_shift","changepoint","trend"]}
```

`to_dict()` emits exactly the keys written in `_schema.py:385-413` (report head, the four summary
pairs, `detector_errors`, `detector_run`, `detector_ms`, `findings`).

`StatReport.sorted()` — **the** display order: `(-rank, -weight, detector, subject)` where
`weight = abs(first non-null of excess_claims, share_of_expected, exposure)` and 0.0 if the
size is absent. Worst first, then biggest, then detector id, then subject (deterministic for
tests). `worst(limit=8)` = `sorted()[:limit]`. `top_findings(...)` is a *different* order:
`(-rank, detector, subject)` — severity then detector then subject, used as a panel default cut.
`counts()` → per-severity counts; `kind_counts()` → per-kind counts.

`render_text(limit=None, include_method=True, severities=None)` builds the prompt block:
note lines first (`dispersion, what each deviance was divided by: …`,
`one claim per line: …`, `materiality gates: …`, `null-calibrated floors: …` — in that order,
only when non-empty), then one line per finding
`- id={id} kind={kind} severity={severity} subject={subject} headline={headline}`
` + (" | k=v, …" if statistics) + (" | method=…" if include_method and method)`.
Number formatting `_num(v)`: bool → `"true"/"false"`; float NaN → `"nan"`; `abs(v) >= 1000` →
`f"{v:,.0f}"`; otherwise `f"{v:.4g}"`; else `str(v)`. `for_prompt(scope)` maps
`"all"` → all severities, **`"material+watch"` → `("material","watch")`**, `"material"` →
`("material",)`; an unknown scope key → `None` → everything (an unknown scope must never
silently empty the block). `detail` is **never** in prompt text.

---

## B. Per-detector exact maths

### B.0 Shared numeric helpers (`_stats.py`)

Constants: **`MATERIAL_ALPHA_DIVISOR = 10.0`** (shared by every detector: "material" must mean
the same in the ninth detector as in the first).

**`alpha_for(confidence)`** = `1.0 - validate_confidence_level(confidence)` — the clamp guard of
SPEC-core §C.1. `material_level(alpha) = alpha / 10.0`.

**`poisson_deviance(O, E)`** — one cell:

```python
if E <= 0 or O < 0: return 0.0
if O == 0:          return 2.0 * E          # correct limit
return 2.0 * (O * ln(O / E) - O + E)
```

**`_survival_chi2(chi2, dof)`** — `1.0` if `chi2 <= 0` or `dof <= 0`, else
`clamp(scipy.stats.chi2.sf(chi2, dof), 0, 1)`. **Use the survival function, never `1 - cdf`**
(same rule as SPEC-core §B.4) so an overwhelming result keeps its exponent.

**`one_sample_test(O, E, phi=1.0) -> (chi2, p)`** — deviance test of `H0: A/E = 1`:
`chi2 = poisson_deviance(O,E) / max(1.0, phi)`, `p = _survival_chi2(chi2, 1)`. Returns the
**corrected** χ², because that is the number the p came from.

**`two_rate_test(O_a, E_a, O_b, E_b, phi=1.0) -> {ratio, chi_squared, p_value, adequate}`**

```python
if E_a <= 0 or E_b <= 0 or (O_a + O_b) <= 0:
    return (NaN, 0.0, 1.0, adequate=False)
pooled_rate = (O_a + O_b) / (E_a + E_b)
fitted_a = pooled_rate * E_a ; fitted_b = pooled_rate * E_b
chi2 = (poisson_deviance(O_a, fitted_a) + poisson_deviance(O_b, fitted_b)) / max(1.0, phi)
ratio = (O_a / E_a) / (O_b / E_b)          # p = _survival_chi2(chi2, 1)
```

**`tight_p(p)`** — p-value formatting that survives an overwhelming result: `None` for
`None`/unparseable/NaN; `0.0` for a negative; `round(p, 6)` when `p >= 1e-6`; else
`float(f"{p:.3e}")` (three decimals in scientific notation, e.g. `1.23e-37`). Never prints 0.0
for a tiny p — 0 reads as "no evidence".

**`interval_agrees_with_test(lower, upper, p, alpha)`** — cross-check. `None` (unusable) when the
bounds are unparseable, NaN, `low <= 0`, or `high < low`. Otherwise
`excludes = not (low <= 1.0 <= high)`, `rejects = p < alpha`, return `excludes == rejects`.
`False` ⇒ one of the two is wrong and the caller **must not claim significance either way**.

**`ci_excludes_parity(lower, upper, parity=1.0)`** — `None` if unparseable or non-finite; else
`upper < parity or lower > parity`.

**`dispersion_widened_interval(ratio, lower, upper, phi=1.0)`** — stretch a Byar interval to the
scale the tests use, on the log scale:

```python
if any non-finite or ratio<=0 or low<=0 or high<=0 or low>ratio or high<ratio: return lower, upper
stretch = sqrt(max(1.0, phi));  if stretch <= 1: return low, high
centre = ln(ratio)
return exp(centre + stretch*(ln(low) - centre)), exp(centre + stretch*(ln(high) - centre))
```

**`leave_one_out(years, claims, expected, alpha, p_of)`** — recompute the same test once per
dropped year. Returns `{}` when `n = min(len(...)) < 4`. Otherwise:
`baseline = p_of(c, e)`; for each `i`: `p_i = p_of(c without i, e without i)`; record years where
`(p_i < alpha) != (baseline < alpha)` into `sensitive_years`; track the deletion with the largest
`abs(p_i - baseline)` as `worst_p`/`worst_year` (only when `shift > worst_shift`, strict, so the
earliest year wins a tie). Result keys: `baseline_p = round(baseline,6)`, `sensitive_years`
(list of ints, in year order), `worst_p = round(worst_p,6)`, `worst_year` (int or `None`),
`years_tested = n`. Skips a deletion whose `p_of` raises ValueError/ZeroDivisionError/
FloatingPointError. **`p_of` receives `(claims, expected)` only** — the year vector is not passed.

**Mann–Kendall `mann_kendall(values)`** — tie-corrected normal approximation; drops non-finite
values first; returns `None` when `n < 4` or `var_s <= 0`:

```python
S = Σ_{i<n} Σ_{j>i} sign(y[j] - y[i])
tie_term = Σ_g (t_g³ - t_g)                     # t_g = multiplicity of each distinct value
var_S = ( n(n-1)(2n+5) - tie_term/2.0 ) / 18.0
z = (S-1)/sqrt(var_S) if S>0 else ((S+1)/sqrt(var_S) if S<0 else 0.0)      # continuity correction
p = min(1.0, 2 * scipy.stats.norm.sf(abs(z)))
tau = S / (0.5 * n * (n-1))
→ {s:int, tau, z, p_value, n}
```
Rank tests are **never divided by φ** — dispersion inflates variance, not the ordering.

**Theil–Sen `theilsen_slope(years, values)`** — masks non-finite pairs, needs ≥3 points, wraps
`scipy.stats.theilslopes(y, x)` in a `try` and returns `None` on any exception (degenerate
samples occasionally raise). Returns `{slope_per_year, intercept, slope_lower, slope_upper,
total_change = slope * (max(x)-min(x)), years}`. `theilslopes` default α is 0.05 — the
distribution-free interval is at 95%, **not** at `ctx.confidence`.

**`best_single_changepoint(years, observed, expected, min_years=2, phi=1.0)`** — exhaustive
Poisson likelihood-ratio scan, see §B.4 (it is `d20`'s core and `_calibration`'s statistic).

**`_level_path_deviance(observed, expected, levels)`** = `Σ_i poisson_deviance(o_i, e_i * level_i)`
(skip when `e_i*level_i <= 0`). **Must be summed year by year**: fitting a segment to its own two
totals returns exactly zero deviance, which is how the break test once reported any year at all as
the break.

**`gini(values)`** — non-negative vector: `v_i = max(0, v)` for each input, drop non-finite,
`n < 2` or `sum <= 0` ⇒ `0.0`; else ascending sort, ranks `1..n`,
`G = 2·Σ(ranks·ordered) / (n·sum) − (n+1)/n`.
**`top_share(values, count)`** — same clamp-to-non-negative, descending sort, `0.0` if
`total <= 0` or empty, else `sum(first max(1,count)) / total`.

### B.0.1 Per-detector module contract

Common per-detector contract: each module exposes `DETECTOR_ID`, `LABEL`, `CONFIG_DEPS`,
`WHAT_IT_TESTS`, `INFERENCE`, and `detect(ctx) -> list[StatFinding]`. The `_round(v, digits)`
helper used everywhere returns `None` for unparseable/**NaN** (never a fake 0).
`_floors_on_card(floors)` = `_calibration.published(floors)` (§C.3 step 9).
Evidence `columns` entries are `{key,label,unit,decimals?}` and are copied verbatim below.

### B.1 `d00_level.py` — detector id `level`

`LABEL` = "Whole-window level against assumption"; `CONFIG_DEPS = ("confidence_level",)`;
`WHAT_IT_TESTS` = "Whether each line's A/E over the whole window is distinguishable from 1.000,
and how many claims the book is off its assumption by." Input: `ctx.summary()` one row per line
(columns per SPEC-core §F), plus `ctx.line_path`, `ctx.phi_for`, `ctx.by_year`. `tests_run = 1`.
Output: **one finding per line row**, `id = f"level|{measure}"`, `subject = measure = line key`.

Per row, coerce with `float(row.get(k) or 0.0)` — so **a missing/`None`/blank value becomes 0.0,
but a real `NaN` survives it** (NaN is truthy in Python): a line whose `AERatio` came through as
NaN prints `A/E nan` here rather than 0.000, while a line whose `AERatio` column is absent prints
`0.000`. Both outcomes are live on real bundles; port the expression literally.
`claims, expected, ratio, lower, upper, exposure = ClaimCount, ExpectedClaims, AERatio, LowerCI,
UpperCI, PersonYears`.

```
phi            = ctx.phi_for(measure)
(chi2, p)      = one_sample_test(claims, expected, phi)                # deviance/max(1,φ), 1 df
years,cl,ex    = ctx.line_path(measure)
floors         = ctx.null_floors(measure, "level", years, cl, ex, alpha)
calibrated_p   = floors.p_value(chi2);  if None → p  and
                 graded_by = f"χ², not calibrated ({floors.note})", else "null-calibrated"
(lower_q,upper_q) = dispersion_widened_interval(ratio, lower, upper, phi)
excludes       = ci_excludes_parity(lower_q, upper_q)                  # True/False/None
agrees         = interval_agrees_with_test(lower_q, upper_q, p, alpha) # True/False/None
direction      = "adverse" if ratio > 1 else "favourable" if ratio < 1 else "at assumption"
```

**Severity ladder (order matters — the cross-check outranks the p):**

| condition | severity | `verdict` string |
|---|---|---|
| `agrees is None` | info | `"not measurable at this confidence"` |
| `agrees is False` | watch | `"the {level_pct} interval and the significance test disagree, so no verdict is offered"` |
| `calibrated_p <= alpha/10` | material | `"materially {direction}"` |
| `calibrated_p < alpha` | watch | `"{direction} at the {level_pct} level"` |
| else | info | `"consistent with assumption"` |

Then the split-standard tail: if the row landed in the last `else` **and** `p < alpha` **and**
`calibrated_p >= alpha`, append to `verdict`:
`f" — the counting-error test called that a signal (p={p:.4g}), but a line like this with nothing
in it reaches this far more often than 1 time in {1/alpha:g}"`.
`level_pct = f"{confidence:.0%}"` (e.g. `95%`).

Leave-one-year-out (`_sensitivity`): `p_of(claims, expected) = calibrated_p(chi2 of
one_sample_test(Σclaims, Σexpected, φ))` falling back to the analytic p; run over this line's
`by_year` rows (no cohort filter here) → `sensitive_years`, `worst_year`, `worst_year_p`.

Headline (verbatim):

```python
f"{measure} ran at {ratio:.3f}× expected over the window, which is {verdict}; "
f"the book is {claims - expected:+,.0f} claims off its assumption on {claims:,.0f} actual "
f"against {expected:,.0f} expected (calibrated p={calibrated_p:.4g}, counting-error p={p_value:.4g})."
```

`method` (verbatim): `f"Poisson deviance test of A/E = 1 on {claims:,.0f} claims vs
{expected:,.0f} expected, divided by the line's measured dispersion φ={phi:.2f}
({shape_model} allowed for), at α={alpha:g} (MATERIAL below α/10); {level_pct} interval widened
to the same dispersion; verdict withheld unless interval and test agree. Sensitivity = the same
test with each year deleted in turn."`

`statistics` keys, in order: `ae`(4), `lower_ci`(4), `upper_ci`(4), `dispersion_phi`(3),
`claims`(1), `expected_claims`(1), `excess_claims`(1), `person_years`(1), `credibility_z`(4),
`deviance`(**2**), `p_value`(**6** — raw round, *not* `tight_p`), `p_null_calibrated`(6),
`graded_by`, `null_watch_floor`/`null_material_floor`/`null_maximum`/`null_draws`
(§C.3 published), `alpha`(6), `counting_error_interval: [lower(4), upper(4)]`,
`interval_excludes_parity` (bool|None), `interval_and_test_agree` (bool|None),
`sensitive_years`, `worst_year`, `worst_year_p`.
`evidence = ["ae_summary", "ae_by_year"]`, `kind = "test"`, `cross_check = agrees`,
`found` left `True` (this detector always "found" something to report).
`size = FindingSize(excess_claims=round(claims−expected,1), share_of_expected =
round(|claims−expected|/expected,4) if expected>0 else None, exposure = round(exposure,1) or
None, exposure_unit = "disabled claim-years" for IP Termination else "policy-years")`.
Note `exposure_unit` here is `"disabled claim-years"`, **not** `"claim-years"`.

`detail` (`_year_detail`): `source="ae_by_year"`, plot `kind="series"`, `x="year"`,
`y={key:"ae",label:"A/E by year"}`, `band={lower:"lower_ci",upper:"upper_ci"}`,
`reference_y=1.0`, `y_unit="A/E"`; rows sorted by Year, `{year, ae(4), lower_ci(4)=widened,
upper_ci(4)=widened, claims(1), expected_claims(1)}`, capped at 40 with `rows_total` preserved;
note = `"Whole-window A/E is the average of these years; read the two together."` plus
`" Bands are widened to the line's measured dispersion, not just counting error."` when φ > 1.
Empty-frame notes: `"No per-year rows available for this view."` / `"No per-year rows for this
line."`.

### B.2 `d10_trend.py` — detector id `trend`

`LABEL` = "Path over the study window"; `CONFIG_DEPS = ("confidence_level","min_cohort_size")`;
**`MATERIAL_DRIFT = 0.30`**, **`WATCH_DRIFT = 0.12`**, **`MIN_USABLE_YEARS = 4`**.
Input: `ctx.by_year()`, grouped `frame.groupby("Benefit", sort=True)` — **Benefit groups in
ascending string order**. One finding per line; `id = f"trend|{measure}"`.

Row filtering: `filtered = block[block.get("MeetsMinCohort", True) != False]` (i.e. keep
`True` and `NaN`), `dropped = len(block) − len(filtered)`,
`fallback = len(filtered) < 4`, `usable = block if fallback else filtered`, sorted by `Year`.
Then `years = int(Year)`, `ratios = float(AERatio)` (**not** NaN-filled — a NaN ratio poisons
`theilsen_slope`'s mask, which drops it), `claims`/`expected` NaN→0.0,
`exposure = Σ PersonYears`.

If `theilsen_slope(years, ratios)` **or** `mann_kendall(ratios)` returns `None` → **no finding
for that line at all** (needs ≥3 points for Theil–Sen, ≥4 for Mann–Kendall after non-finite
filtering).

```
drift        = slope["total_change"]                       # slope * (max year − min year)
p_value      = mann_kendall(ratios)["p_value"]
floors       = ctx.null_floors(measure, "trend", years, claims, expected, alpha)
calibrated_p = floors.p_value(abs(kendall["z"]))  (None → p_value, graded_by =
               f"normal approximation, not calibrated ({note})", else "null-calibrated")
significant  = calibrated_p < alpha
routes_agree = None if slope == 0 or S == 0 else (sign(slope) == sign(S))
```

| condition | severity |
|---|---|
| `routes_agree is False` | info |
| `significant and calibrated_p <= alpha/10 and abs(drift) >= 0.30` | material |
| `significant and abs(drift) >= 0.12` | watch |
| else | info |

`found = bool(significant)` — a non-signal trend is recorded but grouped as a clean run (§F.4).

Headline text parts: if `abs(drift) > 1e-9`,
`phrase = f"{'deteriorating' if drift>0 else 'improving'} by about {drift:+.3f} in A/E across
{slope['years']} years ({slope['slope_per_year']:+.4f} per year)"`, else
`phrase = f"flat, with no measurable drift across {slope['years']} years"`.
If routes disagree: `tail = "the robust slope and Mann–Kendall point in opposite directions, so
no direction is claimed"`. Otherwise
`graded_phrase = f"calibrated p={calibrated_p:.4f} (counting-error p={p_value:.4f}), {floors.short()}"`
when calibrated, else `f"p={p_value:.4f} on the normal approximation, {floors.note}"`, and
`tail = f"Mann–Kendall τ={kendall['tau']:+.2f}, {graded_phrase} ({'signal' if significant else 'no signal'} at {level_pct})"`,
plus when `fragile` (sensitive years) and `severity != info`:
`tail += f"; the signal goes away if {', '.join(years)} is dropped"`.
**Headline** = `f"{measure} is {phrase}; {tail}."`

`method` = "Theil–Sen robust slope of AERatio on Year with its distribution-free interval,
corroborated by tie-corrected Mann–Kendall on the same yearly ratios; years below the
`{min_cohort:,.0f}` {exposure_unit} cohort floor are excluded while at least 4 years remain, and
used again if fewer would. Judged at α=`{alpha:g}` (MATERIAL below α/10 and a total drift of at
least 0.3). Sensitivity = Mann–Kendall re-run with each year deleted in turn; a sensitive year is
one whose removal flips the verdict."

`statistics`: `slope_per_year`(5), `intercept`(4), `total_change`(4), `slope_lower`(5),
`slope_upper`(5), `mann_kendall_tau`(4), `mann_kendall_s`(int), `mann_kendall_z`(4),
`mann_kendall_n`(int), `mann_kendall_p`(6), `p_null_calibrated`(6), `graded_by`, published floors,
`alpha`(6), `first_year_ae`(4), `last_year_ae`(4), `first_year`, `last_year`,
`years_observed`, `years_in_window`, `years_dropped_by_min_cohort`, `min_cohort_fallback_used`,
`claims_window`(1), `expected_window`(1), `excess_claims`(1), `significant`, `sensitive_years`,
`worst_year`, `worst_year_p`. `evidence = ["recovery_by_year"]` for IP Termination else
`["ae_by_year"]`. `cross_check = routes_agree`. `size` as in §B.1 with `excess = Σclaims − Σexpected`.

`_leave_one_year_out` passes `p_of(claims, _expected) = Mann–Kendall on the **ratios**` (the
expected argument is ignored; it exists only so the shared helper sees aligned rows) with the
calibrated floor applied when available.

`detail`: plot `kind="series"`, `x="year"`, `y={key:"ae",label:"{measure} A/E by year"}`,
`y2={key:"fitted",label:"Theil–Sen fit"}`, band, `reference_y=1.0`, `y_unit="A/E"`;
rows `{year, ae(4), lower_ci(4), upper_ci(4), fitted(4 = intercept + slope·year), claims(1),
expected_claims(1)}` sorted by year. Note variants (verbatim):
no drops → `"Each point is one year of {measure}; the dashed line is the fitted Theil–Sen path."`;
fallback → `"{dropped} of {block_len} years fell below the {unit} cohort floor, which would have
left too few years to fit, so all {block_len} were used — read the thin years as part of the
path. The dashed line is the fitted Theil–Sen path."`;
otherwise → `"{dropped} year(s) below the {unit} cohort floor were excluded from the fit; the
dashed line is the fitted Theil–Sen path through what remained."`

### B.3 `d15_shape.py` — detector id `shape`

`LABEL` = "Shape of the line's deviation";
`CONFIG_DEPS = ("confidence_level","min_cohort_size")`;
**`THIN_MARGIN = 2.0`**, **`PHI_FLOOR_ABOVE = 1.0`**, **`MATERIAL_DOUBLING = 2.0`**,
`MIN_YEARS = _shapes.MIN_YEARS` (6). Algorithm = §E.5 contest; this module only chooses the
claim and dresses it.

Per `frame.groupby("Benefit", sort=False)` — **unsorted group order, i.e. first-appearance order
of `Benefit` in `by_year()`**, which differs from `trend`'s sorted grouping and changes the order
findings are appended in:

```
usable  = block[MeetsMinCohort != False];  if len(usable) < 6: usable = block   # no fallback flag
dropped = len(block) - len(usable);  usable = usable.sort_values("Year")
if len(usable) < 6: continue                       # skip the line entirely
contest = _shapes.contest(measure, Year, ClaimCount.fillna(0), ExpectedClaims.fillna(0),
                          dispersion_phi = ctx.phi_for(measure))
if not contest.interpretable: continue
```

**Claim choice `_claim_for`** — one claim per line, in this order:

| condition | `basis` | severity |
|---|---|---|
| `best.is_shape` and `best.calibrated_p <= alpha/10` | `shape` | material |
| `best.is_shape` and `best.calibrated_p < alpha` | `shape` | watch |
| `_volatility_credible(dispersion)` (`dispersion.credible and dispersion.phi_lower > 1.0`) | `volatility` | `material` if `dispersion.phi_lower >= 2.0` else `watch` |
| else | `none` | info |

`found = (basis == "shape")`. `kind = "test"`, `tests_run = 1` (**one contest, not nine tests** —
stated in `method`). `evidence = [f"{source_key}:{measure}"]` with `source_key` =
`recovery_by_year` for IP Termination else `ae_by_year`.

Headline templates (verbatim; `best.*` are the §E.5 reporting fields):

```python
if basis == "volatility":
    f"{measure}: no shape beats its own noise — the best was {best.label} at "
    f"calibrated p={best.calibrated_p:.3g} — but its years scatter φ={phi:.1f}× what "
    f"its claim counts justify ({phi_lower:.1f}–{phi_upper:.1f} over {years} years). "
    f"The line is volatile, not moving."
elif severity == INFO:
    if best.describes_volatility:
        f"{measure}: level steady at {best.level:.3f}× with years that scatter "
        f"σ={best.sigma_year:.3f} (φ={phi:.2f}) — ordinary movement for a line of "
        f"this size, and no shape to report."
    else:
        f"{measure}: {best.label}, which is no better than a shapeless line manages "
        f"(calibrated p={best.calibrated_p:.3g}); nothing of a shape to report."
elif best.describes_volatility:
    f"{measure}: no shift in level — {best.level:.3f}× across {first_year}–{last_year} — "
    f"but the years scatter σ={best.sigma_year:.3f}, {phi:.1f}× what its claim counts "
    f"account for. The line is volatile, not moving."
elif best.shape == "flat":
    f"{measure}: sits at {best.level:.3f}× its assumption for the whole window with no "
    f"shape in it; {best.excess_claims:+,.0f} claims off the assumption."
elif best.shape == "drift":
    span = max(last_year - first_year, 1)
    f"{measure}: drift of {magnitude*100:+.0f}% across {first_year}–{last_year}, "
    f"{(exp(log1p(magnitude)/span) - 1)*100:+.1f}% a year, "
    f"{best.excess_claims:+,.0f} claims against where it started."
elif best.shape == "step":
    f"{measure}: step at {first_year} from {baseline_level:.3f}× to {level:.3f}× and no "
    f"return; {best.excess_claims:+,.0f} claims since."
else:   # shock
    f"{measure}: {first_year}–{last_year} ran ×{magnitude:.2f} the level of the years "
    f"around it and came back; {best.excess_claims:+,.0f} claims in those years."
```

`statistics` keys: `claim_basis`, `shape` (`"volatility"` | `best.shape` | `"none"`),
`shape_label`, `direction`, `window_first_year`, `window_last_year`, `years_used`,
`years_dropped_by_min_cohort`, `magnitude`(4), `magnitude_pct`
(`round(magnitude*100, 2)` **only** when `basis=="shape" and best.shape=="drift"`, else `""`),
`fitted_level`(4), `baseline_level`(4), `sigma_year`(4), `dispersion_phi`(3),
`dispersion_phi_lower`(3), `dispersion_phi_upper`(3), `dispersion_years`, `margin_over_flat`(2),
`null_margin_95`(2), `calibrated_p`(6), `alpha`(6), `runner_up` (label or `""`),
`runner_up_margin` (`round(runner_up.qbic − best.qbic, 2)` or `""`), `margin_drift`,
`margin_step`, `margin_shock`, `margin_volatility` (each = the margin of the matching fit,
`(shape, volatile)` match, else `None`), `excess_claims`(1), `claims`(1), `expected_claims`(1),
`person_years`(1).

`size`: `excess_claims = None` when `basis == "volatility"` (volatility "bills the reader for a
shift nobody is claiming"), else `round(best.excess_claims,1)`; `share_of_expected = None` when
volatility or `expected <= 0`, else `round(|best.excess_claims| / expected, 4)`; `exposure` =
`round(Σ PersonYears, 1)`; `exposure_unit` per §B.1.

`method` (verbatim, with `_shapes.NULL_DRAWS = 200`): "Five shapes fitted to log A/E — level,
drift, step, block, and a level with free year-to-year variance, each scored by −2·logL + k·log n
on a variance of 1/claims plus any fitted year-to-year variance, with one parameter charged per
searched break position. Winner: {best.label}, {best.margin:.1f} better than the best explanation
with no shape in it ({shapeless_label}). That margin is judged against {null_margin:.1f} — the
best a shapeless line drawn 200 times from this line's own level, counting error and year-to-year
scatter managed after the same search — rather than against a χ², because the break position was
searched for and the search is paid for inside the calibration instead of by a multiplicity count
(tests_run is one contest, not nine tests). This line's dispersion from the dispersion table is
φ={phi:.2f}; the free-variance fit measures the same scatter a second way, and the two
disagreeing is worth seeing rather than smoothing."

`detail`: plot `kind="series"`, `y={key:"ae",label:"{measure} A/E by year"}`, band =
`lower_ci`/`upper_ci` (the year's own **counting-error** interval, *not* dispersion-widened
here), `segments` = `{y: segment.level, from_x: from_year, to_x: to_year, label: best.label}`
(**empty for a drift** — a horizontal segment would misrepresent it), `markers` =
`[{x: first_year, label:"{shape} starts"}]` for step/shock,
`[{x:first_year,label:"drift start"},{x:last_year,label:"drift end"}]` for drift, else `[]`;
`y_unit="A/E"`. Rows `{year, ae(4), lower_ci(4), upper_ci(4), claims(1), expected_claims(1),
person_years(1)}` sorted by Year, cap 40.
Columns list is the 7-entry list including `person_years` labelled "Exposure" with the line's
exposure unit. `note` (verbatim, `confidence:.0%`):
`"Flat lines are the winning shape as it was fitted; the band is each year's own {level} interval,
which is why thin years carry little weight. {victory} Years dropped as too thin to fit:
{dropped}. Other cards on this line answer different questions and may disagree: the changepoint
card fixes exactly one break because that is its question, while this contest is allowed to
answer 'no break, a noisy line'."` where `victory` = `"No alternative was scoreable on this few
years."` or `f"What it beat: {runner_up.label}, by {gap:.1f} points of penalised likelihood"` +
(`", a thin margin — read the window as approximate."` when `gap < 2.0` else `"."`).

### B.4 `d20_changepoint.py` — detector id `changepoint`

`LABEL` = "Single break point in the year path";
`CONFIG_DEPS = ("confidence_level","min_cohort_size")`;
**`MIN_YEARS_EITHER_SIDE = 2`**, **`MIN_USABLE_YEARS = 4`**. Grouped
`groupby("Benefit", sort=True)`; `id = f"changepoint|{measure}"`; same cohort filter as §B.2
(`fallback` when `< 4` usable). `found = bool(significant)`, `tests_run = 1` (**the search is
paid for inside the calibrated null, not by a multiplicity count**), `cross_check = agrees`.

**`best_single_changepoint(years, observed, expected, min_years=2, phi=1.0)`** (in `_stats.py`,
also the calibration statistic):

```python
n = len(years);  if n < 2*min_years: return None
keep = expected > 0
if count(keep) < 2*min_years: return None
years, observed, expected = filtered by keep; n = new length
overall  = Σobserved / Σexpected
null_dev = Σ_i poisson_deviance(observed_i, expected_i * overall)      # per YEAR, not totals
for split in range(min_years, n - min_years + 1):
    pre_obs, pre_exp   = sum(observed[:split]),   sum(expected[:split])
    post_obs, post_exp = sum(observed[split:]),   sum(expected[split:])
    if pre_exp <= 0 or post_exp <= 0: continue
    levels   = [pre_obs/pre_exp]*split + [post_obs/post_exp]*(n-split)
    alt_dev  = Σ_i poisson_deviance(observed_i, expected_i * levels_i)
    improvement = max(0.0, null_dev - alt_dev)
    if best is None or improvement > best.improvement: best = this   # STRICT > ⇒ earliest split wins a tie
return None if no split else best | {overall_ae, ratio_shift = ae_after/ae_before (NaN if ae_before falsy)}
```

Returned keys: `split_index`, `break_year = int(years[split])`, `last_year_before =
int(years[split-1])`, `ae_before`, `ae_after`, `claims_before`, `expected_before`, `claims_after`,
`expected_after`, `deviance_single_level`, `deviance_two_levels`, `deviance_improvement`,
`p_value = chi2.sf(improvement / max(1,phi), 1)`, `overall_ae`, `ratio_shift`.
**This is a full-search maximum, so the χ²₁ p is optimistic by construction** — the calibrated
floor grades it. There is no CUSUM/PELT and no binary segmentation: an exhaustive scan with ≥2
years each side.

`_split_profile` re-runs the same scan and keeps every candidate (identical filter/deviance/tie
rule), each with its own `p_value` via **`_chi2_one_df(x) = clamp(erfc(sqrt(x/2)), 0, 1)`**
(exact χ²₁ survival; used only for rival descriptions). `_winner` = strict `>` max (earliest
wins). `_runner_up` = winner of the rest (`is not` identity excludes the winner object).
`agrees = winner.break_year == best.break_year AND
abs(winner.deviance_improvement − best.deviance_improvement) < 1e-9` — two implementations of the
same search must agree or no verdict is allowed.
`rivals = len(profile) − 1`; `within_half = count of non-winners with improvement ≥ 0.5 *
best_improvement`; `graded_statistic = best_improvement / max(1.0, phi)`.

Calibration: `floors = ctx.null_floors(measure, "changepoint", years, claims, expected, alpha)`;
`calibrated_p = floors.p_value()` (uses the stored `observed`); uncalibrated fallback
`graded_by = f"χ²₁, not calibrated ({note})"`.

| condition | severity |
|---|---|
| `not agrees` | info |
| `calibrated_p <= alpha/10` | material |
| `calibrated_p < alpha` | watch |
| else | info |

Headline templates (verbatim, three branches):

```python
if significant and agrees:
    f"{measure}: the best single break falls between {last_year_before} and {break_year}, "
    f"A/E moving {ae_before:.3f} → {ae_after:.3f} ({shift:+.2f}× step), worth "
    f"{graded_statistic:.2f} deviance where {floors.short()} (graded p={calibrated_p:.4f}, "
    f"counting-error p={significance:.4f}). Of {len(profile)} candidate splits the runner-up"
    + (f" at {runner_up.break_year} improves the fit by {runner_up.deviance_improvement:.2f} "
       f"against the winner's {best_improvement:.2f}" if runner_up else " is not comparable")
    + (f"; it does not survive dropping {', '.join(fragile)}" if fragile else "") + "."
elif significant and not agrees:
    f"{measure}: the break search gives two different answers for the same year path, "
    f"so no break is claimed."
else:
    f"{measure}: no break stands out beyond what noise explains — the best of "
    f"{len(profile)} candidate splits (at {break_year}) is worth {graded_statistic:.2f} "
    f"deviance after its dispersion, where {floors.short()} (graded p={calibrated_p:.4f} "
    f"against α={alpha:g}); {within_half} other split(s) come within half of it, so the "
    f"{ae_before:.3f} → {ae_after:.3f} step between {last_year_before} and {break_year} "
    f"is not evidence the experience turned."
```

Leave-one-year-out is **two** passes: the shared `leave_one_out` where `p_of` re-runs
`_split_profile` on **positional indices** `range(1, len+1)` (labels don't matter to deviance)
and grades with the full-length floors when calibrated; plus a second loop that records
`break_year_moves_when_dropping = {str(deleted_year): new_break_year}` for every deletion whose
best break differs from the reported one.

`statistics`: `break_year`, `last_year_before`, `ae_before`(4), `ae_after`(4), `ratio_shift`(4),
`overall_ae`(4), `claims_before`(1), `expected_before`(1), `claims_after`(1), `expected_after`(1),
`excess_claims_before`(1), `excess_claims_after`(1), `deviance_improvement`(2),
`deviance_graded`(2), `dispersion_phi`(3), `p_value`(6), `p_null_calibrated`(6), `graded_by`,
published floors, `alpha`(6), `significant`, `n_candidate_splits`, `improvement_of_best`(2),
`second_best_year`, `second_best_improvement`(2), `splits_within_half_of_best`, `rival_splits`,
`years_in_window`, `years_dropped_by_min_cohort`, `min_cohort_fallback_used`, `sensitive_years`,
`worst_year`, `worst_year_p`, `break_year_moves` (bool), `break_year_if_year_dropped` (map).
`size` is **the period after the break** (`excess_after = claims_after − expected_after`,
`exposure_after = Σ PersonYears where Year >= break_year`, `share_of_expected =
|excess_after|/expected_after`) "since that is the period a pricing decision inherits".

`method` (verbatim): "Exhaustive single-split Poisson likelihood-ratio on the year grid (one
constant A/E per side versus one for the whole series), 1 d.f., deviance gain divided by the
line's measured dispersion φ={phi:.2f}, splits requiring at least 2 usable years either side.
{N} candidate splits were scored, so this finding counted as {N} tests, not one; {within_half} of
the {rivals} rivals came within half the winner's deviance gain, and that ratio is how to read
whether the break was found or manufactured. Judged at α={alpha:g} (MATERIAL below α/10); years
below the {min_cohort:,.0f} {unit} cohort floor are excluded while at least 4 remain. Sensitivity
= the same split search re-run with each year deleted in turn, reporting both a flipped verdict
and any break year that moves. Size is stated for the period after the break, since that is the
period a pricing decision inherits."

`detail`: plot `kind="step"`, `y={key:"ae",label:"{measure} A/E by year"}`, `reference_y=1.0`,
`y_unit="A/E"`; **only when `severity != info and agrees`** add `segments` = the two fitted
levels `{y: ae_before(4), from_x: first shown year, to_x: min(last shown, last_year_before),
label: f"fitted {ae_before:.3f} before"}` and `{y: ae_after(4), from_x: max(first, break_year),
to_x: last shown, label: f"fitted {ae_after:.3f} after"}` (drop any with null y or
`from_x > to_x`) and `markers = [{x: break_year, label: "break"}]`. Rows `{year, ae(4),
claims(1), expected_claims(1)}` sorted by year, cap 40. `columns` = the 4-entry list
(Year/A-E/Actual/Expected). `note` = space-joined of: fallback
`"{dropped} of {block_len} years fell below the {unit} cohort floor, too many to discard, so all
{block_len} were searched."` else (if dropped)
`"{dropped} year(s) below the {unit} cohort floor were excluded."`, then claimed
`"The horizontal lines are the two fitted levels; the break was chosen from {n_splits} candidate
splits, so read it against the runner-up split, not on its own."` else
`"No break is claimed: the best of {n_splits} candidate splits is not distinguishable from noise,
so no levels are drawn on these {measure} years."`.

### B.5 `d30_factor_outlier.py` — detector id `factor_outlier`

`LABEL` = "Factor levels against the book";
`CONFIG_DEPS = ("confidence_level","min_cohort_size","full_credibility_threshold")`;
**`MAX_PER_MEASURE = 3`**. One of the two POCKET detectors (§D.1).

Inputs: `ctx.by_factor()` (already dimension-filtered when split), `ctx.summary()` for book
totals, `ctx.by_factor_year()` inside `_pockets.condition`, `ctx.phi_for(measure)`.
`totals = {Benefit: (ClaimCount, ExpectedClaims)}` from `summary()`.
`pooled = not ctx.is_split` — with **no** factor selected `by_factor` pools *every* dimension into
one block per measure, and the finding must say so.
`usable = frame[MeetsMinCohort != False]`, falling back to the whole frame when that is empty
(different fallback rule from §B.2: here empty-after-filter → use everything).
Groups `groupby("Benefit", sort=False)`.

`_scored_levels(block)`: skip rows with `float(ExpectedClaims or 0) <= 0`; keep
`dimension = str(Dimension or "")`, `level = str(Level)`, claims/expected/person_years/
credibility_z coerced `float(x or 0.0)`, `lower_ci`/`upper_ci` raw, `ae = claims / expected`.

`_attach_tests(levels, book_claims, book_expected, book_ae, alpha, phi)` per level:

```python
chi2, p_value  = one_sample_test(claims, expected, phi)                # vs A/E = 1
rest_claims    = max(0, book_claims - claims)
rest_expected  = max(0, book_expected - expected)
versus_book    = two_rate_test(claims, expected, rest_claims, rest_expected, phi)
lower_q,upper_q= dispersion_widened_interval(ae, lower_ci, upper_ci, phi)
deviation      = ae - book_ae
score          = abs(deviation) * max(credibility_z, 0.05)             # ranking weight only
agrees         = interval_agrees_with_test(lower_q, upper_q, p_value, alpha)
```
`book_ae = book_claims / book_expected` when `book_expected > 0`, else `1.0`.

Sort `levels` by `(-score, dimension, level)` (ties broken by dimension then level, so a rerun
lands on the same three); `rank = 1..n`; `reported = rank <= 3`.

Only the **top 3** get a pocket conditioning + calibration (§E.4): `_pockets.condition(...)` and
`_pockets.grade(...)`. The rest stay as evidence rows. **`tests_run = len(levels)`** — the whole
screened population, because "screening 40 levels is how an extreme gets found".

Verdict:

```python
decisive     = p_vs_parity < alpha ; strong_parity = p_vs_parity < alpha/10
book_ok      = versus_book.adequate and versus_book.p_value < alpha
book_strong  = versus_book.adequate and versus_book.p_value < alpha/10
if p_line is None:      # no conditioned test (coverage<0.5, <3 years, or missing rows)
    graded_by = "analytic χ² against parity — no line-conditioned test was possible"
    severity  = MATERIAL if (strong_parity and book_strong) else WATCH if (decisive or book_ok) else INFO
else:
    graded_by = "null-calibrated, conditioned on its own line"
    severity  = MATERIAL if p_line <= alpha/10 else WATCH if p_line < alpha else INFO
if agrees is False and severity is MATERIAL: severity = WATCH
```

Headline, conditioned branch (verbatim):

```python
f"{measure} at {where} ran {pocket.claims:,.0f} claims against {pocket.expected_total:,.0f} "
f"expected had it moved exactly with its own line — {ae_vs_line:.3f}× , "
f"{excess_line:+,.0f} claims, p={tight_p(p_line)}. Against its own pricing it reads "
f"{item.ae:.3f}× (p={tight_p(p_value)}), which is the line's movement as much as this level's. "
f"This line's own year noise reaches {cal.watch_floor:.1f} five times in a hundred and "
f"{cal.material_floor:.1f} once in a thousand; the pocket's deviance is {cal.observed:.1f}"
+ (f", over {len(pocket.years)} years covering {pocket.coverage:.0%} of its exposure"
   if pocket.coverage < 0.999 else "")
+ (f". It ranked {rank} of {len(levels)} levels screened on this line."
   if len(levels) > 3 else ".")
```
Fallback branch (no pocket):
```python
f"{measure} at {where} is running {ae:.3f}× expected on {claims:,.0f} claims "
f"({person_years:,.0f} {exposure_unit}), against a book A/E of {book_ae:.3f} — "
f"{deviation:+.3f} off, p={p_value:.4f}"
+ (f", and {versus_book.p_value:.4f} against the rest of the book." if versus_book.adequate else ".")
+ (f" It ranked {rank} of {len(levels)} levels screened on this line." if len(levels) > 3 else "")
```
`where = f"{dimension} = {level}"` when a non-empty `dimension` that is not `"None"`, else `level`.

`subject = f"{measure} · {where}"`, `id = f"factor_outlier|{measure}|{dimension}|{level}"`,
`evidence = [f"ae_by_factor:{measure}"]`, `cross_check = agrees`, `kind = "test"`.
`statistics`: `dimension, level, ae(4), book_ae(4), deviation_from_book(4), claims(1),
expected_claims(1), person_years(1), credibility_z(4), dispersion_phi(3), lower_ci(4),
upper_ci(4), deviance_vs_parity(2), p_vs_parity (tight_p), ratio_vs_rest_of_book(4|None),
p_vs_rest_of_book (tight_p|None), versus_book_chi_squared(2|None), book_claims(1),
book_expected(1), levels_screened, rank_of_this_level, score(4), pooled_dimensions,
interval_and_test_agree, alpha(6)`; plus when conditioned
`expected_vs_line(1), ae_vs_line(4|None), excess_vs_line(1), claims_tested(1),
coverage_vs_line(4), years_tested, deviance_vs_line(2), p_null_calibrated (unrounded),
graded_by` + `published(cal)`; else `graded_by` only.
`size.excess_claims` = `pocket.claims − pocket.expected_total` when the pocket has expectation,
**else** `claims − expected` (the conditioned excess is the claim's own size; parity excess would
double-count the line). `share_of_expected` is still parity-based:
`round(|claims−expected| / expected, 4)`.

`detail`: `source="ae_by_factor"`; plot `kind="bars"`, `x="level"`,
`y={key:"ae",label:"{measure} A/E by level, furthest from book first"}`,
`reference_y = round(book_ae,4) or 1.0`, `reference_label="book A/E"`, `y_unit="A/E"`,
`x_label="level (within its dimension)"`. **Rows = every screened level**, cap 40, each
`{level: "Dim = Level", ae(4), lower_ci(4), upper_ci(4), claims(1), expected_claims(1),
person_years(1), credibility_z(4), deviation_from_book(4), rank, reported: 1|0}`. Columns are
`_COLUMNS` with the `person_years` `unit` swapped to the line's exposure unit; the 11 columns are
Level / A-E(3) / Lower(3) / Upper(3) / Actual(0) / Expected(0) / Exposure(0) / Credibility(3) /
"Off book A-E"(3) / Rank(0) / Reported(0). `note` (verbatim):
`"All {tested} levels screened for this line, furthest from the book A/E first; the first 3 are
reported as findings. Credibility below about 0.10 marks a thin level whose A/E could sit
anywhere. "` + pooled ? `"No factor was selected, so these rows pool several different dimensions
(gender, state, channel …) into one ranking: 'the rest of the book' is not one comparable
population here, and a level flagged against it may simply be different in kind rather than off
its pricing."` : `"Every row is a level of the selected factor, so 'the rest of the book' is this
cut without that level."`.
`method` is the long verbatim string at `d30_factor_outlier.py:442-462`; port it as a template
(the `{cal.draws:,}` interpolation is `0` when uncalibrated).

### B.6 `d40_evidence.py` — detector id `evidence`

`LABEL` = "Credibility and evidence budget";
`CONFIG_DEPS = ("confidence_level","min_cohort_size","full_credibility_threshold")`;
**`THIN_Z = 0.5`**, **`PRECISION_FLOOR_FACTOR = 0.5`**.
**`kind = "caveat"` for both findings** and **`tests_run = 0` for both** — it tests the evidence,
not the experience, so it adds nothing to the multiplicity count.

**Part 1, one finding per summary row** (`id = "evidence|{measure}"`, `subject =
f"{measure} evidence"`, `measure = Benefit`):

```python
threshold   = ctx.cfg.full_credibility_threshold            # default 1082.41
phi         = ctx.phi_for(measure)
half_width  = (upper - lower) / 2.0                          # the frame's own Byar bounds
precision   = half_width / ae  if ae > 0 else 0.0
ratio_to_full = claims / threshold  if threshold > 0 else 0.0
floor       = 0.5 * (1.96 / sqrt(claims)) * sqrt(max(1.0, phi))   # 1.0 when claims <= 0
interval_suspect = claims > 0 and precision < floor
(_, p_value) = one_sample_test(claims, expected, phi)
```

| first matching | severity | verdict |
|---|---|---|
| `interval_suspect` | material | `f"the quoted interval is tighter than {floor:.1%}, which is narrower than the claims behind it can support — check the confidence setting before trusting any precision figure on this line"` |
| `ratio_to_full >= 1.0 and precision <= 0.05` | info | `"well above full credibility"` |
| `ratio_to_full >= 0.3` | watch | `"partially credible — direction is usable, magnitude is not"` |
| else | material | `"too thin to carry a conclusion on its own"` |

`precision_text` = `f"an interval no tighter than ±{floor:.1%} is defensible"` if suspect else
`f"the {confidence:.0%} interval pins A/E to ±{precision:.1%}"`.
Headline = `f"{measure}: {claims:,.0f} claims is {ratio_to_full:.2f}× the {threshold:,.0f}-claim
full-credibility requirement (Z={z:.2f}); {precision_text}, so this is {verdict}."`
`method` = "Classical limited-fluctuation credibility Z = claims ÷ {threshold:,.2f}, with Byar
interval half-width as a relative precision. A precision below
`{_precision_floor(claims):.1%}` on {claims:,.0f} claims cannot be supported by that many claims
(Poisson floor 1.96÷√claims, halved for tolerance) and is reported as a defect, not as evidence."
— **note the method string calls `_precision_floor(claims)` with no φ**, so the printed floor can
differ from `statistics.precision_floor`; replicate exactly.
`statistics`: `claims(1), expected_claims(1), full_credibility_claims(2),
claims_over_requirement(4), credibility_z(4), ae(4), interval_half_width(4),
relative_precision(4), precision_floor(4), dispersion_phi(3), interval_too_tight(bool),
person_years(1), p_value(6), alpha(6)` (α here computed inline as `1 − confidence`, unguarded).
`evidence = ["ae_summary"]`, `size = FindingSize(exposure = round(person_years,1) or None)`
(**no `excess_claims`** → §A.5 weight falls through to `exposure`),
`cross_check = None if interval_suspect else
interval_agrees_with_test(lower, upper, p_value, 1-confidence)` (the raw, unwidened bounds).
`detail`: single row `{claims, expected_claims, required_claims(1), credibility_z(4),
relative_precision(4)}`, `columns` the 5-entry list, plot `kind="interval"`, `x="claims"`,
`y={key:"credibility_z",label:"Credibility Z"}`, `reference_y=1.0`,
`reference_label="full credibility"`, `y_unit="credibility Z"`, `rows_total=1`,
`note = "Z below 0.5 is thin: the direction of a movement may be usable, the size of it is not."`

**Part 2, one whole-cut finding** — `id = "evidence|cut"`, `subject = f"Factor cut · {ctx.factor}"`,
`measure = "All"` (so the §D.1 family counts it against line "All"):

```python
cut           = ctx.by_factor()                      # skipped when empty or no ExpectedClaims
total_expected= Σ ExpectedClaims.fillna(0)
thin          = cut[CredibilityZ.fillna(0) < 0.5]
thin_expected = Σ thin.ExpectedClaims.fillna(0)
suppressed    = cut[MeetsMinCohort == False]
share         = thin_expected / total_expected       # 0 when total_expected <= 0
severity      = MATERIAL if share >= 0.5 else WATCH if share >= 0.2 else INFO
```
Headline = `f"Across the {len(cut)} reported cells of this cut, {share:.0%} of expected claims
sit in cells below Z=0.5 and {len(suppressed)} cells were suppressed for thinness"`
+ (`"; conclusions from the tails of this cut are not supportable."` when `share >= 0.5` else `"."`).
`statistics`: `cells, thin_cells, suppressed_cells, expected_claims_in_cut(1),
expected_claims_below_z(1), expected_claims_in_suppressed(1), share_below_z(4),
thin_z_threshold (0.5), thinnest_levels` (list of up to 5
`f"{Benefit} · {Dimension}={Level}"`, ascending `CredibilityZ`).
`method` = "Share of expected claims in cells with credibility Z < 0.5, plus a count of cells
failing the minimum-cohort suppression rule. Graded on how much of the cut is unusable, not on a
hypothesis test — no p-value applies." `evidence = ["ae_by_factor"]`,
`size = FindingSize(exposure = Σ PersonYears fillna(0) rounded 1, share_of_expected = share(4))`,
`tests_run = 0`, no `cross_check`.
`detail`: `source="ae_by_factor"`, rows = the `head(40)` of
`cut.sort_values(["CredibilityZ","Level"], na_position="first")` — **NaN Z sorts first**, then
ascending Z then Level — each `{level: f"{Benefit} · {Dimension}={Level}", credibility_z(3),
expected_claims(1), claims(1), person_years(1), reported: bool(MeetsMinCohort)}`;
`rows_total = len(cut)`; plot `kind="bars"`, `x="level"`, `x_label="Cell, weakest first"`,
`y={key:"credibility_z",...}`, `reference_y=1.0`, `reference_label="full credibility"`;
`columns` the 6-entry list; `note` = `"Cells left of the dot line at Z=1.0 are below full
credibility; those under 0.5 cannot carry a magnitude. This finding says nothing about the
experience — it says how much of it is measurable."`
The level label is prefixed with `Benefit` because with no factor selected the cut pools every
benefit and `"State=NT"` would be ambiguous.

### B.7 `d50_hypothesis.py` — detector id `hypothesis`

`LABEL` = "Goodness of fit against the assumption"; `CONFIG_DEPS = ("confidence_level",)`.
The other POCKET detector. Reads store frame `chi_squared_test` **once** (one row per line,
`Benefit or Measure`) and joins each line's cells from `ae_spine` (§E.3).
`_value(row, key, default)` applies the default only when the stored value is unparseable or NaN —
**a stored p-value of 0.0 must stay 0.0** (the naive `or default` would turn the strongest
rejection into "consistent with the assumption").

For each line with `float(ChiSquared) > 0`; `subject = f"{measure} goodness of fit"`,
`id = f"hypothesis|{measure}"`, `tests_run = 1`.

Read-back quantities (verbatim):

```python
chi2 = float(ChiSquared);  dof = max(0, int(DegreesOfFreedom))
p_raw = float(PValue);     raw_rejects = bool(p_raw < alpha)
cohens_w = sqrt(chi2 / total_expected) if total_expected > 0 else None
w_small, w_medium = 0.1, 0.3                       # Cohen's conventional cell-structure bands
detectable = detectable_w_alpha(dof, alpha, power=0.80)
smallest_detectable_w = sqrt(detectable / total_expected) if detectable else None
detectable_pct = (1 + smallest_detectable_w - 1) * 100      # == w*100
power_note = (f"on {dof:,} d.f. at {alpha:g} and 80% power it could not have missed a uniform "
              f"shift of about {detectable_pct:.1f}% or larger" if smallest_detectable_w
              else "this test's power could not be estimated")
```

`detectable_w_alpha(dof, alpha, power=0.80)` — non-central χ² power analysis
(`scipy.stats.ncx2`): `target = chi2.ppf(1−alpha, dof)`; `delta = target − dof`; if
`delta <= 0` return `delta`; else solve the continuity-corrected
`ncx2.sf(target, dof, δ + c) = 0.20` on the bracket
`[0, max(4·√(2·dof), 400)]` by **200 bisection steps** (return `−1.0` on any non-finite
intermediate), then `delta + c`. Only runs for a **rejecting** line and only when
`dof >= 100` (below that the normal start point is already inside the rejection region).
`method` says "non-central χ² power analysis" for the smallest detectable effect, but the shipped
method string never interpolates it — it states the design choice instead.

Calibration: `table = _cellshape.cells_for(ctx, measure)`; if it exists, `cal =
_cellshape.calibrate(table, alpha)`; `_cellshape.conditional_chi2(table.counts)` recomputed and
cross-checked against the Pareto sum. Graded with `cal.grade(alpha, strong=material_level(alpha))`
when the line is **alone** in the report (no other row's measure differs); otherwise
`"shared" if raw_rejects else None` and a second note appended. Severity `= graded`; if
`graded is None` → `MATERIAL if raw_rejects else INFO`.
`p_value = cal.p_value(conditional)` when available else `p_raw`; `evidence =
["chi_squared_test"]` or `["chi_squared_test", f"ae_spine:{measure}"]`.

Headline (verbatim, `parts` joined by `" "`):
`f"{measure}: within-year cell χ² {conditional:,.0f} on {table.degrees_of_freedom:,} d.f. is
{p_line:.3g}; "` + `f"the top {p80} cell(s) carry {p80_share:.0%} of it"` (p80 = first index
whose cumulative share > 0.80, i.e. `argmax(cumulative > 0.8) + 1`) **+**
`f" — {top_cell} alone is {first_share:.1%}"` when `first_share > 0.05` **+**
`f"{cohens_w:.3f} on the pooled statistic, {power_note}"` when `cohens_w` truthy **+**
one of the note sentences:
calibrated → `f"p is permutation-based: {cal.draws:,} draws from this line's own expectation,
nothing planted — the pooled χ² would have said p={tight_p(p_raw):.3g} on the whole pile at once"`;
not calibrated → `f"the line's cells could not be rebuilt from ae_spine, so p is the pooled
analytic figure ({cal.note})."`; no table → `f"the line's cells were not available, so p is the
pooled analytic figure."`; plus, when `graded == "shared"`,
`f"the whole book rejects at p={tight_p(p_raw):.3g}, and a book-wide rejection has nowhere to go
but down into a line — this line's own cells are what was tested here."`.

`statistics` (both paths share the head): `chi_squared(2), degrees_of_freedom, p_value
(=tight_p(p_raw)), cohens_w(4), smallest_detectable_w(4), detectable_shift_pct(2), total_cells,
cells_used, cells_excluded, total_expected_claims(1), share_excluded(4), numerator_basis`;
then when conditioned: `conditional_chi2(1), conditional_dof, p_null_calibrated (unrounded),
conditional_p (tight_p), thin_cell_share(4), null_watch_floor/null_material_floor/null_maximum/
null_draws` (published), `graded_by` (`"null-calibrated (conditioned on year totals)"` or
`"analytic χ², not calibrated ({note})"`), and when `cal.p_value(conditional) != tight_p(p_raw)`
also `recomputed_chi2(1), recomputed_dof, recomputed_p` — the unconditional recomputation shown as
a visible disagreement; else `graded_by = "analytic χ² — no cells to condition on"`.
`rejected = bool((cal.p_value(conditional) < alpha) if cal else raw_rejects)`.
`size = FindingSize(share_of_expected = 1.0 if rejected else round(share_excluded,4))`.
`method` is the long verbatim string at `d50_hypothesis.py:224-251`, with the conditional
cross-check sentence appended when the Pareto sums to the conditional statistic
(`abs(Σ contributions − conditional) < 1`):
`" The cells shown explain the statistic quoted: their contributions sum to the number in the
headline, not to the pooled figure."`

`detail`: `source = "chi_squared_test" if table is None else f"ae_spine:{measure}"`; rows =
`_top_cells` **when available**, otherwise the read-back `_top_cells_from_chi2(chi2)` which parses
the stored `TopContributors` JSON list of `{"Age","Gender","OccupationClass","Year"}` into
`{cell, actual: None, expected: None, contribution: None, share_of_chi2: None, cumulative: None,
conditional: 1}` — **the first 8 nominated cells only, with no sizes, deliberately** ("a
nomination without sizes must not read as though the top of the Pareto was shown"). `_top_cells`
sorts per-cell `(O − E·f_year)²/(E·f_year)` **descending**
(`np.argsort(-contribs, kind="stable")`), keeps
`label / actual(1) / expected(4) / contribution(3) / share_of_chi2(4) / cumulative(4)` capped at
40, `plot = {"kind": "pareto", "x": "cell", "y": {"key":"contribution","label":"(O−E)²/E
contribution"}, "cumulative": {"key":"cumulative","label":"cumulative share"},
"x_label":"cell, largest contribution first"}`, `columns` = the 6-entry `_COLUMNS` (Cell /
Actual(1) / Expected(4) / χ² contribution(3) / Share of χ²(4) / Cumulative share(4)),
`rows_total = table.cells`. `note` = `"Contributions are conditional on each year's own total, so
a whole-year movement is not counted as evidence here; the top cells are the cells that differ
from their year's shape. "` + `" ".join(why_bare)`.
`describe_null` appended when calibrated (§E.3).

**Non-rejecting or `ChiSquared <= 0` lines** get `_consistent_finding`: severity info, `found =
False`, `p_value = tight_p(p_raw)`, `evidence = ["chi_squared_test"]`, no `size`, headline
`f"{measure}: shape looks consistent with the assumption (χ²={chi2:,.0f} on {dof:,} d.f.,
p={tight_p(p_raw)}, Cohen's w = {cohens_w:.3f}, {power_note}); {cohort_note}"` where
`cohort_note` mentions `min(dof, cells_used)` cells behind it, or states the suppressed-cell count
when `share_excluded > 0`.

**No `chi_squared_test` frame** → one whole-report **caveat** finding
`id = "hypothesis|frame"`, `kind = KIND_CAVEAT`, `measure = ctx.scope or "All"`, severity info,
`what_it_tests` "Whether this goodness-of-fit read-back could be computed at all, and why not when
it could not." **No `Benefit` column** → per-line `_pooled_context_finding`: info severity,
`graded_by = "not graded — no cells to condition on"`, `rejected = False`, the transform's pooled
χ² read back unchanged with an empty `ae_spine` detail note.
Latent bug to mirror or fix knowingly: the `except` tuple in `_detect_cell_shape` references
`_cellshape._calibration_mod` / `_cellshape._rng_mod`, which do not exist, so a failure inside the
cell rebuild raises `AttributeError` out of the except clause and lands in `detector_errors`.

### B.8 `d60_period_shift.py` — detector id `period_shift`

`LABEL` = "First half of window against second half";
`CONFIG_DEPS = ("confidence_level","min_cohort_size")`; **`MIN_YEARS = 4`**.
`groupby("Benefit", sort=False)`; `id = f"period_shift|{measure}"`; `tests_run = 1`.
Cohort filter as §B.2 (`usable = block if len(filtered) < 4`), sorted by Year; `continue` if
still `< 4` years. **`middle = len(years) // 2`** (integer floor), `early = rows[:middle]`,
`late = rows[middle:]`, `midpoint_year = int(years[middle-1])`. Skip the line when
`two_rate_test(late_claims, late_expected, early_claims, early_expected, phi).adequate` is False.
Halves' CIs come from **`_scoring.oe_table_with_ci`** on the half totals (SPEC-core §B.4), then
dispersion-widened. `excess_claims = late_claims − (early_ae × late_expected)`.
Grading: `calibrated_p = floors.p_value(test.chi_squared)` off the `"period_shift"` test (§C.3),
fallback `test.p_value` + `graded_by = f"χ², not calibrated ({note})"`;
`material` if `calibrated_p <= alpha/10`, `watch` if `< alpha`, else `info`.
No interval cross-check here (no `cross_check`).

Headline = `f"{measure}: {first_early}–{last_early} ran at {early_ae:.3f}× and {first_late}–
{last_late} at {late_ae:.3f}×, a factor of {ratio:.3f} between halves (calibrated p=
{calibrated_p:.4f}, counting-error p={test.p_value:.4f})"` + `"; the window average is
summarising two different regimes."` when `calibrated_p < alpha` else `"; halves are consistent."`
+ `f" The later half is {excess_claims:+,.0f} claims off the earlier half's level."`

`statistics`: `early_years` (`"YYYY-YYYY"` string), `late_years`, `early_ae`(4), `late_ae`(4),
`ratio_late_over_early`(4), `chi_squared`(**2**), `p_value`(**6**), `p_null_calibrated`(6),
`graded_by`, published floors, `alpha`(6), `early_claims`(1), `late_claims`(1),
`early_expected`(1), `late_expected`(1), `dispersion_phi`(3), `early_lower_ci`/`early_upper_ci`/
`late_lower_ci`/`late_upper_ci`(4, widened), `early_person_years`/`late_person_years`(1),
`excess_claims_vs_early`(1), `expected_at_early_rate`(1), `midpoint_year`(int), `years_used`,
`years_dropped_by_min_cohort`, `sensitive_years`, `worst_year`, `worst_year_p`.
`size = (excess_claims, share = |excess|/expected_at_early_rate, exposure = Σ PersonYears over
both halves)`.

Sensitivity is **two** leave-one-out passes (early rows with the late totals fixed, then late rows
with the early totals fixed), union of `sensitive_years` **sorted ascending**, `years_tested`
summed, and the worst pass chosen by the tuple `(shift, −worst_year, worst_p, worst_year)`
compared with `>` — so on a shift tie the **later** year wins here (opposite of §B.0's earliest-
wins rule; `leave_one_out`'s own `worst_year` is what gets compared).
Note `_sensitivity` passes raw `ClaimCount`/`ExpectedClaims` **without** NaN→0.

`method` = "Split fixed at the midpoint of the year span (not data-selected), then a two-rate
Poisson deviance test of the later half against the earlier, divided by the line's measured
dispersion φ={phi:.2f}, judged at α={alpha:g} (MATERIAL below α/10) against the line's own null:
{floors.describe()}. The split is not searched, so unlike a break search there is no multiplicity
for the calibration to absorb — what it buys here is the line's actual scatter rather than an
assumed one. Each half's own {level_pct} Byar interval alongside. Years below the minimum cohort
are excluded when enough remain; the count excluded is stated. Sensitivity = the same test with
one year deleted at a time, the split held at {midpoint_year}."

`detail`: plot `kind="series"`, band, `segments` = the two fitted half-levels
(`{y: early_ae(4), from_x: first year, to_x: midpoint_year, label: f"first half fitted
{early_ae:.3f}"}` / late counterpart), `markers = [{x: midpoint_year, label: "fixed midpoint"}]`,
`y_unit="A/E"`. Rows `{year, ae(4), lower_ci(4), upper_ci(4), claims(1), expected_claims(1),
person_years(1)}` — note this detector rounds row claims to **1** decimal, others to 1 too but
`level`/`trend` use 1; the `columns` list uses `decimals: 0` for claims, so the column descriptor
and the row value disagree (`columns` "Year" unit is `"years"` here, `"year"` elsewhere). Copy
exactly. Long `note` at `d60_period_shift.py:228-238` explains the fixed split and why it may
legitimately disagree with the changepoint card.

### B.9 `d70_concentration.py` — detector id `concentration`

`LABEL` = **"Concentration of excess claims"**; `CONFIG_DEPS = ("min_cohort_size",)`
(**no `confidence_level`** — nothing here is graded against α);
**`TOP_N = 3`**, **`CONCENTRATED_SHARE = 0.6`**, **`MODERATE_SHARE = 0.4`**,
**`MIN_LEVELS_TO_JUDGE = 4`**.
`kind = "descriptive"`, **`tests_run = 0`** ("these are size bands, not tests: nothing here has a
p-value"), so it never enters the §C.2 family count and never reaches §D's stream gate.
Input: `ctx.by_factor()`; `usable = frame[MeetsMinCohort != False]` with **fallback to the whole
frame when empty**; groups `usable.groupby("Benefit", sort=True)`.

Per line: `Deviation = ClaimCount.fillna(0) − ExpectedClaims.fillna(0)`,
`Excess = clip(Deviation, lower=0)` — **favourable cells are floored at zero so they cannot mask
adverse concentration**; `total_excess = Σ Excess`; `continue` when `total_excess <= 0`.

```
share_top = top_share(excess, 3)          # §B.0
spread    = gini(excess)                  # §B.0 — Gini OF THE EXCESS, not of the claims
ordered   = block.sort_values(["Excess","Level"], ascending=[False, True], na_position="last")
leaders   = ordered.head(3)
favourable_total = Σ clip(Deviation, upper=0)      # a negative number
```

| first matching | severity | `reading` |
|---|---|---|
| `share_top >= 0.6` **and** `len(block) >= 4` | material | `"the excess is concentrated in a few levels, so a targeted look is warranted"` |
| `share_top >= 0.4` | watch | `"moderately concentrated"` |
| else | info | `"broadly spread across levels, which points at the basis not the mix"` |

`id = f"concentration|{measure}"`, `subject = f"{measure} excess concentration"`.
Headline = `f"{measure}: {total_excess:,.0f} excess claims over assumption are spread across
{len(block)} levels with Gini {spread:.2f}; the top 3 hold {share_top:.0%} — {named} — and
{reading}."` where `named = "; ".join(f"{Dimension}={Level} (+{Excess:,.0f})" for the top 3)`.
`statistics`: `total_excess_claims`(1), `levels`, `gini_of_excess`(4), **key is
`f"top{TOP_N}_share"` → `"top3_share"`**(4), `largest_level`, `largest_level_dimension`,
`largest_level_excess`(1), `adverse_levels = count(Excess > 0)`, `top_levels` (list of
`{dimension, level, excess(1)}`), `claims_total`(1), `expected_claims_total`(1),
`favourable_deviation_claims`(1, negative), `pooled_dimensions = (ctx.is_split is False)`.
`size = FindingSize(excess_claims = round(total_excess,1), share_of_expected = round(total_excess /
ΣExpectedClaims.fillna(0), 4) when that sum > 0 else None, exposure = round(Σ PersonYears,1))`
— `exposure_unit` left the default `"policy-years"` even on the recovery line.
`evidence = ["ae_by_factor"]`.
`method` (verbatim) = "Excess = max(0, actual − expected) per level of the current cut; Gini and
top-3 share computed on that excess. Favourable cells are floored at zero so they cannot mask
adverse concentration — their total is reported separately as favourable_deviation_claims. Bands:
top-3 share ≥ 60% across at least 4 levels is a large concentration, ≥ 40% moderate. These are
size bands, not tests: nothing here has a p-value."
`detail`: `source="ae_by_factor"`; plot `{"kind":"pareto", "x":"level", "x_label":"Factor level",
"y":{"key":"excess_claims","label":"Excess claims"}, "cumulative":"cumulative_share",
"y_unit":"excess claims"}` — **`cumulative` is a bare string key here**, unlike d50/d70-elsewhere
where it is a `{key,label}` dict; the renderer must accept both. Rows (cap 40, `rows_total` =
full count) `{level: f"{Dimension}={Level}", excess_claims(1), deviation_claims(1),
cumulative_share(4), claims(1), expected_claims(1), person_years(1), credibility_z(3)}` with
`running` accumulating the clipped excess. Columns: Level / Excess claims(0) / "Actual − expected"(0)
/ Cumulative share (unit `"percent"`, **no decimals**) / Actual(0) / Expected(0) / Person-years
(unit `"policy-years"`, no decimals) / Credibility Z (unit `"ratio"`, no decimals).
`note` = `"Bars are each level's excess over expectation; the line is the running share of the
total, so a steep line that flattens early is concentration and a shallow line is a basis
problem."` + (`" The current cut pools several unrelated dimensions, so 'levels' here mix factors
that are not comparable."` when `not ctx.is_split`).

### B.10 `d80_recovery.py` — detector id `recovery`

`LABEL` = "IP termination against the assumed curves";
`CONFIG_DEPS = ("confidence_level","min_cohort_size")`; **`MATERIAL_DRIFT = 0.30`**,
**`EXPOSURE_UNIT = "disabled claim-years"`**, **`MIN_YEARS = 4`**.
First line: `if not ctx.covers("IP Termination"): return []` — on a benefits-only selection these
findings would be about something the page is not showing. Emits **three** findings, each
`measure = "IP Termination"`, `kind = "test"`, `tests_run` 1/1/`screened_count`.
`_UNIT_NOTE` (verbatim, appended to every note): `"Exposure on this line is disabled claim-years —
disabled claim-months ÷ 12, not policy-years — so it must never be compared with the incidence
lines' exposure or with the rates built on it. Only the A/E is comparable across lines."`

**1. `recovery|overall`** (`subject` "IP termination", `evidence ["recovery_summary"]`), from
`frame("recovery_summary").iloc[0]` with `float(x or 0.0)` coercion:
`phi = ctx.phi_for(line)`, `one_sample_test`, `dispersion_widened_interval`,
`ci_excludes_parity`, `interval_agrees_with_test`,
`direction = "slower than assumed" if ae>1 else "faster than assumed" if ae<1 else "on assumption"`.
**No null calibration here** — it grades the analytic `p_value` directly:
`info` if `agrees is None` (`"not measurable at this confidence"`), `watch` if `not agrees`
(`"the {level_pct} interval and the significance test disagree, so no verdict is offered"`),
`material` if `p < strong` (`"materially {direction}"`), `watch` if `p < alpha`
(`"{direction} at the {level_pct} level"`), else `info` (`"consistent with the assumed curves"`).
Headline = `f"IP termination is running at {ae:.3f}× the assumed recovery curves ({claims:,.0f}
terminations against {expected:,.0f} expected over {exposure:,.1f} disabled claim-years), which is
{verdict}; {level_pct} interval {lower_q:.3f}–{upper_q:.3f}, p={p_value:.4g}. The book is
{claims-expected:+,.0f} terminations off the assumed curves."`
`statistics`: `ae, lower_ci, upper_ci` (widened, 4), `dispersion_phi`(3), `terminations`(1),
`expected_terminations`(1), `disabled_claim_years`(**2**), `observed_rate`(4), `assumption_rate`(4),
`deviance`(2), `p_value`(6), `exposure_unit`, `alpha`(6), `credibility_z`(4), `weighted_ae`(4),
`excess_claims`(1), `interval_excludes_parity`, `interval_and_test_agree`,
**`duplicates: "level|IP Termination"`** (the §F.4 cross-reference key), `cross_check = agrees`.
`detail` plot `kind="interval"`, one row, columns the 9-entry list; note ends with `_UNIT_NOTE`.

**2. `recovery|path`** (`subject` "IP termination path", `evidence ["recovery_by_year"]`), from
`frame("recovery_by_year")`, skipped when `len < 4` or columns missing; cohort filter with
fallback to all rows when `< 4` remain; `theilsen_slope` + `mann_kendall` on the ratios,
`return []` if either is `None`. `significant = kendall.p < alpha` (analytic, **no calibrated
floor**); severity `material` if `significant and |drift| >= 0.30` else `watch` if `significant`
else `info`. `leave_one_out(years, ratios, counts, alpha, _rank_p)` — the A/E series rides in the
observed slot, the counts are unused, and `_rank_p` returns `1.0` when Mann–Kendall returns `None`.
Headline = `f"Recovery A/E moved {drift:+.3f} over {years} years ({slope:+.4f}/yr, 95% trend
interval {lo:+.4f} to {hi:+.4f}/yr, τ={tau:+.2f}, p={p:.4f})"` +
`" — the recovery assumption is ageing."` if significant and drift>0 else `"."` if significant
else `"; no significant drift."`. `statistics` as listed at `d80_recovery.py:279-297`
(`slope_per_year` 5, `mann_kendall_p` 6, `terminations_window`, `expected_window`,
`disabled_claim_years` 2, sensitivity trio). `size` carries **exposure only** (no excess claims).
`detail` plot `kind="series"`, 7 columns, note `"The shaded band is each year's own Byar
interval, not the trend interval; wide bands mean a thin year, not a wild one. Years dropped as too
thin to test: {n}. " + _UNIT_NOTE`.

**3. `recovery|diagnosis`** (`subject = f"IP termination · Diagnosis = {worst}"`,
`evidence ["recovery_by_factor"]`): `by_factor["Dimension"] == "Diagnosis"` (fall back to the whole
frame when no Diagnosis rows), cohort filter with fallback, skip rows with `ExpectedClaims <= 0`,
`one_sample_test(claims, expected, phi)` with **the recovery line's φ** (diagnosis cells are thin
and inherit the line's scatter), `score = |ae−1| * max(z, 0.05)`,
`worst = max(screened, key=score)` (**first maximum wins on a tie**),
`bonferroni = min(1.0, worst.p * screened_count)` — **Bonferroni across diagnoses**, the only
explicit Bonferroni in the package, and it is *displayed only*: severity uses the raw p
(`material` if `p < strong` else `watch` if `p < alpha` else `info`).
`tests_run = screened_count`. `ordered = sorted(screened, key=(-|ae−1|, level))` for the table.
Headline = `f"The recovery assumption is keyed on diagnosis, and the widest gap is '{level}' at
{ae:.3f}× on {claims:,.0f} terminations vs {expected:,.0f} expected over {exposure:,.1f} disabled
claim-years (p={p:.4g}), the worst of {n} diagnoses screened."`
`statistics`: `diagnosis, ae(4), terminations(1), expected_terminations(1), p_value(6),
diagnoses_observed, alpha(6), deviance(2), disabled_claim_years(2), credibility_z(4),
weighted_ae, excess_claims(1), levels_screened, p_value_bonferroni(6)`.
`method` (verbatim) names the ranking rule and says "the Bonferroni-adjusted p is shown beside the
raw one and every diagnosis screened is in the table, with its exposure, so a gap on four
terminations is not mistaken for one on four hundred."
`detail`: `kind="bars"`, `x="diagnosis"`, `y={key:"ae",label:"Recovery A/E by diagnosis"}`,
`reference_y=1.0`, 9 columns incl. `deviance` ("Deviance vs 1.00", unit `"count"`, 2 decimals),
note as at `d80_recovery.py:503-508`.
Note the stray `"""Every diagnosis…"""` string literal between `phi =` and `by_factor =` — a
docstring in a function body position, i.e. a no-op statement; do not port it.

### B.11 `d90_lapse.py` — detector id `lapse` (**hidden by default**)

Skipped by the engine unless `show_lapse()` (§A.1). `LABEL` = "Policy termination pattern
(lapse; no assumed basis in bundle)"; `CONFIG_DEPS = ("confidence_level","min_cohort_size")`;
`_BAND_ORDER = ("<1 yr", "1-2 yrs", "2-5 yrs", "5-10 yrs", "10 yrs+")` (repeated from
`transform_01_termination.DURATION_LABELS` on purpose — alphabetical order puts "10 yrs+" before
"2-5 yrs"); **`_MIN_MEANINGFUL_DRIFT = 0.01`** (absolute lapse-rate points; gates existence only,
never severity). Inputs: `lapse_summary`, `lapse_by_year`, `lapse_by_duration`. **There is no
expected side**, so nothing here can be a deviation; a lapse finding would otherwise be the only
place an underwriter saw a lapse figure with no benchmark.
`_rank(band)` = index in `_BAND_ORDER`, else `len(_BAND_ORDER)` for an unknown band.
`_duration_rows(ctx, measure)` filters `lapse_by_duration` to `Benefit == measure` (always, per
benefit — pooling benefits once printed "400% of lapses" by summing four benefits' own 100%
shares), sorts by band rank, rows `{band, share_of_lapsed(4), lapses(0), mean_duration_years(2)}`.

**1. `lapse|nobasis|{measure}`** — per `lapse_summary` row where `ctx.covers(Benefit)` and
`AssumedLapseBasisInBundle` is **false** (`bool(...)`; a row with a real basis is skipped):
`severity = INFO` always, `kind = "descriptive"`, `tests_run = 0`,
`evidence = ["lapse_summary","lapse_by_duration"]`,
`size = FindingSize(exposure = round(TotalPersonYears,1), share_of_expected=None)`.
Headline = `f"{measure}: {lapsed:,.0f} of {attached:,.0f} attached policies lapsed
({LapseShare:.1%}) at a mean annualised rate of {MeanAnnualisedLapseRate:.1%}; the bundle carries
no assumed lapse basis, so there is nothing to be off by."` (`PoliciesAttached` / `PoliciesLapsed`
coerced `float(x or 0.0)`). `statistics`: `policies_attached`(0), `policies_lapsed`(0),
`lapse_share`(4), `mean_annualised_lapse_rate`(4), `median_duration_at_lapse_years`(2),
`mean_duration_at_lapse_years`(2), `person_years`(1), `assumed_basis_available: False`.
`method` = "Counts and central annualised rates from transform_01_termination. No benchmark exists
in the bundle, so this is a description of what happened, not a test of it against an assumption."
`detail` note = `"Two different denominators in the headline: lapse share is lapses ÷ attached
policies, the annualised rate is lapses ÷ person-years."`, 4 columns (Duration band/years,
Share of lapses/percent, Lapses/count, Mean years to lapse/years).

**2. `lapse|trend|{measure}`** — per `lapse_by_year.groupby("Benefit", sort=True)` with
`ctx.covers`; sorted by Year; `thin = count(MeetsMinCohort == False)`; the thin years are dropped
**only when ≥4 remain**. `theilsen_slope(years, AnnualisedLapseRate)` + `mann_kendall(rates)`,
`continue` when either is None. `significant = kendall.p < alpha`;
**`continue` when `not significant and abs(drift) < 0.01`**.
`severity = WATCH if significant else INFO` — **this detector can never produce `material`**, so
§D's stream gate applies to it whenever it does fire. `kind = "test"`, `tests_run = 1`.
`leave_one_out(years, rates, [1.0]*n, alpha, λc,e: mann_kendall(c).p or 1.0)`.
Headline = `f"{measure} lapse rate moved {drift:+.4f} (absolute) across {years} years, from
{rates[0]:.3f} to {rates[-1]:.3f} (Mann–Kendall p={p:.4g} against α={alpha:g})"` +
`"; the pattern is not stationary enough to price from a single rate."` if significant else
`"; broadly stationary."`
`statistics`: `slope_per_year`(6), `slope_lower`(6), `slope_upper`(6), `total_change`(5),
`first_rate`(5), `last_rate`(5), `mann_kendall_p`(6), `mann_kendall_tau`(4), `alpha`(6),
`years_observed`, `years_dropped_by_min_cohort`, `sensitive_years`, `worst_year`, `worst_year_p`.
`size = FindingSize(exposure = round(Σ PersonYears,1))`. `detail` plot `kind="series"`, `y_unit`
`"lapse rate"`, note "A lapse rate has no assumption to be tested against in this bundle; this is
a statement about movement, not about being off."

**3. `lapse|duration|{measure}`** — one per benefit from `_lapse_measures(ctx)` =
`sorted(set(lapse_by_duration.Benefit))` filtered by `ctx.covers`; skipped when no band has a
non-null `share_of_lapsed`. `peak = max(usable, key=share_of_lapsed)` (first maximum wins),
`total_lapses = Σ lapses`. `severity = INFO`, `kind = "descriptive"`, `tests_run = 0`,
`size = FindingSize(exposure = round(total_lapses,0), exposure_unit="lapses")` — the exposure unit
here is **"lapses"**, a third unit on the same screen. Headline = `f"{measure} lapse concentrates
in duration band {peak_band} ({peak_share:.1%} of its lapses, mean {mean_duration_years:.1f} years
to lapse) across {bands} bands and {total_lapses:,.0f} lapses."` `statistics`: `peak_band`,
`peak_share`, `peak_lapses`, `bands`, `lapses_total`(0). `detail` plot `kind="bars"`, `x="band"`,
no `note`.

### B.12 `dA0_coverage.py` — detector id `coverage`

`LABEL` = "Pricing coverage of the assumption tables"; **`CONFIG_DEPS = ()`** (nothing on the
sidebar moves it); **`WATCH_SHARE = 0.05`**, **`MATERIAL_SHARE = 0.15`**,
**`IMMATERIAL_UNMATCHED_SHARE = 0.005`**. Both branches are `kind = "caveat"`, `tests_run = 0`.
`_number(v, default)` uses `pd.isna` so an absent figure → `default` (and the *default differs*
per call site below).

**Branch 1 — table coverage**, per row of store frame `assumption_coverage`, skipped when
`not ctx.covers(measure)`:

```python
person_years        = _number(PersonYears, 0.0)
outside_age         = _number(AgeOutsideTablePersonYears, 0.0)
unmatched_occupation= _number(OccupationUnmatchedPersonYears, 0.0)
clamped             = bool(AgesClampedRatherThanDefaulted)
off_table = outside_age + unmatched_occupation
on_table  = max(0.0, person_years - off_table)
share     = off_table / person_years  if person_years > 0 else 0.0
severity  = MATERIAL if share >= 0.15 else WATCH if share >= 0.05 else INFO
reading   = "a large part of Expected is extrapolated, not tabulated" | "partly extrapolated" | "priced on-table"
handling  = "clamped to the table edge" if clamped else "defaulted outside the table"
```
`id = f"coverage|{measure}"`, `subject = f"{measure} pricing coverage"`.
Headline = `f"{measure}: {share:.2%} of {person_years:,.0f} person-years could not be priced
directly from the tables ({outside_age:,.0f} person-years outside the age table,
{unmatched_occupation:,.0f} with no occupation multiplier), handled by {handling} — so Expected is
{reading}."`
`statistics`: `person_years`(1), `person_years_on_table`(1), `person_years_outside_age_table`(1),
`person_years_occupation_unmatched`(1), `person_years_off_table`(1), `share_off_table`(**6**),
`ages_clamped` (bool). `evidence = ["assumption_coverage"]`,
`size = FindingSize(exposure = round(person_years,1))`, no plot-only extras beyond the bars.
`method` (verbatim) = "Coverage recorded during pricing by transform_00_ae: person-years whose
attained age or occupation fell outside the bundle's Layer-B tables. The share is
exposure-weighted, not Expected-weighted — this frame cannot say how much of the Expected claim
count the clamping moved, and the two are not the same number."
`detail`: `source="assumption_coverage"`, 3 fixed rows
`{basis:"On the tables"|"Outside the age table (clamped)"|"No occupation multiplier", person_years,
share(4) or None}`, `rows_total=3`, columns Basis / Person-years (unit `policy-years`) /
Share of exposure (unit `percent`), plot `{"kind":"bars","x":"basis","x_label":"How the exposure
was priced","y":{"key":"person_years","label":"Person-years"},"y_unit":"person-years"}`,
`note` = `"This is about the pricing tables, not the experience. An A/E with a large clamped share
is weaker evidence about the underlying mortality than the same ratio priced entirely on-table."`

**Branch 2 — unmatched claims**, per row of `ctx.summary()` when that frame has an
`UnmatchedClaims` column; `unmatched = _number(UnmatchedClaims, NaN)` and the row is **skipped when
NaN (recovery lines have no cell-matching step) or `<= 0`**:
`share = unmatched / claims if claims > 0 else 0.0`;
`severity = MATERIAL if share >= 0.15 else WATCH if share >= 0.05 else INFO` (the source has a
redundant fourth branch that also yields INFO below 0.005 — three outcomes, not four).
`id = f"coverage|claims|{measure}"`, `subject = f"{measure} unmatched claims"`.
Headline = `f"{measure}: {unmatched:,.0f} of {claims:,.0f} claims fell outside a priced cell
({share:.2%}) and are counted in actual but not in expected"` + (`", a share immaterial to the
priced Expected."` when `share < 0.005` else `", which inflates A/E by roughly that share."`).
`statistics`: `unmatched_claims`(1), `claims`(1), `share_unmatched`(**6**),
`immaterial_below` (`0.005`). `size = FindingSize(excess_claims = round(unmatched,1),
share_of_expected = round(share,4))`.
`detail`: 2 rows `{basis:"Matched to a priced cell"|"Outside every priced cell", claims, share(4)}`,
`rows_total=2`, plot omitted, `note` = `"Unmatched claims sit in Actual and not in Expected, so
they push A/E up by construction rather than measuring experience."`

---

## C. Multiplicity & calibration

### C.1 There is **no** Benjamini–Hochberg step in this codebase

Grep the whole repo for `benjamini|hochberg|fdr|false discovery`: **zero hits** outside this
spec. The brief expects BH; the shipped engine does not implement it. Do not invent it in the
port — it would change every verdict. Multiplicity is handled by four *other* mechanisms, all of
which must be ported:

| Mechanism | Where | What it does |
|---|---|---|
| **Permutation p from a simulated null** | `_calibration.py`, `_cellshape.py`, `_pockets.py`, `_shapes.py` | replaces the optimistic χ² p with `(beaten + 1) / (draws + 1)` off that line's own null — a searched statistic is graded against what a search achieves on nothing |
| **Šidák family α per line** | `_materiality.family_alpha`, §C.2 | the WATCH tier must clear `1 − (1−0.05)^(1/tests_on_line)` |
| **φ dispersion divisor** | `_dispersion.py`, §E.1 | every deviance is divided by the line's measured over-dispersion before becoming a p |
| **Public test count** | `StatReport.tests_run`, `expected_by_chance` | the banner states `tests × α` expected-by-chance findings instead of silently hiding them |

If a future port wants BH, the honest hook is `apply_gates`' family loop (§D.1) — the family is
already computed there — but that is a **method change**, so it also requires a `METHOD_VERSION`
bump (§A.4).

### C.2 Family definition and α adjustment (`alpha_for`)

```python
WATCH_LINE_BUDGET = 0.05            # target: one spurious WATCH per 1/0.05 = 20 clean lines
def family_alpha(tests_on_line, alpha = WATCH_LINE_BUDGET):
    if tests_on_line <= 1: return alpha
    return 1.0 - (1.0 - alpha) ** (1.0 / tests_on_line)     # Šidák, NOT Bonferroni
```

Šidák was chosen deliberately: tests on one line are strongly correlated (one shock lights up
level, break and shape together) and Bonferroni pays for an independence the screen does not have.
Positive correlation makes the Šidák figure conservative, which is the safe side here.

**Family definition** (`_materiality.apply_gates:387-391`):

```python
family: Dict[str, int] = {}
for finding in findings:
    if graded_p(finding) is not None and not is_pocket(finding):
        family[str(finding.measure)] += 1
```

So a *family* = all findings on one `measure` (line) that (a) expose a gradeable p — first present
of `p_null_calibrated`, `calibrated_p`, `p_value`, `mann_kendall_p`, `p_vs_parity` — and (b) are
not pocket findings. A line with no such finding defaults to `family_tests = 1`.
**Pocket findings use a different family**: when their `graded_by` starts with
`"null-calibrated"`, `family_tests_for = int(statistics["levels_screened"] or family_tests or 0)`
— the number of levels screened is the number of chances the pocket really had, not the line's
test count.

α chain, end to end: `cfg.confidence_level` → clamped → `alpha = 1 − level` (engine
`alpha`, `round(…, 6)`, also stamped as `statistics["alpha_used"]`) → line-level verdicts judged
at `alpha` → `material` additionally needs the calibrated p ≤ `alpha/10` (§C.3 `grade`) or, for
uncalibrated tests, `p <= material_level(alpha)` — **`MATERIAL_ALPHA_DIVISOR = 10.0`** — →
WATCH additionally gated by `family_alpha(family_tests, 0.05)` (§D.1).

### C.3 Null floors (`_calibration.py`)

Constants: **`NULL_DRAWS = 2000`**, **`NULL_SEED = 20261028`**, **`MIN_YEARS = 6`**;
`NUL_LIKE_LEVEL = "level"`, `NUL_LIKE_FIT = "fit"`.

`for_test(ctx, line, test, *, years, observed, expected, phi, alpha, draws)` is **memoised on the
context** under key `f"{line}|{test}"`, so a detector and a later leave-one-out pass read the
*same* draws. Registered tests (`TESTS`):

| test | statistic string | statistic | level free? |
|---|---|---|---|
| `level` | "deviance/φ of the window total against the assumption" | `one_sample_test(ΣO, ΣE, phi)[0]` | **parity** (`NUL_LIKE_LEVEL`) |
| `period_shift` | "deviance/φ between the halves at the fixed midpoint" | `two_rate_test(ΣO[late], ΣE[late], ΣO[early], ΣE[early], phi).chi_squared`, `0.0` if not adequate; `middle = len // 2` | fit |
| `changepoint` | "best single break's deviance improvement/φ, split searched" | `best_single_changepoint(...)["deviance_improvement"] / max(1, phi)`, `0.0` if no split | fit |
| `trend` | "\|Mann–Kendall z\| of the A/E path" | `abs(mann_kendall(O / max(E,1e-9))["z"])`, `0.0` if `None` | fit |

`calibrate(...)` steps:

1. Keep rows where `O` and `E` are finite and `E > 0`; `n = kept`. **`n < 6` ⇒
   `calibrated=False`, `note = f"{n} usable years, 6 needed"`** — nothing is simulated.
2. `fitted_level = 1.0` if `level == "level"` else `max(ΣO / ΣE, 1e-9)` (1.0 if ΣE ≤ 0).
3. `sigma_sq = dispersion_variance(phi, observed) = max(phi-1, 0) * mean(1 / max(O, 0.5))` —
   the log-A/E year variance implied by φ. **This is the one written-down conversion.**
4. `null_paths(expected, level, sigma_sq, draws, seed)`: `base = max(E*level, 1e-9)`,
   `rng = default_rng(seed + 7919*len(base) + int(level*1000) % 1000)`, and per draw a **fresh**
   year effect `exp(N(0, sqrt(sigma_sq)))` then `Poisson(base * effect)`. Drawing one shared path
   and resampling around it is explicitly named as a bug — it measures one path's luck.
5. Apply the detector's **own** `statistic_of` callable to every draw (sharing the callable is
   the point; a re-implementation calibrates the re-implementation).
6. Floors from **order statistics**, not quantile interpolation
   (`floors_from(values, alpha, 10.0)` with `_tail_index(draws, tail) =
   max(1, min(draws, ceil(draws*tail)))`):
   `watch = sorted[-_tail_index(draws, alpha)]`,
   `material = sorted[-_tail_index(draws, alpha/10)]`, then **`material_floor = max(material,
   watch)`**; `maximum = values.max()`; `observed = statistic_of(real O)`.
7. `p_value(stat) = (count(values >= stat) + 1) / (n_values + 1)` — **cannot go below
   1/(draws+1) = 1/2001**. `None` when not calibrated (distinct from p = 1).
8. `grade(alpha, strong, stat)` → `MATERIAL` if `p <= strong`, else `WATCH` if `p < alpha`,
   else `INFO`; `None` if uncalibratable (caller must fall back to the analytic test **and say
   it did**). Conventional call: `grade(alpha, material_level(alpha))`.
9. `published(cal)` — when not calibrated returns
   `{"null_watch_floor": None, "null_material_floor": None, "null_maximum": None, "null_draws": 0}`
   (absent, never 0.0 — 0.0 reads as a threshold cleared effortlessly). When calibrated, each
   floor `round(…, 3)` plus `null_draws`.
10. Card strings, verbatim:
    `short()` = `f"a shapeless decade reaches {watch_floor:.1f} five times in a hundred and {material_floor:.1f} once in a thousand"`,
    or `f"no null could be simulated here ({note})"` when uncalibrated;
    `describe()` = `f"{line}/{test}: {statistic} — a shapeless decade reaches {watch:.1f} 5% of the time and {material:.1f} once in a thousand (max of {draws}: {maximum:.1f})"`.
    `note` = `caller_note + "; " if note else ""` +
    `f"level {'held at parity' if level=='level' else 'free'} under the null, σ={sqrt(sigma_sq):.3f}/yr from φ={phi:.2f}"`.

`summarise(calibrations)` (report note): `"no null calibration was measured; every threshold is
the χ² quantile"` when empty; otherwise
`"{done} test/line pairs judged against {draws}-draw nulls"` (+ `"; {skipped} not calibratable
({sorted distinct notes})"`) (+ `"; strictest material floor: {line}/{test}, which must clear
{material_floor:.1f}"`). `draws` is `max` over the calibrated entries, defaulting to 2000 — the
sentence can never claim a draw count no calibration used.

---

## D. Materiality and severity tiers

### D.1 Constants and gates

`_materiality.py` — verbatim constants:

| Constant | Value | Meaning |
|---|---|---|
| `MIN_MOVEMENT_CLAIMS` | **10.0** | excess claims a *movement* claim must be worth |
| `MIN_POCKET_CLAIMS` | **25.0** | excess claims a *cell/pocket* claim must be worth |
| `MIN_POCKET_SHARE` | **0.05** | pocket must be ≥ 5 % of its line |
| `WATCH_LINE_BUDGET` | **0.05** | per-line family α (§C.2) |
| `POCKET_DETECTORS` | `("factor_outlier", "hypothesis")` | detectors whose claim is about a pocket |
| `_INTERVAL_BASIS` | `"volatility"` | the claim graded on an interval, not a p |

```python
TOLERANCES = {          # smallest deviation, in each claim's OWN units, a pricing decision notices
    "level": 0.02,          # A/E, whole window
    "period_shift": 0.05,   # ratio between the halves
    "changepoint": 0.05,    # ratio across the break
    "trend": 0.06,          # total change across the window
    "shape": 0.05,          # the contest's own magnitude
    "recovery": 0.10,       # A/E deviation (NOT the arena's 1.25 curve multiple)
}
```

**`effect_of(finding)`** — the claim's size in its own units, read out of `statistics`:

| detector | expression |
|---|---|
| `level` | `abs(ae − 1)` from `statistics["ae"]`, else 0.0 |
| `period_shift` | `abs(ratio_late_over_early − 1)`, else 0.0 |
| `changepoint` | `abs(ratio_shift − 1)`, else 0.0 |
| `trend` | `abs(total_change or 0)` |
| `shape` | if `statistics["shape"] == "volatility"` → `abs(dispersion_phi − 1)`; else `abs(magnitude or 0)` |
| `recovery` | `abs((weighted_ae ?? ae) − 1)`, else 0.0 |
| `factor_outlier` | `abs(ae_vs_line − 1)` if present, else `abs(deviation_from_book or 0)` |
| `hypothesis` | `abs(cohens_w or 0)` |
| anything else | `0.0` |

**`pocket_share(finding, line_expected, line_claims)`** → `(share, basis_string)`:
`hypothesis` → `total_claims_in_test / line_claims` with basis
`"claims tested / claims in the line"` (else `None, ""`);
otherwise `abs(expected_claims) / line_expected` with basis `"cell expected / line expected"`
(else `None, ""`).

**`graded_p(finding)`** = first present of `p_null_calibrated`, `calibrated_p`, `p_value`,
`mann_kendall_p`, `p_vs_parity` (NaN-safe `_number`).
**`graded_on_interval(finding)`** = `statistics["claim_basis"] == "volatility"`.

`assess(finding, alpha, family_tests, line_expected, line_claims)` builds 0–3 gates. `excess =
abs(size.excess_claims)` if the finding has a `size`.

1. **Pocket gate** (only when `detector in POCKET_DETECTORS`) — collect the measurable ones:
   * `Gate("pocket", "≥ 25 claims", f"{excess:.0f} claims", excess >= 25.0)` — only if `excess` known;
   * `Gate("pocket share", f"≥ 5% of the line ({share_basis})", f"{share:.1%}", share >= 0.05)` — only if `share` known;
   * if **neither** is computable, one passing placeholder
     `Gate("pocket", "not judgeable from this finding", "no claim count and no line denominator published", passes=True)`.
2. **Size gate** (skipped for pockets, skipped when `graded_on_interval`), only when
   `TOLERANCES[detector]` exists:

   ```python
   Gate(name="size",
        bar=f"≥ {tolerance:.2f} in its own units and ≥ 10 claims",
        observed=f"{effect:.3f}, {excess or 0:.0f} claims",
        passes = effect >= tolerance and (excess is None or excess >= 10.0))
   ```
3. **Stream gate** — appended only when **all** hold: `severity == "watch"`, a graded `p`
   exists, a `family` α exists, `statistics["graded_by"].startswith("null-calibrated")`, and
   (`not pocket` or `family_tests_for` nonzero). `family_tests_for` is the line family count, or
   for calibrated pockets `levels_screened` (§C.2). Gate:

   ```python
   Gate("stream",
        bar=f"p ≤ {family:.4f} (one spurious watch every 20 clean "
            f"{'lines'|'levels'}, across {family_tests_for} tests on this {'line'|'level'})",
        observed=f"p = {p:.4f}", passes=p <= family)
   ```

`Materiality.passes = all(gates.passes)`; `failures` = the failing gates;
`why()` = `"; ".join(f"{gate.name} {gate.bar}, this is {gate.observed}")`.

**Deliberate non-gates, documented because a silent exception is a bug:** MATERIAL claims are
**not** stream-gated (correcting that tier would need p ≤ 1/6000, which a 2000-draw null cannot
resolve); analytic-χ²-under-overdispersion cell p's are not stream-gated unless their
`graded_by` says null-calibrated; interval-graded (volatility) claims are not stream-gated and
not size-gated; shape claims are not stream-gated because the contest's null has only 200 draws
so its smallest expressible p (1/201) is coarser than the correction.

**`apply_gates(findings, alpha, line_expected, line_claims)`** — demote, never delete:

```python
for finding in findings:
    if finding.severity not in ("material", "watch"): continue        # INFO is already context
    verdict = assess(finding, alpha=alpha, family_tests=family.get(measure, 1),
                     line_expected=line_expected.get(measure), line_claims=line_claims.get(measure))
    if verdict.passes:
        finding.statistics.update(verdict.statistics()); continue
    finding.statistics["withheld_from"] = finding.severity              # BEFORE the update
    finding.statistics.update(verdict.statistics())
    finding.severity = "info"
    finding.headline = f"{finding.headline} — not claimed: {verdict.why()}."
```

`Materiality.statistics()` keys (only those that apply): `materiality_effect` (round 4),
`materiality_passes` (1/0), `materiality_excess_claims` (round 1), `materiality_coverage_share`
(round 4), `materiality_family_tests` (int), `materiality_family_alpha` (round 6), and on failure
`materiality_withheld = why()`. **Important for the port:** the engine folds verdicts into
`findings` *before* `tests_run` is summed and before `sorted()`, so a demoted finding's
`size`/severity change reorders the card list.

`summarise_materiality(verdicts)`:
`"no claims to weigh"` / `"{n} claims weighed against size, pocket and watch-family standards;
none withheld"` / `"{n} claims weighed, {k} withheld as immaterial ({count} by {gate}, …)"`
(reasons sorted by gate name).

### D.2 Ownership folding

`_ownership.py` runs **before** `apply_gates`. Constants:

```python
ASPECT_DETECTORS = ("level", "period_shift", "changepoint", "trend")
ASPECT_FAMILY = {"level":"offset", "period_shift":"step", "changepoint":"step", "trend":"drift"}
CARD_FAMILY   = {"step":"step", "shock":"step", "drift":"drift", "volatility":"scatter", "flat":"offset"}
FAMILY_OWNER  = {"changepoint":0, "level":0, "trend":0, "period_shift":1}   # lower owns
```

`card_shape(f)`: the `statistics["shape"]` of a `detector == "shape"` finding whose severity is
`material`/`watch`, **excluding** `""` and `"flat"`; else `None`.
`_family_of(f)`: `CARD_FAMILY.get(shape, shape)` for a card, else `ASPECT_FAMILY.get(detector, "")`.

`apply_ownership(findings)` steps, in order:

1. `cards[measure] = (shape, id)` — last shape card per line wins (iteration order).
2. `claims` = findings whose detector ∈ `ASPECT_DETECTORS` **and** severity ∈
   (`material`,`watch`).
3. Group by `(measure, family)` — insertion-ordered.
4. Per group: if the line has a card whose family **equals** this group's family, the card owns
   and every member folds into it. Otherwise the members are sorted by
   `(FAMILY_OWNER.get(detector, 9), detector, id)`; `members[0]` owns, the rest fold.
   * Folding mutates each folded finding:
     `statistics["folded_into"] = owner_id`, `statistics["withheld_from"] = severity`,
     `severity = "info"`,
     `headline += " — not claimed separately: it is evidence for this line's {owner_label}."`
     (`owner_label` = `"shape finding"` when the card owns, else the owning detector id).
     `Fold(line, detector, into, shape, reason=f"both read {family} on this line")`.
5. **Different-family exception:** if the line's card family ≠ this group's family, add to
   `disagreements`:
   `f"{line}: {family} claimed by {', '.join(sorted(detectors))} while the shape card reads {card_shape}"`,
   and for every such claim set
   `statistics["shape_disagreement"] = f"{detector} reads {family}; this line's shape card reads {card_shape} — both are claimed because the screen cannot tell which reading is right"`.
   Contradicting families are **kept**, never averaged.
6. If any folds: `statistics["folded_evidence"] = "; ".join(_states(f) for folded findings)` and
   `statistics["folded_claims"] = count` onto the owner. `_states(f)` templates —
   `level`: `f"level: whole-window A/E {fmt(ae)}"`;
   `period_shift`: `f"period shift: halves {fmt(early_ae)} → {fmt(late_ae)}, ratio {fmt(ratio_late_over_early)}"`;
   `changepoint`: `f"changepoint: best break {fmt(break_year)}, A/E {fmt(ae_before)} → {fmt(ae_after)}"`;
   `trend`: `f"trend: {fmt(slope_per_year)}/yr over the window, τ {fmt(tau)}"`; else `f"{detector}"`.
   `fmt(v)`: `"—"` for unparseable/NaN; `str(int(v))` when integral and `1000 ≤ v ≤ 2200` (a year
   is an identifier, so never `2,020`); `f"{v:,.0f}` when `|v| ≥ 1000`; else `f"{v:.3g}"`.

Returns `(folds, sorted(disagreements))`. `summarise` = `"every line's claims were already one
claim"` / parts joined by `"; "`: `"{n} aspect claims folded into their line's shape finding"`,
`"{n} lines where a probe reads a different shape from the card, both still claimed"`.

### D.3 Severity assignment and ordering

There is **no global severity function** — each detector sets its own severity, using the
calibrated `grade()` when available (§C.3) and otherwise this convention:

```
found = statistic clears α                        (else found=False, severity "info")
severity = "material" if p <= alpha/10 else "watch" if p < alpha else "info"
```

Ownership (§D.2) then materiality (§D.1) both **demote to `"info"`** and append the reason to the
headline; nothing ever promotes. Display order is `StatReport.sorted()` =
`(-rank, -weight, detector, subject)` (§A.5) with
`weight = abs(first non-null of size.excess_claims, size.share_of_expected, size.exposure)`.
Severity icons `ⓘ / ▲ / ■` (§F.3). Kinds (`test` / `descriptive` / `caveat`) are orthogonal and
change the *wording*, not the icon: `KIND_HELP` says a descriptive finding's severity "grades
size, never significance".

---

## E. Concentration / ownership / cellshape / pockets / shapes helper maths

### E.1 `_dispersion.py` — the line's own noise floor φ

Constants: **`MIN_YEARS = 6`**, **`PHI_FLOOR = 1.0`**, **`PHI_CAP = 40.0`**,
**`_MAD_TO_SD = 1.4826`**, **`PHI_INTERVAL = 0.90`**, **`_CONTINUITY = 0.5`**,
**`STEP_DEVIANCE_FLOOR = 45.0`**, **`SECOND_STEP_FLOOR = 60.0`**, **`BIAS_DRAWS = 240`**,
**`BIAS_SEED = 20260921`**, **`BIAS_VOLUME = 1000.0`**.

Helpers:

* `_mad(v)` = `1.4826 * median(|v − median(v)|)`, `0.0` for an empty vector.
* `_poisson_deviance(O, E)` (array form, continuity-guarded):
  `obs = max(O,0) + 0.5`, `exp = max(E, 0.5)`, `2·Σ(obs·ln(obs/exp) − obs + exp)`.
  **Different from `_stats.poisson_deviance`** — this one always adds the 0.5 continuity guard to
  observed and floors expected at 0.5. Port both, do not merge them.
* `_fitted_deviance(O, E, levels)`: `shifted = levels − median(levels)`,
  `fitted = E·exp(shifted)`, `scale = ΣO / max(Σfitted, 1e-9)`,
  return `_poisson_deviance(O, fitted·scale)`.
* `_step_candidates(logged)`: for `cut in 2 .. n-2`, the piecewise-constant vector whose first
  `cut` entries are `median(logged[:cut])` and the rest `median(logged[cut:])`.
* `_best_segmentation(logged, O, E, breaks)`: `null_dev = _poisson_deviance(O, E)`, keep the
  candidate with the largest **gain** `null_dev − _fitted_deviance(...)` **strictly greater than
  the running best (initial 0.0)**. `breaks == 1` → the step candidates above. `breaks == 2` →
  `for cut in 2 .. n-4`, `for second in cut+2 .. n-2`, three segments of medians.
  Segments hold ≥2 years each: a one-year segment is a fitted outlier, not a shape.

`_best_shape(t, logged, O, E)` builds candidates `("constant", median, 0.0)`, and optionally
`("trend", intercept + slope·t, slope)` from `theilsen_slope(t, logged)`, plus
`("step", levels, 0.0)` when the one-step gain **> 45.0**, plus `("two steps", levels, 0.0)`
when the two-step gain **> 60.0** (the two-step is judged on **its own** floor, not as an upgrade
of an accepted one-step). Winner = `min(candidates, key = _mad(logged − levels))` — first
candidate wins a tie, i.e. `constant` beats everything on a draw. Returns
`(name, levels, mad, slope)`. (The source has a duplicated unreachable `return` after this —
ignore it.)

`_raw_phi` → `poisson_scale = sqrt(mean(1 / max(O, 0.5)))`; if `poisson_scale <= 0` or the
residual `scale <= 0` return **`(0.0, name, 0.0, slope)`** (0, not 1, so the bias divisor is not
applied to a degenerate line). Else `phi_raw = (scale / poisson_scale) ** 2`.

`_bias_factor(years)` — `lru_cache(maxsize=16)`, returns 1.0 when `years < 6`. Else
`rng = default_rng(BIAS_SEED + years)`, `t = 0..years-1`, `expected = [1000.0]*years`, and for
each of **240** draws: `observed = rng.poisson(1000, years)`,
`logged = ln((observed + 0.5) / 1000)`, `phi = _raw_phi(...)`; keep finite positive values.
If fewer than `120` survived → 1.0; else `1 / max(median(values), 1e-6)`.
Typical: ≈2.7 at ten years, ≈2.0 at fifteen. Volume-invariant by design.

`estimate(line, years, observed, expected)` — the public entry:

```python
keep = finite(years) & finite(obs) & finite(exp) & (exp > 0) & (obs >= 0)
n = kept.size; total_claims = Σobs; poisson_scale = sqrt(mean(1/max(obs,0.5))) if n else 0
if n < 6:        return LineDispersion(phi=1.0, credible=False, note=f"only {n} priced years, 6 needed")
if poisson_scale <= 0: return LineDispersion(phi=1.0, credible=False, note="no claims to measure scatter from")
logged  = ln((obs + 0.5) / exp)
phi_raw, model, scale, slope = _raw_phi(years, logged, obs, exp)
corrected = phi_raw * _bias_factor(n)
lower, upper = _phi_interval(corrected, max(1, n - 2))
upper = max(upper, lower, corrected)
phi = min(max(corrected, 1.0), 40.0)
phi_lower = max(1.0, lower) ; phi_upper = min(40.0, max(upper, 1.0))
```

`_phi_interval(phi_raw, dof)` — χ² interval: `tail = (1 − 0.90)/2`,
`high = chi2.ppf(1−tail, dof)`, `low = chi2.ppf(tail, dof)`; `1.0,1.0` when `dof<=0`,
`phi_raw<=0`, `high<=0` or `low<=0`; else
`(max(1.0, phi_raw·dof/high), phi_raw·dof/low)`.

`LineDispersion.to_dict()` keys and rounding — `phi` (3), `phi_raw` (3),
`phi_interval: [phi_lower(3), phi_upper(3)]`, `years`, `claims` (1), `residual_scale` (5),
`poisson_scale` (5), `shape_model`, `detrend_slope_per_year` (6), `credible`, `note`.
`uses_poisson_only = phi <= 1 + 1e-12`.
`describe()`: uncredible → `f"{line}: dispersion not estimated ({note}); tests stay plain Poisson"`;
poisson-only → `f"{line}: once its {shape_model} is allowed for, the years are no wider than
counting error (φ={phi:.2f} on {years} years)"`; else `f"{line}: after its {shape_model}, years
scatter {phi:.1f}× wider than counting error ({PHI_INTERVAL:.0%} interval {lo:.1f}–{hi:.1f});
evidence against the assumption is divided by that"`.

`for_line(ctx, line)` uses `by_year()` filtered to `Benefit == line`, **sorted by `Year`**, with
`ClaimCount`/`ExpectedClaims` NaN→0.0; empty/no `Year` →
`LineDispersion(line, phi=1.0, note="no per-year rows for this line")`.
`by_line(ctx)` iterates `ctx.summary().iterrows()`, line = `Benefit or Measure`, first occurrence
per line only, `try` around `summary()` → `{}` on error. **φ is always estimated from the whole
line, never a factor slice** — that is stated in method text wherever a cell test relies on it.
`summarise()` → `"No per-year rows were available, so every test stayed a plain Poisson test."`
or `"; "`-joined: `"deviances divided by {line} φ={phi:.1f}, …"`,
`"counting error only (lines)"`, `"not estimable on {lines}"`, else `"nothing measured"`.
Rows sorted by `-phi`.

### E.2 `_ownership.py`

Fully specified in **§D.2** (it is a severity/materiality rule as much as a helper).

### E.3 `_cellshape.py` — within-year conditional cell χ²

Constants: **`CELL_NULL_DRAWS = 1000`**, **`CELL_NULL_SEED = 20261028`**,
**`THIN_CELL_EXPECTED = 1.0`** (diagnostic only; nothing is dropped on it).

`cells_for(ctx, measure)` reads store key **`ae_spine`**, needs columns
`{Benefit, Actual, ExpectedClaims, Year}`, filters `Benefit == measure`, and keeps rows with
finite `Actual`, finite `ExpectedClaims > 0` and a parseable `int(Year)`. Per-cell label:
`f"Age {Age} · {Gender} · Occ {OccupationClass} · {Year}"`. `person_years = Σ PersonYears`
(a `None` from the numeric guard contributes 0). Rows are ordered by
`np.lexsort((labels, years))` — **primary key `years`, secondary key the label string** (`lexsort`
uses the *last* key as primary), so each year is a contiguous block and cells inside a year are
label-sorted. `unique_years, group = np.unique(years, return_inverse=True)` (ascending, so
`group` is non-decreasing after the lexsort), `bounds = indices where group changes`.
Returns `None` when the frame is missing/unusable or no cell survives.

`CellTable` derived values: `cells = len(expected)`, `total_claims`, `total_expected`,
`year_expected = np.add.reduceat(expected, bounds)`,
`degrees_of_freedom = Σ_{counts>1 & year_expected>0} (counts − 1)` where
`counts = diff(bounds + [n])`, and `thin_share = mean(expected < 1.0)`.

The statistic — **the whole point of this module**:

```
χ²_within = Σ_years Σ_cells (O − E·f_year)² / (E·f_year),   f_year = (Σ O in year)/(Σ E in year)
df        = Σ_years (cells_in_year − 1)
```

`conditional_chi2(counts, table)` supports `(cells,)` or `(draws, cells)`:
`factor = where(year_expected > 0, reduceat(rows)/year_expected, 0)`,
`scaled = expected[None,:] * factor[:, group]`, terms `(rows − scaled)² / scaled` **only where
`scaled > 0`**, summed per row. `contributions(table)` is the same on the real data, per cell,
so the displayed Pareto sums back to the quoted statistic (that identity is the detector's own
stated cross-check).

`calibrate(table, alpha, draws=1000, seed=20261028)` — `rng = default_rng(seed)`, draws Poisson
around `table.expected` in chunks of ≤256 rows, computes `conditional_chi2` per draw, then
`floors_from(values, alpha, 10.0)` (§C.3). Returns a `NullCalibration(test="cell_shape",
phi=1.0, sigma_year=0.0, calibrated=True, note = caller note or
f"{cells:,} cells across {years} years, {df:,} d.f. after conditioning on year")`.
`describe_null(cal, table)` = `f"{observed:,.0f} on {df:,} d.f. inside {years} years; the same
expectation with nothing planted reaches {watch:,.0f} five times in a hundred and {material:,.0f}
once in a thousand (max of {draws:,}: {maximum:,.0f})"`.
`summarise()` counts entries with `test == "cell_shape"` and names the strictest material floor.

### E.4 `_pockets.py` — a level conditioned on its own line

`POCKET_TEST = "factor_vs_line"`,
`POCKET_STATISTIC = "deviance of the pocket against its own line's year-by-year experience"`.

```
Ê_level = Σ_years  E_level,y × A/E_line,y
```

`line_year_ae(ctx, measure)` = `{year: claims/expected}` from `ctx.line_path(measure)`, keeping
only years with `expected > 0` and finite claims. `condition(ctx, measure, dimension, level)`
filters `by_factor_year()` on `Benefit == measure & Dimension == dimension & Level == level`,
skips rows with unparseable `Year`/`ExpectedClaims`/`ClaimCount` or `expected ≤ 0`, accumulates
`expected_all` over **every** usable year of the level, but keeps a year in the test only when
the line can describe it. So `parity_total = Σ` kept `E`, `expected_total = Σ E·A/E_line`,
`claims_year` = `ClaimCount` (NaN→0) for kept years, sorted ascending by year (`np.argsort`).
`coverage = parity_total / expected_all` (0 when `expected_all ≤ 0`) — the share of the level's
expectation that fell inside the line's describable years.
`ae_vs_line = claims/expected_total`, `ae_vs_parity = claims/parity_total` (both `None` when the
denominator ≤ 0). `describe()` = `f"{expected_total:,.0f} expected once {line}'s own A/E in each
of {len(years)} years is applied to this level's exposure in them"`.

`grade(ctx, measure, dimension, level, phi, alpha, draws=2000, pocket=None)` returns `None` (no
floor) when the pocket is `None`, `expected_total ≤ 0`, **`len(years) < 3`**, or
**`coverage < 0.5`**. Otherwise `calibrate(line=f"{measure} · {dimension}={level}",
test=POCKET_TEST, …, level=NUL_LIKE_LEVEL, statistic_of = λcounts →
poisson_deviance(Σcounts, expected_total) / max(1, phi), note =
f"{len(years)} years, {coverage:.0%} of the level's expectation inside the line's window;
expectation re-priced by the line's own yearly A/E")`. The pocket **inherits the line's φ** —
a 500-claim level cannot describe its own scatter.

### E.5 `_shapes.py` — the shape contest

Constants: **`MIN_YEARS = 6`**, **`MIN_BLOCK = 2`**, **`MIN_TAIL = 1`**,
**`LOCATION_COST = 1.0`**, **`NULL_DRAWS = 200`**, **`NULL_SEED = 20261020`**,
**`_MIN_SIGMA_SQ = 1e-6`**.

Data prep in `contest(line, years, observed, expected, calibrate=True, dispersion_phi=1.0)`:
`keep = finite(t) & finite(obs) & finite(exp) & exp > 0 & obs > 0` — **note `obs > 0`, strictly**:
a zero-claim year is dropped here, unlike in `_dispersion`. `n < 6` ⇒
`ShapeContest(interpretable=False, note=f"{n} usable years, 6 needed", best=ShapeFit(shape="flat",
label="not enough years"))`. Then `r = ln((obs+0.5)/exp)`, `t = 0..n-1` (labels are reporting
only), `counting_var = 1/max(obs, 0.5)`, `weights = 1/counting_var = max(obs, 0.5)`.

Fitters (all weighted, on `r`):
* `flat` → weighted mean of `r` (1 param);
* `drift` → WLS line `mean_r + slope·(t − mean_t)` (2 params), with
  `slope = Σw(t−t̄)(r−r̄) / Σw(t−t̄)²`; degenerate weight/`t` cases collapse to a constant;
* `step` (2 + 1·len(location) params) → one weighted mean per side of `cut = location[0]`;
* `shock` (2 + 1·len(location)) → one weighted mean inside `[start, end]`, one outside.

`_best_location` searches exhaustively against the no-location fit's weighted SSE
(`Σ(r − mean_r)²·w`), improving strictly (`< best − 1e-12`):
`step`: `cut in MIN_TAIL .. n-MIN_TAIL`; `shock`: `start in 0 .. n-MIN_BLOCK-MIN_TAIL`,
`end in start+MIN_BLOCK-1 .. n-MIN_TAIL-1`. The location is picked **once at counting-error
weights** and reused for both the pinned and free-variance fits.

Each shape is fitted twice — `volatile=False` (variance = counting) and `volatile=True` (two
passes: fit at `1/(counting+σ²)`, then `σ² = max(0, mean(resid²) − mean(counting))`, refit);
a volatile fit costs **+1 parameter**. `σ_year = sqrt(σ²)`; a fit with
`σ² ≤ 1e-6` is really a flat-variance fit (the `+σ=` suffix is suppressed).

```
loglik = −0.5 · Σ [ (r − fit)² / variance + ln(2π·variance) ]
qbic   = −2·loglik + params · ln(n)                        # quasi-BIC
baseline_qbic = min(qbic over the FLAT fits)               # shapeless best, volatile included
margin        = baseline_qbic − candidate.qbic             # what the shape bought
```

Candidates generated in order: `flat/pinned`, then for `shape in (drift, step, shock)` the pair
`(pinned, volatile)`, then `flat/volatile` — 8 fits.

Null calibration: `null_sigma_sq = max(dispersion_phi − 1, 0) · mean(1/max(obs, 0.5))` — the φ
published by §E.1, **not** a scatter re-fit here (a shapeless fit treats a real shock as weather,
so its null contains a fake shock no real shock can beat). `rng = default_rng(NULL_SEED + n)`;
`quiet_expected = max(exp·exp(median(r)), 1e-9)`; for each of **200** draws a **fresh**
`year_effect = exp(N(0, sqrt(null_sigma_sq)))`, `draws = max(Poisson(quiet_expected·effect), 0.5)`,
then `_search_margin` re-runs the whole contest **without** margins/labels
(`_score` only) and returns `min(qbic over flat fits) − min(qbic over all fits)`.
`calibrated_p = (count(null_margins >= margin) + 1) / (null_margins.size + 1)`
(never 0; floor = 1/201). `null_margin = quantile(margins, 0.95)`
(linear interpolation, numpy default) or 0.0 when `calibrate=False`.

Reporting derivations (needed for the card text):
`_window(shape, location, fit, labels)` → `(mask, first_year, last_year, baseline_log)` with
baseline = `0.0` for flat (the assumption), `fit[0]` for drift, `median(fit[:cut])` for step,
`median(fit[~inside])` for shock.
`excess_claims = Σ_{mask} obs − Σ_{mask} exp·exp(baseline_log)`.
`level = exp(median(fit))`, `baseline_level = exp(baseline_log)`.
`segments` = runs `{from_year, to_year, level: round(exp(median(fit[lo:hi+1])), 4)}` —
`(0,start-1),(start,end),(end+1,n-1)` for a shock, `(0,cut-1),(cut,n-1)` for a step, else the
whole window, skipping empty runs.
`magnitude`: flat `exp(median(fit))`; drift `exp(fit[-1]−fit[0]) − 1` (a **fraction of the
start**, not a log difference); step `exp(median(fit[cut:]) − median(fit[:cut]))`;
shock `exp(median(inside) − median(outside))`.
`direction`: `"up"`/`"down"`/`""` by the sign of the same quantity (flat: `median(fit)`; drift:
`fit[-1]-fit[0]`).
`label`: flat `f"flat at {exp(median(fit)):.3f}× assumption{noise}"`;
drift `f"drift {(exp(fit[-1]-fit[0])-1)*100:+.0f}% over {first}–{last}{noise}"`;
step `f"step at {first}: {before:.3f}× → {after:.3f}×{noise}"`;
shock `f"shock {first}–{last} ×{ratio:.2f}{noise}"`; where
`noise = f" +σ={sqrt(sigma_sq):.3f}/yr"` when `sigma_sq > 1e-6`, else `""`.

`ShapeContest`: `best = min by qbic`, `ranked()` sorted by qbic, `runner_up()` = first ranked
that is not `best` (**identity** comparison, so a duplicated fit object is not skipped),
`winner_is_shape = best.is_shape or best.describes_volatility` where
`describes_volatility = volatile and shape == "flat"`,
`shapeless_label` = the flat fit's own label or `"flat at counting error"`, and
`describe()` = `f"{line}: too few years to compare shapes ({note})"` /
`f"{line}: nothing beyond counting error and its own level"` / `f"{line}: {best.label}"`.
`noise_floor = mean(1/weights)`. `for_line`/`by_line` mirror §E.1 exactly (sort by `Year`,
NaN→0.0), except the contest's own `obs > 0` mask.

---

## F. Findings display mapping

The screen is `pipeline/slides/slide_05_statistical_screen/`: `__init__.py` (shell + tabs),
`_trigger.py` (button, cache key, staleness, status line), `_render_findings.py` (cards),
`_render_evidence.py` (generic chart/table drawer), `_format.py` (statistic → label/value/hint),
`_render_tables.py` (third tab). `ORDER = 50`, `LABEL = "Statistical Screen"`,
**`TABS = ("Calculated findings", "Other results", "Detectors and raw statistics")`**.
Every tab prints its own `_WHAT[tab_index]` paragraph then the fixed suffix
`" No AI is involved — every number is calculated deterministically from the bundle."`, then a
collapsed expander **"The {N} statistical models behind this screen"** listing each module's
`LABEL` / `INFERENCE` / `WHAT_IT_TESTS` (sorted by `DETECTOR_ID`, and the lapse entry only exists
when `show_lapse()`).

### F.1 Screen shell, trigger and banner

`render_trigger`: `build_context(store)` builds `StatContext(store, AnalysisConfig.from_store(store),
scope = selected_measure(store), factor = selected_factor(), fingerprint =
session_state["_bundle_fingerprint"]`) — **the scope and factor come from session state, not the
slide contract** (§A.2). `key = report_key(ctx)`; a cached report whose `key` equals this is
`fresh`, otherwise `stale`. With no cached report it tries the derived store (`retrieve`, dropped
when its key differs). Controls: **"Calculate statistics"** (primary) + checkbox
**"Recalculate when view changes"** (default **off**, help "Off by default so a manual result is
not replaced mid-investigation."). Recompute happens on press or when `auto and not fresh`.

Status line (the banner the brief names), verbatim:

```python
f"{len(report.findings)} findings "
f"(■ {counts['material']} · ▲ {counts['watch']} · ⓘ {counts['info']}) "
f"from {len(report.detector_run)} detectors · {report.tests_run:,} tests at "
f"α={report.alpha:g} · {report.duration_ms:.0f} ms at {report.created} · key `{key[:10]}`"
f"{whence}"
```
(`whence` = `" — retrieved from the store, calculated {created} in {ms} ms, recorded as run #{run_id}"`
when served from the derived store). Icons come from `SEVERITY_ICON = {info:"ⓘ", watch:"▲",
material:"■"}`; **`▼` does not exist anywhere in this codebase** — the brief's "▲▼■" is ▲/■/ⓘ only.
Stale variant: `st.warning("Findings are **stale** — " + "; ".join(moved) +
". Press the button to recalculate; nothing below has been recomputed.")` where `moved` lists
`f"significance (calculated at α={report.alpha:g}, now α={current_alpha:g})"` and
`"the selected view"`. Detector failures always surface: `"Detector(s) failed and reported no
findings: `k` — v; …"`. Below the trigger: `record_note` caption
(`"Recorded as run **#N** · previous run of this view #M on YYYY-MM-DD (`file`)."`) and the
movement expander.

### F.2 Card anatomy

`render_findings(report, store, scope="material"|"other")`:

* `in_scope = ("material",)` or `("watch","info")`; findings come from `report.sorted()` (§A.5)
  filtered by severity — **the same report is split, nothing is dropped**.
* **Material tab strip** (5 `st.metric`s): `Findings` = `len(findings)`, `Material`, `Watch`,
  `Context`, `Size of largest` = `_biggest` = `f"{excess:+,.0f}"` of the largest
  `|size.excess_claims|` or `"—"`. Each has a specific `help` string (port them; they state the
  α/10 and α thresholds in words).
* **Banner caption (material tab)** — verbatim:
  `f"{counts['material']} material · {counts['watch']} watch · {counts['info']} context from {len(report.detector_run)} detectors · **{report.tests_run:,} tests at α = {report.alpha:g}** (a book that matched its assumption exactly would still produce about {report.expected_by_chance:g} of these by chance)."`
* **Other tab caption** — `"**{n}** results the screen did not judge material — {watch} watch,
  {info} context — of {total} in the run. The **{material}** material ones are on the
  **Calculated findings** tab. …"`.
* Empty states: material → `"No finding on this view reached the material threshold. The other
  results are on the **Other results** tab."`; other → `"Nothing here the screen judged watch or
  context."`
* **Cards** = `_cards(visible)` grouped by `(_TOPICS[detector] or "Other", measure)`;
  card sort key `(-maxRank, _TOPIC_ORDER.index(topic), -maxWeight, measure)`; findings inside a
  card sorted `(-rank, detector)`. `_TOPICS`: `shape → "What shape the deviation has"`,
  `level → "Sitting against the assumption"`, `trend|changepoint|period_shift →
  "Movement across the window"`, `recovery → "Recovery experience"`, `hypothesis →
  "Does the assumption's shape fit"`, `factor_outlier|concentration → "Where the excess sits"`,
  `evidence|coverage → "What this data can support"`, `lapse → "Terminations"`.
  `_TOPIC_ORDER` is that list in that order ("What shape…" first).
* Card header `#### {topic} — {measure}` + caption `"{found} supporting result(s) · {tests}
  test(s) run to get here"` (`tests = Σ max(1, tests_run)`), then `_graph_blocks`.
* `_graph_key` = sha1 of `{plot minus title, rows}` (or `{columns, rows, source}` when there is
  no plot): findings whose figures are **pixel-identical** are grouped, their comment lines are
  printed one after another, then one shared figure with the caption `"The {N} results above
  share this one figure."`.
* `_render_one`: colour rule `#c0392b` material / `#e5a50a` watch / `#b0b7bd` context drawn as a
  4 px left border around `_plain`; then the chart (or table if no plot); then `_render_comment`.
* **Plain line** `_plain` = `**{measure}** {cut} {phrase} {span}` where `cut` comes from
  `_line_and_cut` (split `subject` on `" · "`, else `statistics.dimension = statistics.level`,
  else `"Overall"`) and `phrase` from `_phrase` — `_INSIGHT` names each detector's question
  ("Level against assumption", "Drift across the window", "Best single break", "First half
  against second", "Shape of the deviation", "Assumed shape tested", "Where the excess sits",
  "Level standing out in its line", "What the data can support", "Pricing coverage",
  "Termination against the assumed curve", "Policy terminations"), and the shape words map
  `{drift→drift, trend→drift, shock→spike, break→step, step→step, spike→spike}` with up/down from
  `magnitude`/`slope_per_year`/`ae_after−ae_before`/`late_ae−early_ae`. Examples produced:
  `**TPD** overall drift up 2015 to 2024`, `**IP** Occupation Class = 5 level above assumption`,
  `**CI** overall spike up 2020 to 2022`.
* **Details expander** `Details — {question}`: `**What was found** — {headline}` then `_detail`:
  meta caption `"{Material|Watch|Context} · `detector` · {Tested|Descriptive|Caveat}[ ·
  {size.one_line()}][ · {tests_run} tests behind this]"`, `_Asking: {what_it_tests}_`,
  `kind_line` (`"Tested against α = {α} — p-value below α means the data rejects the assumption."`
  / `"Descriptive — measured, not tested. Nothing here is significant or not."` /
  `"Caveat about the evidence — it weakens other findings rather than describing experience."`),
  then `**The numbers** · {95% interval}` bullet list from `format_statistics`, then
  `Evidence rows ({n})` expander, then `**How it was calculated** — {method}`, then
  `**Source frames** — `key`` plus the first 8 rows of each referenced store frame, then
  `"Same fact as `{duplicates}` — restated on this line's own basis."` and `**Raw values**` JSON.
* Warnings above the fold: `cross_check_warning` (see §F.3) and `_sensitivity_note`
  `"Deleting {years} changes this verdict. The largest move comes from deleting {worst}."` (icon 🔍).
* `clean` block (Other tab only): expander `"Tests that came back clean ({n})"` with a dataframe
  of `{Line, Cut, Question, Period, Tests}` for every finding with `found is False`.
* Knowledge toggle + LLM backlink caption per finding (record layer; port only if the record is
  ported).

### F.3 Colour / severity / materiality coding

| severity | label | icon | rule colour |
|---|---|---|---|
| `material` | Material | **■** | `#c0392b` |
| `watch` | Watch | **▲** | `#e5a50a` |
| `info` | Context | **ⓘ** | `#b0b7bd` |

The same colour is used for the left border, the chart series/bars, and the interval markers.
`KIND_LABEL = {test:"Tested", descriptive:"Descriptive", caveat:"Caveat"}` is shown beside it and
never changes colour. Chart extras: fitted segments `#c0392b` width 3, bands
`rgba(31,119,180,0.13)`, reference/fit/marker grey `#6b7480`, composition palette
`["#1f77b4","#e5a50a","#c0392b","#2ca02c","#7f7f7f"]`; height 300, margins `l48 r24 t44 b36`,
`hovermode = "x unified"` for series/step else `"closest"`; reference line `y = spec.reference_y`
dotted with `reference_label` (defaults to `f"{reference:g}"`); markers are dashed vertical lines.
Titles default to `spec.y.label`. `showlegend` only when `y2`/`cumulative`/`parts`/composition.
A chart that fails to build renders `"⚠︎ This finding's chart could not be drawn ({type}: {exc}).
The table below has the same numbers."` — **never** throws.

Materiality is not a colour: it shows as demoted-to-`info` cards plus the
`materiality_withheld`/"Withheld as immaterial" statistic row, the `"Claimed as"` row naming the
tier before the gate, and the third tab's "Detected, not claimed" table (§F.5).

`format_statistics(finding, confidence)` ordering and formatting, exactly:
`[k for k in _PRIORITY if in stats] + sorted(rest)` — priority head is
`p_null_calibrated, calibrated_p, null_watch_floor, null_material_floor, null_maximum, graded_by,
chi2_within_year, df_within_year, cells_thin_share, shape_disagreement, folded_into,
folded_evidence, ae_vs_line, deviance_vs_line, expected_vs_line, excess_vs_line, p_value,
mann_kendall_p, p_vs_parity, p_vs_rest_of_book, ae, lower_ci, upper_ci, book_ae, claims,
expected_claims, excess_claims, person_years, credibility_z`; everything else **alphabetically**.
Labels/units come from the `_LABELS` map (`_format.py:46-157` — copy all ~110 entries verbatim;
a few entries are bare strings, e.g. `"folded_into": "Folded into"`, and multi-part tuples join
their hint with a space). Unknown keys are `_prettify`d (`_`→space, capitalize), never hidden.
Value rendering `_text`: `None`/NaN → `"not available"`; bool → `yes`/`no`; list → comma-joined
or `"none"`; dict → `k=v` joined. p-keys (`p_value, mann_kendall_p, p_vs_parity,
p_vs_rest_of_book, worst_year_p`) → `f"{p:.2e}"` when `< 1e-4` else `f"{p:.4f}"`, then
`f"{shown}  ({'under'|'above'} α = {α:g})"`. `interval_excludes_parity` / `*_ci` /
`ae*` / `*_ae` / `ratio_shift` / `deviation_from_book` / `credibility_z` / `gini_of_excess` /
`chi2_per_dof` / `cohens_w` / `detectable_w` → 3 dp; keys containing `share|precision|lapse_share|
lapse_rate|share_of` → `.1%`; `|v| ≥ 1000` → `,.0f`; integral → `int` with thousands separator;
else `%.4g`. `α` shown = `stats.alpha or stats.alpha_used or 1-confidence`.
`cross_check_warning`: `False` → `"The confidence interval and the significance test disagree, so
this finding does not claim the experience is off its assumption. Treat it as a defect to
investigate, not as a result."`; `None` **and** `kind == "test"` → `"No independent check was
available for this figure."`

### F.4 Tab placement rules (Calculated findings vs Other results)

Purely `severity ∈ ("material",)` vs `severity ∈ ("watch","info")` after **all** demotions
(ownership §D.2, materiality §D.1) — so a folded or withheld finding lands on the **Other
results** tab with its `withheld_from` and `withheld…` statistics visible. `found is False`
findings appear **twice** on the Other tab: nowhere in the ranked cards (they are excluded from
`found` blocks and reported as `"Nothing to report on this line — {questions} came back inside
noise."`) and again in the "Tests that came back clean" table. `Size of largest`, the metric
strip and the banner always describe the **whole run**, not the tab.

### F.5 "Detectors and raw statistics" tab

`render_tables(report)` — every widget:

1. `st.subheader("Detectors run")` then a dataframe with **exactly these columns**:
   **Detector, Status (`"ok"`/`"failed"`), Time (ms), Findings, Tests run, Material, Watch,
   Kind of claim, Error** — rows for the union of detectors that produced findings,
   `detector_run` and `detector_errors`, `sorted()`. `Time (ms)` from `detector_ms`
   (missing → `0.0`); `Kind of claim` = sorted distinct `KIND_LABEL`s or `"—"`; `Error` =
   `detector_errors.get(id, "")`.
2. Five metrics: `Total time (ms)` (`f"{duration_ms:.0f}"`), `Detectors ok`, `Detectors failed`,
   `Findings`, `Tests run` (`f"{tests_run:,}"`).
3. Caption: `"Calculated at {created} for measure `{scope}` / factor `{factor}`, bundle
   `{fingerprint}`, at α = {alpha:g} ({confidence_level:.0%} confidence). Cache key `{key}`."`
4. Caption: `"A book that matched its assumption exactly would still produce roughly
   {expected_by_chance:g} findings at this α, because {tests_run:,} tests were run. Compare a
   count of findings with that number before calling it a signal."`
5. **"How noisy each line actually is"** — dispersion table, sorted by `-phi`: Line, Shape allowed
   for, Years, Claims (`,.0f`), `φ (dispersion)` (`:.2f`), `90% interval` (`lo–hi` or `—`),
   `Intervals widened ×` (`√max(1,φ)` `:.2f`), `What the screen did`
   (`"deviances divided by φ"` / `"plain Poisson test"` + `" ({note})"` when not credible), then
   `dispersion_note` and the fixed explanatory caption (`_render_tables.py:166-175`).
6. **"What nothing reaches, line by line"** — calibration table over `sorted(calibration)` keys:
   Line, Test, Statistic, `On this line` (`:.2f`),
   `Reached by {draws:,} nulls — 5%` (`:.2f`), `— 0.5%` (`:.2f`), `Verdict earned`
   (`material` if `observed > material_floor` else `watch` if `> watch_floor` else `nothing`);
   uncalibrated rows render `—` and `"not calibrated"`. Then `calibration_note` + the caption at
   `_render_tables.py:222-230`. **Note it compares with `>` while `grade()` uses `<=`/`<`** — port
   as written.
7. **"Detected, not claimed"** — materiality table (only when `materiality["weighed"]`): Line,
   Detector, `Size` (`:.3f`), `In claims` (`,.0f`/`—`), `Of its line` (`.1%`/`—`),
   `Bar it missed` = `"; "`-joined `"{bar} — this is {observed}"` for the **failing** gates;
   else `"Nothing was withheld: …"`. Then `materiality_note` + the tolerances caption listing
   every `TOLERANCES` entry sorted by name, the movement/pocket claim minimums and the pocket
   share, ending "Volatility is exempt from all three…".
8. **"One claim per line"** — ownership: `ownership_note`, a folded table (Line, Probe, Shape,
   `Became evidence for`, Why) + explanatory caption, then `st.warning("Two readings, neither
   dropped:")` with one `• {line}` caption per disagreement + its caption.
9. **`Raw statistics as calculated`** — one row per finding in `report.sorted()` with
   `detector, kind, severity, subject, size` (`size.one_line()`), `headline`, **then every
   statistic key prefixed `stat_`** (union of all keys across findings, so the frame is wide and
   sparse), rendered at height 420, with the caption warning that `stat_p_value` mixes different
   tests.
10. **Export**: `st.download_button("Download findings as JSON", data=report.to_json(),
    file_name=f"statistical_screen_{fingerprint or 'bundle'}_{key[:10]}.json",
    mime="application/json")` + the caption explaining that evidence rows are shown to people and
    never quoted by models. Empty report → `"Nothing calculated yet."`

**Only one export button exists** on this screen (JSON). No CSV/Excel export is present.

### F.6 Material-findings pack (the "material+watch" selection rule)

The LLM slide is `pipeline/slides/slide_06_llm_recommendations/`; the pack rule lives in
`StatReport.for_prompt(scope)` (`_schema.py:494-508`) driven by config
`prompt_findings` in `pipeline/insights/_config.py` — **default `"material+watch"`**.

`_SCOPE_SEVERITIES = {"all": None, "material+watch": ("material","watch"),
"material": ("material",)}`; `for_prompt(scope)` =
`render_text(include_method=False, severities=_SCOPE_SEVERITIES.get(scope))`.
An **unknown key yields `None` = everything** — a typo sends the whole block, never an empty one.
`ensure_statistics(store)` / `run_analyst` call `stats.for_prompt(llm_cfg.prompt_findings)`; the
scope is folded into the prompt cache key and recorded with the call, because the block is also
the exact list of figures a model is allowed to quote (narrowing it makes the unsourced-figure
check stricter). Documented cost: `material+watch` is 23 % of the block by characters,
26.3 s vs 41.0 s per call.

`render_text` output format, exactly (this is the JS porter's serialisation contract):

```
dispersion, what each deviance was divided by: {dispersion_note}
one claim per line: {ownership_note}
materiality gates: {materiality_note}
null-calibrated floors: {calibration_note}
- id={id} kind={kind} severity={severity} subject={subject} headline={headline} | k=v, k=v, …
```

Note lines appear **only when non-empty and always in that order**, and survive any narrowing.
Per finding: the four `k=v` pairs above, then `" | " + ", ".join(f"{k}={_num(v)}")` over
`statistics` **in insertion order** (so the port must preserve insertion order — a JS object with
string keys does), then `" | method=…" ` only when `include_method` (never for prompts).
Ordering: `render_text(limit=None)` iterates `self.sorted()` (§A.5); `worst(limit)` is
`sorted()[:limit]`. `_num` is §A.5's formatter. `detail` is **never** included.

## G. Gotchas for the JS port

**G.1 scipy → JS.** You need, at minimum: `chi2.sf` (§B.0 `_survival_chi2`, `two_rate_test`,
`chi_squared_from_counts`), `chi2.ppf` (φ interval, `detectable_w_alpha`), `norm.ppf` (Byar,
SPEC-core §B.4), `norm.sf` (Mann–Kendall two-sided p), `theilslopes` (slope + its
distribution-free interval), `ncx2.sf` + `chi2.ppf` (the non-central χ² power solve), and
`numpy.random.default_rng(seed)` — a **PCG64** generator whose Poisson/normal streams you cannot
reproduce in plain JS. Reproducing `NULL_DRAWS`/`BIAS_DRAWS`/`NULL_SEED` outputs bit-for-bit is
**not possible** without a PCG64 port; the floors will differ slightly run to run. Decide up
front: port PCG64 (vendored `pcg-forward` / reimplement from the spec) if cached-report
reproduction matters, or accept recomputed floors and bump `METHOD_VERSION`. Do **not** swap in
`Math.random()` and claim parity. Use
`erfc` (`Math.erfc` is not standard — `scipy.special.erfc` is used as the χ²₁ survival, and it is
**exact for that one case**, so keep it rather than a generic γ).
Suggested deps: `science-fiction`/`simple-statistics` only for the trivial parts; the χ² CDF/PPF,
`erfc`, ` gammaln` and `igammac` need a real implementation (Numerical-Recipes-style `gammp`/
`gammq` are already vendored in `_calibration._chi2_one_df`'s Python fallback and port directly).

**G.2 No Benjamini–Hochberg exists here** (§C.1). Do not add one "because stats needs it" — it
would silently change every watch/material verdict and the `tests_run` banner is the published
multiplicity statement.

**G.3 pandas behaviours that must be replicated.**

| Behaviour | Where | What to imitate |
|---|---|---|
| `groupby(sort=True)` vs `sort=False` | `trend`/`changepoint`/`concentration`/`lapse` use **sort=True** (ascending Benefit string); `shape`/`factor_outlier`/`period_shift` use **sort=False** (first-appearance order) | finding append order differs; `sorted()` at display hides it but `detector_run` order, card grouping and `_TOPICS` order do not |
| `df[mask]` with `block.get("MeetsMinCohort", True) != False` | trend/changepoint/period_shift/recovery | `NaN != False` is **True** → NaN rows are **kept**; only literal `False` is dropped |
| `fillna(0.0)` vs raw `.tolist()` | `line_path` and most sums fill NaN→0.0, but `trend`/`changepoint` read `AERatio` **unfilled**, and `period_shift`'s sensitivity passes unfilled claims/expected | a NaN ratio silently drops out of Theil–Sen/Mann–Kendall masks but poisons a plain sum |
| `float(row.get(k) or 0.0)` | `d00_level`, `d80_recovery` overall, `d40` | `or` fires on falsy only: `None`, `0`, `0.0`, `""` → 0.0, but **`NaN` is truthy and stays `NaN`**. JS `??`/`||` differ from both — write `(v == null || v === 0) ? 0 : Number(v)` and keep NaN |
| `Series.unique()` order | `d30`, `d70` `dimensions` | first-appearance, not sorted (`d70` sorts explicitly) |
| `sort_values` stability & `na_position` | `d70` `["Excess","Level"] asc [False,True] na_position="last"`; `d40` `["CredibilityZ","Level"] na_position="first"` | Python's `sort_values` uses a **stable** sort; JS `Array.sort` is stable too (ES2019+), but you must emulate `na_position` yourself |
| `np.argsort(-x, kind="stable")` | `d50` Pareto | ties keep original cell order |
| `np.unique(..., return_inverse=True)` | `_cellshape` | ascending unique + dense group ids |
| `np.lexsort((labels, years))` | `_cellshape` | **last key is primary** — sort by year, then label |
| `df.iterrows()` on `summary()` | level/evidence/recovery/coverage | row order = frame order, not sorted |
| `pivot_table`/`mean()` NaN handling | `_scoring.mean_nan` keeps `_ALLOWED_NAN_COLS = ("UnmatchedClaims",)` NaN (SPEC-core §A.6) | this is exactly why `dA0` distinguishes "absent" from 0 |
| `df.iloc[-1]` on a `sorted_values` copy | `d90_lapse` | the "latest year" is a **label**, not a position |
| `pd.to_datetime`/`int()` coercion | everywhere via `_number`/`_value` | distinguish "absent" (`pd.isna`, unparseable) from 0 |

**G.4 Numerical stability.**
`_survival_chi2` must use the survival function, not `1 - cdf` (SPEC-core §B.4), or a p of
1e-58 becomes 0. `tight_p` keeps `1.23e-37` printable; `round(p, 6)` elsewhere **does** collapse a
tiny p to `0.0` — the source really does both (`statistics.p_value = round(p,6)` in §B.1/B.2 but
`tight_p` in §B.5/B.7), so a tiny p can display as `p=0` in one statistic and `1.2e-37` in another.
`taylor_miller_log1p` is used once (detectable effect) and bails to `inf` → the caller returns
`None`; keep the guard. The `ncx2` bisection is **fixed 200 steps**, not tolerance-driven, so the
result is deterministic but not maximally accurate — reproduce the loop count, not a solver.
`_bias_factor` and `floors_from` use **order statistics** with `ceil`, never interpolation;
`NullPath quantiles` in `_calibration` pass no `interpolation` (numpy linear default) and
`_shapes.null_margin_95` too — do not "improve" them.
Never divide by a zero denominator without the explicit `> 0` guard the source uses; several
detectors deliberately return `None`/`0.0`/"not measurable" instead of NaN, and `FindingSize`
treats NaN as **absent** when sorting (§A.5) — a NaN that leaks into `weight` sorts before every
number in Python and breaks in JS.

**G.5 Determinism traps.**
`now_stamp()` is **local** time with no zone. `detector_ms` uses `perf_counter` (never
reproducible — exclude from equality tests, as the ledger does). `np.random.default_rng` seeds are
fixed constants (§C.3, §E.1, §E.3, §E.5) — keep them, and keep the *derived* seeds exactly:
`seed + 7919*len(base) + int(level*1000) % 1000` (§C.3 step 3) and `NULL_SEED + n` /
`BIAS_SEED + years` (§E.5, §E.1). `lru_cache(maxsize=16)` on `_bias_factor` and the
context-memoised `ctx.calibration` dict mean **the same null is reused across detectors in one
run**; a naive per-detector re-simulation doubles cost and changes nothing numerically only if the
seeds match.
Two real bugs worth knowingly carrying or fixing under a `METHOD_VERSION` bump: the impossible
`except` clause tuple in `d50_hypothesis._detect_cell_shape` (§B.7) and the unreachable duplicate
`return` in `_dispersion._best_shape` (§E.1). Also `calibration` entries for **pockets**
(`factor_vs_line`) and **cell shape** (`cell_shape`) are *not* written into
`ctx.calibration` (only the four `TESTS` are), so they never appear in the §F.5 calibration
table even though their floors gate findings.

**G.6 Rounding rules that must not be unified.**
Display rounding is per-field and inconsistent **on purpose** in places: `deviance` 2 dp vs
`p_value` 6 dp vs `claims` 1 dp vs `disabled_claim_years` 2 dp; `_round(v, n)` returns `None`
for NaN everywhere; `_fmt_money` uses `,.0f`; `_num` (§A.5) uses `.4g` under 1000 and `,.0f` at or
over 1000; `_ownership._fmt_year` special-cases 1000–2200 to avoid `2,020`; `format_statistics`
re-formats values that were already rounded by the detector, so a figure can show as `0.8569` in
one place and `0.857` in another. Port each site as written; do not centralise the formatting.
Currency/scale: nothing here multiplies by `cfg.scale_factor` — detectors work in **claim counts**
and dimensionless A/E ratios only (SPEC-core §E.6), so `FindingSize.exposure_unit` is the only
place units are declared, and it has three distinct values (`policy-years`,
`disabled claim-years`, `lapses`) plus the `"claim-years"` string §B.1 notes.
