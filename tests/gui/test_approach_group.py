"""R3: Advanced options -> Approach on an operation form."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")
_APP = None


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from PyQt5.QtCore import QSettings
    from PyQt5.QtWidgets import QApplication
    global _APP
    _APP = QApplication.instance() or QApplication([])   # keep a reference: Qt aborts without one
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    yield w
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.close()


def _field(w, key):
    from PyQt5.QtWidgets import QLineEdit
    return w.form.widget().findChild(QLineEdit, "f:" + key)


def _type(w, key, txt):
    f = _field(w, key)
    f.setText(txt)
    f.textEdited.emit(txt)
    f.parent()._flush()
    f.editingFinished.emit()


def test_approach_group_overrides_and_reset(window):
    from PyQt5.QtWidgets import QPushButton
    from convlathe.units import Units
    w = window
    w.quick_turn(28.0, 0.0, -40.0, 32.0, "od")
    op = next(o for o in w.doc.job.operations if o.type == "profile")    # R6: Quick Turning makes a profile
    w.form.set_units(Units.INCH)
    w.select("op", op.id, from_view=True)
    toggle = w.form.widget().findChild(QPushButton, "approach_toggle")
    assert toggle is not None and "machine defaults" in toggle.text()
    assert not _field(w, "feed_approach_mm").isVisible()            # collapsed
    assert "0.025" in _field(w, "feed_approach_mm").placeholderText()
    _type(w, "x_position_mm", "0.06")                                 # radial: not halved
    assert w.doc.job.operation(op.id).params["approach"]["x_position_mm"] == pytest.approx(0.06 * 25.4)
    _type(w, "feed_approach_mm", "0.0099")                            # below .010": rejected, not stored
    assert "feed_approach_mm" not in w.doc.job.operation(op.id).params["approach"]
    _type(w, "feed_approach_mm", "0.010")
    assert w.doc.job.operation(op.id).params["approach"]["feed_approach_mm"] == pytest.approx(0.254)
    w.form.widget().findChild(QPushButton, "approach_reset").click()
    assert "approach" not in w.doc.job.operation(op.id).params


def test_no_approach_group_for_threads_and_drills(window):
    from PyQt5.QtWidgets import QPushButton
    from convlathe.gui import quick
    w = window
    op = quick.new_operation(w.doc.job, "drill")
    w.doc.edit("add", lambda j: None)
    w.select("op", op.id, from_view=True)
    assert w.form.widget().findChild(QPushButton, "approach_toggle") is None
