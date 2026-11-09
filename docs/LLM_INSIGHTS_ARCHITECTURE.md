# LLM Insight, Chat & Report Layer — Architecture Options

Status: options memo. **Architecture D is what was built** — see §12. The drawing of record is
now [modules/BB_stack_1_to_7.svg](modules/BB_stack_1_to_7.svg), the seven layers in the order
they work; [arch/03_press_a_button.svg](arch/03_press_a_button.svg) is the same system in time
order. Sections 1–11 are kept because the reasoning for rejecting B and C still holds; they are
not the current design. Layer 6 (the record) and the figure plane behind layer 7 were added
later and are described in [RECORDS_AND_FIGURES.md](RECORDS_AND_FIGURES.md), not here.
Scope is `Experience_Investigation_Dashboard` only.

---

## 1. What the existing code already gives us (constraints worth designing around)

Read from source, not assumed:

| Fact | Where | Why it matters for an LLM layer |
|---|---|---|
| Every aggregate is a `DataFrame` in one flat `data_store` dict | `app.py:_run_step` | The LLM layer needs no new data plumbing; it is a **reader**. |
| Transforms return a dict of frames; keys are `ae_summary`, `ae_by_year`, `ae_by_factor`, `ae_by_factor_year`, `ae_spine`, `credibility_scores`, `chi_squared_test`, `assumption_coverage`, `lapse_*`, `recovery_*`, `assumption_*` | `pipeline/transforms/*` | A complete, already-typed fact surface. |
| Frames share `SHARED_COLUMNS` = `Measure, Benefit, Level, Dimension, ClaimCount, ExpectedClaims, AERatio, LowerCI, UpperCI, PersonYears, CredibilityZ, WeightedAE, MeetsMinCohort` | `pipeline/helpers/_measure.py:30` | One schema covers every measure × factor cut. The ledger is nearly free. |
| `summary_for / by_year_for / by_factor_for / by_factor_year_for(store, scope)` already merge incidence + recovery for the active measure | `_measure.py:197-226` | **This is the read API to build on.** Do not re-derive. |
| Invalidation is `run_key(module, fingerprint, cfg.view(CONFIG_DEPS))` | `_cache.py:173` | Analysts get free, precise cache keys by reusing this. |
| `AnalysisConfig` carries `confidence_level, full_credibility_threshold, scale_factor, min_cohort_size, numerator_basis, study_start, study_end` | `_cache.py:54` | Note what is **absent**: `measure_scope`, `factor_scope`, `scale` view state. See §6.2. |
| Slides are discovered by glob, declare `ORDER` / `LABEL` / `TABS` / `render(store, tab_index=0)`; underscore files are skipped | `app.py:_discover_modules` | A slide can be added by **dropping a file**, with no edit to `app.py`. |
| Byar CI, credibility *z*, χ² already computed deterministically | `_scoring.py` | The LLM must never re-compute statistics it can read. |
| `config.toml` is parsed by `_config.py:read_config_toml()` (repo root, gitignored) | `_config.py:29` | Natural home for a `[llm]` section. |
| `_data_source.py` is the pattern for "settings UI + readiness gate + graceful error" | `_data_source.py` | Copy this shape for LLM setup, including the "not configured" screen. |
| Parity discipline: 22 tests pin the dashboard against the generator's own output | `tests/test_oracle_parity.py` | Extension point: every number the LLM may cite must exist in the ledger. |
| Pipeline is heavy (~47 MB exposure; test suite ≈ 52 s) | — | An LLM call must never be inside the pipeline, and chat must not re-run it. |

**Hard rule derived from the above: the LLM narrates, transforms compute.** No number in an LLM
sentence may be produced by the LLM. Every figure is copied from a fact with an ID, which makes
the layer testable and the output auditable.

---

## 2. Design principles

1. **Narrate, don't compute.** Facts are computed by transforms; the LLM only selects, ranks and words them.
2. **Delete-to-remove.** Deleting any module leaves the app running with one fewer capability — enforced by discovery-not-import plus an import-direction lint.
3. **Structured findings, not prose blobs.** Analysts return typed `Finding` objects; the UI renders whatever subset exists. One broken analyst yields zero findings, never a broken page.
4. **One read path.** The layer sees a compact `FactLedger` (a few KB), never raw frames, never policy-level rows. Aggregate-only also solves most of the confidentiality question.
5. **Cache like the pipeline does.** Reuse `run_key(...)` plus provider/model/prompt-version in the key, persisted to SQLite so a restart does not re-spend.
6. **Opt-in by default.** Insight generation is a click ("Explain this view"), not an automatic tax on every slider drag. Auto mode is a config flag, not a default.
7. **Degrade silently.** No key, timeout, 429, bad JSON → the panel says "insights unavailable" and every slide is untouched.

---

## 3. Architecture A — Read-only Narration Sidecar

A new optional top-level package, `insights/`, that reads the finished `data_store` and writes
nothing back except namespaced `insights__*` keys.

```
 pipeline/loaders ──> pipeline/transforms ──> pipeline/slides
        │                     │                     ▲
        │                     │ (store frames)      │ render(store, tab_index)
        │                     ▼                     │
        │        ┌──────────────────────────────────────┐
        │        │  insights/  (OPTIONAL — deletable)   │
        │        │                                    │
        └────────┤  ledger/   store frames ──> Facts  │  deterministic, no LLM
                 │            cached by run_key      │
                 │      │                            │
                 │      ▼                            │
                 │  analysts/  a0_drift, a1_factor,  │  1 LLM call each, parallel
                 │            a2_thin, a3_recovery…  │
                 │      │   → Finding (typed)        │
                 │      ▼                            │
                 │  render/                          │
                 │    ├ panel.py   inline, per view  │──┘
                 │    ├ chat.py    Q&A over facts    │
                 │    └ report.py  Findings → doc    │──> download .md/.html
                 │                                    │
                 │  provider/  Protocol + openai /    │
                 │             anthropic / ollama /   │
                 │             stub   ← no network in tests
                 └──────────────────────────────────┘
 app.py touches this through ONE guarded import:
     try:    from insights import _hook
     except ImportError: _hook = None
```

Data shape through the seam:

```
Fact      { id: "ae_by_year|IP|2020", subject, measure, factor, level, year,
            actual, expected, ae, lower_ci, upper_ci, person_years,
            credibility_z, flag }
Finding   { id, analyst, severity: info|watch|material, subject, headline,
            body, evidence: [fact_id…], confidence }
Ledger    { fingerprint, config_sig, view_sig, facts: {id: Fact}, text() }
```

**Pros**
- Meets "different angle / feature" directly: analysts declare which `(measure, factor, tab)` views they apply to, so the panel re-reads the *current* cut.
- Testable without network: `StubProvider` returns canned text; a parity test asserts every figure in every `Finding.evidence` exists in the ledger.
- Cost is bounded and visible: a handful of small prompts, not table dumps.
- Removal is folder-level, not line-level.
- Zero edits to transforms, slides or scoring.

**Cons**
- Answers only what the aggregates already contain. "Which 2020 IP claimants had a 6-month benefit period?" is out of reach, because the ledger holds no claim-level rows.
- Requires two guarded hook lines in `app.py` (sidebar + post-slide panel). Small, but not literally zero.

---

## 4. Architecture B — Agentic Query Layer (semantic layer + tool calling)

Same skeleton, but the chat gets one **read-only, allowlisted** tool over the aggregate frames,
materialised in DuckDB (they are small: hundreds of rows, not 47 MB).

```
 question
    │
    ▼
 router ──► is it answerable from the Ledger? ──yes──► answer with citations
    │ no
    ▼
 planner ──► tool call: query_aggregates(sql, limit)
    │                                    │
    │            ┌───────────────────────┤  validator (AST-level):
    │            │   SELECT only         │  tables ∈ {ae_by_year, ae_by_factor,
    │            │   no UPDATE/DELETE/ATTACH/PRAGMA      lapse_by_factor, …}
    │            │   every table allowlisted            │
    │            └───────────────────────┘
    ▼
 DuckDB(aggregate frames only)  ──► rows (≤ N) ──► verifier: numbers must
    │                                              come from the result set
    ▼
 answer + citation table + "show the SQL" disclosure
```

**Pros**
- Answers genuinely novel questions and can rank/compare on demand ("top 5 factor levels by A/E deviation weighted by credibility, excluding thin cells") without pre-writing an analyst per question type.
- Long-term: analysts become *curation* rather than *coverage* — you stop writing `a4_window_shift.py` because the agent can derive it.

**Cons**
- Non-determinism moves into the answer path, which is exactly the part an actuary must trust.
- Needs a real SQL validator (string checks are not enough), row caps, timeout, and prompt-injection care.
- Harder to test; every answer needs replay fixtures.
- Cost per question is 2–5 calls, not 1.

---

## 5. Architecture C — Deferred Insight Workers (when, not what)

Addresses the one thing that genuinely hurts in Streamlit: a 3–10 s LLM call inside a rerun
blocks the whole page.

```
 run_pipeline() ──► publishes  digest{fingerprint, config_sig, view_sig, ledger_hash}
        │
        ▼
 worker (background thread / separate process)
        │   analysts run here, never in the script thread
        ▼
 findings store  (SQLite: key = analyst|fingerprint|config_sig|view_sig|prompt_ver)
        ▲
        │  read-only, non-blocking
 UI ──► "Insights ready · 3 material" or "analysing…" (auto-refresh via st.fragment)
```

**Pros** — first paint never waits for the LLM; reruns never re-spend; findings survive reloads and can be diffed over time ("this level was already flagged in March").
**Cons** — a second execution context to reason about; needs staleness markers; overkill for one local user. Note this is **composable with A**, not an alternative to it.

---

## 6. Architecture D — LLM as plain slides (the cheap one)

Because slides are glob-discovered, `pipeline/slides/slide_05_insights.py`,
`slide_06_chat.py`, `slide_07_report.py` need **no `app.py` edit at all** — pure drop-in.

```
 app.py ──(unchanged discovery)──> slide_05_insights  ─┐
                                 slide_06_chat       ─┼─> insights/core  (shared lib)
                                 slide_07_report     ─┘
```

**Pros** — zero diff to `app.py`; maximal "modular by deletion"; a day of work.
**Cons** — chat and report live on their own pages, but the insight panel does **not** follow the view the user is looking at, which is the actual requirement ("insight when A/E is viewed by a different angle or feature"). Splitting attention across tabs is the wrong UX for "explain this chart". Also every chat widget interaction risks re-running the pipeline unless wrapped in `st.fragment`.

---

## 7. Comparison

| | A · Sidecar | B · Agentic | C · Deferred | D · Slides |
|---|---|---|---|---|
| Follows the active measure/factor/tab | **yes** | yes | yes (timing only) | weak |
| Touches `app.py` | 2 guarded lines | 2 | 1 | **none** |
| Touches transforms / slides / scoring | none | none | none | none |
| Determinism of the numeric path | **full** | reduced | full | full |
| Testable offline | **yes (stub)** | hard | yes | yes |
| Novel questions | no | **yes** | no | no |
| Latency impact on reruns | opt-in, gated | per-question | **none** | per-visit |
| Removal granularity | folder, then per-analyst | folder | folder | per file |
| Effort | M | L | M | **S** |

---

## 8. Recommendation

**Build A. Bake C's deferral into A's runner. Keep B as a flag-gated tool inside A's provider registry, not as a rewrite.**

Reasoning, in order of weight:

1. **It matches the stated modularity rule at two granularities.** A module is deleted by deleting a file (an analyst), and the whole layer is deleted by deleting `insights/`, because the only coupling is one guarded import. `B` as a rewrite would put intelligence in the answer path permanently; as a gated tool it is additive.
2. **It preserves the property that makes this dashboard trustworthy.** Layer-B pricing and the 22 parity tests are the asset. A stays read-only, so `pytest` still means something. The moment an LLM can invent a number, actuarial review stops being review.
3. **The seam already exists.** `_measure.by_year_for(store, scope)` and `by_factor_year_for(store, scope)` give exactly the view-aware frame an insight needs. Roughly 150 lines of ledger code, not a framework.
4. **It reuses the invalidation model instead of inventing one.** Analysts declare `CONFIG_DEPS` exactly like transforms, so moving a slider that cannot change a finding costs nothing — the behaviour the existing pipeline already guarantees.
5. **Cost and latency are controllable.** Aggregate-only ledgers are 2–6 KB. One prompt per analyst per view, cached in SQLite, opt-in per click. The pipeline's ~47 MB and 52 s never enter the loop.
6. **It degrades into itself.** With no provider configured, the ledger is still useful (it is the JSON an auditor would want anyway), and the app looks exactly like today's.
7. **A is the only option that makes the chat cheap to get right.** Retrieval over a few hundred structured facts beats embeddings here — the corpus is small, typed and already scored, so a deterministic retriever (filter on measure/factor/year + rank by |ln(AE)|·z) answers "which levels moved?" with zero infrastructure and zero hallucinated candidates.

What I would explicitly *not* do: LLM calls inside transforms; prose-only findings; a vector database before the fact corpus outgrows in-memory filtering; letting chat see claim-level rows; making insights automatic on every slider change.

---

## 9. Concrete layout for A

```
insights/
  _hook.py               THE ONLY app.py entry point: enabled(), sidebar(), panel(store)
  _config.py             [llm] section → LLMConfig (provider, model, timeout, budget, cache, auto)
  _view.py               ViewConfig: measure_scope + factor_scope + tab → hashed view key
  ledger/
    _fact.py             Fact, FactLedger, to_json/from_json, budgeted render_text()
    b00_ae.py            ae_summary|by_year|by_factor|by_factor_year|spine → facts
    b10_lapse.py         lapse_* → facts            (each declares CONFIG_DEPS + BUILDER id)
    b20_recovery.py      recovery_* → facts
    b30_assumption.py    assumption_* → facts (basis actually applied)
    _registry.py         glob discovery, underscore-skipped (same rule as slides)
  analysts/
    _schema.py           Finding, Severity, Evidence, validate()
    _runner.py           parallel fan-out, timeout, JSON-schema response, cache, error capture
    a0_level_shift.py    drift/drift-like breaks in ae_by_year
    a1_factor_outlier.py credibility-weighted level outliers in by_factor
    a2_thin_evidence.py  low-z / suppressed cells → "do not conclude" warnings
    a3_recovery.py       recovery slower than the assumed curve, by diagnosis
    a4_window_shift.py   what narrowing the window did to the overall level
    a5_hypothesis_tests.py  χ² narration from chi_squared_test
  provider/
    _protocol.py         class LLMProvider(Protocol): complete(system, user, schema) -> dict
    _registry.py         get(name) ; unknown → StubProvider
    openai_.py  anthropic_.py  ollama_.py  _stub.py
  chat/
    _retriever.py        question → candidate facts (deterministic filter+rank)
    _answer.py           assemble prompt (facts + findings + conversation), citations required
    render.py            st.fragment-wrapped chatbox, citations rendered as a table
  report/
    _spec.py             ReportSpec; section modules discovered the same way
    s00_headline.py  s10_drift.py  s20_factors.py  s30_lapse.py  s40_appendix.py
    _render.py           markdown → HTML (figures re-plotted from the store, not from text)
  _cache.py              SQLite at .cache/insights.sqlite; key on provider|model|prompt_ver|sig
tests/
  test_insights_contract.py   import-direction lint · deletability · provider stub
  test_ledger_parity.py       every ledger figure equals the store frame cell
  test_analysts_stubbed.py    golden findings on the mixed_signals bundle
```

Guarantees, as executable tests rather than intentions:
- `assert_no_backflow()`: no file under `pipeline/**` imports `insights`.
- `test_app_runs_without_insights()`: with the package hidden, `AppTest` renders all slides.
- `test_finding_numbers_exist_in_ledger()`: every numeric token in a `Finding` matches a `Fact`.
- `test_stub_provider_is_default_in_ci()`.

### 9.1 Two real interface details

**`app.py` diff (the whole integration):**
```python
try:                                  # guarded: the layer is optional by construction
    from insights import _hook as _insights
except ImportError:                   # deleting insights/ changes nothing
    _insights = None
...
if _insights is not None:
    _insights.panel(st.session_state.data_store)   # after the slide renders
```

**`ViewConfig`, because `AnalysisConfig` cannot see the view.** `measure_scope` and `factor_scope`
are `session_state` widget values, deliberately *not* in `AnalysisConfig` (`_cache.py:31-39`).
Rather than edit `_cache.py` and re-key every transform, the sidecar hashes its own view slice:

```python
key = run_key(analyst.__name__, fingerprint,
              cfg.view(analyst.CONFIG_DEPS) + ((view_sig),))
```
Zero edits to the caching contract, and an insight still re-runs only when its inputs move.

### 9.2 Config (`config.toml`, gitignored — secrets stay in env)
```toml
[llm]
enabled        = false          # the deletion switch that needs no deletion
provider       = "ollama"       # openai | anthropic | ollama | stub
model          = "qwen3:14b"
timeout_s      = 20
max_facts      = 120            # ledger budget per prompt
auto_analyze   = false          # true = re-run on view change; costs money
cache_path     = ".cache/insights.sqlite"
# keys: INSIGHTS_OPENAI_API_KEY / INSIGHTS_ANTHROPIC_API_KEY, never in this file
```

---

## 10. Delivery order

1. `insights/_config.py`, `provider/_protocol.py`, `_stub.py`, `_registry.py`, `_hook.py`, `_view.py` — plus the guarded `app.py` import. Feature off, zero visible change, everything testable offline.
2. `ledger/` + `test_ledger_parity.py`. Value already exists here: an auditable fact export, no LLM.
3. `analysts/_runner.py` + two analysts (`a1_factor_outlier`, `a2_thin_evidence` — the two most useful and most mechanical) behind an "Explain this view" button; `panel.py` renders findings.
4. `chat/` with the deterministic retriever and mandatory citations, wrapped in `st.fragment`.
5. `report/` as discovered sections, exported markdown/HTML with real figures.
6. Real provider(s), SQLite cache, then the deferred runner from C if latency bites.
7. Optional: `provider`-level `query_aggregates` tool (Architecture B) behind `allow_tools = false`.

---

## 11. Open risks

| Risk | Mitigation |
|---|---|
| Plausible-sounding wrong narrative over correct numbers | numbers are injected as facts and verified; citations mandatory; severity-gated wording ("suggests", never "proves") |
| Cost surprise from auto mode | default off; per-view cache; budget check in `_runner`; findings show token cost |
| Provider outage spoiling the page | panel is additive, timeout-bounded, `except Exception` at the hook boundary |
| Drift between the two projects sharing helpers | out of scope per instruction, but note 11 helpers are byte-identical with the sibling project — pin or vendor if they ever re-sync |
| Claim-level leakage | ledger built only from aggregate frames; add a schema allowlist in `Fact` construction |

---

## 12. What was built (Architecture D, as shipped)

The user chose **D** over the recommended A+C, with one addition: a screen *before* the
recommendations that computes statistics deterministically. That addition turned out to be
the design. Because every figure is calculated first, the model layer stayed narration, and
D's cheapness cost nothing in rigour.

### Folder-per-slide

`app.py`'s discovery now accepts a sub-package as well as a flat module: a directory
containing `__init__.py` with `ORDER`/`LABEL`/`render` is a slide. Each new slide is such a
folder and is internally modular — own analysts, own sections, own renderers, each
removable on its own:

```
slide_05_statistical_screen/  __init__ _trigger _render_findings _render_tables
slide_06_llm_recommendations/ __init__ _runner _schema _render  analysts/a0…a4
slide_07_ask_data/            __init__ _retriever _answer _history _chat_ui
slide_08_report_builder/      __init__ _build _render            sections/s00…s90
```

The kernel sits at `pipeline/insights/` **outside** the slide layer because slides never
import each other: providers, the fact-sheet ledger, shared prompting rules, the
namespaced artifact store, and the twelve-detector statistics engine. The dependency is
one-way and a test enforces it by scanning for backflow imports, so removing any slide
folder — or the whole insight layer — leaves the original four-slide dashboard untouched.

### The statistical screen, because "calculate when triggered" is the point

Twelve detectors, each its own `dNN_*.py`, each isolated by try/except so one failure
degrades to a recorded error rather than an empty screen: level, trend (Theil–Sen +
Mann–Kendall), best single changepoint (Poisson likelihood-ratio split), per-line shape contest, factor outliers,
credibility budget, goodness of fit, first-half/second-half shift, excess concentration
(Gini), recovery, lapse, assumption-table coverage. Every finding carries its statistics,
its named method and the store key to check it against; every null result is stated as a
result. About 11.5 s for a full book now that every threshold is simulated from the line's
own null; the same engine ran in ~130 ms before the nulls existed. No model involved either way.

### Limits from the server, not from the code

`[llm] max_tokens = "cap"` and `context_length = "auto"` resolve against the live
`/v1/models` self-report (262,144 window, 65,536 completion cap here), cached 300 s. The
completion allowance is the smaller of the cap and the room the prompt leaves in the
window, so the request is at the ceiling without ever being rejected for exceeding it.

### Measured on this bundle

| Setting | per analyst call | 5 analysts |
|---|---|---|
| full reasoning, parallel ×4 | 186 s (9.2k completion tokens, 8.3k reasoning) | 925 s, two timed out |
| reasoning off, serial | ~28 s (≈1k tokens) | ~2.5 min |

The server processes one request at a time, so concurrency only queued requests against
their own timeouts: `max_workers` defaults to 1. Reasoning is a per-generation choice
(`thinking`, default off, exposed on the slide) because the measured answers were
materially similar and a button should return in seconds. `timeout_s` is 600 because with
reasoning on, 185 s was already inside a healthy call's budget — a short timeout would
make the configured ceiling meaningless.

### What the discipline caught

Building this surfaced three real defects, two of them outside the new code:

* `chi_squared_from_counts` computed `1 − cdf`, which underflows to exactly `0.0` at
  ~6,200 d.f. IP's χ²=8,182 was being reported as `p=1` — the opposite conclusion — and
  read as "shape consistent with the assumption". Now `chi2.sf`, giving `p=2.07e-58`.
* The detector's `float(row.get("PValue") or 1.0)` turned a legitimate `0.0` into a
  default of 1.0. A p-value of zero is the strongest possible rejection, not an absence.
* Whole-bundle detectors reported out-of-scope benefits (a view showing only IP was
  reciting Death's lapse), and a NaN `UnmatchedClaims` on the recovery line printed as
  "nan of 13,980 claims". Both are now scope- and NaN-gated.

### The second pass: a finding has to be checkable

The first version of the screen printed 66 findings and left the reader to decide whether
any of them were real. Reading it as an actuary would, three failures showed up, and the
first was not cosmetic.

**The confidence level was never applied.** `st.slider("Confidence level", 0.90, 0.99,
0.01, ...)` binds its third positional argument as the *value*, not the step, so the
widget ran at **1% confidence** — silently, because the arguments are legal either way.
Two consequences, both visible in the output: Byar intervals on 5,005 claims came out as
`[1.0008, 1.0013]` instead of `[0.9735, 1.0291]`, so "the interval excludes parity" was
true for a 0.1% deviation; and `alpha = 1 − confidence` inverted every α-comparison in
nine of eleven detectors, which is why the goodness-of-fit line printed "shape rejected"
at p = 0.9805. Fixed with named bounds on every numeric widget, a
`validate_confidence_level` clamp at the one funnel where config enters the layer
(`Config.from_store`), and `alpha_for()` replacing hand-computed `1 − confidence` in every
detector. A test now parses `app.py` and fails if any slider or number input binds its
bounds positionally — that bug class is gone, not just that bug.

**A finding must show what it is made of.** Every detector now emits an `EvidenceDetail`:
the rows it calculated from, with labelled columns and units, plus a declarative plot spec
(`series`, `step`, `bars`, `pareto`, `interval`, `composition`, `scatter`). Detectors do
not build figures; the slide's `_render_evidence.py` draws from the spec, so a detector
cannot smuggle in a presentation choice and the drawing code is testable without a
browser. The detail is deliberately **not** in the fact sheet sent to the model:
`from_prompt()` still carries headline plus `statistics` only, so the invention checker
stays exact — chart-only digits are not quotable.

**Severity was doing two jobs.** A Gini coefficient and a Poisson test both arrived as
`MATERIAL`, which implied both had been tested. Findings now carry a `kind`:
`test` (has a p-value, judged against α), `descriptive` (measured, nothing tested) or
`caveat` (a statement about how much the other findings can be relied on). The screen
filters on kind as well as severity, and every card states which it is.

**Numbers came with no yardstick.** Each card now shows the α it was judged at, and the
screen states `tests_run` with the number of findings a book matching its assumption
exactly would still produce by chance — 69 findings at α=0.05 is not 69 discoveries.
Material now requires `p < α/10` consistently (`material_level`), where before d50 used
α/100 and everyone else α/10. Where a test has an interval partner, the two are compared:
a verdict whose interval and p-value disagree withholds its severity and says why. Where a
verdict could hinge on one year, leave-one-year-out sensitivity names that year. And the
goodness-of-fit detector now reports effect size (`χ²/d.f.`, Cohen's *w*, and the *w* the
test could have detected) because with 6,200 cells a χ² rejects for almost anything — on
this bundle Death's observed departure is *below* the detectable floor, which is the real
reason its p is 0.98.

**The cache key lied.** `report_key(ctx)` was called with its default `deps=()`, so
`CONFIG_DEPS` was inert and a stale report was displayed as fresh while the view moved
under it. The key now covers every config field that can move a finding, and a test
asserts no `DEFAULTS` field is missing from it.

Two of the findings being displayed were also simply wrong: the lapse detector summed the
duration shares of four benefits and printed "400% of lapses", attributing the pooled peak
to one benefit; and the credibility finding printed "±0.0% precision" (the 1%-confidence
interval again) beside a full-credibility threshold of 100 claims instead of the 1,082 the
slide's own help text quoted. `app.py` had a landmine too: `_safe_render` decided whether
a slide took a tab index by catching `TypeError`, so any `TypeError` inside a slide body
re-rendered the whole slide and surfaced as "multiple elements with the same ID". It
introspects the signature now.

On this bundle the honest result is **69 findings, 14 material, 14 watch, 41 context**,
against 66 and 31 material before the α fix. The survivors are the ones that were real:
IP at 1.150 (p≈1e-71), IP termination at 0.884, TPD drift τ=+1.00, CI goodness-of-fit at
p=0.000236. Fewer "material" findings here is the correction working, not a regression.

### The token budget is counted, not estimated

`max_tokens = "cap"` asks for the server's full 65,536-token completion ceiling, and the
prompt is measured with the server's own counter before sending, because a character
estimate on ledger text is out by ~3x in the direction that gets a request refused rather
than truncated. Full write-up with the measurements:
[TOKEN_BUDGET.md](TOKEN_BUDGET.md).

### Deliberately not built

No embeddings (the corpus is a few hundred labelled aggregate lines; keyword-and-type
retrieval is inspectable, which matters more than recall at this size), no tool calling
(`allow_tools = false`: the model may only say what the transforms already computed), no
background worker queue, and no fine-tuning. Each of those was a separate architecture, and
the modularity this one has means any of them can be added behind the same seams later.
