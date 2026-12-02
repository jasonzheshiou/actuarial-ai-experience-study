// charts.jsx — dependency-free SVG charts in the house style (warm paper, amber ink).
import React from "react";

const M = { l: 46, r: 14, t: 26, b: 30 }; // margins

function ticks(min, max, count = 5) {
  if (!Number.isFinite(min) || !Number.isFinite(max) || min === max) return [min || 0];
  const span = max - min;
  const step0 = Math.pow(10, Math.floor(Math.log10(span / count)));
  const err = span / count / step0;
  const step = step0 * (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1);
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step) out.push(Number(v.toFixed(10)));
  return out;
}
function niceDomain(min, max, pad = 0.08) {
  const span = (max - min) || Math.abs(max) || 1;
  return [min - span * pad, max + span * pad];
}

function ScaleX(xs, w) { return (v) => M.l + ((v - xs[0]) / ((xs[xs.length - 1] - xs[0]) || 1)) * (w - M.l - M.r); }
function ScaleY(dom, h) { return (v) => h - M.b - ((v - dom[0]) / ((dom[1] - dom[0]) || 1)) * (h - M.t - M.b); }

function ChartBase({ w = 640, h = 300, xdom, ydom, title, yFmt, xFmt, padBottom = 0, children }) {
  const x = ScaleX(xdom, w);
  const y = ScaleY(ydom, h);
  const yT = ticks(ydom[0], ydom[1], 5);
  const xT = xdom.length <= 12 ? xdom.filter((_, i) => i % Math.ceil(xdom.length / 10) === 0) : ticks(xdom[0], xdom[xdom.length - 1], 6);
  return (
    <div className="eid-chart" style={padBottom ? { paddingBottom: `${padBottom}px` } : undefined}>
      {title ? <div className="ct">{title}</div> : null}
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={typeof title === "string" ? title : "chart"} style={{ overflow: "visible" }}>
        {yT.map((t) => (
          <g key={`y${t}`}>
            <line x1={M.l} x2={w - M.r} y1={y(t)} y2={y(t)} stroke="var(--hair)" strokeWidth="1" />
            <text x={M.l - 6} y={y(t) + 3} textAnchor="end" fontSize="10" fill="var(--faint)" fontFamily="var(--mono)">{(yFmt || ((v) => String(Math.round(v * 100) / 100)))(t)}</text>
          </g>
        ))}
        {xT.map((t) => (
          <text key={`x${t}`} x={x(t)} y={h - 8} textAnchor="middle" fontSize="10" fill="var(--faint)" fontFamily="var(--mono)">{(xFmt || ((v) => String(v)))(t)}</text>
        ))}
        {children({ x, y, w, h })}
      </svg>
    </div>
  );
}

const path = (pts) => pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(2)},${p[1].toFixed(2)}`).join("");

/** A/E over years with the Byar band and a parity line. */
export function LineBand({ rows, title, color = "var(--amber)", height = 300, fmt3 = true, segments = [], markers = [] }) {
  const data = [...rows].sort((a, b) => a.Year - b.Year);
  if (!data.length) return null;
  const xs = data.map((d) => d.Year);
  const ys = data.flatMap((d) => [d.AERatio, d.LowerCI, d.UpperCI].filter((v) => v != null));
  const segY = segments.map((s) => s.y).filter((v) => v != null);
  const [lo, hi] = niceDomain(Math.min(...ys, ...segY, 0), Math.max(...ys, ...segY, 1.0));
  return (
    <ChartBase w={660} h={height} xdom={xs} ydom={[lo, hi]} title={title}
      yFmt={(v) => v.toFixed(fmt3 ? 1 : 1)} xFmt={(v) => String(v)}>
      {({ x, y }) => (
        <>
          <polygon
            points={[...data.map((d) => `${x(d.Year)},${y(d.UpperCI ?? d.AERatio)}`),
              ...[...data].reverse().map((d) => `${x(d.Year)},${y(d.LowerCI ?? d.AERatio)}`)].join(" ")}
            fill="color-mix(in srgb, var(--amber) 14%, transparent)" stroke="none" />
          <line x1={M.l} x2={660 - M.r} y1={y(1)} y2={y(1)} stroke="var(--dim)" strokeDasharray="2 3" />
          <text x={660 - M.r} y={y(1) - 4} textAnchor="end" fontSize="9.5" fill="var(--dim)" fontFamily="var(--mono)">parity (1.0)</text>
          {segments.map((s, i) => s.y == null ? null : (
            <g key={`s${i}`}>
              <line x1={x(s.from_x)} x2={x(s.to_x)} y1={y(s.y)} y2={y(s.y)}
                stroke="var(--prose)" strokeWidth="1.6" strokeDasharray="5 3" opacity="0.8">
                <title>{`${s.label || "fitted"}: ${Number(s.y).toFixed(3)}`}</title>
              </line>
              <text x={(x(s.from_x) + x(s.to_x)) / 2} y={y(s.y) - 4} textAnchor="middle"
                fontSize="9" fill="var(--soft)" fontFamily="var(--mono)">{s.label || ""}</text>
            </g>
          ))}
          {markers.map((m, i) => m.x == null ? null : (
            <g key={`m${i}`}>
              <line x1={x(m.x)} x2={x(m.x)} y1={M.t} y2={height - M.b} stroke="var(--dim)" strokeDasharray="2 2" opacity="0.7">
                <title>{`${m.label || "marker"} · ${m.x}`}</title>
              </line>
              {m.label ? (
                <text x={x(m.x) + 3} y={M.t + 9} fontSize="9" fill="var(--faint)" fontFamily="var(--mono)">{m.label}</text>
              ) : null}
            </g>
          ))}
          <path d={path(data.map((d) => [x(d.Year), y(d.AERatio)]))} fill="none" stroke={color} strokeWidth="1.8" />
          {data.map((d) => (
            <circle key={d.Year} cx={x(d.Year)} cy={y(d.AERatio)} r="2.6" fill={color}>
              <title>{`${d.Year} · A/E ${d.AERatio.toFixed(3)} · obs ${fmtInt(d.ClaimCount)} / exp ${Math.round(d.ExpectedClaims).toLocaleString("en-AU")}`}</title>
            </circle>
          ))}
        </>
      )}
    </ChartBase>
  );
}

/** Many lines over years (factor splits). */
export function MultiLine({ series, title, parity = 1.0, height = 340, yFmt }) {
  // NB: the parity level prop is NOT named "ref" — React intercepts that prop
  // and function components never receive it (old callers silently lost their
  // reference_y). parity=null omits the reference line entirely.
  const all = series.flatMap((s) => s.points);
  if (!all.length) return null;
  const xs = [...new Set(all.map((p) => p.x))].sort((a, b) => a - b);
  const ys = all.map((p) => p.y).filter((v) => v != null);
  const dom = parity != null ? [Math.min(...ys, parity), Math.max(...ys, parity)] : [Math.min(...ys), Math.max(...ys)];
  const [lo, hi] = niceDomain(dom[0], dom[1]);
  return (
    <>
      <ChartBase w={660} h={height} xdom={xs} ydom={[lo, hi]} title={title} yFmt={yFmt || ((v) => v.toFixed(2))}>
        {({ x, y }) => (
          <>
            {parity != null && (
              <>
                <line x1={M.l} x2={660 - M.r} y1={y(parity)} y2={y(parity)} stroke="var(--dim)" strokeDasharray="2 3" />
                <text x={660 - M.r} y={y(parity) - 4} textAnchor="end" fontSize="9.5" fill="var(--dim)" fontFamily="var(--mono)">parity ({parity})</text>
              </>
            )}
            {series.map((s) => (
              <g key={s.name}>
                <path d={path(s.points.map((p) => [x(p.x), y(p.y)]))} fill="none" stroke={s.color} strokeWidth="1.6" />
                {s.points.map((p) => <circle key={p.x} cx={x(p.x)} cy={y(p.y)} r="2.2" fill={s.color}><title>{`${s.name} · ${p.x} · ${p.y.toFixed(3)}`}</title></circle>)}
              </g>
            ))}
          </>
        )}
      </ChartBase>
      <div style={{ display: "flex", flexWrap: "wrap", gap: ".35rem 1rem", marginTop: ".4rem" }}>
        {series.map((s) => (
          <span key={s.name} className="eid-chip"><i style={{ background: s.color }} />{s.name}</span>
        ))}
      </div>
    </>
  );
}

/** Bar chart of A/E by level with the parity reference. */
export function BarAE({ rows, title, height = 320, color = "var(--amber)" }) {
  if (!rows.length) return null;
  const ys = rows.flatMap((r) => [r.value, r.lo, r.hi].filter((v) => v != null));
  const [lo, hi] = niceDomain(Math.min(...ys, 0), Math.max(...ys, 1));
  const w = Math.max(660, rows.length * 46);
  const bw = (w - M.l - M.r) / rows.length;
  // Rotated level labels paint BELOW the svg box (overflow is visible), so the
  // wrapper must reserve that depth or the labels land on the next text block.
  // A -38° label of n monospace glyphs reaches ~n·3.6px past its anchor at H-8.
  const maxLen = rows.reduce((a, r) => Math.max(a, String(r.label).length), 0);
  const room = Math.min(150, Math.max(0, Math.round(maxLen * 3.6) - 8));
  const H = height;
  return (
    <ChartBase w={w} h={H} xdom={rows.map((_, i) => i)} ydom={[lo, hi]} title={title} yFmt={(v) => v.toFixed(2)} xFmt={() => ""} padBottom={room}>
      {({ x, y }) => (
        <>
          <line x1={M.l} x2={w - M.r} y1={y(1)} y2={y(1)} stroke="var(--dim)" strokeDasharray="2 3" />
          {rows.map((r, i) => {
            const cx = M.l + bw * (i + 0.5);
            const y0 = y(Math.max(r.value, 0)), y1 = y(0);
            return (
              <g key={i}>
                <rect x={cx - bw * 0.3} width={bw * 0.6} y={Math.min(y0, y(0))} height={Math.abs(y1 - y0)} fill={r.color || color} opacity="0.85">
                  <title>{`${r.label}: ${r.value == null ? "n/a" : r.value.toFixed(3)}`}</title>
                </rect>
                {r.lo != null && (
                  <line x1={cx} x2={cx} y1={y(r.hi)} y2={y(r.lo)} stroke="var(--prose)" strokeWidth="1" opacity="0.55" />
                )}
                <text x={cx} y={H - 8} transform={`rotate(-38 ${cx} ${H - 8})`} textAnchor="end" fontSize="9.5" fill="var(--faint)" fontFamily="var(--mono)">{r.label}</text>
              </g>
            );
          })}
        </>
      )}
    </ChartBase>
  );
}

/** Small multiples: one mini A/E line per facet. */
export function FacetLines({ facets, height = 190 }) {
  return (
    <div className="eid-grid">
      {facets.map((f) => (
        <ChartBase key={f.title} w={420} h={height} title={<span style={{ color: "var(--soft)", fontWeight: 400 }}>{f.title}</span>}
          xdom={f.rows.map((d) => d.Year)} ydom={(() => {
            const ys = f.rows.flatMap((d) => [d.AERatio, d.LowerCI, d.UpperCI].filter((v) => v != null));
            return niceDomain(Math.min(...ys), Math.max(...ys));
          })()}
          yFmt={(v) => v.toFixed(1)} xFmt={(v) => String(v).slice(2)}>
          {({ x, y, w }) => (
            <>
              <line x1={M.l} x2={w - M.r} y1={y(1)} y2={y(1)} stroke="var(--dim)" strokeDasharray="2 3" />
              <path d={path(f.rows.map((d) => [x(d.Year), y(d.AERatio)]))} fill="none" stroke={f.color} strokeWidth="1.6" />
            </>
          )}
        </ChartBase>
      ))}
    </div>
  );
}

function fmtInt(v) { return (v ?? 0).toLocaleString("en-AU"); }


/** Cycle palette for factor-level lines (one colour per level, shared across facets). */
export const LEVEL_PALETTE = [
  "#e2a63f", "#5aa7d8", "#46b47e", "#ff6b85", "#9b8cff", "#39b8a6",
  "#e2793f", "#c9a0c9", "#8fb35c", "#d98b52", "#7d8ea1", "#b8b06a",
];

/** Small multiples, each with several coloured lines (factor splits). */
export function FacetMulti({ facets, height = 210 }) {
  return (
    <div className="eid-grid">
      {facets.map((f) => {
        const pts = f.series.flatMap((s) => s.points);
        if (!pts.length) return null;
        const xs = [...new Set(pts.map((p) => p.x))].sort((a, b) => a - b);
        const ys = pts.map((p) => p.y);
        const withRef = f.ref != null ? [f.ref] : [];
        const [lo, hi] = niceDomain(Math.min(...ys, ...withRef), Math.max(...ys, ...withRef));
        return (
          <ChartBase key={f.title} w={420} h={height} xdom={xs} ydom={[lo, hi]} title={f.title}
            yFmt={(v) => v.toFixed(1)} xFmt={(v) => String(v).slice(2)}>
            {({ x, y, w }) => (
              <>
                {f.ref != null && (
                  <>
                    <line x1={M.l} x2={w - M.r} y1={y(f.ref)} y2={y(f.ref)} stroke="var(--dim)" strokeDasharray="2 3" />
                    <text x={w - M.r} y={y(f.ref) - 4} textAnchor="end" fontSize="9" fill="var(--dim)" fontFamily="var(--mono)">parity (1.0)</text>
                  </>
                )}
                {f.series.map((s) => (
                  <g key={s.name}>
                    <path d={path(s.points.map((p) => [x(p.x), y(p.y)]))} fill="none" stroke={s.color} strokeWidth="1.5" />
                    {s.points.map((p) => <circle key={p.x} cx={x(p.x)} cy={y(p.y)} r="2" fill={s.color}><title>{`${s.name} · ${p.x} · ${p.y.toFixed(3)}`}</title></circle>)}
                  </g>
                ))}
              </>
            )}
          </ChartBase>
        );
      })}
    </div>
  );
}

export { ChartBase };
