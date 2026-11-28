"""s03_data.py — the data section: where the numbers come from, stated by the chassis.

Model-written prose must never describe the data it was handed — it only ever sees the
fact sheet, so it could only describe the fact sheet. This section is written from the
context itself: identity, contents, and the limits of what the bundle's data can say.
"""

SECTION_ID = "data"
TITLE = "Data"
REQUIRES = "none"
ORDER = 3


def build(ctx) -> str:
    view = ctx.view
    lines = [
        "## Data",
        "",
        "- **Source and identity** — one closed bundle "
        f"`{view.get('fingerprint')}`, its contents hashed `{ctx.data_sha or 'unhashed'}`. "
        "The reviewer's knowledge base is bound to that same hash, so this document and "
        "the curation behind it describe the same bytes and nothing else. Study window: "
        f"{view.get('window')}; experience lines: {view.get('measure')}.",
        "- **What it contains** — annual actual claim counts by benefit, the exposure "
        "they ran against (per policy person-year; the IP termination line per disabled "
        "claim-year), and expected claims re-priced cell by cell from this bundle's own "
        "assumption tables. Where a factor cut is selected, the same three series "
        "recomputed per level of that factor.",
        "- **What it holds at report level only** — policy- and claim-level detail never "
        "leaves the calculation layer: it is not in the charts, not in the fact sheet "
        f"given to the language model (that is {ctx.ledger.facts} aggregate calculated "
        "lines), and not in this document. Every figure quoted anywhere here is an "
        "aggregate.",
        "- **Data quality measured alongside** — years under the 30 policy-year cohort "
        "floor are excluded from shape and trend tests wherever enough years remain; "
        "exposure whose attained age or occupation fell outside the pricing tables is "
        "measured by the coverage check at pricing time; and no line is claimed as "
        "tested unless its claim count carries the credibility the methodology states.",
    ]
    return "\n".join(lines)
