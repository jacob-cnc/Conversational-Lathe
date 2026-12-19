"""UX overhaul core: zones, refinement, crash log, +X down, pan (UX3-UX8, UX22)."""

import json
import os
import time
from pathlib import Path

import pytest

EX = Path(__file__).resolve().parents[2] / "examples"


def _job(name):
    from convlathe.model.document import Job
    return Job.from_dict(json.loads((EX / name).read_text()))


def test_target_zones_journal():
    from convlathe.geometry.part import part_zones
    from convlathe.material.section import Section
    job = _job("journal-metric.json")
    g = Section.from_setup(job)
    z = part_zones(job, g, None, None, (0.2, 0.1))
    assert z.area("target") > 0
    assert z.area("allowance") > 0
    # allowance never overlaps the target
    for i in range(z.n):
        for a, b in z.cols["allowance"][i]:
            for c, d in z.cols["target"][i]:
                assert min(b, d) - max(a, c) <= 1e-9


def test_empty_job_has_no_target():
    from convlathe.geometry.part import part_zones, target_columns
    from convlathe.material.section import Section
    from convlathe.model.document import Job
    job = Job()
    g = Section.from_setup(job)
    assert not target_columns(job, g.z_min, g.dz, g.n).known()
    z = part_zones(job, g)
    assert z.area("target") == 0 and z.area("stock") == 0


def test_auto_spacing():
    from convlathe.gui.refine import auto_spacing
    assert auto_spacing(200.0, 1000, 0.05) is None          # zoomed out: base is fine
    assert auto_spacing(5.0, 1000, 0.05) == 0.01
    assert auto_spacing(0.5, 1000, 0.05) == 0.001


def test_refiner_background_and_cache():
    from convlathe.gui.refine import SETUP, Refiner
    from convlathe.plan.job_planner import plan_job
    job = _job("journal-metric.json")
    plan = plan_job(job, checks=False)
    got = []
    r = Refiner(got.append)
    key = r.request(job, plan, (SETUP, None), (-6.0, -2.0), 0.005)
    t0 = time.time()
    while not got and time.time() - t0 < 30:
        time.sleep(0.05)
    assert got and got[0].key == key and got[0].error is None and len(got[0].section) == 2
    r.request(job, plan, (SETUP, None), (-6.0, -2.0), 0.005)      # cache hit, synchronous
    assert len(got) == 2 and got[1].seconds == 0.0


def test_crash_report_written(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVLATHE_LOG_DIR", str(tmp_path))
    from convlathe.gui import crashlog
    try:
        raise ValueError("boom")
    except ValueError as exc:
        path = crashlog.write_report(type(exc), exc, exc.__traceback__, "test")
    assert path and path.exists() and "ValueError: boom" in path.read_text()


@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("PyQt5")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("CONVLATHE_RECOVERY_DIR", str(tmp_path / "rec"))
    from PyQt5.QtCore import QSettings
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    w.resize(1400, 900)
    w.show()
    yield w, app
    w.doc.discard_recovery() if hasattr(w.doc, "discard_recovery") else None
    w.close()


def test_window_x_down_zones_and_pan(window):
    from PyQt5.QtCore import QPoint, QPointF, Qt
    w, app = window
    assert w.empty_card.isVisible()
    assert w.view.x_down                       # Industry ZX: +X toward the operator
    assert w.open_path(str(EX / "journal-metric.json"))
    assert not w.empty_card.isVisible()
    assert w.view.zones is not None and w.view.zones.area("target") > 0
    # +X down: a larger radius maps lower on screen
    y_small = w.view.mapFromScene(QPointF(0, -1.0)).y()
    y_big = w.view.mapFromScene(QPointF(0, -10.0)).y()
    assert y_big > y_small
    # left-drag on empty space pans even when the part fits
    vp = w.view.viewport()
    before = w.view.mapToScene(vp.rect().center())
    from PyQt5.QtCore import QEvent
    from PyQt5.QtGui import QMouseEvent

    def send(kind, pos, button, buttons):
        app.sendEvent(vp, QMouseEvent(kind, QPointF(pos), button, buttons, Qt.NoModifier))
    start = QPoint(20, 20)
    send(QEvent.MouseButtonPress, start, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 6):
        send(QEvent.MouseMove, start + QPoint(20 * k, 0), Qt.NoButton, Qt.LeftButton)
    send(QEvent.MouseButtonRelease, start + QPoint(100, 0), Qt.LeftButton, Qt.NoButton)
    after = w.view.mapToScene(vp.rect().center())
    assert abs(after.x() - before.x()) > 1e-6
    assert vp.cursor().shape() == Qt.ArrowCursor
    assert not w.statusBar().isVisible()


def test_window_theme_switch(window):
    w, app = window
    w.set_theme("light")
    from convlathe.gui import theme
    assert theme.current().name == "light"
    w.set_theme("dark")
    assert theme.current().name == "dark"


def test_playback_speed_default_quarter_and_range(window, tmp_path):
    from convlathe.preview.timing import FEED_MM_S, FRAME_MS
    w, _ = window
    # 100 % = a quarter of the original 100 %: a 5 mm feed takes 240 ms (distance based, PR C)
    assert FEED_MM_S * 0.240 == pytest.approx(5.0)
    assert w.speed_slider.value() == 100
    assert w._play_timer.interval() == FRAME_MS
    assert (w.speed_slider.minimum(), w.speed_slider.maximum()) == (1, 200)
    assert w.open_path(str(EX / "journal-metric.json"))
    w.generate(want_post=False)
    w.speed_slider.setValue(200)
    assert w._player.speed == 200
    w.speed_slider.setValue(1)
    assert w.settings.value("playback_pct") in (1, "1")


def test_visual_debug_codes_match_mill_format(window, tmp_path):
    """F12 = element codes over the window, Shift+F12 = legend table (mill format);
    the toolpath debug layers moved to Ctrl+F12."""
    w, app = window
    assert w.open_path(str(EX / "bead-contour.json"))
    app.processEvents()
    assert w.inspect_overlay.toggle()
    app.processEvents()
    codes = {w.inspect_overlay.codes.get(n) for n, _w, _r in w.inspect_overlay.visible_items()}
    assert {"V1", "T1", "S1"} <= codes            # registered, not provisional
    assert not w.debug_action.isChecked()         # F12 no longer turns on toolpath layers
    w.inspect_legend.toggle()
    assert w.inspect_legend.table.rowCount() > 10
    assert w.inspect_legend.table.item(0, 0).text()
    w.inspect_legend.hide()
    w.inspect_overlay.set_on(False)


def test_single_step_buttons(window):
    w, app = window
    assert not w.step_fwd_btn.isEnabled()
    assert w.open_path(str(EX / "journal-metric.json"))
    w.generate() if hasattr(w, "generate") else None
    for _ in range(200):
        app.processEvents()
        if w.step_fwd_btn.isEnabled():
            break
        import time; time.sleep(0.02)
    assert w.step_fwd_btn.isEnabled()
    w.play_btn.setChecked(True)
    w.step_fwd_btn.click()                 # first step shows move 1 and pauses
    assert not w.play_btn.isChecked()
    assert w.view.playback_index is not None and w.slider.value() == 0
    w.step_fwd_btn.click(); w.step_fwd_btn.click()
    assert w.slider.value() == 2
    w.step_back_btn.click()
    assert w.slider.value() == 1
    for _ in range(5):
        w.step_back_btn.click()
    assert w.slider.value() == 0


def test_ngc_view_edit_tab_colours(window):
    w, app = window
    view = w.ngc.text
    view.setPlainText("N10 G0 X10 Z2 (rapid)\nG1 Z-5 F0.1\nG76 P1.5 Z-10 I-1 J0.1 K0.9\nM5\n")
    app.processEvents()
    colours = set()
    block = view.document().begin()
    while block.isValid():
        for r in block.layout().formats():
            colours.add(r.format.foreground().color().name().upper())
        block = block.next()
    # G0 red, G1 green, words amber, M sage, comments dim green: the Industry Edit tab colours
    assert {"#E06060", "#5EBB7A", "#E5A84D", "#5E9E91", "#6B9E6B"} <= colours
    assert view.gutter_width() > 0
    view.show_lines([2])
    assert view.extraSelections() and view.play_lines == [2]


def test_playback_walks_g76_children_and_marks_cycle_line(window, tmp_path):
    from convlathe.model import io
    w, app = window
    job = io.load(str(EX / "two-start.json"))
    [o for o in job.operations if o.type == "thread"][0].params["native"] = True
    io.save(job, str(tmp_path / "g76.json"))
    assert w.open_path(str(tmp_path / "g76.json"))
    res = w.generate(want_post=True)
    if res.post is None:
        pytest.skip("post not available")
    seq = w._seq
    assert len(seq.cycle_parents) == 2 and w.slider.maximum() == len(seq.spans) - 1
    parent = next(iter(seq.cycle_parents))
    w._ngc_line([parent])
    sp = seq.spans[w.slider.value()]
    assert sp.parent_id == parent and sp.child == 0
    for _ in range(4):
        w.step_fwd_btn.click()
    assert "G76 start 1" in w.play_label.text()
    hl = w.ngc.text.play_lines
    assert hl and all("G76" in w.ngc.text.document().findBlockByNumber(ln - 1).text() for ln in hl)
    # Play from the overview starts at the first approach (span 0), not span 1
    w._seek(None)
    w._play_step()
    assert w.slider.value() == 0 and w.view.playback_index == 0


def test_mounted_tool_follows_playback(window):
    w, app = window
    assert w.open_path(str(EX / "bead-contour.json"))
    w.generate(want_post=False)
    for _ in range(6):
        w.step_fwd_btn.click()
    v = w.view
    shape, grp, _h = v._tool_item
    assert grp.isVisible() and v._marker is None          # the tool replaces the crosshair
    sp = v.sequence.spans[v.playback_index]
    a = shape.anchor_for(sp.ref)
    p = sp.point_at(v.playback_fraction)
    assert (grp.pos().x() + a[0], -grp.pos().y() + a[1]) == pytest.approx(p, abs=1e-9)
    w.layer_actions["holder"].setChecked(False)
    assert not v._tool_item[0].holder or v._tool_item[2] is False
    w._seek(None)
    assert not v._tool_item or not v._tool_item[1].isVisible() or v.selected_op is not None


def test_cached_inspection_hits_are_shown(window):
    """Codex preview E: a cache hit is delivered synchronously from request();
    it must be shown, and a later hit must win over an earlier window."""
    w, app = window
    assert w.open_path(str(EX / "sleeve-solid.json"))
    import time
    for _ in range(100):                        # let the open's background plan + checks land first,
        app.processEvents()                     # so the plan (part of the cache key) stays put
        time.sleep(0.02)
    w.generate(want_post=True)
    plan = w.result.plan
    w.hires_action.setChecked(True)
    app.processEvents()
    assert w._stage is not None
    shown = []
    for z0, z1 in ((-4.0, -3.0), (-20.0, -19.0), (-4.0, -3.0)):
        w.view.visible_z = lambda a=z0, b=z1: (a, b)
        w._refine()
        for _ in range(500):                    # first visits refine in the background
            app.processEvents()
            ref = w.view.refined
            if ref is not None and ref[1][0] <= z0 and ref[1][1] >= z1:
                break
            import time; time.sleep(0.01)
        ref = w.view.refined
        assert ref is not None and ref[1][0] <= z0 and ref[1][1] >= z1
        shown.append(ref[1])
    # the third (cached) request was shown immediately and not superseded
    assert w.result.plan is plan
    w.view.refined = None
    w.view.visible_z = lambda: (-20.0, -19.0)
    w._refine()
    assert w.view.refined is not None and w.view.refined[1][0] <= -20.0
    assert "refining" not in w.readout_row.section_label.text()
    assert w.result.plan is plan


def _wait(app, cond, n=800):
    import time as _t
    for _ in range(n):
        app.processEvents()
        if cond():
            return True
        _t.sleep(0.01)
    return cond()


def test_progressive_stock_during_playback(window):
    """Preview E: stock follows the cursor, labelled; rewind equals forward
    seek; the planner's material is never touched; paths are not rebuilt."""
    import copy as _copy
    from convlathe.preview.stock import StockReplay
    w, app = window
    assert w.open_path(str(EX / "sleeve-solid.json"))
    w._preview_timer.stop()
    w.generate(want_post=False)
    plan = w.result.plan
    incoming = {k: _copy.deepcopy(v.cols) for k, v in plan.incoming.items()}
    seq = w._seq
    assert w.progressive_action.isChecked()
    assert w.view.stock_note == "Stock: as declared"
    # a mid-operation feed of the second operation
    op2 = [s for s in seq.spans if s.op_id == plan.ops[1].op_id]
    cut = next(s for s in op2[len(op2) // 2:] if s.kind.value == "feed" and s.length > 0.5)
    w._seek(cut.index, 0.5)
    assert w.view.stock_note.endswith("updating…")          # never ahead of its image
    assert _wait(app, lambda: w._stock_shown is not None and w._stock_shown[4] == cut.index)
    assert w.view.stock_note.startswith("Stock: during operation, move ")
    zones_mid = w.view.zones
    paths = [it for it in w.view.scene().items() if it.data(0) and it.data(0)[0] == "move"]
    # same position through a rewind: identical stock
    w._seek(cut.index + 3, 1.0)
    assert _wait(app, lambda: w._stock_shown is not None and w._stock_shown[4] == cut.index + 3)
    w._seek(cut.index, 0.5)
    assert _wait(app, lambda: w._stock_shown is not None and w._stock_shown[4] == cut.index)
    assert w.view.zones.cols["stock"] == zones_mid.cols["stock"]
    ref = StockReplay(w._stock_job, plan, seq).state(cut.index, 0.5)
    assert w.view.zones.n == ref.section.n
    # stock updates did not rebuild the path items
    assert all(it.scene() is w.view.scene() for it in paths)
    # end of the operation's cuts: labelled after operation
    snap = StockReplay(w._stock_job, plan, seq).state(cut.index, 1.0)
    w._seek(snap.last_cut, 1.0)
    assert _wait(app, lambda: w._stock_shown is not None and w._stock_shown[4] == snap.last_cut)
    assert w.view.stock_note == "Stock: after operation"
    # crossing into the next operation keeps the image, labelled, until its stock arrives
    nxt = next(s for s in seq.spans if s.op_id == plan.ops[2].op_id)
    w._seek(nxt.index, 1.0)
    assert w.view.stock_note == "Stock: previous operation · updating…"
    assert _wait(app, lambda: w._stock_shown is not None and w._stock_shown[4] == nxt.index)
    assert w.view.stock_note == "Stock: before operation"
    w._seek(snap.last_cut, 1.0)
    assert _wait(app, lambda: w._stock_shown is not None and w._stock_shown[4] == snap.last_cut)
    # turning it off shows the labelled stage stock again
    w.progressive_action.setChecked(False)
    app.processEvents()
    assert w.view.stock_note == "Stock: before operation"
    w.progressive_action.setChecked(True)
    w._seek(None)
    assert w.view.stock_note in ("Stock: as declared", "Stock: before operation")
    for k, v in plan.incoming.items():
        assert v.cols == incoming[k] and v.check_holder


def test_progressive_inspection_layer_follows_paused_cursor(window):
    w, app = window
    assert w.open_path(str(EX / "sleeve-solid.json"))
    w._preview_timer.stop()
    w.generate(want_post=False)
    plan, seq = w.result.plan, w._seq
    op2 = [s for s in seq.spans if s.op_id == plan.ops[1].op_id]
    cut = next(s for s in op2[len(op2) // 2:] if s.kind.value == "feed" and s.length > 0.5)
    z = (cut.start[0] + cut.end[0]) / 2
    w.view.visible_z = lambda: (z - 1.0, z + 1.0)
    w.hires_action.setChecked(True)
    w._seek(cut.index, 0.5)
    w._refine()                                   # the debounce timer, fired directly
    assert _wait(app, lambda: w.view.refined is not None and len(w.view.refined) == 4)
    zones, win, dz, pos = w.view.refined
    assert dz == 0.001 and pos[1:] == (cut.index, 0.5) and win[0] <= z - 1.0 and win[1] >= z + 1.0
    # moving the cursor drops the inspection layer at once (it showed another position)
    w._seek(cut.index + 1, 1.0)
    assert w.view.refined is None
    assert w.result.plan is plan
