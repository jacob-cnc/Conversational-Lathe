"""One conversion for face-grooving blades (Codex TE-2).

A face-grooving blade plunges along -Z. Its cutting face is flat at the
bottom (z_b) between two corners: the inner corner (toward the axis, radius
``nose_radius``) and the outer corner (radius ``extra["nose_radius_outer"]``,
default the same). ``width`` is the full radial width, edge to edge.

The operator measures the offset at one point of the cutting face, named by
``extra["face_ref"]``: ``inner`` (inner edge), ``outer`` (outer edge) or
``center`` (middle of the width). That is the controlled point C the
G-code positions. Q stays editable; Q2 (inner) and Q3 (outer) are only the
conventional suggestions, and center is a position reference, not a Q.

The plan's (z, r) point for every move is ``P = C - tip_offset`` so the post
(which adds ``tip_offset``) emits C. Planner, material sweep, preview and
post all read these functions, so one reference produces one physical groove.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

REFS = ("inner", "outer", "center")


@dataclass(frozen=True)
class FaceBlade:
    width: float
    nr_in: float
    nr_out: float
    ref: str
    tip: Tuple[float, float]      # unit tip vector of the tool's Q

    @property
    def flat(self) -> float:
        """Length of the flat cutting face between the corner arcs."""
        return max(self.width - self.nr_in - self.nr_out, 0.0)

    @property
    def ref_from_inner_edge(self) -> float:
        """Radial distance of the controlled point from the inner edge."""
        return {"inner": 0.0, "outer": self.width, "center": self.width / 2.0}[self.ref]

    @property
    def ref_radius(self) -> float:
        """Corner radius the post uses with Q (the touched corner's radius;
        the inner radius for a center reference)."""
        return self.nr_out if self.ref == "outer" else self.nr_in

    def tip_offset(self) -> Tuple[float, float]:
        return (self.tip[0] * self.ref_radius, self.tip[1] * self.ref_radius)

    def plan_from_inner(self) -> Tuple[float, float]:
        """P - IC: plan point relative to the inner corner's nose centre."""
        tz, tr = self.tip_offset()
        return (-self.nr_in - tz, self.ref_from_inner_edge - self.nr_in - tr)

    def inner_edge_from_plan(self) -> Tuple[float, float]:
        """(z_b, r_inner_edge) relative to the plan point."""
        dz, dr = self.plan_from_inner()
        return (-self.nr_in - dz, -self.nr_in - dr)


def face_ref(tool) -> str:
    ref = str(((getattr(tool, "extra", None) or {}).get("face_ref") or "inner")).lower()
    return ref if ref in REFS else "inner"


def face_blade(tool) -> FaceBlade:
    extra = getattr(tool, "extra", None) or {}
    nr_in = max(float(getattr(tool, "nose_radius", 0.0) or 0.0), 0.0)
    nr_out = extra.get("nose_radius_outer")
    nr_out = nr_in if nr_out is None else max(float(nr_out), 0.0)
    w = float(getattr(tool, "width", 0.0) or 0.0) or (nr_in + nr_out)
    from .orientation import tip_vector
    q = tool.q() if hasattr(tool, "q") else getattr(tool, "orientation", None)
    return FaceBlade(w, nr_in, nr_out, face_ref(tool), tuple(tip_vector(q)))
