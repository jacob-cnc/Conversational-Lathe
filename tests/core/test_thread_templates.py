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
