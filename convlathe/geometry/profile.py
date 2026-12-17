"""Build analytic chains from dimensional entry (A3 geometry, Q2 quick entry).

A profile is a list of vertices in the job's design convention: axial ``z``
and *diameter* ``d`` (mm). Each vertex may carry a corner break (chamfer or
fillet) and the span to the next vertex may be an arc given by radius, sense
and branch. Breaks retain the original vertex in the record: they are applied
here, at build time, so removing a break restores the sharp corner exactly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .entities import Arc, Chain, Line, Pt, Seg, arc_from_radius, cross, dist, mul, add, sub, unit, left


@dataclass
class Vertex:
    z: float
    d: float                       # diameter, mm
    corner: Optional[dict] = None  # {"type": "chamfer", "size": s} | {"type": "fillet", "radius": r}
    arc: Optional[dict] = None     # span to next vertex: {"radius": R, "ccw": bool, "large": bool}

    @property
    def pt(self) -> Pt:
        return (self.z, self.d / 2.0)

    def to_dict(self) -> dict:
        out = {"z": self.z, "d": self.d}
        if self.corner:
            out["corner"] = dict(self.corner)
        if self.arc:
            out["arc"] = dict(self.arc)
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "Vertex":
        return cls(float(d["z"]), float(d["d"]), d.get("corner"), d.get("arc"))


@dataclass
class BuildResult:
    chain: Chain
    problems: List[str] = field(default_factory=list)


def build_chain(vertices: List[Vertex]) -> BuildResult:
    problems: List[str] = []
    if len(vertices) < 2:
        return BuildResult(Chain([]), ["profile needs at least two vertices"])
    segs: List[Seg] = []
    for i, (a, b) in enumerate(zip(vertices, vertices[1:])):
        if dist(a.pt, b.pt) < 1e-9:
            problems.append(f"vertex {i + 1} repeats vertex {i}")
            continue
        if a.arc:
            try:
                segs.append(arc_from_radius(a.pt, b.pt, float(a.arc["radius"]),
                                            bool(a.arc.get("ccw", True)), bool(a.arc.get("large", False))))
            except ValueError as e:
                problems.append(f"arc after vertex {i}: {e}")
                segs.append(Line(a.pt, b.pt))
        else:
            segs.append(Line(a.pt, b.pt))
    # corner breaks on interior vertices (between segs[i-1] and segs[i])
    out: List[Seg] = list(segs)
    for vi in range(len(vertices) - 2, 0, -1):
        corner = vertices[vi].corner
        if not corner:
            continue
        i = vi  # segment index after the vertex
        if i >= len(out):
            continue
        s0, s1 = out[i - 1], out[i]
        if not (isinstance(s0, Line) and isinstance(s1, Line)):
            problems.append(f"corner break at vertex {vi} needs two straight spans (skipped)")
            continue
        res = _break(s0, s1, corner)
        if isinstance(res, str):
            problems.append(f"vertex {vi}: {res}")
            continue
        out[i - 1:i + 1] = res
    return BuildResult(Chain(out), problems)


def _break(s0: Line, s1: Line, corner: dict):
    v = s0.end
    u0 = unit(sub(s0.start, v))  # from vertex back along s0
    u1 = unit(sub(s1.end, v))    # from vertex along s1
    turn = cross(s0.tangent_at_end(), s1.tangent_at_start())
    if abs(turn) < 1e-9:
        return "collinear spans have no corner to break"
    kind = corner.get("type")
    if kind == "chamfer":
        size = float(corner.get("size", 0))
        if size <= 0:
            return "chamfer size must be positive"
        if size >= s0.length - 1e-9 or size >= s1.length - 1e-9:
            return "chamfer is longer than an adjacent span"
        p0 = add(v, mul(u0, size))
        p1 = add(v, mul(u1, size))
        return [Line(s0.start, p0), Line(p0, p1), Line(p1, s1.end)]
    if kind == "fillet":
        r = float(corner.get("radius", 0))
        if r <= 0:
            return "fillet radius must be positive"
        cos_t = max(-1.0, min(1.0, u0[0] * u1[0] + u0[1] * u1[1]))
        half = math.acos(cos_t) / 2.0
        tlen = r / math.tan(half)
        if tlen >= s0.length - 1e-9 or tlen >= s1.length - 1e-9:
            return "fillet does not fit the adjacent spans"
        p0 = add(v, mul(u0, tlen))
        p1 = add(v, mul(u1, tlen))
        bis = unit(add(u0, u1))
        c = add(v, mul(bis, r / math.sin(half)))
        return [Line(s0.start, p0), Arc(p0, p1, c, turn > 0), Line(p1, s1.end)]
    return f"unknown corner type {kind!r}"


def journal(d_finish: float, z_start: float, z_end: float) -> List[Vertex]:
    """Q2: a journal from a finished diameter and two axial limits."""
    return [Vertex(z_start, d_finish), Vertex(z_end, d_finish)]
