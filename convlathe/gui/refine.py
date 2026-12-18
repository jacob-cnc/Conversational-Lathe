"""Background section refinement for the viewer (UX7).

The normal material section (0.05 mm columns) stays on screen; when the
operator zooms in, or turns on the 0.001 mm inspection option, a finer
section of only the visible Z window is computed on a worker thread from an
immutable job snapshot, then handed back to the GUI thread, which does all
painting. A newer request cancels older ones (checked between operations),
and finished sections are kept in a small cache keyed by job revision, plan,
stage, window and spacing, so panning back and forth does not recompute.

Display only: refinement never feeds planning, validation or posting.
No Qt here; the caller marshals ``on_done`` to its own thread.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

INSPECT_DZ = 0.001                       # manual inspection spacing, mm
STEPS = (0.001, 0.002, 0.005, 0.01, 0.02)  # automatic spacings, mm
MAX_COLUMNS = 20000                      # hard cap per request
INSPECT_MAX_WINDOW = 10.0                # mm: 10 000 columns at 0.001
CACHE_SIZE = 8


def auto_spacing(window_mm: float, viewport_px: int, base_dz: float,
                 px_per_column: float = 1.5) -> Optional[float]:
    """The spacing automatic refinement would use for this zoom, or None when
    the normal section is already fine enough (columns under ~3 px)."""
    if window_mm <= 0 or viewport_px <= 0:
        return None
    want = window_mm / viewport_px * px_per_column
    if want >= base_dz / 2:
        return None
    dz = next((s for s in STEPS if s >= want), STEPS[-1])
    while window_mm / dz > MAX_COLUMNS and dz < base_dz:
        dz = next((s for s in STEPS if s > dz), base_dz)
    return dz if dz < base_dz else None


def snap_window(z0: float, z1: float, dz: float) -> Tuple[float, float]:
    """Pad the window by a quarter on each side and snap it to a grid, so small
    pans reuse the cached result."""
    pad = (z1 - z0) * 0.25
    g = max(dz * 50, (z1 - z0) / 8)
    return (math.floor((z0 - pad) / g) * g, math.ceil((z1 + pad) / g) * g)


@dataclass
class Refined:
    key: tuple
    section: object
    seconds: float
    error: Optional[str] = None


class Refiner:
    def __init__(self, on_done: Callable[[Refined], None]):
        self.on_done = on_done
        self._token = 0
        self._lock = threading.Lock()
        self._cache: "OrderedDict[tuple, object]" = OrderedDict()
        self.busy = False

    @staticmethod
    def key(revision, plan, op_id, window, dz) -> tuple:
        return (revision, id(plan), op_id, round(window[0], 6), round(window[1], 6), dz)

    def cached(self, key):
        with self._lock:
            sec = self._cache.get(key)
            if sec is not None:
                self._cache.move_to_end(key)
            return sec

    def request(self, job, plan, op_id, window, dz) -> tuple:
        """Start (or reuse) a refinement. Returns its key; ``on_done`` gets a
        :class:`Refined` unless a newer request superseded it."""
        key = self.key(job.revision, plan, op_id, window, dz)
        hit = self.cached(key)
        if hit is not None:
            self.on_done(Refined(key, hit, 0.0))
            return key
        snap = job.clone()
        snap.revision = job.revision
        with self._lock:
            self._token += 1
            token = self._token
        self.busy = True
        threading.Thread(target=self._run, args=(token, key, snap, plan, op_id, window, dz),
                         name="section-refine", daemon=True).start()
        return key

    def cancel(self) -> None:
        with self._lock:
            self._token += 1
        self.busy = False

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def _current(self, token) -> bool:
        with self._lock:
            return token == self._token

    def _run(self, token, key, job, plan, op_id, window, dz) -> None:
        from .api import high_res_section
        t0 = time.perf_counter()
        try:
            sec = high_res_section(job, plan, op_id, window, dz=dz, cancel=lambda: not self._current(token))
            err = None
        except Exception as exc:          # reported to the caller, never raised in the worker
            sec, err = None, f"{exc.__class__.__name__}: {exc}"
        if not self._current(token):
            return
        if sec is not None:
            with self._lock:
                self._cache[key] = sec
                while len(self._cache) > CACHE_SIZE:
                    self._cache.popitem(last=False)
        self.busy = False
        self.on_done(Refined(key, sec, time.perf_counter() - t0, err))
