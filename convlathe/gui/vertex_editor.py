"""Profile Builder vertex editing (UX review 5.2 §3 B, rev 5 R7).

* ``VertexPrefs``: the *Vertices* and *Show IDs* switches, one QSettings
  pair shared by the checkboxes above the table and View → Layers.
* ``RowEditor``: the selected row's Corner (blank = no break / Chamfer / Radius) and To
  next (Line / Arc) choices with a size field, a magnified local sketch
  oriented like the OD or ID, the stated convention, a live draft on the
  part and the arc candidates. Enter accepts one undoable edit, Escape
  discards the draft. An invalid value keeps the last valid shape and names
  the limiting span.
* ``build_profile``: the profile feature body (switches, table, row editor),
  wired to the section view through ContextForm's signals.

Table and drawing change the same record: the table commits vertex dicts,
the row editor commits the same list with one row changed.
"""

from __future__ import annotations

from typing import List, Optional

from PyQt5.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QListWidgetItem, QPushButton, QToolButton, QVBoxLayout, QWidget)

from ..geometry import vertex_edit as ve
from ..geometry.profile import Vertex, build_chain_tagged, vertex_label
from ..units import Kind, Units, from_internal, to_internal
from . import theme

DEFAULT_SIZE_MM = {Units.MM: 0.5, Units.INCH: 0.02 * 25.4}


class VertexPrefs(QObject):
    """Vertices / Show IDs, persisted. Defaults: dots on while editing, IDs off."""

    changed = pyqtSignal(bool, bool)

    def __init__(self, settings=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.dots = bool(settings.value("vertex_dots", True, type=bool)) if settings is not None else True
        self.ids = bool(settings.value("vertex_ids", False, type=bool)) if settings is not None else False

    def set(self, dots: Optional[bool] = None, ids: Optional[bool] = None) -> None:
        d = self.dots if dots is None else bool(dots)
        i = self.ids if ids is None else bool(ids)
        if (d, i) == (self.dots, self.ids):
            return
        self.dots, self.ids = d, i
        if self.settings is not None:
            self.settings.setValue("vertex_dots", d)
            self.settings.setValue("vertex_ids", i)
        self.changed.emit(d, i)


def _fmt(v, kind, units) -> str:
    x = from_internal(float(v), kind, units)
    s = f"{x:.{units.decimals}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def vertex_caption(verts, i, units) -> str:
    v = verts[i]
    return (f"{vertex_label(i)} · Z{_fmt(v['z'], Kind.AXIAL, units)} · "
            f"Ø{_fmt(v['d'], Kind.DIAMETER, units)}")


def _icon(kind: str) -> QIcon:
    """Small illustration of a corner choice (chamfer, radius)."""
    t = theme.current()
    pm = QPixmap(22, 22)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(t.text), 1.8))
    path = QPainterPath(QPointF(3, 4))
    if kind == "chamfer":
        path.lineTo(QPointF(3, 12))
        path.lineTo(QPointF(10, 19))
    elif kind == "fillet":
        path.lineTo(QPointF(3, 11))
        path.quadTo(QPointF(3, 19), QPointF(11, 19))
    else:
        path.lineTo(QPointF(3, 19))
    path.lineTo(QPointF(19, 19))
    p.drawPath(path)
    p.end()
    return QIcon(pm)


class CornerSketch(QWidget):
    """Magnified local sketch of the vertex: the sharp original dashed, the
    (draft) result solid, material shaded on the OD or ID side."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.verts: List[dict] = []
        self.orig: List[dict] = []
        self.i = 0
        self.side = "od"
        self.x_down = False

    def sizeHint(self):
        return QSize(220, 120)

    def show_vertex(self, verts, orig, i, side, x_down=False) -> None:
        self.verts, self.orig, self.i, self.side, self.x_down = list(verts), list(orig), i, side, x_down
        self.update()

    def _window(self):
        v = Vertex.from_dict(self.verts[self.i])
        spans = []
        for j in (self.i - 1, self.i):
            if 0 <= j < len(self.verts) - 1:
                a, b = Vertex.from_dict(self.verts[j]).pt, Vertex.from_dict(self.verts[j + 1]).pt
                spans.append(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5)
        c = self.verts[self.i].get("corner") or {}
        size = float(c.get("size", c.get("radius", 0)) or 0)
        half = max(3.0 * size, 0.25 * min(spans) if spans else 1.0, 0.2)
        if spans:
            half = min(half, 0.6 * max(spans))
        return v.pt, half

    def paintEvent(self, _ev) -> None:
        if not self.verts or not 0 <= self.i < len(self.verts):
            return
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(t.view_bg))
        (cz, cr), half = self._window()
        W, H = self.width(), self.height()
        k = min(W, H) / (2.0 * half)
        flip = -1 if not self.x_down else 1

        def m(pt):
            return QPointF(W / 2 + (pt[0] - cz) * k, H / 2 + flip * (pt[1] - cr) * k)

        def pts_of(verts):
            try:
                br, _tags = build_chain_tagged([Vertex.from_dict(v) for v in verts])
            except Exception:
                return []
            return [m(q) for q in br.chain.polyline(half / 200.0)]

        new = pts_of(self.verts)
        if len(new) >= 2:
            # material: toward the axis on OD, outward on ID
            toward_axis = self.side != "id"
            edge_y = (H + 50 if (toward_axis == (flip == -1)) else -50)
            poly = QPolygonF(new + [QPointF(new[-1].x(), edge_y), QPointF(new[0].x(), edge_y)])
            fill = QColor(t.part_fill)
            fill.setAlpha(150)
            p.setPen(Qt.NoPen)
            p.setBrush(fill)
            p.drawPolygon(poly)
        old = pts_of(self.orig)
        if len(old) >= 2:
            p.setPen(QPen(QColor(t.muted), 1.0, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawPolyline(QPolygonF(old))
        if len(new) >= 2:
            p.setPen(QPen(QColor(t.accent), 2.0))
            p.drawPolyline(QPolygonF(new))
        v = m((cz, cr))
        p.setPen(QPen(QColor(t.text), 1.2))
        p.setBrush(QColor(t.view_bg))
        p.drawEllipse(v, 3.5, 3.5)
        p.setPen(QColor(t.label))
        p.drawText(QPointF(v.x() + 6, v.y() - 6), vertex_label(self.i))
        p.drawText(QPointF(6, H - 6), "OD" if self.side != "id" else "ID")
        p.end()


class RowEditor(QGroupBox):
    """Corner and To next for one vertex row (draft until Enter / Accept)."""

    draft_changed = pyqtSignal(object)            # vertex list or None
    candidates_changed = pyqtSignal(object, object)   # [ArcCandidate], chosen key
    accepted = pyqtSignal(str, list)              # undo label, vertex list

    def __init__(self, verts: List[dict], i: int, units: Units, side: str = "od",
                 linked: Optional[List[str]] = None, x_down: bool = False, parent=None):
        super().__init__(f"Vertex {vertex_caption(verts, i, units)}", parent)
        self.setObjectName("vertex_row")
        self.orig = [dict(v) for v in verts]
        self.verts = [dict(v) for v in verts]
        self.i, self.units, self.side, self.x_down = i, units, side, x_down
        self.linked = list(linked or [])
        self._valid_corner = self.orig[i].get("corner")
        lay = QVBoxLayout(self)

        # ---- Corner -------------------------------------------------------------
        ok, why = ve.corner_eligible(self.orig, i)
        crow = QHBoxLayout()
        lay.addWidget(QLabel("Corner"))
        self.corner_combo = QComboBox()
        self.corner_combo.setObjectName("corner_choice")
        # Blank is the absence of a break (R7-Q3): no named "Sharp" choice.
        self.corner_combo.addItem("", "none")
        self.corner_combo.setItemData(0, "Blank: no break, the original intersection", Qt.ToolTipRole)
        for key, text, tip in (("chamfer", "Chamfer", "C: equal setback along both surfaces"),
                               ("fillet", "Radius", "R: tangent radius")):
            self.corner_combo.addItem(_icon(key), text, key)
            self.corner_combo.setItemData(self.corner_combo.count() - 1, tip, Qt.ToolTipRole)
        self.corner_combo.setToolTip("Blank keeps the original intersection. Shortcuts in the table: C0.5, R0.8")
        crow.addWidget(self.corner_combo, 1)
        self.size = QLineEdit()
        self.size.setObjectName("corner_size")
        self.size.setPlaceholderText(f"size {units.value}")
        self.size.setMaximumWidth(64)
        crow.addWidget(self.size)
        self.clear_btn = QToolButton()
        self.clear_btn.setText("✕")
        self.clear_btn.setObjectName("corner_clear")
        self.clear_btn.setToolTip("Remove the break (Delete): Z, Ø and the spans stay as they are")
        crow.addWidget(self.clear_btn)
        lay.addLayout(crow)
        self.corner_note = QLabel("" if ok else why)
        self.corner_note.setWordWrap(True)
        self.corner_note.setProperty("role", "muted")
        self.corner_note.setObjectName("corner_note")
        lay.addWidget(self.corner_note)
        self.sketch = CornerSketch()
        lay.addWidget(self.sketch)
        for w in (self.corner_combo, self.size, self.clear_btn):
            w.setEnabled(ok)
        if not ok and self.orig[i].get("corner"):
            # R7-Q4: a saved break the build refuses (next to an arc) can
            # always be cleared, which is the remedy the refusal names
            self.clear_btn.setEnabled(True)
            self.corner_note.setText(why + " The saved break is refused when planning: clear it with ✕.")
        self.sketch.setVisible(ok)

        # ---- To next ------------------------------------------------------------
        last = i >= len(verts) - 1
        nrow = QHBoxLayout()
        lay.addWidget(QLabel("To next"))
        self.next_combo = QComboBox()
        self.next_combo.setObjectName("next_choice")
        self.next_combo.addItem("Line", "line")
        self.next_combo.addItem("Arc", "arc")
        self.next_combo.setEnabled(not last)
        nrow.addWidget(self.next_combo, 1)
        self.radius = QLineEdit()
        self.radius.setObjectName("arc_radius")
        self.radius.setPlaceholderText(f"R {units.value}")
        self.radius.setMaximumWidth(64)
        nrow.addWidget(self.radius)
        lay.addLayout(nrow)
        self.long_box = QCheckBox("Long sweeps")
        self.long_box.setObjectName("arc_long")
        self.long_box.setToolTip("Also offer the arcs longer than a half circle")
        lay.addWidget(self.long_box)
        self.cands = QListWidget()
        self.cands.setObjectName("arc_candidates")
        self.cands.setMaximumHeight(84)
        lay.addWidget(self.cands)
        self.next_note = QLabel("The last row has no next vertex." if last else
                                "An arc joins this vertex to the next one. Enter the radius, then pick "
                                "the curve here or on the part. A radius rounds a corner instead.")
        self.next_note.setWordWrap(True)
        self.next_note.setProperty("role", "muted")
        lay.addWidget(self.next_note)

        # ---- result + accept ------------------------------------------------------
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setObjectName("vertex_status")
        lay.addWidget(self.status)
        brow = QHBoxLayout()
        self.accept_btn = QPushButton("Accept")
        self.accept_btn.setObjectName("vertex_accept")
        self.discard_btn = QPushButton("Discard")
        self.discard_btn.setObjectName("vertex_discard")
        self.accept_btn.setToolTip("One undoable edit (Enter)")
        self.discard_btn.setToolTip("Back to the saved shape (Esc)")
        brow.addWidget(self.accept_btn)
        brow.addWidget(self.discard_btn)
        brow.addStretch(1)
        lay.addLayout(brow)
        self.replan = QLabel(("Accepting replans: " + ", ".join(self.linked)) if self.linked
                             else "No toolpath uses this profile yet.")
        self.replan.setWordWrap(True)
        self.replan.setProperty("role", "muted")
        lay.addWidget(self.replan)

        for cb in (self.corner_combo, self.next_combo):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(4)
        self._load()
        self.corner_combo.activated.connect(lambda _i: self._corner_changed())
        self.size.textEdited.connect(lambda _t: self._corner_changed())
        self.size.returnPressed.connect(self.accept)
        self.clear_btn.clicked.connect(self.clear_corner)
        self.next_combo.activated.connect(lambda _i: self._next_changed())
        self.radius.textEdited.connect(lambda _t: self._next_changed())
        self.radius.returnPressed.connect(self.accept)
        self.long_box.toggled.connect(lambda _v: self._next_changed())
        self.cands.currentRowChanged.connect(self._cand_row)
        self.accept_btn.clicked.connect(self.accept)
        self.discard_btn.clicked.connect(self.discard)
        for w in (self, self.size, self.radius, self.cands):
            w.installEventFilter(self)
        self._refresh()

    # ---- state ------------------------------------------------------------------
    def _load(self) -> None:
        v = self.orig[self.i]
        c = v.get("corner")
        kind = c.get("type") if c else "none"
        self.corner_combo.setCurrentIndex(max(0, self.corner_combo.findData(kind)))
        self.size.setText(_fmt(c.get("size", c.get("radius")), Kind.LENGTH, self.units) if c else "")
        a = v.get("arc")
        self.next_combo.setCurrentIndex(1 if a else 0)
        self.radius.setText(_fmt(a["radius"], Kind.LENGTH, self.units) if a else "")
        self.long_box.setChecked(bool(a and a.get("large")))
        self._chosen = (bool(a.get("ccw", True)), bool(a.get("large", False))) if a else None
        self.verts = [dict(x) for x in self.orig]

    def dirty(self) -> bool:
        return self.verts != self.orig

    def _corner_kind(self) -> str:
        return self.corner_combo.currentData() or "none"

    def _arc_on(self) -> bool:
        return self.next_combo.currentData() == "arc"

    def _size_mm(self) -> Optional[float]:
        try:
            return to_internal(float(self.size.text()), Kind.LENGTH, self.units)
        except ValueError:
            return None

    def _corner_changed(self) -> None:
        kind = self._corner_kind()
        if kind != "none" and not self.size.text().strip():
            self.size.setText(_fmt(DEFAULT_SIZE_MM.get(self.units, 0.5), Kind.LENGTH, self.units))
        if kind == "none":
            corner = None
        else:
            s = self._size_mm()
            corner = None if s is None else ({"type": "chamfer", "size": s} if kind == "chamfer"
                                             else {"type": "fillet", "radius": s})
            if corner is None:
                self._corner_error = "Enter a size."
                self._refresh()
                return
        res = ve.check_corner(self.verts, self.i, corner)
        if res.ok:
            self.verts = ve.with_corner(self.verts, self.i, corner)
            self._corner_error = ""
        else:
            self._corner_error = res.message + " The part keeps its last valid shape."
        self._refresh()

    def _next_changed(self) -> None:
        if not self._arc_on():
            self.verts = ve.with_arc(self.verts, self.i, None)
            self._arc_error = ""
            self._cands = []
        else:
            try:
                r = to_internal(float(self.radius.text()), Kind.LENGTH, self.units)
            except ValueError:
                r = None
            self._arc_error = ve.arc_problem(self.verts, self.i, r) if r is not None else "Enter a radius."
            ends = [k for k in (self.i, self.i + 1) if self.verts[k].get("corner")]
            if ends and not self._arc_error:
                self._arc_error = (f"Clear the corner at {vertex_label(ends[0])} first: a chamfer or radius "
                                   "joins two straight spans only in this build.")
            self._cands = [] if self._arc_error else ve.arc_candidates(self.verts, self.i, r,
                                                                        self.long_box.isChecked())
            keys = [c.key for c in self._cands]
            if self._chosen not in keys:
                # at a semicircle the long branch is the short one
                alt = (self._chosen[0], False) if self._chosen else None
                self._chosen = alt if alt in keys else (keys[0] if keys else None)
            if self._chosen is not None and not self._arc_error:
                c = next(c for c in self._cands if c.key == self._chosen)
                self.verts = ve.with_arc(self.verts, self.i, c.record(r))
        self._refresh()

    def choose(self, key) -> None:
        """Pick an arc candidate (from the list or the drawing)."""
        self._chosen = tuple(key)
        if not self._arc_on():
            self.next_combo.setCurrentIndex(1)
        self._next_changed()

    def _cand_row(self, row: int) -> None:
        if 0 <= row < len(getattr(self, "_cands", [])):
            k = self._cands[row].key
            if k != self._chosen:
                self.choose(k)

    def _refresh(self) -> None:
        if not hasattr(self, "_corner_error"):
            self._corner_error = ""
        if not hasattr(self, "_arc_error"):
            self._arc_error = ""
        if not hasattr(self, "_cands"):
            self._cands = []
        arc_on = self._arc_on()
        self.radius.setVisible(arc_on)
        self.long_box.setVisible(arc_on)
        self.cands.setVisible(arc_on and bool(self._cands))
        self.cands.blockSignals(True)
        self.cands.clear()
        for c in self._cands:
            it = QListWidgetItem(("● " if c.key == self._chosen else "○ ") + c.label())
            it.setToolTip(it.text())
            self.cands.addItem(it)
        keys = [c.key for c in self._cands]
        if self._chosen in keys:
            self.cands.setCurrentRow(keys.index(self._chosen))
        self.cands.blockSignals(False)
        kind = self._corner_kind()
        self.size.setVisible(kind != "none")
        conv = ve.CHAMFER_CONVENTION if kind == "chamfer" else ve.RADIUS_CONVENTION if kind == "fillet" else ""
        lines = [conv] if conv and self.size.isEnabled() else []
        c = self.verts[self.i].get("corner")
        if c and self.size.isEnabled():
            res = ve.check_corner(self.verts, self.i, c)
            if res.ok and res.points:
                p0, p1 = res.points
                lines.append(f"Meets {vertex_label(self.i - 1)}–{vertex_label(self.i)} at "
                             f"Z{_fmt(p0[0], Kind.AXIAL, self.units)} Ø{_fmt(2 * p0[1], Kind.DIAMETER, self.units)}"
                             f" and {vertex_label(self.i)}–{vertex_label(self.i + 1)} at "
                             f"Z{_fmt(p1[0], Kind.AXIAL, self.units)} Ø{_fmt(2 * p1[1], Kind.DIAMETER, self.units)}.")
        errs = [e for e in (self._corner_error, self._arc_error if arc_on else "") if e]
        self.status.setText("\n".join(errs) if errs else " ".join(lines))
        self.status.setProperty("role", "warn" if errs else "muted")
        theme.repolish(self.status)
        self.accept_btn.setEnabled(self.dirty())
        self.discard_btn.setEnabled(self.dirty())
        if self.sketch.isVisible() or self.size.isEnabled():
            self.sketch.show_vertex(self.verts, self.orig, self.i, self.side, self.x_down)
        self.draft_changed.emit(self.verts if self.dirty() else None)
        self.candidates_changed.emit(self._cands if arc_on else [], self._chosen)

    # ---- commit -----------------------------------------------------------------
    def accept(self) -> None:
        if not self.dirty():
            return
        self.draft_changed.emit(None)
        self.candidates_changed.emit([], None)
        self.accepted.emit(f"Edit vertex {vertex_label(self.i)}", [dict(v) for v in self.verts])

    def discard(self) -> None:
        self._corner_error = self._arc_error = ""
        self._cands = []
        self._load()
        self._refresh()

    def clear_corner(self) -> None:
        """Delete / ✕: remove only the break, as one edit."""
        if not self.orig[self.i].get("corner"):
            self.corner_combo.setCurrentIndex(0)
            self._corner_changed()
            return
        self.draft_changed.emit(None)
        self.accepted.emit(f"Clear corner at {vertex_label(self.i)}", ve.with_corner(self.orig, self.i, None))

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.KeyPress:
            if ev.key() == Qt.Key_Escape and self.dirty():
                self.discard()
                return True
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and obj is not self.size and obj is not self.radius:
                self.accept()
                return True
        return super().eventFilter(obj, ev)


# ---- feature body ----------------------------------------------------------------------

def linked_ops(job, fid) -> List[str]:
    from . import quick
    return [o.name or quick.op_label(o) for o in job.operations if fid in o.feature_ids]


def build_profile(form, lay, f) -> None:
    """Switches, vertex table and the selected row's editor for a profile."""
    from .forms import VertexTable
    fid = f.id
    prefs = getattr(form, "prefs", None)
    sw = QHBoxLayout()
    dots = QCheckBox("Vertices")
    dots.setObjectName("vertex_dots")
    dots.setToolTip("Show editable vertices on the part (also View → Layers)")
    ids = QCheckBox("Show IDs")
    ids.setObjectName("vertex_ids")
    ids.setToolTip("Label every vertex on the part; otherwise only the hovered or selected one")
    if prefs is not None:
        dots.setChecked(prefs.dots)
        ids.setChecked(prefs.ids)
        dots.toggled.connect(lambda v: prefs.set(dots=v))
        ids.toggled.connect(lambda v: prefs.set(ids=v))
    sw.addWidget(dots)
    sw.addWidget(ids)
    sw.addStretch(1)
    lay.addLayout(sw)

    vt = VertexTable()
    vt.set(f.params.get("vertices", []), form.units)
    lay.addWidget(vt)
    holder = QVBoxLayout()
    lay.addLayout(holder)
    form.vertex_table = vt
    form._row_editor = None

    def commit_table(verts):
        form.live_edit("Edit vertices", lambda j: j.feature(fid).params.__setitem__("vertices", verts))

    def open_row(i: Optional[int]) -> None:
        old = form._row_editor
        if old is not None:
            holder.removeWidget(old)
            old.hide()
            old.deleteLater()
            form._row_editor = None
        form.vertex_draft.emit(None)
        form.arc_candidates.emit([], None)
        job = form.doc.job
        ff = job.feature(fid)
        verts = list(ff.params.get("vertices", [])) if ff is not None else []
        form._vertex_sel = (fid, i)
        form.vertex_focus.emit(fid, -1 if i is None else int(i))
        if i is None or not 0 <= i < len(verts):
            return
        ed = RowEditor(verts, i, form.units, ff.side, linked_ops(job, fid), getattr(form, "x_down", False))
        ed.draft_changed.connect(form.vertex_draft.emit)
        ed.candidates_changed.connect(form.arc_candidates.emit)

        def accepted(label, new):
            form._vertex_sel = (fid, i)
            form.live_edit(label, lambda j: j.feature(fid).params.__setitem__("vertices", ve.ensure_ids(new)),
                           keep=False)
        ed.accepted.connect(accepted)
        holder.addWidget(ed)
        from .profile_extent import _keys
        _keys(ed)
        form._row_editor = ed
        ed._refresh()

    vt.edited.connect(commit_table)
    vt.vertex_focused.connect(open_row)
    split = QWidget()
    split.setObjectName("split_preview")
    sl = QVBoxLayout(split)
    sl.setContentsMargins(0, 0, 0, 0)
    stext = QLabel()
    stext.setWordWrap(True)
    stext.setProperty("role", "hint")
    sl.addWidget(stext)
    sb = QHBoxLayout()
    go = QPushButton("Split")
    go.setObjectName("split_go")
    no = QPushButton("Cancel")
    no.setObjectName("split_cancel")
    sb.addWidget(go)
    sb.addWidget(no)
    sb.addStretch(1)
    sl.addLayout(sb)
    split.setVisible(False)
    lay.insertWidget(lay.indexOf(vt) + 1, split)
    form._split_box, form._split_text = split, stext
    go.clicked.connect(lambda: form._split_decide(True))
    no.clicked.connect(lambda: form._split_decide(False))
    vt.new_chain.connect(lambda n: form.preview_split(fid, n))
    for w, key in ((dots, "vertex_dots"), (ids, "vertex_ids"), (go, "split_go"), (no, "split_cancel"),
                   (split, "split_preview")):
        w.setProperty("inspectKey", key)
    form._open_vertex_row = open_row
    sel = getattr(form, "_vertex_sel", None)
    if sel and sel[0] == fid and sel[1] is not None:
        vt.select_vertex(sel[1])
