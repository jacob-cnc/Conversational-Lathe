"""Preview E: progressive stock replay (docs/build/preview-architecture.md)."""
import copy
import glob
import sys
from pathlib import Path

import pytest

from convlathe.gui.api import high_res_section
from convlathe.material.section import CellState, Section
from convlathe.model import io
from convlathe.plan.job_planner import plan_job, swept_moves
from convlathe.plan.moves import MoveKind
from convlathe.preview import sequence as S
from convlathe.preview.stock import Cancelled, StockReplay, fast_copy, stock_label

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = sorted(glob.glob(str(ROOT / "examples" / "*.json")))


def same(a, b, tol=1e-9):
    """Equal states and interval counts; boundaries within roundoff."""
    if a.n != b.n or abs(a.z_min - b.z_min) > 1e-9 or abs(a.dz - b.dz) > 1e-12:
        return False
    for ca, cb in zip(a.cols, b.cols):
        if len(ca) != len(cb):
            return False
        for x, y in zip(ca, cb):
            if x[2] != y[2] or abs(x[0] - y[0]) > tol or abs(x[1] - y[1]) > tol:
                return False
    return True


def _plan(path, **kw):
    job = io.load(path)
    for k, v in kw.items():
        setattr(job, k, v)
    plan = plan_job(job, checks=False)
    return job, plan, S.build(plan, job)


def _fresh(job, plan, seq, **kw):
    """A replay with no stored checkpoints: the reference prefix replay."""
    return StockReplay(job, plan, seq, stride=10 ** 9, budget_columns=0, **kw)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: Path(p).stem)
def test_replay_from_setup_reproduces_planner_stock(path):
    job, plan, seq = _plan(path)
    incoming = copy.deepcopy(plan.incoming)
    final = copy.deepcopy(plan.section)
    findings = repr(plan.findings)
    r = _fresh(job, plan, seq)
    r._seeds = {0: r._setup()}                      # ignore the incoming seeds: replay everything
    for k, op in zip(r.block_starts[1:], r.block_ops[1:]):
        assert same(r.before(k), plan.incoming[op]), op
    assert same(r.before(len(seq.spans)), plan.section)
    # read-only: planner material and validation untouched, holder checks still on
    for op, sec in plan.incoming.items():
        assert same(sec, incoming[op]) and sec.check_holder
    assert same(plan.section, final) and plan.section.check_holder
    assert repr(plan.findings) == findings


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: Path(p).stem)
def test_window_replay_matches_full_replay(path):
    """Inspection windows, aligned origin: same columns as a replay over the
    whole part at the same spacing (spans far from the window are skipped)."""
    job, plan, seq = _plan(path)
    dz = 0.01
    win = (-12.0, -2.0)
    narrow = StockReplay(job, plan, seq, window=win, dz=dz)
    wide = _fresh(job, plan, seq, window=(-200.0, 50.0), dz=dz)
    a = narrow.before(len(seq.spans))
    b = wide.before(len(seq.spans))
    off = int(round((a.z_min - b.z_min) / dz))
    assert abs(b.z_min + off * dz - a.z_min) < 1e-9
    for i in range(a.n):
        assert [(round(x, 9), round(y, 9), s) for x, y, s in a.cols[i]] == \
               [(round(x, 9), round(y, 9), s) for x, y, s in b.cols[i + off]]


def test_feed_crossing_a_narrow_window_with_endpoints_outside():
    job, plan, seq = _plan(str(ROOT / "examples" / "journal-metric.json"))
    cut = max((s for s in seq.spans if s.kind is MoveKind.FEED and s.start is not None),
              key=lambda s: abs(s.end[0] - s.start[0]))
    zlo, zhi = sorted((cut.start[0], cut.end[0]))
    mid = (zlo + zhi) / 2
    win = (mid - 0.25, mid + 0.25)                  # both endpoints well outside
    assert zhi - zlo > 2.0
    dz = 0.005
    narrow = StockReplay(job, plan, seq, window=win, dz=dz)
    wide = _fresh(job, plan, seq, window=(zlo - 5, zhi + 5), dz=dz)
    for f in (0.5, 1.0):
        a = narrow.state(cut.index, f).section
        b = wide.state(cut.index, f).section
        off = int(round((a.z_min - b.z_min) / dz))
        for i in range(a.n):
            assert [(round(x, 9), round(y, 9), s) for x, y, s in a.cols[i]] == \
                   [(round(x, 9), round(y, 9), s) for x, y, s in b.cols[i + off]]


def _material(sec):
    return sum(y - x for c in sec.cols for x, y, s in c if s is CellState.MATERIAL)


@pytest.mark.parametrize("name", ["sleeve-solid", "two-start", "bead-contour"])
def test_rewind_equals_forward_seek_and_fresh_prefix(name):
    job, plan, seq = _plan(str(ROOT / "examples" / f"{name}.json"))
    n = len(seq.spans)
    cuts = [s.index for s in seq.spans if s.kind is not MoveKind.RAPID and s.start is not None and s.length > 0]
    a, b = cuts[len(cuts) // 4], cuts[3 * len(cuts) // 4]
    r = StockReplay(job, plan, seq, stride=8)
    path = [(a, 0.5), (b, 0.25), (a, 0.5), (n - 1, 1.0), (a, 0.5), (b, 0.25)]
    got = [r.state(i, f).section for i, f in path]
    fresh = {(i, f): _fresh(job, plan, seq).state(i, f).section for i, f in set(path)}
    for (i, f), sec in zip(path, got):
        assert same(sec, fresh[(i, f)]), (i, f)
    assert same(got[0], got[2]) and same(got[1], got[5]) and same(got[2], got[4])
    assert same(got[3], plan.section)
    # forward play in small steps reaches the same state as a direct seek
    play = StockReplay(job, plan, seq, stride=8)
    for i in range(0, b):
        for f in (0.3, 1.0):
            play.state(i, f)
    assert same(play.state(b, 0.25).section, fresh[(b, 0.25)])


def test_no_future_removal_and_monotonic():
    job, plan, seq = _plan(str(ROOT / "examples" / "sleeve-solid.json"))
    r = StockReplay(job, plan, seq)
    last = None
    for s in seq.spans[::3]:
        for f in (0.0, 0.5, 1.0):
            sec = r.state(s.index, f).section
            m = _material(sec)
            if last is not None:
                assert m <= last + 1e-9                    # material only ever goes away
            last = m
    # the start of a span is the state before it; nothing of the span is cut yet
    k = next(s.index for s in seq.spans if s.kind is MoveKind.FEED and s.start is not None)
    assert same(r.state(k, 0.0).section, r.before(k))
    assert same(r.state(k, 1.0).section, r.before(k + 1))


def _air(sec):
    return sum(y - x for c in sec.cols for x, y, s in c if s is CellState.AIR)


def test_cycle_children_stops_and_tool_changes():
    """Native G76 children, programmed stops and adjacent tool changes behave
    like any other boundary: seek, rewind and fresh replay agree."""
    job = io.load(str(ROOT / "examples" / "two-start.json"))
    for op in job.operations:
        if op.type == "thread":
            op.params["native"] = True
    plan = plan_job(job, checks=False)
    seq = S.build(plan, job)
    kids = [s.index for s in seq.spans if s.cycle == "G76" and s.stroke]
    assert kids
    r = StockReplay(job, plan, seq, stride=4)
    probes = [(kids[3], 0.5), (kids[-1], 1.0), (kids[0], 0.0)]
    for i, f in probes + probes[::-1]:
        assert same(r.state(i, f).section, _fresh(job, plan, seq).state(i, f).section), (i, f)
    assert _air(r.state(kids[0], 0.0).section) < _air(r.state(kids[-1], 1.0).section)   # strokes cut

    job, plan, seq = _plan(str(ROOT / "examples" / "sleeve-solid.json"))
    stops = [e.before_span for e in seq.events if e.stops and 0 < e.before_span < len(seq.spans)]
    assert len(stops) >= 3                                   # tool changes between operations
    r = StockReplay(job, plan, seq, stride=4)
    probes = [(k, 0.0) for k in stops] + [(k - 1, 1.0) for k in stops]
    for i, f in probes + probes[::-1]:
        assert same(r.state(i, f).section, _fresh(job, plan, seq).state(i, f).section), (i, f)
    for k in stops:
        assert same(r.state(k - 1, 1.0).section, r.state(k, 0.0).section)


def test_feed_first_entry_cuts_from_the_true_pose():
    """Codex: operation-local replay without the seed skipped a feed-first
    entry. The replay starts each span from its own start pose."""
    sys.path.insert(0, str(ROOT / "tests" / "planners"))
    from test_quick_moves_entry import _job
    j = _job([{"kind": "feed", "z": -10, "d": 38}],
             blank={"d_outer": 40, "d_inner": 0, "z_front": 0.0, "z_back": -30})
    plan = plan_job(j, checks=False)
    seq = S.build(plan, j)
    assert seq.spans[0].kind is MoveKind.FEED and seq.spans[0].start is not None
    old = Section.from_setup(j, dz=0.05, z_window=(-12, 4))
    old.apply(swept_moves(plan.ops[0].moves), j.tools[0])          # the pre-fix replay
    assert old.state(-5, 19.5) is CellState.MATERIAL
    new = high_res_section(j, plan, None, (-12, 4), dz=0.05)
    assert new.state(-5, 19.5) is CellState.AIR is plan.section.state(-5, 19.5)
    assert not new.check_holder and plan.section.check_holder


def test_cancel_polls_between_spans():
    job, plan, seq = _plan(str(ROOT / "examples" / "two-start.json"))
    calls = []

    def cancel():
        calls.append(1)
        return len(calls) >= 2
    with pytest.raises(Cancelled):
        StockReplay(job, plan, seq, window=(-4.25, -2.75), dz=0.025).before(len(seq.spans), cancel)
    assert len(calls) == 2                       # stopped at the second poll, not after the job
    assert high_res_section(job, plan, None, (-4.25, -2.75), dz=0.025, cancel=lambda: True) is None


def test_checkpoint_budget_and_private_copies():
    job, plan, seq = _plan(str(ROOT / "examples" / "bead-contour.json"))
    some = next(iter(plan.incoming.values()))
    r = StockReplay(job, plan, seq, stride=4, budget_columns=some.n * 3)
    r.state(len(seq.spans) - 1, 1.0)
    assert r.checkpoint_columns <= some.n * 3
    snap = r.state(len(seq.spans) // 2, 0.5)
    snap.section.cols[0] = []                     # a caller scribbling on its copy...
    assert same(r.state(len(seq.spans) // 2, 0.5).section,
                _fresh(job, plan, seq).state(len(seq.spans) // 2, 0.5).section)   # ...changes nothing
    c = fast_copy(some)
    assert c.cols is not some.cols and c.cols[0] is not some.cols[0] and some.check_holder


def test_labels():
    job, plan, seq = _plan(str(ROOT / "examples" / "sleeve-solid.json"))
    r = StockReplay(job, plan, seq)
    first, last, op = r.block_of(r.block_starts[1])
    snap = r.state(first, 0.0)
    assert stock_label(snap) == "Stock: before operation"
    assert stock_label(r.state(last, 1.0)) == "Stock: after operation"
    mid = (snap.first_cut + snap.last_cut) // 2
    assert stock_label(r.state(mid, 0.5)).startswith("Stock: during operation, move ")
    # the final park belongs to the last operation and shows its result
    assert r.block_of(len(seq.spans) - 1)[2] == r.block_ops[-1]
