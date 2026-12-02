// App.jsx — dashboard shell: sidebar (bundle box, scope controls, nav, analysis config)
// plus the slide area with the pipeline running in-browser. Mirrors app.py's structure;
// copy follows the Streamlit app.
import React, { useEffect, useMemo, useState } from "react";
import { SLIDES } from "./slides.jsx";
import { EMBED, startHeightReporter } from "../core/embed.js";
import { buildAll } from "../core/pipeline.js";
import { runStatEngine, formatFindingsPack } from "../core/stats-engine.js";
import { loadJSON, saveJSON, dropJSON } from "./persist.js";
import { useDemo } from "./demo.js";
import { MEASURES, ALL, FACTOR_NONE, FACTOR_OPTIONS, LABELS } from "./slices.js";
import { StatusLine } from "./common.jsx";

// The embedded (?embed=1) copy drops the model-driven slides: it ships no endpoint.
const VIEWS = EMBED ? SLIDES.filter((s) => !s.hideInEmbed) : SLIDES;

const DEFAULTS = {
  confidence_level: 0.95,
  full_credibility_threshold: 1082.41,
  min_cohort_size: 30,
  scale_factor: 1000,
  numerator_basis: "incurred",
};

export const DEFAULT_STATE = {
  measure: ALL,
  factor: FACTOR_NONE,
  ...DEFAULTS,
  studyStart: null, // int YYYYMMDD, filled from bundle span
  studyEnd: null,
  recalcAuto: false,
};

function usePipeline(bundle, cfg) {
  const key = useMemo(() => JSON.stringify(cfg), [cfg]);
  const [out, setOut] = useState(null);
  useEffect(() => {
    let alive = true;
    setOut((s) => (s ? { ...s, stale: true } : null));
    const t = setTimeout(() => {
      const t0 = performance.now();
      const frames = buildAll(bundle, cfg);
      const ms = Math.round(performance.now() - t0);
      if (alive) setOut({ frames, ms, stale: false });
    }, 30);
    return () => { alive = false; clearTimeout(t); };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return out;
}

export function App({ bundle }) {
  const [state, setState] = useState(() => ({
    ...DEFAULT_STATE,
    studyStart: ymdStrTo(bundle.meta.study_start),
    studyEnd: ymdStrTo(bundle.meta.study_end),
  }));
  // The app opens on Architecture — the map of everything else (user choice).
  const [slideId, setSlideId] = useState(VIEWS.find((v) => v.id === "intro") ? "intro" : VIEWS[0].id);
  const set = (patch) => setState((s) => ({ ...s, ...patch }));

  // Sidebar visibility, like Streamlit's hide/show: a « tab on desktop, an overlay
  // drawer opened by ☰ on phones (closed by default there). Remembered per browser.
  const isPhone = () => window.matchMedia("(max-width: 900px)").matches;
  const [sideOpen, setSideOpen] = useState(() => {
    try { const v = localStorage.getItem("eid.side"); if (v !== null) return v === "1"; } catch { /* private mode */ }
    return !isPhone();
  });
  useEffect(() => { try { localStorage.setItem("eid.side", sideOpen ? "1" : "0"); } catch { /* ignore */ } }, [sideOpen]);
  useEffect(() => startHeightReporter(), []);

  const cfg = {
    study_start: state.studyStart,
    study_end: state.studyEnd,
    confidence_level: state.confidence_level,
    full_credibility_threshold: state.full_credibility_threshold,
    min_cohort_size: state.min_cohort_size,
    scale_factor: state.scale_factor,
    numerator_basis: state.numerator_basis,
  };
  const pipeline = usePipeline(bundle, cfg);

  // Statistical screen: computed on demand (or when "recalculate when view changes" is
  // on). Keyed by scope + analysis config so a stale report is never shown after a change.
  const statsKey = JSON.stringify([state.measure, cfg]);
  const STATS_CACHE = "eid.statscache";
  // Bump when the engine's finding shape or the screen's reading of it changes, so
  // browsers holding an older cached report recompute instead of restoring stale output.
  const STATS_CACHE_V = 5;
  const [statsOut, setStatsOut] = useState(null); // { key, report, ms }
  const [statsBusy, setStatsBusy] = useState(false);
  const [statsError, setStatsError] = useState("");
  const runStats = React.useCallback(() => {
    if (!pipeline || pipeline.stale) return;
    setStatsBusy(true); setStatsError("");
    setTimeout(() => {
      try {
        const t0 = performance.now();
        const report = runStatEngine(pipeline.frames, cfg, state.measure);
        const ms = Math.round(performance.now() - t0);
        const key = JSON.stringify([state.measure, cfg]);
        setStatsOut({ key, report, ms });
        // Cache for refresh (the engine is deterministic for this key, so the cache
        // stays valid until the key changes). forPrompt is a function — reattached on load.
        const { forPrompt, ...plain } = report;
        saveJSON(STATS_CACHE, { v: STATS_CACHE_V, key, ms, at: Date.now(), report: plain });
      } catch (e) {
        setStatsError(String((e && e.message) || e));
      } finally {
        setStatsBusy(false);
      }
    }, 30);
  }, [pipeline, cfg, state.measure]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (state.recalcAuto && pipeline && !pipeline.stale) runStats();
  }, [statsKey, state.recalcAuto, pipeline?.stale]); // eslint-disable-line react-hooks/exhaustive-deps

  // A refresh finds the last run waiting, provided the view and config still match its key.
  useEffect(() => {
    if (!pipeline || pipeline.stale || statsOut) return;
    const c = loadJSON(STATS_CACHE, null);
    if (c && c.v === STATS_CACHE_V && c.key === statsKey && c.report) {
      const r = c.report;
      r.forPrompt = (scope) => formatFindingsPack(r, scope);
      setStatsOut({ key: c.key, report: r, ms: c.ms, restoredAt: c.at });
    }
  }, [pipeline?.stale, statsKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const clearStats = React.useCallback(() => { setStatsOut(null); dropJSON(STATS_CACHE); }, []);

  const store = pipeline
    ? {
        bundle, cfg, ...pipeline,
        measure: state.measure, factor: state.factor,
        stats: statsOut && statsOut.key === statsKey ? statsOut.report : null,
        statsKey, statsMs: statsOut && statsOut.key === statsKey ? statsOut.ms : null,
        statsRestoredAt: statsOut && statsOut.key === statsKey ? statsOut.restoredAt || null : null,
        statsBusy, statsError,
      }
    : null;

  const demo = useDemo();
  const active = VIEWS.find((s) => s.id === slideId) || VIEWS[0];
  const winY0 = Math.floor(state.studyStart / 10000);
  const winY1 = Math.floor(state.studyEnd / 10000);
  const inverted = state.studyStart > state.studyEnd;
  const frameCount = pipeline ? Object.keys(pipeline.frames).filter((k) => Array.isArray(pipeline.frames[k])).length : 0;

  return (
    <>
    <div className={"eid-shell " + (sideOpen ? "side-open" : "side-closed")}>
      <aside className="eid-side">
        <button className="eid-side-toggle" title="Hide controls" aria-label="Hide controls" onClick={() => setSideOpen(false)}>⟨</button>
        <h1 className="title">📉 Experience<br /><span className="em">Investigation</span></h1>
        <div className="eid-box ok"><span className="bt">Generator bundle loaded</span></div>
        {demo ? (
          <div className="eid-box" style={{ borderColor: "var(--amber)" }}>
            <span className="bt" style={{ color: "var(--amber)" }}>DEMO — model actions replay saved results</span>
          </div>
        ) : null}
        <details className="eid-exp">
          <summary>Bundle details</summary>
          <div className="exp-body">
            <div className="eid-pre">sample://embedded</div>
            <div><b className="mono">Policies</b>: {fmtInt(bundle.meta.n_policies)}</div>
            {Object.entries(bundle.claims).map(([b, t]) => (
              <div key={b}><b className="mono">{b} claims</b>: {fmtInt(t.n)}</div>
            ))}
            <div className="eid-help">
              <b>Study window</b>: {bundle.meta.study_start} → {bundle.meta.study_end}<br />
              <b>Fingerprint</b>: <span className="mono">{bundle.meta.fingerprint}</span><br />
              <b>Controls injected</b>: {controlsLine(bundle.meta.controls)}
            </div>
          </div>
        </details>

        <hr className="hair" />
        <Field label="Measure" help="Applies to every slide. Death, Trauma / CI, TPD and Income Protection are claim-incidence lines; IP termination measures how fast disabled claimants return to work against the assumed recovery curves. Switching re-renders only — every line is always computed.">
          <select value={state.measure} onChange={(e) => set({ measure: e.target.value })}>
            {[...MEASURES, ALL].map((v) => <option key={v} value={v}>{LABELS[v] || v}</option>)}
          </select>
        </Field>
        <Field label="Factor" help="Splits the current page by this attribute on every slide. 'No factor' shows each measure whole. Diagnosis only has an expected side for IP termination, since that is the one place the assumption is keyed on it.">
          <select value={state.factor} onChange={(e) => set({ factor: e.target.value })}>
            {FACTOR_OPTIONS(true).map((v) => <option key={v} value={v}>{v}</option>)}
          </select>
        </Field>

        <hr className="hair" />
        <div className="eid-field">
          <label>Go to</label>
          <nav className="eid-nav">
            {VIEWS.map((s) => (
              <button key={s.id} className={s.id === slideId ? "on" : ""} onClick={() => { setSlideId(s.id); if (isPhone()) setSideOpen(false); }}>
                <span className="dot" /> {s.label}
              </button>
            ))}
          </nav>
        </div>

        <hr className="hair" />
        <h3 style={{ marginTop: ".4rem" }}>Analysis configuration</h3>
        <Field label="Confidence level" help="Interval level for the A/E confidence band (Byar's Poisson approximation). Also sets the significance level α = 1 − this, which every statistical screen test is judged against.">
          <span className="rangeval">{state.confidence_level.toFixed(2)}</span>
          <input type="range" min="0.90" max="0.99" step="0.01" value={state.confidence_level}
            onChange={(e) => set({ confidence_level: parseFloat(e.target.value) })} />
        </Field>
        <Field label="Full credibility threshold" help="Claim count needed for full credibility. The classical 1082.41 is (1.96/0.05)²: full credibility to within 5% at 95%.">
          <input type="number" min="1" max="100000" step="50" value={state.full_credibility_threshold}
            onChange={(e) => set({ full_credibility_threshold: parseFloat(e.target.value) })} />
        </Field>
        <Field label="Minimum cohort exposure" help="Cells below this many person-years are suppressed from charts and tables.">
          <input type="number" min="0" max="100000" step="10" value={state.min_cohort_size}
            onChange={(e) => set({ min_cohort_size: parseFloat(e.target.value) })} />
        </Field>
        <Field label="Rate scale factor" help="Rate basis, e.g. 1000 is per 1,000 person-years.">
          <select value={state.scale_factor} onChange={(e) => set({ scale_factor: parseInt(e.target.value) })}>
            {[100, 1000, 10000].map((v) => <option key={v} value={v}>{fmtInt(v)}</option>)}
          </select>
        </Field>
        <Field label="Claim numerator basis" help="The industry benchmark is calibrated to pre-decline claim counts, so 'All notified claims' is the like-for-like basis for A/E. Choosing 'Accepted claims only' measures accepted experience against an unadjusted benchmark, which reads as favourable experience by roughly the acceptance rate rather than by anything in the data.">
          <div className="eid-radios">
            {[["incurred", "All notified claims"], ["accepted", "Accepted claims only"]].map(([v, l]) => (
              <label key={v}>
                <input type="radio" name="numerator_basis" checked={state.numerator_basis === v}
                  onChange={() => set({ numerator_basis: v })} /> {l}
              </label>
            ))}
          </div>
        </Field>
        <div className="eid-field">
          <h3 style={{ margin: ".4rem 0 .3rem", fontSize: "1.02rem" }}>Study window</h3>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: ".5rem" }}>
            <div><label className="mini">From</label>
              <input type="date" value={ymdToStr(state.studyStart)} min={bundle.meta.study_start} max={bundle.meta.study_end}
                onChange={(e) => e.target.value && set({ studyStart: ymdStrTo(e.target.value) })} /></div>
            <div><label className="mini">To</label>
              <input type="date" value={ymdToStr(state.studyEnd)} min={bundle.meta.study_start} max={bundle.meta.study_end}
                onChange={(e) => e.target.value && set({ studyEnd: ymdStrTo(e.target.value) })} /></div>
          </div>
          <div className="eid-help">Generated span {winY0}–{winY1}. Narrowing re-prices exposure and expected claims over the selected years only, so every figure on every page recomputes — including the overall A/E level.</div>
        </div>
        <button className="eid-btn" style={{ width: "100%", marginTop: ".6rem" }}
          title="Resets the analysis settings above to their defaults and rebuilds every frame from the embedded bundle."
          onClick={() => setState((s) => ({
            ...DEFAULT_STATE,
            studyStart: ymdStrTo(bundle.meta.study_start),
            studyEnd: ymdStrTo(bundle.meta.study_end),
            measure: s.measure, factor: s.factor,
          }))}>
          Refresh the dashboard
        </button>
      </aside>

      <main className="eid-main">
        {inverted ? (
          <div className="eid-box err">
            <div className="bt">Study window is inverted</div>
            'From' ({ymdToStr(state.studyStart)}) is after 'To' ({ymdToStr(state.studyEnd)}). Set 'From' on or before 'To'.
          </div>
        ) : !store ? (
          <div className="eid-status"><span className="eid-spin" /> building the pipeline…</div>
        ) : (
          <>
            <StatusLine ms={store.ms} stale={store.stale} frames={frameCount} />
            <active.Render store={store} state={state} set={set} bundle={bundle} runStats={runStats} clearStats={clearStats} />
          </>
        )}
      </main>
    </div>
      <button className="eid-side-opener" title="Show controls" aria-label="Show controls" onClick={() => setSideOpen(true)}>☰ Controls</button>
      <div className="eid-backdrop" onClick={() => setSideOpen(false)} />
    </>
  );
}

export function Field({ label, help, children }) {
  return (
    <div className="eid-field">
      <label>{label} {help ? <span title={help} style={{ cursor: "help", color: "var(--faint)" }}>ⓘ</span> : null}</label>
      {children}
      {help ? <div className="eid-help">{help}</div> : null}
    </div>
  );
}

export function ymdStrTo(s) { return s ? parseInt(String(s).replaceAll("-", ""), 10) : 0; }
export function ymdToStr(v) {
  if (!v) return "";
  const y = Math.floor(v / 10000), m = Math.floor(v / 100) % 100, d = v % 100;
  return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}
export function fmtInt(v) { return (v ?? 0).toLocaleString("en-AU"); }
export function controlsLine(controls) {
  const parts = [];
  for (const [k, arr] of Object.entries(controls || {})) {
    if (Array.isArray(arr) && arr.length) parts.push(`${k} (${arr.length})`);
  }
  return parts.length ? parts.join(", ") : "none";
}
