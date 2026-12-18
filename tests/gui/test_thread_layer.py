"""Preview D: thread sections in the section view (offscreen)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")

from convlathe import thread_templates as tt  # noqa: E402


@pytest.fixture
def view():
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from convlathe.gui.section_view import SectionView
    v = SectionView()
    v.resize(900, 500)
    yield v
    v.close()
    app.processEvents()


def test_thread_layer_draws_teeth_and_switches_detail_with_zoom(view):
    job = tt.build("acme/3-4-6-acme-3g")
    from convlathe.geometry.part import part_zones
    from convlathe.material.section import Section
    view.set_data(job)
    grid = Section.from_setup(job)
    view.set_section(grid)
    view.set_zones(part_zones(job, grid))
    feat = next(f for f in job.features if f.kind == "thread")
    layer = view.threads
    assert [s.feature_id for s in layer.sections] == [feat.id]
    view.resetTransform()
    view.scale(20, 20)                      # 4.23 mm pitch -> ~85 px
    layer.check_lod()
    assert layer.detail and layer.cue
    assert any((it.data(0) or (None,))[0] == "feature" for it in layer.items)
    n_detail = len(layer.items)
    view.resetTransform()
    view.scale(0.5, 0.5)                    # ~2 px per pitch: band and two outlines
    layer.check_lod()
    assert layer.detail is False and len(layer.items) < n_detail
    view.scale(2.2, 2.2)                    # ~4.7 px: inside the hysteresis band, stays coarse
    layer.check_lod()
    assert layer.detail is False
    view.scale(1.2, 1.2)                    # ~5.6 px: detail again
    layer.check_lod()
    assert layer.detail is True
    # the thread hatch is masked over the thread, not over the relief groove
    mask = layer.hatch_mask(False)
    assert mask.contains(_scene(-10.0, 8.0))
    assert not mask.contains(_scene(-38.0, 7.5))
    view.set_layer("threads", False)
    assert not layer.items and layer.hatch_mask(False).isEmpty()


def _scene(z, r):
    from PyQt5.QtCore import QPointF
    return QPointF(z, -r)
