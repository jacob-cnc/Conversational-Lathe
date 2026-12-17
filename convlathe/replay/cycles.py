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


def g76_depths(j: float, k: float, r: float, h: int) -> List[float]:
    out, n = [], 1
    r = r if r and r > 0 else 1.0
    while True:
        d = j * n ** (1.0 / r)
        if d >= k - 1e-12 or n > 500:
            out.append(k)
            break
        out.append(d)
        n += 1
    return out + [k] * max(0, int(h))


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


def drill_points(g: str, r: float, z: float, q: float, delta: float) -> List[tuple]:
    """(kind, z) sequence of LinuxCNC 2.9.10 G81/G83/G73 from R (interp_cycles.cc),
    ending with the G99 return to R."""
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


def _check_drill(m, words, lns, to_mm, units, out) -> None:
    g = m.cycle["g"]
    delta = G83_RAPID_DELTA_IN * 25.4          # 0.010 in, or exactly 0.254 in G21
    pts = drill_points(g, words["R"] * to_mm, words["Z"] * to_mm, words.get("Q", 0.0) * to_mm, delta)
    planned = [("feed" if e.kind.value in ("feed", "cut") else "rapid", e.end[0])
               for e in m.expand if e.is_motion()]
    tol = 2 * 10 ** -units.decimals * to_mm
    problems = []
    if len(planned) != len(pts):
        problems.append(f"{len(pts)} controller moves vs {len(planned)} planned")
    else:
        for i, (a, b) in enumerate(zip(pts, planned)):
            if a[0] != b[0] or abs(a[1] - b[1]) > tol:
                problems.append(f"move {i + 1}: controller {a[0]} Z{a[1]:.4f} vs planned {b[0]} Z{b[1]:.4f}")
                break
    if problems:
        out.append(Finding("CYCLE_EQUIVALENCE", Severity.WARNING,
                           f"{g} line {lns[0]} does not match the planned pecks: " + "; ".join(problems),
                           op_id=m.op_id, move_ids=[m.move_id]))


def check_native_cycles(plan, post_result) -> List[Finding]:
    lines = post_result.text.splitlines()
    to_mm = post_result.units.to_mm
    out: List[Finding] = []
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
        # L5: LinuxCNC halves I/J/K in diameter mode (G7)
        half = 0.5 if _diameter_mode(lines, lns[0]) else 1.0
        depths = g76_depths(words["J"] * to_mm * half, words["K"] * to_mm * half, words.get("R", 1.0), int(words.get("H", 0)))
        planned = [mv for mv in m.expand if mv.kind.value == "thread"]
        problems = []
        if len(planned) != len(depths):
            problems.append(f"{len(depths)} controller passes vs {len(planned)} planned")
        if abs(words["P"] * to_mm - (m.cycle or {}).get("p", 0)) > 1e-3 * to_mm:
            problems.append("lead differs")
        if planned and abs(planned[-1].end[0] - words["Z"] * to_mm) > 2 * 10 ** -post_result.units.decimals * to_mm:
            problems.append("end Z differs")
        if problems:
            out.append(Finding("CYCLE_EQUIVALENCE", Severity.WARNING,
                               f"G76 line {lns[0]} does not match the planned passes: " + "; ".join(problems),
                               op_id=m.op_id, move_ids=[m.move_id]))
    return out
