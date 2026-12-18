"""Facing (T01; UX review 5.2 "Facing and order of cuts", "Face stock").

One face definition serves the standalone Face toolpath and the face
integrated in an OD / ID Profile (model/profile_op.py).

Params (mm): ``z`` finished face Z, ``d_outer`` / ``d_inner`` the diameter
band (``d_inner`` 0 = Center Ø0; empty = inferred, source reported),
``doc`` Z step, ``leave_z`` Z stock left by roughing for the finish cut
(legacy ``finish_leave``), ``stage`` "both" (standalone default: rough then
finish), "rough" or "finish", ``passes`` / ``final_z`` / ``spring`` for the
finish cuts, ``feed``, ``rpm``, ``direction`` "inward" (OD tool, toward the
axis or bore; default) or "outward" (internal tool, from the bore out).

Stock front (``stock_front``): None = **Auto**, the most forward remaining
material *within the selected band* at entry to this stage (a boss outside
the band adds no passes). Unknown space in front of the known material
leaves the front **Unknown**: one pass at the target with a notice, no
invented schedule (legacy ``z_stock`` still supplies a front then). A
number = **measured** front, declared once to the incoming stock by the
job planner (``declare_front``) before scheduling, entry, validation and
preview; discarding modeled material needs ``confirm_discard``.

Material to remove = max(0, front - z). Rough removal = max(0, front - z -
leave); thinner stock than the leave skips roughing and reports the actual
stock left (no hidden sizing cut). A front at the target is an already
finished plane; a front behind it is missing stock: neither gets automatic
air passes (explicit spring passes still run).

Passes cut at the nose-centre height ``z_pass + nr`` across the band; after
each pass the tool pulls off +Z by the axial clearance and returns outside
the band with a rapid.
"""

from __future__ import annotations

from typing import Optional, Tuple

from ..plan.moves import OpResult, Purpose
from ._common import (Frame, MoveBuilder, clearances, depth_schedule, finish_result, info, p,
                      pf, refuse, spindle_for, tool_for, warn)
from .base import Planner, register

GRID_SNAP = 0.06      # snap a section front to a declared front within one column


def band_front(sec, r_in: float, r_out: float, z_floor: float) -> Tuple[Optional[float], str, Optional[float]]:
    """Most forward material front within the radial band [r_in, r_out].

    Returns (front, status, known) with status "material" (front found, no
    unknown space in front of it inside the band), "unknown" (unknown space
    in the band in front of the known material or of the target; ``known``
    is the known material front or None) or "empty" (no material and no
    unknown space in the band in front of ``z_floor``)."""
    from ..material.section import CellState
    unknown_above = False
    for i in range(sec.n - 1, -1, -1):
        z0 = sec.z_min + i * sec.dz
        z1 = z0 + sec.dz
        hit_m = hit_u = False
        for a, b, s in sec.cols[i]:
            if b <= r_in + 1e-9 or a >= r_out - 1e-9:
                continue
            if s is CellState.MATERIAL:
                hit_m = True
            elif s is CellState.UNKNOWN:
                hit_u = True
        if hit_m:
            return z1, ("unknown" if unknown_above else "material"), z1
        if hit_u and z1 > z_floor + 1e-9:
            unknown_above = True     # unknown space behind the target cannot move the front forward
    return None, ("unknown" if unknown_above else "empty"), None


def declare_front(sec, z_meas: float, z_target: float, r_in: float, r_out: float, confirm: bool):
    """Apply a measured stock front to the incoming section within the band
    (once, by the job planner). Returns (applied, discarded, added) where
    ``discarded`` is True when modeled material in front of ``z_meas`` was
    (or, without ``confirm``, would be) treated as air, and ``added`` when
    unknown space behind it became declared material. Known empty space is
    never refilled; bores and neighbouring stock outside the band stay."""
    from ..material.section import CellState
    discard = False
    for i in range(sec.n):
        zc = sec.col_z(i)
        if zc <= z_meas:
            continue
        for a, b, s in sec.cols[i]:
            if s is CellState.MATERIAL and b > r_in + 1e-9 and a < r_out - 1e-9:
                discard = True
                break
        if discard:
            break
    if discard and not confirm:
        return False, True, False
    added = False
    for i in range(sec.n):
        zc = sec.col_z(i)
        if zc > z_meas:
            sec._set(i, r_in, r_out, CellState.AIR)
        elif zc >= min(z_target, z_meas) - 1e-9:
            new = []
            for a, b, s in sec.cols[i]:
                lo, hi = max(a, r_in), min(b, r_out)
                if s is CellState.UNKNOWN and hi > lo:
                    new.append((lo, hi))
            for lo, hi in new:
                sec._set(i, lo, hi, CellState.MATERIAL)
                added = True
    return True, discard, added


@register("face", "Face")
class Face(Planner):

    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id, spindle=spindle_for(op, ctx))
        tool = tool_for(op, ctx)
        if tool is None:
            res.findings.append(refuse(op, "NO_TOOL", "Facing needs a tool."))
            return res
        direction = str(p(op, "direction", "outward" if tool.internal else "inward")).lower()
        if tool.internal and direction != "outward":
            res.findings.append(refuse(op, "TOOL_SIDE", f"T{tool.number} is an internal tool; it can face "
                                       "only outward from the bore."))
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
        stage = str(p(op, "stage", "both")).lower()
        leave = p(op, "leave_z")
        leave = pf(op, "finish_leave", 0.0) if leave is None else float(leave)
        leave = max(0.0, leave)
        sec = ctx.material
        blank = ctx.job.setup.blank or {}

        # ---- band (inferred limits are shown with their source) -------------
        src_d = {}
        d_outer = p(op, "d_outer", fp.get("d_outer"))
        if d_outer is not None:
            src_d["outer"] = "entered"
        if d_outer is None and sec is not None:
            ext = [sec.radial_extent(zz, "od") for zz in (z - 0.05, z + 0.05, z + 0.5)]
            ext = [e for e in ext if e is not None]
            if ext:
                d_outer, src_d["outer"] = 2 * max(ext), "stock at the face"
        if d_outer is None:
            d_outer = blank.get("d_outer") or p(op, "stock_d")
            if d_outer is not None:
                src_d["outer"] = "setup blank" if blank.get("d_outer") else "operation stock_d"
        if d_outer is None:
            res.findings.append(refuse(op, "STOCK_UNKNOWN", "Facing needs an outer diameter "
                                       "(Outer Ø, a face feature, a blank or known stock)."))
            return res
        d_in = p(op, "d_inner", fp.get("d_inner"))
        if d_in is not None:
            src_d["inner"] = "entered" if float(d_in) > 0 else "Center (Ø0)"
        else:
            d_in, src_d["inner"] = 0.0, "Center (Ø0)"
            if sec is not None:
                ri = sec.radial_extent(z - 0.05, "id")
                if ri is not None and ri > 1e-6:
                    d_in, src_d["inner"] = 2 * ri, "bore in the stock at the face"
            elif blank.get("d_inner"):
                d_in, src_d["inner"] = float(blank["d_inner"]), "setup blank bore"
        d_inner = float(d_in or 0.0)
        r_in, r_out = d_inner / 2.0, float(d_outer) / 2.0
        if r_out <= r_in + 1e-6:
            res.findings.append(refuse(op, "FACE_BAND", f"The face band Ø{d_inner:.3f} to Ø{2 * r_out:.3f} "
                                       "is empty."))
            return res
        if direction == "outward" and r_in <= nr + 1e-6:
            res.findings.append(refuse(op, "FACE_BAND", f"T{tool.number} faces outward from a bore, but the "
                                       "band has no bore to start in."))
            return res

        # ---- stock front: Auto or measured ----------------------------------
        measured = p(op, "stock_front")
        unknown = False
        if measured is not None:
            front, src = float(measured), "measured"
            if p(op, "_declare_front", True):
                # applied once to the incoming stock by the job planner
                res.stats["declare_front"] = {"z": front, "z_target": z, "r_in": r_in, "r_out": r_out,
                                              "confirm": bool(p(op, "confirm_discard", False))}
        else:
            front, src = None, "Auto"
            if sec is not None:
                f0, status, known = band_front(sec, r_in, r_out, z)
                if status == "material":
                    front = _snap(f0, ctx.job)
                    src = "Auto: remaining stock in the band"
                elif status == "empty":
                    front, src = None, "Auto: no stock in the band"
                else:
                    unknown = True
                    src = "Auto: Unknown" + (f" (known stock to Z{_snap(known, ctx.job):.3f})" if known is not None else "")
                    if known is not None:
                        res.stats["known_front"] = round(_snap(known, ctx.job), 4)
            elif blank.get("z_front") is not None:
                front, src = float(blank["z_front"]), "Auto: setup blank"
            else:
                unknown = True
                src = "Auto: Unknown"
            if unknown and p(op, "z_stock") is not None:
                front, src, unknown = float(p(op, "z_stock")), "operation z_stock", False

        res.stats.update({"stock_source": src, "band": [round(2 * r_in, 4), round(2 * r_out, 4)],
                          "band_source": src_d, "stage": stage,
                          # R6-Q5: what the inspector shows next to Stock front Z
                          "auto_status": ("measured" if measured is not None else "unknown" if unknown
                                          else "empty" if front is None else "material")})

        # ---- schedule ------------------------------------------------------
        rough_levels, finish_levels = [], []
        spring = max(0, int(pf(op, "spring", 0)))
        if unknown:
            # R2-Q4: unknown space is not air. Say why Auto cannot rough, what
            # the single pass assumes, and where the measured front goes.
            kf = res.stats.get("known_front")
            where = (f"in front of the known stock at Z{kf:.3f}" if kf is not None else f"in front of Z{z:.3f}")
            res.findings.append(info(
                op, "STOCK_ASSUMED",
                f"Auto cannot rough the face: the space {where} in the face band Ø{2 * r_in:.3f}-"
                f"Ø{2 * r_out:.3f} is unknown, not air, so the stock front is not established. One pass at "
                f"Z{z:.3f} is planned, which assumes no more than one cut of stock is there. Enter the measured "
                "stock front (Stock front Z) or declare the blank to rough the face.",
                actions=["enter measured front", "declare a blank"],
                inputs={"assumption": "single pass", "z": z, "known_front": kf}))
            res.stats["material_to_remove"] = None
            if stage in ("both", "finish"):
                finish_levels = [z]
            elif stage == "rough":
                res.stats["approach_unverified"] = True
        elif front is None:
            res.findings.append(warn(op, "FACE_NO_STOCK", f"No stock in the face band Ø{2 * r_in:.3f}-"
                                     f"Ø{2 * r_out:.3f} in front of Z{z:.3f}: nothing to face.",
                                     actions=["check the stock", "enter measured front"]))
            res.stats["material_to_remove"] = 0.0
        else:
            remove = max(0.0, front - z)
            res.stats["stock_front"] = round(front, 4)
            res.stats["material_to_remove"] = round(remove, 4)
            if front < z - 1e-6:
                res.findings.append(warn(op, "FACE_STOCK_SHORT", f"The stock front Z{front:.3f} is behind the "
                                         f"finished face Z{z:.3f}: {z - front:.3f} mm of stock is missing.",
                                         location=(front, r_out)))
            elif remove <= 1e-6:
                res.findings.append(info(op, "FACE_ALREADY_FINISHED", f"The face is already at Z{z:.3f}."))
            else:
                rough_total = max(0.0, remove - leave)
                actual_leave = remove - rough_total
                if stage in ("both", "rough"):
                    if rough_total > 1e-6:
                        depths, notes = depth_schedule(rough_total, doc, p(op, "depth_mode", "equal"),
                                                       pf(op, "min_doc", 0.0))
                        for n in notes:
                            res.findings.append(info(op, "DEPTH_SCHEDULE", n))
                        zc = front
                        for d in depths:
                            zc -= d
                            rough_levels.append(zc)
                    if actual_leave < leave - 1e-6:
                        res.findings.append(info(op, "FACE_LEAVE_ACTUAL",
                                                 f"Only {remove:.3f} mm of stock in front of the face, less than "
                                                 f"the {leave:.3f} mm Z leave: no rough face cut; "
                                                 f"{actual_leave:.3f} mm is left for finishing."))
                    res.stats["leave_actual"] = round(actual_leave, 4)
                if stage == "finish":
                    finish_levels = _finish_levels(op, res, z, remove)
                elif stage == "both" and (actual_leave > 1e-9 or not rough_levels):
                    finish_levels = _finish_levels(op, res, z, actual_leave)
        if spring and (finish_levels or (stage in ("both", "finish") and front is not None)):
            finish_levels = finish_levels + [z] * spring
        levels = [(zl, "rough") for zl in rough_levels] + [(zl, "finish") for zl in finish_levels]
        res.stats.update({"levels": [round(v, 4) for v, _ in levels],
                          "rough_levels": [round(v, 4) for v in rough_levels],
                          "finish_levels": [round(v, 4) for v in finish_levels], "spring": spring})
        if not levels:
            res.stats.update({"r_end": None, "solid": d_inner <= 0})
            return res

        fr = Frame(1, 1)  # plain (z, r)
        mb = MoveBuilder(fr, op.id, "computer")
        top = max(front if front is not None else z, z)
        z_air = top + nr + clr_a
        if direction == "inward":
            r_start = r_out + nr + clr_r
            r_end = max(0.0, r_in - nr) if r_in > 0 else 0.0
        else:
            r_start = max(0.0, r_in - nr - clr_r)
            r_end = r_out + nr
        mb.rapid(z_air, r_start, Purpose.APPROACH)
        for i, (zl, kind) in enumerate(levels):
            mb.new_pass()
            zc = zl + nr
            mb.rapid(zc, r_start, Purpose.LINK if i else Purpose.ENTRY)
            mb.feed(zc, r_end, feed, Purpose.CUT)
            mb.feed(zc + clr_a, r_end, feed, Purpose.EXIT)
            mb.rapid(zc + clr_a, r_start, Purpose.LINK if i < len(levels) - 1 else Purpose.EXIT)
        res.stats.update({"r_end": r_end, "solid": d_inner <= 0,
                          "pass_kinds": [k for _, k in levels]})
        return finish_result(res, mb)


def _finish_levels(op, res, z, stock):
    """Finish cut Z levels from the stock in front of the target (Q3)."""
    from ..model.profile_op import split_stock
    n = max(1, int(pf(op, "passes", 1)))
    if n > 1 and stock <= 1e-6:
        res.findings.append(refuse(op, "FINISH_SPLIT", f"{n} face finish cuts need stock to divide; none is "
                                   "left in front of the face. Use one cut plus spring passes."))
        return []
    cuts, prob = split_stock(stock, n, p(op, "final_z"))
    if prob:
        res.findings.append(refuse(op, "FINISH_SPLIT", f"Face finish cuts: {prob}."))
        return []
    out, acc = [], stock
    for c in cuts:
        acc -= c
        out.append(z + max(0.0, acc) if acc > 1e-9 else z)
    return out


def _snap(front, job):
    """Report a declared front exactly when the section's column edge is
    within one column of it (the section quantizes Z)."""
    if front is None:
        return None
    st = job.setup
    cands = [(st.blank or {}).get("z_front")] + [s.get("z_front") for s in st.stock]
    best = None
    for c in cands:
        if c is None:
            continue
        if abs(float(c) - front) <= GRID_SNAP and (best is None or abs(float(c) - front) < abs(best - front)):
            best = float(c)
    return front if best is None else best
