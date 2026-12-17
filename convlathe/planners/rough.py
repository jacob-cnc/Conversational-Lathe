"""Rough turning, OD and ID, longitudinal (Z) or radial (X) layers.

T02, T03, T04, T06 (operation-capability-matrix.md), roughing.md.

Pipeline (all in the cut frame, see _common):

1. ``floor`` = finished surface + independent axial leave (box dilation in
   w) + radial leave. Outside the selected region the floor is the incoming
   material itself, so material there is protected and air is passable.
2. ``env`` = lowest nose-centre height that keeps the nose disk off the
   floor (disk dilation). Every protected interval (a bead, a shoulder, the
   region limits) is inside ``env``, so no pass or link crosses it.
3. Layers from the incoming material top down to ``env`` with the chosen
   depth schedule. A pass only runs over contiguous w where it is above
   ``env`` and below the material, so a bead splits a layer into separate
   passes joined by links lifted over the remaining material.
4. Optional cleanup pass along ``env`` removes the stair steps, so the
   finish tool sees a uniform leave.
5. Whatever material is left above ``floor`` by more than the nose can
   explain is reported as a residual finding with its location.
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from ..geometry.features import feature_chain
from ..plan.moves import OpResult, Purpose
from ..validation.findings import Finding, Severity
from ._common import (EPS, NEG, Frame, HeightField, MoveBuilder, clearances, depth_schedule,
                      finish_result, info, p, pf, profile_u, refuse, simplify, spindle_for,
                      stock_u_fn, tool_for, warn, defaults)
from .base import Planner, register


@register("rough_turn", "Rough turn")
class RoughTurn(Planner):

    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id, spindle=spindle_for(op, ctx))
        tool = tool_for(op, ctx)
        if tool is None:
            res.findings.append(refuse(op, "NO_TOOL", "Rough turning needs a tool."))
            return res
        res.tool_number = tool.number
        side = str(p(op, "side", "od")).lower()
        direction = str(p(op, "direction", "z")).lower()
        fr = Frame.make(side, tool)
        nr = max(float(tool.nose_radius or 0.0), 0.0)
        nr_eff = max(nr, 0.01)
        doc = pf(op, "doc", 1.0)
        lr = pf(op, "leave_radial", 0.2)
        la = pf(op, "leave_axial", 0.1)
        feed = pf(op, "feed", 0.2)
        mode = p(op, "depth_mode", "equal")
        min_doc = pf(op, "min_doc", 0.0)
        cleanup = bool(p(op, "cleanup", True))
        dw = pf(op, "resolution", 0.05)
        clr_r, clr_a = clearances(op, ctx)
        comp = p(op, "comp", defaults(ctx).get("comp_rough", "computer"))
        if comp not in ("computer", "off"):
            comp = "computer"   # roughing never relies on controller comp

        if side == "id" and not tool.internal:
            res.findings.append(warn(op, "TOOL_SIDE", f"T{tool.number} is not an internal tool but the "
                                     "operation roughs an ID."))
        if side == "od" and tool.internal:
            res.findings.append(refuse(op, "TOOL_SIDE", f"T{tool.number} is an internal tool; it cannot rough an OD."))
            return res

        # ---- geometry ----------------------------------------------------
        pls = []
        for fid in op.feature_ids:
            feat = ctx.job.feature(fid)
            if feat is None:
                res.findings.append(refuse(op, "FEATURE_MISSING", f"Feature {fid} does not exist.", feature_id=fid))
                continue
            br = feature_chain(feat)
            for pr in br.problems:
                res.findings.append(warn(op, "GEOMETRY", pr, feature_id=fid))
            if len(br.chain):
                pls.append(br.chain.polyline(0.002))
        if not pls:
            res.findings.append(refuse(op, "NO_GEOMETRY", "Rough turning needs at least one profile feature."))
            return res
        zs = [q[0] for pl in pls for q in pl]
        z_front = pf(op, "z_front", max(zs))
        z_back = pf(op, "z_back", min(zs))
        if z_front < z_back:
            z_front, z_back = z_back, z_front
        stock_fn, src, f = stock_u_fn(op, ctx, fr, side, z_front)
        res.stats["stock_source"] = src
        if f:
            res.findings.append(f)
            return res

        wa, wb = sorted((fr.to_w(z_front), fr.to_w(z_back)))   # region in w
        margin = nr_eff + la + max(clr_a, 0.5) + 2 * dw
        hf = HeightField(wa - margin, wb + margin, dw)
        mat = [stock_fn(fr.h * w) for w in hf.ws]
        prof = profile_u(hf, fr, pls)
        in_region = [wa - EPS <= w <= wb + EPS for w in hf.ws]

        if side == "id":
            solid = [i for i in range(hf.n) if in_region[i] and mat[i] > -(nr_eff + 1e-3)]
            if solid:
                z = fr.h * hf.ws[solid[0]]
                res.findings.append(refuse(op, "NO_PILOT", "No pilot bore wide enough for the bar at "
                                           f"Z{z:.3f}: drill or bore a pilot first.",
                                           location=(z, 0.0), actions=["add a drill operation", "set stock_d"]))
                return res

        floor_raw = [prof[i] if (in_region[i] and prof[i] is not None) else NEG for i in range(hf.n)]
        floor = hf.dilate_box(floor_raw, la)
        floor = [(v + lr) if v > NEG / 2 else v for v in floor]
        floor = [floor[i] if in_region[i] else mat[i] for i in range(hf.n)]
        pad = 0.005      # covers chord and grid discretization of the envelope
        env = [e + pad if e > NEG / 2 else e for e in hf.dilate_disk(floor, nr_eff)]
        if fr.s < 0:   # a bore bar cannot cross the axis
            env = [max(e, NEG) for e in env]

        top = hf.dilate_disk(mat, nr_eff)
        work = [i for i in range(hf.n) if in_region[i] and top[i] > env[i] + 1e-4]
        if not work:
            res.findings.append(info(op, "NOTHING_TO_CUT", "No material above the finish boundary in the "
                                     "selected region (already at size).", inputs={"src": src}))
            res.stats.update({"passes": 0, "levels": []})
            return res

        mb = MoveBuilder(fr, op.id, comp)
        H0 = max(top[i] for i in range(hf.n) if top[i] > NEG / 2) + clr_r
        if fr.s < 0:
            H0 = min(H0, -0.0)
        w_out = max(hf.ws[i] for i in work) + nr_eff + clr_a
        mb.rapid(w_out, H0, Purpose.APPROACH)

        ctxp = _Pass(hf, mat, env, mb, nr_eff, clr_r, clr_a, feed, fr)
        if direction in ("x", "radial", "face"):
            levels = ctxp.radial(work, doc, mode, min_doc, res)
        else:
            levels = ctxp.longitudinal(work, doc, mode, min_doc, res)
        if cleanup:
            ctxp.cleanup(work)

        # final exit: lift clear and leave the region toward the front
        Hend = ctxp.height(range(hf.n))
        if fr.s < 0:
            Hend = min(Hend, 0.0)
        mb.pass_id = None
        mb.rapid(mb.pos[0], Hend, Purpose.EXIT)
        mb.rapid(w_out, Hend, Purpose.EXIT)

        # ---- residuals ----------------------------------------------------
        self._residuals(op, res, hf, fr, mat, floor, in_region, nr_eff)
        res.stats.update({"levels": [round(x, 4) for x in levels], "direction": direction,
                          "side": side, "doc": doc, "depth_mode": mode,
                          "leave_radial": lr, "leave_axial": la, "cleanup": cleanup})
        return finish_result(res, mb)

    @staticmethod
    def _residuals(op, res, hf, fr, mat, floor, in_region, nr):
        tol = nr + 0.05
        bad = hf.runs(lambda i: in_region[i] and floor[i] > NEG / 2 and mat[i] - floor[i] > tol)
        worst = 0.0
        for a, b in bad:
            if b - a < 2:      # a single grid cell at a region limit is discretization, not stock
                continue
            i = max(range(a, b + 1), key=lambda k: mat[k] - floor[k])
            depth = mat[i] - floor[i]
            worst = max(worst, depth)
            z = fr.h * hf.ws[i]
            res.findings.append(info(
                op, "RESIDUAL_STOCK",
                f"{depth:.3f} mm left above the leave between Z{fr.h * hf.ws[a]:.3f} and "
                f"Z{fr.h * hf.ws[b]:.3f}: the tool cannot reach it in this direction.",
                location=(z, fr.s * mat[i]),
                actions=["assign cleanup with a narrower tool", "add a groove operation", "accept"],
                inputs={"z0": round(hf.ws[a], 3), "z1": round(hf.ws[b], 3), "depth": round(depth, 3)}))
        res.stats["residual_max"] = round(worst, 4)


class _Pass:
    """Pass generation over a height field (cut frame, cut toward -w / -u)."""

    def __init__(self, hf, mat, env, mb, nr, clr_r, clr_a, feed, fr):
        self.hf, self.mat, self.env, self.mb = hf, mat, env, mb
        self.nr, self.clr_r, self.clr_a, self.feed, self.fr = nr, clr_r, clr_a, feed, fr
        # ``mat`` is the physical prediction used to schedule passes (the end
        # edge of a radial pass clears the slab behind it). ``safe`` ignores
        # the end edge, as the section model does, and decides where rapids
        # may go: a rapid is never planned through material either model keeps.
        self.safe = list(mat)
        self.refresh()

    def refresh(self):
        self.top = self.hf.dilate_disk(self.mat, self.nr)
        self.top_safe = self.hf.dilate_disk(self.safe, self.nr)

    def sweep(self, pts, edge_fwd=0.0):
        self.hf.sweep(self.mat, pts, self.nr, edge_fwd=edge_fwd)
        self.hf.sweep(self.safe, pts, self.nr)

    def height(self, idxs) -> float:
        vals = [self.top_safe[i] for i in idxs if self.top_safe[i] > NEG / 2]
        cur = self.mb.pos[1] if self.mb.pos else NEG
        return max(vals + [cur - self.clr_r]) + self.clr_r

    def link_to(self, w, u, purpose=Purpose.LINK, plunge_ok=True):
        """Rapid from the current position to (w, u) lifted over the
        remaining material; if (w, u) itself is inside material, rapid to
        clearance above it and feed down (entry)."""
        mb, hf = self.mb, self.hf
        cw, cu = mb.pos
        H = self.height(hf.span(cw, w))
        if self.fr.s < 0:
            H = min(H, 0.0)
        near = hf.span(w - hf.dw, w + hf.dw)
        clear_at_target = max(self.top_safe[j] for j in near) <= u - 0.02
        if abs(cw - w) > 1e-9:
            if cu < H - 1e-9:
                mb.rapid(cw, H, purpose)
            mb.rapid(w, H, purpose)
        if clear_at_target:
            mb.rapid(w, u, purpose)
        else:
            above = max(self.top_safe[j] for j in hf.span(w - self.nr, w + self.nr)) + self.clr_r
            if self.fr.s < 0:
                above = min(above, 0.0)
            mb.rapid(w, min(above, mb.pos[1]), purpose)
            mb.feed(w, u, self.feed, Purpose.ENTRY)

    # ---- longitudinal (Z) layers --------------------------------------------
    def longitudinal(self, work, doc, mode, min_doc, res) -> List[float]:
        hf, env = self.hf, self.env
        u_hi = max(self.top[i] for i in work)
        u_lo = min(env[i] for i in work)
        depths, notes = depth_schedule(u_hi - u_lo, doc, mode, min_doc)
        for n in notes:
            _note(res, n)
        levels, c = [], u_hi
        for d in depths:
            c -= d
            levels.append(c)
            self.refresh()
            runs = hf.runs(lambda i: env[i] <= c + 1e-6 and self.top[i] > c + 1e-4)
            for ia, ib in sorted(runs, key=lambda r: -r[1]):
                self._z_pass(ia, ib, c)
        return levels

    def _z_pass(self, ia, ib, c):
        hf, mb, env = self.hf, self.mb, self.env
        mb.new_pass()
        # run-out in front of the run (toward +w) through air at this level
        j = ib
        while j + 1 < hf.n and env[j + 1] <= c + 1e-6 and self.top[j + 1] <= c + 1e-4 \
                and hf.ws[j + 1] - hf.ws[ib] <= self.clr_a + 1e-9:
            j += 1
        w_start = hf.ws[j]
        self.link_to(w_start, c)
        w_end = hf.ws[ia]
        mb.feed(w_end, c, self.feed, Purpose.CUT)
        self.sweep([(w_start, c), (w_end, c)])
        back = min(self.clr_r, hf.ws[ib] - w_end if ib > ia else 0.0)
        mb.feed(w_end + max(back, 0.0), c + self.clr_r, self.feed, Purpose.EXIT)
        self.refresh()

    # ---- radial (X) layers ----------------------------------------------------
    def radial(self, work, doc, mode, min_doc, res) -> List[float]:
        hf, env = self.hf, self.env
        w_hi = max(hf.ws[i] for i in work)
        w_lo = min(hf.ws[i] for i in work)
        depths, notes = depth_schedule(w_hi - w_lo, doc, mode, min_doc)
        for n in notes:
            _note(res, n)
        levels, wl, prev = [], w_hi, None
        for d in depths:
            wl -= d
            levels.append(wl)
            i = hf.idx(wl)
            reach = d
            # the end edge spans back to the previous layer: keep it off the floor there
            u_floor = max(env[q] for q in hf.span(wl, wl + reach))
            self.refresh()
            if self.top[i] <= u_floor + 1e-4 and max(self.top[q] for q in hf.span(wl, wl + reach)) <= u_floor + 1e-4:
                prev = wl
                continue
            self.mb.new_pass()
            start_u = max(self.top_safe[q] for q in hf.span(wl - self.nr, wl + self.nr)) + self.clr_r
            if self.fr.s < 0:
                start_u = min(start_u, 0.0)
            self.link_to(wl, start_u)
            self.mb.feed(wl, u_floor, self.feed, Purpose.CUT)
            self.sweep([(wl, start_u), (wl, u_floor)], edge_fwd=reach)
            self.mb.rapid(wl, start_u, Purpose.EXIT)
            prev = wl
        self.refresh()
        return levels

    # ---- cleanup along the envelope -----------------------------------------
    def cleanup(self, work):
        hf, env, mb = self.hf, self.env, self.mb
        self.refresh()
        idx = [i for i in range(min(work), max(work) + 1) if self.top[i] > env[i] + 1e-3]
        if not idx:
            return
        ia, ib = min(idx), max(idx)
        pts = [(hf.ws[i], env[i]) for i in range(ib, ia - 1, -1)]
        pts = simplify(pts, 0.002)
        mb.new_pass()
        self.link_to(*pts[0])
        for w, u in pts[1:]:
            mb.feed(w, u, self.feed, Purpose.CUT)
        self.sweep(pts)
        w_end, u_end = pts[-1]
        mb.feed(w_end + min(self.clr_r, max(0.0, pts[0][0] - w_end)), u_end + self.clr_r,
                self.feed, Purpose.EXIT)
        self.refresh()


def _note(res, text):
    res.findings.append(Finding("DEPTH_SCHEDULE", Severity.INFO, text, op_id=res.op_id))
