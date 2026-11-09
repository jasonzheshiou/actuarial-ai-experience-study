"""
mockups_claim_variations_b.py — ten more ways to show which advice the model repeated.

Second batch, deliberately different encodings from ``mockups_claim_frequency.py`` (which used
bars, grids, matrices and intervals). Same recorded material: the judgements from the runs in
``records/history.sqlite3``, clustered by meaning, counted once per run.

The new intentions, in short: count squares instead of bar length (K); show what the clustering
consumed (L); mark support *inside* a sentence rather than only on the whole claim (M); separate
"which analyst raised it" from "how many runs" (N); show the wordings that were merged at word
level (O); ask when the answer actually settled (P); ask whether a small count is evidence of
anything (Q); separate how often a point came back from what kind of point it is (R); say how
many runs a threshold would need (S); and compress the whole thing into the tile a slide would
actually carry (T).

    .venv/bin/python scripts/mockups_claim_variations_b.py
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mockups_claim_frequency import (  # noqa: E402
    ADOPT, ADOPTED, MINORITY, claim_identity, cluster_name, clusters_for, concepts_in,
    load_rows, representative, runs_of, shorten, tidy)
from mockups_recommendation_distribution import (  # noqa: E402
    INK, MUTED, PALE, RULE, footer, header, page, wilson)

OUT = Path(__file__).resolve().parent.parent / "docs" / "mockups" / "variations-b"
PANEL = "#eef2f6"
KIND_ORDER = ("a thing to do", "a caution", "a statement of fact")


# ---------------------------------------------------------------------------
# shared helpers


def items_for(rows, runs, subject):
    clusters = clusters_for(rows, subject)
    return sorted(clusters.values(), key=lambda c: (-len(c["runs"]), c["identity"]))


def kind_of(cluster):
    """What sort of statement this is, from which analysts raise it. Not a guess about the
    sentence: the analysts are asked different questions, so the question they asked is a fact
    about the answer."""
    if "next_steps" in cluster["analysts"]:
        return "a thing to do"
    if "limits" in cluster["analysts"]:
        return "a caution"
    return "a statement of fact"


def binomial_tail(at_least: int, n: int, p: float = 0.5) -> float:
    """P(X >= at_least) for X ~ Binomial(n, p). Exact, because n is small enough to add up."""
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(at_least, n + 1))


def runs_needed(share: float, cap: int = 4000) -> int | None:
    """Passes needed before a 95% lower bound sits above half, if the true rate equals the share
    observed so far. Returns None when no number of runs can do it, which is the case whenever
    the true rate is at or below half — and then more runs only confirm the point is a minority
    one rather than promoting it."""
    if share <= ADOPT:
        return None
    for n in range(7, cap + 1):
        k = round(share * n)
        if k == 0:
            continue
        _, lo, _ = wilson(k, n)
        if lo > ADOPT:
            return n
    return None


def components_of(rows, subject, identity, patterns):
    """How many runs asserted each part of a claim. The patterns are printed in the mock-up so
    the split can be checked rather than trusted."""
    found = []
    for label, needle in patterns:
        hits = {r["run_id"] for r in rows
                if r["subject"] == subject and needle.lower() in r["headline"].lower()}
        if hits:
            found.append((label, sorted(hits), needle))
    return found


# ---------------------------------------------------------------------------
# K — count the squares, not the length of a bar


def view_k(rows, runs, subject="TPD"):
    items = items_for(rows, runs, subject)
    left, top, cell, gap, row_h = 400, 118, 46, 10, 82
    need = math.ceil(len(runs) * ADOPT)
    w, h = 960, top + len(items) * row_h + 250
    body = header(40, 46, "K", f"One square per run — {len(runs)} squares per point",
                  "small counts read better as objects than as a length, and the rule is a position")
    for i, c in enumerate(items):
        y = top + i * row_h
        said_n = len(c["runs"])
        adopted = said_n / len(runs) >= ADOPT
        body += (f'<text x="40" y="{y + 12}" font-size="12.5" font-weight="600" '
                 f'fill="{INK if adopted else MUTED}">{shorten(cluster_name(c), 46)}</text>'
                 f'<text x="40" y="{y + 29}" font-size="10.5" fill="{PALE}">'
                 f'runs {", ".join(str(r) for r in c["runs"])} · {", ".join(sorted(c["analysts"]))}'
                 f'</text>')
        for j in range(len(runs)):
            x = left + j * (cell + gap)
            said = j < said_n
            body += (f'<rect x="{x}" y="{y - 4}" width="{cell}" height="{cell}" rx="4" '
                     f'fill="{ADOPTED if said else "#ffffff"}"'
                     f'{"" if said else f" stroke={chr(34)}{RULE}{chr(34)}"}/>')
        bx = left + need * (cell + gap) - gap / 2
        body += (f'<line x1="{bx}" y1="{y - 14}" x2="{bx}" y2="{y + cell + 6}" stroke="{INK}" '
                 f'stroke-width="1.6"/>'
                 f'<text x="{left - 14}" y="{y + cell / 2 + 5}" font-size="13" font-weight="600" '
                 f'fill="{INK}" text-anchor="end">{said_n} of {len(runs)}</text>')
    body += (f'<text x="{left + need * (cell + gap) - gap / 2}" y="{top - 16}" font-size="11" '
             f'fill="{INK}" text-anchor="middle">half of {len(runs)} is {need}</text>')
    body += footer(40, top + len(items) * row_h + 40,
                   "Squares are filled left to right by how many runs made the point, and the runs that "
                   "actually did it are named above the row, so the count and the identity stay separate. The "
                   f"line sits where half of {len(runs)} lands, at {need} squares, and a point is adopted "
                   "whenever its squares cross it — a threshold becomes a position you can see rather than a "
                   "percentage to interpret. That is the advantage over the bar: at this sample size a bar "
                   "renders 3 of 7 and 4 of 7 as a difference of degree, when the rule makes them different "
                   "in kind.")
    return page(w, h, body, "Waffle by run", "One square per recorded run per claim, with the half mark")


# ---------------------------------------------------------------------------
# L — what the clustering consumed


def view_l(rows, runs, subject="TPD"):
    clusters = clusters_for(rows, subject)
    sentences = [r for r in rows if r["subject"] == subject]
    exact = {r["headline"] for r in sentences}
    adopted = sum(1 for c in clusters.values() if len(c["runs"]) / len(runs) >= ADOPT)
    stages = [
        (f"{len(sentences)} sentences", "what the model wrote about this subject, one row per analyst answer"),
        (f"{len(exact)} distinct sentences", "after word-for-word repeats are removed"),
        (f"{len(clusters)} points", "after sentences that mean the same thing are merged"),
        (f"{adopted} adopted", f"the points that came back in at least half of {len(runs)} runs"),
    ]
    counts = [len(sentences), len(exact), len(clusters), adopted]
    left, top, row_h, bar_x, bar_room = 40, 118, 62, 260, 520
    w, h = 960, top + len(stages) * row_h + 250
    body = header(40, 46, "L", "What the count is made of",
                  "the collapse from sentences to adopted points, so the clustering is not a black box")
    max_count = max(counts)
    for i, ((label, note), value) in enumerate(zip(stages, counts)):
        y = top + i * row_h
        width = bar_room * value / max_count
        body += (f'<text x="{left}" y="{y + 14}" font-size="13" font-weight="600" fill="{INK}">'
                 f'{label}</text>'
                 f'<text x="{left}" y="{y + 31}" font-size="10.5" fill="{PALE}">{note}</text>'
                 f'<rect x="{bar_x}" y="{y - 2}" width="{width:.1f}" height="30" rx="4" '
                 f'fill="{ADOPTED if i < 3 else "#b8761f"}" fill-opacity="{1 - i * 0.16:.2f}"/>'
                 f'<text x="{bar_x + width + 10:.1f}" y="{y + 18}" font-size="12" fill="{MUTED}">'
                 f"{value}</text>")
        if i:
            cut = counts[i - 1] - value
            body += (f'<text x="{bar_x + bar_room + 46}" y="{y + 18}" font-size="10.5" fill="{PALE}">'
                     f"−{cut} at this step</text>")
    body += footer(40, top + len(stages) * row_h + 26,
                   "Every number above is recorded arithmetic and each step down is a decision. Removing "
                   "word-for-word repeats is uncontroversial. The step that a reader should distrust is the "
                   f"next one: {len(exact)} different sentences became {len(clusters)} points, because "
                   "sentences quoting different figures from different detectors are still one claim. If that "
                   "merge is wrong the frequency is wrong, which is why the merge rule is a printed keyword "
                   "list in the script rather than another model call.")
    return page(w, h, body, "Funnel", "From recorded sentences to adopted points, counting each merge")


# ---------------------------------------------------------------------------
# M — support marked inside the sentence, not only on the whole claim


def view_m(rows, runs, subject="TPD"):
    items = items_for(rows, runs, subject)
    top_claim = items[0]
    patterns = [
        ("the +87% drift", "87%"),
        ("the 2015–2024 window", "2015"),
        ("the excess claim count", "2,544"),
        ("the endpoints it rose between", "rising"),
        ("the overall A/E that hides it", "1.005"),
    ]
    found = components_of(rows, subject, top_claim["identity"], patterns)
    left, top = 40, 116
    w, h = 960, top + 116 * 2 + len(found) * 46 + 250
    body = header(40, 46, "M", "The whole point came back every run; its parts did not",
                  "support belongs on the pieces of a sentence, not only on the sentence")
    body += (f'<rect x="{left}" y="{top - 26}" width="{w - 80}" height="92" rx="6" fill="{PANEL}"/>'
             f'<text x="{left + 20}" y="{top + 6}" font-size="16" font-weight="600" fill="{INK}">'
             f'{cluster_name(top_claim)}</text>'
             f'<text x="{left + 20}" y="{top + 32}" font-size="12" fill="{MUTED}">'
             f'“{tidy(representative(top_claim), 110)}”</text>'
             f'<text x="{w - 60}" y="{top + 6}" font-size="13" fill="{ADOPTED}" text-anchor="end">'
             f'{len(top_claim["runs"])} of {len(runs)} runs</text>')
    y = top + 132
    for label, hits, needle in found:
        share = len(hits) / len(runs)
        adopted = share >= ADOPT
        body += (f'<text x="{left + 24}" y="{y}" font-size="12.5" '
                 f'fill="{INK if adopted else MUTED}">{label}</text>'
                 f'<text x="{left + 320}" y="{y}" font-size="11" fill="{PALE}">'
                 f'found by the word “{needle}”</text>'
                 f'<rect x="{left + 520}" y="{y - 12}" width="{170 * share:.1f}" height="16" rx="3" '
                 f'fill="{ADOPTED if adopted else MINORITY}"/>'
                 f'<text x="{left + 700}" y="{y}" font-size="12" fill="{INK if adopted else MUTED}">'
                 f"{len(hits)} of {len(runs)}</text>"
                 f'<text x="{left + 760}" y="{y}" font-size="11" fill="{PALE}">'
                 f"{'in the answer' if adopted else 'below the bar'}</text>")
        y += 46
    body += footer(40, y + 18,
                   "This is the part a claim-level count hides. The claim itself came back in every run, so it "
                   "is adopted, but the pieces supporting it are not equally repeated: some runs named the "
                   "window, some the excess claims, some the endpoints the ratio rose between. So the answer "
                   "should carry only what most runs actually asserted, and the figures a reader is asked to "
                   "trust should be the ones with counts next to them rather than whichever sentence happened "
                   "to be quoted in the exemplar.")
    return page(w, h, body, "Clause support", "How many runs asserted each part of the adopted claim")


# ---------------------------------------------------------------------------
# N — who raises it, as distinct from how often


def view_n(rows, runs, subject="TPD"):
    items = items_for(rows, runs, subject)
    analysts = sorted({r["analyst"] for r in rows if r["subject"] == subject})
    left, top, cell, row_h = 330, 118, 96, 62
    w, h = 960, top + len(items) * row_h + 240
    body = header(40, 46, "N", "Which analyst raised it, and in how many runs",
                  "a run counted once can hide the fact that only one question ever asked for it")
    for j, analyst in enumerate(analysts):
        body += (f'<text x="{left + cell * (j + 0.5)}" y="{top - 12}" font-size="11" fill="{MUTED}" '
                 f'text-anchor="middle">{analyst}</text>')
    for i, c in enumerate(items):
        y = top + i * row_h
        share = len(c["runs"]) / len(runs)
        body += (f'<text x="40" y="{y + 14}" font-size="12" '
                 f'fill="{INK if share >= ADOPT else MUTED}">{shorten(cluster_name(c), 40)}</text>'
                 f'<text x="40" y="{y + 30}" font-size="10.5" fill="{PALE}">'
                 f'{len(c["runs"])} of {len(runs)} runs · {kind_of(c)}</text>')
        for j, analyst in enumerate(analysts):
            x = left + cell * j
            per = {r["run_id"] for r in rows if r["subject"] == subject and r["analyst"] == analyst
                   and claim_identity(concepts_in(r["headline"]), subject) == c["identity"]}
            outline = "" if per else f' stroke="{RULE}"'
            body += (f'<rect x="{x + 4}" y="{y - 6}" width="{cell - 8}" height="34" rx="3" '
                     f'fill="{ADOPTED if per else "#ffffff"}"{outline}/>'
                     f'<text x="{x + cell / 2}" y="{y + 17}" font-size="12" '
                     f'fill="{"#ffffff" if per else PALE}" text-anchor="middle">'
                     f"{len(per) if per else '—'}</text>")
    body += footer(40, top + len(items) * row_h + 26,
                   "Each cell counts runs in which that analyst's answer contained that point, so a row can "
                   "sum to more than the run count only if two analysts raised it in the same run. This matters "
                   "for the threshold because the analysts are asked different questions: a point raised only "
                   "by the next-steps analyst in 3 of 7 runs is not a model that disagreed with itself, it is "
                   "one question answered three times out of seven. Averaging across questions, which a single "
                   "share does, turns that into a coin toss.")
    return page(w, h, body, "Analyst attribution", "Claim by analyst cell counts, to show who asks for what")



# ---------------------------------------------------------------------------
# O — the merged wordings at word level


def view_o(rows, runs, subject="TPD"):
    items = items_for(rows, runs, subject)
    claim = max(items, key=lambda c: len(set(c["texts"])))
    texts = sorted(set(claim["texts"]))[:4]
    token_sets = [{re.sub(r"[^\w%×.]+", "", t).lower() for t in x.split()} for x in texts]
    common = set.intersection(*token_sets) if token_sets else set()
    left, top = 40, 116
    w, h = 960, top + len(texts) * 74 + 300
    body = header(40, 46, "O", "Why those sentences are one point, not four",
                  "same words in grey, only what differs in ink")
    y = top
    for text, tokens in zip(texts, token_sets):
        words = text.split()
        parts, sizes = [], []
        for word in words:
            clean = re.sub(r"[^\w%×.]+", "", word).lower()
            parts.append(word)
            sizes.append(PALE if clean in common and clean else INK)
        line, weight = [], []
        for part, colour in zip(parts, sizes):
            if len(" ".join(line)) > 96:
                break
            line.append(part)
            weight.append(colour)
        body += (f'<text x="{left}" y="{y}" font-size="12.5">'
                 + " ".join(f'<tspan fill="{c}">{p}</tspan>' for p, c in zip(line, weight))
                 + (" …" if len(words) > len(line) else "") + "</text>")
        y += 40
    union = set().union(*token_sets) if token_sets else set()
    body += (f'<text x="{left}" y="{y + 10}" font-size="11.5" fill="{MUTED}">'
             f"{len(common)} words appear in every one of these {len(texts)} sentences; "
             f"{len(union) - len(common)} of the {len(union)} distinct words appear in some but not all"
             f"</text>")
    body += footer(40, y + 46,
                   "Grey is a word every variant shares; ink is a word only some of them used. Read that way "
                   "the four sentences differ in figures and connective wording, not in what they claim, which "
                   "is the whole justification for counting them once. It is also where the method can fail: "
                   "word overlap cannot see negation, so “a shock rather than a drift” shares almost every "
                   "word with “a drift rather than a shock” and would be merged with it. That case is the "
                   "reason the claim label and the sentence are always shown together rather than one alone.")
    return page(w, h, body, "Word-level comparison", "The merged wordings with shared words de-emphasised")


# ---------------------------------------------------------------------------
# P — when the answer settled


def view_p(rows, runs, subject="TPD"):
    items = items_for(rows, runs, subject)
    prefixes = [k for k in range(2, len(runs) + 1)]
    left, top, col_w, row_h = 330, 118, 72, 60
    w, h = 960, top + len(items) * row_h + 250
    body = header(40, 46, "P", "The answer you would have had after k runs",
                  "stability over the sample, which is what a threshold really depends on")
    for i, k in enumerate(prefixes):
        body += (f'<text x="{left + col_w * (i + 0.5)}" y="{top - 12}" font-size="11" fill="{MUTED}" '
                 f'text-anchor="middle">{k}</text>')
    body += (f'<text x="{left}" y="{top - 34}" font-size="11.5" fill="{MUTED}">runs counted</text>')
    settled_at = {}
    for i, c in enumerate(items):
        y = top + i * row_h
        body += (f'<text x="40" y="{y + 14}" font-size="12" fill="{INK}">'
                 f'{shorten(cluster_name(c), 40)}</text>')
        for j, k in enumerate(prefixes):
            window = runs[:k]
            hits = [r for r in window if r in c["runs"]]
            share = len(hits) / len(window)
            x = left + col_w * j
            if not hits:
                style, label = "#ffffff", "·"
            elif share >= ADOPT:
                style, label = ADOPTED, f"{len(hits)}/{len(window)}"
            else:
                style, label = MINORITY, f"{len(hits)}/{len(window)}"
            adopted_now = len(c["runs"]) / len(runs) >= ADOPT
            if adopted_now and share >= ADOPT and k not in settled_at:
                settled_at[k] = settled_at.get(k, 0) + 1
            outline = "" if hits else f' stroke="{RULE}" stroke-dasharray="3 3"'
            body += (f'<rect x="{x + 3}" y="{y - 2}" width="{col_w - 6}" height="30" rx="3" '
                     f'fill="{style}"{outline}/>'
                     f'<text x="{x + col_w / 2}" y="{y + 18}" font-size="10.5" '
                     f'fill="{"#ffffff" if style == ADOPTED else MUTED}" text-anchor="middle">'
                     f"{label}</text>")
    body += footer(40, top + len(items) * row_h + 26,
                   "Each column re-runs the same rule on only the first k runs, oldest first. Where a row "
                   "changes shade, that is where the rule changed its mind: the bottom point was the answer "
                   "after two runs and a minority view by five, which is not a finding, it is the order the "
                   "runs happened to be recorded in. A row solid from the first column needed no more evidence "
                   "than the first runs gave it, and further passes of that bundle would buy nothing but a "
                   "longer audit trail.")
    return page(w, h, body, "Prefix stability", "Which claims the rule would have adopted after k runs")


# ---------------------------------------------------------------------------
# Q — is that count evidence of anything


def view_q(rows, runs, subject="TPD"):
    items = items_for(rows, runs, subject)
    n = len(runs)
    left, top, row_h = 40, 116, 54
    w, h = 960, top + len(items) * row_h + 260
    body = header(40, 46, "Q", f"Would {n} runs produce that much by chance?",
                  "the count against a fair coin, so a small majority can be seen for what it is")
    body += (f'<text x="{left}" y="{top - 16}" font-size="11" fill="{MUTED}">point · '
             f"observed · P(at least this many of {n} runs | true rate 50%)</text>")
    y = top
    for c in items:
        k = len(c["runs"])
        p_value = binomial_tail(k, n)
        verdict = ("consistent with a coin toss" if p_value > 0.1
                   else "unlikely from a coin toss" if p_value > 0.01 else "not a coin toss")
        body += (f'<text x="{left}" y="{y + 5}" font-size="12" fill="{INK}">'
                 f'{shorten(cluster_name(c), 44)}</text>'
                 f'<text x="{40 + 330}" y="{y + 5}" font-size="12" fill="{MUTED}">{k} of {n}</text>'
                 f'<rect x="{40 + 420}" y="{y - 10}" width="{200 * min(p_value, 1):.1f}" height="18" rx="3" '
                 f'fill="{MINORITY if p_value > 0.1 else ADOPTED}"/>'
                 f'<text x="{40 + 632}" y="{y + 5}" font-size="12" fill="{INK}">'
                 f"{p_value:.3f}</text>"
                 f'<text x="{40 + 700}" y="{y + 5}" font-size="11" fill="{PALE}">{verdict}</text>')
        y += row_h
    body += footer(40, y + 22,
                   f"The bar is the probability that a model repeating a point at exactly half the time would "
                   f"produce at least the number of runs observed out of {n}. A point at 3 of {n} scores "
                   "around one in two, meaning that outcome is what a coin would do — the count is not "
                   "evidence the point is more likely than not. A point at 7 of 7 scores under one in a "
                   "hundred, and that is a real signal. A half threshold pretends the two are the same kind "
                   "of decision.")
    return page(w, h, body, "Coin-toss test", "Exact binomial tail per claim against a 50% null")


# ---------------------------------------------------------------------------
# R — how often versus what kind


def view_r(rows, runs, subject="TPD"):
    items = items_for(rows, runs, subject)
    left, top, plot_w, row_h = 260, 116, 620, 64
    threshold_x = left + plot_w * ADOPT
    w, h = 960, top + len(KIND_ORDER) * row_h * 2 + 250
    body = header(40, 46, "R", "How often it came back is not the same as what it is",
                  "frequency on one axis, kind of statement on the other, the bar as a vertical line")
    for share in (0, 0.25, 0.5, 0.75, 1.0):
        x = left + plot_w * share
        body += (f'<line x1="{x}" y1="{top - 8}" x2="{x}" y2="{top + len(KIND_ORDER) * row_h * 2 - 24}" '
                 f'stroke="{RULE}"/>'
                 f'<text x="{x}" y="{top + len(KIND_ORDER) * row_h * 2 - 8}" font-size="10.5" '
                 f'fill="{PALE}" text-anchor="middle">{int(share * 100)}%</text>')
    body += (f'<line x1="{threshold_x}" y1="{top - 8}" x2="{threshold_x}" '
             f'y2="{top + len(KIND_ORDER) * row_h * 2 - 24}" stroke="{INK}" stroke-width="1.4" '
             f'stroke-dasharray="5 4"/>'
             f'<text x="{threshold_x}" y="{top - 18}" font-size="11" fill="{INK}" text-anchor="middle">'
             f"the bar</text>")
    lanes = {kind: [c for c in items if kind_of(c) == kind] for kind in KIND_ORDER}
    for i, kind in enumerate(KIND_ORDER):
        lane_y = top + i * row_h * 2
        body += (f'<text x="40" y="{lane_y + 18}" font-size="12" font-weight="600" fill="{MUTED}">'
                 f'{kind}</text>'
                 f'<line x1="{left}" y1="{lane_y + 40}" x2="{left + plot_w}" y2="{lane_y + 40}" '
                 f'stroke="{RULE}"/>')
        for c in lanes[kind]:
            share = len(c["runs"]) / len(runs)
            x = left + plot_w * share
            body += (f'<circle cx="{x:.1f}" cy="{lane_y + 40}" r="9" '
                     f'fill="{ADOPTED if share >= ADOPT else MINORITY}"/>'
                     f'<text x="{x:.1f}" y="{lane_y + 24}" font-size="10.5" fill="{MUTED}" '
                     f'text-anchor="middle">{len(c["runs"])}/{len(runs)}</text>'
                     f'<text x="{x:.1f}" y="{lane_y + 62}" font-size="10.5" fill="{MUTED}" '
                     f'text-anchor="middle">{shorten(cluster_name(c), 26)}</text>')
    body += footer(40, top + len(KIND_ORDER) * row_h * 2 + 40,
                   "The lanes are not a guess about the sentences: they come from which analyst raised the "
                   "point, because the analysts are asked different questions. That distinction is the reason "
                   "a single threshold is too blunt — a thing to do that came back 3 of 7 times is a task you "
                   "may still want to do, while a statement of fact at 3 of 7 is a claim you should not lean "
                   "on. Same coordinate, different consequence, which is what the two axes show and a sorted "
                   "list of bars cannot.")
    return page(w, h, body, "Frequency against kind", "Claims placed by run share and by kind of statement")


# ---------------------------------------------------------------------------
# S — what a threshold would need


def view_s(rows, runs, subject="TPD"):
    items = items_for(rows, runs, subject)
    left, top = 40, 116
    w, h = 960, top + len(items) * 96 + 260
    body = header(40, 46, "S", "How many runs the rule really needs",
                  "each point's share, its interval now, and what more passes would prove")
    y = top
    for c in items:
        k, n = len(c["runs"]), len(runs)
        share = k / n
        _, lo, hi = wilson(k, n)
        need = runs_needed(share)
        body += (f'<text x="{left}" y="{y + 6}" font-size="12.5" font-weight="600" fill="{INK}">'
                 f'{cluster_name(c)}</text>'
                 f'<text x="{left}" y="{y + 26}" font-size="11.5" fill="{MUTED}">'
                 f"{k} of {n} runs · 95% range {int(lo * 100)}–{int(hi * 100)}%</text>")
        if lo >= ADOPT:
            verdict, colour = ("Already clears the bar: even at the pessimistic end of that range, this "
                               "point is made by more than half the runs. Nothing further is needed.",
                               ADOPTED)
        elif need is None:
            verdict, colour = (f"No number of further runs clears the bar: if the true rate is this point's "
                               f"{int(share * 100)}%, more runs only make it more certain that it is a "
                               f"minority view.", "#a33b3b")
        else:
            verdict, colour = (f"At this same rate, about {need} passes of the same bundle would be needed "
                               f"before the interval clears half with 95% confidence.", ADOPTED)
        body += f'<text x="{left}" y="{y + 46}" font-size="11.5" fill="{colour}">{verdict}</text>'
        body += (f'<line x1="{left}" y1="{y + 66}" x2="{w - 40}" y2="{y + 66}" stroke="{RULE}"/>')
        y += 96
    body += footer(40, y + 24,
                   "The arithmetic assumes the rate observed so far is the true rate, which seven runs cannot "
                   "establish — the honest reading is the order of magnitude, not the figure. The uncomfortable "
                   "part is the direction: more runs do not rescue a point sitting below half, they confirm "
                   "that it sits below half. So a threshold decides when to stop asking as much as what to "
                   "show, and repeat passes should be recorded as samples of the same bundle rather than as "
                   "independent inspections.")
    return page(w, h, body, "Sample need", "What each claim's share implies about the number of runs required")


# ---------------------------------------------------------------------------
# T — the tile a slide would carry


def view_t(rows, runs, subject="TPD"):
    items = items_for(rows, runs, subject)
    kept = [c for c in items if len(c["runs"]) / len(runs) >= ADOPT]
    dropped = [c for c in items if len(c["runs"]) / len(runs) < ADOPT]
    left, top = 40, 110
    w, h = 960, 400
    body = header(40, 46, "T", f"{subject}: the advice, and how firm it is",
                  "one tile for the slide, with the counts it rests on inside it")
    body += (f'<rect x="{left}" y="{top - 30}" width="{w - 80}" height="{46 + len(kept) * 58 + 92}" '
             f'rx="8" fill="{PANEL}"/>')
    y = top
    for c in kept:
        body += (f'<rect x="{left + 18}" y="{y - 16}" width="86" height="24" rx="12" fill="{ADOPTED}"/>'
                 f'<text x="{left + 61}" y="{y}" font-size="12" fill="#ffffff" text-anchor="middle">'
                 f'{len(c["runs"])} of {len(runs)}</text>'
                 f'<text x="{left + 122}" y="{y}" font-size="14" fill="{INK}">{cluster_name(c)}</text>')
        y += 58
    body += (f'<text x="{left + 18}" y="{y + 8}" font-size="11.5" fill="{MUTED}">'
             f"threshold half the runs · "
             + (f"{len(dropped)} point below it, on the record" if dropped else "nothing below it")
             + f" · {len(runs)} runs of one bundle</text>")
    body += footer(40, y + 62,
                   "Everything a reader needs to judge the advice is inside the tile: the claim, how many runs "
                   "produced it, the rule that decided it, and how much was left out. This is the version that "
                   "fits a slide without a second panel, at the cost of the detail — it cannot show that the "
                   "two points above came from different analysts, or that the figures inside a sentence are "
                   "unevenly supported. Use it as the summary with one of the other views behind a disclosure.")
    return page(w, h, body, "Answer tile", "Compact slide tile: adopted claims with run counts and the rule")


VIEWS = (("K", view_k), ("L", view_l), ("M", view_m), ("N", view_n), ("O", view_o),
         ("P", view_p), ("Q", view_q), ("R", view_r), ("S", view_s), ("T", view_t))

TITLES = {
    "K": ("Count squares, not bar length", "One square per run per point, with the half mark drawn in."),
    "L": ("What the clustering consumed", "Sentences to wordings to points to adopted points, with every merge counted."),
    "M": ("Support inside the sentence", "How many runs asserted each part of the adopted claim."),
    "N": ("Who raises it", "Claim by analyst, so a point only one question ever asks is visible."),
    "O": ("Why those are one point", "Merged wordings with shared words greyed and differences in ink."),
    "P": ("When the answer settled", "What the rule would have adopted after two runs, three, four …"),
    "Q": ("Is that count evidence", "Exact chance of each count if the model repeated the point half the time."),
    "R": ("How often versus what kind", "Frequency against kind of statement — a fact, a caution, or a task."),
    "S": ("What the rule needs", "Runs required before a share clears half with confidence."),
    "T": ("The tile for the slide", "The compact summary: claims, counts, the rule, and what was left out."),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = load_rows()
    runs = runs_of(rows)
    made = []
    for letter, builder in VIEWS:
        name = f"{letter}-claim-variation.svg"
        (OUT / name).write_text(builder(rows, runs, "TPD"), encoding="utf-8")
        made.append((letter, name))
    cards = "".join(
        f'<a class="card" href="{name}"><h3>{letter} · {TITLES[letter][0]}</h3>'
        f'<img src="{name}" alt="{TITLES[letter][0]}"><p>{TITLES[letter][1]}</p></a>'
        for letter, name in made)
    (OUT / "index.html").write_text(f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Ten more ways to count the advice</title>
<style>
body{{font:15px/1.5 Helvetica,Arial,sans-serif;color:#1b2430;background:#f6f8fa;margin:0;padding:34px}}
h1{{font-size:23px;margin:0 0 6px}}p.lede{{color:#6b7889;margin:0 0 26px;max-width:80ch}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(470px,1fr));gap:22px}}
.card{{background:#fff;border:1px solid #d8dfe7;border-radius:8px;padding:16px;text-decoration:none;color:inherit}}
.card:hover{{border-color:#8fa0b4}}.card h3{{margin:0 0 10px;font-size:15px}}
.card img{{width:100%;height:auto;border:1px solid #eef2f6;border-radius:4px}}
.card p{{margin:10px 0 0;font-size:12.5px;color:#6b7889}}
</style></head><body>
<h1>Ten more ways to count what the model said about TPD</h1>
<p class="lede">Second batch, different encodings: squares, funnels, sentence-level support,
attribution, chance and sample size. Same {len(rows)} recorded judgements from runs
{', '.join(str(r) for r in runs)}.</p>
<div class="grid">{cards}</div></body></html>""", encoding="utf-8")
    print(f"wrote {len(made)} variations to {OUT}")


if __name__ == "__main__":
    main()
