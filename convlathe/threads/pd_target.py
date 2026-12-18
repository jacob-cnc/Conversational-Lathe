"""Cut depth from a pitch-diameter target and the tool tip (thread templates, T5).

The thread planner cuts to a root diameter. For a template that lands in the
middle of the tolerance zone, that root comes from the PD target and the
actual tool tip, not from the class minor max:

* V tip with radius r, flank half angle t (60°, 29°, 30° forms):
  ``tip_d = pd - P / (2 tan t) + 2 r (1 / sin t - 1)``
* flat tip of width F (Acme, trapezoidal full-profile inserts):
  ``tip_d = pd - (P/2 - F) / tan t``

The groove width at the pitch line is P/2 by definition of the pitch
diameter, which is all both formulas use. Stdlib only; lengths in any one unit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from . import thread_data as _td
from .thread_data import FORMS


def half_angle(form: str) -> float:
    """Flank half angle, radians."""
    return math.radians(FORMS[form][0] / 2.0)


def tip_diameter(pd: float, pitch: float, form: str, tip_radius: float = 0.0,
                 tip_flat: Optional[float] = None) -> float:
    """Diameter the tool tip must reach (external thread) for ``pd``."""
    t = half_angle(form)
    if tip_flat:
        return pd - (pitch / 2.0 - tip_flat) / math.tan(t)
    return pd - pitch / (2.0 * math.tan(t)) + 2.0 * tip_radius * (1.0 / math.sin(t) - 1.0)


@dataclass(frozen=True)
class Tip:
    """Effective cutting tip of a threading tool, shared by the planner (cut
    depth) and the material model (what the tip removes), mm and degrees."""
    radius: float                 # tip radius (0 for a flat tip)
    flat: Optional[float]         # flat tip width, or None
    included: float               # included flank angle

    @property
    def half(self) -> float:
        return math.radians(self.included / 2.0)


def effective_tip(tool, form: Optional[str] = None) -> Tip:
    """``extra["tip_flat"]`` wins over ``extra["tip_radius"]``, which wins over
    the tool's nose radius. The flank angle is the tool's own
    (``tool_flank_angle``), else the thread form, else 60°. The material model
    calls this without a form, so a tool whose own angle is unknown is
    flagged by the planner (THREAD_TOOL_ANGLE) instead of silently differing."""
    extra = getattr(tool, "extra", None) or {}
    flat = extra.get("tip_flat")
    radius = extra.get("tip_radius", getattr(tool, "nose_radius", 0.0) or 0.0)
    inc = tool_flank_angle(tool) or (FORMS[form][0] if form in FORMS else 60.0)
    if flat:
        return Tip(0.0, float(flat), float(inc))
    return Tip(float(radius or 0.0), None, float(inc))


def tool_flank_angle(tool) -> Optional[float]:
    """Included flank angle the tool itself declares: ``extra["flank_angle"]``,
    else read from a form-specific insert designation (Acme 29°, trapezoidal
    30°, ISO/UN/60 partial profile 60°). None when unknown."""
    extra = getattr(tool, "extra", None) or {}
    if extra.get("flank_angle"):
        return float(extra["flank_angle"])
    code = str(getattr(tool, "insert", "") or "").upper().replace(" ", "")
    if "ACME" in code:
        return 29.0
    if code.endswith("TR"):
        return 30.0
    if code.endswith(("A60", "AG60", "G60", "N60", "ISO", "UN", "UNR")):
        return 60.0
    return None


def tool_tip(tool) -> tuple:
    """(tip_radius, tip_flat) of a threading tool, mm (see ``effective_tip``)."""
    t = effective_tip(tool)
    return t.radius, t.flat


def thread_roots(job, feature) -> list:
    """[(operation, root Ø mm)] for every enabled thread operation on a
    PD-targeted external thread, in program order, each with its own tool.
    The LAST one cuts the finished form and sets the target (T7)."""
    out = []
    for o in job.operations:
        if o.type == "thread" and o.enabled and feature.id in (o.feature_ids or []):
            r = _root_for(feature, job.tool(o.tool_id))
            if r is not None:
                out.append((o, r))
    return out


def resolved_root(job, feature) -> Optional[float]:
    """Current root diameter (mm) of a PD-targeted external thread: the root
    the LAST enabled thread operation on it cuts with its tool. None when the
    feature has no ``pd_target``, no such operation, or is internal."""
    roots = thread_roots(job, feature)
    return roots[-1][1] if roots else None


def _root_for(feature, tool) -> Optional[float]:
    fp = feature.params or {}
    if fp.get("pd_target") is None or fp.get("internal") or getattr(feature, "side", "od") == "id":
        return None
    if tool is None:
        return None
    form, pitch = fp.get("form"), fp.get("pitch")
    if (form is None or pitch is None) and fp.get("designation"):
        from ..units import MM_PER_IN
        s = _td.size(fp["designation"])
        form, pitch = form or s.form, pitch or s.pitch * MM_PER_IN
    t = effective_tip(tool, form)
    return tip_diameter(float(fp["pd_target"]), float(pitch), form or "60", t.radius, t.flat)


def relief_floor(job, groove) -> Optional[float]:
    """Floor diameter (mm) of a thread relief derived from the thread's current
    root (T3/T7): ``relief_for`` names the thread feature and
    ``relief_clearance`` the diametral clearance. None for any other groove,
    or while the root is unknown (the saved ``d_floor`` then applies)."""
    fp = groove.params or {}
    tid = fp.get("relief_for")
    if not tid:
        return None
    thread = next((f for f in job.features if f.id == tid), None)
    root = resolved_root(job, thread) if thread is not None else None
    if root is None:
        return None
    return root - float(fp.get("relief_clearance", 0.10))
