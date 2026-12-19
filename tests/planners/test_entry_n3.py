"""N3 · entry tightening after posting (Codex rev 5 follow-up, R3-Q1..Q5).

Programmed geometry only: nothing here is machine evidence.
"""
import pytest

from convlathe.gui import finding_fixes
from convlathe.model import io
from convlathe.model.document import Operation
from convlathe.plan import entry
from convlathe.plan.job_planner import plan_job
from convlathe.plan.moves import CHIP_BREAK, LEAD, Move, MoveKind, Purpose
from convlathe.post.linuxcnc import post
from convlathe.profiles import INDUSTRY_ZX

from tests.planners.test_entry_approach import NR, SURF, _block, _contact_r, _run, _tool

IN = 25.4


# ---- R3-Q3 · chip-break exception needs intent and geometry ---------------

def _peck(tag=CHIP_BREAK, back=0.2, off=0.0, op2="o", next_r=8.0):
    """Feed radially into the OD to r=9, chip-break rapid back ``back`` mm
    (``off`` mm sideways), then feed on."""
    return [Move(MoveKind.RAPID, (-5.0, 12.0), Purpose.APPROACH, removes=False, op_id="o"),
            Move(MoveKind.FEED, (-5.0, SURF + 0.5), Purpose.ENTRY, feed=0.1, op_id="o"),
            Move(MoveKind.FEED, (-5.0, 9.0), Purpose.CUT, feed=0.1, op_id="o"),
            Move(MoveKind.RAPID, (-5.0 + off, 9.0 + back), Purpose.LINK, removes=False, op_id="o", tag=tag),
            Move(MoveKind.FEED, (-5.0 + off, next_r), Purpose.CUT, feed=0.1, op_id=op2)]


def test_tagged_chip_break_retracing_the_cut_is_exempt():
    assert entry.is_peck_return(_peck(), 3)
    assert not entry.is_transition(_peck(), 3)


@pytest.mark.parametrize("kw", [
    {"tag": None},                     # intent missing: geometry alone is not enough
    {"off": 0.05},                     # leaves the just-cut line
    {"back": 5.0},                     # past where the cut started: a withdrawal
    {"op2": "other"},                  # continues a different operation
    {"next_r": 9.1},                   # does not continue past where it stopped
])
def test_anything_else_follows_normal_entry_rules(kw):
    moves = _peck(**kw)
    assert not entry.is_peck_return(moves, 3)


def _groove_pecks(mode):
    j = io.load("examples/groove-od.json")
    j.operations[0].params.update({"peck": 0.5, "retract": mode})
    plan = plan_job(j)
    return plan, [e for o in plan.ops for e in o.stats.get("entries", [])]


def test_full_withdrawal_is_a_normal_entry():
    plan_cb, ents_cb = _groove_pecks("chip_break")
    assert any(m.tag == CHIP_BREAK for m in plan_cb.moves)
    plan, ents = _groove_pecks("full")
    assert not any(m.tag == CHIP_BREAK for m in plan.moves)
    assert len(ents) > len(ents_cb)            # every return after a withdrawal is measured
    assert all(e["status"] == "ok" for e in ents)


def test_chip_break_tag_survives_posting():
    j = io.load("examples/face-groove.json")
    plan = plan_job(j)
    assert sum(m.tag == CHIP_BREAK for m in plan.moves) > 0
    for units in ("in", "mm"):
        fs, posted = entry.check_posted(plan, j, INDUSTRY_ZX, post(plan, j, INDUSTRY_ZX, units))
        assert not fs and len(posted) == 2 and all(e.status == "ok" for e in posted)


# ---- R3-Q1 · tighten only through established air, never a lead -------------

def test_intentional_lead_is_never_tightened():
    start = (-5.0, 30.0)
    plain = [Move(MoveKind.RAPID, (-5.0, 15.0), Purpose.APPROACH, removes=False),
             Move(MoveKind.FEED, (-5.0, 9.5), Purpose.ENTRY, feed=0.1)]
    out, ents = _run(plain, start, _block())
    assert ents[0].adjusted == "tightened"
    lead = [plain[0], Move(MoveKind.FEED, (-5.0, 9.5), Purpose.ENTRY, feed=0.1, tag=LEAD)]
    out, ents = _run(lead, start, _block())
    assert ents[0].adjusted == "" and ents[0].status == "ok"
    assert [m.end for m in out] == [m.end for m in lead]


def test_finish_lead_in_keeps_its_length():
    j = io.load("examples/sleeve-tube.json")
    plan = plan_job(j, checks=False)
    fin = {o.id for o in j.operations if o.type == "finish"}
    leads = [m for m in plan.moves if m.op_id in fin and m.tag == LEAD]
    assert leads
    for o in plan.ops:
        if o.op_id in fin:
            assert all(e["adjusted"] != "tightened" for e in o.stats.get("entries", []))


def test_tightening_stops_at_unknown_space():
    from convlathe.material.section import CellState
    sec = _block()
    sec.set_region(-6.0, -4.0, SURF + 2.0, SURF + 2.5, CellState.UNKNOWN)   # unknown band above the stock
    start = (-5.0, 30.0)
    moves = [Move(MoveKind.RAPID, (-5.0, 15.0), Purpose.APPROACH, removes=False),
             Move(MoveKind.FEED, (-5.0, 9.5), Purpose.ENTRY, feed=0.1)]
    _, known = _run(moves, start, _block())
    assert known[0].adjusted == "tightened"   # same entry through known air
    out, ents = _run(moves, start, sec)
    assert ents[0].adjusted == ""            # first touch is unknown: no rapid through it
    assert ents[0].contact_state == "unknown"


# ---- R3-Q5 · extend, keep feed continuous, else refuse with distances --------

def test_short_link_between_cuts_keeps_the_feed_continuous():
    # a cut just above the surface, a .1 mm rapid link, then a plunge: the
    # rapid route behind the entry is shorter than the cushion
    start = (-3.0, 10.5)
    moves = [Move(MoveKind.FEED, (-3.0, 10.5), Purpose.CUT, feed=0.1, op_id="o"),
             Move(MoveKind.FEED, (-4.9, 10.5), Purpose.CUT, feed=0.1, op_id="o"),
             Move(MoveKind.RAPID, (-5.0, 10.5), Purpose.LINK, removes=False, op_id="o"),
             Move(MoveKind.FEED, (-5.0, 9.5), Purpose.CUT, feed=0.1, op_id="o")]
    out, ents = _run(moves, start, _block())
    assert [e.adjusted for e in ents] == ["continuous"]
    assert ents[0].status == "ok"
    assert [m.kind for m in out] == [MoveKind.FEED] * 4      # G0 became G1; same path
    assert [m.end for m in out] == [m.end for m in moves]


def test_refusal_states_distances_and_a_valid_alternative():
    from tests.planners.test_entry_approach import _short
    _, ents = _short(0.018)
    e = ents[0]
    assert e.status == "short"
    found = []
    entry.entry_findings(e, lambda *a, **k: found.append((a, k)), op_name="OD rough")
    (code, sev, msg), kw = found[0]
    assert code == "ENTRY_SHORT"
    assert "OD rough" in msg and "requested" in msg and "available" in msg and "clear route" in msg
    alt = kw["inputs"]["suggested_feed_approach_mm"]
    assert entry.FEED_APPROACH_MIN_MM <= alt <= e.available
    assert kw["inputs"]["extendable_mm"] == pytest.approx(0.0254, abs=1e-4)
    # the alternative is valid: as an override it authorizes the same entry
    _, ents2 = _short(0.018, feed_mm=alt)
    assert ents2[0].status == "ok"


def test_below_minimum_offers_no_override():
    from tests.planners.test_entry_approach import _short
    _, ents = _short(0.009)
    assert ents[0].status == "below_min" and entry.suggested_approach(ents[0]) is None


def test_fix_row_sets_the_suggested_approach():
    from convlathe.validation.findings import Finding, Severity
    j = io.load("examples/sleeve-tube.json")
    op = next(o for o in j.operations if o.type == "rough_turn")
    f = Finding("ENTRY_SHORT", Severity.REFUSE, "x", op_id=op.id,
                inputs={"suggested_feed_approach_mm": 0.4572})
    fx = finding_fixes.fixes(f, j)
    assert fx[0].action == "set_approach" and fx[0].payload == (op.id, 0.4572)
    assert fx[0].label == 'Set feed approach to 0.0180"'


# ---- R3-Q2 · verify posted motion, refine locally where uncertain -----------

def _posted(j, plan, units="in"):
    return entry.check_posted(plan, j, INDUSTRY_ZX, post(plan, j, INDUSTRY_ZX, units))


def _with_request(j, op_id, mm):
    j.operation(op_id).params["approach"] = {"feed_approach_mm": mm}


COARSE_U = 0.03          # mm: the pre-N6 default section's band (0.05 mm columns)


def _coarse_sections(monkeypatch):
    """N6 made the default section's bound 0.8 um, so a band-only failure no
    longer arises from it; the local re-measure is kept for any coarser
    material model. Model one: the default-grid section reports the old
    coarse band, the fine local section its own (true) bound."""
    real = entry.uncertainty
    monkeypatch.setattr(entry, "uncertainty",
                        lambda sec: real(sec) if sec.dz <= entry.REFINE_DZ + 1e-12 else COARSE_U)
    return real


def test_default_section_bound_is_within_the_accuracy_contract():
    from convlathe.material.section import Section
    j = io.load("examples/sleeve-tube.json")
    assert entry.uncertainty(Section.from_setup(j)) <= 0.001
    plan = plan_job(j)
    _, posted = _posted(j, plan)
    for e in posted:
        if e.measured is not None and e.available is not None:
            assert 0.0 <= e.measured - e.available <= 0.001 + 1e-9


def test_band_only_failure_is_remeasured_locally(monkeypatch):
    j = io.load("examples/sleeve-tube.json")
    plan = plan_job(j)
    _, posted = _posted(j, plan)
    e = next(e for e in posted if e.contact_state == "material" and j.operation(e.op_id).type == "rough_turn")
    _coarse_sections(monkeypatch)
    u = COARSE_U                                      # coarse band of the (modelled) coarse section
    coarse_available = e.measured - u
    # ask for more than the coarse bound proves but less than the contact distance
    _with_request(j, e.op_id, coarse_available + 0.5 * u)
    fs, again = _posted(j, plan)
    e2 = next(x for x in again if x.move_id == e.move_id)
    assert e2.refined is not None and e2.refined["dz"] == entry.REFINE_DZ
    assert e2.refined["uncertainty"] < 0.25 * u
    assert abs(e2.refined["measured"] - e.measured) <= u    # same contact, tighter bound
    assert e2.status == "ok" and e2.as_dict()["verified"]
    assert not [f for f in fs if f.op_id == e.op_id and f.code == "POSTED_ENTRY_SHORT"
                and e.move_id in f.move_ids]


def test_real_shortfall_stays_refused_after_refinement():
    j = io.load("examples/sleeve-tube.json")
    plan = plan_job(j)
    _, posted = _posted(j, plan)
    e = next(e for e in posted if e.contact_state == "material" and j.operation(e.op_id).type == "rough_turn")
    _with_request(j, e.op_id, e.measured + 0.05)
    fs, again = _posted(j, plan)
    e2 = next(x for x in again if x.move_id == e.move_id)
    assert e2.status == "short" and e2.refined is not None
    f = next(f for f in fs if f.code == "POSTED_ENTRY_SHORT" and f.op_id == e.op_id)
    assert "refined" in f.inputs


# ---- R3-Q4 · controller compensation is never labelled verified -------------

def test_comp_unverified_names_operation_and_entry(monkeypatch):
    from convlathe import replay as replay_mod
    j = io.load("examples/sleeve-tube.json")
    fin = next(o for o in j.operations if o.type == "finish")
    fin.params["comp"] = "control"
    plan = plan_job(j)
    real = replay_mod.replay

    def blind(text, profile, tools):
        rr = real(text, profile, tools)
        for m in rr.moves:
            if m.comp != "off":
                m.nose_end = None        # the controller places the nose: not reconstructable
        return rr
    monkeypatch.setattr(replay_mod, "replay", blind)
    fs, posted = _posted(j, plan)
    cu = [f for f in fs if f.code == "ENTRY_COMP_UNVERIFIED"]
    assert len(cu) == 1 and cu[0].op_id == fin.id
    msg = cu[0].message
    assert (fin.name or fin.type) in msg and "not verified" in msg and "Computer compensation" in msg
    assert cu[0].inputs["entries"] and cu[0].move_ids[0] in msg
    assert cu[0].actions[0] == "Use Computer compensation"
    mine = [e for e in posted if e.op_id == fin.id]
    assert mine and all(e.status == "comp_unverified" and not e.as_dict()["verified"] for e in mine)
    assert not [f for f in fs if f.op_id == fin.id and f.code.startswith("POSTED_ENTRY")]
