"""Quick journal entry (architecture A1 example, Q2). No Qt.

"For a Ø28 journal, enter its diameter and two absolute Z limits, select Turn
OD on the span and supply starting Ø32 only if unknown." ``turn_od`` does that
in one document edit: a ``span`` feature, a turning tool if the job has none,
optional local stock, and a ``rough_turn`` + ``finish`` pair.
"""

from __future__ import annotations

from typing import Optional

from ..model.document import Feature, Job, Operation, ProjectTool, new_id

DEFAULT_ROUGH = {"side": "od", "direction": "z", "doc": 1.0, "depth_mode": "equal", "min_doc": 0.2,
                 "leave_radial": 0.2, "leave_axial": 0.1, "feed": 0.2, "rpm": 500}
DEFAULT_FINISH = {"side": "od", "passes": 1, "leave": 0.0, "feed": 0.08, "rpm": 500,
                  "lead_in": 1.0, "lead_out": 1.0}


def turning_tool(job: Job, side: str = "od") -> ProjectTool:
    """Existing turning tool for the side, or a new default one added to the job."""
    kind = "turn_od" if side == "od" else "bore"
    for t in job.tools:
        if t.kind == kind:
            return t
    used = {t.number for t in job.tools}
    n = next(i for i in range(1, 1000) if i not in used)
    t = ProjectTool(id=new_id("tool"), number=n, kind=kind, nose_radius=0.4,
                    insert="CNMG" if kind == "turn_od" else "CCMT",
                    description="OD turning (quick entry default)" if kind == "turn_od"
                    else "Boring bar (quick entry default)")
    job.tools.append(t)
    return t


def turn_od(job: Job, d: float, z_front: float, z_back: float, stock_d: Optional[float] = None,
            profile=None, side: str = "od") -> dict:
    """Mutates ``job`` and returns the ids it created. All values mm, ``d`` diameter."""
    if z_back > z_front:
        z_front, z_back = z_back, z_front
    if d <= 0:
        raise ValueError("diameter must be positive")
    if stock_d is not None and side == "od" and stock_d <= d:
        raise ValueError("stock Ø must be larger than the journal Ø")
    label = "Ø%g journal" % d if side == "od" else "Ø%g bore" % d
    feat = Feature(id=new_id("feat"), kind="span", name=label, side=side,
                   params={"d": d, "z_front": z_front, "z_back": z_back})
    job.features.append(feat)
    stock_id = None
    if stock_d is not None:
        stock_id = new_id("stock")
        job.setup.stock.append({"id": stock_id, "kind": side, "d": stock_d,
                                "z_front": z_front, "z_back": z_back})
    tool = turning_tool(job, side)
    comp_finish = "control"
    if profile is not None:
        comp_finish = profile.defaults.get("comp_finish", comp_finish)
    rough = Operation(id=new_id("op"), type="rough_turn", name=f"Rough {label}", tool_id=tool.id,
                      feature_ids=[feat.id],
                      params={**DEFAULT_ROUGH, "side": side, "z_front": z_front, "z_back": z_back,
                              **({"stock_d": stock_d} if stock_d is not None else {})})
    fin = Operation(id=new_id("op"), type="finish", name=f"Finish {label}", tool_id=tool.id,
                    feature_ids=[feat.id], params={**DEFAULT_FINISH, "side": side, "comp": comp_finish})
    job.operations += [rough, fin]
    return {"feature": feat.id, "tool": tool.id, "stock": stock_id, "ops": [rough.id, fin.id]}


def new_operation(job: Job, type_name: str, feature_ids=None, tool_id=None) -> Operation:
    from .schema import OP_LABELS, OP_TOOL_KIND
    if tool_id is None and type_name in OP_TOOL_KIND:
        t = next((t for t in job.tools if t.kind == OP_TOOL_KIND[type_name]), None)
        tool_id = t.id if t else None
    params = {}
    if type_name == "rough_turn":
        params = dict(DEFAULT_ROUGH)
    elif type_name == "finish":
        params = dict(DEFAULT_FINISH)
    elif type_name == "event":
        params = {"event": "stop", "text": ""}
    elif type_name == "quick_moves":
        params = {"moves": []}
    op = Operation(id=new_id("op"), type=type_name, name=OP_LABELS.get(type_name, type_name),
                   tool_id=tool_id, feature_ids=list(feature_ids or []), params=params)
    job.operations.append(op)
    return op
