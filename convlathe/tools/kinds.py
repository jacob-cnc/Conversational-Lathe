"""Which tool fields apply to which tool kind (TE-4, UX12).

The editable record (``ProjectTool``) keeps every value the operator typed,
including fields hidden for the current kind, so switching kind back loses
nothing. Everything that *uses* a tool - planning, material simulation,
posting, graphics and geometry comparisons - reads ``effective(tool)``
instead: a copy with the fields that do not apply to its kind reset. A
stale groove width therefore has no effect on a turning tool.

This map is the single source; the GUI's per-kind form layout
(``gui/schema.TOOL_FIELDS``) only orders and groups these keys.
"""

from __future__ import annotations

import copy
import dataclasses
from typing import Dict, FrozenSet

# ProjectTool attributes every kind keeps
COMMON = frozenset({"id", "number", "kind", "description", "nose_radius", "orientation", "hand",
                    "insert", "source", "extra"})
# attributes and tool.extra keys that only some kinds use
OPTIONAL_ATTRS = frozenset({"front_angle", "back_angle", "width", "diameter", "point_angle", "reach",
                            "min_bore", "lateral", "profile"})
OPTIONAL_EXTRA = frozenset({"kappa", "usable_edge", "end_edge", "mfr_usable_edge", "end_angle",
                            "mount_confirmed", "ref_corner", "groove_depth", "face_ref", "corner_radii",
                            "face_d_min", "face_d_max", "first_cut_d"})

_TURN = {"front_angle", "back_angle", "kappa", "usable_edge", "end_edge", "mfr_usable_edge",
         "end_angle", "mount_confirmed"}
_BLADE = {"width", "lateral", "ref_corner", "groove_depth"}
_INTERNAL = {"reach", "min_bore"}

APPLICABLE: Dict[str, FrozenSet[str]] = {
    "turn_od": frozenset(_TURN),
    "bore": frozenset(_TURN | _INTERNAL),
    "groove_od": frozenset(_BLADE),
    "groove_id": frozenset(_BLADE | _INTERNAL),
    "groove_face": frozenset({"width", "reach", "lateral", "face_ref", "corner_radii", "face_d_min",
                              "face_d_max", "first_cut_d"}),
    "part": frozenset(_BLADE),
    "drill": frozenset({"diameter", "point_angle", "reach"}),
    "thread_od": frozenset({"front_angle", "back_angle"}),
    "thread_id": frozenset({"front_angle", "back_angle"} | _INTERNAL),
    "form": frozenset({"width", "front_angle", "back_angle", "lateral", "profile", "groove_depth",
                       "ref_corner"}),
    "custom": OPTIONAL_ATTRS | OPTIONAL_EXTRA,
}


def applicable(kind: str) -> FrozenSet[str]:
    return APPLICABLE.get(kind, APPLICABLE["custom"])


def effective(tool):
    """Copy of ``tool`` with only the fields that apply to its kind. None
    passes through. The original record is never changed."""
    if tool is None:
        return None
    keep = applicable(tool.kind)
    defaults = {f.name: (f.default if f.default is not dataclasses.MISSING else None)
                for f in dataclasses.fields(tool)}
    out = copy.deepcopy(tool)
    for a in OPTIONAL_ATTRS - keep:
        setattr(out, a, defaults.get(a))
    for k in OPTIONAL_EXTRA - keep:
        out.extra.pop(k, None)
    if tool.kind == "drill":
        # an axial drill's reference is its point: a turning nose radius kept
        # on the record (hidden in the editor) never translates it (Codex
        # drill-reference finding). The record itself keeps the value and Q.
        out.nose_radius = 0.0
    return out


def stale_fields(tool) -> list:
    """Fields stored on the record that its kind ignores (for display)."""
    keep = applicable(tool.kind)
    defaults = {f.name: (f.default if f.default is not dataclasses.MISSING else None)
                for f in dataclasses.fields(tool)}
    out = [a for a in sorted(OPTIONAL_ATTRS - keep) if getattr(tool, a) != defaults.get(a)]
    out += [k for k in sorted(OPTIONAL_EXTRA - keep) if k in (tool.extra or {})]
    return out
