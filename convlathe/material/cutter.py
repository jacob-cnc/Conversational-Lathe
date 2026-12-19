"""Cutter envelope in the section plane (architecture A4).

A tool is modelled as a few components placed relative to the nose centre
(the plan's (z, r) position):

* ``nose``   the nose disk (removes material);
* ``edge``   the insert or blade body above the nose (removes material, so a
  pass never leaves a phantom ring above the nose disk);
* ``end_edge`` the trailing end (minor) edge of turning tools (removes
  material; ``assumed`` when its length or angle is an estimate);
* ``holder`` the holder or bar beyond the insert. It never removes material:
  material it meets is a collision. When the tool record gives no holder
  geometry, a conservative column above the insert is assumed and every
  contact it reports says ``assumed``.

Components are disks or convex polygons. Optional per-tool overrides live in
``ProjectTool.extra``:

    "edge_length": mm of insert body beyond the nose centre (default 12.7)
    "end_edge", "end_angle": trailing end edge of turning tools; when absent it
              is derived from the insert designation and "kappa"
              (tools/edges.py), else 3 mm at 3 deg (assumed)
    "holder": {"z0": .., "z1": .., "r0": .., "r1": ..}   relative to the nose
              centre, r measured outward for OD tools and inward for ID tools
    "ref_corner": "back" | "front"   which blade corner the plan's nose
              centre is on for groove/part tools (default "back" = -Z corner)
"""

from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass
from typing import List, Optional, Tuple

Pt = Tuple[float, float]
FAR = 1.0e4          # "outward to infinity" for polygons, mm (kept finite for precision)
DEFAULT_EDGE = 12.7  # half-inch insert body
DEFAULT_NR = 0.2
DEFAULT_END_EDGE = 3.0   # mm of end edge behind the nose (turning tools)
DEFAULT_END_ANGLE = 3.0  # degrees the end edge rises away from the work


@dataclass
class Component:
    name: str                       # nose | edge | holder
    removes: bool
    radius: float = 0.0             # disk radius when ``poly`` is None
    center: Pt = (0.0, 0.0)         # disk centre relative to the nose centre
    poly: Optional[List[Pt]] = None  # convex polygon relative to the nose centre
    assumed: bool = False           # geometry is a default, not a tool fact

    def z_extent(self) -> Tuple[float, float]:
        if self.poly is None:
            return self.center[0] - self.radius, self.center[0] + self.radius
        zs = [p[0] for p in self.poly]
        return min(zs), max(zs)


@dataclass
class Cutter:
    components: List[Component]
    internal: bool = False
    holder_modeled: bool = False
    kind: str = "turn_od"

    def z_extent(self) -> Tuple[float, float]:
        lo = min(c.z_extent()[0] for c in self.components)
        hi = max(c.z_extent()[1] for c in self.components)
        return lo, hi


def _rect(z0, z1, r0, r1) -> List[Pt]:
    return [(z0, r0), (z1, r0), (z1, r1), (z0, r1)]


def cutter_for(tool) -> Cutter:
    """Build the envelope for a ProjectTool (or None: a bare default nose)."""
    if tool is None:
        return Cutter([Component("nose", True, radius=DEFAULT_NR)], kind="unknown")
    if hasattr(tool, "extra") and hasattr(tool, "kind"):
        from ..tools.kinds import effective
        tool = effective(tool)            # TE-4: fields of another kind never shape the cutter
    nr = max(float(getattr(tool, "nose_radius", 0.0) or 0.0), 1e-3)
    kind = getattr(tool, "kind", "turn_od") or "turn_od"
    extra = dict(getattr(tool, "extra", {}) or {})
    if hasattr(tool, "blade_ref"):
        extra["_blade_ref"] = tool.blade_ref()   # resolved once from Q / reference (L-W3.5)
    internal = bool(getattr(tool, "internal", False))
    sgn = -1.0 if internal else 1.0       # outward (OD) or inward (ID)
    L = float(extra.get("edge_length", DEFAULT_EDGE))
    comps: List[Component] = []

    if kind == "drill":
        D = float(getattr(tool, "diameter", None) or 2 * nr)
        pa = math.radians(float(getattr(tool, "point_angle", None) or 118.0))
        tip = (D / 2) / math.tan(pa / 2)
        flute = float(getattr(tool, "reach", None) or 10 * D)
        comps.append(Component("edge", True, poly=[(0, 0), (tip, D / 2), (tip + flute, D / 2),
                                                    (tip + flute, 0)]))
        holder = extra.get("holder")
        if holder:
            comps.append(_holder(holder, 1.0))
        return Cutter(comps, internal=False, holder_modeled=bool(holder), kind=kind)

    width = getattr(tool, "width", None)
    if kind == "groove_face" and width:
        # Face grooving (TE-2): the blade spans radially and plunges along -Z;
        # its position relative to the plan point comes from the one
        # reference conversion (tools.face_blade), with each front corner's
        # own radius. The insert body and holder trail in +Z.
        from ..tools.face_blade import FaceBlade
        fb = FaceBlade.of(tool)
        w = float(width)
        ri, ro = min(max(fb.r_inner, 1e-3), w / 2), min(max(fb.r_outer, 1e-3), w / 2)
        dz, dr = fb.blade_at((0.0, 0.0))          # blade front / inner edge relative to the plan point
        rm = max(ri, ro)
        comps.append(Component("nose", True, radius=ri, center=(dz + ri, dr + ri)))
        comps.append(Component("nose", True, radius=ro, center=(dz + ro, dr + w - ro)))
        if w - ri - ro > 1e-9:
            comps.append(Component("nose", True, poly=_rect(dz, dz + rm, dr + ri, dr + w - ro)))
        if rm - ri > 1e-9:
            comps.append(Component("nose", True, poly=_rect(dz + ri, dz + rm, dr, dr + ri)))
        if rm - ro > 1e-9:
            comps.append(Component("nose", True, poly=_rect(dz + ro, dz + rm, dr + w - ro, dr + w)))
        comps.append(Component("edge", True, poly=_rect(dz + rm, dz + L, dr, dr + w)))
        holder = extra.get("holder")
        if holder:
            comps.append(_holder(holder, 1.0))
        else:
            comps.append(Component("holder", False, poly=_rect(dz + L, FAR, dr, dr + w), assumed=True))
        return Cutter(comps, internal=False, holder_modeled=bool(holder), kind=kind)
    lift = 0.0
    if kind in ("groove_od", "groove_id", "part") and width:
        w = max(float(width), 2 * nr)
        span = w - 2 * nr
        ref = extra.get("_blade_ref") or extra.get("ref_corner", "back")
        z_off = {"back": 0.0, "front": -span, "center": -span / 2.0}.get(ref, 0.0)
        a, b = z_off, z_off + span
        comps.append(Component("nose", True, radius=nr, center=(a, 0.0)))
        if span > 1e-9:
            comps.append(Component("nose", True, radius=nr, center=(b, 0.0)))
            comps.append(Component("nose", True, poly=_rect(a, b, -sgn * nr, 0.0)
                                   if sgn > 0 else _rect(a, b, 0.0, nr)))
        ez0, ez1 = a - nr, b + nr
    else:
        ez0, ez1 = -nr, nr
        if kind in ("thread_od", "thread_id"):
            # threading moves are planned at the tool point (ref="tip",
            # planners/thread.py) with the same effective tip the planner uses
            # for depth (threads.pd_target.effective_tip, T7)
            from ..threads.pd_target import effective_tip
            tip = effective_tip(tool)
            if tip.flat:
                h = max(L, 1.0)
                spread = h * math.tan(tip.half)
                w = tip.flat / 2.0
                comps.append(Component("nose", True, poly=[(-w, 0.0), (w, 0.0), (w + spread, sgn * h),
                                                           (-w - spread, sgn * h)]))
                lift, ez0, ez1 = h, -w - spread, w + spread
            else:
                tr = max(tip.radius, 1e-3)
                comps.append(Component("nose", True, radius=tr, center=(0.0, sgn * tr)))
                lift, ez0, ez1 = tr, -tr, tr
        else:
            comps.append(Component("nose", True, radius=nr))
        if kind in ("turn_od", "bore", "form", "custom"):
            comps.append(_end_edge(tool, nr, L, sgn, extra))
    comps.append(Component("edge", True, poly=_rel_strip(ez0, ez1, lift, L + lift, sgn)))

    holder = extra.get("holder")
    if holder:
        comps.append(_holder(holder, sgn))
    else:
        comps.append(Component("holder", False, poly=_rel_strip(ez0, ez1, L + lift, FAR, sgn),
                               assumed=True))
    return Cutter(comps, internal=internal, holder_modeled=bool(holder), kind=kind)


def _end_edge(tool, nr, L, sgn, extra) -> Component:
    """Trailing end (minor) edge: the physical segment from the nose tangent
    point to the end of the usable edge (tools.edges.end_edge, shared with
    the preview, reach limits and roughing), plus the insert body above it
    up to the edge height. It is what clears the slab between radial (X)
    roughing layers (W1-Q1). ``assumed`` when the direction or the length is
    an estimate (UX-B3): such an edge suggests contacts but cannot prove
    them, nor prove a clearance."""
    from ..tools.edges import end_edge
    em = end_edge(tool)
    (tz, tr), (ez, er) = em.tangent, em.end
    top = sgn * max(L, abs(er) + 0.1, abs(tr) + 0.1)
    pts = [(0.0, 0.0), (tz, tr), (ez, er), (ez, top), (0.0, top)]
    return Component("end_edge", True, poly=pts, assumed=bool(em.assumed))


def _rel_strip(z0, z1, d0, d1, sgn) -> List[Pt]:
    """Rectangle from d0 to d1 away from the nose centre, outward (sgn=+1) or inward."""
    r0, r1 = sorted((sgn * d0, sgn * d1))
    return _rect(z0, z1, r0, r1)


def _holder(h: dict, sgn: float) -> Component:
    r0, r1 = sorted((sgn * float(h.get("r0", DEFAULT_EDGE)), sgn * float(h.get("r1", FAR))))
    return Component("holder", False, poly=_rect(float(h["z0"]), float(h["z1"]), r0, r1))


# ---- swept spans ---------------------------------------------------------

def hull(points: List[Pt]) -> List[Pt]:
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cr(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: List[Pt] = []
    for p in pts:
        while len(lower) >= 2 and cr(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: List[Pt] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cr(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def poly_span(h: List[Pt], z: float) -> Optional[Tuple[float, float]]:
    """Radial interval where the vertical line at z meets convex polygon h."""
    lo, hi = math.inf, -math.inf
    n = len(h)
    for i in range(n):
        p, q = h[i], h[(i + 1) % n]
        if abs(q[0] - p[0]) < 1e-12:
            if abs(z - p[0]) < 1e-9:
                lo, hi = min(lo, p[1], q[1]), max(hi, p[1], q[1])
            continue
        if min(p[0], q[0]) - 1e-12 <= z <= max(p[0], q[0]) + 1e-12:
            t = (z - p[0]) / (q[0] - p[0])
            r = p[1] + t * (q[1] - p[1])
            lo, hi = min(lo, r), max(hi, r)
    return (lo, hi) if lo <= hi else None


def capsule_span(a: Pt, b: Pt, nr: float, z: float) -> Optional[Tuple[float, float]]:
    """Radial interval of a disk of radius nr swept along a-b, at axial z."""
    lo, hi = math.inf, -math.inf
    for p in (a, b):
        dzp = z - p[0]
        if abs(dzp) <= nr:
            h = math.sqrt(max(0.0, nr * nr - dzp * dzp))
            lo, hi = min(lo, p[1] - h), max(hi, p[1] + h)
    dz, dr = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dz, dr)
    if L > 1e-12:
        nz, nrr = -dr / L, dz / L
        for s in (-1, 1):
            p0 = (a[0] + s * nr * nz, a[1] + s * nr * nrr)
            p1 = (b[0] + s * nr * nz, b[1] + s * nr * nrr)
            if abs(p1[0] - p0[0]) > 1e-12 and min(p0[0], p1[0]) <= z <= max(p0[0], p1[0]):
                t = (z - p0[0]) / (p1[0] - p0[0])
                r = p0[1] + t * (p1[1] - p0[1])
                lo, hi = min(lo, r), max(hi, r)
        if abs(dz) < 1e-12 and abs(z - a[0]) <= nr:
            h = math.sqrt(max(0.0, nr * nr - (z - a[0]) ** 2))
            lo = min(lo, min(a[1], b[1]) - h)
            hi = max(hi, max(a[1], b[1]) + h)
    return (lo, hi) if lo <= hi else None


class SweptComponent:
    """One component swept along one straight segment, ready for column queries."""

    def __init__(self, comp: Component, a: Pt, b: Pt):
        self.comp = comp
        if comp.poly is None:
            c = comp.center
            self.a = (a[0] + c[0], a[1] + c[1])
            self.b = (b[0] + c[0], b[1] + c[1])
            self.hull = None
            self.z0 = min(self.a[0], self.b[0]) - comp.radius
            self.z1 = max(self.a[0], self.b[0]) + comp.radius
            # the two offset lines of the capsule, each as (z0, r0, z1, r1) with z0 < z1
            self._lines = []
            R = comp.radius
            dz, dr = self.b[0] - self.a[0], self.b[1] - self.a[1]
            L = math.hypot(dz, dr)
            if L > 1e-12 and abs(dz) > 1e-12:
                nz, nr = -dr / L * R, dz / L * R
                for sg in (-1.0, 1.0):
                    p0 = (self.a[0] + sg * nz, self.a[1] + sg * nr)
                    p1 = (self.b[0] + sg * nz, self.b[1] + sg * nr)
                    if p0[0] > p1[0]:
                        p0, p1 = p1, p0
                    self._lines.append((p0[0], p0[1], p1[0], p1[1]))
        else:
            pts = [(a[0] + p[0], a[1] + p[1]) for p in comp.poly]
            pts += [(b[0] + p[0], b[1] + p[1]) for p in comp.poly]
            self.hull = hull(pts)
            self.z0 = min(p[0] for p in self.hull)
            self.z1 = max(p[0] for p in self.hull)
            self._chains = _chains(self.hull)

    # ---- exact queries for the material section (N6) ---------------------
    def knots(self) -> List[float]:
        """Axial positions where the swept boundary changes piece: hull
        vertices, or the disk centres and line tangent points of a capsule.
        Between knots a polygon's boundaries are straight lines."""
        if self.hull is not None:
            return sorted({p[0] for p in self.hull})
        R = self.comp.radius
        A, B = self.a, self.b
        ks = {A[0], B[0], self.z0, self.z1}
        L = math.hypot(B[0] - A[0], B[1] - A[1])
        if L > 1e-12:
            nz = -(B[1] - A[1]) / L            # normal of the segment, z component
            for c in (A, B):
                ks.add(c[0] + R * nz)
                ks.add(c[0] - R * nz)
        return sorted(k for k in ks if self.z0 <= k <= self.z1)

    def arc_points(self, tol: float) -> List[float]:
        """Axial positions splitting the capsule's end arcs into pieces whose
        chords lie within ``tol`` of the arc (none for polygons)."""
        if self.hull is not None:
            return []
        R = self.comp.radius
        if R <= tol:
            return []
        step = 2.0 * math.acos(1.0 - tol / R)
        n = max(2, int(math.ceil(math.pi / step)))
        out = set()
        for c in (self.a, self.b):
            for j in range(1, n):
                out.add(c[0] + R * math.cos(math.pi * j / n))
        return sorted(out)

    def breaks(self, tol: float) -> List[float]:
        key = ("_breaks", tol)
        got = getattr(self, "_bk", None)
        if got is not None and got[0] == key:
            return got[1]
        b = sorted(set(self.knots()) | set(self.arc_points(tol)))
        self._bk = (key, b)
        return b

    def lo_hi(self, z: float) -> Tuple[float, float]:
        """Radial span at z, z clamped into [z0, z1] (never None)."""
        z = min(max(z, self.z0), self.z1)
        if self.hull is None:
            R = self.comp.radius
            lo, hi = math.inf, -math.inf
            lim = R * (1 + 1e-12) + 1e-15
            for cz, cr in (self.a, self.b):
                d = z - cz
                if -lim <= d <= lim:
                    h = R * R - d * d
                    h = math.sqrt(h) if h > 0.0 else 0.0
                    if cr - h < lo:
                        lo = cr - h
                    if cr + h > hi:
                        hi = cr + h
            for z0, r0, z1, r1 in self._lines:
                if z0 <= z <= z1:
                    r = r0 + (z - z0) / (z1 - z0) * (r1 - r0)
                    if r < lo:
                        lo = r
                    if r > hi:
                        hi = r
            if lo > hi:                       # only at the extreme, within rounding
                c = self.a if abs(z - self.a[0]) < abs(z - self.b[0]) else self.b
                return c[1], c[1]
            return lo, hi
        if self._chains is None:
            sp = poly_span(self.hull, z)
            return sp if sp is not None else (self.hull[0][1], self.hull[0][1])
        (lz, lr), (uz, ur) = self._chains
        return _chain_at(lz, lr, z, min), _chain_at(uz, ur, z, max)

    def chord_gaps(self, za: float, zb: float, ends=None) -> Tuple[float, float]:
        """Largest radial gap between the straight lines through the span's
        end values at za and zb and the true lower / upper boundary in
        between (zero on straight pieces). Within [za, zb] the boundary must
        be one piece (columns are split at ``knots``). Shifting the lower
        line down and the upper line up by these gaps makes the band contain
        the swept disk; the shifted lines stay within the arc's sagitta of it,
        normal to the boundary."""
        if self.hull is not None or zb - za < 1e-12:
            return 0.0, 0.0
        R = self.comp.radius
        zm = 0.5 * (za + zb)
        if ends is None:
            l0, h0 = self.lo_hi(za)
            l1, h1 = self.lo_hi(zb)
        else:
            l0, h0, l1, h1 = ends
        lm, hm = self.lo_hi(zm)
        if abs(0.5 * (l0 + l1) - lm) < 1e-12 and abs(0.5 * (h0 + h1) - hm) < 1e-12:
            return 0.0, 0.0                   # both boundaries straight here
        m_lo = (l1 - l0) / (zb - za)
        m_hi = (h1 - h0) / (zb - za)
        gl = gh = 0.0
        for c in (self.a, self.b):
            if abs(zm - c[0]) > R:
                continue
            h = math.sqrt(max(0.0, R * R - (zm - c[0]) ** 2))
            if abs(c[1] - h - lm) < 1e-9:              # lower arc of this disk forms lo
                u = m_lo * R / math.sqrt(1 + m_lo * m_lo)
                if za - 1e-12 <= c[0] + u <= zb + 1e-12:
                    f = c[1] - R / math.sqrt(1 + m_lo * m_lo)
                    gl = max(gl, l0 + m_lo * (c[0] + u - za) - f)
            if abs(c[1] + h - hm) < 1e-9:              # upper arc forms hi
                u = -m_hi * R / math.sqrt(1 + m_hi * m_hi)
                if za - 1e-12 <= c[0] + u <= zb + 1e-12:
                    f = c[1] + R / math.sqrt(1 + m_hi * m_hi)
                    gh = max(gh, f - (h0 + m_hi * (c[0] + u - za)))
        return max(0.0, gl), max(0.0, gh)

    @property
    def r_bounds(self) -> Tuple[float, float]:
        if self.hull is not None:
            return min(p[1] for p in self.hull), max(p[1] for p in self.hull)
        R = self.comp.radius
        return min(self.a[1], self.b[1]) - R, max(self.a[1], self.b[1]) + R

    def span(self, z: float) -> Optional[Tuple[float, float]]:
        if z < self.z0 - 1e-12 or z > self.z1 + 1e-12:
            return None
        if self.hull is None:
            return capsule_span(self.a, self.b, self.comp.radius, z)
        if self._chains is None:
            return poly_span(self.hull, z)
        (lz, lr), (uz, ur) = self._chains
        return _chain_at(lz, lr, z, min), _chain_at(uz, ur, z, max)


def _chains(h: List[Pt]):
    """Lower and upper chains of a convex polygon as (zs, rs), z ascending
    (a vertical end edge appears as two points at one z). None when the hull
    is degenerate (fewer than three points)."""
    if len(h) < 3:
        return None
    pts = sorted(h)
    a, b = pts[0], pts[-1]

    def side(p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

    lower = [a] + [p for p in pts[1:-1] if side(p) < 0] + [b]
    upper = [a] + [p for p in pts[1:-1] if side(p) > 0] + [b]
    # vertical end edges: the extreme z may hold two hull points
    zl = [p for p in pts if abs(p[0] - a[0]) < 1e-12]
    zr = [p for p in pts if abs(p[0] - b[0]) < 1e-12]
    if len(zl) > 1:
        lower[0] = min(zl, key=lambda p: p[1])
        upper[0] = max(zl, key=lambda p: p[1])
    if len(zr) > 1:
        lower[-1] = min(zr, key=lambda p: p[1])
        upper[-1] = max(zr, key=lambda p: p[1])
    lower = _dedupe_z(lower)
    upper = _dedupe_z(upper)
    return ([p[0] for p in lower], [p[1] for p in lower]), ([p[0] for p in upper], [p[1] for p in upper])


def _dedupe_z(chain: List[Pt]) -> List[Pt]:
    out: List[Pt] = []
    for p in chain:
        if out and abs(p[0] - out[-1][0]) < 1e-12:
            continue
        out.append(p)
    return out


def _chain_at(zs: List[float], rs: List[float], z: float, pick) -> float:
    if len(zs) == 1:
        return rs[0]
    i = bisect_right(zs, z) - 1
    if i < 0:
        return rs[0]
    if i >= len(zs) - 1:
        return rs[-1]
    z0, z1 = zs[i], zs[i + 1]
    t = (z - z0) / (z1 - z0)
    return rs[i] + t * (rs[i + 1] - rs[i])
