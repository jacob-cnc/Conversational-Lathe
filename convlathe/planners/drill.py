"""Drilling on the axis (H01, H02).

Params (mm): ``diameter`` (default the tool's), ``z_start`` (surface to
drill from, default 0), ``depth`` (positive, measured to the drill point
unless ``depth_to`` is "full", which adds the point length so the full
diameter reaches the depth), ``peck`` (0 = no peck), ``retract`` full |
chip_break, ``chip_break`` (mm back-off, default 0.254 = the native
0.010 in), ``peck_from`` r | face, ``feed``, ``rpm``, ``native`` (default: use
G81/G83/G73 when that cycle is qualified on the profile and can express the
request; W1-Q7).

The plan always carries the explicit motion. With ``native`` the explicit
pecks become the ``expand`` of a single ``CYCLE`` move whose ``cycle`` holds
the words the post emits, so replay can compare the two (P1 rule: a native
cycle is only used when it is equivalent to the expected motion).
The drill reference point is the tip on the axis (r = 0).
"""

from __future__ import annotations

import math

from ..plan.moves import Move, MoveKind, OpResult, Purpose
from ._common import Frame, MoveBuilder, clearances, finish_result, info, p, pf, refuse, spindle_for, tool_for, warn, REQUEST_LABEL, cycle_request
from .base import Planner, register


NATIVE_RAPID_DELTA_MM = 0.254     # G83_RAPID_DELTA 0.010 in (interp_internal.hh)


def native_expansion(exp, g, z_r, z_bot, peck, feed):
    """Motion of LinuxCNC 2.9.10 G81/G83/G73 in G99, as interp_cycles.cc."""
    if g != "G81":
        cur = z_r - peck
        while cur > z_bot + 1e-9:
            exp.feed(cur, 0.0, feed, Purpose.CUT)
            if g == "G83":
                exp.rapid(z_r, 0.0, Purpose.LINK)
            exp.rapid(cur + NATIVE_RAPID_DELTA_MM, 0.0, Purpose.LINK)
            cur -= peck
    exp.feed(z_bot, 0.0, feed, Purpose.CUT)
    exp.rapid(z_r, 0.0, Purpose.EXIT)


def explicit_expansion(exp, g, z0, z_r, z_bot, peck, feed, cb):
    """Explicit pecks counted from the material face with a chosen back-off."""
    if g == "G81":
        exp.feed(z_bot, 0.0, feed, Purpose.CUT)
    else:
        cur = z0
        while cur > z_bot + 1e-9:
            nxt = max(z_bot, cur - peck)
            exp.feed(nxt, 0.0, feed, Purpose.CUT)
            if nxt <= z_bot + 1e-9:
                break
            if g == "G83":
                exp.rapid(z_r, 0.0, Purpose.LINK)
                exp.rapid(nxt + cb, 0.0, Purpose.LINK)   # re-enter just short of the last depth
                exp.feed(nxt, 0.0, feed, Purpose.ENTRY)
            else:
                exp.rapid(nxt + cb, 0.0, Purpose.LINK)
            cur = nxt
    exp.rapid(z_r, 0.0, Purpose.EXIT)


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
        cb = pf(op, "chip_break", NATIVE_RAPID_DELTA_MM)
        feed = pf(op, "feed", 0.08)
        _, clr_a = clearances(op, ctx)
        z_r = z0 + clr_a                        # R plane
        if tool.reach and depth > float(tool.reach):
            res.findings.append(refuse(op, "REACH", f"Depth {depth:.2f} exceeds the drill reach "
                                       f"{float(tool.reach):.2f}.", location=(z_bot, 0.0)))
            return res

        mb = MoveBuilder(Frame(1, 1), op.id, "off")
        mb.rapid(z_r, 0.0, Purpose.APPROACH)
        if peck <= 1e-9:
            g = "G81"
        else:
            g = "G83" if mode == "full" else "G73"
        cap = g.lower()

        # W1-Q7: each cycle is qualified on its own; the native expansion
        # mirrors LinuxCNC 2.9.10 interp_cycles.cc (pecks counted from R,
        # 0.010 in rapid delta) and anything the cycle cannot express falls
        # back to explicit moves.
        native = cycle_request(p(op, "native"))
        request = native
        can = hasattr(ctx.profile, "can") and ctx.profile.can(cap)
        cb_given = (op.params or {}).get("chip_break") is not None
        differs = []
        if g != "G81" and cb_given and abs(cb - NATIVE_RAPID_DELTA_MM) > 1e-6:
            differs.append(f"back-off {cb:.3f} mm (native {NATIVE_RAPID_DELTA_MM:.3f} mm)")
        if g != "G81" and str(p(op, "peck_from", "r")).lower() == "face" and abs(z_r - z0) > 1e-9:
            differs.append("pecks counted from the face (native counts from R)")
        # TC-4: only evidence for this exact combination counts
        span = z_r - z_bot
        pk = "none" if g == "G81" else ("exact" if abs(span / peck - round(span / peck)) < 1e-6 else "uneven")
        combo = {"units": getattr(ctx.job.units, "value", str(ctx.job.units)),
                 "diameter_mode": bool(getattr(ctx.profile, "diameter_mode", True)), "peck": pk}
        res.stats["qual_combo"] = dict(combo)     # the combination evidence must cover
        if native is None:
            # automatic selection promotes only a qualified cycle
            auto_ok = ctx.profile.qualified(cap, combo) if hasattr(ctx.profile, "qualified") else can
            native = auto_ok and not differs
        elif native and differs:
            res.findings.append(info(op, "NATIVE_DIFFERS", f"{g} cannot express the requested "
                                     + "; ".join(differs) + "; explicit moves are used."))
            native = False
        if native and not can:
            res.findings.append(warn(op, "NATIVE_UNAVAILABLE", f"Native {g} is not available on this "
                                     "profile; explicit moves are used."))
            native = False

        exp = MoveBuilder(Frame(1, 1), op.id, "off")
        exp.pos = (z_r, 0.0)
        exp.new_pass()
        if native:
            native_expansion(exp, g, z_r, z_bot, peck, feed)
        else:
            explicit_expansion(exp, g, z0, z_r, z_bot, peck, feed, cb)

        if native:
            words = {"g": g, "z": z_bot, "r": z_r, "f": feed}
            if g != "G81":
                words["q"] = peck
            mb.new_pass()
            mb.moves.append(Move(MoveKind.CYCLE, (z_r, 0.0), Purpose.CUT, feed=feed, op_id=op.id,
                                 pass_id=mb.pass_id, comp="off", cycle=words, expand=exp.moves))
            mb.pos = (z_r, 0.0)            # G99: the cycle returns to R
        else:
            mb.moves.extend(exp.moves)
            mb.n_pass = exp.n_pass
            mb.pos = exp.pos
        point_depth = z0 - z_bot
        res.findings.append(info(op, "DRILL_DEPTHS", f"Point depth {point_depth:.3f} mm, full-diameter "
                                 f"depth {max(0.0, point_depth - tip_len):.3f} mm "
                                 f"(Ø{dia:.3f}, {pa:.0f}° point)."))
        kind = {"G81": "drill", "G83": "full retract", "G73": "chip break"}[g]
        if native:
            code, why = g, kind
        else:
            code = "explicit moves"
            why = ("explicit requested" if request is False else
                   "cannot express " + "; ".join(differs) if differs else
                   f"{g} not available" if not can else f"{g} not qualified")
            why = f"{g} pattern ({kind}) · {why}"
        res.stats["cycle_result"] = {"request": REQUEST_LABEL[request], "code": code, "reason": why}
        res.stats.update({"tip_length": round(tip_len, 4), "z_bottom": z_bot, "native": bool(native),
                          "cycle": g, "pecks": sum(1 for m in exp.moves if m.purpose is Purpose.CUT)})
        return finish_result(res, mb)
