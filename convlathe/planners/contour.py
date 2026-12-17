"""Contour-parallel roughing (matrix T07, Q11A).

Passes follow the nose-centre envelope of the finished OD profile at
``leave + nose radius + k * doc`` (a disk dilation of the profile height
field, so large offsets never self-intersect: a recess narrower than the
offset simply bridges), outermost first, each clipped to the incoming
material. Air gaps are crossed by rapids at a safe radius. Whatever the
nose cannot reach is left for the residual check. ID contour roughing is reported as unsupported rather than
returning an empty success (T07 acceptance).

Params: ``doc`` (radial, per offset), ``leave`` (uniform), ``feed``,
``rpm``, ``max_passes`` (default 30).
"""

from __future__ import annotations

from typing import List, Tuple

from ..geometry.entities import Chain
from ..geometry.features import feature_chain
from ..plan.moves import OpResult, Purpose
from ._common import (NEG, Frame, HeightField, MoveBuilder, clearances, finish_result, info, pf,
                      profile_u, refuse, simplify, spindle_for, stock_u_fn, tool_for, warn)
from .base import Planner, register


@register("rough_contour", "Rough contour-parallel")
class RoughContour(Planner):
    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id, spindle=spindle_for(op, ctx))
        tool = tool_for(op, ctx)
        if tool is None:
            res.findings.append(refuse(op, "NO_TOOL", "Contour roughing needs a tool."))
            return res
        res.tool_number = tool.number
        feats = [ctx.job.feature(f) for f in op.feature_ids if ctx.job.feature(f)]
        side = str(op.params.get("side") or (feats[0].side if feats else "od")).lower()
        if side != "od" or tool.internal:
            res.findings.append(refuse(op, "UNSUPPORTED", "Contour-parallel roughing is OD only in this build; "
                                       "use Z or X layer roughing for bores.", actions=["use rough_turn"]))
            return res
        segs = []
        for f in feats:
            segs += feature_chain(f).chain.segs
        if not segs:
            res.findings.append(refuse(op, "NO_GEOMETRY", "Contour roughing needs a profile feature."))
            return res
        chain = Chain(segs)
        if chain.start[0] < chain.end[0]:
            chain = chain.reversed()                 # front first, travel toward -Z
        nr = float(tool.nose_radius or 0.0)
        doc = pf(op, "doc", 1.0)
        leave = pf(op, "leave", 0.2)
        feed = pf(op, "feed", 0.2)
        clr_r, clr_a = clearances(op, ctx)
        fr = Frame(1, 1)
        top, src, f = stock_u_fn(op, ctx, fr, "od", chain.start[0])
        if f is not None:
            res.findings.append(f)
            return res
        res.stats["stock_source"] = src
        zs = [q[0] for q in chain.polyline(0.1)]
        z_lo, z_hi = min(zs), max(zs)
        margin = leave + nr + doc * 2 + clr_a
        hf = HeightField(z_lo - margin, z_hi + margin, 0.05)
        surf = profile_u(hf, fr, [chain.polyline(0.01)])
        tops = [top(w) for w in hf.ws]
        floor = []
        for w, sv, tv in zip(hf.ws, surf, tops):
            if sv is not None:
                floor.append(sv)
            elif w < z_lo:
                floor.append(tv)            # behind the profile: protect the material there
            else:
                floor.append(NEG)           # in front of the face: air
        real = [t for t in tops if t > NEG / 2]
        if not real:
            res.findings.append(refuse(op, "STOCK_UNKNOWN", "No incoming material over the profile."))
            return res
        r_safe = max(real) + clr_r + nr
        maxp = int(pf(op, "max_passes", 40))
        envs = []
        for k in range(maxp):
            env = hf.dilate_disk(floor, leave + nr + k * doc)
            envs.append(env)
            if all(e - nr >= t - 1e-6 or e <= NEG / 2 for e, t in zip(env, tops)):
                break
        else:
            res.findings.append(warn(op, "PASS_LIMIT", f"Stopped at {maxp} offsets; stock remains outside."))
        offs = [leave + nr + k * doc for k in range(len(envs))]
        mb = MoveBuilder(fr, op.id, "computer")
        z_out = z_hi + clr_a + nr
        mb.rapid(z_out, r_safe, Purpose.APPROACH)
        for env in reversed(envs):
            runs = hf.runs(lambda i: env[i] > NEG / 2 and env[i] - nr < tops[i] - 1e-6)
            for a, b in sorted(runs, key=lambda ab: -hf.ws[ab[0]]):
                if b - a < 1:
                    continue
                # extend one cell into air at both ends so the approach and the
                # retract rapids stand clear of the material
                hi_i = min(b + 1, hf.n - 1)
                lo_i = max(a - 1, 0)
                idx = [i for i in range(hi_i, lo_i - 1, -1) if env[i] > NEG / 2]
                pts = simplify([(hf.ws[i], env[i]) for i in idx], 0.002)
                mb.new_pass()
                w0, u0 = pts[0]
                w_app = w0 + clr_a + nr
                lane = [tops[i] for i in hf.span(w0 + nr + hf.dw, w_app + nr)]
                if all(t <= u0 - nr - 1e-6 for t in lane):
                    # enter horizontally from in front, through air at pass height
                    mb.rapid(w_app, r_safe, Purpose.LINK)
                    mb.rapid(w_app, u0, Purpose.LINK)
                else:
                    mb.rapid(w0, r_safe, Purpose.LINK)
                    mb.rapid(w0, u0 + clr_r, Purpose.LINK)
                mb.feed(w0, u0, feed, Purpose.ENTRY)
                for w, u in pts[1:]:
                    mb.feed(w, u, feed, Purpose.CUT)
                mb.rapid(mb.pos[0], r_safe, Purpose.EXIT)
        mb.pass_id = None
        mb.rapid(z_out, r_safe, Purpose.EXIT)
        dropped = 0
        res.stats.update({"offsets": offs, "side": side, "dropped": dropped})
        if not any(m.kind.value == "feed" for m in mb.moves):
            res.findings.append(info(op, "NOTHING_TO_CUT", "No offset meets the incoming material."))
        return finish_result(res, mb)
