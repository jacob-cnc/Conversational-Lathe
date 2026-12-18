"""Rev 5 R4: typed event forms, Custom G-code editor, Quick Moves table.
Offscreen, light."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")

from PyQt5.QtCore import QSettings  # noqa: E402
from PyQt5.QtWidgets import QApplication, QComboBox, QLabel, QPlainTextEdit  # noqa: E402

from convlathe.gui import quick  # noqa: E402
from convlathe.model.document import Job, Operation, ProjectTool  # noqa: E402
from convlathe.units import Units  # noqa: E402

_APP = QApplication.instance() or QApplication([])


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    yield w
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.close()


def test_presets_write_typed_records_and_share_manual_menu():
    job = Job(units=Units.INCH)
    fams = dict(quick.family_presets())
    assert "Events" not in fams
    labels = [p.label for p, _ in fams["Manual"]]
    assert labels[:2] == ["Quick moves", "Stop (M0)"] and "Custom G-code" in labels
    stop = quick.new_operation(job, "event_stop")
    assert stop.params == {"event": {"type": "stop"}}
    custom = quick.new_operation(job, "event_custom")
    assert custom.params["event"] == {"type": "custom", "text": "", "units": "in"}
    again = quick.new_operation(job, "event_custom")
    assert again.params["event"] is not custom.params["event"]     # no shared preset dict
    assert quick.op_label(stop) == "Stop (M0)"


def test_inherited_tool_in_tree_summary():
    job = Job()
    job.tools = [ProjectTool("t1", 1)]
    job.operations = [Operation("a", "face", tool_id="t1"),
                      Operation("q", "quick_moves", params={"moves": [{"kind": "feed", "z": 1}]})]
    assert quick.manual_summary(job, job.operations[1]) == "1 move · inherits T1"
    assert not quick.needs_tool(job, job.operations[1])
    job.operations = job.operations[1:]
    assert quick.needs_tool(job, job.operations[0])


def _select_op(w, op_id):
    w.select("op", op_id)
    _APP.processEvents()
    return w.form.widget()


def test_event_form_changes_type_and_fixes_legacy(window):
    w = window
    w.doc.edit("add", lambda j: j.operations.append(
        Operation("ev", "event", params={"event": "stop", "text": "check"})))
    body = _select_op(w, "ev")
    combo = body.findChild(QComboBox, "event_type")
    assert combo.currentData() == "stop"
    combo.setCurrentIndex(combo.findData("inspection"))
    combo.activated.emit(combo.currentIndex())
    _APP.processEvents()
    op = w.doc.job.operation("ev")
    assert op.params == {"event": {"type": "inspection", "text": "check", "spindle_stop": True}}
    w.doc.undo()
    assert w.doc.job.operation("ev").params == {"event": "stop", "text": "check"}


def test_custom_editor_review_and_flags(window):
    w = window
    w.doc.edit("units", lambda j: setattr(j, "units", Units.MM))
    w.doc.edit("add", lambda j: j.operations.append(Operation(
        "cb", "event", params={"event": {"type": "custom", "text": "G1 X1.0 F0.004\nG0 X#1", "units": "in"}})))
    body = _select_op(w, "cb")
    assert "Written in IN" in body.findChild(QLabel, "custom_units").text()
    review = body.findChild(QPlainTextEdit, "custom_review")
    assert review.toPlainText().splitlines()[0] == "G1 X25.4 F0.1016"
    flags = body.findChild(QLabel, "custom_flags").text()
    assert "Line 2: X#1" in flags
    ed = body.findChild(QPlainTextEdit, "custom_text")
    assert any(s.format.fontUnderline() for s in ed.extraSelections())
    ed.setPlainText("G1 X2.0 F0.004")
    ed.parent()._commit()
    assert w.doc.job.operation("cb").params["event"]["text"] == "G1 X2.0 F0.004"
    assert w.doc.job.operation("cb").params["event"]["units"] == "in"
    # explicit rewrite to mm: one edit, text converted, tag changed
    ed.parent()._tag(Units.MM, rewrite=True)
    ev = w.doc.job.operation("cb").params["event"]
    assert ev == {"type": "custom", "text": "G1 X50.8 F0.1016", "units": "mm"}


def test_move_table_parse_inherit_and_paste(window):
    w = window
    w.doc.edit("units", lambda j: setattr(j, "units", Units.MM))
    w.doc.edit("add", lambda j: j.operations.append(Operation(
        "qm", "quick_moves", params={"from": {"z": 5.0, "d": 38.0}, "feed": 0.15, "moves": []})))
    body = _select_op(w, "qm")
    from convlathe.gui.manual_forms import INHERIT_ROLE, MoveTable
    t = body.findChild(MoveTable, "qm_table")
    n_undo = len(w.doc.svc._undo)
    t.paste_text("0\tA\t2\t36\n1\tI\t-12\n4\t\t\t\t\t0.5\n2\tA\t-14\t44\t\tR3", row=0, col=0)
    moves = w.doc.job.operation("qm").params["moves"]
    assert moves == [{"kind": "rapid", "z": 2.0, "d": 36.0}, {"kind": "feed", "dz": -12.0},
                     {"kind": "dwell", "seconds": 0.5},
                     {"kind": "arc_cw", "z": -14.0, "d": 44.0, "radius": 3.0}]
    assert len(w.doc.svc._undo) == n_undo + 1            # paste = one undo step
    # inherited X on the incremental row, shown faint, typed cells not
    assert t.table.item(1, 3).data(INHERIT_ROLE) == "36"
    assert t.table.item(1, 2).data(INHERIT_ROLE) == ""
    assert t.table.item(1, 4).data(INHERIT_ROLE) == "0.15"
    assert "Z2 Ø36 → Z-10 Ø36" in t.describe_row(1)
    # a bad cell stays local and is flagged
    t.table.item(1, 5).setText("R2")
    t.commit()
    assert w.doc.job.operation("qm").params["moves"][1] == {"kind": "feed", "dz": -12.0}
    assert "incomplete" in t.status.text()


def test_move_table_round_trips_inch_display():
    from convlathe.gui.manual_forms import MoveTable
    t = MoveTable()
    rows = [{"kind": "feed", "z": -25.4, "dd": 2.54, "feed": 0.254},
            {"kind": "arc_ccw", "dz": -2.54, "d": 50.8, "radius": 1.27, "large": True}]
    t.set(rows, Units.INCH)
    assert t._texts(0) == ["Feed", "Z abs · X inc", "-1", "0.1", "0.01", ""]
    assert t._texts(1)[5] == "R0.05L"
    t.commit()
    vals, bad, _, _ = t._parse()
    assert not bad
    for a, b in zip(vals, rows):
        assert a.keys() == b.keys() and all(abs(a[k] - b[k]) < 1e-9 for k in a if k not in ("kind", "large"))


def test_playback_marks_manual_events_and_unmodelled_custom(window):
    w = window
    def add(j):
        j.setup.start_pose = {"z": 5.0, "d": 38.0}
        j.tools = [ProjectTool("t1", 1, nose_radius=0.4, orientation=2, insert="CNMG")]
        j.operations = [
            Operation("q", "quick_moves", tool_id="t1",
                      params={"feed": 0.1, "moves": [{"kind": "rapid", "z": 2, "d": 36}]}),
            Operation("s", "event", params={"event": {"type": "stop", "text": "check"}}),
            Operation("c", "event", params={"event": {"type": "custom", "text": "G0 X40", "units": "mm"}}),
            Operation("q2", "quick_moves", params={"moves": [{"kind": "feed", "z": -5, "d": 36}],
                                                   "from": {"z": 2, "d": 36}})]
    w.doc.edit("job", add)
    res = w.generate(want_post=False)
    assert res is not None and res.plan is not None
    w.view.set_data(w.doc.job, res.plan)
    w.view.rebuild()
    tags = [it.data(0) for it in w.view.scene().items() if it.data(0) and it.data(0)[0] == "event"]
    kinds = {d[1] for d in tags}
    assert {"stop", "custom"} <= kinds
    custom = next(it for it in w.view.scene().items() if (it.data(0) or ("",))[0] == "event"
                  and it.data(0)[1] == "custom")
    assert "not modelled" in custom.toolTip()
