"""G05 profile grooves: trapezoid with lateral finish, refusal and partial work."""

from convlathe.geometry.profile import Vertex, build_chain
from convlathe.model.document import Feature, Operation
from convlathe.planners.profile_groove import trapezoid_vertices

from test_planners import job, min_clearance, run

TRAP = {"z_ref": -10, "ref_edge": "front", "width": 12, "d_floor": 30, "wall_angle": 15,
        "floor_corner": {"type": "fillet", "radius": 1.0}}
# 2 mm floor between 1.5 mm-run walls: a 3 mm blade cannot reach the floor
NARROW = [{"z": -30, "d": 44}, {"z": -31.5, "d": 36}, {"z": -33.5, "d": 36}, {"z": -35, "d": 44}]


def test_trapezoid_follows_profile_without_gouging():
    j = job()
    j.features.append(Feature("tz", "groove", params=TRAP))
    res, _ = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["tz"]))
    assert not res.findings and res.stats["finish"] and res.stats["residual_max"] < 0.01
    pl = build_chain([Vertex.from_dict(v) for v in trapezoid_vertices(TRAP, 44)]).chain.polyline(0.002)
    assert min_clearance(res.moves, pl, 0.2) > -0.002          # back-corner nose


def test_plunge_only_blade_reports_steps():
    j = job()
    j.tool("g1").lateral = False
    j.features.append(Feature("tz", "groove", params=TRAP))
    res, _ = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["tz"]))
    assert not res.stats["finish"]
    assert any(f.code == "PROFILE_STEPPED" for f in res.findings)


def test_unreachable_floor_warns_by_default_refuses_when_complete():
    j = job()
    j.features.append(Feature("nv", "groove", params={"profile": NARROW}))
    dflt, _ = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["nv"]))
    assert dflt.moves and dflt.stats["partial"]
    assert any(f.code == "PROFILE_PARTIAL" and f.severity.value == "warning" for f in dflt.findings)
    bad, _ = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["nv"], params={"intent": "complete"}))
    f = next(f for f in bad.findings if f.code == "PROFILE_UNREACHABLE")
    assert f.severity.value == "refuse" and not bad.moves
    assert any("partial" in a for a in f.actions) and any("narrower blade" in a for a in f.actions)
    ok, _ = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["nv"],
                             params={"accept_partial": True}))
    assert ok.moves and ok.stats["partial"]
    assert any(f.code == "PROFILE_PARTIAL" and f.severity.value == "warning" for f in ok.findings)


def test_unreachable_floor_by_intent():
    """G05-Q1: rough/cleanup cut the reachable part; rough_finish asks for another tool."""
    j = job()
    j.features.append(Feature("nv", "groove", params={"profile": NARROW}))
    for intent in ("rough", "cleanup"):
        r, _ = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["nv"], params={"intent": intent}))
        assert r.moves and any(f.code == "PROFILE_PARTIAL" for f in r.findings)
    rf, _ = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["nv"], params={"intent": "rough_finish"}))
    assert rf.moves and not rf.stats["finish"]
    assert any(f.code == "PROFILE_FINISH_NEEDS_TOOL" for f in rf.findings)


def test_unreachable_material_shows_as_residual_zone():
    """Codex PR 30-32 note: the preview highlights what the partial groove leaves."""
    from convlathe.geometry.part import part_zones
    j = job()
    j.features.append(Feature("nv", "groove", params={"profile": NARROW}))
    res, sec = run(j, Operation("g", "groove", tool_id="g1", feature_ids=["nv"]))
    before = sec.copy()
    sec.apply([m for m in res.moves if m.is_motion()], j.tool("g1"))
    z = part_zones(j, before, before, sec)
    left = [(before.z_min + (i + 0.5) * before.dz, iv) for i, iv in enumerate(z.cols["residual"]) if iv]
    zs = [zz for zz, _ in left if -35 < zz < -30]
    assert zs and min(zs) < -33.3 and max(zs) > -31.7            # both floor corners stay
    assert all(b <= 22.0 + 1e-6 for _, iv in left for a, b in iv if -35 < _ < -30)


def test_trapezoid_shorthand_is_an_exact_target():
    from convlathe.geometry.part import target_columns
    j = job()
    j.features.append(Feature("tz", "groove", params=TRAP))
    tc = target_columns(j, -30.0, 0.05, 600)
    assert "tz" not in tc.approximate
