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


def default_approach(lead: float, accel: float) -> float:
    """Automatic approach distance ahead of the thread start (mm): the
    planner's default, shown by the thread form beside a typed value."""
    return max(3.0 * lead, 1.5 * accel, 2.0)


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


def thread_identity(m) -> Optional[dict]:
    """Explicit start/pass identity a synchronized move carries
    (``cycle["thread"]``: start, pass, spring, full, parent). None when absent:
    the start is never inferred from the numeric range of ``pass_id``."""
    c = getattr(m, "cycle", None) or {}
    ident = c.get("thread")
    return dict(ident) if isinstance(ident, dict) and "start" in ident else None


def check_starts(moves, z_work: float, z_end: float, accel: float, pitch: float, starts: int,
                 z_span: Optional[float] = None) -> List[dict]:
    """Per-pass checks for index-relative multi-start threading (L4).

    Starts are defined by phase at the common Z datum ``z_work`` (the front of
    the work or the thread, whichever is further out): start k is displaced
    k x pitch, i.e. 360 k / starts degrees of spindle phase.

    Every synchronized stroke is grouped by its explicit identity (start,
    pass, spring, full depth; see :func:`thread_identity`). Checks, per start
    and pass, reported with both numbers:

    * every requested start has strokes (``START_MISSING``); a stroke with no
      identity in a multi-start plan is refused (``START_UNIDENTIFIED``);
    * phase from the *actual* entries: for each pass ordinal present in start
      0 and start k, the oriented axial entry difference modulo the lead must
      equal k/starts of the lead (``START_PHASE``). Both entries carry the
      same compound infeed shift, so it cancels;
    * every stroke enters outside the work at the common datum, with stock
      known or not (``SYNC_DISPLACEMENT_IN_WORK``), and leaves room to reach
      thread speed (``SYNC_SHORT_ENTRY``);
    * a full-depth stroke reaches the thread end (``START_SHORT_SPAN``),
      judged on full-depth strokes only;
    * the total synchronized travel fits the Z span (``START_TRAVEL``).

    ``moves`` are thread-op moves (CYCLE moves contribute their expansion).
    Returns finding dicts: code, severity (info|warning|refuse), message,
    inputs."""
    out: List[dict] = []
    n = max(1, int(starts))
    d = -1.0 if z_end < z_work else 1.0          # direction of synchronized travel
    lead = pitch * n
    flat = []
    for m in moves:
        if getattr(m, "expand", None):
            flat.extend(m.expand)
        else:
            flat.append(m)
    by_start: dict = {}
    prev = None
    unidentified = 0
    for m in flat:
        if m.end is None:
            continue
        if m.kind.value == "thread" and prev is not None:
            ident = thread_identity(m)
            if ident is None:
                if n > 1:
                    unidentified += 1
                    prev = m.end
                    continue
                ident = {"start": 0, "pass": len(by_start.get(0, [])), "spring": False, "full": True}
            by_start.setdefault(int(ident["start"]), []).append((prev, m.end, ident))
        prev = m.end
    if unidentified:
        out.append({"code": "START_UNIDENTIFIED", "severity": "refuse",
                    "message": f"{unidentified} synchronized stroke(s) carry no start/pass identity, so "
                               "their start cannot be checked", "inputs": {"count": unidentified}})
    extra = sorted(k for k in by_start if not 0 <= k < n)
    if extra:
        out.append({"code": "START_UNEXPECTED", "severity": "refuse",
                    "message": f"strokes for start(s) {', '.join(str(k + 1) for k in extra)} beyond the "
                               f"{n} requested", "inputs": {"starts": extra}})
    base = {c[2]["pass"]: c[0][0] for c in by_start.get(0, [])}
    for k in range(n):
        cuts = by_start.get(k, [])
        if not cuts:
            out.append({"code": "START_MISSING", "severity": "refuse",
                        "message": f"start {k + 1} has no synchronized pass", "inputs": {"start": k}})
            continue
        # phase from actual corresponding entries (start 0 is the reference)
        if k > 0 and base:
            want = (k / n) * lead
            for a, _, ident in cuts:
                z0 = base.get(ident["pass"])
                if z0 is None:
                    continue
                diff = ((-d) * (a[0] - z0)) % lead
                err = min(abs(diff - want), lead - abs(diff - want))
                if err > 1e-6:
                    out.append({"code": "START_PHASE", "severity": "refuse",
                                "message": f"start {k + 1} pass {ident['pass'] + 1}: entry is "
                                           f"{diff:.4f} mm (mod lead {lead:.4f}) from start 1's, "
                                           f"not {want:.4f} mm ({360.0 * k / n:.1f} deg)",
                                "inputs": {"start": k, "pass": ident["pass"], "offset": round(diff, 6),
                                           "expected": round(want, 6)}})
                    break
        entries = [((-d) * (a[0] - z_work), ident) for a, _, ident in cuts]   # distance outside the work
        worst, wid = min(entries, key=lambda e: e[0])
        late = [e for e in entries if e[0] <= 1e-6]
        if late:
            out.append({"code": "SYNC_DISPLACEMENT_IN_WORK", "severity": "refuse",
                        "message": f"start {k + 1} pass {wid['pass'] + 1}: the synchronized stroke starts "
                                   f"{abs(worst):.3f} mm inside the work ({len(late)} of {len(entries)} "
                                   "strokes late); all synchronization displacement must stay outside it",
                        "inputs": {"start": k, "pass": wid["pass"], "entry": round(worst, 4),
                                   "late": len(late)}})
        elif worst < accel - 1e-9:
            out.append({"code": "SYNC_SHORT_ENTRY", "severity": "warning",
                        "message": f"start {k + 1} pass {wid['pass'] + 1}: shortest entry {worst:.3f} mm "
                                   f"(after compound infeed shift) is below the {accel:.3f} mm Z needs to "
                                   "reach thread speed",
                        "inputs": {"start": k, "pass": wid["pass"], "entry": round(worst, 4)}})
        full = [c for c in cuts if c[2].get("full", True)]
        reach = max((d * (b[0] - z_end) for _, b, _ in full), default=None)
        if reach is None or reach < -1e-6:
            out.append({"code": "START_SHORT_SPAN", "severity": "refuse",
                        "message": f"start {k + 1}: no full-depth pass reaches the thread end Z{z_end:.3f}",
                        "inputs": {"start": k}})
    if z_span is not None and n > 1:
        far = max(((-d) * (a[0] - z_end) for cs in by_start.values() for a, _, _ in cs), default=0.0)
        if far > z_span:
            out.append({"code": "START_TRAVEL", "severity": "warning",
                        "message": f"synchronized travel {far:.2f} mm exceeds the Z travel span "
                                   f"{z_span:.2f} mm", "inputs": {"travel": round(far, 3)}})
    return out
