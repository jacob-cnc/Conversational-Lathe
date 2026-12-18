"""Preview PR C: distance-based continuous playback with a fake clock."""
import pytest

from convlathe.model import io
from convlathe.plan.job_planner import plan_job
from convlathe.plan.moves import Move, MoveKind, Plan, Purpose
from convlathe.preview import sequence as S
from convlathe.preview.timing import FEED_MM_S, MAX_STEP_S, Player


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _seq(moves, start=(0.0, 10.0)):
    for k, m in enumerate(moves):
        m.move_id = f"o:{k + 1}"
    return S.build(Plan(1, moves=moves), None, start=start)


def _run(p, clk, secs, frame=1 / 60):
    end = clk.t + secs
    while clk.t < end - 1e-12:
        clk.t = min(end, clk.t + frame)
        p.tick()


def _pos(p):
    i, f = p.position()
    return p.seq.spans[i].point_at(f)


def test_split_line_same_position_at_same_time():
    one = _seq([Move(MoveKind.FEED, (-20.0, 10.0))])
    many = _seq([Move(MoveKind.FEED, (-0.2 * (k + 1), 10.0)) for k in range(100)])
    for seq in (one, many):
        clk = Clock()
        p = Player(seq, clock=clk)
        p.play()
        _run(p, clk, 0.48, frame=0.013)       # 0.48 s at 20.83 mm/s = 10 mm
        assert _pos(p)[0] == pytest.approx(-10.0, abs=1e-9)
    assert FEED_MM_S * 0.24 == pytest.approx(5.0)


def test_arcs_both_senses_and_full_circle_stay_on_radius():
    for ccw in (True, False):
        kind = MoveKind.ARC_CCW if ccw else MoveKind.ARC_CW
        seq = _seq([Move(kind, (-10.0, 10.0), center=(-5.0, 10.0))])
        clk = Clock()
        p = Player(seq, clock=clk)
        p.play()
        _run(p, clk, seq.spans[0].length / FEED_MM_S / 2)
        z, r = _pos(p)
        assert ((z + 5) ** 2 + (r - 10) ** 2) ** 0.5 == pytest.approx(5.0, abs=1e-9)
        assert r == pytest.approx(15.0 if ccw else 5.0, abs=1e-6)   # CCW (z right, r up) passes over the top
    full = _seq([Move(MoveKind.ARC_CCW, (0.0, 10.0), center=(0.0, 5.0))])
    assert full.spans[0].length == pytest.approx(2 * 3.141592653589793 * 5)


def test_speed_change_keeps_position_and_pause_freezes():
    seq = _seq([Move(MoveKind.FEED, (-20.0, 10.0))])
    clk = Clock()
    p = Player(seq, clock=clk)
    p.play()
    _run(p, clk, 0.24)
    before = _pos(p)
    p.set_speed(200)
    assert _pos(p) == pytest.approx(before)
    _run(p, clk, 0.12)                          # double speed: another 5 mm
    assert _pos(p)[0] == pytest.approx(-10.0, abs=1e-9)
    p.pause()
    clk.t += 5
    p.tick()
    assert _pos(p)[0] == pytest.approx(-10.0, abs=1e-9)


def test_stall_is_capped_and_zero_spans_take_no_time():
    seq = _seq([Move(MoveKind.FEED, (0.0, 10.0)), Move(MoveKind.FEED, (-20.0, 10.0))])
    assert seq.spans[0].length == 0
    clk = Clock()
    p = Player(seq, clock=clk)
    p.play()
    clk.t += 3.0                                # UI froze for 3 s
    p.tick()
    assert _pos(p)[0] == pytest.approx(-FEED_MM_S * MAX_STEP_S)


def test_stop_events_end_playback_at_their_boundary():
    job = io.load("examples/sleeve-solid.json")
    seq = S.build(plan_job(job, checks=False), job)
    clk = Clock()
    p = Player(seq, speed=200, clock=clk)
    p.play()
    seen = []
    for _ in range(100000):
        if not p.playing:
            if p.t >= p.total:
                break
            seen.append(p.position())
            p.play()
        clk.t += 1 / 60
        p.tick()
    changes = [e for e in seq.events if e.type == "tool_change"]
    assert len(seen) == len(changes) == 5
    for (span, frac), ev in zip(seen, changes):
        assert (span, frac) == (ev.before_span - 1, 1.0)
        assert seq.spans[span].tool != ev.tool          # paused with the outgoing tool


def test_seek_rewind_equals_forward():
    seq = _seq([Move(MoveKind.FEED, (-5.0 * (k + 1), 10.0)) for k in range(4)])
    clk = Clock()
    p = Player(seq, clock=clk)
    p.seek_span(2, 0.5)
    a = _pos(p)
    p.seek_span(0, 0.0)
    p.seek_span(2, 0.5)
    assert _pos(p) == a == pytest.approx((-12.5, 10.0))
