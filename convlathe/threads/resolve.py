"""Thread resolution: one pure step per job state (Codex T7 follow-up).

``resolve_thread(job, feature)`` turns a thread feature and the operations
that cut it into one result: designation, form, pitch and diameters, input
conflicts, and each enabled thread operation's tool and root. The thread
planner, the linked relief (groove planner and part target), the part target,
the overcut checks and the setup sheet all read this same result, so they can
no longer disagree about pitch or form (the relief once followed an explicit
pitch while the planner followed the designation).

Rules:

* A catalogued designation defines form and pitch. A stored ``pitch`` or
  ``form`` that disagrees with it is a **conflict**: reported, nothing is
  resolved from it, and output is blocked until the user picks
  ``use_custom_thread`` (keep the edited values, drop the standard-class
  claim) or ``restore_standard`` (back to the designation).
* ``custom: true`` ignores the designation for dimensions (it stays a label).
* The LAST enabled thread operation on the feature sets the finished root.
  When its tool is missing, the root and the linked relief are unresolved;
  no earlier operation's root and no saved floor stands in for it. Disabled
  operations are skipped.
* ``pd_target`` is the requested target; ``final_root`` is where the final
  tool's tip must go to reach it. The saved ``d_root`` is a review snapshot,
  compared only with ``final_root``.

Stdlib only; mm.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import thread_data as td
from .pd_target import Tip, effective_tip, tip_diameter
from ..units import MM_PER_IN

PITCH_TOL_MM = 1e-6

_FORM_ALIASES = {"60": "60", "un": "60", "unc": "60", "unf": "60", "unef": "60", "unr": "60",
                 "uns": "60", "iso": "60", "m": "60", "metric": "60", "v": "60",
                 "acme": "acme", "tr": "tr", "trapezoidal": "tr", "npt": "npt"}


def norm_form(form) -> Optional[str]:
    """Canonical form key (``thread_data.FORMS``) for a stored form name, or
    None when it names no known form."""
    if form is None:
        return None
    return _FORM_ALIASES.get(str(form).strip().lower())


def standard(designation) -> Optional[td.ThreadSize]:
    """Catalogued size for a designation, or None (blank or not catalogued)."""
    if not designation:
        return None
    try:
        return td.size(designation)
    except (KeyError, ValueError):
        return None


@dataclass(frozen=True)
class Conflict:
    key: str            # "pitch" | "form"
    stored: object
    standard: object

    def text(self) -> str:
        if self.key == "pitch":
            return f"pitch {float(self.stored):.4f} mm vs {float(self.standard):.4f} mm"
        return f"form {self.stored!r} vs {self.standard!r}"


@dataclass(frozen=True)
class OpRoot:
    op_id: str
    op_name: str
    tool_id: Optional[str]
    tool_number: Optional[int]
    tip: Optional[Tip]
    root: Optional[float]      # None: tool missing, or nothing to resolve


@dataclass(frozen=True)
class ResolvedThread:
    feature_id: str
    dims: Optional[dict]                       # thread_dims() result; None when invalid
    error: Optional[str] = None                # incomplete definition
    custom: bool = False
    conflicts: Tuple[Conflict, ...] = ()
    pd_target: Optional[float] = None          # requested target (external only)
    ops: Tuple[OpRoot, ...] = ()               # enabled thread ops, program order
    final_op_id: Optional[str] = None
    final_root: Optional[float] = None         # final tool tip Ø for pd_target
    status: str = "ok"                         # ok | invalid | conflict | no_op | missing_tool | no_target
    saved_root: Optional[float] = None
    notes: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def root_resolved(self) -> bool:
        return self.final_root is not None

    def op(self, op_id: str) -> Optional[OpRoot]:
        return next((o for o in self.ops if o.op_id == op_id), None)

    @property
    def roots_by_op(self) -> Dict[str, Optional[float]]:
        return {o.op_id: o.root for o in self.ops}


def thread_dims(fp: dict, side: str = "od") -> dict:
    """Feature params -> crest/root diameters (mm), pitch, form, entry angle.
    Internal comes from an explicit ``internal`` param, else the feature side.
    A catalogued designation defines form and pitch unless ``custom`` is set.
    Raises KeyError / ValueError on an incomplete definition."""
    internal = bool(fp.get("internal", side == "id"))
    out = {"internal": internal, "starts": int(fp.get("starts", 1)),
           "z_front": float(fp["z_front"]), "z_back": float(fp["z_back"]),
           "taper": float(fp.get("taper_per_dia", 0.0)), "source": "custom"}
    desig = None if fp.get("custom") else fp.get("designation")
    if desig:
        s = td.size(desig)
        cls = fp.get("thread_class") or (td.classes(s.type, internal)[0] if td.classes(s.type, internal) else "")
        der = td.derive(s.type, desig, cls, s.form, internal, s.pitch)
        pitch = s.pitch * MM_PER_IN
        major = float(fp.get("d_major", s.major * MM_PER_IN))
        root = (s.major + der.root_offset) * MM_PER_IN
        if s.type == "NPT":
            npt = td.npt_data(desig)
            out["taper"] = td.NPT_TAPER
            major = float(fp.get("d_major", npt.major_small_end * MM_PER_IN))
            root = major - 2 * der.form_depth * MM_PER_IN if not internal else major
        out.update(pitch=pitch, form=s.form, entry=der.entry_angle, d_major=major, d_root=root,
                   source=der.source, designation=desig)
        if internal:
            out["d_crest"] = float(fp.get("d_crest", (der.pilot or s.tap_drill[1]) * MM_PER_IN))
    else:
        form = norm_form(fp.get("form", "60"))
        if form is None:
            raise ValueError(f"unknown thread form {fp.get('form')!r}")
        pitch = float(fp["pitch"])
        major = float(fp["d_major"])
        depth = td.basic_depth(form, pitch / MM_PER_IN, internal) * MM_PER_IN
        out.update(pitch=pitch, form=form, entry=td.FORMS[form][1], d_major=major,
                   source=f"basic {form}" + (" (custom)" if fp.get("custom") else ""))
        if internal:
            out["d_crest"] = float(fp.get("d_crest", major - 2 * depth))
            out["d_root"] = major
        else:
            out["d_root"] = major - 2 * depth
    if internal:
        out["depth"] = (out["d_root"] - out["d_crest"]) / 2.0
    else:
        out["depth"] = (out["d_major"] - out["d_root"]) / 2.0
    return out


def conflicts(fp: dict) -> Tuple[Conflict, ...]:
    """Stored pitch/form that disagree with a catalogued designation."""
    if fp.get("custom"):
        return ()
    s = standard(fp.get("designation"))
    if s is None:
        return ()
    out = []
    if fp.get("pitch") is not None and abs(float(fp["pitch"]) - s.pitch * MM_PER_IN) > PITCH_TOL_MM:
        out.append(Conflict("pitch", float(fp["pitch"]), s.pitch * MM_PER_IN))
    if fp.get("form") is not None and norm_form(fp["form"]) != s.form:
        out.append(Conflict("form", fp["form"], s.form))
    return tuple(out)


def _thread_ops(job, feature) -> list:
    return [o for o in job.operations
            if o.type == "thread" and o.enabled and feature.id in (o.feature_ids or [])]


def _fingerprint(job, feature) -> str:
    ops = _thread_ops(job, feature)
    tools = [job.tool(o.tool_id) for o in ops]
    return json.dumps([feature.id, getattr(feature, "side", None), feature.params,
                       [(o.id, o.name, o.tool_id) for o in ops],
                       [None if t is None else (t.id, t.number, t.nose_radius, t.insert, t.extra)
                        for t in tools]], sort_keys=True, default=str)


_CACHE: Dict[str, ResolvedThread] = {}
_CACHE_MAX = 256


def resolve_thread(job, feature) -> ResolvedThread:
    """The one resolution of ``feature`` for the job as it is now. Pure: the
    result depends only on the feature, its enabled thread operations and
    their tools (memoised on exactly those inputs)."""
    key = _fingerprint(job, feature)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    r = _resolve(job, feature)
    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.clear()
    _CACHE[key] = r
    return r


def resolve_job(job) -> Dict[str, ResolvedThread]:
    """{feature id: ResolvedThread} for every thread feature."""
    return {f.id: resolve_thread(job, f) for f in job.features if f.kind == "thread"}


def _resolve(job, feature) -> ResolvedThread:
    fp = feature.params or {}
    side = getattr(feature, "side", "od") or "od"
    saved = float(fp["d_root"]) if fp.get("d_root") is not None else None
    try:
        dims = thread_dims(fp, side)
    except (KeyError, ValueError) as exc:
        return ResolvedThread(feature.id, None, error=str(exc), status="invalid", saved_root=saved)
    con = conflicts(fp)
    custom = bool(fp.get("custom"))
    pd = fp.get("pd_target")
    pd = float(pd) if pd is not None and not dims["internal"] else None
    from ..tools.kinds import effective          # the planner's view of the tool (TE-4)
    ops = []
    for o in _thread_ops(job, feature):
        tool = effective(job.tool(o.tool_id)) if o.tool_id else None
        tip = effective_tip(tool, dims["form"]) if tool is not None else None
        root = None
        if tip is not None and pd is not None and not con:
            root = tip_diameter(pd, dims["pitch"], dims["form"], tip.radius, tip.flat)
        ops.append(OpRoot(o.id, o.name or o.id, o.tool_id, tool.number if tool else None, tip, root))
    final = ops[-1] if ops else None
    if con:
        status = "conflict"
    elif final is None:
        status = "no_op"
    elif final.tip is None:
        status = "missing_tool"
    elif pd is None:
        status = "no_target"
    else:
        status = "ok"
    return ResolvedThread(
        feature.id, dims, custom=custom, conflicts=con, pd_target=pd, ops=tuple(ops),
        final_op_id=final.op_id if final else None,
        final_root=final.root if (final and status == "ok") else None,
        status=status, saved_root=saved)


# --- conversions offered when pitch or form is edited away from the designation

def basic_pd(d_major: float, pitch: float, form: str) -> float:
    """Basic pitch diameter of an external thread (no allowance, no tolerance)."""
    if form == "60":
        return d_major - 0.649519 * pitch
    return d_major - 0.5 * pitch           # Acme, trapezoidal: basic height P/2


_STANDARD_KEYS = ("pitch", "form", "pd_target", "thread_class", "minor_min", "minor_max",
                  "d_major", "d_root")


def use_custom_thread(params: dict) -> dict:
    """"Use custom thread": keep the edited form, pitch and major Ø, drop the
    standard-class claim (class, minor limits, derived root) and re-derive the
    PD target as the basic PD of the custom form. The standard values are
    kept under ``standard`` so ``restore_standard`` can bring them back.
    Edits ``params`` in place and returns it."""
    s = standard(params.get("designation"))
    if "standard" not in params:
        params["standard"] = {k: params[k] for k in _STANDARD_KEYS if k in params}
        if s is not None:
            params["standard"].update(pitch=s.pitch * MM_PER_IN, form=s.form)
    form = norm_form(params.get("form")) or (s.form if s else "60")
    pitch = float(params.get("pitch") or (s.pitch * MM_PER_IN if s else 1.0))
    major = float(params.get("d_major") or (s.major * MM_PER_IN if s else 0.0))
    params.update(custom=True, form=form, pitch=pitch, d_major=major)
    for k in ("thread_class", "minor_min", "minor_max", "d_root"):
        params.pop(k, None)
    if params.get("pd_target") is not None:
        params["pd_target"] = basic_pd(major, pitch, form)
    return params


def restore_standard(params: dict) -> dict:
    """"Restore standard": form and pitch from the designation again, and the
    standard values saved by ``use_custom_thread`` (class, PD target, limits).
    Edits ``params`` in place and returns it."""
    saved = params.pop("standard", None) or {}
    params.pop("custom", None)
    params.update(saved)
    s = standard(params.get("designation"))
    if s is not None:
        params.update(pitch=s.pitch * MM_PER_IN, form=s.form)
    return params
