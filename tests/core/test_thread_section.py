"""Preview D: axial thread sections and the thread tool working end.

Fixed expectations from docs/build/preview-architecture.md (Codex, measured
at 7c77a77 / ea83a25), independent of the drawing code. Physical (z, r) mm,
before any view transform. Software test targets, not machining tolerances.
"""

import math
from pathlib import Path

import pytest

from convlathe import thread_templates as tt
from convlathe.model import io
from convlathe.threads.section import (ThreadSection, WorkingEnd, _envelope, caps_for, resolve,
                                       working_end)

EX = Path(__file__).resolve().parents[2] / "examples"
TOL = 1e-6


def _thread(job):
    return next(f for f in job.features if f.kind == "thread")


def _crest_widths(s: ThreadSection, theta=0.0):
    p = s.profile(theta)
    out = []
    for (za, ra), (zb, rb) in zip(p, p[1:]):
        if zb - za > 1e-9 and abs(ra - s.crest_r(za)) < 1e-9 and abs(rb - s.crest_r(zb)) < 1e-9:
            if s.z_lo + 1e-9 < za and zb < s.z_hi - 1e-9:      # full crests only
                out.append(zb - za)
    return out


def _flank_angles(s: ThreadSection):
    """Included angles between adjacent straight flank segments (degrees)."""
    p = s.profile(0.0)
    out = []
    for (za, ra), (zb, rb) in zip(p, p[1:]):
        dz, dr = zb - za, rb - ra
        if abs(dr) > 0.3 * s.depth:                    # a flank, not a crest/root/arc piece
            out.append(2 * math.degrees(math.atan2(abs(dz), abs(dr))))
    return out


# -- dimensional checks on three straight OD templates ------------------------------

@pytest.mark.parametrize("key,crest,pd,root,width", [
    ("un/1-4-20-unc-3a", 6.247130, 5.488940, 4.489088, 0.197259),
    ("acme/3-4-6-acme-3g", 18.944590, 16.699230, 14.073956, 1.535977),
    ("tr/tr20x4-7e", 19.950000, 17.772500, 15.272026, 1.416541),
])
def test_template_crest_pitch_root_and_crest_width(key, crest, pd, root, width):
    job = tt.build(key)
    s = resolve(job, _thread(job))
    assert abs(s.d_crest - crest) < 1e-6 and abs(s.pd - pd) < 1e-6 and abs(s.d_root - root) < 1e-6
    p = s.profile(0.0)
    assert abs(2 * max(r for _, r in p) - crest) < TOL
    assert abs(2 * min(r for _, r in p) - root) < TOL
    ws = _crest_widths(s)
    assert ws and all(abs(w - width) < 1e-6 for w in ws)
    for a in _flank_angles(s):
        assert abs(a - s.included) < 1e-6


def test_all_templates_half_groove_is_quarter_pitch_at_pd():
    """Every straight OD template: the drawn groove is P/2 wide at the pitch
    diameter (half width P/4) and the crests have positive width."""
    n = 0
    for e in tt.catalog():
        job = tt.build(e.id)
        s = resolve(job, _thread(job))
        assert s is not None and not s.internal
        u_pd = (s.pd - s.d_root) / 2.0
        assert abs(s.tip.half_width(u_pd) - s.pitch / 4.0) < 1e-8, e.id
        # the profile crosses the pitch line a quarter pitch either side of each groove centre
        zc = s.groove_centres(0.0, s.z_lo, s.z_hi)[3]
        for dz in (-s.pitch / 4.0, s.pitch / 4.0):
            assert abs(_r_at(s.profile(0.0), zc + dz) - s.pitch_r(zc + dz)) < 1e-6, e.id
        assert min(_crest_widths(s)) > 0, e.id
        n += 1
    assert n == 70


def _r_at(pl, z):
    for (za, ra), (zb, rb) in zip(pl, pl[1:]):
        if za <= z <= zb and zb > za:
            return ra + (rb - ra) * (z - za) / (zb - za)
    raise ValueError(z)


def test_narrowest_crest_survives_between_grid_points():
    """M3x0.35 has a ~0.047 mm crest; a 0.05 mm sampling grid could miss it.
    The profile is analytic, so the crest is there at any sample spacing."""
    e = min(tt.catalog(), key=lambda e: e.pitch if e.units == "mm" else 99)
    job = tt.build(e.id)
    s = resolve(job, _thread(job))
    ws = _crest_widths(s)
    assert ws and 0.04 < min(ws) < 0.05


# -- NPT, two-start, internal -------------------------------------------------------

def test_npt_tapered_envelopes_and_axial_pitch():
    job = io.load(EX / "npt-half-inch.json")
    s = resolve(job, _thread(job))
    assert abs(2 * s.crest_r(0.0) - 20.715514) < 1e-6 and abs(2 * s.root_r(0.0) - 17.812657) < 1e-6
    assert abs(2 * s.crest_r(-16.0) - 21.715514) < 1e-6 and abs(2 * s.root_r(-16.0) - 18.812657) < 1e-6
    zs = s.groove_centres(0.0, -16, 0)
    assert all(abs((b - a) - 1.814286) < 1e-6 for a, b in zip(zs, zs[1:]))   # not path K 1.815171
    # the drawn boundary follows both sloping envelopes
    p = s.profile(0.0)
    for z, r in p:
        assert s.root_r(z) - 1e-9 <= r <= s.crest_r(z) + 1e-9
    assert any(abs(r - s.crest_r(z)) < 1e-9 for z, r in p if z < -15)
    for a in _flank_angles(s):
        assert abs(a - 60.0) < 1e-6          # the tool form is not sheared by the taper


def test_taper_fixture_one_in_sixteen():
    s = _synthetic(taper=1 / 16.0)
    assert abs((2 * s.crest_r(-16) - 2 * s.crest_r(0)) - 1.0) < 1e-12
    assert abs((s.root_r(-16) - s.root_r(0)) - 0.5) < 1e-12


def test_two_start_crest_root_lead_and_aligned_halves():
    job = io.load(EX / "two-start.json")
    s = resolve(job, _thread(job))
    assert abs(s.d_crest - 25.4) < 1e-9 and abs(s.d_root - 21.504688) < 1e-6
    assert s.starts == 2 and abs(s.lead - 6.35) < 1e-12 and abs(s.pitch - 3.175) < 1e-12
    a, b = s.profile(0.0), s.profile(math.pi)
    assert len(a) == len(b) and all(abs(p[0] - q[0]) < 1e-9 and abs(p[1] - q[1]) < 1e-9 for p, q in zip(a, b))
    assert (s.z_lo, s.z_hi) == (-25.4, 0.0)                            # starts never move the limits
    assert a[0][0] == pytest.approx(-25.4, abs=1e-12) and a[-1][0] == pytest.approx(0.0, abs=1e-12)


def test_single_start_staggers_half_a_pitch_and_hand_shows_at_a_quarter_turn():
    s = _synthetic(pitch=2.0)
    z0 = s.groove_centres(0.0, -10, 0)
    zpi = s.groove_centres(math.pi, -10, 0)
    assert min(abs(((b - a) % 2.0)) for a in z0 for b in zpi[:1]) == pytest.approx(1.0)
    s2 = _synthetic(pitch=2.0, starts=2)
    assert s2.groove_centres(math.pi, -10, 0)[0] % 2.0 == pytest.approx(s2.groove_centres(0, -10, 0)[0] % 2.0)
    rh, lh = _synthetic(pitch=2.0), _synthetic(pitch=2.0, hand=-1)
    q = math.pi / 2
    assert rh.groove_centres(math.pi, -10, 0)[0] % 2 == pytest.approx(lh.groove_centres(math.pi, -10, 0)[0] % 2)
    assert rh.groove_centres(q, -10, 0)[0] % 2 != pytest.approx(lh.groove_centres(q, -10, 0)[0] % 2)


@pytest.mark.parametrize("how", ["side", "flag"])
def test_internal_thread_same_bore_section_either_way(how):
    job = io.load(EX / "two-start.json")
    f = _thread(job)
    if how == "side":
        f.side = "id"
    else:
        f.params["internal"] = True
    f.params["d_major"] = 40.0
    job.tools[0].kind = "thread_id"
    s = resolve(job, f)
    assert s.internal and abs(s.d_crest - 36.562961) < 1e-6 and abs(s.d_root - 40.0) < 1e-12
    p = s.profile(0.0)
    assert abs(2 * min(r for _, r in p) - s.d_crest) < 1e-9       # bore crest
    assert abs(2 * max(r for _, r in p) - 40.0) < 1e-9            # recesses go outward
    reg = s.regions(0.0, caps_for(job, s))
    assert max(r for _, r in reg["teeth"]) <= 20.0 + 1e-9          # no invented outside diameter
    # the column builder resolves the side the same way (one rule with the planner)
    from convlathe.geometry.part import target_columns
    tc = target_columns(job, -30.0, 0.5, 60)
    assert tc.outer[30] is None and tc.inner[30] == pytest.approx(20.0)


# -- composed regions ------------------------------------------------------------------

def test_regions_clip_to_chamfer_and_relief():
    job = tt.build("un/1-4-20-unc-3a")
    s = resolve(job, _thread(job))
    caps = caps_for(job, s)
    reg = s.regions(0.0, caps)
    b = reg["boundary"]
    # 0.879 mm 45° lead chamfer from Ø6.24713 at Z0
    for z, r in b:
        if z > -0.879:
            assert r <= s.crest_r(z) - (0.879 + z) + 1e-9 + 1e-12 or r <= 6.24713 / 2 - 0.879 + (-z) + 1e-9
    # relief floor (Ø4.389) starts at Z-9.525, below the root: nothing of the thread is left there
    assert all(r <= 4.389087737193762 / 2 + 1e-9 for z, r in b if z < -9.525 - 1e-6)
    # teeth sit between the root envelope and the boundary
    assert all(r >= 4.389087737193762 / 2 - 1e-9 for _, r in reg["teeth"])


def test_envelope_handles_steps_and_crossings():
    f = [(0.0, 1.0), (10.0, 1.0)]
    g = [(2.0, 3.0), (4.0, -1.0), (6.0, -1.0), (6.0, 5.0)]
    e = _envelope([f, g], 0.0, 10.0)
    assert (3.0, 1.0) in [(round(z, 9), round(v, 9)) for z, v in e]
    assert min(v for _, v in e) == -1.0
    assert e[-1] == (10.0, 1.0)


# -- thread tool working end ---------------------------------------------------------

@pytest.mark.parametrize("key,half", [("acme/3-4-6-acme-3g", 0.71886233), ("tr/tr20x4-7e", 0.665)])
def test_flat_tip_touches_at_fixed_offsets(key, half):
    job = tt.build(key)
    tool = next(t for t in job.tools if t.kind == "thread_od")
    we = working_end(tool)
    (lz, lh), (rz, rh) = we.tangent_points()
    assert abs(lz + half) < 1e-8 and abs(rz - half) < 1e-8 and lh == rh == 0.0
    assert we.included == {"acme": 29.0, "tr": 30.0}[key.split("/")[0]]
    h = 1.3
    assert abs(we.half_width(h) - (half + h * math.tan(we.half))) < 1e-8


def test_round_tip_tangencies_od_and_id_editor_and_cutter_agree():
    from convlathe.gui.tool_preview import tool_geometry
    from convlathe.material.cutter import cutter_for
    job = tt.build("un/1-4-20-unc-3a")
    tool = next(t for t in job.tools if t.kind == "thread_od")
    tool.extra = dict(tool.extra, tip_radius=0.2)
    we = working_end(tool)
    (lz, lh), (rz, rh) = we.tangent_points()
    assert abs(lz + 0.17320508) < 1e-8 and abs(rz - 0.17320508) < 1e-8 and abs(lh - 0.1) < 1e-12
    g = tool_geometry(tool)
    tp = next(m for m in g.markers if m.kind == "thread_point").at
    nose = next(m for m in g.markers if m.kind == "nose").at
    assert tp == (0.0, 0.0) and abs(nose[1] - 0.2) < 1e-12
    cut = cutter_for(tool)
    c = next(c for c in cut.components if c.name == "nose" and c.radius)
    assert abs(c.center[0] - nose[0]) < 1e-12 and abs(c.center[1] - nose[1]) < 1e-12
    # ID: the same form reflected radially only
    tool.kind = "thread_id"
    g = tool_geometry(tool)
    nose = next(m for m in g.markers if m.kind == "nose").at
    assert abs(nose[1] + 0.2) < 1e-12 and abs(nose[0]) < 1e-12


def test_tip_radius_change_updates_editor_geometry():
    from convlathe.gui.tool_preview import tool_geometry
    job = tt.build("un/1-4-20-unc-3a")
    tool = next(t for t in job.tools if t.kind == "thread_od")
    g0 = tool_geometry(tool)
    tool.extra = dict(tool.extra, tip_radius=0.17)
    g1 = tool_geometry(tool)
    n0 = next(m for m in g0.markers if m.kind == "nose").at
    n1 = next(m for m in g1.markers if m.kind == "nose").at
    assert abs((n1[1] - n0[1]) - 0.12) < 1e-12 and n0[0] == n1[0] == 0.0
    tp = [next(m for m in g.markers if m.kind == "thread_point").at for g in (g0, g1)]
    assert tp[0] == tp[1] == (0.0, 0.0)                        # contact midpoint stays put
    body0 = next(p for p in g0.prims if p.kind == "body").pts
    body1 = next(p for p in g1.prims if p.kind == "body").pts
    assert body0 != body1


def test_flat_tip_editor_draws_29_degree_flanks_not_a_rounded_60():
    from convlathe.gui.tool_preview import tool_geometry
    job = tt.build("acme/3-4-6-acme-3g")
    tool = next(t for t in job.tools if t.kind == "thread_od")
    g = tool_geometry(tool)
    (a0, a1), (b0, b1) = [p.pts for p in g.prims if p.kind == "edge" and p.role in ("front_angle", "back_angle")]
    ang = lambda p, q: math.atan2(abs(q[0] - p[0]), abs(q[1] - p[1]))     # noqa: E731 from radial
    assert abs(math.degrees(ang(a0, a1) + ang(b0, b1)) - 29.0) < 1e-9
    flat = next(p for p in g.prims if p.kind == "edge" and p.role == "tip_flat").pts
    assert abs(flat[0][0] + 0.71886233) < 1e-8 and abs(flat[1][0] - 0.71886233) < 1e-8


def test_thread_section_does_not_change_posted_output():
    """Display only: resolving the section leaves plan and posted text alone."""
    from convlathe.plan.job_planner import plan_job
    from convlathe.post.linuxcnc import post
    from convlathe.profiles import get_profile
    job = tt.build("acme/3-4-6-acme-3g")
    prof = get_profile(job.machine)
    before = post(plan_job(job, prof), job, prof, job.units).text
    resolve(job, _thread(job)).regions(0.0, caps_for(job, resolve(job, _thread(job))))
    after = post(plan_job(job, prof), job, prof, job.units).text
    assert before == after


def _synthetic(pitch=2.0, starts=1, hand=1, taper=0.0):
    return ThreadSection("f", "60", 60.0, pitch, starts, hand, False, 0.0, -20.0, taper,
                         20.0, 20.0 - 2 * 0.613435 * pitch, None, WorkingEnd(60.0, None, 0.1, True, 2.0), True)
