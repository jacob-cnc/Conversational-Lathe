"""Shared entry approach and entry checks (UX review 5.2, workstream R3).

One calculation for every generated rapid-to-feed entry of Face, OD/ID
roughing (Standard and Contour), finishing, grooving and parting:

* **Settings.** The machine profile supplies ``defaults["approach"]``:
  X positioning clearance (radial), Z positioning clearance and the feed
  approach. An operation may override any of them in
  ``op.params["approach"]``; overrides are stored separately from the
  inherited values, in mm, and the radial value is a radius (never halved
  from a diameter). The feed approach may never be below
  :data:`FEED_APPROACH_MIN_MM` (.010", .254 mm), overrides included.
* **Contact prediction.** :func:`first_contact` sweeps the oriented cutting
  geometry (nose, insert body, end edge; never the holder, which is a
  collision check of its own) along the incoming path against the incoming
  material section and returns the earliest touch of known material or of
  unknown space.
* **Transition placement.** :func:`enforce` walks an operation's assembled
  moves (its transfer included) with the material as it is when each move
  runs. Where a rapid is followed by a cutting feed it measures the air under
  feed before contact. A short entry is extended *backward along the rapid
  that brought the tool there* (the clear route), never by shortening the
  cushion; a long one on a straight feed is tightened so the transition sits
  at the requested distance. Target geometry, allowances and cut order are
  never touched: only where G0 becomes G1 changes.
* **Checks.** :func:`measure_entry` is what ``validation.checks.check_plan``
  calls on the assembled plan, and :func:`check_posted` repeats it on the
  replayed, rounded posted program (Q, units and controller-compensation
  leads included).

Conservative bound (N6, contracts.md#computational-accuracy). Every stored
material boundary is within ``sec.error_bound()`` of the exact swept
geometry, normal to the boundary, and the entry path's arcs are sampled
within ``chord_tol``. :func:`uncertainty` is that sum (0.8 um by default).
Because the bound is normal to the material, the earliest possible true
contact is the first touch of the cutting geometry grown by the uncertainty
(:func:`inflate`); on a grazing approach that lies much further back along
the path than ``measured - uncertainty``. Planning places the transition
``requested + ROUND_PAD`` before that conservative contact (``requested +
uncertainty + ROUND_PAD`` before the measured one on a square approach);
checks report its distance as the available air, so neither a display
rounding nor a shallow approach angle decides the result.

Unknown material is never proof of air: an entry whose first touch is
unknown space is reported as *Approach unverified*, a warning distinct from
known-material refusals.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

Pt = Tuple[float, float]

IN = 25.4
FEED_APPROACH_MIN_MM = 0.254          # .010" (Jacob, codex-lathe.md rev 5); .253 is rejected
DEFAULT_APPROACH = {
    "x_position_mm": 1.27,            # .050" radial (.100" on diameter)
    "z_position_mm": 1.27,            # .050"
    "feed_approach_mm": 0.635,        # .025" requested travel under feed before contact
}
KEYS = tuple(DEFAULT_APPROACH)
# Operation types whose generated entries follow this module. Drill pecks,
# native cycles, threads, Quick Moves, events and custom blocks keep their
# own rules (review 5.2 "Scope").
COVERED = frozenset({"face", "rough_turn", "rough_contour", "finish", "groove", "part"})
PROFILE_PARENT = "profile"            # an OD/ID Profile's stages are face / rough_turn / finish
ROUND_PAD = 0.003                     # mm: worst posted rounding (inch 4 places, X on diameter)
CONTACT_EPS = 1e-4                    # mm: a graze shallower than this is not a touch
SEARCH_MM = 5.0                       # how far past the requested approach contact is looked for
LIMIT_TOL = 1e-9


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------

def covered_op(job, op_id):
    """The saved operation whose Approach settings govern ``op_id`` (a
    profile stage ID resolves to its parent), or None when the move's
    operation keeps its own entry rules."""
    if not op_id:
        return None
    op = job.operation(op_id)
    if op is None or op.type not in COVERED | {PROFILE_PARENT}:
        return None
    return op


@dataclass
class ApproachSettings:
    x_position_mm: float
    z_position_mm: float
    feed_approach_mm: float
    overridden: Dict[str, float] = field(default_factory=dict)   # key -> operation value
    machine: Dict[str, float] = field(default_factory=dict)      # inherited values
    problems: List[str] = field(default_factory=list)

    @property
    def x_position_diameter_mm(self) -> float:
        return 2.0 * self.x_position_mm


def machine_approach(profile) -> Dict[str, float]:
    d = (getattr(profile, "defaults", {}) or {}).get("approach") or {}
    out = dict(DEFAULT_APPROACH)
    for k in KEYS:
        if d.get(k) is not None:
            out[k] = float(d[k])
    return out


def validate(values: Dict[str, object]) -> List[str]:
    """Problems with approach values (empty when valid). Used at entry (GUI),
    generation (job planner) and import (profiles, jobs)."""
    out = []
    for k in ("x_position_mm", "z_position_mm"):
        if k not in values:
            continue
        v = _num(values[k])
        if v is None or not math.isfinite(v) or v <= 0:
            out.append(f"{_label(k)} must be a positive finite length (got {values[k]!r})")
    if "feed_approach_mm" in values:
        v = _num(values["feed_approach_mm"])
        if v is None or not math.isfinite(v):
            out.append(f"Feed approach must be a finite length (got {values['feed_approach_mm']!r})")
        elif v < FEED_APPROACH_MIN_MM - LIMIT_TOL:
            out.append(f"Feed approach {v:.4f} mm ({v / IN:.4f}\") is below the minimum "
                       f"{FEED_APPROACH_MIN_MM:.3f} mm (.010\")")
    return out


def overrides(op) -> Dict[str, object]:
    """The operation's own approach overrides, as stored (only set keys)."""
    raw = (getattr(op, "params", {}) or {}).get("approach") or {}
    return {k: raw[k] for k in KEYS if raw.get(k) is not None}


def resolve(op, profile) -> ApproachSettings:
    mach = machine_approach(profile)
    ov = overrides(op) if op is not None else {}
    # legacy per-operation clearances (before rev 5) still count as overrides
    params = (getattr(op, "params", {}) or {}) if op is not None else {}
    ovr = (getattr(op, "overrides", {}) or {}) if op is not None else {}
    for legacy, key in (("clear_radial", "x_position_mm"), ("clear_axial", "z_position_mm")):
        v = ovr.get(legacy, params.get(legacy))
        if v is not None and key not in ov:
            ov[key] = v
    problems = validate(ov) + [f"machine profile: {p}" for p in validate(mach)]
    eff = dict(mach)
    for k, v in ov.items():
        n = _num(v)
        if n is not None and math.isfinite(n) and not any(_label(k) in p for p in problems):
            eff[k] = n
    return ApproachSettings(eff["x_position_mm"], eff["z_position_mm"], eff["feed_approach_mm"],
                            overridden={k: _num(v) for k, v in ov.items()}, machine=mach,
                            problems=problems)


def set_override(op, key: str, value: Optional[float]) -> List[str]:
    """Store (or clear with ``None``) one override in mm. Returns problems;
    an invalid value is not stored."""
    if key not in KEYS:
        raise KeyError(key)
    if value is not None:
        probs = validate({key: value})
        if probs:
            return probs
    ap = dict(op.params.get("approach") or {})
    if value is None:
        ap.pop(key, None)
    else:
        ap[key] = float(value)
    if ap:
        op.params["approach"] = ap
    else:
        op.params.pop("approach", None)
    return []


def reset_to_machine(op) -> None:
    """Reset to machine defaults: drop every approach override, legacy included."""
    op.params.pop("approach", None)
    for k in ("clear_radial", "clear_axial"):
        op.params.pop(k, None)
        op.overrides.pop(k, None)


def summary(settings: ApproachSettings, units: str = "in") -> str:
    """One line for the collapsed Advanced group header."""
    if not settings.overridden:
        return "Approach: machine defaults"
    k = IN if units == "in" else 1.0
    u = '"' if units == "in" else " mm"
    nd = 4 if units == "in" else 3
    names = {"x_position_mm": "X pos", "z_position_mm": "Z pos", "feed_approach_mm": "feed approach"}
    parts = [f"{names[k_]} {v / k:.{nd}f}{u}" for k_, v in settings.overridden.items() if v is not None]
    return "Approach overridden: " + ", ".join(parts)


def _num(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _label(k: str) -> str:
    return {"x_position_mm": "X positioning clearance", "z_position_mm": "Z positioning clearance",
            "feed_approach_mm": "Feed approach"}[k]


# ---------------------------------------------------------------------------
# contact prediction
# ---------------------------------------------------------------------------

@dataclass
class Contact:
    distance: float                  # along the path from its start, mm
    point: Pt                        # nose centre at contact
    state: str                       # "material" | "unknown"
    location: Pt                     # (z, r) of the touched cell


def uncertainty(sec) -> float:
    """Worst computational error of a predicted contact, normal to the
    material (mm): the section's stored-boundary bound plus the chord sag of
    the entry path's arcs. Older sections without an error bound sample each
    column at its centre: half a column plus their chord tolerance."""
    chord = float(getattr(sec, "chord_tol", 0.005))
    if hasattr(sec, "error_bound"):
        return float(sec.error_bound()) + chord
    return 0.5 * float(sec.dz) + chord


def inflate(comps, u: float):
    """Cutting components grown by ``u`` in every direction (disks by radius;
    convex polygons by a circumscribed octagon at each vertex, at most 8 %
    of ``u`` beyond the exact offset). Their first touch is the earliest
    contact any material within ``u`` of the computed section could make."""
    from ..material.cutter import Component, hull
    if u <= 0:
        return list(comps)
    out = []
    k = u / math.cos(math.pi / 8)
    ring = [(k * math.cos(j * math.pi / 4 + math.pi / 8), k * math.sin(j * math.pi / 4 + math.pi / 8))
            for j in range(8)]
    for c in comps:
        if c.poly is None:
            out.append(Component(c.name, c.removes, radius=c.radius + u, center=c.center,
                                 assumed=c.assumed))
        else:
            pts = [(p[0] + d[0], p[1] + d[1]) for p in c.poly for d in ring]
            out.append(Component(c.name, c.removes, poly=hull(pts), assumed=c.assumed))
    return out


def conservative_contact(sec, comps, pts, limit: float, u: Optional[float] = None
                         ) -> Tuple[Optional["Contact"], Optional[float]]:
    """(measured contact, conservative distance): the nominal first touch and
    the distance at which the cutting geometry first comes within ``u`` of
    the computed material, never more than ``measured - u``."""
    u = uncertainty(sec) if u is None else u
    c = first_contact(sec, comps, pts, limit=limit)
    ci = first_contact(sec, inflate(comps, u), pts, limit=limit)
    if c is None and ci is None:
        return None, None
    d = math.inf if c is None else c.distance - u
    if ci is not None:
        d = min(d, ci.distance)
    if c is None:
        # only the grown geometry touches within the search: report its touch
        c = Contact(ci.distance + u, ci.point, ci.state, ci.location)
    return c, max(0.0, d)


def cutting_components(tool):
    from ..material.cutter import Cutter, cutter_for
    cutter = tool if isinstance(tool, Cutter) else cutter_for(tool)
    return [c for c in cutter.components if c.removes]


def path_points(start: Pt, moves, chord_tol: float = 0.005) -> List[Pt]:
    """Polyline of the nose centre from ``start`` through ``moves``."""
    from ..plan.moves import MoveKind
    pts = [tuple(start)]
    pos = tuple(start)
    for m in moves:
        if m.end is None:
            continue
        if m.kind in (MoveKind.ARC_CW, MoveKind.ARC_CCW) and m.center:
            from ..geometry.entities import Arc
            seg = Arc(pos, tuple(m.end), tuple(m.center), m.kind is MoveKind.ARC_CCW).sample(chord_tol)
            pts += [tuple(p) for p in seg[1:]]
        else:
            pts.append(tuple(m.end))
        pos = tuple(m.end)
    return pts


def _touch(sec, comps, a: Pt, b: Pt):
    """Non-air hits of the components swept a->b, from the section's exact
    overlap test (straight boundaries exact, disk arcs within its ``tol``):
    a small shift of the path moves the contact by about as much and never
    jumps across a column."""
    from ..material.cutter import SweptComponent
    from ..material.section import Contact as _C
    hits = []
    for c in comps:
        sw = SweptComponent(c, a, b)
        for k, z, lo, hi, depth, st in sec.overlaps(sw, CONTACT_EPS):
            hits.append(_C(None, "feed", z, lo, hi, depth, c.name, st.value))
    return hits


def first_contact(sec, tool_or_comps, pts: Sequence[Pt], limit: float = math.inf
                  ) -> Optional[Contact]:
    """Earliest touch of known material or unknown space by the cutting
    components moving along polyline ``pts``, within ``limit`` mm of path.
    The section is not modified."""
    comps = tool_or_comps if isinstance(tool_or_comps, list) else cutting_components(tool_or_comps)
    if not pts:
        return None
    step = max(0.25, float(sec.dz))     # swept pieces are tested whole, then bisected
    travelled = 0.0
    a0 = tuple(pts[0])
    hits = _touch(sec, comps, a0, a0)
    if hits:
        return _contact(0.0, a0, hits)
    for a, b in zip(pts, pts[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L < 1e-12:
            continue
        n = max(1, int(math.ceil(L / step)))
        for k in range(n):
            t0, t1 = k / n, (k + 1) / n
            p0 = _lerp(a, b, t0)
            p1 = _lerp(a, b, t1)
            if travelled + t0 * L > limit:
                return None
            hits = _touch(sec, comps, p0, p1)
            if not hits:
                continue
            lo, hi = t0, t1                  # first touching sub-prefix of [p0, p(t)]
            for _ in range(30):
                if (hi - lo) * L < 1e-6:
                    break
                mid = 0.5 * (lo + hi)
                if _touch(sec, comps, p0, _lerp(a, b, mid)):
                    hi = mid
                else:
                    lo = mid
            d = travelled + hi * L
            if d > limit:
                return None
            pt = _lerp(a, b, hi)
            return _contact(d, pt, _touch(sec, comps, p0, pt) or hits)
        travelled += L
    return None


def _contact(d, pt, hits) -> Contact:
    mat = [h for h in hits if h.state == "material"]
    h = (mat or hits)[0]
    return Contact(d, pt, "material" if mat else "unknown", (h.z, 0.5 * (h.r0 + h.r1)))


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _length(pts) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def _point_back(pts: Sequence[Pt], dist: float) -> Tuple[Pt, int]:
    """Point ``dist`` back from the end of polyline ``pts`` and the index of
    the segment (counted from the start) it falls on."""
    rem = dist
    for i in range(len(pts) - 1, 0, -1):
        a, b = pts[i - 1], pts[i]
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if rem <= L + 1e-12:
            t = 1.0 - (rem / L if L > 1e-12 else 0.0)
            return _lerp(a, b, t), i - 1
        rem -= L
    return tuple(pts[0]), 0


# ---------------------------------------------------------------------------
# entries in a move list
# ---------------------------------------------------------------------------

@dataclass
class Entry:
    """One generated rapid-to-feed entry: the last rapid end, the first feed
    and the predicted first contact, in nose-centre (z, r) mm."""

    op_id: Optional[str]
    move_id: Optional[str]           # the first feed
    last_rapid: Pt
    first_feed: Pt
    contact: Optional[Pt]
    contact_state: Optional[str]     # material | unknown | None (no touch within the search)
    measured: Optional[float]        # air under feed to contact, raw
    available: Optional[float]       # conservative air: <= measured - uncertainty (N6)
    requested: float
    status: str = "ok"               # ok | short | below_min | unverified
    adjusted: str = ""               # "" | extended | tightened
    extendable: Optional[float] = None   # rapid route available behind a short entry, mm

    def as_dict(self) -> dict:
        r = lambda p: None if p is None else (round(p[0], 4), round(p[1], 4))  # noqa: E731
        return {"op_id": self.op_id, "move_id": self.move_id, "last_rapid": r(self.last_rapid),
                "first_feed": r(self.first_feed), "contact": r(self.contact),
                "contact_state": self.contact_state,
                "measured": None if self.measured is None else round(self.measured, 4),
                "available": None if self.available is None else round(self.available, 4),
                "requested": round(self.requested, 4), "status": self.status, "adjusted": self.adjusted,
                "extendable": None if self.extendable is None else round(self.extendable, 4)}


def _is_cut(m) -> bool:
    from ..plan.moves import MoveKind
    return m.kind in (MoveKind.FEED, MoveKind.ARC_CW, MoveKind.ARC_CCW)


def _feed_run(moves, i) -> List:
    """Consecutive cutting moves starting at index ``i`` (events skipped)."""
    from ..plan.moves import MoveKind
    out = []
    for m in moves[i:]:
        if m.kind is MoveKind.EVENT or (m.end is None and not m.is_motion()):
            continue
        if not _is_cut(m):
            break
        out.append(m)
    return out


def next_motion(moves, i) -> Optional[int]:
    for j in range(i + 1, len(moves)):
        if moves[j].is_motion() or moves[j].kind.value == "cycle":
            return j
    return None


def is_transition(moves, i) -> bool:
    """A new generated entry: a rapid whose next motion is a cutting feed
    (line or arc), excluding chip-break peck returns (own rules)."""
    from ..plan.moves import MoveKind
    m = moves[i]
    if m.kind is not MoveKind.RAPID or m.end is None:
        return False
    j = next_motion(moves, i)
    return j is not None and _is_cut(moves[j]) and not is_peck_return(moves, i)


def is_peck_return(moves, i) -> bool:
    """Rapid straight back along the cut that just ended, followed by feed
    continuing that cut (a groove chip-break peck). Not a new entry."""
    from ..plan.moves import MoveKind
    prev = None
    for q in range(i - 1, -1, -1):
        if moves[q].is_motion() and moves[q].end is not None:
            prev = q
            break
    j = next_motion(moves, i)
    if prev is None or j is None or moves[prev].kind is not MoveKind.FEED:
        return False
    if moves[j].kind is not MoveKind.FEED or prev == 0:
        return False
    a = None
    for q in range(prev - 1, -1, -1):
        if moves[q].is_motion() and moves[q].end is not None:
            a = moves[q].end
            break
    if a is None:
        return False
    p, r, f = moves[prev].end, moves[i].end, moves[j].end
    cut = (p[0] - a[0], p[1] - a[1])
    back = (r[0] - p[0], r[1] - p[1])
    fwd = (f[0] - r[0], f[1] - r[1])
    lc, lb, lf = (math.hypot(*v) for v in (cut, back, fwd))
    if min(lc, lb, lf) < 1e-9 or lb > lc + 1e-9:
        return False
    cos_b = (cut[0] * back[0] + cut[1] * back[1]) / (lc * lb)
    cos_f = (cut[0] * fwd[0] + cut[1] * fwd[1]) / (lc * lf)
    return cos_b < -0.9999 and cos_f > 0.9999


def measure_entry(sec, tool, moves, i, requested: float, op_id=None) -> Entry:
    """Measure the entry after rapid ``moves[i]`` against ``sec`` (the
    material as it is when that rapid ends). Nothing is modified."""
    run = _feed_run(moves, next_motion(moves, i))
    start = tuple(moves[i].end)
    pts = path_points(start, run, getattr(sec, "chord_tol", 0.005))
    u = uncertainty(sec)
    comps = tool if isinstance(tool, list) else cutting_components(tool)
    c, avail = conservative_contact(sec, comps, pts, requested + u + 2 * ROUND_PAD + SEARCH_MM, u)
    first = run[0]
    e = Entry(op_id or first.op_id, first.move_id, start, tuple(first.end), None, None, None, None,
              requested)
    if c is None:
        return e
    e.contact, e.contact_state, e.measured = c.point, c.state, c.distance
    e.available = avail
    if c.state == "unknown":
        if e.available < requested - 1e-6:
            e.status = "unverified"
    elif e.available < FEED_APPROACH_MIN_MM - 1e-6:
        e.status = "below_min"
    elif e.available < requested - 1e-6:
        e.status = "short"
    return e


def enforce(moves: List, section, tool, start: Optional[Pt], settings: ApproachSettings,
            op_id=None, tighten: bool = True, in_place: bool = False) -> Tuple[List, List[Entry]]:
    """Place every rapid-to-feed transition of one operation's assembled
    moves. Returns the new move list and the entry records. ``section`` is
    the incoming material; it is copied unless ``in_place``, in which case it
    leaves holding the material after the moves (the job planner's update)."""
    from ..plan.moves import MoveKind
    if section is None:
        return moves, []
    sec = section if in_place else section.copy()
    comps = cutting_components(tool)
    u = uncertainty(sec)
    req = settings.feed_approach_mm
    target = req + u + ROUND_PAD
    moves = list(moves)
    entries: List[Entry] = []
    pos = tuple(start) if start is not None else None
    i = 0
    while i < len(moves):
        m = moves[i]
        if m.kind is MoveKind.RAPID and m.end is not None and pos is not None and is_transition(moves, i):
            j = next_motion(moves, i)
            run = _feed_run(moves, j)
            control = any(x.comp == "control" for x in run[:1]) or m.comp == "control"
            pts = path_points(tuple(m.end), run, sec.chord_tol)
            c, avail = conservative_contact(sec, comps, pts, target + SEARCH_MM, u)
            if c is not None:
                # placement works from the conservative contact (grazing-safe, N6)
                c = Contact(avail + u, c.point, c.state, c.location)
            adjusted = ""
            extendable = None
            if c is not None and not control:
                if c.distance < target - 1e-9:
                    # the tool may already overlap at the rapid end, so the true
                    # first touch lies further back: extend, re-measure, repeat
                    need = target - c.distance
                    for _ in range(6):
                        new, ni, extendable = _extend(moves, i, start_pos=pos, need=need)
                        if new is None:
                            break
                        e2 = measure_entry(sec, comps, new, ni, req, op_id)
                        if e2.status == "ok":
                            moves, i, adjusted = new, ni, "extended"
                            break
                        if e2.contact_state != "material" or e2.measured is None:
                            break
                        need += target - e2.measured + 1e-6
                    # else: the route behind is not known air (unknown space or a
                    # rapid that itself meets material); keep the plan and report
                elif tighten and c.state == "material" and c.distance > target + 1e-3:
                    # posted rounding shifts the path sideways too; on a grazing
                    # surface that moves contact more than the shift itself
                    d = min([c.distance] + [_shifted_distance(sec, comps, pts, dz_, dr_, target + SEARCH_MM)
                                            for dz_, dr_ in _SHIFTS])
                    if d > target + 1e-3:
                        moves, adjusted = _tighten(moves, i, j, d - target)
                    if adjusted:
                        pos = tuple(moves[i].end)     # the original rapid; it removes nothing
                        i += 1
            e = measure_entry(sec, comps, moves, i, req, op_id)
            e.adjusted = adjusted
            if extendable is not None:
                e.extendable = extendable
            entries.append(e)
            m = moves[i]
        if m.is_motion() or m.kind is MoveKind.CYCLE:
            cur = moves[i]
            if pos is not None and cur.end is not None:
                sweep = cur.expand if (cur.kind is MoveKind.CYCLE and cur.expand) else [cur]
                if not (cur.kind is MoveKind.CYCLE and not cur.expand):
                    sec.apply([x for x in sweep if x.is_motion()], comps_cutter(comps), start=pos)
            if cur.end is not None:
                pos = tuple(cur.end)
        i += 1
    return moves, entries


_SHIFTS = [(ROUND_PAD, 0.0), (-ROUND_PAD, 0.0), (0.0, ROUND_PAD), (0.0, -ROUND_PAD)]


def _shifted_distance(sec, comps, pts, dz, dr, limit) -> float:
    c = first_contact(sec, comps, [(p[0] + dz, p[1] + dr) for p in pts], limit=limit)
    return math.inf if c is None else c.distance


def comps_cutter(comps):  # noqa: D401
    from ..material.cutter import Cutter
    return Cutter(list(comps))


def _extend(moves, i, start_pos, need):
    """Convert the end of the rapid chain ending at ``moves[i]`` to feed,
    ``need`` mm back along the route the rapids took (their exact path).
    Returns (new moves, index of the new last rapid, chain length). When the
    chain is shorter than ``need`` nothing changes and (None, i, length) is
    returned: the cushion is never shortened and the tool is never left
    without a rapid entry silently."""
    from ..plan.moves import Move, MoveKind, Purpose
    j = next_motion(moves, i)
    feed = moves[j].feed
    chain = []
    k = i
    while k >= 0:
        mk = moves[k]
        if mk.kind is not MoveKind.RAPID or mk.end is None or mk.comp == "control":
            break
        chain.append(k)
        k -= 1
    chain.reverse()
    prev = None
    for q in range(chain[0] - 1, -1, -1):
        if moves[q].end is not None and (moves[q].is_motion() or moves[q].kind is MoveKind.CYCLE):
            prev = tuple(moves[q].end)
            break
    if prev is None:
        prev = tuple(start_pos)
    pts = [prev] + [tuple(moves[q].end) for q in chain]
    total = _length(pts)
    if total < need + 1e-6:
        return None, i, total
    split, seg = _point_back(pts, need)
    q0 = chain[seg]
    orig = moves[q0]
    new = list(moves[:q0])
    new.append(Move(MoveKind.RAPID, split, orig.purpose, op_id=orig.op_id, pass_id=orig.pass_id,
                    removes=False, comp=orig.comp, ref=orig.ref))
    new_last = len(new) - 1
    for q in chain[seg:]:
        mq = moves[q]
        new.append(Move(MoveKind.FEED, mq.end, Purpose.ENTRY, feed=feed, op_id=mq.op_id,
                        pass_id=mq.pass_id, removes=True, comp=mq.comp, ref=mq.ref))
    new += moves[chain[-1] + 1:]
    return new, new_last, total


def _tighten(moves, i, j, extra):
    """Rapid further along a straight first feed by ``extra`` mm of known air."""
    from ..plan.moves import Move, MoveKind
    f = moves[j]
    if f.kind is not MoveKind.FEED:
        return moves, ""
    a, b = tuple(moves[i].end), tuple(f.end)
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    if L <= extra + 1e-6:
        return moves, ""
    p = _lerp(a, b, extra / L)
    r = moves[i]
    rap = Move(MoveKind.RAPID, p, r.purpose, op_id=r.op_id, pass_id=f.pass_id, removes=False,
               comp=r.comp, ref=r.ref)
    return moves[:i + 1] + [rap] + moves[i + 1:], "tightened"


# ---------------------------------------------------------------------------
# findings
# ---------------------------------------------------------------------------

def entry_findings(e: Entry, add, units_note: str = "", posted: bool = False) -> None:
    """Report one measured entry through ``add(code, severity, msg, **kw)``."""
    from ..validation.findings import Severity
    if e.status == "ok":
        return
    pre = "POSTED_" if posted else ""
    where = "posted program" if posted else "plan"
    req, av = e.requested, e.available or 0.0
    txt = f"requested {req:.3f} mm ({req / IN:.4f}\"), available {av:.3f} mm ({av / IN:.4f}\")"
    inputs = {"requested_mm": round(req, 4), "available_mm": round(av, 4),
              "contact": e.contact, "last_rapid": e.last_rapid}
    if e.status == "unverified":
        add(pre + "APPROACH_UNVERIFIED", Severity.WARNING,
            f"Approach unverified ({where}): the entry meets unknown material before the requested "
            f"feed approach ({txt}). Unknown space is not proof of air.",
            op_id=e.op_id, move_id=e.move_id, loc=e.contact, inputs=inputs,
            key=f"{e.op_id}:{pre}unverified",
            actions=["Declare stock", "Declare a blank", "Edit approach"])
    elif e.status == "below_min":
        add(pre + "ENTRY_BELOW_MINIMUM", Severity.REFUSE,
            f"Rapid entry inside the .010\" minimum ({where}): {txt}. No override can authorize "
            "this rapid entry; revise the route or the stock definition for this pass.",
            op_id=e.op_id, move_id=e.move_id, loc=e.contact, inputs=inputs,
            key=f"{e.op_id}:{pre}below_min",
            actions=["Edit approach", "Edit the operation", "Declare stock"])
    else:
        add(pre + "ENTRY_SHORT", Severity.REFUSE,
            f"Feed approach too short ({where}): {txt}. The cushion is never reduced automatically; "
            "choose a different entry or set an explicit smaller override (at least .010\").",
            op_id=e.op_id, move_id=e.move_id, loc=e.contact, inputs=inputs,
            key=f"{e.op_id}:{pre}short",
            actions=["Edit approach", "Edit the operation"])


def settings_findings(op, profile) -> list:
    """APPROACH_INVALID refusals for an operation's settings (generation)."""
    from ..validation.findings import Finding, Severity
    if op is None or op.type not in COVERED:
        return []
    s = resolve(op, profile)
    return [Finding("APPROACH_INVALID", Severity.REFUSE, f"{op.name or op.type}: {p}", op_id=op.id,
                    actions=["Edit approach", "Reset to machine defaults"],
                    inputs={"approach": dict(s.overridden)})
            for p in s.problems]


# ---------------------------------------------------------------------------
# posted program
# ---------------------------------------------------------------------------

def check_posted(plan, job, profile, post_result, section=None) -> Tuple[list, List[Entry]]:
    """Re-measure every covered entry on the posted text as replayed
    (rounded coordinates, Q, units, controller-compensation leads). Returns
    (findings, entries). An entry whose compensated nose position cannot be
    reconstructed is reported as unverifiable with Computer compensation
    offered."""
    from ..material.section import Section
    from ..plan.moves import Move, MoveKind, Purpose
    from ..replay import replay
    from ..tools.kinds import effective
    from ..validation.findings import Finding, Severity

    tools = {t.number: t for t in job.tools if getattr(t, "number", None) is not None}
    rr = replay(post_result.text, profile, tools)
    by_id = {m.move_id: m for m in plan.moves if m.move_id}
    kinds = {"rapid": MoveKind.RAPID, "feed": MoveKind.FEED, "arc_cw": MoveKind.ARC_CW,
             "arc_ccw": MoveKind.ARC_CCW, "thread": MoveKind.THREAD}
    seq: List[Tuple[Move, Optional[object]]] = []     # (move in nose centre, tool)
    unverifiable: Dict[str, Move] = {}
    ops_cov = {m.op_id for m in plan.moves if covered_op(job, m.op_id) is not None}
    for rm in rr.moves:
        ids = post_result.line_map.get(rm.line, [])
        pms = [by_id[i] for i in ids if i in by_id]
        op_id = next((p.op_id for p in pms if p.op_id), None)
        tool = effective(job.tool_by_number(rm.tool)) if rm.tool is not None else None
        if rm.kind == "cycle":
            for pm in pms:
                if pm.kind is MoveKind.CYCLE:
                    seq.append((pm, tool))
            continue
        if rm.kind not in kinds or rm.end is None:
            continue
        tip = any(getattr(p, "ref", "centre") == "tip" for p in pms) and rm.comp == "off"
        nose = rm.end if tip else rm.nose_end
        unver = False
        if nose is None:
            # compensated position not reconstructable from the text: keep the
            # material history on the planned nose centre, but never measure
            # an entry from it
            pm = next((p for p in reversed(pms) if p.is_motion() and p.end), None)
            if pm is None:
                continue
            nose, unver = tuple(pm.end), True
            if op_id in ops_cov:
                unverifiable.setdefault(op_id, pm)
        center = None
        if rm.center is not None:
            if rm.comp == "off" and not tip:
                dz, dr = rm.end[0] - nose[0], rm.end[1] - nose[1]
                center = (rm.center[0] - dz, rm.center[1] - dr)
            else:
                center = rm.center
        mv = Move(kinds[rm.kind], tuple(nose), Purpose.CUT, feed=rm.feed, center=center, op_id=op_id,
                  removes=rm.kind != "rapid", comp="control" if rm.comp != "off" else "computer")
        mv.move_id = ids[-1] if ids else f"line{rm.line}"
        mv.unverified = unver
        seq.append((mv, tool))

    sec = (section or Section.from_setup(job)).copy()
    sec.check_holder = False
    moves = [m for m, _ in seq]
    found: list = []
    entries: List[Entry] = []

    def add(code, sev, msg, op_id=None, move_id=None, loc=None, actions=None, inputs=None, key=None):
        found.append(Finding(code, sev, msg, op_id=op_id, move_ids=[move_id] if move_id else [],
                             location=None if loc is None else (round(loc[0], 4), round(loc[1], 4)),
                             actions=list(actions or []), inputs=dict(inputs or {})))

    pos = None
    for i, (m, tool) in enumerate(seq):
        op = covered_op(job, m.op_id)
        if (pos is not None and op is not None and tool is not None
                and m.end is not None and is_transition(moves, i)):
            j = next_motion(moves, i)
            run = _feed_run(moves, j)
            if (moves[j].op_id == m.op_id and not getattr(m, "unverified", False)
                    and not any(getattr(x, "unverified", False) for x in run)):
                s = resolve(op, profile)
                e = measure_entry(sec, tool, moves, i, s.feed_approach_mm, m.op_id)
                entries.append(e)
                entry_findings(e, add, posted=True)
        if pos is not None and m.end is not None and tool is not None:
            sweep = m.expand if (m.kind is MoveKind.CYCLE and m.expand) else [m]
            if not (m.kind is MoveKind.CYCLE and not m.expand):
                sec.apply([x for x in sweep if x.is_motion()], tool, start=pos)
        if m.end is not None:
            pos = tuple(m.end)
    for op_id, m in unverifiable.items():
        add("ENTRY_COMP_UNVERIFIED", Severity.WARNING,
            "Controller-compensated entry cannot be reconstructed from the posted program, so its "
            "feed approach is unverified. Computer compensation makes it checkable.",
            op_id=op_id, move_id=m.move_id, actions=["Use Computer compensation", "Edit approach"])
    # one finding per (code, op)
    merged: Dict[tuple, Finding] = {}
    for f in found:
        k = (f.code, f.op_id)
        if k in merged:
            merged[k].move_ids += [x for x in f.move_ids if x not in merged[k].move_ids]
            merged[k].inputs["count"] = merged[k].inputs.get("count", 1) + 1
        else:
            merged[k] = f
    return list(merged.values()), entries
