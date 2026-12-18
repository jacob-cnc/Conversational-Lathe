"""OD / ID Profile inspector (UX review 5.2 §3 A1 "Proposed inspector";
rev 5 workstream R6).

One editable toolpath: geometry line, profile extent, optional front face,
a Roughing section and a Finishing section, the shared stock to leave and a
summary ("T1 rough to Ø28.4 → T2 finish to Ø28"). Each section header keeps
its checkbox and T number visible; a separate arrow folds the body. Turning
a stage off hides its controls but keeps every input (Q4); rough only
offers **Zero X and Z** as one undoable edit. Both stages off offers
**Disable toolpath** instead of looking runnable.

Values are stored in mm in the operation's sections
(model/profile_op.py); X amounts are radial, shown as ΔØ.
"""

from __future__ import annotations

from typing import Optional

from PyQt5 import sip
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QPushButton,
                             QToolButton, QVBoxLayout, QWidget)

from ..model import profile_summary as ps
from ..model.profile_op import normalized, zero_allowances
from ..units import Kind
from .forms import ParamForm
from .schema import DD, FEED, RPM, F

ROUGH_TIP = {"z": "Maximum depth of cut as a change in diameter",
             "x": "Distance between facing passes, along Z (axial, not halved)",
             "contour": "Distance between passes measured normal to the profile, so not a diameter"}


def rough_fields(rough: dict):
    """Roughing body fields; the step label follows strategy and direction
    (review table: along Z = ΔØ, along X = Z step, contour = normal step)."""
    contour = str(rough.get("strategy", "standard")) == "contour"
    along_x = str(rough.get("direction", "z")) in ("x", "radial", "face")
    out = [F("strategy", "Method", widget="choice", choices=("standard", "contour"),
             labels={"standard": "Standard", "contour": "Contour (parallel to the profile)"})]
    if contour:
        out.append(F("doc", "Step (normal)", Kind.RADIUS, tip=ROUGH_TIP["contour"]))
    else:
        out.append(F("direction", "Layers", widget="choice", choices=("z", "x"),
                     labels={"z": "Along Z (turning passes)", "x": "Along X (facing passes)"}))
        if along_x:
            out += [F("doc", "Max Z step", Kind.AXIAL, tip=ROUGH_TIP["x"]),
                    F("min_doc", "Min Z step", Kind.AXIAL)]
        else:
            out += [F("doc", "Max DOC (ΔØ)", DD, tip=ROUGH_TIP["z"]),
                    F("min_doc", "Min DOC (ΔØ)", DD)]
        out.append(F("depth_mode", "Depth schedule", widget="choice",
                     choices=("equal", "max_first", "balance_last_two"),
                     labels={"equal": "Equal passes", "max_first": "Full DOC first",
                             "balance_last_two": "Balance last two"}))
    return out + [FEED, RPM]


FINISH_FIELDS = [
    F("passes", "Cutting passes", Kind.COUNT, "int",
      tip="Material-removing finish cuts. One by default; several divide the stock equally"),
    F("final_x", "Final X cut (ΔØ)", DD, tip="Reserve this for the last cut (blank = equal cuts)"),
    F("final_z", "Final Z cut", Kind.AXIAL, tip="Reserve this for the last cut (blank = equal cuts)"),
    F("spring", "Spring passes", Kind.COUNT, "int", tip="Repeats of the final path; they remove no stock"),
    F("comp", "Compensation", widget="choice", choices=("auto", "computer", "control", "off")),
    F("lead_in", "Lead in", Kind.LENGTH), F("lead_out", "Lead out", Kind.LENGTH), FEED, RPM]

INCOMING_FIELDS = [
    F("incoming", "Incoming stock", widget="choice", choices=("auto", "manual"),
      labels={"auto": "Auto (from the incoming material)", "manual": "Manual X / Z"},
      tip="Finish only: the stock several finish cuts divide. Auto measures the material from earlier "
          "toolpaths or the blank; unknown space is never taken as air")]
INCOMING_MANUAL = [F("incoming_x", "Incoming X (ΔØ)", DD, tip="Stock on the part as a change in diameter"),
                   F("incoming_z", "Incoming Z", Kind.AXIAL, tip="Stock on faces and shoulders, along Z")]


def finish_fields(fin: dict, rough_on: bool):
    """Finishing body fields; with roughing off and several cuts, where the
    divided stock comes from (R2-Q3)."""
    out = list(FINISH_FIELDS)
    if not rough_on and int(fin.get("passes") or 1) > 1:
        out[1:1] = INCOMING_FIELDS
        if str(fin.get("incoming") or "auto") == "manual":
            out[2:2] = INCOMING_MANUAL
    return out


LEAVE_FIELDS = [F("leave_radial", "X (ΔØ)", DD, tip="Left by roughing, as a change in diameter"),
                F("leave_axial", "Z", Kind.AXIAL,
                  tip="Left by roughing on faces and shoulders, along Z; also the face's Z leave")]


def face_fields(side: str):
    inner, tip = (("Inner Ø", "Blank = Center (Ø0) for solid work; a bore Ø for an annulus") if side == "od"
                  else ("Bore Ø", "The actual opening at face time; blank = from the incoming stock"))
    return [F("z", "Finished face Z", Kind.AXIAL, tip="Blank = the profile's front"),
            F("stock_front", "Stock front Z", Kind.AXIAL,
              tip="Blank = Auto (most forward remaining material in the face band). Type a measured front "
                  "for saw-cut stock; clear it to return to Auto"),
            F("d_outer", "Outer Ø", Kind.DIAMETER, tip="Blank = stock extent"),
            F("d_inner", inner, Kind.DIAMETER, tip=tip),
            F("doc", "Z step", Kind.AXIAL, tip="Blank = the roughing DOC")]


def _tool_text(t) -> str:
    return f"T{t.number} {t.description or t.kind}" + (" (assumed)" if getattr(t, "assumed", False) else "")


def _keyed(w, key: str):
    w.setObjectName(key)
    w.setProperty("inspectKey", key)
    return w


class _Section(QWidget):
    """Header row (arrow · checkbox · T · short state) and a foldable body."""

    def __init__(self, title: str, key: str, on: bool, opened: bool, tools, tool_id, state: str):
        super().__init__()
        self.setObjectName(f"profile_{key}")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(2)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.arrow = _keyed(QToolButton(), f"profile_{key}_fold")
        self.arrow.setAutoRaise(True)
        self.arrow.setArrowType(Qt.DownArrow if opened else Qt.RightArrow)
        self.arrow.setToolTip(f"Show or hide the {title.lower()} settings")
        self.check = _keyed(QCheckBox(title), f"profile_{key}_on")
        self.check.setChecked(on)
        self.tool = _keyed(QComboBox(), f"profile_{key}_tool")
        self.tool.setProperty("minChars", 4)          # narrow inspector: "T1 …" still reads
        self.tool.addItem("no tool", None)
        for t in tools:
            self.tool.addItem(_tool_text(t), t.id)
        i = self.tool.findData(tool_id)
        self.tool.setCurrentIndex(max(i, 0))
        self.tool.setToolTip(f"{title} tool. The same or a different T; feed and speed stay independent")
        row.addWidget(self.arrow)
        row.addWidget(self.check)
        row.addWidget(self.tool, 1)
        v.addLayout(row)
        self.state = QLabel(state)
        self.state.setProperty("role", "muted")
        self.state.setWordWrap(True)
        v.addWidget(self.state)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(8, 0, 0, 0)
        v.addWidget(self.body)
        self.body.setVisible(on and opened)
        self.arrow.setEnabled(on)


def build(form, lay, op) -> None:
    """Profile inspector into ``lay``; ``form`` is the ContextForm."""
    job = form.doc.job
    oid = op.id
    units = form.units
    prm = normalized(op)
    side = prm["side"]
    rough, fin, face = prm["rough"], prm["finish"], prm["face"]
    opened = form.__dict__.setdefault("_profile_open", {})
    tools = sorted(job.tools, key=lambda t: t.number)

    def edit(label, fn, src=None):
        def run(j):
            o = j.operation(oid)
            fn(o)
            ps.sync_tool_id(o)
        if src is not None:
            form._param_edit(src, label, run)
        else:
            form.doc.edit(label, run)
        _refresh_summary()

    # ---- head: name, side, enabled, geometry ---------------------------------
    head = ParamForm()
    head.setObjectName("profile_head")
    feats = [f for f in job.features if f.kind in ("span", "profile") and f.side in ("od", "id", "")]
    fchoices = tuple(f.id for f in feats)
    head.build([F("name", "Name", widget="text"),
                F("side", "Side", widget="choice", choices=("od", "id"),
                  labels={"od": "OD Profile (outside)", "id": "ID Profile (bore)"}),
                F("geometry", "Geometry", widget="choice", choices=fchoices,
                  labels={f.id: f"{f.name or f.kind} ({(f.side or '').upper()})" for f in feats}),
                F("enabled", "Enabled", widget="bool")],
               {"name": op.name, "side": side, "enabled": op.enabled,
                "geometry": op.feature_ids[0] if op.feature_ids else None}, units)

    def head_edit(key, value):
        def fn(o):
            if key == "name":
                o.name = value or ""
            elif key == "enabled":
                o.enabled = bool(value)
            elif key == "side" and value in ("od", "id"):
                o.params["side"] = value
            elif key == "geometry":
                o.feature_ids = [value] if value else []
        edit(f"Profile {key}", fn, head)
    head.edited.connect(head_edit)
    lay.addWidget(head)

    summ = ps.describe(job, op, units)
    geo = QLabel(f"{'OD' if side == 'od' else 'ID'} Profile · {summ.geometry}")
    geo.setObjectName("profile_geometry")
    geo.setWordWrap(True)
    geo.setProperty("role", "muted")
    lay.addWidget(geo)
    # rev 5 R7: vertex pickers, shared breaks and Continue profile
    from . import profile_extent
    profile_extent.build(form, lay, op)

    # ---- summary --------------------------------------------------------------------------------
    sbox = QGroupBox("Summary")
    sbox.setObjectName("profile_summary")
    sl = QVBoxLayout(sbox)
    line = QLabel()
    line.setObjectName("profile_summary_line")
    line.setWordWrap(True)
    line.setProperty("role", "title")
    detail = QLabel()
    detail.setObjectName("profile_summary_detail")
    detail.setWordWrap(True)
    problems = QLabel()
    problems.setObjectName("profile_problems")
    problems.setWordWrap(True)
    problems.setProperty("role", "warn")
    sl.addWidget(line)
    sl.addWidget(detail)
    sl.addWidget(problems)
    if not rough.get("enabled") and not fin.get("enabled"):
        dis = _keyed(QPushButton("Disable toolpath"), "profile_disable")
        dis.setEnabled(op.enabled)
        dis.clicked.connect(lambda: form.doc.edit("Disable toolpath",
                                                  lambda j: setattr(j.operation(oid), "enabled", False)))
        sl.addWidget(dis)
    lay.addWidget(sbox)

    # ---- front face (Q1, Q2, Q9) -----------------------------------------------
    fbox = QGroupBox("Face")
    fbox.setObjectName("profile_face")
    fl = QVBoxLayout(fbox)
    face_on = _keyed(QCheckBox("Include front face"), "profile_face_on")
    face_on.setChecked(bool(face.get("enabled")))
    face_on.setToolTip("Rough the face before roughing the profile; finish it into the profile where possible")
    face_on.toggled.connect(lambda on: edit("Include front face" if on else "No front face",
                                            lambda o: ps.set_section_value(o, "face", "enabled", bool(on))))
    fl.addWidget(face_on)
    if face.get("enabled"):
        ff = ParamForm()
        ff.setObjectName("profile_face_fields")
        ff.build(face_fields(side), face, units)
        ff.edited.connect(lambda k, v: edit(f"Face {k}", lambda o: ps.set_section_value(o, "face", k, v), ff))
        fl.addWidget(ff)
        mat = _FaceStockLabel(form, oid)
        mat.setObjectName("profile_face_material")
        mat.setWordWrap(True)
        mat.setProperty("role", "muted")
        mat.update_resolved()
        form._live[f"profile_face_material:{oid}"] = mat      # follows each preview (R6-Q5)
        fl.addWidget(mat)
        if rough.get("enabled") and fin.get("enabled"):
            early = _keyed(QCheckBox("Finish face before\nprofile roughing"), "profile_face_first")
            early.setChecked(bool(face.get("finish_first")))
            early.setToolTip("Off: rough face → rough profile → finish face continuously into the profile.\n"
                             "On: finish the whole face first, for support before necking (more tool changes)")
            early.toggled.connect(lambda on: edit("Finish face first" if on else "Finish face after roughing",
                                                  lambda o: ps.set_section_value(o, "face", "finish_first",
                                                                                 bool(on))))
            fl.addWidget(early)
    lay.addWidget(fbox)

    # ---- roughing ------------------------------------------------------------------
    r_on = bool(rough.get("enabled"))
    strat = "Contour" if rough.get("strategy") == "contour" else "Standard"
    along = "" if strat == "Contour" else (" · along X" if rough.get("direction") in ("x", "radial", "face")
                                           else " · along Z")
    rsec = _Section("Roughing", "rough", r_on, opened.get((oid, "rough"), True), tools,
                    rough.get("tool_id") or op.tool_id, (f"{strat}{along}" if r_on else "Off: settings kept"))
    if r_on:
        rf = ParamForm()
        rf.setObjectName("profile_rough_fields")
        rf.build(rough_fields(rough), rough, units)
        rf.edited.connect(lambda k, v: edit(f"Rough {k}", lambda o: ps.set_section_value(o, "rough", k, v), rf))
        rsec.body_lay.addWidget(rf)
        _tool_hint(rsec.body_lay, job, op, side, rough.get("tool_id") or op.tool_id, "rough")
    _wire_section(form, rsec, oid, "rough", edit)
    lay.addWidget(rsec)

    # ---- stock to leave (shared) -------------------------------------------------------
    f_on = bool(fin.get("enabled"))
    lbox = QGroupBox("Stock to leave" if r_on else "Incoming finish stock")
    lbox.setObjectName("profile_leave")
    ll = QVBoxLayout(lbox)
    lf = ParamForm()
    lf.setObjectName("profile_leave_fields")
    lf.build(LEAVE_FIELDS, prm, units)
    lf.edited.connect(lambda k, v: edit(f"Profile {k}", lambda o: ps.set_section_value(o, None, k, v or 0.0), lf))
    ll.addWidget(lf)
    if not r_on:
        hint = QLabel("Finish only: one cut goes to size from the nominal profile. With several cuts this is the "
                      "stock the first cut starts from.")
        hint.setWordWrap(True)
        hint.setProperty("role", "muted")
        ll.addWidget(hint)
    if r_on and not f_on and (summ.leave_x > 1e-9 or summ.leave_z > 1e-9):
        z = _keyed(QPushButton("Zero X and Z"), "profile_zero_xz")
        z.setToolTip("Rough to size: set both allowances (and the face's Z leave) to zero in one undoable step")
        z.clicked.connect(lambda: form.doc.edit("Zero X and Z", lambda j: setattr(
            j.operation(oid), "params", zero_allowances(j.operation(oid)))))
        ll.addWidget(z)
    lay.addWidget(lbox)

    # ---- finishing -------------------------------------------------------------------------
    n = max(1, int(fin.get("passes") or 1))
    fstate = (f"{n} cutting pass" + ("es" if n > 1 else "")
              + (f" + {int(fin.get('spring') or 0)} spring" if fin.get("spring") else "")) if f_on else \
        "Off: settings kept"
    fsec = _Section("Finishing", "finish", f_on, opened.get((oid, "finish"), True), tools,
                    fin.get("tool_id") or op.tool_id, fstate)
    if f_on:
        ffm = ParamForm()
        ffm.setObjectName("profile_finish_fields")
        ffm.build(finish_fields(fin, rough_on=bool(rough.get("enabled"))), fin, units)
        ffm.edited.connect(lambda k, v: edit(f"Finish {k}", lambda o: ps.set_section_value(o, "finish", k, v), ffm))
        fsec.body_lay.addWidget(ffm)
        profile_extent.build_finish(form, fsec.body_lay, op)          # rev 5 R7
        _tool_hint(fsec.body_lay, job, op, side, fin.get("tool_id") or op.tool_id, "finish")
    _wire_section(form, fsec, oid, "finish", edit)
    lay.addWidget(fsec)

    # ---- Advanced options -> Approach (R3), shared by every stage ----------------------
    if hasattr(form, "_approach"):
        form._approach(lay, job, op)


    def _refresh_summary():
        if sip.isdeleted(line):
            return
        o = form.doc.job.operation(oid)
        if o is None:
            return
        s = ps.describe(form.doc.job, o, form.units)
        line.setText(ps.summary_line(s, form.units))
        bits = [ps.finish_targets_text(s, form.units)]
        if s.sequence_text:
            bits.append("Order: " + s.sequence_text
                        + (f" ({s.tool_changes} tool change{'s' if s.tool_changes != 1 else ''})"
                           if s.tool_changes else ""))
        if s.face_on and s.finish_on and not s.face_join and s.face_join_reason:
            bits.append("Separate finish cuts: " + s.face_join_reason)
        bits += s.notes
        detail.setText("\n".join(b for b in bits if b))
        problems.setText("\n".join("⚠ " + p for p in s.problems))
        problems.setVisible(bool(s.problems))

    _refresh_summary()


def _wire_section(form, sec: _Section, oid: str, key: str, edit) -> None:
    title = "Roughing" if key == "rough" else "Finishing"
    opened = form.__dict__.setdefault("_profile_open", {})

    def fold():
        now = not sec.body.isVisible()
        opened[(oid, key)] = now
        sec.body.setVisible(now)
        sec.arrow.setArrowType(Qt.DownArrow if now else Qt.RightArrow)
    sec.arrow.clicked.connect(fold)
    sec.check.toggled.connect(lambda on: edit(f"{title} {'on' if on else 'off'}",
                                              lambda o: ps.set_stage(o, key, on)))
    sec.tool.activated.connect(lambda _i: edit(f"{title} tool", lambda o: ps.set_stage_tool(
        o, key, sec.tool.currentData())))


def _tool_hint(lay, job, op, side, tool_id, key) -> None:
    """Kind / reach / minimum bore problems of one stage's tool (UX18)."""
    from ..model.document import Operation
    from . import quick
    probe = Operation(id=op.id, type="rough_turn" if key == "rough" else "finish", tool_id=tool_id,
                      feature_ids=list(op.feature_ids), params={"side": side})
    note = quick.assumed_text(job.tool(tool_id))
    if note:
        al = QLabel("⚠ " + note)
        al.setObjectName(f"profile_{key}_tool_assumed")
        al.setProperty("inspectKey", f"profile_{key}_tool_assumed")
        al.setWordWrap(True)
        al.setProperty("role", "warn")
        lay.addWidget(al)
    probs = quick.tool_problems(job, probe)
    if probs:
        lab = QLabel("\n".join(probs))
        lab.setObjectName(f"profile_{key}_tool_problems")
        lab.setWordWrap(True)
        lab.setProperty("role", "hint")
        lay.addWidget(lab)


class _FaceStockLabel(QLabel):
    """Auto front, source and material to remove (R6-Q5), refreshed from
    the current plan; stale or unknown values say so."""

    def __init__(self, form, oid):
        super().__init__()
        self.form, self.oid = form, oid

    def update_resolved(self) -> None:
        job = self.form.doc.job
        op = job.operation(self.oid)
        if op is None:
            return
        plan = self.form.plan_source() if callable(getattr(self.form, "plan_source", None)) else None
        fs = ps.face_stock(job, op, plan, self.form.units)
        self.setText(fs.text)
        self.setProperty("state", fs.state + (" stale" if fs.stale else ""))
