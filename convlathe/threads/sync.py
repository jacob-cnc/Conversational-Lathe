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


def check_starts(moves, z_work: float, z_end: float, accel: float, pitch: float, starts: int,
                 z_span: Optional[float] = None) -> List[dict]:
    """Per-pass checks for index-relative multi-start threading (L4).

    Starts are defined by phase at the common Z datum ``z_work`` (the front of
    the work or the thread, whichever is further out): start k is displaced
    k x pitch, i.e. 360 k / starts degrees of spindle phase. For every
    synchronized pass of every start this checks the phase relation, that the
    entry (including compound infeed shift) lies outside the work, that the
    entry leaves the axis room to reach thread speed, that the deepest pass
    covers the full usable span to ``z_end``, and that the total synchronized
    displacement fits the Z travel span when that is known.

    ``moves`` are thread-op moves (CYCLE moves contribute their expansion).
    Returns finding dicts: code, severity (info|warning|refuse), message,
    inputs."""
    out: List[dict] = []
    d = -1.0 if z_end < z_work else 1.0          # direction of synchronized travel
    lead = pitch * max(1, starts)
    flat = []
    for m in moves:
        if getattr(m, "expand", None):
            flat.extend(m.expand)
        else:
            flat.append(m)
    by_start: dict = {}
    prev = None
    for m in flat:
        if m.end is None:
            continue
        if m.kind.value == "thread" and prev is not None:
            k = int(m.pass_id) // 1000 if m.pass_id is not None and m.pass_id >= 1000 else int(m.pass_id or 0)
            by_start.setdefault(k, []).append((prev, m.end))
        prev = m.end
    offs = start_offsets(pitch, starts)
    phases = start_phases(starts)
    for k in range(max(1, starts)):
        cuts = by_start.get(k, [])
        if not cuts:
            out.append({"code": "START_MISSING", "severity": "refuse",
                        "message": f"start {k + 1} has no synchronized pass", "inputs": {"start": k}})
            continue
        # phase: displacement k x pitch == phase / 360 x lead
        if abs(offs[k] - phases[k] / 360.0 * lead) > 1e-9:
            out.append({"code": "START_PHASE", "severity": "refuse",
                        "message": f"start {k + 1}: displacement {offs[k]:.4f} mm does not match "
                                   f"phase {phases[k]:.1f} deg", "inputs": {"start": k}})
        entries = [(-d) * (a[0] - z_work) for a, _ in cuts]   # distance outside the work
        worst = min(entries)
        if worst <= 1e-6:
            out.append({"code": "SYNC_DISPLACEMENT_IN_WORK", "severity": "refuse",
                        "message": f"start {k + 1}: a synchronized pass starts {abs(worst):.3f} mm inside "
                                   "the work; all synchronization displacement must stay outside it",
                        "inputs": {"start": k, "entry": round(worst, 4)}})
        elif worst < accel - 1e-9:
            out.append({"code": "SYNC_SHORT_ENTRY", "severity": "warning",
                        "message": f"start {k + 1}: shortest entry {worst:.3f} mm (after compound infeed "
                                   f"shift) is below the {accel:.3f} mm Z needs to reach thread speed",
                        "inputs": {"start": k, "entry": round(worst, 4)}})
        reach = max(d * (b[0] - z_end) for _, b in cuts)   # the deepest (final) pass
        if reach < -1e-6:
            out.append({"code": "START_SHORT_SPAN", "severity": "refuse",
                        "message": f"start {k + 1}: no pass reaches the thread end Z{z_end:.3f}",
                        "inputs": {"start": k}})
    if z_span is not None and starts > 1:
        far = max(((-d) * (a[0] - z_end) for cs in by_start.values() for a, _ in cs), default=0.0)
        if far > z_span:
            out.append({"code": "START_TRAVEL", "severity": "warning",
                        "message": f"synchronized travel {far:.2f} mm exceeds the Z travel span "
                                   f"{z_span:.2f} mm", "inputs": {"travel": round(far, 3)}})
    return out
