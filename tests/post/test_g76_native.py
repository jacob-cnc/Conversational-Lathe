"""G76 native model vs posted words (Jacob, PR 2 follow-up on L5)."""

import dataclasses
import re

import pytest

from convlathe.model import io
from convlathe.plan.job_planner import plan_job
from convlathe.post.linuxcnc import post
from convlathe.profiles import get_profile
from convlathe.replay import replay
from convlathe.replay.cycles import check_native_cycles
from convlathe.threads.g76 import g76_motion

EX = "examples/two-start.json"


def _job(side="od", angle=None, starts=2):
    job = io.load(EX)
    f = job.features[0]
    f.side = side
    f.params["starts"] = starts
    if side == "id":
        f.params["d_major"] = 40.0
        job.tools[0].kind = "thread_id"
    op = [o for o in job.operations if o.type == "thread"][0]
    op.params["native"] = True
    if angle is not None:
        op.params["infeed_angle"] = angle
    return job


def _post(job, units, profile=None):
    prof = profile or get_profile(job.machine)
    plan = plan_job(job, prof)
    res = post(plan, job, prof, units)
    return plan, res, prof


def test_first_compound_pass_ends_short_of_z_end():
    # Jacob's fixture: P6.35 Z-25.4 I-2 J1.041066 K3.895312 R2 Q29.5 (G7) -> first end Z-24.592573
    steps = g76_motion((12.7, 14.7), -25.4, -1.0, 1.041066 / 2, 3.895312 / 2, 29.5, 2, 1)
    first = next(s for s in steps if s[0] == "thread")
    assert abs(first[1] - (-24.592573)) < 1e-5
    last = [s for s in steps if s[0] == "thread"][-1]
    assert abs(last[1] - (-25.4)) < 1e-9
    assert steps[-1] == ("rapid", -25.4, 14.7)


@pytest.mark.parametrize("units", ["mm", "in"])
@pytest.mark.parametrize("side", ["od", "id"])
@pytest.mark.parametrize("angle", [0.0, 29.5])
@pytest.mark.parametrize("starts", [1, 2])
@pytest.mark.parametrize("diameter_mode", [True, False])
def test_native_expansion_matches_posted_words(units, side, angle, starts, diameter_mode):
    job = _job(side, angle, starts)
    prof = dataclasses.replace(get_profile(job.machine), diameter_mode=diameter_mode)
    plan, res, prof = _post(job, units, prof)
    assert res.text.count("G76") == starts
    rep = replay(res.text, prof, {t.number: t for t in job.tools})
    assert not check_native_cycles(plan, res, rep)


@pytest.mark.parametrize("units", ["mm", "in"])
def test_checker_catches_reversed_i_and_changed_angle(units):
    job = _job()
    plan, res, prof = _post(job, units)
    flipped = dataclasses.replace(res, text=re.sub(r"G76 (.*?) I-", r"G76 \1 I", res.text))
    assert check_native_cycles(plan, flipped)
    # same pass count, different compound angle
    q0 = dataclasses.replace(res, text=res.text.replace("Q29.5", "Q0"))
    assert check_native_cycles(plan, q0)


def test_tc6_rounding_tie_gets_no_sliver_pass():
    """TC-6: inch 1.5 mm pitch under G7 made J*sqrt(9) == K in decimal but one
    ulp short in the interpreter's inch float sum; the post bumps J."""
    from convlathe.threads.g76 import g76_depths
    assert len(g76_depths(-0.0787 / 2, 0.024151 / 2, 0.072453 / 2, 2, 0)) == 10   # the sliver
    job = _job("od", 0.0, 1)
    job.features[0].params["pitch"] = 1.5
    plan, res, prof = _post(job, "in")
    line = next(ln for ln in res.text.splitlines() if ln.startswith("G76"))
    assert "J0.024152" in line
    rep = replay(res.text, prof, {t.number: t for t in job.tools})
    assert not check_native_cycles(plan, res, rep)


def test_tc6_unreachable_target_refuses_native_cycle():
    """TC-6 follow-up: the frozen pass count is the target; if no J within three
    1e-6 steps reaches it, the post refuses instead of emitting the cycle."""
    job = _job("od", 0.0, 1)
    prof = get_profile(job.machine)
    plan = plan_job(job, prof)
    cyc = next(m for m in plan.moves if m.kind.value == "cycle")
    assert cyc.cycle["cut_passes"] >= 2
    cyc.cycle["cut_passes"] += 3                 # unreachable by +3e-6 on J
    res = post(plan, job, prof, "in")
    assert any(f.code == "POST_G76_NOT_EQUIVALENT" and f.severity.value == "refuse" for f in res.findings)
