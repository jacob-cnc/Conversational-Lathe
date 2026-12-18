"""Plan checks against the material section (architecture A4, A8; W2).

CONTRACT:

    check_plan(plan, job, profile, section=None) -> list[Finding]

``section`` is the material *before* the plan (the job planner's final
section has already been cut). The plan is replayed in order on a copy of it (``Section.from_setup``
when None), so every check sees the material as it is when that move runs.
Checks work on raw contacts, grouped into connected regions that are each
classified on their own (P1c); no display threshold applies here.

Finding codes:

=====================  ========  ==============================================
RAPID_INTO_MATERIAL    refuse    a rapid's nose or insert meets known material
HOLDER_COLLISION       refuse    a modelled holder meets known material
HOLDER_CONTACT         warning   the assumed (default) holder column meets material
RAPID_UNCHECKED        warning   a rapid crosses unknown space: not checked
START_IN_MATERIAL      refuse    the first position of a tool is inside material
BEYOND_REACH           refuse    an ID tool or drill goes deeper than its reach
BORE_TOO_SMALL         refuse    a bar enters a bore smaller than its min_bore
OUTSIDE_LIMITS         warning   nose centre outside the profile travel (program
                                 coordinates, work and tool offsets not known)
CROSSES_CENTRE         refuse    an OD tool's nose centre goes below the axis (warning
                                 for facing/parting cleanup beyond the nose radius)
CENTRE_CLEANUP         info      facing/parting crosses centre within the nose radius (W2-Q5)
RESIDUAL_STOCK         info      material left above the operation's leave
DETACHED_BODY          warning   a body came loose without a separation event
PART_SEPARATED         info      separation event; the piece is no longer tracked
HOLDER_NOT_MODELED     info      coverage: the tool has no holder geometry
NO_STOCK               info      coverage: no stock declared, nothing is checked
ENTRY_SHORT            refuse    feed approach before contact below the requested value
ENTRY_BELOW_MINIMUM    refuse    rapid entry inside the .010" minimum; no override helps
APPROACH_UNVERIFIED    warning   the entry meets unknown space before the requested approach
=====================  ========  ==============================================
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from ..tools.kinds import effective
from ..geometry.part import target_columns
from ..material.cutter import cutter_for
from ..material.section import CellState, Section, contact_regions
from ..plan import entry as _entry
from ..plan.moves import MoveKind
from .findings import Finding, Severity

TOL = 1e-6
# UX-B1: validation tolerance for cuts into the finished part. Independent of
# the viewer's display tolerance (geometry/part.py OVERCUT_TOL). It covers the
# target's chord sag (0.02 mm polyline) plus numerical noise.
OVERCUT_CHECK_TOL = 0.025
MANUAL_OPS = ("quick_moves", "event")
RESIDUAL_TOL = 0.02   # mm above leave before a residual is reported


class _Collector:
    def __init__(self):
        self.items: Dict[Tuple[str, Optional[str]], Finding] = {}
        self.log: Optional[list] = None      # records add() calls for the check cache

    def add(self, code, sev, msg, op_id=None, move_id=None, loc=None, actions=None, inputs=None,
            feature_id=None, key=None):
        if self.log is not None:
            self.log.append(((code, sev, msg), dict(op_id=op_id, move_id=move_id, loc=loc,
                                                    actions=list(actions or []),
                                                    inputs=dict(inputs or {}),
                                                    feature_id=feature_id, key=key)))
        k = (code, key or op_id)
        f = self.items.get(k)
        if f is None:
            f = Finding(code, sev, msg, op_id=op_id, feature_id=feature_id,
                        location=_r(loc), actions=list(actions or []), inputs=dict(inputs or {}))
            f.inputs.setdefault("count", 0)
            self.items[k] = f
        f.inputs["count"] += 1
        if move_id and move_id not in f.move_ids:
            f.move_ids.append(move_id)
        return f

    def list(self) -> List[Finding]:
        out = list(self.items.values())
        for f in out:
            n = f.inputs.get("count", 1)
            if n > 1:
                f.message += f" ({n} places)"
        return out


def _r(loc):
    if loc is None:
        return None
    return (round(loc[0], 4), round(loc[1], 4))


def x_limits_radius(profile) -> Tuple[float, float]:
    """Radial travel limits. ``MachineProfile.x_limits_mm`` is read as the X
    joint range, which LinuxCNC keeps in radius even under G7 (open question
    W2-Q1 in agent-sync)."""
    return tuple(profile.x_limits_r_mm)


def check_plan(plan, job, profile, section: Optional[Section] = None,
               cache: Optional["CheckCache"] = None) -> List[Finding]:
    """``cache`` (optional, W1-Q2): a :class:`CheckCache` kept across
    revisions. Results are identical with or without it."""
    sec = (section or Section.from_setup(job)).copy()
    col = _Collector()
    has_stock = any(s is CellState.MATERIAL for c in sec.cols for _, _, s in c)
    if not has_stock:
        col.add("NO_STOCK", Severity.INFO,
                "No stock or blank is declared, so rapids and reach are not checked against material",
                actions=["Declare stock diameter", "Declare a blank"])
    z_face = sec.z_front()
    x_lo, x_hi = x_limits_radius(profile)
    z_lo, z_hi = profile.z_limits_mm

    pos = None
    cur_tool = None
    cur_op = None
    seen_tools = set()
    separated_in_op = False

    def finish_op(op_id):
        if op_id is None:
            return
        op = job.operation(op_id)
        if op is not None:
            _residuals(sec, job, op, col)
        if not separated_in_op:
            for b in sec.bodies():
                if b.status == "detached":
                    col.add("DETACHED_BODY", Severity.WARNING,
                            f"A piece {b.z1 - b.z0:.2f} mm long came loose without a separation event",
                            op_id=op_id, loc=((b.z0 + b.z1) / 2, b.r_max),
                            actions=["Add a separation pause", "Leave a web (d_stop)"])
        sec.separate_detached()

    overcut = _OvercutCheck(job, sec)
    base = cache.base_key(job, profile, z_face) if cache is not None else None
    for seg_op, s0, s1 in _segments(plan.moves):
        # W1-Q2 cache: an operation whose incoming check state and own inputs
        # are unchanged reuses its findings and outgoing state.
        key = None
        if cache is not None:
            key = cache.key(base, sec, pos, cur_tool, seen_tools, plan.moves[s0:s1], job, seg_op)
            hit = cache.get(key)
            if hit is not None:
                sec, pos, tid, seen, adds = hit
                cur_tool = effective(job.tool(tid)) if tid else None
                seen_tools = set(seen)
                for args, kw in adds:
                    col.add(*args, **kw)
                cur_op = seg_op
                continue
            col.log = []
        cur_op = seg_op
        separated_in_op = False
        op = job.operation(seg_op) if seg_op else None
        if op is not None and op.tool_id:
            t = effective(job.tool(op.tool_id))
            if t is not None:
                cur_tool = t
        entry_req = None
        if _entry.covered_op(job, seg_op) is not None:
            entry_req = _entry.resolve(_entry.covered_op(job, seg_op), profile).feed_approach_mm
        for idx in range(s0, s1):
            m = plan.moves[idx]
            if m.kind is MoveKind.EVENT:
                ev = m.event or {}
                if ev.get("type") in ("tool_change", "first_tool"):
                    n = ev.get("tool", ev.get("number"))
                    t = job.tool_by_number(int(n)) if n is not None else None
                    if t is not None:
                        cur_tool = t
                elif ev.get("type") == "separation":
                    separated_in_op = True
                    for b in sec.separate_detached():
                        col.add("PART_SEPARATED", Severity.INFO,
                                "Part separates here; the section stops tracking the loose piece",
                                op_id=m.op_id, move_id=m.move_id, loc=((b.z0 + b.z1) / 2, b.r_max))
                continue
            if m.end is None:
                continue
            tool = cur_tool
            if tool is not None and tool.id not in seen_tools:
                seen_tools.add(tool.id)
                if not cutter_for(tool).holder_modeled:
                    col.add("HOLDER_NOT_MODELED", Severity.INFO,
                            f"T{tool.number} has no holder geometry: an assumed column above the insert is checked",
                            inputs={"tool": tool.number}, key=f"T{tool.number}",
                            actions=["Add holder extents to the tool"])
            internal = bool(tool and tool.internal)
            drill = bool(tool and tool.kind == "drill")
            nr = (tool.nose_radius if tool else 0.0) or 0.0
            z, r = m.end

            # ---- travel limits and centre --------------------------------
            if not (x_lo - TOL <= r <= x_hi + TOL and z_lo - TOL <= z <= z_hi + TOL):
                col.add("OUTSIDE_LIMITS", Severity.WARNING,
                        "Move goes outside the machine profile travel in program coordinates; the work "
                        "offset is not known to CAM, so actual travel is uncertain",
                        op_id=m.op_id, move_id=m.move_id, loc=(z, r),
                        inputs={"x_limits_r": [x_lo, x_hi], "z_limits": [z_lo, z_hi]},
                        actions=["Check work offset", "Edit the operation"])
            if tool is not None and not internal and not drill and r < -TOL:
                # W2-Q5: judge the edge and the operation, not the sign alone
                m_op = job.operation(m.op_id) if m.op_id else None
                op_type = m_op.type if m_op is not None else None
                radial = pos is not None and abs(pos[0] - z) < 1e-6
                cleanup = op_type in ("face", "part") and radial and m.kind is MoveKind.FEED
                if cleanup and -r <= nr + TOL:
                    col.add("CENTRE_CLEANUP", Severity.INFO,
                            f"{op_type.capitalize()} cleanup crosses centre by {-r:.3f} mm at the nose centre "
                            "(within the nose radius)",
                            op_id=m.op_id, move_id=m.move_id, loc=(z, r), key=f"{m.op_id}:centre")
                elif cleanup:
                    col.add("CROSSES_CENTRE", Severity.WARNING,
                            f"T{tool.number} nose centre goes {-r:.3f} mm below centre, more than its nose "
                            f"radius: the far side of the edge would cut",
                            op_id=m.op_id, move_id=m.move_id, loc=(z, r),
                            actions=["Stop at centre", "Reduce overtravel"])
                else:
                    col.add("CROSSES_CENTRE", Severity.REFUSE,
                            f"T{tool.number} nose centre goes {-r:.3f} mm below centre: an OD tool would cut "
                            "with the wrong side of the edge",
                            op_id=m.op_id, move_id=m.move_id, loc=(z, r),
                            actions=["Stop at centre", "Use a tool set up for the far side"])

            # ---- reach and bore entry --------------------------------------
            if tool is not None and (internal or drill) and z_face is not None:
                depth = z_face - (z if drill else z - nr)
                if tool.reach and depth > tool.reach + TOL:
                    col.add("BEYOND_REACH", Severity.REFUSE,
                            f"T{tool.number} reaches {depth:.2f} mm past the face; its reach is {tool.reach:.2f} mm",
                            op_id=m.op_id, move_id=m.move_id, loc=(z, r),
                            inputs={"reach": tool.reach},
                            actions=["Use a longer tool", "Shorten the operation", "Edit tool reach"])
                if internal and tool.min_bore and z < z_face:
                    bore = sec.radial_extent(z, "id")
                    if bore is not None and 2 * bore < tool.min_bore - TOL:
                        col.add("BORE_TOO_SMALL", Severity.REFUSE,
                                f"T{tool.number} needs a Ø{tool.min_bore:.2f} mm bore; the bore here is Ø{2 * bore:.2f}",
                                op_id=m.op_id, move_id=m.move_id, loc=(z, bore),
                                inputs={"min_bore": tool.min_bore},
                                actions=["Drill or bore a larger pilot first", "Use a smaller bar"])

            # ---- sweep ------------------------------------------------------
            if pos is None:
                if sec.state(z, r) is CellState.MATERIAL:
                    col.add("START_IN_MATERIAL", Severity.REFUSE,
                            "The tool's first position is inside material",
                            op_id=m.op_id, move_id=m.move_id, loc=(z, r))
                pos = m.end
                continue
            sweep_moves = m.expand if (m.kind is MoveKind.CYCLE and m.expand) else [m]
            if m.kind is MoveKind.CYCLE and not m.expand:
                pos = m.end
                continue
            contacts = sec.apply(sweep_moves, tool, start=pos)
            if m.kind is not MoveKind.RAPID:
                overcut.collect(contacts, m)
            for reg in contact_regions(contacts, sec.dz):
                mid = reg.move_id or m.move_id
                rapid = reg.kind == MoveKind.RAPID.value
                if reg.state == CellState.MATERIAL.value:
                    if reg.component == "holder":
                        if reg.assumed:
                            col.add("HOLDER_CONTACT", Severity.WARNING,
                                    "The assumed holder column above the insert meets material",
                                    op_id=m.op_id, move_id=mid, loc=reg.location,
                                    inputs={"max_depth": round(reg.max_depth, 4)},
                                    actions=["Add holder extents to the tool", "Reduce depth of cut"])
                        else:
                            col.add("HOLDER_COLLISION", Severity.REFUSE,
                                    "The holder meets material",
                                    op_id=m.op_id, move_id=mid, loc=reg.location,
                                    inputs={"max_depth": round(reg.max_depth, 4)},
                                    actions=["Edit the operation", "Use another holder"])
                    elif rapid:
                        col.add("RAPID_INTO_MATERIAL", Severity.REFUSE,
                                f"Rapid meets material {reg.max_depth:.4f} mm deep",
                                op_id=m.op_id, move_id=mid, loc=reg.location,
                                inputs={"max_depth": round(reg.max_depth, 4)},
                                actions=["Edit the link moves", "Increase clearance"])
                elif rapid and reg.component != "holder":
                    col.add("RAPID_UNCHECKED", Severity.WARNING,
                            "Rapid crosses space with unknown material: unchecked",
                            op_id=m.op_id, move_id=mid, loc=reg.location,
                            actions=["Declare stock", "Declare a blank"])
            # ---- feed approach before contact (R3) ---------------------------
            if (entry_req is not None and tool is not None and m.kind is MoveKind.RAPID
                    and _entry.is_transition(plan.moves, idx)):
                j = _entry.next_motion(plan.moves, idx)
                if plan.moves[j].op_id == m.op_id:
                    e = _entry.measure_entry(sec, tool, plan.moves, idx, entry_req, m.op_id)
                    _o = _entry.covered_op(job, m.op_id)
                    _entry.entry_findings(e, col.add, op_name=(_o.name or _o.type) if _o is not None else "")
            pos = m.end
        overcut.report(op, col)
        finish_op(cur_op)
        if cache is not None:
            cache.put(key, sec, pos, cur_tool, seen_tools, col.log)
            col.log = None
    _control_comp(plan, job, profile, col)
    return col.list()


class _OvercutCheck:
    """UX-B1: cuts into the finished part. Reads the same target as the viewer
    (geometry/part.py target_columns) and the raw material contacts of the
    cutting components, so the evidence is the removal the viewer draws.

    A contact interval that overlaps the target (shrunk by
    OVERCUT_CHECK_TOL radially, and by one column at walls) is a cut into the
    part. Per connected region: ``PART_OVERCUT`` (refuse) when the operation
    is automatic, every contributing component is a tool fact and the target
    there is exact; otherwise ``PART_OVERCUT_SUSPECTED`` (warning)."""

    def __init__(self, job, sec):
        self.tc = target_columns(job, sec.z_min, sec.dz, sec.n)
        self.on = self.tc.known()
        self.z_min, self.dz, self.n = sec.z_min, sec.dz, sec.n
        self.hits: List[tuple] = []

    def _core(self, i):
        """Conservative target core of column i: (lo, hi, approximate) or None."""
        tc = self.tc
        js = [j for j in (i - 1, i, i + 1) if 0 <= j < self.n]
        if any(tc.outer[j] is None for j in js):
            return None
        hi = min(tc.check_outer(j) for j in js) - OVERCUT_CHECK_TOL
        inner = [tc.inner[j] for j in js]
        if any(v is not None for v in inner):
            if any(v is None for v in inner):
                return None                     # ID wall changes here: skip the column
            lo = max(inner) + OVERCUT_CHECK_TOL
        else:
            lo = 0.0
        approx = any(tc.approx_outer[j] or tc.approx_inner[j] or tc.root_outer[j] is not None for j in js)
        return (lo, hi, approx) if hi > lo else None

    def _axial(self, i: int, r: float, reach: int = 400) -> float:
        """Axial distance from column i to the nearest column whose target does
        not contain radius r (the part boundary at that height)."""
        tc = self.tc
        for d in range(1, reach):
            for j in (i - d, i + d):
                if 0 <= j < self.n and (tc.outer[j] is None or tc.check_outer(j) <= r
                                        or (tc.inner[j] is not None and tc.inner[j] >= r)):
                    return (d - 0.5) * self.dz
        return reach * self.dz

    def collect(self, contacts, m) -> None:
        if not self.on:
            return
        for c in contacts:
            if c.state != CellState.MATERIAL.value or c.component == "holder":
                continue
            i = int(math.floor((c.z - self.z_min) / self.dz))
            if not 0 <= i < self.n:
                continue
            core = self._core(i)
            if core is None:
                continue
            lo, hi = max(c.r0, core[0]), min(c.r1, core[1])
            if hi > lo:
                self.hits.append((i, lo, hi, c.component, bool(c.assumed), core[2],
                                  c.move_id or m.move_id))

    def report(self, op, col) -> None:
        hits, self.hits = self.hits, []
        if not hits or op is None:
            return
        hits.sort(key=lambda h: h[0])
        regions, cur = [], [hits[0]]
        for h in hits[1:]:
            if h[0] - cur[-1][0] <= 2:
                cur.append(h)
            else:
                regions.append(cur)
                cur = [h]
        regions.append(cur)
        auto = op.type not in MANUAL_OPS
        for k, reg in enumerate(regions):
            z0 = self.z_min + reg[0][0] * self.dz
            z1 = self.z_min + (reg[-1][0] + 1) * self.dz
            comps = sorted({h[3] for h in reg})
            estimated = sorted({h[3] for h in reg if h[4]})
            approx = any(h[5] for h in reg)
            # confirmed only if a component that is a tool fact cuts in by itself
            factual = [h for h in reg if not h[4]]
            confirmed = auto and not approx and bool(factual)
            basis = factual or reg
            # per column: the deepest point cut into the part (radial
            # intrusion from the target surface) and its axial distance to the
            # nearest target boundary at that height (axial intrusion)
            deepest = {}
            for h in basis:
                if h[0] not in deepest or h[1] < deepest[h[0]][1]:
                    deepest[h[0]] = h
            best_r = max(deepest.values(), key=lambda h: self.tc.check_outer(h[0]) - h[1])
            rad = self.tc.check_outer(best_r[0]) - best_r[1]
            ax, best_a = 0.0, best_r
            for i, h in deepest.items():
                d = self._axial(i, h[1])
                if d > ax:
                    ax, best_a = d, h
            area = sum(h[2] - h[1] for h in reg) * self.dz
            deep = best_r
            zc = self.z_min + (deep[0] + 0.5) * self.dz
            why = []
            if estimated and not factual:
                why.append("estimated " + ", ".join(c.replace("_", " ") for c in estimated))
            if approx:
                why.append("nominal target")
            if not auto:
                why.append("operator-defined moves")
            inputs = {"max_radial_mm": round(rad, 4),
                      "max_axial_mm": round(ax, 4),
                      "axial_at": [round(self.z_min + (best_a[0] + 0.5) * self.dz, 4), round(best_a[1], 4)],
                      "axial_span_mm": round(z1 - z0, 4),
                      "z_range": [round(z0, 4), round(z1, 4)],
                      "area_mm2": round(area, 3),
                      "components": comps,
                      "estimated_components": estimated,
                      "confidence": "confirmed" if confirmed else "suspected"}
            where = (f"Z{z0:.3f} to Z{z1:.3f}, up to {rad:.3f} mm radially and {ax:.3f} mm axially, "
                     f"by the {deep[3].replace('_', ' ')}")
            if confirmed:
                col.add("PART_OVERCUT", Severity.REFUSE,
                        f"The tool cuts into the finished part at {where}",
                        op_id=op.id, move_id=deep[6], loc=(zc, deep[2]), inputs=inputs,
                        key=f"{op.id}:overcut:{k}",
                        actions=["Use a tool that can reach this shape", "Split the region",
                                 "Edit the profile"])
            else:
                col.add("PART_OVERCUT_SUSPECTED", Severity.WARNING,
                        f"The tool may cut into the finished part at {where} ({'; '.join(why)})",
                        op_id=op.id, move_id=deep[6], loc=(zc, deep[2]), inputs=inputs,
                        key=f"{op.id}:overcut:{k}",
                        actions=["Enter the tool's end edge and mounting", "Use a tool that can reach this shape",
                                 "Edit the profile"])


def _segments(moves):
    """Consecutive runs of moves with the same ``op_id``: (op_id, start, end)."""
    out, a = [], 0
    for i in range(1, len(moves) + 1):
        if i == len(moves) or moves[i].op_id != moves[a].op_id:
            if a < len(moves):
                out.append((moves[a].op_id, a, i))
            a = i
    return out


def _digest(*parts) -> str:
    import hashlib
    h = hashlib.sha1()
    for p in parts:
        h.update(repr(p).encode())
        h.update(b"\x00")
    return h.hexdigest()


class CheckCache:
    """Per-operation memo for :func:`check_plan` (W1-Q2: cache unaffected
    operations). An entry is keyed by everything the operation's check reads:
    the incoming material (section digest), tool position, active tool and
    tools already reported, the operation's moves (with their move ids), its
    record and features, every tool record, the machine limits and the face
    position. A hit restores the outgoing state and replays the recorded
    findings, so results are identical to an uncached run. Thread-safe;
    keeps the most recent ``size`` entries."""

    def __init__(self, size: int = 256):
        import threading
        from collections import OrderedDict
        self.size = size
        self._d = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def base_key(job, profile, z_face) -> str:
        import json
        tools = sorted((json.dumps(effective(t).to_dict(), sort_keys=True, default=str) for t in job.tools))
        return _digest(getattr(profile, "id", None), x_limits_radius(profile), tuple(profile.z_limits_mm),
                       z_face, tools)

    @staticmethod
    def key(base, sec, pos, cur_tool, seen_tools, moves, job, op_id) -> str:
        import json
        op = job.operation(op_id) if op_id else None
        op_rec = json.dumps(op.to_dict(), sort_keys=True, default=str) if op else None
        feats = [json.dumps(job.feature(f).to_dict(), sort_keys=True, default=str)
                 for f in (op.feature_ids if op else []) if job.feature(f)]
        return _digest(base, sec.dz, sec.z_min, sec.held_z, sec.cols, pos,
                       cur_tool.id if cur_tool else None, sorted(seen_tools), moves, op_rec, feats)

    def get(self, key):
        with self._lock:
            v = self._d.get(key)
            if v is None:
                self.misses += 1
                return None
            self._d.move_to_end(key)
            self.hits += 1
        sec, pos, tid, seen, adds = v
        return sec.copy(), pos, tid, seen, adds

    def put(self, key, sec, pos, cur_tool, seen_tools, adds) -> None:
        v = (sec.copy(), pos, cur_tool.id if cur_tool else None, frozenset(seen_tools), list(adds or []))
        with self._lock:
            self._d[key] = v
            self._d.move_to_end(key)
            while len(self._d) > self.size:
                self._d.popitem(last=False)


def _control_comp(plan, job, profile, col) -> None:
    """L-W3.1: explain a Control request that cannot be compensated before
    the post sees it; never switch it to Computer silently."""
    if not any(m.comp == "control" for m in plan.moves):
        return
    try:
        from ..post.linuxcnc import control_comp_problems
    except ImportError:          # post not installed: the post check withholds NGC (G5)
        return
    tools = {o.op_id: o.tool_number for o in plan.ops}

    def tool_of(m):
        n = tools.get(m.op_id)
        return job.tool_by_number(n) if n is not None else None

    if not profile.can("control_comp"):
        col.add("COMP_UNAVAILABLE", Severity.REFUSE, "Controller compensation was requested but the "
                "machine profile has none", actions=["Use Computer compensation", "Use Automatic"])
        return
    for m, reason in control_comp_problems(plan.moves, tool_of):
        col.add("COMP_ENTRY_UNSUITABLE", Severity.REFUSE,
                f"Controller compensation cannot start here: {reason}",
                op_id=m.op_id, move_id=m.move_id, loc=_r(m.end),
                actions=["Use Computer compensation", "Lengthen or straighten the lead-in"])


# ---- residual stock ---------------------------------------------------------

def _chain_r_at(pts, z, side):
    best = None
    for (z0, r0), (z1, r1) in zip(pts, pts[1:]):
        if abs(z1 - z0) < 1e-12:
            continue
        if min(z0, z1) - 1e-9 <= z <= max(z0, z1) + 1e-9:
            r = r0 + (z - z0) / (z1 - z0) * (r1 - r0)
            if best is None or (r > best if side == "od" else r < best):
                best = r
    return best


def _residuals(sec: Section, job, op, col: _Collector) -> None:
    from ..geometry.features import feature_chain
    p = op.params or {}
    tool = effective(job.tool(op.tool_id))
    nr = (tool.nose_radius if tool else 0.0) or 0.0
    if op.type == "face":
        if "z" not in p:
            return
        leave = float(p.get("finish_leave", 0.0) or 0.0)
        r_out = float(p.get("d_outer", 0.0)) / 2
        r_in = float(p.get("d_inner", 0.0)) / 2
        worst = None
        i = sec._idx(p["z"] + leave + RESIDUAL_TOL + sec.dz)
        while i is not None and i < sec.n:
            for a, b, s in sec.cols[i]:
                if s is CellState.MATERIAL and min(b, r_out - nr) - max(a, r_in) > RESIDUAL_TOL:
                    worst = (sec.col_z(i), min(b, r_out))
            i += 1
        if worst:
            col.add("RESIDUAL_STOCK", Severity.INFO,
                    f"Material remains {worst[0] - p['z']:.3f} mm in front of the faced plane",
                    op_id=op.id, loc=worst, inputs={"leave": leave},
                    actions=["Add a pass", "Check face diameter"])
        return
    if op.type not in ("rough_turn", "finish"):
        return
    leave = float(p.get("leave_radial", p.get("leave", 0.0)) or 0.0)
    for fid in op.feature_ids:
        f = job.feature(fid)
        if f is None:
            continue
        side = p.get("side") or (f.side if f.side in ("od", "id") else "od")
        built = feature_chain(f)
        chain = getattr(built, "chain", None)
        if chain is None or not len(chain):
            continue
        pts = chain.polyline(0.01)
        vz = [s.start[0] for s in chain] + [chain.end[0]]
        zmin, zmax = min(q[0] for q in pts), max(q[0] for q in pts)
        if "z_front" in p:
            zmax = min(zmax, float(p["z_front"]))
        if "z_back" in p:
            zmin = max(zmin, float(p["z_back"]))
        worst = None
        i0, i1 = sec._idx(zmin), sec._idx(zmax)
        if i0 is None or i1 is None:
            continue
        for i in range(i0, i1 + 1):
            zc = sec.col_z(i)
            if any(abs(zc - v) <= nr + sec.dz for v in vz):
                continue   # nose-radius corner residue is expected
            target = _chain_r_at(pts, zc, side)
            if target is None:
                continue
            ext = sec.radial_extent(zc, side)
            if ext is None:
                continue
            excess = ext - target if side == "od" else target - ext
            if excess > leave + RESIDUAL_TOL and (worst is None or excess > worst[0]):
                worst = (excess, (zc, ext))
        if worst:
            col.add("RESIDUAL_STOCK", Severity.INFO,
                    f"{worst[0]:.3f} mm of stock remains where {leave:.3f} mm was asked",
                    op_id=op.id, feature_id=fid, loc=worst[1],
                    inputs={"leave": leave, "excess": round(worst[0], 4)},
                    actions=["Add a pass", "Reduce depth of cut", "Accept"])
