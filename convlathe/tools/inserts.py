"""Insert designations and combined tool styles (UX15).

Two pieces, kept separate because the operator edits them separately:

* ``parse(designation)`` reads an ISO 1832 (metric) or ANSI B212.4 (inch)
  turning-insert code using the right system for its size digits and
  returns what it recognised: shape and included angle, clearance, inscribed
  circle, cutting-edge length, thickness and nose radius (all mm).
* ``STYLES`` is a short list of combined tool styles (holder + insert), the
  way industry wizards offer them (MCLNR + CNMG, MVJNR + VNMG, ...). A style
  carries the mounting (entering angle kappa, hand, internal) that the
  insert alone cannot give; the insert stays independently editable.

Angle convention = LinuxCNC tool-table I/J as written by the Industry GUI
(Industry-CAM-Engine ``tools/insert_geometry_lookup.py``): ``front_angle``
is the entering angle kappa, ``back_angle = front + included angle``, both
in the right-hand OD pose (MCLNR 95/175, MDJNR 93/148, MVJNR 93/128,
neutral D 62.5/117.5, neutral V 72.5/107.5). A left-hand or internal tool
keeps the same numbers; the drawing mirrors it.

Catalog values never overwrite an edit silently: ``catalog_values`` says
what the catalog would set, ``conflicts`` lists edited fields that differ,
and the editor asks before replacing them (UX15 "review before replacing").
Edited keys are remembered in ``tool.extra["overrides"]``.

Stdlib only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# ISO 1832 shape letter -> (included angle deg or None for round, name)
SHAPES: Dict[str, Tuple[Optional[float], str]] = {
    "C": (80.0, "C 80° rhombic"),
    "D": (55.0, "D 55° rhombic"),
    "E": (75.0, "E 75° rhombic"),
    "K": (55.0, "K 55° parallelogram"),
    "M": (86.0, "M 86° rhombic"),
    "R": (None, "R round"),
    "S": (90.0, "S 90° square"),
    "T": (60.0, "T 60° triangle"),
    "V": (35.0, "V 35° rhombic"),
    "W": (80.0, "W 80° trigon"),
}

# Clearance (relief) letter -> degrees
CLEARANCE = {"A": 3.0, "B": 5.0, "C": 7.0, "D": 15.0, "E": 20.0, "F": 25.0,
             "G": 30.0, "N": 0.0, "P": 11.0, "O": None}

# ISO thickness code -> mm
_ISO_THICK = {"01": 1.59, "T0": 1.79, "T1": 1.98, "02": 2.38, "T2": 2.78, "03": 3.18,
              "T3": 3.97, "04": 4.76, "05": 5.56, "06": 6.35, "07": 7.94, "09": 9.52}

INCH = 25.4

# ISO size code (nominal edge, mm) -> inscribed circle, mm, for the common
# sizes (the code is a truncated edge length, so the table beats the formula)
_ISO_IC = {
    "C": {"06": 6.35, "09": 9.525, "12": 12.7, "16": 15.875, "19": 19.05},
    "D": {"07": 6.35, "11": 9.525, "15": 12.7},
    "V": {"11": 6.35, "16": 9.525, "22": 12.7},
    "T": {"11": 6.35, "16": 9.525, "22": 12.7, "27": 15.875},
    "S": {"09": 9.525, "12": 12.7, "15": 15.875, "19": 19.05},
    "W": {"06": 9.525, "08": 12.7},
}
_W_EDGE_PER_IC = 8.7 / 12.7


@dataclass
class InsertSpec:
    designation: str
    system: str                      # "iso" | "ansi" | "shape-only"
    shape: str
    included: Optional[float]        # deg, None for round
    clearance: Optional[float] = None
    ic: Optional[float] = None       # inscribed circle, mm
    edge: Optional[float] = None     # cutting-edge length, mm
    thickness: Optional[float] = None
    nose_radius: Optional[float] = None
    notes: List[str] = field(default_factory=list)

    def summary(self) -> str:
        parts = [SHAPES[self.shape][1]]
        if self.clearance is not None:
            parts.append(f"clearance {self.clearance:g}°")
        if self.ic is not None:
            parts.append(f"IC {self.ic:.2f} mm")
        if self.thickness is not None:
            parts.append(f"t {self.thickness:.2f} mm")
        if self.nose_radius is not None:
            parts.append(f"r {self.nose_radius:.2f} mm")
        sysname = {"iso": "ISO metric", "ansi": "ANSI inch", "shape-only": "shape only"}[self.system]
        return f"{sysname}: " + ", ".join(parts)


def _edge_from_ic(shape: str, included: Optional[float], ic: float) -> float:
    import math
    if shape == "T":
        return ic * math.sqrt(3.0)
    if shape == "W":                  # trigon: catalog ratio (WNMG 08 edge <-> 12.7 IC)
        return ic * _W_EDGE_PER_IC
    if included is None:
        return ic
    return ic / math.sin(math.radians(included))


def _ic_from_edge(shape: str, included: Optional[float], edge: float) -> float:
    import math
    if shape == "T":
        return edge / math.sqrt(3.0)
    if shape == "W":
        return edge / _W_EDGE_PER_IC
    if included is None:
        return edge
    return edge * math.sin(math.radians(included))


def parse(designation: str) -> Optional[InsertSpec]:
    """Recognise an insert code. ``CNMG432`` (ANSI: IC 4/8", t 3/16", r 2/64"),
    ``CNMG120408`` (ISO: edge 12 mm, t 4.76, r 0.8), ``CNMG`` alone (shape and
    clearance only). Returns None for anything that is not an insert code."""
    c = (designation or "").upper().replace(" ", "").replace("-", "")
    m = re.match(r"^([A-Z])([A-Z])([A-Z])([A-Z])(.*)$", c)
    if not m or m.group(1) not in SHAPES:
        return None
    shape, clr, rest = m.group(1), m.group(2), m.group(5)
    included = SHAPES[shape][0]
    spec = InsertSpec(designation=designation.strip(), system="shape-only", shape=shape,
                      included=included, clearance=CLEARANCE.get(clr))
    if not rest:
        return spec
    if shape == "R":
        rm = re.match(r"^(\d{2})(\d{2})", rest)          # ISO round: diameter mm + thickness
        if rm:
            spec.system = "iso"
            spec.ic = spec.edge = float(rm.group(1))
            spec.thickness = _ISO_THICK.get(rm.group(2))
            spec.nose_radius = spec.ic / 2.0
            return spec
        rm = re.match(r"^(\d)(\d(?:\.5)?)", rest)          # ANSI round: IC 1/8", t 1/16"
        if rm and int(rm.group(1)) > 0:
            spec.system = "ansi"
            spec.ic = spec.edge = int(rm.group(1)) / 8.0 * INCH
            spec.thickness = float(rm.group(2)) / 16.0 * INCH
            spec.nose_radius = spec.ic / 2.0
            return spec
    iso = re.match(r"^(\d{2})([0-9T]\d)(\d{2})", rest)
    if iso:
        spec.system = "iso"
        spec.ic = _ISO_IC.get(shape, {}).get(iso.group(1))
        if spec.ic is None:
            spec.ic = _ic_from_edge(shape, included, float(iso.group(1)))
            spec.notes.append("IC estimated from the nominal edge code")
        spec.edge = _edge_from_ic(shape, included, spec.ic)
        spec.thickness = _ISO_THICK.get(iso.group(2))
        spec.nose_radius = int(iso.group(3)) / 10.0
        return spec
    ansi = re.match(r"^(\d)(\d(?:\.5)?)(\d)", rest)
    if ansi and int(ansi.group(1)) > 0:
        spec.system = "ansi"
        spec.ic = int(ansi.group(1)) / 8.0 * INCH
        spec.edge = _edge_from_ic(shape, included, spec.ic)
        spec.thickness = float(ansi.group(2)) / 16.0 * INCH
        spec.nose_radius = int(ansi.group(3)) / 64.0 * INCH
        return spec
    spec.notes.append(f"size code '{rest}' not recognised")
    return spec


@dataclass(frozen=True)
class ToolStyle:
    code: str
    label: str
    kinds: Tuple[str, ...]
    insert: str                      # example insert, editable
    kappa: Optional[float] = None    # entering angle (front angle)
    included: Optional[float] = None
    hand: Optional[str] = None
    width: Optional[float] = None    # blades, mm
    point_angle: Optional[float] = None

    @property
    def front(self) -> Optional[float]:
        return self.kappa

    @property
    def back(self) -> Optional[float]:
        if self.kappa is None or self.included is None:
            return None
        return self.kappa + self.included


CUSTOM = "custom"

STYLES: List[ToolStyle] = [
    ToolStyle("MCLNR", "MCLNR 95° · CNMG (80°)", ("turn_od",), "CNMG432", 95.0, 80.0, "right"),
    ToolStyle("MCLNL", "MCLNL 95° · CNMG (80°) left", ("turn_od",), "CNMG432", 95.0, 80.0, "left"),
    ToolStyle("MWLNR", "MWLNR 95° · WNMG (trigon 80°)", ("turn_od",), "WNMG432", 95.0, 80.0, "right"),
    ToolStyle("MDJNR", "MDJNR 93° · DNMG (55°)", ("turn_od",), "DNMG432", 93.0, 55.0, "right"),
    ToolStyle("MDJNL", "MDJNL 93° · DNMG (55°) left", ("turn_od",), "DNMG432", 93.0, 55.0, "left"),
    ToolStyle("MVJNR", "MVJNR 93° · VNMG (35°)", ("turn_od",), "VNMG332", 93.0, 35.0, "right"),
    ToolStyle("MDPNN", "MDPNN neutral 62.5° · DNMG (55°)", ("turn_od",), "DNMG432", 62.5, 55.0),
    ToolStyle("MVVNN", "MVVNN neutral 72.5° · VNMG (35°)", ("turn_od",), "VNMG332", 72.5, 35.0),
    ToolStyle("SCLCR", "SCLCR 95° · CCMT (80°) screw-on", ("turn_od", "bore"), "CCMT32.51", 95.0, 80.0, "right"),
    ToolStyle("SDJCR", "SDJCR 93° · DCMT (55°) screw-on", ("turn_od", "bore"), "DCMT32.51", 93.0, 55.0, "right"),
    ToolStyle("S-SCLCR", "Boring bar SCLCR 95° · CCMT", ("bore",), "CCMT21.51", 95.0, 80.0, "right"),
    ToolStyle("S-SDUCR", "Boring bar SDUCR 93° · DCMT", ("bore",), "DCMT21.51", 93.0, 55.0, "right"),
    ToolStyle("ER-60", "External laydown 60° partial profile", ("thread_od",), "16ER AG60", 60.0, 60.0),
    ToolStyle("IR-60", "Internal laydown 60° partial profile", ("thread_id",), "16IR AG60", 60.0, 60.0),
    ToolStyle("ER-60-FULL", "External 60° full profile (pitch-specific)", ("thread_od",), "16ER 1.5ISO", 60.0, 60.0),
    ToolStyle("IR-60-FULL", "Internal 60° full profile (pitch-specific)", ("thread_id",), "16IR 1.5ISO", 60.0, 60.0),
    ToolStyle("ER-ACME", "External ACME 29°", ("thread_od",), "16ER 10ACME", 75.5, 29.0),
    ToolStyle("IR-ACME", "Internal ACME 29°", ("thread_id",), "16IR 10ACME", 75.5, 29.0),
    ToolStyle("ER-TR", "External metric trapezoidal 30°", ("thread_od",), "16ER 2.0TR", 75.0, 30.0),
    ToolStyle("IR-TR", "Internal metric trapezoidal 30°", ("thread_id",), "16IR 2.0TR", 75.0, 30.0),
    ToolStyle("ER-NPT", "External NPT 60° (taper)", ("thread_od",), "16ER 14NPT", 60.0, 60.0),
    ToolStyle("IR-NPT", "Internal NPT 60° (taper)", ("thread_id",), "16IR 14NPT", 60.0, 60.0),
    ToolStyle("ER-55", "External 55° Whitworth (geometry only)", ("thread_od",), "16ER AG55", 62.5, 55.0),
    ToolStyle("GROOVE-1/16", 'Groove insert 1/16" (1.59 mm)', ("groove_od", "groove_id", "groove_face"), "GROOVE 1/16", width=1.5875),
    ToolStyle("GROOVE-3/32", 'Groove insert 3/32" (2.38 mm)', ("groove_od", "groove_id", "groove_face"), "GROOVE 3/32", width=2.38125),
    ToolStyle("GROOVE-1/8", 'Groove insert 1/8" (3.18 mm)', ("groove_od", "groove_id", "groove_face", "form"), "GROOVE 1/8", width=3.175),
    ToolStyle("GROOVE-4", "Groove insert 4 mm", ("groove_od", "groove_id", "groove_face"), "GROOVE 4.0", width=4.0),
    ToolStyle("GROOVE-2", "Groove insert 2 mm", ("groove_od", "groove_id", "groove_face"), "GROOVE 2.0", width=2.0),
    ToolStyle("GROOVE-3", "Groove insert 3 mm", ("groove_od", "groove_id", "groove_face", "form"), "GROOVE 3.0", width=3.0),
    ToolStyle("BLADE-2", "Part-off blade 2.2 mm", ("part",), "PART 2.2", width=2.2),
    ToolStyle("BLADE-3", "Part-off blade 3.1 mm", ("part",), "PART 3.1", width=3.1),
    ToolStyle("BLADE-1/16", 'Part-off blade 1/16"', ("part",), "PART 1/16", width=1.5875),
    ToolStyle("BLADE-3/32", 'Part-off blade 3/32"', ("part",), "PART 3/32", width=2.38125),
    ToolStyle("BLADE-1/8", 'Part-off blade 1/8"', ("part",), "PART 1/8", width=3.175),
    ToolStyle("DRILL-118", "Twist drill 118°", ("drill",), "", point_angle=118.0),
    ToolStyle("DRILL-135", "Split-point drill 135°", ("drill",), "", point_angle=135.0),
    ToolStyle("DRILL-140", "Carbide drill 140°", ("drill",), "", point_angle=140.0),
    ToolStyle("CENTER-90", "Center / spot drill 90°", ("drill",), "", point_angle=90.0),
]

_BY_CODE = {s.code: s for s in STYLES}


def styles_for(kind: str) -> List[ToolStyle]:
    return [s for s in STYLES if kind in s.kinds]


def style(code: Optional[str]) -> Optional[ToolStyle]:
    return _BY_CODE.get(code or "")


# Fields whose value can come from the catalog (style + insert)
CATALOG_KEYS = ("insert", "nose_radius", "front_angle", "back_angle", "width", "point_angle",
                "kappa", "hand")


def catalog_values(code: Optional[str], insert: Optional[str] = None,
                   pose: Optional[Tuple[bool, bool]] = None) -> Dict[str, object]:
    """What the catalog sets for a style and (optionally edited) insert,
    with front/back mounted for ``pose`` = (left, internal) when given.
    Keys from ``CATALOG_KEYS``; ``kappa`` lives in ``tool.extra``. A custom or
    unknown style sets nothing except what the insert code itself proves."""
    out: Dict[str, object] = {}
    st = style(code)
    if st is not None:
        if st.insert:
            out["insert"] = st.insert
        if st.kappa is not None:
            out["kappa"] = st.kappa
        if st.front is not None:
            out["front_angle"] = st.front
        if st.back is not None:
            out["back_angle"] = st.back
        if st.width is not None:
            out["width"] = st.width
        if st.point_angle is not None:
            out["point_angle"] = st.point_angle
        if st.hand:
            out["hand"] = st.hand
    ins = insert if insert is not None else out.get("insert")
    if ins is not None:
        out["insert"] = ins
    spec = parse(str(ins or ""))
    if spec is not None:
        if spec.nose_radius is not None:
            out["nose_radius"] = round(spec.nose_radius, 4)
        if spec.included is not None and "kappa" in out:
            out["back_angle"] = float(out["kappa"]) + spec.included   # the insert's own shape wins
    if pose is not None and "front_angle" in out and "back_angle" in out:
        # catalog angles are the RH OD pose; store the mounted LinuxCNC values (TE-1)
        from .mounting import mount
        out["front_angle"], out["back_angle"] = mount(out["front_angle"], out["back_angle"], *pose)
        out["angle_convention"] = "axis"
    return out


def current_value(tool, key: str):
    if key in ("kappa", "angle_convention"):
        return (tool.extra or {}).get(key)
    return getattr(tool, key, None)


def overrides(tool) -> List[str]:
    return list((tool.extra or {}).get("overrides", []) or [])


def conflicts(tool, values: Dict[str, object]) -> List[Tuple[str, object, object]]:
    """Edited (overridden) fields whose value the catalog would change."""
    out = []
    for k in overrides(tool):
        if k in values and not _same(current_value(tool, k), values[k]):
            out.append((k, current_value(tool, k), values[k]))
    return out


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-6
    return a == b


def apply_values(tool, values: Dict[str, object], replace_edited: bool) -> List[str]:
    """Write catalog values into ``tool``; edited fields are kept unless
    ``replace_edited``. Returns the keys written."""
    keep = set() if replace_edited else set(overrides(tool))
    written = []
    for k, v in values.items():
        if k in keep:
            continue
        if k in ("kappa", "angle_convention"):
            tool.extra[k] = v
        else:
            setattr(tool, k, v)
        written.append(k)
    ov = [k for k in overrides(tool) if k not in written]
    if ov:
        tool.extra["overrides"] = ov
    else:
        tool.extra.pop("overrides", None)
    return written


def mark_override(tool, key: str) -> None:
    if key not in CATALOG_KEYS or key in ("insert", "hand"):
        return
    ov = overrides(tool)
    if key not in ov:
        ov.append(key)
    tool.extra["overrides"] = ov


def reset_field(tool, key: str) -> bool:
    """Per-field reset to catalog. False if the catalog has no value for it."""
    from .mounting import pose
    vals = catalog_values((tool.extra or {}).get("style"), tool.insert or None, pose(tool))
    if key not in vals:
        return False
    apply_values(tool, {key: vals[key]}, replace_edited=True)
    return True


# ---------------------------------------------------------------------------
# Starter templates (UX13)
# ---------------------------------------------------------------------------

def load_templates() -> List[dict]:
    """The shipped starter templates, one per kind (fresh copies)."""
    import json
    import os
    path = os.path.join(os.path.dirname(__file__), "templates.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["templates"]


def template_for(kind: str) -> Optional[dict]:
    return next((t for t in load_templates() if t["kind"] == kind), None)


def tool_data_from_template(tpl: dict) -> dict:
    """``ProjectTool.from_dict`` input without id or number; marks the source."""
    d = {k: v for k, v in tpl.items() if k != "extra"}
    d.update(tpl.get("extra", {}))
    d["source"] = "template"
    return d
