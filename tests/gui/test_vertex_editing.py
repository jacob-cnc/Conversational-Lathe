"""Rev 5 R7: vertex dots and IDs, Corner and To next editing, profile and
finish extents, Continue profile, break ownership and the split preview in
the GUI (UX review 5.2 §3 B, delivery 3 geometry half). Offscreen, light."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")

from PyQt5.QtCore import QPoint, QPointF, QSettings, Qt  # noqa: E402
from PyQt5.QtGui import QMouseEvent  # noqa: E402
from PyQt5.QtWidgets import QApplication, QComboBox, QLabel, QPushButton  # noqa: E402

from convlathe.api import add_profile, ensure_tool  # noqa: E402
from convlathe.model.document import Feature, new_id  # noqa: E402

_APP = QApplication.instance() or QApplication([])


def _abcd():
    return [{"z": 0.0, "d": 24.0},
            {"z": -20.0, "d": 24.0, "corner": {"type": "fillet", "radius": 0.8}},
            {"z": -20.0, "d": 36.0, "corner": {"type": "chamfer", "size": 0.5}},
            {"z": -45.0, "d": 36.0}]


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    w.resize(1600, 1000)
    w.show()

    def setup(j):
        ensure_tool(j, 1, "turn_od")
        f = Feature(new_id("feat"), "profile", name="Shaft", side="od", params={"vertices": _abcd()})
        j.features.append(f)
        add_profile(j, f.id, "od", rough_tool=1)
    w.doc.edit("setup", setup)
    _APP.processEvents()
    yield w
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.quick.clear_draft()                    # R1: otherwise the discard prompt waits offscreen
    w.close()


def _feat(w):
    return w.doc.job.features[-1]


def _op(w):
    return w.doc.job.operations[-1]


def _open_profile(w):
    w.select("feature", _feat(w).id)
    _APP.processEvents()
    return w.form.vertex_table


def _click(view, pos: QPointF):
    p = QPoint(int(round(pos.x())), int(round(pos.y())))
    for typ in (QMouseEvent.MouseButtonPress, QMouseEvent.MouseButtonRelease):
        ev = QMouseEvent(typ, p, Qt.LeftButton, Qt.LeftButton if typ == QMouseEvent.MouseButtonPress
                         else Qt.NoButton, Qt.NoModifier)
        (view.mousePressEvent if typ == QMouseEvent.MouseButtonPress else view.mouseReleaseEvent)(ev)
    _APP.processEvents()


# ---- table <-> drawing ------------------------------------------------------------------

def test_dot_click_selects_row_and_row_selects_point(window):
    vt = _open_profile(window)
    vl = window.view.vertices
    assert vl.feature_id == _feat(window).id and vl.show_dots and not vl.show_ids
    pts = dict(vl.dot_points())
    _click(window.view, pts[3] + QPointF(3, 2))         # inside the pick radius
    assert vt.table.currentRow() == 3 and vl.selected == 3
    assert window.form._row_editor is not None and "D" in window.form._row_editor.title()
    vt.select_vertex(0)
    _APP.processEvents()
    assert vl.selected == 0


def test_break_is_pickable_on_its_radius(window):
    _open_profile(window)
    vl = window.view.vertices
    vl.show_dots = False                                   # only the drawn break remains pickable
    p = vl._px(-19.77, 12.23)                              # on the R0.8 blend at B
    assert vl.pick(p) == [1]


def test_overlapping_points_offer_a_list(window, monkeypatch):
    window.doc.edit("same", lambda j: j.features[-1].params["vertices"].insert(2, {"z": -20.0, "d": 24.0001}))
    _open_profile(window)
    vl = window.view.vertices
    asked = {}

    def choose(rows, _g):
        asked["rows"] = rows
        return rows[-1]
    monkeypatch.setattr(window.view, "choose_vertex", choose)
    pts = dict(vl.dot_points())
    _click(window.view, pts[1])
    assert sorted(asked["rows"]) == [1, 2] and vl.selected == asked["rows"][-1]


def test_hidden_during_playback_and_with_dots_off(window):
    _open_profile(window)
    vl = window.view.vertices
    pts = dict(vl.dot_points())
    assert vl.pick(pts[0]) == [0]
    window.layer_actions["vertex_dots"].setChecked(False)
    assert not vl.show_dots
    assert window.vertex_prefs.dots is False
    assert vl.pick(pts[0]) == []
    window.vertex_prefs.set(dots=True, ids=True)
    assert window.layer_actions["vertex_ids"].isChecked() and vl.show_ids
    _open_profile(window)
    from PyQt5.QtWidgets import QCheckBox
    assert window.form.findChild(QCheckBox, "vertex_ids").isChecked()
    window.view.playback_index = 0
    assert vl.pick(pts[0]) == []
    window.view.playback_index = None


# ---- Corner ------------------------------------------------------------------------------------

def test_chamfer_then_clear_restores_corner_one_undo_each(window):
    vt = _open_profile(window)
    vt.select_vertex(1)
    ed = window.form._row_editor
    assert "Meets A–B at Z-19.2" in ed.status.text()
    n0 = len(window.doc.svc._undo)
    ed.corner_combo.setCurrentIndex(1)                    # Chamfer
    ed.size.setText("0.6")
    ed._corner_changed()
    assert window.view.vertices.draft is not None        # live preview, not yet in the record
    assert _feat(window).params["vertices"][1]["corner"]["type"] == "fillet"
    ed.accept()
    _APP.processEvents()
    v = _feat(window).params["vertices"][1]
    assert v["corner"] == {"type": "chamfer", "size": 0.6} and (v["z"], v["d"]) == (-20.0, 24.0)
    assert len(window.doc.svc._undo) == n0 + 1
    ed = window.form._row_editor                         # rebuilt for the same row
    assert ed is not None and ed.i == 1
    ed.clear_corner()
    _APP.processEvents()
    v = _feat(window).params["vertices"][1]
    assert "corner" not in v and (v["z"], v["d"]) == (-20.0, 24.0)
    window.doc.undo()
    assert _feat(window).params["vertices"][1]["corner"]["type"] == "chamfer"


def test_escape_discards_and_invalid_keeps_last_valid(window):
    vt = _open_profile(window)
    vt.select_vertex(2)
    ed = window.form._row_editor
    ed.size.setText("6")
    ed._corner_changed()
    assert "B–C" in ed.status.text() and "last valid shape" in ed.status.text()
    assert ed.verts[2]["corner"] == {"type": "chamfer", "size": 0.5}
    ed.size.setText("1")
    ed._corner_changed()
    assert ed.dirty()
    ed.discard()
    assert not ed.dirty() and ed.size.text() == "0.5"


def test_end_rows_cannot_take_a_corner(window):
    vt = _open_profile(window)
    vt.select_vertex(0)
    ed = window.form._row_editor
    assert not ed.corner_combo.isEnabled() and "first row" in ed.corner_note.text()


def test_typed_shortcut_updates_the_choice(window):
    vt = _open_profile(window)
    vt.table.item(3 - 1, 2).setText("R1")               # C: C0.5 -> R1 typed in the cell
    vt.commit()
    _APP.processEvents()
    assert _feat(window).params["vertices"][2]["corner"] == {"type": "fillet", "radius": 1.0}
    vt = window.form.vertex_table or _open_profile(window)
    vt.select_vertex(2)
    assert window.form._row_editor.corner_combo.currentData() == "fillet"


# ---- To next ---------------------------------------------------------------------------------------

def test_arc_candidates_pick_on_part_and_accept(window):
    def plain(j):
        v = j.features[-1].params["vertices"]
        v[1].pop("corner")
        v[2].pop("corner")
    window.doc.edit("plain", plain)
    vt = _open_profile(window)
    vt.select_vertex(0)
    ed = window.form._row_editor
    ed.next_combo.setCurrentIndex(1)
    ed.radius.setText("15")
    ed._next_changed()
    vl = window.view.vertices
    assert len(vl.candidates) == 2 and not any(c.large for c in vl.candidates)
    ed.long_box.setChecked(True)
    assert len(vl.candidates) == 4
    target = next(c for c in vl.candidates if c.large and c.ccw)
    mid = target.arc.sample(0.05)
    q = vl._px(*mid[len(mid) // 2])
    assert vl.pick_candidate(q) == target.key
    _click(window.view, q)
    assert ed._chosen == target.key
    ed.accept()
    _APP.processEvents()
    assert _feat(window).params["vertices"][0]["arc"] == {"radius": 15.0, "ccw": True, "large": True}
    assert window.form.vertex_table.table.item(0, 3).text() == "Arc R15 CCW long"


def test_arc_needs_corners_cleared_and_valid_radius(window):
    vt = _open_profile(window)
    vt.select_vertex(1)
    ed = window.form._row_editor
    ed.next_combo.setCurrentIndex(1)
    ed.radius.setText("30")
    ed._next_changed()
    assert "Clear the corner at B" in ed.status.text()
    vt.select_vertex(3)
    assert not window.form._row_editor.next_combo.isEnabled()


def test_corner_choice_has_no_sharp_entry_blank_is_no_break(window):
    vt = _open_profile(window)
    vt.select_vertex(1)
    ed = window.form._row_editor
    texts = [ed.corner_combo.itemText(i) for i in range(ed.corner_combo.count())]
    assert texts == ["", "Chamfer", "Radius"] and ed.corner_combo.itemData(0) == "none"
    assert all("sharp" not in t.lower() for t in texts)


def test_saved_break_next_to_an_arc_can_still_be_cleared(window):
    def arc_after_b(j):
        v = j.features[-1].params["vertices"]
        v[1]["arc"] = {"radius": 30.0, "ccw": True, "large": False}
        v[1]["corner"] = {"type": "chamfer", "size": 0.5}     # an older job's unsupported break
        v[2].pop("corner", None)
    window.doc.edit("arc", arc_after_b)
    vt = _open_profile(window)
    vt.select_vertex(1)
    ed = window.form._row_editor
    assert not ed.corner_combo.isEnabled() and ed.clear_btn.isEnabled()
    assert "arc span of its own" in ed.corner_note.text() and "clear it" in ed.corner_note.text()
    ed.clear_corner()
    _APP.processEvents()
    assert "corner" not in _feat(window).params["vertices"][1]


# ---- identities --------------------------------------------------------------------------------------

def test_table_rows_keep_ids_through_inserts(window):
    vt = _open_profile(window)
    vt.table.item(0, 0).setText("0.5")
    vt.commit()
    ids = [v["id"] for v in _feat(window).params["vertices"]]
    assert ids == ["v1", "v2", "v3", "v4"]
    vt = window.form.vertex_table or _open_profile(window)
    vt.table.setCurrentCell(1, 0)
    vt.insert_row()
    vt.table.item(1, 0).setText("-10")
    vt.table.item(1, 1).setText("24")
    vt.commit()
    assert [v["id"] for v in _feat(window).params["vertices"]] == ["v1", "v5", "v2", "v3", "v4"]


# ---- extents -------------------------------------------------------------------------------------------

def test_extent_controls_store_ids_and_highlight(window):
    op = _op(window)
    window.select("op", op.id)
    _APP.processEvents()
    form = window.form
    form.findChild(QComboBox, "extent_mode").setCurrentIndex(1)
    _APP.processEvents()
    assert op.params["extent"] == {"start": "v1", "end": "v3"}
    form.findChild(QComboBox, "extent_to").setCurrentIndex(0)       # To = B
    _APP.processEvents()
    assert op.params["extent"] == {"start": "v1", "end": "v2"}
    assert window.view.vertices.op_id == op.id
    st = form.findChild(QLabel, "extent_status").text()
    assert st.startswith("A → B")
    form.findChild(QComboBox, "extent_mode").setCurrentIndex(0)
    _APP.processEvents()
    assert op.params["extent"] == {"start": None, "end": None}


def test_finish_extent_hidden_when_finishing_off(window):
    op = _op(window)
    window.doc.edit("fin off", lambda j: j.operation(op.id).params["finish"].__setitem__("enabled", False))
    window.select("op", op.id)
    _APP.processEvents()
    from PyQt5.QtWidgets import QWidget
    assert window.form.findChild(QWidget, "profile_finish_extent") is None


def test_continue_profile_previews_then_adds_and_selects(window):
    op = _op(window)
    from convlathe.model import extent as mx
    window.doc.edit("range", lambda j: mx.set_extent(j, op.id, 0, 1))
    window.select("op", op.id)
    _APP.processEvents()
    form = window.form
    btn = form.findChild(QPushButton, "continue_profile")
    assert btn.isEnabled()
    btn.click()
    assert window.view.vertices.preview_range == (_feat(window).id, 1, 3)
    assert "B → D" in form.findChild(QLabel, "continue_preview").text()
    form.findChild(QPushButton, "continue_accept").click()
    _APP.processEvents()
    ops = window.doc.job.operations
    assert len(ops) == 2 and window.sel == ("op", ops[1].id)
    assert ops[1].params["extent"]["start"] == "v2" and not ops[1].params["face"]["enabled"]
    assert window.view.vertices.preview_range is None
    # the new range starts at B, so it shows who cuts the shared R0.8
    assert "this range cuts it" in " ".join(lab.text() for lab in form.findChildren(QLabel))
    form.findChild(QPushButton, "break_owner_btn").click()
    _APP.processEvents()
    assert _feat(window).params["vertices"][1]["break_owner"] == "previous"


def test_removed_endpoint_shows_review(window):
    op = _op(window)
    from convlathe.model import extent as mx
    window.doc.edit("range", lambda j: mx.set_extent(j, op.id, 1, 2))
    window.doc.edit("drop C", lambda j: j.features[-1].params["vertices"].pop(2))
    window.select("op", op.id)
    _APP.processEvents()
    assert window.form.findChild(QLabel, "extent_status").text().startswith("Needs review")


# ---- split preview ---------------------------------------------------------------------------------------

def test_split_preview_text_and_split(window):
    f = _feat(window)
    from convlathe.model import extent as mx
    window.doc.edit("range", lambda j: mx.set_extent(j, _op(window).id, 1, 3))
    text = window.form.split_text(f.id, 2)
    assert "B–C" in text and "break at B" in text and "need review" in text
    vt = _open_profile(window)
    vt.table.setCurrentCell(2, 0)
    vt._new_chain()                                   # the button: preview first, nothing split yet
    _APP.processEvents()
    from PyQt5.QtWidgets import QWidget
    assert window.form.findChild(QWidget, "split_preview").isVisible()
    assert window.view.vertices.lost_span == (f.id, 1, 2) and len(window.doc.job.features) == 1
    window.form.findChild(QPushButton, "split_go").click()
    _APP.processEvents()
    assert window.view.vertices.lost_span is None
    assert len(window.doc.job.features) == 2
    assert [v["z"] for v in window.doc.job.features[1].params["vertices"]] == [-20.0, -45.0]
