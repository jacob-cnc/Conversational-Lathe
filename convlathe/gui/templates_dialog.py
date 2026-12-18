"""Templates picker: example jobs and OD thread templates in one place.

Opened from the start card's Templates… and File > Templates…. Returns a
choice; the caller builds the new (unsaved) job, so saving never touches a
template. Thread templates come from ``convlathe.thread_templates``; rows
built from provisional data say so.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout)

Choice = Tuple[str, str]           # ("example", path) | ("thread", entry id)


def example_jobs(directory: Optional[Path]) -> List[Path]:
    return sorted(directory.glob("*.json")) if directory and directory.is_dir() else []


class TemplatesDialog(QDialog):
    def __init__(self, examples_dir: Optional[Path], parent=None):
        super().__init__(parent)
        from .. import thread_templates as tt
        self.setWindowTitle("Templates")
        self.resize(520, 560)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Start a new job from a template. The template itself is never changed."))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Template", "Notes"])
        self.tree.setColumnWidth(0, 260)
        lay.addWidget(self.tree, 1)
        ex = example_jobs(examples_dir)
        try:                       # R8 (Q6): each Help example is also a template
            from .. import help as catalog
            taught = catalog.example_topics()
        except Exception:
            taught = {}
        if ex:
            top = QTreeWidgetItem(["Example jobs", ""])
            self.tree.addTopLevelItem(top)
            for p in ex:
                titles = taught.get(p.name, [])
                it = QTreeWidgetItem([p.stem.replace("-", " "), ("Help: " + titles[0]) if titles else ""])
                if titles:
                    it.setToolTip(1, "Help ▸ " + " · ".join(titles))
                it.setData(0, Qt.UserRole, ("example", str(p)))
                top.addChild(it)
        threads = QTreeWidgetItem(["OD thread templates", ""])
        self.tree.addTopLevelItem(threads)
        for fam, entries in tt.by_family().items():
            if not entries:
                continue
            fi = QTreeWidgetItem([fam, ""])
            threads.addChild(fi)
            for e in entries:
                it = QTreeWidgetItem([f"{e.designation} {e.thread_class}",
                                      "" if e.verified else "provisional data"])
                it.setToolTip(0, e.source)
                if not e.verified:
                    it.setToolTip(1, e.note)
                it.setData(0, Qt.UserRole, ("thread", e.id))
                fi.addChild(it)
        threads.setExpanded(True)
        if ex:
            self.tree.topLevelItem(0).setExpanded(True)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self._accept())
        self.tree.currentItemChanged.connect(lambda *_: self._sync())
        self._sync()

    def choice(self) -> Optional[Choice]:
        it = self.tree.currentItem()
        d = it.data(0, Qt.UserRole) if it is not None else None
        return tuple(d) if d else None

    def select(self, kind: str, value: str) -> bool:
        """Make the item for (kind, value) current (tests, recent use)."""
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            it = stack.pop()
            if tuple(it.data(0, Qt.UserRole) or ()) == (kind, value):
                self.tree.setCurrentItem(it)
                return True
            stack += [it.child(i) for i in range(it.childCount())]
        return False

    def _sync(self) -> None:
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(self.choice() is not None)

    def _accept(self) -> None:
        if self.choice() is not None:
            self.accept()
