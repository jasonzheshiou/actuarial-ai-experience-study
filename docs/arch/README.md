# Architecture, ten ways

## Drawing of record

**[03 — what happens when you press a button](03_press_a_button.svg) is the preferred
drawing.** When this project is described, described to a newcomer, or updated, that is the
one to use and the one to keep correct. It is the drawing of record because it is organised
by *when things happen and who does them*, which is the ordering that stops the two most
common misunderstandings: that the model computes anything, and that anything runs on its
own. The other nine are lenses, useful for particular questions and not authoritative
against each other.

If the code changes so that 03 is no longer true, 03 is the file to fix in the same change.

## The ten lenses

Same system, ten lenses. Each drawing answers a different question, so pick by the question
rather than reading them in order. Everything drawn here is the code as it stands
(`METHOD_VERSION = 2026-11-pockets-conditioned-on-line`); the measured figures come from
the scoring harness, never from a claim about it.

| # | Drawing | Ask it when someone wants to know |
|---|---------|-----------------------------------|
| 1 | [five layers](01_five_layers.svg) | where a number sits in the stack |
| 2 | [by folder](02_folder_map.svg) | where to change something |
| **3** | **[press a button](03_press_a_button.svg)** | **what actually runs, in what order — the drawing of record** |
| 4 | [data with sizes](04_data_with_numbers.svg) | how big it gets and who may read it |
| 5 | [permissions](05_permissions.svg) | what is forbidden, and which test enforces it |
| 6 | [the four shapes](06_contracts.svg) | what crosses between layers — learn these and the rest follows |
| 7 | [how it got here](07_how_it_got_here.svg) | why it is this complicated (each station was a measured mistake) |
| 8 | [who does what](08_who_does_what.svg) | who computes, who claims, who narrates, who judges |
| 9 | [the six gates](09_gates.svg) | why a specific finding should be trusted |
| 10 | [the clinic](10_clinic_metaphor.svg) | the shape of the thing in fifteen minutes |

Two drawings sit beside these and are still current:

* [../architecture_simple.svg](../architecture_simple.svg) — the statistical screen alone, in seven steps.
* [../architecture_insight_layer.svg](../architecture_insight_layer.svg) — the same at module and file level.

## The one-paragraph version

Loaders attach raw frames to a shared `data_store` dict and transforms turn them into the
aggregate tables; screens slice, order and format those tables and never derive anything.
The insight layer reads the store read-only through a `StatContext`, runs twelve detectors
that each answer one narrow question, folds them into one claim per line and asks whether
each is worth acting on, producing a `StatReport`. A model turns that report into prose and
a ledger checks that every figure in the prose was already published. Offline, the same
screen is run over nineteen generated books and marked against what was planted, which is
where every number in these drawings comes from.

## Note on the drawings themselves

Hand-written SVG, no build step. They are checked with an XML parse plus a text-width
estimate against each enclosing box, because nothing in this environment can rasterise SVG:
a drawing is "correct" here in the sense that nothing collides and nothing runs off canvas,
not in the sense that anyone has looked at it. If one looks wrong, tell me which and I will
fix the geometry.
