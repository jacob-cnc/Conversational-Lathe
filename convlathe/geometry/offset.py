"""Offset an open chain of lines and arcs (nose-radius compensation, leave).

``offset_chain(chain, d)`` offsets to the LEFT of the direction of travel for
d > 0. Joins: tangent joints pass through; on the outside of a corner a
rounding arc about the original vertex is inserted; on the inside the two
offsets are trimmed to their intersection. Segments whose offset collapses
(an arc smaller than the offset) are removed and reported.

Global self-intersections (a recess narrower than twice the offset) are
detected and reported, not repaired: the planner must refuse or split there.
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from .entities import (Arc, Chain, Line, Pt, Seg, add, close, cross, dist, dot,
                       left, mul, norm, sub, unit)


def _line_line(a: Line, b: Line) -> Optional[Pt]:
    p, r = a.start, sub(a.end, a.start)
    q, s = b.start, sub(b.end, b.start)
    den = cross(r, s)
    if abs(den) < 1e-12:
        return None
    t = cross(sub(q, p), s) / den
    return add(p, mul(r, t))


def _line_circle(l: Line, c: Pt, R: float) -> List[Pt]:
    d = sub(l.end, l.start)
    f = sub(l.start, c)
    A = dot(d, d)
    B = 2 * dot(f, d)
    C = dot(f, f) - R * R
    disc = B * B - 4 * A * C
    if A < 1e-18 or disc < -1e-12:
        return []
    disc = math.sqrt(max(0.0, disc))
    return [add(l.start, mul(d, (-B + sgn * disc) / (2 * A))) for sgn in (-1, 1)]


def _circle_circle(c0: Pt, r0: float, c1: Pt, r1: float) -> List[Pt]:
    dd = dist(c0, c1)
    if dd < 1e-12 or dd > r0 + r1 + 1e-9 or dd < abs(r0 - r1) - 1e-9:
        return []
    a = (r0 * r0 - r1 * r1 + dd * dd) / (2 * dd)
    h = math.sqrt(max(0.0, r0 * r0 - a * a))
    u = unit(sub(c1, c0))
    m = add(c0, mul(u, a))
    n = left(u)
    return [add(m, mul(n, h)), add(m, mul(n, -h))]


def _intersect(a: Seg, b: Seg, near: Pt) -> Optional[Pt]:
    if isinstance(a, Line) and isinstance(b, Line):
        return _line_line(a, b)
    if isinstance(a, Line) and isinstance(b, Arc):
        cands = _line_circle(a, b.center, b.radius)
    elif isinstance(a, Arc) and isinstance(b, Line):
        cands = _line_circle(b, a.center, a.radius)
    else:
        cands = _circle_circle(a.center, a.radius, b.center, b.radius)
    if not cands:
        return None
    return min(cands, key=lambda p: dist(p, near))


def offset_chain(chain: Chain, d: float) -> Tuple[Chain, List[str]]:
    problems: List[str] = []
    if abs(d) < 1e-12:
        return Chain(list(chain.segs)), problems
    offs: List[Tuple[Seg, Seg]] = []  # (original, offset)
    for i, s in enumerate(chain.segs):
        o = s.offset(d)
        if o is None:
            problems.append(f"segment {i} ({s.kind}) collapses at offset {abs(d):.4f}")
            continue
        offs.append((s, o))
    if not offs:
        return Chain([]), problems + ["entire chain collapsed"]
    out: List[Seg] = [offs[0][1]]
    for (s0, _), (s1, o1) in zip(offs, offs[1:]):
        prev = out[-1]
        v = s0.end if close(s0.end, s1.start) else s1.start
        if close(prev.end, o1.start, 1e-7):
            out.append(o1)
            continue
        turn = cross(s0.tangent_at_end(), s1.tangent_at_start())
        outside = (turn < 0) if d > 0 else (turn > 0)
        if outside or abs(turn) < 1e-12:
            # convex for this side: round about the original vertex
            out.append(Arc(prev.end, o1.start, v, ccw=(turn > 0)))
            out.append(o1)
        else:
            p = _intersect(prev, o1, v)
            if p is None:
                problems.append("could not trim an inside corner; joined directly")
                out.append(Line(prev.end, o1.start))
                out.append(o1)
                continue
            out[-1] = prev.with_ends(prev.start, p)
            out.append(o1.with_ends(p, o1.end))
    # drop degenerate pieces left by trimming
    cleaned = [s for s in out if s.length > 1e-9]
    res = Chain(cleaned)
    if _self_intersects(res):
        problems.append("offset self-intersects: a recess is narrower than the tool allows")
    return res, problems


def _self_intersects(chain: Chain) -> bool:
    pts = chain.polyline(0.02)
    n = len(pts)
    if n > 1500:
        return False
    for i in range(n - 1):
        a0, a1 = pts[i], pts[i + 1]
        for j in range(i + 2, n - 1):
            b0, b1 = pts[j], pts[j + 1]
            if _seg_cross(a0, a1, b0, b1):
                return True
    return False


def _seg_cross(p1, p2, p3, p4) -> bool:
    d1 = cross(sub(p4, p3), sub(p1, p3))
    d2 = cross(sub(p4, p3), sub(p2, p3))
    d3 = cross(sub(p2, p1), sub(p3, p1))
    d4 = cross(sub(p2, p1), sub(p4, p1))
    return (d1 * d2 < -1e-12) and (d3 * d4 < -1e-12)
