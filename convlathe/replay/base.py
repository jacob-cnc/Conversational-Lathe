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
    kind: str                       # rapid | feed | arc_cw | arc_ccw | thread | dwell | stop | tool_change
    start: Optional[Tuple[float, float]]
    end: Optional[Tuple[float, float]]
    center: Optional[Tuple[float, float]] = None
    feed: Optional[float] = None
    tool: Optional[int] = None
    comp: str = "off"               # off | left | right


@dataclass
class ReplayResult:
    moves: List[ReplayMove] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)
    units_seen: List[str] = field(default_factory=list)
    tools_called: List[int] = field(default_factory=list)
