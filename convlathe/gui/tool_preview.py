"""Tool graphic that follows the editor fields (UX16).

The physical geometry is ``convlathe.tools.drawing.tool_geometry`` (no Qt;
shared with the playback tool in ``preview/tool_shape.py``). This module is
only the widget; the names below are re-exported for older imports.
"""

from __future__ import annotations

from typing import Optional

from ..tools.drawing import Marker, Prim, Pt, ToolGeometry, tool_geometry  # noqa: F401
from ..tools.orientation import tip_vector

# ---------------------------------------------------------------------------
# Qt widget
# ---------------------------------------------------------------------------

try:
    from PyQt5.QtCore import QPointF, QRectF, QSize, Qt
    from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
    from PyQt5.QtWidgets import QSizePolicy, QWidget
except ImportError:          # pragma: no cover - geometry stays importable without Qt
    QWidget = object


HOLDER_ALPHA = 56          # ~22 %: the editor holder is a faint ghost, like playback (rev 5 §F 1)


def prim_style(pr: Prim, hot: bool = False):
    """(line style, alpha) for a drawing primitive in the editor graphic.

    Rev 5 §F 1 / R8: the holder is always an assumption, so it is drawn as a
    thin, faint, solid ghost (never dashed) that keeps the insert and active
    edge dominant; editing a holder field (reach, min bore) brings it up.
    Other assumed values (an edge length, a missing reach) stay dashed, and
    the centre line is dash-dot."""
    if pr.kind == "holder":
        return "solid", 255 if hot else HOLDER_ALPHA
    if pr.kind == "center":
        return "dashdot", 255
    return ("dash" if pr.assumed else "solid"), 255


ROLE_ALIASES = {"kappa": ("kappa", "front_angle"), "style": ("insert",), "insert": ("insert",),
                "end_angle": ("usable_edge",), "mount_confirmed": ("usable_edge",),
                "face_ref": ("face_ref", "orientation"), "ref_corner": ("ref_corner", "orientation"),
                "orientation": ("orientation",), "hand": ("hand",),
                "face_d_min": ("width",), "face_d_max": ("width",),
                "reach": ("reach", "holder"), "min_bore": ("min_bore", "holder")}


class ToolPreview(QWidget):
    """QPainter drawing of the edited tool, mounted operator view."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tool_preview")
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.tool = None
        self.geom: Optional[ToolGeometry] = None
        self.x_down = False
        self.focus_key = ""
        self.setToolTip("Tool as mounted. The field you are editing is highlighted.")

    def sizeHint(self):
        return QSize(340, 260)

    def set_tool(self, tool, x_down: bool = False, units=None) -> None:
        self.tool = tool
        self.x_down = bool(x_down)
        try:
            self.geom = tool_geometry(tool, units) if tool is not None else None
        except Exception as exc:             # a half-typed tool must never break the form
            self.geom = ToolGeometry(notes=[f"cannot draw: {exc}"])
        self.update()

    def set_focus_key(self, key: str) -> None:
        self.focus_key = key or ""
        self.update()

    def _active(self) -> set:
        return set(ROLE_ALIASES.get(self.focus_key, (self.focus_key,)))

    # transform ------------------------------------------------------------
    def _fit(self):
        pts = self.geom.points() if self.geom else []
        if not pts:
            return 1.0, 0.0, 0.0
        zs, rs = [p[0] for p in pts], [p[1] for p in pts]
        w, h = max(self.width() - 60, 40), max(self.height() - 70, 40)
        s = min(w / max(max(zs) - min(zs), 1e-3), h / max(max(rs) - min(rs), 1e-3))
        return s, (min(zs) + max(zs)) / 2, (min(rs) + max(rs)) / 2

    def _map(self, p: Pt, fit) -> "QPointF":
        s, cz, cr = fit
        sy = 1.0 if self.x_down else -1.0
        return QPointF(self.width() / 2 + (p[0] - cz) * s, self.height() / 2 - 8 + sy * (p[1] - cr) * s)

    def paintEvent(self, _ev) -> None:
        from . import theme
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(t.view_bg))
        if not self.geom:
            p.setPen(QColor(t.muted))
            p.drawText(self.rect(), Qt.AlignCenter, "No tool")
            return
        fit = self._fit()
        active = self._active()
        accent, text, muted, faint = QColor(t.accent), QColor(t.text), QColor(t.muted), QColor(t.faint)
        font = QFont(self.font())
        font.setPointSizeF(8.5)
        p.setFont(font)
        order = {"center": 0, "holder": 1, "body": 2, "edge": 3, "usable": 4, "arc": 5, "dim": 6}
        for pr in sorted(self.geom.prims, key=lambda x: order.get(x.kind, 9)):
            hot = pr.role in active
            if pr.kind in ("arc", "dim", "usable") and not hot and pr.kind != "usable" and pr.role != "hand":
                if pr.role not in ("width", "reach", "diameter"):
                    continue                  # angle arcs / minor dims only when focused
            col = accent if hot else {"holder": QColor(t.muted), "center": faint, "dim": muted,
                                      "arc": muted, "usable": QColor(t.ok)}.get(pr.kind, text)
            style, alpha = prim_style(pr, hot)
            if alpha < 255:
                col = QColor(col)
                col.setAlpha(alpha)
            pen = QPen(col)
            pen.setWidthF(2.4 if hot else (1.6 if pr.kind in ("edge", "body", "usable") else 1.0))
            pen.setCosmetic(True)
            pen.setStyle({"dash": Qt.DashLine, "dashdot": Qt.DashDotLine}.get(style, Qt.SolidLine))
            p.setPen(pen)
            if pr.pts:
                poly = QPolygonF([self._map(q, fit) for q in pr.pts])
                if pr.kind == "body":
                    fill = QColor(t.part_fill if not hot else t.accent)
                    fill.setAlpha(90 if not hot else 120)
                    path = QPainterPath()
                    path.addPolygon(poly)
                    path.closeSubpath()
                    p.fillPath(path, fill)
                if pr.closed:
                    p.drawPolygon(poly)
                else:
                    p.drawPolyline(poly)
            if pr.label and pr.label_at is not None and (hot or pr.kind == "dim"):
                at = self._map(pr.label_at, fit)
                p.setPen(accent if hot else muted)
                p.drawText(QRectF(at.x() - 70, at.y() - 16, 140, 14), Qt.AlignCenter, pr.label)
        threaded = any(m.kind == "thread_point" for m in self.geom.markers)
        for m in self.geom.markers:
            hot = m.role in active
            at = self._map(m.at, fit)
            if m.kind == "tip" and threaded:
                # generic Q marker: diagnostic only for a thread tool (Preview B)
                p.setPen(QPen(muted, 1, Qt.DotLine))
                p.drawEllipse(at, 2.5, 2.5)
            elif m.kind in ("tip", "thread_point"):
                col = QColor(t.warn) if not hot else accent
                p.setPen(QPen(col, 2))
                p.drawLine(QPointF(at.x() - 6, at.y()), QPointF(at.x() + 6, at.y()))
                p.drawLine(QPointF(at.x(), at.y() - 6), QPointF(at.x(), at.y() + 6))
                p.drawEllipse(at, 3.5, 3.5)
                p.drawText(QPointF(at.x() + 7, at.y() - 5),
                           m.label + (" (programmed)" if m.kind == "thread_point" else " controlled point"))
            elif m.kind == "nose":
                p.setPen(QPen(muted if not hot else accent, 1))
                p.setBrush(muted if not hot else accent)
                p.drawEllipse(at, 2.0, 2.0)
                p.setBrush(Qt.NoBrush)
            elif m.kind == "ref":
                col = accent if hot else QColor(t.info)
                p.setPen(QPen(col, 2))
                p.drawRect(QRectF(at.x() - 4, at.y() - 4, 8, 8))
                if hot:
                    p.drawText(QPointF(at.x() + 7, at.y() + 14), m.label)
        self._legend(p, t)
        if self.geom.notes:
            p.setPen(QColor(t.warn))
            p.drawText(QRectF(8, self.height() - 34, self.width() - 16, 14), Qt.AlignLeft,
                       "Assumed: " + ", ".join(self.geom.notes) + " (dashed)")
        p.end()

    def _legend(self, p, t) -> None:
        """Axes in the corner and a small Q reference chart (mounted view)."""
        x0, y0 = 14, self.height() - 14
        p.setPen(QPen(QColor(t.axis), 1.2))
        p.drawLine(x0, y0, x0 + 26, y0)
        p.drawText(x0 + 29, y0 + 4, "+Z")
        if self.x_down:
            p.drawText(x0 + 52, y0 + 4, "+X ↓ toward operator")
        else:
            p.drawLine(x0, y0, x0, y0 - 26)
            p.drawText(x0 - 4, y0 - 30, "+X")
        # Q chart
        cx, cy, R = self.width() - 34, 34, 18
        p.setPen(QPen(QColor(t.faint), 1))
        p.drawEllipse(QPointF(cx, cy), R * 0.55, R * 0.55)
        q = self.geom.q if self.geom else 9
        for qq in range(1, 10):
            tz, tr = tip_vector(qq)
            sy = 1 if self.x_down else -1
            at = QPointF(cx + tz * R, cy + sy * tr * R)
            on = qq == q or (qq == 9 and q == 0)
            p.setPen(QPen(QColor(t.accent if on else t.muted), 1))
            p.setBrush(QColor(t.accent) if on else Qt.NoBrush)
            p.drawEllipse(at, 2.6, 2.6)
            p.setBrush(Qt.NoBrush)
        p.setPen(QColor(t.muted))
        p.drawText(QRectF(cx - 40, cy + R + 2, 80, 14), Qt.AlignCenter, f"Q{q}")
