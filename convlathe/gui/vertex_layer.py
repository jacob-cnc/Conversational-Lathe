"""Vertex overlay of the section view (UX review 5.2 §3 B, rev 5 R7).

Display and picking only; the document is changed by the form.

* While a profile feature is being edited: small outlined dots on the
  active side's vertices (6 px, pick radius 12 px), the selected row's point
  and adjoining spans highlighted, IDs on hover / selection or always with
  *Show IDs*. A broken corner stays pickable on its drawn bevel or radius as
  well as at the original intersection. Generated tangent points are never
  dots. Overlapping dots are offered as a short list (row, Z, Ø).
* Draft geometry (an unaccepted chamfer, radius or arc) drawn dashed, and
  the arc candidates for To next with travel arrows; a click picks one.
* A selected OD / ID Profile toolpath: its resolved profile extent, and the
  finish extent when narrower, with labelled endpoints. A previewed range
  (Continue profile) and a split's lost span are drawn the same way.

Everything is hidden during playback. Paints in viewport pixels from
``SectionView.drawForeground``, so dot size does not change with zoom and
machine direction is preserved when the view flips (+X down).
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainterPath, QPen, QPolygonF

from . import theme

DOT_PX = 6.0
DOT_SEL_PX = 9.0
PICK_PX = 12.0
OVERLAP_PX = 3.0
CURVE_PICK_PX = 7.0


def _qc(hex_: str, alpha: int = 255) -> QColor:
    c = QColor(hex_)
    c.setAlpha(alpha)
    return c


class VertexLayer:
    def __init__(self, view):
        self.view = view
        self.show_dots = True
        self.show_ids = False
        self.feature_id: Optional[str] = None      # profile being edited
        self.op_id: Optional[str] = None           # selected profile toolpath (extent highlight)
        self.selected: Optional[int] = None
        self.hover: Optional[int] = None
        self.draft: Optional[list] = None          # vertex dicts of an unaccepted edit
        self.candidates: list = []                 # geometry.vertex_edit.ArcCandidate
        self.chosen: Optional[tuple] = None
        self.preview_range: Optional[Tuple[str, int, int]] = None   # (feature id, a, b)
        self.lost_span: Optional[Tuple[str, int, int]] = None

    # ---- state ------------------------------------------------------------------
    def _feature(self):
        job = self.view.job
        f = job.feature(self.feature_id) if job is not None and self.feature_id else None
        return f if f is not None and f.kind == "profile" else None

    def select_item(self, op_id, feature_id) -> None:
        if feature_id != self.feature_id:
            self.selected = self.hover = None
            self.draft, self.candidates, self.chosen = None, [], None
        self.feature_id = feature_id
        self.op_id = op_id
        if op_id is None:
            self.preview_range = None

    def active(self) -> bool:
        return self.view.playback_index is None

    def verts(self) -> list:
        f = self._feature()
        return list(f.params.get("vertices", [])) if f is not None else []

    def _update(self) -> None:
        self.view.viewport().update()

    def set_selected(self, i: Optional[int]) -> None:
        self.selected = i
        self._update()

    def set_draft(self, verts: Optional[list]) -> None:
        self.draft = verts
        self._update()

    def set_candidates(self, cands, chosen=None) -> None:
        self.candidates, self.chosen = list(cands or []), chosen
        self._update()

    def set_preview_range(self, rng) -> None:
        self.preview_range = rng
        self._update()

    def set_lost_span(self, rng) -> None:
        self.lost_span = rng
        self._update()

    # ---- geometry in viewport pixels ------------------------------------------------
    def _px(self, z: float, r: float) -> QPointF:
        return QPointF(self.view.mapFromScene(QPointF(z, -r)))

    def dot_points(self) -> List[Tuple[int, QPointF]]:
        out = []
        for i, v in enumerate(self.verts()):
            try:
                out.append((i, self._px(float(v["z"]), float(v["d"]) / 2.0)))
            except (KeyError, TypeError, ValueError):
                continue
        return out

    def _tagged(self, verts):
        from ..geometry.profile import Vertex, build_chain_tagged
        try:
            br, tags = build_chain_tagged([Vertex.from_dict(v) for v in verts])
        except Exception:
            return []
        return list(zip(br.chain.segs, tags))

    def _poly(self, seg, tol=0.01) -> List[QPointF]:
        return [self._px(p[0], p[1]) for p in seg.sample(tol)]

    # ---- picking ---------------------------------------------------------------------
    def pick(self, pos) -> List[int]:
        """Vertex rows under ``pos`` (nearest first). Empty when the overlay is
        hidden or nothing is close. Points overlapping the nearest one come
        with it so the caller can offer a list."""
        if not self.active() or self._feature() is None:
            return []
        p = QPointF(pos)
        near = []
        if self.show_dots:
            for i, q in self.dot_points():
                d = math.hypot(q.x() - p.x(), q.y() - p.y())
                if d <= PICK_PX:
                    near.append((d, i, q))
        if near:
            near.sort(key=lambda t: t[0])
            _d0, i0, q0 = near[0]
            return [i0] + [i for _d, i, q in near[1:]
                           if math.hypot(q.x() - q0.x(), q.y() - q0.y()) <= OVERLAP_PX]
        # a broken corner stays pickable on its drawn bevel or radius
        for seg, (kind, k) in self._tagged(self.verts()):
            if kind == "break" and _near_poly(self._poly(seg), p, CURVE_PICK_PX):
                return [k]
        return []

    def pick_candidate(self, pos) -> Optional[tuple]:
        if not self.active() or not self.candidates:
            return None
        p = QPointF(pos)
        best = None
        for c in self.candidates:
            d = _poly_dist(self._poly(c.arc, 0.02), p)
            if d <= CURVE_PICK_PX and (best is None or d < best[0]):
                best = (d, c.key)
        return best[1] if best else None

    # ---- painting -----------------------------------------------------------------------
    def paint(self, painter) -> None:
        if not self.active() or self.view.job is None:
            return
        t = theme.current()
        painter.save()
        painter.setRenderHint(painter.Antialiasing, True)
        self._paint_extent(painter, t)
        f = self._feature()
        if f is not None:
            verts = list(f.params.get("vertices", []))
            self._paint_lost(painter, t, verts)
            self._paint_selection(painter, t, verts)
            if self.draft is not None:
                pen = QPen(_qc(t.accent), 2.0, Qt.DashLine)
                painter.setPen(pen)
                for seg, _tag in self._tagged(self.draft):
                    painter.drawPolyline(QPolygonF(self._poly(seg)))
            self._paint_candidates(painter, t)
            if self.show_dots:
                self._paint_dots(painter, t, verts)
            elif self.selected is not None:
                self._paint_labels(painter, t, verts, only=(self.selected,))
        painter.restore()

    def _paint_dots(self, painter, t, verts) -> None:
        for i, q in self.dot_points():
            sel = i == self.selected
            hov = i == self.hover
            r = (DOT_SEL_PX if sel else DOT_PX) / 2
            painter.setPen(QPen(_qc(t.accent if (sel or hov) else t.feature), 1.4))
            painter.setBrush(_qc(t.accent) if sel else _qc(t.view_bg))
            painter.drawEllipse(q, r, r)
        only = None if self.show_ids else tuple(k for k in (self.selected, self.hover) if k is not None)
        self._paint_labels(painter, t, verts, only)

    def _paint_labels(self, painter, t, verts, only=None) -> None:
        from ..geometry.profile import vertex_label
        painter.setFont(QFont(painter.font().family(), max(8, int(round(theme.scale().plot)))))
        for i, q in self.dot_points():
            if only is not None and i not in only:
                continue
            painter.setPen(_qc(t.accent if i == self.selected else t.label))
            painter.drawText(QPointF(q.x() + 6, q.y() - 6), vertex_label(i))

    def _paint_selection(self, painter, t, verts) -> None:
        i = self.selected
        if i is None or not 0 <= i < len(verts):
            return
        pen = QPen(_qc(t.accent, 170), 4.0)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        for seg, (kind, k) in self._tagged(verts):
            if (kind == "span" and k in (i - 1, i)) or (kind == "break" and k == i):
                painter.drawPolyline(QPolygonF(self._poly(seg)))
        if not self.show_dots:
            v = verts[i]
            q = self._px(float(v["z"]), float(v["d"]) / 2)
            painter.setBrush(_qc(t.accent))
            painter.drawEllipse(q, DOT_SEL_PX / 2, DOT_SEL_PX / 2)

    def _paint_candidates(self, painter, t) -> None:
        for c in self.candidates:
            chosen = c.key == self.chosen
            pen = QPen(_qc(t.accent if chosen else t.feature_sel, 255 if chosen else 140),
                       3.0 if chosen else 1.6, Qt.SolidLine if chosen else Qt.DashLine)
            painter.setPen(pen)
            pts = self._poly(c.arc, 0.02)
            painter.drawPolyline(QPolygonF(pts))
            _arrow(painter, pts, pen.color())

    def _range_path(self, fid, a, b):
        from ..geometry.features import extent_chain
        f = self.view.job.feature(fid) if fid else None
        if f is None:
            return []
        try:
            ch = extent_chain(f, a, b).chain
        except Exception:
            return []
        return [self._poly(s) for s in ch.segs]

    def _paint_range(self, painter, polys, color, width, style=Qt.SolidLine) -> None:
        pen = QPen(color, width, style)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        for pts in polys:
            painter.drawPolyline(QPolygonF(pts))

    def _paint_extent(self, painter, t) -> None:
        job = self.view.job
        op = job.operation(self.op_id) if self.op_id else None
        from ..model.profile_op import PROFILE_TYPE
        if op is not None and op.type == PROFILE_TYPE:
            from ..model import extent as mx
            r = mx.resolve(op, job)
            if r.n and r.ok:
                self._paint_range(painter, self._range_path(r.feature_id, r.start, r.end), _qc(t.accent, 150), 8.0)
                if not r.finish_same:
                    self._paint_range(painter, self._range_path(r.feature_id, r.finish_start, r.finish_end),
                                      _qc(t.paths.get("cut", t.ok), 230), 2.5)
                self._paint_ends(painter, t, r.feature_id, (r.start, r.end))
        if self.preview_range is not None:
            fid, a, b = self.preview_range
            self._paint_range(painter, self._range_path(fid, a, b), _qc(t.feature_sel, 200), 4.0, Qt.DashLine)
            self._paint_ends(painter, t, fid, (a, b))

    def _paint_lost(self, painter, t, verts) -> None:
        if self.lost_span is None or self.lost_span[0] != self.feature_id:
            return
        _fid, a, b = self.lost_span
        pen = QPen(_qc(t.error), 4.0, Qt.DashLine)
        painter.setPen(pen)
        for seg, (kind, k) in self._tagged(verts):
            if (kind == "span" and k == a) or (kind == "break" and k in (a, b)):
                painter.drawPolyline(QPolygonF(self._poly(seg)))

    def _paint_ends(self, painter, t, fid, idx) -> None:
        from ..geometry.features import feature_vertices
        from ..geometry.profile import vertex_label
        f = self.view.job.feature(fid)
        vd = feature_vertices(f) if f is not None else None
        if not vd:
            return
        painter.setFont(QFont(painter.font().family(), max(8, int(round(theme.scale().plot)))))
        for i in idx:
            if i is None or not 0 <= i < len(vd):
                continue
            q = self._px(float(vd[i]["z"]), float(vd[i]["d"]) / 2)
            painter.setPen(QPen(_qc(t.accent), 1.5))
            painter.setBrush(_qc(t.view_bg))
            painter.drawEllipse(q, DOT_SEL_PX / 2, DOT_SEL_PX / 2)
            painter.setPen(_qc(t.accent))
            painter.drawText(QPointF(q.x() + 7, q.y() - 7), vertex_label(i))


def _seg_dist(p: QPointF, a: QPointF, b: QPointF) -> float:
    dx, dy = b.x() - a.x(), b.y() - a.y()
    L = dx * dx + dy * dy
    if L <= 1e-12:
        return math.hypot(p.x() - a.x(), p.y() - a.y())
    u = max(0.0, min(1.0, ((p.x() - a.x()) * dx + (p.y() - a.y()) * dy) / L))
    return math.hypot(p.x() - (a.x() + u * dx), p.y() - (a.y() + u * dy))


def _poly_dist(pts: List[QPointF], p: QPointF) -> float:
    if not pts:
        return float("inf")
    if len(pts) == 1:
        return math.hypot(p.x() - pts[0].x(), p.y() - pts[0].y())
    return min(_seg_dist(p, a, b) for a, b in zip(pts, pts[1:]))


def _near_poly(pts, p, tol) -> bool:
    return _poly_dist(pts, p) <= tol


def _arrow(painter, pts: List[QPointF], color: QColor) -> None:
    """Travel arrow at the middle of a candidate, pointing start -> end."""
    if len(pts) < 2:
        return
    k = max(1, len(pts) // 2)
    a, b = pts[k - 1], pts[k]
    ang = math.atan2(b.y() - a.y(), b.x() - a.x())
    s = 7.0
    tip = b
    l = QPointF(tip.x() - s * math.cos(ang - 0.45), tip.y() - s * math.sin(ang - 0.45))
    r = QPointF(tip.x() - s * math.cos(ang + 0.45), tip.y() - s * math.sin(ang + 0.45))
    painter.setPen(QPen(color, 1.4))
    painter.setBrush(color)
    painter.drawPolygon(QPolygonF([tip, l, r]))
