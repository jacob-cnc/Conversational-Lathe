"""Light checks for the defaults proposed for the open W1/L4 items:
usable end edge (W1-Q1), ordered holder contact (W1-Q2), region ends
(W1-Q4), cleanup modes (W1-Q5), compensation Off deviation (W1-Q6) and
multi-start checks (L4)."""

import math

from convlathe.material.cutter import Component, Cutter
from convlathe.material.section import CellState, Section
from convlathe.model.document import Feature, Job, Operation, ProjectTool
from convlathe.plan.moves import Move, MoveKind, Purpose
from convlathe.planners import PlanContext, get_planner
from convlathe.profiles import INDUSTRY_ZX
from convlathe.tools.edges import end_edge
import convlathe.planners.thread  # noqa: F401  (registers the thread planner)

from test_planners import OD, job, run


def codes(res):
    return {f.code: f for f in res.findings}


# ---- W1-Q1 usable edge -----------------------------------------------------

def test_end_edge_from_insert_and_default():
    t = ProjectTool("a", 1, insert="CNMG120408", nose_radius=0.8)
    em = end_edge(t)
    # insert size alone: geometry derived, but mounting not confirmed -> assumed (W1-Q1)
    assert em.assumed and abs(em.usable - (6.0 - 0.8)) < 1e-9 and abs(em.angle - 5.0) < 1e-9
    conf = end_edge(ProjectTool("a2", 1, insert="CNMG120408", nose_radius=0.8,
                                extra={"kappa": 95, "mount_confirmed": True}))
    # UX-B3: confirmed mounting confirms the angle; a half-edge length stays an estimate
    assert not conf.angle_assumed and conf.length_assumed and conf.assumed
    assert conf.angle_source == "insert+kappa" and conf.source == "insert (half edge)"
    mfr = end_edge(ProjectTool("a3", 1, insert="CNMG120408", nose_radius=0.8, extra={"mfr_usable_edge": 4.0}))
    assert not mfr.length_assumed and mfr.source == "manufacturer" and mfr.usable == 4.0
    assert mfr.angle_assumed and mfr.assumed      # UX-B3: a known length with an estimated angle
    assert end_edge(ProjectTool("b", 2, insert="CNMG432", nose_radius=0.8)).usable > 5
    d = end_edge(ProjectTool("c", 3, nose_radius=0.8))
    assert d.assumed and d.usable == 3.0
    op_len = end_edge(ProjectTool("d", 4, extra={"end_edge": 2.0}))
    assert not op_len.length_assumed and op_len.angle_assumed
    assert not end_edge(ProjectTool("e", 5, extra={"end_edge": 2.0, "end_angle": 3.0})).assumed


def test_radial_stepover_limited_to_usable_edge():
    j = job()
    op = Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"], params={"doc": 5.0, "direction": "x"})
    res, _ = run(j, op)
    f = codes(res)["STEPOVER_LIMITED"]
    assert "estimated" in f.message
    ee = res.stats["end_edge"]
    assert ee["usable"] == 3.0 and ee["assumed"] and ee["source"] == "default"
    # UX-B3: the step is the edge's projected Z reach (tangent point + 3 mm along a 3 deg edge)
    assert abs(ee["reach"] - (0.8 * math.sin(math.radians(3.0)) + 3.0 * math.cos(math.radians(3.0)))) < 2e-3
    lv = res.stats["levels"]
    assert max(abs(a - b) for a, b in zip(lv, lv[1:])) <= ee["reach"] + 1e-6


# ---- W1-Q2 ordered holder contact --------------------------------------------

def _block(z0=-20, z1=0, r=20):
    s = Section(-30, 10)
    s.set_region(z0, z1, 0, r, CellState.MATERIAL)
    return s


def _feed(a, b):
    return [Move(MoveKind.RAPID, a, Purpose.APPROACH, removes=False), Move(MoveKind.FEED, b, Purpose.CUT)]


def test_shallow_face_holder_sees_removed_material():
    s = _block()
    t = ProjectTool("t", 1, nose_radius=0.4)
    c = s.apply(_feed((-0.25 + 0.4, 25), (-0.25 + 0.4, 0)), t)
    assert not [x for x in c if x.component == "holder" and x.state == "material"]


def test_leading_holder_corner_is_reported_along_the_move():
    # holder centroid trails a -Z turning feed, but its -Z corner leads into
    # uncut stock 1 mm above the nose centre: a real collision over the whole move
    nose = Component("nose", True, radius=0.4)
    holder = Component("holder", False, poly=[(-1.0, 1.0), (20.0, 1.0), (20.0, 3.0), (-1.0, 3.0)])
    cut = Cutter([nose, holder])
    s = _block(r=20)
    c = s.apply(_feed((2.0, 18.0), (-15.0, 18.0)), cut)
    hz = sorted(x.z for x in c if x.component == "holder")
    assert hz and hz[0] < -14 and hz[-1] > -0.5           # whole span, not only the end


def test_id_shoulder_holder_after_removal():
    s = Section(-30, 10)
    s.set_region(-20, 0, 5, 30, CellState.MATERIAL)       # tube, bore r5
    s.set_region(-20, -10, 0, 5, CellState.MATERIAL)       # bottom of a blind bore
    bar = ProjectTool("b", 5, kind="bore", nose_radius=0.4)
    c = s.apply(_feed((2.0, 5.2), (-9.6, 5.2)), bar)        # skim the bore to the shoulder
    assert not [x for x in c if x.component == "holder" and x.state == "material"]


# ---- W1-Q4 region ends -------------------------------------------------------

def test_open_front_end_removes_stock_past_the_region():
    v = [{"z": -5, "d": 30}, {"z": -20, "d": 30}, {"z": -20, "d": 40}, {"z": -50, "d": 40}]
    j = job(v, blank={"d_outer": 44, "d_inner": 0, "z_front": 0.5, "z_back": -80})
    base = {"doc": 1.5, "z_front": -5}
    prot, _ = run(j, Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"], params=dict(base)))
    opn, _ = run(j, Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"],
                              params=dict(base, front_end="open")))
    assert prot.stats["ends"]["front"] == "protected" and opn.stats["ends"]["front"] == "open"
    # a pass below the stock radius starting in front of the stock end
    front = lambda r: max(m.end[0] for m in r.moves if m.end and m.end[1] < 21.5)
    assert front(prot) < -3.0 and front(opn) > 0.5
    assert opn.stats["cut_length"] > prot.stats["cut_length"]


def test_trim_and_inaccessible_excess():
    res, _ = run(job(), Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"],
                                  params={"doc": 1.5, "extend_back": -60}))
    assert "REGION_EMPTY" in codes(res)                   # legacy signed field still trims


def _rough(j, **prm):
    return run(j, Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"], params=dict(doc=1.5, **prm)))[0]


def test_independent_extend_and_trim_per_end():
    r = _rough(job(), front_extend=2.0, front_trim=0.5, back_trim=10.0)
    b = r.stats["bounds"]
    assert b["front"]["extend"] == 2.0 and b["front"]["trim"] == 0.5 and abs(b["front"]["z"] - 1.5) < 1e-9
    assert b["back"]["trim"] == 10.0 and abs(b["back"]["z"] - (-40.0)) < 1e-9
    assert r.stats["region"] == [-40.0, 1.5]
    assert "BOUNDARY_VALUE" in codes(_rough(job(), back_extend=-1.0))
    legacy = _rough(job(), extend_front=-0.5)
    assert legacy.stats["bounds"]["front"]["trim"] == 0.5


def test_open_back_needs_operator_chuck_face():
    v = [{"z": 0, "d": 30}, {"z": -30, "d": 30}]
    j = job(v, blank={"d_outer": 44, "d_inner": 0, "z_front": 0.5, "z_back": -40})
    # A blank alone never establishes the chuck face (no stock-derived fallback).
    assert "OPEN_UNBOUNDED" in codes(_rough(j, back_end="open"))
    j.setup.extra["chuck_face_z"] = -40.0
    r = _rough(j, back_end="open", chuck_clearance=4.0)
    assert r.stats["bounds"]["back"]["open_limit"] == -36.0
    deepest = min(m.end[0] for m in r.moves if m.end and m.end[1] < 21.5)
    assert deepest > -36.0                                 # never into the allowance
    r = _rough(j, back_end="open")                         # Industry default 0.125 in
    assert abs(r.stats["bounds"]["back"]["open_limit"] - (-40.0 + 3.175)) < 1e-9
    r = _rough(j, back_end="open", open_limit_back=-38.0)  # explicit limit used as is
    assert r.stats["bounds"]["back"]["open_limit"] == -38.0
    r = _rough(j, back_end="open", chuck_face_z=-39.0, chuck_clearance=1.0)  # op override
    assert r.stats["bounds"]["back"]["open_limit"] == -38.0
    j.setup.extra.pop("chuck_face_z")
    j.setup.blank, j.setup.stock = None, []
    assert "OPEN_UNBOUNDED" in codes(_rough(j, back_end="open", stock_d=44))
    assert "OPEN_UNBOUNDED" not in codes(_rough(j))         # protected needs no chuck entry


# ---- W1-Q5 cleanup modes -------------------------------------------------------

def _two_pockets():
    return [{"z": 0, "d": 40}, {"z": -10, "d": 40}, {"z": -10, "d": 34}, {"z": -20, "d": 34},
            {"z": -20, "d": 40}, {"z": -30, "d": 40}, {"z": -30, "d": 34}, {"z": -40, "d": 34},
            {"z": -40, "d": 40}, {"z": -50, "d": 40}]


def test_cleanup_modes_and_redundancy():
    j = job(_two_pockets())
    mk = lambda c: Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"],
                             params={"doc": 1.0, "cleanup": c})
    off, _ = run(j, mk(False))
    cont, _ = run(j, mk(True))
    rem, _ = run(j, mk("remaining"))
    assert cont.stats["passes"] == off.stats["passes"] + 1
    assert rem.stats["passes"] >= off.stats["passes"] + 2       # one per disjoint region
    j.operations = [mk(True), Operation("s", "finish", tool_id="t1", feature_ids=["f1"],
                                        params={"passes": 2, "allowance": 0.2})]
    res = get_planner("rough_turn").plan(j.operations[0], PlanContext(j, INDUSTRY_ZX, material=Section.from_setup(j),
                                                                      tool=j.tool("t1")))
    assert "CLEANUP_REDUNDANT" in codes(res)


# ---- W1-Q6 compensation Off ----------------------------------------------------

def test_comp_off_reports_taper_excess_not_a_universal_bound():
    v = [{"z": 0, "d": 30}, {"z": -20, "d": 30}, {"z": -30, "d": 40}, {"z": -50, "d": 40}]
    res, _ = run(job(v), Operation("f", "finish", tool_id="t1", feature_ids=["f1"], params={"comp": "off"}))
    els = res.stats["comp_off"]
    taper = next(e for e in els if e["kind"] == "taper")
    th = math.atan(0.5)
    expect = 0.8 * (math.cos(th) + math.sin(th) - 1)      # imaginary tip on a 1:2 taper
    assert abs(taper["max_excess"] - expect) < 0.01 and taper["max_overcut"] < 1e-3
    first = next(e for e in els if e["kind"] == "straight")
    assert first["max_excess"] < 1e-3 or first["excess_at"][0] < -19.0   # only at the inside corner
    f = codes(res)["COMP_OFF_EXCESS"]
    assert f.location is not None


# ---- L4 multi-start ------------------------------------------------------------

def _thread_job(starts, approach=None):
    j = Job()
    j.setup.blank = {"d_outer": 30, "d_inner": 0, "z_front": 0.0, "z_back": -60}
    j.tools = [ProjectTool("th", 7, kind="thread_od", nose_radius=0.1)]
    j.features = [Feature("t", "thread", side="od", params={"form": "60", "pitch": 2.0, "d_major": 24.0,
                                                           "z_front": 0.0, "z_back": -20.0,
                                                           "starts": starts})]
    prm = {"rpm": 100, "native": False}
    if approach is not None:
        prm["approach"] = approach
    op = Operation("o", "thread", tool_id="th", feature_ids=["t"], params=prm)
    return j, op


def test_multistart_unqualified_and_phase_datum():
    j, op = _thread_job(2)
    res, _ = run(j, op)
    c = codes(res)
    assert c["MULTISTART_UNQUALIFIED"].severity.value == "warning"
    assert c["MULTISTART_UNQUALIFIED"].inputs["offsets"] == [0.0, 2.0]
    assert res.stats["phase_datum_z"] == 0.0
    assert not [f for f in res.findings if f.severity.value == "refuse"]
    j1, op1 = _thread_job(1)
    assert "MULTISTART_UNQUALIFIED" not in codes(run(j1, op1)[0])


def test_multistart_entry_inside_work_refused():
    j, op = _thread_job(2, approach=0.2)          # compound shift pulls the entry into the work
    res, _ = run(j, op)
    assert "SYNC_DISPLACEMENT_IN_WORK" in codes(res)


def test_comp_off_total_deviation_keeps_shared_excess():
    """W1-Q6: the main value is the total; a shared excess (inside-corner nose
    fillet left by both paths) stays visible while the comp-specific share is 0."""
    v = [{"z": 0, "d": 30}, {"z": -20, "d": 30}, {"z": -20, "d": 40}, {"z": -50, "d": 40}]
    res, _ = run(job(v), Operation("f", "finish", tool_id="t1", feature_ids=["f1"], params={"comp": "off"}))
    els = res.stats["comp_off"]
    shared = [e for e in els if e["max_excess"] > 0.05 and (e["comp_off_excess"] or 0.0) < 0.01]
    assert shared, els
