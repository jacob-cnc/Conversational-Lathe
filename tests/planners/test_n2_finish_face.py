"""Rev 5 follow-up N2 (Codex priorities 2, 3 and 5; R2-Q2..Q5, R6-Q5):
qualified intermediate finish cuts, the integrated face's front reach,
finish-only incoming stock, unknown face stock and the inspector's Auto
front. Planned motion only: nothing here is verified on a machine.
"""

import copy
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from examples import make_examples as mx  # noqa: E402
from convlathe.api import add_profile, ensure_tool, new_job  # noqa: E402
from convlathe.geometry.entities import Arc, Chain, Line  # noqa: E402
from convlathe.geometry.features import feature_chain  # noqa: E402
from convlathe.material.section import CellState  # noqa: E402
from convlathe.model import profile_summary as ps  # noqa: E402
from convlathe.model.document import Feature, Operation, new_id  # noqa: E402
from convlathe.plan.job_planner import plan_job  # noqa: E402
from convlathe.plan.moves import MoveKind  # noqa: E402
from convlathe.planners import envelope_check as ec  # noqa: E402
from convlathe.planners.finish import _drop_ambiguous  # noqa: E402
from convlathe.post.linuxcnc import post  # noqa: E402
from convlathe.profiles import get_profile  # noqa: E402
from convlathe.replay import replay  # noqa: E402
from convlathe.tools.orientation import tip_offset  # noqa: E402
from convlathe.units import Units  # noqa: E402

IN = 25.4


def _codes(plan, sev=None):
    return [f.code for f in plan.findings if sev is None or f.severity.value == sev]


def _stage(plan, key):
    return next(o for o in plan.ops if o.op_id.endswith("#" + key))


# ---- the exact check itself ------------------------------------------------------

def test_region_distance_is_exact_not_sampled():
    # flat target r=10 from Z0 to Z-20, stock box X 0.1 / Z 0.05, nose 0.4:
    # a path at r = 10.5 is exactly 0 µm clear, at 10.5 - 1e-6 it intrudes
    target = Chain([Line((0.0, 10.0), (-20.0, 10.0))])
    reg = ec.Region(target, "od", 0.1, 0.05)
    for r, sign in ((10.5 + 1e-6, 1), (10.5 - 1e-6, -1)):
        c, _ = ec.clearance(Chain([Line((-1.0, r), (-19.0, r))]), reg, 0.4)
        assert c == pytest.approx(sign * 1e-6, abs=1e-9)
    # the box reaches 0.05 beyond the front end: a nose centre rolling around
    # the corner on radius 0.4 about (0.05, 10.1) is exactly at the limit
    arc = Arc((0.45, 10.1), (0.05, 10.5), (0.05, 10.1), True)
    c, _ = ec.clearance(Chain([arc]), reg, 0.4)
    assert c == pytest.approx(0.0, abs=1e-9)
    # an arc that dips 2 µm into the box between its (clear) endpoints is caught
    dip = Arc((-2.0, 10.5 + 1e-3), (-6.0, 10.5 + 1e-3), (-4.0, 10.5 + 1e-3 + 1000.0), False)
    sag = 1000.0 - math.sqrt(1000.0 ** 2 - 2.0 ** 2)
    c, _ = ec.clearance(Chain([dip]), reg, 0.4)
    assert c == pytest.approx(1e-3 - sag, abs=1e-7) and c < 0


def test_arc_fit_reproduces_circle_points_and_keeps_lines():
    pts = [(10.0 * math.cos(a), 10.0 * math.sin(a)) for a in [i * 0.01 for i in range(60)]]
    pts = [(0.0 + 20.0, 0.0)] + pts      # a line into the arc
    segs = ec.fit_arcs(pts, 1e-7)
    assert isinstance(segs[0], Line) and sum(isinstance(s, Arc) for s in segs) == 1
    arc = next(s for s in segs if isinstance(s, Arc))
    assert arc.radius == pytest.approx(10.0, abs=1e-6) and arc.center == pytest.approx((0.0, 0.0), abs=1e-6)


def test_overhang_is_detected_before_any_height_field():
    ok = Chain([Line((0, 12), (-10, 12)), Line((-10, 12), (-10, 15)), Line((-10, 15), (-20, 15))])
    assert ec.overhang(ok) is None
    under = Chain([Line((0, 12), (-10, 12)), Line((-10, 12), (-8, 15)), Line((-8, 15), (-20, 15))])
    assert ec.overhang(under) == pytest.approx((-10, 12))


# ---- priority 2: intermediate finish cuts ---------------------------------------

def _three_cuts(comp="computer"):
    j = mx.profile_od()
    op = j.operations[0]
    op.params["finish"]["passes"] = 3
    op.params["finish"]["comp"] = comp
    return j, op


def _replayed_cut(plan, job, units, pass_index):
    """Nose-centre chain of one finish pass as LinuxCNC reads the posted text."""
    j2 = copy.deepcopy(job)
    j2.units = units
    pr = post(plan, j2, get_profile(j2.machine))
    tools = {t.number: t for t in j2.tools}
    rr = replay(pr.text, get_profile(j2.machine), tools)
    by_id = {m.move_id: m for m in plan.moves if m.move_id}
    fin = _stage(plan, "finish")
    pids = sorted({m.pass_id for m in fin.moves if m.pass_id is not None})
    want = pids[pass_index]
    tool = job.tool_by_number(fin.tool_number)
    tz, tr = tip_offset(tool)
    segs = []
    for rm in rr.moves:
        ids = pr.line_map.get(rm.line, [])
        pms = [by_id[i] for i in ids if i in by_id]
        if not pms or rm.kind not in ("feed", "arc_cw", "arc_ccw"):
            continue
        pm = pms[-1]
        if pm.op_id != fin.op_id or pm.pass_id != want or pm.purpose.value != "cut":
            continue
        a = (rm.start[0] - tz, rm.start[1] - tr)
        b = (rm.end[0] - tz, rm.end[1] - tr)
        if rm.kind == "feed":
            segs.append(Line(a, b))
        else:
            c = (rm.center[0] - tz, rm.center[1] - tr)
            segs.append(Arc(a, b, c, rm.kind == "arc_ccw"))
    return Chain(segs)


@pytest.mark.parametrize("units", [Units.MM, Units.INCH], ids=["mm", "inch"])
def test_intermediate_cuts_keep_next_allowance_as_posted(units):
    j, op = _three_cuts()
    plan = plan_job(j, checks=False)
    fin = _stage(plan, "finish")
    rep = fin.stats["intermediate"]
    assert [r["cut"] for r in rep] == [1, 2]
    for r in rep:
        assert min(r["clearance_um"].values()) >= 0.0
        assert r["arcs"] >= 3 and r["blocks"] <= 20          # rounded corners post as arcs
    # independent of the planner's own rounding model: post, replay the text,
    # and measure the swept nose against the scheduled stock box
    target = feature_chain(j.feature(op.feature_ids[0])).chain
    target = Chain([Line((0.0, 0.0), target.start)] + list(target.segs))      # face joined at the front
    nr = j.tool_by_number(2).nose_radius
    for k, (x_left, z_left) in enumerate([(s["x_left"] / 2, s["z_left"]) for s in fin.stats["schedule"][:-1]]):
        path = _replayed_cut(plan, j, units, k)
        assert len(path.segs) == rep[k]["blocks"]
        c, at = ec.clearance(path, ec.Region(target, "od", x_left, z_left), nr)
        assert c >= 0.0, (k, c, at)
        # and it is a finishing cut, not an air pass: within 15 µm of the box
        assert c < 0.015


def test_fault_injection_lowered_cut_is_refused():
    j, op = _three_cuts()
    plan = plan_job(j, checks=False)
    fin = _stage(plan, "finish")
    target = feature_chain(j.feature(op.feature_ids[0])).chain
    target = Chain([Line((0.0, 0.0), target.start)] + list(target.segs))
    x_left = fin.stats["schedule"][0]["x_left"] / 2
    z_left = fin.stats["schedule"][0]["z_left"]
    pid = min(m.pass_id for m in fin.moves if m.pass_id is not None)
    pts = [m for m in fin.moves if m.pass_id == pid and m.purpose.value == "cut"]
    segs, pos = [], None
    for m in fin.moves:
        if m.pass_id == pid and m.purpose.value == "entry":
            pos = m.end
    for m in pts:
        shift = (m.end[0], m.end[1] - 0.010)
        a = (pos[0], pos[1] - 0.010)
        if m.kind is MoveKind.FEED:
            segs.append(Line(a, shift))
        else:
            segs.append(Arc(a, shift, (m.center[0], m.center[1] - 0.010), m.kind is MoveKind.ARC_CCW))
        pos = m.end
    q = ec.qualify(target, "od", 0.4, x_left, z_left, Chain(segs))
    assert not q["ok"] and q["worst"] < -0.001


def test_mixed_compensation_is_disclosed():
    j, _ = _three_cuts("control")
    plan = plan_job(j, checks=False)
    f = next(f for f in plan.findings if f.code == "FINISH_MIXED_COMP")
    assert "1 to 2" in f.message and "final sizing cut" in f.message
    fin = _stage(plan, "finish")
    pids = sorted({m.pass_id for m in fin.moves if m.pass_id is not None})
    comps = [{m.comp for m in fin.moves if m.pass_id == p and m.purpose.value == "cut"} for p in pids]
    assert comps == [{"computer"}, {"computer"}, {"control"}]


def _undercut_job(passes):
    j = new_job("mm", "undercut")
    j.setup.blank = {"d_outer": 40.0, "d_inner": 0.0, "z_front": 1.0, "z_back": -60.0}
    f = Feature(new_id("feat"), "profile", "Dovetail", "od", params={"vertices": [
        {"z": 0.0, "d": 24.0}, {"z": -10.0, "d": 24.0}, {"z": -8.0, "d": 30.0}, {"z": -30.0, "d": 30.0}]})
    j.features.append(f)
    ensure_tool(j, 2, "turn_od", nose_radius=0.4)
    op = add_profile(j, f.id, "od", None, 2, name="Dovetail", leave_radial=0.2, leave_axial=0.1,
                     finish={"passes": passes, "comp": "computer"})
    op.params["rough"]["enabled"] = False
    op.params["finish"]["incoming"] = "manual"
    op.params["finish"]["incoming_x"] = 0.2
    op.params["finish"]["incoming_z"] = 0.1
    return j


def test_undercut_with_several_cuts_is_refused_with_alternatives():
    plan = plan_job(_undercut_job(2), checks=False)
    f = next(f for f in plan.findings if f.code == "FINISH_OVERHANG")
    assert f.severity.value == "refuse" and "one finish cut" in f.message
    assert f.location == pytest.approx((-10.0, 12.0))
    plan = plan_job(_undercut_job(1), checks=False)
    assert "FINISH_OVERHANG" not in _codes(plan)


def test_drop_ambiguous_vertex_whose_turn_rounding_can_flip():
    # bead-contour line 423 (N1 finding): a 1.2° turn after a 0.1 mm segment
    pts = [(-34.12, 19.9743), (-35.8358, 17.9331), (-35.86, 17.8357), (-36.62, 15.0)]
    out = _drop_ambiguous(pts, 1)
    assert (-35.86, 17.8357) not in out and len(out) == 3
    # a clear corner is kept
    assert _drop_ambiguous([(0, 10), (-5, 10), (-5.5, 12)], 1) == [(0, 10), (-5, 10), (-5.5, 12)]


# ---- priority 3: front reach of the integrated face ------------------------------

def test_face_ring_reach_is_local_stock_front_and_ring_is_removed():
    j = mx.profile_od()
    plan = plan_job(j, checks=False)
    op = j.operations[0]
    rough = _stage(plan, "rough")
    reach = rough.stats["front_reach"]
    # the rough face left the face's Z allowance: the front is Z+0.1, not +0.6
    assert reach["source"] == "local stock front" and reach["z"] == pytest.approx(0.1, abs=1e-6)
    assert rough.stats["bounds"]["front"]["open_limit"] == pytest.approx(0.1, abs=1e-6)
    assert "open_limit_front" not in plan.stages[op.id] if isinstance(plan.stages[op.id], dict) else True
    # no roughing pass cuts in front of the local stock (no extra skim)
    nr = j.tool_by_number(1).nose_radius
    cut_z = [m.end[0] for m in rough.moves if m.kind is MoveKind.FEED and m.purpose.value == "cut"]
    assert max(cut_z) <= 0.1 + nr + 1e-6
    # the ring outside the rim (Ø24 + X leave) in front of the face is gone
    # before the joined finish; the face allowance inside the rim stays
    inc = plan.incoming[f"{op.id}#finish"]
    for z in (0.01, 0.05, 0.09):
        r = inc.radial_extent(z, "od")
        assert r is None or r <= 12.0 + 0.2 + 0.06
    assert inc.radial_extent(0.05, "od") is not None
    fin = _stage(plan, "finish")
    assert fin.stats["pass_kinds"] == ["cut", "cut"] and plan.stages[op.id]["face_join"] is True


def test_face_ring_unknown_is_assumed_and_said():
    j = mx.profile_od()
    j.setup.blank = None
    j.setup.stock.append({"id": "s", "kind": "od", "d": 40.0, "z_front": 0.0, "z_back": -60.0})
    op = j.operations[0]
    op.params["face"]["stock_front"] = None
    plan = plan_job(j, checks=False)
    rough = _stage(plan, "rough")
    assert rough.stats["front_reach"]["source"].startswith("assumed")
    assert "FRONT_REACH_ASSUMED" in _codes(plan)


# ---- priority 5: finish-only incoming stock and unknown face stock --------------

def _rough_then_finish_only(passes=3, mode="auto", x=None, z=None):
    j = mx.profile_od()
    op = j.operations[0]
    op.params["finish"]["enabled"] = False
    op2 = Operation(id=new_id("op"), type="profile", name="Finish only", tool_id=op.tool_id,
                    feature_ids=list(op.feature_ids), params=copy.deepcopy(op.params))
    op2.params["rough"]["enabled"] = False
    op2.params["finish"].update({"enabled": True, "passes": passes, "incoming": mode,
                                 "incoming_x": x, "incoming_z": z})
    op2.params["face"]["enabled"] = False
    j.operations.append(op2)
    return j, op2


def test_finish_only_auto_measures_incoming_material():
    j, op2 = _rough_then_finish_only()
    plan = plan_job(j, checks=False)
    fin = next(o for o in plan.ops if o.op_id == f"{op2.id}#finish")
    inc = fin.stats["incoming"]
    # roughing left 0.4 ΔØ and Z 0.1: measured from the material, rounded up
    assert inc["mode"] == "auto" and inc["used"]
    assert 0.4 <= inc["x"] <= 0.45 and 0.1 <= inc["z"] <= 0.2 + 1e-9
    assert [s["x_left"] for s in fin.stats["schedule"]][-1] == 0.0 and len(fin.stats["schedule"]) == 3
    assert "FINISH_INCOMING" in _codes(plan)
    assert all(min(r["clearance_um"].values()) >= 0 for r in fin.stats["intermediate"])


def test_finish_only_manual_uses_entered_stock():
    j, op2 = _rough_then_finish_only(2, "manual", 0.3, 0.15)
    plan = plan_job(j, checks=False)
    fin = next(o for o in plan.ops if o.op_id == f"{op2.id}#finish")
    assert fin.stats["incoming"] == {"mode": "manual", "used": True, "x": 0.6, "z": 0.15}
    assert fin.stats["schedule"][0] == {"x_left": 0.3, "z_left": 0.075}
    j, op2 = _rough_then_finish_only(2, "manual")
    assert "FINISH_INCOMING_MANUAL" in _codes(plan_job(j, checks=False), "refuse")


def test_finish_only_unknown_material_is_not_air():
    j, op2 = _rough_then_finish_only(3)
    j.operations = [op2]
    j.setup.blank = None
    plan = plan_job(j, checks=False)
    f = next(f for f in plan.findings if f.code == "FINISH_INCOMING_UNKNOWN")
    assert f.severity.value == "refuse" and "not air" in f.message and "Manual" in f.message
    # one sizing pass needs no incoming number
    op2.params["finish"]["passes"] = 1
    plan = plan_job(j, checks=False)
    assert "FINISH_INCOMING_UNKNOWN" not in _codes(plan)


def test_unknown_face_front_explains_single_pass_assumption():
    j = mx.profile_od()
    j.setup.blank = None
    j.setup.stock.append({"id": "s", "kind": "od", "d": 40.0, "z_front": 0.0, "z_back": -60.0})
    j.operations[0].params["face"]["d_outer"] = 40.0
    plan = plan_job(j, checks=False)
    f = next(f for f in plan.findings if f.code == "STOCK_ASSUMED")
    assert "unknown, not air" in f.message and "One pass" in f.message and "Stock front Z" in f.message
    assert _stage(plan, "face_rough").stats["auto_status"] == "unknown"


# ---- R6-Q5: the inspector's Auto front ------------------------------------------

def test_inspector_shows_auto_front_source_removal_and_staleness():
    j = mx.profile_od()
    op = j.operations[0]
    # before any preview: a lightweight calculation (first toolpath, declared blank)
    fs = ps.face_stock(j, op, None)
    assert fs.state == "material" and fs.front == pytest.approx(2.0) and fs.removal == pytest.approx(2.0)
    assert "Auto stock front Z2" in fs.text and "Material to remove: 2" in fs.text and not fs.stale
    plan = plan_job(j, checks=False)
    fs = ps.face_stock(j, op, plan)
    assert fs.state == "material" and not fs.stale and fs.front == pytest.approx(2.0)
    j.revision += 1                                   # edited since that preview
    fs = ps.face_stock(j, op, plan)
    assert fs.stale and "edited since" in fs.text
    op.params["face"]["stock_front"] = 1.5
    fs = ps.face_stock(j, op, plan)
    assert fs.state == "measured" and fs.removal == pytest.approx(1.5)
    # unknown is said, with the single pass and where the measured front goes
    j2 = mx.profile_od()
    j2.setup.blank = None
    j2.setup.stock.append({"id": "s", "kind": "od", "d": 40.0, "z_front": 0.0, "z_back": -60.0})
    j2.operations[0].params["face"]["d_outer"] = 40.0
    fs = ps.face_stock(j2, j2.operations[0], plan_job(j2, checks=False))
    assert fs.state == "unknown" and "not air" in fs.text and "Stock front Z" in fs.text
    # a later toolpath without a plan waits for the preview instead of guessing
    j3, op3 = _rough_then_finish_only()
    op3.params["face"]["enabled"] = True
    assert ps.face_stock(j3, op3, None).state == "pending"
