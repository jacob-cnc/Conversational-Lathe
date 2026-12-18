"""Searchable tool picker dialog (rev 5 R8, ux-review-5 §3 C).

Lists project tools, the machine library (source and snapshot age, read from
disk without a controller connection), templates and a blank custom tool.
Typing filters by T, description, designation, operation or minimum bore.
The selected row shows why it does not fit the operation and a suggested
alternative. ``choice()`` returns the chosen :class:`tool_search.Candidate`;
the caller adds and assigns it in one undoable edit.
"""

from __future__ import annotations

from typing import List, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout)

from . import theme
from . import tool_search as ts


class ToolPicker(QDialog):
    def __init__(self, job, op=None, library_src=None, parent=None, cands: Optional[List] = None):
        super().__init__(parent)
        self.setObjectName("tool_picker")
        self.setWindowTitle("Choose tool")
        self.resize(640, 520)
        self.job, self.op = job, op
        self.cands = cands if cands is not None else ts.candidates(job, library_src)
        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setObjectName("tool_search")
        self.search.setPlaceholderText("Search: T3, CNMG, bore, groove, ø16 …")
        self.search.setClearButtonEnabled(True)
        lay.addWidget(self.search)
        src = "No machine library found (templates and this job only)."
        lib = [c for c in self.cands if c.source == "machine"]
        if lib:
            src = f"Machine library: {lib[0].source_label}" + (f" · {lib[0].age}" if lib[0].age else "")
        self.source_note = QLabel(src)
        self.source_note.setProperty("role", "muted")
        lay.addWidget(self.source_note)
        self.tree = QTreeWidget()
        self.tree.setObjectName("tool_results")
        self.tree.setHeaderLabels(["Tool", "Source", "Fits"])
        self.tree.setColumnWidth(0, 330)
        self.tree.setColumnWidth(1, 150)
        self.tree.setRootIsDecorated(False)
        lay.addWidget(self.tree, 1)
        self.detail = QLabel("")
        self.detail.setObjectName("tool_detail")
        self.detail.setWordWrap(True)
        lay.addWidget(self.detail)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Use tool")
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.search.textChanged.connect(self.refresh)
        self.tree.currentItemChanged.connect(lambda *_: self._sync())
        self.tree.itemDoubleClicked.connect(lambda *_: self._accept())
        self.refresh()
        self.search.setFocus()

    def refresh(self, _text=None) -> None:
        t = theme.current()
        self.tree.clear()
        self.hits = ts.search(self.job, self.op, self.search.text(), self.cands)
        cur = self.job.tool(self.op.tool_id) if self.op is not None else None
        first = None
        for c in self.hits:
            src = ts.SOURCE_LABELS[c.source] + (f" · {c.age}" if c.age else "")
            it = QTreeWidgetItem([c.title() + ("  (current)" if cur is not None and c.tool_id == cur.id else ""),
                                  src, "fits" if not c.problems else "check"])
            it.setForeground(2, QColor(t.ok if not c.problems else t.warn))
            it.setToolTip(0, c.source_label)
            it.setData(0, Qt.UserRole, c)
            self.tree.addTopLevelItem(it)
            if first is None:
                first = it
        if first is not None:
            self.tree.setCurrentItem(first)
        self._sync()

    def choice(self) -> Optional[ts.Candidate]:
        it = self.tree.currentItem()
        return it.data(0, Qt.UserRole) if it is not None else None

    def _sync(self) -> None:
        c = self.choice()
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(c is not None)
        if c is None:
            self.detail.setText("No tool matches. Clear the search to see every source.")
            return
        alt = ts.suggestion(self.job, self.op, self.cands, exclude=c) if c.problems else None
        self.detail.setText(ts.explain(c, alt))
        self.detail.setProperty("role", "warn" if c.problems else "muted")
        theme.repolish(self.detail)

    def _accept(self) -> None:
        if self.choice() is not None:
            self.accept()
