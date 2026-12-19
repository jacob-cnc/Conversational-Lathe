"""OD / ID Profile toolpath: one saved operation, rough and finish stages
(UX review 5.2 §3 A1, "Engineering boundary", decisions Q1-Q5, Q7, Q9).

One ``Operation`` of type ``"profile"`` owns the side, the geometry
reference (``feature_ids``), the enabled stages, their tools, feeds and
manual rpm, the X and Z allowances, an optional front face, the profile
extent and an optional narrower finish extent. Before planning,
``expand_stages`` turns it into ordered planner requests: synthetic
``Operation`` records of the existing planner types (face, rough_turn,
rough_contour, finish) with stable stage IDs ``<parent id>#<stage key>``.
The job planner plans each request with its own incoming stock, tool and
start pose; moves, incoming sections and NGC sections carry the stage ID,
findings carry the parent ID plus ``stage``.

Stored params (lengths mm; X amounts are physical radial amounts, shown to
the operator as ΔØ; Z amounts are axial)::

    side            "od" | "id"
    extent          {"start": vref|None, "end": vref|None}   None = whole profile
    leave_radial    X stock left by roughing (radial mm)
    leave_axial     Z stock left by roughing (mm)
    face            {"enabled", "finish_first", "z", "d_outer", "d_inner",
                     "doc", "stock_front", "confirm_discard"}
    rough           {"enabled", "tool_id", "strategy": "standard"|"contour",
                     "direction": "z"|"x", "doc", "min_doc", "depth_mode",
                     "feed", "rpm", "cleanup", ...rough_turn keys}
    finish          {"enabled", "tool_id", "passes", "final_x", "final_z",
                     "spring", "feed", "rpm", "comp", "lead_in", "lead_out",
                     "extent": {"start", "end"} | None,
                     "incoming": "auto"|"manual", "incoming_x", "incoming_z"}
                    (incoming*: finish only, the stock several cuts divide)

A vertex reference (``vref``) is an index, a stored vertex ``id`` or a
display label (A, B, ...; geometry.profile.resolve_vertex).

Rough off keeps every allowance (Q4); ``zero_allowances`` is the explicit
"Zero X and Z" edit. Existing separate rough_turn / finish operations are
never merged into a profile (they keep their saved motion).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .document import Operation

PROFILE_TYPE = "profile"
STAGE_SEP = "#"

STAGE_LABELS = {"face_rough": "Rough face", "face_finish": "Finish face",
                "rough": "Rough", "finish": "Finish"}

DEFAULT_ROUGH = {"enabled": True, "tool_id": None, "strategy": "standard", "direction": "z",
                 "doc": 1.0, "min_doc": 0.0, "depth_mode": "equal", "feed": 0.2, "rpm": 800,
                 "cleanup": True}
DEFAULT_FINISH = {"enabled": True, "tool_id": None, "passes": 1, "final_x": None, "final_z": None,
                  "spring": 0, "feed": 0.08, "rpm": 1200, "comp": "auto", "lead_in": 1.0,
                  "lead_out": 1.0, "extent": None,
                  # finish only (roughing off): the stock several finish cuts
                  # divide (R2-Q3). "auto" = measured from the incoming
                  # material; "manual" = incoming_x (radial) / incoming_z
                  "incoming": "auto", "incoming_x": None, "incoming_z": None}
DEFAULT_FACE = {"enabled": False, "finish_first": False, "z": None, "d_outer": None,
                "d_inner": None, "doc": None, "stock_front": None, "confirm_discard": False}

# rough_turn keys passed through from the rough section unchanged
_ROUGH_PASS = ("direction", "doc", "min_doc", "depth_mode", "feed", "rpm", "cleanup", "resolution",
               "comp", "stock_d", "front_end", "back_end", "open_limit_back", "chuck_face_z",
               "chuck_clearance", "front_extend", "front_trim", "back_extend", "back_trim",
               "clear_radial", "clear_axial", "approach")
_FINISH_PASS = ("feed", "rpm", "comp", "lead_in", "lead_out", "clear_radial", "clear_axial", "approach")


def stage_id(parent_id: str, key: str) -> str:
    return f"{parent_id}{STAGE_SEP}{key}"


def split_stage_id(oid: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """``"op_x#rough"`` -> ``("op_x", "rough")``; a plain id -> ``(id, None)``."""
    if not oid or STAGE_SEP not in oid:
        return oid, None
    a, b = oid.split(STAGE_SEP, 1)
    return a, b


def parent_id(oid: Optional[str]) -> Optional[str]:
    return split_stage_id(oid)[0]


def stage_label(oid: Optional[str]) -> str:
    key = split_stage_id(oid)[1]
    return STAGE_LABELS.get(key, key or "")


def new_params(side: str = "od", **kw) -> dict:
    """Defaults for a new OD or ID Profile (both stages on, face off). The
    early face finish is never carried over from another job (Q9)."""
    prm = {"side": side, "extent": {"start": None, "end": None},
           "leave_radial": 0.2 if side == "od" else 0.15, "leave_axial": 0.1,
           "face": copy.deepcopy(DEFAULT_FACE), "rough": copy.deepcopy(DEFAULT_ROUGH),
           "finish": copy.deepcopy(DEFAULT_FINISH)}
    if side == "id":
        prm["rough"].update({"doc": 0.5, "feed": 0.15})
    for k, v in kw.items():
        if isinstance(v, dict) and isinstance(prm.get(k), dict):
            prm[k].update(v)
        else:
            prm[k] = v
    return prm


def normalized(op: Operation) -> dict:
    """The profile params with every section filled from the defaults (the
    saved record itself is not changed). Overrides (Q19) win per key; a
    section given as an override dict merges into its section."""
    prm = copy.deepcopy(op.params)
    for k, v in (op.overrides or {}).items():
        if isinstance(v, dict) and isinstance(prm.get(k), dict):
            prm[k].update(copy.deepcopy(v))
        else:
            prm[k] = copy.deepcopy(v)
    prm.setdefault("side", "od")
    prm["side"] = str(prm["side"]).lower()
    prm["extent"] = dict(prm.get("extent") or {"start": None, "end": None})
    for key, dflt in (("rough", DEFAULT_ROUGH), ("finish", DEFAULT_FINISH), ("face", DEFAULT_FACE)):
        sec = copy.deepcopy(dflt)
        sec.update(prm.get(key) or {})
        prm[key] = sec
    prm.setdefault("leave_radial", 0.2)
    prm.setdefault("leave_axial", 0.1)
    return prm


def incoming_setting(fin: dict) -> dict:
    """Finish-only incoming stock setting (R2-Q3): {"mode": "auto"|"manual",
    "x": radial mm|None, "z": axial mm|None}."""
    mode = str(fin.get("incoming") or "auto").lower()
    mode = "manual" if mode == "manual" else "auto"

    def num(v):
        try:
            return None if v is None or v == "" else max(0.0, float(v))
        except (TypeError, ValueError):
            return None
    return {"mode": mode, "x": num(fin.get("incoming_x")), "z": num(fin.get("incoming_z"))}


def zero_allowances(op: Operation) -> dict:
    """"Zero X and Z" (Q4): the params with both allowances (which also
    serve the integrated face) set to zero. One edit for the caller to
    commit as a single undo step; never applied implicitly."""
    prm = copy.deepcopy(op.params)
    prm["leave_radial"] = 0.0
    prm["leave_axial"] = 0.0
    return prm


# ---------------------------------------------------------------------------
# finish schedule (Q3)
# ---------------------------------------------------------------------------

def split_stock(total: float, passes: int, final: Optional[float] = None) -> Tuple[List[float], Optional[str]]:
    """Removal per finish cut for one axis. Equal cuts by default; with
    ``final`` the last cut is reserved first and the balance divided
    equally over the earlier cuts. Returns (removals, problem)."""
    n = max(1, int(passes))
    total = max(0.0, float(total or 0.0))
    if n == 1:
        return [total], None
    if final is None or final == "":
        return [total / n] * n, None
    final = float(final)
    if final <= 0:
        return [total / n] * n, f"the final cut must be positive (got {final:g})"
    if final > total + 1e-9:
        return [], f"the final cut {final:.4f} is larger than the stock {total:.4f}"
    rest = total - final
    if rest <= 1e-9:
        return [], (f"the final cut takes all {total:.4f} of the stock, leaving nothing for the "
                    f"other {n - 1} cut(s)")
    return [rest / (n - 1)] * (n - 1) + [final], None


def finish_schedule(leave_x: float, leave_z: float, passes: int, final_x=None, final_z=None):
    """``(remaining, problems)``: ``remaining[k]`` = (X, Z) stock left after
    finish cut k (radial, axial mm); the last entry is (0, 0)."""
    n = max(1, int(passes or 1))
    problems = []
    if n > 1 and (leave_x or 0) <= 1e-9 and (leave_z or 0) <= 1e-9:
        problems.append(f"{n} finish cuts need stock to divide; with zero X and Z stock every cut would "
                        "repeat the same path. Use one cut plus spring passes, or set the stock.")
        return [(0.0, 0.0)], problems
    out = []
    for total, final, axis in ((leave_x, final_x, "X"), (leave_z, final_z, "Z")):
        if (total or 0) <= 1e-9:
            out.append([0.0] * n)
            continue
        rem, prob = split_stock(total, n, final)
        if prob:
            problems.append(f"{axis}: {prob}")
            return [(0.0, 0.0)], problems
        left, acc = [], float(total)
        for r in rem:
            acc -= r
            left.append(max(0.0, acc) if abs(acc) > 1e-9 else 0.0)
        out.append(left)
    return list(zip(out[0], out[1])), problems


# ---------------------------------------------------------------------------
# stage expansion
# ---------------------------------------------------------------------------

@dataclass
class Stage:
    key: str
    op: Operation                  # synthetic request, id = parent#key
    label: str
    notes: List[Tuple[str, str, str]] = field(default_factory=list)   # (severity, code, message)


@dataclass
class Expansion:
    stages: List[Stage] = field(default_factory=list)
    findings: List[Tuple[str, str, str]] = field(default_factory=list)  # (severity, code, message)
    summary: dict = field(default_factory=dict)


def _vref_index(vd, ref, default):
    from ..geometry.profile import resolve_vertex
    i = resolve_vertex(vd, ref)
    return default if i is None else i


def expand_stages(op: Operation, job) -> Expansion:
    """Ordered planner requests for the enabled stages of a profile (Q2, Q9).

    Sequences (face included, both stages on):
    * default: rough face -> rough profile -> finish face continuously into
      the profile (one connected chain) where feasible, else finish face
      then finish profile as separate cuts with the reason;
    * ``finish_first``: rough face -> finish face -> rough profile ->
      finish profile.
    Rough only: rough face -> rough profile (allowances kept). Finish only:
    finish face and profile, joined where feasible. No face: no face cut."""
    from ..geometry.features import extent_chain, feature_vertices
    from ..geometry.profile import vertex_label
    ex = Expansion()
    prm = normalized(op)
    side = prm["side"]
    rough, fin, face = prm["rough"], prm["finish"], prm["face"]
    r_on, f_on = bool(rough.get("enabled")), bool(fin.get("enabled"))
    face_on = bool(face.get("enabled"))
    lr, la = float(prm.get("leave_radial") or 0.0), float(prm.get("leave_axial") or 0.0)
    feats = [job.feature(f) for f in op.feature_ids]
    feats = [f for f in feats if f is not None]
    name = op.name or ("OD Profile" if side == "od" else "ID Profile")

    if side not in ("od", "id"):
        ex.findings.append(("refuse", "PROFILE_SIDE", f"{name}: side must be OD or ID, not {side!r}."))
        return ex
    if not r_on and not f_on:
        ex.findings.append(("warning", "PROFILE_EMPTY",
                            f"{name}: roughing and finishing are both off, so this toolpath cuts nothing. "
                            "Disable the toolpath or enable a stage."))
        return ex
    if not feats:
        ex.findings.append(("refuse", "NO_GEOMETRY", f"{name}: no profile geometry is linked."))
        return ex

    # ---- extent (Q7) --------------------------------------------------------
    main = feats[0]
    vd = feature_vertices(main)
    ext = prm["extent"]
    fext = fin.get("extent") or None
    whole = True
    try:
        if vd is not None:
            a = _vref_index(vd, ext.get("start"), 0)
            b = _vref_index(vd, ext.get("end"), len(vd) - 1)
            whole = (a, b) == (0, len(vd) - 1)
            if a > b:
                # R7: a stored range never silently flips (§3 B extent rules)
                ex.findings.append(("refuse", "EXTENT_REVERSED",
                                    f"{name}: the profile extent runs against the drawing order; "
                                    "review its From and To vertices."))
                return ex
            if fext:
                fa = _vref_index(vd, fext.get("start"), a)
                fb = _vref_index(vd, fext.get("end"), b)
                if min(fa, fb) < min(a, b) or max(fa, fb) > max(a, b):
                    ex.findings.append(("refuse", "FINISH_EXTENT",
                                        f"{name}: the finish extent must lie inside the profile extent."))
                    return ex
            else:
                fa, fb = a, b
        elif ext.get("start") is not None or ext.get("end") is not None or fext:
            # R7-Q6: a selected range is never widened to the whole geometry
            ex.findings.append(("refuse", "EXTENT_UNSUPPORTED",
                                f"{name}: a vertex range needs a profile or span feature, and "
                                f"{main.name or 'the linked feature'} has no vertices. The range is kept "
                                "as entered. Link a profile, or clear the range to cut the whole feature."))
            return ex
        else:
            a = b = fa = fb = None
    except ValueError as e:
        ex.findings.append(("refuse", "EXTENT", f"{name}: {e}"))
        return ex
    if len(feats) > 1 and not whole:
        ex.findings.append(("warning", "EXTENT_MULTI",
                            f"{name}: the extent applies to the first linked feature only."))

    if vd is not None:
        rch = extent_chain(main, a, b).chain
        fch = extent_chain(main, fa, fb).chain
    else:
        from ..geometry.features import feature_chain
        rch = fch = feature_chain(main).chain
    if not len(rch):
        ex.findings.append(("refuse", "NO_GEOMETRY", f"{name}: the selected extent has no geometry."))
        return ex
    rz = [q[0] for q in rch.polyline(0.01)]
    if r_on and not whole:
        # R7 (§3 B implementation boundary): never rough the full part for a
        # partial range, never invent a roughing interval of zero width
        strat = str(rough.get("strategy", "standard")).lower()
        rng = f"{vertex_label(a)}–{vertex_label(b)}"
        if strat == "contour":
            ex.findings.append(("refuse", "CONTOUR_EXTENT",
                                f"{name}: contour roughing cannot honour the partial range {rng} yet. The "
                                "range is kept and nothing is roughed outside it. Supported alternatives: "
                                "Standard roughing of this range, finish only (roughing off), or select "
                                "the whole profile for contour roughing."))
            return ex
        span_z = [float(v["z"]) for v in vd[min(a, b):max(a, b) + 1]] if vd is not None else rz
        if max(span_z) - min(span_z) < 1e-6:
            ex.findings.append(("refuse", "ROUGH_EXTENT_SHOULDER",
                                f"{name}: the range {rng} is a shoulder at one Z, which layer roughing "
                                "cannot select. The range is kept and nothing is roughed outside it. "
                                "Supported alternatives: finish only (roughing off), a range that includes "
                                "the adjoining diameter, or a groove operation."))
            return ex
    full = extent_chain(main).chain if vd is not None else rch
    full_front = max(q[0] for q in full.polyline(0.01)) if len(full) else max(rz)
    ex.summary["extent"] = {"start": a, "end": b, "finish_start": fa, "finish_end": fb,
                            "z": [round(min(rz), 4), round(max(rz), 4)]}

    # ---- tools ----------------------------------------------------------------
    r_tool = rough.get("tool_id") or op.tool_id
    f_tool = fin.get("tool_id") or op.tool_id

    # ---- face definition ---------------------------------------------------
    fz = face.get("z")
    fz = float(full_front if fz is None else fz)
    face_at_front = abs(fz - full_front) < 1e-6
    fdoc = face.get("doc")
    fdoc = float(rough.get("doc", 1.0) if fdoc is None else fdoc)
    face_base = {"z": fz, "d_outer": face.get("d_outer"), "d_inner": face.get("d_inner"),
                 "doc": fdoc, "leave_z": la, "stock_front": face.get("stock_front"),
                 "confirm_discard": bool(face.get("confirm_discard")), "profile_side": side,
                 "direction": "inward" if side == "od" else "outward"}

    stages: List[Stage] = []

    def mk(key, typ, tool_id, params, feature_ids=None):
        o = Operation(id=stage_id(op.id, key), type=typ, name=f"{name} · {STAGE_LABELS[key]}",
                      enabled=True, tool_id=tool_id, feature_ids=list(feature_ids or []),
                      params=params, overrides={})
        st = Stage(key, o, STAGE_LABELS[key])
        stages.append(st)
        return st

    # ---- rough profile request ----------------------------------------------
    def rough_request():
        strat = str(rough.get("strategy", "standard")).lower()
        if strat == "contour":
            if side == "id":
                ex.findings.append(("refuse", "CONTOUR_ID_UNAVAILABLE",
                                    f"{name}: contour roughing is not available for bores in this build. "
                                    "Choose Standard along Z or along X."))
                return None
            prm_c = {"side": side, "doc": rough.get("doc", 1.0), "allowance": "xz",
                     "leave_radial": lr, "leave_axial": la, "feed": rough.get("feed"),
                     "rpm": rough.get("rpm")}
            return mk("rough", "rough_contour", r_tool, prm_c, op.feature_ids)
        rp = {k: rough[k] for k in _ROUGH_PASS if rough.get(k) is not None}
        rp.update({"side": side, "leave_radial": lr, "leave_axial": la,
                   "z_front": max(rz), "z_back": min(rz)})
        rp["_linked_finish"] = {"enabled": f_on, "passes": int(fin.get("passes") or 1)}
        if face_on and face_at_front and abs(max(rz) - fz) < 1e-6:
            # the integrated face leaves its Z allowance in front of the rim;
            # the ring outside the rim is the profile's to remove (open
            # front). Its reach is the local stock front at this stage
            # (planners/rough._face_ring_reach), never a fixed distance.
            rp["front_end"] = "open"
            rp["_open_front_from_face"] = {"z": fz, "leave_z": la}
        return mk("rough", "rough_turn", r_tool, rp, op.feature_ids)

    # ---- finish profile request (optionally joined with the face) ---------
    def finish_request(join_face: bool, rough_ran: bool):
        fp = {k: fin[k] for k in _FINISH_PASS if fin.get(k) is not None}
        n = int(fin.get("passes") or 1)
        fp.update({"side": side, "passes": n, "spring": int(fin.get("spring") or 0),
                   "final_x": fin.get("final_x"), "final_z": fin.get("final_z"),
                   # the stock this stage receives: the rough allowance
                   "leave_radial": lr, "leave_axial": la, "schedule": True,
                   "_extent": {"feature": main.id, "start": fa, "end": fb} if vd is not None else None})
        if not rough_ran:
            # R2-Q3: finish only divides the incoming stock, measured from
            # the incoming material (Auto) or entered (Manual X / Z)
            fp["_incoming"] = incoming_setting(fin)
        if join_face:
            fp["_face_join"] = dict(face_base)
        return mk("finish", "finish", f_tool, fp, [main.id])

    def face_request(key, which, tool_id):
        fp = dict(face_base)
        fp["stage"] = which
        fp["_declare_front"] = False
        fp["feed"] = (rough if which == "rough" else fin).get("feed")
        fp["rpm"] = (rough if which == "rough" else fin).get("rpm")
        if which == "finish":
            fp["passes"] = int(fin.get("passes") or 1)
            fp["final_z"] = fin.get("final_z")
            fp["spring"] = int(fin.get("spring") or 0)
        return mk(key, "face", tool_id, fp)

    # ---- face join feasibility (Q9) ----------------------------------------
    join, why = False, ""
    if face_on and f_on:
        join, why = _join_feasible(job, f_tool, side, fch, fz, fa, vd, fin)
    finish_first = bool(face.get("finish_first")) and face_on and r_on and f_on

    if face_on and r_on:
        st = face_request("face_rough", "rough", r_tool)
        # the measured stock front is declared once, on the first face stage
        st.op.params["_declare_front"] = True
    if finish_first:
        face_request("face_finish", "finish", f_tool)
    if r_on:
        rough_request()
    if f_on:
        if face_on and not finish_first:
            if join:
                finish_request(True, r_on)
            else:
                face_request("face_finish", "finish", f_tool)
                if not r_on:
                    stages[-1].op.params["_declare_front"] = True
                finish_request(False, r_on)
                ex.findings.append(("info", "FACE_SEPARATE_FINISH",
                                    f"{name}: separate finish cuts for the face and the profile: {why}"))
        else:
            finish_request(False, r_on)
    if not f_on and r_on:
        ex.findings.append(("info", "ROUGH_ONLY",
                            f"{name}: rough only. X {2 * lr:.3f} ΔØ and Z {la:.3f} stay on the part "
                            "(Zero X and Z to rough to size)."))
    ex.stages = stages
    ex.summary.update({"sequence": [s.key for s in stages], "face_join": join and not finish_first,
                       "face_join_reason": why if (face_on and f_on and not join) else "",
                       "finish_first": finish_first})
    return ex


def _join_feasible(job, tool_id, side, fch, fz, fa, vd, fin) -> Tuple[bool, str]:
    """A continuous face-to-profile finish needs the finish range to meet
    the rim at the face, a tool that travels away from the face along the
    profile and the same compensation for the whole chain."""
    if vd is not None and fa not in (None, 0):
        return False, "the finish extent does not start at the rim"
    if not len(fch):
        return False, "the finish extent is empty"
    st = fch.start if fch.start[0] >= fch.end[0] else fch.end
    if abs(st[0] - fz) > 1e-6:
        return False, (f"the profile starts at Z{st[0]:.3f}, not at the face Z{fz:.3f}")
    tool = job.tool(tool_id) if tool_id else None
    if tool is None:
        return False, "no finishing tool is assigned"
    if tool.hand == "left":
        return False, f"T{tool.number} cuts toward +Z, away from the profile behind the face"
    if side == "od" and tool.internal:
        return False, f"T{tool.number} is an internal tool"
    if str(fin.get("comp", "auto")).lower() == "off":
        return False, "compensation off cannot follow the face corner exactly"
    return True, ""
