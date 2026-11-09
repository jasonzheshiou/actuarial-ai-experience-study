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
