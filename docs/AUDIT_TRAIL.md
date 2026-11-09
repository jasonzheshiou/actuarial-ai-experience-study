# The audit trail — one line from the file on disk to the paragraph in the document

An auditor does not read a dashboard. They follow a number: *this A/E of 1.184 in the
report — where did it come from, what was thrown away on the way, who decided it mattered,
and did it survive into the document?* That question is the whole of this feature, and the
answer has to work in both directions:

* **forward** — pick a cohort, see everything that became of it;
* **back** — take a figure out of a stored report, walk it back to the rows that produced
  it. Actuarially this is a **tie-out**, and it is the first thing a reviewer with the
  underlying data will attempt.

The line has six links, and each is drawn from what the component that created it said
about itself at the time.

| # | Link | What it states | Where it comes from |
|---|---|---|---|
| 1 | **Source data** | each file read, the rows it held, which module published which frame, and whether that step recomputed or was served from cache | the loaders, `loader_00_bundle` … `loader_03_benchmarks`, counted in `app.py::_run_step` |
| 2 | **Cohort and settings** | the measure, factor and window actually selected, every exclusion **with its reason and count**, every cell withheld by a reporting rule, the pricing basis | counted inside `build_cells` and `transform_00_ae`, at the point the rows disappeared |
| 3 | **Statistical screen** | the run id, the method version, the tests behind each finding, and each finding's own statistics | `runs` and `findings` in the record |
| 4 | **Model judgement** | what each analyst concluded, which findings and fact-sheet lines it said it was relying on, which figures it could not source, whether it answered at all | `judgements`, appended when the analysts are run |
| 5 | **Questions asked** | what anyone has since asked about this bundle | `chats` / `messages`, keyword match |
| 6 | **Issued report** | which stored document used which finding, section by section, and which findings were left out | `reports` and `report_blocks`, with citations emitted by the sections themselves |

Read end to end it should look like this:

> 12 frames read, 296,783 rows in total, from bundle `eb4122913c2c`.
> `exposure_raw` — exposure.parquet (250,000 rows) …
> **Cohort.** All / No factor · study window 2015-01-01 to 2024-12-31 · confidence 0.95 ·
> numerator incurred · min cohort 30.
> &nbsp;&nbsp;• 287,707 row(s) excluded: policy not attached
> &nbsp;&nbsp;• 7,737 row(s) excluded: no exposure inside 2015-01-01 to 2024-12-31
> &nbsp;&nbsp;• No cells were withheld: every cell in the published frames cleared the minimum-cohort rule.
> **Statistical screen.** 49 findings from run #1, method `2026-11-pockets-conditioned-on-line`, 373 tests.
> **Model judgement.** 5 analysts answered at 13:24 (5/5 usable); `a0_priorities · P1 IP`
> cited `level|IP`, `YEAR IP|2019`; no unsourced figures.
> **Issued report.** `experience_report_eb4122913c2c.md` · sha `cf1da436c80b` · §level used
> `level|Death`, `level|CI`; §advice used `a0_priorities/1`, `level|IP`.

## The rules this obeys

**Links are emitted, never inferred.** Every join was written by the component that created
it. Nothing here reconstructs a chain from text similarity. Keyword matching can find a
sentence that looks related; it cannot prove a lineage, and a trail assembled by guessing
gets believed, which makes it worse than a gap.

**Exclusions are counted where they happen.** "312 rows excluded — policy not attached"
comes from inside the grid build, not from differencing two aggregates afterwards. Two
aggregates can only tell you a number changed; they cannot tell you why, and *why* is the
question. A cell withheld by `min_cohort_size` is recorded as withheld, not absent: the
row is still in the frame and reporting it as suppressed is a decision, not a fact about
the data.

**Absence is stated, never filled in.** A run recorded before the audit trail existed has
no census and no recorded judgement; the page shows that as a gap with the reason
(`nothing has been back-filled`) instead of reconstructing something plausible. A stored
report that predates section citations reads as *report unrecorded*, not as *used nothing*.

**Every count carries the basis it was measured under.** Loaders and transforms are cached —
in the session, and in `records/derived.sqlite3` for exactly the same inputs across sessions.
If the study window moves, frames built under the old window stay in the store, so their
counts are marked `[measured under an earlier basis]` rather than presented as current.
Saying "no basis yet" (loaders run before the config resolves) is deliberately not the
same as saying "the basis changed".

**The model's citations are its own account of its reasoning.** They are recorded, shown,
and checked only for whether the thing it named exists — a finding in that run, a
fact-sheet line id, or another recommendation. Whether the citation actually supports the
claim is a judgement reserved for the reader. Asking for an
id and getting ``id=level|IP`` is the same pointer with decoration on it, so citations are
cleaned on the way in and on the way out; a citation that still names nothing recorded is
flagged on the page rather than dropped. An unsourced figure and a failed analyst are
recorded too, because silence from an analyst that timed out looks exactly like an analyst
that found nothing.

Two details came out of running this against real model output rather than fixtures. The
list of line-id prefixes is read from the ledger itself (`_ledger.LINE_PREFIXES`), because
a hardcoded copy of three of them called a perfectly good `LAPSE note` citation an invented
one. And the citation check is counted over the whole batch and printed **above** the
shortened list, since the list shows six recommendations out of eighteen: on the first
live run the model cited `dispersion`, which is a number's name and not a finding, and the
flag for it was sitting on the eleventh entry where nobody would ever look.

**Append-only, as everywhere in the record.** Re-running the analysts adds a second batch
of judgements beside the first, so "the model changed its mind between 10:15 and 11:40" is
a fact the trail keeps rather than overwrites.

**Recording is best-effort.** If the record is locked or unwritable the pages say so and
the numbers stay on screen. A lost audit trail must never cost anyone their findings.

## How the page is laid out

The page asks the same three questions of every stage, in the same order, because nobody
should have to learn six vocabularies to follow one number: **what went in**, **what was
done to it**, **what came out**. It opens with *The line in one table* — five rows (Files,
Cohort, Screen, Model, Report) under those three columns — so the sections underneath are
elaboration of a shape the reader already holds. The number leaving a row is the number
arriving in the next, which is what makes the walk backwards possible: find the figure in
the report, then move up one row at a time.

Beneath the table each layer gets those same three columns again, filled with its own facts.
This is why `Entry` in `_audit_trail.py` carries a `kind`: the component writing the line
says whether it is an input, a manipulation or an output, rather than the page guessing
afterwards from the wording of a sentence. A layer with nothing at one step prints *nothing
recorded at this step* instead of leaving a blank to be interpreted.

The habit is used twice more so the page is consistent with itself. **What became of each
finding** is one row per finding — recorded by the screen (in), who reached for it (done),
printed or left out (out) — with the tally stated above the table rather than left to be
counted by eye. And the tie-out expander says what goes in (a figure you saw in a document),
what is done to it (an exact search of the stored bytes, never a re-render), and what comes
out (the lines it appears on and the lineage behind them).

`describe()` still yields one sentence per layer, now leading with the layer's own headline
count, because that is what the issued report quotes: the document gets the sentence, the
page gets the table, and neither is a re-arrangement of the other.

## Where each piece lives

| File | Role |
|---|---|
| `pipeline/helpers/_audit_census.py` | the recorder: reads, exclusions, suppressions, producers, steps; signatures and staleness; travels in `data_store`, never in module globals |
| `app.py::_run_step` | the one place that sees every pipeline step, its published keys and whether it was cached — so the producer registry needs no cooperation from the modules |
| `pipeline/transforms/transform_00_ae.py` | counts what the exposure grid drops (not attached; no exposure inside the window) and what the reporting rules withhold |
| `pipeline/insights/_records.py` | `runs.inputs`, `judgements`, `reports.cited`; `record_judgement`, `judgements_for`, `judgement_batches`, `judgement_citations`, `report_citations` |
| `pipeline/insights/_audit_trail.py` | the reader: `trail()`, `usage()`, `tie_out()`, `resolve()`, `describe()` |
| `pipeline/slides/slide_09_audit_trail/` | the page — follows the current selection, lets you pick an older run, and ties a figure in a stored report back to its source |
| `pipeline/slides/slide_08_report_builder/sections/s65_provenance.py` | the same line printed inside the document, including what was left out and why |
| `tests/test_audit_trail.py` | 28 tests: counting at the point of exclusion, basis staleness, append-only judgements, citations that resolve, flags that stay above the shortened list, tie-outs that refuse to approximate, gaps that stay gaps |
| `scripts/verify_full_run.py` | drives the dashboard itself — calculate, generate, ask, build — then re-derives the expectations from the raw frames and the stored bytes, so the trail is checked against the data rather than against itself |

## What it does not do

* **It does not record the rows themselves.** The trail counts and describes; it does not
  snapshot 250,000 policies. Reproducing a figure means the same bundle and the same
  settings, which is what the fingerprint and the recorded settings are for.
* **It cannot trace anything recorded before it existed** — runs before this change have no
  census and no judgement, and they stay that way on purpose.
* **It does not prove the model reasoned correctly.** A citation that exists is still the
  model's claim about its own process.
* **A deleted report file means "nothing to quote"**, not an empty report. The row remains;
  the bytes are what went missing.
* **Downloading is not recorded.** The record proves a document was written; that it left
  the building is not observable from here.
* **Caching hides re-reads.** After a warm start the census notes were written on the cold
  pass that filled the cache; the trail shows which steps were cached rather than claiming
  they ran again.
* **The tie-out is exact text.** `1.814` will not match `1.184`. Approximate matching is
  for answering questions; a tie-out that nearly works is worse than one that fails.
