"""Quick-entry helpers (no Qt). The journal itself is created by the
headless ``convlathe.api.quick_journal`` so CLI and desktop make the same
records; this module only validates entry and picks defaults."""

from __future__ import annotations

from typing import Optional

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


DEFAULT_PARAMS = {
    "rough_turn": {"side": "od", "direction": "z", "doc": 1.0, "depth_mode": "equal", "min_doc": 0.2,
                   "leave_radial": 0.2, "leave_axial": 0.1, "feed": 0.2, "rpm": 800},
    "finish": {"side": "od", "passes": 1, "leave": 0.0, "feed": 0.08, "rpm": 1200, "comp": "computer"},
    "event": {"event": "stop", "text": ""},
    "quick_moves": {"moves": []},
}


def new_operation(job: Job, type_name: str, feature_ids=None, tool_id=None) -> Operation:
    from .schema import OP_LABELS, OP_TOOL_KIND
    if tool_id is None and type_name in OP_TOOL_KIND:
        t = next((t for t in job.tools if t.kind == OP_TOOL_KIND[type_name]), None)
        tool_id = t.id if t else None
    op = Operation(id=new_id("op"), type=type_name, name=OP_LABELS.get(type_name, type_name),
                   tool_id=tool_id, feature_ids=list(feature_ids or []),
                   params=dict(DEFAULT_PARAMS.get(type_name, {})))
    job.operations.append(op)
    return op
