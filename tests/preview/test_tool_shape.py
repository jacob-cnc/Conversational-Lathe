"""Preview PR B: mounted tool shape anchored to the planned reference."""
import pytest

from convlathe.model.document import ProjectTool
from convlathe.preview.tool_shape import mounted_shape, place


def _edge_pts(sh):
    return [p for e in sh.edges for p in e]


@pytest.mark.parametrize("ref,q", [("inner", 2), ("center", 7), ("outer", 3)])
def test_face_blade_unequal_radii_superimpose(ref, q):
    from convlathe.tools.face_blade import FaceBlade
    t = ProjectTool("fg", 6, kind="groove_face", width=3.0, nose_radius=0.3, orientation=q,
                    extra={"face_ref": ref, "corner_radii": [0.2, 0.4]})
    p = FaceBlade.of(t).plan_point(-3.0, 20.0)          # blade between Ø40 and Ø46, floor Z-3
    sh = place(mounted_shape(t), p, "centre")
    straight = [e for e in sh.edges if len(e) == 2 and abs(e[0][0] - e[1][0]) < 1e-12]
    assert straight, sh.edges
    (z0, r0), (z1, r1) = straight[0]
    assert (z0, r0) == pytest.approx((-3.0, 20.2), abs=1e-6)
    assert (z1, r1) == pytest.approx((-3.0, 22.6), abs=1e-6)


def test_turning_nose_centre_lands_on_the_planned_point():
    t = ProjectTool("t1", 1, kind="turn_od", nose_radius=0.8, insert="CNMG120408")
    sh = mounted_shape(t)
    placed = place(sh, (-12.5, 15.0), "centre")
    assert placed.anchors["nose"] == pytest.approx((-12.5, 15.0), abs=1e-12)
    # tip-referenced (Quick Moves): the controlled point lands there instead
    tipped = place(sh, (-12.5, 15.0), "tip")
    assert tipped.anchors["tip"] == pytest.approx((-12.5, 15.0), abs=1e-12)
    assert sh.holder and sh.insert


def test_drill_anchors_at_the_point_whatever_the_hidden_radius():
    fresh = ProjectTool("d1", 4, kind="drill", diameter=10, point_angle=118)
    converted = ProjectTool("d2", 4, kind="drill", diameter=10, point_angle=118, nose_radius=0.7937,
                            orientation=2)
    for t in (fresh, converted):
        sh = place(mounted_shape(t), (-20.0, 0.0), "centre")
        tip = min(sh.insert[0], key=lambda p: p[0])
        assert tip == pytest.approx((-20.0, 0.0), abs=1e-12)


def test_cache_follows_the_whole_record():
    a = ProjectTool("t1", 1, kind="turn_od", nose_radius=0.4, insert="CNMG120404")
    sa = mounted_shape(a)
    assert mounted_shape(a) is sa
    b = ProjectTool("t1", 1, kind="turn_od", nose_radius=0.8, insert="CNMG120404")
    assert mounted_shape(b) is not sa
    assert mounted_shape(None) is None
