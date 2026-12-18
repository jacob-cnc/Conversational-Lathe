"""Rev 5.2 R9: thread form (search, resolved values, approach fix) and the
Target / Stock at cursor / Overlay thread display (offscreen)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")

from convlathe.model import io  # noqa: E402


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from PyQt5.QtCore import QSettings
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    w.resize(1600, 1000)
    yield w
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.close()
    app.processEvents()


def _feature_page(w):
    feat = next(f for f in w.doc.job.features if f.kind == "thread")
    w.select("feature", feat.id, from_view=True)
    return feat, w.form.widget()


def _value(body, key):
    from PyQt5.QtWidgets import QLabel
    return body.findChild(QLabel, "thread_v_" + key).text()


def test_search_applies_designation_only(window):
    from PyQt5.QtWidgets import QLabel, QLineEdit, QListWidget
    from convlathe.units import Units
    w = window
    w.open_templates(("thread", "un/1-2-13-unc-3a"))
    w.set_units(Units.MM)
    tools = [t.to_dict() for t in w.doc.job.tools]
    ops = [o.to_dict() for o in w.doc.job.operations]
    blank = w.doc.job.setup.to_dict() if hasattr(w.doc.job.setup, "to_dict") else None
    feat, body = _feature_page(w)
    search = body.findChild(QLineEdit, "thread_search")
    results = body.findChild(QListWidget, "thread_results")
    assert search.text() == "1/2-13 UNC" and results.isHidden()
    search.setText("m12x1.25")
    search.textEdited.emit("m12x1.25")
    assert not results.isHidden() and "M12x1.25" in results.item(0).text()
    assert "provisional" in results.item(0).text()
    n_undo = len(w.doc.svc._undo)
    search.returnPressed.emit()
    p = w.doc.job.feature(feat.id).params
    assert p["designation"] == "M12x1.25" and p["pitch"] == pytest.approx(1.25)
    assert len(w.doc.svc._undo) == n_undo + 1          # one undo step
    assert [t.to_dict() for t in w.doc.job.tools] == tools
    assert [o.to_dict() for o in w.doc.job.operations] == ops
    if blank is not None:
        assert w.doc.job.setup.to_dict() == blank
    body = w.form.widget()
    src = body.findChild(QLabel, "thread_source").text()
    assert "M12x1.25" in src and "PROVISIONAL" in src      # still shown after selection
    assert "TPI" not in _value(body, "pitch") and _value(body, "pitch").endswith("60°")
    w.doc.undo()
    assert w.doc.job.feature(feat.id).params["designation"] == "1/2-13 UNC"


def test_resolved_values_and_custom_toggle(window):
    from PyQt5.QtWidgets import QLineEdit, QPushButton
    from convlathe.units import Units
    w = window
    w.open_templates(("thread", "acme/3-4-6-acme-3g"))
    w.set_units(Units.INCH)
    w.generate(want_post=False)
    feat, body = _feature_page(w)
    assert _value(body, "pitch") == "6 TPI · Acme 29°"
    assert _value(body, "relief") == "linked"
    assert _value(body, "tip").startswith("T3 flat")
    assert _value(body, "phase") == "single start"
    assert "(End Z)" not in _value(body, "last_full")          # from the plan
    assert body.findChild(QLineEdit, "f:z_front") is not None
    assert body.findChild(QLineEdit, "f:approach").placeholderText().startswith("auto")
    assert body.findChild(QPushButton, "thread_approach_fix").isHidden()
    body.findChild(QPushButton, "thread_custom_toggle").click()
    p = w.doc.job.feature(feat.id).params
    assert p["custom"]
    body = w.form.widget()
    assert body.findChild(QLineEdit, "f:pitch") is not None      # custom dims on the first screen
    body.findChild(QPushButton, "thread_custom_toggle").click()
    assert not w.doc.job.feature(feat.id).params.get("custom")


def test_two_start_phase_and_approach_fix(window):
    from PyQt5.QtWidgets import QPushButton
    w = window
    job = io.load("examples/two-start.json")
    op = next(o for o in job.operations if o.type == "thread")
    op.params.update(native=False, approach=0.75, infeed_angle=29.5, rpm=60)
    w.doc.new(job)
    w.generate(want_post=False)
    # the thread operation's page shows the same check for its own approach
    w.select("op", op.id, from_view=True)
    body = w.form.widget()
    assert not body.findChild(QPushButton, "thread_approach_fix").isHidden()
    feat, body = _feature_page(w)
    assert _value(body, "phase").startswith("0° · 180° at Z")
    assert "2 starts" in _value(body, "lead")
    fix = body.findChild(QPushButton, "thread_approach_fix")
    assert not fix.isHidden() and fix.text().startswith("Use")
    fix.click()
    a = w.doc.job.operations[0].params["approach"]
    assert a > 0.75
    w.generate(want_post=False)
    body = w.form.widget()
    assert body.findChild(QPushButton, "thread_approach_fix").isHidden()
    assert not [f for f in w.result.findings if f.code == "SYNC_DISPLACEMENT_IN_WORK"]


def test_add_thread_operation_from_the_form(window):
    from PyQt5.QtWidgets import QPushButton
    w = window
    job = io.load("examples/two-start.json")
    job.operations = []
    w.doc.new(job)
    feat, body = _feature_page(w)
    body.findChild(QPushButton, "thread_add_op").click()
    ops = [o for o in w.doc.job.operations if o.type == "thread"]
    assert len(ops) == 1 and ops[0].feature_ids == [feat.id]


def test_thread_display_modes(window):
    from convlathe.gui.thread_layer import STOCK_NOTE
    w = window
    w.open_templates(("thread", "acme/3-4-6-acme-3g"))
    w.generate(want_post=False)
    v = w.view
    layer = v.threads
    assert layer.mode == "target" and not v.thread_chip.isHidden()
    assert layer.labels and layer.labels[0].startswith("Target")
    assert not layer.hatch_mask(False).isEmpty()
    w.thread_mode_actions["stock"].trigger()
    assert layer.mode == "stock"
    assert not layer.hatch_mask(False).isEmpty()      # R9-Q5: no dominant hatch over the band
    assert layer.labels[0].startswith(STOCK_NOTE)
    assert not [it for it in layer.items if (it.data(0) or (None,))[0] == "feature"]
    v.set_thread_mode("overlay")
    assert w.thread_mode_actions["overlay"].isChecked()
    assert layer.labels[0].startswith("Target outline") and "planar sweep" in layer.labels[0]
    assert any((it.data(0) or (None,))[0] == "feature" for it in layer.items)
    assert w.settings.value("thread_display") == "overlay"
    v.set_layer("threads", False)
    assert v.thread_chip.isHidden()


def test_thread_label_keeps_missing_tool_note(window):
    w = window
    w.open_templates(("thread", "acme/3-4-6-acme-3g"))
    next(o for o in w.doc.job.operations if o.type == "thread").tool_id = None
    w.doc.edit("touch", lambda j: None)
    w.generate(want_post=False)
    w.view.resetTransform()
    w.view.scale(0.2, 0.2)                     # far out: teeth blended, label stays
    w.view.threads.check_lod()
    w.view.threads.clear()
    w.view.threads.draw()
    assert any("no threading tool" in t for t in w.view.threads.labels)
