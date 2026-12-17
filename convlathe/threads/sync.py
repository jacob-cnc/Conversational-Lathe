"""Synchronized-motion arithmetic and spindle diagnostics (A6, A10, M12).

* lead = pitch x starts.
* G33 K on a tapered segment: K = axial lead x sqrt(1 + (dr/dz)^2), using
  physical radius even under diameter programming (C3).
* Multiple starts: each start k is displaced k x pitch ahead of the work at a
  common Z datum, so every start covers the same usable extent.
* M12: the Z (and X on a taper) rate demanded at a spindle speed must stay
  within axis limits, and the approach must leave room to reach that rate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional


def path_k(axial_lead: float, dz: float, dr: float) -> float:
    if abs(dz) < 1e-12:
        raise ValueError("synchronized segment needs axial travel")
    return axial_lead * math.sqrt(1.0 + (dr / dz) ** 2)


def start_offsets(pitch: float, starts: int) -> List[float]:
    """Axial displacement ahead of the work for each start (mm)."""
    return [k * pitch for k in range(max(1, starts))]


def start_phases(starts: int) -> List[float]:
    return [360.0 * k / max(1, starts) for k in range(max(1, starts))]


@dataclass
class SyncCheck:
    rpm: float
    z_rate: float            # mm/s demanded
    x_rate: float            # mm/s demanded (radius)
    z_limit: float
    x_limit: float
    max_rpm: float           # highest RPM within axis limits
    accel_distance: float    # axial distance to reach the Z rate, mm
    limiting_axis: Optional[str]


def check_sync(lead: float, rpm: float, profile, dr_dz: float = 0.0) -> SyncCheck:
    zl = profile.max_vel_mm_s.get("z", math.inf)
    xl = profile.max_vel_mm_s.get("x", math.inf)
    za = profile.max_acc_mm_s2.get("z", math.inf)
    z_rate = lead * rpm / 60.0
    x_rate = abs(dr_dz) * z_rate
    max_z = zl * 60.0 / lead if lead > 0 else math.inf
    max_x = (xl * 60.0 / (lead * abs(dr_dz))) if dr_dz else math.inf
    max_rpm = min(max_z, max_x)
    limiting = None
    if rpm > max_rpm + 1e-9:
        limiting = "z" if max_z <= max_x else "x"
    accel = z_rate * z_rate / (2 * za) if za and za != math.inf else 0.0
    return SyncCheck(rpm, z_rate, x_rate, zl, xl, max_rpm, accel, limiting)
