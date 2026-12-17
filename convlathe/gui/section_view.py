"""Longitudinal section view (architecture A1, A3 coordinate policy).

Scene units are millimetres with scene x = z (to the right) and scene y = -r
(radius up), so the drawing keeps the physical frame: screen reflection never
changes cutting side or arc sense. Labels show X as *diameter* in the display
units. Layers: stock bands by state, feature chains, toolpaths coloured by
purpose (selected operation highlighted), and a playback tool marker.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional

from PyQt5.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QGraphicsScene, QGraphicsView

from ..geometry.entities import Arc
from ..units import Kind, Units, from_internal

PURPOSE_COLORS = {
    "approach": "#8e44ad", "entry": "#2e86de", "cut": "#16a34a", "link": "#d97706",
    "exit": "#0891b2", "retract": "#d97706", "transfer": "#9ca3af", "park": "#9ca3af",
    "tool_change": "#9ca3af", "setup": "#9ca3af", "event": "#6b7280",
}
RAPID_COLOR = "#dc2626"
STATE_BRUSH = {
    "material": (QColor(120, 140, 165, 170), Qt.SolidPattern),
    "unknown": (QColor(230, 180, 40, 28), Qt.SolidPattern),     # hatch patterns scale badly with zoom
}
LEGEND = [("Cut", PURPOSE_COLORS["cut"]), ("Entry", PURPOSE_COLORS["entry"]),
          ("Link/retract", PURPOSE_COLORS["link"]), ("Exit", PURPOSE_COLORS["exit"]),
          ("Rapid", RAPID_COLOR), ("Transfer", PURPOSE_COLORS["transfer"])]


def _pt(p) -> QPointF:
    return QPointF(p[0], -p[1])


def nice_step(span: float, target: int = 8) -> float:
    raw = span / max(target, 1)
    if raw <= 0:
        return 1.0
    e = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * e:
            return m * e
    return 10 * e


def move_segments(moves) -> List[tuple]:
    """[(move_index, move, [pts])] for motion moves, sampled arcs, nose-centre."""
    out, pos = [], None
    for i, m in enumerate(moves):
        if not m.is_motion() or m.end is None:
            continue
        if pos is None:
            pos = m.end
            out.append((i, m, [m.end]))
            continue
        pts = [pos, m.end]
        if m.kind.value in ("arc_cw", "arc_ccw") and m.center:
            try:
                pts = Arc(pos, m.end, m.center, m.kind.value == "arc_ccw").sample(0.02)
            except Exception:
                pass
        out.append((i, m, pts))
        pos = m.end
    return out


class SectionView(QGraphicsView):
    op_picked = pyqtSignal(str)
    feature_picked = pyqtSignal(str)
    cursor_moved = pyqtSignal(float, float)      # z, r in mm

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setMouseTracking(True)
        self.setBackgroundBrush(QColor("#fbfbfa"))
        self.units = Units.MM
        self.selected_op: Optional[str] = None
        self.selected_feature: Optional[str] = None
        self._press = None
        self._fitted = False
        self.job = None
        self.plan = None
        self.section = None
        self.playback_index: Optional[int] = None
        self._segments: List[tuple] = []
        self._marker = None
        self.debug = False
        from .debug_overlay import DebugOverlay
        self.overlay = DebugOverlay(self)

    # ---- data in ------------------------------------------------------------
    def set_data(self, job, plan=None, section=None) -> None:
        self.job, self.plan, self.section = job, plan, section
        self.rebuild()

    def set_section(self, section) -> None:
        self.section = section
        self.rebuild()

    def set_debug(self, on: bool) -> None:
        """F12 visual debug overlay (display only)."""
        self.debug = bool(on)
        self.viewport().update()

    def set_findings(self, findings) -> None:
        self.overlay.findings = list(findings or [])
        if self.debug:
            self.viewport().update()

    def set_units(self, units: Units) -> None:
        self.units = units
        self.viewport().update()

    def visible_z(self) -> tuple:
        """(z_lo, z_hi) of the visible part of the section, mm."""
        r = self.mapToScene(self.viewport().rect()).boundingRect()
        return (r.left(), r.right())

    def select(self, op_id: Optional[str] = None, feature_id: Optional[str] = None) -> None:
        self.selected_op, self.selected_feature = op_id, feature_id
        self.rebuild()

    def set_playback(self, index: Optional[int]) -> None:
        self.playback_index = index
        self._draw_marker()

    # ---- extents ------------------------------------------------------------
    def _extent(self):
        zs, rs = [0.0, 5.0], [0.0, 5.0]
        job = self.job
        if job is not None:
            from ..geometry.features import feature_chain
            for f in job.features:
                try:
                    ch = feature_chain(f).chain
                    if len(ch):
                        za, zb, ra, rb = ch.bounds()
                        zs += [za, zb]
                        rs += [ra, rb]
                except Exception:
                    pass
            decl = list(job.setup.stock) + ([job.setup.blank] if job.setup.blank else [])
            for s in decl:
                zs += [s.get("z_front", 0.0), s.get("z_back", 0.0)]
                rs.append(max(s.get("d", 0.0), s.get("d_outer", 0.0), s.get("d_max", 0.0)) / 2)
        for _, m, pts in self._segments:
            if m.purpose.value in ("cut", "entry", "exit", "link"):
                for p in pts:
                    zs.append(p[0])
                    rs.append(p[1])
        return min(zs), max(zs), 0.0, max(rs)

    # ---- drawing ------------------------------------------------------------
    def rebuild(self) -> None:
        sc = self.scene()
        sc.clear()
        self._marker = None
        moves = list(getattr(self.plan, "moves", []) or [])
        self._segments = move_segments(moves)
        z0, z1, _, rmax = self._extent()
        r_cap = rmax * 1.25 + 3.0
        pad = max(5.0, 0.08 * (z1 - z0))
        sc.setSceneRect(QRectF(z0 - pad, -r_cap - pad, (z1 - z0) + 2 * pad, r_cap + 2 * pad + rmax * 0.25 + 5))
        if self.section is not None:
            self._draw_section(r_cap)
        # centre line
        cl = QPen(QColor("#555"), 0, Qt.DashDotLine)
        cl.setCosmetic(True)
        sc.addLine(z0 - pad, 0, z1 + pad, 0, cl)
        if self.job is not None:
            self._draw_features()
        self._draw_paths()
        self._draw_marker()
        if not self._fitted and self.job is not None:
            self.fit()

    def _draw_section(self, r_cap: float) -> None:
        if hasattr(self.section, "outline"):
            try:
                loops = self.section.outline(r_cap)
            except Exception:
                loops = None
            if loops is not None:
                self._draw_outline(loops)
                return
        self._draw_bands(r_cap)

    def _draw_outline(self, loops) -> None:
        """W2 ``Section.outline()``: closed (z, r) loops per state; holes run
        opposite, so an odd-even fill shows them."""
        sc = self.scene()
        for st, polys in loops.items():
            key = getattr(st, "value", st)
            if key not in STATE_BRUSH:
                continue
            path = QPainterPath()
            path.setFillRule(Qt.OddEvenFill)
            for poly in polys:
                if len(poly) < 3:
                    continue
                path.moveTo(_pt(poly[0]))
                for p in poly[1:]:
                    path.lineTo(_pt(p))
                path.closeSubpath()
            color, pattern = STATE_BRUSH[key]
            edge = QPen(color.darker(160), 0) if key == "material" else QPen(Qt.NoPen)
            item = sc.addPath(path, edge, QBrush(color, pattern))
            item.setZValue(-10)
            item.setData(0, ("stock", key))

    def _draw_bands(self, r_cap: float) -> None:
        sc = self.scene()
        paths: Dict[str, QPainterPath] = {"material": QPainterPath(), "unknown": QPainterPath()}
        run = None   # (z0, z1, intervals)

        def flush(r):
            if r is None:
                return
            za, zb, ivs = r
            for a, b, st in ivs:
                key = getattr(st, "value", st)
                if key in paths and a < r_cap:
                    paths[key].addRect(QRectF(za, -min(b, r_cap), zb - za, min(b, r_cap) - a))

        try:
            bands = self.section.bands()
        except Exception:
            return
        for za, zb, ivs in bands:
            clipped = tuple((round(a, 6), round(min(b, r_cap), 6), getattr(s, "value", s)) for a, b, s in ivs
                            if a < r_cap and getattr(s, "value", s) != "air")
            if run is not None and run[2] == clipped and abs(run[1] - za) < 1e-9:
                run = (run[0], zb, clipped)
            else:
                flush(run)
                run = (za, zb, clipped)
        flush(run)
        for key, path in paths.items():
            color, pattern = STATE_BRUSH[key]
            pen = QPen(Qt.NoPen)
            item = sc.addPath(path.simplified(), pen, QBrush(color, pattern))
            item.setZValue(-10)
            item.setData(0, ("stock", key))

    def _draw_features(self) -> None:
        from ..geometry.features import feature_chain
        sc = self.scene()
        for f in self.job.features:
            try:
                ch = feature_chain(f).chain
            except Exception:
                continue
            pts = ch.polyline(0.02) if len(ch) else []
            if len(pts) < 2:
                continue
            path = QPainterPath(_pt(pts[0]))
            for p in pts[1:]:
                path.lineTo(_pt(p))
            sel = f.id == self.selected_feature
            pen = QPen(QColor("#111" if not sel else "#e11d48"), 3 if sel else 2)
            pen.setCosmetic(True)
            it = sc.addPath(path, pen)
            it.setZValue(5)
            it.setData(0, ("feature", f.id))
            it.setToolTip(f.name or f.id)

    def _draw_paths(self) -> None:
        sc = self.scene()
        for i, m, pts in self._segments:
            if len(pts) < 2:
                continue
            rapid = m.kind.value == "rapid"
            sel = self.selected_op is not None and m.op_id == self.selected_op
            dim = self.selected_op is not None and not sel
            color = QColor(RAPID_COLOR if rapid else PURPOSE_COLORS.get(m.purpose.value, "#333"))
            if dim:
                color.setAlpha(70)
            pen = QPen(color, 2.5 if sel else 1.2, Qt.DashLine if rapid else Qt.SolidLine)
            pen.setCosmetic(True)
            path = QPainterPath(_pt(pts[0]))
            for p in pts[1:]:
                path.lineTo(_pt(p))
            it = sc.addPath(path, pen)
            it.setZValue(10 if sel else 8)
            it.setData(0, ("move", m.op_id, i))
            it.setToolTip(f"{m.move_id or i}  {m.kind.value} / {m.purpose.value}"
                          + (f"  F{m.feed:g}" if m.feed else ""))

    def _draw_marker(self) -> None:
        sc = self.scene()
        if self._marker is not None:
            sc.removeItem(self._marker)
            self._marker = None
        if self.playback_index is None or self.plan is None:
            return
        pos, op_id = None, None
        for i, m, pts in self._segments:
            if i > self.playback_index:
                break
            pos, op_id = pts[-1], m.op_id
        if pos is None:
            return
        nr = 0.4
        if self.job is not None and op_id:
            op = self.job.operation(op_id)
            t = self.job.tool(op.tool_id) if op else None
            if t and t.nose_radius:
                nr = t.nose_radius
        pen = QPen(QColor("#111"), 1.5)
        pen.setCosmetic(True)
        path = QPainterPath()
        path.addEllipse(_pt(pos), nr, nr)
        # cross hair so the marker stays visible when zoomed out
        s = max(nr * 3, 1.0)
        path.moveTo(pos[0] - s, -pos[1])
        path.lineTo(pos[0] + s, -pos[1])
        path.moveTo(pos[0], -pos[1] - s)
        path.lineTo(pos[0], -pos[1] + s)
        self._marker = sc.addPath(path, pen, QBrush(QColor(250, 204, 21, 200)))
        self._marker.setZValue(20)

    # ---- grid and labels ----------------------------------------------------
    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        step = nice_step(max(rect.width(), rect.height()) / self._unit(), 10) * self._unit()
        pen = QPen(QColor("#e5e5e0"), 0)
        painter.setPen(pen)
        x = math.floor(rect.left() / step) * step
        while x < rect.right():
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += step
        # radial grid: put lines at nice *diameter* values
        y = math.floor(rect.top() / (step / 2)) * (step / 2)
        while y < rect.bottom():
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += step / 2

    def _unit(self) -> float:
        return self.units.to_mm

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        painter.save()
        painter.resetTransform()
        vp = self.viewport().rect()
        painter.setFont(QFont("Sans", 8))
        painter.setPen(QColor("#444"))
        r = self.mapToScene(vp).boundingRect()
        step = nice_step(max(r.width(), r.height()) / self._unit(), 10) * self._unit()
        x = math.floor(r.left() / step) * step
        while x < r.right():
            px = self.mapFromScene(QPointF(x, 0)).x()
            painter.drawText(px + 2, vp.bottom() - 4, self._fmt(from_internal(x, Kind.AXIAL, self.units)))
            x += step
        y = math.floor(r.top() / (step / 2)) * (step / 2)
        while y < r.bottom():
            py = self.mapFromScene(QPointF(0, y)).y()
            dia = from_internal(-2 * y, Kind.DIAMETER, self.units)
            painter.drawText(4, py - 2, "Ø" + self._fmt(dia))
            y += step / 2
        # legend
        lx, ly = vp.right() - 120, 8
        painter.fillRect(lx - 6, ly - 4, 122, 14 * len(LEGEND) + 8, QColor(255, 255, 255, 210))
        for n, (name, col) in enumerate(LEGEND):
            pen = QPen(QColor(col), 2, Qt.DashLine if name == "Rapid" else Qt.SolidLine)
            painter.setPen(pen)
            yy = ly + 14 * n + 6
            painter.drawLine(lx, yy, lx + 22, yy)
            painter.setPen(QColor("#333"))
            painter.drawText(lx + 28, yy + 4, name)
        painter.drawText(8, 14, f"Z → right, X shown as Ø ({self.units.value})")
        painter.restore()
        if self.debug:
            self.overlay.paint(painter)

    def _fmt(self, v: float) -> str:
        s = f"{v:.3f}".rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s

    # ---- interaction --------------------------------------------------------
    def fit(self) -> None:
        z0, z1, _, rmax = self._extent()
        pad = max(3.0, 0.08 * (z1 - z0))
        self.fitInView(QRectF(z0 - pad, -rmax * 1.15 - pad, (z1 - z0) + 2 * pad, rmax * 1.15 + 2 * pad),
                       Qt.KeepAspectRatio)
        self._fitted = True

    def wheelEvent(self, ev) -> None:
        f = 1.2 if ev.angleDelta().y() > 0 else 1 / 1.2
        self.scale(f, f)

    def mousePressEvent(self, ev) -> None:
        self._press = ev.pos()
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:
        p = self.mapToScene(ev.pos())
        self.cursor_moved.emit(p.x(), -p.y())
        if self.debug:
            self.overlay.cursor = (p.x(), -p.y())
            self.viewport().update()
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:
        super().mouseReleaseEvent(ev)
        if self._press is None or (ev.pos() - self._press).manhattanLength() > 4:
            return
        hit = self._pick(ev.pos())
        if hit and hit[0] == "move" and hit[1]:
            self.op_picked.emit(hit[1])
        elif hit and hit[0] == "feature":
            self.feature_picked.emit(hit[1])

    def _pick(self, pos):
        r = 5
        for it in self.items(pos.x() - r, pos.y() - r, 2 * r, 2 * r):
            d = it.data(0)
            if d and d[0] in ("move", "feature"):
                return d
        return None
