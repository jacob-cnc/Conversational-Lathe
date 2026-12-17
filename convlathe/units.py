"""Units and dimensional semantics (architecture A3, Q22).

All geometry is stored internally in millimetres, as physical radius (r) and
axial position (z). The job's ``units`` only selects display and output units,
so toggling units never rewrites stored geometry and cannot accumulate
rounding error. Conversion happens at the boundaries: entry fields, display,
the post and custom-block text.

Quantity kinds keep diameter, radius, axial distance, feed and pitch apart so
that a 1 mm radial change shows as 2 mm on a diameter field.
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
    """Entry-field value in ``units`` -> internal mm (diameter stays diameter)."""
    if kind in _CONVERTING:
        return value * units.to_mm
    if kind is Kind.SURFACE_SPEED:
        return value if units is Units.MM else value / FT_PER_M
    return value


def from_internal(value: float, kind: Kind, units: Units) -> float:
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
