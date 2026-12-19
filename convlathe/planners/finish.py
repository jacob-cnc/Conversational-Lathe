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
  imaginary tip traces the programmed profile (W1-Q6); the moves are the
  physical nose-centre trajectory used for simulation. The predicted local
  overcut and excess are measured from the swept nose edge against the
  target, per profile element (straight, taper, blend), with locations:
  ``COMP_OFF_OVERCUT`` (warning) and ``COMP_OFF_EXCESS`` (info). There is no
  universal bound; estimates on tight blends or a centre-reference tip are
  marked uncertain.
"""

from __future__ import annotations

import math

from ..geometry.entities import Arc, Chain, Line, add, dist, dot, left, mul, sub
from ..geometry.features import extent_chain, feature_chain
from ..geometry.offset import offset_chain
from ..plan.moves import LEAD, Move, MoveKind, OpResult, Purpose
from ._common import (chain_gap_finding, clearances, defaults, finish_result, geometry_findings, info, p, pf,
                      refuse, spindle_for,
                      tool_for, warn, MoveBuilder, Frame, HeightField, NEG, profile_u, simplify)
from .base import Planner, register
from .reach import LIFT_TOL, edge_floor, lifted_runs, limited_finding
from .reach import end_edge as end_edge_poly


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
            combo = {"units": getattr(ctx.job.units, "value", str(ctx.job.units)), "side": side,
                     "diameter_mode": bool(getattr(prof, "diameter_mode", True))}
            comp = "control" if (hasattr(prof, "qualified") and prof.qualified("control_comp", combo)) else "computer"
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
        ext = p(op, "_extent")
        open_ends = (False, False)          # R7: (first, last) drawn end continues into more profile
        if ext:                                       # profile stage: one vertex interval (Q7)
            f = ctx.job.feature(ext.get("feature")) or feats[0]
            from ..geometry.features import feature_vertices
            nv = len(feature_vertices(f) or [])
            ea, eb = ext.get("start"), ext.get("end")
            if isinstance(ea, int) and isinstance(eb, int) and nv:
                lo, hi = min(ea, eb), max(ea, eb)
                open_ends = (lo > 0, hi < nv - 1)
            br = extent_chain(f, ext.get("start"), ext.get("end"))
            fs, bad = geometry_findings(op, br, f.id)
            res.findings += fs
            if bad:
                return res
            segs.extend(br.chain.segs)
        else:
            prev = None
            for f in feats:
                br = feature_chain(f)
                fs, bad = geometry_findings(op, br, f.id)
                res.findings += fs
                if bad:
                    return res
                if segs and br.chain.segs:
                    # R7-Q5 (§3 B "Mind the split"): one continuous chain, never bridged
                    gap = chain_gap_finding(op, ctx.job, prev, segs[-1].end, f, br.chain.segs[0].start,
                                            "Finishing")
                    if gap is not None:
                        res.findings.append(gap)
                        return res
                segs.extend(br.chain.segs)
                prev = f
        if not segs:
            res.findings.append(refuse(op, "NO_GEOMETRY", "The feature has no section chain."))
            return res
        chain = Chain(segs)
        if chain.start[0] < chain.end[0]:
            chain = chain.reversed()                 # front (+Z) first
            open_ends = open_ends[::-1]
        join = p(op, "_face_join")
        if join:
            # Q9: the final face cut runs across the rim into the profile as
            # one connected chain, planned before compensation
            r_from = _face_join_start(join, side, chain, ctx)
            if r_from is None:
                res.findings.append(refuse(op, "FACE_BAND", "The face band for the joined face finish is "
                                           "unknown: enter the face Ø limits."))
                return res
            zf = float(join["z"])
            if abs(chain.start[0] - zf) > 1e-6:
                res.findings.append(refuse(op, "FACE_JOIN", f"The finish chain starts at Z{chain.start[0]:.3f}, "
                                           f"not at the face Z{zf:.3f}."))
                return res
            if abs(r_from - chain.start[1]) > 1e-6:
                chain = Chain([Line((zf, r_from), chain.start)] + list(chain.segs))
            res.stats["face_join"] = {"z": zf, "r_from": round(r_from, 4), "rim": round(chain.segs[0].end[1], 4)
                                      if len(chain.segs) > 1 else None}
        travel_reversed = tool.hand == "left"
        if travel_reversed:
            chain = chain.reversed()                 # a left-hand tool cuts toward +Z
            open_ends = open_ends[::-1]
        # R7: where the range stops inside the profile, the tangent lead-out
        # would run into the next range's surface (e.g. the shoulder after a
        # journal). Depart along the outward normal instead.
        out_right = (side == "od") != travel_reversed

        schedule = bool(p(op, "schedule")) or p(op, "leave_radial") is not None \
            or p(op, "leave_axial") is not None
        spring = max(0, int(pf(op, "spring", 0)))
        remaining = []
        if schedule:
            # Q3: equal cuts (optional final X / Z cut) over independent X
            # and Z stock; intermediate cuts follow allowance envelopes,
            # never a scalar normal offset; spring passes are separate
            from ..model.profile_op import finish_schedule
            tot_x, tot_z = pf(op, "leave_radial", 0.0), pf(op, "leave_axial", 0.0)
            if p(op, "_incoming") is not None:
                got = _incoming_totals(op, ctx, res, p(op, "_incoming"), npass, chain, side)
                if got is None:
                    return res
                tot_x, tot_z = got
            remaining, probs = finish_schedule(tot_x, tot_z, npass, p(op, "final_x"), p(op, "final_z"))
            if probs:
                res.findings.append(refuse(op, "FINISH_SPLIT", "Finish cuts: " + " ".join(probs),
                                           actions=["use one cut", "add spring passes", "set the stock"]))
                return res
            offsets = [leave]
        else:
            offsets = []
            for k in range(npass):
                extra = allow * (npass - 1 - k) / npass if allow > 0 else 0.0
                offsets.append(leave + extra)

        # the trailing end edge must not cut the part behind a back-facing
        # wall: each pass's profile is lifted to the end-edge floor less the
        # nose radius, then offset as usual, so the pass stays a true offset
        # of a reference profile (controller compensation reproduces it)
        lifter = _EdgeLifter(chain, tool, side, nr)
        paths, targets, runs = [], [], []
        for off in offsets:
            base = chain
            if lifter.active:
                base = offset_chain(chain, _side_sign(chain, air) * off)[0] if off > 0 else chain
                tz, tr = tool.tip_dir()
                lifted, rr = lifter.lift(base, (-nr * tz, -nr * tr) if comp == "off" else None)
                runs += rr
            if lifter.active and lifted is not base:
                path, problems = self._nose_path(lifted, nr, 0.0, air, comp, tool)
            else:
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
            targets.append(off)
        if any(f.severity.value == "refuse" for f in res.findings):
            return res
        kinds = ["cut"] * len(paths)
        if schedule:
            inter = self._intermediate(op, ctx, res, chain, side, nr, remaining, tool, join, comp)
            if inter is None:
                return res
            paths = inter + paths + [paths[-1]] * spring
            kinds = ["cut"] * (len(inter) + 1) + ["spring"] * spring
            res.stats["schedule"] = [{"x_left": round(2 * rx, 4), "z_left": round(rz, 4)} for rx, rz in remaining]
            res.stats["finish_cuts"] = len(remaining)
            res.stats["spring_passes"] = spring
        elif spring:
            paths = paths + [paths[-1]] * spring
            kinds += ["spring"] * spring
        if runs:
            lim = limited_finding(op, tool, _merge_runs(runs), lifter.assumed, s=1 if side == "od" else -1)
            if lim is not None:
                res.findings.append(lim)
                res.stats["end_edge_limited"] = lim.inputs["runs"]
        if comp == "off":
            # the last pass decides the finished surface
            target = offset_chain(chain, _side_sign(chain, air) * targets[-1])[0] if targets[-1] > 0 else chain
            ref_path = offset_chain(target, _side_sign(target, air) * nr)[0]
            dev = comp_off_deviation(target, paths[-1], nr, air, tool, reference=ref_path)
            worst_o = max([d["max_overcut"] for d in dev] + [0.0])
            worst_e = max([d["max_excess"] for d in dev] + [0.0])
            unc = any(d["uncertain"] for d in dev)
            res.findings.append(info(op, "COMP_OFF", "Compensation off: the imaginary tip follows the profile. "
                                     f"Total predicted overcut up to {worst_o:.3f} mm and excess up to "
                                     f"{worst_e:.3f} mm against the intended geometry"
                                     + (" (some estimates uncertain)" if unc else "") + ".",
                                     inputs={"elements": dev,
                                             "diagnostics": "comp_off_* = share caused by compensation Off"}))
            for d in dev:
                tag = " (estimate uncertain)" if d["uncertain"] else ""
                if d["max_overcut"] > DEV_TOL:
                    res.findings.append(warn(op, "COMP_OFF_OVERCUT",
                                             f"{d['max_overcut']:.3f} mm overcut on the {d['kind']} at "
                                             f"Z{d['overcut_at'][0]:.3f} with compensation off{tag}.",
                                             location=tuple(d["overcut_at"]),
                                             actions=["highlight", "use computer compensation", "accept"],
                                             inputs=d))
                if d["max_excess"] > DEV_TOL:
                    res.findings.append(info(op, "COMP_OFF_EXCESS",
                                             f"{d['max_excess']:.3f} mm left on the {d['kind']} at "
                                             f"Z{d['excess_at'][0]:.3f} with compensation off{tag}.",
                                             location=tuple(d["excess_at"]),
                                             actions=["highlight", "use computer compensation", "accept"],
                                             inputs=d))
            res.stats["comp_off"] = dev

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
            if open_ends[1]:
                nrm = (t1[1], -t1[0]) if out_right else left(t1)
                p_out = add(path.end, mul(nrm, lead_out))
            if side == "od":                      # never lead past the axis
                p_in = (p_in[0], max(p_in[1], 0.0))
                p_out = (p_out[0], max(p_out[1], 0.0))
            sgn = 1.0 if side == "od" else -1.0
            # A path that starts by climbing a face (moving away from the part
            # radially) is approached along Z from the front, not by dropping
            # down the face it is about to cut; that would also reverse the
            # direction inside a controller-compensated span.
            axial = sgn * t0[1] > 0.5
            if join and abs(t0[0]) < 1e-6:
                # the face cut starts at the centre or the band edge: enter
                # along -Z from the front, never along the face from inside
                p_in = (path.start[0] + max(lead_in, 0.0), path.start[1])
                axial = True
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
            mb.feed(path.start[0], path.start[1], feed, Purpose.ENTRY, tag=LEAD)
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
        if schedule and len(kinds) and comp == "control":
            # intermediate envelopes are nose-centre paths, not offsets of a
            # reference profile: they stay under computer compensation
            n_inter = len(remaining) - 1
            first_pid = min((m.pass_id for m in mb.moves if m.pass_id is not None), default=0)
            for m in mb.moves:
                if m.pass_id is not None and m.pass_id - first_pid < n_inter:
                    m.comp = "computer"
        if comp == "control":
            # Rapids around a pass stay uncompensated, so each controller-comp
            # span is exactly: lead-in feed (G41/G42), profile, lead-out feed;
            # G40 lands on the retract rapid.
            for m in mb.moves:
                if m.kind is MoveKind.RAPID:
                    m.comp = "computer"
        res.stats.update({"offsets": offsets, "comp": comp, "side": side, "r_safe": r_safe,
                          "pass_kinds": kinds})
        return finish_result(res, mb)

    @staticmethod
    def _intermediate(op, ctx, res, chain, side, nr, remaining, tool, join, comp):
        """Intermediate finish cuts (R2-Q2), each qualified exactly against
        the stock the later cuts need, as planned and as posted in mm and
        inch. Returns the paths, or None after a refusal."""
        from ..tools.orientation import tip_offset
        from .envelope_check import blocks, overhang, qualify
        n_inter = len(remaining) - 1
        if n_inter <= 0:
            return []
        oh = overhang(chain)
        if oh is not None:
            # detected before any height field is built: a box envelope over
            # Z cannot represent an undercut
            res.findings.append(refuse(
                op, "FINISH_OVERHANG",
                f"{n_inter + 1} finish cuts cannot be spread over this profile: it turns back under "
                f"itself (an undercut) at Z{oh[0]:.3f} Ø{2 * oh[1]:.3f}, which intermediate finish "
                "envelopes cannot follow. Use one finish cut (spring passes allowed), or end this "
                "profile's extent before the undercut and finish the undercut with a groove toolpath.",
                location=oh, actions=["use one cut", "add spring passes", "shorten the extent"]))
            return None
        tip = tip_offset(tool)
        diameter = bool(getattr(ctx.profile, "diameter_mode", True))
        front = bool(join) or _starts_radial(chain, side)
        inter, report = [], []
        for k, (rx, rz) in enumerate(remaining[:-1]):
            margin, env, q = ENVELOPE_MARGIN, None, None
            for _attempt in range(3):
                env = _envelope_path(chain, side, nr, rx, rz, tool, front=front, r_front=chain.start[1],
                                     margin=margin)
                if env is None:
                    break
                q = qualify(chain, side, nr, rx, rz, env, tip=tip, diameter=diameter)
                if q["ok"]:
                    break
                margin += -q["worst"] + ENVELOPE_DW       # widen by the measured shortfall
            if env is None:
                res.findings.append(refuse(op, "OFFSET", "An intermediate finish envelope collapsed."))
                return None
            if not q["ok"]:
                at = q["at"] or chain.start
                res.findings.append(refuse(
                    op, "FINISH_ENVELOPE_UNPROVEN",
                    f"Finish cut {k + 1} of {n_inter + 1} could not be shown to keep the "
                    f"{2 * rx:.3f} ΔØ / Z {rz:.3f} stock for the later cuts (short by "
                    f"{-q['worst'] * 1000:.1f} µm near Z{at[0]:.3f}). Use one finish cut, or fewer cuts.",
                    location=at, actions=["use one cut", "add spring passes"]))
                return None
            b = blocks(env)
            report.append({"cut": k + 1, "x_left": round(2 * rx, 4), "z_left": round(rz, 4),
                           "clearance_um": {key: round(q[key] * 1000, 3) for key in
                                            ("planned", "posted_mm", "posted_in")},
                           "margin_um": round(margin * 1000, 2), **b})
            inter.append(env)
        res.stats["intermediate"] = report
        short = [r for r in report if r["short_blocks"]]
        if short:
            res.findings.append(info(
                op, "FINISH_SHORT_BLOCKS",
                "Intermediate finish cuts contain blocks shorter than 0.01 mm ("
                + ", ".join(f"cut {r['cut']}: {r['short_blocks']} of {r['blocks']}" for r in short)
                + "); the controller may slow on them.", inputs={"cuts": short}))
        if comp == "control":
            # R2-Q2: disclose mixed compensation
            res.findings.append(info(
                op, "FINISH_MIXED_COMP",
                f"Finish cuts 1 to {n_inter} are posted as computed nose paths (computer compensation); "
                f"only the final sizing cut uses controller compensation (G41/G42), so a wear offset "
                "change moves the final cut only.", inputs={"computer_cuts": n_inter}))
        return inter

    @staticmethod
    def _nose_path(chain, nr, leave, air, comp, tool):
        if comp == "off":
            # imaginary tip on the (left-over) profile: centre = tip - nr * tip_dir
            tz, tr = tool.tip_dir()
            shifted, problems = (offset_chain(chain, _side_sign(chain, air) * leave)
                                 if leave > 0 else (chain, []))
            return shifted.translated((-nr * tz, -nr * tr)), problems
        return offset_chain(chain, _side_sign(chain, air) * (nr + leave))


class _EdgeLifter:
    """End-edge floor for one finish operation (planners/reach.py). ``lift``
    raises a reference profile to (floor - nose radius): the disk offset of
    the result is then at or above the floor everywhere."""

    def __init__(self, chain, tool, side, nr):
        self.sg = 1 if side == "od" else -1
        self.nr = nr
        self.active, self.assumed = False, False
        poly, _ = end_edge_poly(tool)
        if poly is None:
            return
        zs = [q[0] for q in chain.polyline(0.05)]
        reach = max(abs(q[0]) for q in poly) + nr + 0.5
        hf = HeightField(min(zs) - reach, max(zs) + reach, 0.02)
        surf = profile_u(hf, Frame(self.sg, 1), [chain.polyline(CHAIN_TOL)])
        ef, self.assumed = edge_floor(hf, surf, tool, s=self.sg, h=1, widen=False)
        if ef is None:
            return
        # the floor drops vertically where the modelled edge ends; limit its
        # slope (upward, conservative) in the cutting direction
        k = hf.dw * math.tan(math.radians(MAX_DROP_DEG))
        trail = 1 if sum(q[0] for q in poly) > 0 else -1      # end edge trails toward +Z (RH)
        for i in (range(hf.n - 2, -1, -1) if trail > 0 else range(1, hf.n)):
            j = i + trail
            if ef[j] > NEG / 2 and ef[i] > NEG / 2:
                ef[i] = max(ef[i], ef[j] - k)
        self.hf, self.ef, self.active = hf, ef, True

    def lift(self, ch, shift=None):
        """(lifted reference chain or ``ch`` itself, lifted runs).

        On the height field: E = nose envelope of ``ch`` (disk dilation),
        E' = max(E, end-edge floor + pad) inside the zones where the floor is
        above E. The lifted reference is the disk erosion of E' there, so its
        offset (what the planner and the controller produce) is the opening
        of E': at or above the floor, the pad covering the corner rounding."""
        sg, nr, hf, ef = self.sg, self.nr, self.hf, self.ef
        surf = profile_u(hf, Frame(sg, 1), [ch.polyline(CHAIN_TOL)])
        S = [NEG if v is None else v for v in surf]
        if shift is not None:
            # compensation off: the nose centre is the profile translated by
            # (dz, dr) (imaginary tip on the profile), not its disk offset
            kz = int(round(shift[0] / hf.dw))
            du = sg * shift[1]
            E = [S[i - kz] + du if 0 <= i - kz < hf.n and S[i - kz] > NEG / 2 else NEG
                 for i in range(hf.n)]
            S = [E[i] if E[i] > NEG / 2 else NEG for i in range(hf.n)]    # columns the pass runs over
        else:
            E = hf.dilate_disk(S, nr) if nr > 0 else S
        # only over the profile itself: beyond a chain end the nose rolls off
        # the end corner and leads out; nothing of the pass runs there
        lifted = [S[i] > NEG / 2 and ef[i] > NEG / 2 and E[i] > NEG / 2 and ef[i] - E[i] > LIFT_TOL
                  for i in range(hf.n)]
        if not any(lifted):
            return ch, []
        k = int(math.ceil(nr / hf.dw)) + 2
        zone = [any(lifted[max(0, i - k):min(hf.n, i + k + 1)]) for i in range(hf.n)]
        pad = CORNER_PAD * nr + LIFT_PAD
        Ep = [max(E[i], ef[i] + pad) if (zone[i] and ef[i] > NEG / 2) else E[i] for i in range(hf.n)]
        offs = [(j, math.sqrt(max(0.0, nr * nr - (j * hf.dw) ** 2))) for j in range(-k + 2, k - 1)] \
            if nr > 0 else [(0, 0.0)]
        R = [None] * hf.n
        if shift is not None:
            for i in range(hf.n):
                q = i + kz
                if zone[i] and 0 <= q < hf.n and Ep[q] > NEG / 2:
                    R[i] = Ep[q] - du
            offs = []
        for i in range(hf.n):
            if not zone[i] or shift is not None:
                continue
            best = None
            for j, h in offs:
                q = i + j
                if 0 <= q < hf.n and Ep[q] > NEG / 2:
                    v = Ep[q] - h
                    best = v if best is None else min(best, v)
            R[i] = best

        def r_at(z):
            x = (z - hf.w0) / hf.dw
            i0 = max(0, min(hf.n - 2, int(math.floor(x))))
            a, b = R[i0], R[i0 + 1]
            if a is None or b is None:
                return None
            t = min(max(x - i0, 0.0), 1.0)
            return a + (b - a) * t

        segs, buf, changed = [], [], False

        def flush():
            if buf:
                pts = _drop_short(simplify(buf, 0.002), max(2.0 * nr, 0.03), sg)
                segs.extend(Line(a, b) for a, b in zip(pts, pts[1:]))
                buf.clear()

        for seg in ch.segs:
            sp = _dense(seg, 0.02)
            new, hit = [], False
            for z, r in sp:
                v = r_at(z)
                if v is not None and v - sg * r > LIFT_TOL:
                    new.append((z, sg * v))
                    hit = True
                else:
                    new.append((z, r))
            if not hit:
                flush()
                segs.append(seg)
                continue
            changed = True
            for q in new:
                if not buf or math.hypot(q[0] - buf[-1][0], q[1] - buf[-1][1]) > 1e-6:
                    buf.append(q)
        flush()
        if not changed:
            return ch, []
        runs = lifted_runs(hf, E, [max(e, f) if l else e for e, f, l in zip(E, ef, lifted)])
        return _join(segs), runs


SHORT_DIP = 0.01     # mm, see _drop_short (well inside the lift pad)
CORNER_PAD = 0.31    # x nose radius: the opening rounds convex floor corners (turns up to 80 deg)
MAX_DROP_DEG = 80.0  # steepest descent of the lifted pass where the edge model ends
LIFT_PAD = 0.003     # mm, covers linear interpolation of the end-edge floor
CHAIN_TOL = 0.002    # mm, target sampling for the end-edge floor (walls are widened by a cell)


def _join(segs) -> Chain:
    """Chain of ``segs`` with each segment starting where the last ended."""
    out = []
    for sg in segs:
        if out and math.hypot(sg.start[0] - out[-1].end[0], sg.start[1] - out[-1].end[1]) > 1e-6:
            out.append(Line(out[-1].end, sg.start))
        if isinstance(sg, Line) and sg.length < 1e-6:
            continue
        out.append(sg)
    return Chain(out)


def _dense(seg, step):
    """Points along ``seg`` no further apart than ``step`` (chord polylines
    leave long lines as two points; the floor is checked between them too)."""
    n = max(1, int(math.ceil(seg.length / step)))
    return [seg.point_at(k / n) for k in range(n + 1)]


def _drop_short(pts, min_len, sg):
    """Drop vertices next to a segment shorter than ``min_len`` when the
    chord is no more than SHORT_DIP below them (``sg`` = +1 OD: air is +r).
    Concave ones never lower the profile (a notch narrower than the nose
    cannot be followed anyway: its offset would self-intersect); slightly
    convex ones lower it by at most SHORT_DIP, inside the lift pad. Short
    segments would otherwise leave tiny compensation arcs that a controller
    reproduces differently."""
    pts = list(pts)
    k = 1
    while k < len(pts) - 1:
        p0, q, p1 = pts[k - 1], pts[k], pts[k + 1]
        short = min(math.hypot(q[0] - p0[0], q[1] - p0[1]), math.hypot(p1[0] - q[0], p1[1] - q[1])) < min_len
        if short:
            dz = p1[0] - p0[0]
            if abs(dz) > 1e-9:
                chord = p0[1] + (q[0] - p0[0]) / dz * (p1[1] - p0[1])
                safe = sg * (chord - q[1]) >= -SHORT_DIP
            else:
                safe = False
            if safe:
                del pts[k]
                continue
        k += 1
    # a short segment between two longer ones at a convex corner: extend the
    # neighbours to their intersection, which lies on the air side
    k = 1
    while k + 2 < len(pts):
        a, b, c, d = pts[k - 1], pts[k], pts[k + 1], pts[k + 2]
        if math.hypot(c[0] - b[0], c[1] - b[1]) < min_len:
            x = _line_x(a, b, c, d)
            if x is not None and math.hypot(x[0] - b[0], x[1] - b[1]) < min_len:
                dz = c[0] - b[0]
                mid = b[1] + (x[0] - b[0]) / dz * (c[1] - b[1]) if abs(dz) > 1e-9 else None
                if mid is not None and sg * (x[1] - mid) >= -1e-9:
                    pts[k:k + 2] = [x]
                    continue
        k += 1
    return _drop_ambiguous(pts, sg)


POST_ROUND = 0.0015  # mm: worst posted rounding of a point (inch: 1.27 um Z, 0.64 um radius)


def _drop_ambiguous(pts, sg):
    """Drop near-collinear vertices whose turn could change sign once both
    neighbours are rounded by the post (N1 finding, bead-contour line 423):
    under controller compensation a vertex the plan treats as concave (offset
    lines intersected) but the controller sees as convex (an arc rolled
    around it), or the reverse, moves the compensated junction along the
    path by micrometres. A turn smaller than the direction change rounding
    can cause, 2 * POST_ROUND * (1/la + 1/lb), is removed when the chord
    stays within SHORT_DIP of the vertex (the lift pad covers it)."""
    pts = list(pts)
    changed = True
    while changed:
        changed = False
        k = 1
        while k < len(pts) - 1:
            a, q, b = pts[k - 1], pts[k], pts[k + 1]
            la = math.hypot(q[0] - a[0], q[1] - a[1])
            lb = math.hypot(b[0] - q[0], b[1] - q[1])
            if la < 1e-12 or lb < 1e-12:
                del pts[k]
                changed = True
                continue
            cr = ((q[0] - a[0]) * (b[1] - q[1]) - (q[1] - a[1]) * (b[0] - q[0])) / (la * lb)
            dt = ((q[0] - a[0]) * (b[0] - q[0]) + (q[1] - a[1]) * (b[1] - q[1])) / (la * lb)
            turn = abs(math.atan2(cr, dt))
            amb = 2.0 * POST_ROUND * (1.0 / la + 1.0 / lb)
            if turn <= amb:
                from .envelope_check import dist_pt_seg
                if dist_pt_seg(q, a, b) <= SHORT_DIP:
                    del pts[k]
                    changed = True
                    continue
            k += 1
    return pts


def _line_x(a, b, c, d):
    """Intersection of line a-b with line c-d, or None when parallel."""
    r = (b[0] - a[0], b[1] - a[1])
    q = (d[0] - c[0], d[1] - c[1])
    den = r[0] * q[1] - r[1] * q[0]
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * q[1] - (c[1] - a[1]) * q[0]) / den
    return (a[0] + t * r[0], a[1] + t * r[1])


def _merge_runs(runs):
    """Merge per-segment lifted runs that touch along Z (one per pass is enough
    for the message: keep the largest lift per Z span)."""
    out = []
    for r in sorted(runs, key=lambda r: -max(r["w0"], r["w1"])):
        lo, hi = min(r["w0"], r["w1"]), max(r["w0"], r["w1"])
        for o in out:
            olo, ohi = min(o["w0"], o["w1"]), max(o["w0"], o["w1"])
            if lo <= ohi + 0.05 and hi >= olo - 0.05:
                o["w0"], o["w1"] = max(hi, ohi), min(lo, olo)
                if r["lift"] > o["lift"]:
                    o["lift"], o["at"] = r["lift"], r["at"]
                break
        else:
            out.append({"w0": hi, "w1": lo, "lift": r["lift"], "at": r["at"]})
    return out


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


DEV_TOL = 0.002   # mm; below this a deviation is not reported


def comp_off_deviation(target: Chain, centre: Chain, nr: float, air: float, tool,
                       reference: Chain = None) -> list:
    """Overcut and excess of the swept nose disk against ``target``, per
    profile element. For each target sample P with air-side normal n, the
    nearest nose-centre point C at distance d gives: excess d - nr when C is
    on the air side and d > nr, overcut nr - d (air side, d < nr) or
    nr + d (C on the material side). This is the distance to the swept
    edge, a close estimate of the normal deviation except on blends tighter
    than about two nose radii, which are marked uncertain, as is any
    estimate for a tool whose tip has no corner direction (Q0/Q9).

    W1-Q6 (Jacob, PR 13 round): ``max_overcut``/``max_excess`` are the TOTAL
    predicted deviation against the intended geometry; nothing shared is
    subtracted. ``reference`` (the compensated nose-centre path) only feeds
    the diagnostic ``comp_off_excess``/``comp_off_overcut``: the part of the
    deviation attributable to switching compensation off. Samples within a nose radius of the chain ends are skipped
    (lead moves, not the profile, finish there)."""
    rsegs = None
    if reference is not None and len(reference):
        rp = reference.polyline(0.002)
        rsegs = list(zip(rp, rp[1:]))
    ends = (target.start, target.end)
    cpts = centre.polyline(0.002)
    csegs = list(zip(cpts, cpts[1:]))
    sgn = _side_sign(target, air)
    tz, tr = tool.tip_dir() if hasattr(tool, "tip_dir") else (0.0, 0.0)
    centre_tip = abs(tz) < 1e-9 and abs(tr) < 1e-9
    out = []
    for seg in target.segs:
        if isinstance(seg, Arc):
            kind = "blend"
            uncertain = seg.radius < 2 * nr + 1e-9
        else:
            t = seg.tangent_at_start()
            kind = "straight" if (abs(t[0]) < 1e-6 or abs(t[1]) < 1e-6) else "taper"
            uncertain = False
        L = seg.length
        n = max(2, int(math.ceil(L / 0.05)))
        best_o, best_e = (0.0, seg.point_at(0.5)), (0.0, seg.point_at(0.5))
        diag_o = diag_e = 0.0
        for k in range(1, n):            # interior samples: corners belong to the blend
            P = seg.point_at(k / n)
            if min(math.hypot(P[0] - q[0], P[1] - q[1]) for q in ends) < nr:
                continue
            tg = seg._tangent(P) if isinstance(seg, Arc) else seg.tangent_at_start()
            nv = mul(left(tg), sgn)
            d, C = _nearest(P, csegs)
            if dot(sub(C, P), nv) >= 0:
                e = d - nr
            else:
                e = -(d + nr)
            if rsegs is not None:
                dr_, Cr = _nearest(P, rsegs)
                e_ref = dr_ - nr if dot(sub(Cr, P), nv) >= 0 else -(dr_ + nr)
                if e > 0:
                    diag_e = max(diag_e, e - max(e_ref, 0.0))
                else:
                    diag_o = max(diag_o, -e - max(-e_ref, 0.0))
            if e < -best_o[0]:
                best_o = (-e, P)
            if e > best_e[0]:
                best_e = (e, P)
        out.append({"kind": kind, "start": [round(seg.start[0], 4), round(seg.start[1], 4)],
                    "end": [round(seg.end[0], 4), round(seg.end[1], 4)],
                    "max_overcut": round(best_o[0], 4),
                    "overcut_at": [round(best_o[1][0], 4), round(best_o[1][1], 4)],
                    "max_excess": round(best_e[0], 4),
                    "excess_at": [round(best_e[1][0], 4), round(best_e[1][1], 4)],
                    "uncertain": bool(uncertain or centre_tip),
                    # diagnostics only: the share caused by compensation Off
                    "comp_off_overcut": round(max(diag_o, 0.0), 4) if rsegs is not None else None,
                    "comp_off_excess": round(max(diag_e, 0.0), 4) if rsegs is not None else None})
    return out


def _nearest(P, segs):
    best, bc = math.inf, None
    for a, b in segs:
        if min(a[0], b[0]) - best > P[0] or max(a[0], b[0]) + best < P[0]:
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        u = 0.0 if L2 == 0 else max(0.0, min(1.0, ((P[0] - a[0]) * dx + (P[1] - a[1]) * dy) / L2))
        c = (a[0] + u * dx, a[1] + u * dy)
        d = math.hypot(P[0] - c[0], P[1] - c[1])
        if d < best:
            best, bc = d, c
    return best, bc


def _incoming_totals(op, ctx, res, inc, npass, chain, side):
    """X (radial) and Z stock a finish-only profile divides over its cuts
    (R2-Q3). One cut needs no number: it sizes to the profile whatever the
    stock. Manual: the entered X / Z. Auto: measured from the incoming
    material, refused (with the alternatives) when that material is not
    known over the profile. None after a refusal."""
    mode = inc.get("mode", "auto")
    if npass <= 1:
        res.stats["incoming"] = {"mode": mode, "used": False}
        return 0.0, 0.0
    if mode == "manual":
        x, z = inc.get("x"), inc.get("z")
        if x is None and z is None:
            res.findings.append(refuse(op, "FINISH_INCOMING_MANUAL",
                                       f"{npass} finish cuts with Manual incoming stock need the X and Z stock "
                                       "on the part. Enter them, return to Auto, or use one cut.",
                                       actions=["enter X and Z stock", "use Auto", "use one cut"]))
            return None
        res.stats["incoming"] = {"mode": "manual", "used": True, "x": round(2 * (x or 0.0), 4),
                                 "z": round(z or 0.0, 4)}
        return float(x or 0.0), float(z or 0.0)
    got = measure_incoming(ctx.material, chain, side)
    if got["status"] != "known":
        res.findings.append(refuse(
            op, "FINISH_INCOMING_UNKNOWN",
            f"{npass} finish cuts divide the stock on the part, but the incoming material over this profile is "
            f"{got['why']}. Unknown space is not air and is not stock either. Enter Manual X and Z incoming "
            "stock, declare the blank or rough first, or use one finish cut.",
            location=got.get("at"), actions=["enter X and Z stock", "declare a blank", "use one cut"]))
        res.stats["incoming"] = {"mode": "auto", "used": False, "status": got["status"]}
        return None
    res.stats["incoming"] = {"mode": "auto", "used": True, "x": round(2 * got["x"], 4), "z": round(got["z"], 4),
                             "source": "incoming material", "grid": got["grid"]}
    res.findings.append(info(op, "FINISH_INCOMING",
                             f"Finish cuts divide the incoming stock measured from the material: X "
                             f"{2 * got['x']:.3f} ΔØ, Z {got['z']:.3f} (rounded up to the "
                             f"{got['grid']:.3f} mm material grid).", inputs=dict(res.stats["incoming"])))
    return got["x"], got["z"]


def measure_incoming(sec, chain, side) -> dict:
    """Smallest box allowance (X radial ``x``, Z ``z``) that contains the
    incoming material over ``chain``: X from the stock above flat runs of
    the profile, then Z as the least axial dilation that covers the rest.
    Columns of the material section are the resolution; both numbers are
    rounded up (conservative for scheduling: a cut may find slightly less
    stock, never more than the schedule assumed by more than a column).
    ``status``: "known", "unknown" (unknown space above the profile) or
    "none" (no material model)."""
    from ..material.section import CellState
    if sec is None:
        return {"status": "none", "why": "not modelled (no blank or stock is declared)"}
    sg = 1.0 if side == "od" else -1.0
    pl = chain.polyline(0.002)
    zs = [q[0] for q in pl]
    z_lo, z_hi = min(zs), max(zs)
    from ..geometry.entities import polyline_extreme_r_at_z
    cols = []
    bands = _bands(sec)
    for z0, z1, ivs in bands:
        if z1 <= z_lo + 1e-9 or z0 >= z_hi - 1e-9:
            continue
        # the profile's highest point (in u) over the column: conservative
        vals = [polyline_extreme_r_at_z(pl, z, use_max=(side == "od")) for z in (z0, (z0 + z1) / 2, z1)]
        vals += [q[1] for q in pl if z0 <= q[0] <= z1]
        vals = [v for v in vals if v is not None]
        if not vals:
            continue
        pu = max(sg * v for v in vals)
        top = None
        for a, b, st in ivs:
            hi_u = max(sg * a, sg * b)
            if hi_u <= pu + 1e-9:
                continue
            if st is CellState.UNKNOWN:
                return {"status": "unknown", "why": f"unknown at Z{(z0 + z1) / 2:.3f}",
                        "at": ((z0 + z1) / 2, sg * pu)}
            if st is CellState.MATERIAL:
                top = hi_u if top is None else max(top, hi_u)
        lo_vals = [sg * v for v in vals]
        cols.append((z0, z1, pu, min(lo_vals), top))
    if not cols:
        return {"status": "none", "why": "outside the material model"}
    # stock standing in front of the profile's front end (a face): columns
    # ahead while they hold material; it must be covered by the Z allowance
    # of the front face. Unknown space ahead of known stock ends the scan
    # (the face front itself is the face stage's to establish, R2-Q4).
    for z0, z1, ivs in bands:
        if z0 < z_hi - 1e-9:
            continue
        if z0 > z_hi + 20.0:
            break
        tops = [max(sg * a, sg * b) for a, b, st in ivs if st is CellState.MATERIAL]
        if not tops:
            break
        cols.append((z0, z1, NEG, NEG, max(tops)))
    cols.sort(key=lambda c: c[0])
    # the profile's own ends meet stock the profile does not describe (a
    # protected back end, a corner the roughing nose left there): columns
    # within END_SKIP of an end are neither measured nor required, except
    # stock standing in front of the front end (above)
    def inner(c):
        return c[2] <= NEG / 2 or (c[0] >= z_lo + END_SKIP - 1e-9 and c[1] <= z_hi - END_SKIP + 1e-9)
    # X: stock above flat columns (the profile spans less than 2 um in u)
    # (a slope test: N6 columns can be far narrower than the nominal dz, and
    # a 2 um rise over a 1 um column is a 45 degree flank, not a flat)
    dzn = getattr(sec, "dz", 0.05) or 0.05
    flat = [c for c in cols if c[2] > NEG / 2 and c[4] is not None and inner(c)
            and c[2] - c[3] <= 0.002 * max(c[1] - c[0], 1e-9) / dzn]
    x = max([c[4] - c[2] for c in flat] + [0.0])
    # Z: least axial dilation that covers every column's top. A column whose
    # top stands above the profile there is covered by the nearest column
    # whose profile reaches that height; the distance counted is between the
    # two columns' far edges (a face inside a column is located no better
    # than the column), so on a uniform grid of k columns it is (k + 1) dz.
    grid = max((c[1] - c[0] for c in cols), default=sec.dz)
    n = len(cols)
    need = [c[4] - x if (c[4] is not None and inner(c)) else None for c in cols]
    base = [c[2] for c in cols]
    z = 0.0
    # (columns are in Z order; ``base`` NEG = air in front of the profile)
    for i in range(n):
        if need[i] is None or need[i] <= base[i] + 1e-9:
            continue
        best = None
        for step in (1, -1):
            j = i + step
            while 0 <= j < n:
                far = max(cols[i][1], cols[j][1]) - min(cols[i][0], cols[j][0])
                if best is not None and far >= best:
                    break
                if base[j] >= need[i] - 1e-9:
                    best = far
                    break
                j += step
        if best is None:
            z = None
            break
        z = max(z, best)
    if z is None:
        return {"status": "unknown", "why": "not contained by any Z allowance over the profile"}
    return {"status": "known", "x": math.ceil(x * 1e6) / 1e6, "z": round(z, 6), "grid": grid,
            "ends_skipped": END_SKIP}


def _bands(sec):
    """(z0, z1, intervals) in Z order, no wider than the section's nominal
    column ``dz``: the measure below counts its Z allowance in columns. Exact
    columns (N6) are cut into pieces of at most ``dz`` and each interval is
    given as its envelope over the piece (lowest lower boundary, highest
    upper boundary), so a sloped top is never under-measured."""
    if not hasattr(sec, "bands_linear"):
        if hasattr(sec, "bands"):
            return list(sec.bands())
        return [(sec.z_min + i * sec.dz, sec.z_min + (i + 1) * sec.dz, sec.cols[i]) for i in range(sec.n)]
    out = []
    dz = sec.dz
    for z0, z1, ivs in sec.bands_linear():
        w = z1 - z0
        n = max(1, int(math.ceil(w / dz - 1e-9))) if w > 0 else 1
        if n > 20000:          # unbounded columns (ahead / behind the part)
            n = 1
        for j in range(n):
            t0, t1 = j / n, (j + 1) / n
            row = []
            for a0, a1, b0, b1, st in ivs:
                la, lb = a0 + t0 * (a1 - a0), a0 + t1 * (a1 - a0)
                ha, hb = b0 + t0 * (b1 - b0), b0 + t1 * (b1 - b0)
                row.append((min(la, lb), max(ha, hb), st))
            out.append((z0 + t0 * w, z0 + t1 * w, row))
    return out


END_SKIP = 1.0     # mm at each end of a finish-only profile left out of the incoming-stock measure


def _starts_radial(chain, side) -> bool:
    """The chain begins by climbing a face toward air."""
    t0 = chain.segs[0].tangent_at_start()
    return (1.0 if side == "od" else -1.0) * t0[1] > 0.5


def _face_join_start(join, side, chain, ctx):
    """Radius where the joined face cut starts: the inner band limit for OD
    (centre or bore), the outer limit for ID. Entered values first, then the
    incoming stock at the face, then the blank."""
    zf = float(join["z"])
    sec = ctx.material
    blank = ctx.job.setup.blank or {}
    if side == "od":
        d = join.get("d_inner")
        if d is not None:
            return float(d) / 2.0
        if sec is not None:
            ri = sec.radial_extent(zf - 0.05, "id")
            if ri is not None:
                return ri
        return float(blank.get("d_inner") or 0.0) / 2.0
    d = join.get("d_outer")
    if d is not None:
        return float(d) / 2.0
    if sec is not None:
        ro = sec.radial_extent(zf - 0.05, "od")
        if ro is not None:
            return ro
    if blank.get("d_outer"):
        return float(blank["d_outer"]) / 2.0
    return None


ENVELOPE_DW = 0.005   # mm grid for intermediate finish envelopes
ARC_FIT_TOL = 0.0005  # mm: envelope columns within this of one circle post as one arc
LINE_TOL = 0.001      # mm: straight runs simplified (Douglas-Peucker) to this
# extra nose clearance built into an intermediate envelope so that grid
# quantization (one column), arc fitting, line simplification, target arc
# chords and posted rounding (inch: 1.27 um Z, 0.64 um radius) together
# cannot reach into the next cut's allowance; qualify() proves it exactly
ENVELOPE_MARGIN = ENVELOPE_DW + LINE_TOL + ARC_FIT_TOL + 0.0015 + 0.0001


def _envelope_path(chain, side, nr, lx, lz, tool, front=False, r_front=None, margin=ENVELOPE_MARGIN):
    """Nose-centre path of an intermediate finish cut: the profile dilated
    by the remaining stock as an axis-aligned box (Z ``lz`` on surfaces that
    face Z, X ``lx`` on surfaces that face X: never a uniform normal or Z
    shift), then by the nose disk plus ``margin``, limited by the trailing
    end edge. Rounded corners post as arcs, straight runs as simplified
    lines (R2-Q2: prefer analytic lines and arcs); the caller qualifies the
    result exactly (planners/envelope_check.py).
    ``front``: the cut starts with the face in front of the chain, from
    ``r_front`` (the face's band edge) up to the envelope."""
    from .envelope_check import fit_arcs
    sg = 1 if side == "od" else -1
    fr = Frame(sg, 1)
    pl = chain.polyline(0.0005)
    zs = [q[0] for q in pl]
    z_lo, z_hi = min(zs), max(zs)
    m = lz + nr + margin + 1.0
    hf = HeightField(z_lo - m, z_hi + m, ENVELOPE_DW)
    prof = profile_u(hf, fr, [pl])
    raw = [NEG if v is None else v for v in prof]
    if lz > 0:
        # one extra column: a wall between two columns is seen up to one
        # column late, and round(lz / dw) may fall half a column short
        k = int(math.ceil(lz / hf.dw - 1e-9)) + 1
        floor = [max(raw[max(0, i - k):min(hf.n, i + k + 1)]) for i in range(hf.n)]
    else:
        floor = raw
    floor = [v + lx if v > NEG / 2 else v for v in floor]
    rad = nr + margin
    env = hf.dilate_disk(floor, rad) if rad > 0 else list(floor)
    ef, _ = edge_floor(hf, floor, tool, s=sg, h=1)
    if ef is not None:
        env = [max(e, f + margin) if (e > NEG / 2 and f > NEG / 2) else e for e, f in zip(env, ef)]
    w_hi = z_hi + lz + nr + margin if front else z_hi
    pts = []
    for i in range(hf.n - 1, -1, -1):
        w = hf.ws[i]
        if w > w_hi + 1e-9 or w < z_lo - 1e-9 or env[i] <= NEG / 2:
            continue
        pts.append((w, sg * env[i]))
    if len(pts) < 2:
        return None
    if front and r_front is not None:
        top = pts[0]
        if abs(top[1] - r_front) > 1e-6:
            pts.insert(0, (top[0], r_front))
    if side == "od":
        pts = [(z, max(r, 0.0)) for z, r in pts]
    segs = _lines_and_arcs(fit_arcs(pts, ARC_FIT_TOL))
    ch = Chain(segs)
    if tool.hand == "left":
        ch = ch.reversed()
    return ch


def _lines_and_arcs(segs):
    """Douglas-Peucker over each run of consecutive Lines (arcs kept)."""
    out, run = [], []

    def flush():
        if run:
            pts = _dp([run[0].start] + [s.end for s in run], LINE_TOL)
            out.extend(Line(a, b) for a, b in zip(pts, pts[1:]) if math.hypot(b[0] - a[0], b[1] - a[1]) > 1e-9)
            run.clear()
    for s in segs:
        if isinstance(s, Arc):
            flush()
            out.append(s)
        else:
            run.append(s)
    flush()
    return out


def _dp(pts, tol):
    """Douglas-Peucker: every dropped point lies within ``tol`` of the kept
    polyline (so the kept polyline lies within ``tol`` of the original)."""
    if len(pts) < 3:
        return list(pts)
    from .envelope_check import dist_pt_seg
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        best, k = -1.0, None
        for q in range(i + 1, j):
            d = dist_pt_seg(pts[q], pts[i], pts[j])
            if d > best:
                best, k = d, q
        if k is not None and best > tol:
            keep[k] = True
            stack += [(i, k), (k, j)]
    return [p for p, f in zip(pts, keep) if f]
