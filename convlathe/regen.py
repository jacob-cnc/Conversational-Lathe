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


class Regenerator:
    def __init__(self, on_result: Callable[[Result], None], debounce_s: float = 0.15):
        self.on_result = on_result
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
        from .plan.job_planner import plan_job
        t0 = time.perf_counter()
        try:
            plan, err = plan_job(job), None
        except Exception as exc:  # surfaced to the caller, never raised in the worker
            plan, err = None, repr(exc)
        if self._current(token):
            self.on_result(Result(job.revision, plan, time.perf_counter() - t0, err))
