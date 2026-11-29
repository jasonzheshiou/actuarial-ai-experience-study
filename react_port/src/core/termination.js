// termination.js — port of transform_01_termination.py (lapse).
// No Expected anywhere: lapse is never an A/E (Layer B carries no lapse basis).
import { POLICY_DIMS, labelFor, groupCells } from "./ae.js";

const DURATION_EDGES = [0, 1, 2, 5, 10, Infinity];
const DURATION_LABELS = ["<1 yr", "1-2 yrs", "2-5 yrs", "5-10 yrs", "10 yrs+"];
const DAY = 86400000;
const SEP = "\u0001";

function durationBand(yrs) {
  for (let i = 0; i < 5; i++) if (yrs >= DURATION_EDGES[i] && yrs < DURATION_EDGES[i + 1]) return DURATION_LABELS[i];
  return null;
}
const round3 = (x) => Math.round(x * 1000) / 1000;
function startOfDay(ymd) { return Date.UTC(Math.floor(ymd / 10000), Math.floor(ymd / 100) % 100 - 1, ymd % 100); }
function endOfDay(ymd) { return Date.UTC(Math.floor(ymd / 10000), Math.floor(ymd / 100) % 100 - 1, ymd % 100) + 86399999; }

function rateRow(py, lapses, cfg) {
  return {
    PersonYears: py,
    Lapses: lapses,
    AnnualisedLapseRate: py > 0 ? lapses / py : null,
    MeetsMinCohort: py >= cfg.min_cohort_size,
  };
}

function inForceAt(cells, year) {
  const jan1 = Date.UTC(year, 0, 1);
  let n = 0;
  for (let p = 0; p < cells.policyIssue.length; p++) {
    if (cells.policyIssue[p] != null && cells.policyIssue[p] <= jan1
      && cells.policyEffExpiry[p] != null && cells.policyEffExpiry[p] >= jan1) n++;
  }
  return n;
}

function lapseOne(cells, cfg) {
  const startMs = startOfDay(cfg.study_start), endMs = endOfDay(cfg.study_end);
  const inWindow = [];
  cells.policyLapse.forEach((ms, p) => {
    if (ms != null && ms >= startMs && ms <= endMs) inWindow.push(p);
  });
  const lapYear = inWindow.map((p) => ({ p, y: new Date(cells.policyLapse[p]).getUTCFullYear() }));

  const byYear = new Map();
  lapYear.forEach(({ y }) => byYear.set(y, (byYear.get(y) || 0) + 1));

  const exposedYear = groupCells(cells, ["Year"]);
  const lapse_by_year = exposedYear.map((r) => ({
    Benefit: cells.benefit, Year: r.Year,
    ...rateRow(r.PersonYears, byYear.get(r.Year) || 0, cfg),
    InForceAtYearStart: inForceAt(cells, r.Year),
  }));

  const lapse_by_factor = [], lapse_by_factor_year = [];
  for (const dim of POLICY_DIMS) {
    const levels = cells.dimLevels[dim];
    const codesPerPolicy = cells.dimCodes[dim];
    const cLY = new Map(), cL = new Map();
    lapYear.forEach(({ p, y }) => {
      const lvl = levels[codesPerPolicy[p]];
      cLY.set(`${lvl}${SEP}${y}`, (cLY.get(`${lvl}${SEP}${y}`) || 0) + 1);
      cL.set(lvl, (cL.get(lvl) || 0) + 1);
    });
    const expLY = groupCells(cells, [dim, "Year"]);
    const totals = new Map();
    for (const r of expLY) {
      lapse_by_factor_year.push({
        Benefit: cells.benefit, Level: String(r[dim]), Year: r.Year,
        ...rateRow(r.PersonYears, cLY.get(`${r[dim]}${SEP}${r.Year}`) || 0, cfg),
        Dimension: labelFor(dim),
      });
      const t = totals.get(r[dim]) || { py: 0 };
      t.py += r.PersonYears; totals.set(r[dim], t);
    }
    for (const [lvl, t] of totals) {
      lapse_by_factor.push({
        Benefit: cells.benefit, Level: String(lvl),
        ...rateRow(t.py, cL.get(lvl) || 0, cfg),
        Dimension: labelFor(dim),
      });
    }
  }

  const durations = inWindow.map((p) => (cells.policyLapse[p] - cells.policyIssue[p]) / DAY / 365.25);
  const bandRows = [];
  const totalLapses = inWindow.length;
  for (let i = 0; i < DURATION_LABELS.length; i++) {
    const inBand = durations.filter((d) => durationBand(d) === DURATION_LABELS[i]);
    if (!inBand.length) continue;
    bandRows.push({
      Benefit: cells.benefit, DurationBand: DURATION_LABELS[i],
      Lapses: inBand.length,
      MeanDurationYears: round3(inBand.reduce((s, v) => s + v, 0) / inBand.length),
      ShareOfLapsed: totalLapses ? inBand.length / totalLapses : null,
    });
  }

  const totalPy = exposedYear.reduce((s, r) => s + r.PersonYears, 0);
  const sortedD = [...durations].sort((a, b) => a - b);
  const median = sortedD.length
    ? (sortedD.length % 2 ? sortedD[(sortedD.length - 1) / 2]
      : (sortedD[sortedD.length / 2 - 1] + sortedD[sortedD.length / 2]) / 2)
    : null;
  const attached = cells.policyIds.length;
  const lapse_summary = {
    Benefit: cells.benefit,
    PoliciesAttached: attached,
    PoliciesLapsed: totalLapses,
    LapseShare: attached ? totalLapses / attached : null,
    TotalPersonYears: totalPy,
    MeanAnnualisedLapseRate: totalPy ? totalLapses / totalPy : null,
    MedianDurationAtLapseYears: median,
    MeanDurationAtLapseYears: sortedD.length ? sortedD.reduce((s, v) => s + v, 0) / sortedD.length : null,
    AssumedLapseBasisInBundle: false,
  };
  return { lapse_by_year, lapse_by_factor, lapse_by_factor_year, lapse_by_duration: bandRows, lapse_summary: [lapse_summary] };
}

export function buildTermination(grids, cfg) {
  const out = { lapse_by_year: [], lapse_by_factor: [], lapse_by_factor_year: [], lapse_by_duration: [], lapse_summary: [] };
  for (const benefit of Object.keys(grids)) {
    const r = lapseOne(grids[benefit], cfg);
    for (const k of Object.keys(out)) out[k].push(...r[k]);
  }
  return out;
}
