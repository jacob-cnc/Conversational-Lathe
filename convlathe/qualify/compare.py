"""Compare a native cycle trace with the planned expansion and with the
native model of the posted words.

Steps are ``(kind, z, r)`` in mm (r = radius). Zero-length moves are dropped
on both sides: the interpreter may print positioning calls that do not move.
"""

from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Tuple

from . import canon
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
        steps = g76_motion(start, w["Z"] * to_mm, w["I"] * half, w["J"] * half, w["K"] * half,
                           w.get("Q", 0.0), w.get("R", 1.0), int(w.get("H", 0)), unit=to_mm)
        return g, [(k, z, r) for k, z, r in steps]
    from ..replay.cycles import G83_RAPID_DELTA_IN, drill_points
    delta = G83_RAPID_DELTA_IN * 25.4
    pts = drill_points(g, w["R"] * to_mm, w["Z"] * to_mm, w.get("Q", 0.0) * to_mm, delta)
    return g, [(k, z, start[1]) for k, z in pts]


def posted_pose(text: str, line: int, to_mm: float) -> Optional[Tuple[float, float]]:
    """(z, r) in mm commanded by the posted words before ``line`` (linear
    moves only), so the model starts from exact words, not the printer's
    rounded copy of them."""
    x = z = None
    dm = False
    for ln in text.split("\n")[:line - 1]:
        code = re.sub(r"\(.*?\)", "", ln.split(";")[0].upper())
        gs = re.findall(r"G\s*0*(\d+(?:\.\d+)?)(?![\d])", code)
        if "7" in gs:
            dm = True
        if "8" in gs:
            dm = False
        w = {a: float(b) for a, b in _W.findall(re.sub(r"G\s*\d+(?:\.\d+)?", "", code))}
        if "76" in gs:                             # G76 ends at (Z word, starting X)
            if "Z" in w:
                z = w["Z"] * to_mm
            continue
        if any(g in ("81", "82", "83", "73") for g in gs):   # G99: ends at R over X
            if "X" in w:
                x = w["X"] * to_mm * (0.5 if dm else 1.0)
            if "R" in w:
                z = w["R"] * to_mm
            continue
        if any(g in ("2", "3", "33.1") for g in gs):
            return None                            # arcs and tapping are not followed here
        if "X" in w:
            x = w["X"] * to_mm * (0.5 if dm else 1.0)
        if "Z" in w:
            z = w["Z"] * to_mm
    return (z, x) if x is not None and z is not None else None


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


def budgets(units) -> Dict[str, float]:
    """TC-3 error budgets, in mm (preliminary, Codex):

    * ``posting``: unrounded plan -> native model of the posted words. One
      output digit (coordinates round to half a digit, and a step can carry
      the rounding of both its start pose and its own word).
    * ``printer``: posted-word model -> trace. Half of the printer's last
      digit (rs274 prints 4 decimals in program units) plus float noise.
    """
    to_mm = units.to_mm
    return {"posting": 10 ** -units.decimals * to_mm + 1e-9,
            "printer": 0.5 * 10 ** -canon.PRINT_DECIMALS * to_mm + 1e-6}


def budgets_table() -> Dict[str, Dict[str, float]]:
    from ..units import Units
    return {u.value: {k: round(v, 7) for k, v in budgets(u).items()} for u in (Units.MM, Units.INCH)}


def _kinds(steps: List[Step]) -> List[str]:
    return [s[0] for s in steps]


def structure(expected: List[Step], observed: List[Step]) -> List[str]:
    """Exact requirements (TC-3): pass count, movement order and motion type.
    Synchronisation state is part of the motion type (``thread`` = feed
    inside START/STOP_SPEED_FEED_SYNC)."""
    out = []
    n_e = sum(k == "thread" for k in _kinds(expected))
    n_o = sum(k == "thread" for k in _kinds(observed))
    if n_e != n_o:
        out.append(f"{n_o} synchronised passes vs {n_e} expected")
    if len(expected) != len(observed):
        out.append(f"{len(observed)} moves vs {len(expected)} expected")
    if _kinds(expected) != _kinds(observed):
        i = next((i for i, (a, b) in enumerate(zip(_kinds(expected), _kinds(observed))) if a != b),
                 min(len(expected), len(observed)))
        out.append(f"motion type/order differs at move {i + 1}")
    return out


def compare_cycle(move, plan_start, text: str, line: int, ms: List[Motion], units, is_drill: bool,
                  tool: Optional[int] = None, cycle: Optional[str] = None) -> dict:
    """One posted cycle: native trace vs plan, with the two TC-3 budgets
    reported separately (plan -> posted-word model, model -> trace)."""
    to_mm = units.to_mm
    b = budgets(units)
    eps = 1e-4 * to_mm
    obs_m = [m for m in ms if m.line == line]
    obs, before = observed_steps(ms, line)
    out = {"line": line, "text": text.split("\n")[line - 1].split(";")[0].strip(),
           "budget_mm": {k: round(v, 6) for k, v in b.items()}}
    if not obs:
        out.update(match=False, error="no motion traced for this line")
        return out
    if is_drill:
        # the interpreter positions over the hole and to R before the cycle proper
        start = (float(move.end[0]), float(move.end[1]))       # plan: cycle starts and ends at R
        i, pos = 0, before
        while i < len(obs) and obs[i][0] == "rapid":
            pos = (obs[i][1], obs[i][2])
            i += 1
        out["positioning_moves"] = i
        obs_cmp = _drop_still(obs[i:], pos if i else before, eps)
        exp_cmp = _drop_still(planned_steps(move), start, eps)
        w = cycle_words(text, line)
        pp = posted_pose(text, line, to_mm)
        model_start = (w["R"] * to_mm, pp[1] if pp else 0.0) if "R" in w else (pos or start)
        start_obs = pos
    else:
        start = tuple(plan_start) if plan_start is not None else before
        obs_cmp = _drop_still(obs, before, eps)
        exp_cmp = _drop_still(planned_steps(move), start, eps)
        model_start = posted_pose(text, line, to_mm) or before or start
        start_obs = before

    # exact requirements
    exact: List[str] = []
    g_posted = next((c for c in ("G76", "G83", "G81", "G73") if re.search(rf"\b{c}\b", out["text"].upper())), None)
    if cycle and g_posted != cycle:
        exact.append(f"cycle {g_posted} posted, {cycle} planned")
    tools = {m.tool for m in obs_m}
    if tool is not None and tools != {tool}:
        exact.append(f"tool {sorted(t for t in tools if t is not None) or 'none'} in the trace, T{tool} planned")
    comps = {m.comp for m in obs_m}
    if comps != {"off"}:
        exact.append(f"cutter compensation {sorted(comps)} during the cycle (planned off)")
    exact += structure(exp_cmp, obs_cmp)

    start_dev = None
    if start_obs is not None and start is not None:
        start_dev = max(abs(start_obs[0] - start[0]), abs(start_obs[1] - start[1]))
        out["start_pose"] = {"plan": [round(v, 4) for v in start], "observed": [round(v, 4) for v in start_obs],
                             "dev_mm": round(start_dev, 6),
                             "match": start_dev <= b["posting"] + b["printer"]}
    end_ok = None
    if move.end is not None:
        end_ok = (abs(obs[-1][1] - move.end[0]) <= b["posting"] + b["printer"]
                  and abs(obs[-1][2] - move.end[1]) <= b["posting"] + b["printer"])
    out["end_pose_match"] = end_ok

    # the two budgets, reported separately
    try:
        g, mdl = model_steps(text, line, to_mm, model_start)
        mdl = _drop_still(mdl, model_start, eps)
        out["cycle"] = g
        out["plan_vs_words"] = diff(exp_cmp, mdl, b["posting"])
        out["words_vs_trace"] = diff(mdl, obs_cmp, b["printer"])
    except (KeyError, ValueError) as exc:
        out["plan_vs_words"] = out["words_vs_trace"] = {"match": False, "error": f"cannot model the posted words: {exc}"}
    out["plan_vs_trace"] = diff(exp_cmp, obs_cmp, b["posting"] + b["printer"])
    out["exact"] = exact
    out["match"] = bool(not exact and out["plan_vs_words"].get("match") and out["words_vs_trace"].get("match")
                        and out["plan_vs_trace"]["match"] and end_ok is not False
                        and out.get("start_pose", {}).get("match", True))
    return out


def compare_explicit(moves, text: str, ms: List[Motion], units, tool: Optional[int] = None) -> dict:
    """Explicit controlled-point moves (G0/G33 threading passes, L4): each
    posted line's traced end point, motion type and sync ratio against the
    plan. ``moves`` are ref-tip plan moves in order."""
    to_mm = units.to_mm
    b = budgets(units)
    tol = b["posting"] + b["printer"]
    eps = 1e-4 * to_mm
    by_line: Dict[int, List[Motion]] = {}
    for m in ms:
        if m.line is not None:
            by_line.setdefault(m.line, []).append(m)
    out = {"budget_mm": {k: round(v, 6) for k, v in b.items()}, "moves": 0}
    exact: List[str] = []
    first, max_dev, max_sync = None, 0.0, 0.0
    exp_kinds, obs_kinds = [], []
    lines_seen = set()
    for mv in moves:
        lns = [n for n in (getattr(mv, "_lines", None) or []) if n not in lines_seen]
        if not lns:
            continue
        n = lns[-1]
        lines_seen.update(lns)
        kind = "thread" if mv.kind.value == "thread" else ("feed" if mv.kind.value == "feed" else "rapid")
        traced = [m for ln in lns for m in by_line.get(ln, [])]
        exp_kinds.append(kind)
        if not traced:
            obs_kinds.append("none")
            first = first or {"line": n, "expected": f"{kind} Z{mv.end[0]:.4f} R{mv.end[1]:.4f}", "observed": "no motion"}
            continue
        last = traced[-1]
        obs_kinds.append(last.kind)
        dev = max(abs(last.z - mv.end[0]), abs(last.x - mv.end[1]))
        max_dev = max(max_dev, dev)
        if last.kind != kind or not dev <= tol:
            first = first or {"line": n, "expected": f"{kind} Z{mv.end[0]:.4f} R{mv.end[1]:.4f}",
                              "observed": f"{last.kind} Z{last.z:.4f} R{last.x:.4f}", "dev_mm": round(dev, 6)}
        if kind == "thread":
            lead = float(mv.feed or 0.0)
            sdev = abs((last.sync or 0.0) - lead)
            max_sync = max(max_sync, sdev)
            if sdev > 0.5 * 10 ** -units.decimals * to_mm * 2 + 1e-6:
                first = first or {"line": n, "expected": f"sync {lead:.5f} mm/rev",
                                  "observed": f"sync {last.sync} mm/rev"}
        if tool is not None and last.tool != tool:
            exact.append(f"line {n}: tool T{last.tool} in the trace, T{tool} planned")
        if last.comp != "off":
            exact.append(f"line {n}: cutter compensation {last.comp} (planned off)")
        out["moves"] += 1
    n_e = exp_kinds.count("thread")
    n_o = obs_kinds.count("thread")
    if n_e != n_o:
        exact.append(f"{n_o} synchronised passes vs {n_e} planned")
    if exp_kinds != obs_kinds and not any("motion type" in e for e in exact):
        exact.append("motion type/order differs")
    out.update(exact=exact[:10], first_difference=first, max_dev_mm=round(max_dev, 6),
               max_sync_dev_mm=round(max_sync, 7), passes=n_e)
    out["match"] = not exact and first is None and out["moves"] > 0
    return out
