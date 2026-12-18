"""R1 · tri-state cycle selector (UX review 5.2 §E "Fix the cycle selector").

Auto / Explicit passes / Request native, stored as "auto" / False / True.
The planners report the result ("Auto → G33 · G76 not qualified")."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_planners import job, run  # noqa: E402

from convlathe.model import io  # noqa: E402
from convlathe.model.document import Operation  # noqa: E402
from convlathe.plan.job_planner import plan_job  # noqa: E402
from convlathe.planners._common import cycle_request  # noqa: E402
from convlathe.plan.moves import MoveKind  # noqa: E402


def test_cycle_request_normalises_old_values():
    assert cycle_request("auto") is None and cycle_request(None) is None and cycle_request("") is None
    assert cycle_request(True) is True and cycle_request("native") is True
    assert cycle_request(False) is False and cycle_request("explicit") is False


@pytest.mark.parametrize("stored", ["auto", None])
def test_drill_auto_string_is_auto_not_a_request(stored):
    """Before R1 a stored "auto" string was truthy and requested native G83."""
    j = job()
    params = {"depth": 20, "peck": 5}
    if stored is not None:
        params["native"] = stored
    res, _ = run(j, Operation("d", "drill", tool_id="d1", params=params))
    assert not any(m.kind is MoveKind.CYCLE for m in res.moves)       # G83 not qualified
    cr = res.stats["cycle_result"]
    assert cr["request"] == "Auto" and cr["code"] == "explicit moves" and "G83" in cr["reason"]


def test_drill_results_for_each_request():
    j = job()
    nat, _ = run(j, Operation("d", "drill", tool_id="d1", params={"depth": 20, "peck": 5, "native": True,
                                                                   "retract": "chip_break"}))
    assert nat.stats["cycle_result"] == {"request": "Native", "code": "G73", "reason": "chip break"}
    exp, _ = run(j, Operation("d", "drill", tool_id="d1", params={"depth": 20, "native": False}))
    assert exp.stats["cycle_result"]["request"] == "Explicit"


def _thread_result(native):
    job_ = io.load("examples/two-start.json")
    op = next(o for o in job_.operations if o.type == "thread")
    op.params["native"] = native
    plan = plan_job(job_)
    return next(o for o in plan.ops if o.op_id == op.id).stats["cycle_result"]


def test_thread_results_for_each_request():
    auto = _thread_result("auto")
    assert auto["request"] == "Auto" and auto["code"] == "G33" and "not qualified" in auto["reason"]
    assert _thread_result(False) == {"request": "Explicit", "code": "G33", "reason": "explicit passes"}
    nat = _thread_result(True)
    assert nat["request"] == "Native" and nat["code"] == "G76"


def test_form_shows_stored_request_without_writing():
    pytest.importorskip("PyQt5")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5.QtWidgets import QApplication
    global _APP
    _APP = QApplication.instance() or QApplication([])
    from convlathe.gui.forms import ParamForm
    from convlathe.gui.schema import op_schema
    for stored, idx in (("auto", 0), (None, 0), (False, 1), (True, 2)):
        pf = ParamForm()
        got = []
        pf.edited.connect(lambda k, v: got.append((k, v)))
        pf.build(op_schema("thread"), {"native": stored}, __import__("convlathe.units").units.Units.MM)
        assert pf.widgets["native"].currentIndex() == idx and got == []      # reopening changes nothing
    w = pf.widgets["native"]
    w.setCurrentIndex(0)
    w.activated.emit(0)
    assert got[-1] == ("native", "auto")
    w.setCurrentIndex(1)
    w.activated.emit(1)
    assert got[-1] == ("native", False)
