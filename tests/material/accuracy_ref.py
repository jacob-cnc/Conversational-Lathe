"""Independent analytic reference for the computational accuracy contract
(docs/build/contracts.md#computational-accuracy, N6).

Nothing here uses ``convlathe.material``: the true remaining stock is the
declared blank minus every point within the nose radius of the tool path,
evaluated from exact line and arc distances (no chords, no columns). The
error of a computed section is measured as a two-sided Hausdorff bound
between the computed and the true material boundary:

* from sampled points of the computed boundary to the nearest change of the
  true membership, and
* from sampled points of the true boundary (blank edges, offset lines, offset
  arcs, end caps) to the nearest change of the computed membership,

each by marching along eight directions. The result is an upper bound: the
true normal distance is at most the reported one (within 8 % plus the march
step), never more. Used by tests/material/test_accuracy.py and
tools/precision_study.py.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence, Tuple

Pt = Tuple[float, float]

DIRS = [(math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)) for k in range(8)]
# march schedule (mm): 0.02 um steps to 1 um, 0.1 um to 5 um, 1 um to 50 um
SCHEDULE = ([0.00002 * k for k in range(1, 51)] + [0.001 + 0.0001 * k for k in range(1, 41)]
            + [0.005 + 0.001 * k for k in range(1, 46)])


@dataclass
class Prim:
    kind: str                 # line | arc
    p: Pt
    q: Pt
    c: Optional[Pt] = None    # arc centre
    ccw: bool = False         # counter-clockwise in the (z right, r up) view = G3

    def dist(self, x: Pt) -> float:
        if self.kind == "line":
            return _dist_seg(x, self.p, self.q)
        return _dist_arc(x, self)


def _dist_seg(x: Pt, a: Pt, b: Pt) -> float:
    dz, dr = b[0] - a[0], b[1] - a[1]
    L2 = dz * dz + dr * dr
    if L2 < 1e-30:
        return math.hypot(x[0] - a[0], x[1] - a[1])
    t = ((x[0] - a[0]) * dz + (x[1] - a[1]) * dr) / L2
    t = min(1.0, max(0.0, t))
    return math.hypot(x[0] - a[0] - t * dz, x[1] - a[1] - t * dr)


def _ang(c: Pt, p: Pt) -> float:
    return math.atan2(p[1] - c[1], p[0] - c[0])


def _sweep(pr: Prim) -> Tuple[float, float]:
    """(start angle, signed sweep) of an arc prim."""
    a0, a1 = _ang(pr.c, pr.p), _ang(pr.c, pr.q)
    if pr.ccw:
        sw = (a1 - a0) % (2 * math.pi)
        if sw < 1e-12:
            sw = 2 * math.pi
    else:
        sw = -((a0 - a1) % (2 * math.pi))
        if sw > -1e-12:
            sw = -2 * math.pi
    return a0, sw


def _on_arc(pr: Prim, ang: float) -> bool:
    a0, sw = _sweep(pr)
    d = (ang - a0) % (2 * math.pi) if sw > 0 else (a0 - ang) % (2 * math.pi)
    return d <= abs(sw) + 1e-15


def _dist_arc(x: Pt, pr: Prim) -> float:
    rho = math.hypot(pr.p[0] - pr.c[0], pr.p[1] - pr.c[1])
    d_end = min(math.hypot(x[0] - pr.p[0], x[1] - pr.p[1]), math.hypot(x[0] - pr.q[0], x[1] - pr.q[1]))
    dc = math.hypot(x[0] - pr.c[0], x[1] - pr.c[1])
    if dc > 1e-15 and _on_arc(pr, _ang(pr.c, x)):
        return min(d_end, abs(dc - rho))
    return d_end


@dataclass
class Truth:
    """Blank [z_back, z_front] x [r_in, r_out] minus the nose-radius
    neighbourhood of every feed prim."""

    z_back: float
    z_front: float
    r_in: float
    r_out: float
    R: float
    prims: List[Prim] = field(default_factory=list)

    def material(self, x: Pt) -> bool:
        if not (self.z_back <= x[0] <= self.z_front and self.r_in <= x[1] <= self.r_out):
            return False
        R = self.R
        for pr in self.prims:
            if pr.dist(x) < R:
                return False
        return True

    def boundary_points(self, step: float = 0.005, window: Optional[Tuple[float, float]] = None) -> List[Pt]:
        """Samples of the true boundary: candidate curves (blank edges,
        offset lines, offset arcs, end caps) kept where they bound the true
        material (inside the blank, outside every swept disk)."""
        R = self.R
        cand: List[Pt] = []

        def seg(a: Pt, b: Pt, h: float = step):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            n = max(1, int(math.ceil(L / h)))
            cand.extend((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1))

        def circ(c: Pt, rad: float, a0: float = 0.0, sw: float = 2 * math.pi, h: float = step):
            if rad <= 0:
                return
            n = max(16, int(math.ceil(abs(sw) * rad / h)))
            cand.extend((c[0] + rad * math.cos(a0 + sw * i / n), c[1] + rad * math.sin(a0 + sw * i / n))
                        for i in range(n + 1))

        zb, zf, ri, ro = self.z_back, self.z_front, self.r_in, self.r_out
        for a, b in (((zb, ro), (zf, ro)), ((zf, ri), (zf, ro)), ((zb, ri), (zf, ri))):
            seg(a, b)
        for pr in self.prims:
            circ(pr.p, R)
            circ(pr.q, R)
            if pr.kind == "line":
                dz, dr = pr.q[0] - pr.p[0], pr.q[1] - pr.p[1]
                L = math.hypot(dz, dr)
                if L > 1e-12:
                    nz, nr = -dr / L * R, dz / L * R
                    seg((pr.p[0] + nz, pr.p[1] + nr), (pr.q[0] + nz, pr.q[1] + nr))
                    seg((pr.p[0] - nz, pr.p[1] - nr), (pr.q[0] - nz, pr.q[1] - nr))
            else:
                rho = math.hypot(pr.p[0] - pr.c[0], pr.p[1] - pr.c[1])
                a0, sw = _sweep(pr)
                circ(pr.c, rho + R, a0, sw)
                circ(pr.c, rho - R, a0, sw)
        out = []
        for x in cand:
            if window is not None and not window[0] <= x[0] <= window[1]:
                continue
            if not (zb - 1e-9 <= x[0] <= zf + 1e-9 and ri - 1e-9 <= x[1] <= ro + 1e-9):
                continue
            if any(pr.dist(x) < R - 1e-9 for pr in self.prims):
                continue
            out.append(x)
        return out


def computed_boundary_points(sec, window: Tuple[float, float], step: float = 0.005,
                             r_cap: float = 1e5) -> List[Pt]:
    """Samples of the computed material boundary: boundary lines inside each
    stored column and the risers at column edges."""
    from convlathe.material.section import CellState
    out: List[Pt] = []
    if hasattr(sec, "bands_linear"):
        bands = sec.bands_linear()
    else:                                   # constant-radius columns (before N6)
        bands = [(z0, z1, [(a, a, b, b, st) for a, b, st in ivs]) for z0, z1, ivs in sec.bands()]
    MAT = CellState.MATERIAL

    def mats_at(ivs, end):
        res = []
        for iv in ivs:
            if iv[4] != MAT:
                continue
            a, b = (iv[0], iv[2]) if end == 0 else (iv[1], iv[3])
            if b - a > 1e-12:
                res.append((a, min(b, r_cap)))
        return res

    prev_right: List[Tuple[float, float]] = []
    for z0, z1, ivs in bands:
        if z1 < window[0] or z0 > window[1]:
            prev_right = mats_at(ivs, 1)
            continue
        left = mats_at(ivs, 0)
        for a, b in _sym_diff(prev_right, left):
            n = max(2, min(200, int(math.ceil((b - a) / step))))
            out.extend((z0, a + (b - a) * i / n) for i in range(n + 1))
        w = z1 - z0
        n = max(2, min(400, int(math.ceil(w / step))))
        ts = [i / n for i in range(n + 1)]
        for iv in ivs:
            if iv[4] != MAT:
                continue
            for t in ts:
                z = z0 + w * t
                out.append((z, iv[0] + (iv[1] - iv[0]) * t))
                if iv[2] < 1e5:
                    out.append((z, iv[2] + (iv[3] - iv[2]) * t))
        prev_right = mats_at(ivs, 1)
    return [p for p in out if window[0] <= p[0] <= window[1]]


def _sym_diff(a, b):
    def diff(x, y):
        res = []
        for lo, hi in x:
            segs = [(lo, hi)]
            for ylo, yhi in y:
                nxt = []
                for s0, s1 in segs:
                    if yhi <= s0 or ylo >= s1:
                        nxt.append((s0, s1))
                        continue
                    if s0 < ylo:
                        nxt.append((s0, ylo))
                    if yhi < s1:
                        nxt.append((yhi, s1))
                segs = nxt
            res += [s for s in segs if s[1] - s[0] > 1e-12]
        return res
    return diff(a, b) + diff(b, a)


def flip_distance(member: Callable[[Pt], bool], x: Pt, limit: float = 0.05) -> float:
    """Upper bound of the distance from x to the boundary of ``member``:
    the shortest march along eight directions to a change of membership.
    ``math.inf`` when none within ``limit``."""
    m0 = member(x)
    for t in SCHEDULE:
        if t > limit:
            break
        for dz, dr in DIRS:
            if member((x[0] + dz * t, x[1] + dr * t)) != m0:
                return t
    return math.inf


@dataclass
class Report:
    worst_computed_to_true: float
    at_computed: Optional[Pt]
    worst_true_to_computed: float
    at_true: Optional[Pt]
    n_computed: int
    n_true: int

    @property
    def worst(self) -> float:
        return max(self.worst_computed_to_true, self.worst_true_to_computed)


def hausdorff(sec, truth: Truth, window: Tuple[float, float], step: float = 0.005,
              limit: float = 0.05) -> Report:
    from convlathe.material.section import CellState

    def comp(x):
        return sec.state(x[0], x[1]) is CellState.MATERIAL

    cpts = computed_boundary_points(sec, window, step)
    tpts = truth.boundary_points(step, window)
    w1, a1 = 0.0, None
    for x in cpts:
        d = flip_distance(truth.material, x, limit)
        if d > w1:
            w1, a1 = d, x
    w2, a2 = 0.0, None
    for x in tpts:
        d = flip_distance(comp, x, limit)
        if d > w2:
            w2, a2 = d, x
    return Report(w1, a1, w2, a2, len(cpts), len(tpts))


# ---- building scenarios ---------------------------------------------------

def moves_for(path: Sequence[Prim]):
    """Feed moves (and a leading rapid to the start) for a prim path."""
    from convlathe.plan.moves import Move, MoveKind
    out = []
    pos = None
    for pr in path:
        if pos is None or math.hypot(pr.p[0] - pos[0], pr.p[1] - pos[1]) > 1e-12:
            out.append(Move(MoveKind.RAPID, pr.p, removes=False))
        if pr.kind == "line":
            out.append(Move(MoveKind.FEED, pr.q))
        else:
            out.append(Move(MoveKind.ARC_CCW if pr.ccw else MoveKind.ARC_CW, pr.q, center=pr.c))
        pos = pr.q
    return out


def section_for(truth: Truth, dz: float = 0.05, section_cls=None):
    """A Section holding the declared blank, before any cut."""
    from convlathe.material.section import CellState, Section
    cls = section_cls or Section
    z_min, z_max = truth.z_back - 5.0, truth.z_front + 5.0
    sec = cls(z_min, z_max, dz)
    sec.set_region(truth.z_back, truth.z_front, 0.0, 1e6, CellState.AIR)
    sec.set_region(truth.z_back, truth.z_front, truth.r_in, truth.r_out, CellState.MATERIAL)
    sec.set_region(truth.z_front, z_max, 0.0, 1e6, CellState.AIR)
    sec.set_region(z_min, truth.z_back, 0.0, 1e6, CellState.AIR)
    return sec


def nose(R: float):
    from convlathe.material.cutter import Component, Cutter
    return Cutter([Component("nose", True, radius=R)], kind="test")
