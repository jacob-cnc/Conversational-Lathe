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
from typing import Optional, Tuple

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
    """[(operation, root Ø mm or None)] for every enabled thread operation on
    the feature, in program order, each with its own tool (from the single
    resolution, ``threads.resolve``). The LAST one sets the target (T7)."""
    from .resolve import resolve_thread
    r = resolve_thread(job, feature)
    return [(job.operation(o.op_id), o.root) for o in r.ops]


def resolved_root(job, feature) -> Optional[float]:
    """Finished root diameter (mm) of a PD-targeted external thread: the root
    the LAST enabled thread operation cuts with its tool. None when that is
    unresolved (no ``pd_target``, no operation, missing final tool, input
    conflict) - never an earlier operation's root or a saved value."""
    from .resolve import resolve_thread
    return resolve_thread(job, feature).final_root


def relief_state(job, groove) -> Tuple[Optional[float], Optional[str]]:
    """(floor Ø mm, reason) of a linked thread relief (T3/T7): ``relief_for``
    names the thread feature, ``relief_clearance`` the diametral clearance.
    (None, None) for an independent groove (its own ``d_floor`` applies);
    (None, reason) when the linked root is unresolved."""
    fp = groove.params or {}
    tid = fp.get("relief_for")
    if not tid:
        return None, None
    thread = next((f for f in job.features if f.id == tid), None)
    if thread is None:
        return None, f"linked thread {tid} does not exist"
    from .resolve import resolve_thread
    r = resolve_thread(job, thread)
    if r.final_root is None:
        why = {"conflict": "the thread's pitch/form conflict with its designation",
               "missing_tool": "the final thread operation has no tool",
               "no_op": "no enabled thread operation cuts the thread",
               "no_target": "the thread has no PD target",
               "invalid": f"the thread definition is incomplete ({r.error})"}.get(r.status, r.status)
        return None, why
    return r.final_root - float(fp.get("relief_clearance", 0.10)), None


def relief_floor(job, groove) -> Optional[float]:
    """Floor Ø (mm) of a linked thread relief, or None (see ``relief_state``)."""
    return relief_state(job, groove)[0]
