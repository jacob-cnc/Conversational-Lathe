"""Vertex editing helpers for the Profile Builder (UX review 5.2 §3 B, rev 5 R7).

Pure geometry on profile vertex dicts (``{"z", "d", "corner", "arc", "id",
"break_owner"}``, mm, ``d`` = diameter, front to chuck). The GUI uses these
for vertex identities, the Corner cell (Chamfer / Radius), the To next
Line / Arc selector with its candidate curves and the split preview. Nothing
here changes a record: callers build the edited list and commit it as one
undoable edit.

Conventions stated to the operator (and tested):

* Chamfer ``C s``: equal setback ``s`` along each neighbouring surface from
  the original intersection. On a right-angle shoulder that is ``s`` in Z on
  the journal and ``2 s`` in Ø on the shoulder. Not an angle-and-length
  chamfer.
* Radius ``R r``: tangent fillet of radius ``r`` (a radial size; Ø changes
  by twice the radial setback).
* The original vertex keeps its coordinates; clearing the break restores the
  sharp corner exactly.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .entities import Arc, arc_from_radius, cross, dist, sub, unit
from .profile import Vertex, build_chain_tagged, vertex_label

ID_PREFIX = "v"


# ---- identities ------------------------------------------------------------------

def ensure_ids(verts: List[dict]) -> List[dict]:
    """Copy of ``verts`` where every vertex has a unique, persistent ``id``.
    Existing ids are kept; missing or repeated ones (a pasted copy) get the
    next free ``v<n>``. Ids never follow the row number, so inserting or
    deleting rows does not move a range that names other vertices."""
    out = [dict(v) for v in verts]
    used, nums = set(), [0]
    for v in out:
        vid = v.get("id")
        if isinstance(vid, str) and vid.startswith(ID_PREFIX) and vid[len(ID_PREFIX):].isdigit():
            nums.append(int(vid[len(ID_PREFIX):]))
    nxt = max(nums) + 1
    for v in out:
        vid = v.get("id")
        if not vid or vid in used:
            v["id"] = f"{ID_PREFIX}{nxt}"
            nxt += 1
        used.add(v["id"])
    return out


def has_ids(verts: List[dict]) -> bool:
    ids = [v.get("id") for v in verts]
    return all(ids) and len(set(ids)) == len(ids)


def index_of(verts: List[dict], vid) -> Optional[int]:
    for i, v in enumerate(verts):
        if v.get("id") == vid:
            return i
    return None


# ---- corner breaks ---------------------------------------------------------------

def corner_eligible(verts: List[dict], i: int) -> Tuple[bool, str]:
    """Whether vertex ``i`` can carry a chamfer or radius, with the reason
    when it cannot. The break needs two adjoining straight spans; first and
    last rows have only one surface and none is invented."""
    n = len(verts)
    if i <= 0 or i >= n - 1:
        return False, ("The first row has no preceding surface" if i <= 0 else
                       "The last row has no following surface") + ", so it cannot carry a corner break."
    if verts[i - 1].get("arc"):
        return False, (f"The span {vertex_label(i - 1)}–{vertex_label(i)} is an arc; corner breaks "
                       "join two straight spans only in this build. Draw the blend as an arc span "
                       "of its own instead (To next = Arc between two vertices).")
    if verts[i].get("arc"):
        return False, (f"The span {vertex_label(i)}–{vertex_label(i + 1)} is an arc; corner breaks "
                       "join two straight spans only in this build. Draw the blend as an arc span "
                       "of its own instead (To next = Arc between two vertices).")
    a, b, c = (Vertex.from_dict(verts[k]).pt for k in (i - 1, i, i + 1))
    if dist(a, b) < 1e-9 or dist(b, c) < 1e-9:
        return False, "An adjoining span has no length."
    if abs(cross(unit(sub(b, a)), unit(sub(c, b)))) < 1e-9:
        return False, "The adjoining spans are collinear; there is no corner to break."
    return True, ""


def _setback(verts: List[dict], k: int, corner: Optional[dict]) -> float:
    """Distance from vertex ``k`` to where its break meets each span."""
    if not corner or k <= 0 or k >= len(verts) - 1:
        return 0.0
    a, b, c = (Vertex.from_dict(verts[j]).pt for j in (k - 1, k, k + 1))
    if corner.get("type") == "chamfer":
        return float(corner.get("size", 0) or 0)
    r = float(corner.get("radius", 0) or 0)
    u0, u1 = unit(sub(a, b)), unit(sub(c, b))
    cos_t = max(-1.0, min(1.0, u0[0] * u1[0] + u0[1] * u1[1]))
    half = math.acos(cos_t) / 2.0
    if half < 1e-9:
        return float("inf")
    return r / math.tan(half)


@dataclass
class CornerResult:
    ok: bool
    message: str = ""                       # why it failed, naming the limiting span
    limiting: Optional[Tuple[int, int]] = None
    points: Optional[Tuple[tuple, tuple]] = None   # (z, r) where the break meets each span


def check_corner(verts: List[dict], i: int, corner: Optional[dict]) -> CornerResult:
    """Validate a chamfer / radius at vertex ``i`` against the whole profile
    (neighbouring breaks included). On failure the record must keep its last
    valid shape; ``limiting`` names the adjoining span that is too short."""
    if not corner:
        return CornerResult(True)
    ok, why = corner_eligible(verts, i)
    if not ok:
        return CornerResult(False, why)
    kind = corner.get("type")
    size = corner.get("size") if kind == "chamfer" else corner.get("radius")
    try:
        size = float(size)
    except (TypeError, ValueError):
        return CornerResult(False, "Enter a size.")
    if kind not in ("chamfer", "fillet"):
        return CornerResult(False, f"Unknown corner type {kind!r}.")
    if size <= 0:
        return CornerResult(False, "The size must be greater than zero.")
    sb = _setback(verts, i, corner)
    for (j, k) in ((i - 1, i), (i, i + 1)):
        other = j if k == i else k
        length = dist(Vertex.from_dict(verts[j]).pt, Vertex.from_dict(verts[k]).pt)
        avail = length - _setback(verts, other, verts[other].get("corner"))
        if sb >= avail - 1e-9:
            what = "chamfer" if kind == "chamfer" else "radius"
            return CornerResult(False, (f"The {what} needs {sb:.3f} mm along {vertex_label(j)}–{vertex_label(k)}"
                                        f" but only {max(avail, 0):.3f} mm is available."), (j, k))
    trial = [dict(v) for v in verts]
    trial[i]["corner"] = dict(corner)
    br, tags = build_chain_tagged([Vertex.from_dict(v) for v in trial])
    mine = [p for p in br.problems if p.startswith(f"vertex {i}:") or p.startswith(f"corner break at vertex {i} ")]
    if mine:
        return CornerResult(False, mine[0])
    segs = [s for s, t in zip(br.chain.segs, tags) if t == ("break", i)]
    pts = (segs[0].start, segs[-1].end) if segs else None
    return CornerResult(True, "", None, pts)


def corner_text(corner: Optional[dict]) -> str:
    """Cell text: ``C0.5`` / ``R0.8`` (mm); blank for none."""
    if not corner:
        return ""
    if corner.get("type") == "chamfer":
        return f"C{float(corner.get('size', 0)):g}"
    return f"R{float(corner.get('radius', 0)):g}"


CHAMFER_CONVENTION = ("Chamfer: equal setback along each neighbouring surface from the original corner. "
                      "On a square shoulder C0.5 is 0.5 along Z on the journal and 1.0 in Ø on the shoulder.")
RADIUS_CONVENTION = ("Radius: tangent to both surfaces. The setback is radial, so it changes Ø by twice "
                     "its size.")


# ---- To next: profile arcs --------------------------------------------------------

@dataclass
class ArcCandidate:
    ccw: bool
    large: bool
    arc: Arc
    sweep_deg: float
    bulge: str              # "outward" / "toward the axis" / "toward the front" / "toward the chuck"

    @property
    def key(self) -> Tuple[bool, bool]:
        return (self.ccw, self.large)

    def record(self, radius: float) -> dict:
        return {"radius": float(radius), "ccw": bool(self.ccw), "large": bool(self.large)}

    def label(self) -> str:
        kind = "Long" if self.large else "Short"
        return f"{kind} {self.sweep_deg:.0f}° {'CCW' if self.ccw else 'CW'} · bulges {self.bulge}"


def _sweep(a: Arc) -> float:
    s = math.atan2(a.start[1] - a.center[1], a.start[0] - a.center[0])
    e = math.atan2(a.end[1] - a.center[1], a.end[0] - a.center[0])
    d = (e - s) if a.ccw else (s - e)
    while d <= 1e-12:
        d += 2 * math.pi
    return math.degrees(d)


def _bulge(a: Arc) -> str:
    mz, mr = (a.start[0] + a.end[0]) / 2, (a.start[1] + a.end[1]) / 2
    s = math.atan2(a.start[1] - a.center[1], a.start[0] - a.center[0])
    sw = math.radians(_sweep(a))
    m = s + (sw / 2 if a.ccw else -sw / 2)
    pz = a.center[0] + a.radius * math.cos(m)
    pr = a.center[1] + a.radius * math.sin(m)
    dz, dr = pz - mz, pr - mr
    if abs(dr) >= abs(dz):
        return "outward" if dr > 0 else "toward the axis"
    return "toward the front" if dz > 0 else "toward the chuck"


def arc_candidates(verts: List[dict], i: int, radius: float, include_long: bool = False) -> List[ArcCandidate]:
    """The curves of radius ``radius`` from vertex ``i`` to ``i + 1``: the two
    short sweeps first, the long sweeps on demand. At a semicircle the long
    and short branches coincide and only one of each sense is offered."""
    if i < 0 or i >= len(verts) - 1:
        return []
    p0, p1 = Vertex.from_dict(verts[i]).pt, Vertex.from_dict(verts[i + 1]).pt
    chord = dist(p0, p1)
    out: List[ArcCandidate] = []
    if chord < 1e-9 or radius < chord / 2 - 1e-9:
        return out
    semicircle = abs(radius - chord / 2) < 1e-6
    for large in ((False,) if semicircle or not include_long else (False, True)):
        for ccw in (True, False):
            a = arc_from_radius(p0, p1, radius, ccw, large)
            out.append(ArcCandidate(ccw, large, a, _sweep(a), _bulge(a)))
    return out


def arc_problem(verts: List[dict], i: int, radius) -> str:
    """Why an arc of ``radius`` cannot join vertex i to i + 1 ('' if it can)."""
    if i < 0 or i >= len(verts) - 1:
        return "The last row has no next vertex."
    try:
        radius = float(radius)
    except (TypeError, ValueError):
        return "Enter a radius."
    if radius <= 0:
        return "The radius must be greater than zero."
    p0, p1 = Vertex.from_dict(verts[i]).pt, Vertex.from_dict(verts[i + 1]).pt
    chord = dist(p0, p1)
    if radius < chord / 2 - 1e-9:
        return (f"The radius must be at least half the distance between {vertex_label(i)} and "
                f"{vertex_label(i + 1)} ({chord / 2:.3f} mm).")
    return ""


def to_next_text(v: dict, last: bool) -> str:
    """Table text for the To next column."""
    if last:
        return "—"
    a = v.get("arc")
    if not a:
        return "Line"
    sense = "CCW" if a.get("ccw", True) else "CW"
    return f"Arc R{float(a.get('radius', 0)):g} {sense}" + (" long" if a.get("large") else "")


# ---- split preview (§3 B "Mind the split") ---------------------------------------

@dataclass
class SplitPreview:
    lost_span: Tuple[int, int]               # vertex indices of the span no longer authored
    lost_arc: bool
    lost_breaks: List[int]                   # vertices whose corner break stops resolving
    moved: List[int]                         # vertex indices that move to the new profile

    def lines(self) -> List[str]:
        a, b = self.lost_span
        out = [f"The span {vertex_label(a)}–{vertex_label(b)}"
               + (" (an arc)" if self.lost_arc else "") + " is no longer part of either profile."]
        for k in self.lost_breaks:
            out.append(f"The corner break at {vertex_label(k)} becomes an endpoint and no longer resolves.")
        return out


def split_preview(verts: List[dict], n: int) -> Optional[SplitPreview]:
    """What a split before vertex ``n`` loses: the span n-1 -> n and the
    breaks at both ends of it (they become chain endpoints)."""
    if not 0 < n < len(verts):
        return None
    lost = [k for k in (n - 1, n) if verts[k].get("corner") and 0 < k < len(verts) - 1]
    return SplitPreview((n - 1, n), bool(verts[n - 1].get("arc")), lost, list(range(n, len(verts))))


def with_corner(verts: List[dict], i: int, corner: Optional[dict]) -> List[dict]:
    out = copy.deepcopy(verts)
    if corner:
        out[i]["corner"] = dict(corner)
    else:
        out[i].pop("corner", None)
        out[i].pop("break_owner", None)
    return out


def with_arc(verts: List[dict], i: int, arc: Optional[dict]) -> List[dict]:
    out = copy.deepcopy(verts)
    if arc:
        out[i]["arc"] = dict(arc)
    else:
        out[i].pop("arc", None)
    return out
