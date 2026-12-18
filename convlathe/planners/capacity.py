"""Usable blade penetration checks (TE-3).

The actual engagement an operation needs is compared with the tool's
confirmed capacity:

* radial plunge depth (OD/ID groove, form, part-off measured from the entry
  surface to the deepest cut) against ``tool.extra["groove_depth"]``;
* axial penetration (face-groove depth, ID-groove reach from the bore entry
  to the deepest blade side) against ``tool.reach``;
* the bore an ID tool enters against ``tool.min_bore``.

Known insufficient capacity refuses. A capacity the tool record does not
give is reported once as info (missing coverage); no extra setup field is
required. Depths are physical lengths; the radial ones also show the
equivalent diameter change (ΔØ).
"""

from __future__ import annotations

from typing import Optional

from ._common import info, refuse

EPS = 1e-6


def _cap(tool, axis: str) -> Optional[float]:
    v = (tool.extra or {}).get("groove_depth") if axis == "radial" else tool.reach
    try:
        return float(v) if v not in (None, "") and float(v) > 0 else None
    except (TypeError, ValueError):
        return None


def check_penetration(op, tool, res, need: float, axis: str, what: str, location=None,
                      feature_id=None) -> bool:
    """Append a finding; False when the operation must refuse."""
    need = max(float(need), 0.0)
    cap = _cap(tool, axis)
    field = "max cut depth" if axis == "radial" else "reach"
    show = f"{need:.3f} mm" + (f" (ΔØ {2 * need:.3f})" if axis == "radial" else "")
    res.stats.setdefault("capacity", []).append({"axis": axis, "need": need, "cap": cap, "what": what})
    if cap is None:
        res.findings.append(info(op, "BLADE_CAPACITY_UNCHECKED",
                                 f"{what} needs {show}; T{tool.number} has no {field}, so the blade's "
                                 "usable penetration is not checked.", location=location,
                                 feature_id=feature_id, actions=[f"enter the tool's {field}"]))
        return True
    if need > cap + EPS:
        cap_s = f"{cap:.3f} mm" + (f" (ΔØ {2 * cap:.3f})" if axis == "radial" else "")
        res.findings.append(refuse(op, "BLADE_CAPACITY",
                                   f"{what} needs {show} but T{tool.number}'s {field} is {cap_s}.",
                                   location=location, feature_id=feature_id,
                                   actions=["choose a tool with more capacity", "reduce the depth"]))
        return False
    return True


def check_min_bore(op, tool, res, bore_d: float, location=None, feature_id=None) -> bool:
    mb = tool.min_bore
    if not mb or bore_d is None:
        return True
    if bore_d < float(mb) - EPS:
        res.findings.append(refuse(op, "MIN_BORE", f"Bore Ø{bore_d:.3f} is smaller than T{tool.number}'s "
                                   f"minimum bore Ø{float(mb):.3f}.", location=location,
                                   feature_id=feature_id, actions=["choose a smaller bar"]))
        return False
    return True
