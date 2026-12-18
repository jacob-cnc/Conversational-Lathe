"""N1 · G83/G73/G81 posting precision (Codex rev 5 follow-up, priority 1).

Codex finding kept as a regression: a 5 mm peck posted in inches as Q0.1969
is 5.00126 mm, and the controller's accumulated pecks drifted about .0053 mm
from the plan near Z-17, tripping CYCLE_EQUIVALENCE. The post now chooses the
precision of R/Z/Q so the controller's own expansion of the posted words
(posted units, float for float, as interp_cycles.cc) reproduces every peck,
return and the final depth. The CYCLE_EQUIVALENCE tolerance is unchanged.
"""
import re

import pytest

from convlathe.model.document import Job, Operation, ProjectTool
from convlathe.plan.job_planner import plan_job
from convlathe.planners._common import Frame, MoveBuilder
from convlathe.planners.drill import native_expansion
from convlathe.plan.moves import Move, MoveKind, Purpose
from convlathe.post.linuxcnc import DRILL_EXTRA_DECIMALS, drill_words, post
from convlathe.profiles import INDUSTRY_ZX
from convlathe.replay.cycles import (check_native_cycles, drill_residual, planned_drill_points,
                                     posted_drill_points)
from convlathe.units import Units


def _job(peck, depth, retract="full"):
    j = Job()
    j.setup.blank = {"d_outer": 44, "d_inner": 0, "z_front": 0.0, "z_back": -80}
    j.tools = [ProjectTool("d", 4, kind="drill", diameter=10, point_angle=118)]
    j.operations = [Operation("op", "drill", tool_id="d", params={
        "depth": depth, "peck": peck, "retract": retract, "native": True, "rpm": 500, "feed": 0.1})]
    return j


def _cycle_line(text, g):
    return next(ln for ln in text.splitlines() if re.search(rf"\b{g}\b", ln))


def _words(line):
    return {a: float(b) for a, b in re.findall(r"([A-Z])([-+]?[\d.]+)", line.split(";")[0])}


def _cycle_move(plan):
    return next(m for m in plan.moves if m.kind is MoveKind.CYCLE)


def _posted_residual(plan, res, g):
    m = _cycle_move(plan)
    w = _words(_cycle_line(res.text, g))
    pts = posted_drill_points(g, w["R"], w["Z"], w.get("Q", 0.0), res.units.to_mm)
    return drill_residual(pts, planned_drill_points(m))


def test_5mm_peck_in_inch_regression():
    """Codex's case: 5 mm pecks to 30 mm, inch output."""
    j = _job(5, 30)
    plan = plan_job(j)
    res = post(plan, j, INDUSTRY_ZX, Units.INCH)
    line = _cycle_line(res.text, "G83")
    assert "Q0.19685 " in line                         # not Q0.1969
    worst, _ = _posted_residual(plan, res, "G83")
    assert worst is not None and worst <= 0.00254       # one inch output digit
    assert not [f for f in check_native_cycles(plan, res) if f.code == "CYCLE_EQUIVALENCE"]
    # the check still catches the old 4-decimal Q (tolerance not loosened)
    old = res.text.replace("Q0.19685 ", "Q0.1969 ")
    res.text = old
    found = [f for f in check_native_cycles(plan, res) if f.code == "CYCLE_EQUIVALENCE"]
    assert found and "worst residual 0.0068 mm" in found[0].message


def test_tie_at_the_bottom_peck_keeps_the_planned_count():
    """3 mm pecks from R1 to Z-35 divide exactly; Q0.1181 gave 3 extra moves."""
    j = _job(3, 35)
    plan = plan_job(j)
    for units in (Units.MM, Units.INCH):
        res = post(plan, j, INDUSTRY_ZX, units)
        worst, where = _posted_residual(plan, res, "G83")
        assert worst is not None, where
        assert not [f for f in check_native_cycles(plan, res) if f.code == "CYCLE_EQUIVALENCE"]


@pytest.mark.parametrize("retract,g", [("full", "G83"), ("chip_break", "G73")])
@pytest.mark.parametrize("peck,depth", [(5, 30), (5, 17), (6, 30), (3.175, 25.4), (6.35, 40),
                                        (0.7, 12), (2.5, 35), (1.5, 20)])
@pytest.mark.parametrize("units", [Units.MM, Units.INCH])
def test_every_peck_return_and_final_depth(retract, g, peck, depth, units):
    j = _job(peck, depth, retract)
    plan = plan_job(j)
    res = post(plan, j, INDUSTRY_ZX, units)
    assert not [f for f in res.findings if f.code.startswith("POST_DRILL")]
    worst, where = _posted_residual(plan, res, g)
    assert worst is not None, where
    assert worst <= 10 ** -units.decimals * units.to_mm + 1e-12
    m = _cycle_move(plan)
    assert res.cycle_residuals[m.move_id] == pytest.approx(worst)
    assert not [f for f in check_native_cycles(plan, res) if f.code == "CYCLE_EQUIVALENCE"]


@pytest.mark.parametrize("units", [Units.MM, Units.INCH])
def test_g81_words(units):
    j = _job(0, 30)
    plan = plan_job(j)
    res = post(plan, j, INDUSTRY_ZX, units)
    worst, _ = _posted_residual(plan, res, "G81")
    assert worst is not None and worst <= 10 ** -units.decimals * units.to_mm / 2 + 1e-12
    assert not [f for f in check_native_cycles(plan, res) if f.code == "CYCLE_EQUIVALENCE"]


def _synthetic(g, z_r, z_bot, peck):
    exp = MoveBuilder(Frame(1, 1), "op", "off")
    exp.pos = (z_r, 0.0)
    exp.new_pass()
    native_expansion(exp, g, z_r, z_bot, peck, 0.1)
    c = {"g": g, "z": z_bot, "r": z_r, "f": 0.1, "q": peck}
    return c, Move(MoveKind.CYCLE, (z_r, 0.0), Purpose.CUT, feed=0.1, op_id="op", comp="off",
                   cycle=c, expand=exp.moves, move_id="m1")


@pytest.mark.parametrize("g", ["G83", "G73"])
@pytest.mark.parametrize("peck,depth", [(5, 300), (0.5, 300), (0.3, 250), (1.0, 500), (0.25, 400)])
@pytest.mark.parametrize("units", [Units.MM, Units.INCH])
def test_long_sequences(g, peck, depth, units):
    """Hundreds to 1600 pecks: precision rises only as far as needed."""
    c, m = _synthetic(g, 1.0, -depth, peck)
    words, worst = drill_words(g, c, m, units)
    assert words is not None, worst
    rs, zs, qs = words
    assert len(qs.split(".")[-1]) <= units.decimals + DRILL_EXTRA_DECIMALS
    pts = posted_drill_points(g, float(rs), float(zs), float(qs), units.to_mm)
    w2, _ = drill_residual(pts, planned_drill_points(m))
    assert w2 == pytest.approx(worst) and worst <= 10 ** -units.decimals * units.to_mm + 1e-12


def test_unreproducible_plan_is_refused_not_posted_as_equivalent():
    c, m = _synthetic("G83", 1.0, -30.0, 5.0)
    m.expand = m.expand[3:]                       # drop a peck: no posted words can match
    words, _ = drill_words("G83", c, m, Units.INCH)
    assert words is None


def test_metric_words_unchanged_when_exact():
    j = _job(5, 30)
    plan = plan_job(j)
    res = post(plan, j, INDUSTRY_ZX, Units.MM)
    assert "G83 Z-30 R1 Q5 F0.1" in _cycle_line(res.text, "G83")
