"""What the thread form shows (rev 5.2 §3 E). Stdlib only; mm.

Two pieces, both built on the single thread resolution
(:mod:`threads.resolve`) and the vendored catalogue (:mod:`thread_data`):

* :func:`search` finds standard threads by designation, family and pitch or
  TPI, annotated with the class-limit source and whether it is verified
  (the OD thread templates' data) or provisional. :func:`apply_match` puts a
  result on a thread feature: designation, form, pitch and the class targets
  only. It never touches the blank, other features, the operations or their
  tools (Codex: "never silently import a template's entire blank or replace
  its tools").
* :func:`summary` resolves what the form shows beneath the short first
  screen: pitch, lead, crest/root Ø, approach Z, last full-depth Z, relief
  status, the final tool's tip form, start phases at the common datum, and
  the approach check with a suggested correction. Values that need a plan
  (actual entries) come from the latest plan when it is for this revision;
  otherwise they say so instead of guessing.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from . import thread_data as td
from .resolve import ResolvedThread, resolve_thread, standard
from .sync import default_approach
from ..units import MM_PER_IN

FAMILY_WORDS = {
    "UNC": ("unc", "un", "unified", "coarse", "inch"),
    "UNF": ("unf", "un", "unified", "fine", "inch"),
    "Metric Coarse": ("metric", "m", "iso", "coarse"),
    "Metric Fine": ("metric", "m", "iso", "fine"),
    "Metric Trapezoidal": ("tr", "trapezoidal", "trap", "metric"),
    "Acme": ("acme", "inch"),
    "NPT": ("npt", "pipe", "taper", "inch"),
}
PITCH_MATCH_TOL = 0.0015       # relative


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Match:
    designation: str
    family: str
    form: str
    pitch: float                     # mm
    tpi: Optional[float]             # inch families
    nominal: float                   # mm
    thread_class: str                # default class on the chosen side ("" for NPT)
    internal: bool
    verified: bool                   # class limits verified against the standard
    source: str
    entry_id: Optional[str] = None   # OD template entry carrying the limits
    score: float = 0.0

    @property
    def status(self) -> str:
        return "verified" if self.verified else "provisional"

    def label(self) -> str:
        p = f"{self.tpi:g} TPI" if self.tpi else f"P {self.pitch:g} mm"
        cls = f" {self.thread_class}" if self.thread_class else ""
        flag = "" if self.verified else " · provisional"
        return f"{self.designation}{cls} · {self.family} · {p}{flag}"


def _template_entries() -> dict:
    try:
        from ..thread_templates import catalog
    except Exception:                 # data folder missing: search still works
        return {}
    return {e.designation: e for e in catalog()}


def provenance(designation: str, internal: bool) -> Tuple[bool, str, Optional[str], str]:
    """(verified, source, template entry id, class) for a catalogued
    designation on one side. External sizes with an OD template take the
    template's class, source and verified flag. Anything else (internal
    classes, sizes without a template) uses the thread_data formulas or
    vendored tables and is labelled provisional."""
    s = standard(designation)
    if s is None:
        return False, "not in the catalogue", None, ""
    if s.type == "NPT":
        return False, "ASME B1.20.1 dimensions (thread_data); NPT is gauged, no class", None, ""
    cls = (td.classes(s.type, internal) or [""])[0]
    if not internal:
        e = _template_entries().get(designation)
        if e is not None:
            return e.verified, e.source, e.id, e.thread_class
    side = "internal" if internal else "external"
    return False, f"{side} class {cls} from thread_data (not checked against the standard's tables)", None, cls


def _query_terms(q: str):
    q = q.strip().lower().replace("×", "x")
    words = [w for w in re.split(r"[\s,;]+", q) if w]
    tpi = pitch = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*tpi\b", q)
    if m:
        tpi = float(m.group(1))
    m = re.search(r"\b(?:p|pitch)\s*=?\s*(\d+(?:\.\d+)?)\s*(?:mm)?\b", q) or \
        re.search(r"\b(\d+(?:\.\d+)?)\s*mm\b", q)
    if m:
        pitch = float(m.group(1))
    return q, words, tpi, pitch


def _norm(s: str) -> str:
    return re.sub(r"[\s\-]+", "", s.lower().replace("×", "x"))


def search(query: str, internal: bool = False, limit: int = 30) -> List[Match]:
    """Standard threads matching ``query``: a designation fragment ("1/4-20",
    "M6", "tr16"), a family word ("acme", "unf", "metric fine"), a pitch
    ("1.5 mm", "p1.5") or a TPI ("20 tpi", or a bare number that is a TPI or
    pitch of some size). Several words narrow the result. Sorted best first;
    an empty query lists nothing."""
    q, words, tpi, pitch = _query_terms(query)
    if not words:
        return []
    out: List[Match] = []
    for fam, sizes in td._catalogue().items():
        fwords = FAMILY_WORDS.get(fam, ())
        for s in sizes:
            p_mm = s.pitch * MM_PER_IN
            s_tpi = 1.0 / s.pitch if fam in ("UNC", "UNF", "Acme", "NPT") else None
            lab = _norm(s.label)
            score = 0.0
            ok = True
            for w in words:
                if w in ("tpi", "mm", "p", "pitch"):
                    continue
                wn = _norm(w)
                try:
                    v = float(w.rstrip("tpimm"))
                except ValueError:
                    v = None
                pitch_hit = v is not None and v > 0 and (
                    (s_tpi and abs(s_tpi - v) <= PITCH_MATCH_TOL * v)
                    or abs(p_mm - v) <= PITCH_MATCH_TOL * v)
                hit = 0.0
                if lab.startswith(wn):
                    hit = 4.0 if lab == wn or lab.startswith(wn + "x") else 3.0
                elif pitch_hit:
                    hit = 2.5          # a bare number is a pitch or TPI first
                elif wn in lab:
                    hit = 2.0 if v is None else 1.0
                elif w in fwords or _norm(fam).startswith(wn):
                    hit = 1.0
                if hit == 0.0:
                    ok = False
                    break
                score += hit
            if not ok:
                continue
            if tpi is not None and not (s_tpi and abs(s_tpi - tpi) <= PITCH_MATCH_TOL * tpi):
                continue
            if pitch is not None and abs(p_mm - pitch) > PITCH_MATCH_TOL * pitch:
                continue
            verified, source, eid, cls = provenance(s.label, internal)
            out.append(Match(s.label, fam, s.form, p_mm, s_tpi, s.major * MM_PER_IN, cls, internal,
                             verified, source, eid, score))
    out.sort(key=lambda m: (-m.score, m.nominal, m.pitch, m.family))
    return out[:limit]


def apply_match(params: dict, m: Match) -> dict:
    """Put a search result on a thread feature's params (in place). Sets the
    designation, form, pitch and class targets; clears a custom definition
    and any stale derived root. Keeps Z limits, starts, taper and everything
    the operator typed that a standard does not define. For an external size
    with class limits the major Ø and PD target are the tolerance midpoints
    (T5); without limits the designation's nominal values apply."""
    for k in ("custom", "standard", "d_root", "d_crest", "minor_min", "minor_max", "pd_target",
              "d_major", "thread_class"):
        params.pop(k, None)
    params.update(designation=m.designation, form=m.form, pitch=m.pitch, label=m.designation)
    if m.thread_class:
        params["thread_class"] = m.thread_class
    if m.internal or m.form == "npt":
        return params
    if m.entry_id:
        from ..thread_templates import entry
        e = entry(m.entry_id)
        params.update(d_major=e.major_target, pd_target=e.pd_target)
        if e.minor_max is not None:
            params["minor_max"] = e.minor_max
        if e.minor_min is not None:
            params["minor_min"] = e.minor_min
        return params
    try:
        lim = td.limits(m.designation, m.thread_class, False)
    except (KeyError, ValueError):
        return params
    if lim.pd_max is not None and lim.pd_min is not None:
        params["pd_target"] = (lim.pd_max + lim.pd_min) / 2.0 * MM_PER_IN
    if lim.major_max is not None and lim.major_min is not None:
        params["d_major"] = (lim.major_max + lim.major_min) / 2.0 * MM_PER_IN
    return params


# ---------------------------------------------------------------------------
# Resolved summary
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Relief:
    feature_id: str
    name: str
    linked: bool
    floor: Optional[float]           # Ø mm; None when unresolved
    reason: Optional[str]            # why unresolved
    z_lo: float
    z_hi: float
    covers_end: bool                 # the thread end lies inside the groove


@dataclass(frozen=True)
class ApproachCheck:
    approach: float                  # mm in use (typed or automatic)
    typed: bool
    required: float                  # mm of entry the strokes need (thread speed)
    worst_entry: Optional[float]     # shortest stroke entry outside the work, mm; None: not planned
    suggested: Optional[float]       # approach that satisfies the check; None: no change needed
    codes: Tuple[str, ...] = ()      # the planner's entry findings for this op
    current: bool = True             # worst_entry is from a plan of this revision


@dataclass
class ThreadSummary:
    feature_id: str
    rt: ResolvedThread
    status: str
    internal: bool = False
    designation: Optional[str] = None
    custom: bool = False
    form: Optional[str] = None
    pitch: Optional[float] = None
    starts: int = 1
    lead: Optional[float] = None
    crest_d: Optional[float] = None
    root_d: Optional[float] = None
    root_basis: str = ""
    z_front: Optional[float] = None
    z_back: Optional[float] = None
    approach_z: Optional[float] = None
    last_full_z: Optional[float] = None
    last_full_planned: bool = False
    datum_z: Optional[float] = None
    phases: List[Tuple[int, float, float]] = field(default_factory=list)   # (start, deg, axial offset mm)
    tip: str = ""
    tip_flat: Optional[float] = None
    tip_radius: Optional[float] = None
    tip_angle: Optional[float] = None
    tip_estimated: bool = False        # flank angle assumed (tool declares none)
    final_op_id: Optional[str] = None
    approach_op_id: Optional[str] = None     # operation whose approach and entries are shown
    final_tool: Optional[int] = None
    rpm: Optional[float] = None
    reliefs: List[Relief] = field(default_factory=list)
    approach: Optional[ApproachCheck] = None
    verified: Optional[bool] = None
    source: str = ""
    notes: List[str] = field(default_factory=list)

    @property
    def relief_short(self) -> str:
        if not self.reliefs:
            return "none"
        r = self.reliefs[0]
        if r.linked and r.floor is None:
            s = "linked · unresolved"
        else:
            s = ("linked" if r.linked else "independent") + (" · end outside" if not r.covers_end else "")
        return s + (f" (+{len(self.reliefs) - 1})" if len(self.reliefs) > 1 else "")

    @property
    def relief_text(self) -> str:
        if not self.reliefs:
            return "none (thread runs out without a relief groove)"
        parts = []
        for r in self.reliefs:
            if r.linked and r.floor is None:
                s = f"{r.name}: unresolved ({r.reason})"
            elif r.linked:
                s = f"{r.name}: linked, floor follows the root"
            else:
                s = f"{r.name}: independent groove (own floor)"
            if not r.covers_end:
                s += "; thread end is outside it"
            parts.append(s)
        return "; ".join(parts)


def _groove_z(fp: dict) -> Optional[Tuple[float, float]]:
    try:
        z, w = float(fp["z_ref"]), float(fp["width"])
    except (KeyError, TypeError, ValueError):
        return None
    edge = fp.get("ref_edge", "front")
    if edge == "back":
        return z, z + w
    if edge == "center":
        return z - w / 2.0, z + w / 2.0
    return z - w, z


def _tip(tool, form: str):
    """(text in mm, flat, radius, included angle, angle known) of the final
    tool's working end as the material model sees it."""
    if tool is None:
        return "no tool", None, None, None, False
    from .section import working_end
    from ..tools.kinds import effective
    we = working_end(effective(tool), form)
    ang = f"{we.included:g}°" + ("" if we.angle_known else " (assumed)")
    if we.flat:
        text = f"flat {we.flat:.3f} mm · {ang}"
    elif we.radius:
        text = f"radius {we.radius:.3f} mm · {ang}"
    else:
        text = f"sharp · {ang}"
    return text, we.flat, (we.radius or None), we.included, we.angle_known


def _nice_up(v: float, units: str) -> float:
    step = 0.508 if units == "in" else 0.5          # .020" or 0.5 mm
    return math.ceil(v / step - 1e-9) * step


def _flat_moves(moves):
    for m in moves:
        if getattr(m, "expand", None):
            yield from m.expand
        else:
            yield m


def _plan_entries(opres, z_work: float, z_end: float):
    """(worst entry outside the work, last full-depth Z) from planned moves.
    R9-Q3: per start, the furthest a full-depth stroke reaches; across
    starts the earliest of those in the cutting direction (where full-depth
    coverage of every start ends first)."""
    d = -1.0 if z_end < z_work else 1.0
    prev = None
    worst = None
    full_reach = {}
    for m in _flat_moves(opres.moves):
        if m.end is None:
            continue
        if m.kind.value == "thread" and prev is not None:
            e = (-d) * (prev[0] - z_work)
            worst = e if worst is None else min(worst, e)
            ident = (m.cycle or {}).get("thread") or {}
            if ident.get("full", True):
                k = int(ident.get("start", 0))
                reach = d * (m.end[0] - z_work)
                full_reach[k] = max(full_reach.get(k, -math.inf), reach)
        prev = m.end
    last = None
    if full_reach:
        last = z_work + d * min(full_reach.values())
    return worst, last


def summary(job, feature, profile=None, plan=None, op_id: Optional[str] = None) -> ThreadSummary:
    """Everything the thread form shows beneath the first screen. ``plan``
    is the latest plan; its entries are used only when it was made for the
    job's current revision. Approach, entries and rpm are those of ``op_id``
    (default: the last enabled thread operation, which also sets the tip and
    the finished root)."""
    rt = resolve_thread(job, feature)
    fp = feature.params or {}
    s = ThreadSummary(feature.id, rt, rt.status)
    s.designation = fp.get("designation") or None
    s.custom = bool(fp.get("custom"))
    if s.designation and not s.custom:
        internal_guess = bool(fp.get("internal", getattr(feature, "side", "od") == "id"))
        s.verified, s.source, _e, _c = provenance(s.designation, internal_guess)
    if rt.dims is None:
        s.notes.append(f"definition incomplete: {rt.error}")
        return s
    d = rt.dims
    s.internal = d["internal"]
    s.form, s.pitch, s.starts = d["form"], d["pitch"], int(d["starts"])
    s.lead = s.pitch * s.starts
    s.z_front, s.z_back = d["z_front"], d["z_back"]
    s.crest_d = d["d_crest"] if s.internal else d["d_major"]
    if rt.final_root is not None:
        s.root_d, s.root_basis = rt.final_root, "final tool at the PD target"
    else:
        s.root_d = d["d_root"]
        s.root_basis = {"missing_tool": "nominal form depth; the final thread tool is missing",
                        "conflict": "unresolved: pitch/form conflict",
                        "no_op": "nominal form depth; no thread operation yet"}.get(
            rt.status, "nominal form depth" if not s.internal else "major Ø (internal root)")
    ops = [o for o in job.operations if o.type == "thread" and o.enabled
           and feature.id in (o.feature_ids or [])]
    final = ops[-1] if ops else None
    tool = job.tool(final.tool_id) if final is not None and final.tool_id else None
    s.final_op_id = final.id if final else None
    s.final_tool = tool.number if tool is not None else None
    s.tip, s.tip_flat, s.tip_radius, s.tip_angle, known = _tip(tool, s.form)
    s.tip_estimated = not known
    # reliefs: linked grooves, else any same-side groove holding the thread end
    from .pd_target import relief_state
    side = "id" if s.internal else "od"
    for g in job.features:
        if g.kind != "groove":
            continue
        gp = g.params or {}
        zr = _groove_z(gp)
        linked = gp.get("relief_for") == feature.id
        if zr is None or (not linked and getattr(g, "side", "od") != side):
            continue
        covers = zr[0] - 1e-6 <= s.z_back <= zr[1] + 1e-6
        if not linked and not covers:
            continue
        floor, why = relief_state(job, g) if linked else (gp.get("d_floor"), None)
        s.reliefs.append(Relief(g.id, g.name or "Relief", linked, floor, why, zr[0], zr[1], covers))
    # phases at the common datum (planner convention: start k displaced k x pitch)
    from .sync import check_sync, start_offsets, start_phases
    cut = final
    if op_id is not None:
        cut = next((o for o in job.operations if o.id == op_id and o.type == "thread"), final)
    s.approach_op_id = cut.id if cut is not None else None
    opres = None
    if plan is not None and cut is not None and getattr(plan, "job_revision", None) == job.revision:
        opres = next((o for o in plan.ops if o.op_id == cut.id), None)
    stats = opres.stats if opres is not None else {}
    s.datum_z = float(stats.get("phase_datum_z", s.z_front))
    s.phases = list(zip(range(s.starts), start_phases(s.starts), start_offsets(s.pitch, s.starts)))
    if cut is None:
        s.last_full_z = s.z_back
        return s
    p = cut.params or {}
    rpm = float(p.get("rpm", (getattr(profile, "spindle", None) or {}).get("default_rpm", 300)))
    s.rpm = rpm
    accel = 0.0
    if profile is not None:
        taper = d["taper"]
        accel = check_sync(s.lead, rpm, profile, -taper / 2.0).accel_distance
    accel = float(stats.get("accel_distance", accel))
    typed = p.get("approach") is not None
    approach = float(p["approach"]) if typed else float(stats.get("approach", default_approach(s.lead, accel)))
    dirn = -1.0 if s.z_back < s.z_front else 1.0
    s.approach_z = s.z_front - dirn * approach
    worst, last = (None, None)
    if opres is not None:
        worst, last = _plan_entries(opres, s.datum_z, s.z_back)
    s.last_full_z = last if last is not None else s.z_back
    s.last_full_planned = last is not None
    codes = tuple(sorted({f.code for f in (opres.findings if opres is not None else [])
                          if f.code in ("SYNC_SHORT_ENTRY", "SYNC_DISPLACEMENT_IN_WORK")}))
    need = max(accel, 0.0)
    short = max(need - approach, 0.0)
    if worst is not None:
        short = max(short, need - worst, 1e-3 - worst if worst <= 1e-6 else 0.0)
    suggested = None
    if short > 1e-9 or codes:
        units = getattr(getattr(job, "units", None), "value", "mm")
        suggested = _nice_up(approach + max(short, 0.0) + 1e-6, units)
        if suggested <= approach + 1e-9:
            suggested = None
    s.approach = ApproachCheck(approach, typed, need, worst, suggested, codes, opres is not None)
    return s
