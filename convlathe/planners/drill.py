"""Drilling on the axis (H01, H02).

Params (mm): ``diameter`` (default the tool's), ``z_start`` (surface to
drill from, default 0), ``depth`` (positive, measured to the drill point
unless ``depth_to`` is "full", which adds the point length so the full
diameter reaches the depth), ``peck`` (0 = no peck), ``retract`` full |
chip_break, ``chip_break`` (mm back-off, default 0.25), ``feed``, ``rpm``,
``native`` (default: use G83/G73/G81 when the profile has it).

The plan always carries the explicit motion. With ``native`` the explicit
pecks become the ``expand`` of a single ``CYCLE`` move whose ``cycle`` holds
the words the post emits, so replay can compare the two (P1 rule: a native
cycle is only used when it is equivalent to the expected motion).
The drill reference point is the tip on the axis (r = 0).
"""

from __future__ import annotations

import math

from ..plan.moves import Move, MoveKind, OpResult, Purpose
from ._common import Frame, MoveBuilder, clearances, finish_result, info, p, pf, refuse, spindle_for, tool_for, warn
from .base import Planner, register


@register("drill", "Drill")
class Drill(Planner):

    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id, spindle=spindle_for(op, ctx))
        tool = tool_for(op, ctx)
        if tool is None:
            res.findings.append(refuse(op, "NO_TOOL", "Drilling needs a tool."))
            return res
        res.tool_number = tool.number
        if tool.kind != "drill":
            res.findings.append(warn(op, "TOOL_KIND", f"T{tool.number} is a {tool.kind}, not a drill."))
        dia = p(op, "diameter", tool.diameter)
        if not dia:
            res.findings.append(refuse(op, "NO_DIAMETER", "Drill diameter is unknown."))
            return res
        dia = float(dia)
        if tool.diameter and abs(float(tool.diameter) - dia) > 1e-6:
            res.findings.append(warn(op, "DIAMETER_MISMATCH", f"Operation asks Ø{dia:.3f} but "
                                     f"T{tool.number} is Ø{float(tool.diameter):.3f}."))
        pa = float(tool.point_angle or p(op, "point_angle", 118.0))
        tip_len = (dia / 2.0) / math.tan(math.radians(pa) / 2.0)
        z0 = pf(op, "z_start", 0.0)
        depth = pf(op, "depth", 0.0)
        if depth <= 0:
            res.findings.append(refuse(op, "NO_DEPTH", "Drill depth must be positive."))
            return res
        if str(p(op, "depth_to", "point")) == "full":
            depth += tip_len
        z_bot = z0 - depth
        peck = pf(op, "peck", 0.0)
        mode = str(p(op, "retract", "full")).lower()
        cb = pf(op, "chip_break", 0.25)
        feed = pf(op, "feed", 0.08)
        _, clr_a = clearances(op, ctx)
        z_r = z0 + clr_a                        # R plane
        if tool.reach and depth > float(tool.reach):
            res.findings.append(refuse(op, "REACH", f"Depth {depth:.2f} exceeds the drill reach "
                                       f"{float(tool.reach):.2f}.", location=(z_bot, 0.0)))
            return res

        mb = MoveBuilder(Frame(1, 1), op.id, "off")
        mb.rapid(z_r, 0.0, Purpose.APPROACH)
        exp = MoveBuilder(Frame(1, 1), op.id, "off")
        exp.pos = (z_r, 0.0)
        exp.new_pass()
        if peck <= 1e-9:
            exp.feed(z_bot, 0.0, feed, Purpose.CUT)
            g = "G81"
        else:
            cur = z0
            g = "G83" if mode == "full" else "G73"
            while cur > z_bot + 1e-9:
                nxt = max(z_bot, cur - peck)
                exp.feed(nxt, 0.0, feed, Purpose.CUT)
                if nxt <= z_bot + 1e-9:
                    break
                if mode == "full":
                    exp.rapid(z_r, 0.0, Purpose.LINK)
                    exp.rapid(nxt + cb, 0.0, Purpose.LINK)   # re-enter just short of the last depth
                    exp.feed(nxt, 0.0, feed, Purpose.ENTRY)
                else:
                    exp.rapid(nxt + cb, 0.0, Purpose.LINK)
                cur = nxt
        exp.rapid(z_r, 0.0, Purpose.EXIT)

        native = p(op, "native")
        can = hasattr(ctx.profile, "can") and ctx.profile.can("g83")
        if native is None:
            native = can
        if native and not can:
            res.findings.append(warn(op, "NATIVE_UNAVAILABLE", "Native drilling cycle not available on this "
                                     "profile; explicit moves are used."))
            native = False
        if native:
            words = {"g": g, "z": z_bot, "r": z_r, "f": feed}
            if g != "G81":
                words["q"] = peck
            mb.new_pass()
            mb.moves.append(Move(MoveKind.CYCLE, (z_r, 0.0), Purpose.CUT, feed=feed, op_id=op.id,
                                 pass_id=mb.pass_id, comp="off", cycle=words, expand=exp.moves))
            mb.pos = (z_r, 0.0)
            if g == "G73":
                res.findings.append(info(op, "G73_BACKOFF", "G73 chip-break back-off is set by the "
                                         "controller, not by this plan; the expected motion assumes "
                                         f"{cb:.2f} mm."))
        else:
            mb.moves.extend(exp.moves)
            mb.n_pass = exp.n_pass
            mb.pos = exp.pos
        res.stats.update({"tip_length": round(tip_len, 4), "z_bottom": z_bot, "native": bool(native),
                          "cycle": g, "pecks": sum(1 for m in exp.moves if m.purpose is Purpose.CUT)})
        return finish_result(res, mb)
