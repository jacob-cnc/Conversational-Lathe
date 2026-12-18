"""Quick Moves and structured events (architecture A7, Q22, matrix M01, M05).

Quick Moves: ``params["moves"]`` is a list of entries
    {"kind": "rapid"|"feed"|"arc_cw"|"arc_ccw"|"dwell"|"retract",
     "z": .., "d": .. (absolute), "dz": .., "dd": .. (increment, resolved once),
     "feed": .., "radius": .. | "cz": .., "cr": .. (arc centre), "seconds": ..}
Omitted axes inherit the previous pose; omitted feed inherits the previous
feed. Rapids remove nothing. Coordinates are typed as the controlled (tip)
point, matching what the operator sees on the controller.

Entry (Codex Quick Moves finding): the operation starts where the tool is,
the incoming pose (or the typed ``from``, which the job planner positions to
and checks). ``res.start`` is that pose, never the first destination, so no
rapid is ever inserted to a cut endpoint. Typed tip coordinates are
converted once to the plan's nose-centre frame through the shared tip offset
(tools.orientation.tip_offset); the post adds the same offset back, so the
typed values are what it writes. One physical pose is carried throughout.

Events: ``params["event"]`` = {"type": "stop"|"optional_stop"|"inspection"|
"dwell"|"spindle"|"coolant"|"comment"|"custom"|"work_offset", ...}.
Custom blocks carry ``text`` and ``units`` (the units the text was written in)
and are converted by the post when output units differ (Q22).
"""

from __future__ import annotations

from typing import List

from ..geometry.entities import arc_from_radius
from ..model.document import Operation
from ..plan.moves import Move, MoveKind, OpResult, Purpose
from ..validation.findings import Finding, Severity
from .base import PlanContext, Planner, register

_KIND = {"rapid": MoveKind.RAPID, "feed": MoveKind.FEED,
         "arc_cw": MoveKind.ARC_CW, "arc_ccw": MoveKind.ARC_CCW}


@register("quick_moves", "Quick Moves")
class QuickMovesPlanner(Planner):
    def plan(self, op: Operation, ctx: PlanContext) -> OpResult:
        from ..tools.orientation import tip_offset
        res = OpResult(op_id=op.id, tool_number=ctx.tool.number if ctx.tool else None)
        off = tip_offset(ctx.tool)
        pos = None                     # typed (tip) frame
        frm = op.params.get("from")
        if frm is not None:
            pos = (float(frm["z"]), float(frm["d"]) / 2) if isinstance(frm, dict) else tuple(map(float, frm))
        elif ctx.extra.get("pos") is not None:
            inc = ctx.extra["pos"]     # plan (nose-centre) frame
            pos = (inc[0] + off[0], inc[1] + off[1])
        start_tip = pos
        feed = op.params.get("feed")
        out: List[Move] = []
        clear = ctx.profile.defaults.get("clear_radial_mm", 1.0)
        for i, e in enumerate(op.params.get("moves", [])):
            kind = e.get("kind", "feed")
            if kind == "dwell":
                out.append(Move(MoveKind.DWELL, purpose=Purpose.EVENT,
                                event={"type": "dwell", "seconds": float(e.get("seconds", 0.5))}))
                continue
            z = pos[0] if pos else None
            r = pos[1] if pos else None
            if "z" in e:
                z = float(e["z"])
            elif "dz" in e and z is not None:
                z = z + float(e["dz"])
            if "d" in e:
                r = float(e["d"]) / 2
            elif "dd" in e and r is not None:
                r = r + float(e["dd"]) / 2
            if kind == "retract":
                r = (pos[1] if pos else 0) + float(e.get("distance", clear))
                kind = "rapid"
            if z is None or r is None:
                res.findings.append(Finding("QM_START_UNKNOWN", Severity.REFUSE,
                                            f"quick move {i + 1}: starting position unknown; give absolute Z and Ø",
                                            op_id=op.id))
                return res
            feed = e.get("feed", feed)
            mk = _KIND.get(kind)
            if mk is None:
                res.findings.append(Finding("QM_KIND", Severity.REFUSE, f"quick move {i + 1}: unknown kind {kind!r}",
                                            op_id=op.id))
                continue
            if mk in (MoveKind.FEED, MoveKind.ARC_CW, MoveKind.ARC_CCW) and not feed:
                res.findings.append(Finding("QM_FEED", Severity.REFUSE, f"quick move {i + 1}: no feed",
                                            op_id=op.id))
            center = None
            if mk in (MoveKind.ARC_CW, MoveKind.ARC_CCW):
                if "cz" in e:
                    center = (float(e["cz"]), float(e["cr"]))
                elif "radius" in e and pos:
                    try:
                        center = arc_from_radius(pos, (z, r), float(e["radius"]), mk is MoveKind.ARC_CCW,
                                                 bool(e.get("large", False))).center
                    except ValueError as exc:
                        res.findings.append(Finding("QM_ARC", Severity.REFUSE, f"quick move {i + 1}: {exc}",
                                                    op_id=op.id))
                        continue
            if center is not None:
                center = (center[0] - off[0], center[1] - off[1])
            out.append(Move(mk, (z - off[0], r - off[1]), Purpose.CUT if mk is not MoveKind.RAPID else Purpose.LINK,
                            feed=feed, center=center, removes=mk is not MoveKind.RAPID,
                            comp="off", pass_id=i))
            pos = (z, r)
        res.moves = out
        if start_tip is not None:
            res.start = (start_tip[0] - off[0], start_tip[1] - off[1])
        elif out:
            res.findings.append(Finding("QM_START_UNKNOWN", Severity.REFUSE,
                                        "Quick Moves: the starting position is unknown; give a From position",
                                        op_id=op.id, actions=["Set From (Z and Ø)"]))
            res.moves = []
            return res
        last = next((m.end for m in reversed(out) if m.end is not None), None)
        if last is not None:
            res.end = last
        if op.params.get("rpm"):
            res.spindle = {"rpm": float(op.params["rpm"]), "dir": "cw", "css": None}
        return res


@register("event", "Event")
class EventPlanner(Planner):
    def plan(self, op: Operation, ctx: PlanContext) -> OpResult:
        res = OpResult(op_id=op.id)
        ev = dict(op.params.get("event") or {})
        if not ev.get("type"):
            res.findings.append(Finding("EVENT_TYPE", Severity.REFUSE, "event has no type", op_id=op.id))
            return res
        if ev["type"] == "spindle" and ev.get("css") and not ctx.profile.can("css"):
            res.findings.append(Finding("CSS_UNAVAILABLE", Severity.REFUSE,
                                        "constant surface speed is unavailable on this machine (manual spindle)",
                                        op_id=op.id))
            return res
        if ev["type"] == "custom":
            ev.setdefault("units", ctx.job.units.value)
            res.findings.append(Finding("CUSTOM_BLOCK", Severity.INFO,
                                        "custom block effects are not modelled; later checks assume no motion",
                                        op_id=op.id))
        kind = MoveKind.DWELL if ev["type"] == "dwell" else MoveKind.EVENT
        res.moves = [Move(kind, purpose=Purpose.EVENT, event=ev)]
        return res
