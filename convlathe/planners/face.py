"""Facing (T01): radial passes toward the centre (solid) or the bore (tube).

Params (mm): ``z`` finished face, ``d_outer``, ``d_inner`` (0 = solid),
``doc`` axial step, ``feed``, ``rpm``, ``finish_leave`` (last pass depth;
0 = no separate finish pass), optional ``z_stock`` (front of the stock when
no material section is known). A ``face`` feature may supply z/d_outer/d_inner.

Passes cut from outside the stock toward the axis at the nose-centre height
``z_pass + nr``; after each pass the tool pulls off +Z by the axial clearance
and returns outside the stock with a rapid, then steps to the next depth.
A tube face stops ``nr`` inside the bore so the corner is cleared and the
opening is left intact.
"""

from __future__ import annotations

from ..plan.moves import OpResult, Purpose
from ._common import (Frame, MoveBuilder, clearances, depth_schedule, finish_result, info, p,
                      pf, refuse, spindle_for, tool_for, warn)
from .base import Planner, register


@register("face", "Face")
class Face(Planner):

    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id, spindle=spindle_for(op, ctx))
        tool = tool_for(op, ctx)
        if tool is None:
            res.findings.append(refuse(op, "NO_TOOL", "Facing needs a tool."))
            return res
        if tool.internal:
            res.findings.append(refuse(op, "TOOL_SIDE", f"T{tool.number} is an internal tool; face with an OD tool."))
            return res
        res.tool_number = tool.number
        feat = next((ctx.job.feature(f) for f in op.feature_ids if ctx.job.feature(f)), None)
        fp = feat.params if feat is not None and feat.kind == "face" else {}
        z = p(op, "z", fp.get("z"))
        if z is None:
            res.findings.append(refuse(op, "NO_GEOMETRY", "Facing needs a finished face Z."))
            return res
        z = float(z)
        nr = max(float(tool.nose_radius or 0.0), 0.0)
        clr_r, clr_a = clearances(op, ctx)
        feed = pf(op, "feed", 0.15)
        doc = pf(op, "doc", 1.0)
        fin = pf(op, "finish_leave", 0.0)
        sec = ctx.material

        d_outer = p(op, "d_outer", fp.get("d_outer"))
        d_inner = float(p(op, "d_inner", fp.get("d_inner", 0.0)) or 0.0)
        z_stock, src = p(op, "z_stock"), "operation z_stock"
        if sec is not None:
            zf = sec.z_front() if hasattr(sec, "z_front") else None
            if zf is not None:
                z_stock, src = zf, "material section"
            if d_outer is None:
                ext = [sec.radial_extent(zz, "od") for zz in (z + 0.05, z + 0.5)]
                ext = [e for e in ext if e is not None]
                if ext:
                    d_outer = 2 * max(ext)
        blank = ctx.job.setup.blank or {}
        if z_stock is None and blank.get("z_front") is not None:
            z_stock, src = blank["z_front"], "setup blank"
        if d_outer is None:
            d_outer = blank.get("d_outer") or p(op, "stock_d")
        if d_outer is None:
            res.findings.append(refuse(op, "STOCK_UNKNOWN", "Facing needs an outer diameter "
                                       "(d_outer, a face feature, a blank or a material section)."))
            return res
        if z_stock is None:
            z_stock, src = z + fin, "assumed: one pass at the finished face"
            res.findings.append(info(op, "STOCK_ASSUMED", "Stock front is unknown: facing a single pass at Z. "
                                     "Set z_stock or declare a blank to rough the face."))
        res.stats["stock_source"] = src
        z_stock = float(z_stock)
        r_out = float(d_outer) / 2.0 + nr + clr_r
        r_end = max(0.0, d_inner / 2.0 - nr) if d_inner > 0 else 0.0
        if d_inner <= 0 and nr > 0:
            pass  # centre reached by the nose centre at r = 0 (never below the axis)

        rough_total = max(0.0, z_stock - (z + fin))
        depths, notes = depth_schedule(rough_total, doc, p(op, "depth_mode", "equal"), pf(op, "min_doc", 0.0))
        for n in notes:
            res.findings.append(info(op, "DEPTH_SCHEDULE", n))
        levels, zc = [], z_stock
        for d in depths:
            zc -= d
            levels.append(zc)
        if fin > 1e-9 or not levels or abs(levels[-1] - z) > 1e-9:
            levels.append(z)
        if z_stock < z - 1e-9:
            res.findings.append(warn(op, "FACE_ABOVE_STOCK", f"Finished face Z{z:.3f} is in front of the "
                                     f"stock (Z{z_stock:.3f}); the pass cuts air."))

        fr = Frame(1, 1)  # plain (z, r)
        mb = MoveBuilder(fr, op.id, "computer")
        z_air = max(z_stock, z) + nr + clr_a
        mb.rapid(z_air, r_out, Purpose.APPROACH)
        for i, zl in enumerate(levels):
            mb.new_pass()
            zc = zl + nr
            mb.rapid(zc, r_out, Purpose.LINK if i else Purpose.ENTRY)
            mb.feed(zc, r_end, feed, Purpose.CUT)
            mb.feed(zc + clr_a, r_end, feed, Purpose.EXIT)
            mb.rapid(zc + clr_a, r_out, Purpose.LINK if i < len(levels) - 1 else Purpose.EXIT)
        res.stats.update({"levels": [round(v, 4) for v in levels], "r_end": r_end,
                          "solid": d_inner <= 0})
        return finish_result(res, mb)
