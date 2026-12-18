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
