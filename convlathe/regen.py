"""Background regeneration with stale-result discard (architecture A9, Q19).

``Regenerator.request(job)`` snapshots the job and plans it on a worker
thread. A newer request supersedes older ones: their results are dropped
when they finish (late completions never overwrite current state). Calc,
simulation, output freshness and verification are tracked separately by
the caller using ``Result.revision``.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from .model.document import Job


@dataclass
class Result:
    revision: int
    plan: object
    seconds: float
    error: Optional[str] = None
    phase: str = "plan"            # "plan" (geometry + toolpaths) | "checks" (material + holder)
    findings: Optional[list] = None   # phase "checks": the check findings


class Regenerator:
    """With ``on_checks`` (W1-Q2) planning is two-phase: ``on_result`` gets a
    fast plan (``plan_job(checks=False)``) as soon as toolpaths exist, then
    the detailed material and holder checks run on the same worker and
    ``on_checks`` gets a phase "checks" result for the same revision. A newer
    request drops both. Without ``on_checks`` it plans with checks inline."""

    def __init__(self, on_result: Callable[[Result], None], debounce_s: float = 0.15,
                 on_checks: Optional[Callable[[Result], None]] = None):
        self.on_result = on_result
        self.on_checks = on_checks
        self.check_cache = None
        if on_checks is not None:
            try:
                from .validation.checks import CheckCache
                self.check_cache = CheckCache()      # unaffected operations reuse their checks
            except ImportError:
                pass
        self.debounce_s = debounce_s
        self._token = 0
        self._lock = threading.Lock()

    def request(self, job: Job) -> int:
        snap = job.clone()
        with self._lock:
            self._token += 1
            token = self._token
        threading.Thread(target=self._run, args=(token, snap), daemon=True).start()
        return token

    def cancel(self) -> None:
        with self._lock:
            self._token += 1

    def _current(self, token: int) -> bool:
        with self._lock:
            return token == self._token

    def _run(self, token: int, job: Job) -> None:
        time.sleep(self.debounce_s)
        if not self._current(token):
            return
        from .plan.job_planner import plan_job, run_checks
        two_phase = self.on_checks is not None
        t0 = time.perf_counter()
        try:
            plan, err = plan_job(job, checks=not two_phase), None
        except Exception as exc:  # surfaced to the caller, never raised in the worker
            plan, err = None, repr(exc)
        if not self._current(token):
            return
        self.on_result(Result(job.revision, plan, time.perf_counter() - t0, err))
        if not two_phase or plan is None:
            return
        t1 = time.perf_counter()
        try:
            found, err = run_checks(plan, job, cache=self.check_cache), None
        except Exception as exc:
            found, err = [], repr(exc)
        if self._current(token):
            self.on_checks(Result(job.revision, plan, time.perf_counter() - t1, err,
                                  phase="checks", findings=found))
