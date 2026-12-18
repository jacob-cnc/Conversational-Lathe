"""Codex TE-1..TE-5 tool decisions (light)."""

import json

from convlathe.material.section import Section
from convlathe.model.document import Feature, Job, Operation, ProjectTool
from convlathe.plan.moves import Purpose
from convlathe.planners import PlanContext, get_planner
from convlathe.profiles import INDUSTRY_ZX
from convlathe.tools import kinds, library, mounting
from convlathe.tools.face_blade import FaceBlade


def _face_job(tool, depth=5.0):
    j = Job()
    j.setup.blank = {"d_outer": 80, "d_inner": 0, "z_front": 0.0, "z_back": -60}
    j.tools = [tool]
    j.features = [Feature("g", "groove", side="face",
                          params={"z_face": 0, "depth": depth, "d_inner": 40, "d_outer": 46})]
    return j


def _plan(j, op):
    sec = Section.from_setup(j)
    res = get_planner(op.type).plan(op, PlanContext(j, INDUSTRY_ZX, material=sec, tool=j.tool(op.tool_id)))
    return res, sec


def test_face_groove_references_make_one_groove():
    """TE-2: 3 mm blade, unequal corners; inner Ø40 / center Ø43 / outer Ø46."""
    states = []
    for ref, q, d in (("inner", 2, 40.0), ("center", 7, 43.0), ("outer", 3, 46.0)):
        t = ProjectTool("f", 1, kind="groove_face", nose_radius=0.2, width=3.0, orientation=q, reach=8,
                        extra={"face_ref": ref, "corner_radii": [0.2, 0.4]})
        j = _face_job(t)
        res, sec = _plan(j, Operation("o", "groove", tool_id="f", feature_ids=["g"]))
        cut = [m for m in res.moves if m.purpose is Purpose.CUT]
        cz, cr = FaceBlade.of(t).controlled_point(cut[-1].end)
        assert abs(2 * cr - d) < 1e-9 and abs(cz + 5.0) < 1e-9
        sec.apply(res.moves, t)
        states.append([sec.state(-1.0, r).name for r in (19.9, 20.05, 21.5, 22.7, 22.95, 23.1)]
                      + [sec.state(-4.97, r).name for r in (19.9, 20.15, 21.5, 22.7, 22.85, 23.1)])
    assert states[0] == states[1] == states[2]
    assert states[0][:6] == ["MATERIAL", "AIR", "AIR", "AIR", "AIR", "MATERIAL"]
    # unequal corners: the outer (0.4) corner leaves material where the inner (0.2) does not
    assert states[0][6:] == ["MATERIAL", "AIR", "AIR", "AIR", "MATERIAL", "MATERIAL"]


def test_penetration_capacity():
    """TE-3: known insufficient capacity refuses; unknown is reported, not required."""
    t = ProjectTool("f", 1, kind="groove_face", nose_radius=0.2, width=3.0, reach=4.0)
    res, _ = _plan(_face_job(t), Operation("o", "groove", tool_id="f", feature_ids=["g"]))
    assert any(f.code == "BLADE_CAPACITY" for f in res.findings) and not res.moves
    t.reach = None
    res, _ = _plan(_face_job(t), Operation("o", "groove", tool_id="f", feature_ids=["g"]))
    assert any(f.code == "BLADE_CAPACITY_UNCHECKED" for f in res.findings) and res.moves
    j = Job()
    j.setup.blank = {"d_outer": 40, "d_inner": 0, "z_front": 0.5, "z_back": -80}
    j.tools = [ProjectTool("p", 3, kind="part", nose_radius=0.1, width=2.5, extra={"groove_depth": 12.0})]
    res, _ = _plan(j, Operation("p", "part", tool_id="p", params={"z": -50}))
    bad = [f for f in res.findings if f.code == "BLADE_CAPACITY"]
    assert bad and "ΔØ" in bad[0].message          # 20 mm radius from the OD to centre > 12


def test_effective_tool_drops_other_kinds_fields():
    """TE-4: a stale groove width has no effect on a turning tool."""
    t = ProjectTool("t", 1, kind="turn_od", nose_radius=0.8, width=3.0, extra={"face_ref": "outer", "holder": {}})
    e = kinds.effective(t)
    assert e.width is None and "face_ref" not in e.extra and "holder" in e.extra
    assert t.width == 3.0 and kinds.stale_fields(t) == ["width", "face_ref"]
    from convlathe.material.cutter import cutter_for
    assert [c.name for c in cutter_for(t).components] == [c.name for c in
                                                          cutter_for(ProjectTool("u", 2, nose_radius=0.8)).components]


def test_mounted_angles_rh_lh_od_id():
    """TE-1: LinuxCNC clockwise-from-Z+ angles for each pose."""
    assert mounting.mount(95, 175, False, False) == (95.0, 175.0)
    assert mounting.mount(95, 175, True, False) == (85.0, 5.0)
    assert mounting.mount(95, 175, False, True) == (265.0, 185.0)
    assert mounting.mount(95, 175, True, True) == (275.0, 355.0)
    for pose in ((False, False), (True, False), (False, True), (True, True)):
        assert mounting.unmount(*mounting.mount(93, 148, *pose), *pose) == (93.0, 148.0)
    imported = ProjectTool("b", 1, kind="bore", front_angle=95, back_angle=175)   # Industry-style RH pose
    assert "I265/J185" in mounting.check(imported)
    assert mounting.check(ProjectTool("b", 1, kind="bore", front_angle=265, back_angle=185)) is None
    assert mounting.check(ProjectTool("l", 1, hand="left", front_angle=85, back_angle=5)) is None


def test_library_precedence(tmp_path, monkeypatch):
    """TE-5: override > controller > selected > default snapshot > cache; no offsets."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    monkeypatch.delenv("CONVLATHE_TOOL_TABLE", raising=False)
    monkeypatch.setattr(library, "CONTROLLER_TABLES", ())
    assert library.resolve() is None
    tools = [ProjectTool("a", 4, nose_radius=0.8, insert="CNMG432")]
    library.save_snapshot(tools, library.cache_path(), source="test")
    assert library.resolve().kind == "cache"
    snap = library.save_snapshot(tools, library.default_snapshot(), source="test")
    assert snap["profile"] == "industry-zx" and library.resolve().kind == "default-snapshot"
    sel = tmp_path / "repo" / "tool-library.json"
    library.save_snapshot([ProjectTool("b", 7, nose_radius=0.4)], sel)
    assert library.resolve(selected=str(sel)).tools[0]["number"] == 7
    tbl = tmp_path / "tool.tbl"
    tbl.write_text("T2 P2 X+0.01 Z+0.0 D0.0313 I95 J175 Q2 ;ice=2|type=turning_rh|insert=CNMG|desc=x\n")
    monkeypatch.setenv("CONVLATHE_TOOL_TABLE", str(tbl))
    src = library.resolve(selected=str(sel))
    assert src.kind == "override" and src.tools[0]["number"] == 2
    assert not any("offset" in k or "wear" in k for k in src.tools[0])
    bad = json.loads(sel.read_text())
    bad["tools"][0]["x_offset"] = 1.0
    sel.write_text(json.dumps(bad))
    monkeypatch.delenv("CONVLATHE_TOOL_TABLE")
    assert library.resolve(selected=str(sel)).kind == "default-snapshot"    # offsets refused, skipped
