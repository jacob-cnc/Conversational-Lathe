"""Quick-entry helpers (no Qt). The journal itself is created by the
headless ``convlathe.api.quick_journal`` so CLI and desktop make the same
records; this module only validates entry and picks defaults."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..model.document import Job, Operation, new_id


def check_journal(d: float, z_front: float, z_back: float, stock_d: Optional[float], side: str) -> str:
    """Empty string when the entry is usable, otherwise what to fix."""
    if d <= 0:
        return "Ø must be positive."
    if abs(z_front - z_back) < 1e-9:
        return "Z front and Z back must differ."
    if stock_d is not None:
        if side == "od" and stock_d <= d:
            return "Stock Ø must be larger than the journal Ø."
        if side == "id" and stock_d >= d:
            return "Existing bore Ø must be smaller than the finished bore Ø."
    return ""


def turning_tool_number(job: Job, side: str = "od") -> int:
    """T number of the job's first turning (od) or boring (id) tool, else the
    lowest free number (quick_journal then creates the tool)."""
    kind = "turn_od" if side == "od" else "bore"
    for t in sorted(job.tools, key=lambda t: t.number):
        if t.kind == kind:
            return t.number
    used = {t.number for t in job.tools}
    return next(i for i in range(1, 1000) if i not in used)


def journal_preview(job: Job, d: Optional[float], z_front: Optional[float], z_back: Optional[float],
                    stock_d: Optional[float] = None, side: str = "od", stages: str = "both",
                    rough_tool: Optional[int] = None, finish_tool: Optional[int] = None,
                    direction: str = "z") -> dict:
    """Quick Turning consequence line before commit (UX review 5.2 §3 A
    item 2), e.g. "Rough + finish · T1 both · local stock · along Z".

    Returns ``text``, ``assumed`` (sentences for tools that would be added
    as templates), ``swapped`` (Z limits typed back to front), ``front`` /
    ``back`` (normalized, mm) and ``problem`` (empty when committable)."""
    r_on, f_on = stages in ("both", "rough"), stages in ("both", "finish")
    rt = rough_tool if rough_tool is not None else turning_tool_number(job, side)
    ft = finish_tool if finish_tool is not None else rt
    parts = [{"both": "Rough + finish", "rough": "Rough only", "finish": "Finish only"}[stages]]
    if r_on and f_on:
        parts.append(f"T{rt} both" if rt == ft else f"T{rt} → T{ft}")
    else:
        parts.append(f"T{rt if r_on else ft}")
    parts.append(("local stock" if side == "od" else "existing bore") if stock_d is not None else
                 "stock from setup")
    if r_on:
        parts.append("along X" if direction == "x" else "along Z")
    kind = "turn_od" if side == "od" else "bore"
    assumed = []
    for n, used in ((rt, r_on or (f_on and ft == rt)), (ft, f_on and ft != rt)):
        if used and job.tool_by_number(n) is None:
            assumed.append(f"T{n} does not exist yet: it will be added as an assumed "
                           f"{'OD turning tool' if kind == 'turn_od' else 'boring bar'} template "
                           "(check nose radius and orientation).")
    swapped = z_front is not None and z_back is not None and z_back > z_front
    front = max(z_front, z_back) if z_front is not None and z_back is not None else z_front
    back = min(z_front, z_back) if z_front is not None and z_back is not None else z_back
    problem = ""
    if d is None or z_front is None or z_back is None:
        problem = "Enter Ø, Z front and Z back."
    else:
        problem = check_journal(d, z_front, z_back, stock_d, side)
    return {"text": " · ".join(parts), "assumed": assumed, "swapped": swapped, "front": front,
            "back": back, "problem": problem, "rough_tool": rt, "finish_tool": ft}


DEFAULT_PARAMS = {
    "rough_turn": {"side": "od", "direction": "z", "doc": 1.0, "depth_mode": "equal", "min_doc": 0.2,
                   "leave_radial": 0.2, "leave_axial": 0.1, "feed": 0.2, "rpm": 800},
    "finish": {"side": "od", "passes": 1, "leave": 0.0, "feed": 0.08, "rpm": 1200, "comp": "computer"},
    "event": {"event": {"type": "stop"}},
    "quick_moves": {"moves": []},
}


def new_operation(job: Job, type_name: str, feature_ids=None, tool_id=None) -> Operation:
    """Add an operation by preset id (UX18 menu) or bare planner type."""
    from .schema import OP_LABELS, OP_TOOL_KIND
    if tool_id is None and type_name in PRESET_BY_ID:
        return new_operation_from_preset(job, type_name, feature_ids)
    if tool_id is None and type_name in OP_TOOL_KIND:
        t = next((t for t in job.tools if t.kind == OP_TOOL_KIND[type_name]), None)
        tool_id = t.id if t else None
    op = Operation(id=new_id("op"), type=type_name, name=OP_LABELS.get(type_name, type_name),
                   tool_id=tool_id, feature_ids=list(feature_ids or []),
                   params=copy.deepcopy(DEFAULT_PARAMS.get(type_name, {})))
    job.operations.append(op)
    return op


# ---- UX18: operation families -------------------------------------------------
#
# A preset is an existing planner type plus starting parameters. The preset id
# is saved in ``op.extra["preset"]`` so the label survives reload; the planner
# only ever sees ``op.type`` and ``op.params`` (the effective parameters), so a
# job with presets plans exactly like one without. Cycle strategy (G76/G33,
# G83/explicit) stays a parameter inside the operation.

@dataclass(frozen=True)
class Preset:
    id: str
    family: str
    label: str
    type: str
    params: Dict = field(default_factory=dict)
    tool_kind: Optional[str] = None      # preferred tool kind (None = any / not needed)
    side: str = ""                       # od | id | face | "" (follows the feature)
    tip: str = ""
    listed: bool = True                  # False: kept for saved jobs' labels, not offered in Add


FAMILIES = ("Facing", "OD turning", "ID turning", "Threading", "Drilling", "Grooving",
            "Part off", "Manual")

PRESETS: Tuple[Preset, ...] = (
    Preset("face", "Facing", "Face", "face", {"doc": 0.5, "feed": 0.15, "rpm": 800}, "turn_od", "face"),
    # rev 5 A1: the two turning choices are OD Profile and ID Profile; one
    # toolpath with Roughing and Finishing sections. The separate rough /
    # finish / contour presets stay for saved jobs but are not offered.
    Preset("od_profile", "OD turning", "OD Profile", "profile", {}, "turn_od", "od",
           "One toolpath: roughing and finishing sections, optional front face"),
    Preset("id_profile", "ID turning", "ID Profile", "profile", {}, "bore", "id",
           "One toolpath: roughing and finishing sections, optional front face"),
    Preset("od_rough", "OD turning", "Rough OD", "rough_turn",
           {**DEFAULT_PARAMS["rough_turn"], "side": "od"}, "turn_od", "od",
           "Straight passes along Z down to the X/Z allowance", listed=False),
    Preset("od_rough_x", "OD turning", "Rough OD by facing passes", "rough_turn",
           {**DEFAULT_PARAMS["rough_turn"], "side": "od", "direction": "x"}, "turn_od", "od",
           "Layers along X, for short, large steps; the step is a distance along Z", listed=False),
    Preset("od_finish", "OD turning", "Finish OD", "finish",
           {**DEFAULT_PARAMS["finish"], "side": "od"}, "turn_od", "od", listed=False),
    Preset("od_contour", "OD turning", "Contour rough OD", "rough_contour",
           {"doc": 0.5, "allowance": "xz", "leave_radial": 0.2, "leave_axial": 0.1, "feed": 0.2, "rpm": 800},
           "turn_od", "od",
           "Passes parallel to the profile, for castings and pre-formed stock", listed=False),
    Preset("id_rough", "ID turning", "Rough bore", "rough_turn",
           {**DEFAULT_PARAMS["rough_turn"], "side": "id", "doc": 0.5}, "bore", "id", listed=False),
    Preset("id_rough_x", "ID turning", "Rough bore by facing passes", "rough_turn",
           {**DEFAULT_PARAMS["rough_turn"], "side": "id", "direction": "x", "doc": 0.5}, "bore", "id",
           "Layers along X; the step is a distance along Z", listed=False),
    Preset("id_finish", "ID turning", "Finish bore", "finish",
           {**DEFAULT_PARAMS["finish"], "side": "id"}, "bore", "id", listed=False),
    Preset("id_contour", "ID turning", "Contour bore", "rough_contour",
           {"doc": 0.3, "allowance": "xz", "leave_radial": 0.15, "leave_axial": 0.1, "feed": 0.15, "rpm": 800},
           "bore", "id", listed=False),
    Preset("thread_od", "Threading", "OD thread", "thread",
           {"passes": 8, "infeed_angle": 29.5, "spring_passes": 1, "native": "auto", "rpm": 300},
           "thread_od", "od", "Native G76 when available, explicit G33 passes otherwise (see Native cycle)"),
    Preset("thread_id", "Threading", "ID thread", "thread",
           {"passes": 10, "infeed_angle": 29.5, "spring_passes": 1, "native": "auto", "rpm": 250},
           "thread_id", "id"),
    Preset("drill_center", "Drilling", "Centre drill", "drill",
           {"depth": 3.0, "peck": 0.0, "feed": 0.05, "rpm": 1200, "point_angle": 90.0}, "drill", "",
           "Short spot with no peck"),
    Preset("drill", "Drilling", "Drill", "drill",
           {"peck": 0.0, "feed": 0.1, "rpm": 800}, "drill", "", "Straight feed to depth"),
    Preset("drill_peck", "Drilling", "Peck drill", "drill",
           {"peck": 5.0, "retract": "full", "feed": 0.1, "rpm": 800}, "drill", "",
           "Full retract between pecks (G83)"),
    Preset("drill_chip_break", "Drilling", "Chip-break drill", "drill",
           {"peck": 3.0, "retract": "chip_break", "feed": 0.1, "rpm": 800}, "drill", "",
           "Short back-off between pecks (G73)"),
    Preset("groove_od", "Grooving", "OD groove", "groove",
           {"strategy": "plunge", "finish": True, "feed": 0.05, "rpm": 500}, "groove_od", "od"),
    Preset("groove_id", "Grooving", "ID groove", "groove",
           {"strategy": "plunge", "finish": True, "feed": 0.04, "rpm": 400}, "groove_id", "id"),
    Preset("groove_face", "Grooving", "Face groove", "groove",
           {"strategy": "plunge", "finish": True, "feed": 0.04, "rpm": 400}, "groove_face", "face"),
    Preset("groove_profile", "Grooving", "Profile groove", "groove",
           {"strategy": "plunge", "finish": True, "feed": 0.05, "rpm": 500}, "groove_od", "od",
           "Groove feature with a profile or wall angle (trapezoid, radius floor)"),
    Preset("part", "Part off", "Part off", "part",
           {"datum": "finished_face", "separation_pause": True, "feed": 0.05, "rpm": 500}, "part", "od"),
    # rev 5 R4: Quick Moves, stops and custom blocks share the Manual menu;
    # each event preset stores the typed record planners/manual.py reads
    Preset("quick_moves", "Manual", "Quick moves", "quick_moves", {"moves": []}, None, "",
           "Rapid, feed, arc and dwell rows typed as Z / Ø"),
    Preset("event_stop", "Manual", "Stop (M0)", "event", {"event": {"type": "stop"}}),
    Preset("event_optional_stop", "Manual", "Optional stop (M1)", "event", {"event": {"type": "optional_stop"}}),
    Preset("event_inspection", "Manual", "Inspection stop", "event",
           {"event": {"type": "inspection", "text": "Measure", "spindle_stop": True}}, None, "",
           "Stops the spindle and the program with a message"),
    Preset("event_message", "Manual", "Operator message", "event", {"event": {"type": "message", "text": ""}},
           None, "", "Message on the controller screen, no stop"),
    Preset("event_dwell", "Manual", "Dwell", "event", {"event": {"type": "dwell", "seconds": 1.0}}),
    Preset("event_coolant", "Manual", "Coolant", "event", {"event": {"type": "coolant", "on": True}}),
    Preset("event_custom", "Manual", "Custom G-code", "event", {"event": {"type": "custom", "text": ""}},
           None, "", "Your own block, posted as written (converted between inch and mm when needed)"),
)

PRESET_BY_ID: Dict[str, Preset] = {p.id: p for p in PRESETS}


def family_presets(available_types=None) -> List[Tuple[str, List[Tuple[Preset, bool]]]]:
    """[(family, [(preset, available)])] in display order. ``available_types``
    = registered planner types (None = assume all); unavailable entries are
    still listed so the menu shows what exists, but disabled."""
    out = []
    if available_types is not None and {"rough_turn", "finish"} <= set(available_types):
        # a profile is expanded into rough_turn / finish / face requests
        available_types = set(available_types) | {"profile"}
    for fam in FAMILIES:
        rows = [(p, available_types is None or p.type in available_types) for p in PRESETS
                if p.family == fam and p.listed]
        if rows:
            out.append((fam, rows))
    return out


def preset_of(op) -> Optional[Preset]:
    return PRESET_BY_ID.get((op.extra or {}).get("preset", ""))


def op_label(op) -> str:
    """Operator-facing type label: the preset label when one is saved."""
    from .schema import OP_LABELS
    if op.type == "event":
        from ..planners.manual import EVENT_LABELS, event_record
        t = event_record(op.params or {}).get("type")
        if t in EVENT_LABELS:
            return EVENT_LABELS[t]
    if op.type == "profile":
        return "ID Profile" if str((op.params or {}).get("side", "od")).lower() == "id" else "OD Profile"
    p = preset_of(op)
    if p is not None:
        return p.label
    if op.type in ("rough_turn", "finish") and (op.params or {}).get("side") == "id":
        return {"rough_turn": "Rough bore", "finish": "Finish bore"}[op.type]
    return OP_LABELS.get(op.type, op.type)


def _pick_tool(job: Job, kind: Optional[str]):
    if kind is None:
        return None
    t = next((t for t in sorted(job.tools, key=lambda t: t.number) if t.kind == kind), None)
    return t.id if t else None


def new_operation_from_preset(job: Job, preset_id: str, feature_ids=None) -> Operation:
    """Add an operation from a family preset. Picks the job's first tool of the
    preferred kind (never creates one: UX13 keeps jobs free of unused tools)."""
    p = PRESET_BY_ID[preset_id]
    feats = [f for f in (job.feature(i) for i in (feature_ids or [])) if f is not None]
    params = copy.deepcopy(p.params)
    if p.type == "thread" and feats:
        internal = bool(feats[0].params.get("internal")) or feats[0].side == "id"
        if internal != (p.side == "id"):
            p = PRESET_BY_ID["thread_id" if internal else "thread_od"]
            params = copy.deepcopy(p.params)
    if p.id == "event_custom":
        params["event"]["units"] = job.units.value     # tagged once, never reinterpreted
    if p.type == "profile":
        from ..model.profile_op import new_params
        params = new_params(p.side)
        tid = _pick_tool(job, p.tool_kind)
        params["rough"]["tool_id"] = params["finish"]["tool_id"] = tid
        feats = [f for f in feats if f.kind in ("span", "profile")][:1]
    op = Operation(id=new_id("op"), type=p.type, name=p.label, tool_id=_pick_tool(job, p.tool_kind),
                   feature_ids=[f.id for f in feats], params=params, extra={"preset": p.id})
    job.operations.append(op)
    return op


# Preset that matches each side, for operations where side stays editable.
SIDE_SWAP = {"od_rough": "id_rough", "id_rough": "od_rough", "od_finish": "id_finish",
             "id_finish": "od_finish", "od_contour": "id_contour", "id_contour": "od_contour",
             "od_rough_x": "id_rough"}


def wanted_tool_kind(op) -> Optional[str]:
    p = preset_of(op)
    want = p.tool_kind if p else None
    side = (op.params or {}).get("side")
    if op.type in ("rough_turn", "finish", "rough_contour", "profile") and side in ("od", "id"):
        want = "turn_od" if side == "od" else "bore"
    return want


def _fits(t, want: str) -> bool:
    return t.kind == want or t.kind == "custom" or (want == "turn_od" and t.kind == "form")


def assumed_text(t) -> str:
    """R6-Q2: the flag an assumed template tool carries wherever it is shown
    (inspector, tool editor, Review, setup sheet). '' for a confirmed tool."""
    if t is None or not getattr(t, "assumed", False):
        return ""
    return (f"T{t.number} is an assumed template tool: its geometry is a template, not the tool in the "
            "turret. Check it against the installed tool and confirm it in the tool editor.")


def tool_problems(job: Job, op, tool=None) -> List[str]:
    """Sentences for the operator, empty when the tool fits (UX18, UXB-Q6):
    kind against the preset/side, then reach and minimum bore for ID work."""
    want = wanted_tool_kind(op)
    if want is None:
        return []
    t = tool if tool is not None else job.tool(op.tool_id)
    if t is None:
        return [f"No tool selected. This operation expects a {want.replace('_', ' ')} tool."]
    out = []
    if not _fits(t, want):
        out.append(f"T{t.number} is a {t.kind.replace('_', ' ')} tool; this operation expects "
                   f"a {want.replace('_', ' ')} tool.")
    feats = [f for f in (job.feature(i) for i in op.feature_ids) if f is not None]
    if (op.params or {}).get("side") == "id" or want in ("bore", "groove_id", "thread_id"):
        bores = [_feature_min_d(f) for f in feats]
        bores = [d for d in bores if d]
        if t.min_bore and bores and min(bores) < t.min_bore - 1e-9:
            out.append(f"T{t.number} needs a bore of at least Ø{t.min_bore:g} mm; "
                       f"the smallest here is Ø{min(bores):g} mm.")
        depths = [_feature_depth(f) for f in feats]
        depths = [d for d in depths if d]
        if t.reach and depths and max(depths) > t.reach + 1e-9:
            out.append(f"T{t.number} reaches {t.reach:g} mm; the cut goes {max(depths):g} mm deep.")
    return out


def tool_mismatch(job: Job, op) -> str:
    """First tool problem, or empty (kept for callers that want one line)."""
    p = tool_problems(job, op)
    return p[0] if p else ""


def _feature_min_d(f) -> Optional[float]:
    p = f.params or {}
    ds = [p.get(k) for k in ("d", "d_floor", "d_major", "d_inner")] + \
        [v.get("d") for v in p.get("vertices", []) or []]
    ds = [float(d) for d in ds if isinstance(d, (int, float)) and d > 0]
    return min(ds) if ds else None


def _feature_depth(f) -> Optional[float]:
    p = f.params or {}
    zs = [p.get(k) for k in ("z_front", "z_back", "z_ref")] + [v.get("z") for v in p.get("vertices", []) or []]
    zs = [float(z) for z in zs if isinstance(z, (int, float))]
    if p.get("depth") is not None and p.get("z_front") is not None:
        zs.append(float(p["z_front"]) - float(p["depth"]))
    return (max(zs) - min(zs)) if len(zs) >= 2 else None


def conversion_tool(job: Job, op, side: str):
    """The job's first tool that fits ``op`` converted to ``side``, or None."""
    want = "turn_od" if side == "od" else "bore"
    probe = Operation(id=op.id, type=op.type, feature_ids=list(op.feature_ids),
                      params={**(op.params or {}), "side": side})
    for t in sorted(job.tools, key=lambda t: t.number):
        if t.kind == want and not tool_problems(job, probe, t):
            return t
    return next((t for t in sorted(job.tools, key=lambda t: t.number) if t.kind == want), None)


def convert_side(job: Job, op_id: str, side: str, tool_id: Optional[str] = None) -> None:
    """Explicit OD/ID conversion (UXB-Q6) as one edit: side, preset label and
    cutting values the operator left at the old preset's defaults. The tool
    is kept unless ``tool_id`` is given (the operator accepted a
    replacement, e.g. "Convert to ID and use T2")."""
    op = job.operation(op_id)
    op.params["side"] = side
    pid = (op.extra or {}).get("preset")
    if pid in SIDE_SWAP:
        cur = PRESET_BY_ID[pid]
        if cur.side != side:
            new = PRESET_BY_ID[SIDE_SWAP[pid]]
            op.extra["preset"] = new.id
            if op.name in ("", cur.label):
                op.name = new.label
            for k, v in new.params.items():          # untouched defaults follow the preset
                if k != "side" and op.params.get(k) == cur.params.get(k):
                    op.params[k] = v
    if tool_id is not None:
        op.tool_id = tool_id


# ---- rev 5 R4: manual items in the tree ---------------------------------------

def inherited_tool(job: Job, op):
    """The tool a tool-less Quick Moves block runs with: the tool of the
    nearest earlier enabled operation that has one (the job planner keeps the
    current tool), else None."""
    tool = None
    for o in job.operations:
        if o.id == op.id:
            return tool
        if o.enabled and o.tool_id and job.tool(o.tool_id) is not None:
            tool = job.tool(o.tool_id)
    return tool


def manual_summary(job: Job, op) -> str:
    """Single-line tree detail for events and Quick Moves (rev 5 §D)."""
    if op.type == "event":
        from ..planners.manual import event_record, event_summary
        return event_summary(event_record(op.params or {}))
    if op.type == "quick_moves":
        n = len((op.params or {}).get("moves") or [])
        t = job.tool(op.tool_id)
        if t is None:
            it = inherited_tool(job, op)
            tool = f"inherits T{it.number}" if it else "no tool"
        else:
            tool = f"T{t.number}"
        return f"{n} move{'s' if n != 1 else ''} · {tool}"
    return ""


def needs_tool(job: Job, op) -> bool:
    """True when an enabled operation has no tool of its own and none to
    inherit (events never need one; Quick Moves can inherit; a profile
    needs one for each enabled stage)."""
    if op.enabled and op.type == "profile":
        from ..model.profile_summary import missing_tool
        return bool(missing_tool(job, op))
    if not op.enabled or op.tool_id or op.type == "event":
        return False
    if op.type == "quick_moves":
        return inherited_tool(job, op) is None
    return True
