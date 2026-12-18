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


# --- Codex T7 follow-up: resolve thread dimensions once ---------------------

def _relief(job):
    return next(f for f in job.features if f.kind == "groove")


def _feat(job):
    return next(f for f in job.features if f.kind == "thread")


def _blocked(plan):
    from convlathe.validation.findings import blocking
    return bool(blocking(plan.findings, set()))


def _roundtrip(job, tmp_path):
    from convlathe.model import io
    path = tmp_path / "job.json"
    io.save(job, path)
    return io.load(path)


@pytest.mark.parametrize("key, value", [("pitch", 3.5), ("form", "tr")])
def test_conflicting_stored_input_is_reported_and_blocks_output(key, value, tmp_path):
    """Codex repro: designation 3/4-6 ACME with a stored pitch of 3.5 mm (or a
    trapezoidal form). Nothing resolves from it: no root, no relief floor (no
    saved floor stands in), refusals block output; also after save/reopen."""
    from convlathe.threads.pd_target import relief_floor, resolved_root
    job = tt.build("acme/3-4-6-acme-3g")
    _feat(job).params[key] = value
    for j in (job, _roundtrip(job, tmp_path)):
        assert resolved_root(j, _feat(j)) is None and relief_floor(j, _relief(j)) is None
        plan = plan_job(j)
        codes = _codes(plan)
        assert {"THREAD_INPUT_CONFLICT", "THREAD_RELIEF_UNRESOLVED"} <= codes
        conflict = next(f for f in plan.findings if f.code == "THREAD_INPUT_CONFLICT")
        assert key in conflict.inputs and conflict.actions == ["use custom thread", "restore standard"]
        assert _blocked(plan)
        from convlathe.geometry.part import target_columns
        tc = target_columns(j, -60.0, 0.1, 700)
        assert _relief(j).id in tc.unresolved and _feat(j).id in tc.unresolved


def test_standard_selection_has_no_conflict():
    """Designation with matching (or aliased) form and pitch, and designation
    with no stored pitch/form: no conflict, same root."""
    from convlathe.threads.resolve import resolve_thread
    job = tt.build("un/1-4-20-unc-3a")
    f = _feat(job)
    base = resolve_thread(job, f)
    assert base.status == "ok" and not base.conflicts
    f.params["form"] = "UN"                      # GUI default name for the 60° form
    assert resolve_thread(job, f).final_root == pytest.approx(base.final_root)
    f.params.pop("form"), f.params.pop("pitch")
    assert resolve_thread(job, f).final_root == pytest.approx(base.final_root)
    assert not _blocked(plan_job(job))


def test_custom_conversion_and_restore(tmp_path):
    """"Use custom thread" keeps the edited pitch, drops the class claim and
    re-derives the PD; planner, relief and target follow it. "Restore
    standard" brings back the template values exactly."""
    from convlathe.threads.resolve import basic_pd, resolve_thread, restore_standard, use_custom_thread
    from convlathe.threads.pd_target import relief_floor
    job = tt.build("acme/3-4-6-acme-3g")
    f = _feat(job)
    before = dict(f.params)
    root0 = resolve_thread(job, f).final_root
    f.params["pitch"] = 3.5
    use_custom_thread(f.params)
    assert f.params["custom"] and "thread_class" not in f.params and "minor_max" not in f.params
    assert f.params["pd_target"] == pytest.approx(basic_pd(f.params["d_major"], 3.5, "acme"))
    job = _roundtrip(job, tmp_path)
    f = _feat(job)
    rt = resolve_thread(job, f)
    assert rt.status == "ok" and rt.dims["pitch"] == 3.5 and rt.dims["form"] == "acme"
    plan = plan_job(job)
    assert not _blocked(plan) and "THREAD_INPUT_CONFLICT" not in _codes(plan)
    assert _thread(plan).stats["d_root"] == pytest.approx(rt.final_root)
    assert relief_floor(job, _relief(job)) == pytest.approx(rt.final_root - 0.10)
    assert _target_root(job) == pytest.approx(rt.final_root, abs=1e-9)
    restore_standard(f.params)
    assert "custom" not in f.params and "standard" not in f.params
    for k, v in before.items():
        assert f.params[k] == (pytest.approx(v) if isinstance(v, float) else v), k
    assert resolve_thread(job, f).final_root == pytest.approx(root0)


def test_missing_final_tool_leaves_target_and_relief_unresolved():
    """The final op's tool is missing: no stand-in root from the rough op;
    a disabled final op is skipped instead."""
    from convlathe.threads.pd_target import relief_floor, resolved_root, thread_roots
    job = tt.build("acme/3-4-6-acme-3g")
    feat = _feat(job)
    rough_op, fin_op = _add_rough_thread_op(job, 1.3)
    r_rough = thread_roots(job, feat)[0][1]
    good_tool = fin_op.tool_id
    fin_op.tool_id = "tool_missing"
    assert resolved_root(job, feat) is None and relief_floor(job, _relief(job)) is None
    plan = plan_job(job)
    assert {"NO_TOOL", "THREAD_RELIEF_UNRESOLVED", "THREAD_FINAL_UNRESOLVED"} <= _codes(plan)
    assert _blocked(plan)
    fin_op.tool_id, fin_op.enabled = good_tool, False
    assert resolved_root(job, feat) == pytest.approx(r_rough)
    assert relief_floor(job, _relief(job)) == pytest.approx(r_rough - 0.10)


def test_saved_final_root_with_different_rough_root_is_not_stale():
    from convlathe.threads.pd_target import thread_roots
    job = tt.build("acme/3-4-6-acme-3g")
    feat = _feat(job)
    _add_rough_thread_op(job, 1.3)
    (_, r1), (_, r2) = thread_roots(job, feat)
    assert r1 != pytest.approx(r2)
    feat.params["d_root"] = r2                    # matches the finishing tool
    plan = plan_job(job)
    assert "THREAD_ROOT_STALE" not in _codes(plan)
    final = next(f for f in plan.findings if f.code == "THREAD_FINAL_OP")
    assert set(final.inputs["roots"]) == {o.id for o in job.operations if o.type == "thread"}
    feat.params["d_root"] = r1                    # the rough root is a stale snapshot
    stale = [f for f in plan_job(job).findings if f.code == "THREAD_ROOT_STALE"]
    assert len(stale) == 1 and stale[0].inputs["current"] == pytest.approx(r2)


def test_posted_groove_and_thread_match_independent_calculation():
    """Unchanged acme/3-4-6 template, inch post: the last G33 pass and the
    relief plunge against diameters computed here from the template's PD
    target and the tool's flat (B1.5 flank 29°), not from the resolver."""
    import re
    job = tt.build("acme/3-4-6-acme-3g")
    tool = next(t for t in job.tools if t.kind == "thread_od")
    pd = job.metadata["template"]["targets_mm"]["pd"]
    pitch = 25.4 / 6
    root = pd - (pitch / 2 - tool.extra["tip_flat"]) / math.tan(math.radians(14.5))
    plan = plan_job(job)
    assert not _blocked(plan)
    text = post(plan, job, get_profile(job.machine)).text
    sec = {}
    for block in text.split("; === ")[1:]:
        sec[block.split(" (")[0]] = block
    g33 = [float(x) for x in re.findall(r"G33 X(-?[\d.]+)", sec["Thread 3/4-6 ACME"])]
    plunge = [float(x) for x in re.findall(r"G1 X(-?[\d.]+)", sec["Thread relief"])]
    assert min(g33) == pytest.approx(root / 25.4, abs=0.00006)
    assert min(plunge) == pytest.approx((root - 0.10) / 25.4, abs=0.00006)
    from convlathe.geometry.part import target_columns
    tc = target_columns(job, -60.0, 0.05, 1300)
    relief = _relief(job)
    i = int((relief.params["z_ref"] - relief.params["width"] / 2 + 60.0) / 0.05)
    assert 2 * tc.outer[i] == pytest.approx(root - 0.10, abs=1e-6)
