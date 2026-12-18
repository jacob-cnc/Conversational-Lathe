"""Continuous inspection playback (docs/build/preview-architecture.md, PR C).

Qt-free. Preview time is distance based, so splitting a line into many
pieces does not change where the tool is at a given moment:

* at 100 % a feed travels ``FEED_MM_S`` (a 5 mm feed takes 240 ms, the PR 37
  pacing reference) and a rapid twice that;
* the speed slider (1–200 %) scales elapsed time, never the geometry;
* zero-length spans take no time; every crossed event is reported, and stop
  events (tool change, first tool, programmed stop) end playback exactly at
  their boundary;
* a long UI stall is capped (``MAX_STEP_S``) instead of leaping across the cut.

These are visual rates for inspection, not machine cycle time.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from ..plan.moves import MoveKind
from .sequence import Event, Sequence, cumulative, locate

FEED_MM_S = 5.0 / 0.240          # 20.83 mm/s at 100 %
RAPID_FACTOR = 2.0
MAX_STEP_S = 0.1                 # cap catch-up after a stall (wall seconds)
FRAME_MS = 16                    # ~60 frames/s GUI timer


def span_durations(seq: Sequence) -> List[float]:
    out = []
    for s in seq.spans:
        rate = FEED_MM_S * (RAPID_FACTOR if s.kind is MoveKind.RAPID else 1.0)
        out.append(s.length / rate if s.length > 0 and s.start is not None else 0.0)
    return out


@dataclass
class Player:
    seq: Sequence
    speed: float = 100.0                      # percent
    clock: Callable[[], float] = None         # monotonic seconds; injectable for tests
    playing: bool = False
    t: float = 0.0                            # preview seconds from the start of span 0
    started: bool = False                     # False = overview (nothing shown yet)
    _last: Optional[float] = None
    durations: List[float] = field(default_factory=list)
    cum: List[float] = field(default_factory=list)
    _stops: List[Tuple[float, Event]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.clock is None:
            import time
            self.clock = time.monotonic
        self.durations = span_durations(self.seq)
        self.cum = cumulative(self.seq, self.durations)
        # a stop event between spans k-1 and k sits at the end time of span k-1
        self._stops = [(self.cum[e.before_span - 1] if e.before_span > 0 else 0.0, e)
                       for e in self.seq.events if e.stops and 0 < e.before_span < len(self.seq.spans)]

    @property
    def total(self) -> float:
        return self.cum[-1] if self.cum else 0.0

    # ---- control ----------------------------------------------------------
    def play(self) -> None:
        if not self.seq.spans:
            return
        if not self.started or self.t >= self.total:
            self.t, self.started = 0.0, True      # Play from overview / end starts at the first approach
        self.playing = True
        self._last = self.clock()

    def pause(self) -> None:
        self.playing = False
        self._last = None

    def set_speed(self, percent: float) -> None:
        """Rebase: the tool stays where it is, only the rate changes."""
        if self.playing:
            self.tick()
        self.speed = max(1.0, float(percent))

    def seek_span(self, span: int, fraction: float = 1.0) -> None:
        span = min(max(span, 0), len(self.cum) - 1)
        t0 = self.cum[span - 1] if span > 0 else 0.0
        self.t = t0 + self.durations[span] * fraction
        self.started = True
        self._last = self.clock() if self.playing else None

    def position(self) -> Tuple[int, float]:
        """(span, fraction). Exact boundaries map to the end of the earlier span."""
        if not self.cum:
            return 0, 1.0
        if self.t <= 0.0:
            # at t = 0: first span start (or its end if it takes no time)
            return 0, 0.0 if self.durations[0] > 0 else 1.0
        i, f = locate(self.cum, self.t)
        if f == 0.0 and i > 0:
            # prefer "end of the previous span" over "start of this one"
            return i - 1, 1.0
        return i, f

    def tick(self) -> List[Event]:
        """Advance by elapsed wall time. Returns the events crossed; stops at a
        stop event (playing becomes False) and at the end."""
        if not self.playing:
            return []
        now = self.clock()
        dt = min(max(now - (self._last if self._last is not None else now), 0.0), MAX_STEP_S)
        self._last = now
        t0, t1 = self.t, self.t + dt * self.speed / 100.0
        crossed: List[Event] = []
        for ts, ev in self._stops:
            if t0 < ts <= t1:
                t1 = ts
                crossed.append(ev)
                self.playing = False
                break
        span0 = self.position()[0]
        self.t = min(t1, self.total)
        span1 = self.position()[0]
        if span1 > span0:
            crossed = [e for e in self.seq.events_between(span0, span1) if e not in crossed] + crossed
        if self.t >= self.total:
            self.playing = False
        return crossed
