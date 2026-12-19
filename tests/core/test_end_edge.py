"""UX-B3: one physical end edge, angle and length resolved independently."""

import json
import math
from pathlib import Path

import pytest

from convlathe.material.cutter import cutter_for
from convlathe.model.document import Job, ProjectTool
from convlathe.plan.job_planner import plan_job
from convlathe.tools import mounting
from convlathe.tools.edges import end_edge
from convlathe.validation.findings import Severity

BEAD = Path(__file__).resolve().parents[2] / "examples" / "bead-contour.json"


def _tool(q, internal, hand, ij=(95.0, 175.0), insert="CNMG432", nr=0.4, **extra):
    left = hand == "left"
    f, b = (mounting.mount(*ij, left, internal) if ij else (None, None))
    return ProjectTool(id="t", number=1, kind="bore" if internal else "turn_od", nose_radius=nr,
                       front_angle=f, back_angle=b, insert=insert, orientation=q, hand=hand,
                       extra=dict(extra, **({"angle_convention": "axis"} if ij else {})))


POSES = [("RH OD", 2, False, "right"), ("LH OD", 1, False, "left"),
         ("RH ID", 3, True, "right"), ("LH ID", 4, True, "left")]


@pytest.mark.parametrize("name,q,internal,hand", POSES)
def test_endpoints_per_pose(name, q, internal, hand):
    t = _tool(q, internal, hand)
    e = end_edge(t)
    trail = -1.0 if t.tip_dir()[0] > 0 else 1.0
    out = -1.0 if internal else 1.0
    # mounted I/J give the direction: 5 deg rise away from the work, trailing the cut
    assert e.angle_source == "mounted I/J" and abs(e.angle - 5.0) < 1e-6
    assert e.direction[0] * trail > 0.99 and e.direction[1] * out > 0
    # tangent point on the nose circle, on the work side, perpendicular to the edge
    assert abs(math.hypot(*e.tangent) - 0.4) < 1e-9
    assert e.tangent[1] * out < 0
    assert abs(e.tangent[0] * e.direction[0] + e.tangent[1] * e.direction[1]) < 1e-9
    # usable length runs along the edge from the tangent point
    assert abs(math.hypot(e.end[0] - e.tangent[0], e.end[1] - e.tangent[1]) - e.usable) < 1e-9
    # the material model sweeps exactly these endpoints
    comp = next(c for c in cutter_for(t).components if c.name == "end_edge")
    assert tuple(comp.poly[1]) == pytest.approx(e.tangent) and tuple(comp.poly[2]) == pytest.approx(e.end)
    # I/J directions stay provisional until the convention is verified (TE-1)
    assert e.angle_assumed and e.assumed


def test_steep_edge_length_is_along_the_edge_not_z():
    # bead T2: VNMG at I93/J128 rises 52 deg; 3 mm along the edge reaches far less in Z
    t = _tool(2, False, "right", ij=(93.0, 128.0), insert="VNMG", end_edge=3.0)
    e = end_edge(t)
    assert abs(e.angle - 52.0) < 1e-6 and e.angle_source == "mounted I/J"
    assert abs(e.usable - 3.0) < 1e-9 and not e.length_assumed
    assert e.reach < 0.4 + 3.0 * math.cos(math.radians(52.0)) + 1e-6
    assert e.reach < 2.3                     # the old model took 3 mm of Z travel


def test_length_only_override_keeps_estimated_angle():
    t = _tool(2, False, "right", ij=None, insert="", end_edge=2.0)
    e = end_edge(t)
    assert not e.length_assumed and e.angle_assumed and e.assumed
    assert e.angle_source == "default" and abs(e.angle - 3.0) < 1e-9


def test_operator_angle_and_length_are_verified():
    e = end_edge(_tool(2, False, "right", end_edge=2.0, end_angle=30.0))
    assert not e.assumed and e.angle_source == "operator"


def test_half_edge_and_sizeless_insert_lengths_are_estimates():
    assert end_edge(_tool(2, False, "right", insert="CNMG432")).length_assumed
    assert end_edge(_tool(2, False, "right", insert="VNMG", ij=(93.0, 128.0))).length_assumed


def test_invalid_or_wrong_pose_ij_are_not_used():
    bad = _tool(2, False, "right", ij=None, insert="VNMG")
    bad.front_angle, bad.back_angle = 93.0, 52.0                 # J below I
    assert end_edge(bad).angle_source != "mounted I/J"
    wrong = _tool(3, True, "right", ij=None)                      # boring bar carrying RH OD I/J
    wrong.front_angle, wrong.back_angle = 95.0, 175.0
    assert end_edge(wrong).angle_source != "mounted I/J"


def _bead(**t2):
    job = Job.from_dict(json.loads(BEAD.read_text()))
    job.tools[1].extra.update(t2)
    return job


def _no_finish_limit(monkeypatch):
    # roughing keeps its limit, so the shoulder is still there for T2
    import convlathe.planners.finish as PF
    monkeypatch.setattr(PF, "edge_floor", lambda *a, **k: (None, False))


def _finish_overcuts(job, plan):
    return [f for f in plan.findings if f.code.startswith("PART_OVERCUT") and f.op_id == job.operations[1].id]


def test_bead_t2_suspected_with_estimated_edge_confirmed_with_verified(monkeypatch):
    _no_finish_limit(monkeypatch)
    job = _bead()                            # I/J direction (provisional), no insert size
    oc = _finish_overcuts(job, plan_job(job))
    assert oc and {f.code for f in oc} == {"PART_OVERCUT_SUSPECTED"}
    job = _bead(end_edge=3.0, end_angle=52.0)   # operator-entered edge: both properties known
    oc = _finish_overcuts(job, plan_job(job))
    assert oc and all(f.code == "PART_OVERCUT" and f.severity is Severity.REFUSE for f in oc)


def test_bead_t2_with_limiting_leaves_stock_instead():
    job = _bead()
    plan = plan_job(job)
    assert not _finish_overcuts(job, plan)
    assert any(f.code == "END_EDGE_LIMITED" and f.op_id == job.operations[1].id for f in plan.findings)
