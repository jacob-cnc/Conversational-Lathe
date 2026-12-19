"""Parse the canonical-call trace that LinuxCNC's standalone interpreter
(``rs274``, src/emc/sai) prints, and number a program so each call can be
traced back to its source line.

``rs274`` prints one line per canonical call::

    "%5d " sequence, then "N<digits>" padded to 6 (or "N....." when the block
    has no N word), then ``NAME(args)``

Motion calls carry ``x, y, z, a, b, c`` in *program* units with 4 decimals;
X is a radius (the interpreter has already halved G7 diameters) and offsets
are not applied (the canon layer adds them on a real machine). The block's N
word is the only link from a call back to the program, so the kit traces a
copy of each program with ``N<line number>`` on every block.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

_LINE = re.compile(r"^\s*(\d+)\s+N(\d+|\.{5})\s*([A-Z_][A-Z0-9_]*)\((.*)\)\s*$")


def number_lines(text: str) -> str:
    """Prefix every block with ``N<line>`` (1-based line of ``text``).

    Blank lines and ``%`` delimiters stay as they are. Only N words are
    added, so the traced program is otherwise byte-identical."""
    out = []
    for i, ln in enumerate(text.split("\n"), 1):
        s = ln.strip()
        if not s or s.startswith("%"):
            out.append(ln)
        else:
            out.append(f"N{i} {ln}")
    return "\n".join(out)


@dataclass
class Call:
    seq: int
    line: Optional[int]          # source line (from the N word), None for "N....."
    name: str
    args: str


@dataclass
class Motion:
    line: Optional[int]
    kind: str                    # rapid | feed | thread | arc
    x: float                     # radius, mm
    y: float
    z: float                     # mm
    units: str                   # program units the call was printed in
    seq: int = 0
    tool: Optional[int] = None   # tool in the spindle (last CHANGE_TOOL)
    comp: str = "off"            # cutter compensation: off | left | right
    sync: Optional[float] = None # feed per spindle rev (mm) while synchronised


def parse_calls(text: str) -> List[Call]:
    out = []
    for raw in text.splitlines():
        m = _LINE.match(raw)
        if not m:
            continue
        n = m.group(2)
        out.append(Call(int(m.group(1)), None if n.startswith(".") else int(n), m.group(3), m.group(4)))
    return out


def _int(args: str) -> Optional[int]:
    try:
        return int(args.strip().split(",")[0])
    except ValueError:
        return None


def _floats(args: str) -> List[float]:
    vals = []
    for a in args.split(","):
        try:
            vals.append(float(a))
        except ValueError:
            vals.append(float("nan"))
    return vals


def motions(text: str) -> List[Motion]:
    """Motion calls in order, converted to mm. Feeds between
    START_SPEED_FEED_SYNC and STOP_SPEED_FEED_SYNCH are ``thread``."""
    units, k, sync, ratio = None, None, False, None
    selected, tool, comp = None, None, "off"
    out: List[Motion] = []
    for c in parse_calls(text):
        if c.name == "SELECT_TOOL":
            selected = _int(c.args)
        elif c.name == "CHANGE_TOOL":
            tool = selected if selected is not None else _int(c.args)
        elif c.name == "CHANGE_TOOL_NUMBER":
            tool = _int(c.args)
        elif c.name == "START_CUTTER_RADIUS_COMPENSATION":
            comp = "left" if "LEFT" in c.args else ("right" if "RIGHT" in c.args else "on")
        elif c.name == "STOP_CUTTER_RADIUS_COMPENSATION":
            comp = "off"
        elif c.name == "USE_LENGTH_UNITS":
            if "INCH" in c.args:
                units, k = "in", 25.4
            elif "MM" in c.args:
                units, k = "mm", 1.0
        elif c.name.startswith("START_SPEED_FEED_SYNC"):
            sync = True
            v = _floats(c.args)
            ratio = v[0] * k if v and k else None
        elif c.name.startswith("STOP_SPEED_FEED_SYNC"):
            sync = False
        elif c.name in ("STRAIGHT_TRAVERSE", "STRAIGHT_FEED"):
            if k is None:
                raise ValueError(f"motion at trace line {c.seq} before USE_LENGTH_UNITS")
            v = _floats(c.args)
            kind = "rapid" if c.name == "STRAIGHT_TRAVERSE" else ("thread" if sync else "feed")
            out.append(Motion(c.line, kind, v[0] * k, v[1] * k, v[2] * k, units, c.seq, tool, comp,
                              ratio if sync else None))
        elif c.name == "ARC_FEED":
            # end point only; not expected inside any cycle the kit qualifies
            out.append(Motion(c.line, "arc", float("nan"), float("nan"), float("nan"), units or "?", c.seq,
                              tool, comp))
    return out


PRINT_DECIMALS = 4            # saicanon.cc prints motion with %.4f


def resolution_mm(units: str) -> float:
    """Half of the last printed digit, in mm."""
    return 0.5 * 10 ** -PRINT_DECIMALS * (25.4 if units == "in" else 1.0)
