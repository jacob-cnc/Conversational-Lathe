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
    outer_lo: List[Optional[float]] = field(default_factory=list)  # lowest OD bound over the column span
    inner_hi: List[Optional[float]] = field(default_factory=list)  # highest ID bound over the column span
    approx: List[bool] = field(default_factory=list)              # column bound from a nominal feature

    def z(self, i: int) -> float:
        return self.z_min + (i + 0.5) * self.dz

    def material(self, i: int) -> List[Interval]:
        """Target material intervals of column ``i`` (empty when unknown)."""
        ro, ri = self.outer[i], self.inner[i]
        if ro is None:
            return []
        lo = ri if ri is not None else 0.0
        return [(lo, ro)] if ro > lo else []

    def coverage(self) -> float:
        """Fraction of columns with an outer (OD) bound."""
        return sum(1 for r in self.outer if r is not None) / max(self.n, 1)

    def check_interval(self, i: int) -> List[Interval]:
        """Target material of column ``i`` for validation: the conservative
        span-wide bounds (never smaller than any legal cut in the column)."""
        ro, ri = self.outer_lo[i], self.inner_hi[i]
        if ro is None:
            return []
        lo = ri if ri is not None else 0.0
        return [(lo, ro)] if ro > lo else []

    def known(self) -> bool:
        return any(r is not None for r in self.outer) or any(r is not None for r in self.inner)


def _feature_bounds(f) -> List[Tuple[str, List[Tuple[float, float]]]]:
    """[(side, polyline [(z, r)])] of a feature's radial boundary; side od|id."""
    p = f.params or {}
    side = getattr(f, "side", "od") or "od"
    try:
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
            r = float(p["d_major"]) / 2
            sd = "id" if p.get("internal") else "od"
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
    tc = TargetColumns(z_min, dz, n, [None] * n, [None] * n, [], [None] * n, [None] * n, [False] * n)
    for f in job.features:
        approx = f.kind in ("thread", "hole") or (f.kind == "groove" and not (f.params or {}).get("profile"))
        for side, pts in _feature_bounds(f):
            if approx and f.id not in tc.approximate:
                tc.approximate.append(f.id)
            for (za, ra), (zb, rb) in zip(pts, pts[1:]):
                lo, hi = min(za, zb), max(za, zb)
                # column centres: the drawn bound
                if hi - lo >= 1e-12:
                    i0 = max(0, int(math.ceil((lo - z_min) / dz - 0.5)))
                    i1 = min(n - 1, int(math.floor((hi - z_min) / dz - 0.5)))
                    for i in range(i0, i1 + 1):
                        zc = z_min + (i + 0.5) * dz
                        r = ra + (zc - za) / (zb - za) * (rb - ra)
                        if side == "od":
                            tc.outer[i] = r if tc.outer[i] is None else min(tc.outer[i], r)
                        else:
                            tc.inner[i] = r if tc.inner[i] is None else max(tc.inner[i], r)
                        if approx:
                            tc.approx[i] = True
                # whole column span: the conservative bound for checks (a wall
                # inside a column lets a legal cut reach the lower side)
                j0 = max(0, int(math.floor((lo - z_min) / dz)))
                j1 = min(n - 1, int(math.floor((hi - z_min) / dz)))
                for j in range(j0, j1 + 1):
                    c0, c1 = z_min + j * dz, z_min + (j + 1) * dz
                    a0, a1 = max(lo, c0), min(hi, c1)
                    if hi - lo < 1e-12:
                        # a wall exactly on a column boundary belongs to
                        # neither column: the neighbouring segments bound them
                        if not (c0 + 1e-9 < lo < c1 - 1e-9):
                            continue
                        rs = (ra, rb)
                    elif a1 - a0 <= 1e-9:
                        continue
                    else:
                        rs = tuple(ra + (zz - za) / (zb - za) * (rb - ra) for zz in (a0, a1))
                    if side == "od":
                        v = min(rs)
                        tc.outer_lo[j] = v if tc.outer_lo[j] is None else min(tc.outer_lo[j], v)
                    else:
                        v = max(rs)
                        tc.inner_hi[j] = v if tc.inner_hi[j] is None else max(tc.inner_hi[j], v)
                    if approx:
                        tc.approx[j] = True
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
        return {"coverage": round(tc.coverage(), 3),
                "approximate": round(sum(1 for i in known if tc.approx[i]) / max(len(known), 1), 3),
                "approximate_features": list(tc.approximate),
                "outline_only": any(self.outlines())}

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
        if tc.approx[i]:
            zones["approx"][i] = t       # nominal thread/groove/hole target (UX-B2)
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
            core = _norm([(a + OVERCUT_TOL if tc.inner[i] is not None else a, b - OVERCUT_TOL) for a, b in t])
            oc = _and(_and(core, declared), _norm(col_iv(after, i, "air")))
            zones["overcut"][i] = oc
    return PartZones(z_min, dz, n, zones, tc)


def _groove_side(op, job) -> str:
    for fid in getattr(op, "feature_ids", None) or []:
        f = job.feature(fid)
        if f is not None and f.kind == "groove":
            return f.side or "od"
    return "od"


def op_allowance(op, job=None) -> Tuple[float, float]:
    """(radial X, axial Z) finish allowance an operation leaves, physical mm.
    ``job`` resolves the groove side: on a face groove the floor is axial and
    the walls are radial (UXB-Q2), the reverse of an OD/ID groove."""
    if op is None:
        return (0.0, 0.0)
    p = op.params or {}
    if op.type == "rough_turn":
        return (float(p.get("leave_radial", 0.2) or 0.0), float(p.get("leave_axial", 0.1) or 0.0))
    if op.type in ("rough_contour", "finish"):
        v = float(p.get("leave", 0.2 if op.type == "rough_contour" else 0.0) or 0.0)
        return (v, v)
    if op.type == "groove":
        floor, wall = float(p.get("leave_floor", 0.0) or 0.0), float(p.get("leave_wall", 0.0) or 0.0)
        if job is not None and _groove_side(op, job) == "face":
            return (wall, floor)
        return (floor, wall)
    if op.type == "face":
        return (0.0, float(p.get("finish_leave", 0.0) or 0.0))
    return (0.0, 0.0)
