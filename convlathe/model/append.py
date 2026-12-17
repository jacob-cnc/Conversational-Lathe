"""Selective append of native geometry and operations (A9, Q21).

Appends features and/or operations from another job with new IDs, remapped
references and tool reconciliation: an identical tool under the same T number
is reused; a different tool on an occupied number is flagged, never
overwritten or renumbered automatically. Run inside one
``DocumentService.transaction`` for a single undo. Imported acknowledgments
do not transfer.
"""

from __future__ import annotations

import copy
from typing import Dict, List, Optional

from .document import Feature, Job, Operation, ProjectTool, new_id

_COMPARE = ("kind", "nose_radius", "hand", "insert", "width", "diameter", "orientation", "profile")


def _same_tool(a: ProjectTool, b: ProjectTool) -> bool:
    return all(getattr(a, k) == getattr(b, k) for k in _COMPARE)


def append(dst: Job, src: Job, feature_ids: Optional[List[str]] = None,
           op_ids: Optional[List[str]] = None, include_tools: bool = True) -> dict:
    report = {"features": 0, "operations": 0, "tools_reused": [], "tools_added": [], "conflicts": []}
    fmap: Dict[str, str] = {}
    tmap: Dict[str, str] = {}
    ops = [o for o in src.operations if op_ids is None or o.id in op_ids]
    want_f = set(feature_ids or [])
    if feature_ids is None:
        want_f = {f.id for f in src.features}
    for o in ops:
        want_f |= set(o.feature_ids)
    for f in src.features:
        if f.id in want_f:
            nf = Feature.from_dict(copy.deepcopy(f.to_dict()))
            nf.id = new_id("feat")
            nf.provenance = f"appended from {src.name}:{f.id}"
            fmap[f.id] = nf.id
            dst.features.append(nf)
            report["features"] += 1
    if include_tools:
        for o in ops:
            t = src.tool(o.tool_id)
            if t is None or t.id in tmap:
                continue
            existing = dst.tool_by_number(t.number)
            if existing is None:
                nt = ProjectTool.from_dict(copy.deepcopy(t.to_dict()))
                nt.id = new_id("tool")
                dst.tools.append(nt)
                tmap[t.id] = nt.id
                report["tools_added"].append(t.number)
            elif _same_tool(existing, t):
                tmap[t.id] = existing.id
                report["tools_reused"].append(t.number)
            else:
                tmap[t.id] = existing.id
                report["conflicts"].append(
                    f"T{t.number} differs from the tool already in this job; operations use the existing T{t.number}. "
                    "Choose another number by editing the operation if that is wrong.")
    for o in ops:
        no = Operation.from_dict(copy.deepcopy(o.to_dict()))
        no.id = new_id("op")
        no.feature_ids = [fmap.get(x, x) for x in o.feature_ids]
        no.tool_id = tmap.get(o.tool_id, o.tool_id) if include_tools else None
        dst.operations.append(no)
        report["operations"] += 1
    return report
