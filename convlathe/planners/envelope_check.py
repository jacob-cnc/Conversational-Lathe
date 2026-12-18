"""Exact qualification of intermediate finish cuts (Codex rev 5 follow-up,
R2-Q2; computational accuracy contract, docs/build/contracts.md).

An intermediate finish cut k must leave the stock scheduled for the cuts
after it: X ``rx`` (radial) on surfaces that face X and Z ``rz`` (axial) on
surfaces that face Z. The protected region is the finished part dilated by
the box ``[-rz, rz] x [-inf, rx]`` (in the cut frame u = s * r, material
below): ``Mat (+) R``. The nose disk of radius ``nr`` swept along the
nose-centre path must not enter it, i.e. the distance from every point of
the path to ``Mat (+) R`` must be at least ``nr``.

The check here is exact for the geometry it is given, not sampled:

* ``Mat (+) R`` is the union over the target's segments of the convex hull
  of the segment swept by R (straight segments: 8 hull points; arcs are
  split into chords and the chord sagitta is added to the requirement, so a
  convex arc can only make the check stricter).
* Path lines and arcs are measured against each hull with closed-form
  segment/segment and arc/segment distances (endpoints, common normals and
  intersections), so a path running parallel to the boundary at the limit
  is decided without sampling.
* ``posted`` paths: the nose-centre path is converted to the posted
  controlled point (imaginary tip), rounded to the program's decimals in
  both units (X diameter words), and converted back before measuring, so
  the proof covers what LinuxCNC receives, not only the planned float path.

Lengths mm. Nothing here is verified on a machine.
"""

from __future__ import annotations

import math
from typing import Iterable, List, Optional, Sequence, Tuple

from ..geometry.entities import Arc, Chain, Line

Pt = Tuple[float, float]

POLY_TOL = 1e-4      # mm sagitta of target arcs split into chords (added to the requirement)
EPS = 1e-12


# ---------------------------------------------------------------------------
# primitives
# ---------------------------------------------------------------------------

def _cross(o: Pt, a: Pt, b: Pt) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def convex_hull(pts: Iterable[Pt]) -> List[Pt]:
    """Counter-clockwise hull (monotone chain)."""
    p = sorted(set(pts))
    if len(p) <= 2:
        return p
    lo: List[Pt] = []
    for q in p:
        while len(lo) >= 2 and _cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    hi: List[Pt] = []
    for q in reversed(p):
        while len(hi) >= 2 and _cross(hi[-2], hi[-1], q) <= 0:
            hi.pop()
        hi.append(q)
    return lo[:-1] + hi[:-1]


def _inside(poly: Sequence[Pt], q: Pt) -> bool:
    """Strictly inside a CCW convex polygon (boundary counts as outside)."""
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        if _cross(poly[i], poly[(i + 1) % n], q) <= 1e-15:
            return False
    return True


def dist_pt_seg(q: Pt, a: Pt, b: Pt) -> float:
    dz, dr = b[0] - a[0], b[1] - a[1]
    L2 = dz * dz + dr * dr
    if L2 < EPS:
        return math.hypot(q[0] - a[0], q[1] - a[1])
    t = ((q[0] - a[0]) * dz + (q[1] - a[1]) * dr) / L2
    t = min(1.0, max(0.0, t))
    return math.hypot(q[0] - a[0] - t * dz, q[1] - a[1] - t * dr)


def _seg_cross(a: Pt, b: Pt, c: Pt, d: Pt) -> bool:
    """Proper crossing (touching is caught by the endpoint distances)."""
    d1, d2 = _cross(c, d, a), _cross(c, d, b)
    d3, d4 = _cross(a, b, c), _cross(a, b, d)
    return d1 * d2 < 0 and d3 * d4 < 0


def dist_seg_seg(a: Pt, b: Pt, c: Pt, d: Pt) -> float:
    if _seg_cross(a, b, c, d):
        return 0.0
    return min(dist_pt_seg(a, c, d), dist_pt_seg(b, c, d), dist_pt_seg(c, a, b), dist_pt_seg(d, a, b))


def dist_pt_arc(q: Pt, arc: Arc) -> float:
    if arc.contains_angle(q):
        return abs(math.hypot(q[0] - arc.center[0], q[1] - arc.center[1]) - arc.radius)
    return min(math.hypot(q[0] - arc.start[0], q[1] - arc.start[1]),
               math.hypot(q[0] - arc.end[0], q[1] - arc.end[1]))


def dist_arc_seg(arc: Arc, a: Pt, b: Pt) -> float:
    c, r = arc.center, arc.radius
    dz, dr = b[0] - a[0], b[1] - a[1]
    L2 = dz * dz + dr * dr
    cands = [dist_pt_arc(a, arc), dist_pt_arc(b, arc), dist_pt_seg(arc.start, a, b),
             dist_pt_seg(arc.end, a, b)]
    if L2 > EPS:
        # circle/segment intersections inside the arc: distance 0
        fz, fr = a[0] - c[0], a[1] - c[1]
        B = 2 * (fz * dz + fr * dr)
        C = fz * fz + fr * fr - r * r
        disc = B * B - 4 * L2 * C
        if disc >= 0:
            sq = math.sqrt(disc)
            for t in ((-B - sq) / (2 * L2), (-B + sq) / (2 * L2)):
                if 0.0 <= t <= 1.0 and arc.contains_angle((a[0] + t * dz, a[1] + t * dr)):
                    return 0.0
        # common normal through the centre
        t = -(fz * dz + fr * dr) / L2
        if 0.0 < t < 1.0:
            foot = (a[0] + t * dz, a[1] + t * dr)
            h = math.hypot(foot[0] - c[0], foot[1] - c[1])
            if h > r and arc.contains_angle(foot):
                cands.append(h - r)
    return min(cands)


# ---------------------------------------------------------------------------
# protected region: the target dilated by the remaining stock box
# ---------------------------------------------------------------------------

class Region:
    """``Mat (+) R`` in the cut frame as convex pieces with bounding boxes."""

    def __init__(self, target: Chain, side: str, rx: float, rz: float):
        self.s = 1.0 if side == "od" else -1.0
        segs: List[Tuple[Pt, Pt]] = []
        self.sag = 0.0
        for sg in target.segs:
            if isinstance(sg, Arc):
                pts = sg.sample(POLY_TOL)
                self.sag = POLY_TOL
            else:
                pts = [sg.start, sg.end]
            for p, q in zip(pts, pts[1:]):
                segs.append(((p[0], self.s * p[1]), (q[0], self.s * q[1])))
        us = [u for a, b in segs for u in (a[1], b[1])]
        bottom = (min(us) if us else 0.0) - 1000.0
        self.pieces = []
        for a, b in segs:
            pts = []
            for p in (a, b):
                for dz in (-rz, rz):
                    pts.append((p[0] + dz, p[1] + rx))
                    pts.append((p[0] + dz, bottom))
            hull = convex_hull(pts)
            zs = [q[0] for q in hull]
            usv = [q[1] for q in hull]
            self.pieces.append((hull, (min(zs), max(zs), min(usv), max(usv))))

    def to_u(self, p: Pt) -> Pt:
        return (p[0], self.s * p[1])

    def clearance(self, seg, reach: float) -> Tuple[float, Optional[Pt]]:
        """Distance from one path segment (Line or Arc, in z, r) to the
        region; pieces farther than ``reach`` are skipped. Returns
        (distance, nearest-approach point on the path or None)."""
        if isinstance(seg, Arc):
            arc_u = Arc(self.to_u(seg.start), self.to_u(seg.end), self.to_u(seg.center),
                        seg.ccw if self.s > 0 else not seg.ccw)
            pts = arc_u.sample(0.05)
            # chords miss at most their 0.05 mm sagitta of the bulge: widen by it
            pad = 0.05 + 1e-9
            bb = (min(q[0] for q in pts) - pad, max(q[0] for q in pts) + pad,
                  min(q[1] for q in pts) - pad, max(q[1] for q in pts) + pad)
        else:
            a, b = self.to_u(seg.start), self.to_u(seg.end)
            bb = (min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1]))
        best, where = math.inf, None
        for hull, hb in self.pieces:
            if hb[0] > bb[1] + reach or hb[1] < bb[0] - reach or hb[2] > bb[3] + reach or hb[3] < bb[2] - reach:
                continue
            if isinstance(seg, Arc):
                d = _arc_to_poly(arc_u, hull)
            else:
                d = _seg_to_poly(a, b, hull)
            if d < best:
                best = d
                where = seg.start
        return best, where


def _seg_to_poly(a: Pt, b: Pt, poly: Sequence[Pt]) -> float:
    if _inside(poly, a) or _inside(poly, b):
        return 0.0
    n = len(poly)
    return min(dist_seg_seg(a, b, poly[i], poly[(i + 1) % n]) for i in range(n))


def _arc_to_poly(arc: Arc, poly: Sequence[Pt]) -> float:
    if _inside(poly, arc.start) or _inside(poly, arc.end):
        return 0.0
    n = len(poly)
    return min(dist_arc_seg(arc, poly[i], poly[(i + 1) % n]) for i in range(n))


# ---------------------------------------------------------------------------
# posting
# ---------------------------------------------------------------------------

UNITS = (("mm", 1.0, 3), ("in", 25.4, 4))     # (name, mm per unit, decimals) as the post writes


def posted(path: Chain, tip: Pt, to_mm: float, decimals: int, diameter: bool = True) -> Chain:
    """The nose-centre path LinuxCNC reproduces from the posted words: each
    controlled point (centre + ``tip``) rounded as the post rounds it (X in
    diameter, I/K in radius) and converted back. A posted arc keeps its
    rounded start and centre; its end radius may differ slightly, which the
    caller covers by measuring both radii (see ``_arc_variants``)."""
    q = 10.0 ** decimals

    def rz(v):
        return round(v / to_mm * q) / q * to_mm

    def rx(r):
        if diameter:
            return round(2.0 * r / to_mm * q) / q * to_mm / 2.0
        return rz(r)

    def pt(p):
        return (rz(p[0] + tip[0]) - tip[0], rx(p[1] + tip[1]) - tip[1])

    out = []
    for sg in path.segs:
        if isinstance(sg, Arc):
            s0, e0 = pt(sg.start), pt(sg.end)
            ik = (rz(sg.center[0] - sg.start[0]), rz(sg.center[1] - sg.start[1]))
            # the post writes I/K from the unrounded start; the controller adds
            # them to the rounded start
            c = (s0[0] + ik[0], s0[1] + ik[1])
            out.append(Arc(s0, e0, c, sg.ccw))
        else:
            out.append(Line(pt(sg.start), pt(sg.end)))
    return Chain(out)


def _arc_variants(arc: Arc) -> List:
    """A posted arc whose end radius differs from its start radius is
    measured as two arcs about the same centre (start radius, end radius):
    the controller's path lies between them."""
    r0 = math.hypot(arc.start[0] - arc.center[0], arc.start[1] - arc.center[1])
    r1 = math.hypot(arc.end[0] - arc.center[0], arc.end[1] - arc.center[1])
    if abs(r0 - r1) < 1e-9:
        return [arc]
    out = []
    for r in (r0, r1):
        a0 = math.atan2(arc.start[1] - arc.center[1], arc.start[0] - arc.center[0])
        a1 = math.atan2(arc.end[1] - arc.center[1], arc.end[0] - arc.center[0])
        s = (arc.center[0] + r * math.cos(a0), arc.center[1] + r * math.sin(a0))
        e = (arc.center[0] + r * math.cos(a1), arc.center[1] + r * math.sin(a1))
        out.append(Arc(s, e, arc.center, arc.ccw))
    # plus the radial connectors at both ends
    out.append(Line(arc.start, out[1].start))
    out.append(Line(out[0].end, arc.end))
    return out


# ---------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------

def clearance(path: Chain, region: Region, nr: float) -> Tuple[float, Optional[Pt]]:
    """Smallest (distance to the protected region - nose radius - target
    sagitta) over the path: >= 0 means the swept nose leaves the scheduled
    stock everywhere."""
    worst, at = math.inf, None
    reach = nr + 0.5
    for sg in path.segs:
        parts = _arc_variants(sg) if isinstance(sg, Arc) else [sg]
        for part in parts:
            d, w = region.clearance(part, reach)
            c = d - nr - region.sag
            if c < worst:
                worst, at = c, w
    return worst, at


def qualify(target: Chain, side: str, nr: float, rx: float, rz: float, path: Chain,
            tip: Pt = (0.0, 0.0), diameter: bool = True) -> dict:
    """Clearance of one intermediate cut against the stock it must keep,
    for the planned path and for the path as posted in mm and in inch.
    ``ok`` when every clearance is >= 0 (no intrusion into the allowance)."""
    region = Region(target, side, rx, rz)
    c_plan, at = clearance(path, region, nr)
    out = {"planned": c_plan, "at": at}
    worst = c_plan
    for name, to_mm, dec in UNITS:
        c, a = clearance(posted(path, tip, to_mm, dec, diameter), region, nr)
        out[f"posted_{name}"] = c
        if c < worst:
            worst, out["at"] = c, a
    out["worst"] = worst
    out["ok"] = worst >= -1e-9
    return out


def overhang(chain: Chain, tol: float = 1e-6) -> Optional[Pt]:
    """First point where the profile, traversed front (+Z) to back, turns
    back toward +Z (an undercut that a box envelope over Z cannot follow);
    None for a profile that is a function of Z (vertical walls allowed)."""
    ch = chain if chain.start[0] >= chain.end[0] else chain.reversed()
    for sg in ch.segs:
        pts = sg.sample(0.001) if isinstance(sg, Arc) else [sg.start, sg.end]
        for a, b in zip(pts, pts[1:]):
            if b[0] > a[0] + tol:
                return a
    return None


def fit_arcs(pts: Sequence[Pt], tol: float, r_min: float = 0.01, r_max: float = 200.0) -> list:
    """Lines and arcs through an ordered point list: maximal runs of four or
    more points lying within ``tol`` of one circle become one Arc, the rest
    stays as Line segments between the given points. The result passes
    through every kept point; the caller qualifies it exactly."""
    out = []
    n = len(pts)
    i = 0
    while i < n - 1:
        best = None
        j = i + 3
        while j < n:
            arc = _arc_through(pts, i, j, tol, r_min, r_max)
            if arc is None:
                break
            best = (j, arc)
            j = j + max(1, (j - i) // 2)
        if best is not None:
            # back off to the longest j that still fits (the stride may overshoot)
            lo, hi = best[0], min(n - 1, j)
            while hi > lo:
                mid = (lo + hi + 1) // 2
                arc = _arc_through(pts, i, mid, tol, r_min, r_max)
                if arc is not None:
                    lo, best = mid, (mid, arc)
                else:
                    hi = mid - 1
            out.append(best[1])
            i = best[0]
        else:
            if math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) > 1e-9:
                out.append(Line(pts[i], pts[i + 1]))
            i += 1
    return out


def _arc_through(pts, i, j, tol, r_min, r_max) -> Optional[Arc]:
    a, m, b = pts[i], pts[(i + j) // 2], pts[j]
    d = 2 * (a[0] * (m[1] - b[1]) + m[0] * (b[1] - a[1]) + b[0] * (a[1] - m[1]))
    if abs(d) < 1e-14:
        return None
    a2, m2, b2 = a[0] ** 2 + a[1] ** 2, m[0] ** 2 + m[1] ** 2, b[0] ** 2 + b[1] ** 2
    cz = (a2 * (m[1] - b[1]) + m2 * (b[1] - a[1]) + b2 * (a[1] - m[1])) / d
    cr = (a2 * (b[0] - m[0]) + m2 * (a[0] - b[0]) + b2 * (m[0] - a[0])) / d
    r = math.hypot(a[0] - cz, a[1] - cr)
    if not (r_min <= r <= r_max):
        return None
    ccw = _cross(a, m, b) > 0
    arc = Arc(a, b, (cz, cr), ccw)
    if abs(arc.sweep) > math.pi:
        return None
    for k in range(i, j + 1):
        p = pts[k]
        if abs(math.hypot(p[0] - cz, p[1] - cr) - r) > tol or not arc.contains_angle(p):
            return None
    # consecutive points must advance along the arc (no doubling back)
    a0 = math.atan2(a[1] - cr, a[0] - cz)
    prev = 0.0
    for k in range(i + 1, j + 1):
        ang = math.atan2(pts[k][1] - cr, pts[k][0] - cz) - a0
        ang = ang % (2 * math.pi) if ccw else (-ang) % (2 * math.pi)
        if ang < prev - 1e-12:
            return None
        prev = ang
    return arc


def blocks(path: Chain) -> dict:
    """Block count and motion-quality figures of one posted path."""
    segs = path.segs
    lens = [s.length for s in segs]
    return {"blocks": len(segs), "arcs": sum(1 for s in segs if isinstance(s, Arc)),
            "min_block": round(min(lens), 5) if lens else 0.0,
            "short_blocks": sum(1 for v in lens if v < SHORT_BLOCK),
            "length": round(sum(lens), 4)}


SHORT_BLOCK = 0.01   # mm: blocks shorter than this are reported (motion quality)
