"""Trace-capture kit plumbing, with a stand-in for rs274 (no LinuxCNC here).

The stand-in prints the sai canon format from this repo's own models, so
these tests prove parsing, mapping, comparison and record writing, not
native behaviour.
"""

from pathlib import Path

import pytest

from convlathe import qualification as Q
from convlathe.profiles import get_profile
from convlathe.qualify import canon, kit
from convlathe.qualify.fixtures import MUTATIONS, all_fixtures

FAKE = str(Path(__file__).with_name("fake_rs274.py"))

SAI = """\
    1 N..... USE_LENGTH_UNITS(CANON_UNITS_INCHES)
    2 N12    STRAIGHT_TRAVERSE(0.5000, 0.0000, 0.1000, 0.0000, 0.0000, 0.0000)
    3 N13    START_SPEED_FEED_SYNC(0.125000,0)
    4 N13    STRAIGHT_FEED(0.4500, 0.0000, -1.0000, 0.0000, 0.0000, 0.0000)
    5 N13    STOP_SPEED_FEED_SYNCH()
    6 N123456STRAIGHT_FEED(0.4500, 0.0000, -1.2000, 0.0000, 0.0000, 0.0000)
"""


def test_parse_sai_canon_lines():
    ms = canon.motions(SAI)
    assert [(m.line, m.kind) for m in ms] == [(12, "rapid"), (13, "thread"), (123456, "feed")]
    assert ms[1].x == pytest.approx(0.45 * 25.4) and ms[1].z == pytest.approx(-25.4)


def test_number_lines_keeps_program():
    text = "%\n; head\nG21 G7\n\nG0 X1 Z2\n%"
    out = canon.number_lines(text)
    assert out.split("\n") == ["%", "N2 ; head", "N3 G21 G7", "", "N5 G0 X1 Z2", "%"]


def test_fixture_matrix_and_mutations():
    fx = all_fixtures()
    ids = [f.id for f in fx]
    assert len(ids) == len(set(ids))
    assert sum(f.capability == "g76" and not f.negative for f in fx) == 64
    for cap in ("g76", "g81", "g83", "g73"):
        assert any(f.capability == cap and f.negative for f in fx)
    line = "G76 P3.175 Z-25.4 I-2 J1.041066 K3.895312 R2 Q29.5 H1 E0 L0 ; native cycle"
    assert " I2 " in MUTATIONS["g76_flip_i"](line)
    assert " Q0 " in MUTATIONS["g76_q0"](line)


@pytest.fixture(scope="module")
def drill_run(tmp_path_factory):
    run = tmp_path_factory.mktemp("run")
    kit.prepare(run, ["g81", "g83"])
    kit.capture(run, FAKE, no_ini=True)
    return run, kit.evaluate(run, reviewer="test")


def test_run_writes_verified_records(drill_run):
    run, rep = drill_run
    assert rep["summary"]["g81"]["verified"] and rep["summary"]["g83"]["verified"]
    recs = Q.load_records(run / "evidence")
    assert {r["capability"] for r in recs} == {"g81", "g83"}
    rec = next(r for r in recs if r["capability"] == "g83")
    assert rec["level"] == "verified" and rec["machine_evidence"] is False
    combos = rec["scope"]["combinations"]                    # TC-4: exact combinations only
    assert {c["units"] for c in combos} == {"mm", "in"}
    assert all(set(c) == {"units", "diameter_mode", "peck"} for c in combos)
    for key in ("controller_build", "fixtures", "expected_vs_observed", "traces", "limitations", "date"):
        assert rec[key]
    prof = Q.with_evidence(get_profile("industry-zx"), recs)
    assert prof.level("g83") == "verified" and not prof.qualified("g83")
    assert get_profile("industry-zx").level("g83") == "available"     # factory profile untouched


def test_changed_trace_fails_and_drops_record(drill_run):
    run, _ = drill_run
    p = run / "traces" / "g83-mm-uneven-g7.canon"
    keep = p.read_text()
    # shift the third feed by 0.05 mm
    lines = keep.splitlines()
    idx = [i for i, ln in enumerate(lines) if "STRAIGHT_FEED" in ln][2]
    parts = lines[idx].split(", ")
    parts[2] = f"{float(parts[2]) - 0.05:.4f}"
    lines[idx] = ", ".join(parts)
    p.write_text("\n".join(lines) + "\n")
    try:
        rep = kit.evaluate(run)
        assert not rep["summary"]["g83"]["verified"]
        assert not (run / "evidence" / "g83.json").exists()
        bad = next(f for f in rep["fixtures"] if f["id"] == "g83-mm-uneven-g7")
        assert bad["result"] == "fail"
        assert "g83-mm-uneven-g7" in (run / "report.md").read_text()
    finally:
        p.write_text(keep)


def test_g76_old_model_is_caught(tmp_path, monkeypatch):
    # the pre-2f1eb46 expansion (every pass to final Z) must fail at Q29.5
    run = tmp_path / "g76"
    kit.prepare(run, ids=["g76-mm-od-q29p5-s1-p3p175-g7", "g76-mm-od-q0p0-s1-p3p175-g7",
                          "g76-mm-od-q29p5-s1-p3p175-g7--g76_flip_i"])
    monkeypatch.setenv("FAKE_RS274_BUG", "g76_full_z")
    kit.capture(run, FAKE, no_ini=True)
    rep = kit.evaluate(run)
    res = {f["id"]: f["result"] for f in rep["fixtures"]}
    assert res["g76-mm-od-q29p5-s1-p3p175-g7"] == "fail"
    assert res["g76-mm-od-q0p0-s1-p3p175-g7"] == "pass"
    assert not rep["summary"]["g76"]["verified"]
