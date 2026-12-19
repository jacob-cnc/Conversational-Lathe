"""M10 readiness and M12 spindle messages (controller side)."""

from convlathe.controller import check_readiness, diagnose, precheck, sync_segments
from convlathe.controller.spindle import Snapshot
from convlathe.profiles import INDUSTRY_ZX

PROG = """%
(header lists T1 T3; T3 is never used)
; CAM_TOOL_V1 T3 UNIT=in INSERT=CNMG NR=0.008 Q=3
G20 G18 G7 G90 G95
T1 M6 G43
M3 S500
G0 X1.0 Z0.1
o100 if [#1 GT 0]
T5 M6
o100 endif
T2 M6 G43
G0 X0.9 Z0.2
G33 Z-1.0 K0.0625
G0 X1.0
G76 P0.0625 Z-1.0 I-0.01 J0.005 K0.04
M2
%"""


class E:                       # tool-table entry stand-in (tools.tooltable.ToolEntry has .words)
    def __init__(self, x=0.0, z=0.0):
        self.words = {"X": x, "Z": z}


def test_readiness_uses_executable_calls_only():
    r = check_readiness(PROG, {1: E(), 2: E(0.1, -0.2)})
    assert r.ok and r.required == [1, 2]            # T3 header/comment and conditional T5 ignored
    assert any(f.code == "TOOL_CALL_CONDITIONAL" for f in r.findings)
    assert any(f.code == "OFFSET_ZERO" and f.severity.value == "info" for f in r.findings)
    missing = check_readiness(PROG, {1: E()})
    assert not missing.ok and [f.code for f in missing.blocking()] == ["TOOL_NOT_IN_TABLE"]
    unset = check_readiness(PROG, {1: E(), 2: E()}, {2: "unset", 1: "measured"})
    assert [f.code for f in unset.blocking()] == ["OFFSET_UNDEFINED"]


def test_restart_requires_expected_tool():
    r = check_readiness(PROG, {1: E(), 2: E()}, start_line=12, loaded_tool=1)
    assert r.expected_loaded == 2 and r.required == [2]
    assert [f.code for f in r.blocking()] == ["RESTART_TOOL_MISMATCH"]
    assert check_readiness(PROG, {1: E(), 2: E()}, start_line=12, loaded_tool=2).ok


def test_spindle_precheck_and_diagnosis():
    segs = sync_segments(PROG, INDUSTRY_ZX)
    assert [s.kind for s in segs] == ["G33", "G76"]
    assert abs(segs[0].lead - 0.0625 * 25.4) < 1e-6 and abs(segs[1].lead - 0.0625 * 25.4) < 1e-6
    assert not precheck(PROG, INDUSTRY_ZX, 300)
    hi = precheck(PROG, INDUSTRY_ZX, 900)
    assert hi and all(f.code == "SYNC_EXCESS_DEMAND" and f.inputs["axis"] == "z" for f in hi)
    assert "manually" in hi[0].message
    # M12-Q1: review warns only; the segment about to run is the one refused
    assert all(f.severity.value == "warning" for f in hi)
    at = precheck(PROG, INDUSTRY_ZX, 900, at_line=segs[1].line)
    assert [f.severity.value for f in at] == ["warning", "refuse"]
    assert precheck(PROG, INDUSTRY_ZX, None)[0].code == "SYNC_NO_SPEED"
    line = segs[0].line
    d = diagnose(Snapshot(rpm=900, line=line, f_errored={1: True}), segs, INDUSTRY_ZX)
    assert d.cause == "excess_demand" and d.axis == "z"
    d = diagnose(Snapshot(rpm=200, line=line, native_error="joint 1 following error"), segs, INDUSTRY_ZX)
    assert d.cause == "tracking_loss" and d.axis == "z" and d.native == "joint 1 following error"
    d = diagnose(Snapshot(rpm=200, line=line, index_enable=True, index_wait_s=3), segs, INDUSTRY_ZX)
    assert d.cause == "missing_index"
    d = diagnose(Snapshot(rpm=0, line=line, index_enable=True, index_wait_s=3), segs, INDUSTRY_ZX)
    assert d.cause == "spindle_stopped"


def test_m10_offset_status_from_ice_metadata():
    from convlathe.controller.readiness import check_readiness
    from convlathe.tools import tooltable as tt
    table = tt.parse("T1 P1 X0 Z0 D0.032 Q2 ;ice=2|offset=unset|type=turning_rh\n"
                     "T2 P2 X0 Z0 D0.032 Q2 ;ice=2|type=turning_rh\n"
                     "T3 P3 X0.1 Z0.2 D0.032 Q2 ;plain comment\n")
    e1 = table.get(1)
    assert tt.offset_status(e1) == "unset" and tt.offset_status(table.get(2)) == "unknown"
    prog = "T1 M6\nG0 X1\nT2 M6\nT3 M6\nM30\n"
    r = check_readiness(prog, table.by_number())
    assert [f.code for f in r.blocking()] == ["OFFSET_UNDEFINED"]          # only the unset one
    assert not tt.mark_offset(e1, ["X"]) and tt.offset_status(e1) == "unset"   # Z still missing
    assert tt.mark_offset(e1, ["X", "Z"]) and tt.offset_status(e1) == "measured"   # zero is valid
    assert check_readiness(prog, tt.parse(table.text()).by_number()).ok        # survives a round trip
    tt.reset_offset(e1)
    assert tt.offset_status(e1) == "unset"
