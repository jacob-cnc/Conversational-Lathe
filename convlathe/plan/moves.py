"""Controller-independent plan (architecture A3 Plan item, A7, Q14).

CONTRACT (docs/build/contracts.md): planners return an ``OpResult`` whose
``moves`` are in execution order. Every coordinate is the *nose centre* of
the tool in (z, r) mm, so the material model and checks see the physical
edge. The post converts to the controlled point (imaginary tip, or nose
centre plus controller compensation) and to output units. Events (stops,
tool changes, dwell, custom text) are moves too, so line mapping and
playback treat everything uniformly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

Pt = Tuple[float, float]


class MoveKind(str, Enum):
    RAPID = "rapid"
    FEED = "feed"
    ARC_CW = "arc_cw"          # G2 in G18 (clockwise in the z-right, r-up view)
    ARC_CCW = "arc_ccw"        # G3
    THREAD = "thread"          # synchronized G33 segment; feed = lead along path
    CYCLE = "cycle"            # native cycle intent (G76, G83 ...) with expected detail in ``expand``
    DWELL = "dwell"
    EVENT = "event"            # stop, tool change, spindle, coolant, comment, custom block


# Move.tag: a same-tool groove/part chip-break rapid straight back along the
# cut just made, immediately continuing that cut (R3-Q3). Only moves carrying
# this tag *and* matching the geometry are exempt from the entry rules.
CHIP_BREAK = "chip_break"
# Move.tag: an intentional lead the operator sized (finish lead-in). Entry
# placement never tightens it (R3-Q1); a short one may still be extended.
LEAD = "lead"


class Purpose(str, Enum):
    APPROACH = "approach"
    ENTRY = "entry"
    CUT = "cut"
    LINK = "link"              # between passes inside one operation
    EXIT = "exit"
    RETRACT = "retract"
    TRANSFER = "transfer"      # between operations (job planner)
    PARK = "park"
    TOOL_CHANGE = "tool_change"
    SETUP = "setup"
    EVENT = "event"


@dataclass
class Move:
    kind: MoveKind
    end: Optional[Pt] = None               # nose centre (z, r) mm; None for pure events
    purpose: Purpose = Purpose.CUT
    feed: Optional[float] = None           # mm/rev (or mm/min if feed_mode says so); THREAD: lead mm/rev
    center: Optional[Pt] = None            # arcs
    op_id: Optional[str] = None
    pass_id: Optional[int] = None
    move_id: Optional[str] = None          # assigned by the job planner: "<op>:<n>"
    removes: bool = True                   # rapids never remove material
    comp: str = "computer"                 # computer | control | off  (Q12)
    ref: str = "centre"                    # "centre": nose centre; "tip": already the controlled point (threading, drilling)
    event: Optional[Dict[str, Any]] = None  # {"type": "stop"|"tool_change"|"comment"|"spindle"|"coolant"|"custom"|"separation", ...}
    cycle: Optional[Dict[str, Any]] = None  # native cycle words for CYCLE moves
    expand: List["Move"] = field(default_factory=list)  # expected detailed motion of a CYCLE
    tag: Optional[str] = None              # planner intent beyond purpose, e.g. CHIP_BREAK (R3-Q3)

    def is_motion(self) -> bool:
        return self.kind in (MoveKind.RAPID, MoveKind.FEED, MoveKind.ARC_CW,
                             MoveKind.ARC_CCW, MoveKind.THREAD)


@dataclass
class OpResult:
    """What one operation planner proposes (A5): entry, cuts, links, exit,
    the tool state it needs and leaves, and what it could not do."""

    op_id: str
    moves: List[Move] = field(default_factory=list)
    tool_number: Optional[int] = None
    start: Optional[Pt] = None             # first pose the op needs reached safely
    end: Optional[Pt] = None               # pose it leaves the tool at
    spindle: Optional[Dict[str, Any]] = None  # {"rpm": .., "css": None, "dir": "cw"}
    feed_mode: str = "per_rev"
    findings: list = field(default_factory=list)   # validation.findings.Finding
    stats: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Plan:
    """Whole job in execution order after the job planner."""

    job_revision: int
    moves: List[Move] = field(default_factory=list)
    ops: List[OpResult] = field(default_factory=list)
    findings: list = field(default_factory=list)
    tool_changes: int = 0
    incoming: Dict[str, object] = field(default_factory=dict)   # op_id -> Section before the op
    section: Optional[object] = None      # predicted outgoing material (material.Section)
    checks_pending: bool = False          # True: planned with checks=False; run run_checks() before output
    stages: Dict[str, Any] = field(default_factory=dict)   # profile op id -> {"sequence": [...], summary}
