"""One execution sequence for the preview (docs/build/preview-architecture.md, PR A).

Qt-free and read-only: built once per plan from ``Plan.moves`` and never
mutates them. Every motion the machine is predicted to make becomes a
:class:`Span`, in execution order, including

* the first approach, seeded from the same resolved start pose as the job
  planner (``job.setup.start_pose`` or the machine default),
* native cycle children (G76 strokes, G83 pecks) expanded exactly once from
  ``Move.expand`` and addressed by parent move id + child ordinal,
* zero-length positioning records (kept for identity, zero travel),
* the final park, keeping the last tool.

Events (first tool, tool change, stop, dwell, spindle, custom text) sit
between spans at their execution position. Tool identity follows the
first_tool / tool_change events: the park before a change belongs to the
outgoing tool, the approach after it to the incoming tool. An unknown start,
a cycle without an expansion, or a custom block that may move the machine
breaks continuity: the next span has ``start=None`` and ``gap_before=True``
and is never connected to the previous one.

The posted line map stays authoritative; this module only indexes spans to
parent move ids and back.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..geometry.entities import Arc, Line
from ..plan.moves import Move, MoveKind, Plan, Purpose

Pt = Tuple[float, float]
MOTION = (MoveKind.RAPID, MoveKind.FEED, MoveKind.ARC_CW, MoveKind.ARC_CCW, MoveKind.THREAD)
# event types that stop playback (manual action or a required stop)
STOP_EVENTS = ("tool_change", "first_tool", "stop", "optional_stop", "inspection", "manual")
# custom blocks may contain motion the planner cannot see
BREAK_EVENTS = ("custom",)


@dataclass
class Event:
    move_index: int                  # index in Plan.moves
    move_id: Optional[str]
    type: str
    before_span: int                 # executes before span[before_span] (== len(spans) at the end)
    tool: Optional[int] = None       # tool number in effect after the event
    stops: bool = False
    data: dict = field(default_factory=dict)


@dataclass
class Span:
    """One predicted motion, duck-typed like a Move for the existing painters."""
    index: int
    move_index: int                  # parent index in Plan.moves
    parent_id: Optional[str]         # parent move id (the posted line map key)
    child: Optional[int]             # ordinal inside a native cycle, None for plain moves
    kind: MoveKind
    start: Optional[Pt]
    end: Pt
    center: Optional[Pt]
    ref: str                         # "centre" | "tip" (Move.ref)
    purpose: Purpose
    op_id: Optional[str]
    pass_id: Optional[int]
    feed: Optional[float]
    tool: Optional[int]
    cycle: Optional[str] = None      # "G76", "G83" ... for cycle children
    thread_start: Optional[int] = None   # G76: start index (separate from pass)
    stroke: Optional[int] = None     # G76: synchronized stroke no. / G83: feed peck no. (1-based)
    gap_before: bool = False
    predicted: bool = False          # cycle child: predicted motion, not posted words
    length: float = 0.0

    # -- Move-like attributes for painters and tooltips ------------------------
    @property
    def move_id(self) -> Optional[str]:
        if self.child is None:
            return self.parent_id
        return f"{self.parent_id}#{self.child + 1}"

    def is_motion(self) -> bool:
        return True

    @property
    def arc(self) -> bool:
        return self.kind in (MoveKind.ARC_CW, MoveKind.ARC_CCW) and self.center is not None

    def entity(self):
        """Exact geometry (geometry.entities Line/Arc) or None for a gap/zero span."""
        if self.start is None:
            return None
        if self.arc:
            try:
                return Arc(self.start, self.end, self.center, self.kind is MoveKind.ARC_CCW)
            except Exception:
                return Line(self.start, self.end)
        return Line(self.start, self.end)

    def point_at(self, fraction: float) -> Pt:
        """Pose at a fraction of the span's travel (exact line or arc)."""
        if self.start is None or fraction >= 1.0:
            return self.end
        if fraction <= 0.0:
            return self.start
        e = self.entity()
        try:
            return tuple(e.point_at(fraction))     # entities: t in [0, 1] of travel
        except Exception:
            return (self.start[0] + (self.end[0] - self.start[0]) * fraction,
                    self.start[1] + (self.end[1] - self.start[1]) * fraction)

    def points(self, tol: float = 0.02) -> List[Pt]:
        """Display polyline; arcs are sampled, never chorded through the stock."""
        if self.start is None:
            return [self.end]
        if self.arc:
            try:
                return list(Arc(self.start, self.end, self.center, self.kind is MoveKind.ARC_CCW).sample(tol))
            except Exception:
                pass
        return [self.start, self.end]


@dataclass
class Sequence:
    spans: List[Span] = field(default_factory=list)
    events: List[Event] = field(default_factory=list)
    start: Optional[Pt] = None
    revision: Optional[int] = None
    by_parent: Dict[str, List[int]] = field(default_factory=dict)   # parent move id -> span indices
    by_move_index: Dict[int, List[int]] = field(default_factory=dict)
    cycle_parents: Dict[str, str] = field(default_factory=dict)     # parent id -> "G76"/"G83"...
    gaps: List[int] = field(default_factory=list)                   # span indices with gap_before

    def __len__(self) -> int:
        return len(self.spans)

    def first_span_of(self, move_id: str) -> Optional[int]:
        """First span of a parent move id; for an event or a move without motion,
        the next span after it (so selecting an NGC line always lands somewhere)."""
        idx = self.by_parent.get(move_id)
        if idx:
            return idx[0]
        for ev in self.events:
            if ev.move_id == move_id:
                return ev.before_span if ev.before_span < len(self.spans) else (len(self.spans) - 1 or None)
        return None

    def events_between(self, a: int, b: int) -> List[Event]:
        """Events executing after span a and up to the start of span b (a < b)."""
        return [e for e in self.events if a < e.before_span <= b]

    def tool_at(self, span: int) -> Optional[int]:
        return self.spans[span].tool if 0 <= span < len(self.spans) else None


def start_pose(job, profile=None) -> Optional[Pt]:
    """The job planner's resolved start pose (job setup, else machine default)."""
    try:
        if profile is None:
            from ..profiles import get_profile
            profile = get_profile(job.machine)
        d = job.setup.start_pose or profile.defaults["start"]
        return (float(d["z"]), float(d["d"]) / 2.0)
    except Exception:
        return None


def _length(s: Span) -> float:
    if s.start is None:
        return 0.0
    if s.arc:
        try:
            return float(Arc(s.start, s.end, s.center, s.kind is MoveKind.ARC_CCW).length)
        except Exception:
            pass
    return math.hypot(s.end[0] - s.start[0], s.end[1] - s.start[1])


def build(plan: Optional[Plan], job=None, profile=None, start: Optional[Pt] = None) -> Sequence:
    seq = Sequence(revision=getattr(plan, "job_revision", None))
    moves: List[Move] = list(getattr(plan, "moves", []) or [])
    if start is None and job is not None:
        start = start_pose(job, profile)
    seq.start = start
    pos: Optional[Pt] = start
    tool: Optional[int] = None
    gap = pos is None

    def add(i: int, parent: Move, m: Move, child: Optional[int], **kw) -> None:
        nonlocal pos, gap
        if m.end is None:
            return
        s = Span(index=len(seq.spans), move_index=i, parent_id=parent.move_id, child=child,
                 kind=m.kind, start=None if gap else pos, end=tuple(m.end),
                 center=tuple(m.center) if m.center else None, ref=m.ref or parent.ref,
                 purpose=m.purpose if child is None else (m.purpose or parent.purpose),
                 op_id=m.op_id or parent.op_id,
                 pass_id=m.pass_id if m.pass_id is not None else parent.pass_id,
                 feed=m.feed if m.feed is not None else parent.feed, tool=tool,
                 gap_before=gap, predicted=child is not None, **kw)
        s.length = _length(s)
        seq.spans.append(s)
        if parent.move_id:
            seq.by_parent.setdefault(parent.move_id, []).append(s.index)
        seq.by_move_index.setdefault(i, []).append(s.index)
        if gap:
            seq.gaps.append(s.index)
        pos, gap = s.end, False

    for i, m in enumerate(moves):
        if m.kind is MoveKind.EVENT or m.kind is MoveKind.DWELL:
            ev = dict(m.event or {})
            t = ev.get("type", "dwell" if m.kind is MoveKind.DWELL else "custom")
            if t in ("tool_change", "first_tool") and ev.get("tool") is not None:
                tool = ev.get("tool")
            seq.events.append(Event(i, m.move_id, t, len(seq.spans), tool=tool,
                                    stops=t in STOP_EVENTS or bool(ev.get("stop")), data=ev))
            if t in BREAK_EVENTS and ev.get("motion", True):
                gap = True          # unknown custom motion: no line until a known pose
            continue
        if m.kind is MoveKind.CYCLE:
            g = str((m.cycle or {}).get("g", "cycle")).upper()
            if m.move_id:
                seq.cycle_parents[m.move_id] = g
            children = [e for e in (m.expand or []) if e.kind in MOTION and e.end is not None]
            if not children:
                gap = True          # missing expansion: explicit gap, never connected
                seq.events.append(Event(i, m.move_id, "cycle_unexpanded", len(seq.spans), tool=tool,
                                        data={"g": g}))
                if m.end is not None:
                    pos = tuple(m.end)
                continue
            strokes = 0
            for k, c in enumerate(children):
                feedlike = c.kind is not MoveKind.RAPID
                if feedlike:
                    strokes += 1
                add(i, m, c, k, cycle=g,
                    thread_start=(m.cycle or {}).get("start") if g == "G76" else None,
                    stroke=strokes if feedlike else None)
            continue
        if m.kind in MOTION:
            add(i, m, m, None)
    return seq


# ---------------------------------------------------------------------- poses
def controlled_point(span: Span, p: Pt, tool=None) -> Pt:
    """Normalized physical comparison point: the posted controlled point
    (nose centre + Q tip vector for centre-referenced moves, the point itself
    for tip-referenced threading/drilling moves). Use it before treating two
    consecutive records as duplicates; raw endpoints differ by reference."""
    if span.ref == "tip" or tool is None or not getattr(tool, "nose_radius", 0):
        return p
    try:
        if tool.q() in (0, 9):
            return p
        dz, dr = tool.tip_dir()
    except Exception:
        return p
    return (p[0] + dz * tool.nose_radius, p[1] + dr * tool.nose_radius)


# ---------------------------------------------------------------------- cursor
@dataclass
class Cursor:
    """One playback position: span index + fraction of its travel.
    ``span is None`` = overview (no playback)."""
    span: Optional[int] = None
    fraction: float = 1.0
    revision: Optional[int] = None

    @property
    def active(self) -> bool:
        return self.span is not None


def step(seq: Sequence, cur: Cursor, delta: int) -> Cursor:
    """Visit exact motion boundaries. From overview, Forward lands on the end
    of the first span. Mid-span, Back goes to its start (the end of the
    previous span) and Forward to its end."""
    n = len(seq.spans)
    if n == 0:
        return Cursor(None, 1.0, seq.revision)
    if cur.span is None:
        return Cursor(0 if delta > 0 else n - 1, 1.0, seq.revision)
    i, f = cur.span, cur.fraction
    if delta > 0:
        i = i if f < 1.0 else i + 1
        return Cursor(min(i, n - 1), 1.0, seq.revision)
    i = i - 1
    if i < 0:
        return Cursor(0, 0.0, seq.revision)
    return Cursor(i, 1.0, seq.revision)


def seek_move(seq: Sequence, move_id: str) -> Optional[Cursor]:
    i = seq.first_span_of(move_id)
    return None if i is None else Cursor(i, 1.0, seq.revision)


def position(seq: Sequence, cur: Cursor) -> Optional[Pt]:
    if cur.span is None or not seq.spans:
        return None
    return seq.spans[min(cur.span, len(seq.spans) - 1)].point_at(cur.fraction)


def cumulative(seq: Sequence, durations: List[float]) -> List[float]:
    out, t = [], 0.0
    for d in durations:
        t += d
        out.append(t)
    return out


def locate(cum: List[float], t: float) -> Tuple[int, float]:
    """Binary-search a time on cumulative span end times -> (span, fraction)."""
    if not cum:
        return 0, 1.0
    i = bisect_right(cum, t)
    if i >= len(cum):
        return len(cum) - 1, 1.0
    t0 = cum[i - 1] if i > 0 else 0.0
    d = cum[i] - t0
    return i, (t - t0) / d if d > 0 else 1.0
