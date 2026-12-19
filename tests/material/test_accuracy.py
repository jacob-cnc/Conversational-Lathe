"""Computational accuracy contract (docs/build/contracts.md#computational-accuracy,
N6): remaining stock boundaries and predicted first contact within 0.001 mm
of an independent analytic reference (tests/material/accuracy_ref.py). The
limits below are the contract's, never the implementation's own bound."""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from accuracy_ref import Prim, Truth, hausdorff, moves_for, nose, section_for  # noqa: E402

from convlathe.material.section import CellState, Section  # noqa: E402
from convlathe.plan import entry  # noqa: E402
from convlathe.plan.moves import Move, MoveKind  # noqa: E402

LIMIT = 0.001      # mm, the contract


def _cut(truth, path, dz=0.05):
    sec = section_for(truth, dz)
    sec.apply(moves_for(path), nose(truth.R))
    return sec


@pytest.mark.parametrize("w", [0.013, 0.003])
@pytest.mark.parametrize("j", range(7))
def test_thin_rib_between_samples_survives_at_every_alignment(w, j):
    """A rib thinner than a nominal column, at seven offsets inside it."""
    c = -5.0 + j * 0.05 / 7
    R = 0.2
    za, zb = c - w / 2 - R, c + w / 2 + R
    path = [Prim("line", (za, 12.0), (za, 8.0)), Prim("line", (zb, 12.0), (zb, 8.0))]
    tr = Truth(-10, 0, 0, 10, R, path)
    sec = _cut(tr, path)
    assert sec.state(c, 9.0) is CellState.MATERIAL
    assert sec.state(c - w / 2 - 1e-6, 9.0) is CellState.AIR
    assert sec.state(c + w / 2 + 1e-6, 9.0) is CellState.AIR
    # the rib's walls are exact, not just present
    k = sec._find(c)
    z0, z1 = sec._edges[k], sec._edges[k + 1]
    assert abs(z0 - (c - w / 2)) < 1e-9 and abs(z1 - (c + w / 2)) < 1e-9
    assert hausdorff(sec, tr, (c - 0.6, c + 0.6), step=0.004).worst <= LIMIT


@pytest.mark.parametrize("slope", [0.001, 0.01, 0.1, 1.0, 5.0])
def test_tapers(slope):
    L = 20.0 if slope < 1 else 3.0
    path = [Prim("line", (1.0, 9.5), (-L, 9.5 - slope * L))]
    tr = Truth(-25, 0, 0, 10, 0.4, path)
    sec = _cut(tr, path)
    assert hausdorff(sec, tr, (-L - 1, 0.5), step=0.01).worst <= LIMIT
    if slope >= 1:
        return
    # a straight boundary is exact, whatever the column width
    z = -0.5 * L
    m = (-slope * L) / (-L - 1.0)            # dr/dz of the nose-centre path
    r_floor = 9.5 + (z - 1.0) * m - 0.4 * math.sqrt(1 + m * m)
    first = sec.intervals_at(z)[0]
    assert first[2] is CellState.MATERIAL and abs(first[1] - r_floor) < 1e-9


@pytest.mark.parametrize("rho", [0.5, 3.0, 25.0])
@pytest.mark.parametrize("ccw", [False, True])
def test_path_arcs(rho, ccw):
    p0 = (-2.0, 8.0)
    sw = math.pi / 2 if rho <= 5 else math.radians(15.0)
    c = (p0[0], p0[1] + rho) if not ccw else (p0[0], p0[1] - rho)
    ang = (-math.pi / 2 - sw) if not ccw else (math.pi / 2 + sw)
    q = (c[0] + rho * math.cos(ang), c[1] + rho * math.sin(ang))
    path = [Prim("line", (1.0, 8.0), p0), Prim("arc", p0, q, c=c, ccw=ccw),
            Prim("line", q, (q[0] - 3.0, q[1]))]
    tr = Truth(-40, 0, 0, 10, 0.4, path)
    sec = _cut(tr, path)
    assert hausdorff(sec, tr, (q[0] - 3.5, 0.5), step=0.01).worst <= LIMIT


def test_roughing_and_finish_profile():
    path = []
    for k in range(6):
        r = 9.4 - 0.5 * k
        path += [Prim("line", (1.0, r), (-12.0, r)), Prim("line", (-12.0, r), (-12.0, r + 0.6))]
    path += [Prim("line", (1.0, 5.4), (-0.6, 6.2)), Prim("line", (-0.6, 6.2), (-8.0, 6.05)),
             Prim("arc", (-8.0, 6.05), (-9.0, 7.05), c=(-8.0, 7.05), ccw=False),
             Prim("line", (-9.0, 7.05), (-12.0, 7.05))]
    tr = Truth(-20, 0, 0, 10, 0.4, path)
    sec = _cut(tr, path)
    assert hausdorff(sec, tr, (-13, 0.5), step=0.01).worst <= LIMIT
    assert sec.error_bound() <= LIMIT
    assert sec.nf < 400          # no grid: a few hundred columns, not tens of thousands


def test_nominal_dz_does_not_change_the_result():
    """Display resolution never changes planning: the stored section is the
    same for any nominal grid."""
    path = [Prim("line", (1.0, 12.0), (-3.0, 8.5)), Prim("line", (-3.0, 8.5), (-9.0, 8.45)),
            Prim("arc", (-9.0, 8.45), (-10.0, 9.45), c=(-9.0, 9.45), ccw=False)]
    tr = Truth(-20, 0, 0, 10, 0.4, path)
    a, b = _cut(tr, path, dz=0.05), _cut(tr, path, dz=0.01)
    for z in (-0.3, -2.9, -3.1, -6.123, -9.5, -9.97):
        ia, ib = a.intervals_at(z), b.intervals_at(z)
        assert [s for _, _, s in ia] == [s for _, _, s in ib]
        for (x0, y0, _), (x1, y1, _) in zip(ia, ib):
            assert abs(x0 - x1) < 1e-9 and abs(y0 - y1) < 1e-9


def test_uniform_view_is_the_section_at_column_centres():
    path = [Prim("line", (1.0, 12.0), (-3.0, 8.5)), Prim("line", (-3.0, 8.5), (-9.0, 8.45))]
    tr = Truth(-20, 0, 0, 10, 0.4, path)
    sec = _cut(tr, path)
    assert len(sec.cols) == sec.n
    for i in (0, 77, sec._idx(-2.0), sec._idx(-5.01), sec.n - 1):
        assert sec.cols[i] == sec.intervals_at(sec.col_z(i))


def test_retracing_the_cut_meets_nothing():
    """The removed band contains the swept disk: the same tool returning
    along its own path (a rapid out of a groove) reports no contact."""
    R = 0.2
    sec = section_for(Truth(-10, 0, 0, 10, R))
    cut = nose(R)
    sec.apply([Move(MoveKind.FEED, (-5.0, 8.0))], cut, start=(-5.0, 12.0))
    hits = sec.apply([Move(MoveKind.RAPID, (-5.0, 12.0), removes=False)], cut, start=(-5.0, 8.0))
    assert hits == []
    # and along a taper and an arc
    sec.apply([Move(MoveKind.FEED, (-8.0, 9.0)), Move(MoveKind.ARC_CW, (-9.0, 10.0), center=(-8.0, 10.0))],
              cut, start=(-5.0, 8.0))
    back = sec.apply([Move(MoveKind.ARC_CCW, (-8.0, 9.0), center=(-8.0, 10.0), removes=False),
                      Move(MoveKind.FEED, (-5.0, 8.0), removes=False)], cut, start=(-9.0, 10.0))
    assert back == []


def test_touching_a_column_edge_is_not_an_overlap():
    """A blade whose side lies exactly on a wall it cut does not hit it."""
    from convlathe.material.cutter import Component, Cutter
    sec = section_for(Truth(-10, 0, 0, 10, 0.1))
    blade = Cutter([Component("edge", True, poly=[(-0.2, 0.0), (2.8, 0.0), (2.8, 12.7), (-0.2, 12.7)])])
    sec.apply([Move(MoveKind.FEED, (-6.0, 6.0))], blade, start=(-6.0, 11.0))
    assert sec.apply([Move(MoveKind.RAPID, (-6.0, 11.0), removes=False)], blade, start=(-6.0, 6.0)) == []
    assert sec.state(-3.2 + 1e-9, 8.0) is CellState.MATERIAL
    assert sec.state(-3.2 - 1e-9, 8.0) is CellState.AIR


@pytest.mark.parametrize("deg", [90.0, 30.0, 10.0, 3.0, 1.0, 0.3])
def test_first_contact_on_a_straight_wall_at_any_angle(deg):
    """Straight boundaries are exact, so the predicted distance to first
    contact stays inside the contract down to a 0.3 degree graze, and the
    reported available air is never optimistic."""
    R = 0.4
    path = [Prim("line", (1.0, 8.4), (-20.0, 8.4))]
    tr = Truth(-30, 0, 0, 8.4, R, path)
    sec = _cut(tr, path)
    comps = entry.cutting_components(nose(R))
    th = math.radians(deg)
    h = min(0.5, 10.0 * math.sin(th))
    start = (-2.0, 8.4 + h)
    true = h / math.sin(th)
    end = (start[0] - math.cos(th) * (true + 2), start[1] - math.sin(th) * (true + 2))
    c = entry.first_contact(sec, comps, [start, end], limit=true + 2)
    assert c is not None and abs(c.distance - true) <= LIMIT
    assert c.distance - entry.uncertainty(sec) <= true
    assert entry.uncertainty(sec) <= LIMIT


def test_first_contact_on_a_chorded_fillet():
    R, rho, c = 0.4, 3.0, (-10.0, 12.0)
    path = [Prim("line", (1.0, 9.0), (-10.0, 9.0)),
            Prim("arc", (-10.0, 9.0), (-13.0, 12.0), c=c, ccw=False)]
    tr = Truth(-30, 0, 0, 9.2, R, path)
    sec = _cut(tr, path)
    comps = entry.cutting_components(nose(R))
    phi = math.radians(265.0)
    p = (c[0] + (rho - 0.2) * math.cos(phi), c[1] + (rho - 0.2) * math.sin(phi))
    tang, nrm = (math.sin(phi), -math.cos(phi)), (math.cos(phi), math.sin(phi))
    for deg in (90.0, 30.0, 3.0, 0.3):
        th = math.radians(deg)
        d = (tang[0] * math.cos(th) + nrm[0] * math.sin(th), tang[1] * math.cos(th) + nrm[1] * math.sin(th))
        bx, by = p[0] - c[0], p[1] - c[1]
        bb = bx * d[0] + by * d[1]
        true = -bb + math.sqrt(bb * bb - (bx * bx + by * by - rho * rho))
        hit = entry.first_contact(sec, comps, [p, (p[0] + d[0] * (true + 2), p[1] + d[1] * (true + 2))],
                                  limit=true + 2)
        assert hit is not None and abs(hit.distance - true) <= LIMIT
        assert hit.distance - entry.uncertainty(sec) <= true


def test_declared_stock_edges_are_exact():
    sec = Section(-20.0, 5.0, 0.05)
    sec.set_region(-10.0123456, 0.0271, 0.0, 12.5, CellState.MATERIAL)
    assert sec.z_front() == pytest.approx(0.0271, abs=1e-12)
    assert sec.z_back() == pytest.approx(-10.0123456, abs=1e-12)
    assert sec.state(0.0271 - 1e-9, 5.0) is CellState.MATERIAL
    assert sec.state(0.0271 + 1e-9, 5.0) is not CellState.MATERIAL
