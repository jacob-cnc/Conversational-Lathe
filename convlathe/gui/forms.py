"""Contextual forms for the selected job, feature, tool or operation.

Fields are built from :mod:`schema`. Numbers display in the chosen display
units and are converted back to mm on commit, so toggling units never edits
the job. Each committed field is one undoable document edit.
"""

from __future__ import annotations

import json
from typing import Callable, Dict, List, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QDoubleValidator, QIntValidator
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
                             QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
                             QHeaderView, QAbstractItemView)

from ..units import Kind, Units, from_internal, to_internal
from .schema import (BLANK_SCHEMA, F, FEATURE_KINDS, FEATURE_SCHEMAS, OP_LABELS, OP_SCHEMAS,
                     TOOL_SCHEMA, unknown_keys)

UNIT_SUFFIX = {Kind.DIAMETER: "{u}", Kind.RADIUS: "{u}", Kind.AXIAL: "{u}", Kind.LENGTH: "{u}",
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
        x = from_internal(float(v), kind or Kind.COUNT, units)
    except (TypeError, ValueError):
        return str(v)
    dec = units.decimals + (1 if kind in (Kind.FEED_PER_REV, Kind.PITCH) else 0)
    s = f"{x:.{dec}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class ParamForm(QWidget):
    """Form for a flat dict of values described by a list of ``F``."""

    edited = pyqtSignal(str, object)     # key, stored value (mm) or None to clear

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout_ = QFormLayout(self)
        self.layout_.setLabelAlignment(Qt.AlignRight)
        self.widgets: Dict[str, QWidget] = {}
        self.units = Units.MM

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

    def _make(self, f: F, v) -> QWidget:
        if f.widget == "choice":
            w = QComboBox()
            w.addItem("")
            w.addItems(list(f.choices))
            if v is not None and str(v) not in f.choices:
                w.addItem(str(v))
            w.setCurrentText("" if v is None else str(v))
            w.activated.connect(lambda _i, w=w, f=f: self.edited.emit(f.key, w.currentText() or None))
            return w
        if f.widget == "bool":
            w = QCheckBox()
            w.setChecked(bool(v))
            w.toggled.connect(lambda on, f=f: self.edited.emit(f.key, bool(on)))
            return w
        if f.widget == "json":
            w = QPlainTextEdit(json.dumps(v if v is not None else [], indent=1))
            w.setMaximumHeight(120)
            btn = QPushButton("Apply")
            box = QWidget()
            lay = QVBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(w)
            lay.addWidget(btn)

            def apply_json(w=w, f=f):
                try:
                    self.edited.emit(f.key, json.loads(w.toPlainText() or "null"))
                    w.setStyleSheet("")
                except ValueError:
                    w.setStyleSheet("background:#fee2e2")
            btn.clicked.connect(apply_json)
            return box
        w = QLineEdit(fmt_display(v, f.kind, self.units, f.widget) if f.widget != "text" else (v or ""))
        if f.widget == "int":
            w.setValidator(QIntValidator())
        elif f.widget == "number":
            val = QDoubleValidator()
            val.setNotation(QDoubleValidator.StandardNotation)
            w.setValidator(val)
        w.setProperty("orig", w.text())
        w.editingFinished.connect(lambda w=w, f=f: self._commit_line(w, f))
        return w

    def _commit_line(self, w: QLineEdit, f: F) -> None:
        txt = w.text().strip()
        if txt == w.property("orig"):
            return
        w.setProperty("orig", txt)
        if f.widget == "text":
            self.edited.emit(f.key, txt)
            return
        if txt == "":
            self.edited.emit(f.key, None)
            return
        try:
            if f.widget == "int":
                self.edited.emit(f.key, int(txt))
            else:
                self.edited.emit(f.key, to_internal(float(txt), f.kind or Kind.COUNT, self.units))
        except ValueError:
            w.setStyleSheet("background:#fee2e2")


class ExtraParams(QGroupBox):
    """Parameters a planner stored that the schema does not know (kept, editable)."""

    edited = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__("Other parameters (JSON, mm)", parent)
        lay = QVBoxLayout(self)
        self.text = QPlainTextEdit()
        self.text.setMaximumHeight(90)
        self.btn = QPushButton("Apply")
        lay.addWidget(self.text)
        lay.addWidget(self.btn)
        self.btn.clicked.connect(self._apply)

    def set(self, d: dict) -> None:
        self.text.setPlainText(json.dumps(d, indent=1) if d else "{}")
        self.text.setStyleSheet("")

    def _apply(self) -> None:
        try:
            d = json.loads(self.text.toPlainText() or "{}")
            if not isinstance(d, dict):
                raise ValueError
            self.edited.emit(d)
        except ValueError:
            self.text.setStyleSheet("background:#fee2e2")


class VertexTable(QGroupBox):
    """Profile feature vertices: Z and Ø per row, front to chuck."""

    edited = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__("Vertices (front → chuck)", parent)
        lay = QVBoxLayout(self)
        self.table = QTableWidget(0, 3)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        for text, fn in (("Add", self._add), ("Remove", self._remove), ("Apply", self._apply)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.units = Units.MM
        self._extra: List[dict] = []

    def set(self, vertices: list, units: Units) -> None:
        self.units = units
        self.table.setHorizontalHeaderLabels([f"Z ({units.value})", f"Ø ({units.value})", "Corner"])
        self.table.setRowCount(0)
        self._extra = []
        for v in vertices:
            self._append(v.get("z"), v.get("d"), v.get("corner"))
            self._extra.append({k: x for k, x in v.items() if k not in ("z", "d", "corner")})

    def _append(self, z, d, corner=None) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(fmt_display(z, Kind.AXIAL, self.units)))
        self.table.setItem(r, 1, QTableWidgetItem(fmt_display(d, Kind.DIAMETER, self.units)))
        c = ""
        if corner:
            c = ("C" if corner.get("type") == "chamfer" else "R") + fmt_display(
                corner.get("size", corner.get("radius")), Kind.LENGTH, self.units)
        self.table.setItem(r, 2, QTableWidgetItem(c))

    def _add(self) -> None:
        self._append(None, None)
        self._extra.append({})

    def _remove(self) -> None:
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            if r < len(self._extra):
                self._extra.pop(r)

    def _apply(self) -> None:
        out = []
        try:
            for r in range(self.table.rowCount()):
                z = float(self.table.item(r, 0).text())
                d = float(self.table.item(r, 1).text())
                v = {"z": to_internal(z, Kind.AXIAL, self.units), "d": to_internal(d, Kind.DIAMETER, self.units)}
                c = (self.table.item(r, 2).text() if self.table.item(r, 2) else "").strip().upper()
                if c:
                    size = to_internal(float(c[1:]), Kind.LENGTH, self.units)
                    v["corner"] = {"type": "chamfer", "size": size} if c[0] == "C" else {"type": "fillet", "radius": size}
                if r < len(self._extra):
                    v.update(self._extra[r])
                out.append(v)
        except (AttributeError, ValueError, IndexError):
            self.setStyleSheet("QTableWidget{background:#fee2e2}")
            return
        self.setStyleSheet("")
        self.edited.emit(out)


class StockTable(QGroupBox):
    """Local stock declarations (Setup.stock): kind, Ø, Z front, Z back."""

    edited = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__("Local stock (known Ø over a Z range)", parent)
        lay = QVBoxLayout(self)
        self.table = QTableWidget(0, 4)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMaximumHeight(140)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        for text, fn in (("Add", self._add), ("Remove", self._remove), ("Apply", self._apply)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.units = Units.MM
        self._rows: List[dict] = []

    def set(self, stock: list, units: Units) -> None:
        self.units = units
        self.table.setHorizontalHeaderLabels(["od/id", f"Ø ({units.value})", "Z front", "Z back"])
        self.table.setRowCount(0)
        self._rows = [dict(s) for s in stock]
        for s in stock:
            self._append(s)

    def _append(self, s: dict) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(s.get("kind", "od")))
        self.table.setItem(r, 1, QTableWidgetItem(fmt_display(s.get("d"), Kind.DIAMETER, self.units)))
        self.table.setItem(r, 2, QTableWidgetItem(fmt_display(s.get("z_front"), Kind.AXIAL, self.units)))
        self.table.setItem(r, 3, QTableWidgetItem(fmt_display(s.get("z_back"), Kind.AXIAL, self.units)))

    def _add(self) -> None:
        from ..model.document import new_id
        s = {"id": new_id("stock"), "kind": "od"}
        self._rows.append(s)
        self._append(s)

    def _remove(self) -> None:
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            self._rows.pop(r)

    def _apply(self) -> None:
        out = []
        try:
            for r in range(self.table.rowCount()):
                s = dict(self._rows[r])
                s["kind"] = self.table.item(r, 0).text().strip().lower() or "od"
                s["d"] = to_internal(float(self.table.item(r, 1).text()), Kind.DIAMETER, self.units)
                s["z_front"] = to_internal(float(self.table.item(r, 2).text()), Kind.AXIAL, self.units)
                s["z_back"] = to_internal(float(self.table.item(r, 3).text()), Kind.AXIAL, self.units)
                out.append(s)
        except (AttributeError, ValueError):
            self.setStyleSheet("QTableWidget{background:#fee2e2}")
            return
        self.setStyleSheet("")
        self.edited.emit(out)


class ContextForm(QScrollArea):
    """Right-hand panel body: rebuilds for the current selection.

    ``doc`` is the gui.document.Document; edits go through ``doc.edit``.
    """

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.units = Units.MM
        self.sel = ("job", None)
        self.setWidgetResizable(True)
        self.setMinimumWidth(360)

    def set_units(self, units: Units) -> None:
        self.units = units
        self.refresh()

    def show_item(self, kind: str, ident: Optional[str]) -> None:
        self.sel = (kind, ident)
        self.refresh()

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
        self.setWidget(body)
        self.verticalScrollBar().setValue(scroll)
        if focus_name:
            w = body.findChild(QWidget, focus_name)
            if w is not None:
                w.setFocus()

    def _title(self, lay, text, sub=""):
        lab = QLabel(f"<b style='font-size:13pt'>{text}</b>" + (f"<br><span style='color:#666'>{sub}</span>" if sub else ""))
        lay.addWidget(lab)

    def _job(self, lay, job) -> None:
        self._title(lay, "Job and setup", "Storage is mm; units here are display only")
        top = ParamForm()
        top.build([F("name", "Job name", widget="text"),
                   F("units", "Program units", widget="choice", choices=("mm", "in"),
                     tip="G20/G21 of the generated program"),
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
            self.doc.edit(f"Set {key}", fn)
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
            self.doc.edit(f"Blank {key}", fn)
        has.toggled.connect(toggle_blank)
        bf.edited.connect(blank_edit)
        lay.addWidget(box)

        st = StockTable()
        st.set(job.setup.stock, self.units)

        def stock_edit(rows):
            self.doc.edit("Edit local stock", lambda j: setattr(j.setup, "stock", rows))
        st.edited.connect(stock_edit)
        lay.addWidget(st)
        counts = QLabel(f"{len(job.features)} features · {len(job.tools)} tools · "
                        f"{len(job.operations)} operations · revision {job.revision}")
        counts.setStyleSheet("color:#666")
        lay.addWidget(counts)

    def _feature(self, lay, f) -> None:
        self._title(lay, f.name or f.kind.title(), f"Feature · {f.kind} · {f.side} · {f.id}")
        head = ParamForm()
        head.build([F("name", "Name", widget="text"),
                    F("side", "Side", widget="choice", choices=("od", "id", "face")),
                    F("kind", "Kind", widget="choice", choices=FEATURE_KINDS)],
                   {"name": f.name, "side": f.side, "kind": f.kind}, self.units)
        fid = f.id

        def head_edit(key, value):
            self.doc.edit(f"Feature {key}", lambda j: setattr(j.feature(fid), key, value or ""))
        head.edited.connect(head_edit)
        lay.addWidget(head)
        schema = FEATURE_SCHEMAS.get(f.kind, [])
        if f.kind == "profile":
            vt = VertexTable()
            vt.set(f.params.get("vertices", []), self.units)
            vt.edited.connect(lambda verts: self.doc.edit(
                "Edit vertices", lambda j: j.feature(fid).params.__setitem__("vertices", verts)))
            lay.addWidget(vt)
        elif schema:
            pf = ParamForm()
            pf.build(schema, f.params, self.units)
            pf.edited.connect(lambda k, v: self.doc.edit(f"Feature {k}", lambda j: _set_param(j.feature(fid).params, k, v)))
            lay.addWidget(pf)
        extra = {k: v for k, v in unknown_keys(schema, f.params).items() if not (f.kind == "profile" and k == "vertices")}
        ex = ExtraParams()
        ex.set(extra)
        ex.edited.connect(lambda d: self.doc.edit("Feature parameters", lambda j: _replace_unknown(j.feature(fid).params, schema, d, keep=("vertices",))))
        lay.addWidget(ex)
        try:
            from ..geometry.features import feature_chain
            res = feature_chain(f)
            if res.problems:
                warn = QLabel("⚠ " + "; ".join(res.problems))
                warn.setWordWrap(True)
                warn.setStyleSheet("color:#b45309")
                lay.addWidget(warn)
        except Exception as exc:
            lay.addWidget(QLabel(f"⚠ geometry: {exc}"))

    def _tool(self, lay, t) -> None:
        self._title(lay, f"T{t.number}  {t.description or t.kind}", f"Tool · {t.kind} · {t.id}")
        pf = ParamForm()
        pf.build(TOOL_SCHEMA, t.to_dict(), self.units)
        tid = t.id

        def edit(key, value):
            def fn(j):
                tool = j.tool(tid)
                if key == "number" and value is not None and any(
                        x.number == value and x.id != tid for x in j.tools):
                    raise ValueError(f"T{value} is already used")
                if key == "number" and value is None:
                    return
                if key in ("ref_corner",):
                    tool.extra[key] = value          # stored with the tool's extras
                else:
                    setattr(tool, key, value if key not in ("lateral",) else bool(value))
            try:
                self.doc.edit(f"Tool {key}", fn)
            except ValueError as exc:
                from PyQt5.QtWidgets import QMessageBox
                QMessageBox.warning(self, "Tool", str(exc))
                self.refresh()
        pf.edited.connect(edit)
        lay.addWidget(pf)
        note = QLabel("Direct T number. Measured offsets and wear stay in the controller tool table.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#666")
        lay.addWidget(note)

    def _op(self, lay, op) -> None:
        job = self.doc.job
        self._title(lay, op.name or OP_LABELS.get(op.type, op.type),
                    f"Operation · {OP_LABELS.get(op.type, op.type)} · {op.id}")
        oid = op.id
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
            self.doc.edit(f"Operation {key}", fn)
        head.edited.connect(head_edit)
        lay.addWidget(head)

        feats = QGroupBox("Cuts features")
        fl = QVBoxLayout(feats)
        lw = QListWidget()
        lw.setMaximumHeight(110)
        for f in job.features:
            it = QListWidgetItem(f"{f.name or f.kind} ({f.side})")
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

        schema = OP_SCHEMAS.get(op.type, [])
        pf = ParamForm()
        pf.build(schema, op.params, self.units)
        pf.edited.connect(lambda k, v: self.doc.edit(f"{op.type} {k}", lambda j: _set_param(j.operation(oid).params, k, v)))
        box = QGroupBox("Parameters")
        QVBoxLayout(box).addWidget(pf)
        lay.addWidget(box)
        ex = ExtraParams()
        ex.set(unknown_keys(schema, op.params))
        ex.edited.connect(lambda d: self.doc.edit("Operation parameters", lambda j: _replace_unknown(j.operation(oid).params, schema, d)))
        lay.addWidget(ex)
        if op.overrides:
            ov = QLabel("Manual overrides kept across regeneration: " + ", ".join(sorted(op.overrides)))
            ov.setWordWrap(True)
            lay.addWidget(ov)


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
