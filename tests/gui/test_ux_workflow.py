"""UX workstream B: ΔØ units, presets, live tables, finding timing, Review.
Light offscreen checks only."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from convlathe.model.document import Job, Operation  # noqa: E402
from convlathe.units import Kind, Units, from_internal, to_internal  # noqa: E402
from convlathe.validation.findings import Finding, Severity  # noqa: E402

IN = 25.4
_APP = None


def test_diametral_depth_acceptance_numbers():
    # 0.0500 in radial DOC in an existing job reopens as 0.1000 ΔØ, same motion
    assert abs(from_internal(0.05 * IN, Kind.DIAMETRAL_DEPTH, Units.INCH) - 0.1) < 1e-12
    # X allowance 0.0100 Ø -> radial leave 0.0050; max DOC 0.1000 ΔØ -> 0.0500 radial
    assert abs(to_internal(0.01, Kind.DIAMETRAL_DEPTH, Units.INCH) - 0.005 * IN) < 1e-12
    assert abs(to_internal(0.1, Kind.DIAMETRAL_DEPTH, Units.INCH) - 0.05 * IN) < 1e-12
    # diameters are never doubled; inch <-> mm round trip
    assert from_internal(25.4, Kind.DIAMETER, Units.INCH) == 1.0
    mm = to_internal(0.3, Kind.DIAMETRAL_DEPTH, Units.MM)
    assert abs(from_internal(mm, Kind.DIAMETRAL_DEPTH, Units.INCH) * IN - 0.3) < 1e-12


def test_schema_and_setup_sheet_agree_on_diametral_keys():
    pytest.importorskip("PyQt5")
    from convlathe.gui import schema
    from convlathe.units import diametral_keys
    for t, fs in schema.OP_SCHEMAS.items():
        assert {f.key for f in fs if f.kind is Kind.DIAMETRAL_DEPTH} == set(diametral_keys(t))
    face = schema.op_schema("groove", "face")
    assert {f.key for f in face if f.kind is Kind.DIAMETRAL_DEPTH} == set(diametral_keys("groove", "face"))
    assert schema.feature_label("span", "od") == "Straight OD"
    assert schema.feature_label("span", "id") == "Straight bore"


def test_acceptance_case_plans_to_rough_target():
    """OD 1.5 -> 1.25 in, X allowance 0.0100 Ø, DOC 0.1000 ΔØ."""
    pytest.importorskip("PyQt5")
    from convlathe.api import quick_journal
    from convlathe.gui import api
    from convlathe.profiles import INDUSTRY_ZX
    job = Job(units=Units.INCH)
    ids = quick_journal(job, 1.25 * IN, 0.0, -1.0 * IN, 1.5 * IN)
    rough = job.operation(ids["rough"])
    rough.params["leave_radial"] = to_internal(0.01, Kind.DIAMETRAL_DEPTH, Units.INCH)
    rough.params["doc"] = to_internal(0.1, Kind.DIAMETRAL_DEPTH, Units.INCH)
    rough.params["leave_axial"] = 0.0
    svc = api.Services()
    if not svc.plan_job.available:
        pytest.skip("job planner not available")
    res = api.generate(svc, job, INDUSTRY_ZX, None, want_post=False)
    nr = job.tool(rough.tool_id).nose_radius
    cuts = [m for m in res.plan.moves if m.op_id == rough.id and m.is_motion() and m.kind.value == "feed"]
    deepest_d = 2 * (min(m.end[1] for m in cuts) - nr) / IN
    # rough.py pads the envelope by 0.005 mm radial (chord/grid cover)
    assert abs(deepest_d - 1.26) < 2 * 0.006 / IN
    levels = sorted({round(m.end[1], 6) for m in cuts if abs(m.end[1] - m.start[1]) < 1e-9}, reverse=True) \
        if hasattr(cuts[0], "start") else []
    for a, b in zip(levels, levels[1:]):
        assert a - b <= 0.05 * IN + 1e-6


def test_presets_round_trip_and_side_conversion():
    pytest.importorskip("PyQt5")
    from convlathe.gui import quick
    from convlathe.model.document import ProjectTool
    job = Job()
    job.tools += [ProjectTool(id="t1", number=1, kind="turn_od"), ProjectTool(id="t3", number=3, kind="bore")]
    op = quick.new_operation(job, "od_rough")
    assert op.type == "rough_turn" and op.params["side"] == "od" and op.tool_id == "t1"
    again = Operation.from_dict(op.to_dict())
    assert quick.op_label(again) == "Rough OD"
    quick.convert_side(job, op.id, "id")              # UXB-Q6: tool kept until accepted
    assert op.extra["preset"] == "id_rough" and op.tool_id == "t1" and op.name == "Rough bore"
    assert op.params["doc"] == 0.5                      # untouched default follows the preset
    assert "bore" in quick.tool_mismatch(job, op)
    assert quick.conversion_tool(job, op, "id").id == "t3"
    quick.convert_side(job, op.id, "od")
    quick.convert_side(job, op.id, "id", "t3")          # "Convert to ID and use T3"
    assert op.tool_id == "t3" and not quick.tool_mismatch(job, op)
    job.tools[1].min_bore = 30.0
    from convlathe.model.document import Feature
    job.features.append(Feature(id="f1", kind="span", side="id", params={"d": 20.0, "z_front": 0, "z_back": -50}))
    op.feature_ids = ["f1"]
    job.tools[1].reach = 40.0
    probs = quick.tool_problems(job, op)
    assert any("bore of at least" in p for p in probs) and any("reaches" in p for p in probs)
    fams = dict(quick.family_presets({"face", "rough_turn"}))
    assert all(not ok for p, ok in fams["Drilling"])
    assert [f for f, _ in quick.family_presets()][:3] == ["Facing", "OD turning", "ID turning"]


def _f(code, sev="warning", op_id=None):
    return Finding(code, Severity(sev), code.lower(), op_id=op_id)


def test_finding_timing_and_review_split():
    pytest.importorskip("PyQt5")
    from convlathe.gui.panels import group_by_cause, visible_findings
    job = Job()
    job.operations.append(Operation(id="o1", type="face", tool_id="t1"))
    fs = [_f("NO_STOCK", "info"), _f("POST_CAPABILITY_UNQUALIFIED", "info"),
          _f("THREAD_TARGET_UNQUALIFIED", "info"),
          _f("DEPTH_SCHEDULE", op_id="o1"), _f("RAPID_INTO_MATERIAL", "refuse", op_id="o2"),
          _f("DEPTH_SCHEDULE", op_id="o2"), _f("HOLDER_CONTACT", "warning", op_id="o2")]
    rows, hints, review, hidden = visible_findings(fs, job)
    assert [f.code for f in rows] == ["RAPID_INTO_MATERIAL"] and hidden == 3   # estimated contact waits
    assert [f.code for f in hints] == ["NO_STOCK"]
    assert {f.code for f in review} == {"POST_CAPABILITY_UNQUALIFIED", "THREAD_TARGET_UNQUALIFIED"}
    rows, *_ = visible_findings(fs, job, touched={"t1"})       # the tool of o1 was edited
    assert {f.op_id for f in rows} == {"o1", "o2"}
    rows, _, _, hidden = visible_findings(fs, job, generated=True)
    assert len(rows) == 4 and hidden == 0
    from convlathe.gui.panels import certainty
    assert [certainty(f) for f in rows if f.code in ("RAPID_INTO_MATERIAL", "HOLDER_CONTACT")] == \
        ["confirmed", "estimated"]
    groups = group_by_cause(rows)
    assert groups[0][0] == "RAPID_INTO_MATERIAL" and [len(g[2]) for g in groups if g[0] == "DEPTH_SCHEDULE"] == [2]


@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("PyQt5")
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from PyQt5.QtCore import QSettings
    from PyQt5.QtWidgets import QApplication
    global _APP
    _APP = QApplication.instance() or QApplication([])      # keep a reference: Qt aborts without one
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    yield w
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.close()


def test_quiet_start_then_generate_and_review(window):
    w = window
    w._request_preview()
    assert w.findings.tree.topLevelItemCount() == 0          # nothing before the operator acts
    w.quick_turn(28.0, 0.0, -40.0, 32.0, "od")
    res = w.generate(want_post=True)
    if res.post is None:
        pytest.skip("post not available")
    codes = {f.code for f in w.findings._findings}
    shown = [w.findings.tree.topLevelItem(i).toolTip(0) for i in range(w.findings.tree.topLevelItemCount())]
    assert not any("POST_CAPABILITY_UNQUALIFIED" in t for t in shown)
    s = w.review.summary
    assert s["program"]["lines"] > 0
    if "POST_CAPABILITY_UNQUALIFIED" in codes:
        caps = {r.cap: r for r in s["capabilities"]}
        assert "feed_per_rev" in caps and "encoder" in caps["feed_per_rev"].note


def test_vertex_table_live_blank_incomplete_paste_undo(window):
    from PyQt5.QtWidgets import QApplication
    from convlathe.gui.forms import VertexTable
    w = window
    w._tree_request("add_feature", "profile")
    fid = w.sel[1]
    vt = w.form.widget().findChild(VertexTable)
    undo0 = len(w.doc.svc._undo)
    # multirow paste with a blank row in the middle: one commit, blank ignored
    vt.paste_text("0\t10\n\n-5\t14\tC0.5\n-12\t20\n", row=0, col=0)
    QApplication.processEvents()
    verts = w.doc.job.feature(fid).params["vertices"]
    assert [v["d"] for v in verts] == [10.0, 14.0, 20.0] and verts[1]["corner"]["size"] == 0.5
    assert len(w.doc.svc._undo) == undo0 + 1
    assert vt.table.rowCount() == 5 and not any(vt._texts(4))    # trailing entry row kept
    # an incomplete row stays local, nothing committed, widget not rebuilt
    vt = w.form.widget().findChild(VertexTable)
    r = vt.table.rowCount() - 1
    vt.table.item(r, 0).setText("-20")
    vt.commit()
    assert len(w.doc.job.feature(fid).params["vertices"]) == 3 and "incomplete" in vt.status.text()
    vt.table.item(r, 1).setText("22")
    vt.commit()
    assert len(w.doc.job.feature(fid).params["vertices"]) == 4
    assert w.form.widget().findChild(VertexTable) is vt              # live edit kept the table


def test_param_field_live_merges_one_undo(window):
    from PyQt5.QtWidgets import QLineEdit
    w = window
    w.quick_turn(28.0, 0.0, -40.0, None, "od")
    op = w.doc.job.operations[0]
    w.select("op", op.id, from_view=True)
    field = w.form.widget().findChild(QLineEdit, "f:leave_radial")
    pf = field.parent()
    n = len(w.doc.svc._undo)
    for txt in ("0", "0.", "0.4"):
        field.setText(txt)
        field.textEdited.emit(txt)
        pf._flush()
    field.editingFinished.emit()
    assert abs(w.doc.job.operation(op.id).params["leave_radial"] - 0.2) < 1e-9   # 0.4 Ø = 0.2 radial
    assert len(w.doc.svc._undo) == n + 1


def test_tables_commit_independent_rows_and_never_bridge(window):
    from convlathe.gui.forms import StockTable, VertexTable
    w = window
    w._tree_request("add_feature", "profile")
    fid = w.sel[1]
    vt = w.form.widget().findChild(VertexTable)
    vt.paste_text("0\t10\n-5\t14\n-12\t20\n", row=0, col=0)
    # existing row 2 made invalid: keeps its last value, others still commit
    vt.table.item(1, 1).setText("1x")
    vt.table.item(2, 1).setText("22")
    vt.commit()
    assert [v["d"] for v in w.doc.job.feature(fid).params["vertices"]] == [10.0, 14.0, 22.0]
    vt.table.item(1, 1).setText("14")
    # new unfinished row inserted mid-chain, then a new complete row after it: held
    vt.table.setCurrentCell(3, 0)
    vt.insert_row()
    vt.table.item(3, 0).setText("-20")
    vt.table.item(4, 0).setText("-30")
    vt.table.item(4, 1).setText("30")
    vt.commit()
    assert [v["z"] for v in w.doc.job.feature(fid).params["vertices"]] == [0.0, -5.0, -12.0]
    assert "waits" in vt.status.text()
    vt.table.item(3, 1).setText("25")
    vt.commit()
    assert [v["z"] for v in w.doc.job.feature(fid).params["vertices"]] == [0.0, -5.0, -12.0, -20.0, -30.0]
    # split into a new named chain, operations flagged for reassignment
    w.doc.edit("op", lambda j: j.operations.append(Operation(id="o9", type="finish", name="Fin",
                                                               feature_ids=[fid])))
    w.select("feature", fid, from_view=True)
    w.form._split_profile(fid, 3)
    feats = [f for f in w.doc.job.features if f.kind == "profile"]
    assert len(feats) == 2 and len(feats[0].params["vertices"]) == 3 and feats[1].name.endswith("2")
    w.select("feature", feats[1].id, from_view=True)
    from PyQt5.QtWidgets import QPushButton
    w.form.widget().findChild(QPushButton, "split_assign").click()
    assert feats[1].id in w.doc.job.operation("o9").feature_ids

    w.select("job", None, from_view=True)
    st = w.form.widget().findChild(StockTable)
    st.paste_text("od\t32\t0\t-40\nod\t\t0\n", row=0, col=0)     # second row incomplete
    assert len(w.doc.job.setup.stock) == 1


def test_contour_xz_allowance_and_face_groove_allowance():
    from convlathe.api import quick_journal
    from convlathe.geometry.part import op_allowance
    from convlathe.gui import api
    from convlathe.profiles import INDUSTRY_ZX
    job = Job()
    ids = quick_journal(job, 20.0, 0.0, -20.0, 30.0)
    job.operations = [Operation(id="c1", type="rough_contour", tool_id=job.tools[0].id,
                                feature_ids=[ids["feature"]],
                                params={"doc": 1.0, "allowance": "xz", "leave_radial": 0.3,
                                        "leave_axial": 0.05, "feed": 0.2})]
    svc = api.Services()
    if not svc.plan_job.available:
        pytest.skip("job planner not available")
    res = api.generate(svc, job, INDUSTRY_ZX, None, want_post=False)
    nr = job.tools[0].nose_radius
    cuts = [m for m in res.plan.moves if m.op_id == "c1" and m.kind.value == "feed"]
    assert abs(min(m.end[1] for m in cuts) - nr - (10.0 + 0.3)) < 0.01      # X allowance on the cylinder
    assert op_allowance(job.operations[0]) == (0.3, 0.05)
    assert op_allowance(Operation(id="x", type="rough_contour", params={"leave": 0.2})) == (0.2, 0.2)
    g = Operation(id="g", type="groove", params={"leave_floor": 0.1, "leave_wall": 0.3})
    assert op_allowance(g, "od") == (0.1, 0.3) and op_allowance(g, "face") == (0.3, 0.1)
