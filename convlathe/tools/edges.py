"""Usable cutting edges of a turning insert (W1-Q1).

Q gives the tip direction only (L3); it cannot give edge lengths. The end
(minor) edge is one physical segment (``EdgeModel.tangent`` -> ``end``,
relative to the nose centre) shared by the tool preview, the material sweep,
the planners' reach limits and radial roughing (UX-B3). Its angle and its
length are resolved independently, each with its own confidence:

* angle: ``extra["end_angle"]`` (operator) > ``extra["mfr_end_angle"]`` >
  validated mounted I/J (``tools.mounting``; provisional until
  ``mounting.CONVENTION_VERIFIED`` and ``mount_confirmed``) > insert shape
  with ``kappa`` (confirmed by ``mount_confirmed``) > 3 deg default;
* length (along the edge from the nose tangent point):
  ``extra["usable_edge"]``/``["end_edge"]`` (operator) >
  ``extra["mfr_usable_edge"]`` > half the insert's edge minus the nose
  radius (an estimate) > 3 mm default (an estimate).

``assumed`` is True when either property is an estimate. Such an edge may
drive the preview and the pass schedule and may suggest a contact
(``PART_OVERCUT_SUSPECTED``), but it can neither prove a gouge nor prove
that a rib is gone for a later rapid (W1-Q1).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional, Tuple

DEFAULT_END_EDGE = 3.0
DEFAULT_END_ANGLE = 3.0
DEFAULT_KAPPA = 95.0

# ISO 1832 shape letter -> included (corner) angle, degrees
SHAPE_ANGLE = {"C": 80.0, "D": 55.0, "E": 75.0, "K": 55.0, "M": 86.0, "S": 90.0,
               "T": 60.0, "V": 35.0, "W": 80.0, "R": None}
# ANSI inscribed-circle code (eighths of an inch) and ISO edge-length code
_ANSI_IC = {"1": 1 / 8, "2": 1 / 4, "3": 3 / 8, "4": 1 / 2, "5": 5 / 8, "6": 3 / 4, "8": 1.0}


@dataclass
class EdgeModel:
    """The trailing end (minor) edge as one physical segment (UX-B3).

    ``tangent`` is where the edge leaves the nose arc and ``end`` the end of
    its usable part, both relative to the nose centre in physical (z, r)
    (+r = larger radius) for the tool's mounted pose; ``direction`` is the
    unit vector from ``tangent`` to ``end``. Every consumer (tool preview,
    material sweep, reach limits, roughing) uses these endpoints."""

    usable: float        # physical usable length along the edge from the nose tangent, mm
    angle: float         # end-cutting-edge angle, deg (rise away from the work)
    edge_length: Optional[float]   # geometric cutting-edge length, mm (None if unknown)
    assumed: bool        # either property estimated: the edge cannot prove a contact or a clearance
    source: str          # length source: operator | manufacturer | insert (half edge) | default
    angle_assumed: bool = True
    angle_source: str = "default"   # operator | manufacturer | mounted I/J | insert+kappa | default
    length_assumed: bool = True
    direction: Tuple[float, float] = (1.0, 0.0)
    tangent: Tuple[float, float] = (0.0, 0.0)
    end: Tuple[float, float] = (0.0, 0.0)

    @property
    def reach(self) -> float:
        """Projected Z distance from the nose centre to the usable end."""
        return abs(self.end[0])


def _ic_mm(shape: str, rest: str) -> Optional[float]:
    """Inscribed circle from the size code after the four ISO letters:
    ISO metric ``120408`` (first two digits = edge length, mm) or ANSI
    ``432`` (first digit = IC in eighths of an inch)."""
    m = re.match(r"(\d+)", rest)
    if not m:
        return None
    code = m.group(1)
    if len(code) >= 4:
        return _ic_from_edge(shape, float(code[:2]))
    ic_in = _ANSI_IC.get(code[0])
    return None if ic_in is None else ic_in * 25.4


def _ic_from_edge(shape: str, L: float) -> float:
    a = SHAPE_ANGLE.get(shape)
    if shape == "T":
        return L / math.sqrt(3.0)
    if a is None:
        return L
    return L * math.sin(math.radians(a))


def _edge_from_ic(shape: str, ic: float) -> float:
    a = SHAPE_ANGLE.get(shape)
    if shape == "T":
        return ic * math.sqrt(3.0)
    if a is None:          # round: no straight edge; treat the IC as the length
        return ic
    return ic / math.sin(math.radians(a))


def _pose_signs(tool) -> Tuple[float, float]:
    """(trail, out): +1/-1 Z direction the end edge trails toward (away from
    the cut, opposite the tip's Z sign from Q) and the radial direction away
    from the work (+1 OD, -1 ID)."""
    tz = tool.tip_dir()[0] if hasattr(tool, "tip_dir") else -1.0
    trail = -1.0 if tz > 0 else 1.0
    out = -1.0 if bool(getattr(tool, "internal", False)) else 1.0
    return trail, out


def _mounted_direction(tool, shape: str) -> Optional[Tuple[float, float]]:
    """Physical end-edge direction from validated mounted I/J, or None.

    Valid means: both angles given, they read as the pose Q implies
    (``mounting.check``), unmounted to the RH OD pose they satisfy
    0 < I < J < 180, J - I matches the insert's included angle when the
    shape is known, and the derived edge trails away from the cut and rises
    away from the work. No global ``180 - J`` rule: the shared mounting
    helper gives the direction for every pose."""
    from . import mounting
    f, b, known = mounting.axis_angles(tool)          # TE-1: by the tool's angle convention
    if f is None or b is None or not known:
        return None
    if mounting.check(tool) is not None:
        return None
    left, internal = mounting.pose(tool)
    rf, rb = mounting.unmount(f, b, left, internal)
    if not (0.0 < rf < rb < 180.0):
        return None
    inc = SHAPE_ANGLE.get(shape)
    if inc and abs((rb - rf) - inc) > 2.0:
        return None
    d = mounting.edge_direction(b)
    trail, out = _pose_signs(tool)
    if d[0] * trail <= 1e-6 or d[1] * out < -1e-9:
        return None
    return d


def end_edge(tool) -> EdgeModel:
    """Resolve the end edge's angle and length independently (UX-B3):
    explicit operator, then manufacturer values for each property; the
    direction from validated mounted I/J, then the insert's included angle
    with kappa, then the 3 deg default; the length from the insert's half
    edge, then the 3 mm default. Directions from I/J stay provisional
    (assumed) until the mounting convention is verified on the controller
    (``tools.mounting.CONVENTION_VERIFIED``, TE-1) and the operator confirms
    the mounting (``extra["mount_confirmed"]``); half-edge and default
    lengths are always estimates."""
    from . import mounting
    extra = dict(getattr(tool, "extra", {}) or {})
    nr = max(float(getattr(tool, "nose_radius", 0.0) or 0.0), 0.0)
    trail, out = _pose_signs(tool)
    ins = str(getattr(tool, "insert", "") or "").strip().upper()
    shape = ins[:1] if ins[:1] in SHAPE_ANGLE and len(ins) >= 4 else ""

    # ---- length ----------------------------------------------------------
    L_geo = None
    if "end_edge" in extra or "usable_edge" in extra:
        usable, l_src, l_assumed = float(extra.get("usable_edge", extra.get("end_edge"))), "operator", False
    elif "mfr_usable_edge" in extra:
        usable, l_src, l_assumed = float(extra["mfr_usable_edge"]), "manufacturer", False
    else:
        ic = _ic_mm(shape, ins[4:]) if shape else None
        if ic is not None:
            L_geo = _edge_from_ic(shape, ic)
            usable, l_src, l_assumed = max(0.5 * L_geo - nr, 0.0), "insert (half edge)", True
        else:
            usable, l_src, l_assumed = DEFAULT_END_EDGE, "insert" if shape else "default", True

    # ---- direction -------------------------------------------------------
    d = None
    if "end_angle" in extra:
        ang, a_src, a_assumed = float(extra["end_angle"]), "operator", False
    elif "mfr_end_angle" in extra:
        ang, a_src, a_assumed = float(extra["mfr_end_angle"]), "manufacturer", False
    else:
        d = _mounted_direction(tool, shape)
        if d is not None:
            ang = math.degrees(math.atan2(abs(d[1]), abs(d[0])))
            a_src = "mounted I/J"
            a_assumed = not (mounting.CONVENTION_VERIFIED and bool(extra.get("mount_confirmed")))
        elif shape:
            eps = SHAPE_ANGLE[shape] or 90.0
            kappa = float(extra.get("kappa", DEFAULT_KAPPA))
            ang = max(180.0 - kappa - eps, 0.5)
            a_src = "insert+kappa"
            a_assumed = not (bool(extra.get("mount_confirmed")) and "kappa" in extra)
        else:
            ang, a_src, a_assumed = DEFAULT_END_ANGLE, "default", True
    if d is None:
        a = math.radians(ang)
        d = (trail * math.cos(a), out * math.sin(a))

    # ---- one physical segment: nose tangent point and usable end -----------
    n = (d[1], -d[0])                       # normal of the edge line, toward the work
    if n[1] * out > 0 or (abs(n[1]) < 1e-12 and n[0] * trail > 0):
        n = (-n[0], -n[1])
    tangent = (nr * n[0], nr * n[1])
    end = (tangent[0] + usable * d[0], tangent[1] + usable * d[1])
    return EdgeModel(usable, ang, L_geo, bool(a_assumed or l_assumed), l_src,
                     angle_assumed=bool(a_assumed), angle_source=a_src, length_assumed=bool(l_assumed),
                     direction=d, tangent=tangent, end=end)
