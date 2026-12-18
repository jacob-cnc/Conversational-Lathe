"""Post contract (architecture A7, A11).

    post(plan: Plan, job: Job, profile: MachineProfile, units: Units|None) -> PostResult

The post encodes an approved plan; it never invents motion. Every motion
line maps back to the move IDs that produced it (many-to-one allowed), and
every move maps to at least one line.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from ..units import Units


@dataclass
class PostResult:
    text: str
    units: Units
    line_map: Dict[int, List[str]] = field(default_factory=dict)   # 1-based line -> move ids
    move_lines: Dict[str, List[int]] = field(default_factory=dict)  # move id -> lines
    digest: str = ""
    job_revision: int = 0
    findings: list = field(default_factory=list)
    cycle_residuals: Dict[str, float] = field(default_factory=dict)  # N1: drill move id -> worst |dz| mm


def post(plan, job, profile, units=None) -> PostResult:
    from .linuxcnc import post as _post
    return _post(plan, job, profile, units)
