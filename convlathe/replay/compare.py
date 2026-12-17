"""Compare a plan with the replay of its own posted output (architecture A8).

For every replayed motion line that the post's ``line_map`` ties to plan
moves, the implied nose centre must match the nose-centre end of the last
motion move on that line within ``tol`` mm. This checks the post's
controlled-point conversion, units, diameter words, arc centres and
compensation side against an independent reading of the text. It does not
certify LinuxCNC's own interpretation or the physical setup.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class Mismatch:
    line: int
    move_id: str
    planned: Tuple[float, float]
    replayed: Optional[Tuple[float, float]]
    error: float


@dataclass
class CompareResult:
    checked: int = 0
    max_error: float = 0.0
    mismatches: List[Mismatch] = field(default_factory=list)
    unchecked_lines: List[int] = field(default_factory=list)   # motion lines with no plan move or no nose
    tol: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.mismatches


def compare(plan, post_result, replay_result, tol: Optional[float] = None) -> CompareResult:
    if tol is None:
        # one output step plus a diameter rounding step
        tol = 1.5 * (10 ** -post_result.units.decimals) * post_result.units.to_mm
    by_id = {m.move_id: m for m in plan.moves if m.move_id}
    out = CompareResult(tol=tol)
    for rm in replay_result.motions():
        ids = post_result.line_map.get(rm.line, [])
        motion = [by_id[i] for i in ids if i in by_id and by_id[i].is_motion() and by_id[i].end]
        pm = motion[-1] if motion else None
        # ref == "tip" moves (threading, drilling, Quick Moves) are the controlled point
        got = rm.end if pm is not None and getattr(pm, "ref", "centre") == "tip" and rm.comp == "off" \
            else rm.nose_end
        if pm is None or got is None:
            out.unchecked_lines.append(rm.line)
            continue
        cands = [pm.end]
        if rm.comp != "off":
            # A convex corner under G41/G42: the planned rounding arc collapses
            # in the reference and is mapped to the next line, while the
            # replay puts the nose at the end of that arc on this line.
            nxt = post_result.line_map.get(rm.line + 1, [])
            cands += [by_id[i].end for i in nxt if i in by_id and by_id[i].end
                      and by_id[i].kind.value in ("arc_cw", "arc_ccw")]
        err = min(math.hypot(c[0] - got[0], c[1] - got[1]) for c in cands)
        out.checked += 1
        out.max_error = max(out.max_error, err)
        if err > tol:
            out.mismatches.append(Mismatch(rm.line, pm.move_id, tuple(pm.end), got, err))
    return out
