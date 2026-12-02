# Experience Investigation Dashboard

**Open the app: <https://jasonzheshiou-site.pages.dev/eid-experience-investigation>**
(hosted by GitHub Pages as a single self-contained file — no server, no install)

**Demo link: <https://jasonzheshiou-site.pages.dev/eid-experience-investigation?demo=1>**
— model actions replay saved results instead of calling an endpoint (see [Demo mode](#demo-mode)).

A short guided tour is embedded on the app's own **Introduction** slide
([MP4](video/Experience-Investigation-Dashboard-Tour.mp4), 103 s).

## The journey: a core first, rings as the technology earns it

This dashboard grew in rings around a core that never broke.

1. **The core — Experience vs Assumption.** Load a sealed bundle of synthetic policies and
   answer the actuarial question directly: *is a line of business running off assumption,
   and in which year?* Everything on this slide is arithmetic on the bundle — A/E by year,
   per benefit, confidence intervals. Deterministic, reviewable, testable in isolation.
2. **The statistical screen.** Once the numbers were trustworthy, a battery of seven
   detectors joined: trend, volatility, shock-year, credibility and shape tests, each
   publishing its evidence beside the finding. Ground truth lives in committed parity
   dumps (`react_port/parity_stats/`), so a regression shows up as a failing comparison,
   not a vibe.
3. **LLM recommendations.** Only when models could be *checked* were they let in: one
   prompt, N samplings, a fact sheet as the only source of numbers, consensus counted
   across samplings, and every claim required to cite the figures it was given. Nothing
   the model says reaches the screen unverified by the record.
4. **Ask the Data.** Free questions, answered strictly from the figures on the page, with
   the cited lines shown beside every answer and charts drawn by the app — never the model.
5. **Report Builder.** Written section by section against the same fact sheet, figures
   checked against the record as each section lands, and the assembled document hashed and
   sealed. One saved report per data set, replaceable but never duplicated.
6. **Audit Trail, Records & Purging, Architecture.** The trust layer: every stage logs what
   went in and what came out, retention is explicit and purgable, and the Architecture
   slide documents the whole system in-app.

The point of the ring structure is **modularity as testability**: each capability can be
switched on, pressed, verified and replaced independently, and a new ring joins only when
its output can be checked against the record. The bundle seal (a data hash) ties every
figure, finding, recommendation and report back to the exact inputs it was computed from.

## Install, run, develop

The app is one HTML file with everything embedded — data bundle, statistical engine, UI.

- **Just open it:** `react_port/dist/experience-investigation.html` in any browser
  (`file://` works; a static server like `python3 -m http.server` in `react_port/dist/`
  also works and lets the tour video embed).
- **Deploy it:** copy the file to your Pages host as `eid-experience-investigation.html`
  and copy `react_port/dist/Experience-Investigation-Dashboard-Tour.mp4` beside it.
- **Develop:** the source is `react_port/src/` (React, no framework server). Edit, then
  `node build.mjs` in `react_port/` regenerates the single-file bundle in `dist/`.
- The Python folders (`pipeline/`, `tests/`, `scripts/`) are the journey so far: the
  Streamlit predecessor's engine, the bundle generators and the statistical ground truth.
  They are not needed to run the dashboard (the Streamlit entry `app.py` is kept on disk
  but untracked); `pytest` (with `requirements.txt` in a venv) exercises the engine.

## Demo mode

Pressing **Generate recommendations**, **Ask** or **Build report** normally calls the
configured model. In demo mode those same buttons replay what is already in the record —
the saved recommendations, saved answers (with their charts redrawn from the data), the
assembled report from drafted sections — and **no request is ever sent**.

- Turn it on with the **`?demo=1`** URL (the demo is one link) or the checkbox in
  *Model endpoint → Demo mode*; an amber **DEMO** chip in the sidebar keeps it honest.
- Turn it off the same way; live calls resume instantly, nothing was removed or rewritten.
- When a question has no saved answer, the app says so instead of inventing one.
- **The record ships inside the file.** The real development results (the 10-sampling
  recommendation set, the recorded answers, the report drafts, the call ledger) are
  embedded in the bundle and written into the browser's storage on its first visit —
  so the demo works on any machine, anywhere the file is hosted. One-shot: if a
  reviewer presses Purge, nothing reappears.

## Model setup (live mode)

Open **Model endpoint (OpenAI-compatible)** on the LLM Recommendations (or Ask) slide:

- **Base URL** — any OpenAI-compatible server, e.g. `http://192.168.1.59:8080/v1`; if a
  local server omits CORS headers, run `node scripts/llm-proxy.mjs` and point at
  `http://127.0.0.1:8788/v1`.
- **Model / API key / reasoning effort / max tokens** — per your server.
- Tick **Enable model calls from this page** and press generate.

Requests go straight from your browser to that address — nothing is proxied or stored.
The slides show an honest cost line before you press: a single recommendation sampling
takes minutes on a local single-queue server, and samplings run in series, so set the
count to what you actually need.
