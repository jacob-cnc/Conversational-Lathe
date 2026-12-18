"""LinuxCNC ``tool.tbl`` read and write (architecture A4, A12, Q8).

Line format (LinuxCNC 2.9)::

    T<n> P<n> [X..] [Z..] [D..] [I..] [J..] [Q..] ;<comment>

The Industry GUI stores versioned metadata in the comment as
``;ice=2|xwear=...|zwear=...|type=...|insert=...|blade=...|desc=...``
(values percent-encoded). This module keeps every line it did not change
byte for byte, keeps unknown words and metadata keys, and only rewrites a
line when a caller edits that entry.

CAM never needs measured offsets or wear: ``to_project_tool`` copies cutting
geometry only (nose radius, orientation, angles, insert, type).
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from urllib.parse import quote, unquote

from ..model.document import ProjectTool
from ..units import Units

_WORD = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
_ORDER = ["T", "P", "X", "Y", "Z", "A", "B", "C", "U", "V", "W", "D", "I", "J", "Q"]

# Industry ``type=`` keys -> (ProjectTool.kind, hand)
INDUSTRY_TYPES = {
    "turning_rh": ("turn_od", "right"),
    "turning_lh": ("turn_od", "left"),
    "boring_bar": ("bore", "right"),
    "threading_external": ("thread_od", "right"),
    "threading_internal": ("thread_id", "right"),
    "grooving_parting": ("groove_od", "right"),
    "knurling": ("custom", "right"),
    "custom": ("custom", "right"),
}
_KIND_TO_INDUSTRY = {("turn_od", "right"): "turning_rh", ("turn_od", "left"): "turning_lh",
                     ("bore", "right"): "boring_bar", ("bore", "left"): "boring_bar",
                     ("thread_od", "right"): "threading_external",
                     ("thread_id", "right"): "threading_internal",
                     ("groove_od", "right"): "grooving_parting", ("part", "right"): "grooving_parting"}


@dataclass
class ToolEntry:
    number: int
    words: Dict[str, float] = field(default_factory=dict)   # everything except T
    comment: str = ""                                       # text after ';' (raw)
    meta: Dict[str, str] = field(default_factory=dict)      # decoded ice fields, in order
    raw: Optional[str] = None                               # original line, None once edited
    line_no: int = 0

    @property
    def nose_radius(self) -> float:
        return self.words.get("D", 0.0) / 2.0

    @property
    def orientation(self) -> Optional[int]:
        """The Q word, or None when the line has no Q (an explicit Q0 stays 0)."""
        return int(self.words["Q"]) if "Q" in self.words else None

    @property
    def insert(self) -> str:
        return self.meta.get("insert", "")

    @property
    def is_ice(self) -> bool:
        return "ice" in self.meta

    def set(self, word: str, value: float) -> None:
        self.words[word.upper()] = value
        self.raw = None

    def set_meta(self, key: str, value: str) -> None:
        self.meta[key] = value
        self.raw = None

    def to_line(self) -> str:
        if self.raw is not None:
            return self.raw
        parts = [f"T{self.number}"]
        keys = [k for k in _ORDER if k in self.words and k != "T"]
        keys += [k for k in self.words if k not in keys and k != "T"]
        for k in keys:
            v = self.words[k]
            if k == "P" or k == "Q":
                parts.append(f"{k}{int(v)}")
            elif k in ("I", "J"):
                parts.append(f"{k}{v:.1f}")
            elif k == "D":
                parts.append(f"{k}{v:.6f}")
            else:
                parts.append(f"{k}{v:+.6f}")
        line = " ".join(parts)
        if self.meta:
            line += " ;" + "|".join(f"{k}={quote(str(v), safe=' .-_')}" for k, v in self.meta.items())
        elif self.comment:
            line += " ;" + self.comment
        return line


@dataclass
class ToolTable:
    entries: List[ToolEntry] = field(default_factory=list)
    other_lines: Dict[int, str] = field(default_factory=dict)   # index -> blank/comment lines
    problems: List[str] = field(default_factory=list)
    _order: List[object] = field(default_factory=list)          # ToolEntry or str, file order

    def get(self, number: int) -> Optional[ToolEntry]:
        return next((e for e in self.entries if e.number == number), None)

    def by_number(self) -> Dict[int, ToolEntry]:
        return {e.number: e for e in self.entries}

    def add(self, entry: ToolEntry) -> None:
        if self.get(entry.number):
            raise ValueError(f"T{entry.number} already exists; tool numbers are never overwritten")
        self.entries.append(entry)
        self._order.append(entry)

    def text(self) -> str:
        out = []
        for item in self._order:
            out.append(item.to_line() if isinstance(item, ToolEntry) else item)
        return "\n".join(out) + ("\n" if out else "")


def parse_meta(comment: str) -> Dict[str, str]:
    c = comment.strip()
    if not c.startswith("ice="):
        return {}
    meta = {}
    for part in c.split("|"):
        if "=" in part:
            k, v = part.split("=", 1)
            meta[k.strip()] = unquote(v)
    return meta


def parse(text: str) -> ToolTable:
    tt = ToolTable()
    for no, line in enumerate(text.splitlines(), 1):
        body, sep, comment = line.partition(";")
        if not body.strip():
            tt._order.append(line)
            continue
        words = {k.upper(): float(v) for k, v in _WORD.findall(body)}
        rest = _WORD.sub("", body).strip()
        if "T" not in words:
            tt.problems.append(f"line {no}: no T word")
            tt._order.append(line)
            continue
        if rest:
            tt.problems.append(f"line {no}: could not read {rest!r}")
        n = int(words.pop("T"))
        e = ToolEntry(n, words, comment if sep else "", parse_meta(comment) if sep else {}, line, no)
        if tt.get(n):
            tt.problems.append(f"line {no}: T{n} repeated")
        tt.entries.append(e)
        tt._order.append(e)
    return tt


# M10-Q1: controller-owned setup status in the ice metadata.
OFFSET_AXES = ("X", "Z")


def offset_status(e: "ToolEntry") -> str:
    """measured | unset | unknown. Missing (legacy) metadata is unknown, never unset."""
    v = str(e.meta.get("offset", "")).lower() if e.is_ice else ""
    return v if v in ("measured", "unset") else "unknown"


def mark_offset(e: "ToolEntry", established_axes) -> bool:
    """Touch-off: mark measured only once every required axis is established.
    Zero is a valid measured value. Returns whether the entry is now measured."""
    if not e.is_ice:
        return False
    if all(a in {str(x).upper() for x in established_axes} for a in OFFSET_AXES):
        e.set_meta("offset", "measured")
        return True
    return False


def reset_offset(e: "ToolEntry") -> None:
    """Explicit reset when the physical tool is replaced."""
    if e.is_ice:
        e.set_meta("offset", "unset")


def setup_from_table(table: "ToolTable") -> Dict[int, str]:
    return {e.number: offset_status(e) for e in table.entries}


def read(path: str) -> ToolTable:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return parse(f.read())


def write(table: ToolTable, path: str) -> None:
    """Atomic write; unchanged entries keep their original bytes."""
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tool.tbl.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(table.text())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def to_project_tool(e: ToolEntry, machine_units: Units = Units.INCH,
                    angle_convention: Optional[str] = None) -> ProjectTool:
    """Cutting geometry only; offsets (X/Z) and wear are never copied.

    I/J are kept exactly as in the table and tagged with their convention
    (TE-1, ``tools.mounting``): Industry ``ice`` lines are Industry local; a
    plain line takes ``angle_convention`` when the caller knows the source
    (e.g. "axis" for a stock LinuxCNC table), else stays unknown."""
    kind, hand = INDUSTRY_TYPES.get(e.meta.get("type", ""), ("custom", "right"))
    k = machine_units.to_mm
    blade = float(e.meta.get("blade", 0) or 0)
    return ProjectTool(
        id=f"tbl_T{e.number}", number=e.number, kind=kind, hand=hand,
        description=e.meta.get("desc", "") or e.comment.strip()[:60] if not e.is_ice else e.meta.get("desc", ""),
        nose_radius=e.nose_radius * k, orientation=e.orientation,
        insert=e.insert, front_angle=e.words.get("I"), back_angle=e.words.get("J"),
        width=(blade * k) or None, source="controller",
        extra=({"angle_convention": conv} if (conv := ("industry-local" if e.is_ice else angle_convention))
               and ("I" in e.words or "J" in e.words) else {}),
    )


def entry_from_project_tool(t: ProjectTool, profile, machine_units: Units = Units.INCH) -> ToolEntry:
    """A new table line for a project tool: geometry only, zero offsets, ice
    metadata. ``ice`` lines carry Industry local I/J (TE-1): angles in another
    known convention are converted for a diagonal Q, otherwise written raw."""
    from ..post.linuxcnc import _tool_q
    from .mounting import INDUSTRY, table_angles
    k = machine_units.to_mm
    ti, tj = table_angles(t, INDUSTRY)
    words = {"P": float(t.number), "X": 0.0, "Z": 0.0, "D": 2 * t.nose_radius / k,
             "I": ti, "J": tj,
             "Q": float(_tool_q(t, profile))}
    meta = {"ice": "2", "offset": "unset", "xwear": "0.000000000", "zwear": "0.000000000",
            "type": _KIND_TO_INDUSTRY.get((t.kind, t.hand), "custom"),
            "insert": t.insert or "", "blade": f"{(t.width or 0.0) / k:.3f}",
            "desc": t.description or ""}
    return ToolEntry(t.number, words, "", meta, None)
