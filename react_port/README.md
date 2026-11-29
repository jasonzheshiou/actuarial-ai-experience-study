# Experience Investigation — React port

Single self-contained HTML (`dist/experience-investigation.html`) that reproduces the
Streamlit Experience Investigation Dashboard entirely in the browser: the sample bundle
is embedded (gzip + base64), and every calculation — A/E grids, Byar intervals,
credibility, lapse triangles, IP recovery pricing, assumption repricing, the statistical
engine — is re-implemented in JavaScript and parity-checked against the Python app.

## Build

    npm install
    npm run build          # → dist/experience-investigation.html (~1.8 MB)

Regenerate the embedded sample after touching the generator:

    ../.venv/bin/python ../scripts/export_react_sample.py

Parity suites (ground truth dumped from the Python app via `.venv/bin/python`):

    node test/parity.mjs           # 21 frames, ae + lapse + recovery + assumption
    node test/statsparity.mjs      # statistical engine, 6 scopes

## Model calls (LLM Recommendations, Ask the Data, Report narrative)

Any OpenAI-compatible endpoint works; configure it in the sidebar of those pages
(stored in `localStorage`). The browser sends the request directly. If your server does
not send CORS headers (most local ones don't), start the shipped relay:

    node scripts/llm-proxy.mjs --target http://192.168.1.59:8080
    # then use base URL  http://127.0.0.1:8788/v1

The final embedded sample on stack.html ships with model calls disabled: it is pure
computation, no network.
