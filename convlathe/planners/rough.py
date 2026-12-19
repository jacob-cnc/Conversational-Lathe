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
4. Cleanup along ``env`` removes the stair steps, so the finish tool sees
   a uniform leave (W1-Q5): ``cleanup`` = ``continuous`` (default, ``true``)
   one pass over the whole residual span, ``remaining`` one pass per
   disjoint residual region with links lifted over the material between
   them, ``off`` (``false``) pure staircase. An empty pass is skipped. When a
   later semi-finish on the same features follows, an INFO offers to skip it.
5. Whatever material is left above ``floor`` by more than the nose can
   explain is inaccessible excess, reported separately from the intended
   leave with its location and maximum (``INACCESSIBLE_STOCK``).

Region ends (W1-Q4, approved). The permitted removal region runs from
``z_front`` to ``z_back`` (default: the chain's Z extent). Each end has three
independent settings:

* ``<end>_extend`` (mm >= 0) moves that end outward (away from the region);
* ``<end>_trim`` (mm >= 0) moves it inward; both may be set, the net move is
  extend - trim, and both are reported. The signed legacy fields
  ``extend_front`` / ``extend_back`` (positive extends, negative trims) still
  work and add to these;
* ``<end>_end`` = ``auto`` (= ``protected``) or ``open``. Protected: material
  beyond the end is never cut; stock overhanging the selected front end
  alone never authorizes cutting it. Open: stock beyond the end may be
  removed down to the profile level at that end, but only up to the
  established machining limit: ``open_limit_<end>`` (a Z) when given, else
  the known end of the material (front) or, at the back, the chuck face
  only when the operator defines it (``chuck_face_z`` on the operation or
  setup) plus ``chuck_clearance`` (profile ``chuck_clear_mm``, Industry
  0.125 in). Stock, blank, held side and held_z never establish the chuck
  face. The allowance is a machining boundary, not a collision-clearance
  claim. Either is further bounded by the machine
  profile's Z limits. An open end with no established limit is refused
  (``OPEN_UNBOUNDED``).

Travel through confirmed empty space is independent of permission to
remove material: air beyond a protected end is still tool travel space.
The nose reference may pass an end whenever the swept nose
stays off protected material: protection lives in the envelope, not in the
reference position. Passes are scheduled on known material only; unknown
space is never taken as proof of a clear entry: a rapid through it is
reported by check_plan as RAPID_UNCHECKED (L8), never silently accepted.

Radial (X) layers (W1-Q1). The axial step is limited to the usable end edge
(tools/edges.py). An edge derived from tool facts also clears the rib for
link planning; an assumed edge drives the schedule and preview only, and
rapids are still planned against the conservative (nose-only) material.
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from ..geometry.features import feature_chain
from ..plan.moves import OpResult, Purpose
from ..tools.edges import end_edge
from ..validation.findings import Finding, Severity
from ._common import (EPS, NEG, Frame, HeightField, MoveBuilder, clearances, depth_schedule, geometry_findings,
                      finish_result, info, p, pf, profile_u, refuse, simplify, spindle_for,
                      stock_u_fn, tool_for, warn, defaults)
from .base import Planner, register
from .reach import edge_floor, lifted_runs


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
        cleanup = _cleanup_mode(p(op, "cleanup", True))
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
            fs, bad = geometry_findings(op, br, fid, within=_z_window(op, feat))
            res.findings += fs
            if bad:
                return res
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
        bounds = {}
        for end in ("front", "back"):
            ext, trim = pf(op, f"{end}_extend", 0.0), pf(op, f"{end}_trim", 0.0)
            if ext < 0 or trim < 0:
                res.findings.append(refuse(op, "BOUNDARY_VALUE", f"Extend and Trim at the {end} end are "
                                           f"distances and cannot be negative (extend {ext:g}, trim {trim:g}).",
                                           actions=[f"set {end}_extend", f"set {end}_trim"]))
                return res
            legacy = pf(op, f"extend_{end}", 0.0)     # signed legacy field
            ext += max(legacy, 0.0)
            trim += max(-legacy, 0.0)
            bounds[end] = {"base": round(z_front if end == "front" else z_back, 4),
                           "extend": ext, "trim": trim}
        z_front += bounds["front"]["extend"] - bounds["front"]["trim"]
        z_back -= bounds["back"]["extend"] - bounds["back"]["trim"]
        if z_front - z_back < 2 * dw:
            res.findings.append(refuse(op, "REGION_EMPTY", f"The trimmed region Z{z_back:.3f} to "
                                       f"Z{z_front:.3f} is empty.", actions=["reduce the trim"]))
            return res
        ends = {"front": _end_mode(p(op, "front_end", "auto")),
                "back": _end_mode(p(op, "back_end", "auto"))}
        limits = {}
        for end in ("front", "back"):
            bounds[end]["z"] = round(z_front if end == "front" else z_back, 4)
            bounds[end]["mode"] = ends[end]
            if ends[end] != "open":
                continue
            lim = None
            if end == "front" and p(op, "_open_front_from_face") and p(op, "open_limit_front") is None:
                lim = _face_ring_reach(op, ctx, res, side, pls, z_front, lr, la, nr_eff)
                if lim is None:
                    ends[end] = "protected"
                    bounds[end]["mode"] = "protected"
                    continue
            if lim is None:
                lim = _open_limit(op, ctx, end)
            if lim is None:
                if end == "back":
                    msg = ("The back end is Open but no machining limit is established beyond it. "
                           "Set a back machining limit (or the chuck face Z), or protect the end.")
                    acts = ["set open_limit_back", "set chuck_face_z", "protect the end"]
                else:
                    msg = ("The front end is Open but no machining limit is established beyond it "
                           "(no material end). Set open_limit_front or protect the end.")
                    acts = ["set open_limit_front", "declare the stock", "protect the end"]
                res.findings.append(refuse(op, "OPEN_UNBOUNDED", msg, actions=acts))
                return res
            if (end == "front" and lim <= z_front) or (end == "back" and lim >= z_back):
                ends[end] = "protected"       # nothing beyond the end inside the limit
                bounds[end]["mode"] = "protected"
                res.findings.append(info(op, "OPEN_NOTHING_BEYOND", f"The {end} end is Open but its limit "
                                         f"Z{lim:.3f} is not beyond the end; treated as protected."))
                continue
            limits[end] = lim
            bounds[end]["open_limit"] = round(lim, 4)
        stock_fn, src, f = stock_u_fn(op, ctx, fr, side, z_front)
        res.stats["stock_source"] = src
        if f:
            res.findings.append(f)
            return res

        wa, wb = sorted((fr.to_w(z_front), fr.to_w(z_back)))   # region in w
        margin = nr_eff + la + max(clr_a, 0.5) + 2 * dw
        reach = [abs(limits["front"] - z_front)] if "front" in limits else []
        reach += [abs(z_back - limits["back"])] if "back" in limits else []
        if reach:                      # the grid must cover stock up to the open limits
            margin = max(margin, max(reach) + nr_eff + clr_a + 2 * dw)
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

        # an extended end continues the profile level at that end of the chain
        known = [i for i in range(hf.n) if prof[i] is not None]
        if known:
            lo_k, hi_k = known[0], known[-1]
            prof = [prof[i] if prof[i] is not None else
                    (prof[lo_k] if i < lo_k else prof[hi_k] if i > hi_k else None) for i in range(hf.n)]
        floor_raw = [prof[i] if (in_region[i] and prof[i] is not None) else NEG for i in range(hf.n)]
        floor = hf.dilate_box(floor_raw, la)
        floor = [(v + lr) if v > NEG / 2 else v for v in floor]
        part_floor = list(floor)
        floor = _region_floor(hf, fr, floor, mat, in_region, z_front, z_back, ends, limits)
        pad = 0.005      # covers chord and grid discretization of the envelope
        env = [e + pad if e > NEG / 2 else e for e in hf.dilate_disk(floor, nr_eff)]
        # the trailing end edge must not cut the part (+ leave) behind a
        # back-facing wall (planners/reach.py). The stock this leaves is
        # reported by the residual check as INACCESSIBLE_STOCK.
        ef, _ = edge_floor(hf, part_floor, tool, s=fr.s, h=fr.h)
        if ef is not None:
            env0 = env
            env = [max(e, f + pad) if (e > NEG / 2 and f > NEG / 2) else e for e, f in zip(env, ef)]
            lifted = lifted_runs(hf, env0, env)
            if lifted:
                res.stats["end_edge_limited"] = [
                    {"z": [round(fr.h * r["w0"], 4), round(fr.h * r["w1"], 4)], "lift": round(r["lift"], 4)}
                    for r in lifted]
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

        em = end_edge(tool)
        ctxp = _Pass(hf, mat, env, mb, nr_eff, clr_r, clr_a, feed, fr, edge=em)
        if direction in ("x", "radial", "face"):
            # the axial step the edge clears is its projected Z reach, not
            # its length along the edge (UX-B3: one physical edge)
            if doc > em.reach + 1e-9:
                res.findings.append(info(op, "STEPOVER_LIMITED",
                                         f"Axial step {doc:.3f} mm exceeds the usable end edge's Z reach "
                                         f"{em.reach:.3f} mm ({em.usable:.3f} mm along the edge, {em.source}"
                                         + (", estimated" if em.assumed else "") + "); stepping "
                                         f"{em.reach:.3f} mm.", actions=["set end_edge on the tool",
                                                                         "set the insert designation"]))
                doc = max(em.reach, hf.dw)
            levels = ctxp.radial(work, doc, mode, min_doc, res)
        else:
            levels = ctxp.longitudinal(work, doc, mode, min_doc, res)
        if cleanup != "off":
            ran = ctxp.cleanup(work, cleanup)
            if ran and _semi_finish_follows(op, ctx):
                res.findings.append(info(op, "CLEANUP_REDUNDANT", "A semi-finish on the same profile follows; "
                                         "the roughing cleanup pass may be redundant.",
                                         actions=["skip cleanup", "keep"]))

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
                          "leave_radial": lr, "leave_axial": la, "cleanup": cleanup,
                          "region": [round(z_back, 4), round(z_front, 4)], "ends": ends,
                          "bounds": bounds,
                          "end_edge": {"usable": round(em.usable, 3), "reach": round(em.reach, 3),
                                       "assumed": em.assumed, "source": em.source,
                                       "angle": round(em.angle, 3), "angle_source": em.angle_source}})
        return finish_result(res, mb)

    @staticmethod
    def _residuals(op, res, hf, fr, mat, floor, in_region, nr):
        tol = nr + 0.05
        bad = hf.runs(lambda i: in_region[i] and floor[i] > NEG / 2 and mat[i] - floor[i] > tol)
        worst = 0.0
        regions = []
        for a, b in bad:
            if b - a < 2:      # a single grid cell at a region limit is discretization, not stock
                continue
            i = max(range(a, b + 1), key=lambda k: mat[k] - floor[k])
            depth = mat[i] - floor[i]
            worst = max(worst, depth)
            z = fr.h * hf.ws[i]
            regions.append({"z0": round(fr.h * hf.ws[a], 3), "z1": round(fr.h * hf.ws[b], 3),
                             "max_excess": round(depth, 3), "at": (round(z, 3), round(fr.s * mat[i], 3))})
            res.findings.append(info(
                op, "INACCESSIBLE_STOCK",
                f"{depth:.3f} mm of excess beyond the intended leave between Z{fr.h * hf.ws[a]:.3f} and "
                f"Z{fr.h * hf.ws[b]:.3f}: the tool cannot reach it in this direction.",
                location=(z, fr.s * mat[i]),
                actions=["highlight", "change tool", "create cleanup"],
                inputs={"z0": round(hf.ws[a], 3), "z1": round(hf.ws[b], 3), "depth": round(depth, 3),
                        "max_excess": round(depth, 3), "kind": "inaccessible"}))
        res.stats["residual_max"] = round(worst, 4)
        res.stats["inaccessible"] = regions


class _Pass:
    """Pass generation over a height field (cut frame, cut toward -w / -u)."""

    def __init__(self, hf, mat, env, mb, nr, clr_r, clr_a, feed, fr, edge=None):
        self.hf, self.mat, self.env, self.mb = hf, mat, env, mb
        self.nr, self.clr_r, self.clr_a, self.feed, self.fr = nr, clr_r, clr_a, feed, fr
        self.edge = edge
        # an edge known from tool facts also clears ribs for link planning (W1-Q1)
        self.edge_proven = edge is not None and not edge.assumed
        # ``mat`` is the physical prediction used to schedule passes (the end
        # edge of a radial pass clears the slab behind it). ``safe`` decides
        # where rapids may go; it ignores an *assumed* end edge, so a rapid is
        # never planned through a rib that only an assumed edge removed.
        self.safe = list(mat)
        self.refresh()

    def refresh(self):
        self.top = self.hf.dilate_disk(self.mat, self.nr)
        self.top_safe = self.hf.dilate_disk(self.safe, self.nr)

    def sweep(self, pts, edge_fwd=0.0):
        self.hf.sweep(self.mat, pts, self.nr, edge_fwd=edge_fwd)
        self.hf.sweep(self.safe, pts, self.nr, edge_fwd=edge_fwd if self.edge_proven else 0.0)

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
            reach = min(d, self.edge.reach) if self.edge is not None else d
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
    def cleanup(self, work, mode="continuous") -> bool:
        """Cleanup along ``env``. Returns False when there was nothing to
        clean (the empty pass is skipped)."""
        hf, env = self.hf, self.env
        self.refresh()
        lo, hi = min(work), max(work)
        left = [i for i in range(lo, hi + 1) if self.top[i] > env[i] + 1e-3]
        if not left:
            return False
        if mode == "remaining":
            # one pass per disjoint residual region, front first; widen each by
            # the nose so the pass enters and leaves on the envelope
            k = int(math.ceil(self.nr / hf.dw))
            runs = hf.runs(lambda i: lo <= i <= hi and self.top[i] > env[i] + 1e-3)
            merged = []
            for a, b in runs:
                a, b = max(lo, a - k), min(hi, b + k)
                if merged and a <= merged[-1][1] + 1:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], b))
                else:
                    merged.append((a, b))
            for a, b in sorted(merged, key=lambda r: -r[1]):
                self._envelope_pass(a, b)
        else:
            self._envelope_pass(min(left), max(left))
        return True

    def _envelope_pass(self, ia, ib):
        hf, env, mb = self.hf, self.env, self.mb
        pts = [(hf.ws[i], env[i]) for i in range(ib, ia - 1, -1)]
        pts = simplify(pts, 0.002)
        if len(pts) < 2:
            return
        mb.new_pass()
        self.link_to(*pts[0])
        for w, u in pts[1:]:
            mb.feed(w, u, self.feed, Purpose.CUT)
        self.sweep(pts)
        w_end, u_end = pts[-1]
        mb.feed(w_end + min(self.clr_r, max(0.0, pts[0][0] - w_end)), u_end + self.clr_r,
                self.feed, Purpose.EXIT)
        self.refresh()


def _cleanup_mode(v) -> str:
    if v is True or v is None:
        return "continuous"
    if v is False:
        return "off"
    v = str(v).lower()
    if v in ("remaining", "remaining_only", "rest"):
        return "remaining"
    if v in ("off", "false", "no", "none", "0"):
        return "off"
    return "continuous"


def _end_mode(v) -> str:
    v = str(v or "auto").lower()
    return "open" if v == "open" else "protected"   # Automatic = protected


CHUCK_CLEAR_MM = 0.125 * 25.4   # boundary allowance only; no collision-clearance claim


def _open_limit(op, ctx, end) -> Optional[float]:
    """Established machining limit beyond an open end: an explicit
    ``open_limit_<end>`` (used as is), else the known material end (front)
    or the operator-defined chuck face + allowance (back). None when nothing
    is established."""
    lim = None
    v = p(op, f"open_limit_{end}")
    if v is not None:
        try:
            lim = float(v)
        except (TypeError, ValueError):
            return None
    setup = ctx.job.setup
    mat = ctx.material
    if lim is None and end == "back":
        # Jacob, PR 2 comment 7823517310: only an operator-defined chuck face
        # establishes the back limit (face + allowance, chuck toward -Z).
        # Stock, blank, held side and held_z never imply it.
        face = p(op, "chuck_face_z")
        if face is None:
            face = (getattr(setup, "extra", None) or {}).get("chuck_face_z")
        if face is None:
            return None
        try:
            face = float(face)
        except (TypeError, ValueError):
            return None
        clear = pf(op, "chuck_clearance", defaults(ctx).get("chuck_clear_mm", CHUCK_CLEAR_MM))
        lim = face + clear
    elif lim is None:
        if mat is not None and hasattr(mat, "z_front") and mat.z_front() is not None:
            lim = float(mat.z_front())
        else:
            zs = [(setup.blank or {}).get("z_front")] + [st.get("z_front") for st in setup.stock]
            if p(op, "stock_z_front") is not None:
                zs.append(p(op, "stock_z_front"))
            zs = [float(z) for z in zs if z is not None]
            lim = max(zs) if zs else None
        if lim is None:
            return None
    zl = getattr(ctx.profile, "z_limits_mm", None)     # machine profile Z limits
    if zl:
        lim = min(lim, float(zl[1])) if end == "front" else max(lim, float(zl[0]))
    return lim


def _face_ring_reach(op, ctx, res, side, pls, z_front, lr, la, nr) -> Optional[float]:
    """Front reach of an OD / ID Profile's rough stage after its integrated
    rough face (Codex rev 5 follow-up R2-Q5): the ring of the face's Z
    allowance outside the rim (OD; inside it for ID) is the profile's to
    remove, so the open front runs exactly to the local stock front in that
    ring, as the incoming material at this stage shows it, not to a fixed
    distance. Inside the rim the face keeps its allowance (the floor beyond
    the front end stays at the rim + X leave). None = no stock in the ring
    (the end stays protected, nothing extra is cut)."""
    from ..geometry.entities import polyline_extreme_r_at_z
    from ..material.section import R_MAX
    from .face import band_front
    rims = [polyline_extreme_r_at_z(pl, z_front, use_max=(side == "od")) for pl in pls]
    rims = [r for r in rims if r is not None]
    if not rims:
        return None
    rim = max(rims) if side == "od" else min(rims)
    r_in, r_out = (rim + lr, R_MAX) if side == "od" else (0.0, max(0.0, rim - lr))
    sec = ctx.material
    front, status, known = (band_front(sec, r_in, r_out, z_front) if sec is not None
                            else (None, "unknown", None))
    face_z = float((p(op, "_open_front_from_face") or {}).get("z", z_front))
    info_in = {"rim_d": round(2 * rim, 4), "band": [round(2 * r_in, 4), round(2 * min(r_out, 1e6), 4)]}
    if status == "material":
        res.stats["front_reach"] = {"source": "local stock front", "z": round(front, 4), **info_in}
        return front if front > z_front + 1e-9 else None
    if status == "empty":
        res.stats["front_reach"] = {"source": "no stock in the ring", "z": None, **info_in}
        return None
    # unknown space in the ring: the face stage cut no further forward than
    # the face plus its Z allowance, so reach that plane plus the nose and
    # the feed approach and say the stock there is assumed
    from ..plan.entry import resolve as approach
    st = approach(op, ctx.profile)
    lim = max(face_z + la, (known or face_z + la)) + nr + st.feed_approach_mm
    res.stats["front_reach"] = {"source": "assumed (unknown stock in the ring)", "z": round(lim, 4), **info_in}
    res.findings.append(info(op, "FRONT_REACH_ASSUMED",
                             f"The stock outside the rim in front of Z{z_front:.3f} is unknown; roughing "
                             f"reaches to Z{lim:.3f} (face Z allowance + nose + feed approach). Declare "
                             "the stock or enter the measured face front to plan it from the material.",
                             actions=["enter measured front", "declare a blank"]))
    return lim


def _region_floor(hf, fr, floor, mat, in_region, z_front, z_back, ends, limits=None):
    """Outside the permitted region: protected ends keep the incoming
    material as the floor (never cut); an open end continues the floor
    level found at that end, so stock past it may be removed, but only up to
    its established limit; beyond the limit the material is protected."""
    limits = limits or {}
    idx_in = [i for i in range(hf.n) if in_region[i]]
    out = list(floor)
    if not idx_in:
        return [mat[i] for i in range(hf.n)]
    by_z = sorted(idx_in, key=lambda i: fr.h * hf.ws[i])
    edge_val = {"back": floor[by_z[0]], "front": floor[by_z[-1]]}
    for i in range(hf.n):
        if in_region[i]:
            continue
        z = fr.h * hf.ws[i]
        side = "front" if z > z_front else "back"
        lim = limits.get(side)
        inside = lim is not None and (z <= lim + EPS if side == "front" else z >= lim - EPS)
        if ends[side] == "open" and inside and edge_val[side] > NEG / 2 and mat[i] > NEG / 2:
            out[i] = min(mat[i], edge_val[side])
        else:
            out[i] = mat[i]
    return out


def _semi_finish_follows(op, ctx) -> bool:
    """Whether a multi-cut finish follows on the same profile. A profile
    stage knows its linked finish stage explicitly (UX review 5.2
    "Engineering boundary"); only standalone rough operations fall back to
    scanning later operations."""
    linked = op.params.get("_linked_finish")
    if linked is not None:
        return bool(linked.get("enabled")) and int(linked.get("passes", 1) or 1) > 1
    ops = list(getattr(ctx.job, "operations", []) or [])
    try:
        k = next(n for n, o in enumerate(ops) if o.id == op.id)
    except StopIteration:
        return False
    mine = set(op.feature_ids)
    for o in ops[k + 1:]:
        if o.type != "finish" or not mine & set(o.feature_ids):
            continue
        prm = dict(o.params)
        prm.update(getattr(o, "overrides", {}) or {})
        try:
            if int(prm.get("passes", 1) or 1) > 1 or float(prm.get("allowance", 0) or 0) > 0 \
                    or prm.get("semi"):
                return True
        except (TypeError, ValueError):
            continue
    return False


def _z_window(op, feat):
    """Vertex filter for refusals: inside the op's z_front/z_back, if set."""
    from ..geometry.features import feature_vertices
    vs = feature_vertices(feat) or []
    zf, zb = (op.params or {}).get("z_front"), (op.params or {}).get("z_back")
    if not vs or (zf is None and zb is None):
        return None
    hi = float(zf) if zf is not None else math.inf
    lo = float(zb) if zb is not None else -math.inf

    def within(k):
        return k >= len(vs) or lo - 1e-6 <= float(vs[k]["z"]) <= hi + 1e-6
    return within


def _note(res, text):
    res.findings.append(Finding("DEPTH_SCHEDULE", Severity.INFO, text, op_id=res.op_id))
