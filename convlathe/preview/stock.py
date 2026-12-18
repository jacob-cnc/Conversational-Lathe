"""Progressive stock for playback (docs/build/preview-architecture.md, Preview E).

Qt-free and display only. The stock at a playback cursor (span, fraction) is
the material state after every span before the cursor plus the travelled part
of the current span. It is built by replaying spans of the one execution
sequence (:mod:`convlathe.preview.sequence`) from the nearest earlier
checkpoint:

* checkpoints are material states *before* a span index. At base resolution
  the job planner's ``Plan.incoming`` sections are the per-operation seeds;
  for an inspection window the seed is the declared setup at the window's
  spacing, and per-operation states are found by the same replay;
* every replay works on a private copy (holder checks off, they only report
  contacts and the display discards them). ``Plan.incoming``, ``Plan.section``
  and the validation result are never written;
* each span is applied with ``start`` = its own start pose (the pose before the
  swept motion), the effective tool of its operation and its parent's
  ``removes`` flag, so feed-first entries cut from the true pose. A span
  after a gap only sets the pose, like the planner;
* rewinding uses the same nearest-earlier checkpoint as a forward seek, so a
  position looks the same whichever way it was reached. Stock is never swept
  backwards and no future removal can appear;
* the checkpoint store is bounded by a column budget, and a ``cancel()``
  callback is polled between spans (cycle children included).
"""
from __future__ import annotations

import copy as _copy
import math
from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass, replace
from typing import Callable, Dict, List, Optional, Tuple

from ..plan.moves import Move, MoveKind
from .sequence import Sequence, Span

CHECKPOINT_STRIDE = 32          # spans between stored checkpoints inside an operation
BUDGET_COLUMNS = 200_000        # column states kept per replay (all checkpoints together)
WINDOW_MARGIN_MM = 30.0         # cutter allowance beyond reach when skipping a span (cf. api.REFINE_MARGIN_MM)


class Cancelled(Exception):
    pass


def fast_copy(sec):
    """Private display copy of a Section: columns are lists of immutable
    tuples, so a shallow copy of each column is a full copy. Holder checks
    are switched off on the copy only (the display discards contacts)."""
    out = _copy.copy(sec)
    out.cols = [list(c) for c in sec.cols]
    out.check_holder = False
    return out


def span_move(plan, span: Span) -> Optional[Move]:
    """The planned Move behind a span (the cycle child for native cycles)."""
    moves = getattr(plan, "moves", None) or []
    if not 0 <= span.move_index < len(moves):
        return None
    m = moves[span.move_index]
    if span.child is None:
        return m
    from .sequence import MOTION
    children = [e for e in (m.expand or []) if e.kind in MOTION and e.end is not None]
    return children[span.child] if 0 <= span.child < len(children) else None


def partial_move(m: Move, span: Span, fraction: float) -> Move:
    """The travelled part of a span: same kind, centre and removal, ending
    at the exact point on the line or arc."""
    return replace(m, end=tuple(span.point_at(fraction)), expand=[])


def span_z_range(span: Span) -> Optional[Tuple[float, float]]:
    """Axial extent of a span's travel, start pose and arc extrema included."""
    pts = [span.end] + ([span.start] if span.start is not None else [])
    zs = [p[0] for p in pts]
    if span.arc and span.start is not None:
        r = math.hypot(span.start[0] - span.center[0], span.start[1] - span.center[1])
        zs += [span.center[0] - r, span.center[0] + r]     # conservative: the whole circle
    return (min(zs), max(zs)) if zs else None


@dataclass
class Snapshot:
    """A disposable stock state at a cursor."""
    span: int
    fraction: float
    section: object
    block_start: int            # first span of the operation block
    block_end: int              # last span of the block
    op_id: Optional[str]
    first_cut: Optional[int] = None     # first span of the block that removes material
    last_cut: Optional[int] = None

    @property
    def at_block_start(self) -> bool:
        """Nothing of this operation has cut yet (approach, tool change...)."""
        if self.first_cut is None:
            return True
        return self.span < self.first_cut or (self.span == self.first_cut and self.fraction <= 0.0)

    @property
    def at_block_end(self) -> bool:
        """Every cutting move of this operation is complete (exit, park...)."""
        if self.last_cut is None:
            return False
        return self.span > self.last_cut or (self.span == self.last_cut and self.fraction >= 1.0)


class StockReplay:
    """Material state at any cursor of one plan, at base resolution
    (``window=None``) or over a Z window at spacing ``dz``."""

    def __init__(self, job, plan, seq: Sequence, window: Optional[Tuple[float, float]] = None,
                 dz: Optional[float] = None, budget_columns: int = BUDGET_COLUMNS,
                 stride: int = CHECKPOINT_STRIDE):
        self.job, self.plan, self.seq = job, plan, seq
        self.window = (min(window), max(window)) if window else None
        self.dz = dz
        self.stride = max(1, int(stride))
        self.budget = int(budget_columns)
        self._tools: Dict[Optional[str], object] = {}
        self._cutters: Dict[int, object] = {}
        self._margin: Dict[int, float] = {}
        self._cut_cache: Dict[Tuple[int, int], List[int]] = {}
        # blocks: first span of each operation that has a published incoming state
        incoming = getattr(plan, "incoming", None) or {}
        self.block_starts: List[int] = []
        self.block_ops: List[Optional[str]] = []
        seen = set()
        for sp in seq.spans:
            if sp.op_id in incoming and sp.op_id not in seen:
                seen.add(sp.op_id)
                self.block_starts.append(sp.index)
                self.block_ops.append(sp.op_id)
        # seeds are never evicted; stored checkpoints are (LRU, budgeted)
        self._seeds: Dict[int, object] = {}
        self._stored: "OrderedDict[int, object]" = OrderedDict()
        self._stored_cols = 0
        if self.window is None:
            for k, op in zip(self.block_starts, self.block_ops):
                self._seeds[k] = incoming[op]
            if 0 not in self._seeds:
                self._seeds[0] = self._setup()
        else:
            self._seeds[0] = self._setup()

    # ---- helpers --------------------------------------------------------------
    def _setup(self):
        from ..material.section import Section
        if self.window is None:
            return Section.from_setup(self.job)
        return Section.from_setup(self.job, dz=self.dz, z_window=self.window)

    def block_of(self, span: int) -> Tuple[int, int, Optional[str]]:
        """(first span, last span, op id) of the operation block holding ``span``.
        Spans after the last operation (final park) belong to the last block."""
        n = len(self.seq.spans)
        if not self.block_starts:
            return 0, n - 1, None
        b = max(0, bisect_right(self.block_starts, span) - 1)
        end = self.block_starts[b + 1] - 1 if b + 1 < len(self.block_starts) else n - 1
        return self.block_starts[b], end, self.block_ops[b]

    def _tool_for(self, sp: Span):
        if sp.op_id in self._tools:
            return self._tools[sp.op_id]
        from ..tools.kinds import effective
        job, tool = self.job, None
        op = job.operation(sp.op_id) if sp.op_id else None
        if sp.op_id and "#" in sp.op_id and sp.tool is not None:
            tool = job.tool_by_number(sp.tool)      # profile stage: the stage's own tool
        elif op is not None and op.tool_id:
            tool = job.tool(op.tool_id)
        if tool is None and sp.tool is not None:
            tool = job.tool_by_number(sp.tool)
        try:
            tool = effective(tool) if tool is not None else None
        except Exception:
            pass
        self._tools[sp.op_id] = tool
        return tool

    def _cutter(self, sp: Span):
        tool = self._tool_for(sp)
        key = id(tool)
        c = self._cutters.get(key)
        if c is None:
            from ..material.cutter import cutter_for
            c = self._cutters[key] = cutter_for(tool)
            self._margin[key] = WINDOW_MARGIN_MM + float(getattr(tool, "reach", 0.0) or 0.0)
        return c, self._margin[key]

    def _far(self, sp: Span, margin: float) -> bool:
        if self.window is None:
            return False
        zr = span_z_range(sp)
        return zr is None or zr[1] < self.window[0] - margin or zr[0] > self.window[1] + margin

    def _apply(self, sec, i: int, fraction: float = 1.0) -> None:
        sp = self.seq.spans[i]
        if sp.start is None or sp.length <= 0.0 or fraction <= 0.0:
            return                      # a gap only sets the pose; zero travel removes nothing
        m = span_move(self.plan, sp)
        if m is None or m.kind is MoveKind.RAPID or not m.removes:
            return                      # rapids update the pose only
        cutter, margin = self._cutter(sp)
        if self._far(sp, margin):
            return
        if fraction < 1.0:
            m = partial_move(m, sp, fraction)
        sec.apply([m], cutter, start=sp.start)

    def _store(self, k: int, sec) -> None:
        if k in self._seeds or k in self._stored:
            return
        cols = getattr(sec, "n", 0)
        if cols > self.budget:
            return
        self._stored[k] = fast_copy(sec)
        self._stored_cols += cols
        while self._stored_cols > self.budget and self._stored:
            _, old = self._stored.popitem(last=False)
            self._stored_cols -= getattr(old, "n", 0)

    def _nearest(self, k: int) -> Tuple[int, object]:
        """Latest checkpoint at or before span k (state before span k)."""
        best = max((s for s in self._seeds if s <= k), default=None)
        cand = [s for s in self._stored if s <= k and (best is None or s > best)]
        if cand:
            s = max(cand)
            self._stored.move_to_end(s)
            return s, self._stored[s]
        if best is None:
            return 0, self._setup()
        return best, self._seeds[best]

    @property
    def checkpoint_columns(self) -> int:
        """Columns held by stored (evictable) checkpoints, for memory reports."""
        return self._stored_cols

    # ---- public ---------------------------------------------------------------
    def before(self, k: int, cancel: Optional[Callable[[], bool]] = None):
        """Disposable stock before span ``k`` (k == len(spans): after everything)."""
        n = len(self.seq.spans)
        k = min(max(int(k), 0), n)
        c, base = self._nearest(k)
        sec = fast_copy(base)
        first, _, _ = self.block_of(c) if n else (0, 0, None)
        for i in range(c, k):
            if cancel is not None and cancel():
                raise Cancelled()
            self._apply(sec, i)
            done = i + 1
            if done < k and (done - first) % self.stride == 0:
                self._store(done, sec)
        if k > c:
            self._store(k, sec)        # rolling checkpoint: forward play resumes here
        return sec

    def state(self, span: int, fraction: float = 1.0,
              cancel: Optional[Callable[[], bool]] = None) -> Snapshot:
        """Stock at cursor (span, fraction): spans before ``span`` complete, the
        travelled part of ``span``. Raises :class:`Cancelled` when ``cancel()``
        turns True."""
        n = len(self.seq.spans)
        span = min(max(int(span), 0), max(n - 1, 0))
        fraction = min(max(float(fraction), 0.0), 1.0)
        first, last, op = self.block_of(span)
        if n == 0:
            return Snapshot(0, fraction, fast_copy(self._nearest(0)[1]), 0, 0, None)

        if fraction >= 1.0:
            sec = self.before(span + 1, cancel)
        else:
            sec = self.before(span, cancel)          # always a private copy
            if cancel is not None and cancel():
                raise Cancelled()
            self._apply(sec, span, fraction)
        cuts = self._cuts(first, last)
        return Snapshot(span, fraction, sec, first, last, op,
                        cuts[0] if cuts else None, cuts[-1] if cuts else None)

    def _removes(self, i: int) -> bool:
        sp = self.seq.spans[i]
        if sp.start is None or sp.length <= 0.0:
            return False
        m = span_move(self.plan, sp)
        return m is not None and m.kind is not MoveKind.RAPID and bool(m.removes)

    def _cuts(self, first: int, last: int) -> List[int]:
        key = (first, last)
        hit = self._cut_cache.get(key)
        if hit is None:
            hit = self._cut_cache[key] = [i for i in range(first, last + 1) if self._removes(i)]
        return hit

    def block_after(self, span: int, cancel: Optional[Callable[[], bool]] = None):
        """Stock after the operation block holding ``span`` (the next stage)."""
        _, last, _ = self.block_of(span)
        return self.before(last + 1, cancel)


def stock_label(snap: Optional[Snapshot], seq: Optional[Sequence] = None) -> str:
    """Operator label for a progressive stock state."""
    if snap is None:
        return ""
    if snap.at_block_start:
        return "Stock: before operation"
    if snap.at_block_end:
        return "Stock: after operation"
    k = snap.span - snap.block_start + 1
    total = snap.block_end - snap.block_start + 1
    return f"Stock: during operation, move {k}/{total}"
