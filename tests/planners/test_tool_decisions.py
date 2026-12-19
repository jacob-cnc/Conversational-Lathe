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


# LinuxCNC 2.9.10 / 2.9.6 configs/sim/lathe.tbl Q1-4: one 60 deg wedge (local I95 J155)
SIM_LATHE_TBL = """T1 P1 D0.100000 Z+0.100000 I+95.000000 J+155.000000 Q1 ;
T2 P2 D0.100000 I+85.000000 J+25.000000 Q2 ;
T3 P3 D0.100000 I+275.000000 J+335.000000 Q3 ;
T4 P4 D0.100000 I+265.000000 J+205.000000 Q4 ;
"""
# Industry-CAM-Engine tool.tbl (b8b5381): local I95 J175 for both poses
INDUSTRY_TBL = """T1 P1 X+0.000500 Z+0.000000 D0.031400 I95.0 J175.0 Q3 ;ice=2|type=boring_bar|insert=CCMT|desc=
T4 P4 X+0.000000 Z+0.000000 D0.032000 I95.0 J175.0 Q2 ;ice=2|type=turning_rh|insert=CNMG|desc=
"""


def _trails_and_rises(t, f, b):
    """Both edges run away from the controlled tip: opposite Z and X signs."""
    tz, tr = t.tip_dir()
    for a in (f, b):
        dz, dr = mounting.edge_direction(a)
        assert dz * tz < 0 and dr * tr < 0, (t.q(), a)


def test_axis_fixtures_q1_to_q4():
    """TE-1 regression: stock LinuxCNC Q1-4 tools, read as AXIS values."""
    from convlathe.tools import tooltable
    for e in tooltable.parse(SIM_LATHE_TBL).entries:
        t = tooltable.to_project_tool(e, angle_convention="axis")
        f, b, known = mounting.axis_angles(t)
        assert known and (f, b) == (t.front_angle, t.back_angle)       # raw values kept
        _trails_and_rises(t, f, b)
        assert mounting.unmount(f, b, *mounting.pose(t)) == (95.0, 155.0)
        assert mounting.check(t) is None


def test_industry_local_to_axis_and_back():
    """Codex table: Industry Q3 I95 J175 = AXIS I275 J355; Q2 = AXIS I85 J5."""
    from convlathe.tools import tooltable
    from convlathe.profiles import INDUSTRY_ZX
    tab = tooltable.parse(INDUSTRY_TBL)
    got = {}
    for e in tab.entries:
        t = tooltable.to_project_tool(e)
        assert t.extra["angle_convention"] == "industry-local" and (t.front_angle, t.back_angle) == (95.0, 175.0)
        f, b, known = mounting.axis_angles(t)
        got[t.q()] = (f, b)
        _trails_and_rises(t, f, b)
        # writing back to an Industry table returns the raw local values
        w = tooltable.entry_from_project_tool(t, INDUSTRY_ZX).words
        assert (w["I"], w["J"]) == (95.0, 175.0)
    assert got == {3: (275.0, 355.0), 2: (85.0, 5.0)}
    for q, axis in {1: (95.0, 175.0), 2: (85.0, 5.0), 3: (275.0, 355.0), 4: (265.0, 185.0)}.items():
        assert tuple(mounting.local_to_axis(a, q) for a in (95, 175)) == axis
        assert tuple(mounting.axis_to_local(a, q) for a in axis) == (95.0, 175.0)
    # an editor/catalog tool (AXIS) written to the Industry table converts to local
    bar = ProjectTool("b", 1, kind="bore", front_angle=275, back_angle=355, extra={"angle_convention": "axis"})
    w = tooltable.entry_from_project_tool(bar, INDUSTRY_ZX).words
    assert (w["I"], w["J"]) == (95.0, 175.0)


def test_unknown_convention_stays_provisional():
    t = ProjectTool("b", 1, kind="bore", front_angle=95, back_angle=175)      # e.g. an older saved job
    f, b, known = mounting.axis_angles(t)
    assert not known and (f, b) == (95.0, 175.0)
    assert "unknown" in mounting.check(t)
    from convlathe.tools.edges import end_edge
    assert "I/J" not in str(vars(end_edge(t)))
    wrong = ProjectTool("b", 1, kind="bore", front_angle=85, back_angle=5, extra={"angle_convention": "axis"})
    assert "RH OD" in mounting.check(wrong) and "I275/J355" in mounting.check(wrong)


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
