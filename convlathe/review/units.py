"""Unit analysis of external NGC for the import prompt (A11, Q22, M08).

Reads the program text only. Codes inside ``( )`` and ``;`` comments are
ignored, and units are never inferred from a numbered search or from
comments. The file is never rewritten; the controller owns unit changes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from ..replay.interp import strip_comments
from ..units import Units

_G = re.compile(r"(?<![A-Za-z#])[Gg]\s*0*(20|21)(?![\d.])")
_DIM = re.compile(r"(?<![A-Za-z#])[XxZzIiKkUuWw]\s*[-+]?(?:\d|\.\d)")


@dataclass
class UnitAnalysis:
    status: str                         # inch | mm | missing | mixed
    codes: List[Tuple[int, str]] = field(default_factory=list)   # (line, "G20"/"G21")
    first_dimension_line: Optional[int] = None
    late: bool = False                  # a dimension appears before the first unit code
    notes: List[str] = field(default_factory=list)

    @property
    def units(self) -> Optional[Units]:
        return {"inch": Units.INCH, "mm": Units.MM}.get(self.status)


def analyze(text: str) -> UnitAnalysis:
    codes, first_dim = [], None
    for ln, line in enumerate(text.splitlines(), 1):
        code, _ = strip_comments(line)
        if not code.strip():
            continue
        for m in _G.finditer(code):
            codes.append((ln, "G" + m.group(1)))
        if first_dim is None and _DIM.search(code):
            first_dim = ln
    kinds = {c for _, c in codes}
    if not kinds:
        status = "missing"
    elif len(kinds) > 1:
        status = "mixed"
    else:
        status = "inch" if kinds == {"G20"} else "mm"
    a = UnitAnalysis(status, codes, first_dim)
    if codes and first_dim is not None and first_dim < codes[0][0]:
        a.late = True
        a.notes.append(f"line {first_dim} has dimensions before the first unit code on line {codes[0][0]}")
    if status == "mixed":
        a.notes.append("the program switches units: " + ", ".join(f"{c} line {l}" for l, c in codes))
    if status == "missing":
        a.notes.append("no G20 or G21: the program runs in whatever units the controller is in")
    return a


@dataclass
class ImportPrompt:
    action: str          # none | confirm_switch | review_only
    message: str
    options: List[str] = field(default_factory=list)


def import_prompt(a: UnitAnalysis, controller_units: Units) -> ImportPrompt:
    """What the Q22 prompt should offer. It never modifies the file."""
    cu = "inch" if controller_units is Units.INCH else "mm"
    if a.status in ("inch", "mm") and not a.late:
        if a.status == cu:
            return ImportPrompt("none", f"Program and controller are both {cu}.")
        return ImportPrompt("confirm_switch",
                            f"This program is {a.status} ({a.codes[0][1]} on line {a.codes[0][0]}); "
                            f"the controller is in {cu}. The program sets its own units when it runs.",
                            ["Switch display to " + a.status, "Keep " + cu, "Cancel"])
    if a.status == "missing":
        return ImportPrompt("review_only",
                            f"This program never states G20 or G21, so it would run in the controller's "
                            f"current units ({cu}). Check the program before loading.",
                            ["Review in " + cu, "Cancel"])
    return ImportPrompt("review_only", "Units are unresolved: " + "; ".join(a.notes),
                        ["Review only", "Cancel"])
