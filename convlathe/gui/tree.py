"""Operation tree: Job/setup, features, tools and operations in execution order.

Rev 5 T1: repopulating keeps group expansion, scroll position and the
selection by ID. Narrower than ``layout.COMPACT_TREE`` the tree shows one
column of one-line rows (number, short name, T and a status glyph); the kind
and supplementary values move to the tooltip. State is text as well as
colour: ``✖`` refused, ``▲`` warning, ``○`` not planned, ``⊘ off`` disabled.
"""

from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QBrush, QColor
from PyQt5.QtWidgets import QAbstractItemView, QMenu, QTreeWidget, QTreeWidgetItem

from . import quick, theme
from .layout import COMPACT_TREE
from ..units import Kind, Units, display
from .schema import OP_LABELS, OP_SCHEMAS, TOOL_KINDS, feature_label

ROLE = Qt.UserRole
STATE_GLYPH = {"refuse": "✖", "warning": "▲", "missing": "○"}

# Feature entries for the Add menu: (label, stored kind). Side is set in the
# feature form; a span then reads "Straight OD" or "Straight bore".
FEATURE_MENU = (("Straight diameter (OD or bore)", "span"), ("Profile", "profile"), ("Face", "face"),
                ("Groove", "groove"), ("Thread", "thread"), ("Hole", "hole"))


def add_operation_menu(menu: QMenu, emit, available_types=None, feature_ids=None) -> QMenu:
    """UX18 grouped operation picker: one submenu per machining family.
    ``emit("add_op", preset_id)``; ``quick.new_operation`` resolves preset ids
    (a bare planner type still works). Presets whose planner is not
    registered are shown disabled with the reason as tooltip."""
    m = menu.addMenu("Add operation")
    for fam, rows in quick.family_presets(available_types):
        sub = m.addMenu(fam) if len(rows) > 1 else m
        for p, ok in rows:
            a = sub.addAction(p.label)
            a.setEnabled(ok)
            a.setToolTip(p.tip if ok else f"{OP_LABELS.get(p.type, p.type)} planner not available")
            a.setStatusTip(a.toolTip())
            a.triggered.connect(lambda _=False, pid=p.id: emit("add_op", pid))
    m.setToolTipsVisible(True)
    return m


def add_feature_menu(menu: QMenu, emit) -> QMenu:
    m = menu.addMenu("Add feature")
    for label, kind in FEATURE_MENU:
        a = m.addAction(label)
        a.triggered.connect(lambda _=False, k=kind: emit("add_feature", k))
    return m


def add_tool_menu(menu: QMenu, emit, job=None) -> QMenu:
    """Tool editor stream (A) owns the real menu; fall back to kinds."""
    try:
        from . import tool_editor
        if hasattr(tool_editor, "add_tool_menu"):
            m = menu.addMenu("Add tool")
            tool_editor.add_tool_menu(m, emit, job)
            return m
    except ImportError:
        pass
    m = menu.addMenu("Add tool")
    for k in TOOL_KINDS:
        a = m.addAction(k.replace("_", " "))
        a.triggered.connect(lambda _=False, k=k: emit("add_tool", k))
    return m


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
        self.registered = None    # registered planner types (None = unknown, assume all)
        self.op_state = {}     # op_id -> "ok" | "warning" | "refuse" | "missing"
        self.compact = False
        self._collapsed: set = set()      # group ids the operator folded

    def set_compact(self, on: bool) -> None:
        on = bool(on)
        if on == self.compact:
            return
        self.compact = on
        self.setColumnHidden(1, on)
        self.setHeaderHidden(on)
        if getattr(self, "job", None) is not None:
            self.populate(self.job, keep=self.current())

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self.set_compact(self.width() < COMPACT_TREE)
        if not self.compact:
            self.setColumnWidth(0, max(120, min(210, self.width() - 90)))

    def _row(self, parent, name: str, info: str, compact_text: str = None):
        """One row; compact mode folds ``info`` into the tooltip."""
        if self.compact:
            it = QTreeWidgetItem(parent, [compact_text or name, ""])
            it.setToolTip(0, f"{name}\n{info}" if info else name)
        else:
            it = QTreeWidgetItem(parent, [name, info])
            it.setToolTip(0, name)
        return it

    def set_op_types(self, types) -> None:
        self.registered = set(types) if types else None
        self.op_types = sorted(set(OP_SCHEMAS) | set(types), key=lambda t: list(OP_SCHEMAS).index(t)
                               if t in OP_SCHEMAS else 99)

    units = Units.MM          # view units (R1: shared formatter for details)

    def set_units(self, units: Units) -> None:
        self.units = units        # the window repopulates with its selection

    def populate(self, job, keep: Optional[tuple] = None) -> None:
        self.job = job
        self._suspend = True
        # T1: remember what the operator folded and where they had scrolled
        for i in range(self.topLevelItemCount()):
            top = self.topLevelItem(i)
            gid = top.data(0, ROLE)
            if gid and gid[0] == "group":
                (self._collapsed.discard if top.isExpanded() else self._collapsed.add)(gid[1])
        scroll = self.verticalScrollBar().value()
        self.clear()
        root_job = self._row(self, job.name or "Untitled", f"Program {job.units.value} · {job.machine}")
        root_job.setData(0, ROLE, ("job", None))
        g_feat = self._row(self, "Part features", str(len(job.features)), f"Part features ({len(job.features)})")
        g_feat.setData(0, ROLE, ("group", "features"))
        for f in job.features:
            lab = feature_label(f.kind, f.side)
            it = self._row(g_feat, f.name or lab, f"{lab} · {f.side.upper()}")
            it.setData(0, ROLE, ("feature", f.id))
        self._add_row(g_feat, "Add feature…", "features")
        g_tool = self._row(self, "Tools", str(len(job.tools)), f"Tools ({len(job.tools)})")
        g_tool.setData(0, ROLE, ("group", "tools"))
        for t in sorted(job.tools, key=lambda t: t.number):
            it = self._row(g_tool, f"T{t.number}  {t.description or t.kind}", f"{t.kind} · r {display(t.nose_radius, Kind.RADIUS, self.units)}")
            it.setData(0, ROLE, ("tool", t.id))
        self._add_row(g_tool, "Add tool…", "tools")
        g_ops = self._row(self, "Operations", str(len(job.operations)), f"Operations ({len(job.operations)})")
        g_ops.setData(0, ROLE, ("group", "ops"))
        for n, o in enumerate(job.operations, 1):
            t = job.tool(o.tool_id)
            st = self.op_state.get(o.id)
            glyph = "⊘ off" if not o.enabled else STATE_GLYPH.get(st, "")
            tno = f"T{t.number}" if t else "no T"
            if o.type in ("event", "quick_moves"):       # rev 5 R4: one-line manual summary
                info = quick.op_label(o) + " · " + quick.manual_summary(job, o)
                if o.type == "event":
                    tno = ""
                elif not t:
                    it_ = quick.inherited_tool(job, o)
                    tno = f"(T{it_.number})" if it_ else "no T"
            elif o.type == "profile":                     # rev 5 R6: stage tools on one row
                from ..model.profile_summary import tree_detail
                info = tree_detail(job, o)
                tno = info.split(" · ")[-1]
            else:
                info = quick.op_label(o) + " · " + (f"T{t.number}" if t else "no tool")
            info += "" if o.enabled else " · off"
            name = f"{n}. {o.name or quick.op_label(o)}"
            it = self._row(g_ops, name, info + (f" · {glyph}" if glyph and o.enabled else ""),
                           f"{name}  {tno}" + (f"  {glyph}" if glyph else ""))
            it.setData(0, ROLE, ("op", o.id))
            t_ = theme.current()
            col = (t_.faint if not o.enabled else t_.error if st == "refuse" else
                   t_.warn if st == "warning" else t_.muted if st == "missing" else None)
            if col:
                it.setForeground(0, QBrush(QColor(col)))
        self._add_row(g_ops, "Add operation…", "ops")
        for i in range(self.topLevelItemCount()):
            top = self.topLevelItem(i)
            gid = top.data(0, ROLE)
            top.setExpanded(not (gid and gid[0] == "group" and gid[1] in self._collapsed))
        self._suspend = False
        self.verticalScrollBar().setValue(scroll)
        if keep:
            self.select_item(*keep)

    def _add_row(self, parent, text: str, group: str) -> None:
        """Visible Add action as the last row of each group (UX18/UX19):
        a click opens the same grouped menu as the context menu."""
        it = QTreeWidgetItem(parent, ["＋ " + text, ""])
        it.setData(0, ROLE, ("add", group))
        it.setForeground(0, QBrush(QColor(theme.current().accent)))
        it.setToolTip(0, "Click to add")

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
        if kind == "add":
            self._suspend = True
            self.setCurrentItem(None)
            self._suspend = False
            it = next((i for i in self._add_items() if i.data(0, ROLE) == (kind, ident)), None)
            rect = self.visualItemRect(it) if it is not None else None
            pos = rect.bottomLeft() if rect is not None else self.rect().center()
            self.open_add_menu(ident, self.viewport().mapToGlobal(pos))
            return
        if kind == "group":
            kind, ident = "job", None
        self.selected.emit(kind, ident)

    def _add_items(self):
        for i in range(self.topLevelItemCount()):
            top = self.topLevelItem(i)
            for c in range(top.childCount()):
                if (top.child(c).data(0, ROLE) or ("",))[0] == "add":
                    yield top.child(c)

    def build_add_menu(self, group: str) -> QMenu:
        m = QMenu(self)
        emit = self.request.emit
        if group == "ops":
            sub = add_operation_menu(m, emit, self.registered)
            return sub
        if group == "features":
            return add_feature_menu(m, emit)
        return add_tool_menu(m, emit, getattr(self, "job", None))

    def open_add_menu(self, group: str, global_pos) -> None:
        self.build_add_menu(group).exec_(global_pos)

    def _menu(self, pos) -> None:
        it = self.itemAt(pos)
        kind, ident = it.data(0, ROLE) if it else ("job", None)
        if kind == "add":
            kind, ident = "job", None
        m = QMenu(self)
        add_operation_menu(m, self.request.emit, self.registered)
        add_feature_menu(m, self.request.emit)
        add_tool_menu(m, self.request.emit, getattr(self, "job", None))
        if kind in ("op", "feature", "tool"):
            m.addSeparator()
            if kind == "op":
                m.addAction("Move up").triggered.connect(lambda: self.request.emit("op_up", ident))
                m.addAction("Move down").triggered.connect(lambda: self.request.emit("op_down", ident))
                m.addAction("Enable / disable").triggered.connect(lambda: self.request.emit("op_toggle", ident))
            m.addAction("Duplicate").triggered.connect(lambda: self.request.emit("duplicate", (kind, ident)))
            m.addAction("Delete").triggered.connect(lambda: self.request.emit("delete", (kind, ident)))
        m.exec_(self.viewport().mapToGlobal(pos))
