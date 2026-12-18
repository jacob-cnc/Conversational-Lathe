"""OD thread templates (Jacob 2026-12-18, rulings T1-T6). Kept light: data and
geometry for every size, a full plan/post/replay for one size per family."""

import math

import pytest

from convlathe import thread_templates as tt
from convlathe.plan.job_planner import plan_job
from convlathe.post.linuxcnc import post
from convlathe.profiles import get_profile
from convlathe.replay import replay
from convlathe.replay.compare import compare
from convlathe.threads import thread_data as td
from convlathe.threads.pd_target import tip_diameter

IN = 25.4


def test_catalogue_scope_and_status():
    fam = {f: len(es) for f, es in tt.by_family().items()}
    assert fam["UNC"] == 14 and fam["UNF"] == 14          # #4 to 1"
    assert fam["Acme"] == 9                                 # 1/4-16 to 1-5
    assert fam["Metric Coarse"] == 13 and fam["Metric Fine"] == 16
    assert all(e.verified for e in tt.catalog() if e.family in ("UNC", "UNF", "Acme"))
    assert not any(e.verified for e in tt.catalog() if e.family.startswith("Metric"))


@pytest.mark.parametrize("eid, major, pd, minor", [
    # NBS H28 (1969) Table 2.21 = ASME B1.1, class 3A
    ("un/1-4-20-unc-3a", (0.2500, 0.2419), (0.2175, 0.2147), 0.1887),
    ("un/1-12-unf-3a", (1.0000, 0.9886), (0.9459, 0.9415), 0.8978),
    # H28 Part III Section XII = ASME B1.5, class 3G (range allowance, T6)
    ("acme/5-16-14-acme-3g", (0.3125, 0.3075), (0.2738, 0.2685), 0.2311),
])
def test_tabulated_limits(eid, major, pd, minor):
    e = tt.entry(eid)
    assert [round(v / IN, 4) for v in e.major] == list(major)
    assert [round(v / IN, 4) for v in e.pd] == list(pd)
    assert round(e.minor_max / IN, 4) == minor


def test_vendored_acme_allowance_matches_h28():
    for label, pd in (("5/16-14 ACME", (0.2738, 0.2685)), ("7/16-12 ACME", (0.3921, 0.3862))):
        lim = td.limits(label, "3G", False)
        assert (lim.pd_max, lim.pd_min) == pytest.approx(pd, abs=1e-4 + 1e-9)


def test_tip_diameter_forms():
    p = 2.0
    assert tip_diameter(10.0, p, "60") == pytest.approx(10.0 - p * math.sqrt(3) / 2)
    # a radius tip sits r(1/sin30 - 1) = r above the sharp V point, per side
    assert tip_diameter(10.0, p, "60", tip_radius=0.1) == pytest.approx(10.0 - p * math.sqrt(3) / 2 + 0.2)
    # a flat tip as wide as the groove at the pitch line reaches the pitch line
    assert tip_diameter(10.0, p, "tr", tip_flat=p / 2) == pytest.approx(10.0)


@pytest.mark.parametrize("e", tt.catalog(), ids=lambda e: e.id)
def test_geometry_in_zone(e):
    g = tt.geometry(e)
    assert e.pd[1] < g["pd"] < e.pd[0]
    assert e.major[1] is None or e.major[1] < g["major"] < e.major[0]
    assert g["root"] < g["pd"] and g["relief_d"] < g["root"]
    assert e.minor_max is None or g["root"] <= e.minor_max + 1e-6
    assert e.minor_min is None or g["root"] >= e.minor_min - 1e-6
    assert g["relief_w"] >= max(3 * e.pitch, g["blade"]) - 1e-9 and g["stock_d"] > e.nominal


@pytest.mark.parametrize("eid", ["un/1-4-20-unc-3a", "un/3-4-16-unf-3a", "metric/m10x1-5-4h",
                                 "metric/m20x1-5-4h", "acme/1-5-acme-3g", "tr/tr16x4-7e"])
def test_template_plans_posts_replays(eid):
    job = tt.build(eid)
    prof = get_profile(job.machine)
    plan = plan_job(job)
    assert not [f for f in plan.findings if f.severity.value == "refuse"]
    assert not [f for f in plan.findings if f.code in ("PART_OVERCUT_SUSPECTED", "THREAD_TOOL_ROOT")]
    thread = next(r for r in plan.ops if r.stats.get("pd_target"))
    assert thread.stats["d_root"] == pytest.approx(tt.geometry(tt.entry(eid))["root"])
    res = post(plan, job, prof)
    cmp = compare(plan, res, replay(res.text, prof, {t.number: t for t in job.tools}))
    assert cmp.checked > 0 and not cmp.mismatches


def test_tool_tip_outside_class_minor_is_flagged():
    job = tt.build("acme/1-5-acme-3g")
    tool = next(t for t in job.tools if t.kind == "thread_od")
    tool.extra["tip_flat"] = 0.2 * IN / 2                  # far too wide: root lands above minor max
    plan = plan_job(job)
    assert any(f.code == "THREAD_TOOL_ROOT" for f in plan.findings)


def _thread(plan):
    return next(r for r in plan.ops if r.stats.get("pd_target"))


def _target_root(job):
    from convlathe.geometry.part import target_columns
    tc = target_columns(job, -20.0, 0.05, 400)
    return 2 * min(r for r in tc.root_outer if r is not None)


def test_radius_override_drives_planner_cutter_and_target():
    """T7: extra.tip_radius overrides nose_radius in the planner, the material
    model and the part target alike."""
    from convlathe.material.cutter import cutter_for
    job = tt.build("un/1-2-13-unc-3a")
    tool = next(t for t in job.tools if t.kind == "thread_od")
    tool.nose_radius, tool.extra["tip_radius"] = 0.4, 0.1
    plan = plan_job(job)
    feat = next(f for f in job.features if f.kind == "thread")
    want = tip_diameter(feat.params["pd_target"], feat.params["pitch"], "60", tip_radius=0.1)
    assert _thread(plan).stats["d_root"] == pytest.approx(want)
    assert _target_root(job) == pytest.approx(want, abs=1e-9)
    nose = next(c for c in cutter_for(tool).components if c.name == "nose")
    assert nose.radius == pytest.approx(0.1) and nose.center == pytest.approx((0.0, 0.1))
    assert not [f for f in plan.findings if "OVERCUT" in f.code or f.severity.value == "refuse"]


@pytest.mark.parametrize("eid", ["acme/1-2-10-acme-3g", "tr/tr20x4-7e"])
def test_flat_tip_reaches_the_tip_point(eid):
    """A flat tip's lowest edge is the planned tip point (no nose-radius offset)."""
    from convlathe.material.cutter import cutter_for
    job = tt.build(eid)
    tool = next(t for t in job.tools if t.kind == "thread_od")
    nose = next(c for c in cutter_for(tool).components if c.name == "nose")
    assert min(r for _z, r in nose.poly) == pytest.approx(0.0)
    assert max(z for z, r in nose.poly if r == 0.0) == pytest.approx(tool.extra["tip_flat"] / 2)
    plan = plan_job(job)
    assert not [f for f in plan.findings if "OVERCUT" in f.code or f.severity.value == "refuse"]


def test_tool_swap_at_fixed_pd_recomputes_root_and_flags_saved_value():
    job = tt.build("acme/3-4-6-acme-3g")
    feat = next(f for f in job.features if f.kind == "thread")
    tool = next(t for t in job.tools if t.kind == "thread_od")
    before = _thread(plan_job(job)).stats["d_root"]
    tool.extra["tip_flat"] *= 0.9                       # a different insert, same PD target
    plan = plan_job(job)
    after = _thread(plan).stats["d_root"]
    assert after < before and after == pytest.approx(_target_root(job), abs=1e-9)
    assert feat.params["d_root"] == pytest.approx(before)          # saved value kept for review
    assert any(f.code == "THREAD_ROOT_STALE" for f in plan.findings)
    from convlathe.threads.pd_target import relief_floor
    relief = next(f for f in job.features if f.kind == "groove")
    assert relief_floor(job, relief) == pytest.approx(after - 0.10)   # relief follows the root (T3)
    assert not [f for f in plan.findings if "OVERCUT" in f.code or f.severity.value == "refuse"]


def test_rounded_tip_swap_updates_sheet_and_survives_reopen(tmp_path):
    """T7 verification: two rounded tips at a fixed PD; the planner, the target
    and the setup sheet follow the current tool, and a saved-and-reopened job
    keeps validating against the current root, not the saved one."""
    from convlathe.model import io
    from convlathe.review.setup_sheet import setup_sheet_html
    job = tt.build("metric/m12x1-75-4h")
    tool = next(t for t in job.tools if t.kind == "thread_od")
    roots = []
    for r in (0.15, 0.30):
        tool.extra["tip_radius"] = r
        plan = plan_job(job)
        roots.append(_thread(plan).stats["d_root"])
        assert roots[-1] == pytest.approx(_target_root(job), abs=1e-9)
        assert f"{roots[-1]:.3f}" in setup_sheet_html(job, plan=plan)
        assert not [f for f in plan.findings if "OVERCUT" in f.code or f.severity.value == "refuse"]
    assert roots[1] - roots[0] == pytest.approx(2 * 0.15 * (1 / math.sin(math.radians(30)) - 1))
    path = tmp_path / "m12.json"
    io.save(job, path)
    again = io.load(path)
    assert _target_root(again) == pytest.approx(roots[1], abs=1e-9)     # current, not the saved d_root
    assert any(f.code == "THREAD_ROOT_STALE" for f in plan_job(again).findings)


def _add_rough_thread_op(job, flat_scale):
    """Second thread op on the same feature, ahead of the template's, with its
    own tool (T4) whose flat is ``flat_scale`` × the finishing tool's."""
    import copy
    from convlathe.model.document import new_id
    fin_tool = next(t for t in job.tools if t.kind == "thread_od")
    fin_op = next(o for o in job.operations if o.type == "thread")
    rough_tool = copy.deepcopy(fin_tool)
    rough_tool.id, rough_tool.number = new_id("tool"), 4
    rough_tool.extra["tip_flat"] = fin_tool.extra["tip_flat"] * flat_scale
    job.tools.append(rough_tool)
    rough_op = copy.deepcopy(fin_op)
    rough_op.id, rough_op.name, rough_op.tool_id = new_id("op"), "Rough thread", rough_tool.id
    job.operations.insert(job.operations.index(fin_op), rough_op)
    return rough_op, fin_op


def _codes(plan, op_id=None):
    return {f.code for f in plan.findings if op_id is None or f.op_id == op_id}


def test_two_thread_ops_last_one_sets_the_target():
    """Codex T7 follow-up: rough + finish thread ops with different flat tips
    each cut with their own tool; the last one sets the finished root, and
    reordering moves the target with it (never a silent different root)."""
    from convlathe.threads.pd_target import resolved_root, thread_roots
    job = tt.build("acme/3-4-6-acme-3g")
    feat = next(f for f in job.features if f.kind == "thread")
    rough_op, fin_op = _add_rough_thread_op(job, 1.3)   # wider flat: stops short of the root
    (o1, r1), (o2, r2) = thread_roots(job, feat)
    assert (o1.id, o2.id) == (rough_op.id, fin_op.id) and r1 > r2
    plan = plan_job(job)
    by_op = {r.op_id: r.stats for r in plan.ops if r.stats.get("pd_target")}
    assert by_op[rough_op.id]["d_root"] == pytest.approx(r1)
    assert by_op[fin_op.id]["d_root"] == pytest.approx(r2)
    assert resolved_root(job, feat) == pytest.approx(r2) == pytest.approx(_target_root(job), abs=1e-9)
    assert "THREAD_FINAL_OP" in _codes(plan, fin_op.id)
    assert "THREAD_ROOT_BELOW_FINAL" not in _codes(plan)
    assert not [f for f in plan.findings if "OVERCUT" in f.code or f.severity.value == "refuse"]

    # reorder: the wide-flat tool now runs last, so it sets the (shallower) root
    job.operations.remove(fin_op)
    job.operations.insert(job.operations.index(rough_op) + 1, fin_op)
    job.operations.remove(rough_op)
    job.operations.append(rough_op)
    plan = plan_job(job)
    assert resolved_root(job, feat) == pytest.approx(r1) == pytest.approx(_target_root(job), abs=1e-9)
    assert "THREAD_FINAL_OP" in _codes(plan, rough_op.id)
    below = [f for f in plan.findings if f.code == "THREAD_ROOT_BELOW_FINAL"]
    assert [f.op_id for f in below] == [fin_op.id]

    # a disabled op does not count
    fin_op.enabled = False
    assert [o.id for o, _ in thread_roots(job, feat)] == [rough_op.id]
    assert "THREAD_FINAL_OP" not in _codes(plan_job(job))


@pytest.mark.parametrize("eid, angle", [("acme/1-2-10-acme-3g", 29.0), ("tr/tr20x4-7e", 30.0)])
def test_flat_tip_angle_from_insert_code_without_metadata(eid, angle):
    """Codex T7 follow-up: with no ``flank_angle`` the cutter and the planner
    both take the angle from the insert code, so they agree."""
    from convlathe.material.cutter import cutter_for
    from convlathe.threads.pd_target import effective_tip, tool_flank_angle
    job = tt.build(eid)
    tool = next(t for t in job.tools if t.kind == "thread_od")
    del tool.extra["flank_angle"]
    assert tool_flank_angle(tool) == angle and effective_tip(tool).included == angle
    nose = next(c for c in cutter_for(tool).components if c.name == "nose")
    (z0, _), (z1, h) = sorted((p for p in nose.poly if p[0] > 0), key=lambda p: p[1])[:1] + \
        sorted((p for p in nose.poly if p[0] > 0), key=lambda p: -p[1])[:1]
    assert math.degrees(math.atan2(z1 - z0, h)) == pytest.approx(angle / 2)
    plan = plan_job(job)
    assert "THREAD_TOOL_ANGLE" not in _codes(plan)
    assert _thread(plan).stats["d_root"] == pytest.approx(_target_root(job), abs=1e-9)
    assert not [f for f in plan.findings if "OVERCUT" in f.code or f.severity.value == "refuse"]


@pytest.mark.parametrize("insert, flank, code_expected", [
    ("16ER 4TR", 60.0, True),         # explicit angle contradicts the form
    ("16ER 4TR", None, False),        # code gives 30°, matches
    ("16ER CUSTOM", None, True),      # nothing says what the angle is
])
def test_conflicting_or_unknown_tool_angle_is_flagged(insert, flank, code_expected):
    job = tt.build("tr/tr20x4-7e")
    tool = next(t for t in job.tools if t.kind == "thread_od")
    tool.insert = insert
    tool.extra.pop("flank_angle", None)
    if flank is not None:
        tool.extra["flank_angle"] = flank
    assert ("THREAD_TOOL_ANGLE" in _codes(plan_job(job))) is code_expected


def test_templates_raise_no_tool_angle_flag():
    for eid in ("un/1-4-20-unc-3a", "metric/m12x1-75-4h", "acme/1-5-acme-3g", "tr/tr10x2-7e"):
        assert "THREAD_TOOL_ANGLE" not in _codes(plan_job(tt.build(eid)))
