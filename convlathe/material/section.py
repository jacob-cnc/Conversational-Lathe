"""Planar material section (architecture A4, Q7). INTERFACE + baseline.

CONTRACT (owned by the material workstream; keep these signatures):

    Section.from_setup(job) -> Section          # declared stock/blank, rest UNKNOWN
    s.copy() -> Section
    s.state(z, r) -> CellState                  # MATERIAL | AIR | UNKNOWN
    s.apply(moves, tool) -> list[Contact]       # ordered sweep; rapids remove nothing,
                                                # rapid contacts are returned, not removed
    s.radial_extent(z, side) -> float | None    # outermost (od) / innermost (id) material r at z
    s.bands() -> list[(z0, z1, [(r0, r1, CellState), ...])]   # for display and tests

Baseline: axial columns of width ``dz`` holding radial intervals. Raw
contacts are kept separately from any display threshold (A4 error policy).
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Tuple

R_MAX = 1e6  # "outward to infinity" sentinel, mm


class CellState(str, Enum):
    MATERIAL = "material"
    AIR = "air"
    UNKNOWN = "unknown"


@dataclass
class Contact:
    move_id: Optional[str]
    kind: str            # "rapid" | "feed"
    z: float
    r0: float
    r1: float
    depth: float         # radial extent of material hit, mm


Interval = Tuple[float, float, CellState]


class Section:
    def __init__(self, z_min: float, z_max: float, dz: float = 0.05):
        self.z_min, self.z_max, self.dz = z_min, z_max, dz
        n = max(1, int(math.ceil((z_max - z_min) / dz)))
        self.n = n
        # each column: sorted, non-overlapping intervals covering [0, R_MAX]
        self.cols: List[List[Interval]] = [[(0.0, R_MAX, CellState.UNKNOWN)] for _ in range(n)]

    # ---- construction ---------------------------------------------------
    @classmethod
    def from_setup(cls, job, dz: float = 0.05) -> "Section":
        zs = [0.0, 5.0]
        st = job.setup
        decl = list(st.stock)
        if st.blank:
            decl.append({"kind": "blank", **st.blank})
        for s in decl:
            zs += [s.get("z_front", 0.0), s.get("z_back", 0.0)]
        for f in job.features:
            for v in f.params.get("vertices", []):
                zs.append(v["z"])
        z_min, z_max = min(zs) - 10.0, max(zs) + 10.0
        sec = cls(z_min, z_max, dz)
        for s in decl:
            zf, zb = s.get("z_front", 0.0), s.get("z_back", 0.0)
            lo, hi = min(zf, zb), max(zf, zb)
            if s.get("kind") == "blank":
                ro = s["d_outer"] / 2
                ri = s.get("d_inner", 0.0) / 2
                sec.set_region(lo, hi, 0.0, R_MAX, CellState.AIR)
                sec.set_region(lo, hi, ri, ro, CellState.MATERIAL)
                # air in front of the blank face
                sec.set_region(hi, z_max, 0.0, R_MAX, CellState.AIR)
            elif s.get("kind") == "od":
                ro = s["d"] / 2
                sec.set_region(lo, hi, ro, R_MAX, CellState.AIR)
                if "d_min" in s:
                    sec.set_region(lo, hi, s["d_min"] / 2, ro, CellState.MATERIAL)
            elif s.get("kind") == "id":
                ri = s["d"] / 2
                sec.set_region(lo, hi, 0.0, ri, CellState.AIR)
                if "d_max" in s:
                    sec.set_region(lo, hi, ri, s["d_max"] / 2, CellState.MATERIAL)
        return sec

    def copy(self) -> "Section":
        return copy.deepcopy(self)

    # ---- column helpers -------------------------------------------------
    def _idx(self, z: float) -> Optional[int]:
        i = int((z - self.z_min) / self.dz)
        return i if 0 <= i < self.n else None

    def col_z(self, i: int) -> float:
        return self.z_min + (i + 0.5) * self.dz

    def _set(self, i: int, r0: float, r1: float, st: CellState) -> None:
        if r1 <= r0:
            return
        out: List[Interval] = []
        for a, b, s in self.cols[i]:
            if b <= r0 or a >= r1:
                out.append((a, b, s))
                continue
            if a < r0:
                out.append((a, r0, s))
            if b > r1:
                out.append((r1, b, s))
        out.append((max(r0, 0.0), r1, st))
        out.sort(key=lambda t: t[0])
        merged: List[Interval] = []
        for iv in out:
            if merged and merged[-1][2] == iv[2] and abs(merged[-1][1] - iv[0]) < 1e-12:
                merged[-1] = (merged[-1][0], iv[1], iv[2])
            else:
                merged.append(iv)
        self.cols[i] = merged

    def set_region(self, z0: float, z1: float, r0: float, r1: float, st: CellState) -> None:
        for i in range(self.n):
            zc = self.col_z(i)
            if z0 - 1e-12 <= zc <= z1 + 1e-12:
                self._set(i, r0, r1, st)

    # ---- queries --------------------------------------------------------
    def state(self, z: float, r: float) -> CellState:
        i = self._idx(z)
        if i is None:
            return CellState.UNKNOWN
        for a, b, s in self.cols[i]:
            if a <= r < b:
                return s
        return CellState.UNKNOWN

    def radial_extent(self, z: float, side: str = "od") -> Optional[float]:
        i = self._idx(z)
        if i is None:
            return None
        mats = [(a, b) for a, b, s in self.cols[i] if s is CellState.MATERIAL]
        if not mats:
            return None
        return max(b for _, b in mats) if side == "od" else min(a for a, _ in mats)

    def bands(self):
        out = []
        for i, c in enumerate(self.cols):
            z0 = self.z_min + i * self.dz
            out.append((z0, z0 + self.dz, list(c)))
        return out

    # ---- sweeping -------------------------------------------------------
    def apply(self, moves, tool) -> List[Contact]:
        """Apply moves in order. Feed moves remove the swept nose disk; rapids
        report contacts and remove nothing. Returns raw contacts."""
        from ..plan.moves import MoveKind
        nr = max(getattr(tool, "nose_radius", 0.0) or 0.0, 1e-3) if tool else 0.2
        contacts: List[Contact] = []
        pos = None
        for m in moves:
            if not m.is_motion() or m.end is None:
                continue
            if pos is None:
                pos = m.end
                continue
            pts = [pos, m.end]
            if m.kind in (MoveKind.ARC_CW, MoveKind.ARC_CCW) and m.center:
                from ..geometry.entities import Arc
                pts = Arc(pos, m.end, m.center, m.kind is MoveKind.ARC_CCW).sample(0.01)
            for a, b in zip(pts, pts[1:]):
                contacts += self._sweep(a, b, nr, remove=(m.kind is not MoveKind.RAPID and m.removes),
                                        move_id=m.move_id, kind=m.kind.value)
            pos = m.end
        return contacts

    def _sweep(self, a, b, nr, remove, move_id, kind) -> List[Contact]:
        out: List[Contact] = []
        z_lo, z_hi = min(a[0], b[0]) - nr, max(a[0], b[0]) + nr
        i0 = max(0, int((z_lo - self.z_min) / self.dz))
        i1 = min(self.n - 1, int((z_hi - self.z_min) / self.dz))
        for i in range(i0, i1 + 1):
            zc = self.col_z(i)
            span = _capsule_span(a, b, nr, zc)
            if span is None:
                continue
            r0, r1 = span
            hit = sum(max(0.0, min(bb, r1) - max(aa, r0))
                      for aa, bb, s in self.cols[i] if s is CellState.MATERIAL)
            if hit > 1e-9:
                out.append(Contact(move_id, kind, zc, r0, r1, hit))
            if remove:
                self._set(i, r0, r1, CellState.AIR)
        return out


def _capsule_span(a, b, nr, z) -> Optional[Tuple[float, float]]:
    """Radial interval of the swept disk (radius nr) along segment a-b at axial z."""
    lo, hi = math.inf, -math.inf
    # disks at the ends
    for p in (a, b):
        dzp = z - p[0]
        if abs(dzp) <= nr:
            h = math.sqrt(nr * nr - dzp * dzp)
            lo, hi = min(lo, p[1] - h), max(hi, p[1] + h)
    # the band swept by the segment, offset perpendicular by +-nr
    dz, dr = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dz, dr)
    if L > 1e-12:
        nz, nrr = -dr / L, dz / L
        for s in (-1, 1):
            p0 = (a[0] + s * nr * nz, a[1] + s * nr * nrr)
            p1 = (b[0] + s * nr * nz, b[1] + s * nr * nrr)
            if abs(p1[0] - p0[0]) > 1e-12 and min(p0[0], p1[0]) <= z <= max(p0[0], p1[0]):
                t = (z - p0[0]) / (p1[0] - p0[0])
                r = p0[1] + t * (p1[1] - p0[1])
                lo, hi = min(lo, r), max(hi, r)
        if abs(dz) < 1e-12 and abs(z - a[0]) <= nr:
            h = math.sqrt(max(0.0, nr * nr - (z - a[0]) ** 2))
            lo = min(lo, min(a[1], b[1]) - h)
            hi = max(hi, max(a[1], b[1]) + h)
    if lo > hi:
        return None
    return max(lo, 0.0), hi
