"""Shared helpers for the operation planners (W1).

Coordinates
-----------
Planners work internally in a *cut frame* ``(w, u)``:

* ``u = s * r`` with ``s = +1`` on the OD and ``-1`` on the ID, so "up"
  (+u) is always away from the material: outward on the OD, toward the axis
  in a bore. Cutting deeper is always -u.
* ``w = h * z`` with ``h = +1`` for a right-hand tool (cuts toward the
  chuck, -Z) and ``-1`` for a left-hand tool, so the feed direction of a
  longitudinal pass is always -w.

``Frame.out(w, u)`` converts back to nose-centre ``(z, r)``. Everything the
planners return is nose-centre ``(z, r)`` mm (contracts.md).

The height field
----------------
``HeightField`` holds, on a regular w grid, the top of the material in the
cut frame (the outermost OD radius, or the innermost bore radius), as a
real-surface value ``mat`` (not dilated). ``dilate_disk`` turns a real
surface into the lowest admissible nose-centre height. This is a planar
height-field model: it cannot represent undercuts relative to the cut
direction, and it is used only to schedule passes and to keep links off
material. The section model (W2) and ``check_plan`` remain the authority.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

from ..geometry.entities import polyline_extreme_r_at_z
from ..plan.moves import Move, MoveKind, Purpose
from ..validation.findings import Finding, Severity

NEG = -1e9            # "no material here" in a height field
EPS = 1e-6


# ---------------------------------------------------------------------------
# parameters, tools, spindle
# ---------------------------------------------------------------------------

def p(op, key, default=None):
    """Operation parameter with manual overrides taking precedence (Q19)."""
    if key in op.overrides:
        return op.overrides[key]
    v = op.params.get(key, default)
    return default if v is None else v


def cycle_request(value):
    """R1 tri-state cycle selector: None = Auto, True = Request native,
    False = Explicit passes. Older jobs store "auto" (or nothing) for Auto."""
    if value is True or value is False:
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("native", "true", "yes", "1"):
            return True
        if v in ("explicit", "false", "no", "0"):
            return False
    return None


REQUEST_LABEL = {None: "Auto", True: "Native", False: "Explicit"}


def pf(op, key, default: float) -> float:
    try:
        return float(p(op, key, default))
    except (TypeError, ValueError):
        return float(default)


def tool_for(op, ctx):
    if ctx.tool is not None:
        return ctx.tool
    from ..tools.kinds import effective
    return effective(ctx.job.tool(op.tool_id))       # TE-4


def spindle_for(op, ctx) -> dict:
    sp = getattr(ctx.profile, "spindle", {}) or {}
    rpm = p(op, "rpm") or sp.get("default_rpm", 500)
    out = {"rpm": float(rpm), "css": None, "dir": "cw"}
    if sp.get("manual_speed"):
        out["advisory"] = True   # manual spindle: S is advisory (B1)
    return out


def defaults(ctx) -> dict:
    return getattr(ctx.profile, "defaults", {}) or {}


def clearances(op, ctx) -> Tuple[float, float]:
    """(radial, axial) positioning clearance in mm, radial as a radius.

    Operations covered by the shared entry approach (plan/entry.py COVERED)
    use the machine's Approach settings and their own overrides; the rest
    (drill, thread, form, Quick Moves) keep the legacy clear_* defaults so a
    shared fallback never changes them indirectly."""
    from ..plan.entry import COVERED, resolve
    if getattr(op, "type", None) in COVERED:
        s = resolve(op, getattr(ctx, "profile", None))
        return s.x_position_mm, s.z_position_mm
    d = defaults(ctx)
    return (pf(op, "clear_radial", d.get("clear_radial_mm", 1.0)),
            pf(op, "clear_axial", d.get("clear_axial_mm", 1.0)))


def refuse(op, code, msg, **kw) -> Finding:
    return Finding(code, Severity.REFUSE, msg, op_id=op.id, **kw)


def warn(op, code, msg, **kw) -> Finding:
    return Finding(code, Severity.WARNING, msg, op_id=op.id, **kw)


def info(op, code, msg, **kw) -> Finding:
    return Finding(code, Severity.INFO, msg, op_id=op.id, **kw)


def geometry_findings(op, built, feature_id=None, within=None) -> Tuple[List[Finding], bool]:
    """Findings for a built section chain: a break the build cannot make is
    refused with its remedy (``BREAK_NEXT_TO_ARC``, R7-Q4); other build
    problems stay ``GEOMETRY`` warnings. ``within(vertex index)`` limits the
    refusals to the vertices an operation actually cuts (a break outside a
    roughing Z range does not stop it). Returns ``(findings, refused)``."""
    out: List[Finding] = []
    refs = getattr(built, "refusals", [])
    refused = {m for k, m in refs if within is None or within(k)}
    outside = {m for k, m in refs if m not in refused}
    for pr in built.problems:
        if pr in outside:
            continue
        if pr in refused:
            out.append(refuse(op, "BREAK_NEXT_TO_ARC", pr, feature_id=feature_id,
                              actions=["Clear the corner", "Draw the blend as an arc span"]))
        else:
            out.append(warn(op, "GEOMETRY", pr, feature_id=feature_id))
    return out, bool(refused)


def _end_text(job, feat, first: bool, pt) -> str:
    from ..geometry.features import feature_vertices
    from ..geometry.profile import vertex_label
    from ..units import Kind, Units, display
    u = getattr(job, "units", Units.MM)
    u = u if isinstance(u, Units) else Units.parse(str(u))
    nv = len(feature_vertices(feat) or []) if feat is not None else 0
    name = (getattr(feat, "name", "") or "the feature") if feat is not None else "the feature"
    where = f"{'first' if first else 'last'} vertex {vertex_label(0 if first else nv - 1)}" if nv else \
        ("start" if first else "end")
    return (f"{name} {where} (Z{display(pt[0], Kind.AXIAL, u, unit=False)} "
            f"Ø{display(2 * pt[1], Kind.DIAMETER, u, unit=False)})")


def chain_gap_finding(op, job, prev_feat, a, next_feat, b, purpose: str) -> Optional[Finding]:
    """R7-Q5: linked features must meet within the shared joining tolerance.
    A gap is refused with its size and both endpoints, never bridged."""
    from ..geometry.entities import JOIN_TOL, dist
    from ..units import Kind, Units, display
    gap = dist(a, b)
    if gap <= JOIN_TOL:
        return None
    u = getattr(job, "units", Units.MM)
    u = u if isinstance(u, Units) else Units.parse(str(u))
    size = display(gap, Kind.LENGTH, u, decimals=u.decimals + 2)
    return refuse(op, "CHAIN_GAP",
                  f"The linked features do not join: {_end_text(job, prev_feat, False, a)} and "
                  f"{_end_text(job, next_feat, True, b)} are {size} apart (joining tolerance "
                  f"{display(JOIN_TOL, Kind.LENGTH, Units.MM, decimals=6)}). {purpose} needs one connected "
                  "chain; the gap is not bridged. Move one end onto the other, or link one feature per "
                  "operation.",
                  feature_id=getattr(next_feat, "id", None), location=(b[0], b[1]),
                  inputs={"gap_mm": round(gap, 9), "end": [round(a[0], 9), round(a[1], 9)],
                          "start": [round(b[0], 9), round(b[1], 9)],
                          "features": [getattr(prev_feat, "id", None), getattr(next_feat, "id", None)]})


# ---------------------------------------------------------------------------
# cut frame
# ---------------------------------------------------------------------------

@dataclass
class Frame:
    s: int = 1   # +1 OD, -1 ID
    h: int = 1   # +1 right-hand (cuts toward -Z), -1 left-hand

    @classmethod
    def make(cls, side: str, tool) -> "Frame":
        s = -1 if str(side).lower() == "id" else 1
        h = -1 if (tool is not None and getattr(tool, "hand", "right") == "left") else 1
        return cls(s, h)

    def out(self, w: float, u: float) -> Tuple[float, float]:
        return (self.h * w, self.s * u)

    def to_w(self, z: float) -> float:
        return self.h * z

    def to_u(self, r: float) -> float:
        return self.s * r


class MoveBuilder:
    """Accumulates nose-centre moves from cut-frame coordinates and keeps
    the current position, pass id and compensation mode."""

    def __init__(self, frame: Frame, op_id: str, comp: str = "computer"):
        self.f = frame
        self.op_id = op_id
        self.comp = comp
        self.moves: List[Move] = []
        self.pos: Optional[Tuple[float, float]] = None   # (w, u)
        self.pass_id: Optional[int] = None
        self.n_pass = 0

    def new_pass(self) -> int:
        self.n_pass += 1
        self.pass_id = self.n_pass
        return self.pass_id

    def _mv(self, kind, w, u, purpose, feed=None, center=None, tag=None):
        if self.pos is not None and abs(self.pos[0] - w) < 1e-6 and abs(self.pos[1] - u) < 1e-6 \
                and kind in (MoveKind.RAPID, MoveKind.FEED):
            return
        m = Move(kind, self.f.out(w, u), purpose, feed=feed,
                 center=self.f.out(*center) if center else None,
                 op_id=self.op_id, pass_id=self.pass_id,
                 removes=kind is not MoveKind.RAPID, comp=self.comp, tag=tag)
        self.moves.append(m)
        self.pos = (w, u)

    def rapid(self, w, u, purpose=Purpose.LINK, tag=None):
        self._mv(MoveKind.RAPID, w, u, purpose, tag=tag)

    def feed(self, w, u, feed, purpose=Purpose.CUT, tag=None):
        self._mv(MoveKind.FEED, w, u, purpose, feed=feed, tag=tag)

    def event(self, ev: dict, purpose=Purpose.EVENT):
        self.moves.append(Move(MoveKind.EVENT, None, purpose, op_id=self.op_id,
                               pass_id=self.pass_id, removes=False, event=ev, comp=self.comp))


def finish_result(res, mb: MoveBuilder):
    res.moves = mb.moves
    motion = [m for m in mb.moves if m.end is not None]
    if motion:
        res.start = motion[0].end
        res.end = motion[-1].end
    res.stats.setdefault("passes", mb.n_pass)
    res.stats.setdefault("cut_length", round(cut_length(mb.moves), 3))
    return res


def cut_length(moves: Sequence[Move]) -> float:
    total, prev = 0.0, None
    for m in moves:
        if m.end is None:
            continue
        if prev is not None and m.kind is MoveKind.FEED:
            total += math.hypot(m.end[0] - prev[0], m.end[1] - prev[1])
        prev = m.end
    return total


# ---------------------------------------------------------------------------
# depth schedules (roughing.md: equalize / maximum-first / balance-final-two)
# ---------------------------------------------------------------------------

def depth_schedule(total: float, doc: float, mode: str = "equal",
                   min_doc: float = 0.0) -> Tuple[List[float], List[str]]:
    """Return per-pass depths summing to ``total`` with none above ``doc``.

    Never consumes the finish allowance: ``total`` is measured to the leave.
    """
    notes: List[str] = []
    if total <= EPS:
        return [], notes
    if doc <= EPS:
        return [total], ["depth of cut is zero; one pass at full depth"]
    n = max(1, math.ceil(total / doc - 1e-9))
    mode = (mode or "equal").lower()
    if mode in ("equal", "equalize", "equalized"):
        out = [total / n] * n
    else:
        full = n - 1
        rem = total - full * doc
        if mode in ("max_first", "maximum_first") and (rem >= min_doc - EPS or n == 1):
            out = [doc] * full + [rem]
        else:
            if mode in ("max_first", "maximum_first"):
                notes.append(f"last pass {rem:.3f} below minimum {min_doc:.3f}: balanced the final two")
            if n == 1:
                out = [total]
            else:
                last2 = (doc + rem) / 2.0
                out = [doc] * (n - 2) + [last2, last2]
    if min_doc > EPS and min(out) < min_doc - EPS:
        notes.append(f"a pass of {min(out):.3f} is below the minimum {min_doc:.3f}: the total "
                     f"{total:.3f} cannot satisfy both maximum and minimum without consuming leave")
    return out, notes


# ---------------------------------------------------------------------------
# height field
# ---------------------------------------------------------------------------

class HeightField:
    def __init__(self, w0: float, w1: float, dw: float = 0.05):
        self.dw = dw
        self.n = max(2, int(math.ceil((w1 - w0) / dw)) + 1)
        self.w0 = w0
        self.ws = [w0 + i * dw for i in range(self.n)]

    def idx(self, w: float) -> int:
        return max(0, min(self.n - 1, int(round((w - self.w0) / self.dw))))

    def span(self, wa: float, wb: float) -> range:
        a, b = self.idx(min(wa, wb)), self.idx(max(wa, wb))
        return range(a, b + 1)

    def dilate_box(self, arr: List[float], half: float) -> List[float]:
        k = int(round(half / self.dw))
        if k <= 0:
            return list(arr)
        n = self.n
        return [max(arr[max(0, i - k):min(n, i + k + 1)]) for i in range(n)]

    def dilate_disk(self, arr: List[float], rad: float) -> List[float]:
        """Lowest nose-centre height whose disk of radius ``rad`` does not
        enter the surface ``arr`` (both in u)."""
        k = int(math.floor(rad / self.dw + 1e-9))
        offs = [(j, math.sqrt(max(0.0, rad * rad - (j * self.dw) ** 2))) for j in range(-k, k + 1)]
        n = self.n
        out = [NEG] * n
        for i in range(n):
            best = NEG
            for j, h in offs:
                q = i + j
                if 0 <= q < n:
                    v = arr[q]
                    if v > NEG / 2:
                        v += h
                        if v > best:
                            best = v
            out[i] = best
        return out

    def sweep(self, mat: List[float], pts: Sequence[Tuple[float, float]], rad: float,
              edge_up: bool = True, edge_fwd: float = 0.0) -> None:
        """Lower ``mat`` by the disk swept along polyline ``pts`` (w, u).

        ``edge_up``: the insert edge above the nose removes everything above
        the nose centre (longitudinal passes). ``edge_fwd``: the end edge
        reaches this far toward +w at the nose bottom (radial passes)."""
        k = int(math.floor(rad / self.dw + 1e-9))
        for a, b in zip(pts, pts[1:]):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            steps = max(1, int(math.ceil(L / (self.dw * 0.5))))
            for t in range(steps + 1):
                wc = a[0] + (b[0] - a[0]) * t / steps
                uc = a[1] + (b[1] - a[1]) * t / steps
                ic = (wc - self.w0) / self.dw
                for q in range(int(math.floor(ic)) - k - 1, int(math.ceil(ic)) + k + 2):
                    if not 0 <= q < self.n:
                        continue
                    dz = (q - ic) * self.dw
                    if abs(dz) > rad + 1e-7:
                        continue
                    lo = uc - math.sqrt(max(0.0, rad * rad - dz * dz))
                    if edge_up and mat[q] > lo:
                        mat[q] = lo
                if edge_fwd > 0:
                    for q in self.span(wc, wc + edge_fwd):
                        if mat[q] > uc - rad:
                            mat[q] = uc - rad

    def runs(self, pred) -> List[Tuple[int, int]]:
        out, start = [], None
        for i in range(self.n):
            if pred(i):
                if start is None:
                    start = i
            elif start is not None:
                out.append((start, i - 1))
                start = None
        if start is not None:
            out.append((start, self.n - 1))
        return out


def profile_u(hf: HeightField, frame: Frame, polylines: Iterable[Sequence[Tuple[float, float]]]
              ) -> List[Optional[float]]:
    """Finished surface in u at each grid w (None where no chain spans)."""
    pls = list(polylines)
    out: List[Optional[float]] = []
    for w in hf.ws:
        z = frame.h * w
        best = None
        for pl in pls:
            v = polyline_extreme_r_at_z(pl, z, use_max=(frame.s > 0))
            if v is None:
                continue
            u = frame.s * v
            best = u if best is None else max(best, u)
        out.append(best)
    return out


# ---------------------------------------------------------------------------
# stock
# ---------------------------------------------------------------------------

def stock_u_fn(op, ctx, frame: Frame, side: str, z_front_default: float):
    """Return (fn(z) -> u of material top or NEG, source label, finding|None).

    Order: incoming material section, operation ``stock_d``, setup blank,
    setup stock declaration. ``stock_d`` on the ID is the pilot bore."""
    mat = ctx.material
    if mat is not None:
        def f(z):
            r = mat.radial_extent(z, side)
            if r is None:
                return NEG
            return frame.s * r
        # only trust the section if it knows something in the region
        return f, "material section", None
    sd = p(op, "stock_d")
    zf_stock = p(op, "stock_z_front", z_front_default)
    if sd is None:
        blank = ctx.job.setup.blank or {}
        if side == "id":
            sd = blank.get("d_inner")
        else:
            sd = blank.get("d_outer")
        if sd is not None:
            zf_stock = blank.get("z_front", zf_stock)
            src = "setup blank"
        else:
            for st in ctx.job.setup.stock:
                if st.get("kind", "od") == side and st.get("d") is not None:
                    sd = st["d"]
                    zf_stock = st.get("z_front", zf_stock)
                    break
            src = "setup stock"
    else:
        src = "operation stock_d"
    if sd is None:
        return None, "unknown", refuse(op, "STOCK_UNKNOWN",
                                       "No material section, stock_d, blank or stock declaration: "
                                       "cannot tell where material starts.",
                                       actions=["set stock_d", "declare a blank"])
    r0 = float(sd) / 2.0
    zf = float(zf_stock)

    def g(z):
        return frame.s * r0 if z <= zf + 1e-9 else NEG
    return g, src, None


def simplify(pts: List[Tuple[float, float]], tol: float = 0.002) -> List[Tuple[float, float]]:
    """Drop points that lie within ``tol`` of the line through neighbours."""
    if len(pts) < 3:
        return list(pts)
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = out[-1], pts[i], pts[i + 1]
        L = math.hypot(c[0] - a[0], c[1] - a[1])
        if L < EPS:
            continue
        d = abs((c[0] - a[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (c[1] - a[1])) / L
        if d > tol:
            out.append(b)
    out.append(pts[-1])
    return out
