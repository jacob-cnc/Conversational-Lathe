"""OD / ID Profile with rough and finish stages, finish schedule, face stock
(UX review 5.2 §3 A1, "One pass must mean one pass", "Facing and order of
cuts", "Face stock and feed approach", decisions Q1-Q5, Q7-Q9; rev 5
workstream R2). Planned motion only: no machine behaviour is verified.
"""

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from examples import make_examples as mx  # noqa: E402
from convlathe.api import add_profile, ensure_tool, new_job  # noqa: E402
from convlathe.geometry.profile import Vertex, slice_extent  # noqa: E402
from convlathe.model.document import Feature, Operation, new_id  # noqa: E402
from convlathe.model.profile_op import (expand_stages, finish_schedule, parent_id, split_stock,  # noqa: E402
                                        stage_label, zero_allowances)
from convlathe.plan.job_planner import plan_job  # noqa: E402
from convlathe.plan.moves import MoveKind  # noqa: E402
from convlathe.post.linuxcnc import post  # noqa: E402
from convlathe.profiles import get_profile  # noqa: E402

IN = 25.4


def _codes(plan, sev=None):
    return [f.code for f in plan.findings if sev is None or f.severity.value == sev]


def _ops(plan):
    return {o.op_id.split("#", 1)[1]: o for o in plan.ops if "#" in o.op_id}


def _events(plan, kind):
    return [m.event for m in plan.moves if m.kind is MoveKind.EVENT and (m.event or {}).get("type") == kind]


# ---- finish schedule (Q3) -------------------------------------------------------

def test_split_reserves_final_cut_then_equal():
    # .0300" ΔØ, three cuts, .0050" reserved for the last: .0125, .0125, .0050 ΔØ
    cuts, prob = split_stock(0.0300 * IN / 2, 3, 0.0050 * IN / 2)
    assert prob is None
    assert [round(2 * c / IN, 6) for c in cuts] == [0.0125, 0.0125, 0.005]


def test_split_flags_impossible_input():
    assert split_stock(0.1, 3, 0.2)[1]           # final larger than the stock
    assert split_stock(0.1, 2, 0.1)[1]           # nothing left for the other cut
    rem, probs = finish_schedule(0.0, 0.0, 2)
    assert probs and "spring" in probs[0]
    rem, probs = finish_schedule(0.0, 0.0, 1)    # one pass: the profile defines the path
    assert not probs and rem == [(0.0, 0.0)]


def test_od_and_z_examples():
    # Ø32 -> Ø28, X leave 0.40 ΔØ, two equal cuts: Ø28.20 then Ø28.00
    rem, _ = finish_schedule(0.20, 0.10, 2)
    assert [round(28.0 + 2 * rx, 4) for rx, _ in rem] == [28.2, 28.0]
    # front face at Z0, Z leave 0.10, two cuts: Z+0.05 then Z0
    assert [round(rz, 4) for _, rz in rem] == [0.05, 0.0]


# ---- extent (Q7, Q8) ------------------------------------------------------------

def _shaft_vertices():
    return [Vertex(0, 24), Vertex(-20, 24, {"type": "fillet", "radius": 0.8}),
            Vertex(-20, 36, {"type": "chamfer", "size": 0.5}), Vertex(-45, 36)]


def test_extent_break_belongs_to_following_segment():
    vs = _shaft_vertices()
    ab = slice_extent(vs, 0, 1).chain
    bd = slice_extent(vs, 1, 3).chain
    assert ab.end == pytest.approx((-19.2, 12.0))       # stops where B's radius starts
    assert bd.start == pytest.approx((-19.2, 12.0))     # Continue profile takes it once
    assert sum(1 for s in bd.segs if hasattr(s, "center")) == 1
    prev = slice_extent(vs, 0, 1, owners={1: "previous"}).chain
    assert prev.end == pytest.approx((-20.0, 12.8))     # explicit override


# ---- stage sequences (Q2, Q5, Q9) ---------------------------------------------

def test_od_default_sequence_joins_face_into_profile():
    j = mx.profile_od()
    plan = plan_job(j, checks=False)
    op = j.operations[0]
    assert plan.stages[op.id]["sequence"] == ["face_rough", "rough", "finish"]
    assert plan.stages[op.id]["face_join"] is True
    assert plan.tool_changes == 1
    st = _ops(plan)
    assert st["face_rough"].tool_number == 1 and st["finish"].tool_number == 2
    # stable stage ids on moves, incoming stock and the NGC sections
    assert {m.op_id for m in plan.moves if m.op_id and m.op_id.startswith(op.id)} >= \
        {f"{op.id}#face_rough", f"{op.id}#rough", f"{op.id}#finish"}
    assert f"{op.id}#rough" in plan.incoming
    assert j.operation(f"{op.id}#finish") is op and parent_id(f"{op.id}#finish") == op.id
    # the final finish cut runs from the centre across the rim into the
    # profile with no rapid in between (one connected chain)
    fin = [m for m in st["finish"].moves]
    last = max(m.pass_id for m in fin if m.pass_id is not None)
    cut = [m for m in fin if m.pass_id == last and m.kind is not MoveKind.RAPID]
    assert cut[0].end[1] == pytest.approx(0.0, abs=1e-6)           # starts at the centre
    assert min(m.end[0] for m in cut) <= -45.0 + 1e-6               # runs down the whole profile
    assert all(m.kind is not MoveKind.RAPID for m in cut)
    # two distinct finish cuts, never a repeat
    sched = st["finish"].stats["schedule"]
    assert [s["x_left"] for s in sched] == [0.2, 0.0] and st["finish"].stats["pass_kinds"] == ["cut", "cut"]
    # material: face at Z0, journal at Ø24 behind it
    sec = plan.section
    assert sec.radial_extent(0.03, "od") is None
    assert 2 * sec.radial_extent(-10.0, "od") == pytest.approx(24.0, abs=0.02)
    ngc = post(plan, j, get_profile(j.machine)).text
    assert "Rough face" in ngc and "- Finish (" in ngc


def test_early_face_finish_is_t1_t2_t1_t2_and_protects_support():
    j = mx.profile_od_early_face()
    plan = plan_job(j, checks=False)
    op = j.operations[0]
    assert plan.stages[op.id]["sequence"] == ["face_rough", "face_finish", "rough", "finish"]
    assert [e["tool"] for e in _events(plan, "tool_change")] == [2, 1, 2]
    st = _ops(plan)
    assert st["face_finish"].stats["finish_levels"] == [0.0]
    # the face is complete before any profile removal: the incoming stock of
    # the profile roughing already has the finished face plane
    inc = plan.incoming[f"{op.id}#rough"]
    assert inc.radial_extent(0.03, "od") is None and inc.radial_extent(-0.03, "od") == pytest.approx(20.0)
    # the profile finish does not recut the face
    fin = [m for m in st["finish"].moves if m.kind is not MoveKind.RAPID and m.end]
    assert min(abs(m.end[1]) for m in fin) > 10.0


def test_same_tool_stages_update_feed_and_rpm_without_tool_change():
    j = mx.profile_id()
    plan = plan_job(j, checks=False)
    assert plan.tool_changes == 0
    sp = [e["rpm"] for e in _events(plan, "spindle")]
    assert sp == [700.0, 700.0, 900.0]                    # each stage sets its own speed
    st = _ops(plan)
    assert {m.feed for m in st["finish"].moves if m.kind is MoveKind.FEED} == {0.06}
    assert {m.feed for m in st["rough"].moves if m.kind is MoveKind.FEED} == {0.15}


def test_id_profile_targets_and_face_band():
    j = mx.profile_id()
    plan = plan_job(j, checks=False)
    st = _ops(plan)
    # Ø20 bore to Ø22, X leave 0.30 ΔØ: rough Ø21.70, finish Ø21.85 then Ø22.00
    assert [round(22.0 - s["x_left"], 4) for s in st["finish"].stats["schedule"]] == [21.85, 22.0]
    fr = st["face_rough"].stats
    assert fr["band"] == [20.0, 40.0] and fr["band_source"]["inner"].startswith("bore")
    assert fr["rough_levels"] == [0.55, 0.1]
    assert 2 * plan.section.radial_extent(-10.0, "id") == pytest.approx(22.0, abs=0.02)


def test_rough_only_keeps_allowances_and_zero_is_explicit():
    j = mx.profile_od()
    op = j.operations[0]
    op.params["finish"]["enabled"] = False
    plan = plan_job(j, checks=False)
    assert plan.stages[op.id]["sequence"] == ["face_rough", "rough"]
    assert "ROUGH_ONLY" in _codes(plan)
    assert op.params["leave_radial"] == 0.2 and op.params["leave_axial"] == 0.1
    zeroed = zero_allowances(op)
    assert zeroed["leave_radial"] == 0.0 and zeroed["leave_axial"] == 0.0
    assert op.params["leave_radial"] == 0.2          # nothing applied implicitly


def test_finish_only_is_one_pass_to_size_without_synthetic_rough():
    j = mx.profile_od()
    op = j.operations[0]
    op.params["rough"]["enabled"] = False
    op.params["finish"]["passes"] = 1
    plan = plan_job(j, checks=False)
    assert plan.stages[op.id]["sequence"] == ["finish"]
    assert plan.tool_changes == 0 and _events(plan, "first_tool")[0]["tool"] == 2
    assert _ops(plan)["finish"].stats["pass_kinds"] == ["cut"]


def test_no_active_stage_is_flagged_not_runnable():
    j = mx.profile_od()
    op = j.operations[0]
    op.params["rough"]["enabled"] = op.params["finish"]["enabled"] = False
    plan = plan_job(j, checks=False)
    assert "PROFILE_EMPTY" in _codes(plan, "warning") and not plan.ops


def test_id_contour_is_unavailable_never_standard():
    j = mx.profile_id()
    j.operations[0].params["rough"]["strategy"] = "contour"
    plan = plan_job(j, checks=False)
    assert "CONTOUR_ID_UNAVAILABLE" in _codes(plan, "refuse")
    assert "rough" not in _ops(plan)


def test_partial_finish_extent_leaves_allowance_outside():
    j = mx.profile_od()
    op = j.operations[0]
    op.params["face"]["enabled"] = False
    op.params["finish"].update({"passes": 1, "extent": {"start": "A", "end": "B"}})
    plan = plan_job(j, checks=False)
    st = _ops(plan)
    fin = [m for m in st["finish"].moves if m.kind is not MoveKind.RAPID and m.end]
    assert min(m.end[0] for m in fin) > -21.0          # A-B only (plus lead-out)
    # the Ø36 journal still carries the X allowance for later operations
    assert 2 * plan.section.radial_extent(-35.0, "od") == pytest.approx(36.4, abs=0.03)


def test_rough_uses_explicit_linked_finish_not_later_ops():
    j = mx.profile_od()
    j.operations[0].params["finish"]["passes"] = 1
    plan = plan_job(j, checks=False)
    assert "CLEANUP_REDUNDANT" not in _codes(plan)


def test_stage_findings_carry_parent_and_stage():
    j = mx.profile_od()
    j.operations[0].params["finish"]["comp"] = "auto"
    plan = plan_job(j, checks=False)
    f = next(f for f in plan.findings if f.code == "COMP_AUTO")
    assert f.op_id == j.operations[0].id and f.stage == "finish" and f.to_dict()["stage"] == "finish"
    assert stage_label(f"{f.op_id}#face_rough") == "Rough face"


# ---- face stock (Auto / measured) ---------------------------------------------

def _face_job(blank_front, z=0.0, stage="both", **prm):
    j = new_job("in", "face")
    j.setup.blank = {"d_outer": 2.0 * IN, "d_inner": 0.0, "z_front": blank_front, "z_back": -3 * IN}
    t = ensure_tool(j, 1, "turn_od", nose_radius=0.4)
    params = {"z": z, "d_outer": 2.0 * IN, "d_inner": 0.0, "doc": 0.030 * IN, "leave_z": 0.010 * IN,
              "stage": stage, "feed": 0.15}
    params.update(prm)
    j.operations.append(Operation(new_id("op"), "face", "Face", tool_id=t.id, params=params))
    return j


def test_help_example_face_schedule_and_boss_outside_band():
    j = _face_job(0.100 * IN)
    # an unrelated boss at +.200" outside the band must not add passes
    j.setup.stock.append({"id": "boss", "kind": "od", "d": 3.0 * IN, "d_min": 2.6 * IN,
                          "z_front": 0.200 * IN, "z_back": 0.0})
    plan = plan_job(j, checks=False)
    st = plan.ops[0].stats
    assert st["stock_front"] == pytest.approx(0.100 * IN)
    assert st["material_to_remove"] == pytest.approx(0.100 * IN)
    assert [round(v / IN, 4) for v in st["rough_levels"]] == [0.07, 0.04, 0.01]
    assert st["finish_levels"] == [0.0]


def test_face_thinner_than_leave_skips_rough_and_reports_actual():
    j = _face_job(0.006 * IN)
    plan = plan_job(j, checks=False)
    st = plan.ops[0].stats
    assert st["rough_levels"] == [] and st["finish_levels"] == [0.0]
    assert st["leave_actual"] == pytest.approx(0.006 * IN, abs=1e-4)
    assert "FACE_LEAVE_ACTUAL" in _codes(plan)


def test_face_unknown_front_is_one_pass_with_notice():
    j = _face_job(0.1 * IN)
    j.setup.blank = None
    j.setup.stock.append({"id": "s", "kind": "od", "d": 2.0 * IN, "z_front": 0.0, "z_back": -IN})
    j.operations[0].params.pop("d_outer")
    j.operations[0].params["d_outer"] = 2.0 * IN
    plan = plan_job(j, checks=False)
    st = plan.ops[0].stats
    assert st["stock_source"].startswith("Auto: Unknown") and st["levels"] == [0.0]
    assert "STOCK_ASSUMED" in _codes(plan)


def test_face_measured_front_declared_once_and_conflict_needs_confirmation():
    # saw-cut stock measured at +.150": unknown space in front of the blank
    # becomes declared material once and is roughed
    j = _face_job(0.100 * IN, stock_front=0.150 * IN)
    plan = plan_job(j, checks=False)
    st = plan.ops[0].stats
    assert st["stock_source"] == "measured" and st["declared"]["applied"]
    assert [round(v / IN, 4) for v in st["rough_levels"]][-1] == 0.01
    # measured behind the modeled front would discard stock: refused until confirmed
    j = _face_job(0.100 * IN, stock_front=0.050 * IN)
    plan = plan_job(j, checks=False)
    assert "FACE_MEASURED_CONFLICT" in _codes(plan, "refuse")
    j.operations[0].params["confirm_discard"] = True
    plan = plan_job(j, checks=False)
    assert "FACE_MEASURED_CONFLICT" not in _codes(plan) and "FACE_MEASURED_APPLIED" in _codes(plan)
    assert plan.incoming[j.operations[0].id].radial_extent(0.075 * IN, "od") is None


def test_face_already_finished_and_missing_stock():
    plan = plan_job(_face_job(0.0), checks=False)
    assert "FACE_ALREADY_FINISHED" in _codes(plan) and plan.ops[0].stats["levels"] == []
    plan = plan_job(_face_job(-0.010 * IN), checks=False)
    assert "FACE_STOCK_SHORT" in _codes(plan, "warning") and plan.ops[0].stats["levels"] == []


# ---- Form Plunge retirement -----------------------------------------------------

def test_form_plunge_is_retired_not_translated():
    j = mx.profile_od()
    t = ensure_tool(j, 9, "form", nose_radius=0.2)
    j.operations.append(Operation(new_id("op"), "form", "Old form", tool_id=t.id,
                                  params={"z": -10.0, "d_floor": 20.0}))
    plan = plan_job(j, checks=False)
    assert "FORM_RETIRED" in _codes(plan, "refuse")
    assert not any(m.op_id == j.operations[-1].id for m in plan.moves)
    assert j.operations[-1].type == "form" and j.operations[-1].params["d_floor"] == 20.0
