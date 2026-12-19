"""Profile grooves (matrix G05): trapezoids, arcs, corner breaks or any chain.

A groove feature becomes a profile groove when it carries either

* ``profile``: vertex dicts ``{"z", "d", "corner", "arc"}`` (the same
  vertices as a ``profile`` feature) running across the groove from one top
  edge to the other; or
* the trapezoid shorthand on the ordinary groove params: ``wall_angle``
  (degrees from radial, both walls), optional ``floor_corner`` (a corner
  break dict for both floor corners) and ``top_corner`` (both top edges),
  with ``z_ref``/``ref_edge``/``width`` describing the **top** opening.

The blade is modelled as its real outline: a flat end of ``width - 2 nr``
with two nose radii. For each blade position the lowest admissible blade
bottom is found by sliding that outline down onto the profile (exact on a
0.01 mm grid). Roughing plunges go to that envelope plus ``leave`` (a disk
offset of the profile, so slopes keep the normal allowance). A finish pass
follows the envelope at leave 0 only when the blade is rated for lateral
cuts (``tool.lateral``); otherwise the plunges go to size and the stepped
residual on slopes is reported.

Material the blade can never reach (a floor narrower than the blade, a
V bottom, a fillet tighter than the nose) is a **warning** by default
(Jacob, 2026-12-18): ``intent`` partial (the default), rough or cleanup plans
the reachable work and shows where and how much remains. ``intent: complete``
refuses instead, with the reachable partial work offered; ``rough_finish``
roughs what is reachable and asks for another tool for the finish (G05-Q1;
acceptance case: 3 mm flat blade vs a 2 mm floor).
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from ..geometry.entities import polyline_extreme_r_at_z
from ..geometry.profile import Vertex, build_chain
from ..plan.moves import OpResult, Purpose
from ..validation.findings import Finding, Severity
from ._common import Frame, MoveBuilder, clearances, finish_result, info, p, pf, refuse, warn

DZ = 0.01          # envelope grid, mm


def is_profile_groove(params: dict) -> bool:
    return bool(params.get("profile")) or bool(params.get("wall_angle")) or \
        bool(params.get("floor_corner")) or bool(params.get("top_corner"))


def trapezoid_vertices(g: dict, d_top: float) -> List[dict]:
    """Vertices (front top -> back top) for the trapezoid shorthand."""
    width = float(g["width"])
    ref = g.get("ref_edge", "front")
    zr = float(g["z_ref"])
    z_lo = {"front": zr - width, "back": zr, "center": zr - width / 2}.get(ref, zr - width)
    z_hi = z_lo + width
    d_floor = float(g["d_floor"])
    depth = abs(d_top - d_floor) / 2.0
    run = depth * math.tan(math.radians(float(g.get("wall_angle", 0.0) or 0.0)))
    if 2 * run >= width - 1e-6:
        raise ValueError(f"walls at {g.get('wall_angle')}° meet before the floor "
                         f"(depth {depth:.3f}, top width {width:.3f})")
    fc, tc = g.get("floor_corner"), g.get("top_corner")
    v = [{"z": z_hi, "d": d_top}, {"z": z_hi - run, "d": d_floor}, {"z": z_lo + run, "d": d_floor},
         {"z": z_lo, "d": d_top}]
    if tc:
        # extend the top edges outward so the break has two straight spans
        v = [{"z": z_hi + 2.0, "d": d_top}, dict(v[0], corner=dict(tc))] + v[1:3] + \
            [dict(v[3], corner=dict(tc)), {"z": z_lo - 2.0, "d": d_top}]
        if fc:
            v[2]["corner"] = dict(fc)
            v[3]["corner"] = dict(fc)
    elif fc:
        v[1]["corner"] = dict(fc)
        v[2]["corner"] = dict(fc)
    return v


class _Blade:
    """Blade outline height above its bottom at offset t from its -Z side."""

    def __init__(self, w: float, nr: float):
        self.w, self.nr = w, min(nr, w / 2.0)
        n = int(round(w / DZ))
        self.n = n
        self.b = [self._b(i * DZ) for i in range(n + 1)]

    def _b(self, t: float) -> float:
        nr = self.nr
        if nr <= 0:
            return 0.0
        if t < nr:
            x = nr - t
        elif t > self.w - nr:
            x = t - (self.w - nr)
        else:
            return 0.0
        return nr - math.sqrt(max(nr * nr - x * x, 0.0))


def _surface(pl, zs, s, u_top) -> List[float]:
    """Cut-frame height of the finished groove surface at each z (highest
    value where a wall is vertical, the stock top outside the profile)."""
    out = []
    for z in zs:
        r = polyline_extreme_r_at_z(pl, z, use_max=(s > 0))
        out.append(u_top if r is None else min(s * r, u_top))
    return out


def _disk_offset(vals: List[float], leave: float) -> List[float]:
    if leave <= 1e-9:
        return list(vals)
    k = int(math.ceil(leave / DZ))
    bumps = [math.sqrt(max(leave * leave - (j * DZ) ** 2, 0.0)) for j in range(k + 1)]
    n = len(vals)
    out = []
    for i in range(n):
        best = -1e18
        for j in range(-k, k + 1):
            ii = i + j
            if 0 <= ii < n:
                best = max(best, vals[ii] + bumps[abs(j)])
        out.append(best)
    return out


def _envelope(surf: List[float], blade: _Blade) -> List[float]:
    """Lowest blade bottom for each blade position (index = -Z side index)."""
    n = len(surf) - blade.n
    out = []
    for i in range(max(n, 0)):
        best = -1e18
        for t in range(blade.n + 1):
            v = surf[i + t] - blade.b[t]
            if v > best:
                best = v
        out.append(best)
    return out


def _cover(n_z: int, positions: List[int], env: List[float], blade: _Blade) -> List[float]:
    cov = [1e18] * n_z
    for i in positions:
        base = env[i]
        for t in range(blade.n + 1):
            v = base + blade.b[t]
            if v < cov[i + t]:
                cov[i + t] = v
    return cov


def _residual(surf, cov, u_top) -> Tuple[float, Optional[int]]:
    worst, at = 0.0, None
    for i, (sv, cv) in enumerate(zip(surf, cov)):
        if sv >= u_top - 1e-9:
            continue
        r = min(cv, u_top) - sv
        if r > worst:
            worst, at = r, i
    return worst, at


def _simplify(pts: List[Tuple[float, float]], tol: float = 0.0005) -> List[Tuple[float, float]]:
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = out[-1], pts[i], pts[i + 1]
        dx, dy = c[0] - a[0], c[1] - a[1]
        L = math.hypot(dx, dy)
        if L > 0 and abs((b[0] - a[0]) * dy - (b[1] - a[1]) * dx) / L <= tol:
            continue
        out.append(b)
    out.append(pts[-1])
    return out


def plan_profile_groove(op, ctx, tool, feat, res: OpResult, bl, side: str, top_r_fn) -> OpResult:
    g = dict(feat.params)
    s = -1 if side == "id" else 1
    # opening and stock top
    if g.get("profile"):
        verts = [Vertex.from_dict(v) for v in g["profile"]]
        zs_v = [v.z for v in verts]
        z_min, z_max = min(zs_v), max(zs_v)
        r_top, src = top_r_fn(op, ctx, side, z_min, z_max, g.get("d_top", p(op, "stock_d")))
    else:
        width = float(g["width"])
        zr = float(g["z_ref"])
        ref = g.get("ref_edge", "front")
        z_lo = {"front": zr - width, "back": zr, "center": zr - width / 2}.get(ref, zr - width)
        r_top, src = top_r_fn(op, ctx, side, z_lo, z_lo + width, g.get("d_top", p(op, "stock_d")))
        if r_top is not None:
            try:
                verts = [Vertex.from_dict(v) for v in trapezoid_vertices(g, 2 * r_top)]
            except ValueError as e:
                res.findings.append(refuse(op, "PROFILE_INVALID", f"Groove profile: {e}.", feature_id=feat.id))
                return res
    if r_top is None:
        res.findings.append(refuse(op, "STOCK_UNKNOWN", "Groove top diameter is unknown (d_top, "
                                   "stock_d, blank or material section)."))
        return res
    res.stats["stock_source"] = src
    built = build_chain(verts)
    if built.problems:
        res.findings.append(refuse(op, "PROFILE_INVALID", "Groove profile: " + "; ".join(built.problems),
                                   feature_id=feat.id))
        return res
    pl = built.chain.polyline(0.002)
    z_min = min(q[0] for q in pl)
    z_max = max(q[0] for q in pl)
    u_top = s * r_top
    n_z = int(round((z_max - z_min) / DZ)) + 1
    zs = [z_min + i * DZ for i in range(n_z)]
    surf = _surface(pl, zs, s, u_top)
    if min(surf) >= u_top - 1e-9:
        res.findings.append(info(op, "NOTHING_TO_CUT", "Groove profile is at or above the stock."))
        return res
    blade = _Blade(bl.w, bl.nr)
    if blade.n >= n_z:
        res.findings.append(refuse(op, "BLADE_TOO_WIDE", f"The groove opening {z_max - z_min:.3f} is "
                                   f"narrower than the {bl.w:.3f} blade.", feature_id=feat.id,
                                   actions=["choose a narrower blade"]))
        return res

    lateral = bool(tool.lateral)
    want_finish = bool(p(op, "finish", lateral))
    leave = pf(op, "leave", pf(op, "leave_floor", 0.1 if want_finish else 0.0))
    if want_finish and not lateral:
        res.findings.append(info(op, "FINISH_BY_PLUNGE", f"T{tool.number} is not rated for lateral cuts: "
                                 "the profile is not followed; plunges go to size."))
        want_finish = False
    if not want_finish:
        leave = 0.0
    env0 = _envelope(surf, blade)
    env_r = _envelope(_disk_offset(surf, leave), blade) if leave > 0 else env0
    n_pos = len(env0)
    tol = pf(op, "residual_tol", 0.02)

    # what no position of this blade can reach (geometry, not strategy)
    geo_res, geo_at = _residual(surf, _cover(n_z, list(range(n_pos)), env0, blade), u_top)
    partial = False
    if geo_res > tol:
        loc = (zs[geo_at], s * surf[geo_at])
        acts = ["Choose a narrower blade or a profiling tool",
                "Accept the reachable partial work (accept_partial)", "Create a cleanup operation"]
        # G05-Q1: decide by machining intent; Jacob chose warn as the default
        # (partial). Roughing, cleanup and partial work cut the reachable
        # region with a visible residual; an explicit ``complete`` intent
        # refuses;
        # complete finishing needs the unreachable profile resolved first;
        # rough+finish roughs what is reachable and asks for another tool.
        intent = str(p(op, "intent", "partial")).lower()
        if p(op, "accept_partial", False):
            intent = "partial"
        if intent == "rough_finish":
            want_finish = False
            res.findings.append(Finding(
                "PROFILE_FINISH_NEEDS_TOOL", Severity.WARNING,
                f"Roughing the reachable groove only; finishing the profile needs another tool or "
                f"operation (up to {geo_res:.3f} mm near z {loc[0]:.3f} is out of reach of T{tool.number}).",
                op_id=op.id, feature_id=feat.id, location=loc,
                actions=["Add a finishing operation with another tool", "Edit the groove geometry"],
                inputs={"residual": round(geo_res, 3)}))
        if intent not in ("rough", "cleanup", "partial", "rough_finish"):
            res.findings.append(Finding(
                "PROFILE_UNREACHABLE", Severity.REFUSE,
                f"T{tool.number}'s {bl.w:g} mm blade (nose {bl.nr:g}) cannot reach the groove profile: "
                f"up to {geo_res:.3f} mm stays near z {loc[0]:.3f}. The reachable part can be cut "
                "and the rest left for another tool.", op_id=op.id, feature_id=feat.id,
                location=loc, actions=acts, inputs={"residual": round(geo_res, 3)}))
            res.stats.update({"residual_unreachable": round(geo_res, 4)})
            return res
        partial = True
        res.findings.append(Finding(
            "PROFILE_PARTIAL", Severity.WARNING,
            f"Reachable partial work only: up to {geo_res:.3f} mm of the groove profile near z "
            f"{loc[0]:.3f} is left for another tool.", op_id=op.id, feature_id=feat.id,
            location=loc, actions=acts[0:1] + acts[2:], inputs={"residual": round(geo_res, 3)}))

    # roughing plunge positions: evenly spaced by step, plus the deepest spot
    flat = max(bl.w - 2 * blade.nr, 0.0)
    step = min(pf(op, "step", flat if flat > 0 else bl.w * 0.5), bl.w)
    k = max(1, int(round(step / DZ)))
    cand = list(range(n_pos - 1, -1, -k))
    if cand[-1] != 0:
        cand.append(0)
    deep = min(range(n_pos), key=lambda i: env_r[i])
    if deep not in cand:
        cand.append(deep)
    cand = sorted(set(i for i in cand if env_r[i] < u_top - 1e-9), reverse=True)
    if not cand:
        res.findings.append(info(op, "NOTHING_TO_CUT", "The blade cannot enter below the stock anywhere "
                                 "in this profile."))
        return res
    strategy = str(p(op, "strategy", "progressive")).lower()
    order = cand[0::2] + cand[1::2] if strategy == "staggered" and len(cand) > 2 else cand

    feed = pf(op, "feed", 0.05)
    peck = pf(op, "peck", 0.0)
    mode = str(p(op, "retract", "chip_break")).lower()
    cb = pf(op, "chip_break", 0.2)
    clr_r, _ = clearances(op, ctx)
    nr = blade.nr
    u_start = u_top + nr
    fr = Frame.make(side, None)
    mb = MoveBuilder(fr, op.id, "computer")
    zref = lambda i: bl.ref_z(z_min + i * DZ)     # noqa: E731 - blade -Z side -> reference z
    from .groove import _plunge
    mb.rapid(zref(order[0]), u_start + clr_r, Purpose.APPROACH)
    for i in order:
        mb.new_pass()
        _plunge(mb, zref(i), u_start, env_r[i] + nr, feed, peck, mode, cb, clr_r)

    used = list(order)
    if want_finish:
        ffeed = pf(op, "finish_feed", feed)
        mid = min(range(n_pos), key=lambda i: (env0[i], abs(i - n_pos // 2)))
        for rng in (range(n_pos - 1, mid - 1, -1), range(0, mid + 1)):
            pts = [(zref(i), min(env0[i], u_top) + nr) for i in rng]
            pts = _simplify(pts)
            mb.new_pass()
            mb.rapid(pts[0][0], u_start + clr_r, Purpose.LINK)
            for zc, uc in pts:
                mb.feed(zc, uc, ffeed, Purpose.CUT)
            mb.rapid(pts[-1][0], u_start + clr_r, Purpose.EXIT)
        used = list(range(n_pos))
    proc_res, proc_at = _residual(surf, _cover(n_z, used, env0 if want_finish else env_r, blade), u_top)
    if not want_finish and proc_res > max(tol, geo_res + 1e-6) and not partial:
        res.findings.append(Finding(
            "PROFILE_STEPPED", Severity.WARNING,
            f"Plunging alone leaves steps up to {proc_res:.3f} mm on the sloped or curved walls "
            f"(T{tool.number} is not rated for lateral cuts).", op_id=op.id, feature_id=feat.id,
            location=(zs[proc_at], s * surf[proc_at]),
            actions=["Change tool (lateral-rated blade or profiling tool)", "Reduce step",
                     "Create a cleanup operation", "Accept residual"]))
    res.stats.update({"profile_groove": True, "plunges": len(order), "strategy": strategy,
                      "z_lo": z_min, "z_hi": z_max, "leave": leave, "finish": want_finish,
                      "partial": partial, "residual_unreachable": round(geo_res, 4),
                      "residual_max": round(max(proc_res, geo_res), 4)})
    return finish_result(res, mb)
