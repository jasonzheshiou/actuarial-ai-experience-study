"""
mockups_advice_tab.py — the advice tab: compact counts, a threshold that hides, and a second tab.

Batch K showed a square per run, which stops working the moment there are fifty runs to draw.
This batch answers the three separate questions bundled inside "just show 7/7 or 3/7 and hide
the rest":

* **how to write a count** when N is unknown in advance (a chip, plus a bar that stays the same
  width whatever N is, so rows align and shares stay comparable);
* **where the sub-threshold points go** (an Everything tab, with the important caveat that the
  Advice tab still has to say something was left out, or the reader cannot tell "nothing else
  was raised" from "the rest was hidden");
* **whether half the runs is the right test** at all, which depends entirely on how many runs
  there are — at seven runs 4 of 7 is not distinguishable from a coin, so the mock-ups show a
  raw-share rule next to a confidence rule.

Anything marked SIMULATED is invented for layout purposes: the repository has seven runs, not
one hundred, and a mock-up that pretends otherwise would be exactly the kind of number this
project is supposed to refuse to invent.

    .venv/bin/python scripts/mockups_advice_tab.py
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mockups_claim_frequency import (  # noqa: E402
    ADOPT, ADOPTED, MINORITY, cluster_name, clusters_for, load_rows, representative, runs_of,
    shorten, tidy)
from mockups_claim_variations_b import kind_of  # noqa: E402
from mockups_recommendation_distribution import (  # noqa: E402
    INK, MUTED, PALE, RULE, footer, header, page, wilson)

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "docs" / "mockups" / "advice-tab"
NOTE = "SIMULATED — layout test, not recorded advice"


# ---------------------------------------------------------------------------
# the recorded seven, and an invented hundred for layout purposes only


def real_claims(rows, runs, subject="TPD"):
    out = []
    for c in sorted(clusters_for(rows, subject).values(), key=lambda c: -len(c["runs"])):
        out.append({"name": cluster_name(c), "hits": len(c["runs"]), "runs": len(runs),
                    "wordings": len(set(c["texts"])), "analysts": ", ".join(sorted(c["analysts"])),
                    "kind": kind_of(c), "quote": tidy(representative(c), 78)})
    return out


def simulated_claims(n_runs: int = 100, seed: int = 20261109):
    """A plausible hundred-run spread so the layout can be tested at scale. Invented."""
    rng = random.Random(seed)
    plan = [
        ("TPD drifts up across 2015 to 2024", 0.96, 11, "explanation, priorities, questions", "fact"),
        ("the drift is a step between 2020 and 2021, not a slide", 0.87, 9, "limits, next_steps", "caution"),
        ("the overall A/E of about 1.0 hides the drift", 0.71, 6, "explanation", "fact"),
        ("check the step for a mix shift by Gender and Premium Type", 0.41, 5, "next_steps", "task"),
        ("the step coincides with the 2020/21 exposure change", 0.33, 4, "limits", "caution"),
        ("re-run with the 2021 cohort excluded", 0.28, 7, "next_steps", "task"),
        ("the drift is accelerating in the last three years", 0.19, 5, "explanation", "fact"),
        ("pricing should hold TPD flat until the mix check is done", 0.12, 6, "next_steps", "task"),
        ("Mental Health mix may explain part of the step", 0.07, 3, "questions", "caution"),
        ("the window may be too short for a drift of this kind", 0.04, 2, "limits", "caution"),
    ]
    return [{"name": name, "hits": max(1, int(round(n_runs * rate))), "runs": n_runs,
             "wordings": words, "analysts": who, "kind": kind,
             "quote": "one of " + str(max(1, int(round(n_runs * rate)))) + " sentences to this effect"}
            for name, rate, words, who, kind in plan
            if (rng.random() or True)]


def chip(x, y, claim, runs_total, *, width=104, style="chip", confidence=False):
    """The count, in several shapes. Returns the svg for one row's count column."""
    share = claim["hits"] / claim["runs"]
    adopted = share >= ADOPT
    lower = wilson(claim["hits"], claim["runs"])[1]
    firm = lower >= ADOPT
    ok = firm if confidence else adopted
    if style == "chip":
        return (f'<rect x="{x}" y="{y - 15}" width="{width}" height="24" rx="12" '
                f'fill="{ADOPTED if ok else "#ffffff"}" '
                f'{"stroke=" + chr(34) + RULE + chr(34) if not ok else ""}/>'
                f'<text x="{x + width / 2:.0f}" y="{y + 2}" font-size="12" '
                f'fill="{"#ffffff" if ok else MUTED}" text-anchor="middle">'
                f"{claim['hits']} / {claim['runs']}</text>")
    if style == "bar":
        return (f'<rect x="{x}" y="{y - 11}" width="120" height="16" rx="3" fill="#e9eef3"/>'
                f'<rect x="{x}" y="{y - 11}" width="{120 * share:.1f}" height="16" rx="3" '
                f'fill="{ADOPTED if ok else MINORITY}"/>'
                f'<text x="{x + 130}" y="{y + 2}" font-size="11.5" fill="{INK if ok else MUTED}">'
                f"{claim['hits']} / {claim['runs']} · {int(share * 100)}%</text>")
    if style == "percent":
        return (f'<text x="{x}" y="{y + 2}" font-size="14" font-weight="600" '
                f'fill="{INK if ok else MUTED}">{int(share * 100)}%</text>'
                f'<text x="{x + 52}" y="{y + 2}" font-size="11" fill="{PALE}">'
                f"of {claim['runs']} runs</text>")
    if style == "flag":
        upper = wilson(claim["hits"], claim["runs"])[2]
        if firm:
            word, colour = "firmly over half", ADOPTED
        elif upper <= ADOPT:
            word, colour = "firmly under half", "#a33b3b"
        else:
            word, colour = "cannot tell which side of half", "#b8761f"
        return (f'<text x="{x}" y="{y + 2}" font-size="12" fill="{INK if ok else MUTED}">'
                f"{claim['hits']} of {claim['runs']}</text>"
                f'<text x="{x + 96}" y="{y + 2}" font-size="11" fill="{colour}">{word}</text>')
    return ""


# ---------------------------------------------------------------------------
# 1 — how to write the count


def view_one(rows, runs):
    real = real_claims(rows, runs)
    fake = simulated_claims()
    left, top, row_h = 40, 118, 74
    w, h = 960, top + 4 * row_h + 250
    body = header(40, 46, "1", "Four ways to write a count that survives 100 runs",
                  "two sample sizes, one shape question — 3 of 7 against 71 of 100")
    body += (f'<text x="400" y="{top - 26}" font-size="11" font-weight="600" fill="{MUTED}">'
             f"7 recorded runs</text>"
             f'<text x="700" y="{top - 26}" font-size="11" font-weight="600" fill="#b8761f">'
             f"100 runs · simulated</text>")
    styles = [("chip", "pill", "shortest; compares at a glance, but a reader has to divide 3 by 7"),
              ("bar", "bar and label", "label carries the exact count, bar carries the share; comparable across rows"),
              ("percent", "percent only", "compares 3 of 7 with 71 of 100 cleanly, but throws away the sample size"),
              ("flag", "count and firmness", "says whether the count can carry the decision, not just what it was")]
    for i, (style, name, note) in enumerate(styles):
        y = top + i * row_h
        body += (f'<text x="{left}" y="{y + 4}" font-size="12.5" font-weight="600" fill="{INK}">'
                 f'{name}</text>'
                 f'<text x="{left}" y="{y + 22}" font-size="10.5" fill="{PALE}">{note}</text>')
        body += chip(400, y, real[2], len(runs), style=style)
        body += chip(700, y, fake[2], 100, style=style)
    body += footer(40, top + 4 * row_h + 26,
                   "Left column is the recorded seven runs; right column is " + NOTE.lower()
                   + " at a hundred runs, with invented rates so the shape can be judged at scale. The bar "
                   "version is the one that scales: a square per run needs a hundred squares, and a bare "
                   "percentage throws away the only number that says how much evidence sits behind it. The "
                   "fourth row is the one worth the ink: 3 of 7 cannot be told apart from a coin toss and 71 "
                   "of 100 can, and only the count-plus-firmness shape says so without making the reader do "
                   "the arithmetic.")
    return page(w, h, body, "Count shapes", "Four renderings of n of N at seven runs and a hundred")


# ---------------------------------------------------------------------------
# 2 — the advice tab itself, on the real data


def tab_bar(x, y, labels, active):
    out = ""
    for i, label in enumerate(labels):
        box_x = x + i * 168
        is_active = i == active
        out += (f'<rect x="{box_x}" y="{y - 26}" width="164" height="30" rx="4" '
                f'fill="{PALETTE_ACTIVE if is_active else "#ffffff"}" stroke="{RULE}"/>'
                f'<text x="{box_x + 82}" y="{y - 6}" font-size="12" '
                f'fill="{"#ffffff" if is_active else MUTED}" text-anchor="middle">{label}</text>')
    return out


PALETTE_ACTIVE = "#2f6f8f"


def view_two(rows, runs):
    claims = real_claims(rows, runs)
    shown = [c for c in claims if c["hits"] / c["runs"] >= ADOPT]
    hidden = [c for c in claims if c["hits"] / c["runs"] < ADOPT]
    left, top, row_h = 40, 152, 66
    w, h = 960, top + len(shown) * row_h + 250
    body = header(40, 46, "2", "Advice — what came back in at least half the runs",
                  f"threshold ≥ {int(ADOPT * 100)}% of {len(runs)} runs, which means ≥ "
                  f"{-(-len(runs) // 2)} of them")
    body += tab_bar(left, top - 44, ["Advice", "Everything", "Run log"], 0)
    y = top
    for c in shown:
        body += (f'<text x="{left}" y="{y + 6}" font-size="13.5" fill="{INK}">{c["name"]}</text>'
                 f'<text x="{left}" y="{y + 24}" font-size="10.5" fill="{PALE}">'
                 f'{c["kind"]} · {c["analysts"]} · “{c["quote"]}”</text>'
                 f'{chip(700, y + 6, c, len(runs), style="bar")}'
                 f'<line x1="{left}" y1="{y + 40}" x2="{w - 40}" y2="{y + 40}" stroke="{RULE}"/>')
        y += row_h
    body += (f'<text x="{left}" y="{y + 16}" font-size="11.5" fill="{MUTED}">'
             f'{len(hidden)} point raised by fewer than half the runs is not shown here — '
             f"Everything tab</text>")
    body += footer(40, y + 52,
                   "This is what you asked for: the advice tab carries only what crossed the line, and the "
                   "rest is on the second tab. The one line above the caption is the part I would not drop. "
                   "Without it the tab is silent about its own cut, and a reader cannot tell “only two points "
                   "were ever raised” from “the rest was hidden by a rule” — those two states look identical "
                   "and mean opposite things. The line is not a disclosure of the content, just of its "
                   "existence and count.")
    return page(w, h, body, "Advice tab", "The adopted advice with count bars and a pointer to the rest")


# ---------------------------------------------------------------------------
# 3 — the same tab at a hundred runs


def view_three(rows, runs):
    claims = simulated_claims()
    shown = [c for c in claims if c["hits"] / c["runs"] >= ADOPT]
    hidden = [c for c in claims if c["hits"] / c["runs"] < ADOPT]
    left, top, row_h = 40, 152, 58
    w, h = 960, top + len(shown) * row_h + 250
    body = header(40, 46, "3", "The same tab when there are 100 runs",
                  NOTE.lower())
    body += (f'<rect x="{w - 250}" y="40" width="210" height="26" rx="13" fill="#b8761f"/>'
             f'<text x="{w - 145}" y="57" font-size="11.5" fill="#ffffff" text-anchor="middle">'
             f"SIMULATED · not recorded</text>")
    body += tab_bar(left, top - 44, ["Advice", "Everything", "Run log"], 0)
    body += (f'<text x="{w - 40}" y="{top - 26}" font-size="11.5" fill="{MUTED}" text-anchor="end">'
             f"threshold ≥ 50% of 100 runs</text>")
    y = top
    for c in shown:
        body += (f'<text x="{left}" y="{y + 6}" font-size="13" fill="{INK}">{c["name"]}</text>'
                 f'<text x="{left}" y="{y + 22}" font-size="10.5" fill="{PALE}">'
                 f'{c["kind"]} · {c["analysts"]}</text>'
                 f'{chip(700, y + 4, c, 100, style="bar")}'
                 f'<line x1="{left}" y1="{y + 34}" x2="{w - 40}" y2="{y + 34}" stroke="{RULE}"/>')
        y += row_h
    body += (f'<text x="{left}" y="{y + 16}" font-size="11.5" fill="{MUTED}">'
             f'{len(hidden)} points below 50% · Everything tab</text>')
    body += footer(40, y + 52,
                   "Invented rates on purpose, because the repository has seven runs and a hundred-square "
                   "waffle cannot be tested on it. Two things change at this size and neither is about the "
                   "layout: the counts become firm enough that a half threshold means something, and the "
                   "below-half list becomes long enough that an Everything tab needs its own sorting and "
                   "filtering rather than a flat list. A point at 41 of 100 is a genuinely settled minority "
                   "view here, where the same share across seven runs would be noise.")
    return page(w, h, body, "Advice tab at scale", "Layout test at one hundred simulated runs")


# ---------------------------------------------------------------------------
# 4 — the everything tab


def view_four(rows, runs):
    claims = real_claims(rows, runs)
    left, top, row_h = 40, 152, 76
    w, h = 960, top + len(claims) * row_h + 250
    body = header(40, 46, "4", "Everything — every point ever recorded, shown or not",
                  "the same rows, plus the reason each one is or is not on the advice tab")
    body += tab_bar(left, top - 44, ["Advice", "Everything", "Run log"], 1)
    y = top
    for c in claims:
        share = c["hits"] / c["runs"]
        adopted = share >= ADOPT
        body += (f'<rect x="{left}" y="{y - 16}" width="10" height="10" rx="2" '
                 f'fill="{ADOPTED if adopted else MINORITY}"/>'
                 f'<text x="{left + 22}" y="{y - 6}" font-size="13" '
                 f'fill="{INK if adopted else MUTED}">{c["name"]}</text>'
                 f'<text x="{left + 22}" y="{y + 14}" font-size="10.5" fill="{PALE}">'
                 f'{c["kind"]} · {c["analysts"]} · {c["wordings"]} wordings · '
                 + ("shown on Advice" if adopted
                    else f"hidden: {c['hits']} of {c['runs']} is under "
                         f"{-(-c['runs'] // 2)}") + "</text>"
                 + chip(700, y - 4, c, len(runs), style="bar")
                 + f'<line x1="{left}" y1="{y + 34}" x2="{w - 40}" y2="{y + 34}" stroke="{RULE}"/>')
        y += row_h
    body += footer(40, y + 24,
                   "The second tab is not a longer list of the same thing, it is the audit view: each row "
                   "carries why it was cut, how many different sentences said it, and which analyst raised "
                   "it, so a reader can disagree with the threshold without leaving the screen. This is also "
                   "where a below-threshold point earns its place back: 3 of 7 is a thin claim as a "
                   "statement of fact and a perfectly reasonable task as an instruction, and the row that "
                   "says which it is, is the row that lets you make that call instead of the rule.")
    return page(w, h, body, "Everything tab", "All recorded claims with the reason each was shown or hidden")


# ---------------------------------------------------------------------------
# 5 — the everything tab at scale, with filters


def view_five(rows, runs):
    claims = simulated_claims()
    left, top, row_h = 40, 152, 46
    body = header(40, 46, "5", "Everything, at 100 runs, with filters", NOTE.lower())
    filters = ["all 10 points", "on Advice (3)", "below 50% (7)", "tasks (3)", "cautions (4)"]
    fx = left
    for i, label in enumerate(filters):
        width = 30 + len(label) * 6.4
        active = i == 2
        body += (f'<rect x="{fx}" y="{72}" width="{width:.0f}" height="24" rx="12" '
                 f'fill="{PALETTE_ACTIVE if active else "#ffffff"}" stroke="{RULE}"/>'
                 f'<text x="{fx + width / 2:.0f}" y="88" font-size="11" '
                 f'fill="{"#ffffff" if active else MUTED}" text-anchor="middle">{label}</text>')
        fx += width + 10
    body += tab_bar(left, top - 44, ["Advice", "Everything", "Run log"], 1)
    y = top + 26
    shown = [c for c in claims if c["hits"] / c["runs"] < ADOPT]
    for c in shown:
        body += (f'<text x="{left}" y="{y + 5}" font-size="12" fill="{MUTED}">{c["name"]}</text>'
                 f'<text x="{620}" y="{y + 5}" font-size="11" fill="{PALE}">{c["kind"]}</text>'
                 + chip(700, y + 4, c, 100, style="bar"))
        y += row_h
    w, h = 960, y + 250
    body += footer(40, y + 26,
                   "Filters are counts, not navigation, and they should stay that way: a reader needs to see "
                   "that seven of ten points fall below the line before deciding the line is in the wrong "
                   "place. Sort by support descending, because the interesting part of a below-half list is "
                   "the top of it — a point at 49% and one at 4% are both hidden by the same rule and should "
                   "not be presented as though they were equally marginal.")
    return page(w, h, body, "Everything at scale", "Below-threshold claims with filters and per-row counts")


# ---------------------------------------------------------------------------
# 6 — no second tab: an inline collapsed remainder


def view_six(rows, runs):
    claims = real_claims(rows, runs)
    shown = [c for c in claims if c["hits"] / c["runs"] >= ADOPT]
    hidden = [c for c in claims if c["hits"] / c["runs"] < ADOPT]
    left, top, row_h = 40, 118, 62
    w, h = 960, top + (len(shown) + 1) * row_h + 250
    body = header(40, 46, "6", "No tabs: the remainder collapsed in place",
                  "the alternative to a second tab, for when there is only one screen to spend")
    y = top
    for c in shown:
        body += (f'<text x="{left}" y="{y + 5}" font-size="13" fill="{INK}">{c["name"]}</text>'
                 + chip(700, y + 4, c, len(runs), style="bar")
                 + f'<line x1="{left}" y1="{y + 30}" x2="{w - 40}" y2="{y + 30}" stroke="{RULE}"/>')
        y += row_h
    body += (f'<rect x="{left}" y="{y - 12}" width="{w - 80}" height="34" rx="5" '
             f'fill="{PALETTE_ACTIVE}" fill-opacity="0.06" stroke="{RULE}"/>'
             f'<text x="{left + 14}" y="{y + 10}" font-size="12" fill="{INK}">'
             f"▸ {len(hidden)} more point raised by fewer than half the runs "
             f"({', '.join(shorten(c['name'], 28) for c in hidden)})</text>")
    y += row_h + 6
    body += footer(40, y + 20,
                   "If the LLM panel is one block on a long page rather than a screen of its own, a tab is "
                   "the wrong shape: the second tab would be a second scroll, and nothing is more reliably "
                   "skipped than a tab nobody clicked. Collapsing the remainder in place keeps the same "
                   "information architecture — hidden, counted, one click away — without pretending the "
                   "reader has tabs available. Same rule, same honesty, one fewer thing to navigate.")
    return page(w, h, body, "Collapsed remainder", "Adopted claims with the hidden remainder collapsed in place")


# ---------------------------------------------------------------------------
# 7 — two thresholds, side by side


def view_seven(rows, runs):
    claims = real_claims(rows, runs)
    left, top, row_h = 40, 120, 78
    w, h = 960, top + len(claims) * row_h + 250
    body = header(40, 46, "7", "Half the runs, or half the runs with confidence?",
                  "the same three points under two rules — they only differ when runs are few")
    col_a, col_b = 470, 730
    body += (f'<text x="{col_a + 90}" y="{top - 16}" font-size="11.5" font-weight="600" fill="{INK}" '
             f'text-anchor="middle">share ≥ 50%</text>'
             f'<text x="{col_b + 90}" y="{top - 16}" font-size="11.5" font-weight="600" fill="{INK}" '
             f'text-anchor="middle">true rate ≥ 50%, 95% sure</text>')
    y = top
    for c in claims:
        n_run, hits = len(runs), c["hits"]
        share = hits / n_run
        lower = wilson(hits, n_run)[1]
        raw, firm = share >= ADOPT, lower >= ADOPT
        body += (f'<text x="{left}" y="{y + 4}" font-size="12.5" fill="{INK}">'
                 f'{shorten(c["name"], 46)}</text>'
                 f'<text x="{left}" y="{y + 21}" font-size="10.5" fill="{PALE}">'
                 f"95% range {int(lower * 100)}–{int(wilson(hits, n_run)[2] * 100)}% of runs</text>")
        for x, ok, word in ((col_a, raw, "shown" if raw else "hidden"),
                            (col_b, firm, "shown" if firm else "hidden")):
            body += (f'<rect x="{x}" y="{y - 12}" width="180" height="26" rx="4" '
                     f'fill="{ADOPTED if ok else "#ffffff"}" stroke="{RULE}"/>'
                     f'<text x="{x + 90}" y="{y + 5}" font-size="11.5" '
                     f'fill="{"#ffffff" if ok else PALE}" text-anchor="middle">{word}</text>')
        y += row_h
    body += footer(40, y + 24,
                   "The middle row is the argument: 4 of 7 clears a half threshold, but the true rate could "
                   "plausibly be anywhere from about a quarter to nine tenths, so the second rule refuses to "
                   "call it a majority. At a hundred runs the two rules agree almost everywhere, which is why "
                   "the honest default is the plain share with the confidence rule offered as a switch — it "
                   "only bites while the sample is small, which is exactly when a plain majority is least "
                   "trustworthy and when a strict rule would hide nearly everything.")
    return page(w, h, body, "Two thresholds", "A raw share rule against a 95% confidence rule")


# ---------------------------------------------------------------------------
# 8 — what the tab labels count


def view_eight(rows, runs):
    claims = real_claims(rows, runs)
    shown = [c for c in claims if c["hits"] / c["runs"] >= ADOPT]
    hidden = [c for c in claims if c["hits"] / c["runs"] < ADOPT]
    left, top = 40, 150
    w, h = 960, 584
    body = header(40, 46, "8", "What the number in a tab title means",
                  "three plausible readings of “Advice (2)”, and only one of them is true")
    body += tab_bar(left, top - 30, [f"Advice ({len(shown)})", f"Everything ({len(claims)})",
                                     f"Run log ({len(runs)})"], 0)
    rows_text = [
        (f"Advice ({len(shown)})", f"{len(shown)} points, out of {len(claims)} recorded",
         "points, not runs — and the reader is told which"),
        (f"Everything ({len(claims)})", f"{len(claims)} points across {len(runs)} runs",
         "the same unit as the Advice tab, so the difference is the cut and nothing else"),
        (f"Run log ({len(runs)})", f"{len(runs)} runs of one bundle",
         "a different unit on purpose: this tab is about runs, and its number says so"),
    ]
    y = top + 40
    for label, reading, note in rows_text:
        body += (f'<text x="{left}" y="{y}" font-size="13" font-weight="600" fill="{INK}">'
                 f'{label}</text>'
                 f'<text x="{260}" y="{y}" font-size="12" fill="{MUTED}">{reading}</text>'
                 f'<text x="{620}" y="{y}" font-size="11" fill="{PALE}">{note}</text>')
        y += 44
    body += (f'<text x="{left}" y="{y + 24}" font-size="12" fill="#a33b3b">'
             f"Avoid a tab titled “Advice (7/7)”: it can be read as {len(shown)} adopted points, as a "
             f"7-of-7 claim, or as seven runs, and the three are different claims about the data.</text>")
    body += footer(40, y + 66,
                   "Worth ten seconds of design because the tabs are the only place the threshold's effect is "
                   f"legible: {len(shown)} of {len(claims)} points shown, {len(hidden)} hidden. If the two "
                   "counts use different units a reader cannot do that subtraction, and the tab becomes a "
                   "black box that happens to look tidy. Keep counts as counts, spell the unit once in the "
                   "tab strip, and never put a fraction in a title where a count belongs.")
    return page(w, h, body, "Tab labels", "The unit each tab count refers to, and the ambiguity to avoid")


# ---------------------------------------------------------------------------
# 9 — when nothing clears the bar


def view_nine(rows, runs):
    claims = [{"name": name, "hits": hits, "runs": 100, "kind": kind}
              for name, hits, kind in (("the drift is a step at 2020/21", 44, "caution"),
                                       ("TPD drifts up across the window", 38, "fact"),
                                       ("check the mix by Gender and Premium Type", 31, "task"),
                                       ("hold pricing flat pending the mix check", 12, "task"),
                                       ("the exposure basis may be mis-stated", 9, "caution"))]
    left, top = 40, 152
    w, h = 960, 566
    body = header(40, 46, "9", "When nothing clears the bar", NOTE.lower())
    body += (f'<rect x="{w - 250}" y="40" width="210" height="26" rx="13" fill="#b8761f"/>'
             f'<text x="{w - 145}" y="57" font-size="11.5" fill="#ffffff" text-anchor="middle">'
             f"SIMULATED · not recorded</text>")
    body += tab_bar(left, top - 44, ["Advice", "Everything", "Run log"], 0)
    y = top
    body += (f'<rect x="{left}" y="{y - 20}" width="{w - 80}" height="86" rx="6" '
             f'fill="#b8761f" fill-opacity="0.08" stroke="#b8761f"/>'
             f'<text x="{left + 16}" y="{y + 6}" font-size="13" font-weight="600" fill="#b8761f">'
             f"No point was raised by half of the 100 runs</text>"
             f'<text x="{left + 16}" y="{y + 26}" font-size="11.5" fill="{MUTED}">'
             f"The advice tab is not empty and this is not an error: the model gave five different answers "
             f"and none "
             f"of them repeated. Highest support was 44 of 100.</text>"
             f'<text x="{left + 16}" y="{y + 46}" font-size="11.5" fill="{INK}">'
             f"Lower the threshold, or read the Everything tab as the answer.</text>")
    y += 106
    for c in claims[:3]:
        body += (f'<text x="{left}" y="{y + 5}" font-size="12" fill="{MUTED}">{c["name"]}</text>'
                 + chip(700, y + 4, c, 100, style="bar"))
        y += 42
    body += footer(40, y + 30,
                   "The state a threshold creates and nobody designs for. An empty advice tab reads as “no "
                   "advice”, when the truth is the opposite: the model disagreed with itself a hundred times, "
                   "which is the strongest signal in the whole feature that this bundle needs a human rather "
                   "than a sentence. A fragmenting run set should surface loudly, and the fix is to show the "
                   "highest-supported points with their counts, not to leave the tab blank.")
    return page(w, h, body, "Nothing clears", "The empty advice tab when every point is a minority view")


# ---------------------------------------------------------------------------
# 10 — the one exception worth building in


def view_ten(rows, runs):
    claims = real_claims(rows, runs)
    tasks = [c for c in claims if c["kind"] == "task"]
    facts = [c for c in claims if c["kind"] != "task"]
    left, top = 40, 122
    w, h = 960, 520
    body = header(40, 46, "10", "The exception: a task is not a fact",
                  "a point below half the runs can still belong on the advice tab, if it is work")
    y = top
    body += (f'<text x="{left}" y="{y}" font-size="12" font-weight="600" fill="{INK}">'
             f"Facts and cautions — the threshold decides</text>")
    y += 26
    for c in facts:
        adopted = c["hits"] / c["runs"] >= ADOPT
        body += (f'<text x="{left + 16}" y="{y + 4}" font-size="12" '
                 f'fill="{INK if adopted else MUTED}">{c["name"]}</text>'
                 + chip(700, y + 3, c, len(runs), style="bar"))
        y += 40
    y += 26
    body += (f'<text x="{left}" y="{y}" font-size="12" font-weight="600" fill="{INK}">'
             f"Tasks — a below-threshold task is listed, labelled</text>")
    y += 26
    for c in tasks:
        adopted = c["hits"] / c["runs"] >= ADOPT
        body += (f'<text x="{left + 16}" y="{y + 4}" font-size="12" fill="{INK}">{c["name"]}</text>'
                 f'<text x="{620}" y="{y + 4}" font-size="11" fill="{PALE}">'
                 f"{'over the bar' if adopted else 'under the bar, still listed'}</text>"
                 + chip(700, y + 3, c, len(runs), style="bar"))
        y += 40
    body += footer(40, y + 30,
                   "The objection to hiding anything below half is not aesthetic, it is this: the frequency of "
                   "a statement and the value of an instruction are different quantities. A check that came "
                   "back in 3 of 7 runs is a weak claim about the data and a perfectly reasonable thing to "
                   "do — the mix check is cheap, and skipping it because of a vote is a worse error than "
                   "showing one extra line. So the rule worth building is a threshold for statements and a "
                   "listing rule for tasks, with the counts visible in both cases.")
    return page(w, h, body, "Task exception", "Below-threshold tasks kept on the advice tab, labelled")


VIEWS = (("1", view_one), ("2", view_two), ("3", view_three), ("4", view_four), ("5", view_five),
         ("6", view_six), ("7", view_seven), ("8", view_eight), ("9", view_nine), ("10", view_ten))

TITLES = {
    "1": ("Count shapes", "Four ways to write n of N, tested at seven runs and a hundred."),
    "2": ("Advice tab", "Adopted points with count bars and a line saying something was hidden."),
    "3": ("Advice tab at scale", "The same layout at a hundred simulated runs."),
    "4": ("Everything tab", "All points with the reason each was shown or hidden."),
    "5": ("Everything at scale", "Below-threshold points with filters, sorted by support."),
    "6": ("Collapsed instead of tabs", "The remainder folded in place for a single-screen panel."),
    "7": ("Two thresholds", "A raw half against a half-with-confidence rule."),
    "8": ("Tab label units", "What the number in a tab title actually counts."),
    "9": ("Nothing clears the bar", "The advice tab when every point is a minority view."),
    "10": ("Task exception", "Below-threshold instructions still listed, because work is not a fact."),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = load_rows()
    runs = runs_of(rows)
    made = []
    for letter, builder in VIEWS:
        name = f"{letter}-advice-tab.svg"
        (OUT / name).write_text(builder(rows, runs), encoding="utf-8")
        made.append((letter, name))
    cards = "".join(
        f'<a class="card" href="{name}"><h3>{letter} · {TITLES[letter][0]}</h3>'
        f'<img src="{name}" alt="{TITLES[letter][0]}"><p>{TITLES[letter][1]}</p></a>'
        for letter, name in made)
    (OUT / "index.html").write_text(f"""<!doctype html>
<html><head><meta charset="utf-8"><title>The advice tab</title>
<style>
body{{font:15px/1.5 Helvetica,Arial,sans-serif;color:#1b2430;background:#f6f8fa;margin:0;padding:34px}}
h1{{font-size:23px;margin:0 0 6px}}p.lede{{color:#6b7889;margin:0 0 26px;max-width:80ch}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(470px,1fr));gap:22px}}
.card{{background:#fff;border:1px solid #d8dfe7;border-radius:8px;padding:16px;text-decoration:none;color:inherit}}
.card:hover{{border-color:#8fa0b4}}.card h3{{margin:0 0 10px;font-size:15px}}
.card img{{width:100%;height:auto;border:1px solid #eef2f6;border-radius:4px}}
.card p{{margin:10px 0 0;font-size:12.5px;color:#6b7889}}
</style></head><body>
<h1>Compact counts, a hiding threshold, and a second tab</h1>
<p class="lede">Ten mock-ups for the advice tab: how to write the count when the number of runs is
not known in advance, where sub-threshold points go, and what a half threshold cannot decide.
Tiles marked SIMULATED use invented run counts purely to test the layout; the recorded
repository holds {len(runs)} runs.</p>
<div class="grid">{cards}</div></body></html>""", encoding="utf-8")
    print(f"wrote {len(made)} mock-ups to {OUT}")


if __name__ == "__main__":
    main()
