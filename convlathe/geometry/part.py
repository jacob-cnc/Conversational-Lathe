"""Shared part representation for display and checks (UX8).

``target_columns`` turns the job's features into the finished-part bounds on
the same column grid the material :class:`~convlathe.material.section.Section`
uses: per column an outer bound (OD features, smallest wins: a groove floor
inside a journal) and an inner bound (ID features, largest wins). A column no
OD feature reaches has no target: open or partial geometry is shown as what
it is, never closed into an invented solid. With an OD bound and no ID bound
the part is taken as solid to the axis (the conventional reading of a turned
profile).

``part_zones`` classifies the column grid into display zones from the
target and the material states before and after a stage:

* ``target``     finished part
* ``stock``      declared material still to remove (outside the allowance)
* ``allowance``  material inside the selected operation's finish allowance
                 (X radial, Z axial, both stored as physical distances)
* ``residual``   material left after the stage outside the allowance
* ``overcut``    target that was declared material and is air after the stage
* ``unknown``    undeclared space (optional hatch)

Display and checks read the same function, so they cannot disagree. No Qt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

Interval = Tuple[float, float]

OVERCUT_TOL = 0.02     # mm, display tolerance for the column model
CHORD_TOL = 0.0005     # mm, target sampling (steep walls amplify chord sag in r)

ZONES = ("stock", "allowance", "residual", "target", "approx", "overcut", "unknown")


@dataclass
class TargetColumns:
    z_min: float
    dz: float
    n: int
    outer: List[Optional[float]] = field(default_factory=list)   # OD bound (radius) or None
    inner: List[Optional[float]] = field(default_factory=list)   # ID bound (radius) or None
    approximate: List[str] = field(default_factory=list)         # features drawn nominally
    approx_outer: List[bool] = field(default_factory=list)       # binding OD bound is nominal
    approx_inner: List[bool] = field(default_factory=list)       # binding ID bound is nominal
    # T7: root envelope of PD-targeted OD threads (radius), approximate; the
    # silhouette stays at the crest, checks allow the thread cut down to here
    root_outer: List[Optional[float]] = field(default_factory=list)
    # features whose target depends on an unresolved thread root (no stand-in)
    unresolved: List[str] = field(default_factory=list)

    def check_outer(self, i: int) -> Optional[float]:
        """OD bound the checks use: the silhouette, or the thread root inside it."""
        ro = self.outer[i]
        rr = self.root_outer[i] if self.root_outer else None
        return ro if rr is None or ro is None else min(ro, rr)

    def z(self, i: int) -> float:
        return self.z_min + (i + 0.5) * self.dz

    def material(self, i: int) -> List[Interval]:
        """Target material intervals of column ``i`` (empty when unknown)."""
        ro, ri = self.outer[i], self.inner[i]
        if ro is None:
            return []
        lo = ri if ri is not None else 0.0
        return [(lo, ro)] if ro > lo else []

    def known(self) -> bool:
        return any(r is not None for r in self.outer) or any(r is not None for r in self.inner)


def _is_profile_groove(p: dict) -> bool:
    from ..planners.profile_groove import is_profile_groove
    return is_profile_groove(p)


def _feature_bounds(f, job=None) -> List[Tuple[str, List[Tuple[float, float]]]]:
    """[(side, polyline [(z, r)])] of a feature's radial boundary; side od|id."""
    p = f.params or {}
    if job is not None and f.kind == "groove" and p.get("relief_for"):
        from ..threads.pd_target import relief_state
        rf, why = relief_state(job, f)
        if rf is None and why:
            return []                    # unresolved: no saved floor stands in (target_columns marks it)
        if rf is not None:
            p = dict(p, d_floor=rf)
    side = getattr(f, "side", "od") or "od"
    try:
        if f.kind == "groove" and not p.get("profile") and _is_profile_groove(p):
            # trapezoid shorthand (G05): exact target from the same vertices
            # the planner uses, so unreachable material shows as residual
            from .profile import Vertex, build_chain
            from ..planners.profile_groove import trapezoid_vertices
            d_top = p.get("d_top") or ((job.setup.blank or {}).get("d_outer") if job is not None else None)
            if d_top:
                pts = build_chain([Vertex.from_dict(v) for v in trapezoid_vertices(p, float(d_top))]
                                  ).chain.polyline(CHORD_TOL)
                return [(side if side in ("od", "id") else "od", [(float(a), float(b)) for a, b in pts])]
        if f.kind == "groove" and not p.get("profile") and "d_floor" in p and "width" in p:
            w, zr = float(p["width"]), float(p.get("z_ref", 0.0))
            edge = p.get("ref_edge", "front")
            z0, z1 = (zr - w, zr) if edge == "front" else (zr, zr + w) if edge == "back" else (zr - w / 2, zr + w / 2)
            r = float(p["d_floor"]) / 2
            return [(side if side in ("od", "id") else "od", [(z1, r), (z0, r)])]
        if f.kind == "hole" and "d" in p:
            zf = float(p.get("z_front", 0.0))
            return [("id", [(zf, float(p["d"]) / 2), (zf - float(p.get("depth", 0.0)), float(p["d"]) / 2)])]
        if f.kind == "thread" and "d_major" in p:
            r = float(p["d_major"]) / 2      # OD silhouette at the crest (T7)
            # one side rule with the planner: an explicit internal flag, else the feature side
            sd = "id" if bool(p.get("internal", side == "id")) else "od"
            return [(sd, [(float(p.get("z_front", 0.0)), r), (float(p.get("z_back", 0.0)), r)])]
        if f.kind == "face":
            return []
        from .features import feature_chain
        ch = feature_chain(f).chain
        if not len(ch):
            return []
        pts = ch.polyline(CHORD_TOL)
        return [(side if side in ("od", "id") else "od", [(float(a), float(b)) for a, b in pts])]
    except Exception:
        return []


def target_columns(job, z_min: float, dz: float, n: int) -> TargetColumns:
    tc = TargetColumns(z_min, dz, n, [None] * n, [None] * n, [], [False] * n, [False] * n, [None] * n)
    from ..threads.pd_target import resolved_root
    from ..threads.pd_target import relief_state
    for f in job.features:
        if f.kind == "groove" and (f.params or {}).get("relief_for"):
            try:
                if relief_state(job, f)[1]:
                    tc.unresolved.append(f.id)
            except Exception:
                tc.unresolved.append(f.id)
        if f.kind != "thread":
            continue
        try:
            root = resolved_root(job, f)     # the resolved finished root (T7)
        except Exception:
            root = None
        if root is None:
            if (f.params or {}).get("pd_target") is not None:
                tc.unresolved.append(f.id)
            continue
        p = f.params
        lo, hi = sorted((float(p.get("z_front", 0.0)), float(p.get("z_back", 0.0))))
        for i in range(max(0, int(math.ceil((lo - z_min) / dz - 0.5))),
                       min(n - 1, int(math.floor((hi - z_min) / dz - 0.5))) + 1):
            cur = tc.root_outer[i]
            tc.root_outer[i] = root / 2 if cur is None else min(cur, root / 2)
    for f in job.features:
        for side, pts in _feature_bounds(f, job):
            approx = f.kind in ("thread", "hole") or (f.kind == "groove" and not _is_profile_groove(f.params or {}))
            if approx:
                tc.approximate.append(f.id)
            for (za, ra), (zb, rb) in zip(pts, pts[1:]):
                lo, hi = min(za, zb), max(za, zb)
                if hi - lo < 1e-12:
                    continue
                i0 = max(0, int(math.ceil((lo - z_min) / dz - 0.5)))
                i1 = min(n - 1, int(math.floor((hi - z_min) / dz - 0.5)))
                for i in range(i0, i1 + 1):
                    zc = z_min + (i + 0.5) * dz
                    t = (zc - za) / (zb - za)
                    r = ra + t * (rb - ra)
                    if side == "od":
                        cur = tc.outer[i]
                        if cur is None or r < cur:
                            tc.outer[i], tc.approx_outer[i] = r, approx
                    else:
                        cur = tc.inner[i]
                        if cur is None or r > cur:
                            tc.inner[i], tc.approx_inner[i] = r, approx
    return tc


# ---- interval helpers ------------------------------------------------------

def _norm(iv: List[Interval]) -> List[Interval]:
    out: List[Interval] = []
    for a, b in sorted(x for x in iv if x[1] - x[0] > 1e-12):
        if out and a <= out[-1][1] + 1e-12:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _sub(a: List[Interval], b: List[Interval]) -> List[Interval]:
    out = []
    for lo, hi in a:
        cur = lo
        for blo, bhi in b:
            if bhi <= cur or blo >= hi:
                continue
            if blo > cur:
                out.append((cur, blo))
            cur = max(cur, bhi)
            if cur >= hi:
                break
        if cur < hi:
            out.append((cur, hi))
    return _norm(out)


def _and(a: List[Interval], b: List[Interval]) -> List[Interval]:
    out = []
    for lo, hi in a:
        for blo, bhi in b:
            x, y = max(lo, blo), min(hi, bhi)
            if y > x:
                out.append((x, y))
    return _norm(out)


def _state_iv(sec, i: int, state: str, r_cap: float) -> List[Interval]:
    if sec is None or i < 0 or i >= sec.n:
        return []
    return _norm([(a, min(b, r_cap)) for a, b, s in sec.cols[i]
                  if getattr(s, "value", s) == state and a < r_cap])


def _col_of(sec, z: float) -> Optional[int]:
    i = int(math.floor((z - sec.z_min) / sec.dz))
    return i if 0 <= i < sec.n else None


@dataclass
class PartZones:
    z_min: float
    dz: float
    n: int
    cols: Dict[str, List[List[Interval]]]
    target: TargetColumns

    def loops(self, r_cap: float) -> Dict[str, List[List[Tuple[float, float]]]]:
        """Closed (z, r) loops per zone, through the material section's own
        loop tracer so the outlines match the section drawing exactly."""
        from ..material.section import Section
        out = {}
        for zone, cols in self.cols.items():
            if not any(cols):
                out[zone] = []
                continue
            g = Section.__new__(Section)
            g.z_min, g.z_max, g.dz, g.n = self.z_min, self.z_min + self.n * self.dz, self.dz, self.n
            g.cols = [[(a, b, zone) for a, b in c] for c in cols]
            out[zone] = g._loops(zone, r_cap)
        return out

    def outlines(self) -> List[List[Tuple[float, float]]]:
        """UX-B2: (z, r) polylines of an ID bound with no known exterior. Such
        a chain is drawn as an outline only, never filled to an assumed OD."""
        tc, out, run = self.target, [], []
        for i in range(self.n):
            ri = tc.inner[i] if tc.outer[i] is None else None
            if ri is None:
                if len(run) > 1:
                    out.append(run)
                run = []
                continue
            z0 = self.z_min + i * self.dz
            run += [(z0, ri), (z0 + self.dz, ri)]
        if len(run) > 1:
            out.append(run)
        return out

    def confidence(self) -> dict:
        """Coverage and confidence carried with the shared target (UX-B2)."""
        tc = self.target
        known = [i for i in range(self.n) if tc.outer[i] is not None]
        approx = [i for i in known if tc.approx_outer[i] or tc.approx_inner[i]]
        return {"coverage": round(len(known) / max(self.n, 1), 3),
                "approximate": round(len(approx) / max(len(known), 1), 3),
                "approximate_features": list(dict.fromkeys(tc.approximate)),
                "outline_only": bool(self.outlines())}

    def area(self, zone: str) -> float:
        return sum((b - a) * self.dz for c in self.cols.get(zone, []) for a, b in c)


def part_zones(job, grid, before=None, after=None, allowance: Tuple[float, float] = (0.0, 0.0),
               r_cap: float = 1e5) -> PartZones:
    """Zones on the column grid of ``grid`` (a Section; its spacing and window
    are used). ``before``/``after`` are the material states around the stage
    shown (None: the declared setup / no stage). ``allowance`` = (radial X,
    axial Z) physical distances of the selected operation."""
    z_min, dz, n = grid.z_min, grid.dz, grid.n
    tc = target_columns(job, z_min, dz, n)
    ax_r, ax_z = max(0.0, allowance[0] or 0.0), max(0.0, allowance[1] or 0.0)
    k = int(math.ceil(ax_z / dz)) if ax_z > 0 else 0
    tgt = [tc.material(i) for i in range(n)]
    zones: Dict[str, List[List[Interval]]] = {z: [[] for _ in range(n)] for z in ZONES}
    cur = before if before is not None else grid

    def col_iv(sec, i, state):
        if sec is None:
            return []
        if sec is grid or (getattr(sec, "n", None) == n and abs(sec.z_min - z_min) < 1e-9 and abs(sec.dz - dz) < 1e-12):
            return _state_iv(sec, i, state, r_cap)
        j = _col_of(sec, z_min + (i + 0.5) * dz)
        return _state_iv(sec, j, state, r_cap) if j is not None else []

    for i in range(n):
        t = tgt[i]
        zones["target"][i] = t
        if tc.approx_outer[i] or tc.approx_inner[i]:
            zones["approx"][i] = t       # nominal thread/groove/hole target (UX-B2)
        rr, ro = tc.root_outer[i], tc.outer[i]
        if rr is not None and ro is not None and rr < ro:
            zones["approx"][i] = _norm(zones["approx"][i] + [(rr, ro)])   # thread root envelope (T7)
        # allowance band: target dilated by ax_r radially and ax_z axially
        band: List[Interval] = []
        if ax_r > 0 or ax_z > 0:
            for j in range(max(0, i - k), min(n, i + k + 1)):
                for a, b in tgt[j]:
                    band.append((max(0.0, a - ax_r), b + ax_r))
            band = _sub(_norm(band), t)
        mat = col_iv(cur, i, "material")
        zones["allowance"][i] = _and(mat, band)
        zones["stock"][i] = _sub(_sub(mat, t), band)
        zones["unknown"][i] = col_iv(cur, i, "unknown")
        if after is not None:
            left = col_iv(after, i, "material")
            zones["residual"][i] = _sub(_sub(left, t), band)
            declared = col_iv(grid if before is None else before, i, "material")
            # a sliver under OVERCUT_TOL is column sampling, not a cut into the part
            co = tc.check_outer(i)
            core = _norm([(a + OVERCUT_TOL if tc.inner[i] is not None else a, min(b, co) - OVERCUT_TOL)
                          for a, b in t])
            oc = _and(_and(core, declared), _norm(col_iv(after, i, "air")))
            zones["overcut"][i] = oc
    return PartZones(z_min, dz, n, zones, tc)


def contour_allowance_mode(params: dict) -> str:
    """``xz`` or ``normal``. Jobs written before UXB-Q1 carry only ``leave``."""
    m = str((params or {}).get("allowance") or "").lower()
    if m in ("xz", "normal"):
        return m
    p = params or {}
    if "leave" in p and "leave_radial" not in p and "leave_axial" not in p:
        return "normal"
    return "xz"


def op_allowance(op, side: str = "") -> Tuple[float, float]:
    """(radial X, axial Z) finish allowance an operation leaves, physical mm.
    ``side`` = the cut feature's side; a face groove's floor is axial and its
    walls radial (UXB-Q2), the reverse of an OD/ID groove."""
    if op is None:
        return (0.0, 0.0)
    p = op.params or {}
    if op.type == "rough_turn":
        return (float(p.get("leave_radial", 0.2) or 0.0), float(p.get("leave_axial", 0.1) or 0.0))
    if op.type == "rough_contour":
        if contour_allowance_mode(p) == "xz":
            return (float(p.get("leave_radial", 0.2) or 0.0), float(p.get("leave_axial", 0.1) or 0.0))
        v = float(p.get("leave", 0.2) or 0.0)
        return (v, v)
    if op.type == "finish":
        v = float(p.get("leave", 0.0) or 0.0)
        return (v, v)
    if op.type == "groove":
        floor, wall = float(p.get("leave_floor", 0.0) or 0.0), float(p.get("leave_wall", 0.0) or 0.0)
        return (wall, floor) if side == "face" else (floor, wall)
    if op.type == "face":
        lz = p.get("leave_z", p.get("finish_leave", 0.0))
        if str(p.get("stage", "both")) != "rough":
            return (0.0, 0.0) if p.get("leave_z") is not None else (0.0, float(p.get("finish_leave", 0.0) or 0.0))
        return (0.0, float(lz or 0.0))
    if op.type == "profile":
        # rough only keeps both allowances (Q4); with finishing on, to size
        if (p.get("finish") or {}).get("enabled", True):
            return (0.0, 0.0)
        return (float(p.get("leave_radial", 0.2) or 0.0), float(p.get("leave_axial", 0.1) or 0.0))
    return (0.0, 0.0)
