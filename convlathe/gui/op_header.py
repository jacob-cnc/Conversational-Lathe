"""Operation header: What it cuts · Tool · Strategy (rev 5 R8, §3 C).

Replaces the operation form's tool selector and 110 px checklist of every
feature with:

* **What it cuts**: compact whole-feature links (name, side and a linked
  summary of its dimensions; click to edit the feature, × to unlink), and a
  "Link feature" chooser that lists compatible features first with a visible
  route to the full list. Per-line assignment stays out of this workflow.
  Operations that cut from their own parameters (face, drill, part) say so.
* **Tool**: the tool in use and *Choose…*, which opens the searchable
  :class:`tool_picker.ToolPicker`; a tool from the library or a template is
  added and assigned in one undoable edit (number collisions asked first).
* **Strategy**: the preset / planner in operator words; the parameter form
  follows below it.

Stops, messages and other events show no feature or tool section.
:class:`BladeRefSketch` shows whether a groove's Z is its front, centre or
back edge.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from PyQt5.QtCore import QPointF, QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import (QComboBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                             QToolButton, QVBoxLayout, QWidget)

from ..model.document import Job, Operation
from ..units import Kind, Units, from_internal

# Which feature kinds and sides an operation consumes. Face, drill and part
# plan from their own parameters (sleeve examples), so nothing is required.
OP_FEATURES = {
    "rough_turn": ("span", "profile"), "finish": ("span", "profile"),
    "rough_contour": ("profile",), "profile": ("span", "profile"),
    "groove": ("groove",), "thread": ("thread",), "drill": ("hole",),
    "face": ("face",), "part": (), "form": ("groove", "span", "profile"),
}
OWN_PARAMS = frozenset({"face", "drill", "part"})


def op_side(op: Operation) -> str:
    from . import quick
    side = (op.params or {}).get("side")
    if side in ("od", "id"):
        return side
    p = quick.preset_of(op)
    return p.side if p is not None else ""


def compatible(job: Job, op: Operation, f) -> bool:
    kinds = OP_FEATURES.get(op.type)
    if kinds is None or f.kind not in kinds:
        return False
    side = op_side(op)
    if op.type == "groove":
        from . import quick
        p = quick.preset_of(op)
        want = p.side if p is not None else ""
        return not want or f.side == want
    if side in ("od", "id") and f.kind in ("span", "profile", "thread"):
        return f.side == side or (f.kind == "thread" and bool((f.params or {}).get("internal")) == (side == "id"))
    return True


def link_choices(job: Job, op: Operation, show_all: bool = False) -> Tuple[list, list]:
    """(compatible unlinked features, other unlinked features). The second
    list is empty unless ``show_all``."""
    free = [f for f in job.features if f.id not in op.feature_ids]
    good = [f for f in free if compatible(job, op, f)]
    rest = [f for f in free if f not in good] if show_all else []
    return good, rest


def feature_summary(f, units: Units) -> str:
    """One line of the linked feature's applicable dimensions."""
    from .schema import feature_schema
    p = f.params or {}
    if f.kind == "profile":
        vs = p.get("vertices") or []
        ds = [v.get("d") for v in vs if isinstance(v.get("d"), (int, float))]
        zs = [v.get("z") for v in vs if isinstance(v.get("z"), (int, float))]
        if not ds or not zs:
            return f"{len(vs)} vertices"
        return (f"{len(vs)} vertices · Ø{_fmt(min(ds), Kind.DIAMETER, units)}–{_fmt(max(ds), Kind.DIAMETER, units)}"
                f" · Z{_fmt(max(zs), Kind.AXIAL, units)} to {_fmt(min(zs), Kind.AXIAL, units)}")
    bits = []
    for fld in feature_schema(f.kind, f.side):
        v = p.get(fld.key)
        if v is None or v == "":
            continue
        if fld.widget in ("text", "choice"):
            bits.append(f"{fld.label} {fld.labels.get(v, v) if fld.labels else v}")
        elif fld.widget == "bool":
            if v:
                bits.append(fld.label)
        elif isinstance(v, (int, float)):
            bits.append(f"{fld.label} {_fmt(v, fld.kind, units)}")
    return " · ".join(bits) or "no dimensions yet"


def _fmt(v, kind, units: Units) -> str:
    x = from_internal(float(v), kind or Kind.COUNT, units)
    s = f"{x:.{units.decimals}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def strategy_text(op: Operation) -> str:
    from . import quick
    from .schema import OP_LABELS
    p = quick.preset_of(op)
    label = quick.op_label(op)
    planner = OP_LABELS.get(op.type, op.type)
    extra = ""
    params = op.params or {}
    if op.type == "rough_turn":
        extra = " · layers along " + ("X (facing passes)" if params.get("direction") == "x" else "Z")
    elif op.type == "groove":
        extra = f" · {params.get('strategy') or 'plunge'}"
    elif op.type == "drill":
        extra = " · " + ("chip break" if params.get("retract") == "chip_break" else "full retract") \
            + (" · native cycle" if params.get("native") else "")
    elif op.type == "thread":
        extra = " · " + ("native G76" if params.get("native") else "explicit G33 passes")
    return label + (f" ({planner} planner)" if p is not None and p.label != planner else "") + extra


# ---- widgets -------------------------------------------------------------------

def build(form, lay, op: Operation) -> None:
    """Header sections for ``op`` inside ``ContextForm._op``."""
    job = form.doc.job
    manual = op.type in ("event", "quick_moves")
    if not manual:
        lay.addWidget(_cuts_box(form, job, op))
    if op.type != "event":
        lay.addWidget(_tool_box(form, job, op))
    strat = QLabel("Strategy: " + strategy_text(op))
    strat.setObjectName("op_strategy")
    strat.setWordWrap(True)
    strat.setProperty("role", "muted")
    lay.addWidget(strat)


def _cuts_box(form, job: Job, op: Operation) -> QGroupBox:
    oid = op.id
    box = QGroupBox("What it cuts")
    box.setObjectName("op_cuts")
    v = QVBoxLayout(box)
    v.setSpacing(2)
    linked = [f for f in (job.feature(i) for i in op.feature_ids) if f is not None]
    if not linked:
        msg = ("Cuts from its own values below." if op.type in OWN_PARAMS
               else "No feature linked. Link the feature this operation cuts.")
        lab = QLabel(msg)
        lab.setProperty("role", "muted" if op.type in OWN_PARAMS else "warn")
        lab.setWordWrap(True)
        v.addWidget(lab)
    select = getattr(form, "select_item", None)
    for f in linked:
        from .schema import feature_label
        row = QHBoxLayout()
        name = QPushButton(f"{f.name or feature_label(f.kind, f.side)} ({f.side.upper()})")
        name.setFlat(True)
        name.setObjectName("feature_link")
        name.setToolTip("Edit this feature")
        name.setStyleSheet("text-align:left; text-decoration: underline;")
        if select is not None:
            name.clicked.connect(lambda _=False, fid=f.id: select("feature", fid))
        row.addWidget(name)
        if not compatible(job, op, f):
            warn = QLabel("⚠ not a usual match")
            warn.setProperty("role", "warn")
            row.addWidget(warn)
        row.addStretch(1)
        x = QToolButton()
        x.setText("×")
        x.setObjectName("feature_unlink")
        x.setToolTip("Unlink (the feature is kept)")
        x.clicked.connect(lambda _=False, fid=f.id: form.doc.edit(
            "Unlink feature", lambda j: setattr(j.operation(oid), "feature_ids",
                                                [i for i in j.operation(oid).feature_ids if i != fid])))
        row.addWidget(x)
        v.addLayout(row)
        summ = QLabel(feature_summary(f, form.units))
        summ.setObjectName("feature_summary")
        summ.setProperty("role", "muted")
        summ.setWordWrap(True)
        summ.setContentsMargins(12, 0, 0, 2)
        v.addWidget(summ)
    combo = QComboBox()
    combo.setObjectName("link_feature")
    _fill_links(combo, job, op, show_all=getattr(form, "_links_all", False))

    def chosen(i):
        data = combo.itemData(i)
        if data == "__all__":
            form._links_all = True
            _fill_links(combo, job, op, True)
            combo.showPopup() if combo.isVisible() else None
            return
        if data:
            form.doc.edit("Link feature", lambda j: j.operation(oid).feature_ids.append(data))
    combo.activated.connect(chosen)
    v.addWidget(combo)
    return box


def _fill_links(combo: QComboBox, job: Job, op: Operation, show_all: bool) -> None:
    from .schema import feature_label
    combo.clear()
    good, rest = link_choices(job, op, show_all)
    combo.addItem("Link feature…", None)
    for f in good:
        combo.addItem(f"{f.name or feature_label(f.kind, f.side)} ({f.side.upper()})", f.id)
    if rest:
        combo.insertSeparator(combo.count())
        for f in rest:
            combo.addItem(f"{f.name or feature_label(f.kind, f.side)} ({f.side.upper()}) · other kind", f.id)
    elif not show_all and len(good) < len([f for f in job.features if f.id not in op.feature_ids]):
        combo.addItem("Show all features…", "__all__")
    if not good and not rest and combo.count() == 1:
        combo.setItemText(0, "No compatible feature to link")


def _tool_box(form, job: Job, op: Operation) -> QWidget:
    from . import quick
    oid = op.id
    w = QWidget()
    w.setObjectName("op_tool")
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    t = job.tool(op.tool_id)
    if t is not None:
        text = f"Tool: T{t.number}  {t.description or t.kind}" + (" (assumed template)" if t.assumed else "")
    elif op.type == "quick_moves":
        it = quick.inherited_tool(job, op)
        text = f"Tool: inherits T{it.number}" if it else "Tool: none to inherit"
    else:
        text = "Tool: none selected"
    lab = QLabel(text)
    lab.setObjectName("op_tool_label")
    row.addWidget(lab, 1)
    b = QPushButton("Choose…")
    b.setObjectName("choose_tool")
    b.setToolTip("Search this job, the machine library and templates")
    b.clicked.connect(lambda: open_picker(form, oid))
    row.addWidget(b)
    if t is not None and op.type == "quick_moves":
        inh = QPushButton("Inherit")
        inh.setObjectName("inherit_tool")
        inh.setToolTip("Run with the tool the previous operation leaves in the spindle")
        inh.clicked.connect(lambda: form.doc.edit("Inherit tool", lambda j: setattr(j.operation(oid), "tool_id", None)))
        row.addWidget(inh)
    if t is not None:
        ed = QPushButton("Edit")
        ed.setObjectName("edit_tool")
        select = getattr(form, "select_item", None)
        if select is not None:
            ed.clicked.connect(lambda: select("tool", t.id))
        row.addWidget(ed)
    return w


def open_picker(form, oid: str, query: str = "", accept=None) -> Optional[str]:
    """Run the picker for operation ``oid``; assign the choice in one edit.
    ``accept`` (tests) replaces ``exec_`` with a function that picks."""
    from . import tool_search as ts
    from .tool_picker import ToolPicker
    job = form.doc.job
    op = job.operation(oid)
    settings = getattr(form, "settings", None)
    try:
        from .tool_editor import machine_library
        src = machine_library(settings, job.machine or "industry-zx")
    except Exception:
        src = None
    dlg = ToolPicker(job, op, src, form)
    if query:
        dlg.search.setText(query)
    ok = accept(dlg) if accept is not None else dlg.exec_()
    c = dlg.choice() if ok else None
    if c is None:
        return None
    return assign_candidate(form, oid, c)


def assign_candidate(form, oid: str, c, number: Optional[int] = None) -> Optional[str]:
    """Assign candidate ``c`` to operation ``oid``. A project tool is assigned;
    anything else is added first (asking on a number collision) and assigned
    in the same undo step. Returns the tool id, or None when cancelled."""
    from ..model.document import new_id
    from . import tool_search as ts
    job = form.doc.job
    if c.source == "project":
        tid = c.tool_id
        form.doc.edit(f"Use T{c.number}", lambda j: setattr(j.operation(oid), "tool_id", tid))
        return tid
    data = dict(c.data)
    used = {t.number for t in job.tools}
    if number is None:
        number = ask_number(form, data, used)
        if number is None:
            return None
    tid = new_id("tool")

    def fn(j):
        from .tool_editor import new_tool_from_payload
        t = new_tool_from_payload({**data, "number": number}, tid, {x.number for x in j.tools})
        j.tools.append(t)
        j.operation(oid).tool_id = tid
    form.doc.edit(f"Add and use T{number}", fn)
    return tid


def ask_number(parent, data: dict, used) -> Optional[int]:
    """The T number for a tool being added: its own when free; on collision
    "Library T1 is occupied. Add this copy as T6?" with a change-number
    option. Templates take the next free number."""
    from . import tool_search as ts
    n = data.get("number")
    clash = ts.collision(data, used)
    if clash is None:
        return n if isinstance(n, int) else ts.next_free(used)
    question, free = clash
    import os
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen" and getattr(parent, "auto_answer", None) is None:
        return free                     # headless: take the suggested copy number
    auto = getattr(parent, "auto_answer", None)
    if auto is not None:
        return auto(question, free)
    from PyQt5.QtWidgets import QInputDialog, QMessageBox
    box = QMessageBox(QMessageBox.Question, "Tool number", question, parent=parent)
    add = box.addButton(f"Add as T{free}", QMessageBox.AcceptRole)
    change = box.addButton("Change number…", QMessageBox.ActionRole)
    box.addButton(QMessageBox.Cancel)
    box.exec_()
    if box.clickedButton() is add:
        return free
    if box.clickedButton() is change:
        while True:
            v, ok = QInputDialog.getInt(parent, "Tool number", "Direct T number:", free, 1, 9999)
            if not ok:
                return None
            if v not in used:
                return v
            QMessageBox.information(parent, "Tool number", f"T{v} is also in use.")
    return None


def confirm(parent, title: str, text: str) -> bool:
    """Yes/No question. ``parent.confirm`` (tests) answers instead; headless
    runs without one accept, since a modal box would block."""
    hook = getattr(parent, "confirm", None)
    if hook is not None:
        return bool(hook(text))
    import os
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return True
    from PyQt5.QtWidgets import QMessageBox
    return QMessageBox.question(parent, title, text) == QMessageBox.Yes


def inform(parent, title: str, text: str) -> None:
    import os
    note = getattr(parent.window(), "notify", None) if hasattr(parent, "window") else None
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen" or note is not None:
        if note is not None:
            note(text, 8000, "warn")
        return
    from PyQt5.QtWidgets import QMessageBox
    QMessageBox.information(parent, title, text)


class BladeRefSketch(QWidget):
    """Small blade sketch: which edge the groove's Z refers to (§3 C)."""

    def __init__(self, ref: str = "front", parent=None):
        super().__init__(parent)
        self.ref = ref if ref in ("front", "back", "center") else "front"
        self.setObjectName("blade_ref_sketch")
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setToolTip(f"Z reference is the blade's {self.ref} edge")

    def sizeHint(self) -> QSize:
        return QSize(220, 64)

    def paintEvent(self, _ev) -> None:
        from . import theme
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        bw, x0 = 34.0, w / 2 - 17.0
        top, bot = 8.0, h - 18.0
        p.setPen(QPen(QColor(t.text), 1.2))
        fill = QColor(t.part_fill)
        fill.setAlpha(110)
        p.setBrush(fill)
        p.drawRect(QRectF(x0, top, bw, bot - top))
        # +Z is to the right on screen: the front edge is the right side
        zx = {"front": x0 + bw, "back": x0, "center": x0 + bw / 2}[self.ref]
        pen = QPen(QColor(t.accent), 2.2)
        p.setPen(pen)
        p.drawLine(QPointF(zx, top - 4), QPointF(zx, bot + 4))
        p.setPen(QColor(t.muted))
        p.drawText(QRectF(0, bot + 2, w, 14), Qt.AlignCenter,
                   f"Z = {self.ref} edge   (← chuck   front →)")
