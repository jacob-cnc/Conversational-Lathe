"""Face grooving (matrix G03, Q17).

Feature ``groove`` with side "face": ``z_face`` (face the groove opens on),
``depth`` (axial, toward -Z) or ``z_floor``, ``d_inner`` and ``d_outer``
(groove walls, diameters). Tool ``groove_face``: blade positions are planned
as the blade's inner edge ``r_lo`` and front end ``z_end`` and converted to
move positions only through ``tools.face_blade.FaceBlade`` (TE-2), so the
inner, center or outer touched-off reference and unequal corner radii give
the same physical groove.
``tool.extra["first_cut_d"] = [d_min, d_max]`` is the diameter range the
holder's curvature allows for the first plunge (A6): the first plunge is
placed inside it or the operation refuses. Later plunges step across the
groove from that first slot. Lateral (radial) finishing only with
``tool.lateral``.
"""

from __future__ import annotations

import math
from typing import List

from ..plan.moves import Move, MoveKind, OpResult, Purpose
from ._common import clearances, info, p, pf, refuse, warn


def plan_face_groove(op, ctx, tool, feat, res: OpResult) -> OpResult:
    g = feat.params
    w = float(tool.width or 0.0)
    shift = fb.plan_from_inner()              # inner nose centre -> plan point
    if tool.kind != "groove_face":
        res.findings.append(refuse(op, "TOOL_SIDE", f"T{tool.number} is not a face grooving tool."))
        return res
    try:
        zf = float(g["z_face"])
        z_floor = float(g["z_floor"]) if "z_floor" in g else zf - float(g["depth"])
        r_in, r_out = float(g["d_inner"]) / 2.0, float(g["d_outer"]) / 2.0
    except (KeyError, ValueError) as exc:
        res.findings.append(refuse(op, "NO_GEOMETRY", f"Face groove needs z_face, depth or z_floor, "
                                   f"d_inner and d_outer ({exc})."))
        return res
    if r_out - r_in < w - 1e-9:
        res.findings.append(refuse(op, "BLADE_TOO_WIDE", f"Face groove {2 * (r_out - r_in):.3f} Ø-wide "
                                   f"band is narrower than the {w:.3f} blade.", feature_id=feat.id))
        return res
    from .capacity import check_penetration
    if not check_penetration(op, tool, res, zf - z_floor, "axial", "Face groove depth",
                             location=(z_floor, r_in), feature_id=feat.id):
        return res
    from ..tools.face_blade import FaceBlade
    fb = FaceBlade.of(tool)
    lw = pf(op, "leave_wall", 0.0)
    lf = pf(op, "leave_floor", 0.0)
    lo_min = r_in + lw                        # blade inner edge, innermost plunge
    lo_max = r_out - lw - w                   # blade inner edge, outermost plunge
    fc = (tool.extra or {}).get("first_cut_d")
    first = None
    if fc:
        lo, hi = float(fc[0]) / 2.0, float(fc[1]) / 2.0
        # the blade must sit wholly inside the holder's range on the first plunge
        cands = [c for c in (lo_max, lo_min, (lo_min + lo_max) / 2)
                 if c >= lo - 1e-9 and c + w <= hi + 1e-9]
        if not cands:
            res.findings.append(refuse(op, "FIRST_CUT_RANGE",
                                       f"T{tool.number} first-cut range Ø{fc[0]:g}–Ø{fc[1]:g} does not "
                                       f"cover this groove (Ø{2 * r_in:g}–Ø{2 * r_out:g}).",
                                       feature_id=feat.id, actions=["choose another face grooving tool"]))
            return res
        first = cands[0]
    else:
        res.findings.append(warn(op, "FIRST_CUT_UNKNOWN", f"T{tool.number} has no first-cut diameter "
                                 "range; holder curvature against the groove walls is unchecked."))
    flat = max(w - fb.r_inner - fb.r_outer, 0.0)
    step = min(pf(op, "step", max(flat, w * 0.5)), w)
    span = max(lo_max - lo_min, 0.0)
    n = 1 if span < 1e-9 else int(math.ceil(span / step - 1e-9)) + 1
    los = [lo_max - span * i / (n - 1) for i in range(n)] if n > 1 else [lo_max]
    if first is not None:
        los.sort(key=lambda r: abs(r - first))
    clr_r, clr_z = clearances(op, ctx)
    feed = pf(op, "feed", 0.04)
    peck = pf(op, "peck", 0.0)
    cb = pf(op, "chip_break", 0.2)
    z_top = zf                                # blade front touching the face
    z_bot = z_floor + lf
    moves: List[Move] = []

    def mv(kind, z_end, r_lo, purpose, pid, f=None):
        moves.append(Move(kind, fb.plan_point(z_end, r_lo), purpose, feed=f, op_id=op.id, pass_id=pid,
                          removes=kind is not MoveKind.RAPID, comp="computer"))

    mv(MoveKind.RAPID, z_top + clr_z, los[0], Purpose.APPROACH, 0)
    for i, r in enumerate(los):
        mv(MoveKind.RAPID, z_top + clr_z, r, Purpose.LINK, i)
        if peck <= 1e-9:
            mv(MoveKind.FEED, z_bot, r, Purpose.CUT, i, feed)
        else:
            cur = z_top
            mv(MoveKind.FEED, z_top, r, Purpose.ENTRY, i, feed)
            while cur > z_bot + 1e-9:
                nxt = max(z_bot, cur - peck)
                mv(MoveKind.FEED, nxt, r, Purpose.CUT, i, feed)
                if nxt <= z_bot + 1e-9:
                    break
                mv(MoveKind.RAPID, nxt + cb, r, Purpose.LINK, i)
                cur = nxt
        mv(MoveKind.RAPID, z_top + clr_z, r, Purpose.EXIT, i)
    if tool.lateral and (lw > 0 or lf > 0) and p(op, "finish", True):
        i = len(los)
        mid = (lo_min + lo_max) / 2
        for r_wall in (r_out - w, r_in):
            mv(MoveKind.RAPID, z_top + clr_z, r_wall, Purpose.LINK, i)
            mv(MoveKind.FEED, z_floor, r_wall, Purpose.CUT, i, pf(op, "finish_feed", feed))
            mv(MoveKind.FEED, z_floor, mid, Purpose.CUT, i, pf(op, "finish_feed", feed))
            mv(MoveKind.RAPID, z_top + clr_z, mid, Purpose.EXIT, i)
            i += 1
    elif lw > 0 or lf > 0:
        res.findings.append(info(op, "FINISH_BY_PLUNGE", f"T{tool.number} is not rated for lateral cuts; "
                                 "the leave stays for another operation."))
    res.moves = moves
    res.start, res.end = moves[0].end, moves[-1].end
    res.stats.update({"plunges": len(los), "first_plunge_r": los[0], "z_floor": z_floor,
                      "side": "face", "face_ref": fb.ref})
    return res
