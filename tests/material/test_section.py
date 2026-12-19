from convlathe.material import CellState, Section, contact_regions
from convlathe.model.document import Feature, Job, Operation, ProjectTool, Setup
from convlathe.plan.moves import Move, MoveKind, Plan
from convlathe.profiles import INDUSTRY_ZX
from convlathe.validation.checks import check_plan

IN = 25.4


def bar(d=32.0, length=60.0):
    return Job(setup=Setup(stock=[{"id": "s", "kind": "od", "d": d, "d_min": 0,
                                   "z_front": 0, "z_back": -length}]))


def od_tool(nr=0.4, **kw):
    return ProjectTool(id="t1", number=1, nose_radius=nr, **kw)


def test_pass_leaves_no_ring_above_nose():
    s = Section.from_setup(bar())
    nr = 0.4
    s.apply([Move(MoveKind.RAPID, (2, 15.6 + nr)), Move(MoveKind.FEED, (-20, 15.6 + nr))], od_tool(nr))
    assert abs(s.radial_extent(-10) - 15.6) < 1e-6
    assert s.state(-10, 15.95) is CellState.AIR
    assert s.radial_extent(-30) == 16.0


def test_rapid_removes_nothing_and_reports():
    s = Section.from_setup(bar())
    c = s.apply([Move(MoveKind.RAPID, (2, 15.0)), Move(MoveKind.RAPID, (-5, 15.0))], od_tool())
    assert c and all(x.kind == "rapid" for x in c)
    assert s.radial_extent(-2) == 16.0


def test_sliver_survives_next_to_thick_hit():
    # thick body to r=10, air gap, then a 0.003 in sliver ring
    s = Section(-20, 20, 0.05)
    s.set_region(-20, 0, 0, 10, CellState.MATERIAL)
    s.set_region(-20, 20, 10, 1e6, CellState.AIR)
    s.set_region(0, 20, 0, 10, CellState.AIR)
    sliver = 0.003 * IN
    s.set_region(-20, 0, 12, 12 + sliver, CellState.MATERIAL)
    c = s.apply([Move(MoveKind.RAPID, (5, 9.0)), Move(MoveKind.RAPID, (-5, 9.0))], od_tool())
    regs = [r for r in contact_regions(c, s.dz) if r.component in ("nose", "edge")]
    depths = sorted(r.max_depth for r in regs)
    assert any(abs(d - sliver) < 1e-6 for d in depths)          # raw, own region
    thin = [r for r in regs if abs(r.max_depth - sliver) < 1e-6][0]
    assert not thin.shown(0.004 * IN)                             # display hides it only


def test_bodies_detach_after_parting():
    job = Job(setup=Setup(blank={"d_outer": 20, "z_front": 0, "z_back": -40}))
    s = Section.from_setup(job)
    blade = ProjectTool(id="p", number=5, kind="part", nose_radius=0.1, width=3.0)
    s.apply([Move(MoveKind.RAPID, (-20, 12)), Move(MoveKind.FEED, (-20, 0.1))], blade)
    st = sorted(b.status for b in s.bodies())
    assert st == ["detached", "held"]
    s.separate_detached()
    assert s.state(-10, 5) is CellState.UNKNOWN


def test_outline_and_thin_lands():
    s = Section.from_setup(bar(20, 30))
    s.set_region(-10, -9, 9.95, 10, CellState.MATERIAL)
    loops = s.outline()
    assert loops[CellState.MATERIAL] and all(len(lp) >= 4 for lp in loops[CellState.MATERIAL])
    s.set_region(-12, -11, 0, 1e6, CellState.AIR)   # cut a gap: thin ring next to nothing
    s.set_region(-12, -11, 9.9, 10, CellState.MATERIAL)
    assert s.thin_lands(0.2)


def test_check_plan_findings():
    job = bar()
    t = od_tool()
    job.tools.append(t)
    job.operations.append(Operation(id="op1", type="rough_turn", tool_id="t1"))
    moves = [Move(MoveKind.RAPID, (5, 20), op_id="op1", move_id="op1:0"),
             Move(MoveKind.RAPID, (-5, 12), op_id="op1", move_id="op1:1"),       # into material
             Move(MoveKind.FEED, (-5, -1), op_id="op1", move_id="op1:2"),        # below centre
             Move(MoveKind.RAPID, (-5, 400), op_id="op1", move_id="op1:3")]      # out of travel
    codes = {f.code: f for f in check_plan(Plan(1, moves), job, INDUSTRY_ZX)}
    assert codes["RAPID_INTO_MATERIAL"].severity.value == "refuse"
    assert "CROSSES_CENTRE" in codes and "OUTSIDE_LIMITS" in codes
    assert "HOLDER_NOT_MODELED" in codes


def test_unknown_rapid_and_residual():
    job = Job(setup=Setup(stock=[{"id": "s", "kind": "od", "d": 32, "z_front": 0, "z_back": -60}]))
    job.tools.append(od_tool())
    job.features.append(Feature(id="f1", kind="span", params={"d": 28, "z_front": 0, "z_back": -20}))
    job.operations.append(Operation(id="op1", type="rough_turn", tool_id="t1", feature_ids=["f1"],
                                    params={"leave_radial": 0.2}))
    moves = [Move(MoveKind.RAPID, (5, 20), op_id="op1"),
             Move(MoveKind.RAPID, (-10, 14), op_id="op1")]   # inside unknown (no d_min)
    codes = {f.code for f in check_plan(Plan(1, moves), job, INDUSTRY_ZX)}
    assert "RAPID_UNCHECKED" in codes
    job.setup.stock[0]["d_min"] = 0
    moves = [Move(MoveKind.RAPID, (2, 17), op_id="op1"),
             Move(MoveKind.FEED, (-20, 15.4), op_id="op1")]
    fs = {f.code: f for f in check_plan(Plan(1, [moves[0], Move(MoveKind.FEED, (2, 15.9), op_id="op1"),
                                                  Move(MoveKind.FEED, (-20, 15.9), op_id="op1")]),
                                         job, INDUSTRY_ZX)}
    assert fs["RESIDUAL_STOCK"].severity.value == "info"


def test_bore_reach_and_entry():
    job = bar(40, 60)
    job.setup.stock.append({"id": "b", "kind": "id", "d": 10, "d_max": 20, "z_front": 0, "z_back": -60})
    job.tools.append(ProjectTool(id="b1", number=3, kind="bore", nose_radius=0.2, reach=20, min_bore=16))
    job.operations.append(Operation(id="op2", type="rough_turn", tool_id="b1", params={"side": "id"}))
    moves = [Move(MoveKind.RAPID, (5, 4), op_id="op2"),
             Move(MoveKind.FEED, (-30, 4.5), op_id="op2")]
    codes = {f.code for f in check_plan(Plan(1, moves), job, INDUSTRY_ZX)}
    assert {"BEYOND_REACH", "BORE_TOO_SMALL"} <= codes


def test_x_layers_leave_no_ribs():
    # radial (X) plunges 2 mm apart with a 0.4 mm nose: the end edge clears between them
    s = Section.from_setup(bar())
    t = od_tool(0.4)
    for z in (-2.0, -4.0, -6.0):
        s.apply([Move(MoveKind.RAPID, (z, 17.0)), Move(MoveKind.FEED, (z, 15.0)),
                 Move(MoveKind.RAPID, (z + 0.5, 17.0))], t)
    for z in (-2.5, -3.0, -3.5, -4.5, -5.5):
        assert s.radial_extent(z) <= 15.0 - 0.4 + 0.05 + 0.3, z


def test_facing_pass_no_false_holder_contact():
    job = Job(setup=Setup(blank={"d_outer": 50, "z_front": 0.25, "z_back": -40}))
    s = Section.from_setup(job)
    c = s.apply([Move(MoveKind.RAPID, (0.4, 27)), Move(MoveKind.FEED, (0.4, 0.0))], od_tool())
    assert not [x for x in c if x.component == "holder"]


def test_id_residual_side_from_feature():
    job = bar(40, 60)
    job.setup.stock.append({"id": "b", "kind": "id", "d": 20, "d_max": 40, "z_front": 0, "z_back": -60})
    job.tools.append(ProjectTool(id="b1", number=3, kind="bore", nose_radius=0.4))
    job.features.append(Feature(id="f", kind="span", side="id", params={"d": 20, "z_front": 0, "z_back": -20}))
    job.operations.append(Operation(id="op", type="finish", tool_id="b1", feature_ids=["f"]))
    moves = [Move(MoveKind.RAPID, (2, 9.6), op_id="op"), Move(MoveKind.FEED, (-20, 10.4), op_id="op")]
    codes = {f.code for f in check_plan(Plan(1, moves), job, INDUSTRY_ZX)}
    assert "RESIDUAL_STOCK" not in codes
