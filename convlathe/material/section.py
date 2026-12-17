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

Model: axial columns of width ``dz`` holding sorted radial intervals that cover
[0, R_MAX]. The tool is a cutter envelope (``cutter.py``): nose disk, the
insert body above the nose (so a pass leaves no ring above the nose disk) and
a holder that never removes material. Raw contacts are one per (column,
material interval, component) and are kept separate from any display
threshold (A4 error policy, P1c): a thin sliver next to a thick hit is its own
contact and its own region.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

from .cutter import Cutter, SweptComponent, cutter_for

R_MAX = 1e6  # "outward to infinity" sentinel, mm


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


Interval = Tuple[float, float, CellState]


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


class Section:
    def __init__(self, z_min: float, z_max: float, dz: float = 0.05, chord_tol: float = 0.005):
        self.z_min, self.z_max, self.dz = z_min, z_max, dz
        self.chord_tol = chord_tol
        n = max(1, int(math.ceil((z_max - z_min) / dz)))
        self.n = n
        self.held_z: Optional[float] = None  # material reaching z <= held_z is held
        # W1-Q2: holder contact testing can be switched off for the interactive
        # preview. Removal is unchanged (the holder never removes material);
        # only holder contacts are not reported. Background checks keep it on.
        self.check_holder: bool = True
        # each column: sorted, non-overlapping intervals covering [0, R_MAX]
        self.cols: List[List[Interval]] = [[(0.0, R_MAX, CellState.UNKNOWN)] for _ in range(n)]

    # ---- construction ---------------------------------------------------
    @classmethod
    def from_setup(cls, job, dz: Optional[float] = 0.05, z_window: Optional[tuple] = None) -> "Section":
        """Declared stock and blank; everything else UNKNOWN. ``dz=None``
        picks a resolution from the part length (0.01 to 0.05 mm).
        ``z_window`` limits the section to (z_lo, z_hi), e.g. for a
        high-resolution display of the visible region (L6)."""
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
                sec.set_region(hi, z_max, 0.0, R_MAX, CellState.AIR)   # in front of the face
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
        return copy.deepcopy(self)

    # ---- column helpers -------------------------------------------------
    def _idx(self, z: float) -> Optional[int]:
        i = int(math.floor((z - self.z_min) / self.dz))
        return i if 0 <= i < self.n else None

    def col_z(self, i: int) -> float:
        return self.z_min + (i + 0.5) * self.dz

    def _set(self, i: int, r0: float, r1: float, st: CellState) -> None:
        r0 = max(r0, 0.0)
        r1 = min(r1, R_MAX)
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
        out.append((r0, r1, st))
        out.sort(key=lambda t: t[0])
        merged: List[Interval] = []
        for iv in out:
            if merged and merged[-1][2] == iv[2] and abs(merged[-1][1] - iv[0]) < 1e-12:
                merged[-1] = (merged[-1][0], iv[1], iv[2])
            else:
                merged.append(iv)
        self.cols[i] = merged

    def set_region(self, z0: float, z1: float, r0: float, r1: float, st: CellState) -> None:
        i0 = max(0, int(math.floor((z0 - self.z_min) / self.dz)) - 1)
        i1 = min(self.n - 1, int(math.ceil((z1 - self.z_min) / self.dz)) + 1)
        for i in range(i0, i1 + 1):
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

    def _material_cols(self) -> List[int]:
        return [i for i, c in enumerate(self.cols) if any(s is CellState.MATERIAL for _, _, s in c)]

    def z_front(self) -> Optional[float]:
        m = self._material_cols()
        return self.z_min + (m[-1] + 1) * self.dz if m else None

    def z_back(self) -> Optional[float]:
        m = self._material_cols()
        return self.z_min + m[0] * self.dz if m else None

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
            for a, b in zip(pts, pts[1:]):
                contacts += self._sweep(a, b, cutter, remove, m.move_id, m.kind.value,
                                        getattr(m, "op_id", None))
            pos = m.end
        return contacts

    def _sweep(self, a, b, cutter: Cutter, remove, move_id, kind, op_id=None) -> List[Contact]:
        """One straight segment. Cutting components meet the material as it
        was before the move and then remove their swept area. A holder on a
        cutting move is judged in order (W1-Q2): against the material removed
        *before the holder reaches each location*, by stepping along the move
        in sub-steps no longer than half a column, cutting first, then testing
        the holder swept over the same sub-step. Each corner of the holder is
        thus judged where it actually is, leading or trailing. The ordered
        pass runs only when the holder meets the material as it was, only
        over the columns it met, in sub-steps of one column width."""
        out: List[Contact] = []
        cut_comps = [c for c in cutter.components if c.removes]
        hold_comps = [c for c in cutter.components if not c.removes] \
            if getattr(self, "check_holder", True) else []
        swept_cut = [SweptComponent(c, a, b) for c in cut_comps]
        swept_hold = [SweptComponent(c, a, b) for c in hold_comps]
        pre_hold = []
        for sw in swept_hold:
            pre_hold += self._column_hits(sw, move_id, kind, op_id)
        cuts = []
        for sw in swept_cut:
            out += self._column_hits(sw, move_id, kind, op_id, collect=cuts if remove else None)
        if not remove or not pre_hold:
            for i, r0, r1 in cuts:
                self._set(i, r0, r1, CellState.AIR)
            return out + pre_hold
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(math.ceil(L / self.dz)))
        step = ((b[0] - a[0]) / n, (b[1] - a[1]) / n)
        first = (a[0] + step[0], a[1] + step[1])
        base_cut = [SweptComponent(c, a, first) for c in cut_comps]
        base_hold = [SweptComponent(c, a, first) for c in hold_comps]
        seen = set()
        # only the columns the holder met can change their answer
        hot = sorted({int(math.floor((h.z - self.z_min) / self.dz)) for h in pre_hold})
        hot_set = set(hot)
        zlo, zhi = self.col_z(hot[0]) - self.dz, self.col_z(hot[-1]) + self.dz
        for j in range(n):
            off = (step[0] * j, step[1] * j)
            sub_cuts = []
            for bc in base_cut:
                sw = _Shifted(bc, off)
                if sw.z1 < zlo or sw.z0 > zhi:
                    continue
                self._column_hits(sw, move_id, kind, op_id, collect=sub_cuts, record=False, only=hot_set)
            for i, r0, r1 in sub_cuts:
                self._set(i, r0, r1, CellState.AIR)
            for bh in base_hold:
                sw = _Shifted(bh, off)
                if sw.z1 < zlo or sw.z0 > zhi:
                    continue
                for h in self._column_hits(sw, move_id, kind, op_id, only=hot_set):
                    key = (round(h.z, 6), round(h.r0, 6), round(h.r1, 6), h.component)
                    if key not in seen:
                        seen.add(key)
                        out.append(h)
        for i, r0, r1 in cuts:
            self._set(i, r0, r1, CellState.AIR)
        return out

    def _column_hits(self, sw, move_id, kind, op_id, collect=None, record=True, only=None) -> List[Contact]:
        out: List[Contact] = []
        i0 = max(0, int(math.floor((sw.z0 - self.z_min) / self.dz)))
        i1 = min(self.n - 1, int(math.floor((sw.z1 - self.z_min) / self.dz)))
        for i in range(i0, i1 + 1):
            if only is not None and i not in only:
                continue
            zc = self.col_z(i)
            span = sw.span(zc)
            if span is None:
                continue
            r0, r1 = max(span[0], 0.0), min(span[1], R_MAX)
            if r1 <= r0:
                continue
            if record:
                out += self._hits(i, zc, sw, r0, r1, move_id, kind, op_id)
            if collect is not None:
                collect.append((i, r0, r1))
        return out

    def _hits(self, i, zc, sw, r0, r1, move_id, kind, op_id) -> List[Contact]:
        out = []
        for aa, bb, st in self.cols[i]:
            if st is CellState.AIR:
                continue
            lo, hi = max(aa, r0), min(bb, r1)
            if hi - lo > 1e-9:
                out.append(Contact(move_id, kind, zc, lo, hi, hi - lo, sw.comp.name,
                                   st.value, sw.comp.assumed, op_id))
        return out

    # ---- bodies, lands, outline ------------------------------------------
    def _components(self, pred) -> List[List[Tuple[int, int]]]:
        """Connected groups of intervals satisfying pred, across adjacent columns."""
        nodes = [(i, k) for i, c in enumerate(self.cols) for k, iv in enumerate(c) if pred(iv)]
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
                a, b, _ = self.cols[i][k]
                for k2 in by_col.get(i + 1, []):
                    a2, b2, _ = self.cols[i + 1][k2]
                    if min(b, b2) - max(a, a2) > 1e-9:
                        ra, rb = find((i, k)), find((i + 1, k2))
                        if ra != rb:
                            parent[ra] = rb
        groups: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
        for n in nodes:
            groups.setdefault(find(n), []).append(n)
        return sorted(groups.values(), key=lambda g: min(g))

    def _touches_unknown(self, i: int, a: float, b: float) -> bool:
        for j in (i - 1, i, i + 1):
            if not 0 <= j < self.n:
                continue
            for aa, bb, s in self.cols[j]:
                if s is not CellState.UNKNOWN:
                    continue
                if j == i and (abs(bb - a) < 1e-9 or abs(aa - b) < 1e-9):
                    return True
                if j != i and min(b, bb) - max(a, aa) > 1e-9:
                    return True
        return False

    def bodies(self) -> List[Body]:
        """Connected material bodies. ``held`` reaches the chuck side (z at or
        behind ``held_z``, or the rearmost body when no stock says where the
        part is held); ``uncertain`` touches unknown space, so the section
        cannot prove separation; the rest are ``detached``."""
        groups = self._components(lambda iv: iv[2] is CellState.MATERIAL)
        out: List[Body] = []
        for n, g in enumerate(groups):
            cells = [(i, self.cols[i][k][0], self.cols[i][k][1]) for i, k in g]
            z0 = self.z_min + min(c[0] for c in cells) * self.dz
            z1 = self.z_min + (max(c[0] for c in cells) + 1) * self.dz
            body = Body(n, "detached", z0, z1, min(c[1] for c in cells), max(c[2] for c in cells),
                        sum((c[2] - c[1]) * self.dz for c in cells), cells)
            if self.held_z is not None and z0 <= self.held_z + self.dz:
                body.status = "held"
            elif any(self._touches_unknown(i, a, b) for i, a, b in cells):
                body.status = "uncertain"
            out.append(body)
        if self.held_z is None and out and not any(b.status == "held" for b in out):
            min(out, key=lambda b: b.z0).status = "held"
        return out

    def separate_detached(self, to: CellState = CellState.UNKNOWN) -> List[Body]:
        """Turn detached bodies into ``to`` (UNKNOWN by default: a revolved
        section cannot verify that a parted piece actually left, A4)."""
        gone = [b for b in self.bodies() if b.status == "detached"]
        for b in gone:
            for i, r0, r1 in b.cells:
                self._set(i, r0, r1, to)
        return gone

    def thin_lands(self, max_thickness: float) -> List[Land]:
        """Connected material whose radial thickness never exceeds max_thickness."""
        out: List[Land] = []
        for g in self._components(lambda iv: iv[2] is CellState.MATERIAL and iv[1] - iv[0] <= max_thickness):
            cells = [(i, self.cols[i][k][0], self.cols[i][k][1]) for i, k in g]
            out.append(Land(self.z_min + min(c[0] for c in cells) * self.dz,
                            self.z_min + (max(c[0] for c in cells) + 1) * self.dz,
                            min(c[1] for c in cells), max(c[2] for c in cells),
                            max(c[2] - c[1] for c in cells)))
        return out

    def outline(self, r_cap: Optional[float] = None) -> Dict[CellState, List[List[Tuple[float, float]]]]:
        """Closed (z, r) loops per state for display, counter-clockwise around
        the region (holes run clockwise). Space reaching R_MAX is clipped at
        ``r_cap`` (default: 5 mm above the largest finite boundary)."""
        if r_cap is None:
            finite = [b for c in self.cols for a, b, _ in c if b < R_MAX] + [1.0]
            r_cap = max(finite) + 5.0
        out: Dict[CellState, List[List[Tuple[float, float]]]] = {}
        for st in CellState:
            out[st] = self._loops(st, r_cap)
        return out

    def _clipped(self, i: int, st: CellState, r_cap: float) -> List[Tuple[float, float]]:
        res = []
        for a, b, s in self.cols[i]:
            if s is st and a < r_cap:
                res.append((a, min(b, r_cap)))
        return res

    def _loops(self, st: CellState, r_cap: float) -> List[List[Tuple[float, float]]]:
        edges: Dict[Tuple[float, float], List[Tuple[float, float]]] = {}

        def key(p):
            return (round(p[0], 9), round(p[1], 9))

        def add(p, q):
            if key(p) != key(q):
                edges.setdefault(key(p), []).append(key(q))

        prev: List[Tuple[float, float]] = []
        for i in range(self.n + 1):
            cur = self._clipped(i, st, r_cap) if i < self.n else []
            zl = self.z_min + i * self.dz
            # vertical edges at the line z = zl: right-only parts go down, left-only go up
            for a, b in _diff(cur, prev):
                add((zl, b), (zl, a))
            for a, b in _diff(prev, cur):
                add((zl, a), (zl, b))
            if i < self.n:
                zr = zl + self.dz
                for a, b in cur:
                    add((zl, a), (zr, a))    # bottom runs +z
                    add((zr, b), (zl, b))    # top runs -z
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
    """Drop collinear vertices (axis-aligned loops)."""
    if len(loop) < 4:
        return loop
    out = []
    n = len(loop)
    for k in range(n):
        p, q, r = loop[k - 1], loop[k], loop[(k + 1) % n]
        if (abs(p[0] - q[0]) < 1e-12 and abs(q[0] - r[0]) < 1e-12) or \
           (abs(p[1] - q[1]) < 1e-12 and abs(q[1] - r[1]) < 1e-12):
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
        step = dz or _min_step(cs)
        z_ref = min(c.z for c in cs)
        # per column: merged intervals, each with its member contacts
        cols: Dict[int, List[list]] = {}
        for c in sorted(cs, key=lambda c: (c.z, c.r0)):
            ci = int(round((c.z - z_ref) / step))
            ivs = cols.setdefault(ci, [])
            if ivs and c.r0 <= ivs[-1][1] + 1e-9:
                ivs[-1][1] = max(ivs[-1][1], c.r1)
                ivs[-1][2].append(c)
            else:
                ivs.append([c.r0, c.r1, [c]])
        nodes = [(ci, k) for ci in cols for k in range(len(cols[ci]))]
        parent = {n: n for n in nodes}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for ci, ivs in cols.items():
            nxt = cols.get(ci + 1)
            if not nxt:
                continue
            j = 0
            for k, (a0, a1, _) in enumerate(ivs):
                while j < len(nxt) and nxt[j][1] <= a0 + 1e-9:
                    j += 1
                jj = j
                while jj < len(nxt) and nxt[jj][0] < a1 - 1e-9:
                    ra, rb = find((ci, k)), find((ci + 1, jj))
                    if ra != rb:
                        parent[ra] = rb
                    jj += 1
        sub: Dict[tuple, List[tuple]] = {}
        for n in nodes:
            sub.setdefault(find(n), []).append(n)
        for members in sub.values():
            g: List[Contact] = []
            per_col: Dict[int, float] = {}
            for ci, k in members:
                r0, r1, mem = cols[ci][k]
                g += mem
                per_col[ci] = per_col.get(ci, 0.0) + (r1 - r0)
            out.append(ContactRegion(mid, g[0].op_id, kind, comp, state,
                                     any(c.assumed for c in g),
                                     min(c.z for c in g), max(c.z for c in g),
                                     min(c.r0 for c in g), max(c.r1 for c in g),
                                     max(per_col.values()), sum(per_col.values()) * step, g))
    out.sort(key=lambda r: (str(r.move_id), r.z0))
    return out


def _min_step(cs: List[Contact]) -> float:
    zs = sorted({round(c.z, 9) for c in cs})
    gaps = [b - a for a, b in zip(zs, zs[1:]) if b - a > 1e-9]
    return min(gaps) if gaps else 0.05
