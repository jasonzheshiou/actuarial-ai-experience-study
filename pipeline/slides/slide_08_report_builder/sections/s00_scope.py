"""s00_scope.py — what was analysed, and the three caveats that frame everything after."""

from pipeline.helpers._measure import FACTOR_NONE

SECTION_ID = "scope"
TITLE = "Scope and basis"
REQUIRES = "none"
ORDER = 0


def build(ctx) -> str:
    view = ctx.view
    split = ("the whole book without a factor split"
             if view.get("factor") == FACTOR_NONE else f"split by **{view['factor']}**")
    return "\n".join([
        "# Experience investigation — A/E review",
        "",
        f"**Prepared** {ctx.generated}",
        "",
        f"**Experience lines**: {view.get('measure')}  ",
        f"**Presentation**: {split}  ",
        f"**Study window**: {view.get('window')}  ",
        f"**Confidence level**: {view.get('confidence')} · "
        f"**Numerator basis**: {view.get('numerator_basis')} · "
        f"**Rate basis**: {view.get('rate_scale')}  ",
        f"**Bundle**: `{view.get('fingerprint')}`",
        "",
        "## Purpose and basis",
        "",
        "- **What this report is for** — compare the book's actual experience with the "
        "pricing assumptions over the study window above, so the reviewer can decide "
        "which assumptions still stand and which warrant a re-rate. The charts carry "
        "the figures; the text carries the direction and what it means.",
        "- **Who it is for** — the pricing and experience-study actuary and anyone "
        "acting on their review. It is an internal experience investigation, not a "
        "statutory statement or an audit opinion.",
        "- **What is in scope** — actual-versus-expected claim incidence for the "
        "benefit lines above and the termination pattern of disabled claims. It is "
        "not a valuation, a re-pricing, or a profit test.",
        "- **What it was built from** — the aggregate fact sheet calculated from this "
        "bundle's own data and assumption tables; no policy- or claim-level detail "
        "appears anywhere in it, and reviewer-curated insights are labelled where "
        "they are used.",
        "",
        "## Read this first",
        "",
        "- Expected is priced cell by cell from the bundle's own assumption tables, so a "
        "line can genuinely sit off 1.000; it is not scaled to the claim targets here.",
        "- The four incidence lines are per policy person-years. The IP termination line is "
        "per disabled claim-year: its A/E is comparable with theirs, its rates are not.",
        "- Termination has no assumed basis in this bundle, so lapse is described and "
        "never compared to an assumption.",
        "- Narrowing the study window re-prices exposure over the selected years only, so "
        "a narrowed figure will not equal the bundle's published report summed over the "
        "same years.",
    ])
