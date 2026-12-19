"""Native G76 motion as LinuxCNC 2.9.10 executes it (interp_convert.cc
``convert_threading_cycle`` / ``threading_pass``), untapered (E0 L0).

All values are radial mm in the (z, r) section frame: ``i`` is the signed
radial I (negative = external), ``j`` and ``k`` radial depths, as the
interpreter has them after its G7 halving. Each pass is

    back (traverse)  r = safe -/+ (end_depth - depth), z = start - zoff
    in   (traverse)  r = safe -/+ depth,               z = start - zoff
    over (synced)    r = safe -/+ depth,               z = target - zoff
    out  (traverse)  r = safe -/+ (depth - end_depth), z = target - zoff

with zoff = (depth - |i|) * tan(q) and target = end_z + |k| * tan(q)
(both negated when the thread runs toward +Z), and the cycle ends with a
traverse to (end_z, start r). This is the native model; explicit G33 passes
are planned separately and need not match it.
"""

from __future__ import annotations

import math
from typing import List, Tuple

Step = Tuple[str, float, float]      # (kind, z, r): kind rapid | thread


def g76_depths(i: float, j: float, k: float, r: float, h: int) -> List[float]:
    """Radial depths from the drive line, as the interpreter's loop makes them.
    Pass i/j/k in the posted units (after the G7 halving) so the float
    comparisons are the interpreter's own (TC-6)."""
    full = abs(i)
    end_depth = abs(k) + full
    deg = r if r and r >= 1.0 else 1.0
    out, depth, n = [], full + abs(j), 1
    while depth < end_depth and n <= 1000:
        out.append(depth)
        n += 1
        depth = full + abs(j) * n ** (1.0 / deg)
    return out + [end_depth] * (max(0, int(h)) + 1)


def g76_motion(start: Tuple[float, float], end_z: float, i: float, j: float, k: float,
               q_deg: float, r: float = 1.0, h: int = 0, unit: float = 1.0) -> List[Step]:
    """``start``/``end_z`` in mm; ``i``/``j``/``k`` in units of ``unit`` mm
    (1.0 = mm; 25.4 = inch words as posted, halved under G7). The pass loop
    runs in those units, like the interpreter, and results come back in mm."""
    depths = [d * unit for d in g76_depths(i, j, k, r, h)]
    i, j, k = i * unit, j * unit, k * unit
    z0, safe = start
    boring = i > 0.0
    s = 1.0 if boring else -1.0                 # direction of cutting in r
    full = abs(i)
    end_depth = abs(k) + full
    ang = math.radians(0.0 if q_deg == -1 else q_deg)
    if end_z > z0:
        ang = -ang
    target = end_z + abs(k) * math.tan(ang)
    steps: List[Step] = []
    for depth in depths:
        zoff = (depth - full) * math.tan(ang)
        steps.append(("rapid", z0 - zoff, safe - s * (end_depth - depth)))
        steps.append(("rapid", z0 - zoff, safe + s * depth))
        steps.append(("thread", target - zoff, safe + s * depth))
        steps.append(("rapid", target - zoff, safe + s * (depth - end_depth)))
    steps.append(("rapid", end_z, safe))
    return steps
