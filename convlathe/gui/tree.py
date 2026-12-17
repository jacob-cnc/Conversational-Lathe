"""Operation tree: Job/setup, features, tools and operations in execution order."""

from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QBrush, QColor
from PyQt5.QtWidgets import QAbstractItemView, QMenu, QTreeWidget, QTreeWidgetItem

from .schema import FEATURE_KINDS, OP_LABELS, OP_SCHEMAS, TOOL_KINDS

ROLE = Qt.UserRole


class JobTree(QTreeWidget):
    selected = pyqtSignal(str, object)          # kind, id
    request = pyqtSignal(str, object)           # action, payload

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderLabels(["Item", "Info"])
        self.setColumnWidth(0, 210)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.itemSelectionChanged.connect(self._sel)
        self._suspend = False
        self.op_types = list(OP_SCHEMAS)
        self.op_state = {}     # op_id -> "ok" | "warning" | "refuse" | "missing"

    def set_op_types(self, types) -> None:
        self.op_types = sorted(set(OP_SCHEMAS) | set(types), key=lambda t: list(OP_SCHEMAS).index(t)
                               if t in OP_SCHEMAS else 99)

    def populate(self, job, keep: Optional[tuple] = None) -> None:
        self._suspend = True
        self.clear()
        root_job = QTreeWidgetItem(self, [job.name or "Untitled", f"{job.units.value} · {job.machine}"])
        root_job.setData(0, ROLE, ("job", None))
        g_feat = QTreeWidgetItem(self, ["Features", str(len(job.features))])
        g_feat.setData(0, ROLE, ("group", "features"))
        for f in job.features:
            it = QTreeWidgetItem(g_feat, [f.name or f.kind, f"{f.kind} · {f.side}"])
            it.setData(0, ROLE, ("feature", f.id))
        g_tool = QTreeWidgetItem(self, ["Tools", str(len(job.tools))])
        g_tool.setData(0, ROLE, ("group", "tools"))
        for t in sorted(job.tools, key=lambda t: t.number):
            it = QTreeWidgetItem(g_tool, [f"T{t.number}  {t.description or t.kind}",
                                          f"{t.kind} · r{t.nose_radius:g}"])
            it.setData(0, ROLE, ("tool", t.id))
        g_ops = QTreeWidgetItem(self, ["Operations", str(len(job.operations))])
        g_ops.setData(0, ROLE, ("group", "ops"))
        for n, o in enumerate(job.operations, 1):
            t = job.tool(o.tool_id)
            info = (f"T{t.number}" if t else "no tool") + ("" if o.enabled else " · off")
            it = QTreeWidgetItem(g_ops, [f"{n}. {o.name or OP_LABELS.get(o.type, o.type)}", info])
            it.setData(0, ROLE, ("op", o.id))
            st = self.op_state.get(o.id)
            if not o.enabled:
                it.setForeground(0, QBrush(QColor("#999")))
            elif st == "refuse":
                it.setForeground(0, QBrush(QColor("#b91c1c")))
            elif st == "warning":
                it.setForeground(0, QBrush(QColor("#b45309")))
            elif st == "missing":
                it.setForeground(0, QBrush(QColor("#6b7280")))
        self.expandAll()
        self._suspend = False
        if keep:
            self.select_item(*keep)

    def select_item(self, kind: str, ident) -> None:
        for i in range(self.topLevelItemCount()):
            top = self.topLevelItem(i)
            for it in [top] + [top.child(c) for c in range(top.childCount())]:
                if it.data(0, ROLE) == (kind, ident):
                    self._suspend = True
                    self.setCurrentItem(it)
                    self._suspend = False
                    return

    def current(self):
        it = self.currentItem()
        return it.data(0, ROLE) if it else ("job", None)

    def _sel(self) -> None:
        if self._suspend:
            return
        kind, ident = self.current()
        if kind == "group":
            kind, ident = "job", None
        self.selected.emit(kind, ident)

    def _menu(self, pos) -> None:
        it = self.itemAt(pos)
        kind, ident = it.data(0, ROLE) if it else ("job", None)
        m = QMenu(self)
        add_op = m.addMenu("Add operation")
        for t in self.op_types:
            a = add_op.addAction(OP_LABELS.get(t, t))
            a.triggered.connect(lambda _=False, t=t: self.request.emit("add_op", t))
        add_f = m.addMenu("Add feature")
        for k in FEATURE_KINDS:
            a = add_f.addAction(k)
            a.triggered.connect(lambda _=False, k=k: self.request.emit("add_feature", k))
        add_t = m.addMenu("Add tool")
        for k in TOOL_KINDS:
            a = add_t.addAction(k)
            a.triggered.connect(lambda _=False, k=k: self.request.emit("add_tool", k))
        if kind in ("op", "feature", "tool"):
            m.addSeparator()
            if kind == "op":
                m.addAction("Move up").triggered.connect(lambda: self.request.emit("op_up", ident))
                m.addAction("Move down").triggered.connect(lambda: self.request.emit("op_down", ident))
                m.addAction("Enable / disable").triggered.connect(lambda: self.request.emit("op_toggle", ident))
            m.addAction("Duplicate").triggered.connect(lambda: self.request.emit("duplicate", (kind, ident)))
            m.addAction("Delete").triggered.connect(lambda: self.request.emit("delete", (kind, ident)))
        m.exec_(self.viewport().mapToGlobal(pos))
