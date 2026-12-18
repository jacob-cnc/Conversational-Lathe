"""Face-grooving blade: the one reference conversion (TE-2).

A face-grooving blade spans radially from its inner edge ``r_lo`` to its
outer edge ``r_lo + width`` and plunges along -Z; its front (cutting) end is
at ``z_end``. Its two front corners may have different radii
(``extra["corner_radii"] = [inner, outer]``, default ``nose_radius`` both).

The touched-off reference is ``extra["face_ref"]``: inner, outer or center
(a position reference on the blade's middle). Without one it follows Q
(Q2 inner, Q3 outer, Q6/Q7/Q8 center); otherwise inner. Inner Q2 and outer
Q3 are only the conventional suggestions: Q stays editable.

Planner, material sweep, preview and post meet at one point: the plan's
move position ``P`` is what the post treats as the nose centre, so the
controlled point it writes is ``C = P + nose_radius * tip_vector(Q)``
(post/linuxcnc.py). ``C`` must be the reference point of the physical blade:
``(z_end, r_lo)`` inner, ``(z_end, r_lo + w)`` outer, ``(z_end, r_lo + w/2)``
center. ``plan_point`` and ``blade_at`` are the two directions of that
conversion and nothing else converts. So an inner Ø40, a center Ø43 and an
outer Ø46 reference on a 3 mm blade all describe the same physical groove.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

from .orientation import tip_vector

REFS = ("inner", "center", "outer")
_Q_REF = {2: "inner", 3: "outer", 6: "center", 7: "center", 8: "center"}


def face_ref(tool) -> str:
    ref = str((getattr(tool, "extra", None) or {}).get("face_ref") or "").lower()
    if ref in REFS:
        return ref
    q = getattr(tool, "orientation", None)
    return _Q_REF.get(int(q), "inner") if q is not None else "inner"


@dataclass
class FaceBlade:
    width: float
    r_inner: float              # inner (-X) front corner radius
    r_outer: float              # outer (+X) front corner radius
    ref: str
    nr: float                   # tool.nose_radius, the post's radius
    tip: Tuple[float, float]    # tip_vector(Q)

    @classmethod
    def of(cls, tool) -> "FaceBlade":
        nr = max(float(getattr(tool, "nose_radius", 0.0) or 0.0), 0.0)
        cr = (getattr(tool, "extra", None) or {}).get("corner_radii")
        ri, ro = (float(cr[0]), float(cr[1])) if cr else (nr, nr)
        q = tool.q() if hasattr(tool, "q") else 2
        return cls(float(getattr(tool, "width", 0.0) or 0.0), max(ri, 0.0), max(ro, 0.0),
                   face_ref(tool), nr, tip_vector(q))

    def ref_offset(self) -> float:
        """Reference point's radius above the blade's inner edge."""
        return {"inner": 0.0, "outer": self.width, "center": self.width / 2.0}[self.ref]

    def plan_point(self, z_end: float, r_lo: float) -> Tuple[float, float]:
        """Plan (nose-centre) position for a blade with front at ``z_end`` and
        inner edge at ``r_lo``."""
        cz, cr = z_end, r_lo + self.ref_offset()
        return cz - self.nr * self.tip[0], cr - self.nr * self.tip[1]

    def blade_at(self, p: Tuple[float, float]) -> Tuple[float, float]:
        """Inverse: (z_end, r_lo) of the blade for plan position ``p``."""
        cz, cr = p[0] + self.nr * self.tip[0], p[1] + self.nr * self.tip[1]
        return cz, cr - self.ref_offset()

    def controlled_point(self, p: Tuple[float, float]) -> Tuple[float, float]:
        return p[0] + self.nr * self.tip[0], p[1] + self.nr * self.tip[1]

    def outline(self, z_end: float = 0.0, r_lo: float = 0.0, length: float = 10.0) -> List[Tuple[float, float]]:
        """Closed (z, r) outline of the blade's cutting end, corners rounded."""
        import math
        w, ri, ro = self.width, min(self.r_inner, self.width / 2), min(self.r_outer, self.width / 2)
        pts = [(z_end + length, r_lo)]
        for k in range(7):          # inner corner: from -X side round to the front
            a = math.radians(270 - 90 * k / 6)
            pts.append((z_end + ri + ri * math.cos(a), r_lo + ri + ri * math.sin(a)))
        for k in range(7):          # outer corner: from the front round to +X side
            a = math.radians(180 - 90 * k / 6)
            pts.append((z_end + ro + ro * math.cos(a), r_lo + w - ro + ro * math.sin(a)))
        pts.append((z_end + length, r_lo + w))
        return pts
