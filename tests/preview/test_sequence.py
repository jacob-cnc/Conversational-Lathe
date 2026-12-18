"""Preview PR A: one execution sequence (docs/build/preview-architecture.md)."""
import copy

import pytest

from convlathe.model import io
from convlathe.model.document import Operation
from convlathe.plan.job_planner import plan_job
from convlathe.plan.moves import Move, MoveKind, Plan, Purpose
from convlathe.preview import sequence as S


def _g76_job():
    job = io.load("examples/two-start.json")
    op = [o for o in job.operations if o.type == "thread"][0]
    op.params["native"] = True
    return job


def test_two_start_g76_expands_every_stroke_once():
    job = _g76_job()
    plan = plan_job(job, checks=False)
    before = copy.deepcopy(plan.moves)
    seq = S.build(plan, job)
    assert repr(plan.moves) == repr(before)                     # read-only
    assert len(seq.spans) == 128 and not seq.gaps
    assert list(seq.cycle_parents.values()) == ["G76", "G76"]
    strokes = [s for s in seq.spans if s.cycle == "G76" and s.stroke]
    assert len(strokes) == 30
    assert {s.thread_start for s in strokes} == {0, 1}           # start kept apart from pass
    assert max(s.stroke for s in strokes) == 15
    parents = list(seq.cycle_parents)
    first, second = seq.by_parent[parents[0]], seq.by_parent[parents[1]]
    assert len(first) == 61 and len(second) == 61                # 46 rapids + 15 strokes each
    end1 = seq.spans[first[-1]].end
    assert end1[0] == pytest.approx(-25.4) and end1[1] == pytest.approx(13.7)
    # the second start begins where the first ended: no false diagonal to park
    nxt = seq.spans[first[-1] + 1]
    assert nxt.start == end1
    assert S.seek_move(seq, parents[1]).span == second[0]
    assert seq.spans[-1].purpose is Purpose.PARK


def test_reference_normalization_before_dedup():
    job = _g76_job()
    plan = plan_job(job, checks=False)
    seq = S.build(plan, job)
    tool = job.tools[0]
    i = next(k for k, s in enumerate(seq.spans) if s.purpose is Purpose.APPROACH and s.ref == "tip")
    a, b = seq.spans[i - 1], seq.spans[i]
    assert a.ref == "centre"
    if a.end == b.end:            # same numbers, different references: not a duplicate
        assert S.controlled_point(a, a.end, tool) != S.controlled_point(b, b.end, tool)


def test_sleeve_tools_first_approach_and_park():
    job = io.load("examples/sleeve-solid.json")
    plan = plan_job(job, checks=False)
    seq = S.build(plan, job)
    assert len(seq.spans) == 139      # R3: entries split at the rapid-to-feed transition; N3: finish lead-ins are not split (R3-Q1)
    assert seq.spans[0].start == S.start_pose(job) and seq.spans[0].length > 0
    order = []
    for s in seq.spans:
        if not order or order[-1] != s.tool:
            order.append(s.tool)
    assert order == [1, 4, 1, 2, 3, 5]
    assert all(s.op_id is None and s.tool == 5 for s in seq.spans[-2:])
    assert any(s.length == 0 for s in seq.spans)                 # zero-length rows keep identity
    changes = [e for e in seq.events if e.type == "tool_change"]
    for e in changes:        # park with the outgoing tool, approach with the incoming tool
        assert seq.spans[e.before_span - 1].tool != e.tool and seq.spans[e.before_span].tool == e.tool
        assert e.stops


def test_native_g83_children():
    import sys
    sys.path.insert(0, "tests/planners")
    from test_planners import job as pjob
    from convlathe.profiles import INDUSTRY_ZX
    j = pjob()
    j.features = []
    j.operations = [Operation("d", "drill", tool_id="d1",
                              params={"depth": 20, "peck": 5, "native": True, "r_clear": 1})]
    plan = plan_job(j, INDUSTRY_ZX, checks=False)
    seq = S.build(plan, j)
    kids = [s for s in seq.spans if s.cycle == "G83"]
    assert len(kids) == 14
    feeds = [s for s in kids if s.kind is not MoveKind.RAPID]
    assert len(feeds) == 5 and [s.stroke for s in feeds] == [1, 2, 3, 4, 5]
    assert feeds[-1].end[0] == pytest.approx(-20)
    assert len({s.parent_id for s in kids}) == 1 and [s.child for s in kids] == list(range(14))


def test_gaps_are_never_connected():
    m = [Move(MoveKind.EVENT, purpose=Purpose.SETUP, event={"type": "first_tool", "tool": 1}),
         Move(MoveKind.RAPID, (5, 10), Purpose.APPROACH),
         Move(MoveKind.FEED, (5, 10), Purpose.CUT),                       # zero length
         Move(MoveKind.EVENT, event={"type": "custom", "text": "G0 X0"}),
         Move(MoveKind.FEED, (0, 10), Purpose.CUT),
         Move(MoveKind.CYCLE, (0, 0), Purpose.CUT, cycle={"g": "G83"}),  # no expansion
         Move(MoveKind.RAPID, (2, 0), Purpose.RETRACT)]
    for k, mv in enumerate(m):
        mv.move_id = f"x:{k}"
    seq = S.build(Plan(1, moves=m), None, start=None)
    assert [s.gap_before for s in seq.spans] == [True, False, True, True]
    assert seq.spans[0].start is None and seq.spans[1].length == 0
    assert seq.spans[2].points() == [(0, 10)]
    assert any(e.type == "cycle_unexpanded" for e in seq.events)
    seq2 = S.build(Plan(1, moves=m[:2]), None, start=(50, 50))
    assert seq2.spans[0].start == (50, 50)


def test_cursor_steps_and_seeks():
    m = [Move(MoveKind.RAPID, (k, 1.0), Purpose.LINK) for k in range(4)]
    for k, mv in enumerate(m):
        mv.move_id = f"o:{k + 1}"
    seq = S.build(Plan(1, moves=m), None, start=(10, 1))
    cur = S.step(seq, S.Cursor(None), 1)
    assert (cur.span, cur.fraction) == (0, 1.0)                  # overview -> first endpoint
    assert S.step(seq, S.Cursor(2, 0.5), 1).span == 2            # mid-span forward -> its end
    back = S.step(seq, S.Cursor(2, 0.5), -1)
    assert (back.span, back.fraction) == (1, 1.0)                # mid-span back -> its start
    assert S.seek_move(seq, "o:1").span == 0                     # seek to index zero works
    assert S.position(seq, S.Cursor(0, 0.5)) == pytest.approx((5.0, 1.0))
    cum = S.cumulative(seq, [1, 0, 2, 1])
    assert S.locate(cum, 2.0) == (2, 0.5)
