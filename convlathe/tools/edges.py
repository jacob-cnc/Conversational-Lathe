"""Usable cutting edges of a turning insert (W1-Q1).

Q gives the tip direction only (L3); it cannot give edge lengths. The usable
end (minor) edge that clears the slab between radial (X) roughing layers is
derived here, in this order:

1. ``extra["end_edge"]`` (mm) and ``extra["end_angle"]`` (deg) typed by the
   user: a tool fact, ``assumed = False``.
2. The ISO insert designation in ``ProjectTool.insert`` (shape letter and,
   when present, the inscribed-circle code, e.g. ``CNMG432`` or
   ``CNMG120408``) plus the mounting entering angle ``extra["kappa"]``
   (deg, default 95): derived, ``assumed = False`` when the IC size is
   known, else ``assumed = True``.
3. Otherwise the editable default (3 mm at 3 deg): ``assumed = True``.

Usable length is half the geometric edge length minus the nose radius (the
conventional "no more than half the edge" rule), never below zero. An
assumed edge may drive the preview and the pass schedule but cannot prove
that a rib is gone for a later rapid: planners keep their conservative
bookkeeping when ``assumed`` is True.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional

DEFAULT_END_EDGE = 3.0
DEFAULT_END_ANGLE = 3.0
DEFAULT_KAPPA = 95.0

# ISO 1832 shape letter -> included (corner) angle, degrees
SHAPE_ANGLE = {"C": 80.0, "D": 55.0, "E": 75.0, "K": 55.0, "M": 86.0, "S": 90.0,
               "T": 60.0, "V": 35.0, "W": 80.0, "R": None}
# ANSI inscribed-circle code (eighths of an inch) and ISO edge-length code
_ANSI_IC = {"1": 1 / 8, "2": 1 / 4, "3": 3 / 8, "4": 1 / 2, "5": 5 / 8, "6": 3 / 4, "8": 1.0}


@dataclass
class EdgeModel:
    usable: float        # mm of end edge behind the nose usable for an X step
    angle: float         # end-cutting-edge angle, deg (rise away from the work)
    edge_length: Optional[float]   # geometric cutting-edge length, mm (None if unknown)
    assumed: bool
    source: str          # "tool" | "insert" | "default"


def _ic_mm(shape: str, rest: str) -> Optional[float]:
    """Inscribed circle from the size code after the four ISO letters:
    ISO metric ``120408`` (first two digits = edge length, mm) or ANSI
    ``432`` (first digit = IC in eighths of an inch)."""
    m = re.match(r"(\d+)", rest)
    if not m:
        return None
    code = m.group(1)
    if len(code) >= 4:
        return _ic_from_edge(shape, float(code[:2]))
    ic_in = _ANSI_IC.get(code[0])
    return None if ic_in is None else ic_in * 25.4


def _ic_from_edge(shape: str, L: float) -> float:
    a = SHAPE_ANGLE.get(shape)
    if shape == "T":
        return L / math.sqrt(3.0)
    if a is None:
        return L
    return L * math.sin(math.radians(a))


def _edge_from_ic(shape: str, ic: float) -> float:
    a = SHAPE_ANGLE.get(shape)
    if shape == "T":
        return ic * math.sqrt(3.0)
    if a is None:          # round: no straight edge; treat the IC as the length
        return ic
    return ic / math.sin(math.radians(a))


def end_edge(tool) -> EdgeModel:
    extra = dict(getattr(tool, "extra", {}) or {})
    nr = max(float(getattr(tool, "nose_radius", 0.0) or 0.0), 0.0)
    if "end_edge" in extra:
        return EdgeModel(float(extra["end_edge"]), float(extra.get("end_angle", DEFAULT_END_ANGLE)),
                         None, False, "tool")
    ins = str(getattr(tool, "insert", "") or "").strip().upper()
    shape = ins[:1]
    if shape in SHAPE_ANGLE and len(ins) >= 4:
        eps = SHAPE_ANGLE[shape] or 90.0
        kappa = float(extra.get("kappa", DEFAULT_KAPPA))
        ang = float(extra.get("end_angle", max(180.0 - kappa - eps, 0.5)))
        ic = _ic_mm(shape, ins[4:])
        if ic is None:
            return EdgeModel(DEFAULT_END_EDGE, ang, None, True, "insert")
        L = _edge_from_ic(shape, ic)
        return EdgeModel(max(0.5 * L - nr, 0.0), ang, L, False, "insert")
    return EdgeModel(DEFAULT_END_EDGE, float(extra.get("end_angle", DEFAULT_END_ANGLE)),
                     None, True, "default")
