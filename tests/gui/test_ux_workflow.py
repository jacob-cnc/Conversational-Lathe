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
    quick.convert_side(job, op.id, "id")
    assert op.extra["preset"] == "id_rough" and op.tool_id == "t3" and op.name == "Rough bore"
    assert not quick.tool_mismatch(job, op)
    op.tool_id = "t1"
    assert "bore" in quick.tool_mismatch(job, op)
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
          _f("DEPTH_SCHEDULE", op_id="o1"), _f("RAPID_INTO_MATERIAL", "refuse", op_id="o2"),
          _f("DEPTH_SCHEDULE", op_id="o2")]
    rows, hints, review, hidden = visible_findings(fs, job)
    assert [f.code for f in rows] == ["RAPID_INTO_MATERIAL"] and hidden == 2
    assert [f.code for f in hints] == ["NO_STOCK"] and [f.code for f in review] == ["POST_CAPABILITY_UNQUALIFIED"]
    rows, *_ = visible_findings(fs, job, touched={"t1"})       # the tool of o1 was edited
    assert {f.op_id for f in rows} == {"o1", "o2"}
    rows, _, _, hidden = visible_findings(fs, job, generated=True)
    assert len(rows) == 3 and hidden == 0
    groups = group_by_cause(rows)
    assert groups[0][0] == "RAPID_INTO_MATERIAL" and len(groups[1][2]) == 2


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
