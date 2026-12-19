from convlathe.model.document import Job, ProjectTool, Operation
from convlathe.profiles import INDUSTRY_ZX
from convlathe.review import analyze, import_prompt, setup_sheet_html
from convlathe.tools import camtool, catalog, tooltable
from convlathe.units import Units

TBL = """T1 P1 X+0.000500 Z+0.000000 D0.031400 I95.0 J175.0 Q3 ;ice=2|xwear=0.000500000|zwear=0.000000000|type=boring_bar|insert=CCMT|blade=0.000|desc=
T2 P2 X+0.000000 Z+0.000000 D0.032000 I60.0 J120.0 Q2 ;ice=2|xwear=0.000000000|zwear=0.000000000|type=threading_external|insert=60%C2%B0 UN%2FMetric|blade=0.000|desc=
T99 P99 X+0.000000 Z+0.000000 D0.000000 I0.0 J0.0 Q9 ;plain comment
"""


def test_tooltable_round_trip_preserves_bytes_and_edits_one_line():
    tt = tooltable.parse(TBL)
    assert tt.text() == TBL
    assert tt.get(2).insert == "60\u00b0 UN/Metric"
    tt.get(1).set("D", 0.032)
    lines = tt.text().splitlines()
    assert lines[0].startswith("T1 P1 X+0.000500 Z+0.000000 D0.032000") and "xwear=0.000500000" in lines[0]
    assert lines[1:] == TBL.splitlines()[1:]
    pt = tooltable.to_project_tool(tt.get(1))
    assert pt.kind == "bore" and abs(pt.nose_radius - 0.016 * 25.4) < 1e-9
    assert "offset" not in str(pt.to_dict()).lower()


def test_cam_tool_checks_m09():
    nc = "\n".join([
        "; CAM_TOOL_V1 T1 UNIT=in INSERT=CNMG NR=0.008 Q=2",
        "; CAM_TOOL_V1 T2 UNIT=in INSERT=DCMT NR=0.016 Q=2",
        "(CAM_TOOL_V1 T3 UNIT=in INSERT=Custom NR=0.01 Q=9 PROFILE=custom)",
        "; CAM_TOOL_V1 T4 UNIT=in INSERT=VNMG NR=0.008 Q=2",
        "G20 T1 M6"])
    recs = camtool.parse_comments(nc).records
    live = tooltable.parse("\n".join([
        "T1 P1 D0.032 Q2 ;ice=2|insert=DCMT",
        "T2 P2 D0.064 Q2 ;ice=2|insert=CCMT",
        "T4 P4 D0.016 Q2 ;ice=2|insert=VNMG 331"])).by_number()
    res = {c.number: c for c in camtool.check_tools(recs, live, Units.INCH)}
    assert res[1].status == "mismatch" and res[2].status == "mismatch"
    assert res[3].status == "absent"
    assert res[4].status == "match"
    assert "T4" not in camtool.summary(list(res.values()))


def test_catalog_never_carries_offsets_and_never_overwrites():
    t1 = ProjectTool("a", 1, "turn_od", nose_radius=0.4, insert="CNMG")
    cat = catalog.export_catalog([t1], "industry-zx")
    assert "offset" not in catalog.dumps(cat) and "wear" not in catalog.dumps(cat)
    other = ProjectTool("b", 1, "turn_od", nose_radius=0.8, insert="DNMG")
    rep = catalog.import_catalog(cat, [other])
    assert rep.occupied == [1] and not rep.added
    assert catalog.import_catalog(cat, [t1]).identical == [1]
    cat["tools"].append({"number": 5, "kind": "bore", "x_offset": 0.1})
    assert catalog.import_catalog(cat, []).refused


def test_unit_analysis_m08():
    assert analyze("G20\nG0 X1 Z0\n").status == "inch"
    assert analyze("(G21 in a comment)\nG0 X1 Z0\n").status == "missing"
    a = analyze("G21\nG0 X1\nG20\n")
    assert a.status == "mixed"
    assert analyze("G0 X1\nG21\n").late
    p = import_prompt(analyze("G21\nG0 X1\n"), Units.INCH)
    assert p.action == "confirm_switch"
    assert import_prompt(analyze("G0 X1\n"), Units.INCH).action == "review_only"


def test_setup_sheet_html():
    job = Job(name="Pin", units=Units.INCH,
              tools=[ProjectTool("t1", 1, "turn_od", "CNMG 432", nose_radius=0.4, insert="CNMG")],
              operations=[Operation("o1", "rough_turn", "Rough", tool_id="t1", params={"rpm": 800, "feed": 0.2})])
    job.setup.blank = {"d_outer": 25.4, "d_inner": 0, "z_front": 1.0, "z_back": -50.0}
    h = setup_sheet_html(job, INDUSTRY_ZX)
    assert "T1" in h and "Rough" in h and "Manual spindle" in h and "planned" in h
    assert "wear" not in h.lower()


def test_explicit_q0_and_missing_q_survive_round_trip():
    """Jacob, PR 2 follow-up: never substitute Q2 for an explicit Q0."""
    import json
    from convlathe.tools import catalog, tooltable
    tt = tooltable.parse("T7 P7 D0.032 Q0 ;ice=2|type=turning_rh\n"
                         "T8 P8 D0.032 ;ice=2|type=turning_rh\n")
    t7, t8 = (tooltable.to_project_tool(tt.get(n)) for n in (7, 8))
    assert t7.orientation == 0 and t7.q() == 0 and t7.tip_dir() == (0.0, 0.0)
    assert t8.orientation is None and t8.q() == 2          # missing Q: suggestion only
    cat = json.loads(catalog.dumps(catalog.export_catalog([t7, t8], "industry-zx")))
    back = {t.number: t for t in catalog.import_catalog(cat, []).added}
    assert back[7].orientation == 0 and back[8].orientation is None
