"""Toolpath debug layers (Ctrl+F12; F12 is now the mill-style element codes): toggles, paints every layer, never changes the plan."""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from convlathe.model import io
from convlathe.plan.moves import Move, MoveKind

EX = Path(__file__).resolve().parents[2] / "examples"


def test_nose_and_tip_follow_q():
    pytest.importorskip("PyQt5")
    from convlathe.gui.debug_overlay import nose_and_tip
    tool = SimpleNamespace(nose_radius=0.4, tip_dir=lambda: (-1.0, -1.0))   # Q2
    nose, tip, vec, nr = nose_and_tip(Move(MoveKind.FEED, (-10.0, 12.0)), tool)
    assert nose == (-10.0, 12.0) and tip == pytest.approx((-10.4, 11.6)) and nr == 0.4
    m = Move(MoveKind.THREAD, (-10.0, 12.0), ref="tip")
    nose, tip, _, _ = nose_and_tip(m, tool)
    assert tip == (-10.0, 12.0) and nose == pytest.approx((-9.6, 12.4))


def test_f12_overlay_paints(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PyQt5")
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from PyQt5.QtCore import QSettings
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    w.resize(1200, 800)
    w.show()
    assert w.open_path(str(EX / "journal-metric.json"))
    res = w.generate(want_post=False)
    before = [(m.kind, m.end) for m in res.plan.moves]
    assert w.debug_action.shortcut().toString() == "Ctrl+F12"
    w.debug_action.setChecked(True)
    assert w.view.debug
    w.view.overlay.cursor = (-5.0, 10.0)
    w.view.viewport().grab()                       # full paint, zoomed out
    w.view.scale(40, 40)                           # zoomed in: cells and nose circles
    w.view.viewport().grab()
    app.processEvents()
    assert w.view.overlay.contact_error == ""
    assert [(m.kind, m.end) for m in res.plan.moves] == before
    w.debug_action.setChecked(False)
    assert not w.view.debug
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.close()
