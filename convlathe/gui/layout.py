"""Width-based space budget for the machine PC (rev 5 §2, R5).

Qt-free so it can be tested headless. :func:`budget` maps the available
desktop area (logical pixels, i.e. after OS scaling) and the type scale to
side-panel widths, the drawer state and whether the job tree is shown at all.
The table is Codex's starting point:

=============  =====  =========  ==========================  ================
Available      Tree   Inspector  Centre before handles       Default drawer
=============  =====  =========  ==========================  ================
1920           280    420        1220                        200-240
1600           250    380        970                         160-200
1366           220    340        806                         32-36 summary
1280           200    320        760                         32-36 summary
below 1280     on demand 300-340 protect the canvas first    summary
=============  =====  =========  ==========================  ================

Widths in between interpolate linearly; the larger type scale widens the
side panels by its label ratio, never at the canvas' expense below
``CANVAS_MIN``. Short windows collapse the drawer before the section view
shrinks to a strip.
"""

from __future__ import annotations

from dataclasses import dataclass

# (available width, tree, inspector, drawer height or 0 = summary)
TABLE = ((1920, 280, 420, 220), (1600, 250, 380, 180), (1366, 220, 340, 0), (1280, 200, 320, 0))
NARROW_INSPECTOR = (300, 340)
SUMMARY_H = 34                 # collapsed drawer: one status line
CANVAS_MIN = 560               # protect at least this much centre width
CANVAS_MIN_H = 420             # drawer collapses before the canvas drops below this
TRANSPORT_WRAP = 850           # below this canvas width motion details take a second line
TREE_MIN, INSPECTOR_MIN = 180, 280
COMPACT_TREE = 240             # tree narrower than this uses one-line rows
COMPACT_FINDINGS = 760         # findings panel narrower than this reflows
LEGEND_MIN_W, LEGEND_MIN_H = 640, 380   # smaller viewports show the legend as "Layers"


@dataclass(frozen=True)
class Budget:
    width: int
    height: int
    tree: int                  # 0 = hidden (reveal on demand)
    inspector: int
    centre: int
    drawer: int                # px when open; SUMMARY_H when collapsed
    drawer_open: bool

    @property
    def tree_visible(self) -> bool:
        return self.tree > 0


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def budget(width: int, height: int, text_ratio: float = 1.0, handles: int = 12) -> Budget:
    """Space budget for an available area of ``width`` × ``height``.

    ``text_ratio`` = current label size / standard label size (1.0 or ~1.1);
    ``handles`` = total width of splitter handles and borders."""
    w = int(width)
    if w >= TABLE[0][0]:
        tree, insp, drawer = TABLE[0][1:]
    elif w < TABLE[-1][0]:
        tree, drawer = 0, 0
        insp = NARROW_INSPECTOR[1] if w >= 1180 else NARROW_INSPECTOR[0]
    else:
        tree = insp = drawer = 0
        for (w1, t1, i1, d1), (w0, t0, i0, d0) in zip(TABLE, TABLE[1:]):
            if w0 <= w <= w1:
                f = (w - w0) / float(w1 - w0)
                tree, insp = _lerp(t0, t1, f), _lerp(i0, i1, f)
                # the drawer opens by default only where both neighbours open it
                drawer = _lerp(d0, d1, f) if (d0 and d1) else (d1 if w == w1 else 0)
                break
    if text_ratio > 1.0:
        tree = tree * text_ratio if tree else 0
        insp = insp * text_ratio
    tree, insp = int(round(tree)), int(round(insp))
    # protect the canvas: shrink the tree first, then the inspector, then hide the tree
    centre = w - tree - insp - handles
    if centre < CANVAS_MIN and tree:
        take = min(CANVAS_MIN - centre, tree - TREE_MIN)
        tree -= max(take, 0)
        centre = w - tree - insp - handles
    if centre < CANVAS_MIN:
        take = min(CANVAS_MIN - centre, insp - INSPECTOR_MIN)
        insp -= max(take, 0)
        centre = w - tree - insp - handles
    if centre < CANVAS_MIN and tree:
        tree = 0
        centre = w - insp - handles
    drawer = int(round(drawer))
    # short windows: the drawer collapses before the section becomes a strip
    chrome = 130                    # menu, toolbar, step strip, transport
    if drawer and height - chrome - drawer < CANVAS_MIN_H:
        drawer = 0
    return Budget(w, int(height), tree, insp, max(centre, 0), drawer or SUMMARY_H, bool(drawer))
