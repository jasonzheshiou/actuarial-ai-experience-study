// SlideAE.jsx — "Experience vs Assumption": A/E by experience year and re-cut by factor.
// Faithful port of pipeline/slides/slide_01_ae_by_year.py.
import React, { useState } from "react";
import { LineBand, MultiLine, BarAE, FacetLines, FacetMulti, LEVEL_PALETTE } from "../charts.jsx";
import { SegTabs, DataTable, Expander, Info, Warn, Note, MD, fmt3, fmtInt, fmt1 } from "../common.jsx";
import {
  ALL, RECOVERY, COLORS, FACTOR_NONE, measureLabel, scopeParts, fmtScopeHTML,
  summaryFor, byYearFor, byFactorFor, byFactorYearFor,
} from "../slices.js";

const TABS = ["By year (overall)", "Re-cut by factor"];
const MIX_ONLY = new Set(["Smoker Status", "State", "Distribution Channel", "Premium Type", "Inside Super"]);

const YEAR_COLS = [
  { key: "Year", label: "Year" },
  { key: "ClaimCount", label: "ClaimCount", fmt: fmtInt },
  { key: "ExpectedClaims", label: "ExpectedClaims", fmt: fmt1 },
  { key: "AERatio", label: "AERatio", fmt: fmt3 },
  { key: "LowerCI", label: "LowerCI", fmt: fmt3 },
  { key: "UpperCI", label: "UpperCI", fmt: fmt3 },
  { key: "PersonYears", label: "PersonYears", fmt: fmt1 },
];
const LEVEL_COLS = [
  { key: "Dimension", label: "Dimension", num: false },
  { key: "Level", label: "Level", num: false },
  { key: "ClaimCount", label: "ClaimCount", fmt: fmtInt },
  { key: "ExpectedClaims", label: "ExpectedClaims", fmt: fmt1 },
  { key: "AERatio", label: "AERatio", fmt: fmt3 },
  { key: "LowerCI", label: "LowerCI", fmt: fmt3 },
  { key: "UpperCI", label: "UpperCI", fmt: fmt3 },
  { key: "PersonYears", label: "PersonYears", fmt: fmt1 },
  { key: "CredibilityZ", label: "CredibilityZ", fmt: fmt3 },
  { key: "MeetsMinCohort", label: "MeetsMinCohort", pill: true },
];

const viewable = (rows) => rows.filter((r) => r.MeetsMinCohort);

function MetricStrip({ store, scope }) {
  const summary = summaryFor(store, scope);
  if (!summary.length) return null;
  return (
    <>
      <div className="eid-metrics">
        {summary.map((r) => {
          const help = `${fmtInt(r.ClaimCount)} observed vs ${fmtInt(r.ExpectedClaims)} expected over ${fmtInt(r.PersonYears)} exposure years, for the study window in the sidebar. Byar Poisson interval at the configured confidence level.`;
          return (
            <div key={r.Benefit} className="eid-metric" title={help}>
              <div className="lbl">{r.Measure || r.Benefit}</div>
              <div className="val">{fmt3(r.AERatio)}</div>
              <span className="delta">↑ CI {fmt3(r.LowerCI)}-{fmt3(r.UpperCI)}</span>
            </div>
          );
        })}
      </div>
      <Note>
        A/E above 1.0 means more events than the bundle's own Layer-B assumption predicted for
        this window. Expected is priced per cell — incidence per policy-year, recovery per
        disabled claim-month — so no line is anchored to its claim target.
      </Note>
      {(scope === ALL || scope === RECOVERY) && (
        <Note>
          **IP termination** is not another benefit: it counts return-to-work events against
          the assumed monthly recovery curves, so its exposure is disabled-claim years and
          its rates are not comparable in magnitude with the incidence lines — its A/E is.
        </Note>
      )}
    </>
  );
}

function MixWarning({ factor }) {
  if (!MIX_ONLY.has(factor)) return null;
  return (
    <Warn>
      {`**${factor} is an exposure-mix cut, not an assumption cut.** Layer B prices incidence by age, gender and occupation only, and its recovery curves by diagnosis only, so every level of ${factor.toLowerCase()} is priced at the same rate and the spread shown here comes entirely from the observed side. Read it as a difference in experience, not as a place where the assumption was wrong.`}
    </Warn>
  );
}

function SplitChart({ trend, factor }) {
  const benefits = [...new Set(trend.map((r) => r.Benefit))];
  const levels = [...new Set(trend.map((r) => r.Level))];
  const series = (benefit) => levels.map((lvl, i) => ({
    name: lvl,
    color: LEVEL_PALETTE[i % LEVEL_PALETTE.length],
    points: trend.filter((r) => r.Benefit === benefit && r.Level === lvl)
      .map((r) => ({ x: r.Year, y: r.AERatio })).sort((a, b) => a.x - b.x),
  })).filter((s) => s.points.length);
  if (benefits.length === 1) {
    return <MultiLine series={series(benefits[0])} title={`A/E by year, split by ${factor.toLowerCase()}`} />;
  }
  return (
    <>
      <div className="eid-chart-title">A/E by year, split by {factor.toLowerCase()}</div>
      <FacetMulti facets={benefits.map((b) => ({ title: `Benefit=${b}`, series: series(b), ref: 1.0 }))} />
      <div style={{ display: "flex", flexWrap: "wrap", gap: ".35rem 1rem", marginTop: ".4rem" }}>
        {levels.map((lvl, i) => (
          <span key={lvl} className="eid-chip"><i style={{ background: LEVEL_PALETTE[i % LEVEL_PALETTE.length] }} />{lvl}</span>
        ))}
      </div>
    </>
  );
}

function YearBody({ store, scope, factor }) {
  const byYear = byYearFor(store, scope);
  if (!byYear.length) return <Info>No A/E by year available for this bundle.</Info>;

  if (factor !== FACTOR_NONE) {
    const trend = viewable(byFactorYearFor(store, scope, factor));
    if (!trend.length) {
      return <Info>{`No rows for the factor **${factor}** in this selection. Diagnosis exists only for IP termination; the other factors cover every line.`}</Info>;
    }
    const levelsTable = viewable(byFactorFor(store, scope, factor)).sort((a, b) => a.AERatio - b.AERatio);
    return (
      <>
        <SplitChart trend={trend} factor={factor} />
        {levelsTable.length > 0 && (
          <>
            <h3>Whole window by {factor.toLowerCase()}</h3>
            <DataTable rows={levelsTable} cols={LEVEL_COLS}
              caption="Whole-window A/E per level, worst first. Intervals are Byar at the configured confidence level." />
            <MixWarning factor={factor} />
          </>
        )}
      </>
    );
  }

  const scoped = viewable(byYear);
  if (!scoped.length) return <Info>All year cells fall below the minimum cohort exposure. Lower it in the sidebar.</Info>;
  const suppressed = byYear.length - scoped.length;
  const benefits = [...new Set(scoped.map((r) => r.Benefit))];
  return (
    <>
      {suppressed > 0 && <Note>{suppressed} year cell(s) suppressed for thin exposure.</Note>}
      {scope !== ALL && benefits.length === 1 ? (
        <LineBand rows={scoped} title={`${measureLabel(benefits[0])}: A/E by experience year`}
          color={COLORS[benefits[0]] || "var(--amber)"} />
      ) : (
        <>
          <div className="eid-chart-title">A/E by experience year, by measure</div>
          <FacetLines
            facets={benefits.map((b) => ({
              title: `Benefit=${b}`,
              color: COLORS[b] || "var(--amber)",
              rows: scoped.filter((r) => r.Benefit === b).sort((a, b) => a.Year - b.Year),
            }))}
          />
        </>
      )}
      <h3>Observed and expected counts by year</h3>
      {benefits.map((b) => (
        <Expander key={b} title={`${measureLabel(b)} — yearly detail`} open={scope !== ALL}>
          <DataTable rows={scoped.filter((r) => r.Benefit === b).sort((a, b) => a.Year - b.Year)}
            cols={YEAR_COLS} caption="Expected is the bundle's Layer-B assumption priced per cell." />
        </Expander>
      ))}
    </>
  );
}

function FactorTab({ store, scope, factor }) {
  if (factor === FACTOR_NONE) {
    return <Info>**Choose a factor in the sidebar** to re-cut this view. The whole-window totals on the other tab already reflect whatever factor is selected here.</Info>;
  }
  const all = viewable(byFactorFor(store, scope, factor));
  if (!all.length) {
    return <Info>{`No rows for **${factor}** in this selection. Diagnosis exists only for IP termination; every other factor covers all four incidence lines too.`}</Info>;
  }
  const single = scope !== ALL;
  const benefits = [...new Set(all.map((r) => r.Benefit))];
  const trend = viewable(byFactorYearFor(store, scope, factor));
  return (
    <>
      {single ? (
        <BarAE
          rows={all.map((r) => ({ label: String(r.Level), value: r.AERatio, lo: r.LowerCI, hi: r.UpperCI }))}
          title={`A/E by ${factor.toLowerCase()}`}
          color={COLORS[benefits[0]] || "var(--amber)"}
        />
      ) : (
        <>
          <div className="eid-chart-title">A/E by {factor.toLowerCase()}</div>
          <div className="eid-grid">
            {benefits.map((b) => (
              <BarAE key={b}
                rows={all.filter((r) => r.Benefit === b).map((r) => ({ label: String(r.Level), value: r.AERatio, lo: r.LowerCI, hi: r.UpperCI }))}
                title={`Benefit=${b}`} height={230} />
            ))}
          </div>
        </>
      )}
      <DataTable rows={[...all].sort((a, b) => a.AERatio - b.AERatio)} cols={LEVEL_COLS}
        caption="CredibilityZ is the classical credibility weight for the level; thin exposure is suppressed at the sidebar threshold." />
      <MixWarning factor={factor} />
      {trend.length > 0 && (
        <>
          <h3>{factor} over time</h3>
          <SplitChart trend={trend} factor={factor} />
          <Note>
            Each line is one level of the factor. A level that moves with the others is
            following the book; one that diverges is where the difference sits.
          </Note>
        </>
      )}
    </>
  );
}

export function SlideAE({ store, state }) {
  const [tab, setTab] = useState(0);
  const scope = state.measure;
  const factor = state.factor;
  const scopeP = scopeParts(store, scope);
  return (
    <>
      <div className="eid-field" style={{ margin: "0 0 .4rem" }}>
        <label>View</label>
        <SegTabs options={TABS} index={tab} set={setTab} />
      </div>
      <h2 className="slide-h">Experience vs Assumption — {TABS[tab]}</h2>
      <hr className="hair" />
      <div className="eid-dim" style={{ fontSize: ".85rem" }}
        dangerouslySetInnerHTML={{ __html: fmtScopeHTML(scopeP) }} />
      {tab === 1
        ? <FactorTab store={store} scope={scope} factor={factor} />
        : <><MetricStrip store={store} scope={scope} /><YearBody store={store} scope={scope} factor={factor} /></>}
      <Expander title="How to read this">
        <MD text={`**What the expected side is.** Each incidence cell is priced from the
bundle's own \`actuarial_assumptions\` (Layer B): an expected rate per 1,000 at the cell's
attained age, times the gender factor, times the occupation multiplier, times the
person-years in force. Each disabled claim-month is priced against the assumed recovery
curve for that claim's diagnosis. Nothing here divides by observed counts, so a line
whose actuals were generated to hit a target is not automatically A/E of 1.0.

**What the band means.** Byar's Poisson interval on the observed count, at the
confidence level in the sidebar. A point estimate outside 1.0 whose interval still
crosses 1.0 is not evidence of anything.

**Narrowing the window** re-prices exposure and expected claims over the selected years
only, so the overall A/E moves with it. The boundary years are counted for the part of
the year inside the window, which is why a narrowed figure will not equal the bundle's
own report summed over the same years.`} />
      </Expander>
    </>
  );
}
