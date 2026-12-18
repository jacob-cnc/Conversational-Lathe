"""Codex thread-start finding: start/pass identity is explicit, never decoded
from pass_id; every stroke of every start is checked; phase is judged from
actual entries."""
import copy

from convlathe.model import io
from convlathe.plan.job_planner import plan_job
from convlathe.plan.moves import MoveKind
from convlathe.profiles import get_profile
from convlathe.threads.sync import check_starts, thread_identity

EX = "examples/two-start.json"


def _job(starts, native, approach=None, angle=None, rpm=None):
    job = io.load(EX)
    f = job.features[0]
    f.params["starts"] = starts
    op = [o for o in job.operations if o.type == "thread"][0]
    op.params["native"] = native
    if approach is not None:
        op.params["approach"] = approach
    if angle is not None:
        op.params["infeed_angle"] = angle
    if rpm is not None:
        op.params["rpm"] = rpm
    return job, op


def _codes(plan, op):
    return {f.code: f for f in plan.findings if f.op_id == op.id}


def test_late_explicit_entries_are_refused_without_stock():
    # Codex: intentionally invalid (approach 0.75 mm, 29.5 deg infeed, 60 rpm), blank absent
    for native in (False, True):
        job, op = _job(1, native, approach=0.75, angle=29.5, rpm=60)
        job.setup.blank = None
        plan = plan_job(job, get_profile(job.machine))
        f = _codes(plan, op).get("SYNC_DISPLACEMENT_IN_WORK")
        assert f is not None and f.severity.name == "REFUSE", native
        assert "pass" in f.message and f.inputs["late"] >= 1


def test_every_pass_of_start_one_is_grouped_under_start_one():
    job, op = _job(2, False)
    plan = plan_job(job, get_profile(job.machine))
    strokes = [m for m in plan.moves if m.op_id == op.id and m.kind is MoveKind.THREAD]
    ids = [thread_identity(m) for m in strokes]
    assert all(i is not None for i in ids)
    assert {i["start"] for i in ids} == {0, 1}
    per = {k: [i["pass"] for i in ids if i["start"] == k] for k in (0, 1)}
    assert per[0] == per[1] == list(range(len(per[0])))
    assert not {"START_MISSING", "START_PHASE", "START_UNEXPECTED"} & set(_codes(plan, op))


def _args(job):
    f = job.features[0].params
    return dict(z_work=0.0, z_end=-25.4, accel=0.0, pitch=3.175, starts=2)


def test_missing_start_and_duplicated_phase_are_found():
    for native in (False, True):
        job, op = _job(2, native)
        plan = plan_job(job, get_profile(job.machine))
        moves = [m for m in plan.moves if m.op_id == op.id]
        assert not [c for c in check_starts(moves, **_args(job)) if c["severity"] == "refuse"], native
        # fault 1: drop the second start
        def start_of(m):
            subs = m.expand or [m]
            ids = [thread_identity(x) for x in subs if thread_identity(x)]
            return ids[0]["start"] if ids else (m.cycle or {}).get("start", 0)
        only0 = [m for m in moves if start_of(m) == 0]
        assert "START_MISSING" in {c["code"] for c in check_starts(only0, **_args(job))}, native
        # fault 2: start 2 replays start 1's coordinates but keeps its identity
        dup = []
        first = [copy.deepcopy(m) for m in moves if start_of(m) == 0]
        for m in first:
            m = copy.deepcopy(m)
            for x in (m.expand or [m]):
                ident = thread_identity(x)
                if ident is not None:
                    x.cycle = dict(x.cycle, thread=dict(ident, start=1))
            dup.append(m)
        codes = {c["code"] for c in check_starts(first + dup, **_args(job))}
        assert "START_PHASE" in codes, native


def test_strokes_without_identity_are_refused_for_multistart():
    job, op = _job(2, False)
    plan = plan_job(job, get_profile(job.machine))
    moves = [copy.deepcopy(m) for m in plan.moves if m.op_id == op.id]
    for m in moves:
        if m.kind is MoveKind.THREAD:
            m.cycle = {"k": m.cycle["k"]}
    assert "START_UNIDENTIFIED" in {c["code"] for c in check_starts(moves, **_args(job))}
