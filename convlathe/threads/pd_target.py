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
from typing import Optional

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


def tool_tip(tool) -> tuple:
    """(tip_radius, tip_flat) of a threading tool, mm: ``extra`` overrides the
    nose radius; a flat tip wins over a radius."""
    extra = getattr(tool, "extra", None) or {}
    flat = extra.get("tip_flat")
    radius = extra.get("tip_radius", getattr(tool, "nose_radius", 0.0) or 0.0)
    return float(radius or 0.0), (float(flat) if flat else None)
