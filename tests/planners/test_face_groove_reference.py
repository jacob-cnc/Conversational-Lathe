"""TE-2: inner, center and outer face-groove references cut one physical groove."""
import re

import pytest

from convlathe.material.section import CellState, Section
from convlathe.model.document import Feature, Job, Operation, ProjectTool
from convlathe.plan.job_planner import plan_job, swept_moves
from convlathe.post.linuxcnc import post
from convlathe.profiles import INDUSTRY_ZX
from convlathe.replay.base import replay
from convlathe.replay.compare import compare

REFS = (("inner", 2, 40.0), ("center", 7, 43.0), ("outer", 3, 46.0))


def _job(ref, q, nr_in, nr_out, d_outer=46.0, step=None):
    j = Job()
    j.setup.blank = {"d_outer": 60, "d_inner": 0, "z_front": 0.0, "z_back": -40}
    j.tools = [ProjectTool("g", 1, kind="groove_face", nose_radius=nr_in, width=3.0, orientation=q,
                           extra={"face_ref": ref, "nose_radius_outer": nr_out})]
    j.features = [Feature("fg", "groove", side="face",
                          params={"z_face": 0.0, "depth": 3.0, "d_inner": 40.0, "d_outer": d_outer})]
    prm = {"finish": False}
    if step:
        prm["step"] = step
    j.operations = [Operation("op", "groove", tool_id="g", feature_ids=["fg"], params=prm)]
    return j


def _air(j, plan):
    sec = Section.from_setup(j)
    sec.apply(swept_moves(plan.moves), j.tools[0])
    out = []
    for z in (-0.5, -1.5, -2.9, -2.95, -2.99):
        i = int((z - sec.z_min) / sec.dz)
        out.append([(round(a, 3), round(b, 3)) for a, b, s in sec.cols[i] if s is CellState.AIR and b < 100])
    return out


@pytest.mark.parametrize("nr_in,nr_out", [(0.2, 0.2), (0.2, 0.4), (0.4, 0.1)])
@pytest.mark.parametrize("d_outer", [46.0, 52.0])
def test_all_references_cut_the_same_groove(nr_in, nr_out, d_outer):
    ref_air, posted = None, {}
    for ref, q, x_single in REFS:
        j = _job(ref, q, nr_in, nr_out, d_outer)
        plan = plan_job(j)
        assert not [f for f in plan.findings if f.severity.name == "REFUSE"], ref
        air = _air(j, plan)                                   # material removal / preview
        ref_air = ref_air or air
        assert air == ref_air, (ref, air, ref_air)
        assert air[1] and air[1][0][0] == 20.0 and air[1][-1][1] == d_outer / 2
        r = post(plan, j, INDUSTRY_ZX)                        # posted motion
        feeds = re.findall(r"G1 X(-?[\d.]+) Z(-?[\d.]+)|G1 Z(-?[\d.]+)", r.text)
        zs = {float(m[1] or m[2]) for m in feeds}
        assert min(zs) == pytest.approx(-3.0, abs=1e-3)       # controlled point on the floor
        xs = sorted({float(x) for x in re.findall(r"X(-?[\d.]+)", r.text)})
        posted[ref] = xs
        if d_outer == 46.0:                                   # one plunge: X at the reference
            assert x_single in xs
        rr = replay(r.text, INDUSTRY_ZX, {t.number: t for t in j.tools})
        c = compare(plan, r, rr)                              # replay back to the plan point
        assert c.ok and c.checked, (ref, c.mismatches)
    # inner / outer / center plunges differ only by the reference offset
    if d_outer == 46.0:
        assert 40.0 in posted["inner"] and 43.0 in posted["center"] and 46.0 in posted["outer"]


def test_reference_suggests_q_and_q_stays_editable():
    from convlathe.tools.face_blade import face_blade
    t = ProjectTool("g", 1, kind="groove_face", nose_radius=0.2, width=3.0, extra={"face_ref": "center"})
    assert t.q() == 7
    t.extra["face_ref"] = "outer"
    assert t.q() == 3
    t.orientation = 2                                         # operator's Q wins; reference stays outer
    assert face_blade(t).ref == "outer" and t.q() == 2
