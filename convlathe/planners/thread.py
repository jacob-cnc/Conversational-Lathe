"""Threading planner (architecture A6, Q16, matrix S01-S07, M12).

Straight single- or multi-start threads post as native G76 when G76 is
qualified on the profile (or ``native`` is True and it is available): one CYCLE move per start, each start
displaced k x pitch ahead of the work at the common Z datum (equal usable
extent; no shift of the designed thread boundaries). Tapered threads (NPT)
and ``native: False`` use explicit G33 passes with K corrected for the taper.

Multi-start (L4): starts are defined by phase at a common Z datum and
realized by index-relative displacement, which is accepted subject to proof.
Every pass of every start is checked (threads.sync.check_starts). Until G33
is qualified on the target, multi-start output carries
``MULTISTART_UNQUALIFIED``; automatic G76 for more than one start needs both
G33 and G76 qualified (G33 first, then G76 equivalence).

Thread moves are given at the tool point (``ref="tip"``): the form centre at
the cutting tip, which is how threading tools are touched off.
"""

from __future__ import annotations

import math
from typing import List, Optional

from ..model.document import Operation
from ..plan.moves import Move, MoveKind, OpResult, Purpose
from ..threads.g76 import g76_motion
from ..threads.pd_target import effective_tip, thread_roots, tip_diameter, tool_flank_angle
from ..threads import thread_data as td
from ..threads.sync import check_starts, check_sync, path_k, start_offsets, start_phases
from ..units import MM_PER_IN
from ..validation.findings import Finding, Severity
from .base import PlanContext, Planner, register


def _resolve(fp: dict, side: str = "od") -> dict:
    """Feature params -> crest/root diameters (mm), pitch, form, entry angle.
    Internal comes from an explicit ``internal`` param, else the feature side."""
    internal = bool(fp.get("internal", side == "id"))
    out = {"internal": internal, "starts": int(fp.get("starts", 1)),
           "z_front": float(fp["z_front"]), "z_back": float(fp["z_back"]),
           "taper": float(fp.get("taper_per_dia", 0.0)), "source": "custom"}
    desig = fp.get("designation")
    if desig:
        s = td.size(desig)
        cls = fp.get("thread_class") or (td.classes(s.type, internal)[0] if td.classes(s.type, internal) else "")
        der = td.derive(s.type, desig, cls, s.form, internal, s.pitch)
        pitch = s.pitch * MM_PER_IN
        major = float(fp.get("d_major", s.major * MM_PER_IN))
        root = (s.major + der.root_offset) * MM_PER_IN
        if s.type == "NPT":
            npt = td.npt_data(desig)
            out["taper"] = td.NPT_TAPER
            major = float(fp.get("d_major", npt.major_small_end * MM_PER_IN))
            root = major - 2 * der.form_depth * MM_PER_IN if not internal else major
        out.update(pitch=pitch, form=s.form, entry=der.entry_angle, d_major=major, d_root=root,
                   source=der.source)
        if internal:
            out["d_crest"] = float(fp.get("d_crest", (der.pilot or s.tap_drill[1]) * MM_PER_IN))
    else:
        form = fp.get("form", "60")
        pitch = float(fp["pitch"])
        major = float(fp["d_major"])
        depth = td.basic_depth(form, pitch / MM_PER_IN, internal) * MM_PER_IN
        out.update(pitch=pitch, form=form, entry=td.FORMS[form][1], d_major=major,
                   source=f"basic {form}")
        if internal:
            out["d_crest"] = float(fp.get("d_crest", major - 2 * depth))
            out["d_root"] = major
        else:
            out["d_root"] = major - 2 * depth
    if internal:
        out["depth"] = (out["d_root"] - out["d_crest"]) / 2.0
    else:
        out["depth"] = (out["d_major"] - out["d_root"]) / 2.0
    return out


def depth_schedule(total: float, passes: Optional[int], first_doc: Optional[float],
                   min_doc: float = 0.02) -> List[float]:
    """Cumulative radial depths, constant chip area (depth ~ sqrt(pass))."""
    if total <= 0:
        return []
    if not passes:
        if first_doc:
            passes = max(3, min(40, int(math.ceil((total / first_doc) ** 2))))
        else:
            passes = max(4, min(24, int(round(4 + total * 5))))   # ~14 passes for 2 mm of depth
    out = []
    for i in range(1, passes + 1):
        d = total * math.sqrt(i / passes)
        if out and d - out[-1] < min_doc and i != passes:
            continue
        out.append(d)
    out[-1] = total
    return out


@register("thread", "Thread")
class ThreadPlanner(Planner):
    def plan(self, op: Operation, ctx: PlanContext) -> OpResult:
        res = OpResult(op_id=op.id, tool_number=ctx.tool.number if ctx.tool else None)
        feat = ctx.job.feature(op.feature_ids[0]) if op.feature_ids else None
        if feat is None or feat.kind != "thread":
            res.findings.append(Finding("THREAD_NO_FEATURE", Severity.REFUSE,
                                        "thread operation needs a thread feature", op_id=op.id))
            return res
        try:
            t = _resolve(feat.params, getattr(feat, "side", "od") or "od")
        except (KeyError, ValueError) as exc:
            res.findings.append(Finding("THREAD_DEFINITION", Severity.REFUSE,
                                        f"thread definition incomplete: {exc}", op_id=op.id,
                                        feature_id=feat.id))
            return res
        p = op.params
        prof = ctx.profile
        internal = t["internal"]
        if not internal and feat.params.get("pd_target") is not None:
            self._root_from_pd(t, feat, ctx.tool, res, op, ctx.job)
        sgn = 1.0 if internal else -1.0          # direction of cutting into the part, in r
        lead = t["pitch"] * t["starts"]
        rpm = float(p.get("rpm", prof.spindle.get("default_rpm", 300)))
        taper = t["taper"]
        dr_dz = -taper / 2.0                      # radius grows toward -Z (small end at front)
        z0, z1 = t["z_front"], t["z_back"]
        clear = float(p.get("clear_radial", prof.defaults.get("clear_radial_mm", 1.0)))

        sync = check_sync(lead, rpm, prof, dr_dz)
        approach = float(p.get("approach", max(3 * lead, 1.5 * sync.accel_distance, 2.0)))
        res.spindle = {"rpm": rpm, "dir": "cw", "css": None}
        res.stats.update(lead=lead, pitch=t["pitch"], starts=t["starts"], depth=t["depth"],
                         source=t["source"], max_rpm=sync.max_rpm, approach=approach,
                         phases=start_phases(t["starts"]))
        if sync.limiting_axis:
            axis = sync.limiting_axis.upper()
            res.findings.append(Finding(
                "SYNC_AXIS_LIMIT", Severity.WARNING,
                f"{axis} axis cannot keep up with spindle synchronization at {rpm:.0f} RPM "
                f"(lead {lead:.4f} mm). Highest usable speed is about {sync.max_rpm:.0f} RPM. "
                f"Reduce programmed spindle speed and lower the actual spindle speed manually before running.",
                op_id=op.id, inputs={"rpm": rpm, "lead": lead}, actions=["reduce rpm"]))
        if approach < sync.accel_distance:
            res.findings.append(Finding(
                "SYNC_SHORT_ENTRY", Severity.WARNING,
                f"approach {approach:.2f} mm is shorter than the {sync.accel_distance:.2f} mm Z needs "
                f"to reach thread speed at {rpm:.0f} RPM", op_id=op.id, actions=["lengthen approach"]))

        def crest_r(z: float) -> float:
            base = (t["d_crest"] if internal else t["d_major"]) / 2.0
            return base + (z0 - z) * taper / 2.0

        sched = depth_schedule(t["depth"], p.get("passes"), p.get("first_doc"))
        sched += [t["depth"]] * int(p.get("spring_passes", 1))
        angle = math.radians(float(p.get("infeed_angle", t["entry"])))
        native = p.get("native", "auto")
        # TC-4: evidence counts only for this exact operation combination
        combo = {"units": getattr(ctx.job.units, "value", str(ctx.job.units)),
                 "side": "id" if internal else "od", "infeed": round(math.degrees(angle), 4),
                 "starts": int(t["starts"]), "pitch_mm": round(float(t["pitch"]), 6),
                 "diameter_mode": bool(getattr(prof, "diameter_mode", True))}
        res.stats["qual_combo"] = dict(combo)     # the combination evidence must cover
        qual = (lambda cap: prof.qualified(cap, combo)) if hasattr(prof, "qualified") else prof.can
        # automatic selection only promotes a qualified G76; an explicit
        # request may use an available one for inspection (capability levels)
        if native is True:
            use_g76 = taper == 0 and prof.can("g76")
        elif native is False:
            use_g76 = False
        else:
            use_g76 = taper == 0 and qual("g76")
            if use_g76 and t["starts"] > 1 and not qual("g33"):
                use_g76 = False        # L4: G33 multi-start is proven before G76 equivalence
        if native is True and taper:
            res.findings.append(Finding("THREAD_NATIVE_TAPER", Severity.INFO,
                                        "G76 E/L do not define a body taper; using explicit G33 passes",
                                        op_id=op.id))
        moves: List[Move] = []
        offs = start_offsets(t["pitch"], t["starts"])
        r_drive = crest_r(z0) - sgn * clear

        if use_g76:
            for k, off in enumerate(offs):
                zs = z0 + approach + off
                moves.append(Move(MoveKind.RAPID, (zs, r_drive), Purpose.APPROACH, removes=False,
                                  pass_id=k, ref="tip", comp="off"))
                # the expansion is the native motion (threads.g76), modelled
                # separately from explicit G33: compound passes end short of
                # Z end and the cycle finishes with a traverse to (Z end, X start)
                i_r = crest_r(z0) - r_drive
                expand = []
                for kind, ez, er in g76_motion((zs, r_drive), z1, i_r, sched[0], t["depth"],
                                               math.degrees(angle), 2.0, int(p.get("spring_passes", 1))):
                    if kind == "thread":
                        expand.append(Move(MoveKind.THREAD, (ez, er), Purpose.CUT, feed=lead, pass_id=k,
                                           ref="tip", comp="off", cycle={"k": lead}))
                    else:
                        expand.append(Move(MoveKind.RAPID, (ez, er), Purpose.LINK, removes=False,
                                           pass_id=k, ref="tip", comp="off"))
                moves.append(Move(MoveKind.CYCLE, (z1, r_drive), Purpose.CUT, feed=lead, pass_id=k,
                                  ref="tip", comp="off",
                                  cycle={"g": "G76", "p": lead, "z": z1,
                                         "i_radius": crest_r(z0) - r_drive,
                                         "j_radius": sched[0], "k_radius": t["depth"],
                                         "r": 2.0, "q": math.degrees(angle),
                                         "h": int(p.get("spring_passes", 1)), "e": 0.0, "l": 0,
                                         "start": k, "phase_deg": start_phases(t["starts"])[k],
                                         # TC-6: frozen intent, before any posted-unit J adjustment
                                         "cut_passes": sum(1 for e in expand if e.kind is MoveKind.THREAD)
                                         - int(p.get("spring_passes", 1))},
                                  expand=expand))
        else:
            for k, off in enumerate(offs):
                zs = z0 + approach + off
                moves += self._passes(zs, z1, r_drive, crest_r, sched, sgn, angle, lead, dr_dz, k)
        res.moves = moves
        # L4: per-pass multi-start checks at the common Z datum
        z_work = z0
        mat = getattr(ctx, "material", None)
        if mat is not None and hasattr(mat, "z_front"):
            zf = mat.z_front()
            if zf is not None:
                z_work = max(z_work, zf) if z1 < z0 else min(z_work, zf)
        zl = getattr(prof, "z_limits_mm", None)
        for c in check_starts(moves, z_work, z1, sync.accel_distance, t["pitch"], t["starts"],
                              (zl[1] - zl[0]) if zl else None):
            if c["code"] == "SYNC_SHORT_ENTRY" and t["starts"] == 1 and approach < sync.accel_distance:
                continue                     # already reported for the approach
            res.findings.append(Finding(c["code"], Severity(c["severity"]), c["message"], op_id=op.id,
                                        inputs=c["inputs"],
                                        actions=["lengthen approach"] if "ENTRY" in c["code"] else []))
        if t["starts"] > 1 and not qual("g33"):
            res.findings.append(Finding(
                "MULTISTART_UNQUALIFIED", Severity.WARNING,
                f"{t['starts']}-start thread by index-relative displacement (k x pitch at Z{z_work:.3f}): "
                "phase is not yet proven on this target. Qualify G33 multi-start first.",
                op_id=op.id, inputs={"phases": start_phases(t["starts"]),
                                     "offsets": start_offsets(t["pitch"], t["starts"])}))
        res.stats["phase_datum_z"] = z_work
        res.start = moves[0].end if moves else None
        # L5: the operation ends where its last motion ends (G76: cycle endpoint)
        res.end = moves[-1].end if moves else None
        res.findings.append(Finding(
            "THREAD_TARGET_UNQUALIFIED", Severity.INFO,
            "threading entry, pullout and phase on this target are not yet qualified (P1d)",
            op_id=op.id))
        return res

    @staticmethod
    def _root_from_pd(t: dict, feat, tool, res: OpResult, op: Operation, job) -> None:
        """T5: the root comes from ``pd_target`` and the tool tip, not the class
        minor max. Optional ``minor_max`` / ``minor_min`` (mm) on the feature bound it."""
        fp = feat.params
        tip = effective_tip(tool, t["form"]) if tool is not None else None
        radius, flat = (tip.radius, tip.flat) if tip else (0.0, None)
        pd = float(fp["pd_target"])
        root = tip_diameter(pd, t["pitch"], t["form"], radius, flat)
        t["d_root"], t["depth"] = root, (t["d_major"] - root) / 2.0
        t["source"] = f"{t['source']}, PD target"
        res.stats.update(pd_target=pd, d_root=root, tip_radius=radius, tip_flat=flat)
        tool_angle = tool_flank_angle(tool) if tool is not None else None
        form_angle = td.FORMS[t["form"]][0]
        if tool is not None and (tool_angle is None or abs(tool_angle - form_angle) > 0.5):
            res.findings.append(Finding(
                "THREAD_TOOL_ANGLE", Severity.WARNING,
                (f"T{tool.number} declares a {tool_angle:g}° flank" if tool_angle is not None
                 else f"T{tool.number} has no flank angle (insert code or flank_angle)")
                + f"; the thread form is {form_angle:g}°. Depth uses the form angle, the material "
                + ("simulation the tool's" if tool_angle is not None else "simulation assumes 60°"), op_id=op.id, feature_id=feat.id,
                inputs={"tool_angle": tool_angle, "form_angle": form_angle}, actions=["set the tool's flank angle"]))
        roots = thread_roots(job, feat)
        if len(roots) > 1:
            final_op, final_root = roots[-1]
            if final_op.id == op.id:
                res.findings.append(Finding(
                    "THREAD_FINAL_OP", Severity.INFO,
                    f"{len(roots)} thread operations cut this feature; this last one sets the finished "
                    f"root Ø{final_root:.4f} mm", op_id=op.id, feature_id=feat.id,
                    inputs={"roots": {o.name or o.id: r for o, r in roots}}))
            elif root < final_root - 1e-3:
                res.findings.append(Finding(
                    "THREAD_ROOT_BELOW_FINAL", Severity.WARNING,
                    f"this operation cuts to Ø{root:.4f} mm, deeper than the finished root Ø{final_root:.4f} mm "
                    f"set by {final_op.name or final_op.id}", op_id=op.id, feature_id=feat.id,
                    inputs={"root": root, "final_root": final_root, "final_op": final_op.id},
                    actions=["reorder the operations", "change tool"]))
        saved = fp.get("d_root")
        if saved is not None and abs(float(saved) - root) > 1e-3:
            # T7: a saved derived root is kept for offline review only
            res.findings.append(Finding(
                "THREAD_ROOT_STALE", Severity.INFO,
                f"saved root Ø{float(saved):.4f} mm is stale; this tool cuts to Ø{root:.4f} mm "
                "for the PD target, which is what planning and checks use", op_id=op.id,
                feature_id=feat.id, inputs={"saved": float(saved), "current": root}))
        lo, hi = fp.get("minor_min"), fp.get("minor_max")
        if (hi is not None and root > float(hi) + 1e-6) or (lo is not None and root < float(lo) - 1e-6):
            res.findings.append(Finding(
                "THREAD_TOOL_ROOT", Severity.WARNING,
                f"this tool reaches PD {pd:.4f} mm with its tip at Ø{root:.4f} mm, outside the "
                f"class minor limits ({lo if lo is not None else '-'} to {hi if hi is not None else '-'} mm); "
                "choose a tool with a different tip", op_id=op.id, feature_id=feat.id,
                inputs={"pd_target": pd, "d_root": root, "tip_radius": radius, "tip_flat": flat},
                actions=["change tool"]))

    @staticmethod
    def _passes(zs, z1, r_drive, crest_r, sched, sgn, angle, lead, dr_dz, start,
                final_return: bool = True) -> List[Move]:
        out: List[Move] = []
        for i, depth in enumerate(sched):
            shift = depth * math.tan(angle)              # compound infeed along the flank
            za = zs - shift
            ra = crest_r(za) + sgn * depth
            rb = crest_r(z1) + sgn * depth
            k = path_k(lead, z1 - za, rb - ra)
            pid = start * 1000 + i
            out.append(Move(MoveKind.RAPID, (za, r_drive), Purpose.LINK, removes=False, pass_id=pid,
                            ref="tip", comp="off"))
            out.append(Move(MoveKind.RAPID, (za, ra), Purpose.ENTRY, removes=False, pass_id=pid,
                            ref="tip", comp="off"))
            out.append(Move(MoveKind.THREAD, (z1, rb), Purpose.CUT, feed=lead, pass_id=pid,
                            ref="tip", comp="off", cycle={"k": k}))
            out.append(Move(MoveKind.RAPID, (z1, r_drive), Purpose.EXIT, removes=False, pass_id=pid,
                            ref="tip", comp="off"))
            if final_return or i < len(sched) - 1:
                out.append(Move(MoveKind.RAPID, (zs, r_drive), Purpose.LINK, removes=False, pass_id=pid,
                                ref="tip", comp="off"))
        return out
