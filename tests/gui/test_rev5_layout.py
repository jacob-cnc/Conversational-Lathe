"""Rev 5 R5: machine-PC space budget, transport, drawer, legend, tree and
findings reflow, type scale, step strip contract and the playback shank ghost."""

import json
import logging
import subprocess
import sys
from pathlib import Path

import pytest

EX = Path(__file__).resolve().parents[2] / "examples"


# ---- pure ----------------------------------------------------------------------
@pytest.mark.parametrize("w,tree,insp,drawer_open", [(1920, 280, 420, True), (1600, 250, 380, True),
                                                     (1366, 220, 340, False), (1280, 200, 320, False)])
def test_budget_matches_codex_table(w, tree, insp, drawer_open):
    from convlathe.gui.layout import SUMMARY_H, budget
    b = budget(w, 1040)
    assert (b.tree, b.inspector, b.drawer_open) == (tree, insp, drawer_open)
    assert b.centre == w - tree - insp - 12
    if not drawer_open:
        assert b.drawer == SUMMARY_H


def test_budget_narrow_and_short():
    from convlathe.gui.layout import CANVAS_MIN, budget
    b = budget(1024, 768)
    assert not b.tree_visible and 300 <= b.inspector <= 340 and b.centre >= CANVAS_MIN
    assert not budget(1920, 640).drawer_open          # short: drawer collapses before the canvas
    big = budget(1600, 900, text_ratio=1.1)
    assert big.tree > 250 and big.centre >= CANVAS_MIN


def test_tool_drawing_is_below_the_gui_and_qt_free():
    code = ("import sys; import convlathe.tools.drawing, convlathe.preview.tool_shape; "
            "print(any(m.startswith('PyQt5') or m.startswith('convlathe.gui') for m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=str(EX.parent), check=True)
    assert out.stdout.strip() == "False"


def test_shank_ghost_tapers_behind_the_insert():
    from convlathe.model.document import ProjectTool
    from convlathe.preview.tool_shape import resolve
    t = ProjectTool("t1", 1, kind="turn_od", nose_radius=0.8, insert="CNMG120408")
    sh, why = resolve(t)
    assert why == "" and len(sh.shank) == 4
    a, b, c, d = sh.shank
    import math
    seat_w = math.dist(a, b)
    far_w = math.dist(c, d)
    assert 0 < far_w < seat_w                       # tapering
    nose = sh.anchors["nose"]
    mid_seat = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    mid_far = ((c[0] + d[0]) / 2, (c[1] + d[1]) / 2)
    assert math.dist(nose, mid_far) > math.dist(nose, mid_seat)   # behind the seat, away from the cut
    drill = ProjectTool("d", 4, kind="drill", diameter=10, point_angle=118)
    assert resolve(drill)[0].shank == []            # solid tool: working end only


def test_internal_error_is_logged_and_named(monkeypatch, caplog):
    from convlathe.model.document import ProjectTool
    from convlathe.preview import tool_shape
    from convlathe.tools import drawing

    def boom(_tool):
        raise RuntimeError("bug")
    monkeypatch.setattr(drawing, "tool_geometry", boom)
    t = ProjectTool("tx", 9, kind="turn_od", nose_radius=0.123456, insert="CNMG120404")
    with caplog.at_level(logging.ERROR):
        sh, why = tool_shape.resolve(t)
    assert sh is None and "internal error" in why
    assert any("tool outline failed" in r.getMessage() for r in caplog.records)
    assert tool_shape.resolve(None) == (None, "no tool")


# ---- window ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def app():
    from PyQt5.QtWidgets import QApplication
    a = QApplication.instance() or QApplication([])
    yield a


@pytest.fixture
def window(app, tmp_path):
    from PyQt5.QtCore import QSettings
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    w.resize(1366, 760)
    w.show()
    app.processEvents()
    yield w, app
    w.doc.discard_recovery() if hasattr(w.doc, "discard_recovery") else None
    w.close()


def test_step_strip_never_creates_or_generates(window):
    w, app = window
    for key in ("setup", "part", "tools", "ops", "review"):
        w.go_step(key)
        app.processEvents()
    job = w.doc.job
    assert not job.features and not job.tools and not job.operations and job.revision == 0
    assert w.result is None or w.result.post is None
    assert w.last_step_menu is not None and w.last_step_menu.actions()   # creation choices offered
    assert w.open_path(str(EX / "journal-metric.json"))
    w.go_step("ops")
    assert w.sel == ("op", w.doc.job.operations[-1].id)               # the last item of the group
    w.go_step("tools")
    assert w.sel[0] == "tool"
    texts = [a.text() for a in w.steps.gen_more.menu().actions()]
    assert texts[0].startswith("Save job and write NGC") and texts[1] == "Export NGC as…"


def test_focus_preview_and_reset_layout(window):
    w, app = window
    before = (w.tree.isVisibleTo(w), w.inspector.isVisibleTo(w))
    w.focus_action.setChecked(True)
    assert not w.tree.isVisibleTo(w) and not w.inspector.isVisibleTo(w) and not w.drawer.is_open()
    w.focus_action.setChecked(False)
    assert (w.tree.isVisibleTo(w), w.inspector.isVisibleTo(w)) == before
    b = w.space_budget(1366, 760)
    w.reset_layout()
    assert w.drawer.is_open() == w.space_budget().drawer_open
    assert not b.drawer_open


def test_tree_hidden_below_1280_and_revealed_on_demand(window):
    w, app = window
    w.resize(1200, 760)
    app.processEvents()
    assert not w.tree.isVisibleTo(w)
    w.tree_action.trigger()
    assert w.tree.isVisibleTo(w)
    w.resize(1100, 760)
    app.processEvents()
    assert w.tree.isVisibleTo(w)                    # the operator's choice wins


def test_transport_wraps_and_keeps_cursor_at_right(window):
    w, app = window
    row = w.readout_row
    row.set_compact(True)
    assert row.line2.indexOf(row.play_label) >= 0 and row.line2.indexOf(row.readout) == row.line2.count() - 1
    row.set_compact(False)
    assert row.line1.indexOf(row.readout) == row.line1.count() - 1
    assert row.play_btn.height() >= 32 and row.play_btn.height() <= 36
    row.speed_btn.menu().actions()[0].trigger()
    assert w.speed_slider.value() == 25 and row.speed_btn.text() == "25 %"


def test_playback_tool_field_and_shank_ghost(window):
    w, app = window
    assert w.open_path(str(EX / "bead-contour.json"))
    w.generate(want_post=False)
    for _ in range(6):
        w.step_fwd_btn.click()
    txt = w.readout_row.tool_field.text()
    assert txt.startswith("T") and " Z " in txt and " Ø " in txt and txt.endswith(w.units.value)
    sp = w._seq.spans[w.slider.value()]
    if sp.move_id:
        assert sp.move_id not in w.play_label.text()            # ids live in tooltips / F12
    shape, grp, ghost = w.view._tool_item
    kinds = [c.data(0) for c in grp.childItems()]
    assert ghost and ("shank_ghost", None) in kinds
    w.layer_actions["holder"].setChecked(False)
    w.step_fwd_btn.click()
    assert ("shank_ghost", None) not in [c.data(0) for c in w.view._tool_item[1].childItems()]
    w.readout_row.set_paused("Paused · Change T1 → T4")
    assert w.readout_row.pause_label.isVisibleTo(w)
    w.play_btn.setChecked(True)
    w.play_btn.setChecked(False)
    assert not w.readout_row.pause_label.isVisibleTo(w)


def test_legend_folds_and_swatch_toggles_layer(window):
    from PyQt5.QtCore import QEvent, QPointF, Qt
    from PyQt5.QtGui import QMouseEvent
    w, app = window
    assert w.open_path(str(EX / "journal-metric.json"))
    v = w.view
    v.legend_collapsed = False
    v.viewport().repaint()
    app.processEvents()
    hits = [(r, k) for r, k in v._legend_hits if k not in ("__fold__", "paths")]
    assert hits and w.plot_header.text().startswith("Z → right")
    rect, key = hits[0]
    ev = QMouseEvent(QEvent.MouseButtonPress, rect.center(), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(v.viewport(), ev)
    assert v.layers[key] is False and not w.layer_actions[key].isChecked()
    v.legend_collapsed = True
    v.viewport().repaint()
    assert [k for _r, k in v._legend_hits] == ["__fold__"]


def test_tree_keeps_folded_groups_and_compacts(window):
    w, app = window
    assert w.open_path(str(EX / "journal-metric.json"))
    tr = w.tree
    tools = next(tr.topLevelItem(i) for i in range(tr.topLevelItemCount())
                 if tr.topLevelItem(i).data(0, 256) == ("group", "tools"))
    tools.setExpanded(False)
    tr.populate(w.doc.job, keep=w.sel)
    tools = next(tr.topLevelItem(i) for i in range(tr.topLevelItemCount())
                 if tr.topLevelItem(i).data(0, 256) == ("group", "tools"))
    assert not tools.isExpanded()
    tr.set_compact(True)
    assert tr.isColumnHidden(1)
    ops = next(tr.topLevelItem(i) for i in range(tr.topLevelItemCount())
               if tr.topLevelItem(i).data(0, 256) == ("group", "ops"))
    first = ops.child(0)
    assert first.text(0).startswith("1.") and " T" in first.text(0) and first.toolTip(0)
    tr.set_compact(False)


def test_findings_reflow_and_drawer_summary(window):
    w, app = window
    assert w.open_path(str(EX / "journal-metric.json"))
    w.generate(want_post=True)
    fp = w.findings
    fp.set_compact(True)
    assert fp.tree.isColumnHidden(1) and fp.tree.isColumnHidden(3)
    fp.set_compact(False)
    assert not fp.tree.isColumnHidden(1)
    assert w.drawer.summary.text()


def test_type_scale_switch(window):
    from convlathe.gui import theme
    w, app = window
    w.set_type_scale("larger")
    assert theme.scale().name == "larger" and "11pt" in app.styleSheet()
    assert w.settings.value("type_scale") == "larger"
    w.set_type_scale("standard")
    assert theme.scale().label == 10.0
