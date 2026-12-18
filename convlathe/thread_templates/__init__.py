"""OD thread program templates (Jacob, 2026-12-18; rulings T1-T6).

``catalog()`` lists one entry per standard size; ``build(entry_id)`` returns
an ordinary, editable :class:`~convlathe.model.document.Job`: stock, an OD
profile (45° lead-in chamfer, thread crest at the middle of the major
tolerance, relief, shoulder at the nominal diameter), the relief groove, the
thread with a mid-zone ``pd_target`` (T5) and four operations with tools.

Data (``data/*.csv``), one row per size with its source and status:

* ``un-3a.csv``   UNC/UNF 3A, NBS Handbook H28 (1969) Table 2.21 = ASME B1.1. Verified.
* ``acme-3g.csv`` Acme 3G, H28 Part III Section XII = ASME B1.5. Verified.
* ``metric-4h.csv`` ISO metric 4h from the ISO 965-1 formulas. PROVISIONAL (T1).
* ``tr-7e.csv``   Trapezoidal 7e, vendored DIN 103 values. PROVISIONAL (T2).

Generation rules live in this module only (docs/build/thread-templates/README.md).
Every length is stored in mm (L1). Stdlib only.
"""

from __future__ import annotations

import csv
import math
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..model.document import Feature, Job, Operation, new_id
from ..threads.pd_target import tip_diameter
from ..threads import thread_data as td

IN = 25.4
_DATA = os.path.join(os.path.dirname(__file__), "data")
RELIEF_CLEARANCE_MM = 0.10        # T3 default diametral clearance below the root
METRIC_BAR_MM = [4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 25, 28, 30, 32]
FAMILIES = ["UNC", "UNF", "Metric Coarse", "Metric Fine", "Acme", "Metric Trapezoidal"]


@dataclass(frozen=True)
class Entry:
    id: str
    family: str
    designation: str             # "1/4-20 UNC", "M6x1", "1-5 ACME", "Tr16x4"
    thread_class: str
    units: str                   # "in" | "mm" (job display units)
    form: str                    # thread_data.FORMS key
    nominal: float               # mm
    pitch: float                 # mm
    major: tuple                 # (max, min) mm; min may be None
    pd: tuple                    # (max, min) mm
    minor_max: Optional[float]   # mm
    minor_min: Optional[float]   # mm
    source: str
    verified: bool
    note: str = ""
    extra: Dict[str, float] = field(default_factory=dict)

    @property
    def label(self) -> str:
        flag = "" if self.verified else "  (provisional)"
        return f"{self.designation} {self.thread_class}{flag}"

    @property
    def major_target(self) -> float:
        hi, lo = self.major
        return (hi + lo) / 2.0 if lo is not None else hi - 0.05

    @property
    def pd_target(self) -> float:
        return (self.pd[0] + self.pd[1]) / 2.0


def _rows(name: str) -> List[dict]:
    with open(os.path.join(_DATA, name), newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-")


_CAT: Optional[List[Entry]] = None


def catalog() -> List[Entry]:
    global _CAT
    if _CAT is not None:
        return _CAT
    out: List[Entry] = []
    for r in _rows("un-3a.csv"):
        f = lambda k: float(r[k]) * IN
        out.append(Entry(
            f"un/{_slug(r['designation'])}-3a", r["series"], r["designation"], "3A", "in", "60",
            f("nominal_in"), IN / int(r["tpi"]), (f("major_max"), f("major_min")),
            (f("pd_max"), f("pd_min")), f("unr_minor_max"), None,
            "NBS Handbook H28 (1969) Part I Table 2.21 = ASME B1.1", True,
            "minor max is the UNR reference value; 3A alone does not require UNR (T4)"))
    for r in _rows("acme-3g.csv"):
        f = lambda k: float(r[k]) * IN
        a = 0.020 if int(r["tpi"]) <= 10 else 0.010
        out.append(Entry(
            f"acme/{_slug(r['designation'])}-3g", "Acme", r["designation"], "3G", "in", "acme",
            f("nominal_in"), IN / int(r["tpi"]), (f("major_max"), f("major_min")),
            (f("pd_max"), f("pd_min")), f("minor_max"), f("minor_min"),
            "NBS Handbook H28 Part III Section XII (Tables XII.4, 5, 7, 9) = ASME B1.5", True,
            extra={"minor_allowance_mm": a * IN}))
    for r in _rows("metric-4h.csv"):
        f = lambda k: float(r[k])
        out.append(Entry(
            f"metric/{_slug(r['designation'])}-4h", r["series"], r["designation"], "4h", "mm", "60",
            f("d_mm"), f("p_mm"), (f("d_max"), f("d_min")), (f("d2_max"), f("d2_min")),
            f("d3_max"), None, "ISO 965-1 formulas (thread_data), to be checked against ISO 965-6:2025",
            False, r["status"]))
    for r in _rows("tr-7e.csv"):
        f = lambda k: float(r[k])
        p = f("p_mm")
        out.append(Entry(
            f"tr/{_slug(r['designation'])}-7e", "Metric Trapezoidal", r["designation"], "7e", "mm", "tr",
            f("d_mm"), p, (f("d_max"), None), (f("d2_max"), f("d2_min")), f("d3_max"), None,
            "DIN 103 values vendored in thread_data, to be checked against ISO 2903-2:2025 Table 5",
            False, r["status"], extra={"ac_mm": td._tr_ac(p)}))
    _CAT = out
    return out


def entry(entry_id: str) -> Entry:
    for e in catalog():
        if e.id == entry_id:
            return e
    raise KeyError(entry_id)


def by_family() -> Dict[str, List[Entry]]:
    out: Dict[str, List[Entry]] = {f: [] for f in FAMILIES}
    for e in catalog():
        out[e.family].append(e)
    return out


# ---------------------------------------------------------------------------
# Generation rules
# ---------------------------------------------------------------------------

def _ceil(v: float, step: float) -> float:
    return math.ceil(v / step - 1e-9) * step


def _thread_insert(e: Entry) -> dict:
    """Default threading insert (T4): pitch-compatible partial profile for 60°,
    form-specific full profile for Acme and Tr. Tip sizes of partial-profile
    inserts are typical values: set them from the insert's data sheet."""
    p = e.pitch
    if e.form == "60":
        if p < 0.5 - 1e-9:
            return dict(insert="16ER 0.35ISO", description="Full profile ISO 0.35 threading",
                        tip_radius=0.125 * p, partial=False)
        if p <= 1.6:
            return dict(insert="16ER A60", description="Partial profile 60° (48-16 TPI / 0.5-1.5 mm)",
                        tip_radius=0.05, partial=True)
        return dict(insert="16ER G60", description="Partial profile 60° (14-8 TPI / 1.75-3 mm)",
                    tip_radius=0.15, partial=True)
    if e.form == "acme":
        tpi = round(IN / p)
        size = "16ER" if tpi >= 8 else "22ER"
        # B1.5 Table XII.1: flat at root of external thread = .3707p - .259 x (minor allowance)
        flat = 0.3707 * p - 0.259 * e.extra["minor_allowance_mm"]
        return dict(insert=f"{size} {tpi}ACME", description=f"Full profile Acme {tpi} TPI",
                    tip_flat=flat, partial=False)
    size = "16ER" if p <= 3.0 + 1e-9 else "22ER"
    # ISO 2901 basic profile: flat at the root of the external thread = .366P - .536 ac
    flat = 0.366 * p - 0.536 * e.extra["ac_mm"]
    return dict(insert=f"{size} {p:g}TR", description=f"Full profile trapezoidal {p:g} mm",
                tip_flat=flat, partial=False)


def _blade_width(e: Entry) -> float:
    if e.units == "in":
        return 0.062 * IN if e.pitch <= 0.04 * IN else (0.094 * IN if e.pitch <= 0.08 * IN else 0.125 * IN)
    return 1.5 if e.pitch <= 1.0 else (2.0 if e.pitch <= 2.0 else 3.0)


def _rpm(d_mm: float, v_m_min: float, lo: int, hi: int) -> int:
    return int(max(lo, min(hi, round(v_m_min * 1000.0 / (math.pi * d_mm) / 10.0) * 10)))


def geometry(e: Entry) -> dict:
    """Every derived dimension of the template (mm), for review and tests."""
    ins = _thread_insert(e)
    root = tip_diameter(e.pd_target, e.pitch, e.form, ins.get("tip_radius", 0.0), ins.get("tip_flat"))
    step = IN / 16.0 if e.units == "in" else 1.0
    length = _ceil(1.5 * e.nominal, step)
    blade = _blade_width(e)
    fine = 0.001 * IN if e.units == "in" else 0.1
    relief_w = _ceil(max(3.0 * e.pitch, blade), fine)
    shoulder = _ceil(max(0.5 * e.nominal, 3.0), step)
    if e.units == "in":
        stock = _ceil(e.nominal + 0.06 * IN, IN / 16.0)
    else:
        stock = next(b for b in METRIC_BAR_MM if b >= e.nominal + 1.5 - 1e-9)
    return dict(major=e.major_target, pd=e.pd_target, root=root, chamfer_to=root,
                chamfer=(e.major_target - root) / 2.0, length=length,
                relief_z=-length, relief_w=relief_w, relief_d=root - RELIEF_CLEARANCE_MM,
                shoulder_z=-(length + relief_w + shoulder), shoulder=shoulder,
                stock_d=float(stock), stock_back=-(length + relief_w + shoulder + 5.0),
                blade=blade, insert=ins)


def build(entry_id: str, machine: str = "industry-zx") -> Job:
    """A new editable job for one template (saving never touches the data)."""
    from ..api import ensure_tool, new_job
    e = entry(entry_id)
    g = geometry(e)
    job = new_job(e.units, f"{e.designation} {e.thread_class} OD thread")
    job.machine = machine
    job.setup.stock.append({"id": new_id("stock"), "kind": "od", "d": g["stock_d"], "z_front": 0.5,
                            "z_back": g["stock_back"], "d_min": 0.0})
    z_rel_back = g["relief_z"] - g["relief_w"]
    prof = Feature(new_id("feat"), "profile", "OD", "od", params={"vertices": [
        {"z": 0.0, "d": 0.0},
        {"z": 0.0, "d": g["major"], "corner": {"type": "chamfer", "size": round(g["chamfer"], 4)}},
        {"z": z_rel_back, "d": g["major"]},
        {"z": z_rel_back, "d": e.nominal},
        {"z": g["shoulder_z"], "d": e.nominal},
        {"z": g["shoulder_z"], "d": g["stock_d"]}]})
    relief = Feature(new_id("feat"), "groove", "Thread relief", "od", params={
        "z_ref": g["relief_z"], "ref_edge": "front", "width": g["relief_w"], "d_floor": g["relief_d"],
        "d_top": g["major"], "relief_clearance": RELIEF_CLEARANCE_MM})
    tparams = {"form": e.form, "pitch": e.pitch, "d_major": g["major"], "pd_target": g["pd"],
               "d_root": g["root"],      # saved derived value for offline review only (T7)
               "z_front": 0.0, "z_back": g["relief_z"] - 0.5 * g["relief_w"], "starts": 1,
               "thread_class": e.thread_class, "label": e.designation,
               "minor_max": e.minor_max, "minor_min": e.minor_min}
    try:
        td.size(e.designation)
        tparams["designation"] = e.designation
    except KeyError:
        pass                       # not in the vendored catalogue: custom form/pitch/d_major
    thread = Feature(new_id("feat"), "thread", e.designation, "od", params=tparams)
    relief.params["relief_for"] = thread.id     # floor follows the thread's current root (T3/T7)
    job.features += [prof, relief, thread]

    t1 = ensure_tool(job, 1, "turn_od", nose_radius=0.4, insert="DCMT 11T304",
                     description="93° SDJCR, DCMT 55° r0.4: face, turn, chamfer, shoulder",
                     front_angle=93.0, back_angle=148.0)
    t2 = ensure_tool(job, 2, "groove_od", nose_radius=0.2, width=g["blade"],
                     description=f"OD grooving blade {g['blade']:.2f} mm: thread relief")
    ins = g["insert"]
    t3 = ensure_tool(job, 3, "thread_od", nose_radius=ins.get("tip_radius", 0.05),
                     insert=ins["insert"], description=ins["description"])
    t3.extra.update({k: ins[k] for k in ("tip_radius", "tip_flat") if k in ins})
    t3.extra["flank_angle"] = td.FORMS[e.form][0]
    if ins["partial"]:
        t3.extra["tip_note"] = "typical partial-profile tip radius; set from the insert data sheet"

    rpm_turn = _rpm(g["stock_d"], 120.0, 300, 1500)
    job.operations += [
        Operation(new_id("op"), "face", "Face", tool_id=t1.id, params={
            "z": 0.0, "d_outer": g["stock_d"] + 1.0, "d_inner": 0.0, "doc": 0.5, "feed": 0.1,
            "rpm": rpm_turn}),
        Operation(new_id("op"), "rough_turn", "Rough OD", tool_id=t1.id, feature_ids=[prof.id], params={
            "side": "od", "direction": "z", "doc": 1.0, "leave_radial": 0.2, "leave_axial": 0.1,
            "feed": 0.15, "rpm": rpm_turn}),
        Operation(new_id("op"), "finish", "Finish OD", tool_id=t1.id, feature_ids=[prof.id], params={
            "side": "od", "passes": 1, "feed": 0.06, "rpm": rpm_turn, "comp": "computer"}),
        Operation(new_id("op"), "groove", "Thread relief", tool_id=t2.id, feature_ids=[relief.id], params={
            "feed": 0.03, "rpm": _rpm(e.nominal, 60.0, 200, 800)}),
        Operation(new_id("op"), "thread", f"Thread {e.designation}", tool_id=t3.id,
                  feature_ids=[thread.id], params={
                      "rpm": _rpm(e.nominal, 25.0 if e.form == "60" else 12.0, 60, 300),
                      "spring_passes": 1}),
    ]
    job.metadata["template"] = {
        "id": e.id, "family": e.family, "designation": e.designation, "class": e.thread_class,
        "source": e.source, "verified": e.verified, "note": e.note,
        "limits_mm": {"major": list(e.major), "pd": list(e.pd), "minor_max": e.minor_max,
                      "minor_min": e.minor_min},
        "targets_mm": {"major": g["major"], "pd": g["pd"], "root": g["root"]},
        "relief": {"width": g["relief_w"], "d_floor": g["relief_d"], "clearance": RELIEF_CLEARANCE_MM},
    }
    return job
