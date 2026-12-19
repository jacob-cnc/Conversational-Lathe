"""Lines, arcs and chains in the (z, r) plane."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple, Union

Pt = Tuple[float, float]  # (z, r)
EPS = 1e-9
# Shared joining tolerance (mm, R7-Q5): two section ends closer than this are
# the same point. Anything further apart is a gap, reported with its size and
# endpoints and never bridged. Well inside the 0.001 mm computational-accuracy
# contract (docs/build/contracts.md#computational-accuracy).
JOIN_TOL = 1e-6


def sub(a: Pt, b: Pt) -> Pt:
    return (a[0] - b[0], a[1] - b[1])


def add(a: Pt, b: Pt) -> Pt:
    return (a[0] + b[0], a[1] + b[1])


def mul(a: Pt, k: float) -> Pt:
    return (a[0] * k, a[1] * k)


def dot(a: Pt, b: Pt) -> float:
    return a[0] * b[0] + a[1] * b[1]


def cross(a: Pt, b: Pt) -> float:
    return a[0] * b[1] - a[1] * b[0]


def norm(a: Pt) -> float:
    return math.hypot(a[0], a[1])


def unit(a: Pt) -> Pt:
    n = norm(a)
    if n < EPS:
        return (0.0, 0.0)
    return (a[0] / n, a[1] / n)


def left(a: Pt) -> Pt:
    """Rotate a direction 90 degrees counter-clockwise."""
    return (-a[1], a[0])


def dist(a: Pt, b: Pt) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def close(a: Pt, b: Pt, tol: float = 1e-7) -> bool:
    return dist(a, b) <= tol


@dataclass(frozen=True)
class Line:
    start: Pt
    end: Pt

    kind = "line"

    @property
    def length(self) -> float:
        return dist(self.start, self.end)

    def tangent_at_start(self) -> Pt:
        return unit(sub(self.end, self.start))

    def tangent_at_end(self) -> Pt:
        return self.tangent_at_start()

    def point_at(self, t: float) -> Pt:
        return add(self.start, mul(sub(self.end, self.start), t))

    def sample(self, tol: float = 0.01) -> List[Pt]:
        return [self.start, self.end]

    def reversed(self) -> "Line":
        return Line(self.end, self.start)

    def offset(self, d: float) -> Optional["Line"]:
        n = left(self.tangent_at_start())
        return Line(add(self.start, mul(n, d)), add(self.end, mul(n, d)))

    def translated(self, v: Pt) -> "Line":
        return Line(add(self.start, v), add(self.end, v))

    def with_ends(self, s: Pt, e: Pt) -> "Line":
        return Line(s, e)

    def to_dict(self) -> dict:
        return {"type": "line", "start": list(self.start), "end": list(self.end)}


@dataclass(frozen=True)
class Arc:
    """Circular arc. ``ccw`` is counter-clockwise in the (z right, r up) view,
    which is G3 in LinuxCNC G18 (Y points toward the viewer)."""

    start: Pt
    end: Pt
    center: Pt
    ccw: bool

    kind = "arc"

    @property
    def radius(self) -> float:
        return dist(self.start, self.center)

    def _angles(self) -> Tuple[float, float, float]:
        a0 = math.atan2(self.start[1] - self.center[1], self.start[0] - self.center[0])
        a1 = math.atan2(self.end[1] - self.center[1], self.end[0] - self.center[0])
        sweep = a1 - a0
        if self.ccw:
            while sweep <= EPS:
                sweep += 2 * math.pi
        else:
            while sweep >= -EPS:
                sweep -= 2 * math.pi
        if close(self.start, self.end):
            sweep = 2 * math.pi if self.ccw else -2 * math.pi
        return a0, a1, sweep

    @property
    def sweep(self) -> float:
        return self._angles()[2]

    @property
    def length(self) -> float:
        return abs(self.sweep) * self.radius

    def point_at(self, t: float) -> Pt:
        a0, _, sw = self._angles()
        a = a0 + sw * t
        r = self.radius
        return (self.center[0] + r * math.cos(a), self.center[1] + r * math.sin(a))

    def _tangent(self, p: Pt) -> Pt:
        rad = unit(sub(p, self.center))
        return left(rad) if self.ccw else mul(left(rad), -1)

    def tangent_at_start(self) -> Pt:
        return self._tangent(self.start)

    def tangent_at_end(self) -> Pt:
        return self._tangent(self.end)

    def sample(self, tol: float = 0.01) -> List[Pt]:
        r = self.radius
        sw = abs(self.sweep)
        if r < EPS:
            return [self.start, self.end]
        step = 2 * math.acos(max(-1.0, min(1.0, 1 - tol / r))) if tol < r else math.pi / 4
        n = max(2, int(math.ceil(sw / max(step, 1e-6))) + 1)
        pts = [self.point_at(i / (n - 1)) for i in range(n)]
        pts[0], pts[-1] = self.start, self.end
        return pts

    def contains_angle(self, p: Pt) -> bool:
        a0, _, sw = self._angles()
        a = math.atan2(p[1] - self.center[1], p[0] - self.center[0])
        d = a - a0
        if sw > 0:
            d = d % (2 * math.pi)
            return d <= sw + 1e-9
        d = (-d) % (2 * math.pi)
        return d <= -sw + 1e-9

    def reversed(self) -> "Arc":
        return Arc(self.end, self.start, self.center, not self.ccw)

    def offset(self, d: float) -> Optional["Arc"]:
        # left normal points toward the centre on a CCW arc
        r = self.radius + (-d if self.ccw else d)
        if r <= 1e-6:
            return None
        def mv(p):
            u = unit(sub(p, self.center))
            return add(self.center, mul(u, r))
        return Arc(mv(self.start), mv(self.end), self.center, self.ccw)

    def translated(self, v: Pt) -> "Arc":
        return Arc(add(self.start, v), add(self.end, v), add(self.center, v), self.ccw)

    def with_ends(self, s: Pt, e: Pt) -> "Arc":
        return Arc(s, e, self.center, self.ccw)

    def to_dict(self) -> dict:
        return {"type": "arc", "start": list(self.start), "end": list(self.end),
                "center": list(self.center), "ccw": self.ccw}


Seg = Union[Line, Arc]


def seg_from_dict(d: dict) -> Seg:
    if d["type"] == "line":
        return Line(tuple(d["start"]), tuple(d["end"]))
    return Arc(tuple(d["start"]), tuple(d["end"]), tuple(d["center"]), bool(d["ccw"]))


def arc_from_radius(start: Pt, end: Pt, radius: float, ccw: bool, large: bool = False) -> Arc:
    """Arc through two points with a given radius; ``large`` picks the >180° branch."""
    chord = dist(start, end)
    if chord < EPS:
        raise ValueError("arc endpoints coincide")
    if radius < chord / 2 - 1e-9:
        raise ValueError(f"radius {radius:.4f} is smaller than half the chord {chord/2:.4f}")
    h = math.sqrt(max(0.0, radius * radius - chord * chord / 4))
    mid = mul(add(start, end), 0.5)
    u = unit(sub(end, start))
    n = left(u)
    # For a CCW minor arc the centre is to the left of start->end.
    sign = 1 if ccw else -1
    if large:
        sign = -sign
    center = add(mid, mul(n, sign * h))
    return Arc(start, end, center, ccw)


class Chain:
    """An ordered, connected list of segments."""

    def __init__(self, segs: Iterable[Seg]):
        self.segs: List[Seg] = list(segs)

    def __iter__(self):
        return iter(self.segs)

    def __len__(self):
        return len(self.segs)

    @property
    def start(self) -> Pt:
        return self.segs[0].start

    @property
    def end(self) -> Pt:
        return self.segs[-1].end

    def polyline(self, tol: float = 0.005) -> List[Pt]:
        pts: List[Pt] = []
        for s in self.segs:
            sp = s.sample(tol)
            if pts and close(pts[-1], sp[0]):
                sp = sp[1:]
            pts.extend(sp)
        return pts

    def bounds(self) -> Tuple[float, float, float, float]:
        pts = self.polyline()
        zs = [p[0] for p in pts]
        rs = [p[1] for p in pts]
        return min(zs), max(zs), min(rs), max(rs)

    def reversed(self) -> "Chain":
        return Chain([s.reversed() for s in reversed(self.segs)])

    def translated(self, v: Pt) -> "Chain":
        return Chain([s.translated(v) for s in self.segs])

    def length(self) -> float:
        return sum(s.length for s in self.segs)

    def to_list(self) -> list:
        return [s.to_dict() for s in self.segs]

    @classmethod
    def from_list(cls, data: list) -> "Chain":
        return cls(seg_from_dict(d) for d in data)


def polyline_r_crossings(pts: Sequence[Pt], r: float) -> List[float]:
    """Z values where a polyline crosses the horizontal r = const."""
    out = []
    for a, b in zip(pts, pts[1:]):
        if (a[1] - r) * (b[1] - r) < 0 or (abs(a[1] - r) < 1e-12 and abs(b[1] - r) > 1e-12):
            t = (r - a[1]) / (b[1] - a[1])
            out.append(a[0] + t * (b[0] - a[0]))
    return out


def polyline_extreme_r_at_z(pts: Sequence[Pt], z: float, use_max: bool = True) -> Optional[float]:
    """Largest (or smallest) r of a polyline at axial position z, None if not spanned."""
    vals = []
    for a, b in zip(pts, pts[1:]):
        lo, hi = min(a[0], b[0]), max(a[0], b[0])
        if lo - 1e-9 <= z <= hi + 1e-9:
            if abs(b[0] - a[0]) < 1e-12:
                vals.extend([a[1], b[1]])
            else:
                t = (z - a[0]) / (b[0] - a[0])
                vals.append(a[1] + t * (b[1] - a[1]))
    if not vals:
        return None
    return max(vals) if use_max else min(vals)
