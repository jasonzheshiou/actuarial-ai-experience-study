// ratepage.jsx — shared presentation for the Actual Rate and Assumption Rate pages
// (port of pipeline/slides/_rate_common.py). Rates arrive pre-computed; nothing divides here.
import React from "react";
import { ChartBase, LEVEL_PALETTE } from "./charts.jsx";
import { DataTable, Expander, Info, Warn, Note, MD, fmtInt, fmt1, fmt3 } from "./common.jsx";
import {
  ALL, RECOVERY, FACTOR_NONE, measureLabel, scopeParts, fmtScopeHTML, COLORS,
  summaryFor, byYearFor, byFactorFor, byFactorYearFor,
} from "./slices.js";

const INCIDENCE_UNIT = "policy person-years";
const RECOVERY_UNIT = "disabled claim-years";
const unitFor = (b) => (b === RECOVERY ? RECOVERY_UNIT : INCIDENCE_UNIT);

const fmtRate = (v) => v == null || Number.isNaN(v) ? "n/a"
  : Math.abs(v) >= 100 ? fmtInt(v) : Number(v).toFixed(1);

function yTitle(store, column, single) {
  const scale = store.cfg.scale_factor;
  const counted = single === RECOVERY ? "Recoveries" : "Claims";
  if (single != null) return `${counted} per ${scale.toLocaleString("en-AU")} ${unitFor(single)}`;
  return `${counted} per ${scale.toLocaleString("en-AU")} — unit shown on each panel`;
}
const panelTitle = (b, scale) => `${measureLabel(b)}\nper ${scale.toLocaleString("en-AU")} ${unitFor(b)}`;

function PanelTitle({ benefit, scale }) {
  return <span style={{ whiteSpace: "pre-line" }}>{panelTitle(benefit, scale)}</span>;
}

/** One line per panel over years. */
function RateTrend({ store, rows, column, title }) {
  const scale = store.cfg.scale_factor;
  const benefits = [...new Set(rows.map((r) => r.Benefit))];
  const multi = benefits.length > 1;
  if (!multi) {
    const data = rows.filter((r) => r.Benefit === benefits[0]).sort((a, b) => a.Year - b.Year);
    return <RateLine rows={data} column={column} title={title}
      yT={yTitle(store, column, benefits[0])} panel={<PanelTitle benefit={benefits[0]} scale={scale} />} />;
  }
  return (
    <>
      <div className="eid-chart-title">{title}</div>
      <div className="eid-grid">
        {benefits.map((b) => (
          <RateLine key={b} rows={rows.filter((r) => r.Benefit === b)} column={column}
            yT={yTitle(store, column, b)} panel={<PanelTitle benefit={b} scale={scale} />} compact />
        ))}
      </div>
    </>
  );
}

function RateLine({ rows, column, title, yT, panel, compact }) {
  const data = [...rows].sort((a, b) => a.Year - b.Year);
  if (!data.length) return null;
  const xs = data.map((d) => d.Year);
  const ys = data.map((d) => d[column]);
  return (
    <ChartBase w={compact ? 420 : 660} h={compact ? 210 : 330} xdom={xs} ydom={[0, Math.max(...ys, 0) * 1.08]}
      title={panel || title} yFmt={(v) => v.toLocaleString("en-AU", { maximumFractionDigits: 1 })}>
      {({ x, y }) => (
        <>
          <path d={data.map((d, i) => `${i ? "L" : "M"}${x(d.Year).toFixed(1)},${y(d[column]).toFixed(1)}`).join("")}
            fill="none" stroke="var(--amber)" strokeWidth="1.7" />
          {data.map((d) => (
            <circle key={d.Year} cx={x(d.Year)} cy={y(d[column])} r="2.4" fill="var(--amber)">
              <title>{`${d.Year}: ${fmtRate(d[column])}${yT ? " · " + yT : ""}`}</title>
            </circle>
          ))}
        </>
      )}
    </ChartBase>
  );
}

/** Factor re-cut: bars by level, then one line per level over years. */
function RateSplit({ store, levels, trend, column, factor, heading }) {
  const scale = store.cfg.scale_factor;
  const benefits = [...new Set(levels.map((r) => r.Benefit))];
  const multi = benefits.length > 1;
  const tLevels = [...new Set(trend.map((r) => r.Level))];
  const seriesFor = (benefit) => tLevels.map((lvl, i) => ({
    name: lvl, color: LEVEL_PALETTE[i % LEVEL_PALETTE.length],
    points: trend.filter((r) => r.Benefit === benefit && r.Level === lvl)
      .map((r) => ({ x: r.Year, y: r[column] })).sort((a, b) => a.x - b.x),
  })).filter((s) => s.points.length);
  return (
    <>
      <h3>Recut by {factor}</h3>
      {!multi ? (
        <LevelBars rows={levels} column={column} factor={factor} panel={<PanelTitle benefit={benefits[0]} scale={scale} />} />
      ) : (
        <div className="eid-grid">
          {benefits.map((b) => (
            <LevelBars key={b} rows={levels.filter((r) => r.Benefit === b)} column={column} factor={factor} compact
              panel={<PanelTitle benefit={b} scale={scale} />} />
          ))}
        </div>
      )}
      {trend.length > 0 && (multi ? (
        <>
          <div className="eid-chart-title">{heading} by year, one line per {factor.toLowerCase()}</div>
          <div className="eid-grid">
            {benefits.map((b) => (
              <RateMulti key={b} series={seriesFor(b)} panel={<PanelTitle benefit={b} scale={scale} />} column={column} />
            ))}
          </div>
        </>
      ) : (
        <RateMulti series={seriesFor(benefits[0])} column={column}
          title={`${heading} by year, one line per ${factor.toLowerCase()}`} />
      ))}
      {trend.length > 0 && (
        <Note>
          {`Facets are separate lines (${trend.some((r) => r.Benefit !== trend[0].Benefit) ? "each with its own exposure unit" : "one line"}); colour is the ${factor.toLowerCase()} level within that facet.`}
        </Note>
      )}
      <Legend levels={tLevels} />
      <DataTable
        rows={[...levels].sort((a, b) => (b[column] ?? -1) - (a[column] ?? -1))}
        caption={null}
        cols={[
          { key: "Benefit", label: "Line", num: false },
          { key: "Level", label: "Level", num: false },
          { key: "ClaimCount", label: "Observed", fmt: fmtInt },
          { key: "ExpectedClaims", label: "Expected", fmt: fmt1 },
          { key: "PersonYears", label: "Exposure", fmt: fmtInt },
          { key: column, label: "Rate", fmt: (v) => v == null ? "n/a" : Number(v).toFixed(2) },
        ]}
      />
    </>
  );
}

function Legend({ levels }) {
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: ".35rem 1rem", margin: ".4rem 0" }}>
      {levels.map((lvl, i) => (
        <span key={lvl} className="eid-chip"><i style={{ background: LEVEL_PALETTE[i % LEVEL_PALETTE.length] }} />{lvl}</span>
      ))}
    </div>
  );
}

function RateMulti({ series, title, panel, column }) {
  const pts = series.flatMap((s) => s.points);
  if (!pts.length) return null;
  const xs = [...new Set(pts.map((p) => p.x))].sort((a, b) => a - b);
  return (
    <ChartBase w={660} h={330} xdom={xs} ydom={[0, Math.max(...pts.map((p) => p.y), 0) * 1.08]}
      title={panel || title} yFmt={(v) => v.toLocaleString("en-AU", { maximumFractionDigits: 1 })}>
      {({ x, y }) => (
        <>
          {series.map((s) => (
            <g key={s.name}>
              <path d={s.points.map((p, i) => `${i ? "L" : "M"}${x(p.x).toFixed(1)},${y(p.y).toFixed(1)}`).join("")}
                fill="none" stroke={s.color} strokeWidth="1.5" />
              {s.points.map((p) => <circle key={p.x} cx={x(p.x)} cy={y(p.y)} r="2" fill={s.color}><title>{`${s.name} · ${p.x}: ${fmtRate(p.y)}`}</title></circle>)}
            </g>
          ))}
        </>
      )}
    </ChartBase>
  );
}

function LevelBars({ rows, column, factor, panel, compact }) {
  if (!rows.length) return null;
  const ys = rows.map((r) => r[column] ?? 0);
  const w = compact ? 420 : Math.max(660, rows.length * 46);
  const bw = (w - 60) / rows.length;
  return (
    <ChartBase w={w} h={compact ? 230 : 330} xdom={rows.map((_, i) => i)} ydom={[0, Math.max(...ys) * 1.08]} title={panel}>
      {({ x, y }) => (
        <>
          {rows.map((r, i) => {
            const cx = 46 + bw * (i + 0.5);
            return (
              <g key={i}>
                <rect x={cx - bw * 0.3} width={bw * 0.6} y={y(r[column] ?? 0)} height={Math.max(0, y(0) - y(r[column] ?? 0))} fill="var(--amber)" opacity="0.85">
                  <title>{`${r.Level}: ${fmtRate(r[column])}`}</title>
                </rect>
                <text x={cx} y={(compact ? 230 : 330) - 22} transform={`rotate(-38 ${cx} ${(compact ? 230 : 330) - 22})`} textAnchor="end" fontSize="9.5" fill="var(--faint)" fontFamily="var(--mono)">{String(r.Level)}</text>
              </g>
            );
          })}
        </>
      )}
    </ChartBase>
  );
}

const viewable = (rows) => rows.filter((r) => r.MeetsMinCohort);

export function RatePage({ store, state, column, heading, opening, children }) {
  const scope = state.measure;
  const factor = state.factor;
  const scale = store.cfg.scale_factor;
  const scopeP = scopeParts(store, scope);
  const summary = summaryFor(store, scope);

  let body = null;
  if (!summary.length || summary.every((r) => r[column] == null)) {
    body = <Info>No rate data available for this bundle.</Info>;
  } else {
    const byYear = viewable(byYearFor(store, scope));
    body = (
      <>
        <div className="eid-metrics">
          {summary.map((r) => (
            <div key={r.Benefit} className="eid-metric"
              title={`${fmtInt(r.ClaimCount)} observed vs ${fmtInt(r.ExpectedClaims)} expected over ${fmtInt(r.PersonYears)} ${unitFor(r.Benefit)} in the selected window, expressed per ${scale.toLocaleString("en-AU")} of that exposure.`}>
              <div className="lbl">{r.Measure || measureLabel(r.Benefit)}</div>
              <div className="val">{fmtRate(r[column])}</div>
            </div>
          ))}
        </div>
        <Note>
          {`Rates are per ${scale.toLocaleString("en-AU")} of each line's own exposure unit — ${INCIDENCE_UNIT} for the four incidence lines, ${RECOVERY_UNIT} for IP termination — and cover the study window in the sidebar. Change the basis there to rescale; the panels stay comparable to themselves over time, not across panels.`}
        </Note>
        {!byYear.length ? (
          <Info>Every cell is below the minimum cohort exposure. Lower it in the sidebar.</Info>
        ) : factor !== FACTOR_NONE ? (
          <FactorView store={store} scope={scope} factor={factor} column={column} byYear={byYear} heading={heading} />
        ) : (
          <>
            <RateTrend store={store} rows={byYear} column={column} title={`${heading} by experience year`} />
            <CountsTables store={store} byYear={byYear} column={column} />
          </>
        )}
      </>
    );
  }

  return (
    <>
      <h2 className="slide-h">{heading === "Actual experience rate" ? "Actual Rate" : heading === "Assumption rate" ? "Assumption Rate" : heading}</h2>
      <hr className="hair" />
      <h3 style={{ marginTop: 0 }}>{heading}</h3>
      <Note>{opening}</Note>
      <div className="eid-dim" style={{ fontSize: ".85rem" }} dangerouslySetInnerHTML={{ __html: fmtScopeHTML(scopeP) }} />
      {body}
      {children}
    </>
  );
}

function FactorView({ store, scope, factor, column, byYear, heading }) {
  let levels = viewable(byFactorFor(store, scope, factor));
  let trend = viewable(byFactorYearFor(store, scope, factor));
  if (!levels.length) {
    return (
      <>
        <Warn>
          {`No rows for the factor **${factor}** in this selection. Diagnosis exists only for IP termination, since no other line is assumed to differ by diagnosis. Set the factor back to *No factor* to see the unsplit rates.`}
        </Warn>
        <RateTrend store={store} rows={byYear} column={column} title={`${heading} by experience year`} />
      </>
    );
  }
  return <RateSplit store={store} levels={levels} trend={trend} column={column} factor={factor} heading={heading} />;
}

function CountsTables({ store, byYear, column }) {
  const scale = store.cfg.scale_factor;
  const benefits = [...new Set(byYear.map((r) => r.Benefit))];
  return (
    <>
      <h3>Counts and exposure by year</h3>
      {benefits.map((b) => {
        const part = byYear.filter((r) => r.Benefit === b).sort((a, c) => a.Year - c.Year);
        const cols = ["Year", "ClaimCount", "ExpectedClaims", "PersonYears", column]
          .filter((c) => c in part[0])
          .map((c) => ({
            key: c, label: c,
            fmt: c === "Year" ? undefined
              : c === "ClaimCount" ? fmtInt
                : c === column ? fmtRate : fmt1,
          }));
        return (
          <Expander key={b} title={`${measureLabel(b)} — ${part[0].Year} to ${part[part.length - 1].Year}`}>
            <Note>{`Exposure is ${unitFor(b)}; the rate column is per ${scale.toLocaleString("en-AU")} of it.`}</Note>
            <DataTable rows={part} cols={cols} />
          </Expander>
        );
      })}
    </>
  );
}
