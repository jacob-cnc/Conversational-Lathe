"""End-edge reach limit for turning passes (UX-B1 follow-up).

A turning tool's trailing end (minor) edge rises from the nose bottom away
from the cutting direction at the end-cutting-edge angle. A nose-centre path
that descends faster than that angle (for example down a wall facing away
from the cutting direction) drags the end edge through the part behind it.

:func:`edge_floor` gives, on a height-field grid, the lowest nose-centre
height (``u``, the frame's air-positive radius) at which the end edge clears
a protected surface. Planners lift their nose-centre path to it. The edge is
the material model's own component (``material.cutter.cutter_for``), so the
planner, the removal sweep and the overcut check share one geometry, and the
limit follows ``tools.edges.end_edge`` (operator > manufacturer > insert
with confirmed mounting > estimate, plus any later I/J ruling, UX-B3).

Stock the lift leaves behind is reported as ``END_EDGE_LIMITED`` (warning)
for a left-hand or neutral tool to finish.
"""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from ._common import NEG

LIFT_TOL = 0.01      # mm; smaller lifts are grid noise (under the overcut check tolerance), not applied


def end_edge(tool) -> Tuple[Optional[List[Tuple[float, float]]], bool]:
    """(polygon relative to the nose centre in (z, r), assumed) or (None, False)."""
    from ..material.cutter import cutter_for
    try:
        cut = cutter_for(tool)
    except Exception:
        return None, False
    for c in cut.components:
        if c.name == "end_edge" and c.removes and c.poly:
            return list(c.poly), bool(c.assumed)
    return None, False


def _lower(poly: Sequence[Tuple[float, float]], z: float) -> Optional[float]:
    """Lowest r of a convex polygon on the vertical line at ``z``."""
    best = None
    pts = list(poly)
    for (za, ra), (zb, rb) in zip(pts, pts[1:] + pts[:1]):
        lo, hi = min(za, zb), max(za, zb)
        if z < lo - 1e-12 or z > hi + 1e-12:
            continue
        if abs(zb - za) < 1e-12:
            v = min(ra, rb)
        else:
            v = ra + (z - za) / (zb - za) * (rb - ra)
        best = v if best is None else min(best, v)
    return best


def edge_floor(hf, surface: Sequence[float], tool, s: float = 1.0, h: float = 1.0,
               widen: bool = True) -> Tuple[Optional[List[float]], bool]:
    """Lowest nose-centre ``u`` per grid cell at which the end edge stays out
    of ``surface`` (``u`` values; ``NEG`` or None = nothing to protect).
    ``s``/``h`` are the frame signs (u = s*r, w = h*z). ``widen`` protects
    the higher neighbour of every cell (a wall between two coarse samples);
    on a fine grid it over-lifts steep slopes, so callers may turn it off.
    Returns (floor or
    None when the tool has no end edge, assumed)."""
    poly, assumed = end_edge(tool)
    if poly is None:
        return None, False
    # into the frame: u up into air, w along the grid
    fp = [(h * z, s * r) for z, r in poly]
    zs = [p[0] for p in fp]
    j0, j1 = int(math.ceil(min(zs) / hf.dw - 1e-9)), int(math.floor(max(zs) / hf.dw + 1e-9))
    offs = []
    for j in range(j0, j1 + 1):
        b = _lower(fp, j * hf.dw)
        if b is not None:
            offs.append((j, b))
    n = hf.n
    surf = [NEG if v is None else v for v in surface]
    # a wall between two samples: protect the higher side over both cells
    if widen:
        surf = [max(surf[max(0, i - 1):min(n, i + 2)]) for i in range(n)]
    out = [NEG] * n
    for i in range(n):
        best = NEG
        for j, b in offs:
            q = i + j
            if 0 <= q < n:
                v = surf[q]
                if v > NEG / 2 and v - b > best:
                    best = v - b
        out[i] = best
    return out, assumed


def lifted_runs(hf, before: Sequence[float], after: Sequence[float]) -> List[dict]:
    """Contiguous runs where ``after`` is above ``before`` by more than
    LIFT_TOL: (w range, max lift)."""
    runs, cur = [], None
    for i in range(hf.n):
        b, a = before[i], after[i]
        d = a - b if (a > NEG / 2 and b > NEG / 2) else 0.0
        if d > LIFT_TOL:
            if cur is None:
                cur = {"i0": i, "i1": i, "lift": d, "at": (hf.ws[i], a)}
            else:
                cur["i1"] = i
                if d > cur["lift"]:
                    cur["lift"], cur["at"] = d, (hf.ws[i], a)
        elif cur is not None:
            runs.append(cur)
            cur = None
    if cur is not None:
        runs.append(cur)
    return [{"w0": hf.ws[r["i0"]], "w1": hf.ws[r["i1"]], "lift": r["lift"], "at": r["at"]} for r in runs]


def limited_finding(op, tool, runs, assumed, s: float = 1.0, h: float = 1.0):
    """END_EDGE_LIMITED warning for lifted runs, or None."""
    from ._common import warn
    if not runs:
        return None
    top = max(runs, key=lambda r: r["lift"])
    lift = top["lift"]
    where = ", ".join(f"Z{max(h * r['w0'], h * r['w1']):.2f} to Z{min(h * r['w0'], h * r['w1']):.2f}"
                      for r in runs[:4]) + (" …" if len(runs) > 4 else "")
    est = " The end-edge geometry is estimated; enter the tool's usable end edge to refine this." \
        if assumed else ""
    return warn(op, "END_EDGE_LIMITED",
                f"T{tool.number}'s trailing end edge cannot follow the profile at {where}: the pass is "
                f"lifted up to {lift:.3f} mm there so it does not cut into the part. Finish that stock with "
                f"a left-hand or neutral tool.{est}",
                location=(round(h * top["at"][0], 4), round(s * top["at"][1], 4)),
                actions=["Add an operation with a left-hand or neutral tool", "Enter the tool's end edge"],
                inputs={"runs": [{"z": [round(h * r["w0"], 4), round(h * r["w1"], 4)],
                                  "lift": round(r["lift"], 4)} for r in runs],
                        "max_lift": round(lift, 4), "edge_assumed": assumed})
