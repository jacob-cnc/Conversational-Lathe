"""Tool editor (UX12–UX16): fields by kind, style and insert presets, a
graphical Q picker and a live tool graphic.

``build(form, lay, tool)`` is what ``ContextForm._tool`` delegates to; it
reads ``form.doc``, ``form.units`` and ``form.refresh`` and commits every
change as one undoable ``doc.edit``. ``add_tool_menu(menu, emit, job)``
fills the tree's Add tool menu (Templates / Machine library / Project tools /
Custom).

Rules from the approved UX review (agent-sync/codex-lathe.md):

* UX12: only the kind's fields are shown; hidden fields keep their values;
  changing kind fills empty fields only; advanced geometry is collapsed.
* UX13: templates (``tools/templates.json``) carry no T number, offsets or
  qualification; the job assigns a free direct T number. Machine-library
  entries keep their T number when it is free.
* UX14: Q is a dropdown of ``orientation.q_choices`` with "Auto (Qn)" first
  and the advanced set below a separator; explicit Q0 differs from Auto.
* UX15: style and insert fill catalog values; edited fields are listed with a
  per-field reset and replaced only after review.
* UX16: ``tool_preview.ToolPreview`` below the form, mounted view, focused
  field highlighted.
"""

from __future__ import annotations

import copy
from typing import Callable, List, Optional

from PyQt5.QtCore import QEvent, QObject, Qt
from PyQt5.QtWidgets import (QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                             QMenu, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from ..tools import inserts
from ..tools.orientation import BLADE_KINDS, q_choices, q_label
from ..units import Kind
from .forms import ParamForm, fmt_display
from .schema import (TOOL_EXTRA_KEYS, TOOL_FIELD, TOOL_HANDED, TOOL_KIND_LABELS, TOOL_KINDS,
                     tool_fields)

CUSTOM_STYLE = "custom"


# ---------------------------------------------------------------------------
# Pure helpers (no widgets), used by the editor and the tests
# ---------------------------------------------------------------------------

def tool_values(tool) -> dict:
    """Flat dict of every editable value (ProjectTool fields + extra keys)."""
    d = tool.to_dict()
    for k in TOOL_EXTRA_KEYS:
        d[k] = (tool.extra or {}).get(k)
    return d


def set_value(tool, key: str, value) -> None:
    """Store one field: extra keys in ``tool.extra``, the rest as attributes.
    A manual edit of a catalog-backed value is remembered as an override."""
    if key in TOOL_EXTRA_KEYS:
        if value is None or value == "":
            tool.extra.pop(key, None)
        else:
            tool.extra[key] = value
    elif key == "lateral":
        tool.lateral = bool(value)
    else:
        setattr(tool, key, value)
        if key in ("front_angle", "back_angle") and not (tool.extra or {}).get("angle_convention"):
            tool.extra["angle_convention"] = "axis"      # the editor's angle fields are LinuxCNC values
    inserts.mark_override(tool, key)


def change_kind(tool, kind: str) -> None:
    """UX12: switch kind, keep every stored value, fill empty fields only
    from that kind's template."""
    tool.kind = kind
    tpl = inserts.template_for(kind)
    if not tpl:
        return
    for k, v in tpl.items():
        if k in ("kind", "description", "extra"):
            continue
        if getattr(tool, k, None) in (None, "", 0.0) and k != "hand":
            setattr(tool, k, copy.deepcopy(v))
    for k, v in tpl.get("extra", {}).items():
        tool.extra.setdefault(k, copy.deepcopy(v))
    st = inserts.style(tool.extra.get("style"))
    if st is not None and kind not in st.kinds:
        tool.extra["style"] = tpl.get("extra", {}).get("style", CUSTOM_STYLE)


def catalog_for(tool, style_code: Optional[str], insert: Optional[str]) -> dict:
    """Catalog values for a style/insert choice, limited to what this kind uses."""
    from ..tools.mounting import pose
    vals = inserts.catalog_values(style_code, insert)
    if "hand" in vals and tool.kind in TOOL_HANDED:
        tool_pose = (vals["hand"] == "left", tool.internal)
    else:
        tool_pose = pose(tool)
    vals = inserts.catalog_values(style_code, insert, tool_pose)
    if tool.kind not in TOOL_HANDED:
        vals.pop("hand", None)
    return vals


def catalog_differences(tool) -> List[tuple]:
    """(key, current, catalog) for fields that differ from the catalog."""
    vals = catalog_for(tool, (tool.extra or {}).get("style"), tool.insert or None)
    out = []
    for k, v in vals.items():
        if k in ("insert", "hand"):
            continue
        cur = inserts.current_value(tool, k)
        if cur is not None and not inserts._same(cur, v):
            out.append((k, cur, v))
    return out


# ---------------------------------------------------------------------------
# Editor
# ---------------------------------------------------------------------------

class _FocusWatch(QObject):
    def __init__(self, cb: Callable[[str], None], parent=None):
        super().__init__(parent)
        self.cb = cb

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.FocusIn:
            name = obj.objectName()
            if name.startswith("f:"):
                self.cb(name[2:])
        return False


def _profile_x_down(job) -> bool:
    try:
        from ..profiles import get_profile
        return bool(get_profile(job.machine).display.get("x_down"))
    except Exception:
        return False


def build(form, lay: QVBoxLayout, t) -> None:
    """Fill ``lay`` with the editor for tool ``t`` (ContextForm delegate)."""
    from .tool_preview import ToolPreview
    doc, units, tid = form.doc, form.units, t.id
    label = TOOL_KIND_LABELS.get(t.kind, t.kind)
    form._title(lay, f"T{t.number}  {t.description or label}", f"Tool · {label}")
    preview = ToolPreview()
    watch = _FocusWatch(lambda k: (setattr(form, "_tool_focus", k), preview.set_focus_key(k)), preview)

    def watched(w: QWidget, key: str) -> QWidget:
        w.setObjectName("f:" + key)
        w.installEventFilter(watch)
        return w

    def commit(label_: str, fn) -> None:
        def run(j):
            fn(j.tool(tid))
        try:
            doc.edit(label_, run)
        except ValueError as exc:
            QMessageBox.warning(form, "Tool", str(exc))
            form.refresh()

    def edit(key, value):
        if key == "number":
            if value is None:
                return

            from . import tool_search as ts
            cur = doc.job.tool(tid)
            if cur is not None and value == cur.number:
                return
            used = {x.number for x in doc.job.tools if x.id != tid}
            from .op_header import confirm, inform
            if value in used:
                inform(form, "Tool number",
                       f"T{value} is already used in this job. T{ts.next_free(used | {cur.number})} is free.")
                form.refresh()
                return
            # R8 (§3 C): preview the affected operations; offsets stay in the controller
            preview = ts.renumber_preview(doc.job, tid, value)
            if ts.ops_using(doc.job, tid):
                if not confirm(form, "Renumber tool", preview + "\n\nRenumber?"):
                    form.refresh()
                    return

            def fn(tool):
                tool.number = value
            commit(f"Renumber T{cur.number} → T{value}" if cur is not None else "Tool number", fn)
            if not ts.ops_using(doc.job, tid) and hasattr(form.window(), "notify"):
                form.window().notify(preview, 6000)
            return
        if key == "face_ref":
            def fn(tool):
                set_value(tool, key, value)
                if tool.orientation is None or tool.orientation in (2, 3, 7):
                    tool.orientation = {"outer": 3, "center": 7}.get(value, 2)
            commit("Tool corner", fn)
            return
        commit(f"Tool {key}", lambda tool: set_value(tool, key, value))

    def apply_catalog(label_: str, pre: Callable, style_code, insert):
        """Run ``pre`` then fill catalog values; ask before replacing edits."""
        probe = copy.deepcopy(doc.job.tool(tid))
        pre(probe)
        vals = catalog_for(probe, style_code, insert)
        clash = inserts.conflicts(probe, vals)
        replace = False
        if clash:
            lines = "\n".join(f"  {TOOL_FIELD[k].label if k in TOOL_FIELD else k}: "
                              f"{_show(k, cur, units)} → {_show(k, new, units)}" for k, cur, new in clash)
            ans = QMessageBox.question(form, "Replace edited values?",
                                       "The catalog has different values for fields you edited:\n"
                                       f"{lines}\n\nReplace them? (No keeps your values.)",
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            replace = ans == QMessageBox.Yes

        def fn(tool):
            pre(tool)
            inserts.apply_values(tool, catalog_for(tool, style_code, insert), replace_edited=replace)
        commit(label_, fn)

    # ---- R6-Q2: an assumed template tool stays flagged until confirmed ------
    if t.assumed:
        from . import quick
        box = QWidget()
        box.setObjectName("tool_assumed_box")
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        note = QLabel("⚠ " + quick.assumed_text(t) + " Editing values does not confirm it.")
        note.setObjectName("tool_assumed")
        note.setWordWrap(True)
        note.setProperty("role", "warn")
        row.addWidget(note, 1)
        ok = QPushButton("Matches installed tool")
        ok.setObjectName("tool_confirm_installed")
        ok.setToolTip("Confirm these values describe the tool in the turret (one undoable edit). "
                      "Nothing is qualified by the template itself.")

        def confirm_installed(_=False):
            def fn(tool):
                tool.extra = {k: v for k, v in (tool.extra or {}).items() if k != "template"}
            commit(f"Confirm T{t.number} as installed", fn)
        ok.clicked.connect(confirm_installed)
        row.addWidget(ok)
        lay.addWidget(box)

    # ---- header: number, kind, description, hand --------------------------
    head = QFormLayout()
    head.setLabelAlignment(Qt.AlignRight)
    num = ParamForm()
    num.build([TOOL_FIELD["number"], TOOL_FIELD["description"]], tool_values(t), units)
    num.edited.connect(edit)
    for k, w in num.widgets.items():
        w.installEventFilter(watch)
    kind_box = watched(QComboBox(), "kind")
    for k in TOOL_KINDS:
        kind_box.addItem(TOOL_KIND_LABELS.get(k, k), k)
    kind_box.setCurrentIndex(max(kind_box.findData(t.kind), 0))
    kind_box.activated.connect(lambda _i: commit("Tool kind", lambda tool: change_kind(
        tool, kind_box.currentData())) if kind_box.currentData() != t.kind else None)
    head.addRow("Tool type", kind_box)
    lay.addLayout(head)
    lay.addWidget(num)
    side = QFormLayout()
    side.setLabelAlignment(Qt.AlignRight)
    if t.kind in TOOL_HANDED:
        hand = watched(QComboBox(), "hand")
        hand.addItem("Right hand (cuts toward −Z)", "right")
        hand.addItem("Left hand (cuts toward +Z)", "left")
        hand.setCurrentIndex(0 if t.hand != "left" else 1)
        hand.activated.connect(lambda _i: edit("hand", hand.currentData()))
        side.addRow("Hand", hand)

    # ---- style and insert ---------------------------------------------------
    style_box = watched(QComboBox(), "style")
    cur_style = (t.extra or {}).get("style")
    for st in inserts.styles_for(t.kind):
        style_box.addItem(st.label, st.code)
    style_box.addItem("Custom (enter angles)", CUSTOM_STYLE)
    i = style_box.findData(cur_style)
    style_box.setCurrentIndex(i if i >= 0 else style_box.count() - 1)

    def style_changed(_i):
        code = style_box.currentData()
        if code == cur_style:
            return
        st = inserts.style(code)
        ins = t.insert
        if st is not None:
            spec_now, spec_st = inserts.parse(t.insert or ""), inserts.parse(st.insert)
            if not t.insert or not spec_now or not spec_st or spec_now.shape != spec_st.shape:
                ins = st.insert                  # the style's insert unless the typed one fits it

        def pre(tool):
            tool.extra["style"] = code
            tool.insert = ins
        apply_catalog("Tool style", pre, code, ins)
    style_box.activated.connect(style_changed)
    side.addRow("Tool style", style_box)

    ins_edit = watched(QLineEdit(t.insert or ""), "insert")
    ins_edit.setPlaceholderText("e.g. CNMG432 or CNMG120408")
    ins_edit.setProperty("orig", ins_edit.text())

    def insert_done():
        txt = ins_edit.text().strip()
        if txt == ins_edit.property("orig"):
            return
        ins_edit.setProperty("orig", txt)

        def pre(tool):
            tool.insert = txt
        apply_catalog("Tool insert", pre, (doc.job.tool(tid).extra or {}).get("style"), txt)
    ins_edit.editingFinished.connect(insert_done)
    side.addRow("Insert", ins_edit)
    spec = inserts.parse(t.insert or "")
    if t.insert and (spec is not None or t.kind in ("turn_od", "bore", "custom")):
        info = QLabel(spec.summary() + ("; " + "; ".join(spec.notes) if spec.notes else "")
                      if spec else "Not an ISO/ANSI code: angles and size from the fields below")
        info.setWordWrap(True)
        info.setObjectName("insert_info")
        info.setProperty("role", "muted")
        side.addRow("", info)

    from ..tools import kinds, mounting
    for msg in filter(None, [mounting.check(t),
                             ("Kept but not used for this type: " + ", ".join(kinds.stale_fields(t)))
                             if kinds.stale_fields(t) else None]):
        lab = QLabel(msg)
        lab.setWordWrap(True)
        lab.setProperty("role", "warn" if msg.startswith("I") else "muted")
        side.addRow("", lab)

    # ---- Q picker -----------------------------------------------------------
    blade_ref = t.blade_ref() if t.kind in BLADE_KINDS else (t.extra or {}).get("face_ref")
    sug, common, advanced = q_choices(t.kind, t.hand, blade_ref)
    qbox = watched(QComboBox(), "orientation")
    qbox.addItem(f"Auto ({q_label(sug)})", None)
    for q in common:
        qbox.addItem(q_label(q) if q != 0 else "Q0 · no tip shift (explicit)", q)
    qbox.insertSeparator(qbox.count())
    for q in advanced:
        qbox.addItem(("More: " + q_label(q)) if q != 0 else "More: Q0 · no tip shift (explicit)", q)
    qi = qbox.findData(t.orientation) if t.orientation is not None else 0
    qbox.setCurrentIndex(qi if qi >= 0 else 0)
    qbox.setToolTip("LinuxCNC orientation Q, the one orientation source. Auto follows kind, hand "
                    "and blade corner. The marker on the drawing shows the controlled point.")
    qbox.activated.connect(lambda _i: edit("orientation", qbox.currentData()))
    side.addRow("Orientation", qbox)
    lay.addLayout(side)

    # ---- kind fields --------------------------------------------------------
    basic, adv = tool_fields(t.kind)
    vals = tool_values(t)
    pf = ParamForm()
    pf.build(basic, vals, units)
    pf.edited.connect(edit)
    for w in pf.widgets.values():
        w.installEventFilter(watch)
    lay.addWidget(pf)

    diffs = catalog_differences(t)
    if diffs:
        box = QGroupBox("Edited from catalog")
        box.setObjectName("catalog_diffs")
        bl = QVBoxLayout(box)
        for k, cur, new in diffs:
            row = QHBoxLayout()
            lab = QLabel(f"{TOOL_FIELD[k].label if k in TOOL_FIELD else k}: {_show(k, cur, units)} "
                         f"(catalog {_show(k, new, units)})")
            btn = QPushButton("Reset")
            btn.setObjectName("reset:" + k)
            btn.clicked.connect(lambda _=False, k=k: commit(f"Reset {k}",
                                                            lambda tool: inserts.reset_field(tool, k)))
            row.addWidget(lab, 1)
            row.addWidget(btn)
            bl.addLayout(row)
        lay.addWidget(box)

    if adv:
        grp = QGroupBox("Advanced geometry")
        grp.setObjectName("tool_advanced")
        grp.setCheckable(True)
        open_ = bool(getattr(form, "_tool_adv_open", False))
        grp.setChecked(open_)
        gl = QVBoxLayout(grp)
        apf = ParamForm()
        apf.build(adv, vals, units)
        apf.edited.connect(edit)
        for w in apf.widgets.values():
            w.installEventFilter(watch)
        apf.setVisible(open_)
        gl.addWidget(apf)

        def toggled(on):
            form._tool_adv_open = on
            apf.setVisible(on)
        grp.toggled.connect(toggled)
        lay.addWidget(grp)

    # ---- preview ------------------------------------------------------------
    preview.set_tool(t, _profile_x_down(doc.job), units)
    preview.set_focus_key(getattr(form, "_tool_focus", "") or "")
    if getattr(form, "pin", None) is not None:
        form.pin.set_widget(preview)       # rev 5 Q1: sketch pinned above the scrolling fields
    else:
        lay.addWidget(preview, 1)
    note = QLabel("Direct T number. Measured offsets and wear stay in the controller tool table. "
                  "Dashed parts of the drawing are assumptions.")
    note.setWordWrap(True)
    note.setProperty("role", "muted")
    lay.addWidget(note)
    form._tool_preview = preview
    _align_labels(lay.parentWidget() or form)


def _align_labels(root, width: int = 128) -> None:
    """One label column for every form block of the editor."""
    for fl in root.findChildren(QFormLayout):
        fl.setContentsMargins(0, 0, 0, 0)
        for r in range(fl.rowCount()):
            it = fl.itemAt(r, QFormLayout.LabelRole)
            w = it.widget() if it is not None else None
            if isinstance(w, QLabel):
                w.setMinimumWidth(width)
                w.setAlignment(Qt.AlignRight | Qt.AlignVCenter)


def _show(key: str, v, units) -> str:
    f = TOOL_FIELD.get(key)
    if key in ("kappa", "front_angle", "back_angle", "point_angle"):
        return f"{float(v):g}°"
    if f is None or f.kind is None:
        return str(v)
    return fmt_display(v, f.kind, units) + " " + units.value


# ---------------------------------------------------------------------------
# Add tool menu (tree hook)
# ---------------------------------------------------------------------------

SNAPSHOT_KEY = "tools/machine_snapshot"


def machine_library(settings=None, profile_id: str = "industry-zx"):
    """The preferred machine library source (tools.library order), or None."""
    from ..tools import library
    sel = settings.value(SNAPSHOT_KEY, "", type=str) if settings is not None else ""
    return library.resolve(profile_id, sel or None)


def add_tool_menu(menu: QMenu, emit: Callable[[str, object], None], job=None, settings=None) -> None:
    """Fill ``menu`` with Templates / Machine library / Project tools / New by type."""
    from ..tools import library
    profile_id = getattr(job, "machine", "industry-zx") if job is not None else "industry-zx"
    used = {t.number for t in job.tools} if job is not None else set()
    lm = menu.addMenu("Machine library")
    try:
        src = machine_library(settings, profile_id)
    except Exception:
        src = None
    if src is None or not src.tools:
        lm.addAction("No machine library found").setEnabled(False)
    else:
        lm.addAction(f"From {src.label}").setEnabled(False)
        for d in src.tools:
            clash = library.number_conflict(d, used)
            label = f"T{d['number']}  {d.get('description') or TOOL_KIND_LABELS.get(d['kind'], d['kind'])}"
            a = lm.addAction(label + (f"  ({clash}: choose a number after adding)" if clash else ""))
            a.triggered.connect(lambda _=False, d=d: emit("add_tool", dict(d)))
    lm.addSeparator()
    if settings is not None:
        def choose():
            from PyQt5.QtWidgets import QFileDialog
            path, _ = QFileDialog.getOpenFileName(menu, "Machine tool snapshot",
                                                  str(library.machine_dir(profile_id)),
                                                  "Tool library (*.json);;LinuxCNC tool table (*.tbl)")
            if path:
                settings.setValue(SNAPSHOT_KEY, path)
        lm.addAction("Choose machine snapshot…").triggered.connect(choose)
    if src is not None and src.kind in ("override", "controller") and src.tools:
        def save():
            from ..model.document import ProjectTool
            tools = [ProjectTool.from_dict({**d, "id": f"s{d['number']}"}) for d in src.tools]
            path = library.default_snapshot(profile_id)
            library.save_snapshot(tools, path, profile_id, source=src.path)
            QMessageBox.information(menu, "Machine snapshot", f"Saved {len(tools)} tools to\n{path}")
        lm.addAction("Save snapshot from controller table").triggered.connect(save)
    pm = menu.addMenu("Project tools (copy)")
    tools = sorted(job.tools, key=lambda x: x.number) if job is not None else []
    if not tools:
        pm.addAction("No tools in this job yet").setEnabled(False)
    for x in tools:
        a = pm.addAction(f"T{x.number}  {x.description or TOOL_KIND_LABELS.get(x.kind, x.kind)}")
        a.triggered.connect(lambda _=False, i=x.id: emit("duplicate", ("tool", i)))
    tm = menu.addMenu("From templates")
    subs = {}
    for tpl in inserts.load_templates():
        k = tpl["kind"]
        if k not in subs:
            subs[k] = tm.addMenu(TOOL_KIND_LABELS.get(k, k))
        a = subs[k].addAction(tpl["description"])
        a.triggered.connect(lambda _=False, d=inserts.tool_data_from_template(tpl): emit("add_tool", d))
    cm = menu.addMenu("New by type")
    for k in TOOL_KINDS:
        a = cm.addAction(TOOL_KIND_LABELS.get(k, k))
        a.triggered.connect(lambda _=False, k=k: emit("add_tool", k))


def new_tool_from_payload(payload, tid: str, used: set):
    """ProjectTool for an Add tool request: a kind name (blank tool) or tool
    data from a template or the machine library. A library T number is kept
    when free; otherwise (and for templates) the next free number."""
    from ..model.document import ProjectTool
    free = next(i for i in range(1, 1000) if i not in used)
    if isinstance(payload, str):
        tpl = inserts.template_for(payload)
        if payload == "custom" or not tpl:
            return ProjectTool(id=tid, number=free, kind=payload, description=payload)
        data = inserts.tool_data_from_template(tpl)
        data["source"] = "project"
        data["description"] = TOOL_KIND_LABELS.get(payload, payload)
    else:
        data = dict(payload)
    n = data.get("number")
    if isinstance(n, int) and n in used:
        # never overwrite: take a free number and keep the library number visible
        data["library_number"] = n
        data["description"] = (data.get("description") or "") + f" (library T{n} in use)"
    data["number"] = n if isinstance(n, int) and n not in used else free
    data["id"] = tid
    return ProjectTool.from_dict(data)
