"""Mounted tool shape and placement for playback (preview PR B).

Qt-free. Reuses the tool editor's physical drawing (``gui.tool_preview.
tool_geometry``) so the editor and the moving tool can never disagree, keeping
only physical contours: the insert body, its cutting edges, the usable end
edge and the (always estimated) holder. Dimension lines, angle arcs, labels
and the editor's feed arrow are dropped.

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
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

Pt = Tuple[float, float]


@dataclass
class MountedShape:
    insert: List[List[Pt]] = field(default_factory=list)     # closed polygons
    edges: List[List[Pt]] = field(default_factory=list)      # cutting edges (polylines)
    holder: List[List[Pt]] = field(default_factory=list)     # closed polygons, estimated
    anchors: Dict[str, Pt] = field(default_factory=dict)     # nose | tip | thread_point | ref
    estimated: bool = False                                  # some insert geometry was assumed
    notes: List[str] = field(default_factory=list)
    kind: str = ""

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
    (so a changed tip radius or flank angle re-resolves even with the same T)."""
    if tool is None:
        return None
    key = _key(tool)
    hit = _CACHE.get(key)
    if hit is not None:
        _CACHE.move_to_end(key)
        return hit
    try:
        from ..gui.tool_preview import tool_geometry
        from ..tools.kinds import effective
        g = tool_geometry(tool)
        kind = effective(tool).kind
    except Exception:
        return None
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
    _CACHE[key] = sh
    while len(_CACHE) > 64:
        _CACHE.popitem(last=False)
    return sh


def place(shape: MountedShape, at: Pt, ref: str) -> MountedShape:
    """A translated copy (for tests and non-Qt consumers)."""
    dz, dr = shape.offset(at, ref)
    mv = lambda poly: [(z + dz, r + dr) for z, r in poly]          # noqa: E731
    return MountedShape([mv(p) for p in shape.insert], [mv(p) for p in shape.edges],
                        [mv(p) for p in shape.holder],
                        {k: (v[0] + dz, v[1] + dr) for k, v in shape.anchors.items()},
                        shape.estimated, list(shape.notes), shape.kind)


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
