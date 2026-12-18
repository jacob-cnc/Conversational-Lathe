"""Codex Quick Moves finding: the entry is the incoming pose, never a rapid
to the first cut destination; one physical pose across tip/centre frames."""
import re

import pytest

from convlathe.material.section import CellState, Section
from convlathe.model.document import Job, Operation, ProjectTool
from convlathe.plan.job_planner import plan_job
from convlathe.plan.moves import MoveKind
from convlathe.post.linuxcnc import post
from convlathe.profiles import INDUSTRY_ZX
from convlathe.replay.base import replay
from convlathe.replay.compare import compare

MOTION = re.compile(r"^(G[0-3])\b[^;]*?(?: X(-?[\d.]+))?(?: Z(-?[\d.]+))?")


def _job(moves, nr=0.8, blank=None, ops_before=(), qm_tool="t1", frm=None):
    j = Job()
    j.setup.start_pose = {"z": 5.0, "d": 38.0}
    j.setup.blank = blank
    j.tools = [ProjectTool("t1", 1, nose_radius=nr, orientation=2, insert="CNMG"),
               ProjectTool("t2", 2, nose_radius=0.4, orientation=2, insert="VNMG")]
    prm = {"rpm": 300, "feed": 0.15, "moves": moves}
    if frm:
        prm["from"] = frm
    j.operations = list(ops_before) + [Operation("qm", "quick_moves", tool_id=qm_tool, params=prm)]
    return j


def _posted(j):
    plan = plan_job(j)
    r = post(plan, j, INDUSTRY_ZX)
    lines = []
    x = z = None
    for ln in r.text.splitlines():
        m = re.match(r"^(G0|G1|G2|G3)\b(.*)", ln)
        if not m:
            continue
        mx = re.search(r"X(-?[\d.]+)", m.group(2))
        mz = re.search(r"Z(-?[\d.]+)", m.group(2))
        x = float(mx.group(1)) if mx else x
        z = float(mz.group(1)) if mz else z
        if mx or mz:
            lines.append((m.group(1), x, z, ln))
    return plan, r, lines


def _qm_lines(lines):
    return [l for l in lines if "park" not in l[3] and "tool change" not in l[3].lower()]


@pytest.mark.parametrize("nr", [0.8, 0.0])
def test_first_feed_has_no_synthetic_rapid_to_its_endpoint(nr):
    plan, r, lines = _posted(_job([{"kind": "feed", "z": -10, "d": 38}], nr=nr))
    qm = _qm_lines(lines)
    assert qm[0][0] == "G1" and (qm[0][1], qm[0][2]) == (38.0, -10.0)      # typed tip values posted
    assert not any(l[0] == "G0" and abs(l[2] - (-10.0 - nr)) < 1e-6 and l is not qm[-1] for l in qm[:1])
    feeds = [m for m in plan.moves if m.op_id == "qm" and m.kind is MoveKind.FEED]
    assert len(feeds) == 1
    # one physical pose: the plan stores the nose centre, the post the typed tip
    assert feeds[0].end == pytest.approx((-10.0 + nr, 19.0 + nr))


def test_sequences_keep_entry_and_post_typed_coordinates():
    moves = [{"kind": "rapid", "z": 2, "d": 36}, {"kind": "feed", "dz": -12},
             {"kind": "dwell", "seconds": 0.5}, {"kind": "feed", "dd": 4},
             {"kind": "arc_cw", "z": -14, "d": 44, "radius": 3.0}, {"kind": "retract"}]
    j = _job(moves, blank={"d_outer": 50, "d_inner": 0, "z_front": 0.0, "z_back": -60})
    plan, r, lines = _posted(j)
    qm = _qm_lines(lines)
    got = [(k, x, z) for k, x, z, _ in qm]
    assert got[:4] == [("G0", 36.0, 2.0), ("G1", 36.0, -10.0), ("G1", 40.0, -10.0), ("G2", 44.0, -14.0)]
    assert not [f for f in plan.findings if f.severity.name == "REFUSE"], plan.findings
    rr = replay(r.text, INDUSTRY_ZX, {t.number: t for t in j.tools})
    c = compare(plan, r, rr)
    assert c.ok and c.checked, c.mismatches


def test_material_is_removed_where_the_typed_feed_cuts():
    j = _job([{"kind": "rapid", "z": 2, "d": 46}, {"kind": "feed", "z": -10, "d": 46}],
             blank={"d_outer": 50, "d_inner": 0, "z_front": 0.0, "z_back": -60})
    plan = plan_job(j)
    sec = plan.section
    i = int((-5.0 - sec.z_min) / sec.dz)
    top = max(b for a, b, s in sec.cols[i] if s is CellState.MATERIAL)
    assert top == pytest.approx(23.0, abs=0.01)        # tip at Ø46 cuts to r23
    i = int((-11.5 - sec.z_min) / sec.dz)
    top = max(b for a, b, s in sec.cols[i] if s is CellState.MATERIAL)
    assert top == pytest.approx(25.0, abs=0.01)        # untouched beyond the feed end


def test_inherited_and_reselected_tool_continue_from_the_previous_end():
    first = Operation("a", "quick_moves", tool_id="t1",
                      params={"rpm": 300, "feed": 0.15, "moves": [{"kind": "rapid", "z": 5, "d": 38}]})
    for tool_id in ("t1", None):
        j = _job([{"kind": "feed", "z": -10, "d": 38}], ops_before=[first], qm_tool=tool_id)
        plan, r, lines = _posted(j)
        qm = [l for l in _qm_lines(lines)]
        assert [(k, x, z) for k, x, z, _ in qm[:2]] == [("G0", 38.0, 5.0), ("G1", 38.0, -10.0)], tool_id


def test_tool_change_starts_from_park_and_explicit_from_is_positioned():
    first = Operation("a", "quick_moves", tool_id="t1",
                      params={"rpm": 300, "feed": 0.15, "moves": [{"kind": "rapid", "z": 5, "d": 38}]})
    j = _job([{"kind": "feed", "z": -10, "d": 38}], ops_before=[first], qm_tool="t2",
             frm={"z": 3.0, "d": 38.0})
    plan, r, lines = _posted(j)
    i = next(k for k, l in enumerate(lines) if l[0] == "G1")
    assert (lines[i - 1][1], lines[i - 1][2]) == (38.0, 3.0)   # positioned to From, then the feed
    assert (lines[i][1], lines[i][2]) == (38.0, -10.0)
