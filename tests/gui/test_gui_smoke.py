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
    assert op.params["event"] == {"type": "stop"}


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))   # recovery drafts stay in tmp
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
    assert [o.type for o in w.doc.job.operations] == ["profile"] and w.doc.dirty   # rev 5 §3 A: one toolpath
    w.generate(want_post=True)          # must not raise whatever services exist
    w.doc.undo()
    assert not w.doc.job.operations
    w.doc.redo()
    p = tmp_path / "job.json"
    w.doc.save(p)
    assert not w.doc.dirty
    assert w.open_path(p) and len(w.doc.job.operations) == 1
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
    field.setText("0.05")                 # inches of DOC as ΔØ (UX9) = 0.025 in radial
    field.editingFinished.emit()
    assert abs(w.doc.job.operation(op.id).params["rough"]["doc"] - 0.635) < 1e-9


def test_generate_posts_and_syncs_lines(window):
    from pathlib import Path
    from PyQt5.QtGui import QTextCursor
    w = window
    assert w.open_path(Path(__file__).resolve().parents[2] / "examples" / "npt-half-inch.json")
    res = w.generate(want_post=True)
    if res.post is None:
        pytest.skip("post not available: " + "; ".join(res.errors))
    line = sorted(int(k) for k in res.post.line_map)[len(res.post.line_map) // 2]
    w.ngc.text.setTextCursor(QTextCursor(w.ngc.text.document().findBlockByNumber(line - 1)))
    mid = w._seq.spans[w.slider.value()].parent_id
    assert mid in res.post.line_map[line]


def test_templates_picker_lists_examples_and_thread_templates(window):
    from convlathe.gui.templates_dialog import TemplatesDialog
    dlg = TemplatesDialog(window._templates_dir(), window)
    assert dlg.select("thread", "un/1-4-20-unc-3a") and dlg.choice() == ("thread", "un/1-4-20-unc-3a")
    examples = sorted(window._templates_dir().glob("*.json"))
    assert dlg.select("example", str(examples[0]))
    window.open_templates(("thread", "un/1-4-20-unc-3a"))
    job = window.doc.job
    assert job.metadata["template"]["designation"] == "1/4-20 UNC"
    assert [o.type for o in job.operations] == ["face", "rough_turn", "finish", "groove", "thread"]
    window.doc.svc._saved_digest = window.doc.svc._digest()
    window.open_templates(("example", str(examples[0])))
    assert "template" not in window.doc.job.metadata


def test_thread_pitch_edit_offers_custom_or_standard(window):
    """Codex T7 follow-up: editing pitch away from the designation shows the
    conflict bar; "Restore standard" and "Use custom thread" resolve it."""
    from PyQt5.QtWidgets import QLineEdit, QPushButton, QWidget
    from convlathe.units import Units
    w = window
    w.open_templates(("thread", "acme/3-4-6-acme-3g"))
    w.set_units(Units.MM)
    feat = next(f for f in w.doc.job.features if f.kind == "thread")
    w.select("feature", feat.id, from_view=True)
    bar = w.form.widget().findChild(QWidget, "thread_conflict")
    assert bar is not None and bar.isHidden()
    field = w.form.widget().findChild(QLineEdit, "f:pitch")
    field.setText("3.5")
    field.editingFinished.emit()
    assert w.doc.job.feature(feat.id).params["pitch"] == 3.5
    bar = w.form.widget().findChild(QWidget, "thread_conflict")
    assert not bar.isHidden()
    w.form.widget().findChild(QPushButton, "thread_restore_standard").click()
    assert w.doc.job.feature(feat.id).params["pitch"] == pytest.approx(25.4 / 6)
    w.select("feature", feat.id, from_view=True)
    field = w.form.widget().findChild(QLineEdit, "f:pitch")
    field.setText("3.5")
    field.editingFinished.emit()
    edited = w.doc.job.feature(feat.id).params["pitch"]
    assert edited != pytest.approx(25.4 / 6)
    w.form.widget().findChild(QPushButton, "thread_use_custom").click()
    p = w.doc.job.feature(feat.id).params
    assert p["custom"] and p["pitch"] == edited and "thread_class" not in p
    assert w.form.widget().findChild(QWidget, "thread_conflict").isHidden()
