"""Machine profiles (architecture A10, Q3).

The factory Industry ZX profile records facts from
jacob-cnc/Industry-CAM-Engine industry-cam.ini @ ff97050. It is protected:
user profiles are copies. Verification status lives per capability so a
copied file cannot confer earned verification.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from .units import Units


@dataclass
class MachineProfile:
    id: str
    name: str
    base_units: Units
    controller_build: str = ""              # e.g. "LinuxCNC 2.9.x"; part of the evidence digest (TC-4)
    diameter_mode: bool = True              # G7
    x_limits_r_mm: tuple = (-1.27, 151.13)  # X travel as RADIUS (LinuxCNC joint units even under G7)
    z_limits_mm: tuple = (-5.0 * 25.4, 5.0 * 25.4)
    max_vel_mm_s: Dict[str, float] = field(default_factory=dict)   # axis -> mm/s
    max_acc_mm_s2: Dict[str, float] = field(default_factory=dict)
    spindle: Dict[str, Any] = field(default_factory=dict)
    capabilities: Dict[str, Any] = field(default_factory=dict)
    defaults: Dict[str, Any] = field(default_factory=dict)
    orientation_map: Dict[str, int] = field(default_factory=dict)  # tool kind -> LinuxCNC Q
    # Display conventions only (UX5); not part of the evidence digest.
    # x_down: +X drawn toward the operator (down) on the section view.
    display: Dict[str, Any] = field(default_factory=dict)
    factory: bool = False

    def copy_as(self, new_id: str, name: str) -> "MachineProfile":
        p = copy.deepcopy(self)
        p.id, p.name, p.factory = new_id, name, False
        for cap in p.capabilities.values():
            if isinstance(cap, dict):
                cap["verified"] = False
                cap["qualified"] = False
                cap["evidence"] = []      # a copy earns nothing (its id differs anyway)
        return p

    def can(self, capability: str) -> bool:
        """Available for development: may be chosen explicitly and inspected."""
        c = self.capabilities.get(capability)
        if isinstance(c, dict):
            return bool(c.get("available"))
        return bool(c)

    def level(self, capability: str, combo: Optional[dict] = None) -> str:
        """unavailable | available | verified | qualified (Jacob, PR 2 check 2).

        * available: the controller dialect has it; usable for development
          and explicit selection, never promoted to an automatic default.
        * verified: reproducible target-specific evidence, negative cases included.
        * qualified: evidence explicitly accepted for automatic output in its scope.
        Only evidence records (``capabilities[cap]["evidence"]``) raise the level.
        """
        c = self.capabilities.get(capability)
        if not isinstance(c, dict):
            return "available" if c else "unavailable"
        if not c.get("available"):
            return "unavailable"
        # evidence records (qualification.py) are invalidated automatically
        # when the profile facts or the capability's code change
        from .qualification import evidence_level
        return evidence_level(capability, self, c.get("evidence", []), combo)

    def qualified(self, capability: str, combo: Optional[dict] = None) -> bool:
        """May automatic selection use it for machine-ready output? TC-4: only
        for an exact tested operation combination, so a call without ``combo``
        is never qualified."""
        if combo is None:
            return False
        return self.level(capability, combo) == "qualified"


IN = 25.4

INDUSTRY_ZX = MachineProfile(
    id="industry-zx",
    name="Industry ZX (LinuxCNC, manual spindle)",
    base_units=Units.INCH,
    diameter_mode=True,
    x_limits_r_mm=(-0.05 * IN, 5.95 * IN),   # industry-cam.ini JOINT_0, radius
    z_limits_mm=(-5.0 * IN, 5.0 * IN),
    max_vel_mm_s={"x": 1.8 * IN, "z": 0.75 * IN},
    max_acc_mm_s2={"x": 3.0 * IN, "z": 2.0 * IN},
    spindle={
        "manual_speed": True,      # S does not set actual speed (B1)
        "encoder": True,
        "index": True,
        "min_rpm": 50, "max_rpm": 3000,
        "default_rpm": 500,
    },
    capabilities={
        "css": {"available": False, "reason": "manual spindle speed (B1)"},
        "g33": {"available": True, "verified": False},
        "g76": {"available": True, "verified": False},
        "g81": {"available": True, "verified": False},
        "g83": {"available": True, "verified": False},
        "g73": {"available": True, "verified": False},
        "g33_1_tapping": {"available": False, "reason": "no spindle reversal control"},
        "control_comp": {"available": True, "verified": False},
        "feed_per_rev": {"available": True, "verified": False},
        "tool_change": "manual",
    },
    defaults={
        "comp_rough": "computer", "comp_finish": "auto",
        "clear_radial_mm": 1.0, "clear_axial_mm": 1.0,   # drill, thread, Quick Moves, transfers
        # R3 (UX review 5.2): generated entries of Face, roughing, finishing,
        # grooving and parting. Radial value is a radius. plan/entry.py.
        "approach": {"x_position_mm": 0.050 * IN, "z_position_mm": 0.050 * IN,
                     "feed_approach_mm": 0.025 * IN},
        "chuck_clear_mm": 0.125 * IN,     # W1-Q4: boundary allowance from an operator-set chuck face
        "park": {"z": 2.0 * IN, "d": 4.0 * IN},
        "start": {"z": 2.0 * IN, "d": 4.0 * IN},
        "rapid_feed_mm_min": 0.75 * IN * 60,
        "feed_mode": "per_rev",
        "separation_pause": True,
        "tool_comments": True,
    },
    orientation_map={"turn_od:right": 2, "turn_od:left": 1, "bore:right": 3, "bore:left": 4,
                     "groove_od": 2, "part": 2, "groove_id": 3, "thread_od": 2, "thread_id": 3,
                     "drill": 7, "groove_face": 2, "form": 2, "custom": 9},
    display={"x_down": True},
    factory=True,
)

PROFILES: Dict[str, MachineProfile] = {INDUSTRY_ZX.id: INDUSTRY_ZX}


def get_profile(pid: str) -> MachineProfile:
    if pid in PROFILES:
        return PROFILES[pid]
    raise KeyError(f"unknown machine profile {pid!r}")


# ---- user profiles (A10): duplicate, edit, import, export ------------------
import json as _json
from dataclasses import asdict as _asdict


def profile_to_dict(p: MachineProfile) -> dict:
    d = _asdict(p)
    d["base_units"] = p.base_units.value
    d["x_limits_r_mm"], d["z_limits_mm"] = list(p.x_limits_r_mm), list(p.z_limits_mm)
    return d


def profile_from_dict(d: dict) -> MachineProfile:
    d = dict(d)
    d["base_units"] = Units.parse(d.get("base_units", "in"))
    d["x_limits_r_mm"] = tuple(d.get("x_limits_r_mm", (0, 150)))
    d["z_limits_mm"] = tuple(d.get("z_limits_mm", (-300, 300)))
    d["factory"] = False          # an imported file never becomes the factory profile
    # R3: an older profile without approach settings takes the new defaults;
    # explicit values are kept and validated (never clamped)
    from .plan.entry import DEFAULT_APPROACH, validate as _validate_approach
    dflt = dict(d.get("defaults") or {})
    ap = dict(DEFAULT_APPROACH)
    ap.update({k: v for k, v in (dflt.get("approach") or {}).items() if v is not None})
    probs = _validate_approach(ap)
    if probs:
        raise ValueError("machine profile approach settings: " + "; ".join(probs))
    dflt["approach"] = ap
    d["defaults"] = dflt
    for cap in d.get("capabilities", {}).values():
        if isinstance(cap, dict):
            cap["verified"] = False   # copied files confer no earned verification
            cap["qualified"] = False
            cap["evidence"] = []
    return MachineProfile(**d)


def export_profile(p: MachineProfile, path) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        _json.dump(profile_to_dict(p), fh, indent=2)


def import_profile(path) -> MachineProfile:
    with open(path, encoding="utf-8") as fh:
        p = profile_from_dict(_json.load(fh))
    if p.id in PROFILES and PROFILES[p.id].factory:
        p.id = p.id + "-user"
    PROFILES[p.id] = p
    return p
