"""UX-B1: cuts into the finished part, shared with the viewer's overcut zone."""
import copy
import json
from pathlib import Path

from convlathe.model.document import Job
from convlathe.plan.job_planner import plan_job
from convlathe.validation.findings import Severity

BEAD = Path(__file__).resolve().parents[2] / "examples" / "bead-contour.json"


def _job(**t1_extra):
    job = Job.from_dict(json.loads(BEAD.read_text()))
    job.tools[0].extra.update(t1_extra)
    return job


def _no_edge_limit(monkeypatch):
    """Plan without the planners' end-edge limit (planners/reach.py), to
    exercise the overcut check on passes that do gouge."""
    import convlathe.planners.contour as PC
    import convlathe.planners.finish as PF
    import convlathe.planners.rough as PR
    for mod in (PC, PF, PR):
        monkeypatch.setattr(mod, "edge_floor", lambda *a, **k: (None, False))


def _overcuts(plan, op_id=None):
    return [f for f in plan.findings if f.code.startswith("PART_OVERCUT")
            and (op_id is None or f.op_id == op_id)]


def test_bead_contour_end_edge_gouge_is_suspected_with_estimated_edge(monkeypatch):
    _no_edge_limit(monkeypatch)
    job = _job()
    plan = plan_job(job)
    rough = job.operations[0].id
    oc = _overcuts(plan, rough)
    assert {f.code for f in oc} == {"PART_OVERCUT_SUSPECTED"}
    assert all(f.severity is Severity.WARNING for f in oc)
    # the R5 recess entry and the Z-34 shoulder, both by the trailing end edge
    spans = sorted(tuple(f.inputs["z_range"]) for f in oc)
    assert len(spans) == 2
    assert spans[0][0] > -34.5 and spans[0][1] < -31.0
    assert spans[1][0] > -24.0 and spans[1][1] < -17.0
    for f in oc:
        assert f.inputs["components"] == ["end_edge"]
        assert f.inputs["max_radial_mm"] > 3.0          # far beyond any sampling artifact
    area = sum(f.inputs["area_mm2"] for f in oc)
    assert 17.0 < area < 19.5                           # the ~18.5 mm2 the viewer shows


def test_bead_contour_gouge_refused_when_end_edge_is_a_tool_fact(monkeypatch):
    _no_edge_limit(monkeypatch)
    job = _job(end_edge=3.0, end_angle=5.0)             # operator-entered edge: a tool fact
    plan = plan_job(job)
    oc = _overcuts(plan, job.operations[0].id)
    assert oc and all(f.code == "PART_OVERCUT" and f.severity is Severity.REFUSE for f in oc)
    assert all(f.inputs["confidence"] == "confirmed" for f in oc)


def test_nose_alone_does_not_gouge_and_plain_turning_is_clean(monkeypatch):
    import convlathe.material.cutter as C
    import convlathe.material.section as S
    orig = C.cutter_for

    def no_end_edge(tool):
        c = orig(tool)
        return C.Cutter([x for x in c.components if x.name != "end_edge"], internal=c.internal,
                        holder_modeled=c.holder_modeled, kind=c.kind)
    monkeypatch.setattr(S, "cutter_for", no_end_edge)
    plan = plan_job(_job(end_edge=3.0, end_angle=5.0))
    assert not _overcuts(plan)


def test_planners_lift_passes_instead_of_gouging():
    # with the end-edge limit the rough contour and the finish stay out of
    # the part behind the Z-34 wall and the R5 bead, for an estimated edge, a
    # known edge, and every compensation mode; the stock left is reported
    for extra in ({}, {"end_edge": 3.0, "end_angle": 5.0}):
        for comp in ("control", "computer", "off"):
            job = _job(**extra)
            job.tools[1].extra.update(extra)
            job.operations[1].params["comp"] = comp
            plan = plan_job(job)
            assert not _overcuts(plan), (extra, comp)
            lim = {f.op_id for f in plan.findings if f.code == "END_EDGE_LIMITED"}
            assert lim == {job.operations[0].id, job.operations[1].id}, (extra, comp)
            fin = next(f for f in plan.findings if f.code == "END_EDGE_LIMITED"
                       and f.op_id == job.operations[1].id)
            zs = [z for r in fin.inputs["runs"] for z in r["z"]]
            assert min(zs) > -38.0 and max(zs) < -19.0     # the R5 bead and the Z-34 wall only
            assert fin.severity is Severity.WARNING


def test_lifted_finish_replays_under_controller_compensation():
    from convlathe.post.linuxcnc import post
    from convlathe.profiles import get_profile
    from convlathe.replay import replay
    from convlathe.replay.compare import compare
    job = _job()
    prof = get_profile(job.machine)
    plan = plan_job(job)
    res = post(plan, job, prof)
    cmp = compare(plan, res, replay(res.text, prof, {t.number: t for t in job.tools}))
    assert cmp.checked > 0 and not cmp.mismatches


def test_plain_profiles_are_not_lifted():
    ex = BEAD.parent
    for name in ("sleeve-solid.json", "sleeve-tube.json", "journal-metric.json"):
        job = Job.from_dict(json.loads((ex / name).read_text()))
        plan = plan_job(job)
        assert not [f for f in plan.findings if f.code == "END_EDGE_LIMITED"], name
