"""Quick Moves and structured events (architecture A7, Q22, matrix M01, M05).

Quick Moves: ``params["moves"]`` is a list of entries
    {"kind": "rapid"|"feed"|"arc_cw"|"arc_ccw"|"dwell"|"retract",
     "z": .., "d": .. (absolute), "dz": .., "dd": .. (increment, resolved once),
     "feed": .., "radius": .. [+ "large": true] | "cz": .., "cr": .. (arc centre),
     "seconds": .., "distance": .. (retract)}
Omitted axes inherit the previous pose; omitted feed inherits the previous
feed. Rapids remove nothing. Coordinates are typed as the controlled (tip)
point, matching what the operator sees on the controller. All values are
stored in mm, Z axial, ``d``/``dd`` as diameter.

Entry (Codex Quick Moves finding): the operation starts where the tool is,
the incoming pose (or the typed ``from``, which the job planner positions to
and checks). ``res.start`` is that pose, never the first destination, so no
rapid is ever inserted to a cut endpoint. Typed tip coordinates are
converted once to the plan's nose-centre frame through the shared tip offset
(tools.orientation.tip_offset); the post adds the same offset back, so the
typed values are what it writes. One physical pose is carried throughout.
:func:`resolve_moves` is the one resolution used by this planner and by the
desktop move table (start, end, inherited values per row).

Events: ``params["event"]`` = {"type": "stop"|"optional_stop"|"inspection"|
"message"|"dwell"|"spindle"|"coolant"|"comment"|"custom"|"work_offset", ...}.
:func:`event_record` is the one reader; it also accepts the pre-rev-5 flat
form (``params["event"]`` a type string with ``text``/``seconds`` beside it,
Codex rev 5 §1 item 4). Custom blocks carry ``text`` and ``units`` (the units
the text was written in, set when the block is created) and are converted by
the post when output units differ (Q22). An untagged block is posted as
written and never reinterpreted on a later unit change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..geometry.entities import arc_from_radius
from ..model.document import Operation
from ..plan.moves import Move, MoveKind, OpResult, Purpose
from ..validation.findings import Finding, Severity
from .base import PlanContext, Planner, register

_KIND = {"rapid": MoveKind.RAPID, "feed": MoveKind.FEED,
         "arc_cw": MoveKind.ARC_CW, "arc_ccw": MoveKind.ARC_CCW}
MOVE_KINDS = ("rapid", "feed", "arc_cw", "arc_ccw", "dwell", "retract")

EVENT_TYPES = ("stop", "optional_stop", "inspection", "message", "dwell", "coolant", "spindle",
               "comment", "work_offset", "custom")
EVENT_LABELS = {"stop": "Stop (M0)", "optional_stop": "Optional stop (M1)", "inspection": "Inspection stop",
                "message": "Operator message", "dwell": "Dwell", "coolant": "Coolant", "spindle": "Spindle",
                "comment": "Program comment", "work_offset": "Work offset", "custom": "Custom G-code"}


def event_record(params: Dict[str, Any]) -> Dict[str, Any]:
    """The event dict the planner and post read, from either the typed record
    (``{"event": {"type": ...}}``) or the legacy flat preset form
    (``{"event": "stop", "text": "..", "seconds": ..}``). Never raises; an
    empty dict means "no type" (the planner refuses it)."""
    ev = params.get("event")
    if isinstance(ev, dict):
        return dict(ev)
    if not isinstance(ev, str) or not ev.strip():
        return {}
    t = ev.strip().lower()
    out: Dict[str, Any] = {"type": t}
    text = params.get("text")
    if t == "coolant":
        out["on"] = str(text or "on").strip().lower() not in ("off", "0", "false", "m9")
    elif t == "work_offset":
        out["offset"] = str(text or "G54").strip().upper()
    elif text not in (None, ""):
        out["text"] = str(text)
    if params.get("seconds") is not None:
        out["seconds"] = float(params["seconds"])
    if t == "custom" and params.get("units"):
        out["units"] = params["units"]
    return out


_MOTION_WORD = re.compile(r"(?<![A-Z])(?:G\s*0*[0-3](?:\.\d)?(?!\d)|[XZUWIK]\s*[-+.\d#\[])")


def custom_has_motion(text: str) -> bool:
    """True when a custom block may move an axis (G0-G3 or an axis word
    outside comments). Conservative: expressions count as motion."""
    for line in str(text or "").splitlines():
        code = re.sub(r"\([^)]*\)|;.*$", "", line).upper()
        if _MOTION_WORD.search(code):
            return True
    return False


def event_summary(ev: Dict[str, Any]) -> str:
    """One line for the operation tree (rev 5 §D)."""
    t = ev.get("type", "")
    text = str(ev.get("text", "") or "").strip()
    if t == "custom":
        lines = [ln for ln in text.splitlines() if ln.strip()]
        first = lines[0].strip() if lines else "empty"
        more = f" (+{len(lines) - 1} lines)" if len(lines) > 1 else ""
        unit = f" · {ev['units']}" if ev.get("units") else " · untagged"
        return f"{first[:28]}{more}{unit}"
    if t == "dwell":
        return f"G4 {float(ev.get('seconds', 0) or 0):g} s"
    if t == "coolant":
        return ("M7 mist" if ev.get("mode") == "mist" else "M8") if ev.get("on", True) else "M9 off"
    if t == "work_offset":
        return str(ev.get("offset", "G54"))
    if t == "spindle":
        if ev.get("dir") == "stop" or ev.get("on") is False:
            return "M5"
        return f"S{ev.get('rpm', '')} {'M4' if ev.get('dir') == 'ccw' else 'M3'}".replace("S ", "")
    code = {"stop": "M1" if ev.get("optional") else "M0", "optional_stop": "M1", "inspection": "M0",
            "message": "MSG", "comment": ";"}.get(t, t)
    return f"{code} · {text[:32]}" if text else code


# ---- Quick Moves resolution ---------------------------------------------------

@dataclass
class ResolvedMove:
    """One move-table row resolved in the typed (tip) frame."""
    index: int
    kind: str                                   # after retract -> rapid
    start: Optional[Tuple[float, float]]        # (z, r)
    end: Optional[Tuple[float, float]]
    feed: Optional[float] = None
    inherited: Dict[str, bool] = field(default_factory=dict)   # z, x, feed
    center: Optional[Tuple[float, float]] = None
    seconds: Optional[float] = None
    error: Optional[Tuple[str, str]] = None      # (code, text)

    @property
    def length(self) -> Optional[float]:
        if self.start is None or self.end is None:
            return None
        if self.center is not None and self.kind in ("arc_cw", "arc_ccw"):
            import math
            a0 = math.atan2(self.start[1] - self.center[1], self.start[0] - self.center[0])
            a1 = math.atan2(self.end[1] - self.center[1], self.end[0] - self.center[0])
            rad = math.hypot(self.start[0] - self.center[0], self.start[1] - self.center[1])
            sweep = (a1 - a0) % (2 * math.pi)
            if self.kind == "arc_cw":
                sweep = (2 * math.pi - sweep) % (2 * math.pi)
            return rad * (sweep or 2 * math.pi)
        return ((self.end[0] - self.start[0]) ** 2 + (self.end[1] - self.start[1]) ** 2) ** 0.5


def resolve_moves(moves: List[Dict[str, Any]], start: Optional[Tuple[float, float]] = None,
                  feed: Optional[float] = None, clear: float = 1.0) -> List[ResolvedMove]:
    """Resolve Quick Moves entries from ``start`` (z, r tip frame; None =
    unknown). Shared by the planner and the move table, so the start/end the
    table shows is exactly what is planned."""
    out: List[ResolvedMove] = []
    pos = tuple(start) if start is not None else None
    for i, e in enumerate(moves or []):
        kind = e.get("kind", "feed")
        if kind == "dwell":
            out.append(ResolvedMove(i, "dwell", pos, pos, seconds=float(e.get("seconds", 0.5))))
            continue
        z = pos[0] if pos else None
        r = pos[1] if pos else None
        inh = {"z": True, "x": True, "feed": "feed" not in e}
        if "z" in e:
            z, inh["z"] = float(e["z"]), False
        elif "dz" in e:
            z = z + float(e["dz"]) if z is not None else None
            inh["z"] = False
        if "d" in e:
            r, inh["x"] = float(e["d"]) / 2, False
        elif "dd" in e:
            r = r + float(e["dd"]) / 2 if r is not None else None
            inh["x"] = False
        if kind == "retract":
            r = (pos[1] if pos else 0) + float(e.get("distance", clear))
            inh["x"] = False
            kind = "rapid"
        feed = e.get("feed", feed)
        rm = ResolvedMove(i, kind, pos, None, feed=feed, inherited=inh)
        out.append(rm)
        if z is None or r is None:
            rm.error = ("QM_START_UNKNOWN", f"quick move {i + 1}: starting position unknown; give absolute Z and Ø")
            pos = None
            continue
        rm.end = (z, r)
        if kind not in _KIND:
            rm.error = ("QM_KIND", f"quick move {i + 1}: unknown kind {kind!r}")
            continue
        if kind != "rapid" and not feed:
            rm.error = ("QM_FEED", f"quick move {i + 1}: no feed")
        if kind in ("arc_cw", "arc_ccw"):
            if "cz" in e:
                rm.center = (float(e["cz"]), float(e["cr"]))
            elif "radius" in e and pos:
                try:
                    rm.center = arc_from_radius(pos, (z, r), float(e["radius"]), kind == "arc_ccw",
                                                bool(e.get("large", False))).center
                except ValueError as exc:
                    rm.error = ("QM_ARC", f"quick move {i + 1}: {exc}")
                    continue                     # not executed: the next row starts here
            elif not rm.error:
                rm.error = ("QM_ARC", f"quick move {i + 1}: arc needs a radius")
                continue
        pos = (z, r)
    return out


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
        out: List[Move] = []
        clear = ctx.profile.defaults.get("clear_radial_mm", 1.0)
        for rm in resolve_moves(op.params.get("moves", []), pos, op.params.get("feed"), clear):
            if rm.kind == "dwell":
                out.append(Move(MoveKind.DWELL, purpose=Purpose.EVENT,
                                event={"type": "dwell", "seconds": rm.seconds}))
                continue
            if rm.error is not None:
                code, text = rm.error
                res.findings.append(Finding(code, Severity.REFUSE, text, op_id=op.id))
                if code == "QM_START_UNKNOWN":
                    return res
                if code != "QM_FEED":
                    continue
            mk = _KIND[rm.kind]
            z, r = rm.end
            center = rm.center
            if center is not None:
                center = (center[0] - off[0], center[1] - off[1])
            out.append(Move(mk, (z - off[0], r - off[1]), Purpose.CUT if mk is not MoveKind.RAPID else Purpose.LINK,
                            feed=rm.feed, center=center, removes=mk is not MoveKind.RAPID,
                            comp="off", pass_id=rm.index))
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
        ev = event_record(op.params)
        if not ev.get("type"):
            res.findings.append(Finding("EVENT_TYPE", Severity.REFUSE, "event has no type", op_id=op.id))
            return res
        if ev["type"] == "spindle" and ev.get("css") and not ctx.profile.can("css"):
            res.findings.append(Finding("CSS_UNAVAILABLE", Severity.REFUSE,
                                        "constant surface speed is unavailable on this machine (manual spindle)",
                                        op_id=op.id))
            return res
        if ev["type"] == "custom":
            # never default the source unit from the current job units: that
            # would reinterpret the block whenever program units change
            ev.setdefault("motion", custom_has_motion(ev.get("text", "")))
            if not ev.get("units"):
                res.findings.append(Finding("CUSTOM_UNITS_UNTAGGED", Severity.WARNING,
                                            "custom G-code has no source unit; it is posted exactly as written",
                                            op_id=op.id, actions=["Set the unit the block was written in"]))
            res.findings.append(Finding("CUSTOM_BLOCK", Severity.INFO,
                                        "custom block effects are not modelled; "
                                        + ("the preview shows a gap after it" if ev["motion"]
                                           else "later checks assume no motion"),
                                        op_id=op.id))
        if ev["type"] == "message" and not str(ev.get("text", "")).strip():
            res.findings.append(Finding("EVENT_EMPTY_MESSAGE", Severity.WARNING,
                                        "operator message is empty", op_id=op.id))
        kind = MoveKind.DWELL if ev["type"] == "dwell" else MoveKind.EVENT
        res.moves = [Move(kind, purpose=Purpose.EVENT, event=ev)]
        return res
