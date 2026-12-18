"""Visual debug overlay for the section view (F12).

Developer and tester aid, display only: it draws what the planner, the
material model and the checks already computed, and never feeds anything
back into planning, posting or validation.

Layers (all clipped to the visible window):

* move ids at each motion end point (thinned so labels do not overlap)
* nose centre (dot) and controlled point (imaginary tip, cross) per move end,
  with the tool reference corner: the two tangent lines from the tip to the
  nose circle that LinuxCNC's orientation Q measures from
* material cells: every column of the current section and its radial
  intervals, once columns are at least a few pixels wide
* raw contacts from re-sweeping the plan (rapid, holder and unknown-state hits
  stand out from normal cutting contact)
* findings at their location, coloured by severity, with their code
* a HUD with counts and what is under the cursor
* move start points (origin of each move), the playback marker

UX1: every layer has a key entry and a toggle (``LAYERS``, View ▸ Debug
layers); hovering identifies the individual mark under the cursor (move,
nose, controlled point, cell state and extent, contact, finding, zone,
feature), and a click pins those details in the HUD until the next click or
Escape. Labels stay sparse: only move ids (thinned) and finding codes are
permanent.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen

SEVERITY_COLORS = {"info": "#2563eb", "warning": "#d97706", "acknowledge": "#c026d3", "refuse": "#dc2626"}
CELL_COLORS = {"material": "#475569", "unknown": "#ca8a04", "air": "#cbd5e1"}
CONTACT_COLORS = {"cut": QColor(22, 163, 74, 28), "rapid": QColor(220, 38, 38, 200),
                  "holder": QColor(147, 51, 234, 190), "unknown": QColor(234, 179, 8, 170)}
MAX_LABELS = 400
MAX_POINTS = 4000
MAX_COLUMNS = 800
MIN_COLUMN_PX = 6.0

# layer key -> (key label, colour, default on)
LAYERS = {
    "ids": ("move id labels", "#111827", True),
    "nose": ("nose centre (dot) and nose circle", "#1d4ed8", True),
    "tip": ("controlled point (cross)", "#ea580c", True),
    "link": ("nose → controlled point link", "#f59e0b", True),
    "refcorner": ("tool reference corner (Q tangents)", "#ea580c", True),
    "starts": ("move start (origin of each move)", "#64748b", False),
    "cells": ("material cells: material / unknown / air", "#475569", True),
    "contacts": ("contacts: cut / rapid / holder / unknown", "#dc2626", True),
    "findings": ("findings at their location", "#c026d3", True),
    "marker": ("playback marker", "#facc15", True),
}


def contact_category(c) -> str:
    if c.component == "holder":
        return "holder"
    if c.kind == "rapid":
        return "rapid"
    if c.state != "material":
        return "unknown"
    return "cut"


def tool_for_op(job, op_id):
    if job is None or not op_id:
        return None
    try:
        op = job.operation(op_id)
        return job.tool(op.tool_id) if op and op.tool_id else None
    except Exception:
        return None


def nose_and_tip(move, tool) -> Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float], float]:
    """(nose centre, controlled point, tip vector, nose radius) for a move end.
    Plan coordinates are the nose centre unless ``move.ref == "tip"``."""
    nr = float(getattr(tool, "nose_radius", 0.0) or 0.0) if tool is not None else 0.0
    vec = (0.0, 0.0)
    if tool is not None and hasattr(tool, "tip_dir"):
        try:
            vec = tool.tip_dir()
        except Exception:
            vec = (0.0, 0.0)
    off = (vec[0] * nr, vec[1] * nr)
    if tool is not None and hasattr(tool, "tip_offset"):
        try:
            off = tool.tip_offset()          # one conversion (face blades: TE-2)
        except Exception:
            pass
    z, r = move.end
    if getattr(move, "ref", "centre") == "tip":
        tip = (z, r)
        nose = (z - off[0], r - off[1])
    else:
        nose = (z, r)
        tip = (z + off[0], r + off[1])
    return nose, tip, vec, nr


def sweep_contacts(job, plan) -> List:
    """Raw contacts of every op, re-swept from the setup material in plan order
    (the same history api.section_states uses). Display only."""
    from ..material.section import Section
    from ..plan.job_planner import swept_moves
    cur = Section.from_setup(job)
    out = []
    for opr in getattr(plan, "ops", []) or []:
        tool = tool_for_op(job, opr.op_id)
        if tool is None and getattr(opr, "tool_number", None) is not None:
            tool = job.tool_by_number(opr.tool_number)
        if tool is None or not opr.moves:
            continue
        out += cur.apply(swept_moves(opr.moves), tool)
    return out


class DebugOverlay:
    """Paints the debug layers for a :class:`SectionView`."""

    def __init__(self, view) -> None:
        self.view = view
        self.findings: list = []
        self.cursor: Optional[Tuple[float, float]] = None     # scene (z, r) mm
        self._contacts = None
        self._contacts_key = None
        self.contact_error = ""
        self.layers = {k: on for k, (_l, _c, on) in LAYERS.items()}
        self.pinned: List[str] = []

    # ---- data ---------------------------------------------------------------
    def invalidate(self) -> None:
        self._contacts, self._contacts_key = None, None

    def invalidate_cells(self) -> None:
        """The shown section changed (stage or refinement)."""

    def pin_at(self, pos) -> bool:
        """Click with F12 on: pin details of what is under the cursor (UX1)."""
        p = self.view.mapToScene(pos)
        self.cursor = (p.x(), -p.y())
        self.pinned = list(self._under_cursor())[1:]
        return True

    def unpin(self) -> None:
        self.pinned = []

    def contacts(self) -> list:
        v = self.view
        key = (id(v.plan), getattr(v.job, "revision", None))
        if self._contacts_key != key:
            self._contacts_key, self._contacts, self.contact_error = key, [], ""
            if v.plan is not None and v.job is not None:
                try:
                    self._contacts = sweep_contacts(v.job, v.plan)
                except Exception as exc:     # never break the view for a debug layer
                    self.contact_error = f"{exc.__class__.__name__}: {exc}"
        return self._contacts or []

    # ---- painting -----------------------------------------------------------
    def paint(self, painter: QPainter) -> None:
        v = self.view
        vp = v.viewport().rect()
        vis = v.mapToScene(vp).boundingRect()
        px_per_mm = vp.width() / max(vis.width(), 1e-9)
        stats: Dict[str, object] = {}
        painter.save()
        painter.setTransform(v.viewportTransform())
        if self.layers.get("cells", True):
            self._paint_cells(painter, vis, px_per_mm, stats)
        if self.layers.get("contacts", True):
            self._paint_contacts(painter, vis, stats)
        painter.restore()
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.Antialiasing)
        self._paint_points(painter, vis, px_per_mm, stats)
        if self.layers.get("findings", True):
            self._paint_findings(painter, vis, stats)
        self._paint_hud(painter, vp, stats)
        painter.restore()

    def _paint_cells(self, p: QPainter, vis: QRectF, px_per_mm: float, stats) -> None:
        sec = self.view.section
        if sec is None or not hasattr(sec, "cols"):
            return
        stats["section"] = f"dz {sec.dz:g} mm, {sec.n} columns"
        col_px = sec.dz * px_per_mm
        if col_px < MIN_COLUMN_PX:
            stats["cells"] = f"zoom in to see cells ({col_px:.1f} px/column)"
            return
        i0 = max(0, int(math.floor((vis.left() - sec.z_min) / sec.dz)))
        i1 = min(sec.n - 1, int(math.ceil((vis.right() - sec.z_min) / sec.dz)))
        if i1 - i0 > MAX_COLUMNS:
            stats["cells"] = "too many columns"
            return
        r_lo, r_hi = max(0.0, -vis.bottom()), -vis.top()
        pens = {k: QPen(QColor(c), 0) for k, c in CELL_COLORS.items()}
        for pen in pens.values():
            pen.setCosmetic(True)
        p.setBrush(Qt.NoBrush)
        drawn = 0
        for i in range(i0, i1 + 1):
            z0 = sec.z_min + i * sec.dz
            for a, b, st in sec.cols[i]:
                if b < r_lo or a > r_hi:
                    continue
                key = getattr(st, "value", st)
                p.setPen(pens.get(key, pens["air"]))
                p.drawRect(QRectF(z0, -min(b, r_hi + 1.0), sec.dz, min(b, r_hi + 1.0) - max(a, r_lo - 1.0)))
                drawn += 1
        stats["cells"] = f"{drawn} intervals in {i1 - i0 + 1} columns"

    def _paint_contacts(self, p: QPainter, vis: QRectF, stats) -> None:
        cs = self.contacts()
        counts: Dict[str, int] = {}
        p.setPen(Qt.NoPen)
        dz = getattr(self.view.section, "dz", 0.05) or 0.05
        for c in cs:
            cat = contact_category(c)
            counts[cat] = counts.get(cat, 0) + 1
            if c.z < vis.left() - dz or c.z > vis.right() + dz or -c.r0 < vis.top() or -c.r1 > vis.bottom():
                continue
            p.setBrush(QBrush(CONTACT_COLORS[cat]))
            p.drawRect(QRectF(c.z - dz / 2, -c.r1, dz, max(c.r1 - c.r0, 1e-4)))
        stats["contacts"] = ", ".join(f"{k} {n}" for k, n in sorted(counts.items())) or "none"
        if self.contact_error:
            stats["contacts"] = "failed: " + self.contact_error

    def _paint_points(self, p: QPainter, vis: QRectF, px_per_mm: float, stats) -> None:
        v = self.view
        segs = [(i, m, pts) for i, m, pts in v._segments
                if vis.contains(QPointF(pts[-1][0], -pts[-1][1]))]
        stats["moves"] = f"{len(v._segments)} motion ({len(segs)} visible)"
        if len(segs) > MAX_POINTS:
            stats["points"] = f"zoom in: {len(segs)} visible end points"
            return
        tools: Dict[str, object] = {}
        nose_pen = QPen(QColor("#1d4ed8"), 1)
        tip_pen = QPen(QColor("#ea580c"), 1.4)
        link_pen = QPen(QColor(234, 88, 12, 120), 1, Qt.DotLine)
        circle_pen = QPen(QColor(29, 78, 216, 110), 1)
        font = QFont("Consolas", 7)
        p.setFont(font)
        fm = QFontMetrics(font)
        taken: List[QRectF] = []
        labels = 0
        for i, m, pts in segs:
            if m.op_id not in tools:
                tools[m.op_id] = tool_for_op(v.job, m.op_id)
            nose, tip, vec, nr = nose_and_tip(m, tools[m.op_id])
            sn = v.mapFromScene(QPointF(nose[0], -nose[1]))
            st = v.mapFromScene(QPointF(tip[0], -tip[1]))
            L = self.layers
            if L.get("starts") and len(pts) > 1:
                s0 = v.mapFromScene(QPointF(pts[0][0], -pts[0][1]))
                p.setPen(QPen(QColor(LAYERS["starts"][1]), 1))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(s0.x() - 2.5, s0.y() - 2.5, 5, 5))
            if L.get("nose", True):
                p.setPen(nose_pen)
                p.setBrush(QBrush(QColor("#1d4ed8")))
                p.drawEllipse(QPointF(sn), 2, 2)
            rad_px = nr * px_per_mm
            if rad_px >= 4 and L.get("nose", True):
                p.setBrush(Qt.NoBrush)
                p.setPen(circle_pen)
                p.drawEllipse(QPointF(sn), rad_px, rad_px)
            if nr > 0 and vec != (0.0, 0.0):
                if L.get("link", True):
                    p.setPen(link_pen)
                    p.drawLine(sn, st)
                p.setPen(tip_pen)
                if L.get("tip", True):
                    p.drawLine(st.x() - 3, st.y() - 3, st.x() + 3, st.y() + 3)
                    p.drawLine(st.x() - 3, st.y() + 3, st.x() + 3, st.y() - 3)
                # reference corner: tangents from the tip back toward the nose along Z and X
                # (screen directions follow the view transform, so +X down flips them too)
                if L.get("refcorner", True):
                    Ln = max(rad_px, 6.0)
                    if vec[0]:
                        e = v.mapFromScene(QPointF(tip[0] - vec[0] * Ln / max(px_per_mm, 1e-9), -tip[1]))
                        p.drawLine(st, e)
                    if vec[1]:
                        e = v.mapFromScene(QPointF(tip[0], -(tip[1] - vec[1] * Ln / max(px_per_mm, 1e-9))))
                        p.drawLine(st, e)
            if labels < MAX_LABELS and L.get("ids", True):
                text = m.move_id or str(i)
                rect = QRectF(sn.x() + 4, sn.y() - fm.height() - 2, fm.horizontalAdvance(text) + 4, fm.height())
                if not any(rect.intersects(t) for t in taken):
                    taken.append(rect)
                    p.fillRect(rect, QColor(255, 255, 255, 200))
                    p.setPen(QColor("#111827"))
                    p.drawText(rect, Qt.AlignCenter, text)
                    labels += 1
        stats["labels"] = f"{labels} move ids shown"

    def _paint_findings(self, p: QPainter, vis: QRectF, stats) -> None:
        v = self.view
        counts: Dict[str, int] = {}
        p.setFont(QFont("Consolas", 8, QFont.Bold))
        for f in self.findings:
            sev = getattr(f.severity, "value", str(f.severity))
            counts[sev] = counts.get(sev, 0) + 1
            loc = getattr(f, "location", None)
            if not loc or not vis.contains(QPointF(loc[0], -loc[1])):
                continue
            col = QColor(SEVERITY_COLORS.get(sev, "#111"))
            s = v.mapFromScene(QPointF(loc[0], -loc[1]))
            p.setPen(QPen(col.darker(130), 1.5))
            fill = QColor(col)
            fill.setAlpha(150)
            p.setBrush(QBrush(fill))
            d = 6
            p.drawPolygon(QPointF(s.x(), s.y() - d), QPointF(s.x() + d, s.y()),
                          QPointF(s.x(), s.y() + d), QPointF(s.x() - d, s.y()))
            p.setPen(col.darker(150))
            p.drawText(QPointF(s.x() + d + 3, s.y() + 4), f.code)
        stats["findings"] = ", ".join(f"{k} {n}" for k, n in sorted(counts.items())) or "none"

    def _under_cursor(self) -> List[str]:
        v = self.view
        if self.cursor is None:
            return ["cursor: outside view"]
        z, r = self.cursor
        out = [f"cursor: Z {z:.4f}  X(r) {r:.4f}  Ø {2 * r:.4f} mm"]
        sec = v.section
        if sec is not None and hasattr(sec, "state"):
            try:
                i = sec._idx(z)
                if i is not None:
                    for a, b, st in sec.cols[i]:
                        if a <= r < b:
                            hi = "∞" if b >= 1e5 else f"{b:.4f}"
                            out.append(f"cell: col {i} z {sec.z_min + i * sec.dz:.4f}..{sec.z_min + (i + 1) * sec.dz:.4f}"
                                       f"  {getattr(st, 'value', st)} r {a:.4f}..{hi}")
                            break
            except Exception:
                pass
        zones = v.zones
        if zones is not None:
            try:
                i = int((z - zones.z_min) // zones.dz)
                if 0 <= i < zones.n:
                    for zone, cols in zones.cols.items():
                        if any(a <= r < b for a, b in cols[i]):
                            out.append(f"zone: {zone}")
                            break
            except Exception:
                pass
        tol = 8.0 / max(abs(v.transform().m11()), 1e-9)
        for c in self.contacts() if self.layers.get("contacts", True) else []:
            if abs(c.z - z) <= max(tol, 0.03) and c.r0 - tol <= r <= c.r1 + tol:
                out.append(f"contact: {contact_category(c)} {c.component} z {c.z:.4f} r {c.r0:.4f}..{c.r1:.4f}"
                           + (f" op {c.op_id}" if getattr(c, "op_id", None) else ""))
                break
        for f in self.findings:
            loc = getattr(f, "location", None)
            if loc and math.hypot(loc[0] - z, loc[1] - r) <= tol:
                out.append(f"finding: {f.code} ({getattr(f.severity, 'value', f.severity)}): {f.message[:80]}")
                break
        try:
            for it in v.items(v.mapFromScene(QPointF(z, -r)).x() - 4, v.mapFromScene(QPointF(z, -r)).y() - 4, 8, 8):
                d = it.data(0)
                if d and d[0] == "feature" and v.job is not None:
                    f = v.job.feature(d[1])
                    if f:
                        out.append(f"feature: {f.name or f.kind} ({f.kind}, {f.side})")
                        break
        except Exception:
            pass
        best, best_d = None, None
        tol = 12.0 / max(abs(v.transform().m11()), 1e-9)   # 12 px in mm
        for i, m, pts in v._segments:
            dz, dr = pts[-1][0] - z, pts[-1][1] - r
            d = math.hypot(dz, dr)
            if d <= tol and (best_d is None or d < best_d):
                best, best_d = (i, m), d
        if best is not None:
            i, m = best
            tool = tool_for_op(v.job, m.op_id)
            nose, tip, vec, nr = nose_and_tip(m, tool)
            q = tool.q() if tool is not None and hasattr(tool, "q") else "-"
            out.append(f"move: {m.move_id or i}  {m.kind.value}/{m.purpose.value}"
                       + (f"  F{m.feed:g}" if m.feed else "") + f"  ref={m.ref} comp={m.comp}")
            out.append(f"  nose ({nose[0]:.4f}, {nose[1]:.4f})  tip ({tip[0]:.4f}, {tip[1]:.4f})")
            out.append(f"  tool {getattr(tool, 'id', '-')} Q{q} vec {vec} nr {nr:g}")
        return out

    def _paint_hud(self, p: QPainter, vp, stats) -> None:
        lines = ["VISUAL DEBUG (F12)"]
        for k in ("moves", "labels", "points", "section", "cells", "contacts", "findings"):
            if k in stats:
                lines.append(f"{k}: {stats[k]}")
        lines += self._under_cursor()
        if self.pinned:
            lines += ["── pinned (click to re-pin, Esc clears) ──"] + self.pinned
        font = QFont("Consolas", 8)
        p.setFont(font)
        fm = QFontMetrics(font)
        w = max(fm.horizontalAdvance(s) for s in lines) + 12
        h = fm.height() * len(lines) + 8
        x, y = 8, 22
        p.fillRect(QRectF(x, y, w, h), QColor(17, 24, 39, 215))
        p.setPen(QColor("#f9fafb"))
        for n, s in enumerate(lines):
            p.drawText(QPointF(x + 6, y + 4 + fm.ascent() + n * fm.height()), s)
        # key
        key = [(LAYERS[k][0] + ("" if self.layers.get(k) else "  (off)"), LAYERS[k][1]) for k in LAYERS]
        key += [("  cut contact", "#16a34a"), ("  rapid contact", "#dc2626"), ("  holder contact", "#9333ea"),
                ("  unknown contact", "#eab308"), ("  cell: material", CELL_COLORS["material"]),
                ("  cell: unknown", CELL_COLORS["unknown"]), ("  cell: air", CELL_COLORS["air"])]
        kw = max(fm.horizontalAdvance(n) for n, _c in key) + 30
        ky = y + h + 6
        p.fillRect(QRectF(x, ky, kw, 14 * len(key) + 6), QColor(255, 255, 255, 215))
        for n, (name, col) in enumerate(key):
            p.fillRect(QRectF(x + 6, ky + 5 + 14 * n, 10, 8), QColor(col))
            p.setPen(QColor("#111827"))
            p.drawText(QPointF(x + 22, ky + 13 + 14 * n), name)
