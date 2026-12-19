"""Tool front/back angles: conventions and physical edge directions (TE-1).

Codex ran the LinuxCNC 2.9.10 and 2.9.6 AXIS ``lathetool`` renderers
headlessly (agent-sync/codex-lathe.md, "TE-1 · Offline verification"):
AXIS draws each edge from the nose outward along ``(cos a, sin a)`` in
machine (Z, radial X) coordinates. The official sim ``lathe.tbl`` Q1-4
tools (I95 J155 / I85 J25 / I275 J335 / I265 J205) are one 60 deg wedge in
the four diagonal poses. The Industry GUI instead stores "local" angles,
measured from the feed toward air in a Q-specific frame (I95 J175 for an
MCLNR in every pose).

So a stored angle pair is only meaningful with its convention, kept in
``tool.extra["angle_convention"]``:

* ``axis``            LinuxCNC/AXIS table values (what this program writes
                      from its own catalog and editor);
* ``industry-local``  Industry GUI values (``ice`` tool-table lines);
* missing/other       unknown: existing saved jobs, plain tables of unknown
                      origin. Never converted; drawn provisionally as AXIS
                      values and never used as evidence.

Raw values are never rewritten. Conversion happens when reading
(``axis_angles``) and, for an Industry table, when writing (``table_angles``).
For the diagonal poses, Industry local ``a`` -> AXIS is Q1 ``a``, Q2
``180 - a``, Q3 ``180 + a``, Q4 ``-a`` (mod 360). Q0/Q5-Q9 local values are
not converted. Front/back identity is kept.

| Pose      | Industry local | AXIS      |
|-----------|----------------|-----------|
| Q1 LH OD  | 95 / 175       | 95 / 175  |
| Q2 RH OD  | 95 / 175       | 85 / 5    |
| Q3 RH ID  | 95 / 175       | 275 / 355 |
| Q4 LH ID  | 95 / 175       | 265 / 185 |

The installed controller has not been checked (Codex: keep the
machine-specific check open), so ``CONVENTION_VERIFIED`` stays False and
directions derived from I/J remain estimates (UX-B3).
"""

from __future__ import annotations

import math
from typing import Optional, Tuple

from .orientation import tip_vector

CONVENTION_VERIFIED = False

AXIS = "axis"
INDUSTRY = "industry-local"
CONVENTIONS = (AXIS, INDUSTRY)
_POSE_Q = {(False, False): 2, (True, False): 1, (False, True): 3, (True, True): 4}
POSE_NAMES = {2: "RH OD", 1: "LH OD", 3: "RH ID", 4: "LH ID"}


def _norm(a: float) -> float:
    a = float(a) % 360.0
    return 0.0 if abs(a - 360.0) < 1e-9 else round(a, 6)


def pose(tool) -> Tuple[bool, bool]:
    """(left, internal) of a tool: from Q where Q has a diagonal tip,
    otherwise from hand and kind."""
    q = tool.q() if hasattr(tool, "q") else None
    if q in (1, 2, 3, 4):
        tz, tr = tip_vector(q)
        return tz > 0, tr > 0
    return getattr(tool, "hand", "right") == "left", bool(getattr(tool, "internal", False))


def pose_q(tool) -> Optional[int]:
    q = tool.q() if hasattr(tool, "q") else None
    return q if q in (1, 2, 3, 4) else None


# ---- conversions --------------------------------------------------------

def local_to_axis(a: float, q: int) -> float:
    return _norm({1: a, 2: 180.0 - a, 3: 180.0 + a, 4: -a}[q])


def axis_to_local(a: float, q: int) -> float:
    return _norm({1: a, 2: 180.0 - a, 3: a - 180.0, 4: -a}[q])


def mount(front: float, back: float, left: bool, internal: bool) -> Tuple[float, float]:
    """Catalog angles (entering angle kappa and kappa + included, the same
    numbers as Industry local) -> AXIS values for the pose."""
    q = _POSE_Q[(bool(left), bool(internal))]
    return local_to_axis(front, q), local_to_axis(back, q)


def unmount(front: float, back: float, left: bool, internal: bool) -> Tuple[float, float]:
    """AXIS values -> catalog (local) angles for the pose."""
    q = _POSE_Q[(bool(left), bool(internal))]
    return axis_to_local(front, q), axis_to_local(back, q)


def edge_direction(angle: float) -> Tuple[float, float]:
    """(z, r) unit vector from the nose outward along an edge with AXIS
    angle ``angle`` (AXIS lathetool: (cos a, sin a))."""
    a = math.radians(float(angle))
    return math.cos(a), math.sin(a)


def convention(tool) -> Optional[str]:
    c = (getattr(tool, "extra", None) or {}).get("angle_convention")
    return c if c in CONVENTIONS else None


def axis_angles(tool) -> Tuple[Optional[float], Optional[float], bool]:
    """(front, back, known) as AXIS values. ``known`` is False when the
    convention is unknown or cannot be converted for this Q; the raw values
    are then returned as they are, for a provisional drawing only."""
    f, b = getattr(tool, "front_angle", None), getattr(tool, "back_angle", None)
    if f is None or b is None:
        return f, b, False
    conv = convention(tool)
    if conv == AXIS:
        return float(f), float(b), True
    if conv == INDUSTRY:
        q = pose_q(tool)
        if q is not None:
            return local_to_axis(f, q), local_to_axis(b, q), True
    return float(f), float(b), False


def table_angles(tool, target: str) -> Tuple[float, float]:
    """I/J to write to a table in ``target`` convention. Raw values when the
    tool already carries that convention (or its own is unknown); otherwise
    converted through AXIS for a diagonal Q."""
    f, b = float(tool.front_angle or 0.0), float(tool.back_angle or 0.0)
    conv = convention(tool)
    if conv is None or conv == target:
        return f, b
    af, ab, known = axis_angles(tool)
    if not known:
        return f, b
    if target == AXIS:
        return af, ab
    q = pose_q(tool)
    if q is None:
        return f, b
    return axis_to_local(af, q), axis_to_local(ab, q)


def check(tool) -> Optional[str]:
    """A note when the stored angles cannot be trusted for this tool:
    unknown convention, or edges that do not trail the cut and rise away
    from the work for the pose Q gives."""
    f, b = getattr(tool, "front_angle", None), getattr(tool, "back_angle", None)
    if f is None or b is None or tool.kind not in ("turn_od", "bore", "thread_od", "thread_id", "form", "custom"):
        return None
    af, ab, known = axis_angles(tool)
    if not known:
        if convention(tool) is None:
            return (f"I{f:g}/J{b:g}: angle convention unknown (LinuxCNC or Industry local); "
                    "drawn as LinuxCNC values, provisional.")
        return f"I{f:g}/J{b:g} (Industry local) cannot be converted for Q{tool.q()}; provisional."
    q = pose_q(tool)
    if q is None:
        return None
    lf, lb = axis_to_local(af, q), axis_to_local(ab, q)
    if 0.0 < lf < lb < 180.0:
        return None
    for qq in (1, 2, 3, 4):
        lf2, lb2 = axis_to_local(af, qq), axis_to_local(ab, qq)
        if 0.0 < lf2 < lb2 < 180.0:
            return (f"I{f:g}/J{b:g} draw a {POSE_NAMES[qq]} tool but Q{q} is {POSE_NAMES[q]}; "
                    f"LinuxCNC values for Q{q} would be I{local_to_axis(lf2, q):g}/J{local_to_axis(lb2, q):g}.")
    return f"I{f:g}/J{b:g} do not describe a {POSE_NAMES[q]} tool."
