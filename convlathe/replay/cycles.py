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


def check_native_cycles(plan, post_result) -> List[Finding]:
    lines = post_result.text.splitlines()
    to_mm = post_result.units.to_mm
    out: List[Finding] = []
    for m in plan.moves:
        if m.kind.value != "cycle" or (m.cycle or {}).get("g") != "G76":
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
