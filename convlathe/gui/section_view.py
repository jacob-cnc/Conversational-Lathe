"""Longitudinal section view (architecture A1, A3; UX3, UX4, UX5, UX8).

Scene units are millimetres with scene x = z and scene y = -r. The
operator view is one invertible view transform: on a profile with
``display["x_down"]`` (Industry ZX) the view flips Y so +X is drawn down,
toward the operator. Rendering, picking, the F12 overlay and playback all go
through the same transform; labels are painted upright in viewport space, and
machine arc semantics never change (geometry stays (z, r)).

Layers (each can be toggled, see ``LAYERS``):

* zones from :func:`convlathe.geometry.part.part_zones`: declared stock to
  remove, finish allowance of the selected operation, residual after the
  stage, the finished part (target), overcut, and an optional hatch for
  undeclared space (hidden by default: an empty job shows grid, origin and
  centre line only);
* a faint mirrored half so the part reads as a full silhouette (no stock,
  cuts or toolpaths are added by mirroring; ``half_section`` turns it off);
* feature chains, toolpaths coloured by purpose (rapids dashed), the
  playback marker.

Navigation: left-click selects, left-drag on empty space or middle-drag
pans (even when the part fits), wheel zooms at the cursor, F or a middle
double-click fits, right-click asks for context actions, Escape cancels a
pan. The cursor is the normal arrow; a closed hand only while panning. Edits
never move the view.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from typing import Dict, List, Optional

from PyQt5.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QTransform
from PyQt5.QtWidgets import QGraphicsItemGroup, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView

from ..geometry.entities import Arc
from ..units import Kind, Units, from_internal
from . import theme

# kept for compatibility with older imports; colours now come from the theme
PURPOSE_COLORS = dict(theme.LIGHT.paths)
RAPID_COLOR = theme.LIGHT.rapid

SCENE_HALF = 5.0e4          # mm: effectively unbounded panning
DRAG_THRESHOLD = 4          # px

# layer key -> (label, default on)
LAYERS = {
    "target": ("Finished part", True),
    "stock": ("Stock to remove", True),
    "allowance": ("Finish allowance", True),
    "residual": ("Left after stage", True),
    "approx": ("Approximate target (thread/groove/hole)", True),
    "threads": ("Thread sections", True),
    "overcut": ("Overcut", True),
    "unknown": ("Undeclared space (hatch)", False),
    "mirror": ("Mirrored half (full silhouette)", True),
    "features": ("Feature outlines", True),
    "paths": ("Toolpaths", True),
    "tool": ("Tool at the playback position", True),
    "holder": ("Shank ghost", True),           # key kept for saved settings; §F 1 ghost, no holder
}
ZONE_ORDER = ("unknown", "stock", "residual", "allowance", "target", "approx", "overcut")
ZONE_STYLE = {   # zone -> (theme colour attr, alpha, pattern)
    "stock": ("stock_fill", 150, Qt.SolidPattern),
    "allowance": ("allowance_fill", 170, Qt.SolidPattern),
    "residual": ("residual_fill", 150, Qt.SolidPattern),
    "target": ("part_fill", 230, Qt.SolidPattern),
    "approx": ("part_edge", 140, Qt.FDiagPattern),
    # rev 5 V1: overcut is a cross-hatch with a solid boundary, never a dashed red
    # line, so it cannot be read as a rapid
    "overcut": ("overcut_fill", 235, Qt.DiagCrossPattern),
    "unknown": ("unknown_hatch", 120, Qt.BDiagPattern),
}
LEGEND_PATHS = [("Feed / cut", "cut", Qt.SolidLine), ("Entry", "entry", Qt.SolidLine),
                ("Link / retract", "link", Qt.SolidLine), ("Exit", "exit", Qt.SolidLine),
                ("Rapid", None, Qt.DashLine), ("Transfer", "transfer", Qt.SolidLine)]


_KEEP = object()


def _pt(p) -> QPointF:
    return QPointF(p[0], -p[1])


def _mpt(p) -> QPointF:
    return QPointF(p[0], p[1])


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


def _color(hex_: str, alpha: int = 255) -> QColor:
    c = QColor(hex_)
    c.setAlpha(alpha)
    return c


class SectionView(QGraphicsView):
    op_picked = pyqtSignal(str)
    feature_picked = pyqtSignal(str)
    empty_clicked = pyqtSignal()
    cursor_moved = pyqtSignal(float, float)      # z, r in mm
    cursor_left = pyqtSignal()
    viewport_changed = pyqtSignal()
    context_requested = pyqtSignal(object, QPoint)   # (kind, id) or None, global pos
    layer_toggled = pyqtSignal(str, bool)            # legend swatch click (rev 5 V1)
    vertex_picked = pyqtSignal(str, int)             # R7: (profile feature id, vertex row)
    arc_candidate_picked = pyqtSignal(object)        # R7: (ccw, large) of a To next candidate
    thread_mode_changed = pyqtSignal(str)            # rev 5.2 §F 4: target | stock | overlay

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.scene().setSceneRect(QRectF(-SCENE_HALF, -SCENE_HALF, 2 * SCENE_HALF, 2 * SCENE_HALF))
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setMouseTracking(True)
        self.viewport().setCursor(Qt.ArrowCursor)
        self.units = Units.MM
        self.x_down = False
        self.half_section = False
        self.layers: Dict[str, bool] = {k: on for k, (_l, on) in LAYERS.items()}
        self.selected_op: Optional[str] = None
        self.selected_feature: Optional[str] = None
        self._press = None
        self._pan_from = None
        self._panning = False
        self._fitted = False
        self.job = None
        self.plan = None
        self.section = None
        self.zones = None                # PartZones for the shown stage
        self.refined = None              # (PartZones, (z0, z1), dz[, playback position]) or None
        self.refine_note = ""
        self.stock_note = ""             # Preview E: "Stock: before operation" ...
        self._zone_items: List = []      # scene items of the stock layers (zone-only redraws)
        self.playback_index: Optional[int] = None      # span index in self.sequence
        self.playback_fraction: float = 1.0
        self.tool_note = ""
        self.sequence = None                           # preview.sequence.Sequence for self.plan
        self._seq_key = None
        self._segments: List[tuple] = []
        self._marker = None
        self._tool_item = None
        self.debug = False
        self.header_label = None          # QLabel above the plot (rev 5 V1); None = paint in the plot
        self.legend_collapsed = None      # None = by size; True/False = the user's choice
        self._legend_hits = []            # [(QRectF, layer key | "__fold__")]
        self._vp_timer = QTimer(self)
        self._vp_timer.setSingleShot(True)
        self._vp_timer.setInterval(120)
        # a bound method of this QObject (not the signal's bound emit): Qt
        # drops the connection with the view, so a timer outliving a closed
        # window cannot call into a recycled wrapper (offscreen suite abort)
        self._vp_timer.timeout.connect(self._emit_viewport_changed)
        self.apply_theme()
        from .debug_overlay import DebugOverlay
        self.overlay = DebugOverlay(self)
        from .thread_layer import ThreadLayer
        self.threads = ThreadLayer(self)       # Preview D: axial thread sections
        from .vertex_layer import VertexLayer
        self.vertices = VertexLayer(self)      # R7: vertex dots, extents, arc candidates
        self._make_thread_chip()

    # ---- thread display (rev 5.2 §F 4) ------------------------------------------
    def _make_thread_chip(self) -> None:
        """Target / Stock at cursor / Overlay, in the plot's top-left corner;
        shown only while the job has a resolved thread."""
        from PyQt5.QtWidgets import QActionGroup, QMenu, QToolButton
        from .thread_layer import MODE_LABELS, MODES
        chip = QToolButton(self.viewport())
        chip.setObjectName("thread_display")
        chip.setPopupMode(QToolButton.InstantPopup)
        chip.setToolTip("Thread display: the designed target, the stock at the playback cursor, "
                        "or the target outline over that stock")
        menu = QMenu(chip)
        group = QActionGroup(menu)
        self.thread_mode_actions = {}
        for m in MODES:
            a = menu.addAction(MODE_LABELS[m])
            a.setCheckable(True)
            a.setChecked(m == self.threads.mode)
            group.addAction(a)
            a.triggered.connect(lambda _on=False, m=m: self.set_thread_mode(m))
            self.thread_mode_actions[m] = a
        chip.setMenu(menu)
        chip.move(10, 8)
        chip.hide()
        self.thread_chip = chip
        self._chip_text()

    def _chip_text(self) -> None:
        from .thread_layer import MODE_LABELS
        self.thread_chip.setText("Thread: " + MODE_LABELS[self.threads.mode] + " ▾")
        self.thread_chip.adjustSize()
        for m, a in self.thread_mode_actions.items():
            a.setChecked(m == self.threads.mode)

    def _sync_thread_chip(self) -> None:
        self.thread_chip.setVisible(self.threads.enabled())

    def set_thread_mode(self, mode: str) -> None:
        old = self.threads.mode
        self.threads.set_mode(mode)
        self._chip_text()
        if self.threads.mode == old:
            return
        self.threads.clear()
        self.update_stock()                  # the approximate hatch mask depends on the mode
        self.threads.draw()
        self.viewport().update()
        self.thread_mode_changed.emit(self.threads.mode)

    # ---- appearance -----------------------------------------------------------
    def _emit_viewport_changed(self) -> None:
        self.viewport_changed.emit()

    def apply_theme(self) -> None:
        self.setBackgroundBrush(QColor(theme.current().view_bg))
        if self.scene() is not None and self.job is not None:
            self.rebuild()
        self.viewport().update()

    def set_x_down(self, on: bool) -> None:
        """UX5: +X toward the operator (down). One view transform; keeps zoom and centre."""
        on = bool(on)
        if on == self.x_down:
            return
        c = self.mapToScene(self.viewport().rect().center())
        self.x_down = on
        t = self.transform()
        sy = abs(t.m22()) * (-1 if on else 1)
        self.setTransform(QTransform(t.m11(), 0, 0, sy, 0, 0))
        self.centerOn(c)
        self.viewport().update()

    def set_layer(self, key: str, on: bool) -> None:
        if key == "mirror":
            self.half_section = not on
        self.layers[key] = bool(on)
        self.rebuild()

    # ---- data in --------------------------------------------------------------
    def set_data(self, job, plan=None, section=None) -> None:
        self.job, self.plan = job, plan
        if section is not None:
            self.section = section
        self.rebuild()

    def set_section(self, section) -> None:
        if section is self.section:
            return
        self.section = section
        self.overlay.invalidate_cells()
        if self.debug:
            self.viewport().update()

    def set_zones(self, zones) -> None:
        self.zones = zones
        self.rebuild()

    def set_refined(self, refined, note: str = "") -> None:
        self.refined = refined
        self.refine_note = note
        self.rebuild()

    def update_stock(self, zones=_KEEP, refined=_KEEP, note=None, refine_note=None) -> None:
        """Replace only the stock layers (Preview E): path items, the tool
        and the cursor stay alive, so progressive stock during playback does
        not rebuild thousands of path items."""
        if zones is not _KEEP:
            self.zones = zones
        if refined is not _KEEP:
            self.refined = refined
        if note is not None:
            self.stock_note = note
        if refine_note is not None:
            self.refine_note = refine_note
        sc = self.scene()
        for it in self._zone_items:
            if it.scene() is sc:
                sc.removeItem(it)
        self._zone_items = []
        self._draw_zones(self._r_cap())
        self.viewport().update()

    def set_stock_note(self, note: str) -> None:
        if note != self.stock_note:
            self.stock_note = note
            self.viewport().update()

    def prime_loops(self, zones, r_cap: float, loops) -> None:
        """Seed the loop cache with loops traced off the GUI thread."""
        cache = self.__dict__.setdefault("_loop_cache", OrderedDict())
        cache[(id(zones), round(float(r_cap), 6))] = (zones, loops)
        while len(cache) > 24:
            cache.popitem(last=False)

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

    def visible_rect(self) -> QRectF:
        return self.mapToScene(self.viewport().rect()).boundingRect()

    def select(self, op_id: Optional[str] = None, feature_id: Optional[str] = None) -> None:
        self.selected_op, self.selected_feature = op_id, feature_id
        self.vertices.select_item(op_id, feature_id)
        self.rebuild()

    def set_playback(self, index: Optional[int], fraction: float = 1.0) -> None:
        """Show the tool at span ``index`` of ``self.sequence`` (None = overview)."""
        self.playback_index = index
        self.playback_fraction = fraction
        self._draw_marker()

    def _ensure_sequence(self):
        key = (id(self.plan), getattr(self.plan, "job_revision", None), id(self.job))
        if key != self._seq_key:
            from ..preview import sequence as pseq
            self.sequence = pseq.build(self.plan, self.job) if self.plan is not None else None
            self._seq_key = key
        return self.sequence

    # ---- extents ----------------------------------------------------------------
    def _extent(self):
        zs, rs = [], []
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
                for k in ("z", "z_front", "z_back", "z_ref"):
                    v = (f.params or {}).get(k)
                    if isinstance(v, (int, float)):
                        zs.append(v)
                for k in ("d", "d_major", "d_outer", "d_top"):
                    v = (f.params or {}).get(k)
                    if isinstance(v, (int, float)):
                        rs.append(v / 2)
            decl = list(job.setup.stock) + ([job.setup.blank] if job.setup.blank else [])
            for s in decl:
                zs += [s.get("z_front", 0.0), s.get("z_back", 0.0)]
                rs.append(max(s.get("d", 0.0), s.get("d_outer", 0.0), s.get("d_max", 0.0)) / 2)
        for _, m, pts in self._segments:
            if m.purpose.value in ("cut", "entry", "exit", "link"):
                for p in pts:
                    zs.append(p[0])
                    rs.append(p[1])
        if not zs:
            zs = [-20.0, 5.0]
        if not rs or max(rs) <= 0:
            rs = [10.0]
        return min(zs + [0.0]), max(zs + [0.0]), 0.0, max(rs)

    def _r_cap(self) -> float:
        _, _, _, rmax = self._extent()
        return rmax * 1.3 + 3.0

    # ---- drawing ------------------------------------------------------------------
    def rebuild(self) -> None:
        sc = self.scene()
        sc.clear()
        self._zone_items = []
        self._marker = None
        self._tool_item = None          # (shape, group); scene.clear() deleted the items
        seq = self._ensure_sequence()
        # one execution sequence (preview PR A): first approach, cycle children, park
        self._segments = [(sp.move_index, sp, sp.points()) for sp in seq.spans] if seq else []
        t = theme.current()
        z0, z1, _, rmax = self._extent()
        r_cap = self._r_cap()
        pad = max(5.0, 0.15 * (z1 - z0))
        self.threads.resolve(self.job)
        self._draw_zones(r_cap)
        self.threads.draw()
        self._sync_thread_chip()
        # centre line and origin
        cl = QPen(QColor(t.axis), 0, Qt.DashDotLine)
        cl.setCosmetic(True)
        sc.addLine(z0 - pad - 50, 0, z1 + pad + 50, 0, cl)
        if self.job is not None and self.layers.get("features", True):
            self._draw_features()
        if self.layers.get("paths", True):
            self._draw_paths()
            self._draw_manual_events(seq)
        self._draw_marker()
        if not self._fitted and self.job is not None:
            self.fit()

    def _zone_loops(self, zones, r_cap):
        """Traced zone loops, cached per zones object and radial cap: playback
        crossing an operation boundary reuses them instead of retracing
        (Codex preview C: ~93 % of the boundary stall)."""
        cache = self.__dict__.setdefault("_loop_cache", OrderedDict())
        key = (id(zones), round(float(r_cap), 6))
        hit = cache.get(key)
        if hit is not None and hit[0] is zones:
            cache.move_to_end(key)
            return hit[1]
        try:
            loops = zones.loops(r_cap)
        except Exception:
            return {}
        cache[key] = (zones, loops)          # keep zones alive so the id stays unique
        while len(cache) > 24:
            cache.popitem(last=False)
        return loops

    def _draw_zones(self, r_cap: float) -> None:
        sc = self.scene()
        t = theme.current()
        mirror = self.layers.get("mirror", True) and not self.half_section
        sources = []
        if self.zones is not None:
            sources.append((self.zones, None))
        if self.refined is not None:
            sources.append((self.refined[0], self.refined[1]))
        for zones, window in sources:
            loops = self._zone_loops(zones, r_cap)
            if window is not None:
                # cover the base drawing inside the refined window
                bg = sc.addRect(QRectF(window[0], -r_cap, window[1] - window[0], 2 * r_cap),
                                QPen(Qt.NoPen), QBrush(QColor(t.view_bg)))
                bg.setZValue(-14)
                self._zone_items.append(bg)
            for zi, zone in enumerate(ZONE_ORDER):
                if not self.layers.get(zone, False) or not loops.get(zone):
                    continue
                attr, alpha, pattern = ZONE_STYLE[zone]
                col = _color(getattr(t, attr), alpha)
                for flip in ((False, True) if mirror else (False,)):
                    path = QPainterPath()
                    path.setFillRule(Qt.OddEvenFill)
                    for poly in loops[zone]:
                        if len(poly) < 3:
                            continue
                        f = _mpt if flip else _pt
                        path.moveTo(f(poly[0]))
                        for p in poly[1:]:
                            path.lineTo(f(p))
                        path.closeSubpath()
                    c = QColor(col)
                    if flip:
                        c.setAlpha(int(alpha * t.mirror_alpha / 255))
                    edge = QPen(Qt.NoPen)
                    if zone == "target" and not flip:
                        edge = QPen(QColor(t.part_edge), 1.2)
                        edge.setCosmetic(True)
                    elif zone == "overcut":
                        edge = QPen(QColor(col), 1.4, Qt.SolidLine)
                        edge.setCosmetic(True)
                    brush = QBrush(c, pattern)
                    if pattern != Qt.SolidPattern:
                        # keep hatch spacing in screen pixels, not scene mm
                        m = self.transform()
                        sx, sy = abs(m.m11()) or 1.0, abs(m.m22()) or 1.0
                        brush.setTransform(QTransform.fromScale(1.0 / sx, 1.0 / sy))
                    if zone == "approx":
                        # Preview D: a resolved thread replaces its nominal hatch
                        mask = self.threads.hatch_mask(flip)
                        if not mask.isEmpty():
                            path = path.subtracted(mask)
                    item = sc.addPath(path, edge, brush)
                    self._zone_items.append(item)
                    item.setZValue(-12 + zi * 0.1 + (0.05 if window else 0))
                    if not flip:
                        item.setData(0, ("zone", zone))
            if self.layers.get("target", True):
                self._draw_outlines(zones, mirror, t)

    def _draw_outlines(self, zones, mirror, t) -> None:
        """UX-B2: an ID-only target is an outline, not a fill."""
        try:
            runs = zones.outlines()
        except Exception:
            return
        pen = QPen(QColor(t.part_edge), 1.2, Qt.DashLine)
        pen.setCosmetic(True)
        for flip in ((False, True) if mirror else (False,)):
            f = _mpt if flip else _pt
            for run in runs:
                path = QPainterPath()
                path.moveTo(f(run[0]))
                for p in run[1:]:
                    path.lineTo(f(p))
                item = self.scene().addPath(path, pen)
                self._zone_items.append(item)
                item.setZValue(-11)

    def _draw_features(self) -> None:
        from ..geometry.features import feature_chain
        sc = self.scene()
        t = theme.current()
        mirror = self.layers.get("mirror", True) and not self.half_section
        for f in self.job.features:
            try:
                ch = feature_chain(f).chain
            except Exception:
                continue
            pts = ch.polyline(0.02) if len(ch) else []
            if len(pts) < 2:
                continue
            sel = f.id == self.selected_feature
            path = QPainterPath(_pt(pts[0]))
            for p in pts[1:]:
                path.lineTo(_pt(p))
            pen = QPen(QColor(t.feature_sel if sel else t.feature), 2.6 if sel else 1.6)
            pen.setCosmetic(True)
            it = sc.addPath(path, pen)
            it.setZValue(5)
            it.setData(0, ("feature", f.id))
            it.setToolTip(f.name or f.id)
            if mirror:
                mp = QPainterPath(_mpt(pts[0]))
                for p in pts[1:]:
                    mp.lineTo(_mpt(p))
                mpen = QPen(_color(t.feature, t.mirror_alpha), 1.0)
                mpen.setCosmetic(True)
                sc.addPath(mp, mpen).setZValue(4)
            if sel:
                mid = pts[len(pts) // 2]
                lab = sc.addSimpleText(f.name or f.kind)
                lab.setBrush(QColor(t.feature_sel))
                lab.setFlag(lab.ItemIgnoresTransformations, True)
                lab.setPos(_pt(mid))
                lab.setZValue(30)

    def _draw_paths(self) -> None:
        sc = self.scene()
        t = theme.current()
        for i, m, pts in self._segments:
            if len(pts) < 2:
                continue
            rapid = m.kind.value == "rapid"
            sel = self.selected_op is not None and (m.op_id == self.selected_op or
                                                    (m.op_id or "").split("#", 1)[0] == self.selected_op)
            dim = self.selected_op is not None and not sel
            color = QColor(t.rapid if rapid else t.paths.get(m.purpose.value, t.muted))
            if dim:
                color.setAlpha(60)
            pen = QPen(color, 2.4 if sel else 1.3, Qt.DashLine if rapid else Qt.SolidLine)
            pen.setCosmetic(True)
            path = QPainterPath(_pt(pts[0]))
            for p in pts[1:]:
                path.lineTo(_pt(p))
            it = sc.addPath(path, pen)
            it.setZValue(10 if sel else 8)
            it.setData(0, ("move", m.op_id, i))
            it.setToolTip(f"{m.move_id or i}  {m.kind.value} / {m.purpose.value}"
                          + (f"  F{m.feed:g}" if m.feed else ""))

    MANUAL_EVENTS = {"stop": "M0", "optional_stop": "M1", "inspection": "M0", "message": "MSG",
                     "dwell": "G4", "custom": "G-code"}

    def _draw_manual_events(self, seq) -> None:
        """Rev 5 R4: a fixed-size marker where a manual event executes; a
        custom block that may move an axis is drawn in the warning colour
        with "not modelled", since the path after it is unknown."""
        if seq is None or not seq.spans:
            return
        sc = self.scene()
        t = theme.current()
        for e in seq.events:
            code = self.MANUAL_EVENTS.get(e.type)
            if code is None:
                continue
            if e.before_span > 0:
                pos = seq.spans[min(e.before_span, len(seq.spans)) - 1].end
            else:
                pos = seq.start if seq.start is not None else seq.spans[0].start
            if pos is None:
                continue
            unmodelled = e.type == "custom" and (e.data or {}).get("motion", True)
            col = QColor(t.warn if unmodelled else t.muted)
            sel = self.selected_op is not None and self.plan is not None and \
                0 <= e.move_index < len(self.plan.moves) and self.plan.moves[e.move_index].op_id == self.selected_op
            if self.selected_op is not None and not sel:
                col.setAlpha(80)
            pen = QPen(col, 2.0 if sel else 1.3, Qt.DashLine if unmodelled else Qt.SolidLine)
            pen.setCosmetic(True)
            path = QPainterPath()
            path.addEllipse(QPointF(0, 0), 5, 5)
            it = sc.addPath(path, pen, QBrush(Qt.NoBrush))
            it.setPos(_pt(pos))
            it.setFlag(it.ItemIgnoresTransformations, True)
            it.setZValue(12)
            it.setData(0, ("event", e.type, e.move_index))
            text = (e.data or {}).get("text", "")
            label = code + (" · not modelled" if unmodelled else "")
            it.setToolTip(f"{label}{': ' + str(text).splitlines()[0] if text else ''}")
            lab = QGraphicsSimpleTextItem(label, it)       # child: same fixed pixel scale
            lab.setBrush(QBrush(col))
            lab.setPos(7, -16)

    def _current_span(self):
        """(span, fraction) to show the tool at: the playback cursor, else the
        first span of the selected operation (inspection without extra clicks)."""
        seq = self.sequence
        if seq is None or not seq.spans or self.plan is None:
            return None, 1.0
        if self.playback_index is not None:
            return seq.spans[min(self.playback_index, len(seq.spans) - 1)], self.playback_fraction
        if self.selected_op is not None:
            sp = next((x for x in seq.spans if (x.op_id == self.selected_op or
                                                 (x.op_id or "").split("#", 1)[0] == self.selected_op)
                       and x.start is not None), None)
            if sp is not None:
                return sp, 1.0
        return None, 1.0

    def _tool_group(self, shape):
        """Persistent item group for a mounted shape: filled insert and bright
        cutting edge dominate; an optional faint tapering shank ghost (rev 5
        §F 1) replaces the holder. Moved with setPos each frame."""
        ghost = self.layers.get("holder", True)
        if self._tool_item is not None and self._tool_item[0] is shape and self._tool_item[2] == ghost:
            return self._tool_item[1]
        sc = self.scene()
        if self._tool_item is not None:
            sc.removeItem(self._tool_item[1])
        t = theme.current()
        grp = QGraphicsItemGroup()
        grp.setAcceptedMouseButtons(Qt.NoButton)
        def poly_path(polys, closed):
            path = QPainterPath()
            for poly in polys:
                if len(poly) < 2:
                    continue
                path.moveTo(_pt(poly[0]))
                for q in poly[1:]:
                    path.lineTo(_pt(q))
                if closed:
                    path.closeSubpath()
            return path
        if ghost and len(shape.shank) == 4:
            # thin muted outline, ~18 % at the seat fading to nothing; no fill
            a, b, c, d = shape.shank
            seat = QPointF((a[0] + b[0]) / 2, -(a[1] + b[1]) / 2)
            far = QPointF((c[0] + d[0]) / 2, -(c[1] + d[1]) / 2)
            grad = QLinearGradient(seat, far)
            grad.setColorAt(0.0, _color(t.muted, 46))
            grad.setColorAt(1.0, _color(t.muted, 0))
            pen = QPen(QBrush(grad), 1.0)
            pen.setCosmetic(True)
            it = sc.addPath(poly_path([[b, c], [d, a]], False), pen)
            it.setData(0, ("shank_ghost", None))
            grp.addToGroup(it)
        pen = QPen(_color(t.text, 220), 1, Qt.DashLine if shape.estimated else Qt.SolidLine)
        pen.setCosmetic(True)
        it = sc.addPath(poly_path(shape.insert, True), pen, QBrush(_color("#cbd5e1", 225)))
        grp.addToGroup(it)
        pen = QPen(QColor("#facc15"), 2.4)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.RoundCap)
        it = sc.addPath(poly_path(shape.edges, False), pen)
        grp.addToGroup(it)
        sc.addItem(grp)
        grp.setZValue(22)
        self._tool_item = (shape, grp, ghost)
        return grp

    def _hide_tool(self) -> None:
        if self._tool_item is not None:
            self._tool_item[1].setVisible(False)

    def _draw_marker(self) -> None:
        """The mounted tool at true scale at the playback position (preview PR B).
        The old nose circle/crosshair stays in the Ctrl+F12 diagnostics, and is
        the fallback when no tool outline is available."""
        sc = self.scene()
        if self._marker is not None:
            sc.removeItem(self._marker)
            self._marker = None
        sp, frac = self._current_span()
        if sp is None:
            self._hide_tool()
            return
        from ..preview.tool_shape import resolve, tool_for_span
        pos, op_id = sp.point_at(frac), sp.op_id
        tl = tool_for_span(self.job, sp)
        shape, why = resolve(tl) if self.layers.get("tool", True) else (None, "")
        if shape is not None and shape.insert:
            grp = self._tool_group(shape)
            dz, dr = shape.offset(pos, sp.ref)
            grp.setPos(QPointF(dz, -dr))
            grp.setVisible(True)
            self.tool_note = "estimated tool outline" if shape.estimated else ""
        else:
            self._hide_tool()
            self.tool_note = (why or "tool outline unavailable") if self.layers.get("tool", True) else ""
        if self.playback_index is None:
            return            # operation inspection: tool only, no marker
        if shape is not None and shape.insert and not self.debug:
            return
        if self.debug and not self.overlay.layers.get("marker", True):
            return
        nr = float(getattr(tl, "nose_radius", 0) or 0.4)
        pen = QPen(QColor(theme.current().text), 1.5)
        pen.setCosmetic(True)
        path = QPainterPath()
        path.addEllipse(_pt(pos), nr, nr)
        s_ = max(nr * 3, 1.0)
        path.moveTo(pos[0] - s_, -pos[1])
        path.lineTo(pos[0] + s_, -pos[1])
        path.moveTo(pos[0], -pos[1] - s_)
        path.lineTo(pos[0], -pos[1] + s_)
        self._marker = sc.addPath(path, pen, QBrush(QColor(250, 204, 21, 200)))
        self._marker.setZValue(23)
        self._marker.setData(0, ("marker", op_id))

    # ---- grid and labels ------------------------------------------------------------
    def _step(self, r: QRectF) -> float:
        return nice_step(max(r.width(), r.height()) / self._unit(), 10) * self._unit()

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        t = theme.current()
        step = self._step(rect)
        pen = QPen(QColor(t.grid), 0)
        painter.setPen(pen)
        x = math.floor(rect.left() / step) * step
        while x < rect.right():
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += step
        y = math.floor(rect.top() / (step / 2)) * (step / 2)
        while y < rect.bottom():
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += step / 2
        # origin
        painter.setPen(QPen(QColor(t.grid_major), 0))
        painter.drawLine(QPointF(0, rect.top()), QPointF(0, rect.bottom()))

    def _unit(self) -> float:
        return self.units.to_mm

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        t = theme.current()
        painter.save()
        painter.resetTransform()
        vp = self.viewport().rect()
        painter.setFont(QFont(painter.font().family(), int(round(theme.scale().plot))))
        painter.setPen(QColor(t.label))
        r = self.mapToScene(vp).boundingRect()
        step = self._step(r)
        x = math.floor(r.left() / step) * step
        while x < r.right():
            px = self.mapFromScene(QPointF(x, 0)).x()
            painter.drawText(px + 3, vp.bottom() - 6, self._fmt(from_internal(x, Kind.AXIAL, self.units)))
            x += step
        y = math.floor(r.top() / (step / 2)) * (step / 2)
        while y < r.bottom():
            py = self.mapFromScene(QPointF(0, y)).y()
            dia = from_internal(abs(2 * y), Kind.DIAMETER, self.units)
            painter.drawText(6, py - 3, "Ø" + self._fmt(dia))
            y += step / 2
        # origin marker
        o = self.mapFromScene(QPointF(0, 0))
        painter.setPen(QPen(QColor(t.accent), 1.5))
        painter.drawLine(o.x() - 6, o.y(), o.x() + 6, o.y())
        painter.drawLine(o.x(), o.y() - 6, o.x(), o.y() + 6)
        self.vertices.paint(painter)
        self._paint_legend(painter, vp, t)
        head = self.header_text()
        if self.header_label is not None:
            if self.header_label.text() != head:
                self.header_label.setText(head)
        else:
            painter.setPen(QColor(t.muted))
            painter.drawText(10, 16, head)
        painter.restore()
        if self.debug:
            self.overlay.paint(painter)

    def header_text(self) -> str:
        xdir = "+X ↓ toward operator" if self.x_down else "+X ↑"
        return (f"Z → right · {xdir} · X shown as Ø ({self.units.value})"
                + (f" · {self.stock_note}" if self.stock_note else "")
                + (f" · {self.refine_note}" if self.refine_note else ""))

    def legend_rows(self):
        """[(kind, label, colour, style, layer key)] for the key: toolpath line
        styles when paths exist, then every zone present in the drawing (shown
        dimmed when its layer is off, so a click can bring it back)."""
        t = theme.current()
        rows = []
        if self._segments:
            for name, key, style in LEGEND_PATHS:
                rows.append(("line", name, t.rapid if key is None else t.paths[key], style, "paths"))
        present = set()
        for zones in ([self.zones] if self.zones is not None else []) + \
                     ([self.refined[0]] if self.refined is not None else []):
            for z in ZONE_ORDER:
                if any(zones.cols.get(z) or []):
                    present.add(z)
        for z in ZONE_ORDER:
            if z in present and (z != "unknown" or self.layers.get(z, False)):
                attr, alpha, pattern = ZONE_STYLE[z]
                rows.append(("fill", LAYERS[z][0], _color(getattr(t, attr), alpha), pattern, z))
        return rows

    def legend_folded(self) -> bool:
        from .layout import LEGEND_MIN_H, LEGEND_MIN_W
        vp = self.viewport().rect()
        if self.legend_collapsed is not None:
            return self.legend_collapsed
        return vp.width() < LEGEND_MIN_W or vp.height() < LEGEND_MIN_H

    def _paint_legend(self, painter: QPainter, vp, t) -> None:
        """Key measured to its contents, top right. Small viewports (or a click
        on its title) fold it to a "Layers" chip; a swatch click toggles that
        layer."""
        self._legend_hits = []
        rows = self.legend_rows()
        if not rows:
            return
        fm = painter.fontMetrics()
        lh = max(fm.height() + 3, 16)
        sw, gap, pad = 22, 8, 8
        folded = self.legend_folded()
        title = "Layers ▸" if folded else "Layers ▾"
        bg = QColor(t.panel)
        bg.setAlpha(225)
        if folded:
            w = fm.horizontalAdvance(title) + 2 * pad
            box = QRectF(vp.right() - w - 10, 8, w, lh + 4)
            painter.setPen(QPen(QColor(t.border), 1))
            painter.setBrush(bg)
            painter.drawRoundedRect(box, 6, 6)
            painter.setPen(QColor(t.text))
            painter.drawText(box, Qt.AlignCenter, title)
            self._legend_hits.append((box, "__fold__"))
            return
        text_w = max([fm.horizontalAdvance(r[1]) for r in rows] + [fm.horizontalAdvance(title)])
        w = sw + gap + text_w + 2 * pad
        h = lh * (len(rows) + 1) + pad
        box = QRectF(vp.right() - w - 10, 8, w, h)
        painter.setPen(QPen(QColor(t.border), 1))
        painter.setBrush(bg)
        painter.drawRoundedRect(box, 6, 6)
        lx = box.left() + pad
        head = QRectF(box.left(), box.top(), w, lh + 2)
        painter.setPen(QColor(t.muted))
        painter.drawText(QRectF(lx, box.top() + 2, w - 2 * pad, lh), Qt.AlignLeft | Qt.AlignVCenter, title)
        self._legend_hits.append((head, "__fold__"))
        for n, (kind, name, col, style, key) in enumerate(rows):
            top = box.top() + 4 + lh * (n + 1)
            yy = top + lh / 2
            on = self.layers.get(key, True)
            c = QColor(col)
            if not on:
                c.setAlpha(60)
            if kind == "line":
                painter.setPen(QPen(c, 2, style))
                painter.drawLine(QPointF(lx, yy), QPointF(lx + sw, yy))
            else:
                painter.setPen(QPen(c, 1) if key == "overcut" else Qt.NoPen)
                painter.setBrush(QBrush(c, style))
                painter.drawRect(QRectF(lx, yy - 5, sw, 10))
            painter.setPen(QColor(t.text if on else t.faint))
            painter.drawText(QRectF(lx + sw + gap, top, text_w + 2, lh), Qt.AlignLeft | Qt.AlignVCenter, name)
            self._legend_hits.append((QRectF(box.left(), top, w, lh), key))

    def legend_hit(self, pos) -> Optional[str]:
        for rect, key in self._legend_hits:
            if rect.contains(QPointF(pos)):
                return key
        return None

    def _fmt(self, v: float) -> str:
        s = f"{v:.3f}".rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s

    # ---- navigation -------------------------------------------------------------------
    def fit(self) -> None:
        z0, z1, _, rmax = self._extent()
        pad = max(3.0, 0.08 * (z1 - z0))
        mirror = self.layers.get("mirror", True) and not self.half_section
        lo = -rmax * 1.15 - pad
        h = (rmax * 2.3 + 2 * pad) if mirror else (rmax * 1.15 + 2 * pad)
        self.fitInView(QRectF(z0 - pad, lo, (z1 - z0) + 2 * pad, h), Qt.KeepAspectRatio)
        self._fitted = True
        self.threads.check_lod()
        self._vp_timer.start()

    def wheelEvent(self, ev) -> None:
        f = 1.2 if ev.angleDelta().y() > 0 else 1 / 1.2
        self.scale(f, f)
        self.threads.check_lod()
        self._vp_timer.start()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._vp_timer.start()

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self._vp_timer.start()

    def _pan_by(self, delta: QPoint) -> None:
        h, v = self.horizontalScrollBar(), self.verticalScrollBar()
        h.setValue(h.value() - delta.x())
        v.setValue(v.value() - delta.y())

    def _start_pan(self, pos) -> None:
        self._panning = True
        self._pan_from = pos
        self.viewport().setCursor(Qt.ClosedHandCursor)

    def _end_pan(self) -> None:
        self._panning = False
        self._pan_from = None
        self.viewport().setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.MiddleButton:
            self._start_pan(ev.pos())
            ev.accept()
            return
        if ev.button() == Qt.LeftButton:
            key = self.legend_hit(ev.pos())
            if key == "__fold__":
                self.legend_collapsed = not self.legend_folded()
                self.viewport().update()
                ev.accept()
                return
            if key is not None:
                on = not self.layers.get(key, True)
                self.set_layer(key, on)
                self.layer_toggled.emit(key, on)
                ev.accept()
                return
            self._press = ev.pos()
            ev.accept()
            return
        if ev.button() == Qt.RightButton:
            hit = self._pick(ev.pos())
            self.context_requested.emit(hit, ev.globalPos())
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev) -> None:
        if ev.button() == Qt.MiddleButton:
            self.fit()
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)

    def mouseMoveEvent(self, ev) -> None:
        p = self.mapToScene(ev.pos())
        self.cursor_moved.emit(p.x(), -p.y())
        if self.debug:
            self.overlay.cursor = (p.x(), -p.y())
            self.viewport().update()
        if self._press is not None and not self._panning \
                and (ev.pos() - self._press).manhattanLength() > DRAG_THRESHOLD:
            self._start_pan(self._press)
        if self._panning and self._pan_from is not None:
            self._pan_by(ev.pos() - self._pan_from)
            self._pan_from = ev.pos()
            ev.accept()
            return
        hov = self.vertices.pick(ev.pos())
        hov = hov[0] if hov else None
        if hov != self.vertices.hover:
            self.vertices.hover = hov
            self.viewport().update()
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:
        was_panning = self._panning
        press = self._press
        self._press = None
        if was_panning:
            self._end_pan()
            ev.accept()
            return
        if ev.button() != Qt.LeftButton or press is None:
            super().mouseReleaseEvent(ev)
            return
        if self._vertex_click(ev):
            return
        hit = self._pick(ev.pos())
        if self.debug and self.overlay.pin_at(ev.pos()):
            self.viewport().update()
        if hit and hit[0] == "move" and hit[1]:
            self.op_picked.emit(hit[1])
        elif hit and hit[0] == "feature":
            self.feature_picked.emit(hit[1])
        elif not hit:
            self.empty_clicked.emit()

    def leaveEvent(self, ev) -> None:
        self.cursor_left.emit()
        super().leaveEvent(ev)

    def keyPressEvent(self, ev) -> None:
        if ev.key() == Qt.Key_Escape and (self._panning or self._press is not None):
            self._press = None
            self._end_pan()
            return
        if ev.key() == Qt.Key_Escape and self.debug and self.overlay.pinned:
            self.overlay.unpin()
            self.viewport().update()
            return
        super().keyPressEvent(ev)

    def _vertex_click(self, ev) -> bool:
        """R7: the active profile's dots take priority over paths; then a
        To next candidate curve. Overlapping dots are offered as a list."""
        rows = self.vertices.pick(ev.pos())
        fid = self.vertices.feature_id
        if rows and fid:
            i = rows[0] if len(rows) == 1 else self.choose_vertex(rows, ev.globalPos())
            if i is not None:
                self.vertices.set_selected(i)
                self.vertex_picked.emit(fid, int(i))
            ev.accept()
            return True
        key = self.vertices.pick_candidate(ev.pos())
        if key is not None:
            self.arc_candidate_picked.emit(key)
            ev.accept()
            return True
        return False

    def choose_vertex(self, rows, global_pos):
        """Short list for overlapping points: row, Z and Ø."""
        from PyQt5.QtWidgets import QMenu
        from ..geometry.profile import vertex_label
        verts = self.vertices.verts()
        m = QMenu(self)
        acts = {}
        for i in rows:
            v = verts[i]
            a = m.addAction(f"{vertex_label(i)} · row {i + 1} · Z{self._fmt(from_internal(v['z'], Kind.AXIAL, self.units))}"
                            f" · Ø{self._fmt(from_internal(v['d'], Kind.DIAMETER, self.units))}")
            acts[a] = i
        got = m.exec_(global_pos)
        return acts.get(got)

    def _pick(self, pos):
        r = 5
        for it in self.items(pos.x() - r, pos.y() - r, 2 * r, 2 * r):
            d = it.data(0)
            if d and d[0] in ("move", "feature"):
                return d
        return None
