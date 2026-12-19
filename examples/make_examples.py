"""Regenerate the example jobs (P2 cases). Run: python -m examples.make_examples"""

from pathlib import Path

from convlathe.api import ensure_tool, new_job, quick_journal
from convlathe.model import io
from convlathe.model.document import Feature, Operation, new_id

HERE = Path(__file__).parent


def journal():
    j = new_job("mm", "Journal Ø28 (trial 1)")
    quick_journal(j, 28.0, 0.0, -22.0, stock_d=32.0, finish_tool=2)
    return j


def sleeve(solid: bool):
    j = new_job("mm", f"Sleeve from {'solid' if solid else 'tube'}")
    j.setup.blank = {"d_outer": 40.0, "d_inner": 0.0 if solid else 18.0, "z_front": 1.0, "z_back": -60.0}
    od = Feature(new_id("feat"), "profile", "OD", "od", params={"vertices": [
        {"z": 0.0, "d": 30.0, "corner": None},
        {"z": 0.0, "d": 36.0, "corner": {"type": "chamfer", "size": 0.5}},
        {"z": -30.0, "d": 36.0, "corner": {"type": "fillet", "radius": 1.0}},
        {"z": -30.0, "d": 40.0}]})
    bore = Feature(new_id("feat"), "span", "Bore Ø22", "id", params={"d": 22.0, "z_front": 0.0, "z_back": -32.0})
    j.features += [od, bore]
    t1 = ensure_tool(j, 1, "turn_od", nose_radius=0.8, description="CNMG rougher", insert="CNMG")
    t2 = ensure_tool(j, 2, "turn_od", nose_radius=0.4, description="DCMT finisher", insert="DCMT")
    t3 = ensure_tool(j, 3, "bore", nose_radius=0.4, description="Boring bar", insert="CCMT", min_bore=16.0, reach=40.0)
    ops = [Operation(new_id("op"), "face", "Face", tool_id=t1.id,
                     params={"z": 0.0, "d_outer": 42.0, "d_inner": 0.0 if solid else 16.0, "doc": 0.5, "feed": 0.15, "rpm": 800})]
    if solid:
        t4 = ensure_tool(j, 4, "drill", nose_radius=0.0, description="Ø16 drill", diameter=16.0, point_angle=118.0)
        ops.append(Operation(new_id("op"), "drill", "Drill Ø16", tool_id=t4.id,
                             params={"diameter": 16.0, "z_start": 2.0, "depth": 40.0, "peck": 6.0,
                                     "retract": "full", "feed": 0.08, "rpm": 400, "native": False}))
    ops += [
        Operation(new_id("op"), "rough_turn", "Rough OD", tool_id=t1.id, feature_ids=[od.id],
                  params={"side": "od", "direction": "z", "doc": 1.5, "leave_radial": 0.2, "leave_axial": 0.1,
                          "depth_mode": "equal", "feed": 0.25, "rpm": 800}),
        Operation(new_id("op"), "finish", "Finish OD", tool_id=t2.id, feature_ids=[od.id],
                  params={"side": "od", "passes": 1, "feed": 0.08, "rpm": 1200, "comp": "computer"}),
        Operation(new_id("op"), "rough_turn", "Rough bore", tool_id=t3.id, feature_ids=[bore.id],
                  params={"side": "id", "direction": "z", "doc": 1.0, "leave_radial": 0.15, "leave_axial": 0.1,
                          "feed": 0.15, "rpm": 700}),
        Operation(new_id("op"), "finish", "Finish bore", tool_id=t3.id, feature_ids=[bore.id],
                  params={"side": "id", "passes": 1, "feed": 0.06, "rpm": 900, "comp": "computer"}),
    ]
    t5 = ensure_tool(j, 5, "part", nose_radius=0.1, description="3 mm parting blade", width=3.0)
    ops.append(Operation(new_id("op"), "part", "Part off", tool_id=t5.id,
                         params={"z": -30.0, "datum": "finished_face", "d_stop": 0.0, "feed": 0.05, "rpm": 400,
                                 "separation_pause": True}))
    j.operations += ops
    return j


def npt_thread():
    j = new_job("in", "1/2 NPT external")
    j.setup.stock.append({"id": "s1", "kind": "od", "d": 0.840 * 25.4, "z_front": 0.0, "z_back": -1.0 * 25.4,
                          "d_min": 0.0})
    f = Feature(new_id("feat"), "thread", "1/2 NPT", "od",
                params={"designation": "1/2 NPT", "z_front": 0.0, "z_back": -0.75 * 25.4})
    j.features.append(f)
    t = ensure_tool(j, 6, "thread_od", nose_radius=0.05, description="60° threading", insert="16ER")
    j.operations.append(Operation(new_id("op"), "thread", "Thread 1/2 NPT", tool_id=t.id, feature_ids=[f.id],
                                  params={"rpm": 250, "spring_passes": 1}))
    return j


def two_start():
    j = new_job("in", "Two-start 0°/180°")
    f = Feature(new_id("feat"), "thread", "1-8 2-start", "od",
                params={"form": "60", "d_major": 25.4, "pitch": 25.4 / 8, "starts": 2,
                        "z_front": 0.0, "z_back": -25.4})
    j.features.append(f)
    t = ensure_tool(j, 6, "thread_od", nose_radius=0.05, description="60° threading")
    j.operations.append(Operation(new_id("op"), "thread", "Two-start thread", tool_id=t.id, feature_ids=[f.id],
                                  params={"rpm": 150, "approach": 0.5 * 25.4}))
    return j


def face_groove():
    """Shop trial 5 style: an annular face groove from a solid blank."""
    j = new_job("mm", "Face groove Ø30–Ø40 x 4")
    j.setup.blank = {"d_outer": 60.0, "d_inner": 0.0, "z_front": 0.0, "z_back": -50.0}
    f = Feature(new_id("feat"), "groove", "Face groove", "face",
                params={"z_face": 0.0, "depth": 4.0, "d_inner": 30.0, "d_outer": 40.0})
    j.features.append(f)
    t = ensure_tool(j, 7, "groove_face", nose_radius=0.2, width=3.0, description="3 mm face groover",
                    extra={"first_cut_d": [34.0, 50.0]})
    j.operations.append(Operation(new_id("op"), "groove", "Face groove", tool_id=t.id, feature_ids=[f.id],
                                  params={"feed": 0.03, "rpm": 400, "peck": 1.0}))
    return j


def bead_recess():
    """Profile with a shoulder, an R5 recess, a neck and a step (T03 style)."""
    j = new_job("mm", "Profile with R5 recess")
    j.setup.blank = {"d_outer": 44.0, "d_inner": 0.0, "z_front": 0.0, "z_back": -80.0}
    v = [{"z": 0, "d": 0}, {"z": 0, "d": 30, "corner": {"type": "chamfer", "size": 1.0}},
         {"z": -10, "d": 30}, {"z": -10, "d": 40},
         {"z": -20, "d": 40, "arc": {"radius": 5, "ccw": False}}, {"z": -30, "d": 40}, {"z": -34, "d": 40},
         {"z": -34, "d": 30}, {"z": -40, "d": 30, "corner": {"type": "fillet", "radius": 1.0}},
         {"z": -40, "d": 42}, {"z": -60, "d": 42}]
    f = Feature(new_id("feat"), "profile", "Profile", "od", params={"vertices": v})
    j.features.append(f)
    t1 = ensure_tool(j, 1, "turn_od", nose_radius=0.8, description="CNMG rougher", insert="CNMG")
    t2 = ensure_tool(j, 2, "turn_od", nose_radius=0.4, description="VNMG finisher", insert="VNMG",
                     front_angle=93.0, back_angle=128.0)  # J = I + 35 deg included (VNMG)
    j.operations += [
        Operation(new_id("op"), "rough_turn", "Rough profile", tool_id=t1.id, feature_ids=[f.id],
                  params={"side": "od", "doc": 1.5, "leave_radial": 0.2, "leave_axial": 0.1,
                          "feed": 0.2, "rpm": 800}),
        Operation(new_id("op"), "finish", "Finish profile", tool_id=t2.id, feature_ids=[f.id],
                  params={"side": "od", "feed": 0.08, "rpm": 1200, "comp": "control"}),
    ]
    return j


def bead_contour():
    j = bead_recess()
    j.name = "Profile with R5 recess, contour-parallel roughing"
    j.operations[0].type = "rough_contour"
    j.operations[0].name = "Rough contour"
    j.operations[0].params = {"doc": 1.5, "leave": 0.2, "feed": 0.2, "rpm": 800}
    return j


def _shaft_feature():
    """The stepped shaft of UX review 5.2 §3 B (vertices A-D)."""
    return Feature(new_id("feat"), "profile", "Stepped shaft", "od", params={"vertices": [
        {"z": 0.0, "d": 24.0},
        {"z": -20.0, "d": 24.0, "corner": {"type": "fillet", "radius": 0.8}},
        {"z": -20.0, "d": 36.0, "corner": {"type": "chamfer", "size": 0.5}},
        {"z": -45.0, "d": 36.0}]})


def profile_od():
    """OD Profile, default face order: rough face -> rough profile (T1) ->
    finish face continuously into the profile (T2), two equal finish cuts."""
    from convlathe.api import add_profile
    j = new_job("mm", "OD Profile · stepped shaft, integrated face")
    j.setup.blank = {"d_outer": 40.0, "d_inner": 0.0, "z_front": 2.0, "z_back": -60.0}
    f = _shaft_feature()
    j.features.append(f)
    ensure_tool(j, 1, "turn_od", nose_radius=0.8, description="CNMG rougher", insert="CNMG")
    ensure_tool(j, 2, "turn_od", nose_radius=0.4, description="DCMT finisher", insert="DCMT")
    add_profile(j, f.id, "od", 1, 2, name="OD Profile · shaft", leave_radial=0.2, leave_axial=0.1,
                face={"enabled": True, "doc": 0.5},
                rough={"doc": 1.5, "feed": 0.25, "rpm": 800},
                finish={"passes": 2, "feed": 0.08, "rpm": 1200, "comp": "computer"})
    return j


def profile_ranges():
    """UX review 5.2 §3 B four-vertex example as two ranges of one profile:
    OD Profile 1 = V1 -> V2 (front journal A-B, with the front face), then
    Continue profile = V2 -> V4 (shoulder B-C and rear journal C-D). The R0.8
    break at B belongs to the following range (Q8): the first range finishes
    to the journal tangent at Z-19.2, the second starts there (rev 5 R7)."""
    from convlathe.api import add_profile
    from convlathe.model import extent as mx
    j = new_job("mm", "OD Profile ranges · A-B then B-D")
    j.setup.blank = {"d_outer": 40.0, "d_inner": 0.0, "z_front": 2.0, "z_back": -60.0}
    f = _shaft_feature()
    j.features.append(f)
    ensure_tool(j, 1, "turn_od", nose_radius=0.8, description="CNMG rougher", insert="CNMG")
    ensure_tool(j, 2, "turn_od", nose_radius=0.4, description="DCMT finisher", insert="DCMT")
    op = add_profile(j, f.id, "od", 1, 2, name="OD Profile · front journal", leave_radial=0.2,
                     leave_axial=0.1, face={"enabled": True, "doc": 0.5},
                     rough={"doc": 1.5, "feed": 0.25, "rpm": 800},
                     finish={"passes": 1, "feed": 0.08, "rpm": 1200, "comp": "computer"})
    mx.set_extent(j, op.id, 0, 1)
    nxt = mx.continue_profile(j, op.id)
    nxt.name = "OD Profile · shoulder and rear journal"
    return j


def profile_od_early_face():
    """Finish face before profile roughing: T1 -> T2 -> T1 -> T2."""
    j = profile_od()
    j.name = "OD Profile · early face finish (T1, T2, T1, T2)"
    j.operations[0].params["face"]["finish_first"] = True
    j.operations[0].params["finish"]["passes"] = 1
    return j


def profile_id():
    """ID Profile on a tube: Ø20 bore to Ø22, integrated face outward from
    the bore, same T for rough and finish (independent feed and rpm)."""
    from convlathe.api import add_profile
    j = new_job("mm", "ID Profile · Ø20 bore to Ø22, same tool")
    j.setup.blank = {"d_outer": 40.0, "d_inner": 20.0, "z_front": 1.0, "z_back": -40.0}
    f = Feature(new_id("feat"), "span", "Bore Ø22", "id", params={"d": 22.0, "z_front": 0.0, "z_back": -20.0})
    j.features.append(f)
    ensure_tool(j, 3, "bore", nose_radius=0.4, description="Boring bar", insert="CCMT", min_bore=16.0,
                reach=40.0)
    add_profile(j, f.id, "id", 3, 3, name="ID Profile · bore", leave_radial=0.15, leave_axial=0.1,
                face={"enabled": True, "doc": 0.5, "d_outer": 40.0},
                rough={"doc": 0.5, "feed": 0.15, "rpm": 700},
                finish={"passes": 2, "feed": 0.06, "rpm": 900, "comp": "computer"})
    return j


# ---- rev 5 R8: Help examples (each also appears in Templates) ------------------

def _bar(name: str, d: float = 44.0, length: float = 60.0):
    j = new_job("mm", name)
    j.setup.blank = {"d_outer": d, "d_inner": 0.0, "z_front": 0.5, "z_back": -length}
    return j


def groove_od():
    """8 mm OD groove with a 3 mm lateral blade, staggered plunges."""
    j = _bar("OD groove · 8 mm wide, staggered")
    g = Feature(new_id("feat"), "groove", "Groove 8 mm", "od",
                params={"z_ref": -10.0, "ref_edge": "front", "width": 8.0, "d_floor": 24.0, "d_top": 44.0})
    j.features.append(g)
    t = ensure_tool(j, 2, "groove_od", nose_radius=0.2, width=3.0, lateral=True, description="3 mm grooving blade")
    j.operations.append(Operation(new_id("op"), "groove", "OD groove", tool_id=t.id, feature_ids=[g.id],
                                  params={"strategy": "staggered", "leave_wall": 0.1, "leave_floor": 0.1,
                                          "finish": True, "feed": 0.05, "rpm": 500},
                                  extra={"preset": "groove_od"}))
    return j


def groove_trapezoid():
    """15° trapezoid profile groove, filleted floor corners, lateral finish."""
    j = _bar("Profile groove · 15° trapezoid")
    g = Feature(new_id("feat"), "groove", "Trapezoid 12 mm", "od",
                params={"z_ref": -10.0, "ref_edge": "front", "width": 12.0, "d_floor": 30.0, "wall_angle": 15.0,
                        "floor_corner": {"type": "fillet", "radius": 1.0}})
    j.features.append(g)
    t = ensure_tool(j, 2, "groove_od", nose_radius=0.2, width=3.0, lateral=True, description="3 mm grooving blade")
    j.operations.append(Operation(new_id("op"), "groove", "Profile groove", tool_id=t.id, feature_ids=[g.id],
                                  params={"strategy": "plunge", "finish": True, "feed": 0.05, "rpm": 500},
                                  extra={"preset": "groove_profile"}))
    return j


def drilling():
    """Centre drill, then Ø10 peck drill (full retract) and chip-break, from a solid bar."""
    j = _bar("Drilling · centre, peck and chip-break", 40.0)
    c = ensure_tool(j, 6, "drill", nose_radius=0.0, description="Ø6 centre drill", diameter=6.0, point_angle=90.0)
    d = ensure_tool(j, 4, "drill", nose_radius=0.0, description="Ø10 drill", diameter=10.0, point_angle=118.0)
    j.operations += [
        Operation(new_id("op"), "drill", "Centre drill", tool_id=c.id,
                  params={"diameter": 6.0, "z_start": 2.0, "depth": 3.0, "feed": 0.05, "rpm": 1000, "native": False},
                  extra={"preset": "drill_center"}),
        Operation(new_id("op"), "drill", "Peck drill Ø10 (full retract)", tool_id=d.id,
                  params={"diameter": 10.0, "z_start": 2.0, "depth": 30.0, "peck": 6.0, "retract": "full",
                          "feed": 0.08, "rpm": 600, "native": False}, extra={"preset": "drill_peck"}),
        Operation(new_id("op"), "drill", "Chip-break deepen to 35", tool_id=d.id, enabled=False,
                  params={"diameter": 10.0, "z_start": 2.0, "depth": 35.0, "peck": 3.0, "retract": "chip_break",
                          "feed": 0.08, "rpm": 600, "native": False}, extra={"preset": "drill_chip_break"}),
    ]
    return j


def part_off():
    """Part off at the finished face Z-30; a disabled copy leaves a Ø3 web."""
    j = _bar("Part off · finished face Z-30", 40.0)
    t = ensure_tool(j, 5, "part", nose_radius=0.1, description="3 mm parting blade", width=3.0)
    j.operations += [
        Operation(new_id("op"), "part", "Part off", tool_id=t.id,
                  params={"z": -30.0, "datum": "finished_face", "d_stop": 0.0, "feed": 0.05, "rpm": 400,
                          "separation_pause": True}, extra={"preset": "part"}),
        Operation(new_id("op"), "part", "Part to a Ø3 web", tool_id=t.id, enabled=False,
                  params={"z": -30.0, "datum": "finished_face", "d_stop": 3.0, "feed": 0.05, "rpm": 400},
                  extra={"preset": "part"}),
    ]
    return j


def quick_moves():
    """Quick Moves from Z+5 Ø38: one feed to Z-10 with T1 (Codex feed-first case)."""
    j = new_job("mm", "Quick Moves · feed first")
    j.setup.start_pose = {"z": 5.0, "d": 38.0}
    t = ensure_tool(j, 1, "turn_od", nose_radius=0.8, orientation=2, insert="CNMG", description="CNMG rougher")
    j.operations.append(Operation(new_id("op"), "quick_moves", "Quick moves", tool_id=t.id,
                                  params={"rpm": 300, "feed": 0.15, "from": {"z": 5.0, "d": 38.0},
                                          "moves": [{"kind": "feed", "z": -10.0, "d": 38.0},
                                                    {"kind": "rapid", "z": 5.0, "d": 42.0}]},
                                  extra={"preset": "quick_moves"}))
    return j


def events_custom():
    """Journal with an inspection stop, a message, a dwell and a short custom block."""
    j = journal()
    j.name = "Events · inspection stop and custom G-code"
    ops = [
        Operation(new_id("op"), "event", "Inspection stop", params={"event": {"type": "inspection",
                                                                              "text": "Measure Ø28 before finishing"}},
                  extra={"preset": "event_inspection"}),
        Operation(new_id("op"), "event", "Operator message", params={"event": {"type": "message",
                                                                               "text": "Finishing pass next"}},
                  extra={"preset": "event_message"}),
        Operation(new_id("op"), "event", "Dwell", params={"event": {"type": "dwell", "seconds": 1.0}},
                  extra={"preset": "event_dwell"}),
        Operation(new_id("op"), "event", "Custom G-code", params={"event": {"type": "custom", "units": "mm",
                                                                            "text": "G4 P0.5"}},
                  extra={"preset": "event_custom"}),
    ]
    j.operations[1:1] = ops            # between rough and finish
    return j


# ---- rev 5 N4 (R8-Q1): internal groove, ID thread, custom thread ------------------

def _tube(name: str, d_outer: float, d_inner: float, length: float = 50.0):
    j = new_job("mm", name)
    j.setup.blank = {"d_outer": d_outer, "d_inner": d_inner, "z_front": 0.0, "z_back": -length}
    return j


def groove_id():
    """6 mm internal groove to Ø30 in a Ø24 bore, 2.5 mm internal blade."""
    j = _tube("ID groove · 6 mm wide in a Ø24 bore", 44.0, 24.0)
    g = Feature(new_id("feat"), "groove", "ID groove 6 mm", "id",
                params={"z_ref": -12.0, "ref_edge": "front", "width": 6.0, "d_floor": 30.0})
    j.features.append(g)
    t = ensure_tool(j, 7, "groove_id", nose_radius=0.1, width=2.5, lateral=True, min_bore=20.0, reach=30.0,
                    description="2.5 mm internal grooving bar")
    j.operations.append(Operation(new_id("op"), "groove", "ID groove", tool_id=t.id, feature_ids=[g.id],
                                  params={"strategy": "plunge", "leave_wall": 0.1, "leave_floor": 0.1,
                                          "finish": True, "feed": 0.04, "rpm": 400},
                                  extra={"preset": "groove_id"}))
    return j


def thread_id():
    """M30x2 internal thread in the Ø28 tap-drill bore, laydown internal insert."""
    j = _tube("ID thread · M30x2 internal", 44.0, 28.0, 40.0)
    f = Feature(new_id("feat"), "thread", "M30x2 internal", "id",
                params={"designation": "M30x2", "z_front": 0.0, "z_back": -20.0})
    j.features.append(f)
    t = ensure_tool(j, 8, "thread_id", nose_radius=0.05, description="Internal 60° threading bar",
                    insert="16IR AG60", min_bore=20.0, reach=30.0)
    j.operations.append(Operation(new_id("op"), "thread", "Thread M30x2 internal", tool_id=t.id,
                                  feature_ids=[f.id], params={"rpm": 300, "approach": 5.0},
                                  extra={"preset": "thread_id"}))
    return j


def thread_custom():
    """Custom 60° thread: M20x1.5 kept as a label, major Ø turned to 19.90 for a
    looser fit (Use custom thread)."""
    from convlathe.threads.resolve import basic_pd, use_custom_thread
    j = new_job("mm", "Custom thread · M20x1.5 at Ø19.90")
    j.setup.stock.append({"id": "s1", "kind": "od", "d": 19.90, "z_front": 0.0, "z_back": -24.0, "d_min": 0.0})
    params = {"designation": "M20x1.5", "z_front": 0.0, "z_back": -18.0}
    use_custom_thread(params)            # designation stays a label; standard values kept to restore
    # the turned major and its basic PD as the target (a custom thread
    # without a PD target resolves no root, so the part target would stay nominal)
    params.update(d_major=19.90, pd_target=basic_pd(19.90, params["pitch"], params["form"]))
    f = Feature(new_id("feat"), "thread", "M20x1.5 custom Ø19.90", "od", params=params)
    j.features.append(f)
    t = ensure_tool(j, 6, "thread_od", nose_radius=0.05, description="60° threading", insert="16ER AG60")
    j.operations.append(Operation(new_id("op"), "thread", "Custom thread", tool_id=t.id, feature_ids=[f.id],
                                  params={"rpm": 300, "approach": 5.0}, extra={"preset": "thread_od"}))
    return j


R8_EXAMPLES = [("groove-od", groove_od), ("groove-trapezoid", groove_trapezoid), ("drilling", drilling),
               ("part-off", part_off), ("quick-moves", quick_moves), ("events-custom", events_custom),
               ("groove-id", groove_id), ("thread-id", thread_id), ("thread-custom", thread_custom)]


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--r8"]:                # only the R8 help examples
        for name, fn in R8_EXAMPLES:
            io.save(fn(), HERE / f"{name}.json")
            print("wrote", name)
        raise SystemExit
    for name, job in [("journal-metric", journal()), ("sleeve-tube", sleeve(False)),
                      ("sleeve-solid", sleeve(True)), ("npt-half-inch", npt_thread()),
                      ("two-start", two_start()), ("face-groove", face_groove()), ("bead-recess", bead_recess()),
                      ("bead-contour", bead_contour()), ("profile-od", profile_od()),
                      ("profile-od-early-face", profile_od_early_face()), ("profile-id", profile_id()),
                      ("profile-ranges", profile_ranges())] \
            + [(n, fn()) for n, fn in R8_EXAMPLES]:
        io.save(job, HERE / f"{name}.json")
        print("wrote", name)
