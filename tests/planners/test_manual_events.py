"""Rev 5 R4: typed manual events, legacy stop records, custom blocks."""
import pytest

from convlathe.blocks import convert_block
from convlathe.model.document import Job, Operation, ProjectTool
from convlathe.plan.job_planner import plan_job
from convlathe.planners.manual import (custom_has_motion, event_record, event_summary, resolve_moves)
from convlathe.post.linuxcnc import post
from convlathe.profiles import INDUSTRY_ZX
from convlathe.units import Units


def _job(*events, units=Units.MM):
    j = Job(units=units)
    j.setup.start_pose = {"z": 5.0, "d": 38.0}
    j.tools = [ProjectTool("t1", 1, nose_radius=0.4, orientation=2, insert="CNMG")]
    j.operations = [Operation(f"e{i}", "event", params=p) for i, p in enumerate(events)]
    return j


def _post(j):
    plan = plan_job(j)
    return plan, post(plan, j, INDUSTRY_ZX)


def _lines(r):
    return [ln for ln in r.text.splitlines() if ln and not ln.startswith(("(", ";", "%"))]


def test_legacy_stop_string_posts_m0():
    """Codex rev 5 §1 item 4: the old preset stored "stop" beside its text;
    the planner refused it. It now reads as a typed stop."""
    plan, r = _post(_job({"event": "stop", "text": "check bore"}))
    assert not [f for f in plan.findings if f.code == "EVENT_TYPE"], plan.findings
    assert "M0" in r.text.split() or any(ln.startswith("M0") for ln in r.text.splitlines())
    assert "(MSG, check bore)" in r.text


@pytest.mark.parametrize("legacy,expect", [
    ({"event": "inspection", "text": "Measure"}, "M0"),
    ({"event": "dwell", "seconds": 1.5}, "G4 P1.50"),
    ({"event": "coolant", "text": "off"}, "M9"),
    ({"event": "comment", "text": "hello"}, "; hello"),
])
def test_legacy_flat_events(legacy, expect):
    plan, r = _post(_job(legacy))
    assert expect in r.text, r.text


def test_typed_records_and_message():
    plan, r = _post(_job({"event": {"type": "stop", "text": "flip part", "optional": True}},
                         {"event": {"type": "message", "text": "Deburr by hand"}},
                         {"event": {"type": "inspection", "text": "Measure", "spindle_stop": True}}))
    t = r.text
    assert "(MSG, flip part)" in t and any(ln.startswith("M1") for ln in t.splitlines())
    assert "(MSG, Deburr by hand)" in t
    i = t.index("(MSG, Measure)")
    assert "M5" in t[:i] and any(ln.startswith("M0") for ln in t[i:].splitlines())


def test_event_record_never_raises():
    assert event_record({}) == {}
    assert event_record({"event": ""}) == {}
    assert event_record({"event": {"type": "dwell", "seconds": 2}}) == {"type": "dwell", "seconds": 2}
    assert event_record({"event": "work_offset", "text": "g55"}) == {"type": "work_offset", "offset": "G55"}


def test_summaries():
    assert event_summary({"type": "stop", "text": "check"}) == "M0 · check"
    assert event_summary({"type": "dwell", "seconds": 2}) == "G4 2 s"
    assert event_summary({"type": "custom", "text": "G0 X1\nM0", "units": "in"}) == "G0 X1 (+1 lines) · in"


def test_custom_tagged_block_converts_and_is_not_reinterpreted():
    """A block written in inch converts to mm output; switching the job's
    program units does not change what the block means."""
    ev = {"event": {"type": "custom", "text": "G1 X1.0 Z-0.5 F0.004", "units": "in"}}
    _, r_mm = _post(_job(ev, units=Units.MM))
    assert "G1 X25.4 Z-12.7 F0.1016" in r_mm.text
    _, r_in = _post(_job(ev, units=Units.INCH))
    assert "G1 X1.0 Z-0.5 F0.004" in r_in.text


def test_untagged_custom_block_posts_as_written_with_warning():
    ev = {"event": {"type": "custom", "text": "G1 X1.0"}}
    for u in (Units.MM, Units.INCH):
        plan, r = _post(_job(ev, units=u))
        assert "G1 X1.0" in r.text
        assert any(f.code == "CUSTOM_UNITS_UNTAGGED" for f in plan.findings)


def test_custom_motion_flag_breaks_preview():
    from convlathe.preview import sequence as pseq
    assert custom_has_motion("G0 X1 Z2")
    assert custom_has_motion("X#1")
    assert not custom_has_motion("M8 (X1 in a comment)\nG4 P1")
    j = _job({"event": {"type": "custom", "text": "M8", "units": "mm"}})
    plan = plan_job(j)
    ev = next(m for m in plan.moves if m.event and m.event.get("type") == "custom")
    assert ev.event["motion"] is False
    seq = pseq.build(plan, j)
    assert any(e.type == "custom" for e in seq.events)


def test_convert_block_word_notes():
    c = convert_block("G1 X1.0 F0.004 (X2)\nG4 P0.5\nG0 X#1\nG20", "in", "mm")
    by = {(w.line, w.text): w for w in c.words}
    assert by[(1, "X1.0")].status == "converted" and by[(1, "X1.0")].new == "X25.4"
    assert (1, "X2") not in by                       # comments are not words
    assert by[(2, "P0.5")].status == "kept"
    assert by[(3, "X#1")].status == "unresolved"
    assert by[(4, "G20")].status == "unresolved"
    assert c.text.splitlines()[0] == "G1 X25.4 F0.1016 (X2)"
    same = convert_block("G0 X#1", "mm", "mm")
    assert same.text == "G0 X#1" and [w.status for w in same.unresolved] == ["unresolved"]


def test_resolve_moves_inherits_and_flags():
    rows = [{"kind": "rapid", "z": 2, "d": 36}, {"kind": "feed", "dz": -12, "feed": 0.1},
            {"kind": "dwell", "seconds": 0.5}, {"kind": "feed", "dd": 4},
            {"kind": "arc_cw", "z": -14, "d": 44, "radius": 3.0}, {"kind": "arc_cw", "z": -20}]
    res = resolve_moves(rows, (5.0, 19.0))
    assert res[0].start == (5.0, 19.0) and res[0].end == (2.0, 18.0)
    assert res[1].end == (-10.0, 18.0) and res[1].inherited["x"] and not res[1].inherited["z"]
    assert res[3].end == (-10.0, 20.0) and res[3].feed == 0.1 and res[3].inherited["feed"]
    assert res[4].center is not None and res[4].length > 0
    assert res[5].error[0] == "QM_ARC"
    assert resolve_moves([{"kind": "feed", "dz": 1, "feed": .1}], None)[0].error[0] == "QM_START_UNKNOWN"
