"""What an OD / ID Profile will do, in operator words (UX review 5.2 §3 A1,
"Proposed inspector"; rev 5 workstream R6). No Qt.

The inspector and Quick Turning read these helpers so the summary line,
the stage targets and the tree detail agree:

* ``describe(job, op)`` -> ``ProfileSummary``: geometry, stage tools, rough
  target, finish cut targets (``finish_schedule``), the stage sequence from
  ``expand_stages`` and the problems to show at the input.
* ``summary_line(summary, units)``: "T1 rough to Ø28.4 → T2 finish to Ø28".
* ``set_stage`` / ``set_stage_tool`` / ``sync_tool_id``: stage edits that
  keep every other input (a stage turned off keeps its settings, Q4).

Lengths are mm; X amounts are radial (shown as ΔØ). Planned values only:
nothing here is verified on the machine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from ..units import Kind, Units, from_internal
from .profile_op import PROFILE_TYPE, STAGE_LABELS, expand_stages, finish_schedule, normalized


@dataclass
class ProfileSummary:
    side: str = "od"
    name: str = ""
    geometry: str = ""                    # "Ø28 · Z0 to -22 · stock Ø32"
    single_d: Optional[float] = None      # the one nominal Ø of a straight span / extent
    rough_on: bool = True
    finish_on: bool = True
    face_on: bool = False
    rough_t: Optional[int] = None
    finish_t: Optional[int] = None
    leave_x: float = 0.0                  # radial
    leave_z: float = 0.0
    rough_d: Optional[float] = None       # Ø roughing stops at (single_d only)
    finish_ds: List[float] = field(default_factory=list)       # Ø after each finish cut
    finish_left: List[Tuple[float, float]] = field(default_factory=list)  # (X radial, Z) after each cut
    passes: int = 1
    spring: int = 0
    sequence: List[str] = field(default_factory=list)          # stage keys in order
    sequence_text: str = ""
    face_join: bool = False
    face_join_reason: str = ""
    tool_changes: int = 0
    problems: List[str] = field(default_factory=list)          # shown at the input
    notes: List[str] = field(default_factory=list)             # info lines (rough only, ...)
    runnable: bool = True


def _n(v: float, kind: Kind, units: Units) -> str:
    x = from_internal(float(v), kind, units)
    s = f"{x:.{units.decimals}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s.replace("-", "−")


def tool_number(job, tool_id) -> Optional[int]:
    t = job.tool(tool_id) if tool_id else None
    return t.number if t is not None else None


def stage_tool_ids(op) -> Tuple[Optional[str], Optional[str]]:
    prm = normalized(op)
    return (prm["rough"].get("tool_id") or op.tool_id, prm["finish"].get("tool_id") or op.tool_id)


def op_tool_ids(op) -> List[str]:
    """Every tool an operation runs, in use order: a profile's enabled rough
    and finish stage tools (its face stages use the same two), else the
    operation's tool. Review and the setup sheet list tools from this."""
    if getattr(op, "type", None) != PROFILE_TYPE:
        return [op.tool_id] if op.tool_id else []
    prm = normalized(op)
    r, f = stage_tool_ids(op)
    out: List[str] = []
    for on, tid in ((prm["rough"].get("enabled"), r), (prm["finish"].get("enabled"), f)):
        if on and tid and tid not in out:
            out.append(tid)
    return out


def _geometry(job, op, prm, units) -> Tuple[str, Optional[float], Optional[Tuple[float, float]]]:
    from ..geometry.features import feature_vertices
    f = job.feature(op.feature_ids[0]) if op.feature_ids else None
    if f is None:
        return "no geometry linked", None, None
    vd = feature_vertices(f)
    if not vd:
        return f.name or f.kind, None, None
    zs = [float(v["z"]) for v in vd]
    ds = sorted({round(float(v["d"]), 6) for v in vd})
    single = ds[0] if len(ds) == 1 else None
    zr = (max(zs), min(zs))
    parts = [(f"Ø{_n(single, Kind.DIAMETER, units)}" if single is not None
              else f"{f.name or 'Profile'} ({len(vd)} vertices)"),
             f"Z{_n(zr[0], Kind.AXIAL, units)} to {_n(zr[1], Kind.AXIAL, units)}"]
    side = prm["side"]
    for s in job.setup.stock or []:
        try:
            if s.get("kind") != side or s.get("d") is None:
                continue
            if float(s.get("z_front", 0)) < zr[1] - 1e-6 or float(s.get("z_back", 0)) > zr[0] + 1e-6:
                continue
        except (TypeError, ValueError):
            continue
        parts.append(("stock" if side == "od" else "bore") + f" Ø{_n(s['d'], Kind.DIAMETER, units)}")
        break
    else:
        b = job.setup.blank
        if b and side == "od" and b.get("d_outer"):
            parts.append(f"blank Ø{_n(b['d_outer'], Kind.DIAMETER, units)}")
        elif b and side == "id" and b.get("d_inner"):
            parts.append(f"blank bore Ø{_n(b['d_inner'], Kind.DIAMETER, units)}")
    return " · ".join(parts), single, zr


def describe(job, op, units: Units = Units.MM) -> ProfileSummary:
    """Everything the inspector summary shows for one profile operation."""
    prm = normalized(op)
    s = ProfileSummary(side=prm["side"], name=op.name or ("OD Profile" if prm["side"] == "od" else "ID Profile"))
    rough, fin, face = prm["rough"], prm["finish"], prm["face"]
    s.rough_on, s.finish_on, s.face_on = bool(rough.get("enabled")), bool(fin.get("enabled")), bool(face.get("enabled"))
    rt, ft = stage_tool_ids(op)
    s.rough_t, s.finish_t = tool_number(job, rt), tool_number(job, ft)
    s.leave_x = float(prm.get("leave_radial") or 0.0)
    s.leave_z = float(prm.get("leave_axial") or 0.0)
    s.passes = max(1, int(fin.get("passes") or 1))
    s.spring = max(0, int(fin.get("spring") or 0))
    s.geometry, s.single_d, _zr = _geometry(job, op, prm, units)
    sign = 1.0 if s.side == "od" else -1.0           # allowance points toward remaining material

    if not s.rough_on and not s.finish_on:
        s.runnable = False
        s.problems.append("Roughing and finishing are both off, so this toolpath cuts nothing. "
                          "Turn a stage on, or disable the toolpath.")
        return s
    if s.rough_on and s.single_d is not None:
        s.rough_d = s.single_d + sign * 2.0 * s.leave_x
    if s.finish_on:
        left, probs = finish_schedule(s.leave_x, s.leave_z, s.passes, fin.get("final_x"), fin.get("final_z"))
        s.problems += probs
        if not probs:
            s.finish_left = list(left)
            if s.single_d is not None:
                s.finish_ds = [s.single_d + sign * 2.0 * x for x, _z in left]
    for label, on, t in (("Roughing", s.rough_on, s.rough_t), ("Finishing", s.finish_on, s.finish_t)):
        if on and t is None:
            s.problems.append(f"{label} has no tool. Pick a T number.")

    ex = expand_stages(op, job)
    s.sequence = [st.key for st in ex.stages]
    s.face_join = bool(ex.summary.get("face_join"))
    s.face_join_reason = ex.summary.get("face_join_reason", "")
    for sev, code, msg in ex.findings:
        if sev == "refuse" or code in ("PROFILE_EMPTY",):
            s.problems.append(msg)
            s.runnable = False
        elif code not in ("ROUGH_ONLY",):
            s.notes.append(msg)
    tools = []
    parts = []
    for st in ex.stages:
        t = tool_number(job, st.op.tool_id)
        tools.append(t)
        lab = STAGE_LABELS[st.key].lower()
        if st.key == "finish" and s.face_join:
            lab = "finish face into profile"
        elif st.key == "rough" and s.face_on:
            lab = "rough profile"
        elif st.key == "finish" and s.face_on:
            lab = "finish profile"
        parts.append((f"T{t} " if t is not None else "") + lab)
    s.tool_changes = sum(1 for a, b in zip(tools, tools[1:]) if a != b)
    s.sequence_text = " → ".join(parts)
    if s.rough_on and not s.finish_on:
        s.notes.append(f"Rough only: X {_n(s.leave_x, Kind.DIAMETRAL_DEPTH, units)} ΔØ and "
                       f"Z {_n(s.leave_z, Kind.AXIAL, units)} stay on the part. "
                       "Zero X and Z to rough to size.")
    return s


def summary_line(s: ProfileSummary, units: Units = Units.MM) -> str:
    """One line: 'T1 rough to Ø28.4 → T2 finish to Ø28' (A1 example)."""
    if not s.rough_on and not s.finish_on:
        return "No active stage: nothing is cut"
    dd = lambda v: f"Ø{_n(v, Kind.DIAMETER, units)}"         # noqa: E731
    leave = (f"X {_n(s.leave_x, Kind.DIAMETRAL_DEPTH, units)} ΔØ · Z {_n(s.leave_z, Kind.AXIAL, units)}")
    out = []
    if s.rough_on:
        t = f"T{s.rough_t} " if s.rough_t is not None else ""
        if s.rough_d is not None:
            out.append(f"{t}rough to {dd(s.rough_d)}" + ("" if s.leave_z <= 1e-9 or s.finish_on
                                                       else f" (Z {_n(s.leave_z, Kind.AXIAL, units)} left)"))
        else:
            out.append(f"{t}rough leaving {leave}")
    if s.finish_on:
        t = f"T{s.finish_t} " if s.finish_t is not None else ""
        cuts = f" in {s.passes} cuts" if s.passes > 1 else ""
        target = dd(s.single_d) if s.single_d is not None else "size"
        spring = f" + {s.spring} spring" if s.spring else ""
        out.append(f"{t}finish to {target}{cuts}{spring}")
    return " → ".join(out)


def finish_targets_text(s: ProfileSummary, units: Units = Units.MM) -> str:
    """'Cuts: Ø28.2, Ø28' or the X/Z stock left after each cut."""
    if not s.finish_on or not s.finish_left:
        return ""
    if s.finish_ds:
        return "Finish cuts to " + ", ".join(f"Ø{_n(d, Kind.DIAMETER, units)}" for d in s.finish_ds)
    return "Stock left after each finish cut: " + ", ".join(
        f"X {_n(x, Kind.DIAMETRAL_DEPTH, units)} / Z {_n(z, Kind.AXIAL, units)}" for x, z in s.finish_left)


def tree_detail(job, op) -> str:
    """Short tree text: 'OD Profile · T1 → T2', 'rough only · T1'."""
    prm = normalized(op)
    r_on, f_on = bool(prm["rough"].get("enabled")), bool(prm["finish"].get("enabled"))
    rt, ft = stage_tool_ids(op)
    rn, fn = tool_number(job, rt), tool_number(job, ft)
    lab = "OD Profile" if prm["side"] == "od" else "ID Profile"
    tn = lambda n: f"T{n}" if n is not None else "no T"    # noqa: E731
    if r_on and f_on:
        tools = tn(rn) if rn == fn else f"{tn(rn)} → {tn(fn)}"
        return f"{lab} · {tools}"
    if r_on:
        return f"{lab} · rough only · {tn(rn)}"
    if f_on:
        return f"{lab} · finish only · {tn(fn)}"
    return f"{lab} · no stage on"


def missing_tool(job, op) -> bool:
    """An enabled stage without a tool (tree 'needs a tool' state)."""
    prm = normalized(op)
    rt, ft = stage_tool_ids(op)
    return ((prm["rough"].get("enabled") and job.tool(rt) is None)
            or (prm["finish"].get("enabled") and job.tool(ft) is None))


# ---- edits (each is one document edit for the caller) --------------------------

def sync_tool_id(op) -> None:
    """``op.tool_id`` follows the first enabled stage's tool so callers that
    read one tool (tree, checks) see the one that cuts first."""
    prm = op.params
    r, f = prm.get("rough") or {}, prm.get("finish") or {}
    first = (r.get("tool_id") if r.get("enabled", True) else None) or \
            (f.get("tool_id") if f.get("enabled", True) else None) or r.get("tool_id") or f.get("tool_id")
    op.tool_id = first or op.tool_id


def set_stage(op, key: str, on: bool) -> None:
    """Turn the rough or finish stage on or off. Nothing else changes: the
    stage's inputs and both allowances stay (Q4)."""
    assert key in ("rough", "finish")
    sec = op.params.setdefault(key, {})
    sec["enabled"] = bool(on)
    sync_tool_id(op)


def set_stage_tool(op, key: str, tool_id: Optional[str]) -> None:
    assert key in ("rough", "finish")
    op.params.setdefault(key, {})["tool_id"] = tool_id
    sync_tool_id(op)


def set_section_value(op, section: Optional[str], key: str, value) -> None:
    """Set (or clear with None) one value, top level or in a section."""
    tgt = op.params if section is None else op.params.setdefault(section, {})
    if value is None:
        tgt.pop(key, None)
    else:
        tgt[key] = value


def is_profile(op) -> bool:
    return op is not None and op.type == PROFILE_TYPE
