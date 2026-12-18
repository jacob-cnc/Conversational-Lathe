"""Tool editor, insert catalog, Q choices and tool graphic (UX12-UX16). Light."""

import os

import pytest

from convlathe.model.document import ProjectTool
from convlathe.tools import inserts
from convlathe.tools.orientation import q_choices, tip_vector


def _tool(kind, **kw):
    d = inserts.tool_data_from_template(inserts.template_for(kind))
    d.update(kw)
    return ProjectTool.from_dict({**d, "id": "t", "number": 1})


def test_insert_codes_use_their_own_system():
    a = inserts.parse("CNMG432")
    assert a.system == "ansi" and abs(a.ic - 12.7) < 1e-6 and abs(a.nose_radius - 0.79375) < 1e-6
    m = inserts.parse("CNMG120408")
    assert m.system == "iso" and abs(m.ic - 12.7) < 1e-6 and m.nose_radius == 0.8
    assert inserts.parse("CNMG").system == "shape-only"
    assert inserts.parse("16ER AG60") is None
    v = inserts.catalog_values("MVJNR")
    assert (v["front_angle"], v["back_angle"]) == (93.0, 128.0)


def test_q_choices_follow_codex_table():
    assert q_choices("turn_od", "right")[0] == 2 and q_choices("turn_od", "left")[0] == 1
    assert q_choices("bore", "right")[0] == 3 and q_choices("bore", "left")[0] == 4
    assert [q_choices("groove_od", None, r)[0] for r in ("back", "front", "center")] == [2, 1, 6]
    assert [q_choices("groove_id", None, r)[0] for r in ("back", "front", "center")] == [3, 4, 8]
    assert q_choices("drill")[0] == 7
    sug, common, adv = q_choices("part")
    assert sorted(common + adv) == list(range(10))


def test_templates_one_per_kind_without_numbers_or_offsets():
    tpls = inserts.load_templates()
    kinds = {t["kind"] for t in tpls}
    assert len(kinds) == 10 and "custom" not in kinds
    forms = {t.get("extra", {}).get("thread_form") for t in tpls}
    assert {"iso_metric", "unified", "acme", "trapezoidal", "npt"} <= forms        # TE-6
    shapes = {t.get("extra", {}).get("blade_shape") for t in tpls}
    assert {"square", "full_radius", "custom"} <= shapes
    for t in tpls:
        assert "number" not in t and not any("offset" in k or "wear" in k for k in t)


def test_catalog_keeps_edits_until_reviewed():
    t = _tool("turn_od")
    pytest.importorskip("PyQt5")
    from convlathe.gui.tool_editor import set_value
    set_value(t, "nose_radius", 0.4)
    vals = inserts.catalog_values("MCLNR", "CNMG432")
    assert [c[0] for c in inserts.conflicts(t, vals)] == ["nose_radius"]
    inserts.apply_values(t, vals, replace_edited=False)
    assert t.nose_radius == 0.4
    assert inserts.reset_field(t, "nose_radius") and abs(t.nose_radius - 0.7938) < 1e-3


@pytest.mark.parametrize("kind", ["turn_od", "bore", "groove_od", "groove_id", "groove_face",
                                  "part", "drill", "thread_od", "thread_id", "form"])
def test_preview_marks_the_posted_controlled_point(kind):
    from convlathe.gui.tool_preview import tool_geometry
    t = _tool(kind)
    g = tool_geometry(t)
    nose = next(m for m in g.markers if m.kind == "nose").at
    tip = next(m for m in g.markers if m.kind == "tip").at
    tz, tr = tip_vector(t.q())
    assert g.q == t.q()
    assert abs(tip[0] - (nose[0] + tz * t.nose_radius)) < 1e-9
    assert abs(tip[1] - (nose[1] + tr * t.nose_radius)) < 1e-9


def test_kind_change_fills_empty_fields_only():
    pytest.importorskip("PyQt5")
    from convlathe.gui.tool_editor import change_kind
    t = _tool("turn_od")
    t.nose_radius = 0.2
    change_kind(t, "bore")
    assert t.nose_radius == 0.2 and t.reach == 50.0 and t.min_bore == 16.0


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_editor_in_window(tmp_path, monkeypatch):
    pytest.importorskip("PyQt5")
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from PyQt5.QtCore import QSettings
    from PyQt5.QtWidgets import QApplication, QComboBox
    app = QApplication.instance() or QApplication([])
    from convlathe.gui.main_window import MainWindow
    from convlathe.gui.tool_preview import ToolPreview
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    try:
        w.tree.request.emit("add_tool", inserts.tool_data_from_template(inserts.template_for("groove_od")))
        w.tree.request.emit("add_tool", "bore")
        assert [t.number for t in w.doc.job.tools] == [1, 2]
        bore = w.doc.job.tools[1]
        assert bore.reach == 50.0                       # blank-by-kind fills from the template
        w.select("tool", bore.id, from_view=True)
        app.processEvents()
        assert w.findChild(ToolPreview) is not None
        q = w.findChild(QComboBox, "f:orientation")
        assert q.itemData(0) is None and "Q3" in q.itemText(0)
        q.setCurrentIndex(q.findData(0))
        q.activated.emit(q.currentIndex())
        assert w.doc.job.tool(bore.id).orientation == 0     # explicit Q0, not Auto
    finally:
        w.doc.svc._saved_digest = w.doc.svc._digest()
        w.close()
