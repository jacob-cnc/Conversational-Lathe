"""Rev 5 R6: OD/ID Profile inspector and Quick Turning records (UX review 5.2
§3 A, A1 "Proposed inspector", Q3, Q4). Planned values only; nothing here
is verified on the machine. Offscreen, light."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from convlathe.api import add_profile, ensure_tool, quick_profile  # noqa: E402
from convlathe.model import profile_summary as ps  # noqa: E402
from convlathe.model.document import Feature, Job  # noqa: E402
from convlathe.model.profile_op import zero_allowances  # noqa: E402
from convlathe.units import Units  # noqa: E402

IN = 25.4


def _journal(side="od", passes=1, finish_tool=None):
    job = Job()
    if side == "od":
        ids = quick_profile(job, 28.0, 0.0, -22.0, 32.0, "od", rough_tool=1, finish_tool=finish_tool)
    else:
        ids = quick_profile(job, 22.0, -20.0, 0.0, 20.0, "id", rough_tool=3, finish_tool=finish_tool)
    op = job.operation(ids["op"])
    op.params["leave_radial"] = 0.2 if side == "od" else 0.15
    op.params["finish"]["passes"] = passes
    return job, op, ids


# ---- headless: Quick Turning record ------------------------------------------------

def test_quick_profile_makes_one_profile_with_both_stages():
    job, op, ids = _journal()
    assert [o.type for o in job.operations] == ["profile"]
    f = job.feature(ids["feature"])
    assert f.kind == "span" and f.params == {"d": 28.0, "z_front": 0.0, "z_back": -22.0}
    assert op.feature_ids == [f.id]
    assert op.params["rough"]["enabled"] and op.params["finish"]["enabled"]
    t1 = job.tool_by_number(1)
    assert op.params["rough"]["tool_id"] == op.params["finish"]["tool_id"] == t1.id == op.tool_id
    assert ids["new_tools"] == [t1.id] and t1.extra.get("template") is True     # assumed tool, flagged
    assert job.setup.stock[0]["d"] == 32.0 and job.setup.stock[0]["kind"] == "od"


def test_quick_profile_normalizes_z_and_keeps_existing_tools():
    job = Job()
    ensure_tool(job, 3, "bore", nose_radius=0.4)
    ids = quick_profile(job, 22.0, -20.0, 0.0, 20.0, "id", rough_tool=3)
    f = job.feature(ids["feature"])
    assert (f.params["z_front"], f.params["z_back"]) == (0.0, -20.0)
    assert ids["new_tools"] == [] and not job.tool_by_number(3).extra.get("template")
    assert job.operation(ids["op"]).params["side"] == "id"


def test_quick_profile_stage_choice_and_tool_pair():
    job = Job()
    ids = quick_profile(job, 28.0, 0.0, -22.0, None, "od", rough_tool=1, finish_tool=2, finish=False)
    op = job.operation(ids["op"])
    assert not op.params["finish"]["enabled"] and op.params["rough"]["enabled"]
    assert job.tool(op.params["finish"]["tool_id"]).number == 2     # kept for when finishing is turned on
    assert job.setup.stock == []


# ---- headless: summary and targets (review examples) ---------------------------------

def test_od_example_targets_and_summary_line():
    job, op, _ = _journal("od", passes=2, finish_tool=2)
    s = ps.describe(job, op)
    assert s.geometry == "Ø28 · Z0 to −22 · stock Ø32"
    assert s.rough_d == pytest.approx(28.4)
    assert [round(d, 6) for d in s.finish_ds] == [28.2, 28.0]
    assert ps.summary_line(s) == "T1 rough to Ø28.4 → T2 finish to Ø28 in 2 cuts"
    assert ps.finish_targets_text(s) == "Finish cuts to Ø28.2, Ø28"
    assert s.sequence == ["rough", "finish"] and s.tool_changes == 1 and s.runnable


def test_id_example_allowance_points_toward_material():
    job, op, _ = _journal("id", passes=2)
    s = ps.describe(job, op)
    assert s.rough_d == pytest.approx(21.7)
    assert [round(d, 6) for d in s.finish_ds] == [21.85, 22.0]
    assert "bore Ø20" in s.geometry


def test_one_pass_is_one_pass_and_inch_text():
    job, op, _ = _journal("od", passes=1)
    s = ps.describe(job, op, Units.INCH)
    assert s.finish_ds == [28.0]
    line = ps.summary_line(s, Units.INCH)
    assert line.startswith("T1 rough to Ø1.1181") and "in 1 cuts" not in line and "spring" not in line


def test_impossible_split_is_flagged_at_the_input():
    job, op, _ = _journal("od", passes=3)
    op.params["finish"]["final_x"] = 0.5                  # larger than the 0.2 radial stock
    s = ps.describe(job, op)
    assert any("larger than the stock" in p for p in s.problems) and s.finish_ds == []


def test_stage_toggles_keep_settings_and_both_off_is_not_runnable():
    job, op, _ = _journal("od", passes=2, finish_tool=2)
    op.params["finish"]["feed"] = 0.05
    ps.set_stage(op, "finish", False)
    assert op.params["finish"]["passes"] == 2 and op.params["finish"]["feed"] == 0.05     # kept
    assert op.params["leave_radial"] == 0.2                                                 # Q4: kept
    s = ps.describe(job, op)
    assert any(n.startswith("Rough only") for n in s.notes)
    assert ps.tree_detail(job, op) == "OD Profile · rough only · T1"
    ps.set_stage(op, "rough", False)
    s = ps.describe(job, op)
    assert not s.runnable and "nothing" in ps.summary_line(s)
    ps.set_stage(op, "finish", True)
    assert job.tool(op.tool_id).number == 2               # op.tool_id follows the first enabled stage
    assert ps.tree_detail(job, op) == "OD Profile · finish only · T2"


def test_zero_x_and_z_is_explicit():
    job, op, _ = _journal()
    ps.set_stage(op, "finish", False)
    prm = zero_allowances(op)
    assert prm["leave_radial"] == 0 and prm["leave_axial"] == 0
    assert op.params["leave_radial"] == 0.2               # nothing applied implicitly


def test_missing_stage_tool_needs_a_tool():
    from convlathe.gui import quick
    job = Job()
    job.features.append(Feature("f", "span", side="od", params={"d": 20.0, "z_front": 0.0, "z_back": -10.0}))
    op = add_profile(job, "f", "od", rough_tool=None)
    assert quick.needs_tool(job, op)
    assert any("no tool" in p for p in ps.describe(job, op).problems)


def test_menu_offers_od_and_id_profile_only_for_turning():
    from convlathe.gui import quick
    fams = dict(quick.family_presets({"rough_turn", "finish", "face"}))
    assert [p.label for p, _ in fams["OD turning"]] == ["OD Profile"]
    assert [p.label for p, _ in fams["ID turning"]] == ["ID Profile"]
    assert all(ok for p, ok in fams["OD turning"])
    job = Job()
    t = ensure_tool(job, 4, "bore")
    job.features.append(Feature("f", "span", side="id", params={"d": 20.0, "z_front": 0.0, "z_back": -10.0}))
    op = quick.new_operation(job, "id_profile", ["f"])
    assert op.type == "profile" and op.params["side"] == "id" and op.feature_ids == ["f"]
    assert op.params["rough"]["tool_id"] == op.params["finish"]["tool_id"] == t.id
    assert quick.op_label(op) == "ID Profile"
    assert quick.op_label(quick.new_operation(job, "od_rough")) == "Rough OD"     # saved presets still label


# ---- Qt inspector --------------------------------------------------------------------------

pytest.importorskip("PyQt5")
from PyQt5.QtCore import QSettings  # noqa: E402
from PyQt5.QtWidgets import QApplication, QCheckBox, QComboBox, QLabel, QPushButton, QToolButton  # noqa: E402

_APP = QApplication.instance() or QApplication([])


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    w.resize(1366, 900)
    w.show()
    yield w
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.quick.clear_draft()              # R1: closing with a Quick Turning draft asks first
    w.close()


def _load(w, side="od", passes=2):
    job, op, _ = _journal(side, passes=passes, finish_tool=2)
    w.doc.new(job)
    _APP.processEvents()
    return w.doc.job.operations[0].id


def _body(w, oid):
    w.select("op", oid)
    _APP.processEvents()
    return w.form.widget()


def _find(body, cls, name):
    return body.findChild(cls, name)


def test_inspector_shows_sections_tools_and_summary(window):
    oid = _load(window)
    body = _body(window, oid)
    assert _find(body, QCheckBox, "profile_rough_on").isChecked()
    assert _find(body, QCheckBox, "profile_finish_on").isChecked()
    assert _find(body, QComboBox, "profile_rough_tool").currentText().startswith("T1")
    assert _find(body, QComboBox, "profile_finish_tool").currentText().startswith("T2")
    assert _find(body, QLabel, "profile_summary_line").text() == "T1 rough to Ø28.4 → T2 finish to Ø28 in 2 cuts"
    assert "Ø28.2, Ø28" in _find(body, QLabel, "profile_summary_detail").text()
    assert _find(body, QPushButton, "profile_zero_xz") is None
    assert window.form.viewport().width() >= body.minimumSizeHint().width()     # no sideways scroll at 1366


def test_finish_off_keeps_settings_and_offers_zero_x_and_z(window):
    oid = _load(window)
    body = _body(window, oid)
    _find(body, QCheckBox, "profile_finish_on").setChecked(False)
    _APP.processEvents()
    op = window.doc.job.operation(oid)
    assert not op.params["finish"]["enabled"] and op.params["finish"]["passes"] == 2
    body = window.form.widget()
    assert _find(body, QCheckBox, "profile_finish_on") is not None          # header stays visible
    zero = _find(body, QPushButton, "profile_zero_xz")
    assert zero is not None
    zero.click()
    _APP.processEvents()
    op = window.doc.job.operation(oid)
    assert op.params["leave_radial"] == 0 and op.params["leave_axial"] == 0
    window.doc.undo()                                                     # one undo restores both
    op = window.doc.job.operation(oid)
    assert op.params["leave_radial"] == 0.2 and op.params["leave_axial"] == 0.1
    assert not op.params["finish"]["enabled"]


def test_both_off_offers_disable_toolpath(window):
    oid = _load(window)
    body = _body(window, oid)
    _find(body, QCheckBox, "profile_rough_on").setChecked(False)
    _APP.processEvents()
    _find(window.form.widget(), QCheckBox, "profile_finish_on").setChecked(False)
    _APP.processEvents()
    body = window.form.widget()
    assert "⚠" in _find(body, QLabel, "profile_problems").text()
    b = _find(body, QPushButton, "profile_disable")
    b.click()
    _APP.processEvents()
    assert not window.doc.job.operation(oid).enabled


def test_fold_keeps_checkbox_and_survives_rebuild(window):
    oid = _load(window)
    body = _body(window, oid)
    sec = _find(body, QToolButton, "profile_rough_fold")
    sec.click()
    _APP.processEvents()
    assert _find(body, QComboBox, "profile_rough_tool").isVisible()
    window.form.refresh()
    _APP.processEvents()
    body = window.form.widget()
    from convlathe.gui.forms import ParamForm
    fields = body.findChild(ParamForm, "profile_rough_fields")
    assert fields is not None and not fields.isVisible()
    assert _find(body, QCheckBox, "profile_rough_on").isVisible()


def test_face_options_follow_active_stages(window):
    oid = _load(window)
    body = _body(window, oid)
    assert _find(body, QCheckBox, "profile_face_first") is None
    _find(body, QCheckBox, "profile_face_on").setChecked(True)
    _APP.processEvents()
    body = window.form.widget()
    early = _find(body, QCheckBox, "profile_face_first")
    assert early is not None and not early.isChecked()
    assert "rough face" in _find(body, QLabel, "profile_summary_detail").text()
    _find(body, QCheckBox, "profile_finish_on").setChecked(False)
    _APP.processEvents()
    assert _find(window.form.widget(), QCheckBox, "profile_face_first") is None


# ---- Quick Turning ---------------------------------------------------------------------------

def test_journal_preview_consequence_line():
    from convlathe.gui import quick
    job = Job()
    pv = quick.journal_preview(job, 28.0, 0.0, -22.0, 32.0, "od")
    assert pv["text"] == "Rough + finish · T1 both · local stock · along Z" and not pv["problem"]
    assert pv["assumed"] and "assumed OD turning tool template" in pv["assumed"][0]
    ensure_tool(job, 1, "turn_od")
    pv = quick.journal_preview(job, 28.0, -22.0, 0.0, None, "od", "both", None, 2, "x")
    assert pv["text"] == "Rough + finish · T1 → T2 · stock from setup · along X"
    assert pv["swapped"] and (pv["front"], pv["back"]) == (0.0, -22.0)
    assert len(pv["assumed"]) == 1 and pv["assumed"][0].startswith("T2")
    pv = quick.journal_preview(job, 22.0, 0.0, -20.0, 24.0, "id", "finish")
    assert pv["text"].startswith("Finish only · T2 · existing bore") and "along" not in pv["text"]
    assert "smaller than the finished bore" in pv["problem"]


def _type(w, text):
    from PyQt5.QtTest import QTest
    w.setFocus()
    w.clear()
    QTest.keyClicks(w, text)


def _ret(w, ctrl=False):
    from PyQt5.QtTest import QTest
    QTest.keyClick(w, Qt.Key_Return, Qt.ControlModifier if ctrl else Qt.NoModifier)
    _APP.processEvents()


from PyQt5.QtCore import Qt  # noqa: E402


def test_quick_turning_keyboard_flow_makes_one_profile(window):
    w = window
    w._empty_action("quick")
    _APP.processEvents()
    q = w.quick
    assert w.quick_box.is_open() and q.d.hasFocus()
    _type(q.d, "28")
    _ret(q.d)                                       # incomplete: Return advances
    assert q.zf.hasFocus() and not w.doc.job.operations
    _type(q.zf, "-22")
    _type(q.zb, "0")                                # typed back to front
    assert q.swap_row.isVisibleTo(q) and "front Z0" in q.swap_note.text()
    _type(q.stock, "32")
    assert q.preview.text() == "Rough + finish · T1 both · local stock · along Z"
    assert q.assumed.isVisibleTo(q)                 # T1 does not exist yet
    n = len(w.doc.svc._undo)
    _ret(q.stock)
    ops = w.doc.job.operations
    assert [o.type for o in ops] == ["profile"] and len(w.doc.svc._undo) == n + 1
    f = w.doc.job.feature(ops[0].feature_ids[0])
    assert (f.params["z_front"], f.params["z_back"]) == (0.0, -22.0)
    assert (q.zf.text(), q.zb.text()) == ("0", "-22")        # the fields agree with what was made
    assert w.sel == ("op", ops[0].id) and w.quick_box.is_open() and q.after.isVisibleTo(q)
    _ret(q.d)                                       # a second Return adds nothing
    assert len(w.doc.job.operations) == 1 and "just added" in q.msg.text()
    w.doc.undo()                                    # one undo removes op, feature, stock and tool
    assert not w.doc.job.operations and not w.doc.job.features and not w.doc.job.setup.stock
    assert not w.doc.job.tools


def test_quick_turning_repeat_is_explicit_and_ctrl_enter(window):
    w = window
    q = w.quick
    w._empty_action("quick")
    _type(q.d, "28")
    _type(q.zf, "0")
    _type(q.zb, "-10")
    _ret(q.d, ctrl=True)                            # Ctrl+Enter from any field
    assert len(w.doc.job.operations) == 1
    q.btn.click()                                   # same values: warn first
    assert len(w.doc.job.operations) == 1
    q.btn.click()                                   # pressed again: explicit duplicate
    assert len(w.doc.job.operations) == 2


def test_add_next_diameter_and_edit_stage(window):
    w = window
    q = w.quick
    w._empty_action("quick")
    _type(q.d, "28")
    _type(q.zf, "0")
    _type(q.zb, "-22")
    _ret(q.zb)
    q.next_btn.click()
    _APP.processEvents()
    assert q.zf.text() == "-22" and q.d.text() == "" and q.zb.text() == "" and q.d.hasFocus()
    _type(q.d, "34")
    _type(q.zb, "-40")
    _ret(q.zb)
    ops = w.doc.job.operations
    assert len(ops) == 2
    f2 = w.doc.job.feature(ops[1].feature_ids[0])
    assert (f2.params["d"], f2.params["z_front"], f2.params["z_back"]) == (34.0, -22.0, -40.0)
    q.edit_finish_btn.click()
    _APP.processEvents()
    from convlathe.gui.forms import ParamForm
    body = w.form.widget()
    assert w.sel == ("op", ops[1].id) and not w.quick_box.is_open()
    assert body.findChild(ParamForm, "profile_finish_fields").isVisibleTo(body)
    assert not body.findChild(ParamForm, "profile_rough_fields").isVisibleTo(body)


def test_quick_turning_id_and_options(window):
    w = window
    q = w.quick
    q.set_side("id")
    assert q.labels[3].text().startswith("Existing bore Ø") and q.btn.text() == "Add ID Profile"
    q.stages.setCurrentIndex(q.stages.findData("rough"))
    q.rough_t.setText("5")
    op_id = w.quick_turn(22.0, 0.0, -20.0, 20.0, "id")
    op = w.doc.job.operation(op_id)
    assert op.params["side"] == "id" and not op.params["finish"]["enabled"]
    assert w.doc.job.tool(op.params["rough"]["tool_id"]).number == 5
    assert w.doc.job.tool(op.params["rough"]["tool_id"]).kind == "bore"
    assert w.doc.job.setup.stock[0]["kind"] == "id" and w.doc.job.setup.stock[0]["d"] == 20.0
