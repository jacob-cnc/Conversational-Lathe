"""Optional ``CAM_TOOL_V1`` comments and direct tool checks (A11, M09).

    ; CAM_TOOL_V1 T1 UNIT=in INSERT=CNMG NR=0.008 Q=3

Only designated records are recognised (a ``;`` or ``( )`` comment that
starts with ``CAM_TOOL_V1``). Comments are never executable tool calls and
never infer units for the program. A mismatch is a warning: it never gates
generation, Cycle Start or restart, and missing metadata only makes the
comparison unavailable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from urllib.parse import unquote

from ..units import Units

_REC = re.compile(r"^\s*(?:;|\()\s*CAM_TOOL_V1\b(.*?)\)?\s*$", re.I)
NR_TOL_MM = 0.0013          # ~0.00005 in: below the supported precision of NR
W_TOL_MM = 0.0013


@dataclass
class CamToolRecord:
    number: int
    unit: Units
    insert: str = ""
    nr_mm: Optional[float] = None
    q: Optional[int] = None
    kind: str = ""
    width_mm: Optional[float] = None
    dia_mm: Optional[float] = None
    custom_profile: bool = False
    line: int = 0


@dataclass
class ParseResult:
    records: Dict[int, CamToolRecord] = field(default_factory=dict)
    problems: List[str] = field(default_factory=list)


def parse_comments(text: str) -> ParseResult:
    out = ParseResult()
    for ln, line in enumerate(text.splitlines(), 1):
        m = _REC.match(line)
        if not m:
            continue
        fields = {}
        tnum = None
        for tok in m.group(1).split():
            if re.fullmatch(r"T\d+", tok, re.I):
                tnum = int(tok[1:])
            elif "=" in tok:
                k, v = tok.split("=", 1)
                fields[k.upper()] = unquote(v)
        if tnum is None or "UNIT" not in fields:
            out.problems.append(f"line {ln}: CAM_TOOL_V1 without T number or UNIT")
            continue
        try:
            u = Units.parse(fields["UNIT"])
            num = lambda k: float(fields[k]) * u.to_mm if k in fields else None   # noqa: E731
            rec = CamToolRecord(tnum, u, fields.get("INSERT", ""), num("NR"),
                                int(fields["Q"]) if "Q" in fields else None,
                                fields.get("KIND", ""), num("W"), num("DIA"),
                                fields.get("PROFILE", "").lower() == "custom", ln)
        except ValueError as e:
            out.problems.append(f"line {ln}: malformed CAM_TOOL_V1 ({e})")
            continue
        if tnum in out.records:
            prev = out.records[tnum]
            if (prev.insert, prev.nr_mm, prev.q) != (rec.insert, rec.nr_mm, rec.q):
                out.problems.append(f"line {ln}: conflicting CAM_TOOL_V1 records for T{tnum}")
            continue
        out.records[tnum] = rec
    return out


@dataclass
class ToolCheck:
    number: int
    status: str                 # match | mismatch | absent | unavailable
    differences: List[str] = field(default_factory=list)
    details: List[str] = field(default_factory=list)

    @property
    def warn(self) -> bool:
        return self.status in ("mismatch", "absent")


def _family(insert: str) -> str:
    m = re.match(r"\s*([A-Za-z]{2,4})", insert or "")
    return m.group(1).upper() if m else ""


def check_tools(records: Dict[int, CamToolRecord], live: Dict[int, object],
                machine_units: Units = Units.INCH) -> List[ToolCheck]:
    """Compare designated records with live cutting definitions.

    ``live`` maps T number to a ``tooltable.ToolEntry`` (machine units) or a
    ``ProjectTool`` (mm). Offsets and wear are not compared."""
    from ..model.document import ProjectTool
    out = []
    for n in sorted(records):
        rec = records[n]
        cur = live.get(n)
        if cur is None:
            out.append(ToolCheck(n, "absent", [f"T{n} is not in the tool table"]))
            continue
        if isinstance(cur, ProjectTool):
            nr, q, ins, width = cur.nose_radius, cur.orientation, cur.insert, cur.width
        else:
            nr = cur.nose_radius * machine_units.to_mm
            q, ins = cur.orientation, cur.insert
            blade = float(cur.meta.get("blade", 0) or 0) if hasattr(cur, "meta") else 0
            width = blade * machine_units.to_mm or None
        diffs, details = [], []
        u = rec.unit
        show = lambda mm: f"{mm / u.to_mm:.4f}"   # noqa: E731
        if rec.insert and ins and _family(rec.insert) != _family(ins):
            diffs.append(f"insert {rec.insert} vs {ins}")
        elif rec.insert and not ins:
            details.append("insert not recorded on the controller; not compared")
        if rec.nr_mm is not None and abs(rec.nr_mm - nr) > NR_TOL_MM:
            diffs.append(f"nose radius {show(rec.nr_mm)} vs {show(nr)} {u.value}")
        if rec.q is not None and q is not None and rec.q != q:
            diffs.append(f"orientation Q{rec.q} vs Q{q}")
        if rec.width_mm is not None and width and abs(rec.width_mm - width) > W_TOL_MM:
            diffs.append(f"width {show(rec.width_mm)} vs {show(width)} {u.value}")
        if rec.custom_profile:
            details.append("custom cutting profile: only the recorded fields were compared")
        out.append(ToolCheck(n, "mismatch" if diffs else "match", diffs, details))
    return out


def summary(checks: List[ToolCheck]) -> str:
    """One nonmodal line for the import summary; empty when nothing to say."""
    warn = [c for c in checks if c.warn]
    if not warn:
        return ""
    parts = []
    for c in warn:
        parts.append(f"T{c.number}: " + "; ".join(c.differences))
    return "Tool differences (program still runs): " + " | ".join(parts)
