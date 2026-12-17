from convlathe.plan.moves import Move, MoveKind as K, Plan, OpResult
from convlathe.post import post
from convlathe.profiles import INDUSTRY_ZX
from convlathe.replay import compare, replay
from convlathe.units import Units


def _run(demo_job, units):
    plan, job = demo_job(units)
    r = post(plan, job, INDUSTRY_ZX)
    rr = replay(r.text, INDUSTRY_ZX, {t.number: t for t in job.tools})
    return plan, job, r, rr


def test_post_conventions_inch(demo_job):
    plan, job, r, rr = _run(demo_job, Units.INCH)
    lines = r.text.splitlines()
    assert lines[0] == "%" and lines[-1] == "%"
    assert any(l.startswith("G20 G7 G18 G40 G49 G80") for l in lines)
    assert any(l.startswith("G90 G95") for l in lines)
    assert any(l.startswith("T1 M6") for l in lines)
    assert any(l.startswith("; CAM_TOOL_V1 T1 UNIT=in INSERT=CNMG") for l in lines)
    assert any(l.startswith("G42 G1") for l in lines)
    assert any(l.startswith("G40 G0") for l in lines)
    assert lines[-2].startswith("M30")
    assert all(len(l) <= 255 and l.isascii() for l in lines)
    assert len(r.digest) == 64
    # every move maps to a line, every mapped line exists
    assert all(m.move_id in r.move_lines for m in plan.moves)
    assert not rr.problems


def test_round_trip_both_units(demo_job):
    for u in (Units.INCH, Units.MM):
        plan, job, r, rr = _run(demo_job, u)
        c = compare(plan, r, rr)
        assert c.ok, c.mismatches
        assert c.checked >= 10


def test_computer_comp_imaginary_tip(demo_job):
    plan, job, r, rr = _run(demo_job, Units.MM)
    # rough cut at nose centre r=16.4 with NR 0.4, tip (-1,-1): controlled X = 2*16.0
    ln = r.move_lines["rough:2"][0]
    assert r.text.splitlines()[ln - 1].startswith("G1 X32 Z-20 F0.2")


def test_thread_k_six_decimals_and_taper():
    from convlathe.model.document import Job, ProjectTool
    job = Job(units=Units.INCH, tools=[ProjectTool("t", 2, "thread_od", nose_radius=0.0)])
    lead = 25.4 / 14
    dz, dd = -25.4, 25.4 / 16                    # 1:16 on diameter
    mv = [Move(K.RAPID, (6.35, 12.7), op_id="th", move_id="th:0"),
          Move(K.THREAD, (6.35 + dz, 12.7 + dd / 2), feed=lead, op_id="th", move_id="th:1")]
    plan = Plan(1, mv, [OpResult("th", tool_number=2, spindle={"rpm": 300})])
    r = post(plan, job, INDUSTRY_ZX)
    g33 = [l for l in r.text.splitlines() if l.startswith("G33")][0]
    k = float(g33.split("K")[1].split()[0])
    assert abs(k - 0.07146344) < 1e-6
    rr = replay(r.text, INDUSTRY_ZX)
    assert [m.kind for m in rr.motions()][-1] == "thread"


def test_replay_reports_unsupported_and_missing_units():
    rr = replay("G0 X1 Z1\nG28\nM99\n", INDUSTRY_ZX)
    assert any("G20" in p for p in rr.problems)
    assert any("G28" in p for p in rr.problems)
    assert any("M99" in p for p in rr.problems)


def test_replay_arc_i_is_radial():
    rr = replay("%\nG21 G7 G18\nG0 X20 Z0\nM3 S500\nG95\nG3 X30 Z-5 I0 K-5 F0.1\n%\n", INDUSTRY_ZX)
    arc = rr.motions()[-1]
    assert arc.kind == "arc_ccw" and arc.center == (-5.0, 10.0)
    assert not rr.problems


def test_example_jobs_round_trip():
    import glob
    from convlathe.model.io import load
    from convlathe.plan.job_planner import plan_job
    from convlathe.profiles import get_profile
    for f in sorted(glob.glob("examples/*.json")):
        job = load(f)
        prof = get_profile(job.machine)
        plan = plan_job(job, prof)
        for u in (Units.INCH, Units.MM):
            r = post(plan, job, prof, u)
            rr = replay(r.text, prof, {t.number: t for t in job.tools})
            assert not rr.problems, (f, rr.problems)
            assert compare(plan, r, rr).ok, f
