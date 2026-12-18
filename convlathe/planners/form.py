"""Form-tool plunge (matrix T13).

A form tool carries its confirmed cutting shape in ``tool.profile``: a list
of (dz, dr) points relative to the reference nose centre, with dr >= 0
measured away from the work. The operation plunges radially at ``z`` to
``d_floor`` (the diameter the reference point reaches), with optional pecks,
dwell at the bottom and a straight retract. The material model sees the
reference nose only; the shape is reported as an unchecked envelope until
the section supports arbitrary cutter outlines.

Params: ``z``, ``d_floor``, ``d_start`` (else stock), ``feed``, ``peck``,
``dwell`` (s), ``rpm``. OD only.
"""

from __future__ import annotations

from ..plan.moves import Move, MoveKind, OpResult, Purpose
from ._common import clearances, info, pf, refuse, spindle_for, tool_for
from .base import Planner, register


@register("form", "Form plunge")
class FormPlunge(Planner):
    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id, spindle=spindle_for(op, ctx))
        tool = tool_for(op, ctx)
        if tool is None or tool.kind not in ("form", "custom"):
            res.findings.append(refuse(op, "NO_TOOL", "A form plunge needs a form tool."))
            return res
        res.tool_number = tool.number
        if not tool.profile:
            res.findings.append(refuse(op, "FORM_UNCONFIRMED", f"T{tool.number} has no confirmed cutting profile.",
                                       actions=["enter the form profile on the tool"]))
            return res
        if tool.internal:
            res.findings.append(refuse(op, "UNSUPPORTED", "Internal form plunging is not supported."))
            return res
        try:
            z = float(op.params["z"])
            r_floor = float(op.params["d_floor"]) / 2.0
        except (KeyError, ValueError):
            res.findings.append(refuse(op, "NO_GEOMETRY", "Form plunge needs z and d_floor."))
            return res
        nr = float(tool.nose_radius or 0.0)
        r_top = None
        if op.params.get("d_start"):
            r_top = float(op.params["d_start"]) / 2.0
        elif ctx.material is not None:
            dzs = [p[0] for p in tool.profile] + [0.0]
            vals = [ctx.material.radial_extent(z + dz, "od") for dz in
                    [min(dzs) + i * 0.25 for i in range(int((max(dzs) - min(dzs)) / 0.25) + 1)]]
            vals = [v for v in vals if v is not None]
            r_top = max(vals) if vals else None
        if r_top is None:
            res.findings.append(refuse(op, "STOCK_UNKNOWN", "Stock over the form is unknown (d_start or stock)."))
            return res
        from .capacity import check_penetration
        if not check_penetration(op, tool, res, r_top - r_floor, "radial", "Form plunge",
                                 location=(float(op.params["z"]), r_floor)):
            return res
        clr_r, _ = clearances(op, ctx)
        feed = pf(op, "feed", 0.03)
        peck = pf(op, "peck", 0.0)
        r_start = r_top + clr_r + nr
        r_end = r_floor + nr
        mv = []
        mv.append(Move(MoveKind.RAPID, (z, r_start), Purpose.APPROACH, removes=False, op_id=op.id, pass_id=1))
        cur = r_start
        while cur > r_end + 1e-9:
            nxt = max(r_end, cur - peck) if peck > 0 else r_end
            mv.append(Move(MoveKind.FEED, (z, nxt), Purpose.CUT, feed=feed, op_id=op.id, pass_id=1))
            if nxt > r_end + 1e-9:
                mv.append(Move(MoveKind.RAPID, (z, nxt + 0.2), Purpose.LINK, removes=False, op_id=op.id, pass_id=1))
            cur = nxt
        if pf(op, "dwell", 0.0) > 0:
            mv.append(Move(MoveKind.DWELL, None, Purpose.EVENT, op_id=op.id,
                           event={"type": "dwell", "seconds": pf(op, "dwell", 0.0)}))
        mv.append(Move(MoveKind.RAPID, (z, r_start), Purpose.EXIT, removes=False, op_id=op.id, pass_id=1))
        res.moves, res.start, res.end = mv, mv[0].end, mv[-1].end
        res.findings.append(info(op, "FORM_ENVELOPE_UNCHECKED",
                                 f"T{tool.number}'s form outline is not swept by the material checks; "
                                 "only its reference nose is.", ))
        res.stats.update({"z": z, "depth": r_top - r_floor, "side": "od"})
        return res
