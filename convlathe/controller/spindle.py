"""Controller spindle diagnostics (matrix M12, architecture "Industry ZX").

Industry ZX has a manual spindle: S sets nothing, the encoder (1000 PPR with
index) measures the real speed, and G33/G76 follow it. CAM assumes ordinary
tracking and never needs a live RPM. The controller does two things CAM
cannot:

1. **Before synchronization** (``precheck``): with the *measured* RPM, work
   out the Z and X rates each synchronized segment of the loaded program
   demands, and compare them with the axis limits. Excess demand blocks the
   start with the limiting axis and the highest usable speed. It also
   reports the run-up each segment needs to reach that rate and flags a
   segment too short to ever get there.
2. **During or after a fault** (``diagnose``): classify a snapshot of
   controller signals into excessive demand, actual tracking loss, missing
   index or a stopped spindle, name the axis when known, and keep the
   native LinuxCNC error text verbatim.

A message alone cannot detect tracking loss: ``diagnose`` only reports what
the signals show. The HAL pins it expects (LinuxCNC 2.9) are listed on
``Snapshot``; which of them the Industry GUI can sample is question M12-Q1.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..replay.interp import strip_comments
from ..threads.sync import check_sync
from ..validation.findings import Finding, Severity

#: Industry ZX wiring (Industry-CAM-Engine CLAUDE.md): joint 0 = X, joint 1 = Z.
INDUSTRY_JOINTS = {0: "x", 1: "z"}


@dataclass
class SyncSegment:
    line: int
    kind: str                 # G33 | G76
    lead: float               # axial lead, mm/rev
    dr_dz: float = 0.0        # taper (radius per Z)
    z_length: float = 0.0     # axial length of the synchronized segment, mm
    run_up: Optional[float] = None   # planned air distance before the material, mm


def sync_segments(text: str, profile=None) -> List[SyncSegment]:
    """Synchronized segments of a program: G33 moves (from replay) and G76
    cycles (P is the axial lead)."""
    from ..replay import replay
    out: List[SyncSegment] = []
    rr = replay(text, profile)
    for m in rr.moves:
        if m.kind == "thread" and m.start and m.end and m.feed:
            dz = m.end[0] - m.start[0]
            dr = m.end[1] - m.start[1]
            L = math.hypot(dz, dr)
            if abs(dz) < 1e-9 or L < 1e-9:
                continue
            out.append(SyncSegment(m.line, "G33", m.feed * abs(dz) / L, dr / dz, abs(dz)))
    # G76: units are modal; scan in order
    k = 25.4 if getattr(profile, "base_units", None) is not None and \
        str(getattr(profile.base_units, "value", profile.base_units)).lower().startswith("in") else 1.0
    lines = text.splitlines()
    for ln, raw in enumerate(lines, 1):
        code, _ = strip_comments(raw)
        up = code.upper()
        if re.search(r"G\s*20(?!\d)", up):
            k = 25.4
        if re.search(r"G\s*21(?!\d)", up):
            k = 1.0
        if re.search(r"G\s*76(?![\d.])", up):
            pm = re.search(r"P\s*([-+]?(?:\d+\.?\d*|\.\d+))", up)
            zm = re.search(r"Z\s*([-+]?(?:\d+\.?\d*|\.\d+))", up)
            if pm:
                start_z = next((mm.start[0] for mm in rr.moves if mm.line == ln and mm.start), None)
                zl = abs(float(zm.group(1)) * k - start_z) if (zm and start_z is not None) else 0.0
                out.append(SyncSegment(ln, "G76", float(pm.group(1)) * k, 0.0, zl))
    out.sort(key=lambda s: s.line)
    return out


def precheck(text: str, profile, rpm: Optional[float], operation_of: Optional[Dict[int, str]] = None,
             run_up: Optional[Dict[int, float]] = None, at_line: Optional[int] = None) -> List[Finding]:
    """Measured-RPM check. ``operation_of`` maps line -> operation name (from
    the CAM line map when present); ``run_up`` maps line -> planned air
    run-up (mm).

    M12-Q1: with ``at_line`` None this is the program review / Cycle Start
    check and excess demand only *warns*: a later, slower threading operation
    must not stop an earlier valid high-speed turning operation. With
    ``at_line`` (the controller is about to run the synchronized segment at
    or after that line) the excess demand of that one segment is *refused*;
    segments further on stay warnings until they are reached. The mechanism
    that enforces the refusal on the controller is not yet qualified."""
    segs = sync_segments(text, profile)
    enforce = None
    if at_line is not None:
        enforce = next((sg.line for sg in segs if sg.line >= at_line), None)
    out: List[Finding] = []
    if not segs:
        return out
    if rpm is None:
        out.append(Finding("SYNC_NO_SPEED", Severity.INFO,
                           "No measured spindle speed: the synchronization rate check was skipped. "
                           "Native LinuxCNC protection still applies."))
        return out
    if rpm < 1.0:
        out.append(Finding("SYNC_SPINDLE_STOPPED", Severity.WARNING,
                           f"The spindle is not turning ({rpm:.0f} RPM). Synchronized moves wait for "
                           "the encoder index: start the spindle by hand before the first thread.",
                           inputs={"line": segs[0].line}))
        return out
    for sg in segs:
        sc = check_sync(sg.lead, rpm, profile, sg.dr_dz)
        op = (operation_of or {}).get(sg.line)
        where = f"line {sg.line}" + (f" ({op})" if op else "")
        inputs = {"line": sg.line, "rpm": round(rpm), "lead": round(sg.lead, 5)}
        if sc.limiting_axis:
            axis = sc.limiting_axis.upper()
            rate = sc.z_rate if sc.limiting_axis == "z" else sc.x_rate
            lim = sc.z_limit if sc.limiting_axis == "z" else sc.x_limit
            out.append(Finding(
                "SYNC_EXCESS_DEMAND", Severity.REFUSE if sg.line == enforce else Severity.WARNING,
                f"{axis} axis cannot keep up with spindle synchronization at {where}: measured "
                f"{rpm:.0f} RPM needs {rate:.1f} mm/s, the limit is {lim:.1f} mm/s. "
                f"Lower the actual spindle speed manually to below {sc.max_rpm:.0f} RPM before starting.",
                actions=[f"Lower the spindle speed below {sc.max_rpm:.0f} RPM"],
                inputs=dict(inputs, axis=sc.limiting_axis, max_rpm=round(sc.max_rpm))))
            continue
        need = sc.accel_distance
        have = (run_up or {}).get(sg.line, sg.run_up)
        if sg.z_length and sg.z_length < need:
            out.append(Finding(
                "SYNC_SHORT_ENTRY", Severity.WARNING,
                f"At {where} the synchronized move is {sg.z_length:.2f} mm long but Z needs about "
                f"{need:.2f} mm to reach {sc.z_rate:.1f} mm/s at {rpm:.0f} RPM: the lead is wrong "
                "until it does. Lower the spindle speed or lengthen the run-up.",
                actions=["Lower the spindle speed", "Lengthen the run-up in CAM"], inputs=inputs))
        elif have is not None and have < need:
            out.append(Finding(
                "SYNC_SHORT_ENTRY", Severity.WARNING,
                f"At {where} the planned run-up is {have:.2f} mm but Z needs about {need:.2f} mm at "
                f"{rpm:.0f} RPM: the first part of the thread would have the wrong lead.",
                actions=["Lower the spindle speed", "Lengthen the run-up in CAM"], inputs=inputs))
    return out


@dataclass
class Snapshot:
    """Signals sampled by the controller GUI (LinuxCNC 2.9 names):

    * ``rpm``: measured speed (``spindle.0.speed-in`` x 60), None if unknown
    * ``rpm_at_sync``: measured speed when the segment started
    * ``line``: current program line (status ``motion_line``)
    * ``index_enable``: ``spindle.0.index-enable`` still TRUE (waiting for index)
    * ``index_wait_s``: how long it has been waiting
    * ``f_errored``: joint -> ``joint.N.f-errored``
    * ``f_error``: joint -> ``joint.N.f-error`` (machine units)
    * ``native_error``: LinuxCNC error text, kept verbatim
    """
    rpm: Optional[float] = None
    rpm_at_sync: Optional[float] = None
    line: Optional[int] = None
    index_enable: bool = False
    index_wait_s: float = 0.0
    f_errored: Dict[int, bool] = field(default_factory=dict)
    f_error: Dict[int, float] = field(default_factory=dict)
    native_error: Optional[str] = None


@dataclass
class Diagnosis:
    cause: str                 # excess_demand | tracking_loss | missing_index | spindle_stopped | speed_drop | none | unknown
    axis: Optional[str]
    message: str
    native: Optional[str] = None
    operation: Optional[str] = None

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def diagnose(snap: Snapshot, segments: List[SyncSegment], profile,
             joints: Dict[int, str] = None, operation_of: Optional[Dict[int, str]] = None,
             index_timeout_s: float = 2.0, speed_drop: float = 0.10) -> Diagnosis:
    """Classify a synchronization problem from controller signals."""
    joints = joints or INDUSTRY_JOINTS
    seg = next((s for s in segments if s.line == snap.line), None)
    op = (operation_of or {}).get(snap.line) if snap.line else None
    native = snap.native_error
    rpm = snap.rpm
    where = (f" at line {snap.line}" if snap.line else "") + (f" ({op})" if op else "")
    errored = [joints.get(j, f"joint {j}") for j, v in sorted(snap.f_errored.items()) if v]
    if native and not errored:
        mj = re.search(r"joint\s+(\d+)\s+following error", native, re.I)
        if mj:
            errored = [joints.get(int(mj.group(1)), f"joint {mj.group(1)}")]

    def out(cause, axis, msg):
        return Diagnosis(cause, axis, msg, native, op)

    if seg is not None and snap.index_enable and snap.index_wait_s >= index_timeout_s:
        if rpm is not None and rpm < 1.0:
            return out("spindle_stopped", None,
                       f"Waiting for the spindle{where}: it is not turning. Start the spindle by hand; "
                       "the thread starts on the next index pulse.")
        return out("missing_index", None,
                   f"No encoder index pulse for {snap.index_wait_s:.1f} s{where} while the spindle "
                   f"turns{f' at {rpm:.0f} RPM' if rpm else ''}. Check the encoder index wiring and "
                   "signal before retrying.")
    if errored:
        axis = errored[0]
        ax = axis.upper() if len(axis) == 1 else axis
        if seg is not None and rpm:
            sc = check_sync(seg.lead, rpm, profile, seg.dr_dz)
            if sc.limiting_axis:
                return out("excess_demand", sc.limiting_axis,
                           f"{sc.limiting_axis.upper()} axis cannot keep up with spindle "
                           f"synchronization{where}. Reduce programmed spindle speed and lower the actual "
                           f"spindle speed manually (below {sc.max_rpm:.0f} RPM) before retrying.")
        if seg is not None:
            return out("tracking_loss", axis,
                       f"{ax} axis lost tracking during spindle synchronization{where}"
                       f"{f' at {rpm:.0f} RPM' if rpm else ''}, within its rated rate. Check the drive "
                       "and mechanics, then lower the spindle speed manually before retrying.")
        return out("tracking_loss", axis, f"{ax} axis following error{where}.")
    if seg is not None and rpm is not None and snap.rpm_at_sync and \
            rpm < snap.rpm_at_sync * (1.0 - speed_drop):
        return out("speed_drop", None,
                   f"Spindle speed fell from {snap.rpm_at_sync:.0f} to {rpm:.0f} RPM{where} during "
                   "synchronization. The axes follow the encoder, so lead stays correct, but a heavy "
                   "cut is slowing the spindle: reduce the depth of cut.")
    if native:
        return out("unknown", None, f"Controller reported{where}: {native}")
    return out("none", None, "No synchronization fault detected.")
