"""Field schemas for the contextual forms (no Qt).

Each field names the stored key, a label, a dimensional ``Kind`` (so a value
converts correctly at the display boundary, and a radial depth is never shown
as a diameter), and a widget type. Stored values are always mm; the form
converts with ``units.from_internal`` / ``to_internal``.

X depths and allowances use ``Kind.DIAMETRAL_DEPTH`` (UX9): the stored
value is the physical radial amount, shown and entered as ΔØ.

Keys follow docs/build/contracts.md (operation types table and feature kinds).
Parameters a planner stores that are not in the schema are still shown in an
"other parameters" JSON box, so nothing is hidden or lost.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..units import Kind


@dataclass
class F:
    key: str
    label: str
    kind: Optional[Kind] = None          # numeric fields
    widget: str = "number"               # number | int | choice | bool | text | json | cycle
    choices: Tuple[str, ...] = ()
    tip: str = ""
    labels: Dict[str, str] = field(default_factory=dict)   # choice value -> display text


FEED = F("feed", "Feed", Kind.FEED_PER_REV, tip="per revolution")
RPM = F("rpm", "Spindle (advisory)", Kind.RPM, "int",
        tip="Manual spindle on Industry ZX: S is advisory, M3 enables encoder feedback")

# UX9: every X depth or allowance the operator types is a change in diameter
# (Kind.DIAMETRAL_DEPTH, stored as the physical radial amount, so planners and
# saved jobs are unchanged). Z amounts stay axial; real radii stay radii.
DD = Kind.DIAMETRAL_DEPTH
X_ALLOW = "X allowance (Ø)"
Z_ALLOW = "Z allowance"

OP_SCHEMAS = {
    "face": [F("z", "Face Z", Kind.AXIAL), F("d_outer", "Outer Ø", Kind.DIAMETER),
             F("d_inner", "Inner Ø", Kind.DIAMETER), F("doc", "Depth per pass (Z)", Kind.AXIAL),
             F("finish_leave", "Z allowance", Kind.AXIAL), FEED, RPM],
    "rough_turn": [F("side", "Side", widget="choice", choices=("od", "id"),
                     labels={"od": "OD (outside)", "id": "ID (bore)"}),
                   F("direction", "Layers", widget="choice", choices=("z", "x"),
                     labels={"z": "Along Z (turning passes)", "x": "Along X (facing passes)"}),
                   F("doc", "Max DOC (ΔØ)", DD, tip="Maximum depth of cut as a change in diameter"),
                   F("depth_mode", "Depth schedule", widget="choice",
                     choices=("equal", "max_first", "balance_last_two"),
                     labels={"equal": "Equal passes", "max_first": "Full DOC first",
                             "balance_last_two": "Balance last two"}),
                   F("min_doc", "Min DOC (ΔØ)", DD),
                   F("leave_radial", X_ALLOW, DD, tip="Left for finishing, as a diameter"),
                   F("leave_axial", Z_ALLOW, Kind.AXIAL),
                   F("z_front", "Z front", Kind.AXIAL), F("z_back", "Z back", Kind.AXIAL),
                   F("stock_d", "Stock Ø (if unknown)", Kind.DIAMETER),
                   F("front_end", "Front end", widget="choice", choices=("auto", "open"),
                     labels={"auto": "Protected (automatic)", "open": "Open"}),
                   F("back_end", "Back end", widget="choice", choices=("auto", "open"),
                     labels={"auto": "Protected (automatic)", "open": "Open"},
                     tip="Automatic = protected. Open needs a back limit or the chuck face Z"),
                   F("open_limit_back", "Back machining limit Z", Kind.AXIAL),
                   F("chuck_face_z", "Chuck face Z (optional)", Kind.AXIAL,
                     tip="Back limit = chuck face + allowance. Boundary only, not a clearance check"),
                   F("chuck_clearance", "Chuck allowance", Kind.AXIAL), FEED, RPM],
    "finish": [F("side", "Side", widget="choice", choices=("od", "id"),
                 labels={"od": "OD (outside)", "id": "ID (bore)"}),
               F("passes", "Passes", Kind.COUNT, "int"),
               F("leave", X_ALLOW, DD, tip="Left after this pass, as a diameter (0 = to size)"),
               F("comp", "Compensation", widget="choice", choices=("auto", "computer", "control", "off")),
               F("lead_in", "Lead in", Kind.LENGTH), F("lead_out", "Lead out", Kind.LENGTH), FEED, RPM],
    "drill": [F("diameter", "Drill Ø", Kind.DIAMETER), F("z_start", "Z start", Kind.AXIAL),
              F("depth", "Depth", Kind.AXIAL), F("peck", "Peck (Z)", Kind.AXIAL),
              F("retract", "Retract", widget="choice", choices=("full", "chip_break"),
                labels={"full": "Full retract (peck)", "chip_break": "Chip break"}),
              F("native", "Cycle", widget="cycle",
                tip="Auto picks a native G81/G83/G73 only when it is qualified for this combination; "
                    "Request native uses an available cycle for inspection"), FEED, RPM],
    "groove": [F("strategy", "Strategy", widget="choice", choices=("plunge", "progressive", "staggered")),
               F("step", "Z step", Kind.AXIAL), F("peck", "X peck (ΔØ)", DD),
               F("leave_wall", "Z allowance walls", Kind.AXIAL), F("leave_floor", "X allowance floor (Ø)", DD),
               F("finish", "Finish pass", widget="bool"), FEED, RPM],
    "part": [F("z", "Part Z", Kind.AXIAL),
             F("datum", "Datum", widget="choice", choices=("finished_face", "front", "back", "center")),
             F("d_stop", "Stop at Ø", Kind.DIAMETER), F("chamfer", "Chamfer", Kind.LENGTH),
             F("feed_reduce_d", "Reduce feed below Ø", Kind.DIAMETER),
             F("separation_pause", "Pause at separation", widget="bool"), FEED, RPM],
    "thread": [F("passes", "Passes", Kind.COUNT, "int"), F("first_doc", "First depth (ΔØ)", DD),
               F("infeed_angle", "Infeed angle", Kind.ANGLE), F("spring_passes", "Spring passes", Kind.COUNT, "int"),
               F("native", "Cycle", widget="cycle",
                 tip="Auto picks G76 only when qualified for this combination, otherwise G33 passes; "
                     "Request native uses an available G76 for inspection"), RPM],
    "form": [F("z", "Z", Kind.AXIAL), F("d_floor", "Floor Ø", Kind.DIAMETER),
             F("d_start", "Start Ø (if unknown)", Kind.DIAMETER), F("peck", "X peck (ΔØ)", DD),
             F("dwell", "Dwell", Kind.TIME), FEED, RPM],
    "rough_contour": [F("doc", "Step (normal)", Kind.RADIUS,
                        tip="Distance between passes measured normal to the profile, so not a diameter"),
                      F("allowance", "Finish allowance", widget="choice", choices=("xz", "normal"),
                        labels={"xz": "X and Z separately", "normal": "Uniform normal"}),
                      F("leave_radial", X_ALLOW, DD, tip="Used with X and Z allowances"),
                      F("leave_axial", Z_ALLOW, Kind.AXIAL, tip="Used with X and Z allowances"),
                      F("leave", "Allowance (normal)", Kind.RADIUS, tip="Used with a uniform normal allowance"),
                      FEED, RPM],
    "quick_moves": [F("moves", "Moves", widget="json",
                      tip='list of {"kind","z","d","inc","feed","arc"}')],
    "event": [F("event", "Event", widget="choice",
                choices=("stop", "inspection", "dwell", "spindle", "coolant", "comment",
                         "retract", "work_offset", "custom")),
              F("text", "Text / message", widget="text"),
              F("seconds", "Dwell s", Kind.TIME)],
}

# Face grooves plunge in Z and step across in X (planners/face_groove.py).
FACE_GROOVE_SCHEMA = [
    F("strategy", "Strategy", widget="choice", choices=("plunge", "progressive", "staggered")),
    F("step", "X step (ΔØ)", DD), F("peck", "Z peck", Kind.AXIAL),
    F("leave_wall", "X allowance walls (Ø)", DD), F("leave_floor", "Z allowance floor", Kind.AXIAL),
    F("finish", "Finish pass", widget="bool"), FEED, RPM]


def op_schema(op_type: str, side: str = "", params=None) -> List[F]:
    """Fields for an operation; ``side`` is the cut feature's side.

    R1: rough_turn's depth fields follow the layer direction (units.step_meaning):
    Max/Min DOC (ΔØ) along Z, Max/Min Z step (axial) along X. Same stored keys."""
    if op_type == "groove" and side == "face":
        return FACE_GROOVE_SCHEMA
    fields = OP_SCHEMAS.get(op_type, [])
    if op_type == "rough_turn":
        from ..units import step_meaning
        m = step_meaning(op_type, params)
        tips = {"z": "Maximum depth of cut as a change in diameter",
                "x": "Maximum distance between facing passes, along Z. Limited by the tool's usable end edge"}
        out = []
        for f in fields:
            if f.key == "doc":
                f = F("doc", m["max"], m["kind"], tip=tips.get(m["axis"], ""))
            elif f.key == "min_doc":
                f = F("min_doc", m["min"], m["kind"])
            out.append(f)
        return out
    return fields


OP_LABELS = {"face": "Face", "rough_turn": "Rough turn", "finish": "Finish", "drill": "Drill",
             "groove": "Groove", "part": "Part off", "thread": "Thread",
             "quick_moves": "Quick moves", "event": "Event", "rough_contour": "Rough contour",
             "form": "Form plunge (retired)", "profile": "Profile"}

FEATURE_SCHEMAS = {
    "span": [F("d", "Ø", Kind.DIAMETER), F("z_front", "Z front", Kind.AXIAL), F("z_back", "Z back", Kind.AXIAL)],
    "face": [F("z", "Z", Kind.AXIAL), F("d_outer", "Outer Ø", Kind.DIAMETER), F("d_inner", "Inner Ø", Kind.DIAMETER)],
    "groove": [F("z_ref", "Z reference", Kind.AXIAL),
               F("ref_edge", "Reference edge", widget="choice", choices=("front", "back", "center")),
               F("width", "Width", Kind.AXIAL), F("d_floor", "Floor Ø", Kind.DIAMETER),
               F("d_top", "Top Ø", Kind.DIAMETER),
               F("z_face", "Face Z (face groove)", Kind.AXIAL), F("depth", "Depth (face groove)", Kind.AXIAL),
               F("d_inner", "Inner Ø (face groove)", Kind.DIAMETER),
               F("d_outer", "Outer Ø (face groove)", Kind.DIAMETER)],
    "thread": [F("form", "Form", widget="text"), F("designation", "Designation", widget="text"),
               F("z_front", "Z front", Kind.AXIAL), F("z_back", "Z back", Kind.AXIAL),
               F("d_major", "Major Ø", Kind.DIAMETER), F("pitch", "Pitch", Kind.PITCH),
               F("starts", "Starts", Kind.COUNT, "int"), F("internal", "Internal", widget="bool"),
               F("taper_per_dia", "Taper (Ø per length)", Kind.COUNT)],
    "hole": [F("d", "Ø", Kind.DIAMETER), F("z_front", "Z front", Kind.AXIAL), F("depth", "Depth", Kind.AXIAL)],
    "profile": [],   # vertex table, handled by the form itself
}

# Rev 5 R8 (§3 C): a groove shows the applicable set once. Radial grooves
# (OD/ID) use Z reference + edge, width and floor/top Ø; face grooves use the
# face Z, depth and the Ø band. Hidden keys keep their values.
GROOVE_FACE_KEYS = ("z_face", "depth", "d_inner", "d_outer")
GROOVE_RADIAL_KEYS = ("z_ref", "ref_edge", "width", "d_floor", "d_top")


def feature_schema(kind: str, side: str = "") -> List[F]:
    """Fields shown for a feature of ``kind`` on ``side``."""
    fields = FEATURE_SCHEMAS.get(kind, [])
    if kind != "groove":
        return fields
    keep = GROOVE_FACE_KEYS if side == "face" else GROOVE_RADIAL_KEYS
    out = []
    for f in fields:
        if f.key in keep:
            label = f.label.replace(" (face groove)", "")
            out.append(F(f.key, label, f.kind, f.widget, choices=f.choices, labels=f.labels, tip=f.tip)
                       if label != f.label else f)
    return out

FEATURE_KINDS = ("span", "profile", "face", "groove", "thread", "hole")

# UX11: display names only; the stored kind stays "span" so jobs load.
FEATURE_LABELS = {"span": "Straight diameter", "profile": "Profile", "face": "Face",
                  "groove": "Groove", "thread": "Thread", "hole": "Hole"}


def feature_label(kind: str, side: str = "") -> str:
    if kind == "span":
        return "Straight bore" if side == "id" else "Straight OD"
    return FEATURE_LABELS.get(kind, kind)

TOOL_KINDS = ("turn_od", "bore", "groove_od", "groove_id", "groove_face", "part", "drill",
              "thread_od", "thread_id", "form", "custom")

TOOL_SCHEMA = [
    F("number", "T number", Kind.COUNT, "int", tip="Direct T number, no offsets or wear in CAM"),
    F("kind", "Kind", widget="choice", choices=TOOL_KINDS),
    F("description", "Description", widget="text"),
    F("hand", "Hand", widget="choice", choices=("right", "left")),
    F("insert", "Insert", widget="text"),
    F("nose_radius", "Nose radius", Kind.RADIUS),
    F("orientation", "Orientation Q", Kind.COUNT, "int",
      tip="LinuxCNC Q, the one orientation source. Blank = suggested from kind, hand and blade reference"),
    F("width", "Blade width", Kind.LENGTH),
    F("ref_corner", "Blade reference", widget="choice", choices=("back", "front", "center"),
      tip="Touched-off blade edge: back (-Z, default), front (+Z) or center"),
    F("diameter", "Drill Ø", Kind.DIAMETER),
    F("point_angle", "Point angle", Kind.ANGLE),
    F("front_angle", "Front angle (I)", Kind.ANGLE,
      tip="LinuxCNC/AXIS frontangle for this tool as mounted (an imported Industry table keeps its own values)"),
    F("back_angle", "Back angle (J)", Kind.ANGLE,
      tip="LinuxCNC/AXIS backangle for this tool as mounted"),
    F("reach", "Reach", Kind.AXIAL),
    F("min_bore", "Min bore Ø", Kind.DIAMETER),
    F("lateral", "Lateral cutting", widget="bool"),
]

# ---- Tool editor (UX12): fields per kind ----------------------------------
TOOL_KIND_LABELS = {"turn_od": "OD turning", "bore": "Boring bar", "groove_od": "OD groove",
                    "groove_id": "ID groove", "groove_face": "Face groove", "part": "Part-off blade",
                    "drill": "Drill", "thread_od": "OD thread", "thread_id": "ID thread",
                    "form": "Form tool", "custom": "Custom"}

# Every tool field once; the editor picks per kind. Keys in TOOL_EXTRA_KEYS
# are stored in ``ProjectTool.extra`` (ProjectTool fields stay unchanged).
TOOL_FIELD = {f.key: f for f in TOOL_SCHEMA}
TOOL_FIELD.update({
    "nose_radius": F("nose_radius", "Nose radius", Kind.RADIUS, tip="Insert corner radius (a real radius)"),
    "width": F("width", "Blade width", Kind.LENGTH, tip="Cutting width along Z (face groove: along X)"),
    "reach": F("reach", "Reach", Kind.AXIAL,
               tip="How far the tool can go in along Z before the holder or bar touches"),
    "min_bore": F("min_bore", "Min bore Ø", Kind.DIAMETER, tip="Smallest bore the bar and insert fit into"),
    "kappa": F("kappa", "Entering angle κ", Kind.ANGLE,
               tip="Holder lead (entering) angle; front angle follows it"),
    "usable_edge": F("usable_edge", "Usable end edge", Kind.LENGTH,
                     tip="Operator-confirmed end edge for radial steps (blank = estimated)"),
    "mount_confirmed": F("mount_confirmed", "Mounting confirmed", widget="bool",
                         tip="Holder angle checked on the machine; lets the insert size set the usable edge"),
    "groove_depth": F("groove_depth", "Max cut depth", Kind.LENGTH,
                      tip="Deepest radial plunge the blade allows (part-off: largest radius it reaches)"),
    "ref_corner": F("ref_corner", "Touched-off corner", widget="choice", choices=("back", "front", "center"),
                    tip="Blade edge the offset is measured on: back (-Z), front (+Z) or center"),
    "face_ref": F("face_ref", "Touched-off reference", widget="choice", choices=("inner", "center", "outer"),
                  tip="Where the face-groove offset is measured: inner corner, blade center or outer corner"),
    "corner_radii": F("corner_radii", "Corner radii [inner, outer]", widget="json",
                      tip="Only when the two front corners differ; blank = nose radius for both"),
    "face_d_min": F("face_d_min", "Face groove min Ø", Kind.DIAMETER),
    "face_d_max": F("face_d_max", "Face groove max Ø", Kind.DIAMETER),
    "end_angle": F("end_angle", "End-edge angle", Kind.ANGLE),
})
TOOL_EXTRA_KEYS = ("kappa", "usable_edge", "mount_confirmed", "groove_depth", "ref_corner",
                   "face_ref", "corner_radii", "face_d_min", "face_d_max", "end_angle", "style")

# kind -> (basic keys, advanced keys). Style, insert and Q have their own
# widgets in the editor; hidden fields keep their stored values (UX12).
_TURN_ADV = ("front_angle", "back_angle", "kappa", "usable_edge", "end_angle", "mount_confirmed")
TOOL_FIELDS = {
    "turn_od": (("nose_radius",), _TURN_ADV),
    "bore": (("nose_radius", "reach", "min_bore"), _TURN_ADV),
    "groove_od": (("width", "groove_depth", "ref_corner"), ("nose_radius", "lateral")),
    "groove_id": (("width", "groove_depth", "reach", "min_bore", "ref_corner"), ("nose_radius", "lateral")),
    "groove_face": (("width", "reach", "face_ref", "face_d_min", "face_d_max"),
                    ("nose_radius", "corner_radii", "lateral")),
    "part": (("width", "groove_depth", "ref_corner"), ("nose_radius",)),
    "drill": (("diameter", "point_angle", "reach"), ()),
    "thread_od": (("nose_radius",), ("front_angle", "back_angle")),
    "thread_id": (("nose_radius", "reach", "min_bore"), ("front_angle", "back_angle")),
    "form": (("width", "nose_radius", "groove_depth"), ("front_angle", "back_angle", "lateral")),
    "custom": (("nose_radius", "front_angle", "back_angle", "width", "reach"),
               ("diameter", "point_angle", "min_bore", "lateral")),
}
# kinds where Hand is meaningful (blades and drills follow Q / ref corner)
TOOL_HANDED = ("turn_od", "bore", "thread_od", "thread_id", "form", "custom")


def tool_fields(kind: str):
    """(basic F list, advanced F list) for a tool kind."""
    basic, adv = TOOL_FIELDS.get(kind, TOOL_FIELDS["custom"])
    return [TOOL_FIELD[k] for k in basic], [TOOL_FIELD[k] for k in adv]


BLANK_SCHEMA = [F("d_outer", "Blank Ø", Kind.DIAMETER), F("d_inner", "Blank bore Ø", Kind.DIAMETER),
                F("z_front", "Blank Z front", Kind.AXIAL), F("z_back", "Blank Z back", Kind.AXIAL)]

# Default tool kind per operation, for the "pick a tool" hint
OP_TOOL_KIND = {"form": "form", "face": "turn_od", "rough_turn": "turn_od", "rough_contour": "turn_od", "finish": "turn_od", "drill": "drill",
                "groove": "groove_od", "part": "part", "thread": "thread_od"}


def unknown_keys(schema: List[F], params: dict) -> dict:
    known = {f.key for f in schema}
    return {k: v for k, v in params.items() if k not in known}
