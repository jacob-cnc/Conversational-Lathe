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


def quick_journal(job: Job, d: float, z_front: float, z_back: float,
                  stock_d: Optional[float] = None, rough_tool: int = 1,
                  finish_tool: Optional[int] = None, side: str = "od") -> dict:
    """Q2 journal: finished Ø and two Z limits (mm). Adds a span feature, a
    local stock declaration when ``stock_d`` is given, and Turn (rough +
    finish) on that span. Returns the created ids."""
    feat = Feature(new_id("feat"), "span", name=f"{'Ø' if side == 'od' else 'Bore Ø'}{d:g}",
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


def new_job(units: str = "mm", name: str = "Untitled") -> Job:
    return Job(name=name, units=Units.parse(units))
