"""Axial thread section for the preview (Preview D). Display only, no Qt.

``resolve(job, feature)`` resolves a thread feature once, from the same
sources the planner uses: ``planners.thread._resolve`` for form, pitch,
starts, side, taper and the crest/root diameters, and, for a PD-targeted OD
thread, the T7 root of the LAST enabled thread operation
(``pd_target.resolved_root``) with that operation's effective tip. Nothing
here feeds back into planning, posting or checks.

``ThreadSection.profile(theta)`` is the finished boundary in a stationary
plane through the axis at viewing angle ``theta`` (radians; the drawn +X
half is 0, the opposite half pi), as a (z, r) polyline in ascending z over
the thread interval. Each groove is the cutting form: straight flanks at the
design form's included angle, closed at the root by the tool's tip (a flat of
width F, a tangent radius R, or a sharp V when no tool is known), centred on
the groove and clipped at the crest envelope. A taper moves the crest and
root envelopes (radius changes by taper/2 per unit Z, growing toward -Z like
``planners.thread``); the tool form itself is not sheared. Where neighbouring
flanks meet below the crest the crest is sharp.

Phase: lead L = starts x pitch. The combined grooves of all starts repeat
every pitch at a fixed angle; at angle theta they are displaced by
``hand x L x theta / 2 pi`` (right hand +1) from the groove centred on
``z_front`` at theta 0. So a single start shows a half-pitch stagger between
the two halves, two starts align. The absolute clocking against the spindle
is not known, which ``phase_illustrative`` says.

``working_end(tool, internal)`` is the thread tool's own cutting end with an
explicit thread-point anchor at (0, 0) (local z, radial distance toward the
holder positive for OD), shared by the tool editor.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from . import thread_data as td
from .pd_target import effective_tip, resolved_root, tool_flank_angle

Pt = Tuple[float, float]
INF = float("inf")
ARC_SEGMENTS = 12


# ---------------------------------------------------------------------------
# Tool working end
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WorkingEnd:
    """Cutting end of a threading tool, local (z, h) mm with h the radial
    distance from the thread point toward the holder (sign s: +1 OD, -1 ID
    once mapped to radius by ``h * s``). Anchor (0, 0) = the programmed thread
    point (``ref="tip"``): the form centre at cutting depth."""
    included: float                  # degrees
    flat: Optional[float]            # tip flat width, or None
    radius: float                    # tip radius (0 with a flat or sharp tip)
    angle_known: bool                # the tool declares its own flank angle
    height: float                    # flank length drawn, toward the holder

    @property
    def half(self) -> float:
        return math.radians(self.included / 2.0)

    def tangent_points(self) -> Tuple[Pt, Pt]:
        """Where the flanks leave the tip: flat endpoints or arc tangencies."""
        if self.flat:
            return (-self.flat / 2.0, 0.0), (self.flat / 2.0, 0.0)
        a = self.half
        R = self.radius
        return (-R * math.cos(a), R * (1 - math.sin(a))), (R * math.cos(a), R * (1 - math.sin(a)))

    def centre(self) -> Pt:
        return (0.0, self.radius)

    def half_width(self, h: float) -> float:
        """Half width of the form at height ``h`` above the thread point."""
        a = self.half
        if self.flat:
            return self.flat / 2.0 + max(h, 0.0) * math.tan(a)
        R = self.radius
        ut = R * (1 - math.sin(a))
        if h < ut:
            return math.sqrt(max(R * R - (R - max(h, 0.0)) ** 2, 0.0))
        return R * math.cos(a) + (h - ut) * math.tan(a)

    def outline(self, n_arc: int = ARC_SEGMENTS) -> List[Pt]:
        """Open polyline: left flank top, tip, right flank top (ascending z)."""
        (lz, lh), (rz, rh) = self.tangent_points()
        top = self.height
        a = self.half
        out = [(-self.half_width(top), top), (lz, lh)]
        if self.flat:
            out.append((rz, rh))
        elif self.radius > 0:
            R = self.radius
            # from the left tangency through the bottom to the right one
            a0, a1 = math.pi + a, 2 * math.pi - a
            out = out[:1] + [(R * math.cos(a0 + (a1 - a0) * i / n_arc),
                              R + R * math.sin(a0 + (a1 - a0) * i / n_arc)) for i in range(n_arc + 1)]
        out.append((self.half_width(top), top))
        return out


def working_end(tool, form: Optional[str] = None, height: Optional[float] = None) -> WorkingEnd:
    """The tool's thread cutting end from ``pd_target.effective_tip`` (the
    same flat/radius/angle the planner and material model use)."""
    tip = effective_tip(tool, form)
    known = tool_flank_angle(tool) is not None
    h = height if height is not None else max(3.0, 4.0 * (tip.flat or 0.0), 8.0 * tip.radius)
    return WorkingEnd(tip.included, tip.flat, tip.radius if not tip.flat else 0.0, known, h)


# ---------------------------------------------------------------------------
# Resolved thread
# ---------------------------------------------------------------------------

@dataclass
class ThreadSection:
    feature_id: str
    form: str
    included: float                  # design form included angle, degrees
    pitch: float                     # axial pitch, mm
    starts: int
    hand: int                        # +1 right, -1 left
    internal: bool
    z_front: float
    z_back: float
    taper: float                     # on diameter per unit length
    d_crest: float                   # at z_front
    d_root: float                    # at z_front
    pd: Optional[float]              # pitch diameter at z_front, when the job states one
    tip: WorkingEnd                  # root form (the final operation's tool)
    tool_known: bool                 # False: nominal sharp root
    notes: List[str] = field(default_factory=list)

    phase_illustrative = True        # absolute clocking is never known here

    # -- envelopes ------------------------------------------------------------
    @property
    def lead(self) -> float:
        return self.pitch * self.starts

    @property
    def s(self) -> int:
        """+1 OD (grooves go inward from the crest), -1 ID (outward)."""
        return -1 if self.internal else 1

    @property
    def depth(self) -> float:
        return abs(self.d_crest - self.d_root) / 2.0

    @property
    def slope(self) -> float:
        """dr/dz of both envelopes."""
        return -self.taper / 2.0

    @property
    def z_lo(self) -> float:
        return min(self.z_front, self.z_back)

    @property
    def z_hi(self) -> float:
        return max(self.z_front, self.z_back)

    def crest_r(self, z: float) -> float:
        return self.d_crest / 2.0 + self.slope * (z - self.z_front)

    def root_r(self, z: float) -> float:
        return self.d_root / 2.0 + self.slope * (z - self.z_front)

    def pitch_r(self, z: float) -> float:
        """Pitch radius: the stated PD, else implied by the root and the tip
        (groove half width P/4 there)."""
        if self.pd is not None:
            return self.pd / 2.0 + self.slope * (z - self.z_front)
        return self.root_r(z) + self.s * self._u_at_half_width(self.pitch / 4.0)

    def _u_at_half_width(self, w: float) -> float:
        t = self.tip
        a = t.half
        if t.flat:
            return (w - t.flat / 2.0) / math.tan(a)
        R = t.radius
        ut = R * (1 - math.sin(a))
        if w <= R * math.cos(a):
            return R - math.sqrt(max(R * R - w * w, 0.0))
        return ut + (w - R * math.cos(a)) / math.tan(a)

    def phase_shift(self, theta: float) -> float:
        """Axial displacement of the combined groove pattern at ``theta``."""
        return self.hand * self.lead * theta / (2 * math.pi)

    def groove_centres(self, theta: float, z_lo: float, z_hi: float) -> List[float]:
        z0 = self.z_front + self.phase_shift(theta)
        P = self.pitch
        j0 = math.floor((z_lo - z0) / P) - 1
        j1 = math.ceil((z_hi - z0) / P) + 1
        return [z0 + j * P for j in range(j0, j1 + 1)]

    # -- profile --------------------------------------------------------------
    def _flank_c0(self) -> float:
        """Axial offset of the flank line's extension at u = 0."""
        t = self.tip
        a = t.half
        if t.flat:
            return t.flat / 2.0
        R = t.radius
        return R * math.cos(a) - R * (1 - math.sin(a)) * math.tan(a)

    def _groove(self, zc: float) -> Tuple[Pt, List[Pt], Pt]:
        """(left crest point, bottom points, right crest point) in (dz, u)
        about the groove centre, u from the root toward the crest."""
        t = self.tip
        a = t.half
        ta = math.tan(a)
        c0 = self._flank_c0()
        k = self.s * self.slope
        d = self.depth
        dzr = (d + c0 / ta) / (1.0 / ta - k)
        dzl = -(d + c0 / ta) / (1.0 / ta + k)
        if t.flat:
            bottom = [(-t.flat / 2.0, 0.0), (t.flat / 2.0, 0.0)]
        elif t.radius > 0:
            R = t.radius
            a0, a1 = math.pi + a, 2 * math.pi - a
            bottom = [(R * math.cos(a0 + (a1 - a0) * i / ARC_SEGMENTS),
                       R + R * math.sin(a0 + (a1 - a0) * i / ARC_SEGMENTS)) for i in range(ARC_SEGMENTS + 1)]
        else:
            bottom = [(0.0, 0.0)]
        return (dzl, (-dzl - c0) / ta), bottom, (dzr, (dzr - c0) / ta)

    def profile(self, theta: float = 0.0, z_lo: Optional[float] = None,
                z_hi: Optional[float] = None) -> List[Pt]:
        """Finished boundary (z, r), ascending z, clipped to [z_lo, z_hi]
        (default: the thread interval)."""
        lo = self.z_lo if z_lo is None else max(z_lo, self.z_lo)
        hi = self.z_hi if z_hi is None else min(z_hi, self.z_hi)
        if hi <= lo:
            return []
        ta = math.tan(self.tip.half)
        c0 = self._flank_c0()
        s = self.s
        pts: List[Pt] = []
        prev_right = None            # (z, u, zc) of the previous groove's right crest point
        for zc in self.groove_centres(theta, lo, hi):
            r0 = self.root_r(zc)
            (lz, lu), bottom, (rz, ru) = self._groove(zc)
            left = (zc + lz, r0 + s * lu)
            if prev_right is not None:
                pz, pr, pzc = prev_right
                if pz > left[0]:
                    # flanks meet below the crest: sharp crest at their intersection
                    zi = 0.5 * (zc + pzc) + 0.5 * s * ta * (r0 - self.root_r(pzc))
                    pts.append((zi, r0 + s * (zc - c0 - zi) / ta))
                else:
                    pts.append((pz, pr))
                    pts.append(left)
            else:
                pts.append(left)
            pts += [(zc + bz, r0 + s * bu) for bz, bu in bottom]
            prev_right = (zc + rz, r0 + s * ru, zc)
        if prev_right is not None:
            pts.append(prev_right[:2])
        return _clip_z(pts, lo, hi)

    def crest_line(self) -> List[Pt]:
        return [(self.z_lo, self.crest_r(self.z_lo)), (self.z_hi, self.crest_r(self.z_hi))]

    def root_line(self) -> List[Pt]:
        return [(self.z_lo, self.root_r(self.z_lo)), (self.z_hi, self.root_r(self.z_hi))]

    # -- composed regions ---------------------------------------------------------
    def regions(self, theta: float = 0.0, caps: Sequence[Sequence[Pt]] = ()) -> dict:
        """Display regions at ``theta``, each a closed polygon [(z, r)]:

        * ``teeth``    finished thread material between the root envelope and the boundary
        * ``grooves``  space between the boundary and the crest envelope (thread cut)
        * ``boundary`` the finished boundary polyline
        * ``top`` / ``floor`` the clipped crest and root envelopes (polylines)

        ``caps`` are the other same-side feature bounds (chamfer, shoulder,
        relief): the part is the inside of every one of them, so the thread
        is clipped where they reach below the crest (OD) or beyond it (ID).
        """
        prof = self.profile(theta)
        if len(prof) < 2:
            return {"teeth": [], "grooves": [], "boundary": [], "top": [], "floor": []}
        s = self.s
        lo, hi = prof[0][0], prof[-1][0]
        q = lambda pl: [(z, s * r) for z, r in pl]          # noqa: E731  depth-up coordinate
        caps_q = [q(_ascending(c)) for c in caps if len(c) > 1]
        crest = q(self.crest_line())
        root = q(self.root_line())
        bound = _envelope([q(prof)] + caps_q, lo, hi)
        cap_top = _envelope([crest] + caps_q, lo, hi)
        floor = _envelope([root] + caps_q, lo, hi)
        back = lambda pl: [(z, s * v) for z, v in pl]        # noqa: E731
        teeth = back(bound) + list(reversed(back(floor)))
        grooves = back(cap_top) + list(reversed(back(bound)))
        return {"teeth": teeth, "grooves": grooves, "boundary": back(bound),
                "top": back(cap_top), "floor": back(floor)}


def resolve(job, feature) -> Optional[ThreadSection]:
    """Resolve ``feature`` (kind ``thread``) once; None when its definition
    is incomplete (the planner then refuses it too)."""
    if feature is None or feature.kind != "thread":
        return None
    from ..planners.thread import _resolve
    fp = feature.params or {}
    side = getattr(feature, "side", "od") or "od"
    try:
        t = _resolve(fp, side)
    except (KeyError, ValueError, TypeError):
        return None
    internal = t["internal"]
    notes: List[str] = []
    ops = [o for o in job.operations
           if o.type == "thread" and o.enabled and feature.id in (o.feature_ids or [])]
    tool = job.tool(ops[-1].tool_id) if ops else None
    pd = None
    d_root = t["d_root"]
    if not internal and fp.get("pd_target") is not None:
        r = resolved_root(job, feature)
        if r is not None:
            d_root, pd = r, float(fp["pd_target"])
    d_crest = t["d_crest"] if internal else t["d_major"]
    included = td.FORMS.get(t["form"], (60.0, 0))[0]
    if tool is not None:
        tip = working_end(tool, t["form"])
        # the target uses the design form's angle; the tool supplies the tip
        tip = WorkingEnd(included, tip.flat, tip.radius, tip.angle_known, tip.height)
    else:
        tip = WorkingEnd(included, None, 0.0, False, 1.0)
        notes.append("Nominal thread: no threading tool, sharp root drawn")
    hand = -1 if str(fp.get("hand", "right")).lower().startswith("l") else 1
    sec = ThreadSection(feature.id, t["form"], included, float(t["pitch"]), max(1, int(t["starts"])), hand,
                        internal, float(t["z_front"]), float(t["z_back"]), float(t["taper"]),
                        float(d_crest), float(d_root), pd, tip, tool is not None, notes)
    if sec.depth <= 0 or sec.pitch <= 0:
        return None
    return sec


def resolve_all(job) -> List[ThreadSection]:
    out = []
    for f in getattr(job, "features", []) or []:
        if f.kind == "thread":
            try:
                s = resolve(job, f)
            except Exception:
                s = None
            if s is not None:
                out.append(s)
    return out


def caps_for(job, section: ThreadSection) -> List[List[Pt]]:
    """Same-side bounds of the job's other features (part.py's feature
    bounds), the polylines ``regions`` clips against."""
    from ..geometry.part import _feature_bounds
    side = "id" if section.internal else "od"
    out = []
    for f in job.features:
        if f.id == section.feature_id or f.kind == "thread":
            continue
        for sd, pts in _feature_bounds(f, job):
            if sd == side and len(pts) > 1:
                out.append([(float(z), float(r)) for z, r in pts])
    return out


# ---------------------------------------------------------------------------
# Piecewise-linear helpers (ascending z, vertical steps allowed)
# ---------------------------------------------------------------------------

def _ascending(pl: Sequence[Pt]) -> List[Pt]:
    pl = list(pl)
    return pl if pl[0][0] <= pl[-1][0] else list(reversed(pl))


def _clip_z(pl: List[Pt], lo: float, hi: float) -> List[Pt]:
    out: List[Pt] = []
    for (za, ra), (zb, rb) in zip(pl, pl[1:]):
        if zb < lo or za > hi or zb <= za and not (lo <= za <= hi):
            continue
        if zb <= za:
            out += [(za, ra), (zb, rb)]
            continue
        a, b = max(za, lo), min(zb, hi)
        ia = ra + (rb - ra) * (a - za) / (zb - za)
        ib = ra + (rb - ra) * (b - za) / (zb - za)
        out += [(a, ia), (b, ib)]
    ded: List[Pt] = []
    for p in out:
        if not ded or abs(p[0] - ded[-1][0]) > 1e-12 or abs(p[1] - ded[-1][1]) > 1e-12:
            ded.append(p)
    return ded


def _segment(pl: List[Pt], za: float, zb: float):
    """Values (v at za+, v at zb-) of polyline ``pl`` on the open interval
    (za, zb), which contains no breakpoint of it; None when undefined."""
    if not pl or zb <= pl[0][0] or za >= pl[-1][0]:
        return None
    zm = 0.5 * (za + zb)
    for (z0, v0), (z1, v1) in zip(pl, pl[1:]):
        if z0 <= zm <= z1 and z1 > z0:
            f = lambda z: v0 + (v1 - v0) * (z - z0) / (z1 - z0)   # noqa: E731
            return f(za), f(zb)
    return None


def _envelope(funcs: List[List[Pt]], lo: float, hi: float) -> List[Pt]:
    """Pointwise minimum of polylines over [lo, hi] (ascending z), exact:
    breakpoints of every input plus their pairwise crossings. A polyline is
    +inf outside its own z range."""
    zs = {lo, hi}
    for f in funcs:
        zs.update(z for z, _ in f if lo < z < hi)
    zs = sorted(zs)
    out: List[Pt] = []
    for za, zb in zip(zs, zs[1:]):
        if zb - za < 1e-12:
            continue
        segs = [sg for sg in (_segment(f, za, zb) for f in funcs) if sg is not None]
        if not segs:
            continue
        ts = {0.0, 1.0}
        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                d0 = segs[i][0] - segs[j][0]
                d1 = segs[i][1] - segs[j][1]
                if d0 * d1 < 0:
                    ts.add(d0 / (d0 - d1))
        for t in sorted(ts):
            z = za + (zb - za) * t
            v = min(a + (b - a) * t for a, b in segs)
            if not out or abs(out[-1][0] - z) > 1e-12 or abs(out[-1][1] - v) > 1e-12:
                out.append((z, v))
    return out
