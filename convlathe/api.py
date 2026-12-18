"""Headless convenience API used by the CLI and the desktop (A1, Q2).

These helpers create ordinary records; nothing here is GUI-specific.
"""

from __future__ import annotations

from typing import Optional

from .model.document import Feature, Job, Operation, ProjectTool, new_id
from .units import Units


def ensure_tool(job: Job, number: int, kind: str = "turn_od", **kw) -> ProjectTool:
    t = job.tool_by_number(number)
    if t is None:
        t = ProjectTool(new_id("tool"), number, kind=kind, **kw)
        job.tools.append(t)
    return t


def check_journal(d: float, z_front: float, z_back: float, stock_d: Optional[float], side: str) -> str:
    """Quick Turning entry check shared by the desktop and the CLI: empty
    string when the entry is usable, otherwise what to fix."""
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
    lowest free number (quick_profile then adds it as an assumed template)."""
    kind = "turn_od" if side == "od" else "bore"
    for t in sorted(job.tools, key=lambda t: t.number):
        if t.kind == kind:
            return t.number
    used = {t.number for t in job.tools}
    return next(i for i in range(1, 1000) if i not in used)


STAGES = ("both", "rough", "finish")


def quick_turning(job: Job, d: float, z_front: float, z_back: float,
                  stock_d: Optional[float] = None, side: str = "od", stages: str = "both",
                  rough_tool: Optional[int] = None, finish_tool: Optional[int] = None,
                  direction: str = "z", name_units=None) -> dict:
    """The one Quick Turning creator (R6-Q1, rev 5 follow-up N5): the desktop
    Quick Turning bar and ``convlathe journal`` both call this. Checks the
    entry (ValueError with what to fix), picks the job's first turning or
    boring tool when ``rough_tool`` is None, maps ``stages`` to the profile's
    rough/finish switches and creates ONE OD or ID Profile via
    :func:`quick_profile`. Values in mm."""
    problem = check_journal(d, z_front, z_back, stock_d, side)
    if problem:
        raise ValueError(problem)
    if stages not in STAGES:
        raise ValueError(f"stages must be one of {', '.join(STAGES)}")
    rt = rough_tool or turning_tool_number(job, side)
    return quick_profile(job, d, z_front, z_back, stock_d, side, rough_tool=rt,
                         finish_tool=finish_tool or None, rough=stages != "finish",
                         finish=stages != "rough", direction=direction or "z", name_units=name_units)


def quick_journal(job: Job, d: float, z_front: float, z_back: float,
                  stock_d: Optional[float] = None, rough_tool: int = 1,
                  finish_tool: Optional[int] = None, side: str = "od", name_units=None) -> dict:
    """LEGACY (pre rev 5): separate rough_turn + finish records. No client
    creates these any more (desktop and CLI use :func:`quick_turning`); kept
    so tests and example fixtures can build the saved-record shape that old
    jobs still load with (R6-Q4).

    Q2 journal: finished Ø and two Z limits (mm). Adds a span feature, a
    local stock declaration when ``stock_d`` is given, and Turn (rough +
    finish) on that span. Returns the created ids.

    R1: the generated name is written with the shared formatter in
    ``name_units`` (the units the operator typed in; default the program
    units) and carries its unit, so "Ø1.25 in" never reads as millimetres."""
    from .units import Kind, display
    nu = Units.parse(name_units) if name_units is not None else job.units
    feat = Feature(new_id("feat"), "span",
                   name=f"{'Ø' if side == 'od' else 'Bore Ø'}{display(d, Kind.DIAMETER, nu)}",
                   side=side, params={"d": d, "z_front": z_front, "z_back": z_back})
    job.features.append(feat)
    if stock_d is not None:
        job.setup.stock.append({"id": new_id("stock"), "kind": side, "d": stock_d,
                                "z_front": max(z_front, z_back), "z_back": min(z_front, z_back),
                                **({"d_min": d} if side == "od" else {"d_max": d})})
    kind = "turn_od" if side == "od" else "bore"
    rt = ensure_tool(job, rough_tool, kind, nose_radius=0.8, description="Rougher")
    ft = ensure_tool(job, finish_tool, kind, nose_radius=0.4, description="Finisher") if finish_tool else rt
    rough = Operation(new_id("op"), "rough_turn", name=f"Rough {feat.name}", tool_id=rt.id,
                      feature_ids=[feat.id],
                      params={"side": side, "direction": "z", "doc": 1.0, "leave_radial": 0.2,
                              "leave_axial": 0.1, "feed": 0.2, "rpm": 800,
                              **({"stock_d": stock_d} if stock_d is not None else {})})
    finish = Operation(new_id("op"), "finish", name=f"Finish {feat.name}", tool_id=ft.id,
                       feature_ids=[feat.id],
                       params={"side": side, "passes": 1, "feed": 0.08, "rpm": 1200, "comp": "computer"})
    job.operations += [rough, finish]
    job.revision += 1
    return {"feature": feat.id, "rough": rough.id, "finish": finish.id, "tools": [rt.id, ft.id]}


def quick_profile(job: Job, d: float, z_front: float, z_back: float,
                  stock_d: Optional[float] = None, side: str = "od", rough_tool: Optional[int] = 1,
                  finish_tool: Optional[int] = None, rough: bool = True, finish: bool = True,
                  direction: str = "z", name: str = "", name_units=None) -> dict:
    """Quick Turning (UX review 5.2 §3 A): one diameter and two Z limits (mm)
    become a straight span feature, an optional local stock declaration
    (stock Ø for OD, existing bore Ø for ID) and ONE OD or ID Profile with
    the rough and finish stages linked to it. Z limits are normalized
    (front = larger Z). Tools that do not exist yet are added as assumed
    template tools (``extra["template"]``). The generated name uses the
    shared formatter in ``name_units`` (R1). Returns the created ids."""
    from .units import Kind, display
    zf, zb = max(z_front, z_back), min(z_front, z_back)
    nu = Units.parse(name_units) if name_units is not None else job.units
    label = f"{'Ø' if side == 'od' else 'Bore Ø'}{display(d, Kind.DIAMETER, nu)}"
    feat = Feature(new_id("feat"), "span", name=label, side=side,
                   params={"d": d, "z_front": zf, "z_back": zb})
    job.features.append(feat)
    stock_id = None
    if stock_d is not None:
        stock_id = new_id("stock")
        job.setup.stock.append({"id": stock_id, "kind": side, "d": stock_d, "z_front": zf, "z_back": zb,
                                **({"d_min": d} if side == "od" else {"d_max": d})})
    kind = "turn_od" if side == "od" else "bore"
    created = []

    def tool(number, nose, desc):
        if number is None:
            return None
        t = job.tool_by_number(number)
        if t is None:
            t = ensure_tool(job, number, kind, nose_radius=nose, description=desc)
            t.extra = dict(t.extra or {}, template=True)
            created.append(t.id)
        return t
    rt = tool(rough_tool, 0.8, "Rougher" if side == "od" else "Boring bar")
    ft = tool(finish_tool, 0.4, "Finisher" if side == "od" else "Boring bar (finish)") if finish_tool else rt
    from .model.profile_op import PROFILE_TYPE, new_params
    prm = new_params(side)
    prm["rough"].update({"enabled": bool(rough), "tool_id": rt.id if rt else None, "direction": direction})
    prm["finish"].update({"enabled": bool(finish), "tool_id": ft.id if ft else None})
    if stock_d is not None:
        prm["rough"]["stock_d"] = stock_d
    op = Operation(new_id("op"), PROFILE_TYPE,
                   name=name or f"{'OD' if side == 'od' else 'ID'} Profile · {label}",
                   tool_id=(rt.id if rt and rough else None) or (ft.id if ft else None),
                   feature_ids=[feat.id], params=prm)
    job.operations.append(op)
    job.revision += 1
    return {"feature": feat.id, "op": op.id, "stock": stock_id, "new_tools": created,
            "tools": [rt.id if rt else None, ft.id if ft else None]}


def add_profile(job: Job, feature_id: str, side: str = "od", rough_tool: Optional[int] = 1,
                finish_tool: Optional[int] = None, name: str = "", **params) -> Operation:
    """One OD or ID Profile toolpath (UX review 5.2 A1) on an existing
    feature: rough and finish stages on, front face off unless ``face`` is
    given. ``params`` merge into model.profile_op.new_params (sections as
    dicts). Tools are referenced by T number and must exist."""
    from .model.profile_op import PROFILE_TYPE, new_params
    rt = job.tool_by_number(rough_tool) if rough_tool is not None else None
    ft = job.tool_by_number(finish_tool) if finish_tool is not None else rt
    prm = new_params(side, **params)
    prm["rough"].setdefault("tool_id", None)
    prm["rough"]["tool_id"] = prm["rough"]["tool_id"] or (rt.id if rt else None)
    prm["finish"]["tool_id"] = prm["finish"]["tool_id"] or (ft.id if ft else None)
    op = Operation(new_id("op"), PROFILE_TYPE, name=name or ("OD Profile" if side == "od" else "ID Profile"),
                   tool_id=prm["rough"]["tool_id"] or prm["finish"]["tool_id"], feature_ids=[feature_id],
                   params=prm)
    job.operations.append(op)
    job.revision += 1
    return op


def new_job(units: str = "mm", name: str = "Untitled") -> Job:
    return Job(name=name, units=Units.parse(units))


def detach_pass(job: Job, plan, op_id: str, pass_id: int) -> Optional[Operation]:
    """M02: convert one generated pass into an editable Quick Moves operation
    placed right after its source. The source keeps planning every other
    pass; ``overrides["detached_passes"]`` remembers the replaced span once.
    Coordinates become the controlled (tip) point of the source tool."""
    src = job.operation(op_id)
    if src is None:
        return None
    tool = job.tool(src.tool_id)
    nr = tool.nose_radius if tool else 0.0
    tz, tr = tool.tip_dir() if tool else (0.0, 0.0)
    moves = [m for m in plan.moves if m.op_id == op_id and m.pass_id == pass_id and m.is_motion()]
    if not moves:
        return None
    entries = []
    for m in moves:
        if m.ref == "tip":
            z, r = m.end
        else:
            z, r = m.end[0] + nr * tz, m.end[1] + nr * tr
        e = {"kind": m.kind.value if m.kind.value in ("rapid", "feed", "arc_cw", "arc_ccw") else "feed",
             "z": round(z, 6), "d": round(2 * r, 6)}
        if m.feed is not None and m.kind.value != "rapid":
            e["feed"] = m.feed
        if m.center is not None:
            cz, cr = (m.center if m.ref == "tip" else (m.center[0] + nr * tz, m.center[1] + nr * tr))
            e["cz"], e["cr"] = round(cz, 6), round(cr, 6)
        entries.append(e)
    qm = Operation(new_id("op"), "quick_moves", name=f"{src.name or src.type} pass {pass_id} (detached)",
                   tool_id=src.tool_id, params={"moves": entries, "rpm": src.params.get("rpm")},
                   extra={"detached_from": {"op": op_id, "pass": pass_id, "revision": job.revision}})
    src.overrides.setdefault("detached_passes", []).append(pass_id)
    idx = job.operations.index(src)
    job.operations.insert(idx + 1, qm)
    job.revision += 1
    return qm
