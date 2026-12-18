"""Profile extent workflow (UX review 5.2 §3 B "Profile extent", Q7, Q8, Q10;
rev 5 workstream R7). Stdlib only.

R2 stores the extent on the profile operation (``params["extent"]`` and
``params["finish"]["extent"]``, vertex references) and slices it with
``geometry.profile.slice_extent``. This module adds what the editor needs:

* ``set_extent`` stores persistent vertex ids (never row numbers), giving
  the feature's vertices ids first when they have none;
* ``resolve`` reports the resolved interval or why it needs review (a
  removed endpoint, a reversed range), never falling back to the whole wire;
* ``continue_range`` / ``continue_profile`` (Q10): the next linked range on
  the same profile, from the preceding range's end vertex to the last vertex,
  face off, shared break owned by the following range;
* ``break_claims`` (Q8): which enabled finish stages cut each corner break at
  a range boundary, so a break claimed twice or by nobody is reported
  instead of double cut or dropped;
* ``set_break_owner``: the one explicit ownership change at a shared vertex.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .document import Operation, new_id

WHOLE = {"start": None, "end": None}


def _profile_type():
    from .profile_op import PROFILE_TYPE
    return PROFILE_TYPE


def _vd(job, op):
    from ..geometry.features import feature_vertices
    f = job.feature(op.feature_ids[0]) if op.feature_ids else None
    return f, (feature_vertices(f) if f is not None else None)


@dataclass
class Resolved:
    feature_id: Optional[str]
    n: int                                   # vertex count (0 = not a vertex feature)
    start: Optional[int] = None              # profile extent, indices
    end: Optional[int] = None
    finish_start: Optional[int] = None
    finish_end: Optional[int] = None
    whole: bool = True
    finish_same: bool = True
    problems: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _ref_index(vd, ref, default, what) -> Tuple[Optional[int], Optional[str]]:
    from ..geometry.profile import resolve_vertex
    try:
        i = resolve_vertex(vd, ref)
    except ValueError:
        return None, (f"The {what} vertex no longer exists in the profile (it was removed or moved to "
                      "another chain). Choose a new endpoint; the range is not widened to the whole profile.")
    return (default if i is None else i), None


def resolve(op: Operation, job) -> Resolved:
    """Indices of the profile and finish extents of a profile operation."""
    from .profile_op import normalized
    prm = normalized(op)
    f, vd = _vd(job, op)
    if f is None or vd is None:
        return Resolved(f.id if f is not None else None, 0)
    n = len(vd)
    res = Resolved(f.id, n)
    ext = prm.get("extent") or WHOLE
    a, pa = _ref_index(vd, ext.get("start"), 0, "start")
    b, pb = _ref_index(vd, ext.get("end"), n - 1, "end")
    res.problems += [p for p in (pa, pb) if p]
    if a is not None and b is not None:
        if a > b:
            res.problems.append("The range runs against the drawing order (its endpoints swapped places); "
                                "review the From and To vertices.")
        elif a == b:
            res.problems.append("A single vertex has no length; choose two different vertices.")
    res.start, res.end = a, b
    res.whole = (a, b) == (0, n - 1)
    fx = (prm.get("finish") or {}).get("extent") or None
    if fx:
        fa, pfa = _ref_index(vd, fx.get("start"), a, "finish start")
        fb, pfb = _ref_index(vd, fx.get("end"), b, "finish end")
        res.problems += [p for p in (pfa, pfb) if p]
        res.finish_same = False
        if None not in (fa, fb, a, b):
            if fa >= fb:
                res.problems.append("The finish extent is empty or reversed.")
            elif fa < a or fb > b:
                res.problems.append("The finish extent must lie inside the profile extent.")
        res.finish_start, res.finish_end = fa, fb
    else:
        res.finish_start, res.finish_end = a, b
    return res


def _ensure_feature_ids(f) -> List[dict]:
    from ..geometry.vertex_edit import ensure_ids, has_ids
    verts = list(f.params.get("vertices", []))
    if f.kind == "profile" and not has_ids(verts):
        verts = ensure_ids(verts)
        f.params["vertices"] = verts
    return verts


def _ref(f, verts, i):
    """Stored reference for vertex index ``i``: its id on a profile; the
    index on a span (two fixed ends, no ids)."""
    if i is None:
        return None
    if f.kind == "profile":
        return verts[i]["id"]
    return int(i)


def set_extent(job, op_id: str, start: Optional[int], end: Optional[int], finish: bool = False) -> None:
    """Store a range by vertex index as persistent ids. ``start``/``end``
    None on both = whole profile (or, for ``finish``, same as profile)."""
    op = job.operation(op_id)
    f = job.feature(op.feature_ids[0]) if op is not None and op.feature_ids else None
    if f is None:
        return
    verts = _ensure_feature_ids(f) if f.kind == "profile" else None
    from ..geometry.features import feature_vertices
    vd = feature_vertices(f)
    if finish:
        sec = op.params.setdefault("finish", {})
        sec["extent"] = None if start is None and end is None else \
            {"start": _ref(f, verts or vd, start), "end": _ref(f, verts or vd, end)}
    else:
        n = len(vd)
        whole = start in (None, 0) and end in (None, n - 1)
        op.params["extent"] = dict(WHOLE) if whole else \
            {"start": _ref(f, verts or vd, start), "end": _ref(f, verts or vd, end)}


# ---- Continue profile (Q10) --------------------------------------------------------

def continue_range(job, op_id: str) -> Tuple[Optional[Tuple[int, int]], str]:
    """``((start, end), "")`` for Continue profile, or ``(None, reason)``."""
    op = job.operation(op_id)
    if op is None or op.type != _profile_type():
        return None, "Continue profile applies to OD and ID Profile toolpaths."
    r = resolve(op, job)
    if not r.n:
        return None, "The linked geometry has no vertices."
    if not r.ok:
        return None, r.problems[0]
    if r.end >= r.n - 1:
        return None, "This range already reaches the last vertex."
    return (r.end, r.n - 1), ""


def continue_profile(job, op_id: str) -> Optional[Operation]:
    """Insert the next linked range after ``op_id``: same profile and
    settings, extent from this range's end vertex to the last vertex, no
    face, finish extent same as profile. The shared break keeps its owner
    (the following range by default). Returns the new operation."""
    rng, _why = continue_range(job, op_id)
    if rng is None:
        return None
    src = job.operation(op_id)
    f = job.feature(src.feature_ids[0])
    verts = _ensure_feature_ids(f) if f.kind == "profile" else None
    params = copy.deepcopy(src.params)
    params["face"] = dict(params.get("face") or {})
    params["face"]["enabled"] = False
    params["face"]["finish_first"] = False
    params.setdefault("finish", {})["extent"] = None
    from ..geometry.features import feature_vertices
    vd = verts or feature_vertices(f)
    params["extent"] = {"start": _ref(f, vd, rng[0]), "end": None}
    params["continues"] = src.id
    base = src.name or ("OD Profile" if params.get("side", "od") == "od" else "ID Profile")
    from ..geometry.profile import vertex_label
    op = Operation(new_id("op"), src.type, name=f"{base.split(' · from ')[0]} · from {vertex_label(rng[0])}",
                   enabled=True, tool_id=src.tool_id, feature_ids=list(src.feature_ids), params=params,
                   overrides=copy.deepcopy(src.overrides or {}))
    job.operations.insert(job.operations.index(src) + 1, op)
    return op


# ---- shared breaks (Q8) ------------------------------------------------------------

def set_break_owner(job, feature_id: str, index: int, owner: Optional[str]) -> None:
    """``owner`` "previous" gives the break at vertex ``index`` to the range
    ending there; None / "following" restores the default."""
    f = job.feature(feature_id)
    if f is None or f.kind != "profile":
        return
    verts = _ensure_feature_ids(f)
    if not 0 <= index < len(verts):
        return
    if owner == "previous":
        verts[index]["break_owner"] = "previous"
    else:
        verts[index].pop("break_owner", None)


def _claims(a: int, b: int, k: int, owner: str) -> bool:
    if a < k < b:
        return True
    if k == a:
        return owner != "previous"
    if k == b:
        return owner == "previous"
    return False


@dataclass
class BreakClaim:
    feature_id: str
    index: int
    claimed_by: List[str]          # operation ids (finish stages) that cut the break
    touching: List[str]            # operation ids whose finish range starts or ends here


def break_claims(job) -> List[BreakClaim]:
    """Corner breaks at a finish-range boundary of enabled profile
    toolpaths, with the operations whose finish stage cuts each one."""
    from ..geometry.profile import Vertex, build_chain_tagged
    out: List[BreakClaim] = []
    by_feat: Dict[str, List[Tuple[Operation, Resolved]]] = {}
    for op in job.operations:
        if not op.enabled or op.type != _profile_type() or not op.feature_ids:
            continue
        from .profile_op import normalized
        if not normalized(op)["finish"].get("enabled"):
            continue
        r = resolve(op, job)
        if not r.n or not r.ok or r.finish_start is None:
            continue
        by_feat.setdefault(r.feature_id, []).append((op, r))
    for fid, items in by_feat.items():
        f = job.feature(fid)
        if f is None or f.kind != "profile":
            continue
        vd = list(f.params.get("vertices", []))
        _br, tags = build_chain_tagged([Vertex.from_dict(v) for v in vd])
        breaks = sorted({k for kind, k in tags if kind == "break"})
        for k in breaks:
            touching = [op.id for op, r in items if k in (r.finish_start, r.finish_end)]
            if not touching:
                continue
            owner = vd[k].get("break_owner") or "following"
            claimed = [op.id for op, r in items if _claims(r.finish_start, r.finish_end, k, owner)]
            out.append(BreakClaim(fid, k, claimed, touching))
    return out


def break_findings(job) -> List[Tuple[str, str, str, str]]:
    """``(severity, code, message, op_id)`` for breaks cut twice or by nobody."""
    from ..geometry.profile import vertex_label
    out = []
    for c in break_claims(job):
        f = job.feature(c.feature_id)
        fname = (f.name or "profile") if f is not None else "profile"
        lab = vertex_label(c.index)
        names = [job.operation(o).name or "Profile" for o in c.claimed_by]
        if len(c.claimed_by) > 1:
            out.append(("warning", "BREAK_DOUBLE",
                        f"The corner break at {lab} on {fname} is finished by {' and '.join(names)}. "
                        "Give it to one range (break owner) so it is not cut twice.", c.claimed_by[0]))
        elif not c.claimed_by:
            out.append(("warning", "BREAK_UNCLAIMED",
                        f"No finishing range cuts the corner break at {lab} on {fname}: the range ending "
                        "there stops where the break begins and no range starting there finishes it. "
                        "Change the break owner or extend a range.", c.touching[0]))
    return out


# ---- split impact --------------------------------------------------------------------

def split_impact(job, feature_id: str, n: int) -> List[str]:
    """Operations whose extent names a vertex that a split before ``n``
    moves to the new profile (those ranges will need review)."""
    from ..geometry.profile import resolve_vertex
    f = job.feature(feature_id)
    if f is None:
        return []
    vd = list(f.params.get("vertices", []))
    out = []
    for op in job.operations:
        if op.type != _profile_type() or feature_id not in op.feature_ids:
            continue
        refs = [(op.params.get("extent") or {}).get(k) for k in ("start", "end")]
        fx = (op.params.get("finish") or {}).get("extent") or {}
        refs += [fx.get("start"), fx.get("end")]
        hit = False
        for ref in refs:
            if ref is None:
                continue
            try:
                i = resolve_vertex(vd, ref)
            except ValueError:
                continue
            if i is not None and i >= n:
                hit = True
        if hit:
            out.append(f"{op.name or 'Profile'}: its range names a vertex that moves to the new profile, "
                       "so the range will need review.")
        else:
            out.append(f"{op.name or 'Profile'} keeps cutting the first part only.")
    return out
