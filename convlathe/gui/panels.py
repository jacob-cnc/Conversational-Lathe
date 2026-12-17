"""Bottom panels (findings, NGC with line <-> move sync) and quick entry."""

from __future__ import annotations

from typing import Dict, List, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QTextCharFormat, QTextCursor, QTextFormat
from PyQt5.QtWidgets import (QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                             QPushButton, QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
                             QComboBox)
from PyQt5.QtGui import QDoubleValidator

from ..units import Kind, Units, from_internal, to_internal

SEV_COLOR = {"info": "#2563eb", "warning": "#b45309", "acknowledge": "#7c3aed", "refuse": "#b91c1c"}


class FindingsPanel(QWidget):
    focus_finding = pyqtSignal(object)          # Finding
    acknowledge = pyqtSignal(str)               # finding key

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Severity", "Code", "Message", "Operation", "Location"])
        self.tree.setColumnWidth(0, 90)
        self.tree.setColumnWidth(1, 190)
        self.tree.setColumnWidth(2, 520)
        self.tree.itemClicked.connect(self._clicked)
        lay.addWidget(self.tree)
        row = QHBoxLayout()
        self.status = QLabel("Not generated")
        self.ack_btn = QPushButton("Acknowledge selected")
        self.ack_btn.setEnabled(False)
        self.ack_btn.clicked.connect(self._ack)
        row.addWidget(self.status, 1)
        row.addWidget(self.ack_btn)
        lay.addLayout(row)
        self._findings: List = []
        self.units = Units.MM

    def set_findings(self, findings, job, notes: List[str] = ()) -> None:
        self.tree.clear()
        self._findings = list(findings)
        acked = set(job.acknowledged)
        for n, f in enumerate(sorted(self._findings, key=lambda f: -f.severity.rank)):
            op = job.operation(f.op_id) if f.op_id else None
            loc = ""
            if f.location:
                z, r = f.location
                loc = (f"Z{from_internal(z, Kind.AXIAL, self.units):.3f} "
                       f"Ø{from_internal(2 * r, Kind.DIAMETER, self.units):.3f}")
            sev = f.severity.value + (" ✓" if f.key in acked else "")
            it = QTreeWidgetItem([sev, f.code, f.message, (op.name if op else (f.op_id or "")), loc])
            it.setForeground(0, QColor(SEV_COLOR.get(f.severity.value, "#333")))
            it.setToolTip(2, f.message + ("\nActions: " + ", ".join(f.actions) if f.actions else ""))
            it.setData(0, Qt.UserRole, f)
            self.tree.addTopLevelItem(it)
        for msg in notes:
            it = QTreeWidgetItem(["note", "", msg, "", ""])
            it.setForeground(0, QColor("#6b7280"))
            self.tree.addTopLevelItem(it)
        counts = {}
        for f in self._findings:
            counts[f.severity.value] = counts.get(f.severity.value, 0) + 1
        self._summary = " · ".join(f"{v} {k}" for k, v in counts.items()) or "No findings"
        self.status.setText(self._summary + self._check_note)

    _summary = "Not generated"
    _check_note = ""

    def set_checking(self, running: bool, seconds: Optional[float] = None) -> None:
        """W1-Q2: material and holder checks run in the background; say so
        until they report, so a short list is not read as a clean result."""
        if running:
            self._check_note = "   ⏳ checking material and holder…"
        elif seconds is not None:
            self._check_note = f"   ✓ material and holder checked ({seconds:.1f} s)"
        else:
            self._check_note = ""
        self.status.setText(self._summary + self._check_note)
        self.status.setStyleSheet("color:#b45309" if running else "")

    def _clicked(self, it, _col) -> None:
        f = it.data(0, Qt.UserRole)
        self.ack_btn.setEnabled(bool(f) and f.severity.value == "acknowledge")
        if f:
            self.focus_finding.emit(f)

    def _ack(self) -> None:
        it = self.tree.currentItem()
        f = it.data(0, Qt.UserRole) if it else None
        if f:
            self.acknowledge.emit(f.key)


class NgcPanel(QWidget):
    """Read-only program text. Clicking a line reports its move ids; the
    playback position highlights the lines of the current move."""

    line_moves = pyqtSignal(list)               # move ids for the clicked line

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.info = QLabel("No program")
        lay.addWidget(self.info)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        f = QFont("Monospace")
        f.setStyleHint(QFont.TypeWriter)
        self.text.setFont(f)
        self.text.cursorPositionChanged.connect(self._cursor)
        lay.addWidget(self.text)
        self.line_map: Dict[int, List[str]] = {}
        self.move_lines: Dict[str, List[int]] = {}
        self._quiet = False

    def set_result(self, post, stale: bool = False, note: str = "") -> None:
        self._quiet = True
        if post is None:
            self.text.setPlainText("")
            self.line_map, self.move_lines = {}, {}
            self.info.setText(note or "No program")
        else:
            self.text.setPlainText(post.text)
            self.line_map = dict(post.line_map or {})
            self.move_lines = dict(post.move_lines or {})
            self.info.setText(f"{post.units.value} · {len(post.text.splitlines())} lines · "
                              f"rev {post.job_revision} · sha256 {post.digest[:12]}"
                              + ("   ⚠ STALE: job changed since generation" if stale else ""))
        self._quiet = False

    def mark_stale(self, stale: bool) -> None:
        t = self.info.text().split("   ⚠")[0]
        self.info.setText(t + ("   ⚠ STALE: job changed since generation" if stale else ""))
        self.info.setStyleSheet("color:#b91c1c" if stale else "")

    def show_move(self, move_id: Optional[str]) -> None:
        lines = self.move_lines.get(move_id, []) if move_id else []
        sels = []
        for ln in lines:
            block = self.text.document().findBlockByNumber(ln - 1)
            if not block.isValid():
                continue
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(QColor("#fde68a"))
            sel.format.setProperty(QTextFormat.FullWidthSelection, True)
            sel.cursor = QTextCursor(block)
            sels.append(sel)
        self.text.setExtraSelections(sels)
        if lines:
            self._quiet = True
            block = self.text.document().findBlockByNumber(lines[0] - 1)
            self.text.setTextCursor(QTextCursor(block))
            self.text.centerCursor()
            self._quiet = False

    def _cursor(self) -> None:
        if self._quiet:
            return
        ln = self.text.textCursor().blockNumber() + 1
        ids = self.line_map.get(ln) or self.line_map.get(str(ln)) or []
        if ids:
            self.line_moves.emit(list(ids))


class QuickEntry(QGroupBox):
    """Ø, Z front, Z back, optional stock Ø, then Turn OD (A1 example)."""

    turn = pyqtSignal(float, float, float, object, str)     # d, z_front, z_back, stock_d|None, side (mm)

    def __init__(self, parent=None):
        super().__init__("Quick journal entry", parent)
        self.units = Units.MM
        lay = QFormLayout(self)
        self.d, self.zf, self.zb, self.stock = (QLineEdit() for _ in range(4))
        for w in (self.d, self.zf, self.zb, self.stock):
            v = QDoubleValidator()
            v.setNotation(QDoubleValidator.StandardNotation)
            w.setValidator(v)
            w.returnPressed.connect(self._go)
        self.stock.setPlaceholderText("only if unknown")
        self.side = QComboBox()
        self.side.addItems(["od", "id"])
        self.labels = [QLabel() for _ in range(4)]
        for lab, w in zip(self.labels, (self.d, self.zf, self.zb, self.stock)):
            lay.addRow(lab, w)
        lay.addRow("Side", self.side)
        self.btn = QPushButton("Turn OD")
        self.btn.setDefault(True)
        self.btn.clicked.connect(self._go)
        self.side.currentTextChanged.connect(lambda s: self.btn.setText("Turn OD" if s == "od" else "Bore ID"))
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        lay.addRow(self.btn)
        lay.addRow(self.msg)
        self.set_units(Units.MM)

    def set_units(self, units: Units) -> None:
        self.units = units
        u = units.value
        for lab, text in zip(self.labels, (f"Ø ({u})", f"Z front ({u})", f"Z back ({u})", f"Stock Ø ({u})")):
            lab.setText(text)

    def _go(self) -> None:
        try:
            d = to_internal(float(self.d.text()), Kind.DIAMETER, self.units)
            zf = to_internal(float(self.zf.text()), Kind.AXIAL, self.units)
            zb = to_internal(float(self.zb.text()), Kind.AXIAL, self.units)
        except ValueError:
            self.msg.setText("Enter Ø, Z front and Z back.")
            self.msg.setStyleSheet("color:#b91c1c")
            return
        st = self.stock.text().strip()
        stock = to_internal(float(st), Kind.DIAMETER, self.units) if st else None
        self.msg.setText("")
        self.turn.emit(d, zf, zb, stock, self.side.currentText())

    def report(self, text: str, ok: bool = True) -> None:
        self.msg.setText(text)
        self.msg.setStyleSheet("color:#15803d" if ok else "color:#b91c1c")
