"""Contextual forms for the selected job, feature, tool or operation.

Fields are built from :mod:`schema`. Numbers display in the chosen display
units and are converted back to mm on commit, so toggling units never edits
the job. Each committed field is one undoable document edit.
"""

from __future__ import annotations

import json
from typing import Callable, Dict, List, Optional

from PyQt5.QtCore import QEvent, QTimer, Qt, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QDoubleValidator, QIntValidator, QKeySequence
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
                             QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
                             QHeaderView, QAbstractItemView, QStyledItemDelegate)

from ..units import Kind, Units, from_internal, to_internal
from . import theme
from .theme import repolish
from .schema import (BLANK_SCHEMA, F, FEATURE_KINDS, FEATURE_SCHEMAS, OP_LABELS, OP_SCHEMAS,
                     TOOL_SCHEMA, feature_label, op_schema, unknown_keys)

UNIT_SUFFIX = {Kind.DIAMETER: "{u}", Kind.DIAMETRAL_DEPTH: "{u}", Kind.RADIUS: "{u}", Kind.AXIAL: "{u}", Kind.LENGTH: "{u}",
               Kind.FEED_PER_REV: "{u}/rev", Kind.FEED_PER_MIN: "{u}/min", Kind.PITCH: "{u}/rev",
               Kind.RPM: "rpm", Kind.ANGLE: "°", Kind.TIME: "s"}


def fmt_display(v, kind: Optional[Kind], units: Units, widget: str = "number") -> str:
    if v is None or v == "":
        return ""
    if widget == "int":
        try:
            return str(int(v))
        except (TypeError, ValueError):
            return str(v)
    try:
        from ..units import display_number
        return display_number(v, kind or Kind.COUNT, units,
                              units.decimals + (1 if kind in (Kind.FEED_PER_REV, Kind.PITCH) else 0))
    except (TypeError, ValueError):
        return str(v)


def _step_note(op, tool, units: Units) -> str:
    """R1: the meaning of the roughing step for the current direction, the
    effective step and any end-edge limit (UX review 5.2 §1 item 3)."""
    if op.type not in ("rough_turn", "rough_contour"):
        return ""
    from ..units import display, layers_along_x, step_meaning
    m = step_meaning(op.type, op.params)
    doc = op.params.get("doc")
    txt = m["text"]
    if isinstance(doc, (int, float)) and not isinstance(doc, bool):
        if m["axis"] == "x":
            txt += f" Effective: {display(doc, Kind.RADIUS, units)} radial per pass."
        else:
            txt += f" Effective: {display(doc, Kind.LENGTH, units)} per pass."
    if layers_along_x(op.type, op.params) and tool is not None:
        try:
            from ..tools.edges import end_edge
            em = end_edge(tool)
            reach = float(em.reach)
            txt += (f" T{tool.number}'s usable end edge reaches {display(reach, Kind.AXIAL, units)} in Z"
                    + (" (estimated)" if em.assumed else ""))
            if isinstance(doc, (int, float)) and doc > reach + 1e-9:
                txt += f"; steps are limited to {display(reach, Kind.AXIAL, units)}."
            else:
                txt += "."
        except Exception:
            pass
    return txt


def _set_invalid(w: QWidget, bad: bool) -> None:
    """Mark a field invalid with the theme's error border (UX2: keep the
    entry local and highlighted instead of a red panel)."""
    if bool(w.property("invalid")) != bad:
        w.setProperty("invalid", bad)
        repolish(w)


class ParamForm(QWidget):
    """Form for a flat dict of values described by a list of ``F``.

    UX2: number fields commit while typing (debounced) as soon as the text
    parses, and again when editing finishes; a text that does not parse stays
    in the field, highlighted, and the document keeps its last valid value.
    All commits made while one field keeps focus are one undo step
    (``merge_token``)."""

    edited = pyqtSignal(str, object)     # key, stored value (mm) or None to clear
    DEBOUNCE_MS = 450

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout_ = QFormLayout(self)
        self.layout_.setLabelAlignment(Qt.AlignRight)
        # rev 5 §2: a long field takes its label above it in a narrow inspector
        self.layout_.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.widgets: Dict[str, QWidget] = {}
        self.units = Units.MM
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.DEBOUNCE_MS)
        self._timer.timeout.connect(self._flush)
        self._pending: Optional[tuple] = None
        self._session = 0              # bumps when a field loses focus / finishes
        self.merge_token = None        # (form id, key, session) of the commit in flight

    def build(self, fields: List[F], values: dict, units: Units) -> None:
        while self.layout_.rowCount():
            self.layout_.removeRow(0)
        self.widgets.clear()
        self.units = units
        for f in fields:
            w = self._make(f, values.get(f.key))
            w.setObjectName("f:" + f.key)
            self.widgets[f.key] = w
            label = f.label
            if f.kind in UNIT_SUFFIX and f.widget in ("number", "int"):
                label += " (" + UNIT_SUFFIX[f.kind].format(u=units.value) + ")"
            lab = QLabel(label)
            if f.tip:
                lab.setToolTip(f.tip)
                w.setToolTip(f.tip)
            self.layout_.addRow(lab, w)

    def _emit(self, key: str, value, merge: bool = False) -> None:
        self.merge_token = (id(self), key, self._session) if merge else None
        self.edited.emit(key, value)

    def _make(self, f: F, v) -> QWidget:
        if f.widget == "cycle":
            # R1 tri-state: Auto / Explicit passes / Request native. Shows the
            # stored request as is; building the form never writes a value.
            from ..planners._common import cycle_request
            w = QComboBox()
            for text, data in (("Auto", "auto"), ("Explicit passes", "explicit"), ("Request native", "native")):
                w.addItem(text, data)
            cur = cycle_request(v)
            w.setCurrentIndex({None: 0, False: 1, True: 2}[cur])
            stored = {"auto": "auto", "explicit": False, "native": True}
            w.activated.connect(lambda _i, w=w, f=f: self._emit(f.key, stored[w.currentData()]))
            return w
        if f.widget == "choice":
            w = QComboBox()
            w.addItem("", None)
            for c in f.choices:
                w.addItem(f.labels.get(c, c), c)
            if v is not None and str(v) not in f.choices:
                w.addItem(str(v), str(v))
            idx = w.findData(None if v is None else str(v))
            w.setCurrentIndex(max(idx, 0))
            w.activated.connect(lambda _i, w=w, f=f: self._emit(f.key, w.currentData() or None))
            return w
        if f.widget == "bool":
            w = QCheckBox()
            w.setChecked(bool(v))
            w.toggled.connect(lambda on, f=f: self._emit(f.key, bool(on)))
            return w
        if f.widget == "json":
            # live: commits whenever the text parses (no Apply)
            w = QPlainTextEdit(json.dumps(v if v is not None else [], indent=1))
            w.setMaximumHeight(120)
            w.setProperty("orig", w.toPlainText())

            def changed(w=w, f=f):
                self._pending = ("json", w, f)
                self._timer.start()
            w.textChanged.connect(changed)
            return w
        w = QLineEdit(fmt_display(v, f.kind, self.units, f.widget) if f.widget != "text" else (v or ""))
        if f.widget == "int":
            w.setValidator(QIntValidator())
        elif f.widget == "number":
            val = QDoubleValidator()
            val.setNotation(QDoubleValidator.StandardNotation)
            w.setValidator(val)
        w.setProperty("orig", w.text())
        if f.widget == "number":          # ints (T number, passes) commit on finish only
            def typed(_t, w=w, f=f):
                self._pending = ("line", w, f)
                self._timer.start()
            w.textEdited.connect(typed)
        w.editingFinished.connect(lambda w=w, f=f: self._finish(w, f))
        return w

    def _flush(self) -> None:
        pending, self._pending = self._pending, None
        if pending is None:
            return
        what, w, f = pending
        if what == "json":
            try:
                value = json.loads(w.toPlainText() or "null")
            except ValueError:
                _set_invalid(w, True)
                return
            _set_invalid(w, False)
            if w.toPlainText() != w.property("orig"):
                w.setProperty("orig", w.toPlainText())
                self._emit(f.key, value, merge=True)
            return
        self._commit_line(w, f, live=True)

    def _finish(self, w: QLineEdit, f: F) -> None:
        self._timer.stop()
        self._pending = None
        self._commit_line(w, f)
        self._session += 1

    def _commit_line(self, w: QLineEdit, f: F, live: bool = False) -> None:
        txt = w.text().strip()
        if txt == w.property("orig"):
            _set_invalid(w, False)
            return
        if f.widget == "text":
            w.setProperty("orig", txt)
            self._emit(f.key, txt, merge=live)
            return
        if txt == "":
            if live:
                return                   # clearing a field commits when editing finishes
            w.setProperty("orig", txt)
            self._emit(f.key, None)
            return
        try:
            value = int(txt) if f.widget == "int" else to_internal(float(txt), f.kind or Kind.COUNT, self.units)
        except ValueError:
            _set_invalid(w, True)        # e.g. "-" or "1e": keep it local
            return
        _set_invalid(w, False)
        w.setProperty("orig", txt)
        self._emit(f.key, value, merge=True)


class ExtraParams(QGroupBox):
    """Parameters a planner stored that the schema does not know (kept, editable).
    Commits when the JSON parses (debounced), no Apply."""

    edited = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__("Other parameters (JSON, mm)", parent)
        lay = QVBoxLayout(self)
        self.text = QPlainTextEdit()
        self.text.setMaximumHeight(90)
        lay.addWidget(self.text)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self._apply)
        self._orig = "{}"
        self.text.textChanged.connect(self._timer.start)

    def set(self, d: dict) -> None:
        self.text.blockSignals(True)
        self._orig = json.dumps(d, indent=1) if d else "{}"
        self.text.setPlainText(self._orig)
        self.text.blockSignals(False)
        _set_invalid(self.text, False)

    def _apply(self) -> None:
        if self.text.toPlainText() == self._orig:
            return
        try:
            d = json.loads(self.text.toPlainText() or "{}")
            if not isinstance(d, dict):
                raise ValueError
        except ValueError:
            _set_invalid(self.text, True)
            return
        _set_invalid(self.text, False)
        self._orig = self.text.toPlainText()
        self.edited.emit(d)


# ---- live tables (UX2, UX10) --------------------------------------------------

class CellError(ValueError):
    pass


class LiveTable(QGroupBox):
    """Spreadsheet-style table that edits the document directly.

    * Fully blank rows are ignored anywhere; a trailing blank row is always
      present for the next entry.
    * UXB-Q3: complete rows commit independently. A partly filled or
      unparsable row stays local with its bad cells highlighted; an existing
      row keeps its last valid value meanwhile, a new row is left out.
      ``GAP_HOLDS`` (profiles): new rows after an unfinished new row wait too,
      so a chain is never connected across a row the operator has not
      finished (the committed chain is the reliable prefix).
    * Valid edits commit after a short pause (debounced). One commit = one
      undo step; a multirow paste is one commit.
    * Ctrl+V pastes tab/comma/space separated rows; Delete clears cells;
      Insert/Remove act on the current row. Row numbers renumber themselves.

    Subclasses define ``COLUMNS`` (header templates), ``parse_row(texts,
    extra) -> dict`` (raise ``CellError`` with the bad column indexes in
    ``args[0]``) and ``row_texts(value) -> list``.
    """

    edited = pyqtSignal(list)
    COLUMNS: tuple = ()
    REQUIRED: tuple = ()          # column indexes that must be filled
    DEBOUNCE_MS = 350
    GAP_HOLDS = False
    LAST = Qt.UserRole + 1        # column-0 role: last committed value of the row

    def __init__(self, title: str, parent=None):
        super().__init__(title, parent)
        lay = QVBoxLayout(self)
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.AllEditTriggers)
        self.table.installEventFilter(self)
        lay.addWidget(self.table)
        self.buttons = QHBoxLayout()
        for text, fn, tip in (("Insert row", self.insert_row, "Insert a row above the current one"),
                              ("Remove row", self.remove_row, "Remove the current row")):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            self.buttons.addWidget(b)
        self.buttons.addStretch(1)
        lay.addLayout(self.buttons)
        self.status = QLabel("")
        self.status.setProperty("role", "muted")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.units = Units.MM
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.DEBOUNCE_MS)
        self._timer.timeout.connect(self.commit)
        self._last: Optional[list] = None
        self.table.itemChanged.connect(self._changed)

    # ---- content --------------------------------------------------------------
    def headers(self) -> List[str]:
        return [c.format(u=self.units.value) for c in self.COLUMNS]

    def set(self, values: list, units: Units) -> None:
        self.units = units
        self.table.blockSignals(True)
        self.table.setHorizontalHeaderLabels(self.headers())
        self.table.setRowCount(0)
        for v in values:
            self._put_row(self.table.rowCount(), self.row_texts(v), self.row_extra(v))
        for r, v in enumerate(values):
            self.table.item(r, 0).setData(self.LAST, v)
        self._ensure_trailing()
        self.table.blockSignals(False)
        self._last = list(values)
        self._show_status(True)

    def row_extra(self, value) -> dict:
        return {}

    def _put_row(self, r: int, texts: List[str], extra: Optional[dict] = None) -> None:
        self.table.insertRow(r)
        for c in range(len(self.COLUMNS)):
            it = QTableWidgetItem(texts[c] if c < len(texts) else "")
            if c == 0:
                it.setData(Qt.UserRole, dict(extra or {}))
            self.table.setItem(r, c, it)

    def _texts(self, r: int) -> List[str]:
        out = []
        for c in range(len(self.COLUMNS)):
            it = self.table.item(r, c)
            out.append(it.text().strip() if it is not None else "")
        return out

    def _extra(self, r: int) -> dict:
        it = self.table.item(r, 0)
        d = it.data(Qt.UserRole) if it is not None else None
        return dict(d or {})

    def _ensure_trailing(self) -> None:
        n = self.table.rowCount()
        if n == 0 or any(self._texts(n - 1)):
            self._put_row(n, [""] * len(self.COLUMNS))

    # ---- parse / commit -------------------------------------------------------
    def _parse(self):
        """(values, {row: bad columns}, {row: parsed value}, held rows)"""
        values, bad, parsed, held = [], {}, {}, []
        gap = False
        for r in range(self.table.rowCount()):
            texts = self._texts(r)
            if not any(texts):
                continue                         # UX10: blank rows are ignored anywhere
            it0 = self.table.item(r, 0)
            last = it0.data(self.LAST) if it0 is not None else None
            missing = [c for c in self.REQUIRED if not texts[c]]
            try:
                if missing:
                    raise CellError(missing)
                v = self.parse_row(texts, self._extra(r))
            except CellError as exc:
                bad[r] = list(exc.args[0]) if exc.args else list(range(len(texts)))
                v = None
            except (ValueError, IndexError):
                bad[r] = list(range(len(texts)))
                v = None
            if v is None:
                if last is not None:
                    values.append(last)          # existing row: keep its last valid value
                else:
                    gap = True                   # new unfinished row
                continue
            if gap and self.GAP_HOLDS and last is None:
                held.append(r)                   # never bridge an unfinished new row
                continue
            parsed[r] = v
            values.append(v)
        return values, bad, parsed, held

    def _values_or_none(self):
        values, bad, _p, held = self._parse()
        return None if bad or held else values

    def _changed(self, _item=None) -> None:
        self.table.blockSignals(True)
        self._ensure_trailing()
        self.table.blockSignals(False)
        self._timer.start()

    def commit(self) -> None:
        """Parse now; emit the complete rows when they differ from the last commit."""
        self._timer.stop()
        values, bad, parsed, held = self._parse()
        self._mark(bad)
        self._show_status(not bad and not held, bad, held)
        self.table.blockSignals(True)
        for r, v in parsed.items():
            self.table.item(r, 0).setData(self.LAST, v)
        self.table.blockSignals(False)
        if values != self._last:
            self._last = values
            self.edited.emit(values)

    def _mark(self, bad: dict) -> None:
        err_c = QColor(theme.current().error)
        err_c.setAlpha(60)
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            for c in range(len(self.COLUMNS)):
                it = self.table.item(r, c)
                if it is None:
                    continue
                if c in bad.get(r, ()):
                    it.setBackground(QBrush(err_c))
                    it.setToolTip("Incomplete or not a number: this row is kept here until it is complete")
                else:
                    it.setBackground(QBrush())
                    it.setToolTip("")
        self.table.blockSignals(False)

    def _show_status(self, ok: bool, bad: Optional[dict] = None, held=()) -> None:
        if ok:
            self.status.setText("")
            return
        msg = []
        if bad:
            rows = ", ".join(str(r + 1) for r in sorted(bad))
            msg.append(f"Row {rows} incomplete: kept here; the view shows the last valid values.")
        if held:
            rows = ", ".join(str(r + 1) for r in held)
            msg.append(f"Row {rows} waits for the unfinished row above, so the chain is not joined across it.")
        self.status.setText(" ".join(msg))

    # ---- row actions ------------------------------------------------------------
    def insert_row(self) -> None:
        r = max(self.table.currentRow(), 0)
        self.table.blockSignals(True)
        self._put_row(r, [""] * len(self.COLUMNS))
        self.table.blockSignals(False)
        self.table.setCurrentCell(r, 0)

    def remove_row(self) -> None:
        r = self.table.currentRow()
        if r < 0 or r >= self.table.rowCount():
            return
        if r == self.table.rowCount() - 1 and not any(self._texts(r)):
            return                       # keep the entry row
        self.table.removeRow(r)
        self._changed()
        self.commit()

    def paste_text(self, text: str, row: Optional[int] = None, col: Optional[int] = None) -> None:
        """Spreadsheet paste from the current cell; adds rows as needed. One commit."""
        r0 = self.table.currentRow() if row is None else row
        c0 = self.table.currentColumn() if col is None else col
        r0, c0 = max(r0, 0), max(c0, 0)
        lines = [ln for ln in text.replace("\r", "").split("\n")]
        while lines and not lines[-1].strip():
            lines.pop()
        self.table.blockSignals(True)
        for i, ln in enumerate(lines):
            if not ln.strip():
                cells = [""] * (len(self.COLUMNS) - c0)     # a blank line pastes blanks
            elif "\t" in ln:
                cells = ln.split("\t")
            elif "," in ln or ";" in ln:
                cells = [x for x in ln.replace(";", ",").split(",")]
            else:
                cells = ln.split()
            r = r0 + i
            while r >= self.table.rowCount():
                self._put_row(self.table.rowCount(), [""] * len(self.COLUMNS))
            for j, cell in enumerate(cells):
                c = c0 + j
                if c < len(self.COLUMNS):
                    self.table.item(r, c).setText(cell.strip())
        self._ensure_trailing()
        self.table.blockSignals(False)
        self.commit()

    def eventFilter(self, obj, ev):
        if obj is self.table and ev.type() == QEvent.KeyPress:
            if ev.matches(QKeySequence.Paste):
                self.paste_text(QApplication.clipboard().text())
                return True
            if ev.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.table.state() != QAbstractItemView.EditingState:
                self.table.blockSignals(True)
                for it in self.table.selectedItems():
                    it.setText("")
                self.table.blockSignals(False)
                self._changed()
                return True
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and self.table.state() != QAbstractItemView.EditingState:
                r, c = self.table.currentRow(), self.table.currentColumn()
                if r + 1 < self.table.rowCount():
                    self.table.setCurrentCell(r + 1, c)       # keyboard entry down a column
                return True
        return super().eventFilter(obj, ev)


def _num(text: str, kind: Kind, units: Units, col: int) -> float:
    try:
        return to_internal(float(text), kind, units)
    except ValueError:
        raise CellError([col])


class _DropDelegate(QStyledItemDelegate):
    """Corner / To next cells show a dropdown indicator even when blank
    (rev 5 §3 B step 4): the choice lives in the row editor below."""

    COLS = (2, 3)

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if index.column() in self.COLS:
            painter.save()
            painter.setPen(QColor(theme.current().muted))
            r = option.rect
            painter.drawText(r.adjusted(0, 0, -4, 0), Qt.AlignRight | Qt.AlignVCenter, "▾")
            painter.restore()


class VertexTable(LiveTable):
    """Profile feature vertices: Z and Ø per row, front to chuck. Corner
    column: ``C0.5`` chamfer or ``R1`` fillet (keyboard shortcuts for the
    row editor's Chamfer / Radius). To next shows Line or the arc, chosen in
    the row editor. Every row carries a persistent ``id`` (rev 5 R7) so a
    profile extent follows its vertices, not row numbers. ``new_chain``
    asks to move the rows from the current one down into a new feature."""

    COLUMNS = ("Z ({u})", "Ø ({u})", "Corner", "To next")
    REQUIRED = (0, 1)
    GAP_HOLDS = True
    NEXT_COL = 3
    new_chain = pyqtSignal(int)          # index (in committed vertices) where the new chain starts
    vertex_focused = pyqtSignal(object)  # committed vertex index of the current row, or None

    def __init__(self, parent=None):
        super().__init__("Vertices (front → chuck)", parent)
        b = QPushButton("Start new chain here")
        b.setToolTip("Move this row and the rows below it into a new profile feature "
                     "(shows what the split loses first)")
        b.clicked.connect(self._new_chain)
        row2 = QHBoxLayout()                 # own row: the inspector can be 280 px wide
        row2.addWidget(b)
        row2.addStretch(1)
        self.layout().insertLayout(2, row2)
        self.table.setItemDelegate(_DropDelegate(self.table))
        self.table.horizontalHeader().setMinimumSectionSize(36)
        self.table.horizontalHeader().setSectionResizeMode(self.NEXT_COL, QHeaderView.ResizeToContents)
        self.table.currentCellChanged.connect(self._current_changed)
        self._focused = None

    def row_texts(self, v: dict) -> List[str]:
        c = ""
        corner = v.get("corner")
        if corner:
            c = ("C" if corner.get("type") == "chamfer" else "R") + fmt_display(
                corner.get("size", corner.get("radius")), Kind.LENGTH, self.units)
        return [fmt_display(v.get("z"), Kind.AXIAL, self.units),
                fmt_display(v.get("d"), Kind.DIAMETER, self.units), c, ""]

    def row_extra(self, v: dict) -> dict:
        return {k: x for k, x in v.items() if k not in ("z", "d", "corner")}

    def _put_row(self, r: int, texts: List[str], extra: Optional[dict] = None) -> None:
        super()._put_row(r, texts, extra)
        it = self.table.item(r, self.NEXT_COL)
        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        it.setToolTip("Line or Arc to the next vertex: choose it in the row editor below")

    def set(self, values: list, units: Units) -> None:
        super().set(values, units)
        self._refresh_next()

    def _texts(self, r: int) -> List[str]:
        t = super()._texts(r)
        t[self.NEXT_COL] = ""             # display only, never parsed or counted as content
        return t

    def _refresh_next(self) -> None:
        from ..geometry.vertex_edit import to_next_text
        rows = [r for r in range(self.table.rowCount()) if any(self._texts(r))]
        self.table.blockSignals(True)
        for k, r in enumerate(rows):
            it = self.table.item(r, self.NEXT_COL)
            if it is not None:
                it.setText(to_next_text(self._extra(r), k == len(rows) - 1))
        for r in range(self.table.rowCount()):
            if r not in rows and self.table.item(r, self.NEXT_COL) is not None:
                self.table.item(r, self.NEXT_COL).setText("")
        self.table.blockSignals(False)

    def commit(self) -> None:
        super().commit()
        self._refresh_next()

    def _parse(self):
        self._assign_ids()
        return super()._parse()

    def _assign_ids(self) -> None:
        """Give every filled row a persistent id (kept in the row, so the
        same row keeps it across commits; a pasted duplicate gets a new one)."""
        rows = [r for r in range(self.table.rowCount()) if any(self._texts(r))]
        nums = [0]
        for r in range(self.table.rowCount()):
            vid = self._extra(r).get("id")
            if isinstance(vid, str) and vid[:1] == "v" and vid[1:].isdigit():
                nums.append(int(vid[1:]))
        nxt = max(nums) + 1
        used = set()
        for r in rows:
            ex = self._extra(r)
            if not ex.get("id") or ex["id"] in used:
                ex["id"] = f"v{nxt}"
                nxt += 1
                it = self.table.item(r, 0)
                was = self.table.signalsBlocked()
                self.table.blockSignals(True)
                it.setData(Qt.UserRole, ex)
                self.table.blockSignals(was)
            used.add(ex["id"])

    def parse_row(self, t: List[str], extra: dict) -> dict:
        v = {"z": _num(t[0], Kind.AXIAL, self.units, 0), "d": _num(t[1], Kind.DIAMETER, self.units, 1)}
        if v["d"] < 0:
            raise CellError([1])
        c = t[2].upper()
        if c:
            if c[0] not in "CR":
                raise CellError([2])
            size = _num(c[1:], Kind.LENGTH, self.units, 2)
            v["corner"] = {"type": "chamfer", "size": size} if c[0] == "C" else {"type": "fillet", "radius": size}
        v.update({k: x for k, x in extra.items() if k not in ("corner",)})
        if not c:
            v.pop("break_owner", None)
        return v

    def vertex_index(self, r: int) -> Optional[int]:
        if r < 0 or r >= self.table.rowCount() or not any(self._texts(r)):
            return None
        return sum(1 for k in range(r) if any(self._texts(k)))

    def select_vertex(self, i: int) -> None:
        """Select (and scroll to) the row of committed vertex ``i``."""
        rows = [r for r in range(self.table.rowCount()) if any(self._texts(r))]
        if 0 <= i < len(rows):
            self.table.setCurrentCell(rows[i], 0)
            self.table.scrollToItem(self.table.item(rows[i], 0))
            self._current_changed(rows[i], 0, -1, -1)

    def _current_changed(self, r, _c, _pr, _pc) -> None:
        i = self.vertex_index(r)
        if i != self._focused:
            self._focused = i
            self.vertex_focused.emit(i)

    def _new_chain(self) -> None:
        r = self.table.currentRow()
        if r <= 0:
            return
        n = sum(1 for k in range(r) if any(self._texts(k)))
        if self._values_or_none() is not None and n > 0:
            self.new_chain.emit(n)


class StockTable(LiveTable):
    """Local stock declarations (Setup.stock): side, Ø, Z front, Z back."""

    COLUMNS = ("OD / ID", "Ø ({u})", "Z front ({u})", "Z back ({u})")
    REQUIRED = (1, 2, 3)

    def __init__(self, parent=None):
        super().__init__("Local stock (known Ø over a Z range)", parent)
        self.table.setMinimumHeight(110)

    def row_texts(self, s: dict) -> List[str]:
        return [s.get("kind", "od"), fmt_display(s.get("d"), Kind.DIAMETER, self.units),
                fmt_display(s.get("z_front"), Kind.AXIAL, self.units),
                fmt_display(s.get("z_back"), Kind.AXIAL, self.units)]

    def row_extra(self, s: dict) -> dict:
        return {k: x for k, x in s.items() if k not in ("kind", "d", "z_front", "z_back")}

    def parse_row(self, t: List[str], extra: dict) -> dict:
        kind = (t[0] or "od").lower()
        if kind not in ("od", "id"):
            raise CellError([0])
        s = dict(extra)
        if "id" not in s:
            from ..model.document import new_id
            s["id"] = new_id("stock")
        s.update({"kind": kind, "d": _num(t[1], Kind.DIAMETER, self.units, 1),
                  "z_front": _num(t[2], Kind.AXIAL, self.units, 2),
                  "z_back": _num(t[3], Kind.AXIAL, self.units, 3)})
        return s

    def _parse(self):
        # a new row gets its id once and keeps it, so re-parsing is stable
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            if any(self._texts(r)) and "id" not in self._extra(r):
                from ..model.document import new_id
                ex = self._extra(r)
                ex["id"] = new_id("stock")
                self.table.item(r, 0).setData(Qt.UserRole, ex)
        self.table.blockSignals(False)
        return super()._parse()


def _fit_narrow(body) -> None:
    """Rev 5 §2: choice boxes size to a short minimum instead of their longest
    entry, so a 280-340 px inspector does not scroll sideways."""
    for cb in body.findChildren(QComboBox):
        cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(int(cb.property("minChars") or 8))


class ContextForm(QScrollArea):
    """Right-hand panel body: rebuilds for the current selection.

    ``doc`` is the gui.document.Document; edits go through ``doc.edit``.
    """

    # rev 5 R7: vertex editing and profile extents, shown by the section view
    vertex_focus = pyqtSignal(str, int)          # profile feature id, vertex row (-1 = none)
    vertex_draft = pyqtSignal(object)            # draft vertex list of the active profile, or None
    arc_candidates = pyqtSignal(object, object)  # [ArcCandidate], chosen (ccw, large)
    extent_preview = pyqtSignal(object)          # (feature id, a, b) or None
    lost_span = pyqtSignal(object)               # (feature id, a, b) or None
    request_select = pyqtSignal(str, str)        # (kind, id): select another item

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.units = Units.MM
        self.sel = ("job", None)
        self.setWidgetResizable(True)
        self.setMinimumWidth(280)          # rev 5 §2: narrower minimum (layout.INSPECTOR_MIN)
        self.pin = None                # workspace.PinnedSketch above the scroll area (rev 5 Q1)
        self._keep_once = False        # UX2: our own live edit, don't rebuild under the cursor
        self._last_merge = None        # (merge token, revision) of the last coalesced edit
        self.plan_source = None        # callable -> latest Plan (Quick Moves start), set by the window
        self.prefs = None              # vertex_editor.VertexPrefs, set by the window
        self.x_down = False
        self.vertex_table = None
        self._row_editor = None
        self._vertex_sel = None        # (feature id, row) kept across rebuilds
        self._split_box = None         # inline split preview of the open profile
        self.profile_source = None     # callable -> machine profile in use, set by the window
        self._live = {}                # name -> widget with update_resolved(): refreshed after edits and plans
        doc.changed.connect(self.plan_updated)

    def plan_updated(self) -> None:
        """A live edit or a new plan: refresh the derived values the current
        page shows (thread form) without rebuilding it under the cursor."""
        from PyQt5 import sip
        for k, w in list(self._live.items()):
            if not sip.isdeleted(w):
                w.update_resolved()
            else:
                del self._live[k]

    def live_edit(self, label: str, fn, merge=None, keep: bool = True) -> None:
        """One document edit from a live field or table.

        ``merge`` (a token from the source widget): consecutive commits with
        the same token become one undo step, so typing "1.25" with pauses is
        still a single meaningful edit. ``keep``: the widget already shows the
        value, so the form is not rebuilt (focus, cursor and incomplete rows
        survive); undo/redo and other edits still rebuild it."""
        svc = self.doc.svc
        n = len(svc._undo)
        coalesce = (merge is not None and self._last_merge is not None
                    and self._last_merge == (merge, svc.job.revision)
                    and n and svc._undo[-1][0] == label)
        self._keep_once = keep
        try:
            self.doc.edit(label, fn)
        finally:
            self._keep_once = False
        if coalesce and len(svc._undo) == n + 1:
            svc._undo.pop()                  # keep the state from before the first commit
            self.doc._sync_actions()
        self._last_merge = (merge, svc.job.revision) if merge is not None else None

    def set_units(self, units: Units) -> None:
        self.units = units
        self.refresh()

    # ---- cycle result (R1, UX review 5.2 §E) ------------------------------------
    cycle_results: dict = {}          # op id -> planner stats["cycle_result"], current revision only

    def cycle_result_text(self, op_id) -> str:
        r = self.cycle_results.get(op_id)
        if not r:
            return "Result: Generate to see which cycle is used."
        return f"{r['request']} → {r['code']} · {r['reason']}"

    def set_cycle_results(self, results: dict) -> None:
        """Update the shown result in place (the form is not rebuilt)."""
        self.cycle_results = dict(results or {})
        oid, lab = getattr(self, "_cycle_label", (None, None))
        if lab is not None:
            try:
                lab.setText(self.cycle_result_text(oid))
            except RuntimeError:          # the label went with an older form
                self._cycle_label = (None, None)

    # ---- pending local edits (R1, UX review 5.2 §1 item 5) --------------------
    def flush_pending(self) -> None:
        """Commit every debounced field and table now (Generate resolves
        outstanding edits before it plans)."""
        body = self.widget()
        if body is None:
            return
        for pf in body.findChildren(ParamForm):
            if pf._pending is not None:
                pf._timer.stop()
                pf._flush()
        for tb in body.findChildren(LiveTable):
            if tb._timer.isActive():
                tb.commit()

    def pending_items(self) -> list:
        """[(widget, description)] of entries kept locally because they are
        incomplete: invalid fields and incomplete or held table rows. The
        view keeps showing the last valid values for these."""
        body = self.widget()
        if body is None:
            return []
        out = []
        for tb in body.findChildren(LiveTable):
            _v, bad, _p, held = tb._parse()
            rows = sorted(set(bad) | set(held))
            if rows:
                out.append((tb, f"{tb.title() or 'Table'} row {', '.join(str(r + 1) for r in rows)}"))
        for w in body.findChildren(QWidget):
            if bool(w.property("invalid")) and not any(w is t or t.isAncestorOf(w) for t, _d in out):
                name = w.objectName()
                lab = name[2:] if name.startswith("f:") else (name or "field")
                out.append((w, lab))
        return out

    def focus_pending(self) -> bool:
        items = self.pending_items()
        if not items:
            return False
        w = items[0][0]
        self.ensureWidgetVisible(w)
        w.setFocus()
        return True

    def revert_pending(self) -> None:
        """Drop local incomplete entries: rebuild the form from the job."""
        self._keep_once = False
        self.refresh()

    def show_item(self, kind: str, ident: Optional[str]) -> None:
        if self._keep_once and (kind, ident) == self.sel and self.widget() is not None:
            return
        if (kind, ident) != self.sel:
            self._vertex_sel = None
            self.extent_preview.emit(None)
        self.sel = (kind, ident)
        self.refresh()

    def focus_vertex(self, fid: str, i: int) -> None:
        """A dot was clicked: select and scroll to its row."""
        if self.sel != ("feature", fid) or self.vertex_table is None:
            return
        self.vertex_table.select_vertex(i)

    def choose_arc(self, key) -> None:
        if self._row_editor is not None:
            self._row_editor.choose(key)

    # ---- build ------------------------------------------------------------
    def refresh(self) -> None:
        from PyQt5.QtWidgets import QApplication
        fw = QApplication.focusWidget()
        focus_name = fw.objectName() if fw is not None and self.isAncestorOf(fw) else ""
        scroll = self.verticalScrollBar().value()
        old = self.takeWidget()
        if old is not None:
            old.hide()
            old.deleteLater()     # may be inside one of its own signals
        if self.pin is not None:
            self.pin.clear()
        self.vertex_table = None
        self._row_editor = None
        self._split_box = None
        self._live = {}
        job = self.doc.job
        body = QWidget()
        lay = QVBoxLayout(body)
        kind, ident = self.sel
        if kind == "feature" and job.feature(ident):
            self._feature(lay, job.feature(ident))
        elif kind == "tool" and job.tool(ident):
            self._tool(lay, job.tool(ident))
        elif kind == "op" and job.operation(ident):
            self._op(lay, job.operation(ident))
        else:
            self._job(lay, job)
        lay.addStretch(1)
        _fit_narrow(body)
        self.setWidget(body)
        self.verticalScrollBar().setValue(scroll)
        if focus_name:
            w = body.findChild(QWidget, focus_name)
            if w is not None:
                w.setFocus()

    def _title(self, lay, text, sub=""):
        lab = QLabel(text)
        lab.setProperty("role", "title")
        lay.addWidget(lab)
        if sub:
            s = QLabel(sub)
            s.setProperty("role", "muted")
            s.setWordWrap(True)
            lay.addWidget(s)

    def _param_edit(self, form: "ParamForm", label: str, fn) -> None:
        """Route a ParamForm commit: typed values are live (kept, merged);
        choices and toggles rebuild the form (they can change the schema)."""
        tok = form.merge_token
        self.live_edit(label, fn, merge=tok, keep=tok is not None)

    def _job(self, lay, job) -> None:
        self._title(lay, "Job and setup", "Program units set the exported G-code. "
                    "View units change entry and display.")
        top = ParamForm()
        top.build([F("name", "Job name", widget="text"),
                   F("units", "Program units (G-code)", widget="choice", choices=("mm", "in"),
                     tip="G20/G21 of the generated program. Stored dimensions do not change; the view "
                         "follows the program units unless you pick other view units in the toolbar."),
                   F("work_offset", "Work offset", widget="choice", choices=("G54", "G55", "G56", "G57", "G58", "G59")),
                   F("held_side", "Held side", widget="choice", choices=("chuck", "tailstock", "both"))],
                  {"name": job.name, "units": job.units.value, "work_offset": job.setup.work_offset,
                   "held_side": job.setup.held_side}, self.units)

        def top_edit(key, value):
            def fn(j):
                if key == "name":
                    j.name = value or "Untitled"
                elif key == "units":
                    from ..units import Units as U
                    j.units = U.parse(value or "mm")
                else:
                    setattr(j.setup, key, value)
            self._param_edit(top, f"Set {key}", fn)
        top.edited.connect(top_edit)
        lay.addWidget(top)

        box = QGroupBox("Blank (optional full stock)")
        bl = QVBoxLayout(box)
        has = QCheckBox("Declare a full blank")
        has.setChecked(job.setup.blank is not None)
        bl.addWidget(has)
        bf = ParamForm()
        bf.build(BLANK_SCHEMA, job.setup.blank or {}, self.units)
        bf.setEnabled(job.setup.blank is not None)
        bl.addWidget(bf)

        def toggle_blank(on):
            def fn(j):
                if on and j.setup.blank is None:
                    j.setup.blank = {"d_outer": 32.0, "d_inner": 0.0, "z_front": 1.0, "z_back": -60.0}
                elif not on:
                    j.setup.blank = None
            self.doc.edit("Blank on" if on else "Blank off", fn)

        def blank_edit(key, value):
            def fn(j):
                b = dict(j.setup.blank or {})
                if value is None:
                    b.pop(key, None)
                else:
                    b[key] = value
                j.setup.blank = b
            self._param_edit(bf, f"Blank {key}", fn)
        has.toggled.connect(toggle_blank)
        bf.edited.connect(blank_edit)
        lay.addWidget(box)

        st = StockTable()
        st.set(job.setup.stock, self.units)

        def stock_edit(rows):
            self.live_edit("Edit local stock", lambda j: setattr(j.setup, "stock", rows))
        st.edited.connect(stock_edit)
        lay.addWidget(st)
        counts = QLabel(f"{len(job.features)} features · {len(job.tools)} tools · "
                        f"{len(job.operations)} operations · revision {job.revision}")
        counts.setProperty("role", "muted")
        lay.addWidget(counts)

    def _feature(self, lay, f) -> None:
        from .schema import FEATURE_LABELS
        kl = feature_label(f.kind, f.side)
        self._title(lay, f.name or kl, f"Feature · {kl} · {f.side.upper()}")
        head = ParamForm()
        head.build([F("name", "Name", widget="text"),
                    F("side", "Side", widget="choice", choices=("od", "id", "face"),
                      labels={"od": "OD (outside)", "id": "ID (bore)", "face": "Face"}),
                    F("kind", "Kind", widget="choice", choices=FEATURE_KINDS, labels=FEATURE_LABELS)],
                   {"name": f.name, "side": f.side, "kind": f.kind}, self.units)
        fid = f.id

        def head_edit(key, value):
            self._param_edit(head, f"Feature {key}", lambda j: setattr(j.feature(fid), key, value or ""))
        head.edited.connect(head_edit)
        lay.addWidget(head)
        schema = FEATURE_SCHEMAS.get(f.kind, [])
        if f.kind == "profile":
            from . import vertex_editor
            vertex_editor.build_profile(self, lay, f)
            self._split_note(lay, self.doc.job, f)
        elif f.kind == "thread":
            # rev 5.2 §3 E: search, short first screen, resolved values (gui/thread_form.py)
            from . import thread_form
            panel = thread_form.build(self, lay, f)
            self._live["thread"] = panel
            self._thread_conflict_bar(lay, fid, panel.advanced, panel.primary)
            schema = [F(k, k) for k in thread_form.KNOWN_KEYS]
        elif schema:
            pf = ParamForm()
            pf.build(schema, f.params, self.units)
            pf.edited.connect(lambda k, v: self._param_edit(pf, f"Feature {k}", lambda j: _set_param(j.feature(fid).params, k, v)))
            lay.addWidget(pf)
        extra = {k: v for k, v in unknown_keys(schema, f.params).items() if not (f.kind == "profile" and k == "vertices")}
        ex = ExtraParams()
        ex.set(extra)
        ex.edited.connect(lambda d: self.live_edit("Feature parameters", lambda j: _replace_unknown(j.feature(fid).params, schema, d, keep=("vertices",))))
        lay.addWidget(ex)
        try:
            from ..geometry.features import feature_chain
            res = feature_chain(f)
            if res.problems:
                warn = QLabel("⚠ " + "; ".join(res.problems))
                warn.setWordWrap(True)
                warn.setProperty("role", "warn")
                lay.addWidget(warn)
        except Exception as exc:
            lay.addWidget(QLabel(f"⚠ geometry: {exc}"))

    def _tool(self, lay, t) -> None:
        from . import tool_editor
        tool_editor.build(self, lay, t)

    def _op(self, lay, op) -> None:
        job = self.doc.job
        from . import quick
        pre = quick.preset_of(op)
        self._title(lay, op.name or quick.op_label(op),
                    f"{pre.family if pre else 'Operation'} · {quick.op_label(op)}"
                    + (f" · {OP_LABELS.get(op.type, op.type)} planner" if pre and pre.label != OP_LABELS.get(op.type) else ""))
        oid = op.id
        if op.type == "profile":
            # rev 5 R6: one toolpath with Roughing and Finishing sections
            from . import profile_form
            profile_form.build(self, lay, op)
            return
        head = ParamForm()
        tools = [""] + [f"T{t.number} {t.description or t.kind}" for t in job.tools]
        cur = job.tool(op.tool_id)
        head.build([F("name", "Name", widget="text"), F("enabled", "Enabled", widget="bool"),
                    F("tool", "Tool", widget="choice", choices=tuple(tools[1:]))],
                   {"name": op.name, "enabled": op.enabled,
                    "tool": f"T{cur.number} {cur.description or cur.kind}" if cur else None}, self.units)

        def head_edit(key, value):
            def fn(j):
                o = j.operation(oid)
                if key == "tool":
                    o.tool_id = None
                    if value:
                        idx = tools.index(value) - 1
                        o.tool_id = j.tools[idx].id if 0 <= idx < len(j.tools) else None
                elif key == "enabled":
                    o.enabled = bool(value)
                else:
                    o.name = value or ""
            self._param_edit(head, f"Operation {key}", fn)
        head.edited.connect(head_edit)
        lay.addWidget(head)
        self._tool_check(lay, job, op)
        if op.type in ("event", "quick_moves"):
            # rev 5 R4: typed manual forms instead of raw parameters
            from . import manual_forms
            (manual_forms.build_event if op.type == "event" else manual_forms.build_quick_moves)(self, lay, op)
            return

        feats = QGroupBox("Cuts features")
        fl = QVBoxLayout(feats)
        lw = QListWidget()
        lw.setMaximumHeight(110)
        for f in job.features:
            it = QListWidgetItem(f"{f.name or feature_label(f.kind, f.side)} ({f.side.upper()})")
            it.setData(Qt.UserRole, f.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if f.id in op.feature_ids else Qt.Unchecked)
            lw.addItem(it)

        def feats_changed(_item):
            ids = [lw.item(i).data(Qt.UserRole) for i in range(lw.count()) if lw.item(i).checkState() == Qt.Checked]
            self.doc.edit("Operation features", lambda j: setattr(j.operation(oid), "feature_ids", ids))
        lw.itemChanged.connect(feats_changed)
        fl.addWidget(lw)
        lay.addWidget(feats)

        f0 = job.feature(op.feature_ids[0]) if op.feature_ids else None
        schema = op_schema(op.type, f0.side if f0 is not None else "", op.params)
        pf = ParamForm()
        pf.build(schema, op.params, self.units)
        step_note = _step_note(op, cur, self.units)

        def param_edit(k, v):
            if k == "side" and op.type in ("rough_turn", "finish", "rough_contour") and v in ("od", "id"):
                self.doc.edit(f"Convert to {v.upper()}", lambda j: quick.convert_side(j, oid, v))
                return
            self._param_edit(pf, f"{op.type} {k}", lambda j: _set_param(j.operation(oid).params, k, v))
        pf.edited.connect(param_edit)
        box = QGroupBox("Parameters")
        bl = QVBoxLayout(box)
        bl.addWidget(pf)
        if any(f.widget == "cycle" for f in schema):
            cr = QLabel(self.cycle_result_text(oid))
            cr.setObjectName("cycleResult")
            cr.setWordWrap(True)
            cr.setProperty("role", "muted")
            bl.addWidget(cr)
            self._cycle_label = (oid, cr)
        if step_note:
            note = QLabel(step_note)
            note.setObjectName("stepMeaning")
            note.setWordWrap(True)
            note.setProperty("role", "muted")
            bl.addWidget(note)
        lay.addWidget(box)
        if op.type == "thread" and f0 is not None and f0.kind == "thread":
            # R9: resolved thread values and this operation's approach with its fix
            from . import thread_form
            panel = thread_form.ThreadPanel(self, f0, op_id=op.id)
            self._live["thread"] = panel
            lay.addWidget(panel)
        self._approach(lay, job, op)
        ex = ExtraParams()
        ex.set({k: v for k, v in unknown_keys(schema, op.params).items() if k != "approach"})
        ex.edited.connect(lambda d: self.live_edit("Operation parameters", lambda j: _replace_unknown(j.operation(oid).params, schema, d)))
        lay.addWidget(ex)
        if op.overrides:
            ov = QLabel("Manual overrides kept across regeneration: " + ", ".join(sorted(op.overrides)))
            ov.setWordWrap(True)
            lay.addWidget(ov)


    def _approach(self, lay, job, op) -> None:
        """R3: Advanced options -> Approach. Collapsed; inherits the machine
        profile; per-operation overrides stored separately in mm. X is a
        radial (radius) clearance and is never halved from a diameter."""
        from ..plan import entry
        if op.type not in entry.COVERED | {entry.PROFILE_PARENT}:
            return
        from ..profiles import get_profile
        oid = op.id
        try:
            prof = get_profile(job.machine)
        except KeyError:
            prof = None
        s = entry.resolve(op, prof)
        box = QGroupBox()
        box.setObjectName("approach_group")
        box.setProperty("inspectKey", "approach")
        head_key, reset_key = "approach_toggle", "approach_reset"
        v = QVBoxLayout(box)
        head = QPushButton(("▸ " if not getattr(self, "_approach_open", False) else "▾ ")
                           + "Advanced options · " + entry.summary(s, self.units.value))
        head.setObjectName("approach_toggle")
        head.setProperty("inspectKey", head_key)
        from PyQt5.QtWidgets import QSizePolicy
        head.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)   # narrow inspector: clip, full text in tip
        head.setToolTip(head.text()[2:])
        head.setFlat(True)
        head.setCheckable(True)
        head.setChecked(bool(getattr(self, "_approach_open", False)))
        v.addWidget(head)
        body = QWidget()
        body.setObjectName("approach_body")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        u = self.units.value
        fields = [F("x_position_mm", "X positioning clearance, radial (+X away from the part)", Kind.RADIUS,
                    tip="Room for rapid positioning, as a radius. Diameter equivalent "
                        f"{fmt_display(s.x_position_diameter_mm, Kind.DIAMETER, self.units)} {u}"),
                  F("z_position_mm", "Z positioning clearance (+Z off the face)", Kind.AXIAL,
                    tip="Axial room for rapid positioning"),
                  F("feed_approach_mm", "Feed approach before contact", Kind.LENGTH,
                    tip="Travel under feed before predicted contact along the incoming path. "
                        "Minimum .010 in (.254 mm), overrides included. Applies to generated "
                        "entries; drill pecks, threads, Quick Moves and custom blocks keep their own rules.")]
        form = ParamForm()
        form.build(fields, dict(s.overridden), self.units)
        for lab in form.findChildren(QLabel):      # long labels wrap in a 280 px inspector (R6)
            lab.setWordWrap(True)
        for f in fields:
            w = form.widgets.get(f.key)
            if isinstance(w, QLineEdit):
                w.setPlaceholderText(f"machine {fmt_display(s.machine[f.key], f.kind, self.units)}")
        bl.addWidget(form)
        dia = QLabel(f"X clearance on diameter: {fmt_display(s.x_position_diameter_mm, Kind.DIAMETER, self.units)} {u}")
        dia.setObjectName("approach_diameter")
        dia.setWordWrap(True)
        dia.setProperty("role", "hint")
        bl.addWidget(dia)
        status = QLabel("")
        status.setObjectName("approach_status")
        status.setWordWrap(True)
        bl.addWidget(status)
        reset = QPushButton("Reset to machine defaults")
        reset.setObjectName("approach_reset")
        reset.setProperty("inspectKey", reset_key)
        reset.setEnabled(bool(s.overridden) or "clear_radial" in op.params or "clear_axial" in op.params)
        bl.addWidget(reset)
        body.setVisible(head.isChecked())
        v.addWidget(body)

        def toggled(on):
            self._approach_open = bool(on)
            body.setVisible(on)
            head.setText(("▾ " if on else "▸ ") + "Advanced options · " + entry.summary(s, u))
        head.toggled.connect(toggled)

        def edited(key, value):
            probs = entry.validate({key: value}) if value is not None else []
            w = form.widgets.get(key)
            if probs:
                if w is not None:
                    _set_invalid(w, True)
                status.setText(probs[0])       # rejected at entry: never stored
                return
            if w is not None:
                _set_invalid(w, False)
            status.setText("")
            reset.setEnabled(True)
            self._param_edit(form, f"Approach {key}",
                             lambda j: entry.set_override(j.operation(oid), key, value))
        form.edited.connect(edited)
        reset.clicked.connect(lambda: self.doc.edit("Reset approach to machine defaults",
                                                     lambda j: entry.reset_to_machine(j.operation(oid))))
        lay.addWidget(box)

    def _tool_check(self, lay, job, op) -> None:
        """UX18 / UXB-Q6: list tool problems (kind, reach, minimum bore) and
        offer explicit, single-undo fixes; the selected tool is never
        replaced without the operator accepting it."""
        from . import quick
        oid = op.id
        probs = quick.tool_problems(job, op)
        if probs:
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            lab = QLabel("\n".join(probs))
            lab.setWordWrap(True)
            lab.setProperty("role", "hint")
            lab.setObjectName("tool_problems")
            row.addWidget(lab, 1)
            want = quick.wanted_tool_kind(op)
            cand = next((t for t in sorted(job.tools, key=lambda t: t.number)
                         if t.id != op.tool_id and t.kind == want and not quick.tool_problems(job, op, t)), None)
            if cand is not None:
                b = QPushButton(f"Use T{cand.number}")
                b.setObjectName("use_tool")
                tid = cand.id
                b.clicked.connect(lambda: self.doc.edit(f"Use T{cand.number}",
                                                        lambda j: setattr(j.operation(oid), "tool_id", tid)))
                row.addWidget(b)
            lay.addWidget(box)
        side = (op.params or {}).get("side")
        if op.type in ("rough_turn", "finish", "rough_contour") and side in ("od", "id"):
            other = "id" if side == "od" else "od"
            t = quick.conversion_tool(job, op, other)
            cur = job.tool(op.tool_id)
            use = t if t is not None and (cur is None or cur.id != t.id) else None
            text = f"Convert to {other.upper()}" + (f" and use T{use.number}" if use else "")
            b = QPushButton(text)
            b.setObjectName("convert_side")
            b.setToolTip("One undoable step: side, preset and default cutting values"
                         + (", and the tool" if use else "; the tool stays as selected"))
            tid = use.id if use else None
            b.clicked.connect(lambda: self.doc.edit(text, lambda j: quick.convert_side(j, oid, other, tid)))
            lay.addWidget(b)

    def split_text(self, fid: str, n: int) -> str:
        """rev 5 R7 ("Mind the split"): what a split before row ``n`` loses."""
        from ..geometry.vertex_edit import split_preview
        from ..model.extent import split_impact
        f = self.doc.job.feature(fid)
        sp = split_preview(list(f.params.get("vertices", [])), n) if f is not None else None
        if sp is None:
            return ""
        return "\n".join(sp.lines() + split_impact(self.doc.job, fid, n)
                         + ["The new profile is not joined to this one; nothing bridges the gap."])

    def preview_split(self, fid: str, n: int) -> None:
        """rev 5 R7: show the lost span (dashed on the part) and affected
        breaks and ranges inline, with Split / Cancel. No modal dialog."""
        box = getattr(self, "_split_box", None)
        if box is None:
            return self._split_profile(fid, n)
        self._split_text.setText(self.split_text(fid, n))
        self._split_pending = (fid, n)
        box.setVisible(True)
        self.lost_span.emit((fid, n - 1, n))
        self.ensureWidgetVisible(box)

    def _split_decide(self, go: bool) -> None:
        pend = getattr(self, "_split_pending", None)
        self._split_pending = None
        self.lost_span.emit(None)
        if self._split_box is not None:
            self._split_box.setVisible(False)
        if go and pend:
            self._split_profile(*pend)

    def _split_profile(self, fid: str, n: int) -> None:
        """UXB-Q4: one chain per profile. Rows from index ``n`` move to a new
        named profile in one undoable step; operations keep cutting the
        original and the new profile lists them for reassignment. Rev 5 R7:
        the button path previews the loss first (``preview_split``)."""
        from ..model.document import new_id
        nid = new_id("feat")

        def fn(j):
            f = j.feature(fid)
            verts = list(f.params.get("vertices", []))
            if not 0 < n < len(verts):
                return
            base = f.name or "Profile"
            names = {x.name for x in j.features}
            k = 2
            while f"{base} {k}" in names:
                k += 1
            f.params["vertices"] = verts[:n]
            c = type(f).from_dict({**f.to_dict(), "id": nid, "name": f"{base} {k}",
                                   "params": {**f.params, "vertices": verts[n:]},
                                   "provenance": f"split from {fid}"})
            j.features.insert(j.features.index(f) + 1, c)
        self.doc.edit("Start new chain", fn)

    def _split_note(self, lay, job, f) -> None:
        """Operations that cut the profile this one was split from (UXB-Q4)."""
        prov = str(getattr(f, "provenance", "") or "")
        if not prov.startswith("split from "):
            return
        src = prov[len("split from "):]
        ops = [o for o in job.operations if src in o.feature_ids and f.id not in o.feature_ids]
        if not ops:
            return
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        lab = QLabel("Split from another profile. " + ", ".join(o.name or o.type for o in ops)
                     + (" cuts" if len(ops) == 1 else " cut") + " only the original; add this chain if needed.")
        lab.setWordWrap(True)
        lab.setProperty("role", "hint")
        row.addWidget(lab, 1)
        b = QPushButton("Add to " + ("operation" if len(ops) == 1 else f"{len(ops)} operations"))
        b.setObjectName("split_assign")
        ids, fid = [o.id for o in ops], f.id

        def assign(j):
            for oid in ids:
                o = j.operation(oid)
                if o is not None and fid not in o.feature_ids:
                    o.feature_ids.append(fid)
        b.clicked.connect(lambda: self.doc.edit("Assign split profile", assign))
        row.addWidget(b)
        lay.addWidget(box)


    def _thread_conflict_bar(self, lay, fid: str, *forms) -> None:
        """Pitch or form edited away from a catalogued designation: offer
        "Use custom thread" or "Restore standard" (Codex T7 follow-up). Shown
        while the stored values conflict; planning refuses until resolved."""
        from ..threads.resolve import conflicts, restore_standard, use_custom_thread
        box = QWidget()
        box.setObjectName("thread_conflict")
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        lab = QLabel()
        lab.setWordWrap(True)
        lab.setProperty("role", "hint")
        row.addWidget(lab, 1)
        custom = QPushButton("Use custom thread")
        custom.setObjectName("thread_use_custom")
        custom.setToolTip("Keep the edited form and pitch; drop the standard class and use the basic PD")
        std = QPushButton("Restore standard")
        std.setObjectName("thread_restore_standard")
        std.setToolTip("Form and pitch from the designation again")
        row.addWidget(custom)
        row.addWidget(std)
        lay.addWidget(box)

        def update(*_):
            f = self.doc.job.feature(fid)
            con = conflicts(f.params) if f is not None else ()
            box.setVisible(bool(con))
            if con:
                lab.setText(f"Differs from {f.params.get('designation')}: "
                            + "; ".join(c.text() for c in con) + ".")
        custom.clicked.connect(lambda: self.doc.edit("Use custom thread",
                                                     lambda j: use_custom_thread(j.feature(fid).params)))
        std.clicked.connect(lambda: self.doc.edit("Restore standard thread",
                                                  lambda j: restore_standard(j.feature(fid).params)))
        for pf in forms:
            pf.edited.connect(update)
        update()


def _set_param(params: dict, key: str, value) -> None:
    if value is None:
        params.pop(key, None)
    else:
        params[key] = value


def _replace_unknown(params: dict, schema, new: dict, keep=()) -> None:
    known = {f.key for f in schema} | set(keep)
    for k in [k for k in params if k not in known]:
        del params[k]
    for k, v in new.items():
        if k not in known:
            params[k] = v
