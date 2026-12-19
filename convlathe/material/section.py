"""Planar material section (architecture A4, Q7).

CONTRACT (owned by the material workstream; these signatures are stable):

    Section.from_setup(job, dz=0.05) -> Section  # declared stock/blank, rest UNKNOWN
    s.copy() -> Section
    s.state(z, r) -> CellState                  # MATERIAL | AIR | UNKNOWN
    s.apply(moves, tool, start=None) -> list[Contact]
                                                # ordered sweep; rapids remove nothing,
                                                # rapid contacts are returned, not removed
    s.radial_extent(z, side) -> float | None    # outermost (od) / innermost (id) material r at z
    s.bands() -> list[(z0, z1, [(r0, r1, CellState), ...])]   # for display and tests

Additions in 0.3 (W2):

    s.outline(r_cap=None) -> {CellState: [closed (z, r) loops]}   # display polygons
    s.bodies() -> [Body]                        # connected material, held / detached / uncertain
    s.separate_detached(to=CellState.UNKNOWN) -> [Body]
    s.thin_lands(max_thickness) -> [Land]
    s.z_front() / s.z_back()                    # axial extent of known material
    contact_regions(contacts) -> [ContactRegion] # connected raw contacts, classified one by one

Model: axial columns holding sorted radial intervals that cover [0, R_MAX].
The tool is a cutter envelope (``cutter.py``): nose disk, the insert body
above the nose (so a pass leaves no ring above the nose disk) and a holder
that never removes material. Raw contacts are one per (column, material
interval, component) and are kept separate from any display threshold (A4
error policy, P1c): a thin sliver next to a thick hit is its own contact and
its own region.

Accuracy (contracts.md#computational-accuracy, N6, 0.4). Columns have exact,
variable edges, and each interval's lower and upper boundary is a straight
line across its column (``(a0, a1, b0, b1, state)``):

* every declared region and every cutting sweep puts column edges at its own
  axial extremes and knots (hull vertices, disk centres, tangent points), so
  faces, shoulders, tapers, chamfers and thin features between samples are
  exact, with no grid between them;
* where a cut boundary crosses a stored one inside a column, the column is
  split at the crossing, so boundaries stay straight within columns;
* the end arcs of a swept nose disk are stored, where they meet non-air, as
  chords with a sagitta of ``tol / 2`` moved out to the arc's tangent, so
  the removed band contains the swept disk and its edge stays within
  ``tol`` (0.4 um) of the arc; arcs of the tool path are swept as chords
  within ``chord_tol`` (0.2 um);
* neighbouring columns whose boundaries continue as the same lines are
  merged after each apply.

``error_bound()`` = ``tol + chord_tol`` is the worst stored-boundary error,
normal to the boundary. ``cols`` / ``n`` / ``col_z`` / ``_idx`` / ``_set``
remain a uniform view on the nominal ``dz`` grid (the section at each
nominal column centre) for display and zone consumers; planning queries
(``state``, ``radial_extent``, ``intervals_at``, ``z_front``, ``bands``,
``bands_linear``, ``bodies``, ``overlaps``) read the exact columns.
"""

from __future__ import annotations

import copy as _copy
import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

from .cutter import Component, Cutter, SweptComponent, cutter_for

R_MAX = 1e6  # "outward to infinity" sentinel, mm
# Computational accuracy (contracts.md#computational-accuracy, N6): every
# stored boundary is within BOUNDARY_TOL + CHORD_TOL (0.6 um) of the exact
# swept geometry, normal to the boundary. See docs/build/precision-study.md.
BOUNDARY_TOL = 0.0004   # mm, column sampling error bound
CHORD_TOL = 0.0002      # mm, sag of arcs swept as chords
EDGE_EPS = 1e-7         # mm, edges closer than this to an existing edge reuse it
EPS_R = 1e-10           # mm, radial sign tests for boundary crossings


class CellState(str, Enum):
    MATERIAL = "material"
    AIR = "air"
    UNKNOWN = "unknown"


@dataclass
class Contact:
    """One raw intersection of a swept component with one interval of
    material (or unknown) in one column. Never thresholded."""

    move_id: Optional[str]
    kind: str            # move kind value: "rapid" | "feed" | "arc_cw" | ...
    z: float             # column centre
    r0: float            # radial interval actually hit
    r1: float
    depth: float         # r1 - r0, mm
    component: str = "nose"      # nose | edge | holder
    state: str = "material"      # material | unknown
    assumed: bool = False        # hit by an assumed (default) holder
    op_id: Optional[str] = None
    z0: Optional[float] = None   # column the contact was found in (exact edges)
    z1: Optional[float] = None
    col: Optional[int] = None    # fine column index at the time of the sweep


Interval = Tuple[float, float, CellState]
LinIv = Tuple[float, float, float, float, CellState]   # (a0, a1, b0, b1, state)


@dataclass
class Body:
    id: int
    status: str                      # held | detached | uncertain
    z0: float
    z1: float
    r_min: float
    r_max: float
    area: float                      # mm^2 in the section
    cells: List[Tuple[int, float, float]] = field(default_factory=list)  # (col, r0, r1)


@dataclass
class Land:
    z0: float
    z1: float
    r0: float
    r1: float
    thickness: float                 # max radial thickness inside the land


class _Shifted:
    """A swept component translated by ``off`` (z, r): the sub-steps of one
    straight move are translations of the first, so no hull is rebuilt."""

    __slots__ = ("sw", "dz", "dr", "z0", "z1", "comp")

    def __init__(self, sw, off):
        self.sw, self.dz, self.dr = sw, off[0], off[1]
        self.z0, self.z1, self.comp = sw.z0 + off[0], sw.z1 + off[0], sw.comp

    def span(self, z):
        sp = self.sw.span(z - self.dz)
        return None if sp is None else (sp[0] + self.dr, sp[1] + self.dr)

    def lo_hi(self, z):
        lo, hi = self.sw.lo_hi(z - self.dz)
        return lo + self.dr, hi + self.dr

    def knots(self):
        return [k + self.dz for k in self.sw.knots()]

    def chord_gaps(self, za, zb, ends=None):
        if ends is not None:
            ends = (ends[0] - self.dr, ends[1] - self.dr, ends[2] - self.dr, ends[3] - self.dr)
        return self.sw.chord_gaps(za - self.dz, zb - self.dz, ends)

    @property
    def hull(self):
        return self.sw.hull

    def breaks(self, tol):
        return [k + self.dz for k in self.sw.breaks(tol)]

    @property
    def r_bounds(self):
        lo, hi = self.sw.r_bounds
        return lo + self.dr, hi + self.dr


def _lin(p0: float, p1: float, t: float) -> float:
    return p0 + (p1 - p0) * t


def _cross_t(f0: float, f1: float) -> Optional[float]:
    """Parameter in (0, 1) where a linear function with end values f0, f1
    changes sign, or None."""
    if (f0 > EPS_R and f1 < -EPS_R) or (f0 < -EPS_R and f1 > EPS_R):
        return f0 / (f0 - f1)
    return None


def _normalize(cell: List[LinIv]) -> List[LinIv]:
    """Drop intervals of no thickness and merge neighbours of one state."""
    out: List[LinIv] = []
    for iv in cell:
        if iv[2] - iv[0] <= 1e-12 and iv[3] - iv[1] <= 1e-12:
            continue
        if out and out[-1][4] is iv[4]:
            p = out[-1]
            out[-1] = (p[0], p[1], iv[2], iv[3], iv[4])
        else:
            out.append(iv)
    return out


def _sub(iv: LinIv, t0: float, t1: float) -> LinIv:
    return (_lin(iv[0], iv[1], t0), _lin(iv[0], iv[1], t1),
            _lin(iv[2], iv[3], t0), _lin(iv[2], iv[3], t1), iv[4])


class Section:
    """Planar material section (module docstring, "Accuracy"). Storage is a
    list of columns with exact, variable edges ``_edges`` and, per column,
    intervals whose radial boundaries are straight lines across the column:
    ``(a0, a1, b0, b1, state)`` = lower boundary at the left/right edge,
    upper boundary at the left/right edge. ``dz``, ``n``, ``col_z(i)``,
    ``_idx(z)`` and ``cols`` keep their old meaning as a *uniform view*:
    the section at the centre of each nominal column, ``(r0, r1, state)``."""

    def __init__(self, z_min: float, z_max: float, dz: float = 0.05,
                 chord_tol: float = CHORD_TOL, tol: float = BOUNDARY_TOL):
        self.z_min, self.z_max, self.dz = z_min, z_max, dz
        self.chord_tol = chord_tol
        self.tol = tol
        n = max(1, int(math.ceil((z_max - z_min) / dz)))
        self.n = n
        self.held_z: Optional[float] = None  # material reaching z <= held_z is held
        # W1-Q2: holder contact testing can be switched off for the interactive
        # preview. Removal is unchanged (the holder never removes material);
        # only holder contacts are not reported. Background checks keep it on.
        self.check_holder: bool = True
        self._edges: List[float] = [z_min, z_min + n * dz]
        self._cells: List[List[LinIv]] = [[(0.0, 0.0, R_MAX, R_MAX, CellState.UNKNOWN)]]
        self._ver = 0
        self._view: Optional[List[List[Interval]]] = None
        self._view_ver = -1

    # ---- accuracy ---------------------------------------------------------
    def error_bound(self) -> float:
        """Worst computational error (mm) of any stored material boundary,
        normal to the boundary: arcs of swept disks are stored as chords
        within ``tol`` and arcs of the tool path are swept as chords within
        ``chord_tol``; straight boundaries are exact."""
        return float(self.tol) + float(self.chord_tol)

    # ---- uniform view (legacy column API) -----------------------------------
    @property
    def cols(self) -> List[List[Interval]]:
        """Uniform-grid view: column i holds the section at ``col_z(i)``.
        Read-only; write through ``set_region`` / ``_set``."""
        if self._view_ver != self._ver or self._view is None:
            E, C = self._edges, self._cells
            out = []
            k = 0
            last = len(C) - 1
            for i in range(self.n):
                zc = self.z_min + (i + 0.5) * self.dz
                while k < last and E[k + 1] <= zc:
                    k += 1
                out.append(self._at(k, zc))
            self._view, self._view_ver = out, self._ver
        return self._view

    @cols.setter
    def cols(self, v) -> None:
        """Replace the section by uniform constant columns (zones, tests)."""
        v = list(v)
        self.n = len(v)
        self._edges = [self.z_min + i * self.dz for i in range(self.n + 1)]
        self._cells = [[(a, a, b, b, s) for a, b, s in c] for c in v]
        self._ver = getattr(self, "_ver", 0) + 1
        self._view, self._view_ver = None, -1

    def _at(self, k: int, z: float) -> List[Interval]:
        za, zb = self._edges[k], self._edges[k + 1]
        t = (z - za) / (zb - za) if zb > za else 0.5
        t = min(max(t, 0.0), 1.0)
        out = []
        for a0, a1, b0, b1, s in self._cells[k]:
            a, b = _lin(a0, a1, t), _lin(b0, b1, t)
            if b - a > 1e-12:
                out.append((a, b, s))
        return out

    def fingerprint(self) -> str:
        """Digest of the full material state."""
        import hashlib
        h = hashlib.sha1()
        h.update(repr((self.z_min, self.dz, self.held_z, self._edges)).encode())
        h.update(repr(self._cells).encode())
        return h.hexdigest()

    # ---- construction ---------------------------------------------------
    @classmethod
    def from_setup(cls, job, dz: Optional[float] = 0.05, z_window: Optional[tuple] = None) -> "Section":
        """Declared stock and blank; everything else UNKNOWN. ``dz`` is only
        the nominal grid of the uniform view (``cols``); boundaries are exact
        or within ``error_bound()`` regardless of it. ``dz=None`` picks it
        from the part length (0.01 to 0.05 mm). ``z_window`` limits the
        section to (z_lo, z_hi), e.g. for a display of the visible region."""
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
            for k in ("z", "z_front", "z_back", "z_ref"):
                if isinstance(f.params.get(k), (int, float)):
                    zs.append(f.params[k])
        z_min, z_max = min(zs) - 10.0, max(zs) + 10.0
        if z_window is not None:
            z_min, z_max = max(z_min, min(z_window)), min(z_max, max(z_window))
            if z_max - z_min < 1e-6:
                z_max = z_min + 1.0
        if dz is None:
            dz = min(0.05, max(0.01, (z_max - z_min) / 4000.0))
        sec = cls(z_min, z_max, dz)
        backs = []
        for s in decl:
            zf, zb = s.get("z_front", 0.0), s.get("z_back", 0.0)
            lo, hi = min(zf, zb), max(zf, zb)
            backs.append(lo)
            if s.get("kind") == "blank":
                ro = s["d_outer"] / 2
                ri = s.get("d_inner", 0.0) / 2
                sec.set_region(lo, hi, 0.0, R_MAX, CellState.AIR)
                sec.set_region(lo, hi, ri, ro, CellState.MATERIAL)
                sec.set_region(hi, sec._edges[-1], 0.0, R_MAX, CellState.AIR)   # in front of the face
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
        if backs and getattr(st, "held_side", "chuck") == "chuck":
            sec.held_z = min(backs)
        return sec

    def copy(self) -> "Section":
        """Independent copy. Column lists are never modified in place, so a
        copy of the outer lists is a full copy."""
        out = _copy.copy(self)
        out._edges = list(self._edges)
        out._cells = list(self._cells)
        out._view, out._view_ver = None, -1
        return out

    # ---- columns ----------------------------------------------------------
    @property
    def nf(self) -> int:
        """Number of stored columns."""
        return len(self._cells)

    def z_max_edge(self) -> float:
        """Front-most z the section covers (last column edge)."""
        return self._edges[-1]

    def _find(self, z: float) -> Optional[int]:
        """Column holding z (the right one on an edge)."""
        E = self._edges
        if z < E[0] or z >= E[-1]:
            return None
        return bisect_right(E, z) - 1

    def _range(self, z0: float, z1: float) -> Tuple[int, int]:
        """Columns overlapping [z0, z1] with positive width (k0 > k1: none)."""
        E = self._edges
        k0 = max(0, bisect_right(E, z0) - 1)
        k1 = min(len(self._cells) - 1, bisect_left(E, z1) - 1)
        return k0, k1

    def _insert_edges(self, zs) -> None:
        E = self._edges
        lo_lim, hi_lim = E[0] + EDGE_EPS, E[-1] - EDGE_EPS
        adds: List[Tuple[int, float]] = []
        for z in sorted(zs):
            if not lo_lim < z < hi_lim:
                continue
            k = bisect_right(E, z) - 1
            if z - E[k] < EDGE_EPS or E[k + 1] - z < EDGE_EPS:
                continue
            if adds and (adds[-1][0] == k and z - adds[-1][1] < EDGE_EPS):
                continue
            adds.append((k, z))
        if not adds:
            return
        C = self._cells
        k0, k1 = adds[0][0], adds[-1][0]
        ne: List[float] = []
        nc: List[List[LinIv]] = []
        j = 0
        for k in range(k0, k1 + 1):
            za, zb = E[k], E[k + 1]
            pts = [za]
            while j < len(adds) and adds[j][0] == k:
                pts.append(adds[j][1])
                j += 1
            pts.append(zb)
            cell = C[k]
            w = zb - za
            for p, q in zip(pts, pts[1:]):
                ne.append(p)
                if len(pts) == 2:
                    nc.append(cell)
                else:
                    t0, t1 = (p - za) / w, (q - za) / w
                    nc.append(_normalize([_sub(iv, t0, t1) for iv in cell]))
        E[k0:k1 + 1] = ne
        C[k0:k1 + 1] = nc
        self._ver += 1

    def coalesce(self, z0: Optional[float] = None, z1: Optional[float] = None) -> None:
        """Merge neighbouring columns whose boundaries continue as the same
        straight lines with the same states (exact to 1e-9 mm)."""
        E, C = self._edges, self._cells
        if len(C) < 2:
            return
        k0, k1 = (0, len(C) - 1) if z0 is None else self._range(z0, z1)
        k0, k1 = max(0, k0 - 1), min(len(C) - 1, k1 + 1)
        if k1 <= k0:
            return
        ne, nc = [E[k0]], [C[k0]]
        zl = E[k0]
        for k in range(k0 + 1, k1 + 1):
            prev, cur = nc[-1], C[k]
            zm, zr = E[k], E[k + 1]
            m = _join(prev, cur, zl, zm, zr)
            if m is not None:
                nc[-1] = m
                continue
            ne.append(zm)
            nc.append(cur)
            zl = zm
        if len(nc) == k1 - k0 + 1:
            return
        E[k0:k1 + 1] = ne
        C[k0:k1 + 1] = nc
        self._ver += 1

    # ---- writing -----------------------------------------------------------
    def _set_span(self, k: int, l0: float, l1: float, h0: float, h1: float, st: CellState) -> int:
        """Set the band between the straight lines lo (l0 -> l1) and hi
        (h0 -> h1) of column k to ``st``. The column is first split where
        either line crosses a stored boundary, so every piece stays a set of
        straight-bounded intervals. Returns the number of columns column k
        became."""
        if h0 - l0 <= 1e-12 and h1 - l1 <= 1e-12:
            return 1
        cell = self._cells[k]
        # no-op: already that state wherever the band has thickness
        for a0, a1, b0, b1, s in cell:
            if s is not st and _overlap_max(a0, a1, b0, b1, l0, l1, h0, h1) > 1e-12:
                break
        else:
            return 1
        ts = []
        bnds = [(iv[0], iv[1]) for iv in cell] + [(cell[-1][2], cell[-1][3])]
        for p0, p1 in bnds:
            for q0, q1 in ((l0, l1), (h0, h1)):
                t = _cross_t(p0 - q0, p1 - q1)
                if t is not None:
                    ts.append(t)
        if ts:
            E = self._edges
            za, zb = E[k], E[k + 1]
            zs = sorted({za + (zb - za) * t for t in ts})
            before = len(self._cells)
            self._insert_edges(zs)
            m = len(self._cells) - before + 1
            if m > 1:
                E = self._edges
                for j in range(k, k + m):
                    t0 = (E[j] - za) / (zb - za)
                    t1 = (E[j + 1] - za) / (zb - za)
                    self._set_plain(j, _lin(l0, l1, t0), _lin(l0, l1, t1),
                                    _lin(h0, h1, t0), _lin(h0, h1, t1), st)
                return m
        self._set_plain(k, l0, l1, h0, h1, st)
        return 1

    def _set_plain(self, k, l0, l1, h0, h1, st) -> None:
        """``_set_span`` on a column where the lines cross no boundary."""
        l0, l1 = max(l0, 0.0), max(l1, 0.0)
        h0, h1 = min(h0, R_MAX), min(h1, R_MAX)
        below, above = [], []
        for a0, a1, b0, b1, s in self._cells[k]:
            bb0, bb1 = min(b0, l0), min(b1, l1)
            if bb0 - a0 > 1e-12 or bb1 - a1 > 1e-12:
                below.append((a0, a1, max(bb0, a0), max(bb1, a1), s))
            aa0, aa1 = max(a0, h0), max(a1, h1)
            if b0 - aa0 > 1e-12 or b1 - aa1 > 1e-12:
                above.append((min(aa0, b0), min(aa1, b1), b0, b1, s))
        self._cells[k] = _normalize(below + [(l0, l1, h0, h1, st)] + above)
        self._ver += 1

    def set_region(self, z0: float, z1: float, r0: float, r1: float, st: CellState) -> None:
        """Set [z0, z1] x [r0, r1] exactly: column edges are placed at z0 and z1."""
        z0, z1 = min(z0, z1), max(z0, z1)
        self._insert_edges([z0, z1])
        E = self._edges
        k0, k1 = self._range(z0, z1)
        for k in range(k1, k0 - 1, -1):
            zc = 0.5 * (E[k] + E[k + 1])
            if z0 - 1e-12 <= zc <= z1 + 1e-12:
                self._set_span(k, r0, r0, r1, r1, st)

    # ---- uniform-grid helpers (legacy) --------------------------------------
    def _idx(self, z: float) -> Optional[int]:
        i = int(math.floor((z - self.z_min) / self.dz))
        return i if 0 <= i < self.n else None

    def col_z(self, i: int) -> float:
        return self.z_min + (i + 0.5) * self.dz

    def _set(self, i: int, r0: float, r1: float, st: CellState) -> None:
        """Set radial band [r0, r1] over uniform column i (legacy writers)."""
        z0 = self.z_min + i * self.dz
        self.set_region(z0, z0 + self.dz, r0, r1, st)

    # ---- queries --------------------------------------------------------
    def intervals_at(self, z: float) -> List[Interval]:
        """Exact radial intervals (r0, r1, state) at axial position z."""
        k = self._find(z)
        return [] if k is None else self._at(k, z)

    def state(self, z: float, r: float) -> CellState:
        for a, b, s in self.intervals_at(z):
            if a <= r < b:
                return s
        return CellState.UNKNOWN

    def radial_extent(self, z: float, side: str = "od") -> Optional[float]:
        mats = [(a, b) for a, b, s in self.intervals_at(z) if s is CellState.MATERIAL]
        if not mats:
            return None
        return max(b for _, b in mats) if side == "od" else min(a for a, _ in mats)

    def bands(self):
        """(z0, z1, [(r0, r1, state)]) per stored column, exact edges, radii
        at the column centre. ``bands_linear`` gives the boundary lines."""
        E = self._edges
        return [(E[k], E[k + 1], self._at(k, 0.5 * (E[k] + E[k + 1]))) for k in range(len(self._cells))]

    def bands_linear(self):
        """(z0, z1, [(a0, a1, b0, b1, state)]) per stored column: the lower
        and upper boundary of each interval at the left and right edge."""
        E = self._edges
        return [(E[k], E[k + 1], list(c)) for k, c in enumerate(self._cells)]

    def _material_cols(self) -> List[int]:
        return [k for k, c in enumerate(self._cells) if any(iv[4] is CellState.MATERIAL for iv in c)]

    def z_front(self) -> Optional[float]:
        m = self._material_cols()
        return self._edges[m[-1] + 1] if m else None

    def z_back(self) -> Optional[float]:
        m = self._material_cols()
        return self._edges[m[0]] if m else None

    # ---- sweeping -------------------------------------------------------
    def apply(self, moves, tool, start=None) -> List[Contact]:
        """Apply moves in order. Feed moves remove the swept nose and insert
        body; the holder and rapids remove nothing. Returns raw contacts.
        ``start`` is the pose before the first move; without it the first
        motion only sets the position."""
        from ..plan.moves import MoveKind
        cutter = tool if isinstance(tool, Cutter) else cutter_for(tool)
        contacts: List[Contact] = []
        pos = tuple(start) if start is not None else None
        zlo, zhi = math.inf, -math.inf
        for m in moves:
            if not m.is_motion() or m.end is None:
                continue
            if pos is None:
                pos = m.end
                continue
            pts = [pos, m.end]
            if m.kind in (MoveKind.ARC_CW, MoveKind.ARC_CCW) and m.center:
                from ..geometry.entities import Arc
                pts = Arc(pos, m.end, m.center, m.kind is MoveKind.ARC_CCW).sample(self.chord_tol)
            remove = m.kind is not MoveKind.RAPID and m.removes
            last = len(pts) - 2
            for s, (a, b) in enumerate(zip(pts, pts[1:])):
                # a chorded arc is swept as one polyline: disks only at its ends
                joint = pts[s - 1] if s > 0 else None
                contacts += self._sweep(a, b, cutter, remove, m.move_id, m.kind.value,
                                        getattr(m, "op_id", None), joint=joint, cap_b=(s == last))
            if remove:
                zs = [p[0] for p in pts]
                zlo, zhi = min(zlo, min(zs)), max(zhi, max(zs))
            pos = m.end
        if zhi >= zlo:
            lo, hi = cutter.z_extent()
            self.coalesce(zlo + max(lo, -50.0) - 1.0, zhi + min(hi, 50.0) + 1.0)
        return contacts

    def _disk_pieces(self, comp, a, b, joint, cap_b):
        """Convex pieces of a disk component swept along a -> b when the
        segment continues a polyline from ``joint``: the band between the
        offset lines, the wedge at the shared vertex (a polygon: the vertex
        disk minus it is a sliver of depth R (1 - cos(turn / 2)), kept within
        ``chord_tol``: on a chorded arc of radius rho that is chord_tol * R /
        rho, so it never exceeds the path's own chord sag while R <= rho) and
        the end disk only at the polyline's end. Falls back to the plain
        capsule when the turn is sharper."""
        R = comp.radius
        dz, dr = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dz, dr)
        pz, pr = a[0] - joint[0], a[1] - joint[1]
        Lp = math.hypot(pz, pr)
        if L < 1e-9 or Lp < 1e-9:
            return None
        cos_t = (dz * pz + dr * pr) / (L * Lp)
        if R * (1.0 - math.sqrt(max(0.0, (1.0 + cos_t) / 2.0))) > self.chord_tol or cos_t < 0.5:
            return None
        c = comp.center
        n1 = (-dr / L * R, dz / L * R)
        n0 = (-pr / Lp * R, pz / Lp * R)
        band = Component(comp.name, comp.removes, poly=[(c[0] - n1[0], c[1] - n1[1]), (c[0] + n1[0], c[1] + n1[1])],
                         assumed=comp.assumed)
        wedge = Component(comp.name, comp.removes, poly=[c, (c[0] + n0[0], c[1] + n0[1]), (c[0] - n0[0], c[1] - n0[1]),
                                                         (c[0] + n1[0], c[1] + n1[1]), (c[0] - n1[0], c[1] - n1[1])],
                          assumed=comp.assumed)
        out = [SweptComponent(band, a, b), SweptComponent(wedge, a, a)]
        if cap_b:
            out.append(SweptComponent(comp, b, b))
        return out

    def _sweep(self, a, b, cutter: Cutter, remove, move_id, kind, op_id=None,
               joint=None, cap_b=True) -> List[Contact]:
        """One straight segment. Cutting components meet the material as it
        was before the move and then remove their swept area. A holder on a
        cutting move is judged in order (W1-Q2): against the material removed
        *before the holder reaches each location*, by stepping along the move
        in sub-steps no longer than one nominal column, cutting first, then
        testing the holder swept over the same sub-step. Each corner of the
        holder is thus judged where it actually is, leading or trailing. The
        ordered pass runs only when the holder meets the material as it was,
        only around the columns it met."""
        out: List[Contact] = []
        cut_comps = [c for c in cutter.components if c.removes]
        hold_comps = [c for c in cutter.components if not c.removes] \
            if getattr(self, "check_holder", True) else []
        swept_cut = []
        for c in cut_comps:
            pieces = self._disk_pieces(c, a, b, joint, cap_b) if (joint is not None and c.poly is None) else None
            swept_cut += pieces if pieces is not None else [SweptComponent(c, a, b)]
        swept_hold = [SweptComponent(c, a, b) for c in hold_comps]
        pre_hold = []
        for sw in swept_hold:
            pre_hold += self._column_hits(sw, move_id, kind, op_id)
        for sw in swept_cut:
            out += self._column_hits(sw, move_id, kind, op_id)
        if not remove:
            return out + pre_hold
        if not pre_hold:
            for sw in swept_cut:
                self._cut(sw)
            return out + pre_hold
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(math.ceil(L / self.dz)))
        step = ((b[0] - a[0]) / n, (b[1] - a[1]) / n)
        first = (a[0] + step[0], a[1] + step[1])
        base_cut = [SweptComponent(c, a, first) for c in cut_comps]
        base_hold = [SweptComponent(c, a, first) for c in hold_comps]
        seen = set()
        zlo = min(h.z0 for h in pre_hold if h.z0 is not None) - self.dz
        zhi = max(h.z1 for h in pre_hold if h.z1 is not None) + self.dz
        # the ordered pass works on a scratch copy of the columns it can
        # reach, at the nominal grid: it decides only when the holder meets
        # material; the stored result is the exact cut of the whole move below
        tmp = self._window(zlo, zhi)
        for j in range(n):
            off = (step[0] * j, step[1] * j)
            for bc in base_cut:
                sw = _Shifted(bc, off)
                if sw.z1 < zlo or sw.z0 > zhi:
                    continue
                tmp._sampled_cut(sw)
            for bh in base_hold:
                sw = _Shifted(bh, off)
                if sw.z1 < zlo or sw.z0 > zhi:
                    continue
                for h in tmp._sampled_hits(sw, move_id, kind, op_id):
                    key = (round(h.z, 6), round(h.r0, 6), round(h.r1, 6), h.component)
                    if key not in seen:
                        seen.add(key)
                        h.col = None
                        out.append(h)
        for sw in swept_cut:
            self._cut(sw)
        return out

    def _window(self, zlo: float, zhi: float) -> "Section":
        """Scratch copy of [zlo, zhi] on the nominal ``dz`` grid, each column
        constant at its centre (the ordering resolution of W1-Q2)."""
        i0 = int(math.floor((zlo - self.z_min) / self.dz))
        i1 = int(math.ceil((zhi - self.z_min) / self.dz))
        out = _copy.copy(self)
        out._edges = [self.z_min + i * self.dz for i in range(i0, i1 + 1)]
        cells = []
        for i in range(i0, i1):
            zc = self.z_min + (i + 0.5) * self.dz
            k = self._find(zc)
            ivs = [] if k is None else self._at(k, zc)
            cells.append([(a, a, b, b, st) for a, b, st in ivs] or [(0.0, 0.0, R_MAX, R_MAX, CellState.UNKNOWN)])
        out._cells = cells
        out._view, out._view_ver = None, -1
        return out

    def _sampled_hits(self, sw, move_id, kind, op_id) -> List[Contact]:
        """Holder contacts sampled at column centres, the same resolution as
        ``_sampled_cut`` (scratch ordering pass only): a holder edge is not
        judged finer than the cut that cleared ahead of it."""
        out: List[Contact] = []
        E, C = self._edges, self._cells
        k0, k1 = self._range(sw.z0, sw.z1)
        for k in range(k0, k1 + 1):
            zc = 0.5 * (E[k] + E[k + 1])
            if not sw.z0 <= zc <= sw.z1:
                continue
            lo_s, hi_s = sw.lo_hi(zc)
            for a0, a1, b0, b1, st in C[k]:
                if st is CellState.AIR:
                    continue
                lo, hi = max(a0, lo_s), min(b0, hi_s)
                if hi - lo > 1e-9:
                    out.append(Contact(move_id, kind, zc, lo, hi, hi - lo, sw.comp.name, st.value,
                                       sw.comp.assumed, op_id, z0=E[k], z1=E[k + 1]))
        return out

    def _sampled_cut(self, sw) -> None:
        """Remove ``sw`` sampled at column centres (scratch ordering pass only)."""
        E = self._edges
        k0, k1 = self._range(sw.z0, sw.z1)
        for k in range(k0, k1 + 1):
            zc = 0.5 * (E[k] + E[k + 1])
            if not sw.z0 <= zc <= sw.z1:
                continue
            lo, hi = sw.lo_hi(zc)
            self._set_plain(k, lo, lo, hi, hi, CellState.AIR)

    def _cut(self, sw) -> None:
        """Remove one swept convex component. Only columns where it can meet
        non-air are touched: edges are placed there at its axial extremes,
        knots and arc chord points (so its boundaries are straight within
        each column, disk arcs as chords with a sagitta of ``tol / 2``), then
        each column's band between the boundary lines becomes air. Arc
        chords are moved out to the arc's tangent, so the removed band
        contains the swept disk: the same tool retracing its path meets no
        leftover sliver."""
        E, C = self._edges, self._cells
        k0, k1 = self._range(sw.z0, sw.z1)
        if k1 < k0:
            return
        rb_lo, rb_hi = sw.r_bounds
        AIR = CellState.AIR
        brk = sw.breaks(0.5 * self.tol)
        adds = []
        for k in range(k0, k1 + 1):
            for iv in C[k]:
                if iv[4] is not AIR and (iv[0] < rb_hi or iv[1] < rb_hi) and (iv[2] > rb_lo or iv[3] > rb_lo):
                    break
            else:
                continue
            za, zb = E[k], E[k + 1]
            i0 = bisect_right(brk, za)
            while i0 < len(brk) and brk[i0] < zb:
                adds.append(brk[i0])
                i0 += 1
        if adds:
            self._insert_edges(adds)
            E, C = self._edges, self._cells
            k0, k1 = self._range(sw.z0, sw.z1)
        curved = sw.hull is None
        chords = {}
        for k in range(k1, k0 - 1, -1):
            za, zb = E[k], E[k + 1]
            if zb <= sw.z0 + 1e-9 or za >= sw.z1 - 1e-9:
                continue
            for iv in C[k]:
                if iv[4] is not AIR and (iv[0] < rb_hi or iv[1] < rb_hi) and (iv[2] > rb_lo or iv[3] > rb_lo):
                    break
            else:
                continue
            if curved:
                l0, l1, h0, h1 = self._chord_lines(sw, brk, za, zb, chords)
            else:
                l0, h0 = sw.lo_hi(za)
                l1, h1 = sw.lo_hi(zb)
            self._set_span(k, l0, l1, h0, h1, AIR)

    @staticmethod
    def _chord_lines(sw, brk, za, zb, cache):
        """Boundary lines of a swept capsule over column [za, zb]: the
        chords between its own break points, moved out to the arc's tangent
        (so the removed band contains the swept disk), evaluated at the
        column edges. The removed region is a fixed polygon of the move
        alone, whatever edges the section already holds: applying moves one
        at a time or as a batch gives the same material."""
        i = bisect_right(brk, 0.5 * (za + zb)) - 1
        if i < 0 or i + 1 >= len(brk):
            l0, h0 = sw.lo_hi(za)
            l1, h1 = sw.lo_hi(zb)
            return l0, l1, h0, h1
        got = cache.get(i)
        if got is None:
            ba, bb = brk[i], brk[i + 1]
            l0, h0 = sw.lo_hi(ba)
            l1, h1 = sw.lo_hi(bb)
            gl, gh = sw.chord_gaps(ba, bb, (l0, h0, l1, h1))
            got = cache[i] = (ba, bb, l0 - gl, l1 - gl, h0 + gh, h1 + gh)
        ba, bb, la, lb, ha, hb = got
        w = bb - ba
        if w <= 0.0:
            return la, lb, ha, hb
        ta, tb = (za - ba) / w, (zb - ba) / w
        return (la + ta * (lb - la), la + tb * (lb - la),
                ha + ta * (hb - ha), ha + tb * (hb - ha))

    def _column_hits(self, sw, move_id, kind, op_id, window=None) -> List[Contact]:
        out: List[Contact] = []
        for k, z, lo, hi, depth, st, pa, pb in self.overlaps(sw, 1e-9, window=window, grid=True):
            out.append(Contact(move_id, kind, z, lo, hi, depth, sw.comp.name, st.value,
                               sw.comp.assumed, op_id, z0=pa, z1=pb, col=k))
        return out

    def overlaps(self, sw, eps: float, window=None, grid: bool = False):
        """Where swept convex component ``sw`` overlaps non-air: per stored
        column and interval the deepest overlap, as (column, z, r0, r1,
        depth, state). Exact for straight boundaries; arcs of swept disks
        within ``tol`` (the overlap depth is minimised over column ends,
        knots, arc chord points and the crossings between them)."""
        out = []
        E, C = self._edges, self._cells
        z0, z1 = sw.z0, sw.z1
        if window is not None:
            z0, z1 = max(z0, window[0]), min(z1, window[1])
            if z1 < z0:
                return out
        k0, k1 = self._range(z0, z1)
        if k1 < k0 and z0 == z1:
            k = self._find(z0)
            k0 = k1 = k if k is not None else 0
        rb_lo, rb_hi = sw.r_bounds
        brk = sw.breaks(0.5 * self.tol)
        for k in range(k0, k1 + 1):
            za, zb = E[k], E[k + 1]
            cell = C[k]
            cand = [iv for iv in cell if iv[4] is not CellState.AIR
                    and min(iv[0], iv[1]) < rb_hi and max(iv[2], iv[3]) > rb_lo]
            if not cand:
                continue
            lo_z, hi_z = max(za, z0), min(zb, z1)
            if hi_z < lo_z or (hi_z - lo_z < 1e-9 and z1 - z0 >= 1e-9):
                continue                    # meets the column only at its edge
            if grid and hi_z - lo_z > self.dz:
                # one report per nominal column piece (the overcut evidence
                # and contact regions are counted on that grid)
                g = self.z_min + math.floor((lo_z - self.z_min) / self.dz + 1e-9) * self.dz
                wins = []
                while g < hi_z - 1e-9:
                    a_, b_ = max(g, lo_z), min(g + self.dz, hi_z)
                    if b_ - a_ >= 1e-9:
                        wins.append((a_, b_))
                    g += self.dz
            else:
                wins = [(lo_z, hi_z)]
            for lo_z, hi_z in wins:
                self._overlap_piece(out, sw, k, za, zb, lo_z, hi_z, cand, brk, eps)
        return out

    def _overlap_piece(self, out, sw, k, za, zb, lo_z, hi_z, cand, brk, eps):
        if True:
            i0 = bisect_right(brk, lo_z)
            zs = [lo_z]
            while i0 < len(brk) and brk[i0] < hi_z:
                zs.append(brk[i0])
                i0 += 1
            if hi_z > lo_z:
                zs.append(hi_z)
            sp = [sw.lo_hi(z) for z in zs]
            w = zb - za
            for a0, a1, b0, b1, st in cand:
                best = None
                for j in range(len(zs)):
                    pts = [zs[j]]
                    if j + 1 < len(zs):
                        # crossings of a with lo and b with hi inside the piece
                        zp, zq = zs[j], zs[j + 1]
                        tp = (zp - za) / w if w > 0 else 0.0
                        tq = (zq - za) / w if w > 0 else 0.0
                        ap, aq = _lin(a0, a1, tp), _lin(a0, a1, tq)
                        bp, bq = _lin(b0, b1, tp), _lin(b0, b1, tq)
                        for f0, f1 in ((ap - sp[j][0], aq - sp[j + 1][0]), (bp - sp[j][1], bq - sp[j + 1][1])):
                            t = _cross_t(f0, f1)
                            if t is not None:
                                pts.append(zp + (zq - zp) * t)
                    for z in pts:
                        t = (z - za) / w if w > 0 else 0.0
                        a, b = _lin(a0, a1, t), _lin(b0, b1, t)
                        lo, hi = sw.lo_hi(z)
                        r0, r1 = max(a, lo), min(b, hi)
                        if r1 - r0 > eps and (best is None or r1 - r0 > best[3]):
                            best = (z, r0, r1, r1 - r0)
                if best is not None:
                    out.append((k, best[0], best[1], best[2], best[3], st, lo_z, hi_z))

    # ---- bodies, lands, outline ------------------------------------------
    def _components(self, pred) -> List[List[Tuple[int, int]]]:
        """Connected groups of intervals satisfying pred, across adjacent
        columns (joined where they overlap on the shared edge)."""
        C = self._cells
        nodes = [(i, k) for i, c in enumerate(C) for k, iv in enumerate(c) if pred(iv)]
        parent = {n: n for n in nodes}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        by_col: Dict[int, List[int]] = {}
        for i, k in nodes:
            by_col.setdefault(i, []).append(k)
        for i, ks in by_col.items():
            for k in ks:
                iv = C[i][k]
                a, b = iv[1], iv[3]                 # right edge of column i
                for k2 in by_col.get(i + 1, []):
                    jv = C[i + 1][k2]
                    if min(b, jv[2]) - max(a, jv[0]) > 1e-9:
                        ra, rb = find((i, k)), find((i + 1, k2))
                        if ra != rb:
                            parent[ra] = rb
        groups: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
        for n in nodes:
            groups.setdefault(find(n), []).append(n)
        return sorted(groups.values(), key=lambda g: min(g))

    def _touches_unknown(self, i: int, k: int) -> bool:
        C = self._cells
        cell = C[i]
        if k > 0 and cell[k - 1][4] is CellState.UNKNOWN:
            return True
        if k + 1 < len(cell) and cell[k + 1][4] is CellState.UNKNOWN:
            return True
        a0, a1, b0, b1, _ = cell[k]
        for j, (a, b) in ((i - 1, (a0, b0)), (i + 1, (a1, b1))):
            if not 0 <= j < len(C):
                continue
            for iv in C[j]:
                if iv[4] is not CellState.UNKNOWN:
                    continue
                aa, bb = (iv[1], iv[3]) if j < i else (iv[0], iv[2])
                if min(b, bb) - max(a, aa) > 1e-9:
                    return True
        return False

    def _cells_of(self, g):
        """(column, r0, r1) at column centres and the exact area of a group."""
        E, C = self._edges, self._cells
        cells, area = [], 0.0
        for i, k in g:
            a0, a1, b0, b1, _ = C[i][k]
            cells.append((i, 0.5 * (a0 + a1), 0.5 * (b0 + b1)))
            area += 0.5 * ((b0 - a0) + (b1 - a1)) * (E[i + 1] - E[i])
        return cells, area

    def bodies(self) -> List[Body]:
        """Connected material bodies. ``held`` reaches the chuck side (z at or
        behind ``held_z``, or the rearmost body when no stock says where the
        part is held); ``uncertain`` touches unknown space, so the section
        cannot prove separation; the rest are ``detached``. ``cells`` hold
        (column, r0, r1) at column centres, valid until the section changes.
        Material films no thicker than ``error_bound()`` are not bodies."""
        E, C = self._edges, self._cells
        groups = self._components(lambda iv: iv[4] is CellState.MATERIAL)
        dust = self.error_bound()
        out: List[Body] = []
        for g in groups:
            # a film no thicker than the computational error bound is not a
            # piece: whether it is joined or cut through is below resolution
            if max(max(C[i][k][2] - C[i][k][0], C[i][k][3] - C[i][k][1]) for i, k in g) <= dust:
                continue
            n = len(out)
            cells, area = self._cells_of(g)
            z0 = E[min(i for i, _ in g)]
            z1 = E[max(i for i, _ in g) + 1]
            r_min = min(min(C[i][k][0], C[i][k][1]) for i, k in g)
            r_max = max(max(C[i][k][2], C[i][k][3]) for i, k in g)
            body = Body(n, "detached", z0, z1, r_min, r_max, area, cells)
            body._members = list(g)
            if self.held_z is not None and z0 <= self.held_z + self.dz:
                body.status = "held"
            elif any(self._touches_unknown(i, k) for i, k in g):
                body.status = "uncertain"
            out.append(body)
        if self.held_z is None and out and not any(b.status == "held" for b in out):
            min(out, key=lambda b: b.z0).status = "held"
        return out

    def separate_detached(self, to: CellState = CellState.UNKNOWN) -> List[Body]:
        """Turn detached bodies into ``to`` (UNKNOWN by default: a revolved
        section cannot verify that a parted piece actually left, A4)."""
        gone = [b for b in self.bodies() if b.status == "detached"]
        touched = set()
        for b in gone:
            for i, k in b._members:
                cell = list(self._cells[i])
                a0, a1, b0, b1, _ = cell[k]
                cell[k] = (a0, a1, b0, b1, to)
                self._cells[i] = cell
                touched.add(i)
        for i in touched:
            self._cells[i] = _normalize(self._cells[i])
        if touched:
            self._ver += 1
        return gone

    def thin_lands(self, max_thickness: float) -> List[Land]:
        """Connected material whose radial thickness never exceeds max_thickness."""
        E, C = self._edges, self._cells
        out: List[Land] = []

        def thin(iv):
            return iv[4] is CellState.MATERIAL and max(iv[2] - iv[0], iv[3] - iv[1]) <= max_thickness

        for g in self._components(thin):
            ivs = [C[i][k] for i, k in g]
            out.append(Land(E[min(i for i, _ in g)], E[max(i for i, _ in g) + 1],
                            min(min(v[0], v[1]) for v in ivs), max(max(v[2], v[3]) for v in ivs),
                            max(max(v[2] - v[0], v[3] - v[1]) for v in ivs)))
        return out

    def outline(self, r_cap: Optional[float] = None) -> Dict[CellState, List[List[Tuple[float, float]]]]:
        """Closed (z, r) loops per state for display, counter-clockwise around
        the region (holes run clockwise). Space reaching R_MAX is clipped at
        ``r_cap`` (default: 5 mm above the largest finite boundary)."""
        if r_cap is None:
            finite = [max(iv[2], iv[3]) for c in self._cells for iv in c if max(iv[2], iv[3]) < R_MAX] + [1.0]
            r_cap = max(finite) + 5.0
        out: Dict[CellState, List[List[Tuple[float, float]]]] = {}
        for st in CellState:
            out[st] = self._loops(st, r_cap)
        return out

    def _clipped(self, i: int, st: CellState, r_cap: float):
        res = []
        for a0, a1, b0, b1, s in self._cells[i]:
            if s is st and min(a0, a1) < r_cap:
                res.append((min(a0, r_cap), min(a1, r_cap), min(b0, r_cap), min(b1, r_cap)))
        return res

    def _loops(self, st: CellState, r_cap: float) -> List[List[Tuple[float, float]]]:
        edges: Dict[Tuple[float, float], List[Tuple[float, float]]] = {}
        E = self._edges
        nf = len(self._cells)

        def key(p):
            return (round(p[0], 9), round(p[1], 9))

        def add(p, q):
            if key(p) != key(q):
                edges.setdefault(key(p), []).append(key(q))

        prev: List[Tuple[float, float, float, float]] = []
        for i in range(nf + 1):
            cur = self._clipped(i, st, r_cap) if i < nf else []
            zl = E[i]
            left = [(a0, b0) for a0, a1, b0, b1 in cur if b0 - a0 > 1e-12]
            right = [(a1, b1) for a0, a1, b0, b1 in prev if b1 - a1 > 1e-12]
            # vertical edges at the line z = zl: right-only parts go down, left-only go up
            for a, b in _diff(left, right):
                add((zl, b), (zl, a))
            for a, b in _diff(right, left):
                add((zl, a), (zl, b))
            if i < nf:
                zr = E[i + 1]
                for a0, a1, b0, b1 in cur:
                    add((zl, a0), (zr, a1))    # bottom runs +z
                    add((zr, b1), (zl, b0))    # top runs -z
            prev = cur
        loops = []
        while edges:
            start = next(iter(edges))
            loop = [start]
            p = start
            while True:
                nxt = edges[p].pop()
                if not edges[p]:
                    del edges[p]
                if nxt == start:
                    break
                loop.append(nxt)
                p = nxt
                if p not in edges:
                    break
            loops.append(_simplify(loop))
        return [lp for lp in loops if len(lp) >= 3]


def _overlap_max(a0, a1, b0, b1, l0, l1, h0, h1) -> float:
    """Largest thickness of [max(a, l), min(b, h)] over the column (the
    function is concave and piecewise linear: its maximum is at an end or
    where b meets h or a meets l)."""
    ts = [0.0, 1.0]
    for f0, f1 in ((b0 - h0, b1 - h1), (a0 - l0, a1 - l1)):
        t = _cross_t(f0, f1)
        if t is not None:
            ts.append(t)
    return max(min(_lin(b0, b1, t), _lin(h0, h1, t)) - max(_lin(a0, a1, t), _lin(l0, l1, t)) for t in ts)


def _join(p: List[LinIv], q: List[LinIv], zl: float, zm: float, zr: float) -> Optional[List[LinIv]]:
    """Merged column [zl, zr] of neighbours p = [zl, zm] and q = [zm, zr]
    when every boundary continues as one straight line (1e-9 mm), else None."""
    if len(p) != len(q):
        return None
    t = (zm - zl) / (zr - zl)
    out = []
    for u, v in zip(p, q):
        if u[4] is not v[4]:
            return None
        for x0, x1, y0, y1 in ((u[0], u[1], v[0], v[1]), (u[2], u[3], v[2], v[3])):
            if abs(x1 - y0) > 1e-9:
                return None
            if abs(_lin(x0, y1, t) - x1) > 1e-9 and min(x0, y1) < R_MAX:
                return None
        out.append((u[0], v[1], u[2], v[3], u[4]))
    return out


def _diff(a: List[Tuple[float, float]], b: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """1-D set difference a \\ b of sorted disjoint interval lists."""
    out = []
    for lo, hi in a:
        segs = [(lo, hi)]
        for blo, bhi in b:
            nxt = []
            for s0, s1 in segs:
                if bhi <= s0 or blo >= s1:
                    nxt.append((s0, s1))
                    continue
                if s0 < blo:
                    nxt.append((s0, blo))
                if bhi < s1:
                    nxt.append((bhi, s1))
            segs = nxt
        out += [s for s in segs if s[1] - s[0] > 1e-12]
    return out


def _simplify(loop):
    """Drop collinear vertices."""
    if len(loop) < 4:
        return loop
    out = []
    n = len(loop)
    for k in range(n):
        p, q, r = loop[k - 1], loop[k], loop[(k + 1) % n]
        if (abs(p[0] - q[0]) < 1e-12 and abs(q[0] - r[0]) < 1e-12) or \
           (abs(p[1] - q[1]) < 1e-12 and abs(q[1] - r[1]) < 1e-12):
            continue
        ux, uy, vx, vy = q[0] - p[0], q[1] - p[1], r[0] - q[0], r[1] - q[1]
        if abs(ux * vy - uy * vx) <= 1e-12 and ux * vx + uy * vy > 0:
            continue
        out.append(q)
    return out


# ---- contact regions -----------------------------------------------------

@dataclass
class ContactRegion:
    """Connected raw contacts of one move, one component and one state.
    Classified on its own: thresholds apply per region, never to a merge."""

    move_id: Optional[str]
    op_id: Optional[str]
    kind: str
    component: str
    state: str
    assumed: bool
    z0: float
    z1: float
    r0: float
    r1: float
    max_depth: float
    area: float
    contacts: List[Contact] = field(default_factory=list)

    @property
    def location(self) -> Tuple[float, float]:
        c = max(self.contacts, key=lambda c: c.depth)
        return (c.z, (c.r0 + c.r1) / 2)

    def shown(self, display_threshold: float) -> bool:
        """Display filter only. Validation always uses the raw region."""
        return self.max_depth >= display_threshold


def contact_regions(contacts: List[Contact], dz: Optional[float] = None) -> List[ContactRegion]:
    """Group raw contacts into connected regions per (move, component, state,
    kind). Within a column, overlapping or touching contacts merge (repeated
    sweeps of the same column); across adjacent columns, radial overlap joins.
    Each region is then classified on its own."""
    groups: Dict[tuple, List[Contact]] = {}
    for c in contacts:
        groups.setdefault((c.move_id, c.component, c.state, c.kind), []).append(c)
    out: List[ContactRegion] = []
    for (mid, comp, state, kind), cs in groups.items():
        if all(c.z0 is not None and c.z1 is not None for c in cs):
            cols = _exact_columns(cs)
        else:
            cols = _grid_columns(cs, dz)
        # cols: [(z0, z1, [[r0, r1, members], ...])] sorted by z0
        nodes = [(ci, k) for ci in range(len(cols)) for k in range(len(cols[ci][2]))]
        parent = {n: n for n in nodes}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        active: List[int] = []
        for ci, (z0, z1, ivs) in enumerate(cols):
            # columns that touch or overlap this one along z (exact edges)
            active = [cj for cj in active if cols[cj][1] >= z0 - 1e-9]
            for cj in active:
                nxt = cols[cj][2]
                for k, (a0, a1, _) in enumerate(ivs):
                    for jj, (b0, b1, _) in enumerate(nxt):
                        if b0 < a1 - 1e-9 and b1 > a0 + 1e-9:
                            ra, rb = find((ci, k)), find((cj, jj))
                            if ra != rb:
                                parent[ra] = rb
            active.append(ci)
        sub: Dict[tuple, List[tuple]] = {}
        for n in nodes:
            sub.setdefault(find(n), []).append(n)
        for members in sub.values():
            g: List[Contact] = []
            per_col: Dict[int, float] = {}
            area = 0.0
            for ci, k in members:
                z0, z1, ivs = cols[ci]
                r0, r1, mem = ivs[k]
                g += mem
                per_col[ci] = per_col.get(ci, 0.0) + (r1 - r0)
                area += (r1 - r0) * (z1 - z0)
            out.append(ContactRegion(mid, g[0].op_id, kind, comp, state,
                                     any(c.assumed for c in g),
                                     min(c.z for c in g), max(c.z for c in g),
                                     min(c.r0 for c in g), max(c.r1 for c in g),
                                     max(per_col.values()), area, g))
    out.sort(key=lambda r: (str(r.move_id), r.z0))
    return out


def _merge_col(cs: List[Contact]) -> List[list]:
    ivs: List[list] = []
    for c in sorted(cs, key=lambda c: c.r0):
        if ivs and c.r0 <= ivs[-1][1] + 1e-9:
            ivs[-1][1] = max(ivs[-1][1], c.r1)
            ivs[-1][2].append(c)
        else:
            ivs.append([c.r0, c.r1, [c]])
    return ivs


def _exact_columns(cs: List[Contact]):
    by: Dict[Tuple[float, float], List[Contact]] = {}
    for c in cs:
        by.setdefault((round(c.z0, 9), round(c.z1, 9)), []).append(c)
    return [(k[0], k[1], _merge_col(v)) for k, v in sorted(by.items())]


def _grid_columns(cs: List[Contact], dz: Optional[float]):
    """Contacts without column edges: columns of width ``dz`` around ``z``."""
    step = dz or _min_step(cs)
    z_ref = min(c.z for c in cs)
    by: Dict[int, List[Contact]] = {}
    for c in cs:
        by.setdefault(int(round((c.z - z_ref) / step)), []).append(c)
    out = []
    for ci in sorted(by):
        zc = z_ref + ci * step
        out.append((zc - 0.5 * step, zc + 0.5 * step, _merge_col(by[ci])))
    return out


def _min_step(cs: List[Contact]) -> float:
    zs = sorted({round(c.z, 9) for c in cs})
    gaps = [b - a for a, b in zip(zs, zs[1:]) if b - a > 1e-9]
    return min(gaps) if gaps else 0.05
