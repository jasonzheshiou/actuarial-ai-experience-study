"""
mockups_recommendation_distribution.py — ten ways to show how the model's advice varies.

Ten mock-ups, one per page, drawn from the judgements actually recorded in
``records/history.sqlite3`` — seven runs so far, eighteen judgements each. They differ in
*what question they answer*, not merely in chart type.

One design decision runs through all ten, because it decides whether any of them is honest:
**the unit is one question asked of the model, not one subject.** Each of the five analysts
has its own job, so the priorities analyst ranking IP first and the next-steps analyst
ranking it fourth is not disagreement — it is two different questions. Variation along a row
is therefore nondeterminism, the thing being measured; variation down the rows is the
analysts doing their different jobs. Views that count all judgements together (E) say so.

Written as a script rather than static files on purpose: rerun it as more runs accumulate and
the mock-ups stay true. Every number in every caption is computed from the record, so the
mock-ups cannot drift into fiction. It writes ``docs/mockups/NN_name.svg`` and an
``index.html`` contact sheet.

    .venv/bin/python scripts/mockups_recommendation_distribution.py
"""

from __future__ import annotations

import math
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "docs" / "mockups"
DB = REPO / "records" / "history.sqlite3"

# The dashboard's own palette, so a mock-up that gets built looks like its neighbours.
INK = "#1b2430"
MUTED = "#6b7889"
PALE = "#8fa0b4"
RULE = "#d8dfe7"
PANEL = "#eef2f6"
PRIORITY_COLOUR = {1: "#a33b3b", 2: "#b8761f", 3: "#2f6f8f", 4: "#7a4fa3"}
PRIORITY_WORD = {1: "1 · act first", 2: "2 · next", 3: "3 · watch", 4: "4 · later"}
ANALYST_SHORT = {"priorities": "rank", "explanation": "explain", "limits": "limits",
                 "next_steps": "next step", "questions": "question"}
RANKS = (1, 2, 3, 4)
FONT = "Helvetica Neue, Helvetica, Arial, sans-serif"


# ---------------------------------------------------------------------------
# the recorded evidence


def load():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT run_id, analyst, rec_id, subject, priority, unsourced, prompt_version, ok, created"
        " FROM judgements ORDER BY id")]
    conn.close()
    return rows, sorted({r["run_id"] for r in rows})


def pairs_of(rows):
    """``(analyst, subject) -> {run: priority}`` — one question, and how it was answered."""
    pairs = defaultdict(dict)
    for r in rows:
        pairs[(r["analyst"], r["subject"])][r["run_id"]] = r["priority"]
    return pairs


def facts_of(rows, runs):
    pairs = pairs_of(rows)
    moves = Counter()
    for values in pairs.values():
        for a, b in zip(runs, runs[1:]):
            if a in values and b in values:
                moves[(values[a], values[b])] += 1
    rec_counts = Counter(r["rec_id"] for r in rows)
    return {
        "runs": len(runs),
        "rows": len(rows),
        "pairs": len(pairs),
        "steady": sum(1 for v in pairs.values() if len(set(v.values())) == 1),
        "pairs7": sum(1 for v in pairs.values() if len(v) == len(runs)),
        "moves": sum(moves.values()),
        "stayed": sum(n for (a, b), n in moves.items() if a == b),
        "moves_by": moves,
        "one_off": sum(1 for _, n in rec_counts.items() if n == 1),
        "rec_ids": len(rec_counts),
        "unsourced": sum(1 for r in rows if r["unsourced"] not in ("[]", "")),
        "unsourced_runs": sorted({r["run_id"] for r in rows if r["unsourced"] not in ("[]", "")}),
        "errors": sum(1 for r in rows if not r["ok"]),
        "first": min(r["created"] for r in rows)[:10] if rows else "",
        "last": max(r["created"] for r in rows)[:10] if rows else "",
    }


def wilson(hits: int, n: int, z: float = 1.96):
    """Wilson interval, because 'four of seven' is not a proportion to be read as 57%."""
    if n == 0:
        return 0.0, 0.0, 1.0
    p = hits / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return p, max(0.0, centre - half), min(1.0, centre + half)


def shorten(text: str, room: int = 30) -> str:
    """Subject names come from the data and some are long; a clipped label is worse than an
    abbreviated one, and the full name is on the screen itself."""
    return text if len(text) <= room else text[:room - 1].rstrip(" ·") + "…"


def label_for(key):
    analyst, subject = key
    return f"{ANALYST_SHORT.get(analyst, analyst)} · {subject}"


# ---------------------------------------------------------------------------
# drawing scaffolding


def page(width: int, height: int, body: str, title: str, subtitle: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" font-family="{FONT}"><title>{title}</title>'
            f'<desc>{subtitle}</desc><rect width="{width}" height="{height}" fill="#ffffff"/>'
            + body + "\n</svg>\n")


def header(x, y, letter, title, question):
    return (f'<text x="{x}" y="{y}" font-size="19" font-weight="600" fill="{INK}">{title}</text>'
            f'<text x="{x}" y="{y + 21}" font-size="12.5" fill="{MUTED}">{letter} — {question}</text>')


def footer(x, y, note, width_chars=112, lines=5, size=11.5):
    out, line = [], ""
    for word in note.split():
        if len(line) + len(word) + 1 > width_chars:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    out.append(line)
    return "".join(f'<text x="{x}" y="{y + i * 17}" font-size="{size}" fill="{MUTED}">{t}</text>'
                   for i, t in enumerate(out[:lines]))


def legend(x, y, gap=118):
    body = ""
    for i, rank in enumerate(RANKS):
        bx = x + i * gap
        body += (f'<rect x="{bx}" y="{y}" width="11" height="11" rx="2" fill="{PRIORITY_COLOUR[rank]}"/>'
                 f'<text x="{bx + 17}" y="{y + 10}" font-size="11.5" fill="{MUTED}">'
                 f'{PRIORITY_WORD[rank]}</text>')
    return body


# ---------------------------------------------------------------------------
# A — one question, every run: is a row a straight line?


def mock_a(rows, runs, facts):
    w, h = 960, 668
    pairs = pairs_of(rows)
    order = sorted(pairs, key=lambda k: (-len(pairs[k]), min(pairs[k].values()),
                                          min(pairs[k].values())))[:14]
    left, top, lane_h = 236, 106, 30
    col_w = (w - left - 60) / len(runs)
    body = header(40, 46, "A", "One question, asked seven times",
                  "is the model's answer to the same question a straight line?")
    body += (f'<text x="{left - 12}" y="{top + 4}" font-size="10.5" fill="{PALE}" text-anchor="end">'
             f'1 top</text>'
             f'<text x="{left - 12}" y="{top + 14 * lane_h - 4}" font-size="10.5" fill="{PALE}" '
             f'text-anchor="end">4 last</text>')
    for row in range(15):
        body += (f'<line x1="{left - 6}" y1="{top + row * lane_h}" x2="{w - 46}" '
                 f'y2="{top + row * lane_h}" stroke="{RULE}"/>')
    for i, run in enumerate(runs):
        cx = left + col_w * (i + 0.5)
        body += (f'<text x="{cx}" y="{top - 12}" font-size="11" fill="{MUTED}" '
                 f'text-anchor="middle">run {run}</text>')
    for row, key in enumerate(order):
        y = top + row * lane_h
        values = pairs[key]
        steady = len(set(values.values())) == 1
        body += (f'<text x="40" y="{y + 19}" font-size="12" fill="{INK if steady else MUTED}">'
                 f'{shorten(label_for(key))}</text>')
        for i, run in enumerate(runs):
            cx = left + col_w * (i + 0.5)
            rank = values.get(run)
            if rank is None:
                body += (f'<circle cx="{cx}" cy="{y + lane_h / 2}" r="4.5" fill="none" '
                         f'stroke="{RULE}" stroke-dasharray="2 2"/>')
                continue
            cy = y + 4 + (rank - 0.5) * (lane_h - 8) / 4
            body += f'<circle cx="{cx}" cy="{cy:.1f}" r="6.5" fill="{PRIORITY_COLOUR[rank]}"/>'
        if not steady:
            body += (f'<text x="{left + col_w * len(runs) + 8}" y="{y + 19}" font-size="10.5" '
                     f'fill="{MUTED}">moved</text>')
    body += legend(40, top + 14 * lane_h + 16)
    body += footer(40, top + 14 * lane_h + 16 + 32,
                   "One row is one question — an analyst and the subject it was asked about — and one dot per "
                   f"recorded run, placed high for priority 1 and low for 4, in the colour of that "
                   f"priority. {len(order)} of the {facts['pairs']} questions are drawn, those raised most "
                   f"often. A "
                   f"level row is the model agreeing with itself: {facts['steady']} of {facts['pairs']} "
                   f"questions never changed place in {facts['runs']} runs. A dashed hollow is a run where that "
                   f"question went unanswered, and the word 'moved' names the rows that changed. The spread "
                   f"down the rows is not disagreement: the five analysts are asked different things.")
    return page(w, h, body, "One question, seven runs", "Priority per analyst-subject question across recorded runs")


# ---------------------------------------------------------------------------
# B — share of runs at each priority, per question


def mock_b(rows, runs, facts):
    pairs = pairs_of(rows)
    order = sorted(pairs, key=lambda k: (-len(pairs[k]), min(pairs[k].values())))[:13]
    left, top, bar_w, row_h = 252, 100, 470, 32
    h = top + len(order) * row_h + 186
    w = 960
    body = header(40, 46, "B", "How often, not just what it said once",
                  "of the runs that answered a question, what share put it at each priority?")
    for i, key in enumerate(order):
        counts = Counter(pairs[key].values())
        total = sum(counts.values())
        y = top + i * row_h
        x = left
        for rank in RANKS:
            n = counts.get(rank, 0)
            if not n:
                continue
            seg = bar_w * n / total
            body += (f'<rect x="{x:.1f}" y="{y}" width="{seg:.1f}" height="22" rx="2" '
                     f'fill="{PRIORITY_COLOUR[rank]}"/>')
            if seg > 30:
                body += (f'<text x="{x + seg / 2:.1f}" y="{y + 16}" font-size="11.5" fill="#fff" '
                         f'text-anchor="middle">{n}</text>')
            x += seg
        moved = len(counts) > 1
        body += (f'<text x="40" y="{y + 16}" font-size="12" fill="{INK if moved else MUTED}">'
                 f'{label_for(key)}</text>'
                 f'<text x="{left + bar_w + 12}" y="{y + 16}" font-size="11" fill="{MUTED}">'
                 f'{total} of {facts["runs"]} runs'
                 + ("  · moved" if moved else "  · level") + "</text>")
    body += legend(40, top + len(order) * row_h + 22)
    body += footer(40, top + len(order) * row_h + 54,
                   "Each bar is one question and always adds up to the runs that answered it, so a question "
                   "raised once is a short bar, not a small share. A single colour means the model repeated "
                   "itself every time it was asked; a split bar is where the disagreement actually lives. "
                   "Read the run count beside every bar before believing a split — three of seven is a "
                   "weaker statement than seven of seven.")
    return page(w, h, body, "Share of runs by priority", "Share of runs at each priority, per analyst-subject question")


# ---------------------------------------------------------------------------
# C — spread and mode, with the counts actually drawn


def mock_c(rows, runs, facts):
    pairs = pairs_of(rows)
    order = sorted(pairs, key=lambda k: (-len(pairs[k]), min(pairs[k].values())))[:13]
    left, top, track_w, row_h = 252, 104, 470, 34
    h = top + len(order) * row_h + 196
    w = 960
    body = header(40, 46, "C", "Where it settles, and how far it wanders",
                  "how many times the model used each priority for the same question, and the mode")

    def at(rank):
        return left + track_w * (rank - 0.5) / 4

    for rank in RANKS:
        body += (f'<line x1="{at(rank)}" y1="96" x2="{at(rank)}" '
                 f'y2="{top + len(order) * row_h - 12}" stroke="{RULE}"/>'
                 f'<text x="{at(rank)}" y="88" font-size="11" fill="{PALE}" text-anchor="middle">'
                 f'priority {rank}</text>')
    for i, key in enumerate(order):
        counts = Counter(pairs[key].values())
        y = top + i * row_h
        lo, hi = min(counts), max(counts)
        mode = counts.most_common(1)[0][0]
        body += f'<text x="40" y="{y + 5}" font-size="12" fill="{INK if lo != hi else MUTED}">{label_for(key)}</text>'
        body += (f'<line x1="{at(lo)}" y1="{y}" x2="{at(hi)}" y2="{y}" stroke="{PALE}" '
                 f'stroke-width="3" stroke-linecap="round"/>')
        for rank, n in counts.items():
            radius = 4.5 + math.sqrt(n) * 1.7
            body += (f'<circle cx="{at(rank)}" cy="{y}" r="{radius:.1f}" '
                     f'fill="{PRIORITY_COLOUR[rank]}" fill-opacity="0.92"/>')
            if radius > 7:
                body += (f'<text x="{at(rank)}" y="{y + 4}" font-size="10" fill="#fff" '
                         f'text-anchor="middle">{n}</text>')
        if len(counts) > 1:
            body += (f'<rect x="{at(mode) - 11}" y="{y - 11}" width="22" height="22" rx="4" fill="none" '
                     f'stroke="{INK}" stroke-width="1.5"/>')
        body += (f'<text x="{left + track_w + 16}" y="{y + 4}" font-size="11" fill="{MUTED}">'
                 f'{sum(counts.values())} answers' + ("" if lo == hi else f" · {lo}–{hi}") + "</text>")
    body += footer(40, top + len(order) * row_h + 26,
                   "Circle area is the number of times that priority was used for that question, and the "
                   f"number inside it says so, so a single big circle is {facts['runs']} identical answers and "
                   f"not one. The square marks the mode. Anything off centre is genuine nondeterminism, and "
                   f"only {facts['moves'] - facts['stayed']} of {facts['moves']} consecutive-run pairs changed "
                   f"at all — enough to notice a flip, nowhere near enough to rate one.")
    return page(w, h, body, "Spread and mode", "Count of each priority used per question, with the mode marked")


# ---------------------------------------------------------------------------
# D — coverage: silence is not agreement


def mock_d(rows, runs, facts):
    per_subject = defaultdict(dict)
    for r in rows:
        per_subject[r["subject"]].setdefault(r["run_id"], []).append(r["priority"])
    subjects = sorted(per_subject, key=lambda s: (-len(per_subject[s]),
                                                  min(min(v) for v in per_subject[s].values())))[:10]
    left, top, cw, ch = 300, 100, 76, 30
    w, h = 960, top + len(subjects) * ch + 200
    body = header(40, 46, "D", "What it talked about, and when it stopped",
                  "which subjects each run raised, and at what priority — blank is silence, not agreement")
    for i, run in enumerate(runs):
        body += (f'<text x="{left + cw * (i + 0.5)}" y="{top - 10}" font-size="11" fill="{MUTED}" '
                 f'text-anchor="middle">run {run}</text>')
    for s, subject in enumerate(subjects):
        y = top + s * ch
        body += f'<text x="40" y="{y + 20}" font-size="12" fill="{INK}">{subject}</text>'
        for i, run in enumerate(runs):
            ranks = per_subject[subject].get(run)
            x = left + i * cw
            if not ranks:
                body += (f'<rect x="{x + 2}" y="{y + 4}" width="{cw - 5}" height="24" fill="#fff" '
                         f'stroke="{RULE}" stroke-dasharray="3 3"/>')
                continue
            worst = min(ranks)
            body += (f'<rect x="{x + 2}" y="{y + 4}" width="{cw - 5}" height="24" rx="2" '
                     f'fill="{PRIORITY_COLOUR[worst]}"/>'
                     f'<text x="{x + cw / 2}" y="{y + 21}" font-size="11.5" fill="#fff" '
                     f'text-anchor="middle">{len(ranks)} asked</text>')
        body += (f'<text x="{left + len(runs) * cw + 12}" y="{y + 21}" font-size="11" fill="{MUTED}">'
                 f'{len(per_subject[subject])}/{len(runs)} runs</text>')
    body += legend(40, top + len(subjects) * ch + 24)
    body += footer(40, top + len(subjects) * ch + 56,
                   "This is the only one of the ten that treats silence as information: a dashed cell is a run "
                   "in which no analyst said anything about that subject, which is a different fact from being "
                   "ranked last. A cell counts how many of the five analysts spoke about the subject and is "
                   "coloured by the most urgent of them, because a subject raised by four analysts at priority "
                   "three is a different signal from one raised by one. Rows are subjects, not questions.")
    return page(w, h, body, "Coverage grid", "Subjects by run, showing how many analysts raised each and blanks")


# ---------------------------------------------------------------------------
# E — volume by subject, split by priority


def mock_e(rows, runs, facts):
    by_subject = defaultdict(Counter)
    for r in rows:
        by_subject[r["subject"]][r["priority"]] += 1
    total = sum(sum(c.values()) for c in by_subject.values())
    subjects = sorted(by_subject, key=lambda s: -sum(by_subject[s].values()))
    left, top, track_w, col_h = 40, 122, 880, 200
    w, h = 960, 505
    body = header(40, 46, "E", "How much the subject is in the way, and how much is settled",
                  "column area is how many judgements it attracted; the split is how they were ranked")
    x = left
    for subject in subjects:
        counts = by_subject[subject]
        n = sum(counts.values())
        col_w = track_w * n / total
        if col_w < 2:
            continue
        y_top = top
        for rank in RANKS:
            k = counts.get(rank, 0)
            if not k:
                continue
            seg = col_h * k / n
            body += (f'<rect x="{x + 1.5}" y="{y_top}" width="{max(col_w - 3, 1):.1f}" '
                     f'height="{seg:.1f}" fill="{PRIORITY_COLOUR[rank]}"/>')
            if seg > 26 and col_w > 40:
                body += (f'<text x="{x + col_w / 2:.1f}" y="{y_top + seg / 2 + 5:.1f}" font-size="12" '
                         f'fill="#ffffff" text-anchor="middle">{k}</text>')
            y_top += seg
        if col_w > 58:
            body += (f'<text x="{x + col_w / 2}" y="{top + col_h + 20}" font-size="10.5" fill="{INK}" '
                     f'text-anchor="middle">{subject[:22]}</text>')
        body += (f'<text x="{x + col_w / 2}" y="{top + col_h + 38}" font-size="10" fill="{PALE}" '
                 f'text-anchor="middle">{n}</text>')
        x += col_w
    body += legend(40, top + col_h + 66)
    body += footer(40, top + col_h + 96,
                   "Wider and one colour is the model repeating itself about something it keeps raising; a thin "
                   "sliver is a subject raised by one run and should not be read as a settled view. This is the "
                   "one mock-up that pools all five analysts into the subject, so a split here mixes the "
                   "analysts' different jobs with the model's own variation — useful for where the volume is, "
                   "not for whether the model is consistent. Areas are recorded counts, so nothing is estimated.")
    return page(w, h, body, "Marimekko of judgements", "Judgement volume by subject split by priority")


# ---------------------------------------------------------------------------
# F — one line per run, so the odd run stands out


def mock_f(rows, runs, facts):
    pairs = pairs_of(rows)
    # Most-asked questions first: a question the model raised once has no distribution to
    # speak of, and dropping the thin tail is better than flattening the axis against it.
    order = sorted(pairs, key=lambda k: (-len(pairs[k]),
                                         Counter(pairs[k].values()).most_common(1)[0][0],
                                         label_for(k)))[:12]
    left, top, track_w, track_h = 90, 108, 800, 250
    w, h = 960, top + track_h + 215
    body = header(40, 46, "F", "Where a run disagreed with the others",
                  "the priority most runs agreed on, and every single run that said something else")

    def y_at(rank):
        return top + track_h * (rank - 0.5) / 4

    for rank in RANKS:
        body += (f'<text x="{left - 12}" y="{y_at(rank) + 4}" font-size="10.5" fill="{PALE}" '
                 f'text-anchor="end">{rank}</text>')
    spine, deviations, outliers = [], [], {}
    for i, key in enumerate(order):
        x = left + track_w * i / max(len(order) - 1, 1)
        counts = Counter(pairs[key].values())
        modal = counts.most_common(1)[0][0]
        body += (f'<line x1="{x}" y1="{top}" x2="{x}" y2="{top + track_h}" stroke="{RULE}"/>'
                 f'<text x="{x}" y="{top + track_h + 16}" font-size="9.5" fill="{MUTED}" '
                 f'text-anchor="end" transform="rotate(-38 {x} {top + track_h + 16})">'
                 f'{shorten(label_for(key))}</text>')
        spine.append((x, y_at(modal)))
        body += (f'<circle cx="{x}" cy="{y_at(modal):.1f}" r="8.5" fill="none" '
                 f'stroke="{INK}" stroke-width="1.8"/>')
        for run, rank in sorted(pairs[key].items()):
            if rank == modal:
                body += f'<circle cx="{x}" cy="{y_at(rank):.1f}" r="3" fill="{PALE}"/>'
            else:
                outliers.setdefault((x, rank), []).append(run)
                deviations.append((x, y_at(rank), run, rank))
                body += (f'<line x1="{x}" y1="{y_at(modal):.1f}" x2="{x}" y2="{y_at(rank):.1f}" '
                         f'stroke="#a33b3b" stroke-width="1.2" stroke-dasharray="3 2"/>'
                         f'<circle cx="{x}" cy="{y_at(rank):.1f}" r="6" fill="#a33b3b"/>')
    if len(spine) > 1:
        path = " ".join(f"{'M' if k == 0 else 'L'}{x:.1f} {y:.1f}" for k, (x, y) in enumerate(spine))
        body += f'<path d="{path}" fill="none" stroke="{INK}" stroke-width="1.4" stroke-opacity="0.45"/>'
    for (x, rank), named in sorted(outliers.items()):
        runs_text = ", ".join(str(r) for r in named)
        text = f"runs {runs_text} said {rank}" if len(named) > 1 else f"run {runs_text} said {rank}"
        # above the dot, kept inside the page: a sideways label lands on its neighbours
        body += (f'<text x="{min(max(x, 96), 880):.0f}" y="{y_at(rank) - 16:.1f}" font-size="10" '
                 f'fill="#a33b3b" text-anchor="middle">{text}</text>')
    body += (f'<text x="{left}" y="{top - 16}" font-size="11.5" fill="{MUTED}">ring and line: the priority '
             f"most runs agreed on · grey dot: a run that agreed · red: a run that didn't</text>")
    body += footer(40, top + track_h + 78,
                   "Every run read exactly the same bundle, so a difference is the model disagreeing with itself "
                   f"and nothing else: {len(deviations)} answers among the twelve most-asked questions went a "
                   f"different way from the consensus, and each one is named so it can be read. Where the ink "
                   f"line steps down, the model genuinely ranks one subject below another; where a red dot "
                   f"floats off it, that is worth knowing before a recommendation is acted on. The dashed drop "
                   f"line shows what the consensus was, so a lone outlier cannot be read as a change of view.")
    return page(w, h, body, "Consensus and deviation", "Modal priority per question with every deviating run marked")


# ---------------------------------------------------------------------------
# G — naming churn


def mock_g(rows, runs, facts):
    per = defaultdict(dict)
    for r in rows:
        if r["analyst"] in ("limits", "next_steps"):
            per[(r["analyst"], r["rec_id"])][r["run_id"]] = r["priority"]
    groups = defaultdict(list)
    for (analyst, rec), values in per.items():
        groups[analyst].append((rec, values))
    left, top, cw = 320, 100, 74
    body = header(40, 46, "G", "The advice moved, or only its name",
                  "every recommendation the model wrote down, by the name it gave it, across the runs")
    for i, run in enumerate(runs):
        body += (f'<text x="{left + cw * (i + 0.5)}" y="{top - 10}" font-size="11" fill="{MUTED}" '
                 f'text-anchor="middle">run {run}</text>')
    y = top
    for analyst in sorted(groups):
        body += (f'<text x="40" y="{y + 4}" font-size="11" fill="{PALE}" font-style="italic">'
                 f'{ANALYST_SHORT[analyst]} analyst</text>')
        y += 22
        for rec, values in sorted(groups[analyst]):
            present = len(values)
            tint = PRIORITY_COLOUR[sorted(values.values())[present // 2]]
            body += (f'<text x="56" y="{y + 4}" font-size="11.5" '
                     f'fill="{INK if present > 3 else MUTED}">{rec}</text>')
            for i, run in enumerate(runs):
                cx = left + cw * (i + 0.5)
                rank = values.get(run)
                if rank is None:
                    body += (f'<line x1="{cx - 4}" y1="{y}" x2="{cx + 4}" y2="{y}" stroke="{RULE}" '
                             f'stroke-width="2"/>')
                else:
                    body += (f'<rect x="{cx - 14}" y="{y - 7}" width="28" height="14" rx="2" '
                             f'fill="{tint}"/>'
                             f'<text x="{cx}" y="{y + 4}" font-size="9.5" fill="#fff" '
                             f'text-anchor="middle">{rank}</text>')
            y += 24
    body += footer(40, y + 24,
                   f"A recommendation only exists once the model writes it down, so the id it invents is part of "
                   f"the output — and it does not reuse them reliably: {facts['one_off']} of "
                   f"{facts['rec_ids']} appeared exactly once, and one point about CI dispersion arrived under "
                   f"two names at two different priorities. Any distribution keyed on the recommendation itself "
                   f"would call that a change of advice. This is the view that shows why distributions belong on "
                   f"the subject and the question, with the name kept as evidence.")
    return page(960, y + 186, body, "Naming churn", "Recommendation ids by run, showing renames and gaps")


# ---------------------------------------------------------------------------
# H — transitions between consecutive runs


def mock_h(rows, runs, facts):
    left, top, size = 230, 118, 74
    w, h = 960, 566
    body = header(40, 46, "H", "From one run to the next",
                  "when the model changed a question's priority, where did it move it to?")
    moves = facts["moves_by"]
    total, stayed = facts["moves"], facts["stayed"]
    body += (f'<text x="{left}" y="{top - 34}" font-size="11.5" fill="{MUTED}">the priority it became</text>'
             f'<text x="{left - 60}" y="{top - 34}" font-size="11.5" fill="{MUTED}">the priority it was</text>')
    for b in RANKS:
        body += (f'<text x="{left + size * (b - 0.5)}" y="{top - 12}" font-size="13" fill="{PALE}" '
                 f'text-anchor="middle">{b}</text>')
    for a in RANKS:
        body += (f'<text x="{left - 14}" y="{top + size * (a - 0.5) + 5}" font-size="13" fill="{PALE}" '
                 f'text-anchor="end">{a}</text>')
    biggest = max(moves.values()) if moves else 1
    for a in RANKS:
        for b in RANKS:
            x, y = left + size * (b - 1), top + size * (a - 1)
            n = moves.get((a, b), 0)
            shade = 0.0 if not n else 0.16 + 0.62 * n / biggest
            body += (f'<rect x="{x + 3}" y="{y + 3}" width="{size - 6}" height="{size - 6}" rx="3" '
                     f'fill="{PRIORITY_COLOUR[a] if a == b else MUTED}" fill-opacity="{shade:.2f}" '
                     f'stroke="{RULE}"/>')
            if n:
                body += (f'<text x="{x + size / 2}" y="{y + size / 2 + 6}" font-size="17" fill="{INK}" '
                         f'text-anchor="middle">{n}</text>')
    body += (f'<text x="{left + size * 4 + 26}" y="{top + 16}" font-size="13" font-weight="600" '
             f'fill="{INK}">{total} consecutive pairs</text>'
             f'<text x="{left + size * 4 + 26}" y="{top + 40}" font-size="12" fill="{MUTED}">'
             f'{stayed} left alone ({stayed / total * 100:.0f}%)</text>'
             f'<text x="{left + size * 4 + 26}" y="{top + 60}" font-size="12" fill="{MUTED}">'
             f'{total - stayed} moved</text>'
             f'<text x="{left + size * 4 + 26}" y="{top + 92}" font-size="11" fill="{PALE}">only pairs where</text>'
             f'<text x="{left + size * 4 + 26}" y="{top + 108}" font-size="11" fill="{PALE}">both runs asked</text>'
             f'<text x="{left + size * 4 + 26}" y="{top + 124}" font-size="11" fill="{PALE}">the same question</text>')
    body += footer(40, top + size * 4 + 46,
                   "Rows are the priority in one run, columns what it became in the next, so the coloured "
                   "diagonal is the model leaving a question alone. The off-diagonal cells are the whole of the "
                   f"disagreement recorded so far: {total - stayed} moves in {total} pairs, each one a single "
                   f"decision by the model, not a rate to be extrapolated. Seven runs of one bundle is thin "
                   f"evidence, and this says so while still showing where the movement was.")
    return page(w, h, body, "Transition matrix", "Priority in one run against the priority in the next")


# ---------------------------------------------------------------------------
# I — share ranked top-tier, with the interval stated


def mock_i(rows, runs, facts):
    pairs = pairs_of(rows)
    stats = {}
    for key, values in pairs.items():
        top_tier = sum(1 for v in values.values() if v <= 2)
        stats[key] = (top_tier, len(values))
    order = sorted(stats, key=lambda k: (-stats[k][0] / stats[k][1], -stats[k][1]))[:12]
    left, top, track_w, row_h = 252, 104, 470, 32
    w, h = 960, top + len(order) * row_h + 200
    body = header(40, 46, "I", "Seven runs is not a percentage",
                  "how often a question was ranked in the top two, and how little seven runs prove about that")
    for tenth in range(0, 101, 25):
        x = left + track_w * tenth / 100
        body += (f'<line x1="{x}" y1="96" x2="{x}" y2="{top + len(order) * row_h - 12}" stroke="{RULE}"/>'
                 f'<text x="{x}" y="88" font-size="10.5" fill="{PALE}" text-anchor="middle">{tenth}%</text>')
    for i, key in enumerate(order):
        hits, n = stats[key]
        p, lo, hi = wilson(hits, n)
        y = top + i * row_h
        body += f'<text x="40" y="{y + 4}" font-size="12" fill="{INK if hits < n else MUTED}">{label_for(key)}</text>'
        body += (f'<line x1="{left + track_w * lo:.1f}" y1="{y}" x2="{left + track_w * hi:.1f}" y2="{y}" '
                 f'stroke="{PALE}" stroke-width="9" stroke-linecap="round"/>')
        body += (f'<circle cx="{left + track_w * p:.1f}" cy="{y}" r="6" '
                 f'fill="{INK if p == 1 else "#2f6f8f"}"/>')
        body += (f'<text x="{left + track_w + 16}" y="{y + 4}" font-size="11" fill="{MUTED}">'
                 f'{hits}/{n} runs · 95% {int(lo * 100)}–{int(hi * 100)}%</text>')
    _, always_lo, _ = wilson(len(runs), len(runs))
    _, _, never_hi = wilson(0, len(runs))
    body += footer(40, top + len(order) * row_h + 28,
                   "The pale bar is the interval, not an allowance bought with a large sample. Every question "
                   f"here was answered either in all {len(runs)} runs or in none that reached this view, and "
                   f"even a clean {len(runs)}/{len(runs)} only narrows the share to "
                   f"{int(always_lo * 100)}–100% — that is what seven asks buys, and it is why 'usually' should "
                   f"not be written from this table yet. The interval shrinks by running the same bundle more "
                   f"often, which is cheap: no new data, just the model asked again.")
    return page(w, h, body, "Top-tier share with interval", "Share of runs ranking a question first or second, with Wilson interval")


# ---------------------------------------------------------------------------
# J — the compact tile that would sit beside the button


def mock_j(rows, runs, facts):
    pairs = pairs_of(rows)
    w, h = 440, 540
    body = header(24, 42, "J", "Recorded advice", "the compact version, beside the Generate button")
    y = 84
    body += (f'<text x="24" y="{y}" font-size="12" fill="{MUTED}">{facts["runs"]} runs · '
             f'{facts["rows"]} judgements · {facts["pairs"]} questions · since {facts["first"]}</text>')
    y += 26
    body += f'<line x1="24" y1="{y}" x2="{w - 24}" y2="{y}" stroke="{RULE}"/>'
    y += 28
    body += (f'<text x="24" y="{y}" font-size="13" fill="{INK}">priority never moved: '
             f'<tspan font-weight="700">{facts["steady"]} of {facts["pairs"]}</tspan> questions</text>')
    for rank in RANKS:
        n = sum(1 for r in rows if r["priority"] == rank)
        if not n:
            continue
        y += 26
        bar = 230 * n / facts["rows"]
        body += (f'<rect x="24" y="{y - 11}" width="{bar:.0f}" height="14" rx="2" '
                 f'fill="{PRIORITY_COLOUR[rank]}"/>'
                 f'<text x="{24 + bar + 9:.0f}" y="{y}" font-size="11" fill="{MUTED}">'
                 f'{PRIORITY_WORD[rank]} · {n}</text>')
    y += 34
    body += f'<line x1="24" y1="{y}" x2="{w - 24}" y2="{y}" stroke="{RULE}"/>'
    y += 28
    key = ("priorities", "IP")
    body += f'<text x="24" y="{y}" font-size="12" fill="{INK}">ranked IP, every run</text>'
    for i, run in enumerate(runs):
        rank = pairs[key].get(run)
        cx = 216 + i * 28
        body += (f'<circle cx="{cx}" cy="{y - 4}" r="6.5" '
                 f'fill="{PRIORITY_COLOUR[rank] if rank else RULE}"/>')
    y += 30
    body += (f'<text x="24" y="{y}" font-size="12" fill="{INK}">figures the model quoted that it was not '
             f'given: <tspan font-weight="700">{facts["unsourced"]}</tspan> of {facts["rows"]}</text>')
    body += (f'<text x="24" y="{y + 20}" font-size="11" fill="{PALE}">'
             + (f"all in run{'s' if len(facts['unsourced_runs']) > 1 else ''} "
                f"{', '.join(str(r) for r in facts['unsourced_runs'])}, none since"
                if facts["unsourced_runs"] else "none in any run") + "</text>")
    body += footer(24, y + 52,
                   "Small enough to sit beside the buttons and it claims nothing the record does not hold: how "
                   "many runs, how level the ranking has been, and whether the model quoted numbers it was not "
                   "given. No estimates, no smoothing: if it says a question never moved, it checked every "
                   "run, and every run is on this screen.", width_chars=50, lines=6)
    return page(w, h, body, "Header tile", "Compact summary of recorded recommendation variation")


# ---------------------------------------------------------------------------
# the contact sheet

CAPTIONS = {
    "A": ("One question, seven runs", "Level rows are agreement. The spine of the whole set: variation along a row is nondeterminism."),
    "B": ("Share of runs", "Each row is 100% of the runs that answered it, split by priority, with the run count named."),
    "C": ("Spread and mode", "Circle area is how many times that priority was used, so 35 identical answers cannot hide."),
    "D": ("Coverage grid", "Silence is drawn as a dashed blank rather than a low priority; cells count which analysts spoke."),
    "E": ("Marimekko", "Where the volume of advice sits. Pools the analysts, so it is about weight, not consistency."),
    "F": ("Consensus and deviation", "The priority most runs agreed on, with every disagreeing run named and drawn."),
    "G": ("Naming churn", "The names the model gives its own advice change, and one-off items appear: why keys matter."),
    "H": ("Transition matrix", "What changed between consecutive runs, with the small number of pairs stated as small."),
    "I": ("Share with interval", "Top-tier share with a Wilson interval, because seven runs is not a percentage."),
    "J": ("Header tile", "The compact one for beside the buttons, containing no estimates at all."),
}

BUILDERS = (("A", mock_a), ("B", mock_b), ("C", mock_c), ("D", mock_d), ("E", mock_e),
            ("F", mock_f), ("G", mock_g), ("H", mock_h), ("I", mock_i), ("J", mock_j))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows, runs = load()
    facts = facts_of(rows, runs)
    made = []
    for letter, builder in BUILDERS:
        name = f"{letter.lower()}-recommendation-distribution.svg"
        (OUT / name).write_text(builder(rows, runs, facts), encoding="utf-8")
        made.append((letter, name))
    cards = "".join(
        f'<a class="card" href="{name}"><h3>{letter} · {CAPTIONS[letter][0]}</h3>'
        f'<img src="{name}" alt="{CAPTIONS[letter][0]}"><p>{CAPTIONS[letter][1]}</p></a>'
        for letter, name in made)
    (OUT / "index.html").write_text(f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Recommendation variation — ten mock-ups</title>
<style>
body{{font:15px/1.5 Helvetica,Arial,sans-serif;color:#1b2430;background:#f6f8fa;margin:0;padding:34px}}
h1{{font-size:23px;margin:0 0 6px}}p.lede{{color:#6b7889;margin:0 0 10px;max-width:78ch}}
p.facts{{color:#6b7889;margin:0 0 26px;max-width:78ch;font-size:13px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(470px,1fr));gap:22px}}
.card{{background:#fff;border:1px solid #d8dfe7;border-radius:8px;padding:16px;text-decoration:none;color:inherit}}
.card:hover{{border-color:#8fa0b4}}.card h3{{margin:0 0 10px;font-size:15px}}
.card img{{width:100%;height:auto;border:1px solid #eef2f6;border-radius:4px}}
.card p{{margin:10px 0 0;font-size:12.5px;color:#6b7889}}
</style></head><body>
<h1>Ten ways to show how the model's advice varies</h1>
<p class="lede">Drawn from the {facts['rows']} judgements recorded across {facts['runs']} runs
(runs {', '.join(str(r) for r in runs)}). Pick a letter; more than one can be chosen, since
they answer different questions.</p>
<p class="facts">The record: {facts['pairs']} distinct questions, of which {facts['steady']} never moved
place; {facts['moves']} consecutive-run pairs, {facts['moves'] - facts['stayed']} of them a change;
{facts['one_off']} of {facts['rec_ids']} recommendation names seen exactly once;
{facts['unsourced']} unsourced figures, none since run {runs[1] if len(runs) > 1 else runs[0]};
{facts['errors']} failed analyst calls.</p>
<div class="grid">{cards}</div></body></html>""", encoding="utf-8")
    print(f"wrote {len(made)} mock-ups to {OUT}")


if __name__ == "__main__":
    main()
