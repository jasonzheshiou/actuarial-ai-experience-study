# Actuarial AI Continuum — AI experience study & investigation

AI actuarial experience investigation and analysis workbench: a deterministic
Actual/Expected (A/E) statistical screen, reviewer-gated LLM insights, and
provenance-bound reports — new AI capability is added in rings around a core
that never breaks.

Streamlit dashboard for investigating Actual/Expected (A/E) experience in
synthetic life-insurance data produced by `Life_insurance_data_generator_new`.

It answers one question in two steps: **is a benefit running off assumption, and in
which year?** then **which factor explains it?**

## Architecture

The drawing of record is [`docs/modules/BB_stack_1_to_7.svg`](docs/modules/BB_stack_1_to_7.svg)
— the seven layers in the order they work, 1 feeding 2 feeding 3, each with one line saying
what it is, what it costs and whether it needs a press.
[`docs/arch/03_press_a_button.svg`](docs/arch/03_press_a_button.svg) is the same system in
time order, split by who does it: you, `app.py`, the statistics engine, the model and the
guard. Alternate lenses (folder map, permissions, data contracts, how the method got here,
six rounds of rejected alternatives) are indexed in
[`docs/arch/README.md`](docs/arch/README.md) and
[`docs/modules/README.md`](docs/modules/README.md).

Nothing in it is automatic. Loaders and transforms run when the view changes and the result
is kept in a store keyed to the inputs that produced it, so the same question is answered
from the store instead of worked out again (see
[Stored, not cached](#stored-not-cached)); the statistics run when **Calculate statistics**
is pressed; the five LLM analysts
run when **Generate recommendations** is pressed; the chat answers when asked. The model
derives nothing — it is handed finished findings — and no module goes looking at data by
itself. That is a decision, not an oversight.

## Run it

```bash
pip install -r requirements.txt
cp config.toml.example config.toml   # set bundle_dir to your data folder
streamlit run app.py
```

`DASHBOARD_BUNDLE_DIR` overrides `config.toml`. If no bundle is found the app shows a
path picker. The theme is a white background with light-templated charts, set in
`.streamlit/config.toml` and mirrored by `pio.defaults.template` in `app.py` — change
the two together or the plots will not match the page.

The four insight slides read a local OpenAI-compatible model, configured under `[llm]`
(`base_url`, `model`, limits). **The Statistical Screen needs no model at all** — it is
pure calculation — and with the endpoint down the other three say so and leave everything
before them working. Limits are read from the server's own `/v1/models` report at runtime:
`max_tokens = "cap"` and `context_length = "auto"` mean "ask the server and use its upper
limits", currently 65,536 completion tokens inside a 262,144 window, so restarting the
server with a different cap needs no code change. API keys come from the environment only
(`INSIGHTS_LLM_API_KEY`), never from `config.toml`.

How much of that window a request may use is **counted, not guessed**, because guessing was
measurable and wrong: the prompt size comes from the server's own
`/v1/messages/count_tokens` (about 60 ms), a character estimate on this repo's fact-sheet
text is out by ~3× — dense ledger lines like `LEVEL IP|612|517.3|1.184` run at **1.28
characters per token**, not 4 — and this server answers an over-budget request with a
**400 rather than truncating it**. So: ask for the whole cap, shrink the ask when the
prompt is large, and refuse with an instruction ("narrow the view, lower `max_facts`")
rather than send a request that cannot fit. An answer that runs out of budget mid-sentence
is reported as cut off on both the analyst card and the chat, and never retried — an
identical request would be cut in the same place. See [docs/TOKEN_BUDGET.md](docs/TOKEN_BUDGET.md).

## What it shows

The sidebar carries three controls that apply to **every page**:

* **Measure** — Death, Trauma / CI, TPD, Income Protection, IP termination, or *All
  measures* (the default).
* **Study window** — a From/To date range over the generated span, defaulting to the
  whole of it. Narrowing re-prices exposure and expected claims over the selected years
  only, so observed counts, expected counts and every A/E — including the overall level
  and the recovery line — all move with it.
* **Factor** — splits the current page by one of the seven policy-level attributes
  (Gender, Occupation Class, Smoker Status, State, Distribution Channel, Premium Type,
  Inside Super), or by Diagnosis where that exists. `No factor` shows each measure whole.

**Experience vs Assumption**

* *By year (overall)* — one A/E metric per measure with its Byar confidence interval,
  then the year-by-year path. With a factor selected, the path splits into one line per
  level and a whole-window table by level appears beneath it.
* *Re-cut by factor* — the selected factor's levels as a bar chart, a table with
  credibility and interval, and each level's path over the window.

**IP termination** is the fifth line: how fast disabled claimants return to work, scored
against the assumed recovery curves the bundle carries per diagnosis. Its exposure is
disabled-claim months, not policy years, so its rate magnitudes are not comparable with
the incidence lines — its A/E is.

**Termination by Year** — *hidden for now, nothing deleted.* Benefit-level lapse counts and
central annualised lapse rates by experience year, plus duration at lapse, windowed the
same way as everything else so the counts divide the exposure of the same window. There is
no A/E here because the bundle carries no assumed lapse basis — and while that is true the
screen is not shown, because a lapse figure beside priced A/E views reads as the same kind
of evidence and is not one. `show_lapse = true` under `[features]` in config.toml brings
back the screen, the `lapse` detector and the analysts' fact-sheet line together, all three
at once. The lapse frames are computed either way, so the work to improve this is waiting on
a lapse basis in the bundle rather than on code; `tests/test_lapse_visibility.py` checks the
switch in both positions so the parked screen cannot rot unnoticed.

**Actual Rate** — observed events per unit of exposure, by experience year, recuttable by
any sidebar factor: a bar panel per measure across the factor's levels, then one line per
level over time. This is the experience itself rather than the ratio.

**Assumption Rate** — expected events per the same exposure, with the same factor recut,
so the two pages are directly comparable. Below them sit the Layer-B tables actually
applied: the incidence rate by attained age, the gender and occupation multipliers, the
out-of-range rule, and the assumed recovery curves by duration month.

Exposure is not one unit. The four incidence lines are per policy person-years while the
recovery line is per disabled claim-year, so every facet names its own denominator in its
panel title and the axis says as much. Read a panel against itself over time, not across
panels.

### Insight layer

Four more screens sit after those. Each is a folder, each is removable on its own, and
the first of them needs no model at all.

**Statistical Screen** — press *Calculate statistics* and the deterministic detectors
run against the current view: level, Theil–Sen trend, best single changepoint, factor
outliers, credibility budget, goodness of fit, first-half/second-half shift, excess
concentration, recovery, and pricing-table coverage. The lapse detector is parked beside
the hidden termination screen (`[features] show_lapse`). Nothing here consults the model,
so the numbers do not change when the model does.

Each finding is **one line, in the words a person would say out loud** — `TPD overall drift
up 2015 to 2024`, `IP Termination Diagnosis = Mental Health termination below the assumed
curve 2015 to 2024`, `TPD overall break up at 2021` — with **its chart underneath it, always
visible**, and everything else behind one click: the sentence the detector wrote, the
figures, the assumption it was measured against, the method, the rows and the source frames.
Every word in the line comes out of the finding's own statistics — the sign of the slope,
which side of 1.0 the A/E sits on, which half ran higher — so the short line cannot drift
from the number it summarises, and a quantity stored under a window-shaped name is refused
rather than printed as a broken year.

The tab carries only the **material** findings. Everything the screen did not judge material
— watch items, context, and the tests that came back clean — is on **Other results**, same
one-line form. Nothing is dropped by the split: it is the same report divided, and the
counts on the first tab are the whole run's.

A test that ran and found nothing is **not a card**. About thirteen of a typical run are
"no break stands out", "no shape beats its own noise", "the assumption's shape fits", and
reading them as headlines is how a screen of sixty rows says nothing. They are marked
`found=False` by the detector that ran them, still recorded and still counted in the
severity tally, listed once in **Tests that came back clean** as line · cut · question ·
years, and each card that had one says so in a caption. Silence on the page is kept
distinguishable from a test that never ran.

The run and its findings are written to the record, so the next press can be compared with
this one: the screen says which run number it is, and an expander lists what moved since the
previous recorded run of the same view. Findings that did not move are counted, not listed.

Every result shows what it is made of rather than asking to be believed: the named figures
on the left, a chart of the rows they were calculated from on the right, and those rows one
click below. Results are grouped into cards by subject, because one deterioration in one
line is found by five different tests and fifty-odd separate rows is not fifty-odd facts.

Each result is also marked by *what kind of claim it is*: **Tested** (has a p-value, judged
against α), **Descriptive** (measured, no test behind it — a Gini, a coverage share) or
**Caveat** (a statement about how much these findings can be relied on). Alongside them the
screen states the α used, how many tests were run, and how many findings that many tests
would produce by chance alone. Where a confidence interval and a significance test
disagree, the finding refuses to claim significance and says why; where a verdict leans on
one experience year, deleting that year in turn names it. Second tab: per-detector
timings, how many tests each ran and what kind of claim each made, plus a JSON export that
carries the evidence rows with the finding.

**LLM Recommendations** — five separate questions put to the local model about those
findings: what to look at first, what explains the dominant deviation, what the data will
*not* support, what to do next, and what to ask the business. One call per question, each
with its own prompt version and cache key. The model receives a typed fact sheet of
aggregates only, and every figure it writes is checked against that sheet — a number it
was not given is named on the card as unverified rather than passed off as evidence.
Second tab: the exact prompt, raw reply, completion cap and token cost of each call.

**Ask the Data** — a chatbox over the same fact sheet. Retrieval is per question and
deterministic (line types, measures and years named in the question), the answer shows
what was retrieved for it, and the same figure check applies. Long enough conversations
replay only the last six turns into the prompt. Questions and answers are recorded, and the
model may quote dated entries from earlier reviews — always with their date, never as a
current figure.

**Report Builder** — assembles a markdown (optionally HTML) investigation note from
discovered sections: scope and caveats, charts, level, movement, factor cut, model
commentary, recorded history, methods appendix with provenance. Statistics are recalculated
at build time, so a report is never stale, and the model commentary section is opt-in and
labelled machine-generated inside the document. The charts are the same A/E figures the
screens drew, drawn to SVG beside the document, and offered as a zip so the note can leave
with its pictures attached.

Everything the three model-facing screens produce — findings, decisions, conversations —
goes into one SQLite file under `records/`, and **the reports themselves are kept there too** —
`records/reports/` holds the exact bytes of every document the builder produced, sectioned and
addressed, so a later question can quote what was actually sent instead of reconstructing it.
What is in the record, and what it cannot do, is written
up in [`docs/RECORDS_AND_FIGURES.md`](docs/RECORDS_AND_FIGURES.md).

**Audit trail** (ORDER 90) follows one line through all of it: which file was read and how
many rows it held, what was excluded and *why*, which cells were withheld by the reporting
rules, which statistic produced which finding, what the model made of that finding and what
it said it was looking at, and whether the finding reached the document or was left out. It
reads the same line backwards too — give it a figure from a stored report and it walks it
back to the section that printed it, the finding behind it, the run that computed it and the
files that fed that run, which is the tie-out a reviewer with the underlying data will
attempt first. Each link was written by the component it describes, at the time; where a link
was never recorded the page says so rather than reconstructing a plausible chain. The line is
printed inside the report as well, so the evidence travels with the document
([`docs/AUDIT_TRAIL.md`](docs/AUDIT_TRAIL.md)).


## Stored, not cached

Three things used to be remembered by Streamlit — the assumption tables, the raw bundle
frames and the priced exposure grid — which meant the modelling could not be run without a
browser session attached to it. It can be now: `pipeline/helpers/_memo.py` is a bounded
dictionary behind a lock, and importing `pipeline.loaders`, `pipeline.transforms` or
`pipeline.insights.stats` in a plain Python process leaves `streamlit` out of
`sys.modules` entirely. Everything that touches Streamlit is presentation.

Work worth keeping past the session goes to SQLite, in two files with different weights:

| | `records/derived.sqlite3` | `records/history.sqlite3` |
|---|---|---|
| holds | the frames the loaders and transforms produced, and the calculated screens as JSON | runs, findings, judgements and what was cited, decisions, conversations, stored reports |
| keyed on | bundle bytes + analysis window + pipeline code + library versions | whatever was true at the moment it was recorded |
| cost of getting it wrong | none: a key matches only when the inputs matched; delete the file and the next pass is merely slow | it *is* the evidence, so it is never rewritten |
| removal | never automatic — the **Records and Purging** screen, behind a typed confirmation | the same, and a run's stored report file goes with it |

The derived store is keyed on its inputs instead of being updated in place, which makes
"stale" a state it cannot be in. The bundle's own `fingerprint` is written by the generator
and does **not** move when a parquet file is replaced underneath it, so the store hashes the
files' bytes, the bytes of the 49 modules that can change a result, and the
pandas/numpy/scipy versions — a scipy upgrade that quietly shifts a p-value changes the key.
Frames come back with their `bool` columns restored from a dtype manifest, because SQLite
has no boolean and a retrieved frame has to be indistinguishable from a computed one: on the
demo bundle, 20 frames write in under a second and read back in about a quarter of one,
against roughly twelve seconds to compute them.

**Records and Purging** (ORDER 100) is the only place anything is deleted. It names what is
stored and what a removal will cost, asks for the word `REMOVE`, and writes a line into a
`purges` table before deleting: which run, which view, how many findings, which report
titles. A purge holds for the rest of the session — the frames are still in memory, and a
store that refilled itself on the next click would not have been purged at all. That is what
makes a deletion defensible afterwards: *we had it and removed it on 9 November* and *we
never had it* are different statements about the evidence, and the trail keeps the difference.


## How A/E is built here

Each policy-year cell is priced from the bundle's own `actuarial_assumptions` (Layer B):
incidence rate per 1,000 at the cell's attained age, times the gender factor, times the
occupation multiplier, times person-years in force. Summing those cells gives Expected at
any grouping, so a factor cut is a re-aggregation of the same cells rather than an
average of ratios — and Expected is never anchored to the claim targets, so a benefit can
genuinely come off 1.0.

The recovery line is priced the same way one level down: every disabled claim occupies
monthly cells, each carrying the assumed recovery probability for its diagnosis, and only
months starting before the study end count as exposed. `tests/test_oracle_parity.py`
checks the result against the generator's own by-month termination output.

Only policy-level attributes are offered as incidence factors. Claims-only attributes
(diagnosis, waiting period, benefit period, outcome) have no exposure denominator, so
splitting expected incidence by them would either be circular or move generated actuals
into the expected side. Diagnosis is offered for recovery alone, because there the
assumption genuinely is keyed on diagnosis.

The study window defaults to the bundle's own span, at which the dashboard reproduces the
generator's A/E exactly. Narrowing it re-prices exposure and expected claims over the
selected years only; the boundary years are counted for the part of the year inside the
window, so a narrowed figure will not equal the bundle's report summed over the same
years. That is expected, and it is why the tests pin parity at the full window.

## Layout

```
app.py                      pipeline driver, sidebar, slide nav
pipeline/
  loaders/                  bundle metadata and frames into data_store
  transforms/               compute every table the slides read
    transform_00_ae.py         ae_summary, ae_by_year, ae_by_factor, ae_by_factor_year,
                               ae_spine, credibility_scores, chi_squared_test, ...
    transform_01_termination.py lapse_by_year, lapse_by_factor, lapse_by_factor_year,
                               lapse_by_duration, lapse_summary
    transform_02_recovery.py   recovery_summary, recovery_by_year, recovery_by_factor,
                               recovery_by_factor_year
    transform_03_assumption.py assumption_incidence, assumption_multipliers,
                               assumption_recovery
  slides/                   presentation only; one module per screen
    slide_01_ae_by_year.py     slide_02_termination.py  hidden while the bundle
                             carries no lapse basis (HIDDEN; [features] show_lapse)
    slide_03_actual_rate.py    slide_04_assumption_rate.py
    _rate_common.py            shared renderer for the two rate pages (skipped by
                               discovery, which ignores underscore-prefixed files)
    slide_05_statistical_screen/   ORDER 50 — deterministic detector screen
      __init__.py                  the contract: ORDER / LABEL / TABS / render
      _trigger.py                  calculate button, view key, staleness, retrieval
      _render_findings.py          topic cards, figures beside their chart, audit trail
      _render_evidence.py          draws each finding's rows as a chart or a table
      _format.py                   raw statistic names -> labelled, unit-correct lines
      _render_tables.py            detector health, raw statistics, JSON export
    slide_06_llm_recommendations/  ORDER 60 — model advice over those findings
      _runner.py                   fact sheet, cache keys, parallel calls, checks
      _schema.py                   Recommendation / AnalystResult records
      _render.py                   advice cards and the transparency tab
      analysts/                    a0 priorities · a1 explanation · a2 limits ·
                                   a3 next steps · a4 questions
    slide_07_ask_data/             ORDER 70 — chatbox over the same evidence
      _retriever.py _answer.py _history.py _chat_ui.py
    slide_08_report_builder/       ORDER 80 — shareable markdown/HTML note
      _build.py _render.py
      sections/                    s00 scope · s05 charts · s10 level · s20 movement ·
                                   s30 cut · s40 advice · s60 history · s65 audit trail ·
                                   s90 appendix
    slide_09_audit_trail/          ORDER 90 — file → cohort → statistic → judgement → report
      _render.py
    slide_10_records.py            ORDER 100 — what is stored, and removing it on purpose
  insights/                 the LLM kernel, deliberately outside the slide layer
    _config.py                [llm] settings, cap/window sentinels, cache signature
    _ledger.py                the fact sheet: aggregates only, plus figure checking
    _rules.py                 the prompting rules every model consumer shares
    _records.py               layer 6: runs, findings, conversations, decisions,
                              judgements and stored reports in one SQLite file, plus the
                              purge log that makes a deliberate removal visible
    _derived.py               work already done: frames and calculated screens in SQLite,
                              keyed on bundle bytes + window + code + library versions
    _memo.py                  the process memo that replaced three st.cache_resource uses
    _audit_trail.py           walks the record end to end: trail(), usage(), tie_out()
    _figures.py               the figure plane: SVG charts published with content-hashed ids
    _store.py                 namespaced session artifacts
    provider/                 `_protocol` (base + JSON contract), `local_openai`
                              (urllib, live capability probe), `_stub` (offline)
    stats/                    the deterministic engine the model is not allowed to drive
      _schema.py                StatFinding / StatReport / StatContext
      _stats.py                 Poisson deviance, changepoint, Theil–Sen, Mann–Kendall,
                                Gini, two-rate tests
      _engine.py                discovery, per-detector isolation, cache key
      d00…dA0.py                level, trend, changepoint, factor outliers, evidence
                                budget, goodness of fit, period shift, concentration,
                                recovery, lapse, coverage
  helpers/                  bundle reading, exposure grid, Layer-B pricing, scoring,
                            charts, and _measure.py which layers IP termination onto the
                            four benefit lines without changing the BENEFITS contract
scripts/generate_mixed_signals.py   builds the scenario bundle under data/
scripts/verify_full_run.py          drives the dashboard and checks the audit trail
                             against the raw frames and the stored bytes
scripts/check_drawings.py           measures every drawing with real font metrics
tests/test_oracle_parity.py         dashboard vs the generator's own A/E output
tests/test_insight_layer.py         determinism, sourcing, modularity, limits
```

Slides never import each other and never compute anything; transforms never import
slides. Each module declares `CONFIG_DEPS`, so moving an unrelated slider re-runs only
the modules that read it, and changing benefit or slide re-runs nothing.

The insight layer points one way: slides may import `pipeline.insights`, never the
reverse, and nothing in `helpers/`, `transforms/`, `loaders/` or slides 01–04 imports it
at all — `test_insight_layer.py` asserts that by scanning the files. So deleting any
slide folder removes exactly one slide, and deleting `pipeline/insights/` altogether
leaves the original four-slide dashboard intact and passing, which is the property the
layout exists to provide. The rule that keeps it honest is **the model narrates and the
transforms compute**: every figure a model may quote is produced by deterministic code
first, and anything it writes that was not in its own prompt is named on the card.

## Tests

```bash
pytest tests/ -q
```

`test_oracle_parity.py` checks the dashboard's Expected side against
`artifacts/ae_<benefit>_by_year.csv`, which the generator writes independently: totals and
per-year values must agree to 1e-6, no claim may fall outside a priced cell, factor cuts
must be additive, and the five injected signatures must reproduce. The recovery line is
checked against `artifacts/ae_ip_termination_by_month.csv` and against the per-diagnosis
figures recorded in `scenario_notes.json`. Tests skip when no bundle is configured.

The record and the figure plane are covered by `test_record_layer.py` (round-trip, disabled
and unwritable record, previous-run identity, comparison matching and its refusals,
append-only decisions), `test_figure_plane.py` (well-formed SVG, gaps drawn as gaps,
content-hashed ids, empty inputs), `test_record_wiring.py` (the screen records, the chat
persists, the report carries charts and history, and the download zip is a real zip) and
`test_audit_trail.py` (counts taken where the rows disappear, a superseded basis marked not
reused, judgements appended rather than overwritten, citations that resolve or admit they
do not, a tie-out that refuses to approximate, and a pre-trail run that stays a gap).

`test_insight_layer.py` covers the insight layer without touching the network: two
identical runs of the detector engine must produce byte-identical findings, every finding
must state a method and a severity, a view showing one benefit must not report another's
whole-bundle tests, the fact sheet must contain no policy-level data, an invented number
must be caught by the figure check, and an invented one must be caught. It also asserts
the one-way import rule by scanning the pipeline for imports of `pipeline.insights`, and
checks that the completion ceiling is clamped to what the server reports rather than
assumed.

A second group guards the things that were silently wrong once: every numeric widget in
`app.py` must bind its bounds by name with an in-range default (a positional third
argument there sets the *value*, which is how the app ran at 1% confidence); every stated
α must accompany its p-value and every MATERIAL finding must clear the threshold it
claims; a degenerate interval must be detectable and must block a significance claim; the
cache key must cover every setting that can move a finding; every finding must say what
question it asked and what kind of claim it is; evidence pointers must name frames that
actually exist in the store; evidence payloads must be bounded and drawable in all seven
plot forms; and the JSON export must contain no bare `NaN`. The live endpoint is exercised
only with `INSIGHTS_RUN_LIVE=1`, so CI never depends on a box at `192.168.1.59`.
`StubProvider` answers prompts by echoing the schema example, which is what lets the whole
recommendation path be tested offline.

### Measuring the screen

Determinism is not accuracy, so the statistical screen is scored against what the generator
planted. Each bundle carries `scenario_notes.json` — the controls injected, the line, the
window, the direction — and `evaluation/` matches the screen's findings against it.

```bash
python -m evaluation.score_screen --explain        # every scorable bundle under data/
python -m evaluation.score_screen --bundles corpus # the validation corpus, book by book
```

The screen reads data and never the answer key; only `evaluation/` opens the key, and a
test enforces it. Across 19 generated books: **34 of 38 controls found strictly, from 83
problem claims — 41.0% precision**, with 25 of those claims carrying the right dates. Each
line now answers one question — what shape its deviation has — out of level, drift, step,
block and volatility, chosen by penalised likelihood and calibrated against simulated lines
with no shape in them ([docs/STATS_SHAPES.md](docs/STATS_SHAPES.md)); before that, volatility
was unnameable and 0 of 7 such controls were found. Every deviance test is divided by the
line's own measured year-to-year dispersion
([docs/STATS_DISPERSION.md](docs/STATS_DISPERSION.md)), and every verdict is graded against
**floors measured from that line's own simulated null** rather than a χ² quantile or the
assumed α/10 — which is also what exposed that the break test had never been measuring a break
at all ([docs/STATS_NULL_FLOORS.md](docs/STATS_NULL_FLOORS.md)). And a detected departure is
only *claimed* if it is big enough to act on — a tolerance in its own units, a pocket big
enough to re-rate, and a "watch" that beats what its own line reaches by chance
([docs/STATS_MATERIALITY.md](docs/STATS_MATERIALITY.md)), which cut 26 claims and no controls,
then by the one-claim-per-line rule and a rebuilt cell test
([docs/STATS_ONE_CLAIM.md](docs/STATS_ONE_CLAIM.md)), which cut 66 more claims and no controls —
the cell goodness-of-fit it also retired had been "rejecting the shape" on a line with nothing
planted on it, at the 16th percentile of its own null. Factor pockets are now judged against
**their own line's year-by-year experience** rather than against parity, and pay for the
twenty-odd levels screened to find them
([docs/STATS_POCKETS.md](docs/STATS_POCKETS.md)) — which removed 65 more claims, no controls.
Full rubric, caveats and the
corpus generator in [docs/SCREEN_SCORING.md](docs/SCREEN_SCORING.md).

## Investigating another scenario

Point `bundle_dir` (or `DASHBOARD_BUNDLE_DIR`) at a different bundle and reload. It may
name a bundle directory or any parent of one — the app descends up to two levels to find
the newest complete bundle. There is no in-app bundle switcher; the three older bundles
under the generator's `data/dashboard_bundles/` are reachable by pointing at that folder.

Note those older bundles ship `calibrate_to_target: true`, so the generator's own expected
basis is anchored onto its claim targets. This dashboard prices Layer B as generated and
does not re-anchor it, so their A/E carries a constant (roughly 4.8x for Death) that is
disclosed as `TargetOverAssumption` rather than divided out. The `mixed_signals` bundle was
built with that constant already folded into Layer B, so it reads without it.
