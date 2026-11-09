# Layers 6 and 7 — the record, and the figures that go with it

Status: **built and tested** (2026-11-07). Earlier drafts of the architecture drawing marked
layer 6 *not built* and layer 7 *built but degraded*. That is what this page changes, and
each claim below says where to check it.

The seven layers are the user's own numbering, kept in the same order as
[`docs/modules/BB_stack_1_to_7.svg`](modules/BB_stack_1_to_7.svg):

| | Layer | Now |
|---|---|---|
| 1 | input and data transform | built |
| 2 | A/E graphs, by view | built, and the charts are now published as files |
| 3 | statistical screen | built, and every run is recorded |
| 4 | LLM: insights from the findings | built |
| 5 | LLM: chat over data and insights | built, and the conversation is recorded |
| 6 | records: runs, findings, chat, decisions | **built** |
| 7 | report writer | built, and now carries the charts and the history |

---

## 1. What layer 6 is

One SQLite file, `records/history.sqlite3` (path from `[records] path` in `config.toml`,
relative paths resolved against the repo). Charts published for reports sit beside it in
`records/figures/`. Both are gitignored; neither is ever read by a transform.

Code: [`pipeline/insights/_records.py`](../pipeline/insights/_records.py).

Five tables:

| Table | One row is | Written by |
|---|---|---|
| `runs` | one press of *Calculate statistics* on one view | slide 05 (`_trigger.record_run`) |
| `findings` | one published finding, with its raw statistics as JSON | slide 05 (`record_findings`) |
| `chats` / `messages` | one conversation, and one turn of it | slide 07 (`_history.persist`) |
| `decisions` | one thing a person or the report builder wrote down | slide 07/08, or by hand |

### Four rules the module is built on

1. **Append-only.** Nothing is updated or deleted. A correction is a new `decisions` row
   beside the one it corrects. An audit trail that can be rewritten is not one.
2. **It never breaks a screen.** Every entry point returns `None` or `[]` on failure and
   logs the reason — including `OSError`, because a read-only folder, a dead mount or a
   full disk are all ways to lose history and none of them are worth losing a screen for.
   The slide says `Not recorded` in that case instead of claiming a record it does not have.
3. **Numbers, not prose about numbers.** A finding keeps its `statistics` dict as JSON, so
   a comparison two years from now is arithmetic. `numpy` scalars are coerced on the way in
   (`numpy.int64` is not JSON-serialisable and would otherwise drop the finding silently).
4. **Identity comes from the view, not the clock.** A run is keyed by bundle fingerprint,
   measure scope and factor. "The previous run" means the previous run *of this same view* —
   a lapse run is never compared with an all-benefits run, and a different book is not last
   quarter, it is a different portfolio.

### What a user actually sees

* **Slide 05** prints `Recorded as run #12 · previous run of this view #11 on 2026-08-14`,
  and an expander **What moved since run #11** listing findings that changed. Two runs over
  the same bundle produce identical statistics, so comparisons with a zero change and no
  severity change are filtered out — a table of `+0` rows teaches people to ignore the box.
  The count of things that did *not* move is stated, so an empty box is explained.
* **Slide 07** opens a recorded conversation on the first question and says how much history
  already exists for this book. Answers may quote the record, but only with its date: the
  prompt calls it *RECORDED HISTORY* and the figure check counts those numbers as sourced, so
  an honest "in run #7 this was 1.18" is not flagged as invented.
* **Slide 08** writes a *Recorded history and audit trail* section and enters the build
  itself in the record as a decision: `Report built: 7 section(s), 74 findings …`.

### Retrieval, and its limits

`_records.search(query)` is keyword-token overlap over recorded findings, decisions and past
questions, ranked, with a fixed stop-word list. No model, no embeddings, no vector store. That
is deliberate: an answer that quotes history has to be explainable to an auditor, and *"the
vector was near"* is not an explanation. The consequence is honest and worth stating — it
matches words, not meanings, so it will miss a paraphrase that uses entirely different words.
It is a lookup, not an understanding.

Nothing here is a RAG store in the usual sense. There are no chunks and no embeddings; there is
a dated, append-only record of what was computed and asked, which is what an actuarial review
needs and less than a document store pretends to be.

---

## 2. What the figure plane is

Until this layer existed, an A/E chart existed only while a slide was drawing it: built,
rendered, thrown away. A report could not "pull those graphs" because there was nothing to
pull. [`pipeline/insights/_figures.py`](../pipeline/insights/_figures.py) makes a chart a
file with an id.

* Charts are drawn as **SVG in plain Python** from the same scored frames the screens read
  (`ae_by_year`, `ae_by_factor`). No `matplotlib`, no `kaleido`, no headless browser — the
  screen keeps its interactive plotly figures, and a document gets a static file with no
  JavaScript in it.
* The **id is a hash of the drawing**, so the same chart republished is the same file, and a
  changed chart cannot keep an old name. Report text and figure names therefore cannot drift.
* Gaps are drawn as gaps. A year with no expected claims is a missing point, not a straight
  line through a year that had no data.
* A chart that cannot be drawn returns `None` and the section says so. No decorative
  placeholders.
* Drawn on request, not on every render: the report builder and slide 05 are the only callers.

The report embeds them as `![title](figures/<name>.svg)` and the download offers three
files: the `.md`, the optional `.html`, and a **`.zip` of the document plus its `figures/`
folder**. The zip is not fussiness — a lone `.md` copied to a shared drive points at pictures
that did not travel with it. The on-screen preview strips the image links and shows the
charts full width instead, so the preview and the document read the same way without either
one compromising for the other.

---

## 3. The reports themselves, kept byte for byte

Everything above stores *observations* — numbers a run computed, which the transforms can
produce again from the bundle. A report cannot be reproduced, and pretending otherwise is
how an audit trail goes wrong: it was written under one method version, from one set of
findings, for one audience. Re-render it after a method change and you get a different
document wearing the same name. So the **exact bytes** are kept.

| What | Where |
|---|---|
| The document | `records/reports/experience_report_<bundle>.md` — the same name the download button gives it, nothing renamed |
| The index row | `reports`: sha256, name, path, title, book, view, the run it was written against, method version, sections, block count, size, date |
| The sections | `report_blocks`, one row per `##`/`###` heading, addressed `<sha12>:<ord>:<slug>`, with the preamble kept as *Scope and basis* |

Four rules:

* **The bytes are the bytes.** What is stored is what the download handed over, verified by
  hash. No summarising on the way in — a summary is a paraphrase, and the entire purpose of
  keeping a report is to be able to quote it.
* **Nothing is overwritten.** Two builds are two documents. If a second, genuinely
  different build arrives under the same name, it is suffixed with its hash and the first
  keeps its name. Identity is the document *and* the view it describes, so two views that
  happen to produce identical text each keep their own record.
* **Retrieval is by identity, not similarity.** "The report we sent in August" is a lookup
  on book, view and date. No embeddings, and deliberately: a lookup can be explained to a
  reviewer and a cosine score cannot.
* **A quotation is checked, not trusted.** The chat is given the report's sections with
  their addresses and told that anything in quotation marks must be copied character for
  character. `_records.unquoted_phrases` then tests every quoted passage against the stored
  text, and anything that does not appear is named on the page as *"not the report's actual
  words"*.

Figures taken from a stored report count as sourced — refusing them would flag an honest
"last quarter we told them 1.184" as invented. The record says what it is: history with a
date on it, never the current figure.

**What the check deliberately does not do.** Text without quotation marks is not policed —
a paraphrase is the model's own wording and reads as such. Checking is against the one
report that was offered, not against every report ever built. Whitespace, curly quotes and
dashes are ignored in the comparison (they change on the way through a renderer), and
fragments shorter than eight characters are treated as field names, not quotations.

**Limits.** The document lives on disk and the index in SQLite: a deleted file reads as *no
text to quote*, not as an empty report, and the page says so. Sections are narrowed by word
overlap purely to fit the prompt budget (12,000 characters) — that chooses what the model
is *offered*, never what is retrievable; every section stays addressable by its address.
Reports are not duplicated to anywhere else; the folder is part of the record and part of
whatever backs it up.

## 4. Configuration

```toml
[records]
enabled = true
path     = "records/history.sqlite3"
```

`enabled = false` makes the dashboard fully ephemeral again: every writer no-ops, the UI says
recording is off, and nothing is created on disk. There is no UI switch for this — a record
that can be turned off by accident while someone believes they are building a trail is worse
than no record.

---

## 5. What is still not there

* **No editing of history.** Decisions are typed lines, not a form with an actor's name
  verified against anything. Whoever writes "accepted as a pricing change" is trusted;
  the `actor` column is free text.
* **No claim-level or policy-level history.** The record holds aggregates and text, same
  boundary as the fact sheet: a finding and its statistics, never a policy number.
* **Cross-period comparison is arithmetic, not causation.** "A/E moved from 1.18 to 1.06" is
  a fact; anything about *why* belongs to a human, and the report does not offer one.
* **Retrieval is keyword-only** (see the limits above).
* **The record is one file with no backup or rotation.** Concurrency is whatever SQLite gives
  with a 5-second busy timeout: fine for one analyst at a desk, not a server for a department.

---

## 6. Where it is tested

| File | Covers |
|---|---|
| [`tests/test_record_layer.py`](../tests/test_record_layer.py) | round-trip, numpy coercion, disabled and unwritable record, previous-run identity, comparison matching and its refusals, append-only decisions, conversation order, search |
| [`tests/test_figure_plane.py`](../tests/test_figure_plane.py) | well-formed SVG, gaps not lines, empty inputs, content-hashed ids, scope and factor behaviour, a finding with no numbers draws nothing |
| [`tests/test_report_memory.py`](../tests/test_report_memory.py) | bytes stored equal bytes built, no overwrite, identity by book and view, addressing, verbatim quotation check and its refusals |
| [`tests/test_token_budget.py`](../tests/test_token_budget.py) | counted prompts, whole-cap asks, shrink-to-fit, refusal before sending, a cut answer not retried |
| [`tests/test_record_wiring.py`](../tests/test_record_wiring.py) | slide 05 records and describes it, slide 07 persists and can quote history, report carries charts and history, the zip is a real zip, preview vs document |


---

## 7. Following a number through the whole record

The tables above are not only storage: read in order they answer the question an auditor
actually asks. `runs.inputs` says what was read and what was excluded (with the reason and
the count, recorded where the rows disappeared); `findings` says which statistic produced
which claim; `judgements` says what the model made of it and what it said it was relying
on; `reports.cited` says which section printed it — or, just as usefully, that nothing did.

That line, in both directions, is documented in [`AUDIT_TRAIL.md`](AUDIT_TRAIL.md) and drawn
in [`modules/BC_audit_trail.svg`](modules/BC_audit_trail.svg). The rule that holds it
together is the same one the rest of the record obeys: every link is written by the
component that created it, and a link nobody wrote stays a stated gap rather than a
reconstruction.
