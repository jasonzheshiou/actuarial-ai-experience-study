// SlideAssumption.jsx — expected rates plus the Layer-B tables behind them
// (slide_04_assumption_rate.py).
import React from "react";
import { RatePage } from "../ratepage.jsx";
import { ChartBase, LEVEL_PALETTE } from "../charts.jsx";
import { DataTable, Expander, Note } from "../common.jsx";
import { BENEFITS } from "../slices.js";

const OPENING =
  "Expected events divided by the same exposure used on the actual-rate page, so the " +
  "two are directly comparable. Expected is priced per cell from the bundle's " +
  "`actuarial_assumptions`: an incidence rate at the cell's attained age, times the " +
  "gender factor, times the occupation multiplier, times in-force exposure — or, for " +
  "IP termination, the assumed monthly recovery probability for the claim's diagnosis.";

function AgeFacet({ frames }) {
  const rows = frames.assumption_incidence;
  const byB = {};
  for (const r of rows) (byB[r.Benefit] = byB[r.Benefit] || []).push(r);
  return (
    <div className="eid-grid">
      {Object.keys(byB).map((b) => {
        const data = [...byB[b]].sort((a, c) => a.Age - c.Age);
        const xs = data.map((d) => d.Age);
        const ys = data.map((d) => d.RatePer1000);
        const hi = Math.max(...ys) * 1.1;
        return (
          <ChartBase key={b} w={420} h={210} xdom={[xs[0], xs[xs.length - 1]]} ydom={[0, hi]}
            title={"Benefit=" + b} xFmt={(v) => String(Math.round(v))}
            yFmt={(v) => (v >= 10 ? v.toFixed(0) : v.toFixed(1))}>
            {({ x, y }) => (
              <path d={data.map((d, i) => (i ? "L" : "M") + x(d.Age).toFixed(1) + "," + y(d.RatePer1000).toFixed(1)).join("")}
                fill="none" stroke="var(--amber)" strokeWidth="1.6" />
            )}
          </ChartBase>
        );
      })}
    </div>
  );
}

function AgePivot({ frames }) {
  const rows = frames.assumption_incidence;
  const ages = [...new Set(rows.map((r) => r.Age))].sort((a, b) => a - b);
  const bens = [...new Set(rows.map((r) => r.Benefit))];
  const idx = {};
  for (const r of rows) idx[r.Benefit + "|" + r.Age] = r.RatePer1000;
  const data = ages.map((a) => {
    const row = { Age: a };
    for (const b of bens) row[b] = idx[b + "|" + a];
    return row;
  });
  return (
    <DataTable rows={data}
      cols={[{ key: "Age", label: "Age" }, ...bens.map((b) => ({ key: b, label: b, fmt: (v) => v == null ? "—" : Number(v).toFixed(4) }))]} />
  );
}

function RecoveryCurves({ frames }) {
  const rows = frames.assumption_recovery;
  if (!rows.length) return null;
  const diags = [...new Set(rows.map((r) => r.Diagnosis))].sort();
  const pts = rows.filter((r) => r.AssumedRate > 0);
  const xs = [0, Math.max(...rows.map((r) => r.DurationMonth))];
  const ys = pts.map((r) => Math.log10(Math.max(r.AssumedRate, 1e-12)));
  const lo = Math.floor(Math.min(...ys)) - 0.3, hi = Math.ceil(Math.max(...ys)) + 0.1;
  const yTicks = [];
  for (let e = Math.ceil(lo); e <= Math.floor(hi); e++) yTicks.push(Math.pow(10, e));
  return (
    <ChartBase w={660} h={330} xdom={xs} ydom={[lo, hi]} title="Assumed monthly recovery curves"
      yFmt={(v) => { const p = Math.pow(10, v); return p >= 0.01 ? p.toFixed(2) : p.toExponential(0); }}
      xFmt={(v) => String(Math.round(v))}>
      {({ x, y }) => (
        <>
          {yTicks.map((t) => (
            <g key={t}>
              <line x1={46} x2={646} y1={y(Math.log10(t))} y2={y(Math.log10(t))} stroke="var(--hair)" />
              <text x={40} y={y(Math.log10(t)) + 3} textAnchor="end" fontSize="9.5" fill="var(--faint)" fontFamily="var(--mono)">{t}</text>
            </g>
          ))}
          {diags.map((d, i) => {
            const data = rows.filter((r) => r.Diagnosis === d && r.AssumedRate > 0);
            const col = LEVEL_PALETTE[i % LEVEL_PALETTE.length];
            return (
              <g key={d}>
                <path d={data.map((r, j) => (j ? "L" : "M") + x(r.DurationMonth).toFixed(1) + "," + y(Math.log10(r.AssumedRate)).toFixed(1)).join("")}
                  fill="none" stroke={col} strokeWidth="1.4" />
              </g>
            );
          })}
        </>
      )}
    </ChartBase>
  );
}

function AppliedAssumptions({ store }) {
  const f = store.frames;
  const calibrated = f.ae_summary.length ? f.ae_summary[0].CalibratedToTarget : null;
  return (
    <>
      <hr className="hair" />
      <h3>The assumption being applied</h3>
      <Note>Straight from this bundle's metadata. These are the inputs, not a fitted summary: nothing here is re-derived from observed claims.</Note>
      {calibrated != null && (
        <Note>
          {calibrated
            ? "This bundle ships `calibrate_to_target: true`, so the expected totals are anchored onto the claim targets by a per-benefit scalar applied *after* pricing. The tables below are pre-scaling and therefore sit below the rates actually used — see `TargetOverAssumption` on the A/E page."
            : "This bundle ships `calibrate_to_target: false`, so the scalar that anchors expected onto the claim targets has already been folded into the tables below. They are the rates as applied, but they will not equal the generator's published base table by a per-benefit constant."}
        </Note>
      )}
      {f.assumption_incidence.length > 0 && (
        <>
          <h3>Incidence rate per 1,000 person-years, by attained age</h3>
          <AgeFacet frames={f} />
          <Expander title="Age table as numbers">
            <AgePivot frames={f} />
          </Expander>
        </>
      )}
      {f.assumption_multipliers.length > 0 && (
        <>
          <h3>Multipliers and out-of-range rule</h3>
          <Note>The gender factor applies to female lives; male is the 1.0 base. Occupation multipliers apply on top of the age rate. `NaN` under *Outside table ages* means the rate is clamped to the table ends rather than defaulted — that is Death's rule, because Death is interpolated between ages.</Note>
          <DataTable rows={f.assumption_multipliers}
            cols={[
              { key: "Benefit", label: "Benefit", num: false },
              { key: "Factor", label: "Factor", num: false },
              { key: "Value", label: "Value", fmt: (v) => v == null ? "NaN" : Number(v.toFixed(6)).toString() },
            ]} />
        </>
      )}
      {f.assumption_recovery.length > 0 && (
        <>
          <h3>Assumed recovery probability by duration month</h3>
          <RecoveryCurves frames={f} />
          <Note>Curves are monotonically non-increasing: most returns to work happen early, and from month 60 the rate is flat. The recovery A/E compares what the book actually did against these.</Note>
        </>
      )}
    </>
  );
}

export function SlideAssumption({ store, state }) {
  return (
    <RatePage store={store} state={state} column="AssumptionRate"
      heading="Assumption rate" opening={OPENING}>
      <AppliedAssumptions store={store} />
    </RatePage>
  );
}
