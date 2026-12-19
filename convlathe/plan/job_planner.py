"""Job planner (architecture A5, Q9, Q13; J1).

Resolves the job in execution order: incoming material -> operation planner
-> transfers -> material update -> next. Supplies everything the operation
planners must not: first-tool setup, offset activation before dependent
motion, manual tool changes only between adjacent enabled toolpaths with
different T numbers, transfers between operations and the final park.
Every move gets a stable ``move_id``.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from ..tools.kinds import effective
from ..model.document import Job, Operation, ProjectTool
from ..planners import get_planner, PlanContext
from ..profiles import MachineProfile, get_profile
from ..validation.findings import Finding, Severity
from . import entry as _entry
from .moves import Move, MoveKind, OpResult, Plan, Purpose

Pt = Tuple[float, float]

EVENT_TYPES = {"event", "quick_moves"}   # do not need a tool change of their own


def _load_planners() -> None:
    # Import side effects register planners. Missing modules are tolerated so
    # the job planner works while workstreams land.
    import importlib
    import pkgutil
    from .. import planners as pkg
    for m in pkgutil.iter_modules(pkg.__path__):
        if m.name != "base":
            try:
                importlib.import_module(f"{pkg.__name__}.{m.name}")
            except Exception as exc:  # pragma: no cover - surfaced as finding later
                _LOAD_ERRORS[m.name] = repr(exc)


_LOAD_ERRORS: dict = {}


def _pose(d: Optional[dict], fallback: dict) -> Pt:
    d = d or fallback
    return (float(d["z"]), float(d["d"]) / 2.0)


def swept_moves(moves) -> list:
    """Motion that removes material, with native cycles replaced by their
    expansion: the one sweep used for material history (G4)."""
    out = []
    for m in moves:
        if m.kind is MoveKind.CYCLE:
            out += [e for e in (m.expand or []) if e.is_motion()]
        elif m.is_motion():
            out.append(m)
    return out


def plan_job(job: Job, profile: Optional[MachineProfile] = None, section=None,
             checks: bool = True) -> Plan:
    """``checks=False`` is the interactive preview (W1-Q2): same toolpaths
    and material removal, but no holder contact testing and no
    ``check_plan``. The plan is marked ``checks_pending``; call
    ``run_checks`` (in the background) and complete them before output."""
    _load_planners()
    profile = profile or get_profile(job.machine)
    plan = Plan(job_revision=job.revision)
    for name, err in _LOAD_ERRORS.items():
        plan.findings.append(Finding("PLANNER_IMPORT", Severity.WARNING,
                                     f"planner module {name} failed to load: {err}"))
    if section is None:
        try:
            from ..material.section import Section
            section = Section.from_setup(job)
        except Exception as exc:  # pragma: no cover
            plan.findings.append(Finding("MATERIAL_UNAVAILABLE", Severity.WARNING, str(exc)))
            section = None

    initial_section = section.copy() if section is not None else None  # check_plan replays from here
    if section is not None and not checks:
        section.check_holder = False
    start = _pose(job.setup.start_pose, profile.defaults["start"])
    park = _pose(job.setup.park, profile.defaults["park"])
    pos: Pt = start
    pos_internal = False
    current_tool: Optional[ProjectTool] = None
    first_setup_done = False
    out: List[Move] = []
    prev_op_id: Optional[str] = None

    for op, parent, stage in _units(job, plan):
        tool = effective(job.tool(op.tool_id)) if op.tool_id else None   # TE-4
        planner = get_planner(op.type)
        if planner is None:
            plan.findings.append(Finding("UNIMPLEMENTED", Severity.REFUSE,
                                         f"{op.name or op.type}: no planner for operation type {op.type!r}",
                                         op_id=parent.id, stage=stage))
            continue
        if op.type not in EVENT_TYPES and tool is None:
            plan.findings.append(Finding("NO_TOOL", Severity.REFUSE,
                                         f"{op.name or op.type}: no tool assigned", op_id=parent.id,
                                         stage=stage, actions=["assign tool"]))
            continue
        # the pose the operation starts from: after a tool change the tool
        # comes from the park position (Quick Moves inherit it, Codex finding)
        changing = tool is not None and current_tool is not None and tool.number != current_tool.number
        ctx = PlanContext(job=job, profile=profile, material=section.copy() if section else None,
                          tool=tool or current_tool, extra={"pos": park if changing else pos})
        try:
            res: OpResult = planner.plan(op, ctx)
        except Exception as exc:
            plan.findings.append(Finding("PLANNER_ERROR", Severity.REFUSE,
                                         f"{op.name or op.type}: planner failed: {exc!r}", op_id=op.id))
            continue
        detached = set(op.overrides.get("detached_passes", []))
        if detached:
            # M02: passes converted to an independent Quick Moves sequence
            res.moves = [m for m in res.moves if m.pass_id not in detached]
        for f in res.findings:
            if getattr(f, "op_id", None) is None or f.op_id == op.id:
                f.op_id = parent.id
            if stage is not None and getattr(f, "stage", None) is None:
                f.stage = stage
        res.stats.setdefault("parent_id", parent.id)
        if stage is not None:
            res.stats["stage"] = stage
        decl = res.stats.get("declare_front")
        if decl and section is not None:
            # a measured face front is declared once to the incoming stock,
            # before it is recorded for preview, entry checks and validation
            from ..planners.face import declare_front
            ok, discard, added = declare_front(section, decl["z"], decl["z_target"], decl["r_in"],
                                               decl["r_out"], decl["confirm"])
            res.stats["declared"] = {"applied": ok, "discarded": discard, "added": added}
            if not ok:
                plan.findings.append(Finding(
                    "FACE_MEASURED_CONFLICT", Severity.REFUSE,
                    f"{op.name or op.type}: the measured stock front Z{decl['z']:.3f} would discard modeled "
                    "material in front of it. Confirm the correction to treat that volume as air, or "
                    "restore Auto.", op_id=parent.id, stage=stage,
                    actions=["confirm correction", "restore Auto"], inputs={"z": decl["z"]}))
            elif discard:
                plan.findings.append(Finding(
                    "FACE_MEASURED_APPLIED", Severity.INFO,
                    f"{op.name or op.type}: measured front Z{decl['z']:.3f} applied; modeled stock in front "
                    "of it is treated as air.", op_id=parent.id, stage=stage))
        plan.findings.extend(res.findings)
        motion = [m for m in res.moves if m.is_motion() or m.kind is MoveKind.CYCLE]
        if not res.moves:
            plan.ops.append(res)
            continue

        local: List[Move] = []
        op_start_pos = pos     # sweep the first transfer too (W2 note)
        # ---- tool setup / change (Q9, J1) -------------------------------
        if tool is not None and (current_tool is None or tool.number != current_tool.number):
            if motion:
                if current_tool is not None:
                    park_moves = _transfer(pos, park, pos_internal, False, section, profile, Purpose.TOOL_CHANGE)
                    for pm in park_moves:      # the park belongs to the outgoing tool's operation
                        pm.op_id = prev_op_id
                    local += park_moves
                    pos, pos_internal = park, False
                    plan.tool_changes += 1
                    local.append(Move(MoveKind.EVENT, purpose=Purpose.TOOL_CHANGE,
                                      event={"type": "tool_change", "tool": tool.number,
                                             "description": tool.description, "previous": current_tool.number}))
                else:
                    local.append(Move(MoveKind.EVENT, purpose=Purpose.SETUP,
                                      event={"type": "first_tool", "tool": tool.number,
                                             "description": tool.description}))
                    first_setup_done = True
                current_tool = tool
        if res.spindle:
            local.append(Move(MoveKind.EVENT, purpose=Purpose.EVENT,
                              event={"type": "spindle", **res.spindle}))
        # ---- transfer to the op's first pose -------------------------------
        first = res.start or next((m.end for m in res.moves if m.is_motion() and m.end), None)
        eff_tool = tool or current_tool
        op_internal = bool(eff_tool and eff_tool.internal) or bool(op.params.get("side") == "id")
        if first is not None and motion:
            local += _transfer(pos, first, pos_internal, op_internal, section, profile, Purpose.TRANSFER)
        local += res.moves
        incoming = section.copy() if section is not None else None
        applied = False
        if op.type in _entry.COVERED:
            # R3: one shared rapid-to-feed placement for generated entries; it
            # sweeps the material in order, so it also performs the update below
            plan.findings += _entry.settings_findings(op, profile)
            if section is not None and eff_tool is not None and motion:
                try:
                    local, ents = _entry.enforce(local, section, eff_tool, op_start_pos,
                                                 _entry.resolve(op, profile), op.id, in_place=True)
                    res.stats["entries"] = [e.as_dict() for e in ents]
                    applied = True
                except Exception as exc:  # pragma: no cover - surfaced, never silent
                    section = incoming.copy()
                    plan.findings.append(Finding("ENTRY_PLACEMENT", Severity.WARNING,
                                                 f"entry placement failed: {exc!r}", op_id=op.id))
        last = res.end or next((m.end for m in reversed(res.moves) if m.is_motion() and m.end), None)
        if last is not None:
            pos, pos_internal = last, op_internal
        for m in local:
            if m.op_id is None:
                m.op_id = op.id
        if section is not None:
            plan.incoming[op.id] = incoming
        if section is not None and motion and not applied:
            try:
                section.apply(swept_moves(local), current_tool, start=op_start_pos)
            except Exception as exc:  # pragma: no cover
                plan.findings.append(Finding("MATERIAL_UPDATE", Severity.WARNING, repr(exc), op_id=op.id))
        out += local
        plan.ops.append(res)
        if motion:
            prev_op_id = op.id

    if out:
        out += _transfer(pos, park, pos_internal, False, section, profile, Purpose.PARK)
    # stable move ids
    counters: dict = {}
    for m in out:
        key = m.op_id or "job"
        counters[key] = counters.get(key, 0) + 1
        m.move_id = f"{key}:{counters[key]}"
    plan.moves = out
    plan.section = section  # final predicted material, for display and checks
    if not first_setup_done and any(m.is_motion() for m in out):
        plan.findings.append(Finding("NO_FIRST_TOOL", Severity.REFUSE,
                                     "motion without a confirmed first tool"))
    if not checks:
        plan.checks_pending = True
        if plan.section is not None:
            plan.section.check_holder = True
        for s in plan.incoming.values():
            s.check_holder = True
        return plan
    plan.findings += run_checks(plan, job, profile, initial_section)
    return plan


def _units(job: Job, plan: Plan):
    """Planner requests in execution order: ``(op, parent, stage key)``.
    An OD / ID Profile expands into its enabled stages (model/profile_op.py)
    with stage IDs ``parent#key``; every other operation is its own unit."""
    from ..model.profile_op import PROFILE_TYPE, expand_stages
    sev = {"info": Severity.INFO, "warning": Severity.WARNING, "refuse": Severity.REFUSE,
           "acknowledge": Severity.ACK}
    try:                                    # R7 / Q8: shared corner breaks cut twice or by nobody
        from ..model.extent import break_findings
        for level, code, msg, oid in break_findings(job):
            plan.findings.append(Finding(code, sev.get(level, Severity.WARNING), msg, op_id=oid))
    except Exception as exc:                # never block planning on the advisory check
        plan.findings.append(Finding("PLANNER_ERROR", Severity.WARNING, f"break ownership check: {exc!r}"))
    for op in job.operations:
        if not op.enabled:
            continue
        if op.type != PROFILE_TYPE:
            yield op, op, None
            continue
        try:
            ex = expand_stages(op, job)
        except Exception as exc:
            plan.findings.append(Finding("PLANNER_ERROR", Severity.REFUSE,
                                         f"{op.name or 'Profile'}: stage expansion failed: {exc!r}",
                                         op_id=op.id))
            continue
        for level, code, msg in ex.findings:
            plan.findings.append(Finding(code, sev.get(level, Severity.WARNING), msg, op_id=op.id,
                                         actions=["disable toolpath"] if code == "PROFILE_EMPTY" else []))
        plan.stages[op.id] = {"sequence": [st.key for st in ex.stages], **ex.summary}
        for st in ex.stages:
            yield st.op, op, st.key


def run_checks(plan: Plan, job: Job, profile: Optional[MachineProfile] = None, section=None,
               cache=None) -> list:
    """Detailed material and holder checks (W2 ``check_plan``) for a plan,
    replayed from the pre-machining section. Safe to run on a worker thread
    with a job snapshot: it reads the plan and works on its own section copy.
    Returns the findings; does not modify the plan. ``cache`` is an optional
    ``validation.checks.CheckCache`` reused across revisions."""
    profile = profile or get_profile(job.machine)
    try:
        from ..validation.checks import check_plan  # W2
    except ImportError:
        return []
    if section is None:
        from ..material.section import Section
        section = Section.from_setup(job)
    if cache is not None:
        return check_plan(plan, job, profile, section, cache=cache)
    return check_plan(plan, job, profile, section)


def _safe_radius(section, profile, *rs) -> float:
    clear = float(profile.defaults.get("clear_radial_mm", 1.0))
    r = max(rs)
    if section is not None:
        top = None
        lin = getattr(section, "bands_linear", None)
        rows = lin() if lin else [(z0, z1, [(a, a, b, b, s) for a, b, s in ivs])
                                  for z0, z1, ivs in section.bands()]
        for z0, z1, ivs in rows:
            for a0, a1, b0, b1, s in ivs:   # sloped tops: the higher end (N6)
                if s.value == "material":
                    b = max(b0, b1)
                    top = b if top is None else max(top, b)
        if top is not None:
            r = max(r, top + clear)
    return r


def _front_z(section, profile) -> Optional[float]:
    if section is None:
        return None
    front = None
    for z0, z1, ivs in section.bands():
        if any(s.value == "material" for _, _, s in ivs):
            front = z1 if front is None else max(front, z1)
    return front


def _transfer(a: Pt, b: Pt, a_int: bool, b_int: bool, section, profile, purpose: Purpose) -> List[Move]:
    """Rapid route between two poses that stays clear of known material.

    OD: lift to a safe radius, traverse Z, drop. ID: withdraw along Z out of
    the bore mouth first, and enter along Z last. Unknown material is not
    treated as clear: the material checks flag any rapid crossing it.
    """
    if abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9:
        return []
    clear_ax = float(profile.defaults.get("clear_axial_mm", 1.0))
    front = _front_z(section, profile)
    z_out = max(a[0], b[0]) if front is None else max(front + clear_ax, a[0] if not a_int else -1e9,
                                                       b[0] if not b_int else -1e9)
    moves: List[Move] = []

    def rapid(p):
        moves.append(Move(MoveKind.RAPID, p, purpose=purpose, removes=False))

    if a_int:
        rapid((z_out, a[1]))                    # leave the bore along Z
        a = (z_out, a[1])
    if b_int:
        rapid((z_out, b[1]))                    # radial at the mouth
        rapid(b)                                # enter along Z
        return moves
    r_safe = _safe_radius(section, profile, a[1], b[1])
    if a[1] < r_safe - 1e-9:
        rapid((a[0], r_safe))
    rapid((b[0], r_safe))
    if b[1] < r_safe - 1e-9:
        rapid(b)
    return moves
