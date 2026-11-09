"""
score_screen.py — how accurate and how precise the statistical screen is, measured.

    python -m evaluation.score_screen                      # every bundle under data/
    python -m evaluation.score_screen --bundle data/xyz --explain
    python -m evaluation.score_screen --bundles ../corpus --out evaluation/results/run.json

``--explain`` prints the arena-style side-by-side: what was planted, what the screen
claimed, and for each disagreement the reason (wrong shape, wrong window, nothing on that
line). That table is the deliverable; the aggregate numbers only tell you whether the
reasons are worth reading.

The screen is run exactly as the app runs it — same transforms, same detectors, same
default view — because a score earned by a slightly different arrangement is worth
nothing. Transforms cost about fifteen seconds a bundle; twenty bundles is a coffee.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import List, Sequence, Tuple

from evaluation._claims import claims_from_findings
from evaluation._score import BundleScore, aggregate, score
from evaluation._store import build_store, context, years
from evaluation._truth import BundleTruth, discover, load_bundle

def _columns(bundles: Sequence[BundleScore]) -> Sequence[Tuple[str, int, str]]:
    """The bundle column only as wide as the widest name, so the table never smears."""
    width = max([len(result.bundle) for result in bundles] or [34]) + 2
    return (
        ("bundle", width, "left"), ("truth", 5, "right"), ("strict", 6, "right"),
        ("loose", 6, "right"), ("claims", 6, "right"), ("prec", 6, "right"),
        ("FP/claim", 8, "right"), ("dupe", 5, "right"), ("clean-line", 10, "right"),
    )


def _row(values: Sequence, columns: Sequence[Tuple[str, int, str]]) -> str:
    out = []
    for (name, width, align), value in zip(columns, values):
        text = str(value)
        out.append(text.ljust(width) if align == "left" else text.rjust(width))
    return "  ".join(out).rstrip()


def score_one(bundle: Path, scope: str, factor: str, include_info: bool) -> BundleScore:
    """One bundle: read truth, run the screen as the app runs it, match the two."""
    from pipeline.insights.stats import run_all

    truth: BundleTruth = load_bundle(bundle)
    if not truth.usable:
        return BundleScore(bundle=bundle.name, truth=truth)
    store = build_store(bundle)
    report = run_all(context(store, scope=scope, factor=factor))
    claims, non_claims = claims_from_findings(
        report.findings, years(store), include_info=include_info)
    result = score(truth, claims, non_claims)
    result.scenario = truth.scenario
    result.fingerprint = truth.fingerprint
    return result


def dump_claims(scores: Sequence[BundleScore], path: Path) -> int:
    """
    One CSV row per claim, with whether it was right — so gates can be chosen by measurement.

    A materiality threshold written down from intuition is the same kind of assumption the
    dispersion and calibration steps removed. This makes the question answerable instead: plot
    claim size against whether it hit, per detector, and read off where the two separate. Cost
    is nothing, because the runs are already done by the time this is called.
    """
    import csv

    written = 0
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["bundle", "scenario", "line", "detector", "shape", "window",
                         "direction", "severity", "effect", "excess_claims", "p_value",
                         "credited", "strict", "right_dates", "planted_shape", "reason"])
        for result in scores:
            if not result.usable:
                continue
            by_identity = {}
            for match in result.matches:
                by_identity[id(match.claim)] = (True, match.strict, match.tight,
                                                match.unit.shape, "")
            for claim, reason in result.unmatched:
                by_identity[id(claim)] = (False, False, False, "", reason)
            for claim in result.claims:
                credited, strict, tight, planted, reason = by_identity.get(
                    id(claim), (False, False, False, "", "no overlap with any control"))
                writer.writerow([
                    result.bundle, result.scenario, claim.line, claim.detector, claim.shape,
                    claim.window, claim.direction, claim.severity,
                    f"{claim.effect:.4f}",
                    "" if claim.excess_claims is None else f"{claim.excess_claims:.1f}",
                    "" if claim.p_value is None else f"{claim.p_value:.6f}",
                    int(credited), int(strict), int(tight), planted, reason,
                ])
                written += 1
    return written


def main(argv: Sequence[str] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bundles", default="data",
                        help="directory to scan for bundles carrying an answer key")
    parser.add_argument("--bundle", action="append", default=[],
                        help="score this bundle (repeatable); skips the scan")
    parser.add_argument("--scope", default="All", help="experience line under test (default All)")
    parser.add_argument("--factor", default="No factor", help="factor cut (default none)")
    parser.add_argument("--include-info", action="store_true",
                        help="count info-severity findings as claims too")
    parser.add_argument("--explain", action="store_true",
                        help="print planted controls against claims, with reasons")
    parser.add_argument("--out", default="", help="write the full result here as JSON")
    parser.add_argument("--dump-claims", default="",
                        help="write one CSV row per claim, with whether it hit, here")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    bundles: List[Path] = [Path(p) for p in args.bundle] or discover(args.bundles)
    if not bundles:
        print(f"No scorable bundle found under {args.bundles} — a bundle needs "
              "scenario_notes.json or screen_truth.json.", file=sys.stderr)
        return 2

    scores: List[BundleScore] = []
    for bundle in bundles:
        started = time.perf_counter()
        scores.append(score_one(bundle, args.scope, args.factor, args.include_info))
        if not args.quiet:
            print(f"  scored {bundle.name} in {time.perf_counter() - started:.0f}s",
                  file=sys.stderr)

    print(f"\nScreen scoring — view: {args.scope} / {args.factor}"
          f"{', info findings counted as claims' if args.include_info else ''}")
    columns = _columns(scores)
    print(_row([name.upper() for name, _, _ in columns], columns))
    for result in scores:
        if not result.usable:
            print(_row([result.bundle, "—", "", "", "", "", "", "",
                        f"not scored: {result.unusable_reason()}"], columns))
            continue
        print(_row([result.bundle, result.units, f"{result.strict_units}/{result.units}",
                    f"{result.loose_units}/{result.units}", result.claim_count,
                    f"{result.precision:.0%}", f"{result.fp_per_claim:.0%}",
                    result.duplicates, result.clean_line_claims], columns))

    if args.dump_claims:
        rows = dump_claims(scores, Path(args.dump_claims))
        print(f"wrote {rows} claim rows to {args.dump_claims}", file=sys.stderr)

    summary = aggregate(scores)
    print(f"\n{summary['strict_hits']}/{summary['truth_units']} controls found strictly "
          f"({summary['strict_recall']:.1%}), {summary['loose_hits']} loosely "
          f"({summary['loose_recall']:.1%}); {summary['claims']} claims at "
          f"{summary['precision']:.1%} precision ({summary['fp_per_claim']:.1%} false), "
          f"{summary['claims_per_bundle']} claims per bundle.")
    print(f"Counting only claims in the planted vocabulary: {summary['shape_claims']} claims "
          f"at {summary['shape_precision']:.1%} precision.")
    print(f"Duplicates {summary['duplicates']} · off-vocabulary {summary['off_vocabulary_claims']}"
          f" · on clean lines {summary['clean_line_claims']}"
          f" ({summary['clean_lines']} clean lines, {summary['clean_line_claims_per_line']}"
          f" claims each) · right dates "
          f"{summary['right_dates']}/{summary['strict_hits']}")

    if summary["by_shape"]:
        print("\nBy planted shape        planted  found  wrong shape  missed")
        for shape, row in summary["by_shape"].items():
            missed = row["planted"] - row["strict"] - row["loose"]
            print(f"{shape:<20} {row['planted']:>7} {row['strict']:>6} "
                  f"{row['loose']:>13} {missed:>7}")

    if args.explain:
        for result in scores:
            if not result.usable:
                continue
            print(f"\n── {result.bundle} " + "─" * max(0, 60 - len(result.bundle)))
            print("   planted:")
            reasons = {id(unit): why for unit, why in result.misses}
            for unit in result.truth.units:
                hit = next((m for m in result.matches if m.unit is unit and m.strict), None)
                if hit:
                    dates = "" if hit.tight else "   (window wider than planted)"
                    print(f"     ✓ {unit.describe()}   ← {hit.claim.detector}{dates}")
                else:
                    print(f"     ✗ {unit.describe()} — {reasons.get(id(unit), 'not claimed')}")
            print(f"   claimed but not credited ({len(result.unmatched)}):")
            for claim, why in result.unmatched:
                print(f"     · {claim.describe()} — {why}")
            if result.truth.unparsed:
                print("   answer key lines the scorer could not read:")
                for note in result.truth.unparsed:
                    print(f"     ! {note}")

    if args.out:
        payload = {"aggregate": summary,
                   "view": {"scope": args.scope, "factor": args.factor,
                            "include_info": args.include_info},
                   "bundles": [result.to_dict() for result in scores]}
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        print(f"\nwrote {out_path}")

    return 0 if summary["scored"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
