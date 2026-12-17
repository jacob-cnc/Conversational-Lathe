"""Light checks for the W1 planners: schedules, protected intervals, refusals."""

import math

from convlathe.geometry.features import feature_chain
from convlathe.material.section import Section
from convlathe.model.document import Feature, Job, Operation, ProjectTool
from convlathe.plan.moves import Move, MoveKind, Purpose
from convlathe.planners import PlanContext, get_planner
from convlathe.planners._common import depth_schedule
from convlathe.profiles import INDUSTRY_ZX

OD = [{"z": 0, "d": 30}, {"z": -20, "d": 30}, {"z": -20, "d": 40},
      {"z": -30, "d": 40, "arc": {"radius": 5, "ccw": False}}, {"z": -38, "d": 40}, {"z": -50, "d": 40}]
BEAD = [{"z": 0, "d": 30}, {"z": -20, "d": 30, "arc": {"radius": 5, "ccw": True}},
        {"z": -24, "d": 30}, {"z": -50, "d": 30}]


def job(verts=OD, side="od", blank=None):
    j = Job()
    j.setup.blank = blank or {"d_outer": 44, "d_inner": 0, "z_front": 0.5, "z_back": -80}
    j.tools = [ProjectTool("t1", 1, nose_radius=0.8),
               ProjectTool("b1", 5, kind="bore", nose_radius=0.4),
               ProjectTool("g1", 2, kind="groove_od", nose_radius=0.2, width=3.0, lateral=True),
               ProjectTool("p1", 3, kind="part", nose_radius=0.1, width=2.5),
               ProjectTool("d1", 4, kind="drill", diameter=10, point_angle=118)]
    j.features = [Feature("f1", "profile", side=side, params={"vertices": verts})]
    return j


def run(j, op, material=True):
    sec = Section.from_setup(j) if material else None
    return get_planner(op.type).plan(op, PlanContext(j, INDUSTRY_ZX, material=sec, tool=j.tool(op.tool_id))), sec


def min_clearance(moves, pl, nr):
    worst, prev = 1e9, None
    for m in moves:
        if m.end is None:
            continue
        if prev is not None and m.kind is MoveKind.FEED:
            for t in range(11):
                q = (prev[0] + (m.end[0] - prev[0]) * t / 10, prev[1] + (m.end[1] - prev[1]) * t / 10)
                for a, b in zip(pl, pl[1:]):
                    dx, dy = b[0] - a[0], b[1] - a[1]
                    L = dx * dx + dy * dy
                    u = 0 if L == 0 else max(0, min(1, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / L))
                    worst = min(worst, math.hypot(q[0] - a[0] - u * dx, q[1] - a[1] - u * dy) - nr)
        prev = m.end
    return worst


def rapid_hits(sec, moves, tool):
    prev, hits = None, 0
    for m in moves:
        c = sec.apply([m], tool, start=prev)
        prev = m.end if m.end is not None else prev
        hits += sum(1 for x in c if x.kind == "rapid" and x.depth > 0.01)
    return hits


def test_depth_schedules():
    eq, _ = depth_schedule(5.0, 2.0, "equal")
    assert len(eq) == 3 and abs(sum(eq) - 5) < 1e-9 and max(eq) <= 2
    mf, _ = depth_schedule(5.0, 2.0, "max_first")
    assert mf == [2.0, 2.0, 1.0]
    bl, notes = depth_schedule(4.2, 2.0, "max_first", min_doc=0.5)
    assert abs(bl[-1] - bl[-2]) < 1e-9 and notes      # 0.2 last pass balanced
    b2, _ = depth_schedule(4.2, 2.0, "balance_last_two")
    assert b2 == [2.0, 1.1, 1.1]


def test_rough_od_both_directions_safe():
    for direction in ("z", "x"):
        for verts in (OD, BEAD):
            j = job(verts)
            op = Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"],
                           params={"doc": 1.5, "direction": direction})
            res, sec = run(j, op)
            assert res.moves and not [f for f in res.findings if f.severity.value == "refuse"]
            pl = feature_chain(j.features[0]).chain.polyline(0.01)
            assert min_clearance(res.moves, pl, 0.8) > 0.05          # leave kept
            assert rapid_hits(sec.copy(), res.moves, j.tool("t1")) == 0
            assert {m.purpose for m in res.moves} >= {Purpose.CUT, Purpose.LINK, Purpose.EXIT}
            assert all(m.pass_id for m in res.moves if m.purpose is Purpose.CUT)


def test_bead_splits_passes():
    j = job(BEAD)
    res, _ = run(j, Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"], params={"doc": 1.0}))
    # no single cut move spans the bead at Z-20..-24 below its top
    for a, b in zip(res.moves, res.moves[1:]):
        if b.kind is MoveKind.FEED and b.purpose is Purpose.CUT and abs(a.end[1] - b.end[1]) < 1e-9:
            lo, hi = sorted((a.end[0], b.end[0]))
            if lo < -22 < hi:
                assert b.end[1] >= 15.0 + (5 - math.sqrt(21)) + 0.2 + 0.8 - 0.005  # bead top + leave + nose


def test_narrow_recess_reported_as_residual():
    v = OD[:-1] + [{"z": -40, "d": 40}, {"z": -40, "d": 36}, {"z": -41, "d": 36},
                   {"z": -41, "d": 40}, {"z": -50, "d": 40}]
    res, _ = run(job(v), Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"], params={"doc": 1.5}))
    f = next(f for f in res.findings if f.code == "INACCESSIBLE_STOCK")
    assert f.inputs["max_excess"] > 0.5 and "create cleanup" in f.actions and f.location


def test_rough_id_needs_pilot_and_bores_with_one():
    idv = [{"z": 0, "d": 30}, {"z": -18, "d": 30}, {"z": -18, "d": 20}]
    op = Operation("r", "rough_turn", tool_id="b1", feature_ids=["f1"], params={"side": "id"})
    solid, _ = run(job(idv, "id"), op)
    assert any(f.code == "NO_PILOT" for f in solid.findings)
    j = job(idv, "id", {"d_outer": 44, "d_inner": 16, "z_front": 0.0, "z_back": -80})
    for direction in ("z", "x"):
        op.params["direction"] = direction
        res, sec = run(j, op)
        assert res.moves and rapid_hits(sec.copy(), res.moves, j.tool("b1")) == 0
        assert max(m.end[1] for m in res.moves if m.end) < 15.0 - 0.4


def test_face_levels_and_centre():
    j = job()
    res, _ = run(j, Operation("f", "face", tool_id="t1", params={"z": 0, "doc": 0.3}))
    cuts = [m for m in res.moves if m.purpose is Purpose.CUT]
    assert len(cuts) == 2 and all(abs(m.end[1]) < 1e-9 for m in cuts)
    assert abs(cuts[-1].end[0] - 0.8) < 1e-9                       # nose centre nr in front of Z0


def test_finish_comp_modes():
    j = job([{"z": 0, "d": 30}, {"z": -20, "d": 30}, {"z": -20, "d": 40}, {"z": -50, "d": 40}])
    res, _ = run(j, Operation("f", "finish", tool_id="t1", feature_ids=["f1"], params={"comp": "control"}))
    assert all(m.comp == "control" for m in res.moves if m.kind.value != "rapid")
    first_cut = next(m for m in res.moves if m.purpose is Purpose.ENTRY)
    assert abs(first_cut.end[1] - 15.8) < 1e-9                     # nose centre on the offset
    assert any(m.kind is MoveKind.ARC_CCW for m in res.moves)       # rounded outside corner
    off, _ = run(j, Operation("f", "finish", tool_id="t1", feature_ids=["f1"], params={"comp": "off"}))
    assert any(f.code == "COMP_OFF" for f in off.findings)


def test_drill_native_cycle_has_expansion():
    j = job()
    auto, _ = run(j, Operation("d", "drill", tool_id="d1", params={"depth": 20, "peck": 5}))
    assert not any(m.kind is MoveKind.CYCLE for m in auto.moves)   # G83 not qualified: explicit
    res, _ = run(j, Operation("d", "drill", tool_id="d1", params={"depth": 20, "peck": 5, "native": True}))
    cyc = [m for m in res.moves if m.kind is MoveKind.CYCLE]
    assert len(cyc) == 1 and cyc[0].cycle["g"] == "G83" and cyc[0].cycle["q"] == 5
    assert min(m.end[0] for m in cyc[0].expand) == -20
    # W1-Q7: native pecks count from R and re-enter 0.254 mm short
    zr = cyc[0].cycle["r"]
    cuts = [m.end[0] for m in cyc[0].expand if m.purpose.value == "cut"]
    assert abs(cuts[0] - (zr - 5)) < 1e-9 and abs(cuts[1] - (zr - 10)) < 1e-9
    reentry = [m.end[0] for m in cyc[0].expand if m.kind is MoveKind.RAPID][1]
    assert abs(reentry - (zr - 5 + 0.254)) < 1e-9
    exp, _ = run(j, Operation("d", "drill", tool_id="d1", params={"depth": 20, "native": False}))
    assert not any(m.kind is MoveKind.CYCLE for m in exp.moves)


def test_groove_and_part():
    j = job()
    j.features.append(Feature("gv", "groove", params={"z_ref": -10, "ref_edge": "front", "width": 8,
                                                       "d_floor": 24}))
    res, _ = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["gv"], params={"strategy": "staggered"}))
    zs = [m.end[0] for m in res.moves if m.purpose is Purpose.CUT]
    # back-corner reference: blade spans [zc - nr, zc - nr + 3]
    assert abs(max(zs) - (-10 - 3 + 0.2)) < 1e-9 and abs(min(zs) - (-18 + 0.2)) < 1e-9
    assert abs(min(m.end[1] for m in res.moves if m.end) - (12 + 0.2)) < 1e-9
    j.features.append(Feature("gn", "groove", params={"z_ref": -30, "width": 2, "d_floor": 30}))
    bad, _ = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["gn"]))
    assert any(f.code == "BLADE_TOO_WIDE" for f in bad.findings)

    part, _ = run(j, Operation("p", "part", tool_id="p1", params={"z": -50}))
    ev = [m for m in part.moves if m.kind is MoveKind.EVENT]
    assert ev and ev[0].event["type"] == "separation" and ev[0].event["pause"] is True
    assert min(m.end[1] for m in part.moves if m.end) >= 0.0       # nose centre never below the axis
    web, _ = run(j, Operation("p", "part", tool_id="p1", params={"z": -50, "d_stop": 6}))
    assert not any(m.kind is MoveKind.EVENT for m in web.moves)


def _part(j, params, sec):
    op = Operation("p", "part", tool_id="p1", params=params)
    return get_planner("part").plan(op, PlanContext(j, INDUSTRY_ZX, material=sec, tool=j.tool("p1")))


def test_part_separation_by_connectivity():
    """W1-Q8: solid bar, through tube, intentional web, blind bore ending within the kerf."""
    j = job()
    sec = Section.from_setup(j)
    solid = _part(j, {"z": -50}, sec)
    assert solid.stats["separation"] == "separated" and solid.stats["intent"] == "cutoff"
    assert solid.stats["r_end"] == 0.0

    tube_job = job(blank={"d_outer": 44, "d_inner": 20, "z_front": 0.5, "z_back": -80})
    tube = _part(tube_job, {"z": -50}, Section.from_setup(tube_job))
    assert tube.stats["separation"] == "separated" and abs(tube.stats["bore_r"] - 10) < 0.2

    web = _part(j, {"z": -50, "d_stop": 6}, Section.from_setup(j))
    assert web.stats["intent"] == "web" and web.stats["separation"] == "connected"
    assert not any(m.kind is MoveKind.EVENT for m in web.moves)

    # blind bore Ø20 ending 1 mm inside the 2.5 mm kerf: the blade must still reach centre
    blind = Section.from_setup(j)
    drill = ProjectTool("dd", 9, kind="drill", diameter=20, point_angle=180, nose_radius=0.0)
    blind.apply([Move(MoveKind.RAPID, (2.0, 0.0), Purpose.APPROACH),
                 Move(MoveKind.FEED, (-51.5, 0.0), Purpose.CUT, feed=0.1)], drill)
    res = _part(j, {"z": -50}, blind)       # kerf spans z -52.5 .. -50
    assert res.stats["bore_r"] == 0.0 and res.stats["r_end"] == 0.0
    assert res.stats["separation"] == "separated"


def test_part_overtravel_not_clamped():
    j = job()
    bad = _part(j, {"z": -50, "overtravel": 0.5}, Section.from_setup(j))
    assert any(f.code == "OVERTRAVEL_UNSUPPORTED" for f in bad.findings)
