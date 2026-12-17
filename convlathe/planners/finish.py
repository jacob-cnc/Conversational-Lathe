"""Finish and semi-finish along a feature chain (T12).

Params: ``side`` od/id (default: the feature's side), ``passes`` (>= 1),
``leave`` final stock left after the last pass (normally 0), ``allowance``
the stock the finish receives (spreads multiple passes; 0 = spring passes at
the same offset), ``feed``, ``rpm``, ``comp`` auto/computer/control/off
(auto = control only when qualified on the profile, else computer),
``lead_in`` / ``lead_out`` (mm, along the chain tangent).

The chain is offset by nose radius + leave with ``offset_chain``, so moves
are always nose-centre positions (contract). ``comp`` only tags the moves:

* ``computer``: the post emits the imaginary tip of this nose-centre path.
* ``control``: the post emits the reference profile with G41/G42 and the
  lead moves as the compensation entry/exit.
* ``off``: no compensation at all. The nose centre is placed so the
  imaginary tip traces the programmed profile; tapers and arcs then carry
  the usual nose-radius error, reported as an INFO finding.
"""

from __future__ import annotations

from ..geometry.entities import Arc, Chain, Line, add, dot, left, mul, sub
from ..geometry.features import feature_chain
from ..geometry.offset import offset_chain
from ..plan.moves import Move, MoveKind, OpResult, Purpose
from ._common import (clearances, defaults, finish_result, info, p, pf, refuse, spindle_for,
                      tool_for, warn, MoveBuilder, Frame)
from .base import Planner, register


@register("finish", "Finish")
class Finish(Planner):

    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id, spindle=spindle_for(op, ctx))
        tool = tool_for(op, ctx)
        if tool is None:
            res.findings.append(refuse(op, "NO_TOOL", "Finishing needs a tool."))
            return res
        res.tool_number = tool.number
        feats = [ctx.job.feature(f) for f in op.feature_ids]
        feats = [f for f in feats if f is not None]
        if not feats:
            res.findings.append(refuse(op, "NO_GEOMETRY", "Finishing needs a profile feature."))
            return res
        side = str(p(op, "side", feats[0].side if feats[0].side in ("od", "id") else "od")).lower()
        air = 1.0 if side == "od" else -1.0          # direction of air in r
        nr = max(float(tool.nose_radius or 0.0), 0.0)
        npass = max(1, int(pf(op, "passes", 1)))
        leave = pf(op, "leave", 0.0)
        allow = pf(op, "allowance", 0.0)
        feed = pf(op, "feed", 0.1)
        comp = str(p(op, "comp", defaults(ctx).get("comp_finish", "auto"))).lower()
        if comp == "auto":
            # L-W3.1: automatic selection may choose a qualified strategy
            # before validation; an explicit Control request is never switched
            prof = ctx.profile
            comp = "control" if (hasattr(prof, "qualified") and prof.qualified("control_comp")) else "computer"
            res.findings.append(info(op, "COMP_AUTO", f"Automatic compensation: {comp}"
                                     + ("" if comp == "control" else
                                        " (controller compensation is not yet qualified on this machine)")
                                     + "."))
        if comp not in ("computer", "control", "off"):
            res.findings.append(warn(op, "COMP", f"Unknown comp {comp!r}; using computer."))
            comp = "computer"
        if comp == "control" and hasattr(ctx.profile, "can") and not ctx.profile.can("control_comp"):
            res.findings.append(refuse(op, "COMP_UNAVAILABLE", "Controller compensation was requested but "
                                       "this machine profile has none. Choose Computer or Automatic "
                                       "compensation."))
            return res
        lead_in = pf(op, "lead_in", 1.0)
        lead_out = pf(op, "lead_out", 1.0)
        clr_r, clr_a = clearances(op, ctx)
        if side == "id" and not tool.internal:
            res.findings.append(warn(op, "TOOL_SIDE", f"T{tool.number} is not an internal tool."))
        if side == "od" and tool.internal:
            res.findings.append(refuse(op, "TOOL_SIDE", f"T{tool.number} is internal; it cannot finish an OD."))
            return res

        # one chain, front to back, travel in the tool's cutting direction
        segs = []
        for f in feats:
            br = feature_chain(f)
            for pr in br.problems:
                res.findings.append(warn(op, "GEOMETRY", pr, feature_id=f.id))
            segs.extend(br.chain.segs)
        if not segs:
            res.findings.append(refuse(op, "NO_GEOMETRY", "The feature has no section chain."))
            return res
        chain = Chain(segs)
        if chain.start[0] < chain.end[0]:
            chain = chain.reversed()                 # front (+Z) first
        if tool.hand == "left":
            chain = chain.reversed()                 # a left-hand tool cuts toward +Z

        offsets = []
        for k in range(npass):
            extra = allow * (npass - 1 - k) / npass if allow > 0 else 0.0
            offsets.append(leave + extra)

        paths = []
        for off in offsets:
            path, problems = self._nose_path(chain, nr, off, air, comp, tool)
            for pr in problems:
                code = "OFFSET_SELF_INTERSECTS" if "self-intersects" in pr else "OFFSET"
                sev = refuse if code == "OFFSET_SELF_INTERSECTS" else warn
                res.findings.append(sev(op, code, pr, actions=["use a smaller nose radius",
                                                               "split the profile", "add a groove operation"]))
            if not len(path):
                res.findings.append(refuse(op, "OFFSET", "The finish path collapsed."))
                return res
            paths.append(path)
        if any(f.severity.value == "refuse" for f in res.findings):
            return res
        if comp == "off":
            res.findings.append(info(op, "COMP_OFF", f"Compensation off: tapers and arcs are off by up to "
                                     f"{nr * 0.415:.3f} mm normal to the profile (nose radius {nr:.3f})."))

        # heights for retract: above the path and any known material
        mb = MoveBuilder(Frame(1, 1), op.id, comp)
        r_all = [q[1] for pth in paths for q in pth.polyline(0.05)]
        z_all = [q[0] for pth in paths for q in pth.polyline(0.05)]
        if side == "od":
            r_safe = max(r_all) + clr_r
            if ctx.material is not None:
                ext = [ctx.material.radial_extent(z, "od") for z in _range(min(z_all), max(z_all), 0.5)]
                ext = [e for e in ext if e is not None]
                if ext:
                    r_safe = max(r_safe, max(ext) + nr + clr_r)
        else:
            r_safe = max(0.0, min(r_all) - clr_r)
            if ctx.material is not None:
                ext = [ctx.material.radial_extent(z, "id") for z in _range(min(z_all), max(z_all), 0.5)]
                ext = [e for e in ext if e is not None]
                if ext:
                    r_safe = max(0.0, min(r_safe, min(ext) - nr - clr_r))
        z_out = max(z_all) + clr_a if tool.hand != "left" else min(z_all) - clr_a

        for k, path in enumerate(paths):
            mb.new_pass()
            t0 = path.segs[0].tangent_at_start()
            t1 = path.segs[-1].tangent_at_end()
            p_in = add(path.start, mul(t0, -lead_in))
            p_out = add(path.end, mul(t1, lead_out))
            if side == "od":                      # never lead past the axis
                p_in = (p_in[0], max(p_in[1], 0.0))
                p_out = (p_out[0], max(p_out[1], 0.0))
            sgn = 1.0 if side == "od" else -1.0
            # A path that starts by climbing a face (moving away from the part
            # radially) is approached along Z from the front, not by dropping
            # down the face it is about to cut; that would also reverse the
            # direction inside a controller-compensated span.
            axial = sgn * t0[1] > 0.5
            pur = Purpose.LINK if k else Purpose.APPROACH
            if k == 0:
                mb.rapid(z_out, r_safe, Purpose.APPROACH)
            if axial:
                mb.rapid(z_out, r_safe, pur)
                mb.rapid(z_out, p_in[1], pur)
                mb.rapid(p_in[0], p_in[1], pur)
            else:
                mb.rapid(p_in[0], r_safe, pur)
                mb.rapid(p_in[0], p_in[1], pur)
            mb.feed(path.start[0], path.start[1], feed, Purpose.ENTRY)
            for s in path.segs:
                if isinstance(s, Arc):
                    mb.moves.append(Move(MoveKind.ARC_CCW if s.ccw else MoveKind.ARC_CW, s.end, Purpose.CUT,
                                         feed=feed, center=s.center, op_id=op.id, pass_id=mb.pass_id,
                                         comp=comp))
                    mb.pos = s.end
                else:
                    mb.feed(s.end[0], s.end[1], feed, Purpose.CUT)
            mb.feed(p_out[0], p_out[1], feed, Purpose.EXIT)
            mb.rapid(p_out[0], r_safe, Purpose.EXIT if k == len(paths) - 1 else Purpose.LINK)
        mb.pass_id = None
        mb.rapid(z_out, r_safe, Purpose.EXIT)
        if comp == "control":
            # Rapids around a pass stay uncompensated, so each controller-comp
            # span is exactly: lead-in feed (G41/G42), profile, lead-out feed;
            # G40 lands on the retract rapid.
            for m in mb.moves:
                if m.kind is MoveKind.RAPID:
                    m.comp = "computer"
        res.stats.update({"offsets": offsets, "comp": comp, "side": side, "r_safe": r_safe})
        return finish_result(res, mb)

    @staticmethod
    def _nose_path(chain, nr, leave, air, comp, tool):
        if comp == "off":
            # imaginary tip on the (left-over) profile: centre = tip - nr * tip_dir
            tz, tr = tool.tip_dir()
            shifted, problems = (offset_chain(chain, _side_sign(chain, air) * leave)
                                 if leave > 0 else (chain, []))
            return shifted.translated((-nr * tz, -nr * tr)), problems
        return offset_chain(chain, _side_sign(chain, air) * (nr + leave))


def _side_sign(chain, air) -> float:
    """+1 when air (the tool side) is to the left of travel."""
    for s in chain.segs:
        t = s.tangent_at_start()
        v = dot(left(t), (0.0, air))
        if abs(v) > 1e-6:
            return 1.0 if v > 0 else -1.0
    return 1.0


def _range(a, b, step):
    out, x = [], a
    while x <= b + 1e-9:
        out.append(x)
        x += step
    return out or [a]
