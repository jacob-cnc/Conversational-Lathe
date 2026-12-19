"""Mounted tool shape and placement for playback (preview PR B).

Qt-free. Reuses the tool editor's physical drawing
(``tools.drawing.tool_geometry``, below the GUI package since rev 5 R5) so the
editor and the moving tool can never disagree, keeping only physical
contours: the insert body, its cutting edges, the usable end edge and the
(always estimated) holder. Dimension lines, angle arcs, labels and the
editor's feed arrow are dropped.

Rev 5 §F 1: playback no longer draws the holder. :func:`shank_ghost` derives
a short tapering outline, about one insert length behind the seat, along the
estimated holder's direction; it is display only and never feeds geometry or
validation. :func:`resolve` tells a tool with missing dimensions (nothing to
draw, said in words) from an internal error (logged with its traceback).

Placement (docs/build/preview-architecture.md §2): a local point p is drawn at
``sampled reference + (p - local anchor)``; the tool never rotates with the
path. The anchor depends on what the move's coordinates mean:

* centre-referenced moves (turning, boring, contour, grooving, parting,
  face grooving): the nose centre the planner used (``nose`` marker);
* drilling: the drill point (``nose`` marker at the origin; a hidden turning
  radius is ignored);
* threading: the thread point (``thread_point`` marker when the drawing has
  one, else the controlled point);
* other tip-referenced moves (Quick Moves): the controlled point (``tip``).
"""
from __future__ import annotations

import json
import logging
import math
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

Pt = Tuple[float, float]

log = logging.getLogger(__name__)

SHANK_LENGTH = 1.0          # ghost length in insert lengths behind the seat (§F 1 initial target)
SHANK_TAPER = 0.55          # far-end width as a fraction of the seat width


@dataclass
class MountedShape:
    insert: List[List[Pt]] = field(default_factory=list)     # closed polygons
    edges: List[List[Pt]] = field(default_factory=list)      # cutting edges (polylines)
    holder: List[List[Pt]] = field(default_factory=list)     # closed polygons, estimated
    anchors: Dict[str, Pt] = field(default_factory=dict)     # nose | tip | thread_point | ref
    estimated: bool = False                                  # some insert geometry was assumed
    notes: List[str] = field(default_factory=list)
    kind: str = ""
    shank: List[Pt] = field(default_factory=list)            # ghost outline (display only), may be empty

    def anchor_for(self, ref: str) -> Pt:
        if self.kind == "drill":
            return self.anchors.get("nose", (0.0, 0.0))
        if ref == "tip":
            if self.kind.startswith("thread") and "thread_point" in self.anchors:
                return self.anchors["thread_point"]
            return self.anchors.get("tip", self.anchors.get("nose", (0.0, 0.0)))
        return self.anchors.get("nose", (0.0, 0.0))

    def offset(self, at: Pt, ref: str) -> Pt:
        """Translation that puts this shape's anchor for ``ref`` on ``at``."""
        a = self.anchor_for(ref)
        return (at[0] - a[0], at[1] - a[1])

    def bounds(self, with_holder: bool = True) -> Tuple[float, float, float, float]:
        pts = [p for poly in self.insert + self.edges + (self.holder if with_holder else []) for p in poly]
        if not pts:
            return (0.0, 0.0, 0.0, 0.0)
        zs, rs = [p[0] for p in pts], [p[1] for p in pts]
        return (min(zs), min(rs), max(zs), max(rs))


def _key(tool) -> str:
    try:
        d = tool.to_dict()
    except Exception:
        d = dict(vars(tool))
    return json.dumps(d, sort_keys=True, default=str)


_CACHE: "OrderedDict[str, MountedShape]" = OrderedDict()


def mounted_shape(tool) -> Optional[MountedShape]:
    """Physical outline of ``tool`` as mounted, cached by the full tool record
    (so a changed tip radius or flank angle re-resolves even with the same T).
    ``None`` when there is no tool or it cannot be drawn (see :func:`resolve`)."""
    return resolve(tool)[0]


def resolve(tool) -> Tuple[Optional[MountedShape], str]:
    """``(shape, reason)``. ``reason`` is empty for a drawable tool, names
    what is missing for incomplete geometry, and says "internal error" (the
    traceback goes to the log) when the drawing code itself failed."""
    if tool is None:
        return None, "no tool"
    key = _key(tool)
    hit = _CACHE.get(key)
    if hit is not None:
        _CACHE.move_to_end(key)
        return hit, ("" if hit.insert else _missing(hit))
    try:
        from ..tools.drawing import tool_geometry
        from ..tools.kinds import effective
        g = tool_geometry(tool)
        kind = effective(tool).kind
    except (TypeError, ValueError, KeyError, ZeroDivisionError) as exc:
        # half-typed or inconsistent dimensions: an operator problem, not a bug
        log.info("tool T%s cannot be drawn: %s", getattr(tool, "number", "?"), exc)
        return None, f"cannot draw T{getattr(tool, 'number', '?')}: {exc}"
    except Exception:
        log.exception("tool outline failed for T%s", getattr(tool, "number", "?"))
        return None, "tool outline: internal error (logged)"
    sh = MountedShape(kind=kind, notes=list(g.notes))
    for p in g.prims:
        if not p.pts:
            continue
        if p.kind == "body":
            sh.insert.append(list(p.pts))
            sh.estimated |= bool(p.assumed)
        elif p.kind in ("edge", "usable"):
            sh.edges.append(list(p.pts))
        elif p.kind == "holder":
            sh.holder.append(list(p.pts))
    for m in g.markers:
        sh.anchors.setdefault(m.kind, tuple(m.at))
    try:
        sh.shank = shank_ghost(sh)
    except Exception:
        log.exception("shank ghost failed for T%s", getattr(tool, "number", "?"))
        sh.shank = []
    _CACHE[key] = sh
    while len(_CACHE) > 64:
        _CACHE.popitem(last=False)
    return sh, ("" if sh.insert else _missing(sh))


def _missing(sh: MountedShape) -> str:
    return "tool outline unavailable" + (": " + ", ".join(sh.notes) if sh.notes else ": missing dimensions")


def _centroid(polys) -> Optional[Pt]:
    pts = [p for poly in polys for p in poly]
    if not pts:
        return None
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def shank_ghost(sh: MountedShape, length: float = SHANK_LENGTH, taper: float = SHANK_TAPER) -> List[Pt]:
    """A short tapering quadrilateral behind the insert seat (display only).

    Direction: from the insert toward the estimated holder; without a holder,
    from the working anchor through the insert centroid. Width: the insert's
    extent across that direction. Length: ``length`` insert lengths. Returns
    ``[seat_a, seat_b, far_b, far_a]`` or ``[]`` when there is no insert."""
    ci = _centroid(sh.insert)
    if ci is None or sh.kind == "drill":
        return []                            # solid tool: the working end is the whole drawing
    ch = _centroid(sh.holder)
    if ch is not None and math.hypot(ch[0] - ci[0], ch[1] - ci[1]) > 1e-9:
        d = (ch[0] - ci[0], ch[1] - ci[1])
    else:
        a = sh.anchors.get("nose") or sh.anchors.get("tip") or (0.0, 0.0)
        d = (ci[0] - a[0], ci[1] - a[1])
        if math.hypot(*d) < 1e-9:
            d = (0.0, 1.0)
    n = math.hypot(*d)
    u = (d[0] / n, d[1] / n)                 # along the shank, away from the cut
    v = (-u[1], u[0])                        # across it
    pts = [p for poly in sh.insert for p in poly]
    along = [p[0] * u[0] + p[1] * u[1] for p in pts]
    across = [p[0] * v[0] + p[1] * v[1] for p in pts]
    s0, s1 = min(along), max(along)
    w0, w1 = min(across), max(across)
    ins_len = max(s1 - s0, 1e-6)
    half = max((w1 - w0) / 2, 1e-6)
    mid = (w0 + w1) / 2
    far = s1 + length * ins_len
    hf = half * taper

    def at(s, w):
        return (s * u[0] + w * v[0], s * u[1] + w * v[1])
    return [at(s1, mid - half), at(s1, mid + half), at(far, mid + hf), at(far, mid - hf)]


def place(shape: MountedShape, at: Pt, ref: str) -> MountedShape:
    """A translated copy (for tests and non-Qt consumers)."""
    dz, dr = shape.offset(at, ref)
    mv = lambda poly: [(z + dz, r + dr) for z, r in poly]          # noqa: E731
    return MountedShape([mv(p) for p in shape.insert], [mv(p) for p in shape.edges],
                        [mv(p) for p in shape.holder],
                        {k: (v[0] + dz, v[1] + dr) for k, v in shape.anchors.items()},
                        shape.estimated, list(shape.notes), shape.kind, mv(shape.shank))


def tool_for_span(job, span) -> Optional[object]:
    """The mounted effective tool of a playback span: by T number from the
    sequence's tool events, else from the span's operation."""
    if job is None or span is None:
        return None
    t = None
    if span.tool is not None:
        t = next((x for x in job.tools if x.number == span.tool), None)
    if t is None and span.op_id:
        op = job.operation(span.op_id)
        t = job.tool(op.tool_id) if op is not None and op.tool_id else None
    return t
