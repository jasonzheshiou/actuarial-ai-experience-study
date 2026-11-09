"""s05_charts.py — the pictures, as files the document actually carries.

A report used to describe charts it could not show: "A/E by year is shown on screen".
The figure plane publishes each chart as an SVG with an id, so this section can point at
the picture instead of talking about it. The paths are relative — ``figures/<name>.svg`` —
which is why the download offers a zip as well as a bare markdown file: a lone ``.md``
copied somewhere else points at pictures that did not travel with it.

Empty is a real answer here. If nothing could be drawn there is no decorative placeholder;
the section says what was missing.
"""

SECTION_ID = "charts"
TITLE = "Charts (A/E paths and factor cuts)"
REQUIRES = "stats"
ORDER = 5


def build(ctx) -> str:
    figures = list(getattr(ctx, "figures", None) or [])
    lines = ["## Charts", ""]
    if not figures:
        lines.append("_No charts were published for this view. The figure plane draws them "
                     "from the same A/E frames as the screens; if the frames are empty "
                     "(no claims priced for the selected scope) there is nothing to plot._")
        return "\n".join(lines)

    lines.append(f"_{len(figures)} chart(s), drawn from the same scored frames the screens "
                 f"show. Each is a file next to this document under `figures/`._")
    for figure in figures:
        lines += ["", figure.markdown(), ""]
        meta = ", ".join(f"{key} `{value}`" for key, value in (figure.meta or {}).items())
        lines.append(f"*{figure.title} — figure id `{figure.id}`"
                     + (f"; {meta}" if meta else "") + ".*")
    lines += ["", "_Charts show A/E, not claim counts. A thin bar or a steep year is not "
                  "automatically important: check the exposure behind it in the tables "
                  "above or below._"]
    return "\n".join(lines)
