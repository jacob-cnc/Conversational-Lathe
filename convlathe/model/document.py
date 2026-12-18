"""Native job records (architecture A3, A9; Q2, Q4, Q8, Q21).

Storage convention (CONTRACT, see docs/build/contracts.md):
* every length is millimetres; ``d`` fields are diameters, ``r`` fields radii,
  ``z`` fields axial positions; feeds are mm/rev unless the key says ``_min``;
* ``Job.units`` is the display and output unit only, never a storage unit;
* records carry stable string IDs; unknown keys are kept in ``extra`` and
  written back unchanged (forward compatibility, P1a).
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .. import SCHEMA_VERSION, __version__
from ..units import Units


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _split(d: dict, known: set) -> tuple:
    return {k: v for k, v in d.items() if k in known}, {k: v for k, v in d.items() if k not in known}


@dataclass
class Setup:
    """Datum, local stock facts and optional blank (A3 Setup, Q5)."""

    work_offset: str = "G54"
    # Optional full blank: outer diameter, inner diameter (0 = solid), z range.
    blank: Optional[dict] = None          # {"d_outer", "d_inner", "z_front", "z_back"}
    # Local stock declarations, each {"id","kind":"od"|"id","d","z_front","z_back"}
    stock: List[dict] = field(default_factory=list)
    held_side: str = "chuck"              # material at z < z_back is held
    start_pose: Optional[dict] = None     # {"z","d"} mm; None = machine-profile default
    park: Optional[dict] = None           # {"z","d"}; None = machine-profile default
    extra: Dict[str, Any] = field(default_factory=dict)

    KNOWN = {"work_offset", "blank", "stock", "held_side", "start_pose", "park"}

    def to_dict(self) -> dict:
        d = {k: copy.deepcopy(getattr(self, k)) for k in self.KNOWN}
        d.update(copy.deepcopy(self.extra))
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Setup":
        k, x = _split(d or {}, cls.KNOWN)
        return cls(**k, extra=x)


@dataclass
class Feature:
    """Editable geometry. ``kind``: "profile" (OD/ID chain from vertices),
    "groove", "thread", "hole" … Parameters live in ``params``; the
    geometry builder for the kind owns their meaning."""

    id: str
    kind: str
    name: str = ""
    side: str = "od"                       # "od" | "id" | "face"
    params: Dict[str, Any] = field(default_factory=dict)
    provenance: Optional[str] = None       # e.g. "copied from feat_x"
    extra: Dict[str, Any] = field(default_factory=dict)

    KNOWN = {"id", "kind", "name", "side", "params", "provenance"}

    def to_dict(self) -> dict:
        d = {k: copy.deepcopy(getattr(self, k)) for k in self.KNOWN}
        d.update(copy.deepcopy(self.extra))
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Feature":
        k, x = _split(d, cls.KNOWN)
        return cls(**k, extra=x)


@dataclass
class ProjectTool:
    """Intended cutting geometry under a direct T number (Q8, J3).

    No measured offsets or wear, ever. ``orientation`` is the stored LinuxCNC
    Q (L3); when unset, ``q()`` suggests one from kind, hand and blade
    reference. ``tip_dir()`` is always derived from Q (tools.orientation).
    """

    id: str
    number: int
    kind: str = "turn_od"     # turn_od | bore | groove_od | groove_id | groove_face | part | drill | thread_od | thread_id | form | custom
    description: str = ""
    nose_radius: float = 0.4          # mm
    orientation: Optional[int] = None  # LinuxCNC Q
    hand: str = "right"               # right: cuts toward -Z
    insert: str = ""                  # designation, e.g. "CNMG"
    front_angle: Optional[float] = None
    back_angle: Optional[float] = None
    width: Optional[float] = None      # blade/groove width, mm
    diameter: Optional[float] = None   # drills
    point_angle: Optional[float] = None
    reach: Optional[float] = None      # usable axial reach, mm
    min_bore: Optional[float] = None   # smallest bore the bar enters, mm
    lateral: bool = False              # grooving tool may cut sideways
    profile: Optional[list] = None     # custom cutting profile, list of (z, r) pts
    source: str = "project"            # project | library | preset
    extra: Dict[str, Any] = field(default_factory=dict)

    KNOWN = {"id", "number", "kind", "description", "nose_radius", "orientation", "hand",
             "insert", "front_angle", "back_angle", "width", "diameter", "point_angle",
             "reach", "min_bore", "lateral", "profile", "source"}

    @property
    def internal(self) -> bool:
        return self.kind in ("bore", "groove_id", "thread_id")

    def blade_ref(self) -> str:
        """Measured blade edge, resolved once (W2-Q2, L-W3.5): a stored Q
        decides it; otherwise ``extra["ref_corner"]`` (back = -Z default,
        front = +Z, center)."""
        from ..tools.orientation import blade_ref_from_q
        if self.orientation is not None:
            ref = blade_ref_from_q(int(self.orientation))
            if ref:
                return ref
        ref = str((self.extra or {}).get("ref_corner", "back")).lower()
        return ref if ref in ("back", "front", "center") else "back"

    def q(self) -> int:
        """LinuxCNC orientation: the stored Q, else the suggestion (L3)."""
        from ..tools.orientation import BLADE_KINDS, suggest_q
        if self.orientation is not None:
            return int(self.orientation)
        if self.kind == "groove_face":
            from ..tools.face_blade import face_ref
            return suggest_q(self.kind, self.hand, face_ref(self))
        return suggest_q(self.kind, self.hand,
                         self.blade_ref() if self.kind in BLADE_KINDS else None)

    def tip_dir(self) -> tuple:
        """Imaginary-tip direction relative to the nose centre in (z, r)
        signs, derived from Q through the one shared mapping (L3)."""
        from ..tools.orientation import tip_vector
        return tip_vector(self.q())

    def tip_offset(self) -> tuple:
        """Controlled point minus the plan's (z, r) point, mm: the nose radius
        along the Q tip direction, or for a face-grooving blade the touched
        corner's radius (tools/face_blade.py, TE-2). Zero for Q0/Q9."""
        if self.kind == "groove_face":
            from ..tools.face_blade import face_blade
            return face_blade(self).tip_offset()
        tz, tr = self.tip_dir()
        nr = float(self.nose_radius or 0.0)
        return (tz * nr, tr * nr)

    def to_dict(self) -> dict:
        d = {k: copy.deepcopy(getattr(self, k)) for k in self.KNOWN}
        d.update(copy.deepcopy(self.extra))
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "ProjectTool":
        k, x = _split(d, cls.KNOWN)
        return cls(**k, extra=x)


@dataclass
class Operation:
    """One toolpath or event in execution order (A3 Operation).

    ``type`` selects the planner (see planners.registry). ``params`` holds the
    planner's own parameters; ``feature_ids`` references the geometry it cuts.
    ``overrides`` holds manual edits that must survive regeneration (Q19).
    """

    id: str
    type: str
    name: str = ""
    enabled: bool = True
    tool_id: Optional[str] = None
    feature_ids: List[str] = field(default_factory=list)
    params: Dict[str, Any] = field(default_factory=dict)
    overrides: Dict[str, Any] = field(default_factory=dict)
    extra: Dict[str, Any] = field(default_factory=dict)

    KNOWN = {"id", "type", "name", "enabled", "tool_id", "feature_ids", "params", "overrides"}

    def to_dict(self) -> dict:
        d = {k: copy.deepcopy(getattr(self, k)) for k in self.KNOWN}
        d.update(copy.deepcopy(self.extra))
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Operation":
        k, x = _split(d, cls.KNOWN)
        return cls(**k, extra=x)


@dataclass
class Job:
    name: str = "Untitled"
    units: Units = Units.MM
    machine: str = "industry-zx"           # machine profile id
    setup: Setup = field(default_factory=Setup)
    features: List[Feature] = field(default_factory=list)
    tools: List[ProjectTool] = field(default_factory=list)
    operations: List[Operation] = field(default_factory=list)
    acknowledged: List[str] = field(default_factory=list)   # finding keys
    metadata: Dict[str, Any] = field(default_factory=dict)
    extra: Dict[str, Any] = field(default_factory=dict)
    revision: int = 0

    # ---- lookup ---------------------------------------------------------
    def feature(self, fid: str) -> Optional[Feature]:
        return next((f for f in self.features if f.id == fid), None)

    def tool(self, tid: Optional[str]) -> Optional[ProjectTool]:
        return next((t for t in self.tools if t.id == tid), None)

    def tool_by_number(self, n: int) -> Optional[ProjectTool]:
        return next((t for t in self.tools if t.number == n), None)

    def operation(self, oid: str) -> Optional[Operation]:
        return next((o for o in self.operations if o.id == oid), None)

    # ---- serialization (A9) --------------------------------------------
    def to_dict(self) -> dict:
        d = {
            "envelope": {
                "product": "conversational-lathe",
                "schema": SCHEMA_VERSION,
                "app_version": __version__,
                "machine_type": "lathe-2axis",
            },
            "name": self.name,
            "units": self.units.value,
            "machine": self.machine,
            "revision": self.revision,
            "setup": self.setup.to_dict(),
            "features": [f.to_dict() for f in self.features],
            "tools": [t.to_dict() for t in self.tools],
            "operations": [o.to_dict() for o in self.operations],
            "acknowledged": list(self.acknowledged),
            "metadata": copy.deepcopy(self.metadata),
        }
        d.update(copy.deepcopy(self.extra))
        return d

    KNOWN = {"envelope", "name", "units", "machine", "revision", "setup", "features",
             "tools", "operations", "acknowledged", "metadata"}

    @classmethod
    def from_dict(cls, d: dict) -> "Job":
        from .migrate import migrate
        d = migrate(copy.deepcopy(d))
        _, extra = _split(d, cls.KNOWN)
        return cls(
            name=d.get("name", "Untitled"),
            units=Units.parse(d.get("units", "mm")),
            machine=d.get("machine", "industry-zx"),
            revision=int(d.get("revision", 0)),
            setup=Setup.from_dict(d.get("setup", {})),
            features=[Feature.from_dict(x) for x in d.get("features", [])],
            tools=[ProjectTool.from_dict(x) for x in d.get("tools", [])],
            operations=[Operation.from_dict(x) for x in d.get("operations", [])],
            acknowledged=list(d.get("acknowledged", [])),
            metadata=d.get("metadata", {}),
            extra=extra,
        )

    def clone(self) -> "Job":
        return Job.from_dict(self.to_dict())
