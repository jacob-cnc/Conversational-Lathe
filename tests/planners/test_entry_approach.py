"""R3 · shared entry approach and entry checks (UX review 5.2 acceptance cases).

Planned and posted coordinates for the entry cases in docs/build/ux-review-5.md
"Face stock and feed approach" and "Entry checks and acceptance cases".
Programmed geometry only: nothing here is machine evidence.
"""
import copy
import math

import pytest

from convlathe.material.section import CellState, Section
from convlathe.model import io
from convlathe.model.document import Job, Operation, ProjectTool
from convlathe.plan import entry
from convlathe.plan.job_planner import plan_job
from convlathe.plan.moves import Move, MoveKind, Purpose
from convlathe.post.linuxcnc import post
from convlathe.profiles import INDUSTRY_ZX, profile_from_dict, profile_to_dict

IN = 25.4
NR = 0.016 * IN            # the review's .016" circular nose
SURF = 10.0                # OD surface radius of the synthetic block


def _block(state=CellState.MATERIAL, r0=0.0, r1=SURF):
    sec = Section(-20.0, 20.0, 0.05)
    sec.set_region(-20.0, 20.0, 0.0, 1e6, CellState.AIR)
    sec.set_region(-10.0, 0.0, r0, r1, state)
    return sec


def _tool(nr=NR):
    return ProjectTool("t", 1, nose_radius=nr)


def _radial(rapid_from, rapid_to, feed_to=9.5, z=-5.0):
    """Rapid down to ``rapid_to`` then feed into the OD at ``z``: the start
    pose is ``rapid_from``."""
    return (z, rapid_from), [Move(MoveKind.RAPID, (z, rapid_to), Purpose.ENTRY, removes=False),
                             Move(MoveKind.FEED, (z, feed_to), Purpose.CUT, feed=0.1)]


def _settings(feed_mm=None):
    op = Operation("o", "rough_turn")
    if feed_mm is not None:
        assert entry.set_override(op, "feed_approach_mm", feed_mm) == []
    return entry.resolve(op, INDUSTRY_ZX), op


def _run(moves, start, sec, feed_mm=None):
    s, _ = _settings(feed_mm)
    out, ents = entry.enforce(moves, sec, _tool(), start, s, "o")
    return out, ents


def _contact_r():
    return SURF + NR


# ---- settings ---------------------------------------------------------------

def test_machine_defaults_and_minimum():
    s, _ = _settings()
    assert s.x_position_mm == pytest.approx(0.050 * IN)
    assert s.x_position_diameter_mm == pytest.approx(0.100 * IN)    # shown alongside, never halved
    assert s.z_position_mm == pytest.approx(0.050 * IN)
    assert s.feed_approach_mm == pytest.approx(0.025 * IN)
    assert entry.FEED_APPROACH_MIN_MM == pytest.approx(0.010 * IN)
    assert entry.validate({"feed_approach_mm": 0.254}) == []
    assert entry.validate({"feed_approach_mm": 0.253})               # .253 mm rejected
    assert entry.validate({"x_position_mm": 0.0}) and entry.validate({"z_position_mm": float("nan")})
    assert entry.validate({"feed_approach_mm": float("inf")})


def test_overrides_persist_separately_and_reset():
    op = Operation("o", "face")
    assert entry.set_override(op, "x_position_mm", 0.5) == []
    assert entry.set_override(op, "feed_approach_mm", 0.2)            # below minimum: refused, not stored
    assert op.params["approach"] == {"x_position_mm": 0.5}
    s = entry.resolve(op, INDUSTRY_ZX)
    assert s.x_position_mm == 0.5 and s.overridden == {"x_position_mm": 0.5}
    assert s.machine["x_position_mm"] == pytest.approx(1.27)
    assert "overridden" in entry.summary(s)
    entry.reset_to_machine(op)
    assert "approach" not in op.params and entry.summary(entry.resolve(op, INDUSTRY_ZX)).endswith("defaults")


def test_imported_settings_are_validated():
    op = Operation("o", "face", params={"approach": {"feed_approach_mm": 0.2}})
    s = entry.resolve(op, INDUSTRY_ZX)
    assert s.feed_approach_mm == pytest.approx(0.635)                 # invalid value never used
    fs = entry.settings_findings(op, INDUSTRY_ZX)
    assert [f.code for f in fs] == ["APPROACH_INVALID"] and fs[0].severity.value == "refuse"
    d = profile_to_dict(INDUSTRY_ZX)
    d["defaults"].pop("approach")                                      # a profile from before rev 5
    assert profile_from_dict(copy.deepcopy(d)).defaults["approach"]["feed_approach_mm"] == pytest.approx(0.635)
    d["defaults"]["approach"] = {"feed_approach_mm": 0.253}
    with pytest.raises(ValueError):
        profile_from_dict(d)
    keep = profile_to_dict(INDUSTRY_ZX)
    keep["defaults"]["approach"]["feed_approach_mm"] = 1.0             # explicit machine value kept
    assert profile_from_dict(keep).defaults["approach"]["feed_approach_mm"] == 1.0


def test_job_override_below_minimum_refuses_generation():
    j = io.load("examples/sleeve-tube.json")
    face = next(o for o in j.operations if o.type == "face")
    face.params["approach"] = {"feed_approach_mm": 0.253}
    plan = plan_job(j, checks=False)
    assert any(f.code == "APPROACH_INVALID" and f.op_id == face.id for f in plan.findings)


# ---- contact prediction and transition placement ----------------------------

def test_count_the_cushion_once():
    """.016" nose meeting a flat surface perpendicularly: the default
    transition puts its centre .041" from the surface, the minimum .026"."""
    for feed_mm, centre_in in ((None, 0.041), (0.254, 0.026)):
        start, moves = _radial(30.0, 12.5)
        out, ents = _run(moves, start, _block(), feed_mm)
        e = ents[0]
        assert e.status == "ok" and e.adjusted == "tightened"
        gap = e.last_rapid[1] - SURF
        assert gap >= centre_in * IN - 1e-6
        assert gap <= centre_in * IN + 0.05                             # uncertainty + rounding pad only
        assert e.contact[1] == pytest.approx(_contact_r(), abs=3e-4)
        cut = [m for m in out if m.purpose is Purpose.CUT]
        assert [m.end for m in cut] == [(-5.0, 9.5)]                    # target unchanged


def test_short_entry_extends_feed_back_along_the_rapid():
    start, moves = _radial(30.0, _contact_r() + 0.2)
    out, ents = _run(moves, start, _block())
    e = ents[0]
    assert e.status == "ok" and e.adjusted == "extended"
    assert e.available >= 0.635 - 1e-9
    kinds = [(m.kind, m.purpose) for m in out]
    assert kinds == [(MoveKind.RAPID, Purpose.ENTRY), (MoveKind.FEED, Purpose.ENTRY),
                     (MoveKind.FEED, Purpose.CUT)]
    assert out[1].end == moves[0].end and out[2].end == moves[1].end   # same path, G0 became G1


def _short(avail_in, feed_mm=None):
    """No room behind the rapid: the start pose is only .001" behind it."""
    u = entry.uncertainty(_block())
    r = _contact_r() + avail_in * IN + u
    start, moves = _radial(r + 0.0254, r)
    return _run(moves, start, _block(), feed_mm)


def test_known_short_entry_is_never_reduced():
    out, ents = _short(0.018)
    e = ents[0]
    assert e.status == "short" and e.available == pytest.approx(0.018 * IN, abs=2e-4)
    assert e.adjusted == "" and e.extendable == pytest.approx(0.0254, abs=1e-6)
    found = []
    entry.entry_findings(e, lambda *a, **k: found.append((a, k)))
    assert found[0][0][0] == "ENTRY_SHORT" and found[0][0][1].value == "refuse"
    # an explicit smaller override within limits authorizes it
    _, ents = _short(0.018, feed_mm=0.015 * IN)
    assert ents[0].status == "ok"


def test_below_minimum_no_override_authorizes():
    _, ents = _short(0.009, feed_mm=entry.FEED_APPROACH_MIN_MM)
    e = ents[0]
    assert e.status == "below_min"
    found = []
    entry.entry_findings(e, lambda *a, **k: found.append(a))
    assert found[0][0] == "ENTRY_BELOW_MINIMUM"


def test_unknown_stock_is_unverified_not_refused():
    start, moves = _radial(_contact_r() + 0.3, _contact_r() + 0.2)
    _, ents = _run(moves, start, _block(CellState.UNKNOWN))
    e = ents[0]
    assert e.status == "unverified" and e.contact_state == "unknown"
    found = []
    entry.entry_findings(e, lambda *a, **k: found.append(a))
    assert found[0][0] == "APPROACH_UNVERIFIED" and found[0][1].value == "warning"


def test_insert_contacts_before_the_nose():
    """Approach along -Z under a shoulder: the insert body above the nose
    touches the face first; the nose alone would pass."""
    sec = _block(r0=6.0)
    pts = [(5.0, 5.0), (-5.0, 5.0)]
    c = entry.first_contact(sec, _tool(), pts)
    assert c is not None and c.state == "material"
    assert 5.0 - c.distance == pytest.approx(NR, abs=0.03)        # insert edge reaches the face
    nose_only = [x for x in entry.cutting_components(_tool()) if x.name == "nose"]
    assert entry.first_contact(sec, nose_only, pts) is None


def test_peck_returns_are_not_new_entries():
    j = io.load("examples/face-groove.json")
    plan = plan_job(j)
    ents = [e for o in plan.ops for e in o.stats.get("entries", [])]
    assert len(ents) == 2 and all(e["status"] == "ok" for e in ents)


# ---- planned and posted coordinates ----------------------------------------

def _entries(plan):
    return [e for o in plan.ops for e in o.stats.get("entries", [])]


@pytest.mark.parametrize("name", ["sleeve-tube", "sleeve-solid"])
def test_od_id_face_finish_entries_planned_and_posted(name):
    j = io.load(f"examples/{name}.json")
    plan = plan_job(j)
    codes = {f.code for f in plan.findings}
    assert not codes & {"ENTRY_SHORT", "ENTRY_BELOW_MINIMUM", "APPROACH_UNVERIFIED", "APPROACH_INVALID"}
    ents = _entries(plan)
    types = {j.operation(e["op_id"]).type for e in ents if e["contact"]}
    assert {"face", "rough_turn", "part"} <= types
    sides = {j.operation(e["op_id"]).params.get("side") for e in ents
             if e["contact"] and j.operation(e["op_id"]).type == "rough_turn"}
    assert sides == {"od", "id"}
    for e in ents:
        if e["contact_state"] == "material":
            assert e["available"] >= e["requested"] - 1e-9, e
    for units in ("in", "mm"):
        fs, posted = entry.check_posted(plan, j, INDUSTRY_ZX, post(plan, j, INDUSTRY_ZX, units))
        assert not [f for f in fs if f.severity.value == "refuse"], (units, [f.message for f in fs])
        assert len([e for e in posted if e.contact_state == "material"]) == \
            len([e for e in ents if e["contact_state"] == "material"])
        for e in posted:
            if e.contact_state == "material":
                assert e.available >= e.requested - 1e-9, (units, e.as_dict())


def test_exact_minimum_holds_after_posting():
    j = io.load("examples/sleeve-solid.json")
    for o in j.operations:
        if o.type in entry.COVERED:
            o.params["approach"] = {"feed_approach_mm": entry.FEED_APPROACH_MIN_MM}
    plan = plan_job(j)
    assert not [f for f in plan.findings if f.code.startswith(("ENTRY", "APPROACH"))]
    for units in ("in", "mm"):
        fs, posted = entry.check_posted(plan, j, INDUSTRY_ZX, post(plan, j, INDUSTRY_ZX, units))
        assert not fs
        mat = [e for e in posted if e.contact_state == "material"]
        assert mat and min(e.available for e in mat) >= entry.FEED_APPROACH_MIN_MM - 1e-9


def test_cushion_change_keeps_geometry_and_order():
    def cuts(feed_mm):
        j = io.load("examples/sleeve-tube.json")
        for o in j.operations:
            if o.type in entry.COVERED:
                o.params["approach"] = {"feed_approach_mm": feed_mm}
        plan = plan_job(j, checks=False)
        return [(m.op_id, m.kind, m.end) for m in plan.moves if m.purpose is Purpose.CUT]
    assert cuts(0.635) == cuts(1.0)


def test_unknown_front_is_unverified():
    j = io.load("examples/journal-metric.json")
    plan = plan_job(j)
    un = [f for f in plan.findings if f.code == "APPROACH_UNVERIFIED"]
    assert un and all(f.severity.value == "warning" for f in un)
    assert not [f for f in plan.findings if f.code in ("ENTRY_SHORT", "ENTRY_BELOW_MINIMUM")]


def test_threads_and_drills_keep_their_own_rules():
    def moves(feed_mm):
        j = io.load("examples/two-start.json")
        prof = profile_from_dict(profile_to_dict(INDUSTRY_ZX))
        prof.defaults["approach"]["feed_approach_mm"] = feed_mm
        prof.defaults["approach"]["x_position_mm"] = 3.0
        plan = plan_job(j, prof, checks=False)
        return [(m.kind, m.end) for m in plan.moves if m.op_id and
                j.operation(m.op_id) is not None and j.operation(m.op_id).type in ("thread", "drill")]
    assert moves(0.635) == moves(2.0)
