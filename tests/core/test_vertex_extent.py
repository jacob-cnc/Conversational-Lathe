"""Rev 5 R7: vertex identities, corner breaks, profile arcs, extents,
Continue profile, shared-break ownership and the split preview (UX review
5.2 §3 B, Q7, Q8, Q10). Planned geometry only; no machine behaviour."""

import pytest

from convlathe.api import add_profile, ensure_tool, new_job
from convlathe.geometry.features import extent_chain
from convlathe.geometry import vertex_edit as ve
from convlathe.model import extent as mx
from convlathe.model.document import Feature, new_id
from convlathe.model.profile_op import expand_stages
from convlathe.plan.job_planner import plan_job


def _abcd():
    """The review's four-vertex example: A Ø24 front, B Z-20 R0.8, C Z-20 Ø36 C0.5, D Z-45."""
    return [{"z": 0.0, "d": 24.0},
            {"z": -20.0, "d": 24.0, "corner": {"type": "fillet", "radius": 0.8}},
            {"z": -20.0, "d": 36.0, "corner": {"type": "chamfer", "size": 0.5}},
            {"z": -45.0, "d": 36.0}]


def _job(verts=None):
    job = new_job("mm")
    ensure_tool(job, 1, "turn_od")
    f = Feature(new_id("feat"), "profile", name="Shaft", side="od", params={"vertices": verts or _abcd()})
    job.features.append(f)
    return job, f


# ---- identities ---------------------------------------------------------------------

def test_ids_are_stable_and_unique():
    v = ve.ensure_ids(_abcd())
    assert [x["id"] for x in v] == ["v1", "v2", "v3", "v4"]
    ins = v[:2] + [{"z": -10.0, "d": 24.0}] + v[2:]
    again = ve.ensure_ids(ins)
    assert [x["id"] for x in again] == ["v1", "v2", "v5", "v3", "v4"]   # inserted row gets a new id
    dup = ve.ensure_ids(v + [dict(v[1])])
    assert dup[-1]["id"] == "v5" and ve.has_ids(dup)


# ---- corners -----------------------------------------------------------------------

def test_radius_meets_journal_and_shoulder_where_the_review_says():
    v = _abcd()
    r = ve.check_corner(v, 1, v[1]["corner"])
    assert r.ok
    (z0, r0), (z1, r1) = r.points
    assert z0 == pytest.approx(-19.2) and 2 * r0 == pytest.approx(24.0)
    assert z1 == pytest.approx(-20.0) and 2 * r1 == pytest.approx(25.6)


def test_chamfer_equal_setback_changes_diameter_by_twice():
    v = _abcd()
    (za, ra), (zb, rb) = ve.check_corner(v, 2, v[2]["corner"]).points
    assert 2 * ra == pytest.approx(35.0) and za == pytest.approx(-20.0)
    assert zb == pytest.approx(-20.5) and 2 * rb == pytest.approx(36.0)


def test_corner_limits_name_the_short_span_and_ends_are_refused():
    v = _abcd()
    bad = ve.check_corner(v, 2, {"type": "chamfer", "size": 5.9})
    assert not bad.ok and bad.limiting == (1, 2) and "B–C" in bad.message
    assert not ve.check_corner(v, 0, {"type": "chamfer", "size": 0.5}).ok
    assert not ve.check_corner(v, 3, {"type": "fillet", "radius": 0.5}).ok
    arc = ve.with_arc(v, 2, {"radius": 30.0, "ccw": True, "large": False})
    ok, why = ve.corner_eligible(arc, 2)
    assert not ok and "arc" in why


def test_clearing_a_corner_keeps_the_vertex():
    v = ve.ensure_ids(_abcd())
    v[1]["break_owner"] = "previous"
    cleared = ve.with_corner(v, 1, None)
    assert cleared[1] == {"z": -20.0, "d": 24.0, "id": "v2"}
    assert v[1]["corner"]          # the input is not changed


# ---- profile arcs -------------------------------------------------------------------

def test_arc_candidates_short_first_long_on_demand():
    v = _abcd()
    short = ve.arc_candidates(v, 0, 15.0)
    assert [c.large for c in short] == [False, False]
    assert {c.ccw for c in short} == {True, False}
    both = ve.arc_candidates(v, 0, 15.0, include_long=True)
    assert len(both) == 4 and all(c.sweep_deg > 180 for c in both[2:])
    bulges = {c.bulge for c in short}
    assert bulges == {"outward", "toward the axis"}


def test_semicircle_offers_no_duplicates():
    v = _abcd()
    c = ve.arc_candidates(v, 0, 10.0, include_long=True)       # chord 20 -> semicircle
    assert len(c) == 2 and all(abs(x.sweep_deg - 180) < 1e-6 for x in c)
    assert ve.arc_problem(v, 0, 9.0)                             # too small
    assert ve.arc_problem(v, 3, 9.0)                             # last row


def test_to_next_text():
    assert ve.to_next_text({"arc": {"radius": 5, "ccw": False, "large": True}}, False) == "Arc R5 CW long"
    assert ve.to_next_text({}, False) == "Line" and ve.to_next_text({}, True) == "—"


# ---- split preview --------------------------------------------------------------------

def test_split_preview_names_lost_span_and_breaks():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1)
    mx.set_extent(job, op.id, 1, 3)                 # B -> D
    sp = ve.split_preview(f.params["vertices"], 2)
    assert sp.lost_span == (1, 2) and sp.lost_breaks == [1, 2]
    assert any("B–C" in ln for ln in sp.lines())
    impact = mx.split_impact(job, f.id, 2)
    assert "need review" in impact[0]


# ---- extents ------------------------------------------------------------------------------

def test_extent_stores_ids_and_follows_its_vertices():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1)
    mx.set_extent(job, op.id, 0, 1)
    assert op.params["extent"] == {"start": "v1", "end": "v2"}
    # insert a vertex in front: the range keeps naming A..B by identity
    f.params["vertices"].insert(0, {"z": 2.0, "d": 20.0, "id": "v9"})
    r = mx.resolve(op, job)
    assert (r.start, r.end) == (1, 2) and r.ok


def test_removed_endpoint_is_flagged_never_whole():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1, rough={"enabled": False})
    mx.set_extent(job, op.id, 1, 3)
    del f.params["vertices"][3]
    r = mx.resolve(op, job)
    assert not r.ok and "no longer exists" in r.problems[0]
    plan = plan_job(job)
    assert "EXTENT" in [x.code for x in plan.findings if x.severity.value == "refuse"]
    assert not [m for m in plan.moves if m.op_id.startswith(op.id)]


def test_reversed_range_is_flagged():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1)
    mx.set_extent(job, op.id, 0, 2)
    v = f.params["vertices"]
    v[0], v[2] = v[2], v[0]                          # topology reversed by an edit
    assert not mx.resolve(op, job).ok
    codes = [c for _s, c, _m in expand_stages(op, job).findings]
    assert "EXTENT_REVERSED" in codes


def test_shoulder_only_range_refuses_layer_roughing():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1)
    mx.set_extent(job, op.id, 1, 2)                  # B -> C: the shoulder at Z-20
    codes = [c for _s, c, _m in expand_stages(op, job).findings]
    assert "ROUGH_EXTENT_SHOULDER" in codes
    op.params["rough"]["enabled"] = False            # finish only is fine
    ex = expand_stages(op, job)
    assert [s.key for s in ex.stages] == ["finish"]


def test_contour_partial_extent_is_refused():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1, rough={"strategy": "contour"})
    mx.set_extent(job, op.id, 0, 1)
    assert "CONTOUR_EXTENT" in [c for _s, c, _m in expand_stages(op, job).findings]


def test_finish_extent_inside_profile_extent():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1)
    mx.set_extent(job, op.id, 1, 3)
    mx.set_extent(job, op.id, 0, 2, finish=True)
    assert not mx.resolve(op, job).ok
    mx.set_extent(job, op.id, 2, 3, finish=True)
    r = mx.resolve(op, job)
    assert r.ok and (r.finish_start, r.finish_end) == (2, 3)
    mx.set_extent(job, op.id, None, None, finish=True)
    assert op.params["finish"]["extent"] is None


def test_whole_profile_default_follows_growth():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1)
    mx.set_extent(job, op.id, 0, 3)
    assert op.params["extent"] == {"start": None, "end": None}
    f.params["vertices"].append({"z": -60.0, "d": 36.0})
    r = mx.resolve(op, job)
    assert r.whole and r.end == 4


# ---- Continue profile (Q10) and shared breaks (Q8) ------------------------------------------

def test_continue_profile_prepares_next_range_without_face():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1, face={"enabled": True})
    mx.set_extent(job, op.id, 0, 1)                  # V1 -> V2
    rng, _ = mx.continue_range(job, op.id)
    assert rng == (1, 3)
    new = mx.continue_profile(job, op.id)
    assert job.operations.index(new) == job.operations.index(op) + 1
    assert new.params["extent"] == {"start": "v2", "end": None}
    assert new.params["face"]["enabled"] is False and new.feature_ids == op.feature_ids
    assert len(job.features) == 1                    # the wire is not duplicated
    assert mx.continue_range(job, new.id)[0] is None  # already at the last vertex


def test_shared_break_owned_by_following_range_by_default():
    job, f = _job()
    a = add_profile(job, f.id, "od", rough_tool=1, rough={"enabled": False})
    mx.set_extent(job, a.id, 0, 1)
    b = mx.continue_profile(job, a.id)
    claims = {c.index: c.claimed_by for c in mx.break_claims(job)}
    assert claims[1] == [b.id]
    assert not mx.break_findings(job)
    # first range finishes to the journal tangent at Z-19.2; the next starts there
    ca = extent_chain(f, 0, 1).chain
    cb = extent_chain(f, 1, 3).chain
    assert ca.end[0] == pytest.approx(-19.2) and cb.start[0] == pytest.approx(-19.2)


def test_break_owner_override_and_double_claim():
    job, f = _job()
    a = add_profile(job, f.id, "od", rough_tool=1, rough={"enabled": False})
    mx.set_extent(job, a.id, 0, 1)
    b = mx.continue_profile(job, a.id)
    mx.set_break_owner(job, f.id, 1, "previous")
    claims = {c.index: c.claimed_by for c in mx.break_claims(job)}
    assert claims[1] == [a.id]
    # an overlapping third range claims it again -> reported, not cut twice silently
    c = add_profile(job, f.id, "od", rough_tool=1, rough={"enabled": False})
    mx.set_extent(job, c.id, 0, 2)
    codes = [x[1] for x in mx.break_findings(job)]
    assert "BREAK_DOUBLE" in codes
    plan = plan_job(job)
    assert "BREAK_DOUBLE" in [x.code for x in plan.findings]
    del b


def test_unclaimed_break_is_reported():
    job, f = _job()
    a = add_profile(job, f.id, "od", rough_tool=1, rough={"enabled": False})
    mx.set_extent(job, a.id, 0, 1)                   # ends at B; B's break belongs to the next range
    codes = [x[1] for x in mx.break_findings(job)]
    assert codes == ["BREAK_UNCLAIMED"]


def test_finish_refuses_a_gap_between_linked_features():
    from convlathe.model.document import Operation
    job, f = _job([{"z": 0.0, "d": 24.0}, {"z": -20.0, "d": 24.0}])
    g = Feature(new_id("feat"), "profile", name="Rear", side="od",
                params={"vertices": [{"z": -22.0, "d": 30.0}, {"z": -40.0, "d": 30.0}]})
    job.features.append(g)
    t = job.tool_by_number(1)
    job.operations.append(Operation(new_id("op"), "finish", name="Finish", tool_id=t.id,
                                    feature_ids=[f.id, g.id], params={"side": "od"}))
    plan = plan_job(job)
    assert "CHAIN_GAP" in [x.code for x in plan.findings if x.severity.value == "refuse"]


def test_ranges_example_plans_both_ranges_without_overcut():
    """examples/profile-ranges.json: V1->V2 then Continue profile V2->V4.
    The first range's finish leaves along the outward normal at Z-19.2
    instead of running on into the shoulder."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from examples import make_examples as ex
    from convlathe.plan.moves import Purpose
    job = ex.profile_ranges()
    plan = plan_job(job)
    bad = [(x.code, x.message) for x in plan.findings if x.severity.value in ("refuse", "warning")]
    assert not bad
    first, second = job.operations
    assert second.params["extent"]["start"] == "v2" and second.params["continues"] == first.id
    fin = [m for m in plan.moves if m.op_id == f"{first.id}#finish"]
    cut_end = [m for m in fin if m.purpose is Purpose.CUT][-1].end
    exit_ = next(m for m in fin if m.purpose is Purpose.EXIT)
    assert cut_end[0] == pytest.approx(-19.2, abs=1e-6)
    assert exit_.end[0] == pytest.approx(cut_end[0]) and exit_.end[1] > cut_end[1]


# ---- rev 5 follow-up N4: R7-Q4..Q6 ---------------------------------------------------

def _arc_abcd():
    """A-B straight, B-C an arc, with a chamfer saved at B (an older job)."""
    v = _abcd()
    v[1] = {"z": -20.0, "d": 24.0, "corner": {"type": "chamfer", "size": 0.5},
            "arc": {"radius": 7.0, "ccw": True, "large": False}}
    v[2] = {"z": -26.0, "d": 36.0}
    return v


def test_break_next_to_an_arc_is_refused_with_a_remedy():
    from convlathe.geometry.features import feature_chain
    job, f = _job(_arc_abcd())
    br = feature_chain(f)
    assert [k for k, _m in br.refusals] == [1]
    assert "Clear the corner at B" in br.refusals[0][1] and "arc span" in br.refusals[0][1]
    ok, why = ve.corner_eligible(f.params["vertices"], 1)
    assert not ok and "arc span of its own" in why
    op = add_profile(job, f.id, "od", rough_tool=1)
    plan = plan_job(job)
    refused = [x for x in plan.findings if x.code == "BREAK_NEXT_TO_ARC"]
    assert refused and all(x.severity.value == "refuse" for x in refused)
    assert "Clear the corner" in refused[0].actions
    # a range that does not reach B is not stopped by it
    a, b = extent_chain(f, 2, 3), extent_chain(f, 0, 3)
    assert not a.refusals and b.refusals
    f.params["vertices"][1].pop("corner")                   # the remedy
    assert "BREAK_NEXT_TO_ARC" not in [x.code for x in plan_job(job).findings]
    assert op is not None


def test_chain_gap_reports_size_and_both_endpoints_in_job_units():
    from convlathe.geometry.entities import JOIN_TOL
    from convlathe.model.document import Operation
    job, f = _job([{"z": 0.0, "d": 24.0}, {"z": -20.0, "d": 24.0}])
    g = Feature(new_id("feat"), "profile", name="Rear", side="od",
                params={"vertices": [{"z": -20.0, "d": 24.004}, {"z": -40.0, "d": 30.0}]})
    job.features.append(g)
    t = job.tool_by_number(1)
    job.operations.append(Operation(new_id("op"), "finish", name="Finish", tool_id=t.id,
                                    feature_ids=[f.id, g.id], params={"side": "od"}))
    gap = next(x for x in plan_job(job).findings if x.code == "CHAIN_GAP")
    assert gap.severity.value == "refuse"
    assert "Shaft last vertex B" in gap.message and "Rear first vertex A" in gap.message
    assert "0.002 mm apart" in gap.message and "not bridged" in gap.message
    assert gap.inputs["gap_mm"] == pytest.approx(0.002) and gap.inputs["features"] == [f.id, g.id]
    # within the shared joining tolerance the chain is one
    g.params["vertices"][0]["d"] = 24.0 + JOIN_TOL / 2
    assert "CHAIN_GAP" not in [x.code for x in plan_job(job).findings]


def test_contour_roughing_does_not_bridge_linked_features():
    from convlathe.model.document import Operation
    job, f = _job([{"z": 0.0, "d": 24.0}, {"z": -20.0, "d": 24.0}])
    g = Feature(new_id("feat"), "profile", name="Rear", side="od",
                params={"vertices": [{"z": -22.0, "d": 30.0}, {"z": -40.0, "d": 30.0}]})
    job.features.append(g)
    job.setup.blank = {"d_outer": 40.0, "d_inner": 0.0, "z_front": 1.0, "z_back": -50.0}
    t = job.tool_by_number(1)
    job.operations.append(Operation(new_id("op"), "rough_contour", name="Contour", tool_id=t.id,
                                    feature_ids=[f.id, g.id], params={"side": "od"}))
    assert "CHAIN_GAP" in [x.code for x in plan_job(job).findings if x.severity.value == "refuse"]


def test_refused_ranges_keep_the_range_and_offer_finish_only():
    job, f = _job()
    op = add_profile(job, f.id, "od", rough_tool=1)
    mx.set_extent(job, op.id, 1, 2)
    msg = next(m for _s, c, m in expand_stages(op, job).findings if c == "ROUGH_EXTENT_SHOULDER")
    assert "B–C" in msg and "range is kept" in msg and "finish only" in msg
    op.params["rough"]["strategy"] = "contour"
    mx.set_extent(job, op.id, 0, 1)
    msg = next(m for _s, c, m in expand_stages(op, job).findings if c == "CONTOUR_EXTENT")
    assert "A–B" in msg and "range is kept" in msg and "finish only" in msg
    assert op.params["extent"]["start"] == "v1" and op.params["extent"]["end"] == "v2"


def test_range_on_a_feature_without_vertices_is_refused_not_widened():
    job, _f = _job()
    g = Feature(new_id("feat"), "face", name="Face", side="od", params={"z": 0.0, "d_outer": 30.0})
    job.features.append(g)
    op = add_profile(job, g.id, "od", rough_tool=1)
    op.params["extent"] = {"start": "v1", "end": "v2"}
    ex = expand_stages(op, job)
    assert [(s, c) for s, c, _m in ex.findings] == [("refuse", "EXTENT_UNSUPPORTED")] and not ex.stages
