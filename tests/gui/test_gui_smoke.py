"""Offscreen smoke tests for the desktop workspace (W4). Kept light on purpose."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")

from convlathe.gui import quick  # noqa: E402
from convlathe.model.document import Job  # noqa: E402


def test_quick_entry_checks_and_tool_reuse():
    assert quick.check_journal(28.0, 0.0, -40.0, 26.0, "od")      # stock below journal
    assert not quick.check_journal(28.0, 0.0, -40.0, 32.0, "od")
    job = Job()
    assert quick.turning_tool_number(job) == 1
    op = quick.new_operation(job, "event")
    assert op.params["event"] == "stop"


@pytest.fixture
def window(tmp_path):
    from PyQt5.QtCore import QSettings
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    yield w
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.close()


def test_window_edit_undo_save_open(window, tmp_path):
    w = window
    w.quick_turn(28.0, 0.0, -40.0, 32.0, "od")
    assert len(w.doc.job.operations) == 2 and w.doc.dirty
    w.generate(want_post=True)          # must not raise whatever services exist
    w.doc.undo()
    assert not w.doc.job.operations
    w.doc.redo()
    p = tmp_path / "job.json"
    w.doc.save(p)
    assert not w.doc.dirty
    assert w.open_path(p) and len(w.doc.job.operations) == 2
    for kind, ident in (("op", w.doc.job.operations[0].id), ("tool", w.doc.job.tools[0].id),
                        ("feature", w.doc.job.features[0].id), ("job", None)):
        w.select(kind, ident, from_view=True)


def test_form_edit_converts_display_units(window):
    from convlathe.units import Units
    w = window
    w.quick_turn(28.0, 0.0, -40.0, None, "od")
    op = w.doc.job.operations[0]
    w.set_units(Units.INCH)
    w.select("op", op.id, from_view=True)
    from PyQt5.QtWidgets import QLineEdit
    field = w.form.widget().findChild(QLineEdit, "f:doc")
    field.setText("0.05")                 # inches of radial depth
    field.editingFinished.emit()
    assert abs(w.doc.job.operation(op.id).params["doc"] - 1.27) < 1e-9
