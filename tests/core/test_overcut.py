"""UX-B1 part overcut check and UX-B2 target bounds (Codex 2026-12-18)."""

import json
import os

from convlathe import profiles
from convlathe.geometry.part import op_allowance, target_columns
from convlathe.material.section import Section
from convlathe.model.document import Job
from convlathe.plan.job_planner import plan_job
from convlathe.validation.checks import check_plan

EX = os.path.join(os.path.dirname(__file__), "..", "..", "examples")


def _job(name):
    with open(os.path.join(EX, name)) as fh:
        return Job.from_dict(json.load(fh))


def _overcuts(job):
    plan = plan_job(job, checks=False)
    return [f for f in check_plan(plan, job, profiles.INDUSTRY_ZX) if f.code.startswith("PART_OVERCUT")]


def test_bead_contour_trailing_edge_is_suspected_not_refused():
    # The finish asks a right-hand VNMG to descend the back-facing wall at
    # Z-34; its trailing end edge cuts the Ø40 shoulder. The edge geometry is
    # estimated, so this is a warning, not a refusal, and the nose never gouges.
    fs = _overcuts(_job("bead-contour.json"))
    assert fs and all(f.code == "PART_OVERCUT_SUSPECTED" for f in fs)
    assert {f.inputs["component"] for f in fs} == {"edge"}
    for f in fs:
        assert f.inputs["confidence"] == "suspected"
        assert f.inputs["max_radial"] > 1.0 and f.move_ids


def test_clean_examples_have_no_overcut():
    for name in ("sleeve-solid.json", "sleeve-tube.json", "journal-metric.json", "face-groove.json"):
        assert _overcuts(_job(name)) == [], name


def test_check_bounds_are_conservative_on_walls():
    job = _job("bead-contour.json")
    sec = Section.from_setup(job)
    tc = target_columns(job, sec.z_min, sec.dz, sec.n)
    for i in range(tc.n):
        if tc.outer[i] is not None and tc.outer_lo[i] is not None:
            assert tc.outer_lo[i] <= tc.outer[i] + 1e-9


def test_face_groove_allowance_order():
    job = _job("face-groove.json")
    op = job.operations[0]
    op.params.update(leave_floor=0.3, leave_wall=0.1)
    # face groove: floor is axial (Z), walls are radial (X)
    assert op_allowance(op, job) == (0.1, 0.3)
    # without the job the OD/ID order is kept
    assert op_allowance(op) == (0.3, 0.1)


def test_id_only_target_is_outline_not_fill():
    from convlathe.geometry.part import part_zones
    job = _job("sleeve-solid.json")
    job.features = [f for f in job.features if f.side == "id"]
    pz = part_zones(job, Section.from_setup(job))
    assert pz.area("target") == 0.0
    assert pz.outlines() and pz.confidence()["outline_only"]


def test_thread_target_marked_approximate():
    from convlathe.geometry.part import part_zones
    job = _job("two-start.json")
    pz = part_zones(job, Section.from_setup(job))
    assert pz.area("approx") > 0 and pz.confidence()["approximate_features"]
