"""Mounted front/back angles, LinuxCNC convention (TE-1).

LinuxCNC 2.9 (lathe user guide, tool orientation): "FRONTANGLE and
BACKANGLE are clockwise starting at a line parallel to Z+". Read on the
physical axes (+X = larger radius, drawn up) with each angle taken along the
edge toward the tip, this reproduces the Industry GUI's right-hand OD values
(MCLNR I95 J175: the side edge rises at 85 deg and the end edge at 5 deg
from the tip). The same rule then gives every pose directly:

=========  ==========  =============
pose       Q (usual)   MCLNR front/back
=========  ==========  =============
RH OD      2           95 / 175
LH OD      1           85 / 5
RH ID      3           265 / 185
LH ID      4           275 / 355
=========  ==========  =============

Catalog styles are written in the RH OD pose and converted once with
``mount``; the stored ``front_angle``/``back_angle`` are the mounted values,
and the drawing uses them as they are (no second reflection). Imported I/J
are preserved until an intentional edit; ``check`` only reports when they
look like another pose than Q says.
"""

from __future__ import annotations

from typing import Optional, Tuple

from .orientation import tip_vector

# UX-B3: directions derived from mounted I/J stay provisional (estimated)
# until this convention is verified against the controller's own display
# (TE-1 machine check: LinuxCNC 2.9 angle convention vs the AXIS renderer).
CONVENTION_VERIFIED = False


def pose(tool) -> Tuple[bool, bool]:
    """(left, internal) of a tool: from Q where Q has a diagonal tip,
    otherwise from hand and kind."""
    q = tool.q() if hasattr(tool, "q") else None
    if q in (1, 2, 3, 4):
        tz, tr = tip_vector(q)
        return tz > 0, tr > 0
    return getattr(tool, "hand", "right") == "left", bool(getattr(tool, "internal", False))


def _norm(a: float) -> float:
    a = a % 360.0
    return 0.0 if abs(a - 360.0) < 1e-9 else a


def mount(front: float, back: float, left: bool, internal: bool) -> Tuple[float, float]:
    """RH OD catalog angles -> mounted LinuxCNC angles for the pose."""
    def one(a):
        if left:
            a = 180.0 - a
        if internal:
            a = -a
        return round(_norm(a), 6)
    return one(float(front)), one(float(back))


def unmount(front: float, back: float, left: bool, internal: bool) -> Tuple[float, float]:
    """Inverse of ``mount`` (the operations are self-inverse in this order)."""
    def one(a):
        if internal:
            a = -a
        if left:
            a = 180.0 - a
        return round(_norm(a), 6)
    return one(float(front)), one(float(back))


def edge_direction(angle: float) -> Tuple[float, float]:
    """(z, r) unit vector from the tip outward along an edge with mounted
    LinuxCNC angle ``angle``."""
    import math
    a = math.radians(180.0 - float(angle))
    return math.cos(a), math.sin(a)


def check(tool) -> Optional[str]:
    """A note when the stored angles look like a different pose than Q
    implies (e.g. an imported boring bar still carrying RH OD I/J)."""
    f, b = getattr(tool, "front_angle", None), getattr(tool, "back_angle", None)
    if f is None or b is None or tool.kind not in ("turn_od", "bore", "thread_od", "thread_id", "form", "custom"):
        return None
    left, internal = pose(tool)
    want_l, want_i = left, internal
    for l in (False, True):
        for i in (False, True):
            rf, rb = unmount(f, b, l, i)
            # a plausible RH OD pose has both edges pointing into the upper half
            if 0.0 < rf < 180.0 and 0.0 < rb < 180.0 and (l, i) == (want_l, want_i):
                return None
    for l in (False, True):
        for i in (False, True):
            rf, rb = unmount(f, b, l, i)
            if 0.0 < rf < 180.0 and 0.0 < rb < 180.0:
                names = {(False, False): "RH OD", (True, False): "LH OD",
                         (False, True): "RH ID", (True, True): "LH ID"}
                return (f"I{f:g}/J{b:g} are the {names[(l, i)]} pose but Q{tool.q()} is "
                        f"{names[(want_l, want_i)]}; mounted values would be "
                        f"I{mount(rf, rb, want_l, want_i)[0]:g}/J{mount(rf, rb, want_l, want_i)[1]:g}.")
    return None
