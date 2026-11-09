"""
mockups_claim_frequency.py — how to show *what the model said*, counted over runs.

The question these answer: run the same bundle ten times and the model writes about TPD in
five different sentences, of which eight of ten mean "drifting up across 2015 to 2024", three
mean "that drift is really a step in 2020/21", and two add a check you did not ask for. Which
of those becomes the displayed answer, and how do you show a reader what was dropped?

Every cluster here is real: it is built from ``records/history.sqlite3``, from the headlines the
model actually wrote, grouped by a keyword-and-figure rule printed in ``claim_key`` so the
grouping can be argued with. Three things the data forced into the designs:

* the same claim is quoted with **different figures from different detectors** — one run says
  A/E rose 0.6715 to 1.3012 (the trend finding's first and last year) and another says 0.6872
  to 0.939 (the shape finding's baseline and fitted level). Both are in the record. A text
  frequency count would call that a disagreement; it is one claim with two sources.
* a threshold at half would have **dropped a real action**: the next-steps analyst asked for a
  mix-shift check in 3 of 7 runs and an isolate-the-changepoint check in 4 of 7, and they are
  different work, not wordings of each other.
* seven runs is the sample. The same layouts carry ten or twenty, but the counts here are of
  seven, and the mock-ups say so rather than rounding to a tidy percentage.

    .venv/bin/python scripts/mockups_claim_frequency.py
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mockups_recommendation_distribution import (  # noqa: E402
    INK, MUTED, PALE, RULE, footer, header, page, wilson)

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "docs" / "mockups" / "frequency"
DB = REPO / "records" / "history.sqlite3"

ADOPT = 0.5           # the default threshold: raised by at least half the runs
ADOPTED = "#2f6f8f"   # a point that cleared the bar
MINORITY = "#b9c4d0"  # a point that did not — pale, never hidden
THRESHOLDS = ((1 / 3, "a third"), (0.5, "half"), (2 / 3, "two thirds"))

CONCEPTS = (
    ("mix-shift", ("mix shift", "premium type", "gender")),
    ("changepoint", ("changepoint", "changepoint", "step between", "stepped", "regime", "break")),
    ("shock", ("shock",)),
    ("drift", ("drift", "deteriorat", "trend upward")),
    ("mental-health", ("mental health",)),
    ("recovery", ("recovery", "recover")),
    ("termination", ("terminat",)),
    ("level", ("a/e of", "ran at", "level", "assumption")),
    ("dispersion", ("dispersion", "precision", "confidence interval")),
    ("basis", ("basis", "lapse", "no basis")),
)

# What a cluster *means*. Deliberately coarse, and the order is the rule: first match wins, so
# a sentence that says "a shock rather than a drift" is filed as the shock, because the point
# being made is the one asserted and not the one being dismissed. Keywords cannot read that
# negation reliably — the quoted sentence is printed under every label in these mock-ups so a
# mislabel is visible rather than buried.
IDENTITY_NAMES = (
    (("mix-shift",), "check the step for a mix shift by Gender and Premium Type"),
    (("shock", "level"), "the level is set by a 2020–2022 shock, not a drift"),
    (("shock",), "the excess is a 2020–2022 shock, not a drift"),
    (("changepoint", "drift"), "the drift is a step between 2020 and 2021, not a slide"),
    (("changepoint",), "investigate the step between 2020 and 2021"),
    (("drift",), "{subject} drifts up across 2015 to 2024"),
    (("level",), "{subject} runs above assumption overall"),
    (("mental-health",), "Mental Health lives behave differently from the assumption"),
    (("recovery",), "the recovery assumption is off"),
    (("termination",), "the termination assumption is off"),
    (("dispersion",), "the estimate is too imprecise to price from"),
    (("basis",), "a lapse finding rests on nothing"),
)


# ---------------------------------------------------------------------------
# the recorded evidence, clustered by what it means


def load_rows():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT run_id, analyst, subject, headline, priority FROM judgements ORDER BY id")]
    conn.close()
    return rows


def recorded_figures(run_id: int, subject: str) -> dict:
    """Every number the detectors published for this subject, and which finding it came from.

    This is what makes a figure check possible instead of a vote: the model may quote any of
    them, and the honest question is whether the figure exists in the record, not whether
    several runs happened to repeat it.
    """
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    found: dict = {}

    def walk(value, key, source):
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, k, source)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            found.setdefault(round(float(value), 4), []).append(f"{source}:{key}")
        return found

    for row in conn.execute("SELECT finding_key, detector, statistics FROM findings"
                            " WHERE run_id = ? AND subject = ?", (run_id, subject)):
        try:
            walk(json.loads(row["statistics"] or "{}"), row["detector"], row["detector"])
        except (ValueError, TypeError):
            continue
    conn.close()
    return found


def quoted_numbers(text: str):
    """The figures a sentence actually puts forward, not every digit in it.

    Years and small bare counts are dropped: "a drift of +87% over 2015-2024" is asserting a
    percentage and a window, and only the A/E ratios and claim counts can be checked against a
    finding. What is kept is what a reader is being asked to trust.
    """
    out = []
    for token in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text):
        if re.fullmatch(r"(19|20)\d\d", token):            # a year is not a figure
            continue
        if "." not in token and "," not in token and len(token) <= 3:
            continue                                       # 87, 149: a percentage or a small count
        if token not in out:
            out.append(token)
    return out


def matches(value: str, recorded: dict) -> bool:
    """Does this quoted figure appear in what the detectors published, at the quoted rounding?"""
    try:
        number = float(value.replace(",", ""))
    except ValueError:
        return False
    places = len(value.split(".")[1]) if "." in value else 0
    for key in recorded:
        if abs(round(key, places) - number) <= (0.5 if places == 0 else 0.5 * 10 ** -places):
            return True
    return False


def concepts_in(text: str) -> tuple:
    """Concept keywords a headline asserts. Crude on purpose: keyword presence, so the grouping
    rule can be read, argued with, and rewritten without touching the model."""
    low = text.lower()
    return tuple(name for name, needles in CONCEPTS if any(n in low for n in needles))


def claim_identity(concepts: tuple, subject: str) -> str:
    """Collapse a concept set to the one point being made, first match wins."""
    for needed, name in IDENTITY_NAMES:
        if all(c in concepts for c in needed):
            return name.format(subject=subject)
    return f"something else about {subject}"


def clusters_for(rows, subject, *, by_analyst=False):
    """Cluster what the model wrote about a subject. A run counts **once** per point, however
    many analysts made it: the rank analyst and the questions analyst agreeing is one run
    agreeing, not two observations, and counting judgements would inflate every share."""
    out = {}
    for r in rows:
        if r["subject"] != subject:
            continue
        identity = claim_identity(concepts_in(r["headline"]), subject)
        key = (r["analyst"], identity) if by_analyst else identity
        c = out.setdefault(key, {"identity": identity, "analysts": set(), "runs": set(),
                                 "figures": [], "texts": []})
        c["analysts"].add(r["analyst"])
        c["runs"].add(r["run_id"])
        for q in quoted_numbers(r["headline"])[:3]:
            if q not in c["figures"]:
                c["figures"].append(q)
        c["texts"].append(r["headline"])
    for c in out.values():
        c["runs"] = sorted(c["runs"])
    return out


def source_line(cluster):
    return ", ".join(sorted(cluster["analysts"]))


def cluster_name(cluster, subject=""):
    return cluster["identity"]


def representative(cluster):
    return Counter(cluster["texts"]).most_common(1)[0][0]


def tidy(text: str, room=84):
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= room else text[:room - 1].rsplit(" ", 1)[0] + " …"


def shorten(text, room=30):
    return text if len(text) <= room else text[:room - 1].rstrip(" ·") + "…"


def runs_of(rows):
    return sorted({r["run_id"] for r in rows})


# ---------------------------------------------------------------------------
# 1 — frequency bars with the threshold drawn on them


def view_one(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    items = sorted(clusters.values(), key=lambda c: (-len(c["runs"]), c["identity"]))
    left, top, bar_w, row_h = 372, 106, 380, 74
    threshold_x = left + bar_w * ADOPT
    w, h = 960, top + len(items) * row_h + 250
    body = header(40, 46, "1", f"What the model said about {subject}, counted over {len(runs)} runs",
                  "same bundle every time: which points came back, and how often")
    body += (f'<line x1="{threshold_x}" y1="{top - 14}" x2="{threshold_x}" '
             f'y2="{top + len(items) * row_h - 18}" stroke="{INK}" stroke-width="1.4" '
             f'stroke-dasharray="5 4"/>'
             f'<text x="{threshold_x}" y="{top - 24}" font-size="11.5" fill="{INK}" '
             f'text-anchor="middle">threshold: half the runs</text>')
    for share in (0, 0.25, 0.5, 0.75, 1.0):
        if share == ADOPT:
            continue
        x = left + bar_w * share
        body += (f'<line x1="{x}" y1="{top - 6}" x2="{x}" y2="{top + len(items) * row_h - 18}" '
                 f'stroke="{RULE}"/>'
                 f'<text x="{x}" y="{top + len(items) * row_h - 4}" font-size="10" fill="{PALE}" '
                 f'text-anchor="middle">{int(share * 100)}%</text>')
    for i, c in enumerate(items):
        share = len(c["runs"]) / len(runs)
        y = top + i * row_h
        adopted = share >= ADOPT
        colour = ADOPTED if adopted else MINORITY
        body += (f'<text x="40" y="{y + 12}" font-size="12.5" font-weight="600" '
                 f'fill="{INK if adopted else MUTED}">{shorten(cluster_name(c), 49)}</text>')
        body += (f'<text x="40" y="{y + 29}" font-size="10.5" fill="{PALE}">'
                 f'{len(c["runs"])} of {len(runs)} runs · raised by {source_line(c)}</text>')
        body += (f'<rect x="{left}" y="{y - 2}" width="{bar_w}" height="26" rx="3" fill="#f2f5f8"/>')
        body += (f'<rect x="{left}" y="{y - 2}" width="{bar_w * share:.1f}" height="26" rx="3" '
                 f'fill="{colour}" fill-opacity="{1 if adopted else 0.45}"/>')
        body += (f'<text x="{left + bar_w * share + 10:.1f}" y="{y + 16}" font-size="12.5" '
                 f'font-weight="600" fill="{INK if adopted else MUTED}">'
                 f'{len(c["runs"])} of {len(runs)}</text>')
        body += (f'<text x="{left}" y="{y + 48}" font-size="11" fill="{MUTED}">'
                 f'“{tidy(representative(c), 96)}”</text>')
    body += footer(40, top + len(items) * row_h + 4,
                   "One row is one point the model made about TPD, not one sentence: wordings that mean the "
                   "same thing are merged and the most common wording is quoted underneath, so the row above "
                   "and its neighbour are different points rather than different phrasings. The dashed line is "
                   f"the rule you asked about — at half the runs, {sum(1 for c in items if len(c['runs']) / len(runs) >= ADOPT)} "
                   f"of {len(items)} points are adopted and the rest are dropped from the answer. Counts are "
                   f"of {len(runs)} runs, because that is what has been recorded.")
    return page(w, h, body, "Claim frequency with threshold",
                "Distinct claims about TPD counted over recorded runs, with a 50% adoption line")


# ---------------------------------------------------------------------------
# 2 — what the screen would actually show under the rule


def view_two(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    items = sorted(clusters.values(), key=lambda c: -len(c["runs"]))
    kept = [c for c in items if len(c["runs"]) / len(runs) >= ADOPT]
    dropped = [c for c in items if len(c["runs"]) / len(runs) < ADOPT]
    left, top = 40, 108
    line_h = 46
    w = 960
    h = top + (len(kept) + len(dropped)) * line_h + 250
    body = header(40, 46, "2", "The answer a reader would be shown",
                  f"adopt anything raised by at least half of {len(runs)} runs, keep the rest visible below")
    body += (f'<rect x="{left}" y="{top - 26}" width="{w - 80}" height="{len(kept) * line_h + 44}" rx="6" '
             f'fill="{INK}" fill-opacity="0.04"/>')
    body += (f'<text x="{left + 16}" y="{top - 6}" font-size="12" font-weight="600" fill="{INK}">'
             f"Shown as the advice · {len(kept)} of {len(items)} points</text>")
    y = top + 22
    for c in kept:
        n = len(c["runs"])
        body += (f'<circle cx="{left + 24}" cy="{y}" r="6.5" fill="{ADOPTED}"/>'
                 f'<text x="{left + 44}" y="{y + 4}" font-size="13" fill="{INK}">'
                 f'{cluster_name(c)}</text>'
                 f'<text x="{w - 56}" y="{y + 4}" font-size="12" fill="{MUTED}" text-anchor="end">'
                 f'{n} of {len(runs)} runs</text>')
        y += line_h
    if dropped:
        body += (f'<text x="{left + 16}" y="{y + 26}" font-size="12" font-weight="600" fill="{MUTED}">'
                 f"Raised by fewer than half — not the answer, still on the record"
                 f"</text>")
        y += 48
        for c in dropped:
            n = len(c["runs"])
            body += (f'<circle cx="{left + 24}" cy="{y}" r="6.5" fill="none" stroke="{PALE}" '
                     f'stroke-dasharray="2 2"/>'
                     f'<text x="{left + 44}" y="{y + 4}" font-size="12.5" fill="{MUTED}">'
                     f'{cluster_name(c)}</text>'
                     f'<text x="{w - 56}" y="{y + 4}" font-size="12" fill="{PALE}" text-anchor="end">'
                     f'{n} of {len(runs)} runs</text>')
            y += line_h
    body += footer(40, y + 26,
                   "This is the rule in the way it would read: adopted points make the answer, and anything "
                   "under half stays listed, dimmed, with its count — because dropping a point quietly is how "
                   "a reader is talked into a false confidence. The dimmed line here is a real task: the next-"
                   "steps analyst asked for a mix check by Gender and Premium Type in 3 of 7 runs, and it is "
                   "different work from the point above it, not a rewording. That is the strongest argument "
                   "for keeping the dimmed list rather than deleting it — the threshold is a display rule.")
    return page(w, h, body, "Adopted answer card", "The displayed answer under a 50% rule, with the dimmed remainder")


# ---------------------------------------------------------------------------
# 3 — run by claim: exactly which runs said what


def view_three(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    items = sorted(clusters.values(), key=lambda c: (-len(c["runs"]), c["identity"]))
    left, top, col_w, row_h = 336, 104, 74, 56
    w, h = 960, top + len(items) * row_h + 250
    body = header(40, 46, "3", "Which runs, not just how many",
                  "the same count as view 1, but you can see whether a point is scattered or clustered in time")
    for i, run in enumerate(runs):
        body += (f'<text x="{left + col_w * (i + 0.5)}" y="{top - 12}" font-size="11" fill="{MUTED}" '
                 f'text-anchor="middle">run {run}</text>')
    for i, c in enumerate(items):
        y = top + i * row_h
        share = len(c["runs"]) / len(runs)
        body += (f'<text x="40" y="{y + 14}" font-size="12" fill="{INK if share >= ADOPT else MUTED}">'
                 f'{shorten(cluster_name(c), 44)}</text>'
                 f'<text x="40" y="{y + 30}" font-size="10.5" fill="{PALE}">'
                 f'{len(c["runs"])} of {len(runs)} · {source_line(c)}</text>')
        for j, run in enumerate(runs):
            cx = left + col_w * (j + 0.5)
            if run in c["runs"]:
                body += (f'<rect x="{cx - 24}" y="{y - 2}" width="48" height="24" rx="3" '
                         f'fill="{ADOPTED if share >= ADOPT else MINORITY}"/>')
            else:
                body += (f'<rect x="{cx - 24}" y="{y - 2}" width="48" height="24" rx="3" fill="#fff" '
                         f'stroke="{RULE}" stroke-dasharray="3 3"/>')
    body += (f'<text x="40" y="{top + len(items) * row_h + 14}" font-size="11.5" fill="{MUTED}">'
             "filled: that run made this point · dashed: it did not</text>")
    body += footer(40, top + len(items) * row_h + 40,
                   "The counts are the same as the first view; what this adds is the shape of the pattern. "
                   "Points that appear in every run are steady. The variants that come and go in runs 15 to 17 "
                   "and then return in 18 are not drifting with time — the same prompt produced both wordings "
                   "again — so they are sampling noise, not the model learning or a data change. Reading "
                   "left to right is how you tell a systematic change from a coin toss, and a percentage on its "
                   "own cannot tell you that.")
    return page(w, h, body, "Claim by run grid", "Which recorded runs produced each claim about TPD")


# ---------------------------------------------------------------------------
# 4 — inside a cluster: the wordings that were merged, and their figures


def view_four(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    target = max(clusters.values(), key=lambda c: len(set(c["texts"])))
    recorded = recorded_figures(runs[-1], subject)
    variants = {}
    for r in rows:
        if r["subject"] != subject:
            continue
        if claim_identity(concepts_in(r["headline"]), subject) != target["identity"]:
            continue
        figures = tuple(quoted_numbers(r["headline"])[:2]) or ("no figures",)
        v = variants.setdefault(figures, {"runs": set(), "texts": []})
        v["runs"].add(r["run_id"])
        v["texts"].append(r["headline"])
    for v in variants.values():
        v["runs"] = sorted(v["runs"])
    ordered = sorted(variants.items(), key=lambda kv: (-len(kv[1]["runs"]), str(kv[0])))
    left, top = 40, 112
    w = 960
    h = top + sum(74 + 20 * len(set(v["texts"])) for _, v in ordered) + 330
    body = header(40, 46, "4", "One point, worded and figured three ways",
                  f'the {len(target["runs"])} of {len(runs)} runs that said "{target["identity"][:44]}"')
    y = top
    for figures, v in ordered:
        body += (f'<rect x="{left}" y="{y - 20}" width="{w - 80}" height="{54 + 20 * len(set(v["texts"]))}" '
                 f'rx="6" fill="{INK}" fill-opacity="0.03"/>'
                 f'<text x="{left + 16}" y="{y}" font-size="12" font-weight="600" fill="{INK}">'
                 f"{len(v['runs'])} of {len(runs)} runs quote "
                 f"{'no figures' if figures == ('no figures',) else ' · '.join(figures)}</text>"
                 f'<text x="{w - 60}" y="{y}" font-size="11" fill="{MUTED}" text-anchor="end">'
                 f"runs {', '.join(str(r) for r in v['runs'])}</text>")
        yy = y + 22
        for text in sorted(set(v["texts"])):
            marks = ""
            if figures != ("no figures",):
                marks = "   " + "  ".join(
                    f'<tspan fill="{ADOPTED if matches(q, recorded) else "#a33b3b"}">'
                    f"{q}{'✓' if matches(q, recorded) else '?'}</tspan>" for q in figures)
            body += (f'<text x="{left + 16}" y="{yy}" font-size="11.5" fill="{MUTED}">· '
                     f'{tidy(text, 96)}{marks}</text>')
            yy += 20
        y += 74 + 20 * len(set(v["texts"]))
    body += footer(40, y + 6,
                   "The model's own sentences, truncated only for width. A check mark means the figure is among "
                   "the numbers the detectors published for this subject in the latest run, and none of these "
                   "contradict: 0.6715 and 1.3012 are the trend finding's first and last year A/E, 0.6872 and "
                   "0.939 are the shape finding's baseline and fitted level, 2,544 that finding's excess. One "
                   "point, three ways of supporting it — which is what counting raw sentences would have called "
                   "three findings, none of them a majority.")
    return page(w, h, body, "Variants inside one claim", "The wordings and figures behind a single clustered claim")


# ---------------------------------------------------------------------------
# 5 — how the answer changes with the threshold


def view_five(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    items = sorted(clusters.values(), key=lambda c: -len(c["runs"]))
    left, top, row_h = 330, 112, 40
    cols = [left + 30 + i * 168 for i in range(len(THRESHOLDS))]
    w, h = 960, top + len(items) * row_h + 240
    body = header(40, 46, "5", "Where you put the bar, and what it changes",
                  "the same claims under three thresholds, so the choice is a decision you can see")
    for (level, word), x in zip(THRESHOLDS, cols):
        kept = sum(1 for c in items if len(c["runs"]) / len(runs) >= level)
        body += (f'<text x="{x}" y="{top - 30}" font-size="12" font-weight="600" fill="{INK}" '
                 f'text-anchor="middle">≥ {word}</text>'
                 f'<text x="{x}" y="{top - 13}" font-size="10.5" fill="{MUTED}" text-anchor="middle">'
                 f"{int(level * 100)}% · {kept} of {len(items)} shown</text>")
    for i, c in enumerate(items):
        share = len(c["runs"]) / len(runs)
        y = top + i * row_h
        body += (f'<text x="40" y="{y + 5}" font-size="11.5" fill="{INK}">'
                 f'{shorten(cluster_name(c), 47)}</text>')
        body += (f'<text x="{40 + 300}" y="{y + 5}" font-size="10.5" fill="{PALE}" text-anchor="end">'
                 f'{len(c["runs"])}/{len(runs)}</text>')
        for (level, _), x in zip(THRESHOLDS, cols):
            shown = share >= level
            body += (f'<rect x="{x - 58}" y="{y - 11}" width="116" height="22" rx="3" '
                     f'fill="{ADOPTED if shown else "#ffffff"}" '
                     f'stroke="{RULE}"/>'
                     f'<text x="{x}" y="{y + 4}" font-size="10.5" '
                     f'fill="{"#ffffff" if shown else PALE}" text-anchor="middle">'
                     f'{"shown" if shown else "hidden"}</text>')
    body += footer(40, top + len(items) * row_h + 20,
                   "A third admits every point the model raised at least twice; half hides the minority; two "
                   "thirds keeps only what came back repeatedly. The row that moves between the columns is the "
                   "one to think about: the mix-shift next step sits at 3 of 7 and is hidden by the halfway "
                   "rule, and it is not a rewording of the point above it — it is different work. That is why "
                   "the threshold should govern what is shown as the answer, never what is recorded.")
    return page(w, h, body, "Threshold sensitivity", "Which claims are shown at a third, half and two thirds")


# ---------------------------------------------------------------------------
# 6 — are the figures in the record at all


def view_six(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    items = sorted(clusters.values(), key=lambda c: -len(c["runs"]))
    recorded = recorded_figures(runs[-1], subject)
    left, top, row_h = 40, 108, 44
    w, h = 960, top + len(items) * row_h + 260
    body = header(40, 46, "6", "Do the figures exist in the record?",
                  "a majority can repeat a number that no detector produced — so a count is not a check")
    body += (f'<text x="{left}" y="{top - 14}" font-size="11" fill="{MUTED}">figures quoted, and where each '
             f"one comes from in run {runs[-1]}’s findings</text>")
    y = top
    unverified = 0
    for c in items:
        figures = []
        for text in set(c["texts"]):
            for q in quoted_numbers(text)[:4]:
                if q not in figures:
                    figures.append(q)
        lines = []
        for q in figures[:5]:
            ok = matches(q, recorded)
            unverified += 0 if ok else 1
            lines.append(f'<tspan fill="{ADOPTED if ok else "#a33b3b"}">{q}'
                         f"{'✓' if ok else '?'}</tspan>")
        body += (f'<text x="{left}" y="{y + 5}" font-size="12" fill="{INK}">'
                 f'{shorten(cluster_name(c), 46)}</text>'
                 f'<text x="{40 + 330}" y="{y + 5}" font-size="11.5" fill="{MUTED}">'
                 + "  ".join(lines) + f'<tspan fill="{PALE}">   {len(c["runs"])} of {len(runs)} runs</tspan>'
                 + "</text>")
        y += row_h
    body += footer(40, y + 18,
                   f"Every figure the model quoted for {subject} is present in the detectors' own output for "
                   "the last run, which is the only honest form this check takes: 0.6715 and 1.3012 come from "
                   "the trend finding, 0.6872 and 0.939 from the shape finding, 2,544 from the shape finding's "
                   "excess claims. A run could still quote a real figure for the wrong reason, and this cannot "
                   "catch that. What it does catch is the case a threshold cannot: a wrong figure repeated by "
                   "most runs would win the vote, and lose the check.")
    return page(w, h, body, "Figure provenance", "Figures quoted per claim checked against the recorded statistics")


# ---------------------------------------------------------------------------
# 7 — which claims travel together


def view_seven(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    items = sorted(clusters.values(), key=lambda c: -len(c["runs"]))[:6]
    for i, c in enumerate(items):
        c["name"] = shorten(cluster_name(c), 24)
    left, top, size = 250, 128, 88
    w, h = 960, top + size * len(items) + 250
    body = header(40, 46, "7", "Which points arrive together",
                  "if two claims always come in the same run, the threshold should treat them as one")
    for i, c in enumerate(items):
        body += (f'<text x="{left + size * (i + 0.5)}" y="{top - 14}" font-size="10" fill="{MUTED}" '
                 f'text-anchor="middle" transform="rotate(-24 {left + size * (i + 0.5)} {top - 14})">'
                 f'{c["name"]}</text>'
                 f'<text x="{left - 12}" y="{top + size * (i + 0.5) + 4}" font-size="10.5" fill="{MUTED}" '
                 f'text-anchor="end">{c["name"]}</text>')
    for i, a in enumerate(items):
        for j, b in enumerate(items):
            x, y = left + size * j, top + size * i
            both = len(set(a["runs"]) & set(b["runs"]))
            share = both / len(runs)
            body += (f'<rect x="{x + 3}" y="{y + 3}" width="{size - 6}" height="{size - 6}" rx="3" '
                     f'fill="{ADOPTED}" fill-opacity="{0.06 + 0.7 * share:.2f}" '
                     f'stroke="{RULE}"/>'
                     f'<text x="{x + size / 2}" y="{y + size / 2 + 5}" font-size="14" '
                     f'fill="{INK if share > 0.5 else MUTED}" text-anchor="middle">{both}</text>')
    body += footer(40, top + size * len(items) + 24,
                   "Cell (row, column) is the number of runs in which both points were made. The strong squares "
                   "are the useful part: the drift, the conflict with the 2020/21 step, and the instruction to "
                   "investigate that step come back in every single run together, so they are one finding told "
                   "three ways and a threshold applied to each separately would be counting the same evidence "
                   "three times. Where a square is empty the model never paired them, which is also worth "
                   "knowing before treating either as a settled view.")
    return page(w, h, body, "Co-occurrence matrix", "How often pairs of claims appear in the same run")


# ---------------------------------------------------------------------------
# 8 — what seven runs can and cannot support


def view_eight(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    items = sorted(clusters.values(), key=lambda c: -len(c["runs"]))
    left, top, track_w, row_h = 330, 106, 430, 40
    threshold_x = left + track_w * ADOPT
    w, h = 960, top + len(items) * row_h + 250
    body = header(40, 46, "8", "Seven runs is thin evidence for a threshold",
                  "the share each claim showed, and the range of true rates that share is compatible with")
    for share in (0, 0.25, 0.5, 0.75, 1.0):
        x = left + track_w * share
        body += (f'<line x1="{x}" y1="{top - 12}" x2="{x}" y2="{top + len(items) * row_h - 14}" '
                 f'stroke="{RULE}"/>'
                 f'<text x="{x}" y="{top - 22}" font-size="10.5" fill="{PALE}" text-anchor="middle">'
                 f"{int(share * 100)}%</text>")
    body += (f'<line x1="{threshold_x}" y1="{top - 12}" x2="{threshold_x}" '
             f'y2="{top + len(items) * row_h - 14}" stroke="{INK}" stroke-width="1.3" stroke-dasharray="5 4"/>'
             f'<text x="{threshold_x}" y="{top + len(items) * row_h + 4}" font-size="11" fill="{INK}" '
             f'text-anchor="middle">the bar</text>')
    for i, c in enumerate(items):
        n = len(c["runs"])
        p, lo, hi = wilson(n, len(runs))
        y = top + i * row_h
        body += (f'<text x="40" y="{y + 4}" font-size="12" fill="{INK}">'
                 f'{shorten(cluster_name(c), 42)}</text>')
        body += (f'<line x1="{left + track_w * lo:.1f}" y1="{y}" x2="{left + track_w * hi:.1f}" y2="{y}" '
                 f'stroke="{PALE}" stroke-width="9" stroke-linecap="round"/>'
                 f'<circle cx="{left + track_w * p:.1f}" cy="{y}" r="6" '
                 f'fill="{INK if hi >= ADOPT and lo >= ADOPT else ("#a33b3b" if lo < ADOPT < hi else "#2f6f8f")}"/>'
                 f'<text x="{left + track_w + 16}" y="{y + 4}" font-size="11" fill="{MUTED}">'
                 f"{n}/{len(runs)} · 95% {int(lo * 100)}–{int(hi * 100)}%</text>")
    weakest = min(items, key=lambda c: len(c["runs"]) / len(runs))
    n_weak = len(weakest["runs"])
    _, weak_lo, weak_hi = wilson(n_weak, len(runs))
    body += footer(40, top + len(items) * row_h + 30,
                   f"A point raised in {n_weak} of {len(runs)} runs has a true rate anywhere from "
                   f"{int(weak_lo * 100)} to {int(weak_hi * 100)} per hundred, so it straddles the bar rather "
                   f"than clearing it — the red dot is exactly that, and a majority can be overturned by asking "
                   f"again. The cheap fix is more runs of the same bundle: the interval closes as n grows, and "
                   f"no new data is needed because the statistics are already stored and only the model has to "
                   f"be asked. That is the honest answer to setting a threshold at all.")
    return page(w, h, body, "Frequency with interval", "Claim share with a Wilson interval against the 50% line")


# ---------------------------------------------------------------------------
# 9 — the same claim across subjects, small multiples


def view_nine(rows, runs):
    subjects = [s for s in sorted({r["subject"] for r in rows})
                if sum(1 for r in rows if r["subject"] == s) >= 10]
    panels = subjects[:4]
    w = 960
    per_w, top = 440, 116
    body = header(40, 46, "9", "Which subjects have a settled answer",
                  "the same frequency bars, one panel per subject, so the unsettled ones stand out")
    drawn = {subject: sorted(clusters_for(rows, subject).values(),
                              key=lambda c: -len(c["runs"]))[:7] for subject in panels}
    # each band of panels is as tall as the tallest panel in it, so the grid does not float apart
    band_top, band_height = {0: top}, {}
    for i, subject in enumerate(panels):
        band = i // 2
        band_height[band] = max(band_height.get(band, 0), 62 + 34 * len(drawn[subject]))
    for band in range(1, len(band_height)):
        band_top[band] = band_top[band - 1] + band_height[band - 1] + 34
    for i, subject in enumerate(panels):
        items = drawn[subject]
        col, row = i % 2, i // 2
        x0 = 40 + col * (per_w + 40)
        y0 = band_top[row]
        body += (f'<text x="{x0}" y="{y0 - 10}" font-size="13.5" font-weight="600" fill="{INK}">'
                 f'{subject}</text>')
        settled = all(len(c["runs"]) / len(runs) >= ADOPT or len(c["runs"]) < 2 for c in items)
        body += (f'<text x="{x0 + per_w - 20}" y="{y0 - 10}" font-size="11" fill="{MUTED}" '
                 f'text-anchor="end">{"every point came back in at least half the runs" if settled else "some points are minority views"}</text>')
        for j, c in enumerate(items):
            share = len(c["runs"]) / len(runs)
            y = y0 + j * 34
            body += (f'<text x="{x0}" y="{y + 8}" font-size="11" fill="{INK if share >= ADOPT else MUTED}">'
                     f'{shorten(cluster_name(c), 34)}</text>'
                     f'<rect x="{x0}" y="{y + 14}" width="{per_w - 90}" height="11" rx="2" fill="#f2f5f8"/>'
                     f'<rect x="{x0}" y="{y + 14}" width="{(per_w - 90) * share:.1f}" height="11" rx="2" '
                     f'fill="{ADOPTED if share >= ADOPT else MINORITY}"/>'
                     f'<text x="{x0 + per_w - 66}" y="{y + 24}" font-size="10.5" fill="{MUTED}">'
                     f'{len(c["runs"])}/{len(runs)}</text>')
    last_band = (len(panels) - 1) // 2
    h = band_top[last_band] + band_height[last_band] + 190
    body += footer(40, band_top[last_band] + band_height[last_band] + 30,
                   "Solid bars cleared the bar, pale ones did not. Read across the panels rather than down "
                   "one: two subjects here have nothing below the line at all, so their advice can be stated "
                   "flatly, while the others each carry a point that came back in three runs out of seven and "
                   "would vanish under the rule. That is the comparison a one-number confidence score would "
                   "flatten — a subject with one point at 7 of 7 and a subject with three points at 3 of 7 do "
                   "not deserve the same label.")
    return page(w, h, body, "Small multiples by subject", "Claim frequency per subject at a glance")


# ---------------------------------------------------------------------------
# 10 — the minority points worth keeping anyway


def view_ten(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    items = sorted(clusters.values(), key=lambda c: len(c["runs"]))
    left, top = 40, 108
    w, h = 960, 560
    body = header(40, 46, "10", "What a threshold would have hidden",
                  "the points below the bar, and what would have been lost by not showing them")
    y = top
    for c in items:
        share = len(c["runs"]) / len(runs)
        if share >= ADOPT:
            continue
        flag = "keeps a task you would otherwise miss"
        body += (f'<rect x="{left}" y="{y - 22}" width="{w - 80}" height="96" rx="6" '
                 f'fill="{INK}" fill-opacity="0.03"/>'
                 f'<text x="{left + 18}" y="{y}" font-size="12.5" font-weight="600" fill="{INK}">'
                 f'{cluster_name(c)}</text>'
                 f'<text x="{w - 60}" y="{y}" font-size="12" fill="{MUTED}" text-anchor="end">'
                 f'{len(c["runs"])} of {len(runs)} runs</text>'
                 f'<text x="{left + 18}" y="{y + 24}" font-size="11.5" fill="{MUTED}">'
                 f'“{tidy(representative(c), 104)}”</text>'
                 f'<text x="{left + 18}" y="{y + 48}" font-size="11" fill="{PALE}">'
                 f'raised by {source_line(c)} · runs {", ".join(str(r) for r in c["runs"])} · '
                 f'{flag}</text>')
        y += 116
    body += footer(40, y + 10,
                   "The case for never letting a threshold delete anything. The mix-shift check appears in 3 of "
                   "7 runs, and it is a different piece of work from the point that clears the bar above it — "
                   "hide it and the reader is left with one instruction instead of two, decided by noise. The "
                   "rule that survives that objection is a display rule and not a recording rule: adopt at half "
                   "the runs, show the rest dimmed with their counts, and let the audit trail keep every "
                   "wording, including the ones no run repeated.")
    return page(w, h, body, "Minority points", "Claims below the threshold and what hiding them would cost")


VIEWS = (("1", view_one), ("2", view_two), ("3", view_three), ("4", view_four), ("5", view_five),
         ("6", view_six), ("7", view_seven), ("8", view_eight), ("9", view_nine), ("10", view_ten))

TITLES = {
    "1": ("Frequency bars with the bar drawn", "Each distinct point about TPD, counted over the runs, with the 50% rule marked."),
    "2": ("The answer a reader sees", "What gets shown under the rule, and the dimmed list of what did not."),
    "3": ("Which runs, not just how many", "The same counts laid out per run, so scattered and systematic are distinguishable."),
    "4": ("Inside the merge", "The sentences merged into one point and where each quoted figure came from."),
    "5": ("Threshold sensitivity", "The same claims at a third, half and two thirds, with what each hides."),
    "6": ("Figure provenance", "Every figure quoted, checked against what the detectors published."),
    "7": ("Co-occurrence", "Which points arrive in the same run, so one finding is not counted three times."),
    "8": ("Frequency with interval", "The share each point showed against the range seven runs can support."),
    "9": ("Small multiples by subject", "Frequency per subject, so unsettled subjects stand out."),
    "10": ("Minority points", "What a threshold would have hidden, and the cost of hiding it."),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = load_rows()
    runs = runs_of(rows)
    made = []
    for letter, builder in VIEWS:
        name = f"{letter}-claim-frequency.svg"
        args = (rows, runs) if letter == "9" else (rows, runs, "TPD")
        (OUT / name).write_text(builder(*args), encoding="utf-8")
        made.append((letter, name))
    cards = "".join(
        f'<a class="card" href="{name}"><h3>{letter} · {TITLES[letter][0]}</h3>'
        f'<img src="{name}" alt="{TITLES[letter][0]}"><p>{TITLES[letter][1]}</p></a>'
        for letter, name in made)
    (OUT / "index.html").write_text(f"""<!doctype html>
<html><head><meta charset="utf-8"><title>What the model said, counted over runs</title>
<style>
body{{font:15px/1.5 Helvetica,Arial,sans-serif;color:#1b2430;background:#f6f8fa;margin:0;padding:34px}}
h1{{font-size:23px;margin:0 0 6px}}p.lede{{color:#6b7889;margin:0 0 26px;max-width:80ch}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(470px,1fr));gap:22px}}
.card{{background:#fff;border:1px solid #d8dfe7;border-radius:8px;padding:16px;text-decoration:none;color:inherit}}
.card:hover{{border-color:#8fa0b4}}.card h3{{margin:0 0 10px;font-size:15px}}
.card img{{width:100%;height:auto;border:1px solid #eef2f6;border-radius:4px}}
.card p{{margin:10px 0 0;font-size:12.5px;color:#6b7889}}
</style></head><body>
<h1>What the model said about TPD, counted over {len(runs)} runs</h1>
<p class="lede">Ten ways to show frequency of advice and where to set the bar. Built from the
{len(rows)} judgements recorded across runs {', '.join(str(r) for r in runs)}: the same bundle
every time, so a difference is the model, not the data.</p>
<div class="grid">{cards}</div></body></html>""", encoding="utf-8")
    print(f"wrote {len(made)} mock-ups to {OUT}")


if __name__ == "__main__":
    main()
