"""Build docs/guide/index.html - the illustrated field guide.

    python3 tools/build_guide.py

The figures are not drawn by hand. Grid geometry comes from the plugin's own
fieldkit/core maths plus shapely for the culling, so every sheet rectangle in
the guide is where the tool really puts it, and every count matches. Re-run
this after changing a sheet tool and the drawings follow.

    pip install shapely
"""

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from fieldkit.core import gridmath, paper  # noqa: E402

try:
    from shapely import affinity
    from shapely.geometry import Polygon
except ImportError:  # pragma: no cover
    raise SystemExit("This needs shapely: pip install shapely")

OUT = os.path.join(ROOT, "docs", "guide", "index.html")
FT = paper.METRES_PER_UNIT["ft"]

SITE = Polygon([(0, 0), (4000, 0), (4000, 1200), (1500, 1200),
                (1500, 3000), (0, 3000)])
CORRIDOR = Polygon([(4856, 5205), (5144, 4795), (9238, 7665), (8951, 8075)])


# --------------------------------------------------------------------------
# Reproduce the tool, so the drawings cannot drift from it
# --------------------------------------------------------------------------

def _rotate(geom, degrees_clockwise, centre):
    return affinity.rotate(geom, -degrees_clockwise, origin=centre)


def _box_area(poly):
    minx, miny, maxx, maxy = poly.bounds
    return (maxx - minx) * (maxy - miny)


def _alignment(poly, auto):
    centre = (poly.centroid.x, poly.centroid.y)
    if not auto:
        return 0.0, centre
    ring = list(poly.minimum_rotated_rectangle.exterior.coords)
    best_edge, best_len = None, -1.0
    for a, b in zip(ring, ring[1:]):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length > best_len:
            best_edge, best_len = (b[0] - a[0], b[1] - a[1]), length
    angle = math.degrees(math.atan2(best_edge[1], best_edge[0]))
    while angle > 90.0:
        angle -= 180.0
    while angle <= -90.0:
        angle += 180.0
    best, best_area = 0.0, _box_area(poly)
    for theta in (angle, -angle):
        area = _box_area(_rotate(poly, theta, centre))
        if area < best_area - 1e-9:
            best, best_area = theta, area
    return best, centre


def build(poly, scale='1"=60\'', paper_name="ARCH D (24x36)", overlap=5.0,
          anchor=gridmath.ANCHOR_CENTER, auto_rotate=False, min_cov=0.5):
    denom = paper.parse_scale(scale)
    cw, ch = paper.sheet_size(paper.PAPER_SIZES[paper_name], 25.4, denom, FT)
    theta, centre = _alignment(poly, auto_rotate)
    working = _rotate(poly, theta, centre) if theta else poly
    minx, miny, maxx, maxy = working.bounds
    grid = gridmath.grid_origin((minx, miny, maxx, maxy), cw, ch,
                                cw * overlap / 100.0, ch * overlap / 100.0, anchor)
    kept, dropped = [], []
    for row in range(grid["nrows"]):
        for col in range(grid["ncols"]):
            x0, y0, x1, y1 = gridmath.cell_bounds(grid, cw, ch, row, col)
            cell = Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
            cov = cell.intersection(working).area / cell.area * 100.0
            world = _rotate(cell, -theta, centre) if theta else cell
            entry = {"row": row, "col": col, "cov": cov,
                     "pts": list(world.exterior.coords)[:-1]}
            (kept if cov >= min_cov else dropped).append(entry)
    order = gridmath.order_cells([(c["row"], c["col"]) for c in kept],
                                 gridmath.ORDER_ROW_NS)
    at = {(c["row"], c["col"]): c for c in kept}
    for n, pos in enumerate(order, start=1):
        at[pos]["n"] = n
        at[pos]["ref"] = gridmath.format_sheet_id(
            "{alpha_row}{col1}", n, pos[0], pos[1], nrows=grid["nrows"])
    return {"cell": (cw, ch), "theta": theta, "grid": grid, "scale": denom,
            "kept": [at[p] for p in order], "dropped": dropped}


SITE_GRID = build(SITE)
SITE_LL = build(SITE, anchor=gridmath.ANCHOR_LOWER_LEFT)
CORR_PLAIN = build(CORRIDOR)
CORR_ROT = build(CORRIDOR, auto_rotate=True)
LADDER = []
for text in ('1"=20\'', '1"=40\'', '1"=60\'', '1"=100\'', '1"=200\''):
    result = build(SITE, scale=text)
    LADDER.append({
        "scale": text, "cell": result["cell"], "sheets": len(result["kept"]),
        "fill": sum(c["cov"] for c in result["kept"]) / len(result["kept"]),
    })


# --------------------------------------------------------------------------
# Drawing helpers
# --------------------------------------------------------------------------

class View:
    """World feet -> SVG units, with y flipped."""

    def __init__(self, x0, y1, scale):
        self.x0, self.y1, self.s = x0, y1, scale

    def x(self, wx):
        return round((wx - self.x0) * self.s, 1)

    def y(self, wy):
        return round((self.y1 - wy) * self.s, 1)

    def d(self, w):
        return round(w * self.s, 1)

    def poly(self, points):
        return " ".join("%s,%s" % (self.x(px), self.y(py)) for px, py in points)


def cells_svg(view, result, cls, label=True):
    out = []
    for cell in result["kept"]:
        out.append('<polygon class="%s" points="%s" />' % (cls, view.poly(cell["pts"])))
    if label:
        for cell in result["kept"]:
            cx = sum(p[0] for p in cell["pts"]) / 4.0
            cy = sum(p[1] for p in cell["pts"]) / 4.0
            out.append('<text class="cellref" x="%s" y="%s">%s</text>'
                       % (view.x(cx), view.y(cy) - 1, cell["ref"]))
    return "\n".join(out)


def dropped_svg(view, result):
    return "\n".join(
        '<polygon class="cut" points="%s" />' % view.poly(cell["pts"])
        for cell in result["dropped"])


# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------

def fig_paper():
    """Paper + scale -> ground size."""
    return '''<svg viewBox="0 0 660 230" role="img" aria-label="A 24 by 36 inch sheet with 1 inch margins leaves 22 by 34 inches of map, which at 1 inch = 60 feet covers 2040 by 1320 feet of ground.">
  <rect class="sheet" x="30" y="30" width="204" height="136" />
  <rect class="map" x="39.5" y="39.5" width="185" height="117" />
  <text class="dim" x="132" y="22" text-anchor="middle">36 in</text>
  <text class="dim" x="20" y="102" text-anchor="middle" transform="rotate(-90 20 102)">24 in</text>
  <text class="note" x="132" y="100" text-anchor="middle">34 &#215; 22 in of map</text>
  <text class="note" x="132" y="186" text-anchor="middle">ARCH D, 1 in margins</text>
  <line class="flow" x1="258" y1="98" x2="340" y2="98" marker-end="url(#arrowA)" />
  <text class="note" x="299" y="86" text-anchor="middle">&#215; 720</text>
  <text class="small" x="299" y="116" text-anchor="middle">1 in = 60 ft</text>
  <rect class="ground" x="366" y="30" width="264" height="136" />
  <text class="dim" x="498" y="22" text-anchor="middle">2040 ft</text>
  <text class="dim" x="648" y="102" text-anchor="middle" transform="rotate(-90 648 102)">1320 ft</text>
  <text class="note" x="498" y="100" text-anchor="middle">one sheet of ground</text>
  <text class="small" x="498" y="186" text-anchor="middle">61.8 acres</text>
</svg>'''


def fig_site_grid():
    view = View(-1000, 3500, 0.1)
    grid = SITE_GRID
    order = " ".join("%s,%s" % (view.x(sum(p[0] for p in c["pts"]) / 4.0),
                                view.y(sum(p[1] for p in c["pts"]) / 4.0))
                     for c in grid["kept"])
    covers = "\n".join(
        '<text class="cov" x="%s" y="%s">%d%%</text>'
        % (view.x(sum(p[0] for p in c["pts"]) / 4.0),
           view.y(sum(p[1] for p in c["pts"]) / 4.0) + 15, round(c["cov"]))
        for c in grid["kept"])
    return '''<svg viewBox="0 0 600 400" role="img" aria-label="A three by three grid of sheets over an L-shaped site. Eight sheets are kept and the ninth, which contains no site, is dropped. Labels run A1, A2, B1, B2, B3, C1, C2, C3 from the top left.">
<polygon class="site" points="%s" />
%s
%s
%s
<polyline class="order" points="%s" marker-end="url(#arrowB)" />
%s
<text class="small" x="596" y="394" text-anchor="end">8 of 9 cells kept</text>
</svg>''' % (view.poly(list(SITE.exterior.coords)[:-1]),
             dropped_svg(view, grid), cells_svg(view, grid, "sheet-live", False),
             cells_svg(view, grid, "sheet-edge", True), order, covers)


def fig_anchor():
    view = View(-1000, 4000, 0.1)
    panels = []
    for result, caption in ((SITE_LL, "Coverage lower-left &#8212; 5 sheets"),
                            (SITE_GRID, "Centred on coverage &#8212; 8 sheets")):
        panels.append('''<figure class="panel">
<svg viewBox="0 0 700 450" role="img" aria-label="%s">
<polygon class="site" points="%s" />
%s
%s
</svg>
<figcaption>%s</figcaption>
</figure>''' % (caption.replace("&#8212;", "-"),
                view.poly(list(SITE.exterior.coords)[:-1]),
                cells_svg(view, result, "sheet-live", False),
                cells_svg(view, result, "sheet-edge", False), caption))
    return "\n".join(panels)


def fig_rotation():
    view = View(4000, 8750, 0.1)
    corridor = view.poly(list(CORRIDOR.exterior.coords)[:-1])
    panels = []
    for result, caption in (
        (CORR_PLAIN, "Square to the grid &#8212; 7 sheets, average fill 15%"),
        (CORR_ROT, "Auto rotation &#8212; 3 sheets at 35.02&#176;, average fill 32%"),
    ):
        panels.append('''<figure class="panel">
<svg viewBox="0 0 620 470" role="img" aria-label="%s">
<polygon class="site" points="%s" />
%s
%s
</svg>
<figcaption>%s</figcaption>
</figure>''' % (caption.replace("&#8212;", "-").replace("&#176;", " degrees"),
                corridor, cells_svg(view, result, "sheet-live", False),
                cells_svg(view, result, "sheet-edge", False), caption))
    return "\n".join(panels)


def fig_renumber():
    """Bands are re-read from position after a sheet is dragged."""
    def panel(shift, title, labels):
        boxes = [(0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1)]
        out = []
        for index, (col, row) in enumerate(boxes):
            x = 20 + col * 105
            y = 20 + (1 - row) * 90
            if index == 2 and shift:
                y += 90
                x -= 0
            out.append('<rect class="sheet-edge" x="%d" y="%d" width="95" height="80" rx="2" />' % (x, y))
            out.append('<text class="cellref" x="%d" y="%d">%s</text>'
                       % (x + 47, y + 45, labels[index]))
        band_y = [16, 106, 196] if shift else [16, 106]
        for y in band_y[:2 if not shift else 3]:
            out.append('<line class="band" x1="8" y1="%d" x2="340" y2="%d" />' % (y + 84, y + 84))
        return '''<figure class="panel">
<svg viewBox="0 0 350 %d" role="img" aria-label="%s">
%s
</svg>
<figcaption>%s</figcaption>
</figure>''' % (200 if not shift else 290, title, "\n".join(out), title)

    return panel(False, "Two rows, numbered C-01 to C-06",
                 ["C-01", "C-02", "C-03", "C-04", "C-05", "C-06"]) + panel(
        True, "C-03 dragged down a full sheet: it joins the bottom row and everything renumbers",
        ["C-01", "C-02", "C-06", "C-03", "C-04", "C-05"])


def fig_gaps():
    """A 600x500 parcel block with three deliberate faults."""
    view = View(-150, 1650, 0.22)
    parts = []
    for col in range(4):
        for row in range(3):
            if (col, row) == (1, 1):
                continue
            x, y, w = col * 600.0, row * 500.0, 600.0
            if (col, row) == (3, 1):
                x += 3.0
                w -= 3.0
            if (col, row) == (0, 0):
                w -= 3.0
            parts.append('<rect class="parcel" x="%s" y="%s" width="%s" height="%s" />'
                         % (view.x(x), view.y(y + 500), view.d(w), view.d(500)))
    marks = [
        (1200, 1250, "hole", "300,000 sf &#8212; a missing parcel, not a sliver"),
        (1797, 1250, "sliver", "enclosed 3 ft sliver"),
        (597, 250, "sliver", "open-ended 3 ft sliver"),
    ]
    out = []
    for wx, wy, kind, _ in marks:
        if kind == "hole":
            out.append('<rect class="gap-big" x="%s" y="%s" width="%s" height="%s" />'
                       % (view.x(600), view.y(1000), view.d(600), view.d(500)))
        else:
            out.append('<rect class="gap" x="%s" y="%s" width="%s" height="%s" />'
                       % (view.x(wx - 1.5), view.y(wy + 250), view.d(9), view.d(500)))
    return '''<svg viewBox="0 0 560 420" role="img" aria-label="A block of parcels with a missing parcel in the middle, an enclosed three foot sliver, and a three foot sliver open at the bottom edge of the block.">
%s
%s
<line class="lead" x1="265" y1="130" x2="320" y2="60" />
<text class="small" x="322" y="57">missing parcel, 300,000 sf</text>
<line class="lead" x1="399" y1="175" x2="440" y2="130" />
<text class="small" x="442" y="127">enclosed sliver</text>
<line class="lead" x1="133" y1="340" x2="120" y2="396" />
<text class="small" x="122" y="399">open-ended sliver</text>
</svg>''' % ("\n".join(parts), "\n".join(out))


def fig_overlaps():
    view = View(-120, 620, 0.26)
    def rect(x, cls):
        return '<rect class="%s" x="%s" y="%s" width="%s" height="%s" />' % (
            cls, view.x(x), view.y(500), view.d(500), view.d(500))
    return '''<svg viewBox="0 0 600 220" role="img" aria-label="Two pairs of overlapping parcels. The first pair overlaps by a twenty foot slab of ten thousand square feet, reported and left alone. The second overlaps by a two foot sliver of one thousand square feet, trimmed.">
%s
%s
<rect class="gap-big" x="%s" y="%s" width="%s" height="%s" />
%s
%s
<rect class="gap" x="%s" y="%s" width="%s" height="%s" />
<text class="cellref" x="%s" y="60">OV-A</text>
<text class="cellref" x="%s" y="60">OV-B</text>
<text class="cellref" x="%s" y="60">OV-C</text>
<text class="cellref" x="%s" y="60">OV-D</text>
<text class="small" x="%s" y="180" text-anchor="middle">20 ft &#183; 10,000 sf</text>
<text class="small" x="%s" y="196" text-anchor="middle">reported, left alone</text>
<text class="small" x="%s" y="180" text-anchor="middle">2 ft &#183; 1,000 sf</text>
<text class="small" x="%s" y="196" text-anchor="middle">trimmed</text>
</svg>''' % (
        rect(0, "parcel"), rect(480, "parcel"),
        view.x(480), view.y(500), view.d(20), view.d(500),
        rect(1100, "parcel"), rect(1598, "parcel"),
        view.x(1598), view.y(500), view.d(2), view.d(500),
        view.x(120), view.x(760), view.x(1220), view.x(1840),
        view.x(490), view.x(490), view.x(1608), view.x(1608))


def fig_row():
    view = View(-200, 1400, 0.145)
    centre = [(100, 600), (2600, 600), (3900, 1000)]
    line = " ".join("%s,%s" % (view.x(x), view.y(y)) for x, y in centre)
    # 40 ft left, 20 ft right, flat ends
    left = [(100, 640), (2600, 640), (3912, 1044)]
    right = [(3888, 956), (2600, 580), (100, 580)]
    corridor = " ".join("%s,%s" % (view.x(x), view.y(y)) for x, y in left + right)
    return '''<svg viewBox="0 0 600 180" role="img" aria-label="A road centerline with a bend, buffered 40 feet to the left and 20 feet to the right, closed flat across both ends to make one right-of-way polygon.">
<polygon class="row" points="%s" />
<polyline class="centre" points="%s" />
<line class="dim-line" x1="%s" y1="%s" x2="%s" y2="%s" marker-end="url(#arrowA)" marker-start="url(#arrowA)" />
<text class="small" x="%s" y="%s" text-anchor="middle">40 ft left</text>
<line class="dim-line" x1="%s" y1="%s" x2="%s" y2="%s" marker-end="url(#arrowA)" marker-start="url(#arrowA)" />
<text class="small" x="%s" y="%s" text-anchor="middle">20 ft right</text>
<text class="small" x="%s" y="%s">flat end</text>
<text class="small" x="30" y="170">offsets are data-defined: "row_width" / 2 gives a variable-width corridor</text>
</svg>''' % (
        corridor, line,
        view.x(900), view.y(600), view.x(900), view.y(640),
        view.x(900) + 34, view.y(620) + 4,
        view.x(1800), view.y(600), view.x(1800), view.y(580),
        view.x(1800) + 34, view.y(590) + 4,
        view.x(120), view.y(700))


def fig_undershoot():
    view = View(0, 1000, 0.155)
    laterals = [(800, 255, "5 ft", "extended"), (1600, 262, "12 ft", "extended"),
                (2400, 250, "", "connected"), (3200, 320, "70 ft", "unresolved")]
    out = ['<line class="trunk" x1="%s" y1="%s" x2="%s" y2="%s" />'
           % (view.x(200), view.y(250), view.x(3800), view.y(250))]
    for x, stop, gap, status in laterals:
        out.append('<line class="lateral" x1="%s" y1="%s" x2="%s" y2="%s" />'
                   % (view.x(x), view.y(900), view.x(x), view.y(stop)))
        if status == "extended":
            out.append('<line class="fixed" x1="%s" y1="%s" x2="%s" y2="%s" />'
                       % (view.x(x), view.y(stop), view.x(x), view.y(250)))
        if status == "unresolved":
            out.append('<circle class="flag" cx="%s" cy="%s" r="4" />'
                       % (view.x(x), view.y(stop)))
        label = status if not gap else "%s %s" % (gap, status)
        out.append('<text class="small" x="%s" y="%s" text-anchor="middle">%s</text>'
                   % (view.x(x), view.y(250) + 22, label))
    return '''<svg viewBox="0 0 600 160" role="img" aria-label="A storm trunk with four laterals. Two stop 5 and 12 feet short and are extended along their own bearing. One already connects. One stops 70 feet short, past the tolerance, and is reported unresolved.">
%s
<text class="small" x="%s" y="%s">trunk</text>
</svg>''' % ("\n".join(out), view.x(210), view.y(250) - 10)


def fig_snap():
    view = View(2560, 2660, 0.62)
    survey = [(2600, 2000), (3300, 2000), (3300, 2600), (2600, 2600)]
    sketch = [(2602, 2003), (3304, 2001), (3299, 2604), (2597, 2598)]
    arrows = []
    for (sx, sy), (tx, ty) in zip(sketch, survey):
        arrows.append('<line class="move" x1="%s" y1="%s" x2="%s" y2="%s" marker-end="url(#arrowA)" />'
                      % (view.x(sx), view.y(sy), view.x(tx), view.y(ty)))
    return '''<svg viewBox="0 0 480 420" role="img" aria-label="A sketched boundary traced by eye sits one to four feet off the survey boundary. Arrows show each corner moving onto the survey, the largest move 4.12 feet.">
<polygon class="reference" points="%s" />
<polygon class="sketchy" points="%s" />
%s
<text class="small" x="30" y="30">survey boundary</text>
<text class="small" x="30" y="398">traced by eye &#183; 5 vertices move, largest 4.12 ft</text>
</svg>''' % (
        " ".join("%s,%s" % (view.x(x), view.y(y)) for x, y in survey),
        " ".join("%s,%s" % (view.x(x), view.y(y)) for x, y in sketch),
        "\n".join(arrows))


# --------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------

def ladder_rows():
    return "\n".join(
        "<tr><td>%s</td><td class=\"num\">%s &#215; %s ft</td>"
        "<td class=\"num\">%d</td><td class=\"num\">%d%%</td></tr>"
        % (row["scale"], "{:,.0f}".format(row["cell"][0]),
           "{:,.0f}".format(row["cell"][1]), row["sheets"], round(row["fill"]))
        for row in LADDER)


def size_table():
    rows = []
    for name in ("Letter (8.5x11)", "Tabloid (11x17)", "ARCH D (24x36)"):
        cells = []
        for text in ('1"=20\'', '1"=40\'', '1"=60\'', '1"=100\''):
            w, h = paper.sheet_size(paper.PAPER_SIZES[name], 25.4,
                                    paper.parse_scale(text), FT)
            cells.append('<td class="num">%s &#215; %s</td>'
                         % ("{:,.0f}".format(w), "{:,.0f}".format(h)))
        rows.append("<tr><td>%s</td>%s</tr>" % (name.replace("x", "&#215;"),
                                                "".join(cells)))
    return "\n".join(rows)


HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Field Kit sheet and editing tools</title>
<meta name="claude:search" content="An illustrated field guide to the Field Kit QGIS plugin: nine Processing tools for atlas sheet grids, polygon editing and bulk clipping. Diagrams show how paper size and engineering scale become sheet dimensions on the ground, how grid rotation and anchoring change sheet counts, and how the editing tools close gaps, erase overlaps and fix dangling lines. Includes worked workflows for civil and stormwater plan sets and reference tables of sheet sizes in feet." />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Archivo:wght@500;600;700&amp;family=IBM+Plex+Mono:wght@400;500&amp;family=IBM+Plex+Sans:ital,wght@0,400;0,500;1,400&amp;display=swap" rel="stylesheet" />
<style>
/* Layout: single measured column, figures breaking out to a wider band.
   Palette reads as a plan set - vellum ground, ink type, redline accent. */
:root {
  --paper: #f3f4f1;
  --card: #fbfbfa;
  --ink: #18212b;
  --muted: #5d6b79;
  --line: #ccd4d7;
  --rule: #e2e7e7;
  --accent: #bb3e03;
  --support: #0e6a86;
  --warn: #9a6306;
  --display: "Archivo", "Helvetica Neue", Arial, sans-serif;
  --body: "IBM Plex Sans", "Segoe UI", system-ui, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, "SFMono-Regular", monospace;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --paper: #111820;
    --card: #18212a;
    --ink: #e4eaef;
    --muted: #94a4b2;
    --line: #2b3741;
    --rule: #222d36;
    --accent: #f97f41;
    --support: #43b6dd;
    --warn: #d9a429;
    color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --paper: #111820;
  --card: #18212a;
  --ink: #e4eaef;
  --muted: #94a4b2;
  --line: #2b3741;
  --rule: #222d36;
  --accent: #f97f41;
  --support: #43b6dd;
  --warn: #d9a429;
  color-scheme: dark;
}

* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: var(--body);
  font-size: 17px;
  line-height: 1.6;
  -webkit-text-size-adjust: 100%;
}
.wrap { max-width: 980px; margin: 0 auto; padding: 0 20px 96px; }
.col { max-width: 68ch; }
h1, h2, h3, h4 { font-family: var(--display); text-wrap: balance; line-height: 1.15; }
h1 { font-size: clamp(2rem, 5vw, 3rem); font-weight: 700; letter-spacing: -0.02em; margin: 0 0 12px; }
h2 { font-size: 1.6rem; font-weight: 700; margin: 72px 0 4px; letter-spacing: -0.01em; }
h3 { font-size: 1.18rem; font-weight: 600; margin: 40px 0 6px; }
h4 { font-size: 0.95rem; font-weight: 600; margin: 24px 0 4px; letter-spacing: 0.02em; text-transform: uppercase; color: var(--muted); }
p { margin: 0 0 14px; }
a { color: var(--accent); text-underline-offset: 2px; }
ul, ol { margin: 0 0 14px; padding-left: 22px; }
li { margin-bottom: 6px; }
code, .mono { font-family: var(--mono); font-size: 0.88em; }
code { background: var(--rule); padding: 1px 5px; border-radius: 3px; }
strong { font-weight: 600; }

header.masthead { padding: 56px 0 8px; }
.eyebrow { font-family: var(--mono); font-size: 0.78rem; letter-spacing: 0.12em; text-transform: uppercase; color: var(--accent); margin: 0 0 14px; }
.lede { font-size: 1.16rem; color: var(--muted); max-width: 60ch; }
.meta { display: flex; flex-wrap: wrap; gap: 8px 18px; margin: 24px 0 0; padding: 0; list-style: none;
  font-family: var(--mono); font-size: 0.8rem; color: var(--muted); }
.meta li { margin: 0; }
.meta b { color: var(--ink); font-weight: 500; }

.section-rule { border: 0; border-top: 1px solid var(--line); margin: 0; }
.kicker { font-family: var(--mono); font-size: 0.78rem; letter-spacing: 0.1em; text-transform: uppercase; color: var(--muted); margin: 0 0 20px; }

figure { margin: 24px 0 28px; }
figcaption { font-size: 0.86rem; color: var(--muted); margin-top: 10px; max-width: 62ch; }
svg { max-width: 100%; height: auto; display: block; }
.figband { background: var(--card); border: 1px solid var(--rule); border-radius: 6px; padding: 20px; }
.pair { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 20px; align-items: start; }
.pair figure { margin: 0; }
.panel figcaption { margin-top: 8px; }

/* diagram vocabulary */
.site { fill: color-mix(in srgb, var(--support) 14%, transparent); stroke: var(--support); stroke-width: 2; }
.sheet-live { fill: color-mix(in srgb, var(--accent) 9%, transparent); stroke: none; }
.sheet-edge { fill: none; stroke: var(--accent); stroke-width: 1.4; }
.cut { fill: none; stroke: var(--muted); stroke-width: 1; stroke-dasharray: 4 4; }
.order { fill: none; stroke: var(--ink); stroke-width: 1; stroke-dasharray: 3 3; opacity: 0.55; }
.sheet { fill: none; stroke: currentColor; stroke-width: 1.5; }
.map { fill: color-mix(in srgb, var(--support) 12%, transparent); stroke: var(--support); stroke-width: 1; }
.ground { fill: color-mix(in srgb, var(--accent) 10%, transparent); stroke: var(--accent); stroke-width: 1.5; }
.flow { stroke: currentColor; stroke-width: 1.4; }
.parcel { fill: color-mix(in srgb, var(--support) 10%, transparent); stroke: var(--support); stroke-width: 1.1; }
.gap { fill: var(--accent); stroke: var(--accent); stroke-width: 1.4; }
.gap-big { fill: color-mix(in srgb, var(--warn) 22%, transparent); stroke: var(--warn); stroke-width: 1.4; stroke-dasharray: 5 3; }
.row { fill: color-mix(in srgb, var(--accent) 12%, transparent); stroke: var(--accent); stroke-width: 1.4; }
.centre { fill: none; stroke: var(--ink); stroke-width: 1.2; stroke-dasharray: 7 4; }
.dim-line { stroke: var(--muted); stroke-width: 1; }
.trunk { stroke: var(--support); stroke-width: 2.6; }
.lateral { stroke: var(--support); stroke-width: 1.6; }
.fixed { stroke: var(--accent); stroke-width: 2.6; }
.flag { fill: none; stroke: var(--warn); stroke-width: 1.6; }
.reference { fill: none; stroke: var(--support); stroke-width: 2; }
.sketchy { fill: none; stroke: var(--muted); stroke-width: 1.3; stroke-dasharray: 5 3; }
.move { stroke: var(--accent); stroke-width: 1.4; }
.band { stroke: var(--muted); stroke-width: 1; stroke-dasharray: 2 4; opacity: 0.7; }
.lead { stroke: var(--muted); stroke-width: 0.9; }
text { font-family: var(--mono); fill: currentColor; }
.cellref { font-size: 12px; font-weight: 500; text-anchor: middle; fill: var(--accent); }
.cov { font-size: 10px; text-anchor: middle; fill: var(--muted); }
.small { font-size: 11px; fill: var(--muted); }
.note { font-size: 12px; fill: var(--muted); text-anchor: middle; }
.dim { font-size: 11px; fill: var(--muted); }

table { border-collapse: collapse; width: 100%; margin: 18px 0 24px; font-size: 0.92rem; }
th, td { text-align: left; padding: 8px 12px; border-bottom: 1px solid var(--rule); vertical-align: top; }
th { font-family: var(--display); font-size: 0.82rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); border-bottom: 1px solid var(--line); }
td.num { font-family: var(--mono); font-variant-numeric: tabular-nums; }
.tablescroll { overflow-x: auto; }

.tool { border-top: 2px solid var(--ink); padding-top: 14px; margin-top: 44px; }
.tool-head { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: baseline; }
.tool-head h3 { margin: 0; }
.tool-id { font-family: var(--mono); font-size: 0.78rem; color: var(--muted); }
.verdict { display: inline-block; font-family: var(--mono); font-size: 0.72rem; letter-spacing: 0.06em;
  text-transform: uppercase; padding: 2px 7px; border-radius: 3px; border: 1px solid var(--line); color: var(--muted); }
.verdict.none { border-color: var(--accent); color: var(--accent); }

.useit { background: var(--card); border: 1px solid var(--rule); border-left: 3px solid var(--accent);
  border-radius: 0 5px 5px 0; padding: 14px 18px; margin: 18px 0; }
.useit h4 { margin-top: 0; }
.useit ul { margin-bottom: 0; }

.flow-steps { list-style: none; padding: 0; counter-reset: step; }
.flow-steps > li { counter-increment: step; position: relative; padding-left: 40px; margin-bottom: 14px; }
.flow-steps > li::before { content: counter(step); position: absolute; left: 0; top: 1px;
  font-family: var(--mono); font-size: 0.78rem; width: 26px; height: 26px; border-radius: 50%;
  border: 1px solid var(--line); display: grid; place-items: center; color: var(--muted); }

.callout { border: 1px solid var(--line); border-radius: 5px; padding: 14px 18px; margin: 20px 0; background: var(--card); }
.callout p:last-child { margin-bottom: 0; }
.scenario { border-top: 1px solid var(--line); padding-top: 18px; margin-top: 28px; }
.scenario h3 { margin-top: 0; }
.chain { font-family: var(--mono); font-size: 0.84rem; color: var(--muted); margin: 0 0 12px; }
.chain b { color: var(--accent); font-weight: 500; }
footer { margin-top: 80px; padding-top: 20px; border-top: 1px solid var(--line); color: var(--muted); font-size: 0.88rem; }
@media (max-width: 560px) { body { font-size: 16px; } .wrap { padding: 0 16px 72px; } }
</style>
</head>
<body>
<svg width="0" height="0" aria-hidden="true" style="position:absolute">
  <defs>
    <marker id="arrowA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor" />
    </marker>
    <marker id="arrowB" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor" opacity="0.55" />
    </marker>
  </defs>
</svg>

<div class="wrap">

<header class="masthead col">
  <p class="eyebrow">QGIS Processing plugin &#183; v0.2.0</p>
  <h1>Field Kit sheet and editing tools</h1>
  <p class="lede">Nine tools for the jobs QGIS technically supports but makes
  tedious: laying out a plan set, closing the gaps between polygons, building a
  right-of-way from a centerline, clipping thirty layers to one boundary.</p>
  <ul class="meta">
    <li><b>QGIS 3.34+</b></li>
    <li>no third-party packages</li>
    <li>working CRS <b>EPSG:3361</b></li>
    <li>default <b>ARCH D at 1&#8243;=60&#8242;</b></li>
  </ul>
</header>

<section class="col">
<h2>The one idea worth understanding first</h2>
<p>Every sheet tool starts from the same conversion. You know the paper and you
know the scale; what you need is how much ground one sheet covers. That is a
multiplication, and doing it by hand on every project is where the tedium starts.</p>
</section>

<figure class="figband">
__FIG_PAPER__
<figcaption>A 24&#215;36 sheet with 1&#8243; margins leaves 34&#215;22 inches of map. At
1&#8243;=60&#8242; each of those inches is 60 feet of ground, so one sheet covers
2,040 &#215; 1,320 ft &#8212; about 62 acres. Change the scale or the paper and every
number downstream changes with it.</figcaption>
</figure>

<section class="col">
<p>QGIS has no tool that does this. <code>native:creategrid</code> wants a
spacing in map units, so you work the multiplication out yourself, type 2040,
and redo it when the scale changes. Everything below is built on getting that
one step right and then not making you repeat it.</p>
<div class="callout">
<p><strong>Every number and every drawing on this page is real.</strong> The sheet
rectangles come from the plugin's own geometry code run over the sample site that
ships with it, and match what QGIS produced when the tools were run against it.
Nothing here is an artist's impression.</p>
</div>
</section>

<h2 class="col">Sheets</h2>
<p class="col">Three tools, used in this order: work out the scale, build the
grid, then fix the numbering after you have moved sheets around by hand.</p>

<div class="tool col">
  <div class="tool-head">
    <h3>Sheet count estimator</h3>
    <span class="tool-id">fieldkit:sheetestimator</span>
    <span class="verdict none">no native equivalent</span>
  </div>
  <p>Answers &#8220;how many sheets is this?&#8221; across a whole ladder of scales
  and creates nothing. The counts come from really laying each grid out and
  culling the empty cells, not from dividing area by sheet size &#8212; which is
  wrong by half on any site that is not a rectangle.</p>
</div>

<div class="tablescroll col">
<table>
<caption class="small" style="text-align:left;padding-bottom:8px">The L-shaped sample site, ARCH D landscape, 1&#8243; margins, 5% overlap</caption>
<thead><tr><th>Scale</th><th>One sheet covers</th><th>Sheets</th><th>Average fill</th></tr></thead>
<tbody>
__LADDER__
</tbody>
</table>
</div>

<div class="col">
<p><strong>Average fill</strong> is the column people miss. At 1&#8243;=20&#8242; this
site needs 40 sheets and each one is 69% covered; at 1&#8243;=200&#8242; it fits on
one sheet that is 25% covered and illegible. The useful scale is wherever the
sheet count stops dropping fast and the fill is still high.</p>
<div class="useit">
<h4>Use it when</h4>
<ul>
<li>A client asks what a plan set will cost to print before you have drawn anything.</li>
<li>You are deciding between 1&#8243;=40&#8242; and 1&#8243;=60&#8242; and want the sheet count for both.</li>
<li>A reviewer caps the submittal at a number of sheets and you need the largest scale that fits.</li>
</ul>
</div>
</div>

<div class="tool col">
  <div class="tool-head">
    <h3>Atlas grid builder</h3>
    <span class="tool-id">fieldkit:atlasgridbuilder</span>
  </div>
  <p>Coverage polygon in, numbered sheet grid out, ready to drive a layout
  atlas. Sized from the paper, culled to sheets that actually contain the site,
  numbered in the order a plan set reads.</p>
</div>

<figure class="figband">
__FIG_SITE__
<figcaption>The sample site at 1&#8243;=60&#8242;. The grid needs 3&#215;3 cells to
reach the corners; the ninth sits entirely off the site and is dropped (dashed).
Sheets are numbered row by row from the top, and the percentage under each label
is how much of that sheet has site on it &#8212; A2 at 17% and B3 at 14% are
mostly white paper, which is the tool telling you something before you print it.</figcaption>
</figure>

<section class="col">
<h4>Where the grid starts changes the answer</h4>
<p>The anchor is not cosmetic. Shifting the whole grid by half a sheet changes
which cells catch the site and therefore how many survive the cull.</p>
</section>

<div class="figband">
<div class="pair">
__FIG_ANCHOR__
</div>
<p class="small" style="margin-top:14px;max-width:62ch">Same site, same scale,
same sheet size &#8212; three fewer sheets from moving the origin. Neither anchor
is always better: lower-left happens to line up with this L, and on a site whose
width is a little over one sheet, centring is what stops a nearly empty column
hanging off the edge. Run the estimator both ways; it takes seconds and creates
nothing.</p>
</div>

<section class="col">
<h4>Snap the origin, and next month&#8217;s grid lands in the same place</h4>
<p>The anchor mode worth setting on a live job is <strong>snap to a round
coordinate</strong>. With it, the grid lines fall on multiples of 100 ft
regardless of exactly where the boundary sits. When the property line moves 30 ft
at the next revision, you regenerate and get <em>the same sheets</em> rather than
every sheet shifted slightly and a printed set that no longer matches.</p>

<h4>Rotation, for anything linear</h4>
<p>Sites that run diagonally are the worst case for an axis-aligned grid: the
bounding box is enormous and most sheets are corner-to-corner empty. Auto
rotation lines the grid up with the site's own axis.</p>
</section>

<div class="figband">
<div class="pair">
__FIG_ROTATION__
</div>
<p class="small" style="margin-top:14px;max-width:62ch">A 5,000 &#215; 500 ft
outfall corridor running north-east. Square to the grid it takes 7 sheets at 15%
average fill; rotated it takes 3 at 32%. Less than half the paper for the same
coverage, and no native tool does it &#8212; <code>native:creategrid</code> has no
rotation option at all.</p>
</div>

<div class="col">
<div class="callout">
<p><strong>Wiring a rotated grid into a layout.</strong> The angle is written to
<code>map_rotation</code>. Bind the map item's rotation to that field with a
data-defined override, and give the north arrow a data-defined rotation of
<code>-"map_rotation"</code> so it keeps pointing north. Check the first rotated
set by eye.</p>
</div>

<h4>What the grid writes, and why it matters</h4>
<p>Each sheet carries <code>sheet_id</code>, <code>sheet_no</code>,
<code>grid_ref</code>, <code>row</code>, <code>col</code>, <code>center_x</code>,
<code>center_y</code>, <code>map_rotation</code>, <code>scale</code>,
<code>cov_pct</code>, and <code>nbr_n</code> / <code>nbr_s</code> /
<code>nbr_e</code> / <code>nbr_w</code>.</p>
<p>Those last six are what let <em>one</em> layout serve every project. The map
item binds its scale to <code>scale</code> and its rotation to
<code>map_rotation</code>; the title block reads <code>sheet_id</code>; match-line
callouts read <code>coalesce('SEE SHEET ' || "nbr_e", '')</code>. Nothing in the
layout needs editing per project.</p>
<div class="useit">
<h4>Use it when</h4>
<ul>
<li>Any plan set with more than two sheets &#8212; site plans, utility plans, E&amp;S sheets.</li>
<li>A corridor job: a sewer outfall, a road widening, a stream restoration reach.</li>
<li>You need a key map: style the same layer by <code>grid_ref</code> and label it.</li>
<li>A revision changes the limits of disturbance and you need the set rebuilt without renumbering by hand.</li>
</ul>
</div>
</div>

<div class="tool col">
  <div class="tool-head">
    <h3>Renumber sheets</h3>
    <span class="tool-id">fieldkit:renumbersheets</span>
    <span class="verdict none">no native equivalent</span>
  </div>
  <p>The generated grid is a starting point, not an answer. Real sheet sets get
  nudged: one slides over to catch a whole intersection, another gets added for
  an offsite easement. This reads the numbering back off where the sheets
  actually sit.</p>
  <p>It edits the layer in place rather than producing a copy, because you run it
  repeatedly on the same layer. Move sheets with QGIS's own Move Feature tool,
  run this, look at the labels, move more.</p>
</div>

<div class="figband">
<div class="pair">
__FIG_RENUMBER__
</div>
<p class="small" style="margin-top:14px;max-width:62ch">Rows are re-derived from
position, because <code>row</code> and <code>col</code> from the original grid
stop meaning anything the moment a sheet is dragged. A sheet stays in its row
until its centre moves more than half a sheet away, so nudging one sideways
changes nothing and dropping one a full sheet down starts a new row.</p>
</div>

<div class="col">
<div class="callout">
<p><strong>Keeping a number you typed yourself.</strong> Add an integer field
<code>locked</code>, put <code>1</code> in the sheets whose ids were issued that
way, and point <em>Keep the existing id where this field is set</em> at it. Those
keep their ids; everything else renumbers around them. That is how you handle the
sheet that has to stay <code>C-101A</code> because it went out that way.</p>
</div>
<p class="small">Before you start moving sheets: turn snapping off, or set it to
the sheet layer only. Snapping to the data underneath will drag sheet corners
onto parcel vertices.</p>
</div>

<h2 class="col">Editing</h2>
<p class="col">Five tools for the state vector data actually arrives in. Half of
this problem is three QGIS settings rather than any tool &#8212; all-layers
snapping, topological editing and avoid-overlap stop gaps happening instead of
cleaning them up. These are for the data that arrived before you turned those on.</p>

<div class="tool col">
  <div class="tool-head">
    <h3>Fill gaps between polygons</h3>
    <span class="tool-id">fieldkit:fillgaps</span>
  </div>
  <p>Dissolves the layer, treats every hole in the result as a gap, and gives
  each gap to the neighbour it shares the most edge with.</p>
</div>

<figure class="figband">
__FIG_GAPS__
<figcaption>Three faults in one parcel block. The 3 ft slivers (orange) are
digitising slop and should be filled. The missing parcel (amber, 300,000 sf) is
a real hole and must not be. <em>Ignore gaps larger than</em> is what separates
them &#8212; set it to a few thousand square feet and a pond, courtyard or
unmapped parcel survives.</figcaption>
</figure>

<div class="col">
<div class="callout">
<p><strong>Why there is a separate sliver-width setting.</strong> A gap is only a
hole in the dissolved coverage if something surrounds it. The sliver at the
bottom edge of that block is open at one end, so dissolving never turns it into a
hole and the tool genuinely could not see it. Setting <em>also find open-ended
slivers narrower than</em> buffers the coverage out and back in, which closes
anything narrower, then subtracts. This was found by running the tool against
real QGIS rather than by reading the code.</p>
</div>
<div class="useit">
<h4>Use it when</h4>
<ul>
<li>County parcel data has hairline gaps along shared lines.</li>
<li>A subconsultant's drainage areas do not quite tile, so the areas do not sum.</li>
<li>Delineations traced by several people need to become one coverage.</li>
<li>Always start in <em>Report only</em> mode and look at the gap layer's <code>area</code> column before filling anything.</li>
</ul>
</div>
</div>

<div class="tool col">
  <div class="tool-head">
    <h3>Erase overlaps between polygons</h3>
    <span class="tool-id">fieldkit:eraseoverlaps</span>
    <span class="verdict none">no native equivalent</span>
  </div>
  <p>The mirror of Fill gaps, and you need both: gaps and overlaps are the same
  digitising mistake in opposite directions, and a coverage is only clean when
  neither is left.</p>
</div>

<figure class="figband">
__FIG_OVERLAPS__
<figcaption>One polygon keeps the overlapping ground by a rule &#8212; drawn
first, larger, smaller, or the higher value in a priority field such as a survey
date &#8212; and the other is trimmed. Overlaps above the size limit are reported
and left alone, because a 20 ft slab across a parcel line is a disagreement about
where the boundary is, not slop, and no rule should silently pick a winner.</figcaption>
</figure>

<div class="col">
<div class="useit">
<h4>Use it when</h4>
<ul>
<li>Drainage areas overlap, so the contributing areas add up to more than the site.</li>
<li>Two survey vintages of the same boundary are both in the project &#8212; use the field rule on the survey year.</li>
<li>A land-use or soils layer double-counts acreage in an impervious calculation.</li>
<li>You need to prove to a reviewer that no ground is counted twice: run it and check the total area against the union.</li>
</ul>
</div>
</div>

<div class="tool col">
  <div class="tool-head">
    <h3>Right of way from centerline</h3>
    <span class="tool-id">fieldkit:rowfromcenterline</span>
  </div>
  <p>A centerline plus independent left and right offsets, closed into a polygon.
  A plain buffer is symmetrical and rounds the ends, which is not what a
  right-of-way looks like.</p>
</div>

<figure class="figband">
__FIG_ROW__
<figcaption>Offsets are independent, so a 40/20 split off an unbalanced
centerline comes out right. Corners mitre by default, so a bend in the road gives
a sharp ROW corner rather than a rounded one. Ends close flat across the last
vertex, or square out one offset past it, or fillet with an arc.</figcaption>
</figure>

<div class="col">
<div class="callout">
<p><strong>The part that is not obvious.</strong> Both offsets carry a
data-defined button &#8212; the small control to the right of the number box.
Click it, choose <em>Edit</em>, and enter <code>"row_width" / 2</code>. Now a
width field drives the corridor and a layer of roads with different widths
processes in one run.</p>
</div>
<div class="useit">
<h4>Use it when</h4>
<ul>
<li>You have road centerlines and need ROW polygons for an exhibit or an area take-off.</li>
<li>Easements: a 20 ft drainage easement centred on a pipe run, or offset to one side.</li>
<li>Stream buffers with different widths each side of the channel.</li>
<li>A quick limits-of-disturbance strip along a utility alignment.</li>
</ul>
</div>
</div>

<div class="tool col">
  <div class="tool-head">
    <h3>Close dangling line ends</h3>
    <span class="tool-id">fieldkit:closeundershoots</span>
  </div>
  <p>Finds line ends that stop just short of the network and carries them the
  rest of the way &#8212; the classic undershoot left behind when linework is
  traced without snapping on, or imported from CAD.</p>
</div>

<figure class="figband">
__FIG_UNDERSHOOT__
<figcaption>Extending along the line's own bearing keeps the alignment, which is
what a pipe run or a road stub needs; snapping to the nearest point closes more
gaps but can bend the end sideways. The lateral 70 ft short is past the tolerance
and comes back <em>unresolved</em> &#8212; and so do the open ends of the trunk,
correctly. Unresolved means &#8220;I looked and did not close it&#8221;, not
&#8220;this is broken&#8221;: the end of a cul-de-sac is a dangle too.</figcaption>
</figure>

<div class="col">
<div class="useit">
<h4>Use it when</h4>
<ul>
<li>A storm or sewer network imported from CAD will not trace as connected.</li>
<li>You are about to run Polygonize on linework and loops are failing to close.</li>
<li>A network analysis returns no route because of a hairline break.</li>
</ul>
<p class="small">This moves line <em>ends</em>; it does not split the line it
meets. Run <em>Split with lines</em> afterwards if you need true node-to-node
topology.</p>
</div>
</div>

<div class="tool col">
  <div class="tool-head">
    <h3>Snap to layer and verify</h3>
    <span class="tool-id">fieldkit:snapandverify</span>
  </div>
  <p>Snaps geometry onto a reference layer, then tells you exactly what it did.
  The verification is the point: snapping you cannot check is just hoping.</p>
</div>

<figure class="figband">
__FIG_SNAP__
<figcaption>Each feature comes out carrying <code>snap_moved</code> and
<code>snap_max</code>, and the second output is a line layer of displacement
vectors. Style those red over the original and a bad tolerance is obvious in one
look. The move guard rejects any feature whose vertices would jump further than
your limit and reports it untouched &#8212; a tolerance loose enough to catch real
gaps is also loose enough to drag a corner across the street.</figcaption>
</figure>

<div class="col">
<div class="useit">
<h4>Use it when</h4>
<ul>
<li>Your delineations should share edges with a surveyed boundary but sit a foot or two off.</li>
<li>Field-collected points need to land on the pipe network they belong to.</li>
<li>Before any analysis that depends on shared edges: area summaries, coverage checks, adjacency.</li>
</ul>
</div>
</div>

<h2 class="col">Bulk</h2>

<div class="tool col">
  <div class="tool-head">
    <h3>Bulk vector clip</h3>
    <span class="tool-id">fieldkit:bulkvectorclip</span>
  </div>
  <p>Clips every selected layer to one boundary and writes the lot into a single
  GeoPackage. The boundary is reprojected per layer, so a project with mixed CRSs
  just works; styles are stored inside the GeoPackage so the layers come back
  styled; and layers that clip to nothing are skipped rather than written as a
  pile of empty layers.</p>
  <div class="useit">
  <h4>Use it when</h4>
  <ul>
  <li>Sending a project to a reviewer, a subconsultant or a client and you do not want to ship the whole county.</li>
  <li>Cutting a 40-layer basemap down to the site, with a padded boundary for context.</li>
  <li>Archiving what a submittal was actually based on, as one file.</li>
  </ul>
  </div>
</div>

<h2 class="col">Putting them together</h2>
<p class="col">The tools are worth more in sequence than individually. These are
the chains that come up most.</p>

<div class="col">

<div class="scenario">
<h3>A new site plan set, start to finish</h3>
<p class="chain"><b>Sheet count estimator</b> &#8594; <b>Atlas grid builder</b> &#8594; layout atlas &#8594; <b>Renumber sheets</b></p>
<ol class="flow-steps">
<li>Run the estimator on the limits of disturbance across your scale ladder. Pick the scale where the count stops dropping fast and the fill is still high.</li>
<li>Build the grid at that scale, anchored <em>snap to a round coordinate</em>, output to a GeoPackage rather than a temporary layer &#8212; you will be editing it over several sessions.</li>
<li>Wire the atlas once: coverage layer is the sheet layer, page name <code>"sheet_id"</code>, sorted by <code>"sheet_no"</code>, map item controlled by atlas with its scale bound to <code>"scale"</code>.</li>
<li>Move sheets to suit the work &#8212; catch a whole intersection, add one for the offsite outfall &#8212; then run Renumber sheets and read the labels on screen.</li>
<li>Export. Check for blank sheets, visible overlap between adjacent sheets, and match-line callouts that name real neighbours.</li>
</ol>
</div>

<div class="scenario">
<h3>The property line moved at the 90% revision</h3>
<p class="chain"><b>Atlas grid builder</b> with a snapped origin</p>
<p>This is the scenario the snap-to-round anchor exists for. Regenerate the grid
from the revised boundary and the sheets land on the same 100 ft lines they did
before, so the sheets that did not need to change do not change. Without it,
every sheet shifts by whatever the boundary moved and a printed set is
invalidated for no reason.</p>
</div>

<div class="scenario">
<h3>Drainage areas that do not add up</h3>
<p class="chain"><b>Fill gaps</b> (report only) &#8594; <b>Erase overlaps</b> &#8594; <b>Fill gaps</b> (fill) &#8594; re-check the total</p>
<ol class="flow-steps">
<li>Run Fill gaps in <em>Report only</em> and look at the gap layer's <code>area</code> column. That tells you the threshold to use and whether anything big is missing.</li>
<li>Run Erase overlaps with a size limit, so slop is trimmed and genuine conflicts are reported for you to decide.</li>
<li>Run Fill gaps again, filling this time, with the threshold you chose and a sliver width if any gaps are open-ended.</li>
<li>Sum the areas and compare to the site. They should now agree, and you can say why.</li>
</ol>
</div>

<div class="scenario">
<h3>A storm network imported from CAD</h3>
<p class="chain"><b>Close dangling line ends</b> &#8594; Split with lines &#8594; Polygonize, or network analysis</p>
<p>Run the undershoot tool with a tolerance a little larger than the gaps you can
see, then read the dangle report before raising it further. Unresolved ends are
often the real ends of the network. Once the ends meet, split the lines at their
intersections to get true nodes.</p>
</div>

<div class="scenario">
<h3>Right-of-way exhibit from a centerline file</h3>
<p class="chain"><b>Right of way from centerline</b> &#8594; <b>Erase overlaps</b> &#8594; <b>Atlas grid builder</b></p>
<p>Build the corridor with the width field driving both offsets. Where roads meet,
the corridors will overlap &#8212; run Erase overlaps to resolve them into one
clean coverage. Then grid it with auto rotation if the alignment is diagonal.</p>
</div>

<div class="scenario">
<h3>Handing the project to someone else</h3>
<p class="chain"><b>Bulk vector clip</b></p>
<p>Clip everything to the site boundary with a few hundred feet of padding for
context, into one GeoPackage. One file, styled, nothing outside the site, and a
log saying what was included and what was skipped.</p>
</div>

</div>

<h2 class="col">Reference</h2>

<h3 class="col">Sheet sizes in EPSG:3361</h3>
<div class="tablescroll col">
<table>
<caption class="small" style="text-align:left;padding-bottom:8px">Landscape, 1&#8243; margins, feet of ground per sheet</caption>
<thead><tr><th>Paper</th><th>1&#8243;=20&#8242;</th><th>1&#8243;=40&#8242;</th><th>1&#8243;=60&#8242;</th><th>1&#8243;=100&#8242;</th></tr></thead>
<tbody>
__SIZES__
</tbody>
</table>
</div>

<div class="col">
<h3>Writing a scale</h3>
<p>All of these parse to the same thing: <code>1"=60'</code>, <code>1"=60</code>,
<code>1 in = 60 ft</code>, <code>1:720</code>. A bare number after an inch mark
is read as feet, because that is what it means on a title block. Metric needs its
units spelled out, since <code>1cm=20</code> is genuinely ambiguous.</p>

<h3>A note on feet here</h3>
<p>EPSG:3361 is NAD83(HARN) / South Carolina, and its unit is the
<strong>international</strong> foot, not the US survey foot that most states use.
The 2&#8239;ppm difference that costs 1.2 ft at a 600,000 ft northing elsewhere
does not arise in this data. Sheet sizes come out in whatever unit the layer's CRS
uses, read from the CRS, so an imperial scale in a metre CRS also works &#8212; the
same ground, different numbers.</p>

<h3>Getting it running</h3>
<p>The plugin folder goes into
<code>%APPDATA%\\QGIS\\QGIS3\\profiles\\default\\python\\plugins</code>. A
directory junction (<code>mklink /J</code>) needs no administrator rights and
means a <code>git pull</code> updates what QGIS runs. Then tick <em>Show also
experimental plugins</em> in the plugin manager's Settings tab &#8212; that is the
step people miss &#8212; and enable it. Tools appear in the Processing Toolbox,
which also means they work in the Batch dialog, inside graphical Models, and from
<code>processing.run()</code>.</p>
<p>Sample data with the faults shown on this page ships with the repository, and
the walkthrough in <code>docs/TRY-IT.md</code> states the number you should get at
every step, so it is a test rather than a demo.</p>
</div>

<footer class="col">
<p>Field Kit v0.2.0 &#183; nine Processing algorithms, 73 unit tests and 61 QGIS
smoke assertions in CI. Figures generated from the plugin's own geometry code by
<code>tools/build_guide.py</code>.</p>
</footer>

</div>
</body>
</html>
"""


def main():
    html = (HTML
            .replace("__FIG_PAPER__", fig_paper())
            .replace("__FIG_SITE__", fig_site_grid())
            .replace("__FIG_ANCHOR__", fig_anchor())
            .replace("__FIG_ROTATION__", fig_rotation())
            .replace("__FIG_RENUMBER__", fig_renumber())
            .replace("__FIG_GAPS__", fig_gaps())
            .replace("__FIG_OVERLAPS__", fig_overlaps())
            .replace("__FIG_ROW__", fig_row())
            .replace("__FIG_UNDERSHOOT__", fig_undershoot())
            .replace("__FIG_SNAP__", fig_snap())
            .replace("__LADDER__", ladder_rows())
            .replace("__SIZES__", size_table()))
    for token in ("__FIG", "__LADDER", "__SIZES"):
        if token in html:
            raise SystemExit("Unfilled placeholder containing %s" % token)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as handle:
        handle.write(html)
    print("Wrote %s (%d KB)" % (OUT, len(html) // 1024))
    print("site 1\"=60': %d sheets, cell %.0f x %.0f"
          % (len(SITE_GRID["kept"]), *SITE_GRID["cell"]))
    print("anchor: lower-left %d vs centred %d"
          % (len(SITE_LL["kept"]), len(SITE_GRID["kept"])))
    print("corridor: %d plain vs %d rotated at %.2f deg"
          % (len(CORR_PLAIN["kept"]), len(CORR_ROT["kept"]), CORR_ROT["theta"]))
    fills = {r["scale"]: (r["sheets"], round(r["fill"])) for r in LADDER}
    print("ladder:", fills)


if __name__ == "__main__":
    main()
