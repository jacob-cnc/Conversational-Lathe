"""LinuxCNC lathe post (architecture A7, A11; contracts.md post row).

    post(plan, job, profile, units=None) -> PostResult

Follows the Industry conventions (Industry-CAM-Engine
``outputs/gcode_writer.py`` @ ff97050): ``%`` delimiters, the safety line
``G20|G21 G7 G18 G40 G49 G80``, ``G90 G95``, ``S<rpm> M3`` (manual spindle:
S is advisory, M3 enables encoder feedback for G95), manual change
``M5`` + ``(MSG, ...)`` + ``M0`` + ``T<n> M6`` + ``G43``, a runtime tool-table
check after each load, and ``M5 M30 %`` at the end. ASCII only, lines
shorter than 256 characters, X and Z on every motion line.

The post encodes an approved plan and never invents motion. Plan moves are
nose-centre (z, r) mm. The controlled point is

* comp ``computer`` / ``off``: the imaginary tip,
  ``centre + nose_radius * tool.tip_dir()`` (no shift for Q0/Q9 tools);
* comp ``control``: the reference profile (nose path offset back toward the
  part by the nose radius) with G41/G42. The first move of a control span is
  the lead (entry) move and carries G41/G42; the first motion after the
  span carries G40. Arcs whose reference collapses (the rounding arc about a
  convex part corner) emit nothing of their own and map to the next line.

CYCLE moves emit native words from ``move.cycle``::

    {"g": "G76", "words": {"P": 1.5, "Z": -20.0, "I": -0.5, ...}, "plane": "G18"}

Word values are internal mm (or seconds / counts / degrees by word) and are
*native*, i.e. already the controlled point; only ``X`` is a radius that is
written as a diameter under G7. ``move.end`` is where the tool (nose centre)
is left after the cycle.

Every move maps to at least one line (``move_lines``) and every motion line
maps back to the moves that produced it (``line_map``).
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Dict, List, Optional, Tuple

from .. import __version__
from ..geometry.entities import Arc, Line, add, dist, dot, left, mul, unit
from ..geometry.offset import _intersect
from ..model.document import Job, ProjectTool
from ..tools.kinds import effective
from ..plan.moves import Move, MoveKind, Plan, Purpose
from ..units import Units, fmt
from ..validation.findings import Finding, Severity
from .base import PostResult

MAX_LINE = 255
THREAD_K_DECIMALS = {Units.INCH: 6, Units.MM: 5}   # C3: 6 decimals in inch
TOOL_CHECK_DIA_TOL_MM = 0.00005 * 25.4

# Native cycle word kinds. "radius" X is doubled under G7; "radial" G76 I/J/K
# are radial distances that LinuxCNC halves under G7, so they are doubled too
# (L5); "length" converts;
# anything else is written as given.
_CYCLE_KINDS = {
    "G76": {"P": "length", "Z": "length", "I": "radial", "J": "radial", "K": "radial",
            "E": "length", "X": "radius", "R": "num", "Q": "num", "H": "int", "L": "int"},
    "G83": {"X": "radius", "Z": "length", "R": "length", "Q": "length", "P": "num",
            "F": "feed", "L": "int"},
    "G81": {"X": "radius", "Z": "length", "R": "length", "F": "feed", "L": "int"},
    "G82": {"X": "radius", "Z": "length", "R": "length", "P": "num", "F": "feed", "L": "int"},
    "G73": {"X": "radius", "Z": "length", "R": "length", "Q": "length", "F": "feed", "L": "int"},
}
_DRILL_CYCLES = {"G73", "G81", "G82", "G83"}
_CAP_FOR = {"G76": "g76", "G83": "g83", "G81": "g81", "G73": "g73", "G33": "g33"}


G76_J_STEPS = 3          # TC-6: at most three 1e-6 increments


def _g76_tie_guard(out: List[str], w, c: dict, m) -> List[str]:
    """TC-6 (Codex follow-up): the planner's cutting-pass count is frozen in
    ``c["cut_passes"]``. The interpreter's own pass loop is run on the posted
    words (posted units, halved under G7); if its count differs, J is raised
    by the smallest representable step (1e-6), at most three times, and every
    candidate, including the last, is checked against the frozen target.
    Springs (H) are fixed and checked separately. When no candidate works the
    cycle is refused with the explicit G33 alternative; it is never emitted
    silently."""
    from ..threads.g76 import g76_depths
    try:
        idx = {t[0]: n for n, t in enumerate(out) if t[:1].isalpha() and n > 0}
        word = lambda k_: float(out[idx[k_]][1:])          # noqa: E731
        i, j0, k = word("I"), word("J"), word("K")
        r = word("R") if "R" in idx else 1.0
        h = int(word("H")) if "H" in idx else 0
    except (KeyError, ValueError):
        return out
    target = c.get("cut_passes")
    if target is None:
        return out                       # older plan: nothing frozen to compare with
    half = 0.5 if w.profile.diameter_mode else 1.0
    for step in range(G76_J_STEPS + 1):
        j = round(j0 + step * 1e-6, 6)
        if j >= k:
            break
        depths = g76_depths(i * half, j * half, k * half, r, h)
        cuts, springs = len(depths) - h, h
        if cuts == int(target) and springs == int(c.get("h", h)):
            if step:
                out[idx["J"]] = f"J{fmt(j, w.u, 6)}"
            return out
    w.finding("POST_G76_NOT_EQUIVALENT", Severity.REFUSE,
              f"G76 cannot reproduce the planned {int(target)} cutting passes with J within "
              f"{G76_J_STEPS} x 0.000001 of the planned value; the native cycle is not posted as "
              "equivalent. Use explicit synchronized G33 passes (native: false).", m,
              actions=["Use explicit G33 passes", "Change the number of passes"])
    return out


DRILL_EXTRA_DECIMALS = 5   # N1: R/Z/Q may carry up to output decimals + 5


def drill_word_candidates(g: str, c: dict, units: Units):
    """N1 · the (R, Z, Q) word strings to try for a G81/G83/G73, cheapest first:
    for d = output decimals .. +DRILL_EXTRA_DECIMALS, Q at d with R/Z at the
    output precision, then R/Z at d too; at each, Q nearest then one unit of
    the last digit deeper (breaks a float tie at the bottom peck the way the
    plan resolved it)."""
    base, u = units.decimals, units.to_mm
    r, z, q = float(c["r"]) / u, float(c["z"]) / u, float(c.get("q") or 0.0) / u
    has_q = g in ("G83", "G73") and q > 0
    seen = set()
    for d in range(base, base + DRILL_EXTRA_DECIMALS + 1):
        for drz in ((base, d) if d > base else (base,)):
            for dq in ((0, 1) if has_q else (0,)):
                qv = round(q, d) + dq * 10 ** -d if has_q else 0.0
                key = (fmt(r, units, drz), fmt(z, units, drz), fmt(qv, units, d) if has_q else None)
                if key not in seen:
                    seen.add(key)
                    yield key


def drill_words(g: str, c: dict, m: Move, units: Units):
    """Choose the posted R/Z/Q text so the controller's own expansion of the
    words (in posted units, float for float) reproduces every planned peck,
    return and the final depth within one output digit (half the
    CYCLE_EQUIVALENCE tolerance, which is not changed). Returns
    ((R, Z, Q), worst residual mm) or (None, best residual) when no
    candidate holds. Codex G83 finding: a 5 mm peck posted as Q0.1969
    drifted 5.3 um by Z-17."""
    from ..replay.cycles import drill_residual, planned_drill_points, posted_drill_points
    planned = planned_drill_points(m)
    budget = 10 ** -units.decimals * units.to_mm
    best = None
    for rs, zs, qs in drill_word_candidates(g, c, units):
        pts = posted_drill_points(g, float(rs), float(zs), float(qs) if qs else 0.0, units.to_mm)
        worst, _ = drill_residual(pts, planned)
        if worst is not None and worst <= budget + 1e-12:
            return (rs, zs, qs), worst
        if worst is not None and (best is None or worst < best):
            best = worst
    return None, best


def _ascii(text: str) -> str:
    text = str(text).replace("\u00b0", " deg").replace("\u00d8", "D").replace("\u2300", "D")
    text = text.encode("ascii", "replace").decode("ascii")
    return re.sub(r"[()\r\n]", " ", text).strip()


def _tool_q(tool: ProjectTool, profile) -> int:
    return tool.q()          # one shared mapping (tools.orientation, L3)


def _tip_vec(tool: Optional[ProjectTool], profile) -> Tuple[float, float]:
    from ..tools.orientation import tip_offset
    return tip_offset(tool)       # one conversion (drills: point, no nose shift)


def cam_tool_comment(tool: ProjectTool, profile, units: Units) -> str:
    """``; CAM_TOOL_V1 T1 UNIT=in INSERT=CNMG NR=0.008 Q=3`` (A11, M09)."""
    def enc(v: str) -> str:
        return re.sub(r"[%=\s;()]", lambda m: "%%%02X" % ord(m.group()), _ascii(v))
    parts = [f"; CAM_TOOL_V1 T{tool.number}", f"UNIT={units.value}"]
    if tool.insert:
        parts.append(f"INSERT={enc(tool.insert)}")
    parts.append(f"NR={fmt(tool.nose_radius / units.to_mm, units, units.decimals + 1)}")
    parts.append(f"Q={_tool_q(tool, profile)}")
    parts.append(f"KIND={tool.kind}")
    if tool.width:
        parts.append(f"W={fmt(tool.width / units.to_mm, units, units.decimals + 1)}")
    if tool.diameter:
        parts.append(f"DIA={fmt(tool.diameter / units.to_mm, units, units.decimals + 1)}")
    if tool.profile:
        parts.append("PROFILE=custom")
    return " ".join(parts)


class _Writer:
    def __init__(self, plan: Plan, job: Job, profile, units: Units):
        self.plan, self.job, self.profile, self.u = plan, job, profile, units
        self.lines: List[str] = []
        self.line_map: Dict[int, List[str]] = {}
        self.move_lines: Dict[str, List[int]] = {}
        self.findings: List[Finding] = []
        self.ops = {o.op_id: o for o in plan.ops}
        self.tool: Optional[ProjectTool] = None
        self.tool_no: Optional[int] = None
        self.feed: Optional[float] = None
        self.feed_mode: Optional[str] = None
        self.rpm: Optional[float] = None
        self.spindle_on = False
        self.comp: Optional[str] = None        # "G41" | "G42" | None
        self.op_id: Optional[str] = None
        self.ocode = 9000
        self.pending_ids: List[str] = []       # collapsed comp moves waiting for a line
        self.caps_used: set = set()
        self.drill_residuals: Dict[str, float] = {}   # N1: move id -> worst posted residual mm

    # ---- formatting --------------------------------------------------
    def n(self, mm: float) -> str:
        return fmt(mm / self.u.to_mm, self.u)

    def x(self, r_mm: float) -> str:
        return self.n(2.0 * r_mm if self.profile.diameter_mode else r_mm)

    def emit(self, text: str, ids: Optional[List[str]] = None, note: str = "") -> int:
        if note:
            text = f"{text} ; {_ascii(note)}" if text else f"; {_ascii(note)}"
        if len(text) > MAX_LINE:
            text = text[:MAX_LINE]
        self.lines.append(text)
        ln = len(self.lines)
        ids = list(ids or [])
        if self.pending_ids and ids:
            ids = self.pending_ids + ids
            self.pending_ids = []
        if ids:
            self.line_map[ln] = ids
            for mid in ids:
                self.move_lines.setdefault(mid, []).append(ln)
        return ln

    def finding(self, code, sev, msg, move: Optional[Move] = None, **kw):
        self.findings.append(Finding(code, sev, msg, op_id=(move.op_id if move else None),
                                     move_ids=[move.move_id] if move and move.move_id else [], **kw))

    # ---- tool handling ----------------------------------------------
    def tool_lines(self, number: int, ids: List[str], first: bool, note: str = ""):
        tool = effective(self.job.tool_by_number(number))
        if self.comp:
            self.emit("G40", ids, "comp off for tool change")
            self.comp = None
        if not first:
            self.emit("M5", ids, "spindle stop for tool change")
            self.spindle_on = False
            desc = _ascii(tool.description) if tool else ""
            self.emit(f"(MSG, Change to T{number} {desc}".rstrip() + ")", ids)
            self.emit("M0", ids, "mandatory stop - change tool")
        label = f"load T{number}" + (f" - {_ascii(tool.description)}" if tool and tool.description else "")
        self.emit(f"T{number} M6", ids, note or label)
        self.emit("G43", ids, "tool length comp on")
        if tool is None:
            self.findings.append(Finding("POST_TOOL_UNDEFINED", Severity.WARNING,
                                         f"T{number} is called but not defined in the job; "
                                         "motion is posted at the nose centre with no tip shift.",
                                         move_ids=list(ids)))
        elif self.profile.defaults.get("tool_check", False):
            # L-W3.2: optional, off by default; ordinary output carries only the
            # CAM_TOOL_V1 comments. #5410 holds the TABLE diameter in the
            # table's (machine) units; G20/G21 does not convert it.
            self.ocode += 1
            o = f"o{self.ocode}"
            q = _tool_q(tool, self.profile)
            tu = self.profile.base_units
            dia = 2.0 * tool.nose_radius / tu.to_mm
            tol = TOOL_CHECK_DIA_TOL_MM / tu.to_mm
            self.emit(f"; --- advisory tool check: program generated for T{number} D{dia:.6f} Q{q} ---")
            self.emit(f"{o} if [[#5400 NE {number}] OR [ABS[#5410 - {dia:.6f}] GT {tol:.6f}] OR [#5413 NE {q}]]")
            self.emit(f"  (DEBUG, TOOL MISMATCH: program expects T{number} D{dia:.4f} Q{q} - "
                      f"LinuxCNC has T#5400 D#5410 Q#5413. Advisory only.)")
            # J3/C6: geometry discrepancies are advisory; never pause or gate start/restart.
            self.emit(f"{o} endif")
        self.tool, self.tool_no = tool, number

    def ensure_tool(self, move: Move):
        op = self.ops.get(move.op_id) if move.op_id else None
        want = op.tool_number if op else None
        if want is not None and want != self.tool_no:
            self.finding("POST_IMPLICIT_TOOL_CHANGE", Severity.WARNING,
                         f"Operation {move.op_id} needs T{want} but the plan has no tool-change "
                         f"event before it; the post inserted the manual change sequence.", move)
            self.tool_lines(want, [move.move_id] if move.move_id else [], first=self.tool_no is None)

    def ensure_spindle(self, move: Move):
        op = self.ops.get(move.op_id) if move.op_id else None
        if op and op.feed_mode != self.feed_mode:
            word = "G94" if op.feed_mode == "per_min" else "G95"
            self.emit(word, [], "feed per minute" if word == "G94" else "feed per revolution")
            self.feed_mode, self.feed = op.feed_mode, None
        sp = (op.spindle if op else None) or {}
        if sp.get("css"):
            self.finding("POST_CSS_UNAVAILABLE", Severity.WARNING,
                         "CSS requested but this machine has manual spindle speed; posted constant RPM.",
                         move)
        rpm = sp.get("rpm")
        if rpm is None and not self.spindle_on and move.kind is not MoveKind.RAPID:
            rpm = self.rpm or self.profile.spindle.get("default_rpm", 500)
        if rpm is not None and (not self.spindle_on or rpm != self.rpm):
            d = "M4" if sp.get("dir") == "ccw" else "M3"
            manual = self.profile.spindle.get("manual_speed")
            self.emit(f"S{rpm:.0f} {d}", [],
                      "set spindle manually - M3 enables encoder for feed/rev" if manual else "spindle on")
            self.rpm, self.spindle_on = rpm, True

    # ---- coordinates ------------------------------------------------
    def ctl(self, p, move: Optional[Move] = None) -> Tuple[float, float]:
        if move is not None and getattr(move, "ref", "centre") == "tip":
            return (p[0], p[1])
        v = _tip_vec(self.tool, self.profile)
        return (p[0] + v[0], p[1] + v[1])

    def fword(self, move: Move) -> str:
        if move.feed is None or move.feed == self.feed:
            return ""
        self.feed = move.feed
        per_min = self.feed_mode == "per_min"
        return f" F{fmt(move.feed / self.u.to_mm, self.u, (1 if self.u is Units.MM else 2) if per_min else self.u.decimals + 1)}"


def _motion_index(moves: List[Move]) -> List[int]:
    return [i for i, m in enumerate(moves) if m.is_motion()]


def _seg_of(prev_end, m: Move):
    if m.kind in (MoveKind.ARC_CW, MoveKind.ARC_CCW) and m.center is not None:
        return Arc(tuple(prev_end), tuple(m.end), tuple(m.center), m.kind is MoveKind.ARC_CCW)
    return Line(tuple(prev_end), tuple(m.end))


def _control_spans(moves: List[Move]) -> List[List[int]]:
    """Runs of motion moves with comp == control. Events inside a run do not
    break it (delayed compensation through comments, dwell and stops), tool
    changes do."""
    spans, cur = [], []
    for i, m in enumerate(moves):
        if m.is_motion() and m.comp == "control" and m.kind is not MoveKind.THREAD:
            cur.append(i)
        elif m.is_motion() or m.kind is MoveKind.CYCLE or (
                m.kind is MoveKind.EVENT and (m.event or {}).get("type") in ("tool_change", "first_tool")):
            if cur:
                spans.append(cur)
            cur = []
    if cur:
        spans.append(cur)
    return spans


def control_comp_problems(moves: List[Move], tool_of) -> List[tuple]:
    """(first move, reason) for every controller-comp span that cannot be
    posted with G41/G42. ``tool_of(move)`` returns the move's ProjectTool.
    Shared by validation so the problem is reported before posting."""
    out = []
    for span in _control_spans(moves):
        code, refs = _reference(moves, span, tool_of(moves[span[0]]))
        if code is None:
            out.append((moves[span[0]], refs))
    return out


def _reference(moves, span, tool: Optional[ProjectTool]):
    """Reference profile for a control-comp span. Returns (code, refs) where
    refs[i] = (kind, end, center) for each move index of the span (None when
    the segment collapsed), or (None, reason) when comp cannot be applied."""
    nr = tool.nose_radius if tool else 0.0
    entry, body = span[0], span[1:]
    if not body:
        return None, "a compensated span needs a lead move and at least one profile move"
    if moves[entry].kind not in (MoveKind.FEED, MoveKind.RAPID):
        return None, "the lead move of a compensated span must be a straight line"
    segs, prev = [], moves[entry].end
    for i in body:
        segs.append((i, _seg_of(prev, moves[i])))
        prev = moves[i].end
    tip = tool.tip_dir() if tool else (-1.0, -1.0)
    code = None
    for _, s in segs:
        if s.length < 1e-9:
            continue
        t = s.tangent_at_start()
        side = dot(left(t), unit(tip))
        if abs(side) > 0.1:
            code = "G42" if side > 0 else "G41"
            break
    if code is None:
        return None, "could not decide the compensation side from the path and tool tip"
    d = nr if code == "G42" else -nr
    offs = []
    for i, s in segs:
        o = s.offset(d) if nr > 0 else s
        if o is None or o.length < 1e-9:
            offs.append((i, None, s))
        else:
            offs.append((i, o, s))
    # join neighbours (gaps where corners were sharp on the nose path)
    kept = [k for k, (_, o, _) in enumerate(offs) if o is not None]
    for a, b in zip(kept, kept[1:]):
        oa, ob = offs[a][1], offs[b][1]
        if dist(oa.end, ob.start) > 1e-7:
            near = offs[a][2].end
            p = _intersect(oa, ob, near)
            if p is None:
                return None, "could not join the reference profile at a corner"
            offs[a] = (offs[a][0], oa.with_ends(oa.start, p), offs[a][2])
            offs[b] = (offs[b][0], ob.with_ends(p, ob.end), offs[b][2])
    if not kept:
        return None, "the whole reference profile collapsed"
    refs = {}
    first = offs[kept[0]][1]
    refs[entry] = ("line", first.start, None)
    for i, o, _ in offs:
        if o is None:
            refs[i] = None
        elif isinstance(o, Arc):
            refs[i] = ("arc", o.end, o.center)
        else:
            refs[i] = ("line", o.end, None)
    return code, refs


def post(plan: Plan, job: Job, profile, units: Optional[Units] = None) -> PostResult:
    u = Units.parse(units) if units is not None else job.units
    w = _Writer(plan, job, profile, u)
    moves = plan.moves
    ids = [m.move_id or f"{m.op_id or 'm'}:{i}" for i, m in enumerate(moves)]
    for m, mid in zip(moves, ids):
        if not m.move_id:
            m.move_id = mid   # local label only; the job planner normally assigns these

    # ---- control-comp spans (need tool per move) --------------------
    tool_at: Dict[int, Optional[ProjectTool]] = {}
    cur = None
    for i, m in enumerate(moves):
        ev = m.event or {}
        if m.kind is MoveKind.EVENT and ev.get("type") in ("tool_change", "first_tool"):
            cur = effective(job.tool_by_number(int(ev.get("tool", ev.get("number", ev.get("t", 0))))))
        elif m.op_id in w.ops and w.ops[m.op_id].tool_number is not None:
            t = effective(job.tool_by_number(w.ops[m.op_id].tool_number))
            if cur is None or (t is not None and t.number != cur.number):
                cur = t
        tool_at[i] = cur
    comp_ok = profile.can("control_comp")
    span_ref: Dict[int, tuple] = {}        # move index -> ref
    span_code: Dict[int, str] = {}         # entry index -> G41/G42
    span_last: set = set()
    for span in _control_spans(moves):
        tool = tool_at.get(span[0])
        if not comp_ok:
            reason = "this machine profile has no controller compensation"
            code, refs = None, reason
        else:
            code, refs = _reference(moves, span, tool)
        if code is None:
            # L-W3.1: an explicit Control request is never switched to Computer
            # here; the planner/validation explain and offer the alternative.
            m0 = moves[span[0]]
            w.finding("POST_COMP_UNSUITABLE", Severity.REFUSE,
                      f"Controller compensation cannot be posted ({refs}). The text below shows the "
                      "nose-centre path for review only. Choose Computer compensation or change the "
                      "lead-in.", m0)
            continue
        span_code[span[0]] = code
        span_ref.update(refs)
        span_last.add(span[-1])

    # ---- header -----------------------------------------------------
    w.emit("%")
    w.emit(f"; {_ascii(job.name)} - Conversational Lathe {__version__}")
    w.emit(f"; Job revision {plan.job_revision}, machine {profile.id}, units {u.value}"
           f" ({'diameter' if profile.diameter_mode else 'radius'} X)")
    if profile.spindle.get("manual_speed"):
        w.emit("; Manual spindle: S is advisory, set the speed by hand. M3 enables encoder feedback.")
    used = []
    for o in plan.ops:
        if o.tool_number is not None and o.tool_number not in used:
            used.append(o.tool_number)
    for m in moves:
        ev = m.event or {}
        if ev.get("type") in ("tool_change", "first_tool"):
            n = int(ev.get("tool", ev.get("number", ev.get("t", 0))))
            if n not in used:
                used.append(n)
    if profile.defaults.get("tool_comments", True):
        for n in used:
            t = effective(job.tool_by_number(n))
            if t:
                w.emit(cam_tool_comment(t, profile, u))
    w.emit(f"{u.gcode} G7 G18 G40 G49 G80" if profile.diameter_mode else f"{u.gcode} G8 G18 G40 G49 G80",
           [], "safety line")
    w.emit("G90 G95", [], "absolute, feed per revolution")
    w.feed_mode = "per_rev"
    if job.setup.work_offset and job.setup.work_offset != "G54":
        w.emit(job.setup.work_offset, [], "work offset")

    # ---- body -------------------------------------------------------
    pos: Optional[Tuple[float, float]] = None  # nose centre
    for i, m in enumerate(moves):
        mid = ids[i]
        if m.op_id != w.op_id and m.op_id is not None:
            op = w.ops.get(m.op_id)
            jop = job.operation(m.op_id)
            name = (jop.name or jop.type) if jop else m.op_id
            if jop is not None and "#" in m.op_id:      # profile stage (model/profile_op.py)
                from ..model.profile_op import stage_label
                name = f"{name} - {stage_label(m.op_id)}"
            w.emit("")
            w.emit(f"; === {_ascii(name)} ({m.op_id}) ===")
            w.op_id = m.op_id
            if m.kind is not MoveKind.EVENT:
                w.ensure_tool(m)
                w.ensure_spindle(m)
        if m.kind is MoveKind.EVENT:
            _event(w, m, mid, first_tool=w.tool_no is None)
            continue
        if m.kind is MoveKind.DWELL:
            sec = (m.event or {}).get("seconds", m.feed or 0.0)
            w.emit(f"G4 P{float(sec):.2f}", [mid], "dwell")
            continue
        if m.kind is MoveKind.CYCLE:
            w.ensure_tool(m)
            w.ensure_spindle(m)
            _cycle(w, m, mid)
            if m.end is not None:
                pos = tuple(m.end)
            continue
        # motion
        if w.tool_no is None:
            w.ensure_tool(m)
        w.ensure_spindle(m)
        if m.end is None:
            w.finding("POST_MOTION_WITHOUT_END", Severity.REFUSE, "Motion move has no end point.", m)
            w.emit("", [mid], f"move {mid} has no end point - not posted")
            continue
        prefix = ""
        if i in span_code:
            prefix = span_code[i] + " "
            w.comp = span_code[i]
        elif w.comp and i not in span_ref:
            prefix = "G40 "
            w.comp = None
        note = _note(m)
        if i in span_ref:
            ref = span_ref[i]
            if ref is None:
                w.pending_ids.append(mid)   # collapsed rounding arc
                pos = tuple(m.end)
                continue
            kind, end, center = ref
            if kind == "arc":
                start_ref = _last_ref_end(span_ref, moves, i)
                g = "G3" if m.kind is MoveKind.ARC_CCW else "G2"
                ii = center[1] - start_ref[1]
                kk = center[0] - start_ref[0]
                w.emit(f"{prefix}{g} X{w.x(end[1])} Z{w.n(end[0])} I{w.n(ii)} K{w.n(kk)}{w.fword(m)}",
                       [mid], note)
            else:
                g = "G0" if m.kind is MoveKind.RAPID else "G1"
                fw = "" if g == "G0" else w.fword(m)
                w.emit(f"{prefix}{g} X{w.x(end[1])} Z{w.n(end[0])}{fw}", [mid], note)
            pos = tuple(m.end)
            continue
        end = w.ctl(m.end, m)
        if m.kind is MoveKind.RAPID:
            w.emit(f"{prefix}G0 X{w.x(end[1])} Z{w.n(end[0])}", [mid], note)
        elif m.kind is MoveKind.FEED:
            w.emit(f"{prefix}G1 X{w.x(end[1])} Z{w.n(end[0])}{w.fword(m)}", [mid], note)
        elif m.kind in (MoveKind.ARC_CW, MoveKind.ARC_CCW):
            if pos is None or m.center is None:
                w.finding("POST_ARC_UNDEFINED", Severity.REFUSE,
                          "Arc has no start position or centre.", m)
                w.emit("", [mid], f"arc {mid} not posted: no start or centre")
            else:
                g = "G3" if m.kind is MoveKind.ARC_CCW else "G2"
                ii = m.center[1] - pos[1]          # radial, never doubled
                kk = m.center[0] - pos[0]
                w.emit(f"{prefix}{g} X{w.x(end[1])} Z{w.n(end[0])} I{w.n(ii)} K{w.n(kk)}{w.fword(m)}",
                       [mid], note)
        elif m.kind is MoveKind.THREAD:
            w.caps_used.add("g33")
            lead = m.feed or 0.0
            k = lead
            if (m.cycle or {}).get("k") is not None:
                k = float(m.cycle["k"])          # job planner: already taper-corrected (C3)
            elif pos is not None and abs(m.end[0] - pos[0]) > 1e-9:
                k = lead * math.sqrt(1.0 + ((m.end[1] - pos[1]) / (m.end[0] - pos[0])) ** 2)
            if lead <= 0:
                w.finding("POST_THREAD_NO_LEAD", Severity.REFUSE, "Thread move has no lead.", m)
            kd = THREAD_K_DECIMALS[u]
            w.emit(f"{prefix}G33 X{w.x(end[1])} Z{w.n(end[0])} K{fmt(k / u.to_mm, u, kd)}", [mid],
                   note or "synchronized pass")
        pos = tuple(m.end)

    # ---- end --------------------------------------------------------
    leftover, w.pending_ids = w.pending_ids, []
    w.emit("")
    if w.comp:
        w.emit("G40", [], "comp off")
    w.emit("M5", [], "spindle stop")
    w.emit("M30", [], "end of program")
    w.emit("%")
    if leftover:
        ln = len(w.lines) - 1     # the M30 line
        for mid in leftover:
            w.line_map.setdefault(ln, []).append(mid)
            w.move_lines.setdefault(mid, []).append(ln)
    for cap in sorted(w.caps_used):
        c = profile.capabilities.get(cap)
        if isinstance(c, dict):
            if not c.get("available", True):
                w.findings.append(Finding("POST_CAPABILITY_UNAVAILABLE", Severity.REFUSE,
                                          f"Output uses {cap.upper()} which this machine does not "
                                          f"support: {c.get('reason', '')}".strip()))
            elif profile.level(cap) != "qualified":
                lvl = "verified" if profile.level(cap) == "verified" else "available only"
                w.findings.append(Finding("POST_CAPABILITY_UNQUALIFIED", Severity.INFO,
                                          f"Output uses {cap.upper()} ({lvl}); not qualified for "
                                          "machine-ready use."))
    for mid in ids:
        if mid not in w.move_lines:
            w.findings.append(Finding("POST_MOVE_UNMAPPED", Severity.WARNING,
                                      f"Move {mid} produced no output line.", move_ids=[mid]))
    text = "\n".join(w.lines) + "\n"
    return PostResult(text=text, units=u, line_map=w.line_map, move_lines=w.move_lines,
                      cycle_residuals=dict(w.drill_residuals),
                      digest=hashlib.sha256(text.encode("ascii")).hexdigest(),
                      job_revision=plan.job_revision, findings=w.findings)


def _last_ref_end(span_ref, moves, i):
    for j in range(i - 1, -1, -1):
        r = span_ref.get(j, "missing")
        if r == "missing":
            continue
        if r is not None:
            return r[1]
    return moves[i].end


def _note(m: Move) -> str:
    bits = []
    if m.pass_id is not None:
        bits.append(f"pass {m.pass_id}")
    p = m.purpose.value if isinstance(m.purpose, Purpose) else str(m.purpose)
    if p != "cut" or not bits:
        bits.append(p)
    return " ".join(bits)


def _event(w: _Writer, m: Move, mid: str, first_tool: bool):
    ev = dict(m.event or {})
    t = ev.get("type", "custom")
    msg = _ascii(ev.get("message", ev.get("text", "")))
    if t == "tool_change":
        n = int(ev.get("tool", ev.get("number", ev.get("t", 0))))
        w.tool_lines(n, [mid], first=first_tool)
    elif t == "first_tool":
        n = int(ev.get("tool", 0))
        desc = _ascii(ev.get("description", ""))
        if w.profile.defaults.get("first_tool_stop", False):
            # L-W3.3: optional, off by default (setup sheet and controller
            # review show the first tool)
            w.emit(f"(MSG, Setup: load T{n} {desc}".rstrip() + ", confirm stock and datum, then Cycle Start)", [mid])
            w.emit("M0", [mid], "setup confirmation")
        else:
            w.emit(f"; Setup: T{n} {desc}".rstrip(), [mid])
        w.tool_lines(n, [mid], first=True)
    elif t == "optional_stop":
        if msg:
            w.emit(f"(MSG, {msg})", [mid])
        w.emit("M1", [mid], "optional stop")
    elif t in ("stop", "inspection"):
        if t == "inspection" or not ev.get("optional"):
            if ev.get("spindle_stop", t == "inspection"):
                w.emit("M5", [mid], "spindle stop")
                w.spindle_on = False
        if msg:
            w.emit(f"(MSG, {msg})", [mid])
        w.emit("M1" if ev.get("optional") else "M0", [mid], t)
    elif t == "separation":
        if ev.get("pause", w.profile.defaults.get("separation_pause", True)):
            w.emit(f"(MSG, {msg or 'Part separated - remove the part, then Cycle Start'})", [mid])
            w.emit("M0", [mid], "separation pause")
        else:
            w.emit("; part separates here", [mid])
    elif t == "message":
        # operator message without a stop (rev 5 R4): LinuxCNC shows it
        w.emit(f"(MSG, {msg})", [mid])
    elif t == "comment":
        w.emit(f"; {msg}", [mid])
    elif t == "spindle":
        if ev.get("css"):
            w.finding("POST_CSS_UNAVAILABLE", Severity.WARNING,
                      "CSS requested but this machine has manual spindle speed; posted constant RPM.", m)
        if ev.get("rpm") is None and ev.get("dir") not in ("stop",) and ev.get("on") is not False \
                and ev.get("css"):
            return
        if ev.get("dir") == "stop" or ev.get("on") is False:
            w.emit("M5", [mid], "spindle stop")
            w.spindle_on = False
        else:
            rpm = ev.get("rpm", w.rpm or w.profile.spindle.get("default_rpm", 500))
            note = ("set spindle manually - M3 enables encoder for feed/rev"
                    if w.profile.spindle.get("manual_speed") else "spindle")
            w.emit(f"S{float(rpm):.0f} {'M4' if ev.get('dir') == 'ccw' else 'M3'}", [mid], note)
            w.rpm, w.spindle_on = rpm, True
    elif t == "coolant":
        on = ev.get("on", True)
        w.emit(("M7" if ev.get("mode") == "mist" else "M8") if on else "M9", [mid], "coolant")
    elif t == "dwell":
        w.emit(f"G4 P{float(ev.get('seconds', 0)):.2f}", [mid], "dwell")
    elif t == "work_offset":
        w.emit(str(ev.get("offset", "G54")).upper(), [mid], "work offset")
    elif t == "custom":
        text = str(ev.get("text", ""))
        src = ev.get("units")
        if src and Units.parse(src) is not w.u:
            from ..blocks import convert_block
            conv = convert_block(text, Units.parse(src), w.u)
            text = conv.text
            for a in conv.ambiguous:
                w.finding("POST_CUSTOM_AMBIGUOUS", Severity.WARNING,
                          f"Custom block unit conversion is ambiguous: {a}", m)
        out = [ln for ln in text.splitlines()] or [""]
        for ln in out:
            clean = _ascii(ln) if ln.strip().startswith(";") else ln.encode("ascii", "replace").decode()
            w.emit(clean, [mid])
        w.finding("POST_CUSTOM_BLOCK", Severity.INFO,
                  "Custom block posted verbatim; its effects are not checked.", m)
    else:
        w.emit(f"; event {t}", [mid])
        w.finding("POST_EVENT_UNKNOWN", Severity.WARNING, f"Unknown event type {t!r} posted as a comment.", m)


def _drill_precision(out: List[str], w: _Writer, g: str, c: dict, m: Move) -> List[str]:
    words, res = drill_words(g, c, m, w.u)
    if words is None:
        w.finding("POST_DRILL_NOT_EQUIVALENT", Severity.REFUSE,
                  f"{g} cannot reproduce the planned pecks within "
                  f"{10 ** -w.u.decimals:g} {'in' if w.u is Units.INCH else 'mm'} at up to "
                  f"{w.u.decimals + DRILL_EXTRA_DECIMALS} decimals"
                  + (f" (closest {res:.4f} mm)" if res is not None else " (peck count differs)")
                  + "; the native cycle is not posted as equivalent. Use explicit moves (native: false).",
                  m, actions=["Use explicit moves"])
        return out
    rs, zs, qs = words
    rep = {"R": rs, "Z": zs, "Q": qs}
    out = [t[0] + rep[t[0]] if n > 0 and t[:1] in rep and rep[t[0]] is not None else t
           for n, t in enumerate(out)]
    w.drill_residuals[m.move_id] = res
    return out


def _cycle(w: _Writer, m: Move, mid: str):
    c = dict(m.cycle or {})
    g = str(c.get("g", "")).upper()
    if not g:
        w.finding("POST_CYCLE_EMPTY", Severity.REFUSE, "Cycle move has no G word.", m)
        w.emit("", [mid], "cycle without G word - not posted")
        return
    cap = _CAP_FOR.get(g)
    if cap:
        w.caps_used.add(cap)
    words = c.get("words")
    if words is None:
        words = {}
        for k, v in c.items():
            key = k[:-7] if k.endswith("_radius") else k
            if len(key) == 1 and key.isalpha() and key.lower() != "g" and v is not None:
                words[key.upper()] = v
    order = {"G76": "PZIJKRQHEL", "G83": "XZRQPFL", "G81": "XZRFL", "G82": "XZRPFL", "G73": "XZRQFL"}
    seq = order.get(g, "")
    words = dict(sorted(words.items(), key=lambda kv: seq.index(kv[0]) if kv[0] in seq else 99))
    kinds = _CYCLE_KINDS.get(g, {})
    out = [g]
    for k, v in words.items():
        kind = kinds.get(k, "length" if isinstance(v, float) else "num")
        if kind == "radius":
            out.append(f"{k}{w.x(float(v))}")
        elif kind == "radial" and k == "I":
            val = float(v) * (2.0 if w.profile.diameter_mode else 1.0)
            out.append(f"{k}{w.n(val)}")
        elif kind == "radial" or (kind == "length" and g == "G76" and k == "P"):
            # lead and depth words set the pass sequence: keep 6 decimals (C3)
            val = float(v) / w.u.to_mm
            if kind == "radial" and w.profile.diameter_mode:
                val *= 2.0                       # L5: G7 halves I/J/K
            if k == "J":
                # round the first depth UP so J*sqrt(n) reaches K on the planned
                # pass, not one sliver pass later (checked by replay.cycles)
                val = math.ceil(val * 1e6 - 1e-6) / 1e6
            out.append(f"{k}{fmt(val, w.u, 6)}")
        elif kind == "length":
            out.append(f"{k}{w.n(float(v))}")
        elif kind == "feed":
            out.append(f"{k}{fmt(float(v) / w.u.to_mm, w.u, w.u.decimals + 1)}")
        elif kind == "int" or (isinstance(v, int) and not isinstance(v, bool)):
            out.append(f"{k}{int(v)}")
        else:
            out.append(f"{k}{fmt(float(v), Units.MM, 4)}")
    if g == "G76":
        out = _g76_tie_guard(out, w, c, m)
    elif g in _DRILL_CYCLES and m.expand and "r" in c and "z" in c:
        out = _drill_precision(out, w, g, c, m)
    plane = c.get("plane") or ("G17" if g in _DRILL_CYCLES else None)
    if plane and plane != "G18":
        w.emit(plane, [mid], "cycle plane (axial drilling)")
    if g in _DRILL_CYCLES:
        out.insert(0, "G99")                     # return to R explicitly (plan ends at R)
    w.emit(" ".join(out), [mid], c.get("note", "native cycle"))
    if g in _DRILL_CYCLES:
        w.emit("G80", [mid], "cancel cycle")
    if plane and plane != "G18":
        w.emit("G18", [mid], "back to ZX plane")
