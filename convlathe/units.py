"""Units and dimensional semantics (architecture A3, Q22).

All geometry is stored internally in millimetres, as physical radius (r) and
axial position (z). The job's ``units`` only selects display and output units,
so toggling units never rewrites stored geometry and cannot accumulate
rounding error. Conversion happens at the boundaries: entry fields, display,
the post and custom-block text.

Quantity kinds keep diameter, radius, axial distance, feed and pitch apart so
that a 1 mm radial change shows as 2 mm on a diameter field.

UX9: operators enter X depths and allowances as a change in diameter. Those
fields use ``Kind.DIAMETRAL_DEPTH``: the stored value stays the physical
radial amount the planners use, entry halves it and display doubles it
("DOC (ΔØ)", "X allowance (Ø)"). ``Kind.DIAMETER`` is different: the stored
value already *is* a diameter, so it is never doubled. Controller words and
authored G-code keep their own semantics; this is a GUI/summary boundary only.
"""

from __future__ import annotations

from enum import Enum

MM_PER_IN = 25.4


class Units(str, Enum):
    MM = "mm"
    INCH = "in"

    @property
    def gcode(self) -> str:
        return "G21" if self is Units.MM else "G20"

    @property
    def to_mm(self) -> float:
        return 1.0 if self is Units.MM else MM_PER_IN

    @property
    def decimals(self) -> int:
        return 3 if self is Units.MM else 4

    @classmethod
    def parse(cls, value) -> "Units":
        if isinstance(value, Units):
            return value
        v = str(value).strip().lower()
        if v in ("mm", "metric", "g21"):
            return cls.MM
        if v in ("in", "inch", "imperial", "g20"):
            return cls.INCH
        raise ValueError(f"unknown units {value!r}")


class Kind(str, Enum):
    """Dimensional meaning of a scalar at a conversion boundary."""

    DIAMETER = "diameter"     # converts, displayed as diameter
    DIAMETRAL_DEPTH = "ddepth"    # stored radial, shown/entered as ΔØ (x2)
    RADIUS = "radius"         # converts
    AXIAL = "axial"           # converts
    LENGTH = "length"         # converts (generic)
    FEED_PER_REV = "feed_rev"     # length/rev, converts
    FEED_PER_MIN = "feed_min"     # length/min, converts
    PITCH = "pitch"           # length/rev, converts
    SURFACE_SPEED = "css"     # m/min <-> ft/min
    RPM = "rpm"               # never converts
    ANGLE = "angle"           # never converts
    TIME = "time"             # never converts
    COUNT = "count"           # never converts


_CONVERTING = {Kind.DIAMETER, Kind.RADIUS, Kind.AXIAL, Kind.LENGTH,
               Kind.FEED_PER_REV, Kind.FEED_PER_MIN, Kind.PITCH}

FT_PER_M = 1.0 / 0.3048


def to_internal(value: float, kind: Kind, units: Units) -> float:
    """Entry-field value in ``units`` -> internal mm (diameter stays diameter;
    a diametral depth is halved to the physical radial amount)."""
    if kind is Kind.DIAMETRAL_DEPTH:
        return value * units.to_mm / 2.0
    if kind in _CONVERTING:
        return value * units.to_mm
    if kind is Kind.SURFACE_SPEED:
        return value if units is Units.MM else value / FT_PER_M
    return value


def from_internal(value: float, kind: Kind, units: Units) -> float:
    if kind is Kind.DIAMETRAL_DEPTH:
        return value * 2.0 / units.to_mm
    if kind in _CONVERTING:
        return value / units.to_mm
    if kind is Kind.SURFACE_SPEED:
        return value if units is Units.MM else value * FT_PER_M
    return value


def fmt(value: float, units: Units, decimals: int | None = None) -> str:
    """Format a number for G-code: fixed decimals, trailing zeros trimmed, no -0."""
    d = units.decimals if decimals is None else decimals
    s = f"{value:.{d}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s


def tpi_to_pitch_mm(tpi: float) -> float:
    return MM_PER_IN / tpi


def pitch_mm_to_tpi(pitch_mm: float) -> float:
    return MM_PER_IN / pitch_mm


# UX9: operation parameters that hold a physical radial amount but are shown
# and entered as a change in diameter (Kind.DIAMETRAL_DEPTH). Shared by the
# GUI schema and the setup sheet so every operator-facing surface agrees.
# rough_contour's step and uniform ``leave`` are normal distances, not X
# depths, so they stay radial; its X allowance is ΔØ (UXB-Q1).
DIAMETRAL_PARAMS = {
    "rough_contour": ("leave_radial",),
    "rough_turn": ("doc", "min_doc", "leave_radial"),
    "finish": ("leave",),
    "groove": ("peck", "leave_floor"),          # OD/ID groove: plunge is X
    "groove:face": ("step", "leave_wall"),      # face groove: plunge is Z, step across is X
    "form": ("peck",),
    "thread": ("first_doc",),
}


X_LAYERS = ("x", "radial", "face")       # rough_turn directions whose passes run along X


def layers_along_x(op_type: str, params=None) -> bool:
    return op_type == "rough_turn" and str((params or {}).get("direction", "z")) in X_LAYERS


def diametral_keys(op_type: str, side: str = "", params=None) -> tuple:
    """Keys of ``op_type`` shown as ΔØ; ``side`` = the cut feature's side.

    R1 (UX review 5.2 §1 item 3): direction-aware. When roughing layers run
    along X the passes are separated by a distance along Z, so ``doc`` and
    ``min_doc`` are a Z step (axial, never halved); the X allowance stays
    diametral. Stored values are unchanged, so saved jobs keep their motion."""
    if side == "face" and f"{op_type}:face" in DIAMETRAL_PARAMS:
        return DIAMETRAL_PARAMS[f"{op_type}:face"]
    keys = DIAMETRAL_PARAMS.get(op_type, ())
    if layers_along_x(op_type, params):
        keys = tuple(k for k in keys if k not in ("doc", "min_doc"))
    return keys


def step_meaning(op_type: str, params=None) -> dict:
    """What separates roughing passes, per the review's table:
    along Z -> ΔØ, along X -> Z step (axial), contour -> normal step."""
    if op_type == "rough_contour":
        return {"kind": Kind.RADIUS, "max": "Step (normal)", "min": None, "axis": "normal",
                "text": "Step normal to the profile, a length (not a diameter)."}
    if layers_along_x(op_type, params):
        return {"kind": Kind.AXIAL, "max": "Max Z step", "min": "Min Z step", "axis": "z",
                "text": "Passes run along X; each step is a distance along Z (axial, not halved)."}
    return {"kind": Kind.DIAMETRAL_DEPTH, "max": "Max DOC (ΔØ)", "min": "Min DOC (ΔØ)", "axis": "x",
            "text": "Passes run along Z; each depth is a change in diameter (1.00 = 0.50 radial)."}


# R1 (UX review 5.2 §1 item 2): one formatter for every operator-facing
# number that is not an entry field: tree details, tool sketch labels,
# readouts and auto-generated names. Entry fields use the same digits
# (gui.forms.fmt_display delegates here). User-authored names are never
# rewritten.
UNIT_WORD = {Kind.DIAMETER: "{u}", Kind.DIAMETRAL_DEPTH: "{u}", Kind.RADIUS: "{u}", Kind.AXIAL: "{u}",
             Kind.LENGTH: "{u}", Kind.FEED_PER_REV: "{u}/rev", Kind.FEED_PER_MIN: "{u}/min",
             Kind.PITCH: "{u}", Kind.SURFACE_SPEED: "{css}", Kind.RPM: "rpm", Kind.ANGLE: "°",
             Kind.TIME: "s", Kind.COUNT: ""}


def display_number(value, kind: Kind, units: Units, decimals: int | None = None, trim: bool = True) -> str:
    """Internal value -> trimmed text in ``units`` (no unit word)."""
    x = from_internal(float(value), kind, units)
    if decimals is None:
        decimals = units.decimals + (1 if kind in (Kind.FEED_PER_REV, Kind.PITCH) else 0)
        if kind in (Kind.RPM, Kind.COUNT):
            decimals = 0
        elif kind in (Kind.ANGLE, Kind.TIME, Kind.SURFACE_SPEED):
            decimals = 2
    s = f"{x:.{decimals}f}"
    if trim and "." in s:
        s = s.rstrip("0").rstrip(".")
    if s.startswith("-") and float(s) == 0:
        s = s[1:]
    return "0" if s in ("-0", "") else s


def display(value, kind: Kind, units: Units, unit: bool = True, decimals: int | None = None,
            trim: bool = True) -> str:
    """Internal value -> "31.75 mm", "1.25 in", "0.008 in/rev", "45°"."""
    s = display_number(value, kind, units, decimals, trim)
    if not unit:
        return s
    word = UNIT_WORD.get(kind, "").format(u=units.value, css="m/min" if units is Units.MM else "ft/min")
    if not word:
        return s
    return s + word if word == "°" else f"{s} {word}"


def convert_text(text: str, kind: Kind, src: Units, dst: Units):
    """A typed entry ``text`` in ``src`` re-expressed in ``dst``.

    Returns ``(new_text, value_mm)``; ``(text, None)`` when the text is not a
    complete number (the caller keeps it in its original unit)."""
    t = (text or "").strip()
    try:
        v = float(t)
    except ValueError:
        return text, None
    mm = to_internal(v, kind, src)
    if src is dst:
        return text, mm
    return display_number(mm, kind, dst), mm
