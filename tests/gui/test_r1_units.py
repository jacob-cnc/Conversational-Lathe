"""R1 · units: Program/View badge, Quick Entry drafts keep their meaning,
one formatter for names, tree details and the tool sketch."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")

from PyQt5.QtWidgets import QApplication  # noqa: E402

from convlathe.units import Kind, Units, convert_text, display  # noqa: E402

app = QApplication.instance() or QApplication([])


def test_shared_formatter():
    assert display(31.75, Kind.DIAMETER, Units.INCH) == "1.25 in"
    assert display(31.75, Kind.DIAMETER, Units.MM) == "31.75 mm"
    assert display(0.2032, Kind.FEED_PER_REV, Units.INCH) == "0.008 in/rev"
    assert display(45, Kind.ANGLE, Units.INCH) == "45°"
    assert display(1.0, Kind.AXIAL, Units.MM, unit=False, trim=False) == "1.000"
    assert display(-0.00001, Kind.AXIAL, Units.MM, unit=False) == "0"
    assert convert_text("1.250", Kind.DIAMETER, Units.INCH, Units.MM) == ("31.75", 31.75)
    assert convert_text("1.", Kind.DIAMETER, Units.INCH, Units.MM) == ("25.4", 25.4)
    assert convert_text("-", Kind.AXIAL, Units.INCH, Units.MM) == ("-", None)


def test_quick_entry_view_switch_preserves_typed_inch_diameter():
    from convlathe.gui.panels import QuickEntry
    q = QuickEntry()
    q.set_units(Units.INCH)
    got = []
    q.turn.connect(lambda *a: got.append(a))
    q.d.setText("1.250")
    q.zf.setText("0")
    q.zb.setText("-1.5")
    q.set_units(Units.MM)
    assert q.d.text() == "31.75" and q.zb.text() == "-38.1"
    q.set_units(Units.INCH)                      # exact round trip through the stored mm
    assert q.d.text() == "1.25"
    q.set_units(Units.MM)
    q._go()
    d, zf, zb, stock, side = got[-1]
    assert d == pytest.approx(31.75) and zb == pytest.approx(-38.1) and stock is None


def test_quick_entry_incomplete_draft_keeps_its_unit():
    from convlathe.gui.panels import QuickEntry
    q = QuickEntry()
    q.set_units(Units.INCH)
    q.zb.setText("-")                            # incomplete
    q.set_units(Units.MM)
    assert q.zb.text() == "-" and q.field_units[q.zb] is Units.INCH
    assert "(in) ⚠" in q.labels[2].text() and "still in in" in q.msg.text()
    q.zb.setText("-1.5")                          # finished in its original unit
    q.d.setText("31.75")
    q.zf.setText("0")
    got = []
    q.turn.connect(lambda *a: got.append(a))
    q._go()
    assert got[-1][2] == pytest.approx(-38.1)
    q.clear_draft()
    assert not q.has_draft() and not q.field_units


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from PyQt5.QtCore import QSettings
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    yield w
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.close()


def test_badge_and_generated_names(window):
    w = window
    assert w.units_badge.text() == "Program MM"
    w.override_units(Units.INCH)
    assert w.units_badge.text().startswith("Program MM · View IN")
    w.quick_turn(31.75, 0.0, -40.0, None, "od")
    names = [f.name for f in w.doc.job.features]
    assert names[-1] == "Ø1.25 in"                 # named in the units it was typed in
    w.units_badge.click()                         # one-click return
    assert w.units is Units.MM and w.units_badge.text() == "Program MM"
    tools = [w.tree.topLevelItem(2).child(i).text(1) for i in range(w.tree.topLevelItem(2).childCount() - 1)]
    assert any("r 0.8" in t for t in tools)
    w.override_units(Units.INCH)
    tools = [w.tree.topLevelItem(2).child(i).text(1) for i in range(w.tree.topLevelItem(2).childCount() - 1)]
    assert any("r 0.0315" in t for t in tools)


def test_tool_sketch_labels_follow_view_units():
    from convlathe.gui.tool_preview import tool_geometry
    from convlathe.model.document import ProjectTool
    t = ProjectTool("t1", 1, kind="turn_od", nose_radius=0.8)
    mm = {p.role: p.label for p in tool_geometry(t).prims if p.role == "nose_radius"}
    inch = {p.role: p.label for p in tool_geometry(t, Units.INCH).prims if p.role == "nose_radius"}
    assert mm["nose_radius"] == "r 0.8" and inch["nose_radius"] == "r 0.0315"


def test_step_note_names_meaning_and_edge_limit():
    from convlathe.gui.forms import _step_note
    from convlathe.model.document import Operation, ProjectTool
    t = ProjectTool("t1", 1, kind="turn_od", nose_radius=0.8)
    op = Operation("r", "rough_turn", tool_id="t1", params={"direction": "x", "doc": 50.0})
    s = _step_note(op, t, Units.MM)
    assert "distance along Z" in s and "usable end edge" in s and "limited to" in s
    op.params["direction"] = "z"
    op.params["doc"] = 0.5
    assert "change in diameter" in _step_note(op, t, Units.MM)


def _rough_selected(w):
    w.quick_turn(28.0, 0.0, -40.0, 32.0, "od")
    rough = next(o for o in w.doc.job.operations if o.type == "profile")     # R6: one OD Profile
    w.select("op", rough.id)
    return rough


def test_pending_entry_visible_and_generate_resolves(window, monkeypatch):
    from PyQt5.QtWidgets import QLineEdit
    w = window
    rough = _rough_selected(w)
    field = w.form.widget().findChild(QLineEdit, "f:doc")
    field.setText("-")                                   # incomplete: kept local
    field.textEdited.emit("-")
    w.form.flush_pending()
    w._poll_pending()
    assert w._pending_n == 1 and "1 unfinished entry in the form" in w.steps.hint.text()
    asked = []
    monkeypatch.setattr(w, "_ask_pending", lambda items: asked.append(items) or "correct")
    before = w.post_rev
    w.generate(want_post=True)
    assert asked and w.post_rev == before               # nothing generated; field focused
    monkeypatch.setattr(w, "_ask_pending", lambda items: "revert")
    res = w.generate(want_post=True)
    assert res is not None and w.form.pending_items() == []
    assert rough.params["rough"]["doc"] == w.doc.job.operation(rough.id).params["rough"]["doc"]


def test_committed_edit_marks_review_and_ngc_previous(window):
    w = window
    rough = _rough_selected(w)
    res = w.generate(want_post=True)
    assert res.decision is not None
    assert "Previous revision" not in w.ngc.info.text() and not w.review.banner.isVisibleTo(w.review)
    w.doc.edit("doc", lambda j: j.operation(rough.id).params.__setitem__("doc", 0.7))
    assert "Previous revision" in w.ngc.info.text()
    assert w.review.banner.isVisibleTo(w.review) and "Previous revision" in w.review.banner.text()
    shown = []
    w.ngc.show_move = lambda mid, cycle=None: shown.append(mid)
    if w._seq is not None and w._seq.spans:
        w._seek(0)
        assert shown == [] or shown == [None]           # cross-highlight suspended
    w.generate(want_post=True)
    assert "Previous revision" not in w.ngc.info.text() and not w.review.banner.isVisibleTo(w.review)


def test_stage_summary_names_missing_tool():
    from convlathe.gui.quick import inherited_tool
    from convlathe.gui.workspace import stage_summary
    from convlathe.model.document import Job, Operation, ProjectTool
    j = Job()
    j.tools = [ProjectTool("t1", 1)]
    j.operations = [Operation("a", "rough_turn", tool_id="t1"), Operation("b", "finish"),
                    Operation("c", "quick_moves"), Operation("d", "event")]
    assert stage_summary(j) == "4 operations · 1 needs a tool"
    assert inherited_tool(j, j.operations[2]).number == 1
    j.operations[1].tool_id = "t1"
    assert stage_summary(j) == "4 operations · ready to generate"


def test_cycle_result_shown_beside_selector(window):
    from PyQt5.QtWidgets import QLabel
    w = window
    assert w.open_path("examples/two-start.json")
    op = next(o for o in w.doc.job.operations if o.type == "thread")
    w.select("op", op.id)
    w.generate(want_post=True)
    lab = w.form.widget().findChild(QLabel, "cycleResult")
    assert lab is not None and lab.text().startswith("Auto → G33")
    w.doc.edit("rpm", lambda j: j.operation(op.id).params.__setitem__("rpm", 200))
    lab = w.form.widget().findChild(QLabel, "cycleResult")
    assert lab.text().startswith("Result: Generate")      # an older revision's result is not shown
