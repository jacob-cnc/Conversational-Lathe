"""End to end: every example plans without refusal, posts, and replays clean."""

from pathlib import Path

import pytest

from convlathe.model import io
from convlathe.plan.job_planner import plan_job
from convlathe.post.linuxcnc import post
from convlathe.profiles import get_profile
from convlathe.replay import replay
from convlathe.replay.compare import compare
from convlathe.replay.cycles import check_native_cycles

EXAMPLES = sorted((Path(__file__).parents[2] / "examples").glob("*.json"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_example(path):
    job = io.load(path)
    prof = get_profile(job.machine)
    plan = plan_job(job)
    assert not [f for f in plan.findings if f.severity.value == "refuse"]
    res = post(plan, job, prof)
    assert not [f for f in res.findings if f.code == "POST_IMPLICIT_TOOL_CHANGE"]
    assert res.text.count(" M6") == sum(1 for m in plan.moves if (m.event or {}).get("type") in ("tool_change", "first_tool"))
    cmp = compare(plan, res, replay(res.text, prof, {t.number: t for t in job.tools}))
    assert cmp.checked > 0 and not cmp.mismatches
    assert not check_native_cycles(plan, res)
