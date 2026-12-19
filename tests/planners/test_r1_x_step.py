"""R1 · X-direction roughing takes a real Z step (UX review 5.2 §1 item 3).

The operator types the step in the form's units; for layers along X the
field is a Z step (axial, never halved). A typed 1.00 mm must space passes
1.00 mm along Z on OD and ID (before any end-edge limit), while the same
field along Z stays a ΔØ (1.00 = 0.50 radial). Stored values are not
rewritten, so a saved job keeps its motion."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_planners import OD, job, run  # noqa: E402

from convlathe.model.document import Operation  # noqa: E402
from convlathe.units import Kind, Units, diametral_keys, step_meaning, to_internal  # noqa: E402

IDV = [{"z": 0, "d": 30}, {"z": -18, "d": 30}, {"z": -18, "d": 20}]


def _entered(direction, text="1.00", units=Units.MM):
    m = step_meaning("rough_turn", {"direction": direction})
    return to_internal(float(text), m["kind"], units)


def _spacing(levels):
    return [round(abs(b - a), 6) for a, b in zip(levels, levels[1:])]


def test_field_meaning_by_direction():
    assert step_meaning("rough_turn", {"direction": "z"})["kind"] is Kind.DIAMETRAL_DEPTH
    assert step_meaning("rough_turn", {"direction": "x"})["max"] == "Max Z step"
    assert step_meaning("rough_contour")["axis"] == "normal"
    assert "doc" in diametral_keys("rough_turn", "od", {"direction": "z"})
    assert "doc" not in diametral_keys("rough_turn", "od", {"direction": "x"})
    assert "leave_radial" in diametral_keys("rough_turn", "od", {"direction": "x"})  # X allowance stays Ø
    assert _entered("z") == pytest.approx(0.5) and _entered("x") == pytest.approx(1.0)
    assert _entered("x", "0.04", Units.INCH) == pytest.approx(1.016)


@pytest.mark.parametrize("side", ["od", "id"])
def test_typed_z_step_spaces_x_passes(side):
    if side == "od":
        j, tool = job(OD), "t1"
    else:
        j, tool = job(IDV, "id", {"d_outer": 44, "d_inner": 16, "z_front": 0.0, "z_back": -80}), "b1"
    op = Operation("r", "rough_turn", tool_id=tool, feature_ids=["f1"],
                   params={"side": side, "direction": "x", "doc": _entered("x"), "depth_mode": "max_first"})
    res, _ = run(j, op)
    gaps = _spacing(res.stats["levels"])
    assert gaps and max(gaps) == pytest.approx(1.0, abs=1e-6)
    limited = any(f.code == "STEPOVER_LIMITED" for f in res.findings)
    assert not limited


def test_schema_labels_follow_direction():
    pytest.importorskip("PyQt5")
    from convlathe.gui.schema import op_schema
    z = {f.key: f for f in op_schema("rough_turn", "od", {"direction": "z"})}
    x = {f.key: f for f in op_schema("rough_turn", "id", {"direction": "x"})}
    assert z["doc"].label == "Max DOC (ΔØ)" and z["doc"].kind is Kind.DIAMETRAL_DEPTH
    assert x["doc"].label == "Max Z step" and x["doc"].kind is Kind.AXIAL
    assert x["min_doc"].label == "Min Z step" and x["leave_radial"].kind is Kind.DIAMETRAL_DEPTH


def test_saved_x_job_keeps_motion_and_shows_true_value():
    """An old job saved with doc 0.5 (entered as 1.00 ΔØ before R1) still
    plans 0.5 mm steps; the form now shows it as a 0.5 Z step."""
    from convlathe.units import from_internal
    j = job(OD)
    op = Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"],
                   params={"direction": "x", "doc": 0.5, "depth_mode": "max_first"})
    res, _ = run(j, op)
    assert max(_spacing(res.stats["levels"])) == pytest.approx(0.5, abs=1e-6)
    m = step_meaning("rough_turn", op.params)
    assert from_internal(op.params["doc"], m["kind"], Units.MM) == pytest.approx(0.5)


def test_setup_sheet_reads_z_step():
    from convlathe.review.setup_sheet import _cut_summary
    j = job(OD)
    op = Operation("r", "rough_turn", tool_id="t1", feature_ids=["f1"],
                   params={"direction": "x", "doc": 1.0, "leave_radial": 0.2})
    s = _cut_summary(j, op, Units.MM)
    assert "Z step 1.000 (axial)" in s and "X allow 0.400 Ø" in s
