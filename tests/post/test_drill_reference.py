"""Codex drill-reference finding: an axial drill's reference is its point. A
turning nose radius kept on the record (hidden for drills) and its Q never
translate posted drilling coordinates, in post or replay."""
import re

import pytest

from convlathe.model.document import Job, Operation, ProjectTool
from convlathe.plan.job_planner import plan_job
from convlathe.post.linuxcnc import post
from convlathe.profiles import INDUSTRY_ZX
from convlathe.replay.base import replay
from convlathe.replay.compare import compare
from convlathe.units import Units


def _job(nr, q, native):
    j = Job()
    j.setup.blank = {"d_outer": 44, "d_inner": 0, "z_front": 0.0, "z_back": -80}
    j.tools = [ProjectTool("d", 4, kind="drill", diameter=10, point_angle=118, nose_radius=nr, orientation=q)]
    j.operations = [Operation("op", "drill", tool_id="d",
                              params={"depth": 20, "peck": 5, "native": native, "rpm": 500, "feed": 0.1})]
    return j


def _xz(text):
    out = []
    for ln in text.splitlines():
        if re.match(r"^G[0-3]\b", ln) or "G83" in ln:
            mx, mz = re.search(r"X(-?[\d.]+)", ln), re.search(r"Z(-?[\d.]+)", ln)
            out.append((float(mx.group(1)) if mx else None, float(mz.group(1)) if mz else None, ln))
    return out


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("units", [Units.MM, Units.INCH])
def test_hidden_radius_and_q_never_move_the_drill_point(native, units):
    ref = None
    for nr, q in ((0.0, 7), (0.7937, 7), (0.7937, 2), (0.4, None)):
        j = _job(nr, q, native)
        plan = plan_job(j)
        r = post(plan, j, INDUSTRY_ZX, units)
        rows = _xz(r.text)
        xz = [(x, z) for x, z, ln in rows]
        ref = ref or xz
        assert xz == ref, (nr, q)                       # identical raw controlled coordinates
        cuts = [x for x, z, ln in rows if ln.startswith("G1") or "G83" in ln]
        assert cuts and all(x in (None, 0.0) for x in cuts)   # drilling on the axis
        rr = replay(r.text, INDUSTRY_ZX, {t.number: t for t in j.tools})
        c = compare(plan, r, rr)
        assert c.ok, c.mismatches
    k = 25.4 if units is Units.INCH else 1.0
    zs = [z for _, z in ref if z is not None]
    assert min(zs) * k == pytest.approx(-20.0, abs=1e-3)   # bottom at the point depth


def test_record_keeps_hidden_radius_and_q():
    j = _job(0.7937, 2, False)
    plan_job(j)
    assert j.tools[0].nose_radius == 0.7937 and j.tools[0].orientation == 2
