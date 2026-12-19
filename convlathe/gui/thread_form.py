"""Thread form (rev 5.2 §3 E): search, a short first screen, resolved values.

Built into the feature page of a thread feature by ``ContextForm``. The
first screen holds what an operator types: the designation (found with the
search box) or custom dimensions, OD/ID (the feature's side, in the head),
start and end Z, starts, and the finishing operation's tool and rpm.
Beneath it the resolved values come from ``threads.form_info.summary`` (the
same resolution the planner, relief, checks and sheet use): pitch, lead,
crest/root Ø, approach Z, last full-depth Z, relief status, tip form, start
phases at the common datum, and the data source with its provisional flag.
When the entry check calls for a longer approach the approach field sits
beside the suggested value and a one-click correction.

Everything else (form, pitch and major Ø of a standard thread, class, PD
target, minor limits, taper, internal) stays editable under *Advanced*.
Search results only set the thread definition: never the blank, other
features, operations or tools.
"""

from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QPushButton, QVBoxLayout, QWidget)

from ..units import Kind, Units, from_internal
from .schema import RPM, F

FORM_LABELS = {"60": "60° (UN / ISO metric)", "acme": "Acme 29°", "tr": "Trapezoidal 30°",
               "npt": "NPT (tapered 60°)"}

PRIMARY_STANDARD = [F("z_front", "Start Z", Kind.AXIAL, tip="Thread start (front), the common phase datum"),
                    F("z_back", "End Z", Kind.AXIAL, tip="Thread end; full depth must reach it"),
                    F("starts", "Starts", Kind.COUNT, "int")]
PRIMARY_CUSTOM = [F("form", "Form", widget="choice", choices=tuple(FORM_LABELS), labels=FORM_LABELS),
                  F("d_major", "Major Ø", Kind.DIAMETER), F("pitch", "Pitch", Kind.PITCH)] + PRIMARY_STANDARD
ADVANCED = [F("form", "Form", widget="choice", choices=tuple(FORM_LABELS), labels=FORM_LABELS),
            F("pitch", "Pitch", Kind.PITCH), F("d_major", "Major Ø", Kind.DIAMETER),
            F("thread_class", "Class", widget="text"),
            F("pd_target", "PD target Ø", Kind.DIAMETER, tip="External: the tool depth comes from this (T5)"),
            F("minor_min", "Minor Ø min", Kind.DIAMETER), F("minor_max", "Minor Ø max", Kind.DIAMETER),
            F("d_crest", "Crest Ø (internal)", Kind.DIAMETER),
            F("internal", "Internal", widget="bool"),
            F("taper_per_dia", "Taper (Ø per length)", Kind.COUNT)]
# keys the thread form shows (anything else stays in "Other parameters")
KNOWN_KEYS = {f.key for f in PRIMARY_CUSTOM + ADVANCED} | {"designation", "custom", "label", "standard",
                                                            "d_root"}
APPROACH = F("approach", "Approach", Kind.AXIAL,
             tip="Distance ahead of the start Z where every synchronized stroke begins (start 1); "
                 "blank = automatic. Not the start phase: further starts are indexed separately.")


def _fmt(v, kind: Kind, units: Units, unit: bool = True) -> str:
    from .forms import fmt_display
    if v is None:
        return "—"
    s = fmt_display(v, kind, units)
    if not unit:
        return s
    suffix = {Kind.PITCH: f" {units.value}/rev"}.get(kind, f" {units.value}")
    return s + suffix


def _z(v, units: Units) -> str:
    return "Z" + _fmt(v, Kind.AXIAL, units)


def _d(v, units: Units) -> str:
    return "Ø" + _fmt(v, Kind.DIAMETER, units)


def _thread_ops(job, fid):
    return [o for o in job.operations if o.type == "thread" and fid in (o.feature_ids or [])]


class ThreadPanel(QWidget):
    """Search, first screen, resolved values and approach fix for one thread
    feature. ``update_resolved`` runs after every edit and every new plan."""

    def __init__(self, form, f, parent=None, op_id: Optional[str] = None):
        """``op_id`` set: the compact panel on a thread operation's page
        (resolved values and that operation's approach, no definition)."""
        super().__init__(parent)
        self.form, self.fid = form, f.id
        self.op_id = op_id
        compact = op_id is not None
        self.setObjectName("thread_form")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        units = form.units
        p = f.params or {}
        custom = bool(p.get("custom")) or not p.get("designation")
        # -- search / designation ------------------------------------------------
        self.search = QLineEdit(p.get("designation") or "")
        self.search.setObjectName("thread_search")
        self.search.setPlaceholderText("Search: designation, family, pitch or TPI (M6, 1/4-20, acme, 8 tpi)")
        self.search.setClearButtonEnabled(True)
        self.results = QListWidget()
        self.results.setObjectName("thread_results")
        self.results.setMaximumHeight(150)
        self.results.hide()
        self.search.textEdited.connect(self._search)
        self.search.returnPressed.connect(self._apply_current)
        self.results.itemActivated.connect(self._apply_item)
        self.results.itemClicked.connect(self._apply_item)
        head = QHBoxLayout()
        lab = QLabel("Thread")
        head.addWidget(lab)
        head.addWidget(self.search, 1)
        lay.addLayout(head)
        lay.addWidget(self.results)
        self.source = QLabel()
        self.source.setObjectName("thread_source")
        self.source.setWordWrap(True)
        self.source.setProperty("role", "muted")
        lay.addWidget(self.source)
        # -- first screen ------------------------------------------------------------
        from .forms import ParamForm, _set_param
        self.custom_btn = QPushButton("Restore standard" if p.get("custom") and p.get("designation")
                                      else "Custom dimensions")
        self.custom_btn.setObjectName("thread_custom_toggle")
        self.custom_btn.setVisible(bool(p.get("designation")))
        self.custom_btn.setToolTip("Switch between the designation's standard values and your own "
                                   "form, major Ø and pitch (one undo step)")
        self.custom_btn.clicked.connect(self._toggle_custom)
        lay.addWidget(self.custom_btn, 0, Qt.AlignLeft)
        self.primary = ParamForm()
        self.primary.setObjectName("thread_primary")
        self.primary.build(PRIMARY_CUSTOM if custom else PRIMARY_STANDARD, p, units)
        fid = self.fid
        self.primary.edited.connect(lambda k, v: form._param_edit(
            self.primary, f"Thread {k}", lambda j: _set_param(j.feature(fid).params, k, v)))
        lay.addWidget(self.primary)
        self._op_rows(lay, units)
        # -- resolved -----------------------------------------------------------------
        box = QGroupBox("Resolved")
        box.setObjectName("thread_resolved")
        self.grid = QFormLayout(box)
        self.grid.setLabelAlignment(Qt.AlignRight)
        self.grid.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.values = {}
        for key, label in (("pitch", "Pitch"), ("lead", "Lead"), ("crest", "Crest Ø"), ("root", "Root Ø"),
                           ("approach_z", "Approach Z"), ("last_full", "Full depth to"),
                           ("relief", "Relief"), ("tip", "Tool tip"), ("phase", "Phase")):
            v = QLabel("—")
            v.setObjectName("thread_v_" + key)
            v.setWordWrap(True)
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.values[key] = v
            self.grid.addRow(QLabel(label), v)
        lay.addWidget(box)
        # -- approach with its correction ---------------------------------------------------
        self.approach_box = QWidget()
        al = QVBoxLayout(self.approach_box)
        al.setContentsMargins(0, 0, 0, 0)
        self.approach_form = ParamForm()
        self.approach_form.setObjectName("thread_approach")
        al.addWidget(self.approach_form)
        fixrow = QVBoxLayout()
        self.fix_label = QLabel()
        self.fix_label.setObjectName("thread_approach_check")
        self.fix_label.setWordWrap(True)
        self.fix_label.setProperty("role", "hint")
        self.fix_btn = QPushButton()
        self.fix_btn.setObjectName("thread_approach_fix")
        self.fix_btn.clicked.connect(self._use_suggested)
        fixrow.addWidget(self.fix_label, 1)
        fixrow.addWidget(self.fix_btn, 0, Qt.AlignRight)
        al.addLayout(fixrow)
        lay.addWidget(self.approach_box)
        self._suggested: Optional[float] = None
        self._build_approach()
        # -- advanced ------------------------------------------------------------------------
        from .workspace import Collapsible
        self.advanced = ParamForm()
        self.advanced.setObjectName("thread_advanced")
        shown = {x.key for x in (PRIMARY_CUSTOM if custom else PRIMARY_STANDARD)}
        self.advanced.build([x for x in ADVANCED if x.key not in shown], p, units)
        self.advanced.edited.connect(lambda k, v: form._param_edit(
            self.advanced, f"Thread {k}", lambda j: _set_param(j.feature(fid).params, k, v)))
        self.adv = Collapsible("Advanced", self.advanced)
        self.adv.head.setToolTip("Form, class, PD target, minor limits, taper")
        self.adv.set_open(False)
        lay.addWidget(self.adv)
        if compact:
            for wdg in (lab, self.search, self.results, self.custom_btn, self.primary, self.adv):
                wdg.hide()
            if self.op_form is not None:
                self.op_form.hide()
            for wdg in getattr(self, "_add_row", ()):
                wdg.hide()
        self.update_resolved()

    # -- operation (tool, rpm, approach) ------------------------------------------------------
    def _final_op(self):
        ops = [o for o in _thread_ops(self.form.doc.job, self.fid) if o.enabled]
        return ops[-1] if ops else None

    def _approach_op(self):
        if self.op_id is not None:
            return self.form.doc.job.operation(self.op_id)
        return self._final_op()

    def _op_rows(self, lay, units) -> None:
        from .forms import ParamForm
        job = self.form.doc.job
        op = self._final_op()
        if op is None:
            row = QHBoxLayout()
            note = QLabel("No thread operation cuts this thread yet.")
            note.setProperty("role", "muted")
            b = QPushButton("Add thread operation")
            b.setObjectName("thread_add_op")
            b.clicked.connect(self._add_op)
            row.addWidget(note, 1)
            row.addWidget(b)
            lay.addLayout(row)
            self._add_row = (note, b)
            self.op_form = None
            return
        tools = [t for t in sorted(job.tools, key=lambda t: t.number)]
        names = tuple(f"T{t.number} {t.description or t.kind}" for t in tools)
        cur = job.tool(op.tool_id)
        self.op_form = ParamForm()
        self.op_form.setObjectName("thread_op")
        self.op_form.build([F("tool", "Tool", widget="choice", choices=names,
                              tip=f"Tool of {op.name or 'the thread operation'} (the last enabled one "
                                  "sets the finished root)"), RPM],
                           {"tool": f"T{cur.number} {cur.description or cur.kind}" if cur else None,
                            "rpm": (op.params or {}).get("rpm")}, units)
        oid = op.id

        def edit(key, value):
            def fn(j):
                o = j.operation(oid)
                if key == "tool":
                    o.tool_id = tools[names.index(value)].id if value in names else None
                elif value is None:
                    o.params.pop(key, None)
                else:
                    o.params[key] = value
            self.form._param_edit(self.op_form, f"Thread operation {key}", fn)
        self.op_form.edited.connect(edit)
        lay.addWidget(self.op_form)

    def _add_op(self) -> None:
        from . import quick
        fid = self.fid

        def fn(j):
            f = j.feature(fid)
            internal = bool((f.params or {}).get("internal")) or f.side == "id"
            quick.new_operation_from_preset(j, "thread_id" if internal else "thread_od", [fid])
        self.form.doc.edit("Add thread operation", fn)

    def _build_approach(self) -> None:
        op = self._approach_op()
        self.approach_box.setVisible(op is not None)
        if op is None:
            return
        self.approach_form.build([APPROACH], {"approach": (op.params or {}).get("approach")}, self.form.units)
        oid = op.id
        from .forms import _set_param
        try:
            self.approach_form.edited.disconnect()
        except TypeError:
            pass
        self.approach_form.edited.connect(lambda k, v: self.form._param_edit(
            self.approach_form, "Thread approach", lambda j: _set_param(j.operation(oid).params, k, v)))

    def _use_suggested(self) -> None:
        op = self._approach_op()
        if op is None or self._suggested is None:
            return
        oid, v = op.id, self._suggested
        self.form.doc.edit("Use suggested approach",
                           lambda j: j.operation(oid).params.__setitem__("approach", v))

    # -- search ---------------------------------------------------------------------------------
    def _internal(self) -> bool:
        f = self.form.doc.job.feature(self.fid)
        return f is not None and (bool((f.params or {}).get("internal")) or f.side == "id")

    def _search(self, text: str) -> None:
        from ..threads.form_info import search
        self.results.clear()
        matches = search(text, self._internal()) if text.strip() else []
        for m in matches:
            it = QListWidgetItem(m.label())
            it.setData(Qt.UserRole, m)
            it.setToolTip(f"{m.source}\nSets designation, form, pitch and class targets only; "
                          "the blank, operations and tools stay as they are.")
            self.results.addItem(it)
        if text.strip() and not matches:
            it = QListWidgetItem("No standard thread matches. Use Custom dimensions for your own form.")
            it.setFlags(Qt.NoItemFlags)
            self.results.addItem(it)
        self.results.setVisible(self.results.count() > 0)
        if self.results.count():
            self.results.setCurrentRow(0)

    def _apply_current(self) -> None:
        it = self.results.currentItem()
        if it is not None:
            self._apply_item(it)

    def _apply_item(self, it) -> None:
        m = it.data(Qt.UserRole) if it is not None else None
        if m is None:
            return
        from ..threads.form_info import apply_match
        fid = self.fid
        self.results.hide()
        self.form.doc.edit(f"Use {m.designation}", lambda j: apply_match(j.feature(fid).params, m))

    def _toggle_custom(self) -> None:
        from ..threads.resolve import restore_standard, use_custom_thread
        f = self.form.doc.job.feature(self.fid)
        if f is None:
            return
        fid = self.fid
        if f.params.get("custom"):
            self.form.doc.edit("Restore standard thread", lambda j: restore_standard(j.feature(fid).params))
        else:
            self.form.doc.edit("Use custom thread", lambda j: use_custom_thread(j.feature(fid).params))

    # -- resolved values -------------------------------------------------------------------------
    def update_resolved(self) -> None:
        from ..threads.form_info import summary
        job = self.form.doc.job
        f = job.feature(self.fid)
        if f is None:
            return
        units = self.form.units
        plan = self.form.plan_source() if callable(getattr(self.form, "plan_source", None)) else None
        profile = self.form.profile_source() if callable(getattr(self.form, "profile_source", None)) else None
        if profile is None:
            try:
                from ..profiles import get_profile
                profile = get_profile(job.machine)
            except Exception:
                profile = None
        try:
            s = summary(job, f, profile, plan, self.op_id)
        except Exception as exc:          # never take the form down with a display problem
            self.source.setText(f"Could not resolve the thread: {exc}")
            return
        self.summary = s
        v = self.values
        # source line: designation, verified or provisional, persistent after selection
        if s.designation and not s.custom:
            flag = "verified" if s.verified else "PROVISIONAL"
            self.source.setText(f"{s.designation} · {flag} · {s.source}")
            self.source.setProperty("role", "muted" if s.verified else "warn")
        elif s.custom:
            self.source.setText("Custom thread" + (f" (from {s.designation})" if s.designation else "")
                                + ": basic form, no class limits")
            self.source.setProperty("role", "muted")
        else:
            self.source.setText("Custom dimensions: no designation")
            self.source.setProperty("role", "muted")
        from .theme import repolish
        repolish(self.source)
        if s.pitch is None:
            for w in v.values():
                w.setText("—")
            v["pitch"].setText(s.notes[0] if s.notes else "unresolved")
            self.fix_label.hide()
            self.fix_btn.hide()
            return
        def put(key, text, tip=""):
            v[key].setText(text)
            v[key].setToolTip(tip)
        pitch = _fmt(s.pitch, Kind.PITCH, units)
        form = FORM_LABELS.get(s.form, s.form).split(" (")[0]
        tpi = 25.4 / s.pitch
        if abs(2 * tpi - round(2 * tpi)) > 1e-3:          # a metric pitch: no TPI
            put("pitch", f"{pitch} · {form}")
        elif units.value == "in":
            put("pitch", f"{tpi:g} TPI · {form}", pitch)
        else:
            put("pitch", f"{pitch} ({tpi:g} TPI) · {form}")
        put("lead", _fmt(s.lead, Kind.PITCH, units) + (f" · {s.starts} starts" if s.starts > 1 else ""),
            "Lead = pitch × starts: axial advance per spindle revolution")
        put("crest", _d(s.crest_d, units))
        resolved = s.rt.final_root is not None or s.internal or s.rt.status in ("no_target", "no_op")
        put("root", ("" if resolved else "⚠ ") + _d(s.root_d, units), s.root_basis)
        v["root"].setProperty("role", "" if resolved else "warn")
        aw = self.approach_form.widgets.get("approach")
        if aw is not None and s.approach is not None:
            aw.setPlaceholderText(f"auto {fmt_auto(s, units)}")
        if s.approach is not None:
            put("approach_z", _z(s.approach_z, units) + ("" if s.approach.typed else " (auto)"),
                f"{_fmt(s.approach.approach, Kind.AXIAL, units)} ahead of start Z, where start 1's "
                "strokes begin. Start phase is separate.")
        else:
            put("approach_z", "— (no thread operation)")
        # R9-Q3: planned full-depth Z (earliest end of full-depth coverage
        # across starts) kept apart from the requested End Z
        if not s.last_full_planned:
            full_txt = _z(s.last_full_z, units) + " (End Z)"
        elif s.z_back is not None and abs(s.last_full_z - s.z_back) > 1e-6:
            full_txt = _z(s.last_full_z, units) + f" planned · End Z {_z(s.z_back, units)} requested"
        else:
            full_txt = _z(s.last_full_z, units) + " planned = End Z"
        put("last_full", full_txt,
            "Planned: where full-depth coverage ends first across all starts, in the cutting "
            "direction. End Z is what was requested"
            + ("" if s.last_full_planned else "; shown until the thread is planned"))
        put("relief", s.relief_short, s.relief_text)
        if s.tip_flat:
            tip = f"flat {_fmt(s.tip_flat, Kind.LENGTH, units)}"
        elif s.tip_radius:
            tip = f"R{_fmt(s.tip_radius, Kind.LENGTH, units)}"
        else:
            tip = "no tool" if s.final_tool is None else "sharp"
        if s.tip_angle is not None:
            tip += f" · {s.tip_angle:g}°" + ("?" if s.tip_estimated else "")
        put("tip", (f"T{s.final_tool} " if s.final_tool is not None else "") + tip,
            "Tool-derived tip form used for the root and the material model"
            + ("; the tool declares no flank angle, so the form's angle is assumed" if s.tip_estimated else ""))
        if s.starts > 1:
            put("phase", " · ".join(f"{deg:g}°" for _k, deg, _off in s.phases) + f" at {_z(s.datum_z, units)}",
                "Starts at a common feature datum, indexed "
                + ", ".join(_fmt(off, Kind.AXIAL, units) for _k, _d0, off in s.phases)
                + " ahead (not the approach). Phase is provisional until G33 multi-start is qualified.")
        else:
            put("phase", "single start")
        for w in (v["root"],):
            repolish(w)
        self._show_check(s, units)

    def _show_check(self, s, units) -> None:
        a = s.approach
        self._suggested = None
        if a is None:
            self.fix_label.hide()
            self.fix_btn.hide()
            return
        if a.suggested is not None:
            self._suggested = a.suggested
            if a.worst_entry is not None and a.worst_entry <= 1e-6:
                why = (f"The shortest stroke starts {_fmt(abs(a.worst_entry), Kind.AXIAL, units)} inside "
                       "the work")
            elif a.worst_entry is not None:
                why = (f"The shortest stroke starts {_fmt(a.worst_entry, Kind.AXIAL, units)} before the "
                       "work")
            else:
                why = f"Approach {_fmt(a.approach, Kind.AXIAL, units)} is short"
            self.fix_label.setText(f"{why}; Z needs {_fmt(a.required, Kind.AXIAL, units)} to reach thread "
                                   f"speed. Suggested approach {_fmt(a.suggested, Kind.AXIAL, units)}.")
            self.fix_btn.setText(f"Use {_fmt(a.suggested, Kind.AXIAL, units)}")
            self.fix_label.show()
            self.fix_btn.show()
        elif not a.current:
            self.fix_label.setText("Entry check runs with the next plan.")
            self.fix_label.show()
            self.fix_btn.hide()
        else:
            self.fix_label.hide()
            self.fix_btn.hide()


def fmt_auto(s, units) -> str:
    """The automatic approach for the placeholder (the planner's default)."""
    from ..threads.sync import default_approach
    accel = s.approach.required if s.approach is not None else 0.0
    return _fmt(default_approach(s.lead, accel), Kind.AXIAL, units, unit=False)


def build(form, lay, f) -> ThreadPanel:
    panel = ThreadPanel(form, f)
    lay.addWidget(panel)
    return panel
