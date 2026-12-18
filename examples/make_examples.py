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


if __name__ == "__main__":
    for name, job in [("journal-metric", journal()), ("sleeve-tube", sleeve(False)),
                      ("sleeve-solid", sleeve(True)), ("npt-half-inch", npt_thread()),
                      ("two-start", two_start()), ("face-groove", face_groove()), ("bead-recess", bead_recess()),
                      ("bead-contour", bead_contour()), ("profile-od", profile_od()),
                      ("profile-od-early-face", profile_od_early_face()), ("profile-id", profile_id())]:
        io.save(job, HERE / f"{name}.json")
        print("wrote", name)
