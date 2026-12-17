"""Native replay through LinuxCNC's rs274 (simulator, not qualification evidence).

The parser test needs no LinuxCNC. The example test runs only where an
rs274 is found ($CONVLATHE_RS274 or PATH; tools/native/build_rs274.sh).
"""

from pathlib import Path

import pytest

from convlathe.model import io
from convlathe.model.document import ProjectTool
from convlathe.replay.native import check_job, find_rs274, parse_canon

CANON = """executing
    1 N..... USE_LENGTH_UNITS(CANON_UNITS_MM)
    2 N..... SELECT_PLANE(CANON_PLANE_XZ)
    3 N..... SELECT_TOOL(1)
    4 N..... CHANGE_TOOL(1)
    5 N..... SET_FEED_RATE(0.1000)
#LINE 6
    6 N..... STRAIGHT_TRAVERSE(15.0000, 0.0000, 2.0000, 0.0000, 0.0000, 0.0000)
    7 N..... COMMENT("interpreter: cutter radius compensation on right")
#LINE 7
    8 N..... STRAIGHT_FEED(10.0000, 0.0000, 0.2720, 0.0000, 0.0000, 0.0000)
#LINE 9
    9 N..... ARC_FEED(-15.7840, 15.0161, -10.4000, 14.6000, 1, 0.0000, 0.0000, 0.0000, 0.0000)
   10 N..... COMMENT("interpreter: cutter radius compensation off")
   11 N..... START_SPEED_FEED_SYNC(1.500000,0)
#LINE 12
   12 N..... STRAIGHT_FEED(9.0000, 0.0000, -20.0000, 0.0000, 0.0000, 0.0000)
   13 N..... STOP_SPEED_FEED_SYNCH()
Q word with no G5, G10, G64, G73, G76, G83, M19, M66, M67, M68 or user M code that uses it
G1 X20 Q5
   14 N..... ON_RESET()
"""


def test_parse_canon():
    tool = ProjectTool("t1", 1, "turn_od", nose_radius=0.4, orientation=2)
    src = "\n".join(["%"] + [""] * 11 + ["G1 X20 Q5"])
    r = parse_canon(CANON, {1: tool}, src)
    mv = r.motions()
    assert [m.line for m in mv] == [6, 7, 9, 12]
    assert [m.kind for m in mv] == ["rapid", "feed", "arc_ccw", "thread"]
    assert mv[0].end == (2.0, 15.0) and mv[1].comp == "right" and mv[3].comp == "off"
    assert mv[2].center == (-10.4, 14.6)
    dz, dr = tool.tip_dir()
    assert mv[2].nose_end == pytest.approx((-15.784 - 0.4 * dz, 15.0161 - 0.4 * dr))
    assert mv[3].feed == pytest.approx(1.5)
    assert r.tools_called == [1] and r.line_attribution == "patched"
    assert r.error.startswith("Q word") and r.error_line == 13


EXAMPLES = sorted((Path(__file__).parents[2] / "examples").glob("*.json"))


@pytest.mark.skipif(find_rs274() is None, reason="no LinuxCNC rs274 (tools/native/build_rs274.sh)")
@pytest.mark.parametrize("native", [False, True], ids=["explicit", "native-cycles"])
@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_examples_native(path, native):
    job = io.load(path)
    if native:
        for op in job.operations:
            if op.type in ("thread", "drill"):
                op.params["native"] = True
                op.params.pop("chip_break", None)
    rep = check_job(job, units="in" if native else None)
    assert rep.native.completed, rep.native.problems
    assert rep.vs_plan.checked > 0 and not rep.vs_plan.mismatches, rep.vs_plan.mismatches[:3]
    assert rep.vs_ours.ok, rep.vs_ours.diffs[:3]
