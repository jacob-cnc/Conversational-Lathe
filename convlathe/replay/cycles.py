"""Native cycle equivalence (architecture A7: "mandatory equivalence checks").

For each posted G76, re-derive the controller's pass sequence from the
emitted words alone (LinuxCNC 2.9 G76: pass n cuts to J * n^(1/R) until K,
then H spring passes at K) and compare it with the explicit passes the
planner recorded in ``Move.expand``: pass count, first and final depth,
lead and end Z. This checks intent against the text; it says nothing about
how a particular controller build executes the cycle (P1d).
"""

from __future__ import annotations

import re
from typing import List

from ..validation.findings import Finding, Severity

_W = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")


def _diameter_mode(lines, upto: int) -> bool:
    mode = False
    for ln in lines[:upto]:
        code = ln.split(";")[0].upper()
        code = re.sub(r"\(.*?\)", "", code)
        for g in re.findall(r"G\s*0*(\d+)(?![\d.])", code):
            if g == "7":
                mode = True
            elif g == "8":
                mode = False
    return mode


G83_RAPID_DELTA_IN = 0.010       # interp_internal.hh, LinuxCNC 2.9.10


def posted_drill_points(g: str, r: float, z: float, q: float, to_mm: float) -> List[tuple]:
    """(kind, z mm) sequence of LinuxCNC 2.9.10 G81/G83/G73 in G99, run the
    way interp_cycles.cc runs it: in the *posted* units, on the values the
    words carry, with the same float steps (``cur = r - q``, ``cur -= q``
    while ``cur > z``), converted to mm only at the end. Ties and the
    accumulated error of a rounded Q come out as the controller sees them
    (N1)."""
    delta = G83_RAPID_DELTA_IN
    if abs(to_mm - 1.0) < 1e-12:
        delta = delta * 25.4                     # interp: rapid_delta * 25.4 in G21
    pts = []
    if g in ("G83", "G73") and q > 0:
        cur = r - q
        while cur > z:
            pts.append(("feed", cur))
            if g == "G83":
                pts.append(("rapid", r))
            pts.append(("rapid", cur + delta))
            cur = cur - q
    pts.append(("feed", z))
    pts.append(("rapid", r))
    return [(k, v * to_mm) for k, v in pts]


def drill_points(g: str, r: float, z: float, q: float, delta: float) -> List[tuple]:
    """(kind, z) sequence from mm values (kept for callers that model the
    plan side; the posted check uses :func:`posted_drill_points`)."""
    pts = []
    if g in ("G83", "G73") and q > 0:
        cur = r - q
        while cur > z:
            pts.append(("feed", cur))
            if g == "G83":
                pts.append(("rapid", r))
            pts.append(("rapid", cur + delta))
            cur -= q
    pts.append(("feed", z))
    pts.append(("rapid", r))
    return pts


def planned_drill_points(m) -> List[tuple]:
    return [("feed" if e.kind.value in ("feed", "cut") else "rapid", e.end[0])
            for e in m.expand if e.is_motion()]


def drill_residual(pts, planned):
    """(worst |dz| mm, first problem or None) comparing every peck, return
    and the final depth one for one."""
    if len(planned) != len(pts):
        return None, f"{len(pts)} controller moves vs {len(planned)} planned"
    worst, where = 0.0, None
    for i, (a, b) in enumerate(zip(pts, planned)):
        if a[0] != b[0]:
            return None, f"move {i + 1}: controller {a[0]} vs planned {b[0]}"
        d = abs(a[1] - b[1])
        if d > worst:
            worst, where = d, i
    return worst, where


def _check_drill(m, words, lns, to_mm, units, out) -> None:
    g = m.cycle["g"]
    pts = posted_drill_points(g, words["R"], words["Z"], words.get("Q", 0.0), to_mm)
    planned = planned_drill_points(m)
    tol = 2 * 10 ** -units.decimals * to_mm
    worst, where = drill_residual(pts, planned)
    problem = None
    if worst is None:
        problem = where
    elif worst > tol:
        a, b = pts[where], planned[where]
        problem = (f"move {where + 1}: controller {a[0]} Z{a[1]:.4f} vs planned {b[0]} Z{b[1]:.4f} "
                   f"(worst residual {worst:.4f} mm > {tol:.4f})")
    if problem:
        out.append(Finding("CYCLE_EQUIVALENCE", Severity.WARNING,
                           f"{g} line {lns[0]} does not match the planned pecks: " + problem,
                           op_id=m.op_id, move_ids=[m.move_id]))


def _check_g76(m, words, line_no, lines, post_result, start, out) -> None:
    """Re-derive the native motion from the posted words alone (signed I,
    G7 halving, pass depths, per-pass entry/exit/link and the final return)
    and compare it step by step with the planned expansion."""
    from ..threads.g76 import g76_motion
    to_mm = post_result.units.to_mm
    tol = 2 * 10 ** -post_result.units.decimals * to_mm + 2e-6 * to_mm
    half = 0.5 if _diameter_mode(lines, line_no) else 1.0      # L5: G7 halves I/J/K
    problems = []
    need = [w for w in ("P", "Z", "I", "J", "K") if w not in words]
    if need:
        problems.append("missing " + "".join(need))
    else:
        i = words["I"] * to_mm * half
        cyc = m.cycle or {}
        if "i_radius" in cyc and (i > 0) != (cyc["i_radius"] > 0):
            problems.append(f"I sign: posted {'internal' if i > 0 else 'external'}, planned "
                            f"{'internal' if cyc['i_radius'] > 0 else 'external'}")
        if abs(words["P"] * to_mm - cyc.get("p", 0)) > 1e-3 * to_mm:
            problems.append("lead differs")
        if start is None:
            problems.append("no start pose to compare from")
        else:
            native = g76_motion(start, words["Z"] * to_mm, words["I"] * half, words["J"] * half,
                                words["K"] * half, words.get("Q", 0.0), words.get("R", 1.0),
                                int(words.get("H", 0)), unit=to_mm)
            planned = [("thread" if e.kind.value == "thread" else "rapid", e.end[0], e.end[1])
                       for e in m.expand if e.is_motion()]
            n_nat = sum(1 for k_, _, _ in native if k_ == "thread")
            n_pl = sum(1 for k_, _, _ in planned if k_ == "thread")
            if n_nat != n_pl:
                problems.append(f"{n_nat} controller passes vs {n_pl} planned")
            for idx, (a, b) in enumerate(zip(native, planned)):
                if a[0] != b[0] or abs(a[1] - b[1]) > tol or abs(a[2] - b[2]) > tol:
                    problems.append(f"step {idx + 1}: controller {a[0]} Z{a[1]:.4f} R{a[2]:.4f} vs "
                                    f"planned {b[0]} Z{b[1]:.4f} R{b[2]:.4f}")
                    break
            else:
                if len(native) != len(planned):
                    problems.append(f"{len(native)} controller moves vs {len(planned)} planned")
            if m.end is not None and native and (abs(native[-1][1] - m.end[0]) > tol
                                                 or abs(native[-1][2] - m.end[1]) > tol):
                problems.append("cycle end pose differs from the plan (next transfer)")
    if problems:
        out.append(Finding("CYCLE_EQUIVALENCE", Severity.WARNING,
                           f"G76 line {line_no} does not match the planned passes: " + "; ".join(problems),
                           op_id=m.op_id, move_ids=[m.move_id]))


def check_native_cycles(plan, post_result, replay_result=None) -> List[Finding]:
    """``replay_result`` (optional) supplies the posted start pose of each
    cycle; without it the plan's pose before the cycle is used."""
    lines = post_result.text.splitlines()
    to_mm = post_result.units.to_mm
    out: List[Finding] = []
    start_of = {}
    prev = None
    for mv in plan.moves:
        if mv.kind.value == "cycle":
            start_of[mv.move_id] = prev
        if mv.end is not None and mv.kind.value not in ("event", "dwell"):
            prev = tuple(mv.end)
    if replay_result is not None:
        by_line = {rm.line: rm for rm in getattr(replay_result, "moves", []) if rm.kind == "cycle"}
        for mv in plan.moves:
            if mv.kind.value == "cycle":
                for n in post_result.move_lines.get(mv.move_id, []):
                    if n in by_line and by_line[n].start is not None:
                        start_of[mv.move_id] = tuple(by_line[n].start)
    for m in plan.moves:
        g = (m.cycle or {}).get("g")
        if m.kind.value != "cycle" or g not in ("G76", "G81", "G83", "G73"):
            continue
        if g != "G76":
            lns = [n for n in post_result.move_lines.get(m.move_id, [])
                   if g in lines[n - 1].split(";")[0].upper()]
            if not lns:
                out.append(Finding("CYCLE_UNMAPPED", Severity.WARNING,
                                   f"{g} for {m.move_id} has no posted line", op_id=m.op_id))
                continue
            words = {a: float(b) for a, b in _W.findall(lines[lns[0] - 1].split(";")[0].upper())}
            _check_drill(m, words, lns, to_mm, post_result.units, out)
            continue
        lns = [n for n in post_result.move_lines.get(m.move_id, [])
               if "G76" in lines[n - 1].split(";")[0].upper()]
        if not lns:
            out.append(Finding("CYCLE_UNMAPPED", Severity.WARNING,
                               f"G76 for {m.move_id} has no posted line", op_id=m.op_id))
            continue
        words = {a: float(b) for a, b in _W.findall(lines[lns[0] - 1].split(";")[0].upper())}
        _check_g76(m, words, lns[0], lines, post_result, start_of.get(m.move_id), out)
    return out
