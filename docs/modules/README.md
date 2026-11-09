# The seven modules, ten ways to wire them

Target design, not current code — nothing here has been built. The seven modules are the ones
you listed, renamed slightly so the labels fit in a box:

| | Module | Your words |
|---|---|---|
| **M1** | Intake & transform | input and data transform |
| **M2** | A/E views & figures | convert those to A/E graphs by different views |
| **M3** | Statistical inference | statistics that identify insight |
| **M4** | Insight model | an LLM that looks at the data and the statistics to find insights |
| **M5** | Chat model | an LLM that answers questions from the data and the insights |
| **M6** | Memory, audit, history | insights, chat history, audit trail, data history — like RAG |
| **M7** | Report writer | writes reports from the RAG and pulls in the graphs |

Each drawing uses the same seven boxes and the same colours. **Only the wiring changes.** Every
drawing ends with three honest lines: how separable it really is, what crosses the boundaries,
and what it costs.

## The thing that makes this hard to agree on

A–I are not alternatives on one axis. They mix two independent decisions, and naming one
letter quietly chooses both:

**Axis 1 — how the modules are separated in code**

| | Arrangement | One line |
|---|---|---|
| **C** | [strict layers](C_layers.svg) | a layer may call downward and never upward; a linter can enforce it |
| **G** | [kernel + plugins](G_kernel_plugins.svg) | a small kernel discovers plugins by folder; a module is whatever you can delete safely |

**Axis 2 — what sits at the centre of the data flow**

| | Arrangement | One line |
|---|---|---|
| **A** | [one line](A_one_line.svg) | each module hands to the next; M6 is a diary on the side |
| **B** | [blackboard](B_blackboard.svg) | one namespaced store; modules never call each other |
| **D** | [event spine](D_event_spine.svg) | M6's append-only log is the system; screens are projections of it |
| **E** | [memory hub](E_memory_hub.svg) | M6 is the hub and M4/M5/M7 are its customers, retrieving first |
| **H** | [write/read seam](H_write_read_seam.svg) | a write side decides what is true, a read side decides what is said, nothing writes back |
| **I** | [orchestrated](I_orchestrated.svg) | a scheduler wakes modules, and the insight model gets read-only queries |
| **F** | [services](F_services.svg) | seven processes, one bus — the strictest, and the one I would argue against |

**J** is not an arrangement: [J — today measured](J_today_measured.svg) is where the four
modules that exist end and the three thin ones begin, so any choice can be costed.

## Comparison

| | Separation is real because… | Audit and history | Work from today | Fails when… |
|---|---|---|---|---|
| **A** | each job has one successor | weak — M6 records, nobody reads it back | smallest | the report needs something M4 never said aloud |
| **B** | there is no call graph at all | good — every write is keyable and dated | small–medium | nobody owns "which A/E view is current" |
| **C** | a dependency rule is enforceable | medium — depends where M6 sits | medium | a new idea has to cross three boundaries first |
| **D** | nothing calls anything, ever | strongest — history is the substrate | largest | you need to know an answer *now*, not after a projection catches up |
| **E** | models are disposable customers of the record | strong — retrieval keeps provenance | medium | retrieval quality becomes the product |
| **F** | processes cannot cheat | strong per service | largest | you are one person on one machine (you are) |
| **G** | the deletion test passes | medium | smallest | the kernel starts knowing what a finding is |
| **H** | the read side can never write back | strong — the seam is the audit | medium | you need live monitoring rather than quarterly review |
| **I** | modules are timed independently | strong, if tool results are logged | large | cost and trust run ahead of the guard |
| **J** | — | — | — | it is a measurement, not a choice |

## My recommendation, said plainly

Pick **G for axis 1 and E for axis 2, with H's one rule** — that nothing on the read side may
write back to the analysis. Reasons, in order:

1. G is already how the code works: slides, analysts, detectors and report sections are all
   discovered by folder, and the deletion discipline is what let the statistics layer be built
   beside the original dashboard without touching it.
2. E is the only arrangement that makes your sixth module load-bearing rather than decorative,
   and it is the one that makes M4 and M5 genuinely separate modules instead of two modes of one
   chat box — which was the ambiguity in your list.
3. H's no-write-back rule is free and it protects the property everything else here depends on:
   that a model can never change what the statistics concluded.
4. I would take one piece of D and no more: the log itself, for the record of who ran what on
   which data. Not D's projections-everywhere, because this is quarterly work, not a live feed.
5. F I would refuse until a module genuinely needs another machine.

If you would rather have a rule you can lint than a rule you test by deletion, C replaces G and
nothing else changes.

## The questions I need answered to call this consensus

1. **Is M6 a store or a diary?** Everything described as RAG depends on it being asked first.
2. **Who owns an A/E figure?** M2 computes charts today and throws them away. For M7 to "pull
   those graphs", M2's figures must become stored artifacts with ids. Agreeing to that is most
   of M7's work.
3. **Does M4 get read-only queries into M2 and M3?** If yes, the guard must be extended so a
   number that arrived by tool counts as published — otherwise the "no invented numbers" rule
   quietly stops meaning anything.
4. **What is data history to M6?** Same bundle across runs, or across bundles? "Worse than last
   quarter" and "worse than the other book" are different features.
5. **Is anything allowed to run unattended?** Yes makes I mandatory; no keeps cost predictable.
6. **How stale may the chat and the report be, out loud?** Decides H's seam and D's projections.
7. **One store or one per module?** Decides B/E against F, and decides whether "fully separate"
   means separate responsibility (my read) or separate deployment (F's read).
8. **What counts as an audit trail** — the claims and the figures, or the whole conversation
   including the rejected recommendations?

Answer in whatever shorthand; a number per axis plus yes/no on 1, 2, 3 and 5 is enough to
freeze the design. **Nothing gets built until you say so.**

---

# Round two — K to T: a foundation, and things bolted onto it

Your correction, restated so we are sure: **M1 → M2 → A/E is the plinth** — the oldest part,
permanent, never itself a plugin. M3 through M7 bolt onto it, arrive over time, and can be
unplugged or swapped without the plinth being edited. Ten more drawings, same seven modules,
each exploring a different part of "bolted on".

| | Drawing | The question it answers |
|---|---|---|
| **K** | [plinth & sockets](K_plinth_sockets.svg) | the straight restatement — what a socket is, and that the plinth names sockets not modules |
| **L** | [registry](L_registry.svg) | how the foundation knows a plug was inserted, and how it prints that one is missing |
| **M** | [build order](M_build_order.svg) | has this really happened? yes — five attachments, the plinth untouched each time, and two sockets still unbuilt |
| **N** | [swappable slots](N_swappable_slots.svg) | "swap it out" needs two candidates in the slot and a comparison, not a folder layout |
| **O** | [coupling tiers](O_coupling_tiers.svg) | how tight may the bolt be: readers, keepers, replacers — and nobody may be a replacer |
| **P** | [versioned contracts](P_versioned_contracts.svg) | how an incompatible module is refused at boot with a reason, not discovered in a conclusion |
| **Q** | [plugin stores](Q_plugin_stores.svg) | who owns which bytes, and the rule that every keeper's store must be rebuildable |
| **R** | [kill switches](R_kill_switches.svg) | the least theoretical test of a module: name exactly what the reader loses when it is off |
| **S** | [panel composition](S_panel_composition.svg) | a module the user cannot find is not bolted on — the rail is assembled too |
| **T** | [prohibitions](T_prohibitions.svg) | the seven rules that make "fully separate" mean something, with what enforces each |

## What I would keep from this round

**K, S, O and T as the design, M as the evidence, N as one rule.**

- **K** is your sentence: sockets, not imports.
- **S** is the same idea on the visible side — including the greyed-out entry, so a module
  that does not exist yet is *listed as missing* rather than silently absent.
- **O** answers "fully separate" precisely: readers may look, keepers may store in their own
  namespace, and nobody may replace what the plinth means.
- **T** is what stops bolted-on from drifting into entangled, and four of its seven rules are
  already enforced by tests that exist today.
- **N's** one rule worth taking immediately: every output names the implementation that
  produced it, so a swap is a promotion and history keeps its meaning.
- **L** and **P** are the machinery for a second author of modules. With one author, they are
  mostly ceremony — worth building the moment that stops being true.

## The two foundation-side things this round exposed

Neither is a plugin, which is the point of drawing the plinth separately:

1. **Publish stored A/E figures with ids.** M2 draws figures and discards them. That single
   socket is all of M7's wish list and none of M6's, and it is a foundation change.
2. **Publish a persistent record.** Nothing survives a restart except what the run caches
   hold. M6 is the only module whose *absence* is currently invisible — which makes it both
   the cheapest thing to add and the one everything you called RAG depends on.

Nothing has been built. These are drawings and an index; the code is untouched.

---

# Round three — U to AD: things that grow out

The same seven modules, drawn as growing things instead of boxes on a wire. A metaphor is
worth drawing only if it forces a conclusion the box diagram does not, so each of these is
listed with the one thing it proves and the one place it lies.

| | Drawing | What it proves | Where it lies |
|---|---|---|---|
| **U** | [tree anatomy](U_tree_anatomy.svg) | the heartwood stops changing so the crown can; the cambium is the only layer that adds anything — that is the socket ring | a tree cannot be replanted; this can |
| **V** | [grafting](V_grafting.svg) | the closest to your words: old rootstock, new varieties married onto it, cut out and regrafted without ceremony | a four-variety tree is a collection, not a cultivar |
| **W** | [woodland floor](W_woodland_floor.svg) | nothing touches anything; everything passes through one medium, so the medium becomes the product | the wood-wide-web story is prettier than the evidence |
| **X** | [annual rings](X_annual_rings.svg) | the record as append-only and dated by its neighbours: a ring you can edit is an opinion with a date | a tree cannot date itself — the stamp must be set at formation |
| **Y** | [pruning](Y_pruning.svg) | separateness is proven at removal: cut at the collar, leave no stub, never top the tree | a tree has centuries, you have a release |
| **Z** | [succession](Z_succession.svg) | why statistics came first — the pioneer makes the soil the trees need; soil *is* module 6 | succession can't be hurried, but a regression suite must be |
| **AA** | [lichen](AA_lichen.svg) | model and record as two organisms that are lesser apart, with one visible body | field lichen turned out to have three partners — two-part stories are usually wrong |
| **AB** | [reef accretion](AB_reef_accretion.svg) | the living film is thin and stands on yesterday's skeletons; also bleaching: a model with no verified data keeps the shape and does no work | a reef cannot be unbuilt; a layer of this can |
| **AC** | [ivy on a wall](AC_ivy_on_wall.svg) | the vine reaches further and holds nothing up; strip it and the wall is unharmed, only the holdfast marks remain | leave it ten years and it becomes load-bearing |
| **AD** | [stigmergy](AD_stigmergy.svg) | the most accurate account of module 6: coordination without contact, memory as residue | nobody is answerable for the mound; a stale trail beats no trail |

## What the ten agree on, which is worth more than any one of them

- **Something has to be masonry.** Ivy needs a wall; a vine cannot train on another vine. M1 and
  M2 are not a plugin because everything else is trained on them.
- **Only one layer adds.** Rings, cambium, reef deposits, termite deposits: growth is
  *append-only* everywhere, and every metaphor that allows editing the middle is a metaphor for
  a corrupted audit trail.
- **Order is forced by soil, not by a plan.** Statistics first because nothing else could grow
  on bare rock. That is also why a model bolted on before the record exists looks fine for
  exactly one quarter.
- **The failures are slow ones.** IVY CREEP (coupling that turns load-bearing), A STALE TRAIL
  (a record everyone still follows), AND BLEACHING (a fluent model with nothing verified under
  it). None of these break a build. All three are visible on the page if the page is honest.
- **Prune small and while it is easy.** Every one of these drawings has a wound that the tree
  walls off and keeps: that is a null result left on the screen on purpose.

If you want one of these as the drawing of record beside
[03_press_a_button.svg](03_press_a_button.svg), **V (grafting)** is the one that matches your
sentence most exactly, and **X (annual rings)** is the one that describes module 6 better than
anything I have drawn in boxes. Say which and I will make it canonical in the index.

Still nothing built: three rounds of drawings and an index, no code touched.

---

# Round four — AE to AN: hardware-modular, drawn as flowcharts

Boxes on a wire, but with the parts that real modular hardware has and slide decks omit: a
**core that cannot be swapped**, numbered slots, **empty slots drawn on purpose**, published
capacities, and a manifest. Same seven modules; the same honest facts about which four exist.

| | Drawing | The hardware idea it borrows | What it adds to the design |
|---|---|---|---|
| **AE** | [endoskeleton](AE_endoskeleton.svg) | Project Ara: a frame with bays, magnets and a bus | bays are numbered, and a module that takes the screen with it was never a cartridge |
| **AF** | [blade chassis](AF_blade_chassis.svg) | a backplane with hot-swap blades and an LED each | the backplane is the core; two planes (figures, record) are printed and unwired |
| **AG** | [rack and patch bay](AG_rack_patchbay.svg) | a modular synth: modules in a case, patch cables between | the patch sheet *is* the data flow — five cables, five published names |
| **AH** | [control panel and ladder](AH_control_panel_ladder.svg) | DIN-rail blocks, numbered terminals, ladder logic | the publication rules as four rungs an auditor can read, in order |
| **AI** | [exploded assembly](AI_exploded_bom.svg) | an exploded view with a bill of materials | `REC-0001 · NOT CAST` — a parts list has to admit what is not made |
| **AJ** | [camera mount](AJ_camera_mount.svg) | one body, one bayonet mount, any lens | flange distance: one tolerance held forever, and every lens stays compatible |
| **AK** | [board and lanes](AK_board_lanes.svg) | a motherboard with socket and lane widths | capacities published, so a module is judged against a number, not a hope |
| **AL** | [container standard](AL_container_standard.svg) | ISO corner castings and a manifest | agree about the corners, not the contents; a box not on the manifest does not exist |
| **AM** | [spacecraft bus](AM_spacecraft_bus.svg) | a bus with instrument payloads and ICDs | any instrument can go silent and the mission flies on |
| **AN** | [mixing desk](AN_mixing_desk.svg) | a channel strip per source, one master out | gain is materiality, mute is the publication gate, and mute is visible |

## The grammar all ten share, which is the actual proposal

1. **Name the core, and say it is not a module.** In every one of these it is the same thing:
   intake, transforms and the one definition of A/E. Call it the frame, the backplane, the bus
   or the hull — but stop drawing it as a box that could be replaced.
2. **Number the slots.** `BAY 05 · M6 · empty` is a design statement: the position exists, the
   part does not, and the gap is visible from the front panel.
3. **Draw the empty slot.** Blanking panels, spare rail positions, drilled holes, a jack with
   nothing in it. An omission you can see is a plan; one you have to know is folklore.
4. **Publish capacity.** 11.5 s a book, ≈2.5 min for five analysts, eleven claims of eighty-three
   reaching the page. Modularity without numbers is a pile of parts.
5. **Keep a manifest.** Figures and record are the two unwired planes; every output names its
   engine and version so the manifest still reads true after a swap.

**If you want one as the house style, AE (the endoskeleton) is the drawing** — it is your Ara
sentence, it puts the four unbuilt things where they belong, and it forces the "does pulling it
take the screen with it?" test on every module. Pair it with **AH** for the rules page, since
the ladder rungs are the only place the publication gates are shown as flow rather than prose.

Nothing has been built in any of these rounds: drawings and this index only.

---

# Round five — AO to AX: stack and play (the M5Stack version)

Same plates, same seven modules, one change of physics: **a stack of identical 5 × 5 cm plates on
one bus**, where the pin map is the contract and a module's sticker is its documentation. This is
the round that forces numbers rather than metaphors — every plate states what it draws, what it
claims, and what it costs.

| | Drawing | The hardware fact it borrows | What it forces into the design |
|---|---|---|---|
| **AO** | [stack and play](AO_stack_and_play.svg) | identical footprint, one bus through every plate | the only architecture left is which names each plate drives |
| **AP** | [stack order](AP_stack_order.svg) | signals only travel up through the header | plate order *is* the dependency graph, and a wrong order fails silently |
| **AQ** | [stack versus cable](AQ_stack_versus_cable.svg) | stack what is mandatory, Grove-cable what is optional | the two click-gated modules hang on leads because they cost minutes |
| **AR** | [bus pinout](AR_bus_pinout.svg) | a pinout datasheet, one driver per pin | one writer per name; `figures` and `record` printed as dead pins |
| **AS** | [power-on scan](AS_power_on_scan.svg) | the bus is probed and every device answers with a version | method version, prompt version and config hash, or the swap is invisible |
| **AT** | [power budget](AT_power_budget.svg) | the base supplies finite current; one heater browns out the bus | the model plate is the draw, so five analysts run one at a time |
| **AU** | [the label](AU_the_label_standard.svg) | a sticker saying which pins a module takes | four printed lines per plate: what, which version, what it claims, what it costs |
| **AV** | [swap procedure](AV_swap_procedure.svg) | an SOP with a bench test and a rollback | two numeric gates and a two-minute undo, including the part that cannot be done today |
| **AW** | [two stacks](AW_two_stacks.svg) | one stack holds one book | comparing quarters needs a second stack **and** the record plate |
| **AX** | [the catalogue](AX_catalogue_shipping.svg) | a shipping column: in the box, optional, not shipped | `M7 · SHIPS · DEGRADED` and `M6 · ON THE WEBSITE`, printed plainly |

## What this round adds over the rack-and-chassis round

* **Cost becomes part of the interface.** 12.2 s automatic, ≈150 s when the model plate is
  enabled — the boundary of the product is one bar chart, not a paragraph.
* **One writer per name is stated as a pinout.** Two plates driving `ae_by_factor_year` is not a
  style violation, it is a bus conflict, and the table catches it.
* **Versions are not metadata.** The scan, the label and the swap procedure all fail without a
  method version, a prompt version and a config hash.
* **A status column with three honest values.** Works · degraded, with the limit printed · not
  shipped. Only two rows of this project sit in the third and second.
* **The empty cut-out again.** M6 appears as an unused socket, a dead pin, a blank label, an
  unticked step, an empty foam cut-out and a shipping row. Six ways of saying the same thing is
  the clearest evidence yet that it is the actual next piece of work.

Nothing has been built in any of these rounds: drawings and this index only.

---

# Round six — AY to BA: the same stack, in plain actuarial language

Same drawing, no hardware words. The stack is kept because it is the clearest way to show what
feeds what; the vocabulary is not.

| Hardware words (earlier rounds) | What it is called here |
|---|---|
| bus / backplane / pin map | one shared set of figures, one definition of A/E |
| plate / cartridge / bay | a layer of the review |
| drives a pin / claims a name | produces a figure |
| hot-swap / swap SOP | replacing a check or a writer, and re-testing it |
| power budget | what it costs, in seconds, and whether it needs a click |
| shipped / degraded / not cast | works · works with a stated gap · not built |
| blanking panel, empty cut-out | **records of past reviews — not built** |

## Three orderings of the same seven things

| | Drawing | Order | Use it when |
|---|---|---|---|
| **AY** | [the work order](AY_stack_work_order.svg) | data → A/E analysis → what looks unexpected → what it might mean → ask the data → report, with **records underneath everything** | explaining the method to an actuary or an auditor: it is the order of the work, and it puts the missing audit trail where it belongs — at the bottom |
| **AZ** | [the screen order](AZ_stack_screen_order.svg) | the eight tabs as they appear, four graphs first | training someone on the app: the four graphs are one table seen four ways, so they cannot disagree |
| **BA** | [two stacks](BA_two_stacks_plain.svg) | what runs by itself (≈12 s) versus what only runs when you press it (minutes) | deciding what is trustworthy: the arithmetic is reproducible, the prose is a dated opinion |

**Pick.** If only one survives, **AY**: it is AO with the jargon removed, it puts *records of past
reviews* as the layer beneath everything — which is the honest place for the audit trail — and every
layer states its cost and whether it needs a click. Use **BA** beside it whenever the question is
"how much of this can I rely on without reading the code?"

Nothing has been built in any of these rounds: drawings and this index only.

---

# Round seven — BB: the stack the way it was asked for

[BB — the seven layers, 1 to 7, top to bottom](BB_stack_1_to_7.svg). Same visual language as
[AO](AO_stack_and_play.svg), turned the right way up: **1 at the top, 7 at the bottom**, plain
actuarial names, no bus, no pins, no philosophy panel — one line out to the right of each layer
saying what it is and what it does, plus a cost and whether it needs a press.

| | Layer | Built? | Cost |
|---|---|---|---|
| 1 | input and data transform | yes, automatic | ≈0.5 s |
| 2 | A/E graphs, by view | yes, automatic | four views, one A/E definition |
| 3 | statistical screen | yes, automatic | 12 checks · 11.5 s |
| 4 | LLM: find the insights | yes, on request | ≈2.5 min · reads the findings, not the data |
| 5 | LLM: chat with the data | yes, on request | ≈8 s a question · thread dies with the session |
| 6 | records and history | **not built** | nothing is stored, so no comparison, no audit trail, no RAG |
| 7 | report writer | yes, degraded | no charts (2 discards them), no history (6 absent) |

**This is the drawing to use from now on.** AO, AY and AZ stay as earlier variants; BB is the one
that matches how the system is actually explained to an actuary.

---

# Round eight — the last two rows were built, and the drawing was corrected

The table above is kept as it was drawn, because the two ⚠ rows are why this round exists. On
2026-11-07 the outstanding work was done and **BB was updated in place** rather than
redrawn, so the canonical diagram tells the truth today:

| | Layer | Now |
|---|---|---|
| 2 | A/E graphs, by view | the charts are also **published as files**, so a document can carry them |
| 6 | records and history | **built** — runs, findings, conversations and decisions in one SQLite file, plus every report the builder produced, kept byte for byte |
| 7 | report writer | built, and now **carries the charts and the history** instead of describing them |

The same test on the same subject at two dates can now be put side by side, which is the only
thing a single run could never do. What was built, what it refuses to do, and where it is
tested: [../RECORDS_AND_FIGURES.md](../RECORDS_AND_FIGURES.md).

Two honesty notes that survived the build:

* The record is **keyword retrieval over a dated store**, not embeddings, and it says so.
  It answers "what did we see last time", not "what does this mean".
* Stored reports are quoted **verbatim or not at all**: any passage the chat puts in
  quotation marks is checked against the stored bytes and named on the page if it does not
  match. Retrieval picks a report by book, view and date — never by similarity.
* Publication decisions still never change a statistic. Recording a run changes what is
  kept, not what was found.


---

# Round nine — BC: the audit trail drawn as one line

[BC — the audit trail, file to document](BC_audit_trail.svg). Not a seventh module: a
**line drawn through the six layers that already exist**, which is what an auditor asks for
and no earlier drawing showed. Left column is the link, right column is what it states and
where it was written down.

| | Link | Written by | Into |
|---|---|---|---|
| 1 | source data | the loaders, counted in `app.py::_run_step` | `runs.inputs` |
| 2 | cohort and settings | inside the grid build and `transform_00_ae`, at the point rows disappear | `runs.inputs` |
| 3 | statistical screen | the screen itself | `runs`, `findings` |
| 4 | model judgement | the analysts page, the moment answers arrive | `judgements` |
| 5 | questions asked | the chatbox, per turn | `chats`, `messages` |
| 6 | issued report | each report section, as it writes | `reports.cited`, `report_blocks` |

The two details that make it a trail rather than a log: exclusions are counted **where they
happen** with a reason, so 287,707 policies are not attached and 7,737 have no exposure
inside the window — not one number called *missing*; and usage is **emitted by the thing
that used it**, so "was this insight used in the report" is arithmetic over what each
section reported, never a text similarity dressed up as a finding.

Three honesty notes, drawn into the picture because they are load-bearing:

* Nothing is inferred from similar wording. Where a component never reported anything, the
  link is shown as a gap — and a run recorded before the trail existed keeps its gaps,
  because a plausible history is not evidence.
* A citation is the model's own account of its reasoning. It is checked for whether the
  thing named exists, not for whether it supports the claim; that judgement stays human.
* The trail counts and describes; it does not copy the data. Reproducing a figure still
  means the same bundle and the same settings, which is what the fingerprint and the
  recorded settings are for.

Full write-up, including what it cannot do: [../AUDIT_TRAIL.md](../AUDIT_TRAIL.md).

One standing rule for this folder, now that there are 55 of them: captions overflow, and
guessing by eye gets it wrong both ways. `scripts/check_drawings.py` loads the real font
and measures every text element against its canvas; it exits non-zero when anything spills.
It found one genuine overflow on its first run — a subtitle in [AW](AW_two_stacks.svg) that
measured 1,385 px on a 1,360 px canvas — and cleared two lines that the eyeball estimate
had accused for nothing.
