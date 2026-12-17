"""Replay contract (architecture A8). Independent of the post's code.

    replay(text: str, profile: MachineProfile, tools: dict[int, ProjectTool]|None) -> ReplayResult

Interprets emitted NGC into controlled-point motion in (z, r) mm, tracks
modal state (units, G7/G8, G90/G91, feed mode, comp, active tool) and keeps
the source line for every move. Unsupported words are reported, not skipped
silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class ReplayMove:
    line: int
    kind: str                       # rapid | feed | arc_cw | arc_ccw | thread | cycle | dwell | stop | tool_change
    start: Optional[Tuple[float, float]]
    end: Optional[Tuple[float, float]]
    center: Optional[Tuple[float, float]] = None
    feed: Optional[float] = None
    tool: Optional[int] = None
    comp: str = "off"               # off | left | right
    nose_end: Optional[Tuple[float, float]] = None   # implied nose centre (needs tools)
    cycle: Optional[str] = None     # native cycle word for kind == "cycle"


@dataclass
class ReplayResult:
    moves: List[ReplayMove] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)
    units_seen: List[str] = field(default_factory=list)
    tools_called: List[int] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)   # deliberate limits (e.g. o-word bodies skipped)

    def motions(self) -> List[ReplayMove]:
        return [m for m in self.moves if m.kind in ("rapid", "feed", "arc_cw", "arc_ccw", "thread")]


def replay(text: str, profile=None, tools=None) -> ReplayResult:
    from .interp import replay as _replay
    return _replay(text, profile, tools)
