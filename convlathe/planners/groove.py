"""Grooving (G01, G02) and parting (G06, G07).

Blade convention (contracts.md, W2-Q2): the plan's nose centre is the
**back (-Z, chuck-side) corner** of the blade; the blade extends +Z by
``tool.width``. ``tool.extra["ref_corner"] = "front"`` moves the reference
to the +Z corner. ``Blade`` converts between the blade's physical span
[z_lo, z_hi] and the reference nose-centre z.

Groove feature params (mm): ``z_ref``, ``ref_edge`` front|back|center,
``width``, ``d_floor``, optional ``d_top`` (else stock). Side od|id from the
feature. Op params: ``strategy`` plunge|progressive|staggered, ``step``
(default: blade flat width), ``peck`` (0 = continuous), ``retract``
full|chip_break, ``leave_wall``, ``leave_floor``, ``finish`` (bool),
``feed``, ``rpm``. Lateral cuts are used only when ``tool.lateral``.
A ``profile`` or the trapezoid shorthand (``wall_angle``, ``floor_corner``,
``top_corner``) makes it a profile groove (G05, ``profile_groove.py``).
"""

from __future__ import annotations

import math
from typing import List

from ..plan.moves import CHIP_BREAK, OpResult, Purpose
from ._common import (Frame, MoveBuilder, clearances, defaults, finish_result, info, p, pf,
                      refuse, spindle_for, tool_for, warn)
from ..validation.findings import Finding, Severity
from .base import Planner, register


class Blade:
    def __init__(self, tool):
        self.nr = max(float(tool.nose_radius or 0.0), 0.0)
        self.w = float(tool.width or 0.0)
        self.ref = tool.blade_ref() if hasattr(tool, "blade_ref") else "back"
        self.front = self.ref == "front"

    def ref_z(self, z_lo: float) -> float:
        """Reference z that puts the blade's -Z side at ``z_lo``."""
        if self.ref == "center":
            return z_lo + self.w / 2.0
        return z_lo + self.w - self.nr if self.front else z_lo + self.nr

    def lo_of(self, zc: float) -> float:
        if self.ref == "center":
            return zc - self.w / 2.0
        return zc - self.w + self.nr if self.front else zc - self.nr

    @property
    def flat(self) -> float:
        return max(self.w - 2 * self.nr, 0.0)


def _top_r(op, ctx, side, z_lo, z_hi, fallback):
    """Stock surface over the groove (radius): OD max / ID min, plus source."""
    sec = ctx.material
    if sec is not None:
        vals = []
        z = z_lo
        while z <= z_hi + 1e-9:
            v = sec.radial_extent(z, side)
            if v is not None:
                vals.append(v)
            z += 0.25
        if vals:
            return (max(vals) if side == "od" else min(vals)), "material section"
    if fallback is not None:
        return float(fallback) / 2.0, "parameter"
    blank = ctx.job.setup.blank or {}
    key = "d_outer" if side == "od" else "d_inner"
    if blank.get(key):
        return float(blank[key]) / 2.0, "setup blank"
    return None, "unknown"


def _entry_z(ctx):
    """Z of the face an ID tool enters from: material front, else blank front."""
    sec = ctx.material
    if sec is not None and sec.z_front() is not None:
        return sec.z_front()
    zf = (ctx.job.setup.blank or {}).get("z_front")
    return float(zf) if zf is not None else None


def _plunge(mb, w, u_top, u_bot, feed, peck, mode, cb, clr):
    """Plunge at w from clearance above u_top to u_bot (cut frame), pecking."""
    mb.rapid(w, u_top + clr, Purpose.LINK)
    if peck <= 1e-9:
        mb.feed(w, u_bot, feed, Purpose.CUT)
    else:
        cur = u_top
        mb.feed(w, u_top, feed, Purpose.ENTRY)
        while cur > u_bot + 1e-9:
            nxt = max(u_bot, cur - peck)
            mb.feed(w, nxt, feed, Purpose.CUT)
            if nxt <= u_bot + 1e-9:
                break
            if mode == "full":
                mb.rapid(w, u_top + clr, Purpose.LINK)
                mb.rapid(w, nxt + cb, Purpose.LINK)
            else:
                # chip break: straight back along the cut, then continue it
                mb.rapid(w, nxt + cb, Purpose.LINK, tag=CHIP_BREAK)
            cur = nxt
    mb.rapid(w, u_top + clr, Purpose.EXIT)


@register("groove", "Groove")
class Groove(Planner):

    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id, spindle=spindle_for(op, ctx))
        tool = tool_for(op, ctx)
        if tool is None or not tool.width:
            res.findings.append(refuse(op, "NO_TOOL", "Grooving needs a tool with a blade width."))
            return res
        res.tool_number = tool.number
        feat = next((ctx.job.feature(f) for f in op.feature_ids if ctx.job.feature(f)), None)
        if feat is None or feat.kind != "groove":
            res.findings.append(refuse(op, "NO_GEOMETRY", "Grooving needs a groove feature."))
            return res
        g = dict(feat.params)
        from ..threads.pd_target import relief_state
        rf, why = relief_state(ctx.job, feat)
        if rf is not None:
            g["d_floor"] = rf           # thread relief follows the thread's resolved root (T7)
        elif why:
            # a linked relief never falls back to its saved floor (Codex T7 follow-up)
            res.findings.append(refuse(op, "THREAD_RELIEF_UNRESOLVED",
                                       f"The thread relief follows the thread's finished root, which is "
                                       f"unresolved: {why}."))
            return res
        side = feat.side if feat.side in ("od", "id", "face") else "od"
        if side == "face":
            from .face_groove import plan_face_groove
            return plan_face_groove(op, ctx, tool, feat, res)
        if side == "id" and not tool.internal:
            res.findings.append(refuse(op, "TOOL_SIDE", f"T{tool.number} is not an internal grooving tool."))
            return res
        if side == "od" and tool.internal:
            res.findings.append(refuse(op, "TOOL_SIDE", f"T{tool.number} is an internal tool."))
            return res
        bl = Blade(tool)
        from .profile_groove import is_profile_groove, plan_profile_groove
        if is_profile_groove(g):
            return plan_profile_groove(op, ctx, tool, feat, res, bl, side, _top_r)
        width = float(g["width"])
        ref = g.get("ref_edge", "front")
        zr = float(g["z_ref"])
        z_lo = {"front": zr - width, "back": zr, "center": zr - width / 2}.get(ref, zr - width)
        z_hi = z_lo + width
        r_floor = float(g["d_floor"]) / 2.0
        r_top, src = _top_r(op, ctx, side, z_lo, z_hi, g.get("d_top", p(op, "stock_d")))
        if r_top is None:
            res.findings.append(refuse(op, "STOCK_UNKNOWN", "Groove top diameter is unknown (d_top, "
                                       "stock_d, blank or material section)."))
            return res
        res.stats["stock_source"] = src
        fr = Frame.make(side, None)
        s = fr.s
        u_top, u_floor = s * r_top, s * r_floor
        if u_floor >= u_top - 1e-9:
            res.findings.append(info(op, "NOTHING_TO_CUT", "Groove floor is at or above the stock."))
            return res
        if width < bl.w - 1e-9:
            res.findings.append(refuse(op, "BLADE_TOO_WIDE", f"Groove {width:.3f} is narrower than the "
                                       f"{bl.w:.3f} blade.", feature_id=feat.id,
                                       actions=["choose a narrower blade"]))
            return res
        from .capacity import check_min_bore, check_penetration
        ok = check_penetration(op, tool, res, abs(r_top - r_floor), "radial", "Groove plunge",
                               location=(z_hi, r_floor), feature_id=feat.id)
        if side == "id":
            entry = _entry_z(ctx)
            ok = check_min_bore(op, tool, res, 2 * r_top, location=(z_hi, r_top), feature_id=feat.id) and ok
            if entry is not None:
                ok = check_penetration(op, tool, res, entry - z_lo, "axial", "ID groove reach",
                                       location=(z_lo, r_top), feature_id=feat.id) and ok
        if not ok:
            return res
        corners = dict(g.get("corners") or {})
        top_ch = float(corners.pop("top_chamfer", corners.pop("chamfer", 0.0)) or 0.0)
        if corners:
            res.findings.append(info(op, "CORNERS_LEFT", "Only top-edge chamfers are cut by the groove "
                                     f"operation; {', '.join(sorted(corners))} left for another operation.",
                                     feature_id=feat.id))

        lateral = bool(tool.lateral)
        want_finish = bool(p(op, "finish", lateral))
        lw = pf(op, "leave_wall", 0.0 if not want_finish else 0.1)
        lf = pf(op, "leave_floor", 0.0 if not want_finish else 0.1)
        if want_finish and not lateral and (lw > 0 or lf > 0):
            res.findings.append(info(op, "FINISH_BY_PLUNGE", f"T{tool.number} is not rated for lateral "
                                     "cuts: walls and floor are finished by plunging to size instead."))
            lw = lf = 0.0
            want_finish = False
        lw_cut, lf_cut = lw, lf
        feed = pf(op, "feed", 0.05)
        peck = pf(op, "peck", 0.0)
        mode = str(p(op, "retract", "chip_break")).lower()
        cb = pf(op, "chip_break", 0.2)
        clr_r, _ = clearances(op, ctx)
        strategy = str(p(op, "strategy", "plunge" if abs(width - bl.w) < 1e-6 else "progressive")).lower()

        # reference positions that keep the blade inside the (left) walls
        zc_lo = bl.ref_z(z_lo + lw_cut)
        zc_hi = bl.ref_z(z_hi - lw_cut - bl.w)
        if zc_hi < zc_lo - 1e-9:
            res.findings.append(refuse(op, "BLADE_TOO_WIDE", "Wall leave leaves less than one blade width.",
                                       feature_id=feat.id))
            return res
        step = pf(op, "step", bl.flat if bl.flat > 0 else bl.w * 0.5)
        step = min(step, bl.w)
        span = zc_hi - zc_lo
        n = 1 if span < 1e-9 else int(math.ceil(span / step - 1e-9)) + 1
        zs = [zc_hi - span * i / (n - 1) for i in range(n)] if n > 1 else [zc_hi]
        if strategy == "staggered" and n > 2:
            order = zs[0::2] + zs[1::2]
        elif strategy == "plunge" and n > 1:
            res.findings.append(info(op, "STRATEGY", f"Groove wider than the blade: {n} plunges."))
            order = zs
        else:
            order = zs
        if bl.flat > 0 and step > bl.flat + 1e-9:
            res.findings.append(warn(op, "SCALLOP", f"Step {step:.3f} exceeds the blade flat {bl.flat:.3f}: "
                                     "the floor keeps ribs between plunges."))

        u_bot = u_floor + lf_cut + bl.nr
        u_start = u_top + bl.nr
        mb = MoveBuilder(fr, op.id, "computer")
        mb.rapid(order[0], u_start + clr_r, Purpose.APPROACH)
        for zc in order:
            mb.new_pass()
            _plunge(mb, zc, u_start, u_bot, feed, peck, mode, cb, clr_r)

        if want_finish and (lw > 0 or lf > 0):
            u_fin = u_floor + bl.nr
            zf_hi = bl.ref_z(z_hi - bl.w)
            zf_lo = bl.ref_z(z_lo)
            mid = (zf_hi + zf_lo) / 2.0
            ffeed = pf(op, "finish_feed", feed)
            # front wall down, floor toward the middle
            mb.new_pass()
            mb.rapid(zf_hi, u_start + clr_r, Purpose.LINK)
            mb.feed(zf_hi, u_fin, ffeed, Purpose.CUT)
            mb.feed(mid, u_fin, ffeed, Purpose.CUT)
            mb.rapid(mid, u_start + clr_r, Purpose.EXIT)
            # back wall down, floor toward the middle
            mb.new_pass()
            mb.rapid(zf_lo, u_start + clr_r, Purpose.LINK)
            mb.feed(zf_lo, u_fin, ffeed, Purpose.CUT)
            mb.feed(mid, u_fin, ffeed, Purpose.CUT)
            mb.rapid(mid, u_start + clr_r, Purpose.EXIT)
        diag_ok = lateral or bool(p(op, "chamfer_diagonal", False))
        if top_ch > 1e-9 and not diag_ok:
            # W1-Q9: no automatic diagonal moves with a plunge-only blade; the
            # requested chamfer stays in the geometry as a reported residual
            res.findings.append(Finding(
                "CHAMFER_RESIDUAL", Severity.WARNING,
                f"T{tool.number} is plunge-only, so the {top_ch:g} mm top chamfers are not cut and "
                "remain as residual material.", op_id=op.id,
                location=(z_hi, r_top), feature_id=feat.id,
                actions=["Change tool (lateral-rated blade or turning tool)", "Create cleanup operation",
                         "Accept residual", "Allow diagonal blade move (chamfer_diagonal)"]))
        if top_ch > 1e-9 and diag_ok:
            # Edge preparation (Q17): 45 deg chamfers on both top edges, cut by
            # the blade corner on that side. The groove is already open, so
            # each chamfer is a short combined Z/X feed into air plus the edge.
            k = bl.nr / math.sqrt(2.0)
            flat = bl.w - 2 * bl.nr
            cfeed = pf(op, "chamfer_feed", feed)
            # front (+Z) edge: +Z corner nose, offset toward (-z, +u)
            zf0, uf0 = z_hi + top_ch - k, u_top + k
            zf1, uf1 = z_hi - k, u_top - top_ch + k
            ref = (lambda zn: bl.ref_z(zn + bl.nr - bl.w))
            mb.new_pass()
            mb.rapid(ref(zf0), u_start + clr_r, Purpose.LINK)
            mb.feed(ref(zf0), uf0, cfeed, Purpose.ENTRY)
            mb.feed(ref(zf1), uf1, cfeed, Purpose.CUT)
            mb.rapid(ref(zf1), u_start + clr_r, Purpose.EXIT)
            # back (-Z) edge: -Z corner nose, offset toward (+z, +u)
            zb0, ub0 = z_lo - top_ch + k, u_top + k
            zb1, ub1 = z_lo + k, u_top - top_ch + k
            refb = (lambda zn: bl.ref_z(zn - bl.nr))
            mb.new_pass()
            mb.rapid(refb(zb0), u_start + clr_r, Purpose.LINK)
            mb.feed(refb(zb0), ub0, cfeed, Purpose.ENTRY)
            mb.feed(refb(zb1), ub1, cfeed, Purpose.CUT)
            mb.rapid(refb(zb1), u_start + clr_r, Purpose.EXIT)
            if not lateral:
                res.findings.append(info(op, "CHAMFER_LATERAL", f"T{tool.number} cuts the {top_ch:g} mm edge "
                                         "chamfers with a light combined move, as requested."))
        res.stats.update({"plunges": len(order), "strategy": strategy, "z_lo": z_lo, "z_hi": z_hi,
                          "leave_wall": lw, "leave_floor": lf, "finish": want_finish})
        return finish_result(res, mb)


@register("part", "Part off")
class Part(Planner):
    """Params: ``z`` with ``datum`` finished_face (the parted part's back
    face, i.e. the blade's +Z side) | front (blade +Z side) | back (blade -Z
    side) | center; ``d_stop`` web diameter (0 = to centre); ``chamfer``
    on the part's back edge; ``feed_reduce_d`` and ``feed_reduce`` (factor);
    ``overtravel`` past the axis by the blade bottom (never the nose centre);
    ``separation_pause`` (default from the profile); ``peck``.
    """

    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id, spindle=spindle_for(op, ctx))
        tool = tool_for(op, ctx)
        if tool is None or not tool.width:
            res.findings.append(refuse(op, "NO_TOOL", "Parting needs a blade with a width."))
            return res
        if tool.internal:
            res.findings.append(refuse(op, "TOOL_SIDE", "Parting needs an external blade."))
            return res
        res.tool_number = tool.number
        bl = Blade(tool)
        if p(op, "z") is None:
            res.findings.append(refuse(op, "NO_GEOMETRY", "Parting needs a Z position."))
            return res
        z = pf(op, "z", 0.0)
        datum = str(p(op, "datum", "finished_face")).lower()
        if datum in ("finished_face", "front"):
            z_lo = z - bl.w - pf(op, "face_leave", 0.0)
        elif datum == "back":
            z_lo = z
        elif datum == "center":
            z_lo = z - bl.w / 2
        else:
            res.findings.append(refuse(op, "DATUM", f"Unknown parting datum {datum!r}."))
            return res
        zc = bl.ref_z(z_lo)
        r_top, src = _top_r(op, ctx, "od", z_lo, z_lo + bl.w, p(op, "stock_d"))
        if r_top is None:
            res.findings.append(refuse(op, "STOCK_UNKNOWN", "Stock diameter at the parting position is unknown."))
            return res
        res.stats["stock_source"] = src
        # W1-Q8: the bore is judged across the whole kerf, not at one sample;
        # any column without a bore means the blade must reach the axis there
        r_bore = 0.0
        if ctx.material is not None:
            n = max(3, int(bl.w / max(getattr(ctx.material, "dz", 0.1), 1e-3)) + 1)
            samples = [ctx.material.radial_extent(z_lo + bl.w * k / (n - 1), "id") for k in range(n)]
            if samples and all(ri is not None and ri > 1e-6 for ri in samples):
                r_bore = min(samples)
        elif (ctx.job.setup.blank or {}).get("d_inner"):
            r_bore = float(ctx.job.setup.blank["d_inner"]) / 2.0
        d_stop = pf(op, "d_stop", 0.0)
        full = d_stop <= 2 * r_bore + 1e-9
        # overtravel is measured at the blade bottom past the bore or axis; it
        # is resolved against the edge geometry and travel, never clamped
        overtravel = pf(op, "overtravel", 0.1)
        if overtravel < 0:
            res.findings.append(refuse(op, "OVERTRAVEL", "Overtravel must be zero or positive."))
            return res
        if full:
            r_end = (r_bore - overtravel if r_bore > 0 else -overtravel) + bl.nr
        else:
            r_end = d_stop / 2.0 + bl.nr
        if full and r_bore <= 0 and r_end < 0:
            # nose centre below the axis: the blade's far corner would cut
            # with the wrong side of the edge
            res.findings.append(refuse(op, "OVERTRAVEL_UNSUPPORTED",
                                       f"Overtravel {overtravel:.3f} mm past centre puts the blade's "
                                       f"nose centre {-r_end:.3f} mm below the axis (nose radius "
                                       f"{bl.nr:.3f} mm). Use at most {bl.nr:.3f} mm.",
                                       location=(zc, r_end)))
            return res
        x_lo = (getattr(ctx.profile, "x_limits_r_mm", None) or (None,))[0]
        from .capacity import check_penetration
        if not check_penetration(op, tool, res, r_top - (r_end - bl.nr), "radial", "Part-off",
                                 location=(zc, r_end)):
            return res
        if x_lo is not None and r_end - bl.nr < x_lo - 1e-9:
            res.findings.append(refuse(op, "OUTSIDE_TRAVEL",
                                       f"The blade bottom would reach r {r_end - bl.nr:.3f} mm, past "
                                       f"the X travel limit {x_lo:.3f} mm (radius).",
                                       location=(zc, r_end)))
            return res
        feed = pf(op, "feed", 0.04)
        rd = p(op, "feed_reduce_d")
        factor = pf(op, "feed_reduce", 0.5)
        clr_r, _ = clearances(op, ctx)
        peck = pf(op, "peck", 0.0)
        cb = pf(op, "chip_break", 0.2)
        ch = pf(op, "chamfer", 0.0)

        fr = Frame(1, 1)
        mb = MoveBuilder(fr, op.id, "computer")
        r_start = r_top + bl.nr
        mb.rapid(zc, r_start + clr_r, Purpose.APPROACH)
        if ch > 0 and not (tool.lateral or p(op, "chamfer_diagonal", False)):
            res.findings.append(Finding(
                "CHAMFER_RESIDUAL", Severity.WARNING,
                f"T{tool.number} is plunge-only, so the {ch:g} mm back-edge chamfer is not cut and "
                "remains on the part.", op_id=op.id, location=(zc, r_start),
                actions=["Change tool", "Create cleanup operation", "Accept residual",
                         "Allow diagonal blade move (chamfer_diagonal)"]))
            ch = 0.0
        if ch > 0:
            # pre-groove a little deeper than the chamfer, then cut the chamfer
            # with the blade's +Z corner moving diagonally onto the part edge
            mb.new_pass()
            _plunge(mb, zc, r_start, r_start - ch - 0.2, feed, 0.0, "full", cb, clr_r)
            mb.rapid(zc + ch, r_start + clr_r, Purpose.LINK)
            mb.feed(zc + ch, r_start, feed, Purpose.ENTRY)
            mb.feed(zc, r_start - ch, feed, Purpose.CUT)
            mb.rapid(zc, r_start + clr_r, Purpose.LINK)
            if not tool.lateral:
                res.findings.append(info(op, "CHAMFER_DIAGONAL", "The chamfer is cut with a diagonal "
                                         "blade move, as requested."))
        mb.new_pass()
        r_red = float(rd) / 2.0 + bl.nr if rd else None
        segments = []
        if r_red is not None and r_end < r_red < r_start:
            segments = [(r_red, feed), (r_end, feed * factor)]
        else:
            segments = [(r_end, feed)]
        mb.rapid(zc, r_start + clr_r, Purpose.LINK)
        cur = r_start
        for target, f in segments:
            if peck > 1e-9:
                while cur > target + 1e-9:
                    nxt = max(target, cur - peck)
                    mb.feed(zc, nxt, f, Purpose.CUT)
                    if nxt > target + 1e-9:
                        mb.rapid(zc, nxt + cb, Purpose.LINK, tag=CHIP_BREAK)
                    cur = nxt
            else:
                mb.feed(zc, target, f, Purpose.CUT)
                cur = target
        state = _separation_state(ctx, tool, mb.moves, z_lo + bl.w)
        if full:
            # intended complete cutoff keeps the program pause (default)
            pause = p(op, "separation_pause", defaults(ctx).get("separation_pause", True))
            mb.event({"type": "separation", "pause": bool(pause), "z": z_lo + bl.w,
                      "intent": "cutoff", "predicted": state,
                      "message": "Part separates here"})
            if state == "connected":
                res.findings.append(warn(op, "SEPARATION_NOT_PREDICTED",
                                         "A complete cutoff is intended but the material model still "
                                         "connects the part across the kerf.", location=(zc, r_end)))
            elif state == "uncertain":
                res.findings.append(warn(op, "SEPARATION_UNCERTAIN",
                                         "Connectivity across the kerf touches unknown material; "
                                         "separation cannot be confirmed.", location=(zc, r_end)))
        else:
            if state == "separated":
                res.findings.append(warn(op, "WEB_SEPARATES",
                                         f"A web of Ø{d_stop:.3f} is planned but the material model "
                                         "predicts the part comes loose (no web remains in the kerf).",
                                         location=(zc, r_end)))
            else:
                res.findings.append(info(op, "WEB_LEFT", f"Parting stops at Ø{d_stop:.3f}: the part "
                                         "stays attached by a web (no separation event)."))
        mb.rapid(zc, r_start + clr_r, Purpose.EXIT)
        res.stats.update({"z_lo": z_lo, "z_hi": z_lo + bl.w, "full": full, "r_end": r_end,
                          "datum": datum, "bore_r": r_bore, "separation": state,
                          "intent": "cutoff" if full else "web"})
        return finish_result(res, mb)


def _separation_state(ctx, tool, moves, z_front_of_kerf: float) -> str:
    """W1-Q8: predicted connectivity after the planned cut, from the shared
    material model: separated | connected | uncertain (no material model)."""
    sec = getattr(ctx, "material", None)
    if sec is None or not hasattr(sec, "bodies"):
        return "uncertain"
    try:
        trial = sec.copy()
        trial.apply([m for m in moves if m.is_motion()], tool)
        bodies = trial.bodies()
    except Exception:              # pragma: no cover - the model is advisory here
        return "uncertain"
    front = [b for b in bodies if b.z0 >= z_front_of_kerf - 2 * trial.dz]
    if any(b.status == "uncertain" for b in front):
        return "uncertain"
    if any(b.status == "detached" for b in front):
        return "separated"
    return "connected"
