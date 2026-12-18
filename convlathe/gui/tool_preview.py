"""Tool graphic that follows the editor fields (UX16).

``tool_geometry(tool)`` (no Qt) turns a ``ProjectTool`` into polylines,
dimensions and markers in physical machine coordinates (z, r) mm, +X = larger
radius. The geometry comes from the same sources the planner and checks use:

* the controlled point is the nose centre plus ``nose_radius`` times
  ``orientation.tip_vector(tool.q())`` (what the post sends as Q);
* the usable end edge is ``tools.edges.end_edge(tool)``;
* blades use ``tool.blade_ref()``.

``ToolPreview`` draws it in the mounted operator view: with the machine
profile's ``display["x_down"]`` (Industry ZX) +X is drawn down. The screen
flip never changes the Q signs. The focused field's dimension is drawn in the
accent colour; values the drawing had to assume (edge length, holder, a
missing reach) are dashed and labelled "assumed".
"""

from __future__ import annotations

import contextvars
import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from ..tools import edges as _edges
from ..tools import inserts as _inserts
from ..tools.orientation import tip_vector
from ..units import Kind, Units, display

Pt = Tuple[float, float]       # (z, r) mm


@dataclass
class Prim:
    kind: str                  # body | edge | holder | dim | arc | center | usable
    pts: List[Pt]
    role: str = ""             # editor field key this belongs to
    closed: bool = False
    assumed: bool = False
    label: str = ""
    label_at: Optional[Pt] = None


@dataclass
class Marker:
    kind: str                  # tip | nose | ref
    at: Pt
    role: str = ""
    label: str = ""


@dataclass
class ToolGeometry:
    prims: List[Prim] = field(default_factory=list)
    markers: List[Marker] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    q: int = 9

    def roles(self) -> set:
        return {p.role for p in self.prims} | {m.role for m in self.markers}

    def points(self) -> List[Pt]:
        out = [p for pr in self.prims for p in pr.pts]
        out += [m.at for m in self.markers]
        return out


def _dir(deg: float) -> Pt:
    a = math.radians(deg)
    return (math.cos(a), math.sin(a))


def _add(a: Pt, b: Pt, k: float = 1.0) -> Pt:
    return (a[0] + k * b[0], a[1] + k * b[1])


def _arc(c: Pt, r: float, a0: float, a1: float, n: int = 18) -> List[Pt]:
    return [_add(c, _dir(a0 + (a1 - a0) * i / n), r) for i in range(n + 1)]


def _dim(a: Pt, b: Pt, off: Pt, role: str, label: str, assumed=False) -> Prim:
    """Dimension line between a and b offset by ``off`` with extension ticks."""
    a2, b2 = _add(a, off), _add(b, off)
    mid = ((a2[0] + b2[0]) / 2, (a2[1] + b2[1]) / 2)
    return Prim("dim", [a, a2, b2, b], role, assumed=assumed, label=label, label_at=mid)


_UNITS = contextvars.ContextVar("tool_preview_units", default=Units.MM)


def _fmt(v: float) -> str:
    """Length label in the view units (R1: the shared formatter)."""
    return display(v, Kind.LENGTH, _UNITS.get(), unit=False)


def _ang(v: float) -> str:
    """Angle label: never converts."""
    return display(v, Kind.ANGLE, Units.MM, unit=False, decimals=3)


def _rounded_corner(s: Pt, u1: Pt, u2: Pt, r: float) -> Tuple[List[Pt], Pt]:
    """Polyline replacing the sharp corner s between edges u1 and u2 by a
    radius-r arc; returns (points from the u1 side to the u2 side, centre)."""
    eps = math.acos(max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1])))
    if r <= 1e-9 or eps < 1e-6:
        return [s], s
    t = r / math.tan(eps / 2)
    bis = _add(u1, u2)
    n = math.hypot(*bis) or 1.0
    c = _add(s, (bis[0] / n, bis[1] / n), r / math.sin(eps / 2))
    t1, t2 = _add(s, u1, t), _add(s, u2, t)
    a1 = math.degrees(math.atan2(t1[1] - c[1], t1[0] - c[0]))
    a2 = math.degrees(math.atan2(t2[1] - c[1], t2[0] - c[0]))
    # go the short way round the outside of the corner
    d = (a2 - a1 + 180) % 360 - 180
    return _arc(c, r, a1, a1 + d, 10), c


def _mirror(g: ToolGeometry, mz: bool, mr: bool, keep_markers=()) -> None:
    sz, sr = (-1 if mz else 1), (-1 if mr else 1)
    for p in g.prims:
        p.pts = [(z * sz, r * sr) for z, r in p.pts]
        if p.label_at:
            p.label_at = (p.label_at[0] * sz, p.label_at[1] * sr)
    for m in g.markers:
        m.at = (m.at[0] * sz, m.at[1] * sr)


def _tip_marker(g: ToolGeometry, q: int, centre: Pt, nr: float) -> None:
    tv = tip_vector(q)
    g.markers.append(Marker("nose", centre, "nose_radius", "nose centre"))
    g.markers.append(Marker("tip", _add(centre, tv, nr), "orientation", f"Q{q}"))


# ---------------------------------------------------------------------------
# Per-kind builders, all in the right-hand OD pose (cuts toward -Z, holder
# on the +X side); mirrored afterwards for left hand / internal.
# ---------------------------------------------------------------------------

def _turning(tool, g: ToolGeometry) -> Tuple[Pt, float]:
    extra = tool.extra or {}
    nr = max(float(tool.nose_radius or 0.0), 0.0)
    spec = _inserts.parse(tool.insert or "")
    from ..tools.mounting import mount, pose
    left, internal = pose(tool)
    hs = -1.0 if internal else 1.0            # holder side in r (away from the work)
    fs = 1.0 if left else -1.0                # feed direction in z
    from ..tools.mounting import axis_angles
    front, back, known = axis_angles(tool)    # AXIS values by the tool's convention (TE-1)
    assumed_angles = front is not None and back is not None and not known
    if assumed_angles:
        g.notes.append("angle convention unknown")
    if front is None or back is None:         # catalog default in the RH OD pose, mounted once
        f0 = float(extra.get("kappa") or (60.0 if tool.kind.startswith("thread") else 95.0))
        inc = spec.included if spec and spec.included else (60.0 if tool.kind.startswith("thread") else 80.0)
        mf, mb = mount(f0, f0 + inc, left, internal)
        front = mf if front is None else front
        back = mb if back is None else back
        assumed_angles = True
    front, back = float(front), float(back)   # AXIS angles: edge outward along (cos a, sin a)
    if assumed_angles:
        g.notes.append("edge angles assumed")
    u1, u2 = _dir(front), _dir(back)
    L, assumed_len = (spec.edge if spec and spec.edge else None), False
    if L is None:
        L, assumed_len = (10.0 if tool.kind.startswith("thread") else 12.0), True
        g.notes.append("insert size assumed")
    s = (0.0, 0.0)
    corner, c = _rounded_corner(s, u1, u2, nr)
    shape = spec.shape if spec else ("T" if tool.kind.startswith("thread") else "C")
    p1, p2 = _add(s, u1, L), _add(s, u2, L)
    if shape == "R" and spec:
        rr = spec.ic / 2.0
        c = (0.0, rr * hs)
        body = _arc(c, rr, 0, 360, 48)
        corner = [s]
        nr = rr
    elif shape in ("T", "W"):
        body = [p1] + corner + [p2]
    else:
        body = [p1] + corner + [p2, _add(p1, u2, L)]
    g.prims.append(Prim("body", body, "insert", closed=True, assumed=assumed_len))
    # cutting edges (side and end) emphasised
    g.prims.append(Prim("edge", [p1, corner[0]], "front_angle"))
    g.prims.append(Prim("edge", [corner[-1], p2], "back_angle"))
    # usable end edge from the shared edge model
    em = _edges.end_edge(tool)
    if shape != "R":
        # the same physical segment the material model sweeps (UX-B3):
        # from the nose tangent point along the resolved edge direction
        a, b = _add(c, em.tangent), _add(c, em.end)
        g.prims.append(Prim("usable", [a, b], "usable_edge",
                            assumed=em.assumed, label=f"usable {_fmt(em.usable)}"
                            + (" (assumed)" if em.assumed else ""),
                            label_at=((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)))
    # angle arcs measured from the feed direction (-Z)
    # angle arcs: LinuxCNC measures clockwise from a line parallel to Z+
    ra = min(L * 0.55, 7.0)
    for key, ang, rr_, lab in (("front_angle", front, ra, "front"), ("back_angle", back, ra * 0.7, "back")):
        a0 = ang                               # edge direction (AXIS: CCW from +Z)
        a1 = 180.0 if fs < 0 else 0.0          # the feed direction
        d = (a1 - a0 + 180) % 360 - 180
        g.prims.append(Prim("arc", _arc(s, rr_, a0, a0 + d), key, label=f"{lab} {_ang(ang)}°",
                            label_at=_add(s, _dir(a0 + d / 2), rr_ * 1.2), assumed=assumed_angles))
    kap = extra.get("kappa")
    if kap is not None:
        a0 = front
        a1 = 180.0 if fs < 0 else 0.0
        d = (a1 - a0 + 180) % 360 - 180
        g.prims.append(Prim("arc", _arc(s, ra * 1.3, a0, a0 + d), "kappa",
                            label=f"κ {_ang(float(kap))}°", label_at=_add(s, _dir(a0 + d / 2), ra * 1.5)))
    # minimal holder (always an assumption)
    # minimal holder on the side away from the work (always an assumption)
    top = max(p[1] * hs for p in body)                 # body extent toward the holder side
    zs = [p[0] for p in body]
    bz = -fs                                           # holder trails behind the cut
    if tool.kind in ("bore", "thread_id"):
        reach = tool.reach
        bar_d = min(max((tool.min_bore or 16.0) * 0.6, 6.0), 25.0)
        z0 = min(zs) if bz < 0 else max(zs)
        zr = (reach if reach else 40.0)
        R = lambda v: v * hs                           # noqa: E731
        g.prims.append(Prim("holder", [(z0 - 2 * bz, R(top)), (bz * zr, R(top)), (bz * zr, R(top + bar_d)),
                                       (z0 - 2 * bz, R(top + bar_d))], "holder", closed=True, assumed=True))
        g.prims.append(Prim("holder", [(bz * zr, R(top - 2)), (bz * (zr + 15), R(top - 2)),
                                       (bz * (zr + 15), R(top + bar_d + 6)), (bz * zr, R(top + bar_d + 6))],
                            "holder", closed=True, assumed=True))
        g.prims.append(_dim((0.0, 0.0), (bz * zr, 0.0), (0.0, -3.5 * hs), "reach",
                            f"reach {_fmt(zr)}" + ("" if reach else " (assumed)"), assumed=not reach))
        if tool.min_bore:
            g.prims.append(_dim((bz * zr * 0.6, 0.0), (bz * zr * 0.6, R(top + bar_d)), (0.0, 0.0), "min_bore",
                                f"fits Ø ≥ {_fmt(tool.min_bore)}"))
    else:
        zc = (min(zs) + max(zs)) / 2
        g.prims.append(Prim("holder", [(zc - 4 * bz, hs * (top - 3)), (zc + 9 * bz, hs * (top - 3)),
                                       (zc + 9 * bz, hs * (top + 10)), (zc - 4 * bz, hs * (top + 10))],
                            "holder", closed=True, assumed=True))
    g.prims.append(Prim("dim", [], "nose_radius", label=f"r {_fmt(nr)}", label_at=_add(c, (0, -1), nr + 1.2)))
    return c, nr


def _blade(tool, g: ToolGeometry) -> Tuple[Pt, float]:
    extra = tool.extra or {}
    w = float(tool.width or 0.0) or 3.0
    if not tool.width:
        g.notes.append("blade width assumed")
    nr = min(max(float(tool.nose_radius or 0.0), 0.0), w / 2)
    depth = extra.get("groove_depth")
    d = float(depth) if depth else 8.0
    zb, zf = -w / 2, w / 2
    cb, cf = (zb + nr, nr), (zf - nr, nr)
    pts = [(zb, d)] + _arc(cb, nr, 180, 270, 6) + _arc(cf, nr, 270, 360, 6) + [(zf, d)]
    g.prims.append(Prim("body", pts, "insert", closed=True))
    g.prims.append(Prim("edge", [(zb + nr, 0.0), (zf - nr, 0.0)], "width"))
    g.prims.append(Prim("holder", [(zb, d), (zf, d), (zf + 2, d + 14), (zb, d + 14)], "holder",
                        closed=True, assumed=True))
    g.prims.append(_dim((zb, 0.0), (zf, 0.0), (0.0, -2.5), "width", f"width {_fmt(w)}",
                        assumed=not tool.width))
    g.prims.append(_dim((zf, 0.0), (zf, d), (2.5, 0.0), "groove_depth",
                        f"max depth {_fmt(d)}" + ("" if depth else " (assumed)"), assumed=not depth))
    if tool.kind == "groove_id":
        reach = tool.reach or 30.0
        g.prims.append(Prim("holder", [(zb, d + 14), (reach, d + 14), (reach, d + 24), (zb, d + 24)],
                            "holder", closed=True, assumed=True))
        g.prims.append(_dim((zb, d + 24), (reach, d + 24), (0.0, 3.0), "reach",
                            f"reach {_fmt(reach)}" + ("" if tool.reach else " (assumed)"),
                            assumed=not tool.reach))
    ref = tool.blade_ref()
    c = {"back": cb, "front": cf, "center": (0.0, nr)}[ref]
    g.markers.append(Marker("ref", {"back": (zb, 0.0), "front": (zf, 0.0), "center": (0.0, 0.0)}[ref],
                            "ref_corner", f"{ref} corner"))
    g.prims.append(Prim("dim", [], "nose_radius", label=f"r {_fmt(nr)}", label_at=_add(cb, (-1, -1), nr + 1.5)))
    return c, nr


def _face_blade(tool, g: ToolGeometry) -> Tuple[Pt, float]:
    """Face-grooving blade drawn through the one reference conversion
    (tools.face_blade, TE-2): the plan point is the origin."""
    from ..tools.face_blade import FaceBlade
    fb = FaceBlade.of(tool)
    if fb.width <= 0:
        fb.width = 3.0
        g.notes.append("blade width assumed")
    w = fb.width
    reach = float(tool.reach or 0.0) or 8.0
    z0, r0 = fb.blade_at((0.0, 0.0))
    g.prims.append(Prim("body", fb.outline(z0, r0, reach), "insert", closed=True))
    g.prims.append(Prim("edge", [(z0, r0 + fb.r_inner), (z0, r0 + w - fb.r_outer)], "width"))
    g.prims.append(Prim("holder", [(z0 + reach, r0 - 2), (z0 + reach + 15, r0 - 2), (z0 + reach + 15, r0 + w + 2),
                                   (z0 + reach, r0 + w + 2)], "holder", closed=True, assumed=True))
    g.prims.append(_dim((z0, r0), (z0, r0 + w), (-2.5, 0.0), "width", f"width {_fmt(w)}"))
    g.prims.append(_dim((z0, r0 + w), (z0 + reach, r0 + w), (0.0, 2.5), "reach",
                        f"depth reach {_fmt(reach)}" + ("" if tool.reach else " (assumed)"),
                        assumed=not tool.reach))
    g.prims.append(Prim("dim", [], "corner_radii",
                        label=f"r {_fmt(fb.r_inner)} / {_fmt(fb.r_outer)}", label_at=(z0 - 1.5, r0 + w / 2)))
    g.markers.append(Marker("ref", (z0, r0 + fb.ref_offset()), "face_ref", f"{fb.ref} reference"))
    return (0.0, 0.0), fb.nr


def _thread(tool, g: ToolGeometry) -> Tuple[Pt, float]:
    """Thread tool working end (Preview B/D): the planner's programmed point
    for threading is the thread point, the form centre at cutting depth
    (``ref="tip"``), drawn at the origin. The form is
    ``threads.section.working_end``: the same effective flat or radius and
    flank angle the planner and material model use (T7), symmetric about the
    thread point, holder on the +X side for OD, reflected radially for ID."""
    from ..threads.section import working_end
    we = working_end(tool)
    internal = tool.kind == "thread_id"
    s = -1.0 if internal else 1.0
    m = lambda pts: [(z, s * h) for z, h in pts]          # noqa: E731
    form = we.outline()
    H = we.height
    g.prims.append(Prim("body", m(form + [(form[-1][0], H * 1.6), (form[0][0], H * 1.6)]), "insert",
                        closed=True, assumed=True))
    (lz, lh), (rz, rh) = we.tangent_points()
    g.prims.append(Prim("edge", m([form[0], (lz, lh)]), "front_angle"))
    g.prims.append(Prim("edge", m([(rz, rh), form[-1]]), "back_angle"))
    if we.flat:
        g.prims.append(Prim("edge", m([(lz, lh), (rz, rh)]), "tip_flat"))
        g.prims.append(_dim(*m([(lz, 0.0), (rz, 0.0)]), (0.0, -s * 1.2), "tip_flat", f"flat {_fmt(we.flat)}"))
    if not we.angle_known:
        g.notes.append(f"flank angle assumed {_ang(we.included)}°")
    g.notes.append("insert size assumed")
    g.prims.append(Prim("arc", m(_arc((0.0, 0.0), H * 0.8, 90 - we.included / 2, 90 + we.included / 2)),
                        "flank_angle", label=f"{_ang(we.included)}°", label_at=(0.0, s * H * 0.95),
                        assumed=not we.angle_known))
    w_top = we.half_width(H * 1.6)
    if internal:
        reach = tool.reach or 40.0
        bar = min(max((tool.min_bore or 16.0) * 0.6, 6.0), 25.0)
        top = -H * 1.6
        g.prims.append(Prim("holder", [(-w_top - 1, top), (reach, top), (reach, top - bar), (-w_top - 1, top - bar)],
                            "holder", closed=True, assumed=True))
        g.prims.append(_dim((0.0, 0.0), (reach, 0.0), (0.0, 3.5), "reach",
                            f"reach {_fmt(reach)}" + ("" if tool.reach else " (assumed)"), assumed=not tool.reach))
    else:
        g.prims.append(Prim("holder", [(-w_top - 3, H * 1.6), (w_top + 9, H * 1.6), (w_top + 9, H * 1.6 + 12),
                                       (-w_top - 3, H * 1.6 + 12)], "holder", closed=True, assumed=True))
    c = (0.0, s * we.radius)
    g.markers.append(Marker("thread_point", (0.0, 0.0), "orientation", "thread point"))
    if not we.flat:
        g.prims.append(Prim("dim", [], "nose_radius", label=f"r {_fmt(we.radius)}",
                            label_at=(0.0, -s * (we.radius + 1.2))))
    return c, we.radius


def _drill(tool, g: ToolGeometry) -> Tuple[Pt, float]:
    dia = float(tool.diameter or 0.0) or 10.0
    pa = float(tool.point_angle or 118.0)
    h = (dia / 2) / math.tan(math.radians(pa / 2))
    reach = float(tool.reach or 0.0) or max(5 * dia, 30.0)
    rr = dia / 2
    g.prims.append(Prim("body", [(0.0, 0.0), (h, rr), (reach, rr), (reach, -rr), (h, -rr)], "insert",
                        closed=True, assumed=not tool.diameter))
    g.prims.append(Prim("holder", [(reach, rr + 1), (reach + 20, rr + 1), (reach + 20, -rr - 1),
                                   (reach, -rr - 1)], "holder", closed=True, assumed=True))
    g.prims.append(Prim("center", [(-6.0, 0.0), (reach + 25, 0.0)], "centerline"))
    g.prims.append(_dim((reach * 0.7, -rr), (reach * 0.7, rr), (0.0, 0.0), "diameter", f"Ø {_fmt(dia)}",
                        assumed=not tool.diameter))
    g.prims.append(Prim("arc", _arc((0.0, 0.0), h * 0.7, -pa / 2, pa / 2), "point_angle",
                        label=f"{_ang(pa)}°", label_at=(h * 0.9, 0.0)))
    g.prims.append(_dim((0.0, -rr), (reach, -rr), (0.0, -3.0), "reach",
                        f"flute reach {_fmt(reach)}" + ("" if tool.reach else " (assumed)"),
                        assumed=not tool.reach))
    return (0.0, 0.0), 0.0


def tool_geometry(tool, units: Optional[Units] = None) -> ToolGeometry:
    """Physical (z, r) drawing of ``tool`` as mounted (see module doc).
    ``units`` only changes the dimension labels (geometry stays mm)."""
    if units is not None:
        tok = _UNITS.set(Units.parse(units))
        try:
            return tool_geometry(tool)
        finally:
            _UNITS.reset(tok)
    from ..tools.kinds import effective
    tool = effective(tool)                # TE-4: draw only what applies to this kind
    g = ToolGeometry(q=int(tool.q()))
    kind = tool.kind
    if kind in ("groove_od", "groove_id", "part", "form"):
        c, nr = _blade(tool, g)
        mz, mr = False, kind == "groove_id"
    elif kind == "groove_face":
        c, nr = _face_blade(tool, g)
        mz, mr = False, False
    elif kind == "drill":
        c, nr = _drill(tool, g)
        mz, mr = False, False
    elif kind in ("thread_od", "thread_id"):
        c, nr = _thread(tool, g)            # thread point at the origin (Preview D)
        mz, mr = False, False
    elif kind == "custom" and tool.front_angle is None and tool.width:
        c, nr = _blade(tool, g)
        mz, mr = False, False
    else:
        c, nr = _turning(tool, g)           # mounted angles: no reflection (TE-1)
        mz, mr = False, False
    _mirror(g, mz, mr)
    c = (c[0] * (-1 if mz else 1), c[1] * (-1 if mr else 1))
    _tip_marker(g, g.q, c, nr)
    # cutting direction for handed tools
    if kind not in ("drill", "groove_face"):
        y = min(r for _, r in g.points()) - 4 if not mr else max(r for _, r in g.points()) + 4
        sgn = -1 if tool.hand != "left" or kind in ("groove_od", "groove_id", "part", "form") else 1
        g.prims.append(Prim("dim", [(4 * -sgn, y), (4 * sgn, y)], "hand",
                            label="feed →" if sgn > 0 else "← feed", label_at=(0.0, y)))
    return g


# ---------------------------------------------------------------------------
# Qt widget
# ---------------------------------------------------------------------------

try:
    from PyQt5.QtCore import QPointF, QRectF, QSize, Qt
    from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
    from PyQt5.QtWidgets import QSizePolicy, QWidget
except ImportError:          # pragma: no cover - geometry stays importable without Qt
    QWidget = object


ROLE_ALIASES = {"kappa": ("kappa", "front_angle"), "style": ("insert",), "insert": ("insert",),
                "end_angle": ("usable_edge",), "mount_confirmed": ("usable_edge",),
                "face_ref": ("face_ref", "orientation"), "ref_corner": ("ref_corner", "orientation"),
                "orientation": ("orientation",), "hand": ("hand",),
                "face_d_min": ("width",), "face_d_max": ("width",)}


class ToolPreview(QWidget):
    """QPainter drawing of the edited tool, mounted operator view."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tool_preview")
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.tool = None
        self.geom: Optional[ToolGeometry] = None
        self.x_down = False
        self.focus_key = ""
        self.setToolTip("Tool as mounted. The field you are editing is highlighted.")

    def sizeHint(self):
        return QSize(340, 260)

    def set_tool(self, tool, x_down: bool = False, units: Optional[Units] = None) -> None:
        self.tool = tool
        self.x_down = bool(x_down)
        try:
            self.geom = tool_geometry(tool, units) if tool is not None else None
        except Exception as exc:             # a half-typed tool must never break the form
            self.geom = ToolGeometry(notes=[f"cannot draw: {exc}"])
        self.update()

    def set_focus_key(self, key: str) -> None:
        self.focus_key = key or ""
        self.update()

    def _active(self) -> set:
        return set(ROLE_ALIASES.get(self.focus_key, (self.focus_key,)))

    # transform ------------------------------------------------------------
    def _fit(self):
        pts = self.geom.points() if self.geom else []
        if not pts:
            return 1.0, 0.0, 0.0
        zs, rs = [p[0] for p in pts], [p[1] for p in pts]
        w, h = max(self.width() - 60, 40), max(self.height() - 70, 40)
        s = min(w / max(max(zs) - min(zs), 1e-3), h / max(max(rs) - min(rs), 1e-3))
        return s, (min(zs) + max(zs)) / 2, (min(rs) + max(rs)) / 2

    def _map(self, p: Pt, fit) -> "QPointF":
        s, cz, cr = fit
        sy = 1.0 if self.x_down else -1.0
        return QPointF(self.width() / 2 + (p[0] - cz) * s, self.height() / 2 - 8 + sy * (p[1] - cr) * s)

    def paintEvent(self, _ev) -> None:
        from . import theme
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(t.view_bg))
        if not self.geom:
            p.setPen(QColor(t.muted))
            p.drawText(self.rect(), Qt.AlignCenter, "No tool")
            return
        fit = self._fit()
        active = self._active()
        accent, text, muted, faint = QColor(t.accent), QColor(t.text), QColor(t.muted), QColor(t.faint)
        font = QFont(self.font())
        font.setPointSizeF(8.5)
        p.setFont(font)
        order = {"center": 0, "holder": 1, "body": 2, "edge": 3, "usable": 4, "arc": 5, "dim": 6}
        for pr in sorted(self.geom.prims, key=lambda x: order.get(x.kind, 9)):
            hot = pr.role in active
            if pr.kind in ("arc", "dim", "usable") and not hot and pr.kind != "usable" and pr.role != "hand":
                if pr.role not in ("width", "reach", "diameter"):
                    continue                  # angle arcs / minor dims only when focused
            pen = QPen(accent if hot else {"holder": faint, "center": faint, "dim": muted,
                                            "arc": muted, "usable": QColor(t.ok)}.get(pr.kind, text))
            pen.setWidthF(2.4 if hot else (1.6 if pr.kind in ("edge", "body", "usable") else 1.0))
            pen.setCosmetic(True)
            if pr.assumed or pr.kind == "holder":
                pen.setStyle(Qt.DashLine)
            if pr.kind == "center":
                pen.setStyle(Qt.DashDotLine)
            p.setPen(pen)
            if pr.pts:
                poly = QPolygonF([self._map(q, fit) for q in pr.pts])
                if pr.kind == "body":
                    fill = QColor(t.part_fill if not hot else t.accent)
                    fill.setAlpha(90 if not hot else 120)
                    path = QPainterPath()
                    path.addPolygon(poly)
                    path.closeSubpath()
                    p.fillPath(path, fill)
                if pr.closed:
                    p.drawPolygon(poly)
                else:
                    p.drawPolyline(poly)
            if pr.label and pr.label_at is not None and (hot or pr.kind == "dim"):
                at = self._map(pr.label_at, fit)
                p.setPen(accent if hot else muted)
                p.drawText(QRectF(at.x() - 70, at.y() - 16, 140, 14), Qt.AlignCenter, pr.label)
        threaded = any(m.kind == "thread_point" for m in self.geom.markers)
        for m in self.geom.markers:
            hot = m.role in active
            at = self._map(m.at, fit)
            if m.kind == "tip" and threaded:
                # generic Q marker: diagnostic only for a thread tool (Preview B)
                p.setPen(QPen(muted, 1, Qt.DotLine))
                p.drawEllipse(at, 2.5, 2.5)
            elif m.kind in ("tip", "thread_point"):
                col = QColor(t.warn) if not hot else accent
                p.setPen(QPen(col, 2))
                p.drawLine(QPointF(at.x() - 6, at.y()), QPointF(at.x() + 6, at.y()))
                p.drawLine(QPointF(at.x(), at.y() - 6), QPointF(at.x(), at.y() + 6))
                p.drawEllipse(at, 3.5, 3.5)
                p.drawText(QPointF(at.x() + 7, at.y() - 5),
                           m.label + (" (programmed)" if m.kind == "thread_point" else " controlled point"))
            elif m.kind == "nose":
                p.setPen(QPen(muted if not hot else accent, 1))
                p.setBrush(muted if not hot else accent)
                p.drawEllipse(at, 2.0, 2.0)
                p.setBrush(Qt.NoBrush)
            elif m.kind == "ref":
                col = accent if hot else QColor(t.info)
                p.setPen(QPen(col, 2))
                p.drawRect(QRectF(at.x() - 4, at.y() - 4, 8, 8))
                if hot:
                    p.drawText(QPointF(at.x() + 7, at.y() + 14), m.label)
        self._legend(p, t)
        if self.geom.notes:
            p.setPen(QColor(t.warn))
            p.drawText(QRectF(8, self.height() - 34, self.width() - 16, 14), Qt.AlignLeft,
                       "Assumed: " + ", ".join(self.geom.notes) + " (dashed)")
        p.end()

    def _legend(self, p, t) -> None:
        """Axes in the corner and a small Q reference chart (mounted view)."""
        x0, y0 = 14, self.height() - 14
        p.setPen(QPen(QColor(t.axis), 1.2))
        p.drawLine(x0, y0, x0 + 26, y0)
        p.drawText(x0 + 29, y0 + 4, "+Z")
        if self.x_down:
            p.drawText(x0 + 52, y0 + 4, "+X ↓ toward operator")
        else:
            p.drawLine(x0, y0, x0, y0 - 26)
            p.drawText(x0 - 4, y0 - 30, "+X")
        # Q chart
        cx, cy, R = self.width() - 34, 34, 18
        p.setPen(QPen(QColor(t.faint), 1))
        p.drawEllipse(QPointF(cx, cy), R * 0.55, R * 0.55)
        q = self.geom.q if self.geom else 9
        for qq in range(1, 10):
            tz, tr = tip_vector(qq)
            sy = 1 if self.x_down else -1
            at = QPointF(cx + tz * R, cy + sy * tr * R)
            on = qq == q or (qq == 9 and q == 0)
            p.setPen(QPen(QColor(t.accent if on else t.muted), 1))
            p.setBrush(QColor(t.accent) if on else Qt.NoBrush)
            p.drawEllipse(at, 2.6, 2.6)
            p.setBrush(Qt.NoBrush)
        p.setPen(QColor(t.muted))
        p.drawText(QRectF(cx - 40, cy + R + 2, 80, 14), Qt.AlignCenter, f"Q{q}")
