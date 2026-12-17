"""Compare a native cycle trace with the planned expansion and with the
native model of the posted words.

Steps are ``(kind, z, r)`` in mm (r = radius). Zero-length moves are dropped
on both sides: the interpreter may print positioning calls that do not move.
"""

from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Tuple

from .canon import Motion

Step = Tuple[str, float, float]
_W = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")


def _drop_still(steps: List[Step], start: Optional[Tuple[float, float]], eps: float) -> List[Step]:
    out, pos = [], start
    for s in steps:
        if pos is not None and abs(s[1] - pos[0]) <= eps and abs(s[2] - pos[1]) <= eps:
            continue
        out.append(s)
        pos = (s[1], s[2])
    return out


def planned_steps(move) -> List[Step]:
    out = []
    for e in move.expand or []:
        if not e.is_motion():
            continue
        k = e.kind.value
        kind = "thread" if k == "thread" else ("feed" if k in ("feed", "cut") else "rapid")
        out.append((kind, float(e.end[0]), float(e.end[1])))
    return out


def observed_steps(ms: List[Motion], line: int) -> Tuple[List[Step], Optional[Tuple[float, float]]]:
    """Motions printed for one source line, and the pose before the first."""
    before, steps = None, []
    for m in ms:
        if m.line == line:
            steps.append((m.kind, m.z, m.x))
        elif not steps:
            before = (m.z, m.x)
        else:
            break
    return steps, before


def cycle_words(text: str, line: int) -> Dict[str, float]:
    code = text.split("\n")[line - 1].split(";")[0].upper()
    code = re.sub(r"\(.*?\)", "", code)
    return {a: float(b) for a, b in _W.findall(code)}


def diameter_mode_at(text: str, line: int) -> bool:
    mode = False
    for ln in text.split("\n")[:line]:
        code = re.sub(r"\(.*?\)", "", ln.split(";")[0].upper())
        for g in re.findall(r"G\s*0*(\d+)(?![\d.])", code):
            if g == "7":
                mode = True
            elif g == "8":
                mode = False
    return mode


def model_steps(text: str, line: int, to_mm: float, start: Tuple[float, float]) -> Tuple[str, List[Step]]:
    """Native model of the posted words (threads.g76 / replay.cycles), from ``start``."""
    w = cycle_words(text, line)
    code = text.split("\n")[line - 1].split(";")[0].upper()
    g = next((c for c in ("G76", "G83", "G81", "G73") if re.search(rf"\b{c}\b", code)), "")
    if g == "G76":
        from ..threads.g76 import g76_motion
        half = 0.5 if diameter_mode_at(text, line) else 1.0
        steps = g76_motion(start, w["Z"] * to_mm, w["I"] * to_mm * half, w["J"] * to_mm * half,
                           w["K"] * to_mm * half, w.get("Q", 0.0), w.get("R", 1.0), int(w.get("H", 0)))
        return g, [(k, z, r) for k, z, r in steps]
    from ..replay.cycles import G83_RAPID_DELTA_IN, drill_points
    delta = G83_RAPID_DELTA_IN * 25.4
    pts = drill_points(g, w["R"] * to_mm, w["Z"] * to_mm, w.get("Q", 0.0) * to_mm, delta)
    return g, [(k, z, start[1]) for k, z in pts]


def diff(expected: List[Step], observed: List[Step], tol: float) -> dict:
    """Step-by-step comparison; ``max_dev`` over the steps that line up."""
    first, max_dev = None, 0.0
    for i, (a, b) in enumerate(zip(expected, observed)):
        dev = max(abs(a[1] - b[1]), abs(a[2] - b[2]))
        if not math.isnan(dev):
            max_dev = max(max_dev, dev)
        if first is None and (a[0] != b[0] or not dev <= tol):
            first = {"step": i + 1, "expected": _fmt(a), "observed": _fmt(b), "dev_mm": round(dev, 6)}
    if first is None and len(expected) != len(observed):
        i = min(len(expected), len(observed))
        first = {"step": i + 1,
                 "expected": _fmt(expected[i]) if i < len(expected) else "(end)",
                 "observed": _fmt(observed[i]) if i < len(observed) else "(end)"}
    return {"match": first is None, "expected_steps": len(expected), "observed_steps": len(observed),
            "max_dev_mm": round(max_dev, 6), "first_difference": first}


def _fmt(s: Step) -> str:
    return f"{s[0]} Z{s[1]:.4f} R{s[2]:.4f}"


def compare_cycle(move, plan_start, text: str, line: int, ms: List[Motion], units, is_drill: bool) -> dict:
    """One posted cycle: native trace vs plan (and vs the model of its words)."""
    to_mm = units.to_mm
    tol = (10 ** -units.decimals + 1e-4) * to_mm    # one output digit + trace rounding (4 dp)
    eps = 1e-4 * to_mm
    obs, before = observed_steps(ms, line)
    out = {"line": line, "text": text.split("\n")[line - 1].split(";")[0].strip(), "tol_mm": round(tol, 6)}
    if not obs:
        out.update(match=False, error="no motion traced for this line")
        return out
    if is_drill:
        # the interpreter positions over the hole and to R before the cycle proper
        start = (float(move.end[0]), float(move.end[1]))       # plan: cycle starts and ends at R
        i = 0
        pos = before
        while i < len(obs) and obs[i][0] == "rapid":
            pos = (obs[i][1], obs[i][2])
            i += 1
        out["positioning_moves"] = i
        if i and pos is not None and (abs(pos[0] - start[0]) > tol or abs(pos[1] - start[1]) > tol):
            out["start_note"] = f"positioned to Z{pos[0]:.4f} R{pos[1]:.4f}, plan R plane Z{start[0]:.4f}"
        obs_cmp = _drop_still(obs[i:], pos if i else before, eps)
        exp_cmp = _drop_still(planned_steps(move), start, eps)
        model_start = pos if pos is not None else start
    else:
        start = tuple(plan_start) if plan_start is not None else before
        obs_cmp = _drop_still(obs, before, eps)
        exp_cmp = _drop_still(planned_steps(move), start, eps)
        model_start = before if before is not None else start
    if before is not None and plan_start is not None and not is_drill:
        dev = max(abs(before[0] - plan_start[0]), abs(before[1] - plan_start[1]))
        out["start_pose"] = {"plan": [round(v, 4) for v in plan_start], "observed": [round(v, 4) for v in before],
                             "match": dev <= tol}
    d = diff(exp_cmp, obs_cmp, tol)
    end_ok = None
    if move.end is not None and obs:
        end_ok = abs(obs[-1][1] - move.end[0]) <= tol and abs(obs[-1][2] - move.end[1]) <= tol
    out["vs_plan"] = d
    out["end_pose_match"] = end_ok
    try:
        g, mdl = model_steps(text, line, to_mm, model_start)
        mdl = _drop_still(mdl, model_start, eps)
        out["vs_model"] = diff(mdl, obs_cmp, tol)
        out["cycle"] = g
    except (KeyError, ValueError) as exc:
        out["vs_model"] = {"match": False, "error": f"cannot model the posted words: {exc}"}
    start_ok = out.get("start_pose", {}).get("match", True)
    out["match"] = bool(d["match"] and end_ok is not False and start_ok)
    return out
