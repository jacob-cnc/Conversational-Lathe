"""Build analytic chains from dimensional entry (A3 geometry, Q2 quick entry).

A profile is a list of vertices in the job's design convention: axial ``z``
and *diameter* ``d`` (mm). Each vertex may carry a corner break (chamfer or
fillet) and the span to the next vertex may be an arc given by radius, sense
and branch. Breaks retain the original vertex in the record: they are applied
here, at build time, so removing a break restores the sharp corner exactly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .entities import Arc, Chain, Line, Pt, Seg, arc_from_radius, cross, dist, mul, add, sub, unit, left


@dataclass
class Vertex:
    z: float
    d: float                       # diameter, mm
    corner: Optional[dict] = None  # {"type": "chamfer", "size": s} | {"type": "fillet", "radius": r}
    arc: Optional[dict] = None     # span to next vertex: {"radius": R, "ccw": bool, "large": bool}

    @property
    def pt(self) -> Pt:
        return (self.z, self.d / 2.0)

    def to_dict(self) -> dict:
        out = {"z": self.z, "d": self.d}
        if self.corner:
            out["corner"] = dict(self.corner)
        if self.arc:
            out["arc"] = dict(self.arc)
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "Vertex":
        return cls(float(d["z"]), float(d["d"]), d.get("corner"), d.get("arc"))


@dataclass
class BuildResult:
    chain: Chain
    problems: List[str] = field(default_factory=list)
    # Problems a planner must refuse rather than skip (also in ``problems``):
    # today a corner break next to an arc (R7-Q4), which would otherwise be
    # dropped and leave the corner sharp. ``(vertex index, text)``.
    refusals: List[Tuple[int, str]] = field(default_factory=list)


def break_next_to_arc_text(vi: int) -> str:
    """R7-Q4 refusal: a chamfer or radius beside an arc span, with the remedy."""
    v = vertex_label(vi)
    return (f"The corner break at {v} meets an arc span; breaks join two straight spans only in this "
            f"build. Clear the corner at {v}, or draw the blend as an arc span of its own (To next = Arc "
            "between two vertices). Line-to-arc and arc-to-arc blends are tracked for later geometry work.")


def build_chain(vertices: List[Vertex]) -> BuildResult:
    return build_chain_tagged(vertices)[0]


def build_chain_tagged(vertices: List[Vertex]):
    """``(BuildResult, tags)``: ``tags[i]`` names the source of segment i,
    ``("span", k)`` for the span from vertex k to k + 1 (or its remainder
    after corner breaks) and ``("break", k)`` for a break at vertex k."""
    problems: List[str] = []
    refusals: List[Tuple[int, str]] = []
    if len(vertices) < 2:
        return BuildResult(Chain([]), ["profile needs at least two vertices"]), []
    segs: List[Seg] = []
    tags: List[tuple] = []
    for i, (a, b) in enumerate(zip(vertices, vertices[1:])):
        if dist(a.pt, b.pt) < 1e-9:
            problems.append(f"vertex {i + 1} repeats vertex {i}")
            continue
        if a.arc:
            try:
                segs.append(arc_from_radius(a.pt, b.pt, float(a.arc["radius"]),
                                            bool(a.arc.get("ccw", True)), bool(a.arc.get("large", False))))
            except ValueError as e:
                problems.append(f"arc after vertex {i}: {e}")
                segs.append(Line(a.pt, b.pt))
        else:
            segs.append(Line(a.pt, b.pt))
        tags.append(("span", i))
    # corner breaks on interior vertices (between the spans ending and starting there)
    out: List[Seg] = list(segs)
    for vi in range(len(vertices) - 2, 0, -1):
        corner = vertices[vi].corner
        if not corner:
            continue
        try:
            i = tags.index(("span", vi))        # segment index after the vertex
        except ValueError:
            continue
        if i == 0 or tags[i - 1] != ("span", vi - 1):
            continue
        s0, s1 = out[i - 1], out[i]
        if not (isinstance(s0, Line) and isinstance(s1, Line)):
            msg = break_next_to_arc_text(vi)
            problems.append(msg)
            refusals.append((vi, msg))
            continue
        res = _break(s0, s1, corner)
        if isinstance(res, str):
            problems.append(f"vertex {vi}: {res}")
            continue
        out[i - 1:i + 1] = res
        tags[i - 1:i + 1] = [("span", vi - 1)] + [("break", vi)] * (len(res) - 2) + [("span", vi)]
    return BuildResult(Chain(out), problems, refusals), tags


VERTEX_LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def vertex_label(i: int) -> str:
    """Display identity of vertex ``i``: A..Z, then AA, AB ..."""
    if i < len(VERTEX_LABELS):
        return VERTEX_LABELS[i]
    return vertex_label(i // len(VERTEX_LABELS) - 1) + VERTEX_LABELS[i % len(VERTEX_LABELS)]


def resolve_vertex(vertex_dicts: list, ref) -> Optional[int]:
    """Index of the vertex named by ``ref``: an int index, a stored vertex
    ``id`` or a display label (A, B, ...). Negative ints count from the end.
    ``None`` -> None (the caller's default end)."""
    if ref is None:
        return None
    n = len(vertex_dicts)
    if isinstance(ref, bool):
        raise ValueError(f"not a vertex reference: {ref!r}")
    if isinstance(ref, int) or (isinstance(ref, str) and ref.lstrip("-").isdigit()):
        i = int(ref)
        i = i + n if i < 0 else i
        if 0 <= i < n:
            return i
        raise ValueError(f"vertex {ref} is outside the profile (0..{n - 1})")
    for i, v in enumerate(vertex_dicts):
        if isinstance(v, dict) and v.get("id") == ref:
            return i
    for i in range(n):
        if vertex_label(i) == str(ref).upper():
            return i
    raise ValueError(f"no vertex {ref!r} in the profile")


def slice_extent(vertices: List[Vertex], start: Optional[int], end: Optional[int],
                 owners: Optional[dict] = None) -> BuildResult:
    """One continuous interval of a profile between vertex indices (Q7, Q8).

    The chain is built from the whole profile first, so breaks keep the
    geometry of the full drawing, then cut at the range ends. A corner break
    at an end vertex belongs to the following segment by default (Q8): a
    range that starts at the vertex includes it, one that ends there stops
    where the break begins. ``owners`` maps a vertex index to "previous" to
    give that break to the preceding segment instead (explicit override; a
    vertex dict's ``break_owner`` key does the same)."""
    n = len(vertices)
    a = 0 if start is None else start
    b = n - 1 if end is None else end
    if a > b:
        a, b = b, a
    if b - a < 1:
        return BuildResult(Chain([]), [f"profile extent {vertex_label(a)}-{vertex_label(b)} is empty"])
    br, tags = build_chain_tagged(vertices)
    if a == 0 and b == n - 1:
        return br
    owners = dict(owners or {})

    def owner(k):
        return owners.get(k) or "following"

    keep = []
    for seg, (kind, k) in zip(br.chain.segs, tags):
        if kind == "span":
            ok = a <= k < b
        else:   # break at vertex k
            if a < k < b:
                ok = True
            elif k == a:
                ok = owner(k) != "previous"
            elif k == b:
                ok = owner(k) == "previous"
            else:
                ok = False
        if ok:
            keep.append(seg)
    refused = [(k, m) for k, m in br.refusals if a <= k <= b]
    gone = {m for k, m in br.refusals if not a <= k <= b}
    return BuildResult(Chain(keep), [m for m in br.problems if m not in gone], refused)


def _break(s0: Line, s1: Line, corner: dict):
    v = s0.end
    u0 = unit(sub(s0.start, v))  # from vertex back along s0
    u1 = unit(sub(s1.end, v))    # from vertex along s1
    turn = cross(s0.tangent_at_end(), s1.tangent_at_start())
    if abs(turn) < 1e-9:
        return "collinear spans have no corner to break"
    kind = corner.get("type")
    if kind == "chamfer":
        size = float(corner.get("size", 0))
        if size <= 0:
            return "chamfer size must be positive"
        if size >= s0.length - 1e-9 or size >= s1.length - 1e-9:
            return "chamfer is longer than an adjacent span"
        p0 = add(v, mul(u0, size))
        p1 = add(v, mul(u1, size))
        return [Line(s0.start, p0), Line(p0, p1), Line(p1, s1.end)]
    if kind == "fillet":
        r = float(corner.get("radius", 0))
        if r <= 0:
            return "fillet radius must be positive"
        cos_t = max(-1.0, min(1.0, u0[0] * u1[0] + u0[1] * u1[1]))
        half = math.acos(cos_t) / 2.0
        tlen = r / math.tan(half)
        if tlen >= s0.length - 1e-9 or tlen >= s1.length - 1e-9:
            return "fillet does not fit the adjacent spans"
        p0 = add(v, mul(u0, tlen))
        p1 = add(v, mul(u1, tlen))
        bis = unit(add(u0, u1))
        c = add(v, mul(bis, r / math.sin(half)))
        return [Line(s0.start, p0), Arc(p0, p1, c, turn > 0), Line(p1, s1.end)]
    return f"unknown corner type {kind!r}"


def journal(d_finish: float, z_start: float, z_end: float) -> List[Vertex]:
    """Q2: a journal from a finished diameter and two axial limits."""
    return [Vertex(z_start, d_finish), Vertex(z_end, d_finish)]
