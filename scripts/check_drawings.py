"""
Measure every text element in a drawing with real font metrics and report overflow.

Every drawing under docs/modules is a deliverable, and a caption that runs past the canvas
is the failure mode this family of drawings keeps hitting. Estimating character widths by
eye (or by a fixed fraction of the font size) both misses real overflow and invents false
alarms, so this loads the actual font and asks it. ``.venv/bin/python
scripts/check_drawings.py docs/modules/*.svg`` — exit status 1 if anything spills out.
"""
import re, sys, xml.etree.ElementTree as ET
from PIL import ImageFont

FONTS = {("normal", False): "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         ("normal", True): "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         ("italic", False): "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
         ("italic", True): "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"}
_cache = {}


def font(size, italic=False, bold=False):
    key = (round(size * 4), italic, bold)
    if key not in _cache:
        _cache[key] = ImageFont.truetype(FONTS[(("italic" if italic else "normal"), bold)],
                                         size=int(round(size)))
    return _cache[key]


def measure(path):
    src = open(path).read()
    root = ET.fromstring(src)
    style = dict(re.findall(r"\.(\w+)\s*\{([^}]*)\}", src))
    def props(cls):
        body = style.get(cls, "")
        size = float(re.search(r"font-size:([\d.]+)px", body).group(1)) if re.search(
            r"font-size:([\d.]+)px", body) else 12.5
        italic = "italic" in body
        bold = "bold" in body
        return size, italic, bold
    canvas_w = float(re.search(r'width="(\d+)', src).group(1))
    canvas_h = float(re.search(r'height="(\d+)', src).group(1))
    worst, over = [], []
    for el in root.iter():
        if not el.tag.endswith("text"):
            continue
        cls = (el.get("class") or "").split()[0] if el.get("class") else ""
        size, italic, bold = props(cls)
        if el.get("font-size"):
            size = float(re.sub(r"[a-z]", "", el.get("font-size")))
        text = " ".join("".join(el.itertext()).split())
        right = float(el.get("x")) + font(size, italic, bold).getlength(text)
        worst.append((right, cls, len(text), text))
        if right > canvas_w:
            over.append((round(right), cls, text))
    worst.sort(reverse=True)
    print(f"{path}: canvas {canvas_w:.0f}x{canvas_h:.0f} · {len(worst)} text elements")
    for right, cls, n, text in worst[:4]:
        print(f"   right={right:7.1f} [{cls}] {text[:78]}")
    if over:
        print(f"   OVERFLOW {len(over)}:")
        for right, cls, text in over:
            print(f"     {right} [{cls}] {text[:90]}")
    else:
        print("   overflow: none")
    return not over


if len(sys.argv) < 2:
    import glob
    sys.argv += sorted(glob.glob("docs/modules/*.svg"))
ok = all([measure(p) for p in sys.argv[1:]])
sys.exit(0 if ok else 1)
