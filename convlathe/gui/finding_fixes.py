"""Visible fix rows for the selected finding (rev 5 R8, ux-review-5 §3 G).

Suggested actions used to live mainly in tooltips. :func:`fixes` turns a
finding into at most three concrete buttons the main window can run:

* a short entry the measured air still allows → *Set feed approach to …*
  (one undoable override, R3-Q5);
* a short approach or entry → *Edit approach* (the operation, focused on the
  approach / lead-in field);
* insufficient bar reach or bore entry → *Choose boring bar* (the searchable
  tool picker, filtered) and *Edit T…*;
* a tool kind or number mismatch → *Compare T numbers* (job tools against
  the machine library, advisory, never blocks generation);
* holder contact → *Edit T…*; missing stock → *Edit stock*; geometry →
  *Edit feature*; otherwise *Edit operation*.

Qt-free so the mapping is tested headless. :func:`tool_comparison` is the
same comparison the setup sheet prints as advisory differences.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

APPROACH_FIELDS = ("approach", "feed_approach", "lead_in", "clearance", "approach_x", "approach_z")
REACH_CODES = frozenset({"BEYOND_REACH", "BORE_TOO_SMALL", "MIN_BORE", "END_EDGE_LIMITED"})
TOOL_CHOICE_CODES = frozenset({"TOOL_KIND", "TOOL_SIDE", "NO_TOOL", "BLADE_TOO_WIDE", "BLADE_CAPACITY"})
COMPARE_CODES = frozenset({"TOOL_NOT_IN_TABLE", "OFFSET_UNDEFINED", "CHANGE_TOOL_NUMBER",
                           "RESTART_TOOL_MISMATCH", "TOOL_MISMATCH", "TOOL_TABLE_MISMATCH"})
HOLDER_CODES = frozenset({"HOLDER_COLLISION", "HOLDER_CONTACT"})
STOCK_CODES = frozenset({"NO_STOCK", "STOCK_UNKNOWN", "STOCK_ASSUMED", "FACE_NO_STOCK", "FACE_STOCK_SHORT",
                         "FIRST_CUT_UNKNOWN"})


@dataclass
class Fix:
    label: str
    action: str          # set_approach | edit_op | choose_tool | edit_tool | compare_tools | edit_stock | edit_feature
    payload: object = None


def _approach_field(op) -> Optional[str]:
    params = op.params or {}
    for k in APPROACH_FIELDS:
        if k in params:
            return k
    try:
        from .schema import op_schema
        keys = [f.key for f in op_schema(op.type)]
    except Exception:
        keys = []
    return next((k for k in APPROACH_FIELDS if k in keys), None)


def is_approach(code: str) -> bool:
    return "APPROACH" in code or "ENTRY" in code or "CLEARANCE" in code or "CUSHION" in code


def fixes(f, job) -> List[Fix]:
    out: List[Fix] = []
    op = job.operation(f.op_id) if f.op_id else None
    tool = job.tool(op.tool_id) if op is not None and op.tool_id else None
    code = f.code
    alt = (f.inputs or {}).get("suggested_feed_approach_mm")
    if op is not None and alt is not None:
        # R3-Q5: the editable valid alternative the refusal names
        out.append(Fix(f"Set feed approach to {alt / 25.4:.4f}\"", "set_approach", (op.id, float(alt))))
    if op is not None and is_approach(code):
        out.append(Fix("Edit approach", "edit_op", (op.id, _approach_field(op))))
    if op is not None and code in REACH_CODES:
        drill = op.type == "drill"
        out.append(Fix("Choose drill" if drill else "Choose boring bar", "choose_tool",
                       (op.id, "drill" if drill else "bore")))
        if tool is not None:
            out.append(Fix(f"Edit T{tool.number}", "edit_tool", tool.id))
    if op is not None and code in TOOL_CHOICE_CODES:
        out.append(Fix("Choose tool", "choose_tool", (op.id, "")))
    if code in COMPARE_CODES or ("MISMATCH" in code and ("TOOL" in code or "tool" in (f.inputs or {}))):
        out.append(Fix("Compare T numbers", "compare_tools", None))
    if code in HOLDER_CODES and tool is not None:
        out.append(Fix(f"Edit T{tool.number}", "edit_tool", tool.id))
    if code in STOCK_CODES:
        out.append(Fix("Edit stock", "edit_stock", None))
    if f.feature_id and job.feature(f.feature_id) is not None and not any(x.action == "edit_feature" for x in out):
        out.append(Fix("Edit feature", "edit_feature", f.feature_id))
    if op is not None and not any(x.action == "edit_op" for x in out):
        out.append(Fix("Edit operation", "edit_op", (op.id, None)))
    seen, uniq = set(), []
    for x in out:
        if x.label not in seen:
            seen.add(x.label)
            uniq.append(x)
    return uniq[:3]


# ---- T number comparison (advisory) ------------------------------------------------

NR_TOL = 0.02        # mm


@dataclass
class ToolDiff:
    number: int
    job: str
    library: str
    status: str          # match | differs | not in library | library only
    differences: List[str]


def _family(insert: str) -> str:
    import re
    m = re.match(r"\s*([A-Za-z]{2,4})", insert or "")
    return m.group(1).upper() if m else ""


DIM_TOL = 0.0013     # mm, the supported precision of a blade width (tools.camtool.W_TOL_MM)
BLADE_KINDS = ("groove_od", "groove_id", "groove_face", "part", "form", "custom")


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _cutting_dims(t, d) -> List[str]:
    """R8-Q2: the cutting dimensions relevant to the tool's kind, compared
    only where both the job and the library record state them. Edge angles
    are left out while the table's I/J convention is unverified (TE-1), and
    side cutting because a tool table line does not record it."""
    out: List[str] = []
    ex = t.extra or {}

    def cmp(label, a, b, unit="mm", tol=DIM_TOL):
        a, b = _num(a), _num(b)
        if a is not None and b is not None and abs(a - b) > tol:
            out.append(f"{label} {a:g} vs {b:g}{(' ' + unit) if unit else ''}")

    if t.kind in BLADE_KINDS or d.get("kind") in BLADE_KINDS:
        cmp("width", t.width, d.get("width"))
        cmp("groove depth", ex.get("groove_depth"), d.get("groove_depth"))
    if t.kind in ("form", "custom") or d.get("kind") in ("form", "custom"):
        a, b = t.profile, d.get("profile")
        if a and b:
            try:
                same = len(a) == len(b) and all(abs(float(p[0]) - float(q[0])) <= DIM_TOL
                                                and abs(float(p[1]) - float(q[1])) <= DIM_TOL
                                                for p, q in zip(a, b))
            except (TypeError, ValueError, IndexError):
                same = a == b
            if not same:
                out.append("cutting profile differs")
    if t.kind == "drill" or d.get("kind") == "drill":
        cmp("drill Ø", t.diameter, d.get("diameter"))
        cmp("point angle", t.point_angle, d.get("point_angle"), "°", 0.05)
    return out


def tool_comparison(job, library_src) -> List[ToolDiff]:
    """Job tools against the machine library by direct T number: kind, insert
    family, nose radius, Q and the kind's cutting dimensions (R8-Q2). Advisory:
    offsets and wear are never compared or written, and nothing blocks."""
    lib = {}
    for d in (library_src.tools if library_src is not None else []):
        n = d.get("number")
        if isinstance(n, int):
            lib[n] = d
    out = []
    for t in sorted(job.tools, key=lambda t: t.number):
        d = lib.get(t.number)
        jd = f"{t.description or t.kind} · {t.insert or '-'} r{t.nose_radius:g}"
        if d is None:
            out.append(ToolDiff(t.number, jd, "", "not in library", []))
            continue
        diffs = []
        if d.get("kind") and d["kind"] != t.kind:
            diffs.append(f"kind {t.kind} vs {d['kind']}")
        if _family(d.get("insert", "")) and _family(t.insert) and _family(d["insert"]) != _family(t.insert):
            diffs.append(f"insert {t.insert} vs {d['insert']}")
        nr = d.get("nose_radius")
        if isinstance(nr, (int, float)) and abs(nr - (t.nose_radius or 0)) > NR_TOL:
            diffs.append(f"nose radius {t.nose_radius:g} vs {nr:g} mm")
        q = d.get("orientation")
        if q is not None and t.orientation is not None and q != t.orientation:
            diffs.append(f"Q{t.orientation} vs Q{q}")
        diffs += _cutting_dims(t, d)
        ld = f"{d.get('description') or d.get('kind')} · {d.get('insert') or '-'} r{(nr or 0):g}"
        out.append(ToolDiff(t.number, jd, ld, "differs" if diffs else "match", diffs))
    return out
