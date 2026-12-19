import math

from convlathe.api import new_job, quick_journal
from convlathe.geometry.offset import offset_chain
from convlathe.geometry.profile import Vertex, build_chain
from convlathe.model.document import Job
from convlathe.threads.sync import path_k


def test_roundtrip_preserves_unknown_keys():
    j = new_job("in")
    quick_journal(j, 28, 0, -22, stock_d=32)
    d = j.to_dict()
    d["future_field"] = {"x": 1}
    d["features"][0]["future"] = 2
    j2 = Job.from_dict(d)
    assert j2.to_dict()["future_field"] == {"x": 1}
    assert j2.to_dict()["features"][0]["future"] == 2


def test_fillet_and_offset():
    ch = build_chain([Vertex(0, 28), Vertex(-22, 28, corner={"type": "fillet", "radius": 1}),
                      Vertex(-22, 40)]).chain
    assert [s.kind for s in ch] == ["line", "arc", "line"]
    off, probs = offset_chain(ch, -0.4)   # tool side is to the right travelling toward -Z
    assert not probs
    assert abs(off.segs[0].start[1] - 14.4) < 1e-9


def test_npt_k():
    assert abs(path_k(1 / 14, 1.0, 1 / 32) - 0.07146344) < 1e-8


def test_q_is_the_one_orientation_source():
    """L3/L-W3.5: tip vector from Q (LinuxCNC interp_queue.cc), blade reference resolved once."""
    from convlathe.model.document import ProjectTool
    from convlathe.tools.orientation import Q_TIP
    t = ProjectTool(id="t", number=1, kind="turn_od", hand="right", nose_radius=0.4)
    assert t.q() == 2 and t.tip_dir() == (-1.0, -1.0)
    t.orientation = 3          # stored Q wins over hand
    assert t.tip_dir() == Q_TIP[3]
    b = ProjectTool(id="b", number=2, kind="part", width=3.0, nose_radius=0.1)
    assert b.blade_ref() == "back" and b.q() == 2
    b.extra["ref_corner"] = "center"
    assert b.q() == 6 and b.tip_dir() == (0.0, -1.0)
    b.orientation = 1          # stored Q decides the measured edge
    assert b.blade_ref() == "front"


def test_evidence_records_set_and_lose_levels():
    import copy
    from convlathe import qualification as q
    from convlathe.profiles import INDUSTRY_ZX
    prof = copy.deepcopy(INDUSTRY_ZX)
    assert prof.level("g76") == "available"
    rec = q.new_record("g76", "verified", prof, scope={"combinations": [{"units": "in"}]}, reviewer="test")
    prof.capabilities["g76"]["evidence"] = [rec]
    assert prof.level("g76") == "verified" and not prof.qualified("g76")
    assert prof.level("g83") == "available"                 # unrelated capability untouched
    prof.diameter_mode = False                              # relevant profile fact changed
    assert prof.level("g76") == "available"
    assert q.in_scope(rec, units="in") and not q.in_scope(rec, units="mm")
    assert not q.in_scope({"scope": {"units": ["in"]}}, units="in")      # per-key lists cover nothing


def test_tc4_tested_combinations_do_not_cross():
    """OD/inch and ID/metric evidence must never authorise OD/metric or ID/inch."""
    import copy
    from convlathe import qualification as q
    from convlathe.profiles import INDUSTRY_ZX
    prof = copy.deepcopy(INDUSTRY_ZX)
    rec = q.new_record("g76", "qualified", prof, scope={"combinations": [
        {"units": "in", "side": "od"}, {"units": "mm", "side": "id"}]})
    prof.capabilities["g76"]["evidence"] = [rec]
    assert prof.qualified("g76", {"units": "in", "side": "od"})
    assert prof.qualified("g76", {"units": "mm", "side": "id"})
    assert not prof.qualified("g76", {"units": "mm", "side": "od"})
    assert not prof.qualified("g76", {"units": "in", "side": "id"})
    assert not prof.qualified("g76")                                    # no combination: never
    assert not prof.qualified("g76", {"units": "in", "side": "od", "starts": 2})   # untested key


def test_pk2_evidence_environment_is_sanitized():
    import copy
    import getpass
    from convlathe import qualification as q
    from convlathe.profiles import INDUSTRY_ZX
    rec = q.new_record("g81", "verified", copy.deepcopy(INDUSTRY_ZX))
    env = rec["environment"]
    assert env["python"] and "package_dir" not in env and "python_executable" not in env
    text = repr(env)
    assert "/home/" not in text and "\\\\Users\\\\" not in text
    try:
        user = getpass.getuser()
    except Exception:
        user = None
    if user and len(user) > 3:
        assert user not in text
